#!/usr/bin/env python3
"""Change the documents of an epic on the project's base branch, and nothing else there.

Usage::

    python SPHarness/scripts/epic_docs.py open --issue <N>
    python SPHarness/scripts/epic_docs.py push --issue <N> --message <text>
    python SPHarness/scripts/epic_docs.py merge --issue <N> --head <SHA>

An epic's documents are in ``docs/epics/<prefix>-<N>/`` on the branch of the
setting ``base_branch``. They are edited in a git worktree of their own,
``.sph/epics/<prefix>-<N>`` of the main checkout, detached, made from the
remote for one edit and removed once pushed: the main checkout is never left
dirty nor ahead. The page ``SPHarness/docs/create-epic.md`` says when to run each.

**open** makes that directory, or gives back the one that is there. JSON
``issue``, ``directory`` (the epic's documents in it), ``status`` (``opened``,
or ``resumed``: an earlier edit left it, or another session uses it) and
``changes``, the paths changed and not pushed. While the documents' pull
request is open, a new directory starts from its branch. With none open, it is
refused when the branch of one closed unmerged holds changes of the ledger,
``ledger.json``: made from the base, it would hold an older ledger.

**push** makes one commit of all that changed there, puts it on the remote's
latest and pushes it, without force. JSON ``status`` and ``message``:

- ``pushed``, with ``link``, the documents on GitHub;
- ``pull-request``, with ``url``, ``head``, its last commit, and ``ledger_only``, true when the pull request
  changes ``ledger.json`` and nothing else: the remote or a hook of the project refused
  the push, so the branch ``<prefix>-<N>-docs`` was pushed and its pull
  request opened; or one was open already, and was added to;
- ``nothing``: no change;
- ``refused``, with ``outside``, the changed paths outside ``docs/epics/``,
  and ``ignored``, the files there that git ignores, which the directory's
  removal would lose. Nothing is pushed;
- ``conflict``, with ``paths``: the remote changed the same lines. Nothing is
  pushed; the directory holds the remote's latest with the changes over it
  and git's markers in ``paths``. Edit them, then ``push`` again; while a
  marker is left, the answer is the same;
- ``unmerged``, with ``branch`` and ``paths``: the base refused the push, and
  the branch of the pull request, with none open, holds work that the base
  lacks. Nothing is overwritten: the user decides whether that work can go.

The directory is removed on the first three, and stays on any other answer.
It is a bare checkout, with none of the project's tools, so the project's git
hooks are skipped there, all but the ``pre-push`` of a push to the base.

**open** and **push** hold the documents' lock, a file beside the directory,
``.sph/epics/<prefix>-<N>.lock``, which ``epic_ledger.py`` holds too for each
of its reads and writes: a push never removes the directory under a write of
the ledger, nor a write lands in a directory being pushed.

**merge** merges the documents' open pull request once its checks pass, and
only then: to run on the user's yes, which holds for the commit ``--head``, the
one they were shown. JSON ``status``, ``message`` and ``url``: ``merged``;
``changed``, with ``head``, said at the first reading that shows it: the pull
request holds another commit since, so nothing is merged and the user is asked again; ``waiting``, the wait (:data:`WAIT_S` seconds) ended
first, or only the link can go on, ``again`` telling whether to run the same
command again; ``blocked``, with the reason in ``message``.

Exit codes: 0 = ``opened``, ``resumed``, ``pushed``, ``pull-request``,
``nothing``, ``merged``; 1 = ``refused``, ``conflict``, ``unmerged``, ``changed``,
``blocked``, an issue that is not an epic, or an ``open`` refused because the
ledger's pull request was closed unmerged; 2 = bad arguments, or git, ``gh`` or
the project's settings failed; 4 = ``waiting``. An exit 2, an issue that is not
an epic and the refused ``open`` print ``{"error", "detail"}``.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import functools
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, NoReturn
from urllib.parse import quote

import issue_links  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from cleanup_worktree import remove_worktree  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    PrReadError,
    atomic_write,
    get_main_worktree,
    git_in,
    last_line,
    open_pr,
    output_json,
    prs_of,
    read_issue,
    run_gh,
)

WAIT_S = 180
# How many times a push is tried again on a base that moved meanwhile.
TRIES = 3
# Refs of the epic's own worktree, which go with it: the commit its changes are counted from, and the one it last pushed
# to the branch of the pull request.
START = "refs/worktree/epic-start"
PUSHED = "refs/worktree/epic-pushed"
# The last conflict, in the worktree's git directory: the commit that holds the changes as they were, then the paths.
CONFLICT = "epic-conflict"
PLACE = f"{task_names.EPICS_DIR}/"
# The ledger, among the documents, written only by ``epic_ledger.py``.
LEDGER = "ledger.json"
# Not the `=======` between the two versions: it also underlines a heading.
_MARKER = re.compile(rb"^(?:<{7}|\|{7}|>{7}) ", re.MULTILINE)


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

    @property
    def lock(self) -> Path:
        """The lock file of the documents, beside their worktree."""
        return self.work.with_name(f"{self.work.name}.lock")


@contextlib.contextmanager
def locked(epic: Epic) -> Iterator[None]:
    """Hold the documents' exclusive lock (``flock``), waiting for it while another run holds it.

    The kernel frees it when its holder ends, killed included. A lock that cannot be had is a :class:`Failure`: a
    write of the ledger that went on without it could be lost.
    """
    try:
        epic.lock.parent.mkdir(parents=True, exist_ok=True)
        handle = open(epic.lock, "a")  # noqa: SIM115 — held across the yield
    except OSError as exc:
        raise Failure("the documents' lock could not be taken", f"{epic.lock}: {exc}") from None
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
        except OSError as exc:
            raise Failure("the documents' lock could not be taken", f"{epic.lock}: {exc}") from None
        yield


# --------------------------------------------------------------------------- #
# git and gh
# --------------------------------------------------------------------------- #


def _run(where: Path, *args: str, hooks: bool = True) -> subprocess.CompletedProcess[str]:
    # The submodules are never filled in the documents' directory: a git set to enter them would fail there.
    options = ["-c", "submodule.recurse=false", *([] if hooks else ["-c", "core.hooksPath=/dev/null"])]
    return git_in(where, *options, *args)


def git(where: Path, *args: str, hooks: bool = True) -> str:
    """The stdout of ``git <args>`` in ``where``; :class:`Failure` when it fails."""
    result = _run(where, *args, hooks=hooks)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip() or f"exit {result.returncode}"
        raise Failure(f"git {args[0]} failed", detail)
    return result.stdout


def git_paths(where: Path, *args: str) -> list[str]:
    """The paths that a ``git … -z`` prints."""
    return sorted({path for path in git(where, *args).split("\0") if path})


def fetched(where: Path, branch: str) -> str:
    """The commit of ``branch`` on the remote, fetched now in the repository of ``where``."""
    ref = f"refs/remotes/origin/{branch}"
    git(where, "fetch", "--quiet", "--no-recurse-submodules", "origin", f"+refs/heads/{branch}:{ref}")
    return git(where, "rev-parse", ref).strip()


def _open_pr(epic: Epic) -> dict[str, Any] | None:
    """The documents' open pull request. One that cannot be read is an error, never "none"."""
    try:
        return open_pr(epic.branch, cwd=str(epic.main))
    except PrReadError as exc:
        raise Failure("the documents' pull request could not be read", str(exc)) from None


