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

Git also leaves the folder as it was after a merge by hand and in the main checkout:
:func:`behind` tells it, and :func:`to_recorded` what to run.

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


class Lacking(NamedTuple):
    """A version of ``submodule``, one of the project or of the submodule ``holder``, that its copy could not fetch from
    ``asked``, the address that it has. ``address`` is the one that is recorded, as git reads it: another one when the
    copy asks a former address."""

    holder: Path
    submodule: Submodule
    asked: str
    address: str


class Behind(NamedTuple):
    """A submodule recorded at ``path`` whose files are not what is recorded: they are in ``folder``, another one when it
    moved. ``itself``, or only one that it holds, is at another version. ``afresh``: the folder is a former place, or
    the copy of another submodule, and nothing brings it in line but a new one."""

    path: str
    folder: str
    itself: bool
    afresh: bool


class Bring(NamedTuple):
    """What :func:`to_recorded` gives: the ``commands``; whether they start with an ``rm``, and update a folder
    ``in_place``; the versions that are ``lacking``, and then no ``rm``: the commands are for once they can be had."""

    commands: list[str]
    deletes: bool
    in_place: bool
    lacking: list[Lacking]


class _Way(NamedTuple):
    """How a filled submodule gets to a version: whether git's own update does it, ``in_place``; the versions that are
    ``lacking``; the folders of those that it holds and that the version has not there, ``gone``; whether its copy asks
    a ``former`` address."""

    in_place: bool
    lacking: list[Lacking]
    gone: list[Path]
    former: bool = False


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
        name: came[fork[name].path] for name in here.keys() & fork.keys() - tip.keys() if fork[name].path in came
    }
    for name in sorted({*fork, *tip}):
        was, now = fork.get(name), tip.get(name)
        if was == now or here.get(name) == now or name in replaced.values():
            continue
        if name in replaced:
            new = tip[replaced[name]]
            found[name] = (
                f"{new.path}: replaced by another submodule, at the version {new.commit[:10]} of {new.address}"
            )
        elif now is None:
            found[name] = f"{fork[name].path}: removed"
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
    apart = () if versions else _left_behind(inside)
    found = harness_submodule.held(inside, (), files=True, apart=apart)
    lines = [] if found is None else [f"{inside} holds {found}"]
    for path in filled(inside, harness=True).values():
        lines += work_in(inside / path, versions=versions)
    return lines


def _left_behind(inside: Path) -> list[str]:
    """The paths of the filled submodules that the submodule ``inside`` holds and that are at another version than it
    records, or hold one that is."""
    known = recorded(inside, harness=True)
    return [
        path
        for name, path in filled(inside, harness=True).items()
        if _head(inside / path) != known[name].commit or _left_behind(inside / path)
    ]


def _head(inside: Path) -> str:
    return str(answer(inside, "rev-parse", "HEAD").strip())


def in_conflict(tree: Path) -> list[str]:
    """The paths of the submodules of ``tree`` that a merge left in conflict: none of its sides is recorded."""
    unmerged = {entry.partition("\t")[2] for entry in answer(tree, "ls-files", "-u", "-z").split("\0")}
    return [each.path for each in recorded(tree).values() if each.path in unmerged]


def behind(tree: Path) -> list[Behind]:
    """The submodules of ``tree`` whose folder git left as it was when what its index records changed; without those in
    conflict, nor an empty one, which is the project's to fill. A setting may hide them from git's status, and ``git
    submodule status`` does not tell one whose name is new there."""
    copies = _git_dir(tree) / "modules"
    conflicts, found = in_conflict(tree), []
    for name, each in recorded(tree).items():
        inside = tree / each.path
        if each.path in conflicts:
            continue
        if (inside / ".git").exists():
            itself, copy = _head(inside) != each.commit, _git_dir(inside)
            another = itself and copy != copies / name and copy.is_relative_to(copies)
            if itself or _left_behind(inside):
                found.append(Behind(each.path, each.path, itself, another))
        elif (copies / name / "config").is_file():
            # The copy still says where its files are.
            said = git_in(tree, "config", "-f", str(copies / name / "config"), "--get", "core.worktree").stdout.strip()
            former = (copies / name / said).resolve()
            if said and (former / ".git").exists() and former.is_relative_to(tree.resolve()):
                found.append(Behind(each.path, str(former.relative_to(tree.resolve())), True, True))
    return found


def _git_dir(tree: Path) -> Path:
    return Path(answer(tree, "rev-parse", "--absolute-git-dir").strip()).resolve()


