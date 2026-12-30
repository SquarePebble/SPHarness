#!/usr/bin/env python3
"""What a tree's ``SPHarness/`` is, a plain directory or a git submodule, and what a submodule calls for.

A project may hold the harness as a submodule, its own repository at the same
place. Git then treats it apart: a merge moves the commit that the project
records, not the files; the project's status shows the files changed inside,
and a commit made there until the project records it, but never a stash; and
the removal of a worktree deletes them. The scripts of the pipeline ask this
module.

The index says which case it is: ``SPHarness`` recorded with the mode of a
submodule. It answers even when the directory is empty.

- :func:`is_submodule`, :func:`recorded` and :func:`checked_out`: which case,
  and which commit is recorded, and is there;
- :func:`unpublished`: the commits that only this tree holds, and
  :func:`describe`, the words for them;
- :func:`update`: bring the files to the recorded commit, in the main
  checkout, also over what a plain directory left there;
- :func:`others_held` and :func:`others_follow`: the project's other submodules,
  which a move of the worktree leaves behind too;
- :func:`off_record`: what to do when another commit is checked out;
- :func:`fetches_alone`: what to do when a fetch of the project also fetches
  the submodule, and fails with it;
- :func:`answer`: git, asked in a directory, whose failure is an error.

As a command, for ``worktree-setup.sh``, which reads its first line::

    python SPHarness/scripts/harness_submodule.py recorded <tree> [<commit>]
    python SPHarness/scripts/harness_submodule.py empty <tree>

``recorded`` answers ``yes`` when ``SPHarness`` is a submodule in the index of
``tree``, or in its ``commit``, else ``no``. ``empty`` removes what Python alone
wrote in ``<tree>/SPHarness`` and answers ``emptied``, also when nothing is
there; with any other file, it removes nothing and answers ``held``, then those
files, one path a line. Exit 0 with an answer; 2, the reason on stderr, when it
cannot answer.

Standard library only, with its siblings: a package that is missing can neither
stop the command nor start it again.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import shlex
import shutil
import sys
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import NamedTuple

from utils import git_in, last_line  # type: ignore[import-not-found]

NAME = "SPHarness"
COMMAND = f"git submodule update --init {NAME}"
# Git fills no directory that still holds something: COMMAND alone fails there.
REPLACE = f"rm -rf {NAME} && {COMMAND}"
# How many of the files that stop it are named.
_NAMED = 3
# The mode of a submodule, in an index and in a commit.
_MODE = "160000"


class GitError(Exception):
    """Git could not answer: what the tree holds is not known."""


class Update(NamedTuple):
    """What :func:`update` did, for the user; ``done`` is false when the files were left as they were."""

    done: bool
    text: str


def answer(directory: Path, *args: str, what: str = "", env: dict[str, str] | None = None) -> str:
    """The output of ``git -C <directory> <args>``, with ``env`` over the environment; raises :class:`GitError` when it
    fails, its message led by ``what``."""
    result = git_in(directory, *args, env=env)
    if result.returncode != 0:
        lead = f"{what}: " if what else ""
        raise GitError(f"{lead}git {args[0]} failed in {directory}: {last_line(result)}")
    return result.stdout


def recorded(tree: Path, commit: str | None = None) -> str | None:
    """The commit that the project ``tree`` records for ``SPHarness``, in its index or in its ``commit``; ``None`` when
    it is a directory there. Raises :class:`GitError`."""
    command = ("ls-files", "-s") if commit is None else ("ls-tree", commit)
    for line in answer(tree, *command, "--", NAME).splitlines():
        entry, _, path = line.partition("\t")
        if path == NAME and entry.startswith(f"{_MODE} "):
            # The index gives `<mode> <commit> <stage>`, a commit `<mode> commit <commit>`.
            return entry.split()[1 if commit is None else 2]
    return None


def is_submodule(tree: Path) -> bool:
    """Whether the index of ``tree`` records a submodule; false when git cannot say it."""
    try:
        return recorded(tree) is not None
    except GitError, OSError:
        return False


def is_empty(tree: Path) -> bool:
    """Whether the submodule of ``tree`` holds nothing: git, asked there, would answer for the project around it."""
    return not (tree / NAME / ".git").exists()


def _unfilled(tree: Path) -> bool:
    """Whether the submodule of ``tree`` holds its ``.git`` and nothing else: git stopped between its clone and its
    checkout."""
    return os.listdir(tree / NAME) == [".git"]


def checked_out(tree: Path) -> str | None:
    """The commit that is checked out in the submodule of ``tree``; ``None`` when it is empty. Raises
    :class:`GitError`."""
    return None if is_empty(tree) else answer(tree / NAME, "rev-parse", "HEAD").strip()


def _ever_recorded(tree: Path, path: str = NAME) -> set[str]:
    """Every commit that the history of the project ``tree`` records for the submodule at ``path``."""
    changes = answer(tree, "log", "--full-history", "--raw", "--no-abbrev", "--format=", "--", f":(literal){path}")
    # `:<old mode> <new mode> <old commit> <new commit> <status>`, then the path.
    entries = [line.partition("\t")[0].split() for line in changes.splitlines() if line.startswith(":")]
    return {entry[3] for entry in entries if entry[1] == _MODE}


def _commits(inside: Path, wanted: str | None, known: Collection[str]) -> dict[str, str | None]:
    """The commits of the submodule ``inside`` that no branch of its origin holds, as far as its local copy knows: its
    ``HEAD``, its branches, its stashes and ``wanted``, less the ones of ``known`` and what precedes them. The subject of
    each by its hash, the newest first; ``None`` for a ``wanted`` that is not here."""
    # The reference of the stashes holds the last one only.
    tips = ["HEAD", "--branches", *answer(inside, "stash", "list", "--format=%H").split()]
    absent: dict[str, str | None] = {}
    if wanted is not None and wanted not in known:
        if git_in(inside, "cat-file", "-e", f"{wanted}^{{commit}}").returncode == 0:
            tips.append(wanted)
        else:
            absent = {wanted: None}
    # `--ignore-missing`: a known commit that is not here precedes none that is.
    less = ["--remotes=origin", *known]
    listed = answer(inside, "rev-list", "--pretty=oneline", "--ignore-missing", *tips, "--not", *less)
    lines = (line.partition(" ") for line in listed.splitlines())
    return {**absent, **{commit: subject for commit, _, subject in lines}}


def _checked_commits(inside: Path, wanted: str | None, known: Collection[str]) -> dict[str, str | None]:
    """:func:`_commits`, again after a fetch of the origin when it finds one: it may have been pushed from elsewhere. A
    fetch that fails keeps the first answer."""
    found = _commits(inside, wanted, known)
    # Every branch: the copy may follow one alone, as a shallow one does.
    every = "+refs/heads/*:refs/remotes/origin/*"
    if found and git_in(inside, "fetch", "--quiet", "--no-recurse-submodules", "origin", every).returncode == 0:
        found = _commits(inside, wanted, known)
    return found


def unpublished(tree: Path, *, head: str, base: str | None) -> dict[str, str | None]:
    """The commits of the submodule of ``tree`` that are on no branch of its origin, the subject of each by its hash,
    ``None`` for one that is not here; empty for a directory.

    The ones made inside, stashes included, and the one that the project's commit ``head`` records. The commit that
    the project's commit ``base`` already records, and those before it, never count: a branch of the harness can be
    squashed and deleted after a project took a commit of it.

    The local copy answers; its origin is fetched only when it finds such a commit. Raises :class:`GitError`.
    """
    if recorded(tree) is None:
        return {}
    wanted = recorded(tree, head)
    left = recorded(tree, base) if base is not None else None
    if is_empty(tree):
        # Nothing was made in an empty directory, and it cannot tell where the recorded commit is.
        return {} if wanted is None or wanted == left else {wanted: None}
    return _checked_commits(tree / NAME, wanted, [left] if left is not None else [])


def describe(tree: Path, count: int) -> str:
    """The commits that :func:`unpublished` counted in ``tree``, in words."""
    if is_empty(tree):
        return f"{NAME}/, which is empty: whether a branch of its origin has the commit to record is not known"
    return f"{count} commit(s) inside {NAME}/ that are on no branch of its origin"


def update(tree: Path, known: Collection[str] = ()) -> Update | None:
    """Bring the submodule of ``tree`` to the commit that its index records.

    ``None`` when there is nothing to do: a directory, or the right commit. It is left as it is when it holds work:
    files not committed, or commits on no branch of its origin. A commit that the project's history recorded is no such
    work, nor is what precedes it: an earlier update that failed may have left it there. Nor are those of ``known``,
    recorded by a commit that the project has just left.

    A merge that replaces a plain directory by the submodule leaves the files that git does not track, and git then
    fills nothing: the caches of Python are removed first, and anything else is left, with all there is.

    A fill that stopped before its checkout is finished: the files that are not there are no work, and git is forced,
    since it writes none when its ``HEAD`` is already at the recorded commit. Never raises.
    """
    where = tree / NAME
    try:
        wanted = recorded(tree)
        there = checked_out(tree) if wanted is not None else None
        unfilled = there is not None and _unfilled(tree)
        if wanted == there and not unfilled:
            return None
        held = _held(where, {*_ever_recorded(tree), *known}, unfilled=unfilled) if there is not None else None
    except (GitError, OSError) as exc:
        return Update(False, f"{where} could not be read ({exc}); run: {COMMAND}")
    if held is not None:
        return Update(False, f"{where} was left as it is: it holds {held}, then run: {COMMAND}")
    if there is None and where.is_dir():
        try:
            others = empty(where)
        except OSError as exc:
            stopped = f"could not be emptied ({exc})"
        else:
            more = f" and {len(others) - _NAMED} more" if len(others) > _NAMED else ""
            stopped = f"was left as it is: it holds {', '.join(others[:_NAMED])}{more}" if others else None
        if stopped is not None:
            return Update(False, f"{where} {stopped}: move out what you want to keep, then run in {tree}: {REPLACE}")
    result = git_in(tree, "submodule", "update", "--init", *(["--force"] if unfilled else []), NAME)
    if result.returncode != 0:
        why = last_line(result)
        return Update(
            False, f"{where} could not be brought to the commit that the project records ({why}); run: {COMMAND}"
        )
    return Update(True, f"{where} brought to {str(wanted)[:10]}, the commit that the project records.")


def _unreadable(error: OSError) -> None:
    raise error


def empty(where: Path) -> list[str]:
    """Remove what Python alone wrote in the directory ``where``, the ``.pyc`` files of its ``__pycache__`` directories,
    then every directory, all empty by then. The other files, when there is any, with nothing removed. Raises
    ``OSError``."""
    caches: list[Path] = []
    directories: list[Path] = []
    others: list[str] = []
    for root, below, files in os.walk(where, topdown=False, onerror=_unreadable):
        parent = Path(root)
        # A link to a directory is listed with the directories, and is not followed.
        links = [name for name in below if (parent / name).is_symlink()]
        directories += [parent / name for name in below if name not in links]
        for path in (parent / name for name in [*files, *links]):
            if parent.name == "__pycache__" and path.suffix == ".pyc":
                caches.append(path)
            else:
                others.append(str(path.relative_to(where)))
    if others:
        return sorted(others)
    for path in caches:
        path.unlink()
    for directory in directories:
        directory.rmdir()
    return []


def _held(inside: Path, known: Collection[str], *, unfilled: bool) -> str | None:
    """The work that the submodule ``inside`` holds, with how to save it; ``None`` when it holds none. The commits of
    ``known``, and those before them, are no work. ``unfilled``: it
    has no file yet, and git would call them all deleted."""
    files = 0 if unfilled else len(answer(inside, "status", "--porcelain").splitlines())
    commits = len(_checked_commits(inside, None, known))
    parts = [
        *([f"{files} file(s) not committed"] if files else []),
        *([f"{commits} commit(s) that are on no branch of its origin"] if commits else []),
    ]
    save = [
        *(["commit or drop the files"] if files else []),
        *(["push the commits to a branch of its origin"] if commits else []),
    ]
    return f"{' and '.join(parts)}: {' and '.join(save)} first" if parts else None


class _Other(NamedTuple):
    """One of the project's other submodules, as the index or a commit has it."""

    path: str
    commit: str