# --------------------------------------------------------------------------- #
# open
# --------------------------------------------------------------------------- #


def require_epic(epic: Epic) -> None:
    """A :class:`Failure` (exit 1) when the issue is not an epic, or exit 2 when it cannot be read."""
    try:
        labels = read_issue(epic.issue, "labels")["labels"]
    except IssueReadError as exc:
        raise Failure(exc.error, exc.detail) from None
    if not targets.is_epic(labels):
        detail = f"#{epic.issue} does not have the label {targets.EPIC_LABEL}: only an epic has documents"
        raise Failure("not an epic", detail, code=1)


def has_pull_request(epic: Epic) -> bool:
    """Whether the documents have an open pull request."""
    return _open_pr(epic) is not None


def waiting(names: task_names.TaskNames, issue: int) -> dict[str, Any] | str | None:
    """The documents' open pull request of the epic ``issue``, for who only reads: ``{"url", "head", "ledger_only"}``,
    ``None`` when there is none, ``"unknown"`` when GitHub could not say. ``ledger_only``: it changes the ledger, and
    nothing else."""
    try:
        found = prs_of(names.epic_docs_branch(issue), ("url", "headRefOid", "files"), stdin=subprocess.DEVNULL)
        if not found:
            return None
        paths = [file["path"] for file in found[0]["files"]]
    except PrReadError, TypeError, KeyError:
        return "unknown"
    ledger = f"{names.epic_dir(issue)}/{LEDGER}"
    return {"url": found[0]["url"], "head": found[0]["headRefOid"], "ledger_only": paths == [ledger]}


