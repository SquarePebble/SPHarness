"""The project's own submodules, all but ``SPHarness/``, which the finish never touches.

Git moves the commit that a project records for a submodule, not its folder, which
holds files that only this worktree has. So when a commit that the finish
(``finish_task.py``) would bring to a worktree changes any of them, in any way — its
version, its place, its address, a new one, one that goes —, the finish stops before
it does anything (:func:`changed`). It names the work that their folders hold
(:func:`work_in`) and gives the commands that do it by hand (:func:`by_hand`), unless a
version cannot be had. When the base also conflicts with the branch, or when it may not
be the right one, it says what the base did (:func:`done_by`), and gives no command: who
solves the conflict decides what the merge holds.

Git also leaves the folder at its former version after a merge by hand and in the main
checkout: :func:`left_behind` tells it, and :func:`to_recorded` what to run.

They raise ``harness_submodule.GitError`` when git cannot answer.
"""

from __future__ import annotations

import shlex
from collections.abc import Collection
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


class Lacking(NamedTuple):
    """A version of ``submodule``, one of the project or of the submodule ``holder``, that its copy could not fetch from
    ``asked``, the address that it has, which is a former one when the project's was corrected since."""

    holder: Path
    submodule: Submodule
    asked: str


class ByHand(NamedTuple):
    """What :func:`by_hand` gives: the commands to run ``first`` and ``last``; whether they update one ``in_place``; the
    versions that are ``lacking``, and then no command."""

    first: list[str]
    last: list[str]
    in_place: bool
    lacking: list[Lacking]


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
    # A name that goes, by the path where a new one comes: one folder, one line.
    came = {tip[name].path: name for name in tip.keys() - fork.keys()}
    replaced = {
        came[fork[name].path]: name for name in here.keys() & fork.keys() - tip.keys() if fork[name].path in came
    }
    for name in sorted({*fork, *tip}):
        was, now = fork.get(name), tip.get(name)
        if was == now or here.get(name) == now or name in replaced:
            continue
        if now is None:
            new = next((tip[other] for other, gone in replaced.items() if gone == name), None)
            found[name] = f"{fork[name].path}: " + (
                f"replaced by another submodule, at the version {new.commit[:10]} of {new.address}"
                if new
                else "removed"
            )
        elif was is None:
            found[name] = f"{now.path}: added, at the version {now.commit[:10]} of {now.address}"
        else:
            facts = [f"moved to {now.path}"] if now.path != was.path else []
            facts += [f"version {now.commit[:10]}, it was {was.commit[:10]}"] if now.commit != was.commit else []
            facts += [f"its repository is now {now.address}"] if now.address != was.address else []
            found[name] = f"{was.path}: {'; '.join(facts)}"
        if was and (now is None or now.path != was.path) and _files_at(tree, base, was.path):
            found[name] += "; plain files take its place: its folder must be out of the way before the merge"
    return found


def _files_at(tree: Path, commit: str, path: str) -> bool:
    """Whether ``commit`` has files at ``path``, where ``tree`` has a filled submodule."""
    there = answer(tree, "ls-tree", commit, "--", path)
    return bool(there) and not there.startswith(harness_submodule.MODE) and (tree / path / ".git").exists()


def changed(tree: Path, commit: str) -> dict[str, list[str]]:
    """The submodules that ``commit`` does not record as ``tree`` does, filled or not, by their names: the folder of
    each, and the one where it would be when it is another."""
    here, there = recorded(tree), recorded(tree, commit)
    names = sorted(name for name in {*here, *there} if here.get(name) != there.get(name))
    return {name: list(dict.fromkeys(side[name].path for side in (here, there) if name in side)) for name in names}


def work_in(inside: Path, *, versions: bool = True) -> list[str]:
    """The work that the folder ``inside`` of a filled submodule holds, and those of the submodules that it holds, a line
    for each: files not committed, and commits on no branch of its origin, with how to save them. A commit that the
    project records counts too: this may be the one place that has it. Without ``versions``, a submodule below at
    another version than the recorded one is no file to commit."""
    apart = () if versions else left_behind(inside, harness=True)
    found = harness_submodule.held(inside, (), files=True, apart=apart)
    lines = [] if found is None else [f"{inside} holds {found}"]
    for path in filled(inside, harness=True).values():
        lines += work_in(inside / path, versions=versions)
    return lines