def _others(tree: Path, commit: str | None = None) -> dict[str, _Other]:
    """The project's submodules but ``SPHarness/``, by the name that ``.gitmodules`` gives them, in the index of ``tree``
    or in its ``commit``. A repository that this file does not name is none. Raises :class:`GitError`."""
    where = ("-f", ".gitmodules") if commit is None else ("--blob", f"{commit}:.gitmodules")
    # With `-z`, the name and the value on two lines: either may hold a space.
    declared = git_in(tree, "config", "-z", *where, "--get-regexp", r"^submodule\..*\.path$").stdout
    keys = {path: key for key, _, path in (entry.partition("\n") for entry in declared.split("\0")) if key}
    listing = ("ls-files", "-s", "-z") if commit is None else ("ls-tree", "-r", "-z", "--full-tree", commit)
    found = {}
    for words, _, path in (entry.partition("\t") for entry in answer(tree, *listing).split("\0")):
        if words.startswith(f"{_MODE} ") and path in keys and path != NAME:
            name = keys[path].removeprefix("submodule.").removesuffix(".path")
            found[name] = _Other(path, words.split()[1 if commit is None else 2])
    return found


def others_filled(tree: Path) -> dict[str, str]:
    """The project's other submodules that are filled in ``tree``: the path of each, by its name. Raises
    :class:`GitError`."""
    return {name: other.path for name, other in _others(tree).items() if (tree / other.path / ".git").exists()}