def starting_point(epic: Epic, pull_request: bool | None = None) -> str:
    """The commit that a new directory of the documents starts from, fetched now: the branch of their open pull
    request, else the base. ``pull_request`` is whether there is one, when the caller read it already.

    Refused (exit 1) when, with none open, the branch of a pull request closed unmerged holds changes of the ledger:
    the base's ledger is older, and a directory made from it would open answered questions again without a word.
    """
    if pull_request is None:
        pull_request = has_pull_request(epic)
    if pull_request:
        return fetched(epic.main, epic.branch)
    commit = fetched(epic.main, epic.base)
    if f"{epic.documents}/{LEDGER}" in unmerged_paths(epic, commit):
        detail = (
            f"the branch {epic.branch} holds changes of the ledger that were never merged: its pull request was "
            f"closed. The ledger on {epic.base} is older, so nothing was read nor opened. Reopen the pull request, "
            f"or, when that work can go, delete the branch (git push origin --delete {epic.branch})."
        )
        raise Failure("the ledger's pull request was closed unmerged", detail, code=1)
    return commit


def _left(epic: Epic) -> str:
    """The commit of the documents' branch on the remote, fetched now; empty when there is no such branch."""
    heads = task_base.remote_heads(epic.main, [epic.branch])
    if isinstance(heads, str):
        raise Failure("the branch of the documents' pull request could not be read", heads)
    return fetched(epic.main, epic.branch) if heads else ""


def unmerged_paths(epic: Epic, commit: str) -> list[str]:
    """The paths where the documents' branch, with no open pull request, holds work that ``commit`` lacks: its pull
    request was closed unmerged. Empty when there is none."""
    left = _left(epic)
    found = _unmerged(epic, commit, left) if left else None
    return list(found["paths"]) if found else []


def is_open(epic: Epic) -> bool:
    """Whether the directory of the documents is there, made whole."""
    return _start(epic) is not None


def _start(epic: Epic) -> str | None:
    """The commit that the changes of the epic's directory are counted from; ``None`` when nothing is open there, or
    when its making stopped half-way."""
    # Its own `.git` file, read first: in a directory without one, git would work on the main checkout.
    if not (epic.work / ".git").is_file():
        return None
    result = _run(epic.work, "rev-parse", "--verify", "--quiet", START)
    if result.returncode not in (0, 1):
        raise Failure("git rev-parse failed", last_line(result))
    return result.stdout.strip() or None


def _make(epic: Epic, start: str) -> None:
    """Make the epic's directory at ``start``; what a failure leaves of it is removed."""
    if (epic.work / ".git").is_file():
        remove_worktree(epic.work)
    try:
        # Forced: a directory deleted by hand is still registered. Twice: git, killed while it made one, left its
        # registration locked.
        forced = ("--force", "--force")
        git(epic.main, "worktree", "add", "--quiet", *forced, "--detach", str(epic.work), start, hooks=False)
        git(epic.work, "update-ref", START, start)
    except Failure:
        remove_worktree(epic.work)
        raise


