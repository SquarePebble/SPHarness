#!/usr/bin/env python3
"""Change the documents of an epic on the project's base branch, and nothing else there.

Usage::

    python SPHarness/scripts/epic_docs.py open --issue <N>
    python SPHarness/scripts/epic_docs.py push --issue <N> --message <text>
    python SPHarness/scripts/epic_docs.py merge --issue <N> [--wait <SECONDS>]

An epic's documents are in ``docs/epics/<prefix>-<N>/`` on the branch of the
setting ``base_branch``. They are edited in a git worktree of their own,
``.sph/epics/<prefix>-<N>`` of the main checkout, detached, made from the
remote for one edit and removed once pushed: the main checkout is never left
dirty nor ahead. The page ``SPHarness/docs/epics.md`` says when to run each.

**open** makes that directory, or gives back the one that is there. JSON
``issue``, ``directory`` (the epic's documents in it), ``status`` (``opened``,
or ``resumed``: an earlier edit left it, or another session uses it) and
``changes``, the paths changed and not pushed. While the documents' pull
request is open, a new directory starts from its branch.

**push** makes one commit of all that changed there, puts it on the remote's
latest and pushes it, without force. JSON ``status`` and ``message``:

- ``pushed``, with ``link``, the documents on GitHub;
- ``pull-request``, with ``url``: the remote or a hook of the project refused
  the push, so the branch ``<prefix>-<N>-docs`` was pushed and its pull
  request opened; or one was open already, and was added to;
- ``nothing``: no change;
- ``refused``, with ``outside``, the changed paths outside ``docs/epics/``,
  and ``ignored``, the files there that git ignores, which the directory's
  removal would lose. Nothing is pushed;
- ``conflict``, with ``paths``: the remote changed the same lines. Nothing is
  pushed; the directory holds the remote's latest with the changes over it
  and git's markers in ``paths``. Edit them, then ``push`` again; while a
  marker is left, the answer is the same.

The directory is removed on the first three, and stays on any other answer.

**merge** merges the documents' open pull request once its checks pass, and
only then: to run on the user's yes. JSON ``status``, ``message`` and ``url``:
``merged``; ``waiting``, the wait (:data:`WAIT_S` seconds by default) ended
first; ``blocked``, with the reason in ``message``.

Exit codes: 0 = ``opened``, ``resumed``, ``pushed``, ``pull-request``,
``nothing``, ``merged``; 1 = ``refused``, ``conflict``, ``blocked``, or an
issue that is not an epic; 2 = bad arguments, or git, ``gh`` or the project's
settings failed; 4 = ``waiting``. An exit 2, and an issue that is not an epic,
print ``{"error", "detail"}``.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import quote

import issue_links  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    PrReadError,
    get_main_worktree,
    last_line,
    open_pr,
    output_json,
    read_issue,
    run_gh,
    run_git,
)

WAIT_S = 180
# How many times a push is tried again on a base that moved meanwhile.
TRIES = 3
# Refs of the epic's own worktree, which go with it: the commit its changes are counted from, and, after a conflict,
# the commit that holds them as they were.
START = "refs/worktree/epic-start"
MINE = "refs/worktree/epic-mine"
PLACE = f"{task_names.EPICS_DIR}/"
_MARKER = re.compile(rb"^(?:<{7} |\|{7} |={7}\r?$|>{7} )", re.MULTILINE)


class Failure(Exception):
    """git or ``gh`` failed: exit ``code``, with ``{"error", "detail"}``."""

    def __init__(self, error: str, detail: str, code: int = 2) -> None:
        super().__init__(detail)
        self.error = error
        self.detail = detail
        self.code = code


class Epic(NamedTuple):
    """Where the documents of one epic are."""

    issue: int
    names: task_names.TaskNames
    main: Path  # the main checkout
    base: str  # the project's base branch

    @property
    def work(self) -> Path:
        """The worktree where they are edited."""
        return self.main / self.names.epic_work_dir(self.issue)

    @property
    def documents(self) -> str:
        return self.names.epic_dir(self.issue)

    @property
    def branch(self) -> str:
        """The branch of their pull request."""
        return self.names.epic_docs_branch(self.issue)


# --------------------------------------------------------------------------- #
# git and gh
# --------------------------------------------------------------------------- #


def _run(where: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return run_git(["-C", str(where), *args], check=False)


def _git(where: Path, *args: str) -> str:
    """The stdout of ``git <args>`` in ``where``; :class:`Failure` when it fails."""
    result = _run(where, *args)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or f"exit {result.returncode}"
        raise Failure(f"git {args[0]} failed", detail)
    return result.stdout


def _paths(where: Path, *args: str) -> list[str]:
    """The paths that a ``git … -z`` prints."""
    return sorted({path for path in _git(where, *args).split("\0") if path})


def _fetched(epic: Epic, branch: str) -> str:
    """The commit of ``branch`` on the remote, fetched now."""
    ref = f"refs/remotes/origin/{branch}"
    _git(epic.main, "fetch", "--quiet", "--no-recurse-submodules", "origin", f"+refs/heads/{branch}:{ref}")
    return _git(epic.main, "rev-parse", ref).strip()


def _open_pr(epic: Epic) -> dict[str, Any] | None:
    """The documents' open pull request. One that cannot be read is an error, never "none"."""
    try:
        return open_pr(epic.branch, cwd=str(epic.main))
    except PrReadError as exc:
        raise Failure("the documents' pull request could not be read", str(exc)) from None