def others_command(paths: Collection[str]) -> str:
    """What brings the submodules ``paths`` to the commits that the project records."""
    return f"git submodule update --init --recursive -- {shlex.join(paths)}"


def others_held(tree: Path, commit: str) -> str | None:
    """Why the project's other submodules cannot follow a move of ``tree`` to ``commit``: the first one that would move,
    or go, and that holds work, files not committed or commits on no branch of its origin. ``None`` when none does. A
    commit that the project records, there or here, is no work. To be asked before the move. Raises :class:`GitError`."""
    here, there = _others(tree), _others(tree, commit)
    for name, path in others_filled(tree).items():
        inside, after = tree / path, there.get(name)
        if after is not None and after == (path, answer(inside, "rev-parse", "HEAD").strip()):
            continue
        known = {*_ever_recorded(tree, path), here[name].commit, *([after.commit] if after is not None else [])}
        held = _held(inside, known, unfilled=False)
        if held is not None:
            return f"{inside} was left as it is: it holds {held}"
    return None


def others_follow(tree: Path, before: Mapping[str, str], filled: Collection[str]) -> str | None:
    """After a move of ``tree`` that :func:`others_held` let through: bring its other submodules to what its index
    records, as ``worktree-setup.sh`` does; ``None``, or why it could not. Those of ``before``, filled then
    (:func:`others_filled`), that are not there any more are removed: git leaves their directory, which would be taken
    for a repository of the project's own. Those named in ``filled`` are filled. Raises :class:`GitError`."""
    now = _others(tree)
    for name, path in before.items():
        gone = name not in now or now[name].path != path
        if gone and not answer(tree, "ls-files", "--", f":(literal){path}"):
            try:
                shutil.rmtree(tree / path)
            except OSError as exc:
                return f"{tree / path}, which the project no longer records, could not be removed: {exc}"
            with contextlib.suppress(OSError):  # until one that holds something
                os.removedirs((tree / path).parent)
    behind = []
    for path, commit in (now[name] for name in filled if name in now):
        inside = tree / path
        if not (inside / ".git").exists():
            behind.append(path)
        elif answer(inside, "rev-parse", "HEAD").strip() != commit:
            behind.append(path)
            refused = _taken(inside, commit)
            if refused is not None:
                return refused
    if not behind:
        return None
    done = git_in(tree, "submodule", "--quiet", "init", "--", *behind)
    if done.returncode == 0:
        done = git_in(tree, "submodule", "--quiet", "update", "--recursive", "--", *behind)
    return None if done.returncode == 0 else f"{', '.join(behind)}: {last_line(done)}; run: {others_command(behind)}"