def changes(work: Path, start: str) -> list[str]:
    """The paths changed in the worktree ``work`` since the commit ``start``: committed, staged, edited or not tracked,
    both sides of a move."""
    changed = git_paths(work, "diff", "--name-only", "--no-renames", "-z", start)
    return sorted({*changed, *git_paths(work, "ls-files", "--others", "--exclude-standard", "-z")})


def open_documents(epic: Epic, start: str | None = None) -> dict[str, Any]:
    """The directory where the epic's documents are edited, made when it is not there. The caller holds
    :func:`locked`.

    An open directory was made for an epic, after the check of its label: it is not checked again. ``start`` is the
    commit to make it from, which the caller read, the issue checked; by default :func:`starting_point`.
    """
    status = "resumed" if is_open(epic) else "opened"
    if status == "opened":
        if start is None:
            require_epic(epic)
            start = starting_point(epic)
        _make(epic, start)
    directory = epic.work / epic.documents
    directory.mkdir(parents=True, exist_ok=True)
    return {"issue": epic.issue, "directory": str(directory), "status": status, "changes": changes(epic.work, START)}


# --------------------------------------------------------------------------- #
# push
# --------------------------------------------------------------------------- #


def _close(epic: Epic) -> str:
    """Remove the directory, once nothing in it is left to push; a line to add to the message when it stays."""
    error = remove_worktree(epic.work)
    if not epic.work.exists():
        return ""
    return f"\nThe directory {epic.work} could not be removed ({error}): remove it by hand."


def _commit(work: Path, start: str, message: str) -> str:
    """One commit, on ``start``, of all that changed in ``work``; ``start`` itself when nothing did."""
    git(work, "reset", "--quiet", "--soft", start)
    git(work, "add", "--all")
    if _run(work, "diff", "--cached", "--quiet").returncode != 0:
        git(work, "commit", "--quiet", "--message", message, hooks=False)
    return git(work, "rev-parse", "HEAD").strip()


def _refusal(work: Path, start: str, commit: str) -> dict[str, Any] | None:
    """The answer ``refused`` when ``commit`` touches a path outside ``docs/epics/``, or when git ignores a file there."""
    touched = git_paths(work, "diff", "--name-only", "--no-renames", "-z", start, commit)
    outside = [path for path in touched if not path.startswith(PLACE)]
    ignored = git_paths(work, "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", PLACE)
    if not outside and not ignored:
        return None
    git(work, "reset", "--quiet", start)  # not committed any more: undone as any change of a working tree is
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


def _conflict_file(work: Path) -> Path:
    return Path(git(work, "rev-parse", "--absolute-git-dir").strip()) / CONFLICT


def _unresolved(work: Path) -> dict[str, Any] | None:
    """The answer ``conflict`` again, while a path of the last conflict holds a marker."""
    file = _conflict_file(work)
    if not file.is_file():
        return None
    mine, *paths = file.read_text(encoding="utf-8").split("\0")
    left = [path for path in paths if (work / path).is_file() and _MARKER.search((work / path).read_bytes())]
    if left:
        return _conflict(left, mine)
    file.unlink()
    return None


def _put_over(work: Path, commit: str, target: str) -> dict[str, Any] | None:
    """Put the change of ``commit`` over ``target``, the new starting commit; the answer ``conflict`` when git cannot."""
    git(work, "reset", "--quiet", "--hard", target)
    picked = _run(work, "cherry-pick", "--no-commit", commit)
    paths = git_paths(work, "diff", "--name-only", "--diff-filter=U", "-z")
    if picked.returncode != 0 and not paths:
        git(work, "reset", "--quiet", "--hard", commit)
        raise Failure("the changes could not be put on the remote's latest", last_line(picked))
    git(work, "update-ref", START, target)
    if paths:
        git(work, "reset", "--quiet")  # no merge in progress: the markers stay in the files
        atomic_write(_conflict_file(work), "\0".join([commit, *paths]))
        return _conflict(paths, commit)
    return None