# --------------------------------------------------------------------------- #
# open
# --------------------------------------------------------------------------- #


def _is_open(epic: Epic) -> bool:
    # Its own `.git` file, read first: in a directory without one, git would work on the main checkout.
    return (epic.work / ".git").is_file()


def _changes(work: Path) -> list[str]:
    """The paths changed since the starting commit, committed by hand or not, both sides of a move."""
    changed = _paths(work, "diff", "--name-only", "--no-renames", "-z", START)
    return sorted({*changed, *_paths(work, "ls-files", "--others", "--exclude-standard", "-z")})


def open_documents(epic: Epic) -> dict[str, Any]:
    """The directory where the epic's documents are edited, made when it is not there."""
    try:
        labels = read_issue(epic.issue, "labels")["labels"]
    except IssueReadError as exc:
        raise Failure(exc.error, exc.detail) from None
    if not targets.is_epic(labels):
        detail = f"#{epic.issue} does not have the label {targets.EPIC_LABEL}: only an epic has documents"
        raise Failure("not an epic", detail, code=1)
    status = "resumed" if _is_open(epic) else "opened"
    if status == "opened":
        pr = _open_pr(epic)
        start = _fetched(epic, epic.branch if pr else epic.base)
        # Forced: a directory deleted by hand is still registered.
        _git(epic.main, "worktree", "add", "--quiet", "--force", "--detach", str(epic.work), start)
        _git(epic.work, "update-ref", START, start)
    directory = epic.work / epic.documents
    directory.mkdir(parents=True, exist_ok=True)
    return {"issue": epic.issue, "directory": str(directory), "status": status, "changes": _changes(epic.work)}


# --------------------------------------------------------------------------- #
# push
# --------------------------------------------------------------------------- #


def _close(epic: Epic) -> str:
    """Remove the directory, once nothing in it is left to push; a line to add to the message when it stays."""
    result = _run(epic.main, "worktree", "remove", "--force", str(epic.work))
    if result.returncode == 0:
        return ""
    return f"\nThe directory {epic.work} could not be removed ({last_line(result)}): remove it by hand."


def _commit(work: Path, start: str, message: str) -> str:
    """One commit, on ``start``, of all that changed in ``work``; ``start`` itself when nothing did."""
    _git(work, "reset", "--quiet", "--soft", start)
    _git(work, "add", "--all")
    if _run(work, "diff", "--cached", "--quiet").returncode != 0:
        _git(work, "commit", "--quiet", "--message", message)
    return _git(work, "rev-parse", "HEAD").strip()


