"""The project's own submodules, all but ``SPHarness/``, which the finish never touches.

Git moves the commit that a project records for a submodule, not its folder, which
holds files that only this worktree has. So when a commit that the finish
(``finish_task.py``) would bring to a worktree changes any of them, in any way — its
version, its place, its address, a new one, one that goes —, the finish stops before
it does anything (:func:`changed`). It names the work that their folders hold
(:func:`work_in`) and gives the commands that do it by hand (:func:`by_hand`). When the
base also conflicts with the branch, it says what the base did (:func:`done_by`), and
gives no command: who solves the conflict decides what the merge holds.

They raise ``harness_submodule.GitError`` when git cannot answer.
"""

from __future__ import annotations

import shlex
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


def done_by(tree: Path, head: str, base: str) -> dict[str, str]:
    """What ``base`` did to the submodules since ``head`` left it, in words, by their names; without what ``tree`` has
    already. Facts, for a conflict: what the merge will hold is not known, nor what to run for it."""
    fork = recorded(tree, answer(tree, "merge-base", head, base).strip())
    tip, here, found = recorded(tree, base), recorded(tree), {}
    for name in sorted({*fork, *tip}):
        was, now = fork.get(name), tip.get(name)
        if was == now or here.get(name) == now:
            continue
        if now is None:
            found[name] = f"{fork[name].path}: removed"
        elif was is None:
            found[name] = f"{now.path}: added, at the version {now.commit[:10]} of {now.address}"
        else:
            facts = [f"moved to {now.path}"] if now.path != was.path else []
            facts += [f"version {now.commit[:10]}, it was {was.commit[:10]}"] if now.commit != was.commit else []
            facts += [f"its repository is now {now.address}"] if now.address != was.address else []
            found[name] = f"{was.path}: {'; '.join(facts)}"
    return found


def changed(tree: Path, commit: str) -> dict[str, list[str]]:
    """The submodules that ``commit`` does not record as ``tree`` does, filled or not, by their names: the folder of
    each, and the one where it would be when it is another."""
    here, there = recorded(tree), recorded(tree, commit)
    names = sorted(name for name in {*here, *there} if here.get(name) != there.get(name))
    return {name: list(dict.fromkeys(side[name].path for side in (here, there) if name in side)) for name in names}


def work_in(inside: Path) -> list[str]:
    """The work that the folder ``inside`` of a filled submodule holds, and those of the submodules that it holds, a line
    for each: files not committed, and commits on no branch of its origin, with how to save them. A commit that the
    project records counts too: this may be the one place that has it."""
    found = harness_submodule.held(inside, (), files=True)
    lines = [] if found is None else [f"{inside} holds {found}"]
    for path in filled(inside, harness=True).values():
        lines += work_in(inside / path)
    return lines


def filled(tree: Path, *, harness: bool = False) -> dict[str, str]:
    """The path of each submodule of ``tree`` that is filled, by its name."""
    known = recorded(tree, harness=harness)
    return {name: each.path for name, each in known.items() if (tree / each.path / ".git").exists()}


def by_hand(tree: Path, commit: str) -> tuple[list[str], list[str]]:
    """What to run in ``tree`` before it is brought to ``commit`` by hand, and after, for its filled submodules to be
    what is recorded there.

    One that only changes version is updated in place. Any other one, and one whose own submodules do more than that, is
    made afresh: its folder and the copy of its repository that git keeps are deleted, for that copy goes on asking the
    former address, and git leaves there the folder of a submodule that is gone."""
    here, there, before = recorded(tree), recorded(tree, commit), filled(tree)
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


def _in_place(inside: Path, now: Submodule, then: Submodule | None) -> bool:
    """Whether git's own update brings the submodule ``inside`` from ``now`` to ``then``: only its commit changes, which
    its origin gives, and so for each one that it holds."""
    if then is None or (now.path, now.address) != (then.path, then.address) or not _has(inside, then.commit):
        return False
    here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
    return all(
        _in_place(inside / path, here[name], there.get(name)) for name, path in filled(inside, harness=True).items()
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