def _push(work: Path, commit: str, branch: str, *options: str, hooks: bool) -> tuple[str, str]:
    """Push ``commit`` to ``branch``: ``pushed``, ``moved`` (the branch has new commits) or ``refused`` (by the remote
    or by a ``pre-push`` hook), and the reason. Any other failure is a :class:`Failure`."""
    result = _run(work, "push", "--porcelain", *options, "origin", f"{commit}:refs/heads/{branch}", hooks=hooks)
    if result.returncode == 0:
        return "pushed", ""
    refs = [line for line in result.stdout.splitlines() if line.startswith("!\t")]
    if any("[rejected]" in line for line in refs):
        return "moved", refs[0]
    if result.returncode == 1:
        return "refused", (result.stderr or result.stdout).strip()
    raise Failure("git push failed", (result.stderr or result.stdout).strip() or f"exit {result.returncode}")


def _merged_heads(epic: Epic) -> list[str]:
    """The last commit of each merged pull request of the documents' branch, as GitHub keeps it."""
    args = ["pr", "list", "--head", epic.branch, "--state", "merged", "--json", "headRefOid"]
    result = run_gh(args, check=False, cwd=str(epic.main))
    try:
        if result.returncode == 0:
            return [pr["headRefOid"] for pr in json.loads(result.stdout)]
    except (ValueError, TypeError, KeyError) as exc:
        raise Failure("the documents' merged pull requests could not be read", repr(exc)) from None
    raise Failure("the documents' merged pull requests could not be read", last_line(result))


def _unmerged(epic: Epic, commit: str, left: str) -> dict[str, Any] | None:
    """The answer ``unmerged`` when the documents' branch, at ``left`` with no open pull request, holds work that
    ``commit``, on the base's latest, lacks."""
    # A read of the ledger asks with the directory closed: the main checkout holds the same objects.
    work = epic.work if (epic.work / ".git").is_file() else epic.main
    if left == _run(work, "rev-parse", "--verify", "--quiet", PUSHED).stdout.strip():
        return None  # this directory's own push, whose pull request could not be opened
    both = _run(work, "merge-tree", "--write-tree", commit, left)
    if both.returncode == 0 and both.stdout.strip() == git(work, "rev-parse", f"{commit}^{{tree}}").strip():
        return None
    # A squash or a rebase merged it as other commits: where those lines changed since, git sees two changes of them.
    if left in _merged_heads(epic):
        return None
    paths = git_paths(work, "diff", "--name-only", "--no-renames", "-z", f"{commit}...{left}")
    message = (
        f"Nothing was pushed: {epic.base} refused the push, and the branch {epic.branch}, which its pull request would "
        f"take, holds work that was never merged, in: {', '.join(paths)}\n"
        "Its pull request was closed, or the branch changed after its merge. Nothing of it was touched. When that work "
        f"can go, delete the branch (git push origin --delete {epic.branch}), then push again."
    )
    return {"status": "unmerged", "message": message, "branch": epic.branch, "paths": paths}