def _refusal(work: Path, start: str, commit: str) -> dict[str, Any] | None:
    """The answer ``refused`` when ``commit`` touches a path outside ``docs/epics/``, or when git ignores a file there."""
    touched = _paths(work, "diff", "--name-only", "--no-renames", "-z", start, commit)
    outside = [path for path in touched if not path.startswith(PLACE)]
    ignored = _paths(work, "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", PLACE)
    if not outside and not ignored:
        return None
    lines = ["Nothing was pushed."]
    if outside:
        lines.append(f"Changed outside {PLACE}, undo or move each: " + ", ".join(outside))
    if ignored:
        lines.append("Ignored by git, so never pushed, rename or delete each: " + ", ".join(ignored))
    return {"status": "refused", "message": "\n".join(lines), "outside": outside, "ignored": ignored}


def _conflict(paths: list[str], mine: str) -> dict[str, Any]:
    message = (
        "Nothing was pushed: the remote changed the same lines. Edit each path, where git's markers show the two "
        "versions, then push again: " + ", ".join(paths) + "\n"
        "A path with no marker was deleted on one side, or is no text: keep the version you want. "
        f"Yours is in the commit {mine[:10]} (git show {mine[:10]}:<path>, run in that directory)."
    )
    return {"status": "conflict", "message": message, "paths": paths}


def _unresolved(work: Path) -> dict[str, Any] | None:
    """The answer ``conflict`` again, while a path of the last conflict holds a marker."""
    mine = _run(work, "rev-parse", "--verify", "--quiet", f"{MINE}^{{commit}}").stdout.strip()
    if not mine:
        return None
    left = []
    for path in _changes(work):
        file = work / path
        if file.is_file() and not file.is_symlink() and _MARKER.search(file.read_bytes()):
            left.append(path)
    if left:
        return _conflict(left, mine)
    _git(work, "update-ref", "-d", MINE)
    return None


def _put_over(work: Path, commit: str, target: str) -> dict[str, Any] | None:
    """Put the change of ``commit`` over ``target``, the new starting commit; the answer ``conflict`` when git cannot."""
    _git(work, "update-ref", MINE, commit)
    _git(work, "reset", "--quiet", "--hard", target)
    picked = _run(work, "cherry-pick", "--no-commit", commit)
    paths = _paths(work, "diff", "--name-only", "--diff-filter=U", "-z")
    if picked.returncode != 0 and not paths:
        _git(work, "reset", "--quiet", "--hard", commit)
        raise Failure("the changes could not be put on the remote's latest", last_line(picked))
    _git(work, "update-ref", START, target)
    if paths:
        _git(work, "reset", "--quiet")  # no merge in progress: the markers stay in the files
        return _conflict(paths, commit)
    _git(work, "update-ref", "-d", MINE)
    return None


def _push(work: Path, commit: str, branch: str, *options: str) -> tuple[str, str]:
    """Push ``commit`` to ``branch``: ``pushed``, ``moved`` (the branch has new commits) or ``refused`` (by the remote
    or by a ``pre-push`` hook), and the reason. Any other failure is a :class:`Failure`."""
    result = _run(work, "push", "--porcelain", *options, "origin", f"{commit}:refs/heads/{branch}")
    if result.returncode == 0:
        return "pushed", ""
    refs = [line for line in result.stdout.splitlines() if line.startswith("!\t")]
    if any("[rejected]" in line for line in refs):
        return "moved", refs[0]
    if result.returncode == 1:
        return "refused", (result.stderr or result.stdout).strip()
    raise Failure("git push failed", (result.stderr or result.stdout).strip() or f"exit {result.returncode}")