def left_behind(tree: Path, *, harness: bool = False) -> dict[str, bool]:
    """The filled submodules of ``tree`` that are at another version than its index records, or that hold one that is, by
    their paths; whether it is the submodule itself. A setting may hide it from git's status, and ``git submodule
    status`` does not tell it of a submodule whose name is new there."""
    known, found = recorded(tree, harness=harness), {}
    for name, path in filled(tree, harness=harness).items():
        itself = answer(tree / path, "rev-parse", "HEAD").strip() != known[name].commit
        if itself or left_behind(tree / path, harness=True):
            found[path] = itself
    return found


def to_recorded(tree: Path, paths: Collection[str]) -> list[str]:
    """What to run in ``tree`` to bring its submodules at ``paths``, of :func:`left_behind`, to the versions that its
    index records. A copy goes on asking the address that it was made with: it is corrected first when that one does not
    give the version, and so for a submodule below, whose holder says the address."""
    known = {each.path: each for each in recorded(tree).values()}
    ways = [_in_place(tree, path, known[path], known[path]) for path in paths]
    lacking = [each for _, versions in ways for each in versions]
    where, commands = f"-- {shlex.join(paths)}", []
    if any(each.holder == tree for each in lacking):
        commands += [f"git submodule init {where}", f"git submodule sync {where}"]
    if any(each.holder != tree for each in lacking) or not all(same for same, _ in ways):
        commands += [f"git submodule update --init {where}", f"git submodule sync --recursive {where}"]
    return [*commands, f"git submodule update --init --recursive {where}"]


def filled(tree: Path, *, harness: bool = False) -> dict[str, str]:
    """The path of each submodule of ``tree`` that is filled, by its name."""
    known = recorded(tree, harness=harness)
    return {name: each.path for name, each in known.items() if (tree / each.path / ".git").exists()}


def by_hand(tree: Path, commit: str) -> ByHand:
    """What to run in ``tree`` before it is brought to ``commit`` by hand, and after, for its filled submodules to be
    what is recorded there.

    One that only changes version is updated in place. Any other one, and one whose own submodules do more than that, is
    made afresh: its folder and the copy of its repository that git keeps are deleted, for that copy goes on asking the
    former address, and git leaves there the folder of a submodule that is gone. One version that cannot be had is enough
    for no command at all: the update would fail once the base is merged, and what it holds cannot be read."""
    here, there, before = recorded(tree), recorded(tree, commit), filled(tree)
    ways = {
        path: _in_place(tree, path, here[name], there.get(name))
        for name, path in before.items()
        if here[name] != there.get(name)
    }
    lacking = [each for _, versions in ways.values() for each in versions]
    if lacking:
        return ByHand([], [], False, lacking)
    afresh = [path for path, (same, _) in ways.items() if not same]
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
    return ByHand(first, last, len(afresh) < len(ways), [])


def _in_place(holder: Path, path: str, now: Submodule, then: Submodule | None) -> tuple[bool, list[Lacking]]:
    """Whether git's own update brings the submodule at ``path`` of ``holder`` from ``now`` to ``then``: only its commit
    changes, and so for each one that it holds. And the versions that their origins do not give, asked only where the
    path and the address stay: any other one is cloned afresh."""
    if then is None or (now.path, now.address) != (then.path, then.address):
        return False, []
    inside = holder / path
    if not _has(inside, then.commit):
        # As the copy says it: `git remote get-url` would show what a setting puts in its place, such as a password.
        asked = git_in(inside, "config", "--get", "remote.origin.url").stdout.strip()
        return True, [Lacking(holder, then, asked)]
    here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
    below = [
        _in_place(inside, each, here[name], there.get(name)) for name, each in filled(inside, harness=True).items()
    ]
    return all(same for same, _ in below), [each for _, versions in below for each in versions]


def _has(inside: Path, commit: str) -> bool:
    """Whether the submodule ``inside`` holds ``commit``, fetched when it does not."""
    there = ("cat-file", "-e", f"{commit}^{{commit}}")
    # The commit alone last: it may be on no branch any more.
    for fetch in (("fetch", "--quiet"), ("fetch", "--quiet", "origin", commit)):
        if git_in(inside, *there).returncode == 0:
            return True
        git_in(inside, *fetch)
    return bool(git_in(inside, *there).returncode == 0)