def _open_pull_request(epic: Epic, commit: str, left: str, message: str, reason: str) -> str:
    """Push ``commit`` to the documents' branch and open its pull request; the link.

    The branch, at ``left`` when there is one, holds nothing more (:func:`_unmerged`): it is replaced, if it has not
    moved since it was read.
    """
    lease = f"--force-with-lease=refs/heads/{epic.branch}:{left}"
    pushed, why = _push(epic.work, commit, epic.branch, lease, hooks=False)
    if pushed != "pushed":
        raise Failure("the push was refused, and so was the branch of its pull request", f"{reason}\n{why}")
    git(epic.work, "update-ref", PUSHED, commit)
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
    """Push what changed in the epic's directory, and remove it. The caller holds :func:`locked`."""
    work, start = epic.work, _start(epic)
    if start is None:
        detail = f"run first: python SPHarness/scripts/epic_docs.py open --issue {epic.issue}"
        raise Failure("nothing was opened for this issue", detail)
    conflict = _unresolved(work)
    if conflict is not None:
        return conflict
    commit = _commit(work, start, message)
    refusal = _refusal(work, start, commit)
    if refusal is not None:
        return refusal
    if commit == start:
        return {"status": "nothing", "message": "Nothing to push: no document changed." + _close(epic)}

    link, pr = _link(epic), _open_pr(epic)
    branch = epic.branch if pr else epic.base
    # Fetched before the push: once it is made, nothing that fails may hide it.
    base = fetched(epic.main, epic.base) if pr else ""
    for _ in range(TRIES):
        target = fetched(epic.main, branch)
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
        pushed, reason = _push(work, commit, branch, hooks=not pr)
        if pushed != "moved":
            break
    else:
        raise Failure("git push failed", f"{branch} moved {TRIES} times during the push: push again")

    # Read here, for GitHub may still list the files of before the push.
    changed = git_paths(work, "diff", "--name-only", "--no-renames", "-z", f"{base or target}...{commit}")
    if pushed == "refused" and pr:
        raise Failure(f"the push to the open pull request {pr['url']} was refused", reason)
    url = pr["url"] if pr else None
    if pushed == "refused":
        left = _left(epic)
        unmerged = _unmerged(epic, commit, left) if left else None
        if unmerged is not None:
            return unmerged
        url = _open_pull_request(epic, commit, left, message, reason)
    git(work, "update-ref", START, commit)  # all is pushed, should the directory stay
    if url is None:
        done = f"The documents are on {epic.base}: {link}"
        return {"status": "pushed", "message": done + _close(epic), "link": link}
    why = "added to the open pull request" if pr else f"{epic.base} refused the push, so they are in a pull request"
    waits = f"The documents are not on {epic.base} yet ({why}), and wait for its merge: {url}"
    ledger_only = changed == [f"{epic.documents}/{LEDGER}"]
    return {
        "status": "pull-request",
        "message": waits + _close(epic),
        "url": url,
        "head": commit,
        "ledger_only": ledger_only,
    }


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #


def _delete_branch(epic: Epic, head: str) -> str:
    """Remove the merged branch, unless it holds more than ``head``; a line to add to the message when it stays."""
    deleted = task_base.delete_remote_branch(epic.main, epic.branch, head, hooks=False)
    return f"\nIts branch {epic.branch} was not removed: {deleted}" if isinstance(deleted, str) else ""


def _still(verdict: dict[str, Any]) -> tuple[str, bool]:
    """Why a pull request is ``pending``, and whether the same command can go on by itself."""
    checks, detail = verdict["checks"], verdict["detail"]
    if checks["total"] == 0:
        return "No check has reported on the pull request. If the project runs none, only its link merges it.", False
    if not checks["pending"] and "mergeStateStatus BEHIND" in detail:
        why = "Its branch is behind the base: update it from its link. That makes a new last commit, which the yes"
        return f"{why} does not cover: ask the user again, with the new head.", False
    if not checks["pending"] and "mergeStateStatus BLOCKED" in detail:
        why = "Its checks passed and GitHub still holds it: it waits for an approval, or for a required check"
        return f"{why} that has not reported. Its link says which.", False
    return f"Not merged yet: {detail}. Run the same command again.", True