def _open_pull_request(epic: Epic, commit: str, message: str, reason: str) -> str:
    """Push ``commit`` to the documents' branch and open its pull request; the link.

    With none open, the branch is one that a merged or closed pull request left: it is replaced, if it has not
    moved since it was read.
    """
    listed = _git(epic.work, "ls-remote", "origin", f"refs/heads/{epic.branch}").split()
    lease = f"--force-with-lease=refs/heads/{epic.branch}:{listed[0] if listed else ''}"
    pushed, why = _push(epic.work, commit, epic.branch, lease)
    if pushed != "pushed":
        raise Failure("the push was refused, and so was the branch of its pull request", f"{reason}\n{why}")
    title = epic.names.subject(epic.issue, message.strip().splitlines()[0])
    body = f"Documents of the epic #{epic.issue}, in `{epic.documents}/`.\n\n{message.strip()}"
    args = ["--head", epic.branch, "--base", epic.base, "--title", title, "--body", body]
    created = run_gh(["pr", "create", *args], check=False, cwd=str(epic.main))
    if created.returncode != 0:
        raise Failure("the documents' pull request could not be opened", last_line(created))
    return created.stdout.strip().splitlines()[-1]


def _link(epic: Epic) -> str:
    """The address of the documents on GitHub."""
    result = run_gh(["repo", "view", "--json", "url", "--jq", ".url"], check=False, cwd=str(epic.main))
    if result.returncode != 0:
        raise Failure("the repository could not be read from GitHub", last_line(result))
    return f"{result.stdout.strip()}/tree/{quote(epic.base)}/{epic.documents}"


def push_documents(epic: Epic, message: str) -> dict[str, Any]:
    """Push what changed in the epic's directory, and remove it."""
    work = epic.work
    if not _is_open(epic):
        detail = f"run first: python SPHarness/scripts/epic_docs.py open --issue {epic.issue}"
        raise Failure("nothing was opened for this issue", detail)
    start = _git(work, "rev-parse", START).strip()
    left = _unresolved(work)
    if left is not None:
        return left
    commit = _commit(work, start, message)
    refusal = _refusal(work, start, commit)
    if refusal is not None:
        return refusal
    if commit == start:
        return {"status": "nothing", "message": "Nothing to push: no document changed." + _close(epic)}

    link, pr = _link(epic), _open_pr(epic)
    branch = epic.branch if pr else epic.base
    for _ in range(TRIES):
        target = _fetched(epic, branch)
        if target != start:
            conflict = _put_over(work, commit, target)
            if conflict is not None:
                return conflict
            start = target
            commit = _commit(work, start, message)
            # What is about to be pushed is read again: the change may be another one on the new start.
            refusal = _refusal(work, start, commit)
            if refusal is not None:
                return refusal
            if commit == start:
                done = "Nothing to push: the remote already holds these changes."
                return {"status": "nothing", "message": done + _close(epic)}
        pushed, reason = _push(work, commit, branch)
        if pushed != "moved":
            break
    else:
        raise Failure("git push failed", f"{branch} moved {TRIES} times during the push: push again")

    if pushed == "refused" and pr:
        raise Failure(f"the push to the open pull request {pr['url']} was refused", reason)
    url = pr["url"] if pr else None
    if pushed == "refused":
        url = _open_pull_request(epic, commit, message, reason)
    _git(work, "update-ref", START, commit)  # all is pushed, should the directory stay
    if url is None:
        done = f"The documents are on {epic.base}: {link}"
        return {"status": "pushed", "message": done + _close(epic), "link": link}
    why = "added to the open pull request" if pr else f"{epic.base} refused the push, so they are in a pull request"
    waits = f"The documents are not on {epic.base} yet ({why}), and wait for its merge: {url}"
    return {"status": "pull-request", "message": waits + _close(epic), "url": url}


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #


def _delete_branch(epic: Epic, head: str) -> str:
    """Remove the merged branch, unless it holds more than ``head``; a line to add to the message when it stays."""
    heads = task_base.remote_heads(epic.main, [epic.branch])
    if not isinstance(heads, str):
        if epic.branch not in heads:
            return ""  # GitHub removed it by itself
        lease = f"--force-with-lease=refs/heads/{epic.branch}:{head}"
        result = _run(epic.main, "push", lease, "origin", f":refs/heads/{epic.branch}")
        if result.returncode == 0:
            return ""
        heads = last_line(result)
    return f"\nIts branch {epic.branch} was not removed: {heads}"