def _taken(inside: Path, commit: str) -> str | None:
    """Check ``commit`` out in the submodule ``inside``: git's own update replaces, without a word, an ignored file that
    the new version tracks, and this refuses it. ``None``, or why it could not; a commit that cannot be downloaded is
    left to that update, which says it."""
    wanted = f"{commit}^{{commit}}"
    for fetch in (("fetch", "--quiet"), ("fetch", "--quiet", "origin", commit)):
        if git_in(inside, "cat-file", "-e", wanted).returncode != 0:
            git_in(inside, *fetch)
    if git_in(inside, "cat-file", "-e", wanted).returncode != 0:
        return None
    taken = git_in(inside, "checkout", "--quiet", "--detach", "--no-overwrite-ignore", commit)
    return None if taken.returncode == 0 else f"{inside} could not be brought to {commit[:10]}: {last_line(taken)}"


def off_record(tree: Path) -> str | None:
    """What to do about a submodule that is not at the commit that the index of ``tree`` records; ``None`` when there
    is nothing to do. The index, not the last commit: a task that moves the harness stages it first. Raises
    :class:`GitError`."""
    wanted = recorded(tree)
    there = checked_out(tree) if wanted is not None else None
    if wanted == there:
        return None
    if there is None:
        return f"run: {COMMAND}"
    return f"run: {COMMAND}, or git add {NAME} when this task moves the harness"


