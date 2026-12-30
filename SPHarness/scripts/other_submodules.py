"""The project's own submodules, all but ``SPHarness/``, which the finish never touches.

Git moves the commit that a project records for a submodule, not its folder, which
holds files that only this worktree has. So when a commit that the finish
(``finish_task.py``) would bring to a worktree changes any of them, in any way — its
version, its place, its address, a new one, one that goes —, the finish stops before
it does anything (:func:`changed`), and a conflict with the base says it too
(:func:`with_the_changes_of`). It names the work that their folders hold
(:func:`work_in`) and gives the commands that do it by hand (:func:`by_hand`).

They raise ``harness_submodule.GitError`` when git cannot answer.
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

import harness_submodule  # type: ignore[import-not-found]
from harness_submodule import answer  # type: ignore[import-not-found]

from utils import git_in  # type: ignore[import-not-found]


class Submodule(NamedTuple):
    """What a project says of a submodule: where it is, its commit, and the address of its repository."""

    path: str
    commit: str
    address: str


def recorded(tree: Path, commit: str | None = None, *, harness: bool = False) -> dict[str, Submodule]:
    """The submodules of ``tree`` by the names that ``.gitmodules`` gives them, in its index or in its ``commit``;
    ``SPHarness`` with ``harness`` only. A repository that this file does not name is none."""
    where = ("-f", ".gitmodules") if commit is None else ("--blob", f"{commit}:.gitmodules")
    # With `-z`, the name and the value on two lines: either may hold a space.
    declared = git_in(tree, "config", "-z", *where, "--get-regexp", r"^submodule\..*\.(path|url)$").stdout
    said = dict(entry.split("\n", 1) for entry in declared.split("\0") if "\n" in entry)
    names = {value: key[len("submodule.") : -len(".path")] for key, value in said.items() if key.endswith(".path")}
    listing = ("ls-files", "-s", "-z") if commit is None else ("ls-tree", "-r", "-z", "--full-tree", commit)
    found = {}
    for words, _, path in (entry.partition("\t") for entry in answer(tree, *listing).split("\0")):
        if not words.startswith(f"{harness_submodule.MODE} ") or path not in names:
            continue
        if harness or path != harness_submodule.NAME:
            name = names[path]
            # The index gives `<mode> <commit> <stage>`, a commit `<mode> commit <commit>`.
            at = words.split()[1 if commit is None else 2]
            found[name] = Submodule(path, at, said.get(f"submodule.{name}.url", ""))
    return found


def with_the_changes_of(tree: Path, head: str, base: str) -> dict[str, Submodule]:
    """What ``head`` records, with the changes that ``base`` made since ``head`` left it: what their merge should record,
    where git cannot make it alone. What ``head`` changed itself is no change of the base."""
    fork = recorded(tree, answer(tree, "merge-base", head, base).strip())
    tip, found = recorded(tree, base), recorded(tree, head)
    for name in {*fork, *tip}:
        if fork.get(name) != tip.get(name):
            found.pop(name, None)
            found.update({name: tip[name]} if name in tip else {})
    return found


def changed(tree: Path, there: Mapping[str, Submodule]) -> list[str]:
    """The folders of the submodules that ``tree`` does not record as they are ``there``, filled or not, sorted: where
    they are, and where they would be."""
    here = recorded(tree)
    names = [name for name in {*here, *there} if here.get(name) != there.get(name)]
    return sorted({side[name].path for side in (here, there) for name in names if name in side})


def work_in(inside: Path) -> list[str]:
    """The work that the folder ``inside`` of a filled submodule holds, and those of the submodules that it holds, a line
    for each: files not committed, and commits on no branch of its origin, with how to save them. A commit that the
    project records counts too: this may be the one place that has it."""
    found = harness_submodule.held(inside, (), files=True)
    lines = [] if found is None else [f"{inside} holds {found}"]
    for path in _filled(inside, harness=True).values():
        lines += work_in(inside / path)
    return lines


def filled_and_changed(tree: Path, there: Mapping[str, Submodule]) -> list[str]:
    """Those of :func:`changed` whose folders are filled in ``tree``."""
    here = recorded(tree)
    return [path for name, path in _filled(tree).items() if here[name] != there.get(name)]


def by_hand(tree: Path, there: Mapping[str, Submodule]) -> tuple[list[str], list[str]]:
    """What to run in ``tree`` before it is brought by hand to a commit that records what is ``there``, and after, for
    its filled submodules to be that.

    One that only changes version is updated in place. Any other one, and one whose own submodules do more than that, is
    made afresh: its folder and the copy of its repository that git keeps are deleted, for that copy goes on asking the
    former address, and git leaves there the folder of a submodule that is gone."""
    here, before = recorded(tree), _filled(tree)
    afresh = [
        path
        for name, path in before.items()
        if here[name] != there.get(name) and not _in_place(tree / path, here[name], there.get(name))
    ]
    places = set(before.values())
    after = [
        each.path for name, each in there.items() if here.get(name) != each and (name in before or each.path in places)
    ]
    first, last = [], []
    if afresh:
        copies = [answer(tree / path, "rev-parse", "--absolute-git-dir").strip() for path in afresh]
        first.append(f"rm -rf {shlex.join([*afresh, *copies])}")
    if after:
        last += [f"git submodule sync -- {shlex.join(after)}"] if afresh else []
        last.append(f"git submodule update --init --recursive -- {shlex.join(after)}")
    return first, last


def _filled(tree: Path, *, harness: bool = False) -> dict[str, str]:
    """The path of each submodule of ``tree`` that is filled, by its name."""
    known = recorded(tree, harness=harness)
    return {name: each.path for name, each in known.items() if (tree / each.path / ".git").exists()}


def _in_place(inside: Path, now: Submodule, then: Submodule | None) -> bool:
    """Whether git's own update brings the submodule ``inside`` from ``now`` to ``then``: only its commit changes, which
    its origin gives, and so for each one that it holds."""
    if then is None or (now.path, now.address) != (then.path, then.address) or not _has(inside, then.commit):
        return False
    here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
    return all(
        _in_place(inside / path, here[name], there.get(name)) for name, path in _filled(inside, harness=True).items()
    )


def _has(inside: Path, commit: str) -> bool:
    """Whether the submodule ``inside`` holds ``commit``, fetched when it does not."""
    there = ("cat-file", "-e", f"{commit}^{{commit}}")
    # The commit alone last: it may be on no branch any more.
    for fetch in (("fetch", "--quiet"), ("fetch", "--quiet", "origin", commit)):
        if git_in(inside, *there).returncode == 0:
            return True
        git_in(inside, *fetch)
    return bool(git_in(inside, *there).returncode == 0)