def merge_documents(epic: Epic, wait: int) -> dict[str, Any]:
    """Merge the documents' open pull request, at the commit whose checks were read green."""
    pr = _open_pr(epic)
    if pr is None:
        message = f"Nothing to merge: the documents of #{epic.issue} have no open pull request."
        return {"status": "blocked", "message": message, "url": None}
    number, url, where = pr["pr_number"], pr["url"], str(epic.main)

    def answer(status: str, message: str) -> dict[str, Any]:
        return {"status": status, "message": f"{message}\n{url}", "url": url}

    def merged(head: str) -> dict[str, Any]:
        return answer("merged", f"The documents are on {epic.base}." + _delete_branch(epic, head))

    verdict = pr_ready.evaluate(number, where, wait, local_check=False)
    refused = ""
    if verdict["status"] == "ready":
        head = verdict["head_sha"]
        command = ["pr", "merge", str(number), "--merge", "--match-head-commit", head]
        result = run_gh(command, check=False, cwd=where)
        if result.returncode == 0:
            return merged(head)
        # What the refusal means is read from the pull request, never from gh's error text.
        refused = last_line(result)
        verdict = pr_ready.evaluate(number, where, 0, local_check=False)
        if verdict["status"] == "ready" and verdict["head_sha"] != head:
            return answer("waiting", "The pull request has new commits: run the same command again.")
    if verdict["status"] == "error":
        raise Failure("the documents' pull request could not be read", verdict["detail"])
    if "merged" in verdict["blockers"]:
        return merged(verdict["head_sha"])
    if verdict["status"] == "pending":
        if verdict["checks"]["total"] == 0:
            why = (
                "No check has reported on the pull request. When the project runs none on it, only its link merges it."
            )
        elif verdict["checks"]["pending"]:
            why = f"Not merged yet, the same command goes on: {verdict['detail']}."
        else:
            why = f"Not merged yet: {verdict['detail']}. When it waits for a review, its link is the way."
        return answer("waiting", why)
    return answer("blocked", f"Not merged: {'GitHub refused it: ' + refused if refused else verdict['detail']}.")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

EXIT_CODES = {"refused": 1, "conflict": 1, "blocked": 1, "waiting": 4}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise Failure("bad arguments", message)


def _text(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("it is empty")
    return value


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = _Parser(description="Change the documents of an epic on the project's base branch.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    for name, what in (
        ("open", "Make the directory where the documents are edited, or give back the one that is there."),
        ("push", "Push what changed there, or put it in a pull request when the push is refused."),
        ("merge", "Merge the documents' pull request once its checks pass, on the user's yes."),
    ):
        verb = verbs.add_parser(name, help=what, description=what)
        verb.add_argument("--issue", type=issue_links.positive, required=True, help="The epic's issue")
        if name == "push":
            verb.add_argument("--message", type=_text, required=True, help="The commit's message")
        if name == "merge":
            verb.add_argument(
                "--wait", type=pr_ready.non_negative, default=WAIT_S, help="Seconds to wait for its checks"
            )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _arguments(argv)
        names = task_names.require_names()
        main_dir = get_main_worktree()
        epic = Epic(args.issue, names, main_dir, task_base.require_setting(main_dir, names))
        if args.verb == "open":
            result = open_documents(epic)
        elif args.verb == "push":
            result = push_documents(epic, args.message)
        else:
            result = merge_documents(epic, args.wait)
    except Failure as failure:
        output_json({"error": failure.error, "detail": failure.detail})
        return failure.code
    except (OSError, subprocess.SubprocessError) as exc:
        output_json({"error": "git or gh could not be run", "detail": str(exc) or repr(exc)})
        return 2
    output_json(result)
    return EXIT_CODES.get(result["status"], 0)


if __name__ == "__main__":
    sys.exit(main())
