"""The project's own submodules, all but ``SPHarness/``, when a script moves a tree to another commit.

Git moves the commit that a project records for a submodule, not its folder: after a
merge, a filled one holds the former version. The finish (``finish_task.py``), which
merges a base into a worktree and may undo it, brings along those that only change
version, and those that they hold.

It moves no folder. When a commit removes, renames or replaces a filled submodule, at
any depth, git leaves its folder there, with files that only this worktree has: the
finish stops before it touches anything (:func:`displaced`), and says what to run by
hand (:func:`to_fill`), and what work would be lost (:func:`work_in`).

:func:`held` is asked before a move, and :func:`follow` makes it. They raise
``harness_submodule.GitError`` when git cannot answer. A submodule is known by the
name that ``.gitmodules`` gives it, which outlives a change of its place. One that is
not filled stays empty.
"""

from __future__ import annotations

import shlex
from collections.abc import Collection
from pathlib import Path
from typing import NamedTuple

import harness_submodule  # type: ignore[import-not-found]
from harness_submodule import answer  # type: ignore[import-not-found]

from utils import git_in, last_line  # type: ignore[import-not-found]


class Submodule(NamedTuple):
    """Where a project has a submodule, and the commit that it records for it."""

    path: str
    commit: str


def recorded(tree: Path, commit: str | None = None) -> dict[str, Submodule]:
    """The submodules of ``tree`` by their names, in its index or in its ``commit``. A repository that ``.gitmodules``
    does not name is none."""
    where = ("-f", ".gitmodules") if commit is None else ("--blob", f"{commit}:.gitmodules")
    # With `-z`, the name and the value on two lines: either may hold a space.
    declared = git_in(tree, "config", "-z", *where, "--get-regexp", r"^submodule\..*\.path$").stdout
    keys = {path: key for key, _, path in (entry.partition("\n") for entry in declared.split("\0")) if key}
    listing = ("ls-files", "-s", "-z") if commit is None else ("ls-tree", "-r", "-z", "--full-tree", commit)
    found = {}
    for words, _, path in (entry.partition("\t") for entry in answer(tree, *listing).split("\0")):
        if words.startswith(f"{harness_submodule.MODE} ") and path in keys and path != harness_submodule.NAME:
            name = keys[path].removeprefix("submodule.").removesuffix(".path")
            # The index gives `<mode> <commit> <stage>`, a commit `<mode> commit <commit>`.
            found[name] = Submodule(path, words.split()[1 if commit is None else 2])
    return found


def filled(tree: Path) -> dict[str, str]:
    """The path of each submodule of ``tree`` that is filled, by its name."""
    return {name: each.path for name, each in recorded(tree).items() if _is_filled(tree / each.path)}


def displaced(tree: Path, commit: str) -> list[str]:
    """The folders of the filled submodules of ``tree``, and of those that they hold, that ``commit`` gives no place, or
    another one: removed, renamed, or replaced by another submodule or by plain files."""
    there = recorded(tree, commit)
    found = []
    for name, path in filled(tree).items():
        if name not in there or there[name].path != path:
            found.append(path)
        elif _has(tree / path, there[name].commit):
            found += [f"{path}/{beneath}" for beneath in displaced(tree / path, there[name].commit)]
    return found


def to_fill(tree: Path, commit: str) -> str | None:
    """The command that brings the submodules of ``tree`` to what ``commit`` records, once ``tree`` is at it: those that
    are filled now, wherever they are then, and those that take their places; ``None`` when there is none."""
    before = filled(tree)
    wanted = [
        each.path for name, each in recorded(tree, commit).items() if name in before or each.path in before.values()
    ]
    return f"git submodule update --init --recursive -- {shlex.join(wanted)}" if wanted else None


def work_in(inside: Path) -> str | None:
    """The work that would go with the folder ``inside`` of a filled submodule: files not committed, and commits on no
    branch of an origin, its own or one of the submodules that it holds; with how to save it. A commit that the project
    records counts too: this may be the one place that has it."""
    found = harness_submodule.held(inside, (), files=True)
    if found is not None:
        return f"{inside} holds {found}"
    beneath = (work_in(inside / path) for path in filled(inside).values())
    return next((each for each in beneath if each is not None), None)


def held(tree: Path, commit: str, *, files: bool) -> str | None:
    """Why the submodules of ``tree`` cannot follow it to ``commit``: the first one, at any depth, that would change
    version and holds work, commits on no branch of its origin or, with ``files``, files not committed; whose version
    cannot be had; or that has no place there (:func:`displaced`). ``None`` when they all can."""
    here, there = recorded(tree), recorded(tree, commit)
    for name, path in filled(tree).items():
        inside, after = tree / path, there.get(name)
        if after is None or after.path != path:
            return f"{inside} has no place in {commit[:10]}: move it away first"
        if _commit_of(inside) != after.commit:
            if not _has(inside, after.commit):
                return f"{inside}: its origin does not give {after.commit[:10]}, the commit to bring it to"
            found = _work(tree, path, {here[name].commit, after.commit}, files=files)
            if found is not None:
                return found
        found = held(inside, after.commit, files=files)
        if found is not None:
            return found
    return None


def follow(tree: Path) -> str | None:
    """Check each filled submodule of ``tree`` out at the commit that its index records, then those that it holds;
    ``None``, or why one could not. :func:`held` was asked before ``tree`` moved."""
    for path, commit in recorded(tree).values():
        inside = tree / path
        if not _is_filled(inside):
            continue
        if _commit_of(inside) != commit:
            # Git's own update of submodules replaces, without a word, an ignored file that the new version tracks: this
            # refuses it.
            done = git_in(inside, "checkout", "--quiet", "--detach", "--no-overwrite-ignore", commit)
            if done.returncode != 0:
                return f"{inside} could not be brought to {commit[:10]}: {last_line(done)}"
        why = follow(inside)
        if why is not None:
            return why
    return None


def _is_filled(inside: Path) -> bool:
    return (inside / ".git").exists()


def _commit_of(inside: Path) -> str:
    return str(answer(inside, "rev-parse", "HEAD").strip())


def _work(tree: Path, path: str, known: Collection[str], *, files: bool) -> str | None:
    """The work that the submodule of ``tree`` at ``path`` holds, in words; the commits of ``known`` are none, nor is
    what the history of ``tree`` records."""
    inside = tree / path
    recorded_once = harness_submodule.ever_recorded(tree, path)
    found = harness_submodule.held(inside, {*recorded_once, *known}, files=files)
    return None if found is None else f"{inside} holds {found}"


def _has(inside: Path, commit: str) -> bool:
    """Whether the submodule ``inside`` holds ``commit``, fetched when it does not."""
    there = ("cat-file", "-e", f"{commit}^{{commit}}")
    # The commit alone last: it may be on no branch any more.
    for fetch in (("fetch", "--quiet"), ("fetch", "--quiet", "origin", commit)):
        if git_in(inside, *there).returncode == 0:
            return True
        git_in(inside, *fetch)
    return bool(git_in(inside, *there).returncode == 0)