def fetch_key(tree: Path) -> str:
    """The setting of ``.gitmodules`` that says whether a fetch of the project ``tree`` also fetches its submodule."""
    declared = git_in(tree, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$").stdout.splitlines()
    paths = dict(reversed(line.rsplit(" ", 1)) for line in declared)
    return f"{paths.get(NAME, f'submodule.{NAME}.path').removesuffix('.path')}.fetchRecurseSubmodules"


def fetches_alone(tree: Path) -> str | None:
    """What to do when a fetch of the project ``tree`` also fetches its submodule, git's default; ``None`` when there is
    nothing to do. Such a fetch fails when the submodule's origin does not answer, though the project's does.

    One line of ``.gitmodules`` settles it for every fetch, of a script or by hand; a fetch that asks for the
    submodules still takes them.
    """
    key = fetch_key(tree)
    value = git_in(tree, "config", "-f", ".gitmodules", "--type=bool", "--get", key)
    if value.stdout.strip() == "false":
        return None
    return f"run: git config -f .gitmodules {shlex.quote(key)} false, then git add .gitmodules"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="What SPHarness/ is in a tree, and what a plain directory left there.")
    commands = parser.add_subparsers(dest="command", required=True)
    asked = commands.add_parser("recorded", help="yes when SPHarness is a submodule there, else no")
    asked.add_argument("tree", type=Path)
    asked.add_argument("commit", nargs="?", default=None, help="the commit to read, by default the index")
    emptied = commands.add_parser("empty", help="remove what Python alone wrote there, unless something else is there")
    emptied.add_argument("tree", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "recorded":
            print("no" if recorded(args.tree, args.commit) is None else "yes")
            return 0
        where = args.tree / NAME
        others = empty(where) if where.is_dir() else []
    except (GitError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("\n".join(["held", *others]) if others else "emptied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
