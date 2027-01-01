#!/usr/bin/env python3
"""The adoption of the harness, once ``adopt.py`` has started it: what the project already has, and the end, its merge.

The session of ``/sph-adopt`` runs it, on the main checkout (``SPHarness/docs/adoption.md``)::

    SPHarness/sph SPHarness/scripts/adoption.py inventory
    SPHarness/sph SPHarness/scripts/adoption.py finish --head <SHA> [--method <squash|rebase>]

**inventory** reads git and the settings, and changes nothing. JSON ``status`` and ``message``, what to do next. The
status is the first that holds:

- ``adopted``: the last commit holds the harness, on any branch but ``sph-adoption``. While that branch is still here,
  the message is the ``finish`` that ends the return;
- ``elsewhere``: the branch exists, and is not the current one, as in a rebase that stopped;
- ``not-started``: it holds no commit of the adoption;
- ``adopting``. The answer then also has:

  - ``instructions``: the files that instruct agents, each ``{path, lines, link}``, ``link`` being where a symbolic link
    leads, else ``null``;
  - ``claude``: the paths under ``.claude/`` that are not the harness's, ``settings.local.json`` left out;
  - ``same_text``: whether the two entry files are kept identical (``check_project.same_text``);
  - ``workflows``: the project's own;
  - ``uncovered``: what the setting ``paths`` gives no class, as the highest directories, or files, each
    ``{path, files}``;
  - ``cut_from``: the commit before the harness.

  They are read as they are now, what git ignores aside. A file that the adoption wrote, and that the project lacked at
  ``cut_from``, is not listed;
- ``error``: git or the settings cannot be read.

Exit 0 for ``adopting``, 2 for ``error``, 1 for the others.

**finish** merges the pull request of ``sph-adoption``, then brings the main checkout back. To run on the user's yes,
which holds for the commit ``--head``, the one they were shown. JSON ``status``, ``message``, ``url``, ``merged``:

- ``done``, exit 0: merged, and the main checkout is back;
- ``blocked``, exit 1: ``message`` says why. With ``merged`` true, the main checkout could not go back;
- ``changed``, exit 1: the pull request holds another commit, ``head``. Ask again;
- ``error``, exit 2: git or ``gh`` could not be read, or a bad argument;
- ``method``, exit 3: the repository does not allow this kind of merge, a merge commit without ``--method``. ``allowed``
  lists those that it does. Nothing is merged: ask;
- ``waiting``, exit 4: ``again`` true, run it again; false, it waits for a person.

It waits for the checks up to :data:`WAIT_S` seconds. It takes no number, for its right stays once the project is
adopted: it merges nothing but the open pull request of ``sph-adoption``, in this repository, to the project's base, while that branch is the
current one and the base on GitHub does not hold the harness. A merged one, whoever merged it, goes straight to the return,
as long as its base holds the harness: else it is the one of an adoption removed since, and counts as none.

**Back** means: the local base fast-forwarded and current, ``SPHarness/`` at the recorded commit, the agents rendered,
``sph-adoption`` deleted on GitHub, then here, last: until then, a run does what an earlier one left. A branch that holds
a commit that the pull request lacks is kept, and said. The base is fast-forwarded before the switch: the old one has no
harness, and a switch to it would take this script away.

A start that does not go through the launcher may be on a ``python`` older than the harness's minimum: the script then
goes on on the harness's own interpreter (``harness_env.py``). So it parses on any ``python3``, and imports the rest of the harness only on a recent
one.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NoReturn

import harness_env  # type: ignore[import-not-found]

if harness_env.too_old() is None:
    import adopt  # type: ignore[import-not-found]
    import check_project  # type: ignore[import-not-found]
    import harness_submodule  # type: ignore[import-not-found]
    import pr_ready  # type: ignore[import-not-found]
    import project_settings  # type: ignore[import-not-found]
    import skeletons  # type: ignore[import-not-found]
    import sync_project  # type: ignore[import-not-found]
    import targets  # type: ignore[import-not-found]
    import task_base  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    FAILURES = (project_settings.SettingsError, OSError, subprocess.SubprocessError)

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "SPHarness/sph SPHarness/scripts/adoption.py"
PAGE = "SPHarness/docs/adoption.md"
WAIT_S = 180
EXIT_CODES = {
    "adopting": 0,
    "done": 0,
    "adopted": 1,
    "elsewhere": 1,
    "not-started": 1,
    "blocked": 1,
    "changed": 1,
    "error": 2,
    "method": 3,
    "waiting": 4,
}

# The files that instruct agents: by their name, wherever they are, then by their place, a file or a directory.
INSTRUCTIONS = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
PLACES = (
    ".cursorrules",
    ".cursor/rules",
    ".windsurfrules",
    ".clinerules",
    ".github/copilot-instructions.md",
    ".github/instructions",
)
CLAUDE = ".claude/"
LOCAL_SETTINGS = ".claude/settings.local.json"
WORKFLOWS = ".github/workflows/"
# The kinds of merge, by the field of `gh repo view` that says whether the repository allows each.
METHODS = {"mergeCommitAllowed": "merge", "squashMergeAllowed": "squash", "rebaseMergeAllowed": "rebase"}


class Stop(Exception):
    """The run ends here, with this answer."""

    def __init__(self, status: str, message: str, **more: Any) -> None:
        super().__init__(message)
        self.answer = {"status": status, "message": message, **more}


def _git(root: Path, *args: str) -> str:
    """What git answers; :class:`Stop` when it fails."""
    result = utils.git_in(root, *args)
    if result.returncode != 0:
        raise Stop("error", f"git {args[0]} failed in {root}: {utils.last_line(result)}")
    return str(result.stdout)


def _holds_harness(root: Path, commit: str) -> bool:
    """Whether ``commit`` holds the harness, as a submodule or as files."""
    return _git(root, "ls-tree", commit, "--", harness_submodule.NAME) != ""


def _tip(root: Path) -> str | None:
    """The commit of the local branch of the adoption; ``None`` when there is none."""
    there = task_base.local_branch(root, adopt.BRANCH)
    if isinstance(there, str):
        raise Stop("error", there)
    return _git(root, "rev-parse", f"refs/heads/{adopt.BRANCH}").strip() if there else None


# --------------------------------------------------------------------------- #
# The inventory
# --------------------------------------------------------------------------- #


def _files(root: Path) -> list[str]:
    """Every file of the project, tracked or not, but those that git ignores: another submodule is one path."""
    listed = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
    return [path for path in sorted(set(listed)) if path and os.path.lexists(root / path)]


def _written(root: Path, cut_from: str) -> set[str]:
    """The files that the adoption wrote, and that the project lacked before it."""
    ours = {
        *sync_project.written_paths(sync_project.INSTALL),
        *skeletons.PLACES,
        *(name for name, _ in check_project.ENTRY_FILES),
    }
    return ours - set(_git(root, "ls-tree", "-r", "-z", "--name-only", cut_from).split("\0"))


def _is_instruction(path: str) -> bool:
    return path.rpartition("/")[2] in INSTRUCTIONS or any(
        path == place or path.startswith(f"{place}/") for place in PLACES
    )


def _instruction(root: Path, path: str) -> dict[str, Any]:
    link = os.readlink(root / path) if (root / path).is_symlink() else None
    try:
        lines = len((root / path).read_bytes().splitlines())
    except OSError:  # a link that leads nowhere, or to a directory
        lines = 0
    return {"path": path, "lines": lines, "link": link}


def _uncovered(root: Path, files: list[str]) -> list[dict[str, Any]]:
    """What the setting ``paths`` leaves with no class, by the highest directories that hold nothing else."""
    classes = targets.Classes(root)
    unknown = {path for path in files if classes.classify(path) == "unknown"}

    def above(path: str) -> list[str]:
        """The directories that hold ``path``, the highest first."""
        parts = path.split("/")
        return ["/".join(parts[:end]) + "/" for end in range(1, len(parts))]

    every = Counter(directory for path in files for directory in above(path))
    without = Counter(directory for path in unknown for directory in above(path))
    found = Counter(
        next((directory for directory in above(path) if every[directory] == without[directory]), path)
        for path in unknown
    )
    return [{"path": path, "files": count} for path, count in sorted(found.items())]


def inventory(root: Path) -> dict[str, Any]:
    branch, tip = utils.git_in(root, "branch", "--show-current").stdout.strip(), _tip(root)
    here = _holds_harness(root, "HEAD")
    if not branch and tip is not None:
        message = (
            "The current commit is on no branch, as in a rebase that stopped. End it, git rebase --continue once its "
            f"conflicts are resolved, or give it up, git rebase --abort. Then git switch {adopt.BRANCH} when it is not the "
            "current branch, and /sph-adopt again."
        )
        return {"status": "elsewhere", "message": message}
    if here and branch != adopt.BRANCH:
        if tip is None:
            message = "This project has the harness: there is no adoption to lead. Its principles are revised with /sph-principles."
        else:
            message = (
                f"This project has the harness, and the branch {adopt.BRANCH} is still here. To end the return of the "
                f"main checkout, run: {SCRIPT} finish --head {tip}"
            )
        return {"status": "adopted", "message": message}
    if tip is not None and branch != adopt.BRANCH:
        message = (
            f"The adoption is on the branch {adopt.BRANCH}, and the current one is {branch}. To go on with it: "
            f"git switch {adopt.BRANCH}, then /sph-adopt again."
        )
        return {"status": "elsewhere", "message": message}
    if not here:
        message = (
            f"No commit of an adoption is here. It starts in a terminal, at the root of the project: {adopt.COMMAND}"
        )
        return {"status": "not-started", "message": message}
    # The commit that added the harness, the last one when it was added twice.
    added = _git(
        root, "log", "--no-show-signature", "-1", "--format=%H", "--diff-filter=A", "--", harness_submodule.NAME
    ).strip()
    cut_from = _git(root, "rev-parse", f"{added}^").strip()
    files, written = _files(root), _written(root, cut_from)
    theirs = [path for path in files if path not in written]
    return {
        "status": "adopting",
        "message": f'The adoption goes on: {PAGE}, "Where the adoption stands".',
        "instructions": [_instruction(root, path) for path in theirs if _is_instruction(path)],
        "claude": [path for path in theirs if path.startswith(CLAUDE) and path != LOCAL_SETTINGS],
        "same_text": check_project.same_text(root),
        "workflows": [path for path in theirs if path.startswith(WORKFLOWS) and path.endswith((".yml", ".yaml"))],
        "uncovered": _uncovered(root, files),
        "cut_from": cut_from,
    }


# --------------------------------------------------------------------------- #
# The merge
# --------------------------------------------------------------------------- #


def _fetched(root: Path, base: str) -> str:
    """``base`` on GitHub, fetched now: its ref here."""
    ref = f"refs/remotes/origin/{base}"
    _git(root, "fetch", "--quiet", "--no-recurse-submodules", "origin", f"+refs/heads/{base}:{ref}")
    return ref


def _between(root: Path, start: str, end: str) -> list[str]:
    """The commits of ``end`` that ``start`` lacks, each by its short hash and its subject."""
    return _git(root, "log", "--no-show-signature", "--format=%h %s", f"{start}..{end}").splitlines()


def _ahead(root: Path, base: str, ref: str) -> list[str]:
    """The commits of the local ``base`` that ``ref`` lacks, each by its short hash and its subject."""
    if utils.git_in(root, "show-ref", "--verify", "--quiet", f"refs/heads/{base}").returncode != 0:
        return []
    return _between(root, ref, f"refs/heads/{base}")


def _shown(lines: Sequence[str]) -> str:
    return ", ".join(lines[:10]) + (", …" if len(lines) > 10 else "")


def _pull_requests(root: Path) -> list[dict[str, Any]]:
    """Those of the branch of the adoption, in this repository, the newest first."""
    fields = ("number", "url", "state", "baseRefName", "headRefOid")
    try:
        found: list[dict[str, Any]] = utils.prs_of(adopt.BRANCH, fields, "--state", "all", cwd=str(root))
    except utils.PrReadError as exc:
        raise Stop("error", f"the pull request of {adopt.BRANCH} could not be read: {exc}") from None
    return found


def _check_method(root: Path, method: str) -> None:
    """The repository allows this kind of merge; :class:`Stop` when it does not."""
    result = utils.run_gh(["repo", "view", "--json", ",".join(METHODS)], check=False, cwd=str(root))
    try:
        said = json.loads(result.stdout) if result.returncode == 0 else {}
        allowed = [name for key, name in METHODS.items() if said[key]]
    except (ValueError, TypeError, KeyError) as exc:
        why = utils.last_line(result) if result.returncode else repr(exc)
        raise Stop("error", f"the kinds of merge that the repository allows could not be read: {why}") from None
    if method in allowed:
        return
    kinds = {"merge": "a merge commit", "squash": "a squash", "rebase": "a rebase"}
    message = (
        f"Nothing is merged: the repository does not allow {kinds[method]}. It allows: "
        f"{', '.join(kinds[name] for name in allowed) or 'none'}."
    )
    if "merge" not in allowed:
        message += (
            " The finish of each later task makes a merge commit: until the repository allows them, in its settings on "
            "GitHub, no task can be finished."
        )
    raise Stop("method", message, allowed=allowed)


def _merge(root: Path, pr: dict[str, Any], head: str, method: str) -> dict[str, Any]:
    """Merge the open pull request ``pr`` at ``head`` once its checks are green: what GitHub then says of it."""
    current = _git(root, "branch", "--show-current").strip()
    if current != adopt.BRANCH:
        raise Stop(
            "blocked", f"Nothing is merged: the current branch is {current or 'none'}. Run: git switch {adopt.BRANCH}"
        )
    base = task_base.setting(root, task_names.names(main=root))
    ref = _fetched(root, base)
    if _holds_harness(root, ref):
        raise Stop("blocked", f"Nothing is merged: {base} already holds the harness, so the project is adopted.")
    ahead = _ahead(root, base, ref)
    if ahead:
        behind = _between(root, f"refs/heads/{base}", ref)
        way = "Push them, or move them to another branch."
        if behind:
            # GitHub would refuse a push, and how the two sides are brought together is the project's choice.
            way = (
                f"{base} on GitHub has {len(behind)} commit(s) that the local one lacks ({_shown(behind)}). Bring the two "
                f"sides together the way the project does, until GitHub has the commits of the local {base}, or move those "
                "to another branch."
            )
        raise Stop(
            "blocked",
            f"Nothing is merged: {len(ahead)} commit(s) of the local {base} are not on GitHub ({_shown(ahead)}), and the "
            f"main checkout could not go back to it. {way}",
        )
    _check_method(root, method)
    outcome, verdict, refused = pr_ready.merge_once_green(
        pr["number"], head, str(root), WAIT_S, method=method, base=base
    )
    if outcome == "unchecked":
        why = (
            f"GitHub accepted the merge, and could not be read since: {verdict['detail']}. Run the same command again."
        )
        raise Stop("error", why)
    if outcome == "error":
        raise Stop("error", f"the pull request could not be read: {verdict['detail']}. Run the same command again.")
    if outcome == "queued":
        why = "GitHub took the merge and has not made it yet, as a merge queue does. Run the same command again."
        raise Stop("waiting", why, again=True)
    if outcome == "merged":
        return verdict
    if outcome == "changed":
        why = "Nothing is merged: the pull request holds another commit than the one the user said yes to. Ask again."
        raise Stop("changed", why, head=verdict["head_sha"])
    if outcome == "pending":
        why, again = pr_ready.still(verdict)
        raise Stop("waiting", why, again=again)
    lines = [f"Nothing is merged: {'GitHub refused it: ' + refused if refused else verdict['detail']}."]
    lines += [f"- {check['name']}: {check['link']}" for check in verdict["failed"]]
    if verdict["local"]["uncommitted"]:
        lines.append(f"Not committed: {_shown(verdict['local']['uncommitted'])}")
    raise Stop("blocked", "\n".join(lines))


# --------------------------------------------------------------------------- #
# The return
# --------------------------------------------------------------------------- #


def _not_back(why: str) -> Stop:
    return Stop("blocked", f"The adoption is merged, and the main checkout could not go back: {why}.")


def _to_base(root: Path, base: str, ref: str) -> None:
    """The local ``base`` is at ``ref``, and it is the current branch."""
    ahead = _ahead(root, base, ref)
    if ahead:
        raise _not_back(f"{len(ahead)} commit(s) of the local {base} are not on GitHub ({_shown(ahead)})")
    current = _git(root, "branch", "--show-current").strip()
    if current == base:
        moved = utils.git_in(root, "merge", "--quiet", "--ff-only", ref)
    else:
        work = _git(root, "status", "--porcelain").splitlines()
        if work:
            raise _not_back(
                f"it holds local work ({_shown([line.strip() for line in work])}): commit it, or put it aside"
            )
        # The base first: a switch to the old one would take the harness, and this script, away.
        moved = utils.git_in(
            root, "fetch", "--quiet", "--no-recurse-submodules", "origin", f"refs/heads/{base}:refs/heads/{base}"
        )
        if moved.returncode == 0:
            moved = utils.git_in(root, "switch", "--quiet", base)
    if moved.returncode == 0 and utils.git_in(root, "config", f"branch.{base}.merge").returncode != 0:
        # A base that was never checked out here: the fetch made it, and it follows nothing.
        # Written as such: a clone of one branch keeps no other, and git refuses to follow it by its own command.
        for key, value in (("remote", "origin"), ("merge", f"refs/heads/{base}")):
            _git(root, "config", f"branch.{base}.{key}", value)
    if moved.returncode != 0:
        raise _not_back(utils.last_line(moved))


def _held(root: Path, commit: str, head: str) -> bool:
    """Whether the pull request, whose last commit is ``head``, holds ``commit``: each may still be on GitHub alone."""
    for each in (commit, head):
        if utils.git_in(root, "cat-file", "-e", f"{each}^{{commit}}").returncode != 0:
            _git(root, "fetch", "--quiet", "--no-recurse-submodules", "origin", each)
    return utils.git_in(root, "merge-base", "--is-ancestor", commit, head).returncode == 0


def _drop_branch(root: Path, head: str) -> list[str]:
    """Delete the branch of the adoption, on GitHub, then here; what is said of it, deleted or kept."""
    kept, gone = [], []
    heads = task_base.remote_heads(root, [adopt.BRANCH])
    if isinstance(heads, str):
        raise _not_back(heads)
    there = heads.get(adopt.BRANCH)
    if there is not None and not _held(root, there, head):
        kept.append(f"The branch {adopt.BRANCH} on GitHub is kept: it holds commits that the pull request lacks.")
    elif there is not None:
        # The project's hooks check what is pushed, and nothing is.
        deleted = task_base.delete_remote_branch(root, adopt.BRANCH, there, hooks=False)
        if isinstance(deleted, str):
            raise _not_back(f"the branch {adopt.BRANCH} could not be deleted on GitHub: {deleted}")
        gone += ["on GitHub"] if deleted else []
    tip = _tip(root)
    if tip is not None and not _held(root, tip, head):
        kept.append(f"The local branch {adopt.BRANCH} is kept: it holds commits that the pull request lacks.")
    elif tip is not None:
        deleted = utils.git_in(root, "branch", "--quiet", "-D", adopt.BRANCH)
        if deleted.returncode != 0:
            first = "was deleted on GitHub, and " if gone else ""
            raise _not_back(f"the branch {adopt.BRANCH} {first}could not be deleted here: {utils.last_line(deleted)}")
        gone.append("here")
    if gone:
        where = " and ".join(gone)
        kept.insert(0, f"The branch {adopt.BRANCH} was deleted {where}: the merged pull request holds all of it.")
    return kept


def _back(root: Path, base: str, head: str) -> dict[str, Any]:
    """The main checkout is ready for a first task, on ``base``; ``head`` is the last commit of the merged pull
    request."""
    ref = _fetched(root, base)
    if not _holds_harness(root, ref):
        raise _not_back(f"{base} on GitHub does not show the merge yet. Run the same command again")
    _to_base(root, base, ref)
    updated = harness_submodule.update(root)
    if updated is not None and not updated.done:
        raise _not_back(updated.text)
    unrendered = utils.render_agents(root)
    if unrendered is not None:
        raise _not_back(f"the agents could not be rendered ({unrendered})")
    said = _drop_branch(root, head)
    message = f"The adoption is merged into {base}, and the main checkout is back on it, ready for a first task."
    return {"status": "done", "message": "\n".join([message, *said])}


def _finish(root: Path, head: str, method: str, known: dict[str, Any]) -> dict[str, Any]:
    if _tip(root) is None:
        raise Stop("blocked", f"There is nothing to finish: no branch {adopt.BRANCH} is here.")
    prs = _pull_requests(root)
    opened = next((pr for pr in prs if pr["state"] == "OPEN"), None)
    pr = opened or next((pr for pr in prs if pr["state"] == "MERGED"), None)
    if pr is not None and opened is None and not _holds_harness(root, _fetched(root, pr["baseRefName"])):
        pr = None
    if pr is None:
        message = f'Nothing is merged: {adopt.BRANCH} has no open pull request. {PAGE}, "The pull request", opens it.'
        raise Stop("blocked", message)
    known.update(url=pr["url"], merged=opened is None)
    base, last = pr["baseRefName"], pr["headRefOid"]
    if opened is not None:
        verdict = _merge(root, pr, head, method)
        known["merged"], base, last = True, verdict["base"], verdict["head_sha"]
    return _back(root, base, last)


def finish(root: Path, head: str, method: str) -> dict[str, Any]:
    known: dict[str, Any] = {"url": None, "merged": False}
    try:
        answer = _finish(root, head, method, known)
    except (*FAILURES, Stop) as exc:
        answer = _failed(exc)
    return {**answer, **known}


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def _failed(exc: BaseException) -> dict[str, Any]:
    """The answer of a run that ``exc`` ended."""
    if isinstance(exc, Stop):
        return exc.answer
    what = "bad project settings" if isinstance(exc, project_settings.SettingsError) else "a command could not be run"
    return {"status": "error", "message": f"{what}: {exc}"}


def _print(answer: dict[str, Any]) -> int:
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return EXIT_CODES[answer["status"]]


class _Parser(argparse.ArgumentParser):
    """A bad argument is refused in the form of every answer."""

    def error(self, message: str) -> NoReturn:
        answer = {"status": "error", "message": f"bad arguments: {message}", "url": None, "merged": False}
        raise SystemExit(_print(answer))


def _sha(value: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", value) is None:
        raise argparse.ArgumentTypeError("it is not the full name of a commit")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    missing = harness_env.reach_minimum()
    if missing is not None:
        return _print({"status": "error", "message": f"this Python is too old, and {missing}"})
    parser = _Parser(description="Lead the adoption of the harness to its end: what the project has, then the merge.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    what = "Say where the adoption stands, and what the project already has. Changes nothing."
    verbs.add_parser("inventory", help=what, description=what)
    what = "Merge the pull request of the adoption, on the user's yes, then bring the main checkout back."
    verb = verbs.add_parser("finish", help=what, description=what)
    verb.add_argument("--head", type=_sha, required=True, help="the commit that the user said yes to")
    verb.add_argument(
        "--method", choices=("squash", "rebase"), default="merge", help="the kind of merge, by default a merge commit"
    )
    args = parser.parse_args(argv)
    if args.verb == "finish":
        return _print(finish(project_settings.main_checkout_of(REPO_ROOT) or REPO_ROOT, args.head, args.method))
    try:
        return _print(inventory(REPO_ROOT))
    except (*FAILURES, Stop) as exc:
        answer = _failed(exc)
        return _print({**answer, "message": f"{answer['message']}. Correct the cause, then run /sph-adopt again."})


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