def to_recorded(tree: Path, left: list[Behind]) -> Bring:
    """What to run in ``tree`` to bring all the submodules ``left``, of :func:`behind`, to what its index records, at
    once: one may take the place of another.

    A copy goes on asking the address that it was made with: it is corrected first, and so for a submodule below, whose
    holder says the address once it is updated. Git leaves the folder of one that is gone or moved: it is deleted first,
    with its copy, but only when every version can be had."""
    known = {each.path: each for each in recorded(tree).values()}
    ways = {each: _way(tree, each.folder, known[each.path], known[each.path], corrected=True) for each in left}
    lacking = [each for way in ways.values() for each in way.lacking]
    old = [
        folder
        for each, way in ways.items()
        for folder in ([tree / each.folder] if each.afresh else way.gone)
        if not lacking
    ]
    where, commands = f"-- {shlex.join(each.path for each in left)}", []
    if old:
        commands.append(_delete(tree, old))
    if lacking or any(each.afresh or way.former for each, way in ways.items()):
        commands += [f"git submodule init {where}", f"git submodule sync {where}"]
    if lacking or not all(each.afresh or way.in_place for each, way in ways.items()):
        commands += [f"git submodule update --init {where}", f"git submodule sync --recursive {where}"]
    commands.append(f"git submodule update --init --recursive {where}")
    return Bring(commands, bool(old), not all(each.afresh for each in left), lacking)


def _delete(tree: Path, folders: list[Path]) -> str:
    """The command that deletes the ``folders`` of submodules below ``tree``, and the copies of their repositories."""
    paths = [*(str(each.relative_to(tree)) for each in folders), *(str(_git_dir(each)) for each in folders)]
    return f"rm -rf {shlex.join(dict.fromkeys(paths))}"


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
        path: _way(tree, path, here[name], there.get(name))
        for name, path in before.items()
        if here[name] != there.get(name)
    }
    lacking = [each for way in ways.values() for each in way.lacking]
    if lacking:
        return ByHand([], [], False, lacking)
    afresh = [path for path, way in ways.items() if not way.in_place]
    places = set(before.values())
    after = [
        each.path for name, each in there.items() if here.get(name) != each and (name in before or each.path in places)
    ]
    first, last = [], []
    if afresh:
        first.append(_delete(tree, [tree / path for path in afresh]))
    if after:
        last += [f"git submodule sync -- {shlex.join(after)}"] if afresh else []
        last.append(f"git submodule update --init --recursive -- {shlex.join(after)}")
    return ByHand(first, last, len(afresh) < len(ways), [])


def _way(holder: Path, path: str, now: Submodule, then: Submodule | None, *, corrected: bool = False) -> _Way:
    """How the filled submodule at ``path`` of ``holder`` gets from ``now`` to ``then``. Git's own update does it when
    only its commit changes, and so for each one that it holds. Its origin is asked for that commit only where the path
    and the address stay: any other one is cloned. ``corrected``: the recorded address is asked too, when the copy has
    another one."""
    inside = holder / path
    if then is None or now.path != then.path:
        return _Way(False, [], [inside])
    if now.address != then.address:
        return _Way(False, [], [])
    # As the copy says it: `git remote get-url` would show what a setting puts in its place, such as a password.
    asked, address, former = _origin(inside), _as_git_reads(holder, then.address), False
    if not _has(inside, then.commit):
        former = corrected and address != asked
        if not former or not _has(inside, then.commit, address):
            return _Way(True, [Lacking(holder, then, asked, address)], [], former)
    here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
    below = [
        _way(inside, each, here[name], there.get(name), corrected=corrected)
        for name, each in filled(inside, harness=True).items()
    ]
    return _Way(
        all(way.in_place and not way.former for way in below),
        [each for way in below for each in way.lacking],
        [each for way in below for each in way.gone],
        former,
    )


def _origin(inside: Path) -> str:
    return git_in(inside, "config", "--get", "remote.origin.url").stdout.strip().rstrip("/")


def _as_git_reads(holder: Path, address: str) -> str:
    """The ``address`` of a submodule of ``holder``: one that starts with ``./`` or ``../`` is read from the origin of
    ``holder``."""
    if not address.startswith(("./", "../")):
        return address.rstrip("/")
    base, sep = _origin(holder) or str(holder), "/"
    while address.startswith(("./", "../")):
        if address.startswith("../"):
            # `host:repository` has no other separator.
            sep = "/" if "/" in base else ":"
            base = base.rpartition(sep)[0]
        address = address.partition("/")[2]
    return f"{base}{sep}{address}".rstrip("/")


def _has(inside: Path, commit: str, address: str = "origin") -> bool:
    """Whether the submodule ``inside`` holds ``commit``, fetched from ``address`` when it does not."""
    there = ("cat-file", "-e", f"{commit}^{{commit}}")
    # The commit alone last: it may be on no branch any more, and a server may give the tips of branches only.
    first = ("fetch", "--quiet", *([] if address == "origin" else [address]))
    for fetch in (first, ("fetch", "--quiet", address, commit)):
        if git_in(inside, *there).returncode == 0:
            return True
        git_in(inside, *fetch)
    return bool(git_in(inside, *there).returncode == 0)