def merge_documents(epic: Epic, seen: str) -> dict[str, Any]:
    """Merge the documents' open pull request at ``seen``, the commit the user said yes to, once its checks are green."""
    pr = _open_pr(epic)
    if pr is None:
        message = f"Nothing to merge: the documents of #{epic.issue} have no open pull request."
        return {"status": "blocked", "message": message, "url": None}
    number, url, where = pr["pr_number"], pr["url"], str(epic.main)

    def answer(status: str, message: str, **more: Any) -> dict[str, Any]:
        return {"status": status, "message": f"{message}\n{url}", "url": url, **more}

    verdict, refused = pr_ready.evaluate(number, where, WAIT_S, local_check=False, expected=seen), ""
    if verdict["status"] == "ready" and verdict["head_sha"] == seen:
        result, after = pr_ready.merge(number, seen, where, local_check=False)
        if after is None:
            # What gh accepted may be a place in a merge queue: the pull request says whether it is merged.
            verdict = pr_ready.evaluate(number, where, 2 * pr_ready.POLL_S, local_check=False)
            if verdict["status"] == "error":
                detail = f"GitHub accepted the merge, and could not be read since: {verdict['detail']}. See {url}"
                raise Failure("the merge could not be checked", detail)
            if "merged" not in verdict["blockers"]:
                why = "GitHub took the merge and has not made it yet, as a merge queue does: it merges by itself."
                return answer("waiting", why, again=False)
        else:
            verdict, refused = after, last_line(result)
    if verdict["status"] == "error":
        raise Failure("the documents' pull request could not be read", verdict["detail"])
    if "merged" in verdict["blockers"]:
        done = f"The documents are on {epic.base}." + _delete_branch(epic, verdict["head_sha"])
        return answer("merged", done)
    if verdict["head_sha"] != seen:
        why = "Not merged: the pull request holds another commit than the one the user said yes to. Ask again."
        return answer("changed", why, head=verdict["head_sha"])
    if verdict["status"] == "pending":
        why, again = _still(verdict)
        return answer("waiting", why, again=again)
    return answer("blocked", f"Not merged: {'GitHub refused it: ' + refused if refused else verdict['detail']}.")


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

EXIT_CODES = {"refused": 1, "conflict": 1, "unmerged": 1, "changed": 1, "blocked": 1, "waiting": 4}


class Parser(argparse.ArgumentParser):
    """A parser whose error is a :class:`Failure`: for this script and the others whose errors are."""

    def error(self, message: str) -> NoReturn:
        raise Failure("bad arguments", message)


def answers(
    codes: Mapping[str, int] | None = None, *, ensure_ascii: bool = True
) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., int]]:
    """Make of a ``main`` that returns its JSON one that prints it, or its error, ``{"error", "detail"}``, and returns
    the exit code: the one of the JSON's ``status`` in ``codes``, else 0; that of a :class:`Failure`; 2 when git or ``gh`` could
    not be run, or the project's settings cannot be used. For the scripts whose errors are failures. ``ensure_ascii`` is
    that of :func:`output_json`."""

    def wrap(main: Callable[..., dict[str, Any]]) -> Callable[..., int]:
        @functools.wraps(main)
        def answered(argv: Sequence[str] | None = None) -> int:
            try:
                result = main(argv)
            except Failure as failure:
                output_json({"error": failure.error, "detail": failure.detail}, ensure_ascii=ensure_ascii)
                return failure.code
            except project_settings.SettingsError as exc:
                raise task_names.stop(exc) from None
            except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
                output_json(
                    {"error": "git or gh could not be run", "detail": str(exc) or repr(exc)}, ensure_ascii=ensure_ascii
                )
                return 2
            output_json(result, ensure_ascii=ensure_ascii)
            return (codes or {}).get(result.get("status", ""), 0)

        return answered

    return wrap


def _text(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("it is empty")
    return value


def _sha(value: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise argparse.ArgumentTypeError("it is not the full name of a commit")
    return value


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = Parser(description="Change the documents of an epic on the project's base branch.")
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
            verb.add_argument("--head", type=_sha, required=True, help="The commit that the user said yes to")
    return parser.parse_args(argv)


@answers(EXIT_CODES)
def main(argv: Sequence[str] | None = None) -> dict[str, Any]:
    args = _arguments(argv)
    names = task_names.require_names()
    main_dir = get_main_worktree()
    epic = Epic(args.issue, names, main_dir, task_base.require_setting(main_dir, names))
    if args.verb == "merge":
        return merge_documents(epic, args.head)
    with locked(epic):
        return open_documents(epic) if args.verb == "open" else push_documents(epic, args.message)


if __name__ == "__main__":
    sys.exit(main())
