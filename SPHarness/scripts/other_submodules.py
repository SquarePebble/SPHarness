"""The project's own submodules, all but ``SPHarness/``, which the finish never touches.

Git moves the commit that a project records for a submodule, not its folder, which
holds files that only this worktree has. So when a commit that the finish
(``finish_task.py``) would bring to a worktree changes any of them, in any way — its
version, its place, its address, a new one, one that goes —, the finish stops before
it does anything (:func:`changed`). It names the work that their folders hold
(:func:`work_in`). It gives the commands (:func:`by_hand`) when each one keeps its place,
and so do those that it holds: a new version, or a new address. For one that moves, goes
or is replaced, no command is right in every layout: the finish says what happens
(:func:`done_by`), and the user decides. It does the same when the base conflicts with
the branch, or may not be the right one.

Git also leaves the folder as it was after a merge by hand and in the main checkout:
:func:`behind` tells it, and :func:`to_run` what to run, in the same cases only.

They raise ``harness_submodule.GitError`` when git cannot answer.
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import NamedTuple

import harness_submodule  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
from harness_submodule import answer  # type: ignore[import-not-found]

from utils import git_in, last_line  # type: ignore[import-not-found]


class Submodule(NamedTuple):
    """What a project says of a submodule: where it is, its commit, and the address of its repository."""

    path: str
    commit: str
    address: str


class Lacking(NamedTuple):
    """A version of a submodule, in its folder ``inside``, that no address of ``asked`` could give: the one that its copy
    has, the recorded one, or both."""

    inside: Path
    commit: str
    asked: list[str]


class Way(NamedTuple):
    """How a filled submodule that keeps its place gets to a version: what is ``lacking``; the ``moves``, each folder to
    check out at another commit, the outer ones first; whether an address is to be ``corrected``, its own or one below;
    the folders of those below that do not keep their place, ``displaced``."""

    lacking: list[Lacking]
    moves: list[tuple[Path, str]] = []
    corrected: bool = False
    displaced: list[Path] = []


class Behind(NamedTuple):
    """A submodule whose files are not what is recorded, and ``why``: at another ``"version"``, itself; one ``"below"``
    is; it ``"moved"`` from ``folder`` to ``path``; ``"replaced"``, the folder is the one of another submodule;
    ``"misled"``, its repository serves another folder; ``"gone"``, with no ``path``, nothing records the folder any
    more. ``way`` is ``None`` when no command is given for it."""

    path: str | None
    folder: str
    why: str
    way: Way | None = None


class Run(NamedTuple):
    """What to run to bring submodules to what is recorded: the ``commands``, and whether one stops on an ignored file
    that it would replace, ``guarded``. No command when some versions are ``lacking``, for an update would fail, nor
    with ``facts``, when one of the submodules does not keep its place; ``displaced`` names those that others hold."""

    commands: list[str]
    guarded: bool
    lacking: list[Lacking]
    facts: bool
    displaced: list[Path]


def recorded(tree: Path, commit: str | None = None, *, harness: bool = False) -> dict[str, Submodule]:
    """The submodules of ``tree`` by the names that ``.gitmodules`` gives them, in its index or in its ``commit``;
    ``SPHarness`` with ``harness`` only. A repository that this file does not name is none."""
    where = ("-f", ".gitmodules") if commit is None else ("--blob", f"{commit}:.gitmodules")
    # With `-z`, the name and the value on two lines: either may hold a space.
    declared = git_in(tree, "config", "-z", *where, "--get-regexp", r"^submodule\..*\.(path|url)$")
    # 1: it says none, or is not there. Else git cannot read it, as in the middle of a conflict.
    if commit is None and declared.returncode not in (0, 1):
        raise harness_submodule.GitError(f"git cannot read .gitmodules in {tree}: {last_line(declared)}")
    said = dict(entry.split("\n", 1) for entry in declared.stdout.split("\0") if "\n" in entry)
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
    tip, found = recorded(tree, base), {}
    try:
        here = recorded(tree)
    except harness_submodule.GitError:  # its .gitmodules is in conflict: what the base did is known all the same
        here = recorded(tree, head)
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
    """Whether ``commit`` has files at ``path``, where ``tree`` has a filled submodule, or one in the place of a folder
    above it."""
    if not (tree / path / ".git").exists():
        return False
    above = [answer(tree, "ls-tree", commit, "--", str(each)) for each in Path(path).parents if each.name]
    there = answer(tree, "ls-tree", commit, "--", path)
    in_place = bool(there) and not there.startswith(harness_submodule.MODE)
    return in_place or any(each and not each.startswith("040000") for each in above)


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
    another version than the recorded one is no file to commit.

    Git answers for the folder that the repository serves: once a submodule that moved is filled at its new place, nothing
    tells what its former folder holds, nor what those below hold."""
    # The folders are compared, not their names: some volumes ignore the letter case.
    if not project_settings.same_file(_serves(inside), inside):
        return [
            f"every file that you added or changed in {inside}, and in the submodules below it: git can no longer tell "
            "which, for its repository now serves another folder"
        ]
    apart = () if versions else _left_behind(inside)
    found = harness_submodule.held(inside, (), files=True, apart=apart)
    lines = [] if found is None else [f"{inside} holds {found}"]
    for path in filled(inside, harness=True).values():
        lines += work_in(inside / path, versions=versions)
    return lines


def _serves(folder: Path) -> Path:
    """The folder that the repository of ``folder`` serves: another one, when it was given to it since."""
    return Path(answer(folder, "rev-parse", "--show-toplevel").removesuffix("\n"))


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


def behind(tree: Path, *, gone: bool = False) -> list[Behind]:
    """The submodules of ``tree`` whose folder git left as it was when what its index records changed; without those in
    conflict, nor an empty one, which is the project's to fill. A setting may hide them from git's status, and ``git
    submodule status`` does not tell one whose name is new there. With ``gone``, the folders of those that are no longer
    there too, which are untracked files to git."""
    copies = _git_dir(tree) / "modules"
    conflicts, found = in_conflict(tree), []
    for name, each in recorded(tree).items():
        inside = tree / each.path
        if each.path in conflicts:
            continue
        if (inside / ".git").exists():
            misled = _misled(inside)
            found += [Behind(str(one.relative_to(tree)), str(one.relative_to(tree)), "misled") for one in misled]
            itself = _head(inside) != each.commit
            if itself and _another(tree, name, inside):
                found.append(Behind(each.path, each.path, "replaced"))
            elif inside not in misled and (itself or _left_behind(inside)):
                way = None if misled else _way(inside, tree, each, _origin(tree), None)
                found.append(Behind(each.path, each.path, "version" if itself else "below", way))
        elif (copies / name / "config").is_file():
            # The copy still says where its files are.
            said = git_in(tree, "config", "-f", str(copies / name / "config"), "--get", "core.worktree").stdout.strip()
            former = (copies / name / said).resolve()
            # Another submodule may be there since, filled.
            if said and _copy_of(former) == copies / name and former.is_relative_to(tree.resolve()):
                found.append(Behind(each.path, str(former.relative_to(tree.resolve())), "moved"))
    if gone:
        known = {each.folder for each in found}
        folders = [str(each.relative_to(tree)) for holder in _at_version(tree) for each in _gone_from(holder)]
        found += [Behind(None, each, "gone") for each in folders if each not in known]
    return found


def _misled(inside: Path) -> list[Path]:
    """The submodule ``inside`` and those below whose repository serves another folder, as after a merge that was filled
    in, then undone."""
    found = [] if project_settings.same_file(_serves(inside), inside) else [inside]
    return found + [one for path in filled(inside, harness=True).values() for one in _misled(inside / path)]


def _at_version(tree: Path) -> list[Path]:
    """``tree`` and the filled submodules below, at every depth, that are at the recorded version as their holders are:
    what another version leaves over is not known."""
    found = [tree]
    for holder in found:  # it grows: the ones below come after
        known = recorded(holder, harness=holder != tree).values()
        inside = [(holder / each.path, each.commit) for each in known if (holder / each.path / ".git").exists()]
        found += [folder for folder, commit in inside if _head(folder) == commit]
    return found


def _gone_from(holder: Path) -> list[Path]:
    """The folders in ``holder`` that no submodule has there any more and where one left its files, whatever git tracks
    beside them: their repository is a copy that git keeps for it. A clone of the user's is none, nor a worktree that
    they made of a submodule."""
    copies, places = _git_dir(holder) / "modules", {each.path for each in recorded(holder, harness=True).values()}
    # A repository that is not tracked is listed as a directory, but for one where git tracks files.
    listed = answer(holder, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    folders = {each for entry in listed if entry for each in (Path(entry), *Path(entry).parents) if each.name}
    return [
        holder / each
        for each in sorted(folders)
        if (copy := _copy_of(holder / each)) is not None
        and copy.is_relative_to(copies)
        and _common_dir(holder / each) == copy
        and not any(project_settings.same_file(holder / each, holder / place) for place in places)
    ]


def _common_dir(folder: Path) -> Path:
    """The git directory that all the worktrees of the repository of ``folder`` share."""
    return Path(answer(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()).resolve()


def _copy_of(folder: Path) -> Path | None:
    """The git directory of ``folder``, ``None`` when it is no repository of its own, or when that one is no more."""
    try:
        return _git_dir(folder) if (folder / ".git").exists() else None
    except harness_submodule.GitError:
        return None


def _git_dir(tree: Path) -> Path:
    return Path(answer(tree, "rev-parse", "--absolute-git-dir").strip()).resolve()


def _another(holder: Path, name: str, folder: Path) -> bool:
    """Whether the filled ``folder`` has the repository of another submodule of ``holder`` than ``name``."""
    copy, copies = _git_dir(folder), _git_dir(holder) / "modules"
    return copy != copies / name and copy.is_relative_to(copies)


def to_run(tree: Path, ways: dict[str, Way], *, facts: bool) -> Run:
    """What to run in ``tree`` for its submodules at the paths of ``ways`` to be what is recorded; ``facts`` when another
    one does not keep its place.

    A copy goes on asking the address that it was made with: it is corrected, and so for a submodule below, whose holder
    says the address once it is updated. Git's update replaces, without a word, an ignored file that the new version
    tracks: each folder is checked out first by a command that refuses it and names the file."""
    lacking = [one for way in ways.values() for one in way.lacking]
    displaced = [one for way in ways.values() for one in way.displaced]
    if lacking or displaced or facts or not ways:
        return Run([], False, lacking, facts or bool(displaced), displaced)
    moves = [move for way in ways.values() for move in way.moves]
    commands = [
        f"git -C {shlex.quote(str(folder.relative_to(tree)))} checkout -q --no-recurse-submodules --detach "
        f"--no-overwrite-ignore {version}"
        for folder, version in moves
    ]
    where = f"-- {shlex.join(ways)}"
    held = any(_held_back(tree, name) for name, path in filled(tree).items() if path in ways)
    # Only then: it also fills what such a setting leaves empty below.
    update = "git submodule update --init" + (" --checkout" if held else "")
    if any(way.corrected for way in ways.values()):
        commands += [f"git submodule init {where}", f"git submodule sync {where}"]
        commands += [f"{update} {where}", f"git submodule sync --recursive {where}"]
    return Run([*commands, f"{update} --recursive {where}"], bool(moves), [], False, [])


def _held_back(holder: Path, name: str) -> bool:
    """Whether the submodule ``name`` of ``holder``, or a filled one that it holds, is set to another update than a
    checkout."""
    key = f"submodule.{name}.update"
    said = [git_in(holder, "config", *where, "--get", key).stdout.strip() for where in ((), ("-f", ".gitmodules"))]
    if next(filter(None, said), "") in ("none", "merge", "rebase"):
        return True
    path = filled(holder, harness=True).get(name)
    return path is not None and any(_held_back(holder / path, below) for below in filled(holder / path, harness=True))


def filled(tree: Path, *, harness: bool = False) -> dict[str, str]:
    """The path of each submodule of ``tree`` that is filled, by its name."""
    known = recorded(tree, harness=harness)
    return {name: each.path for name, each in known.items() if (tree / each.path / ".git").exists()}


def by_hand(tree: Path, commit: str) -> Run:
    """What to run in ``tree`` once it is brought to ``commit`` by hand, for its filled submodules to be what is recorded
    there."""
    here, there, ways, facts = recorded(tree), recorded(tree, commit), {}, False
    for name, path in filled(tree).items():
        then = there.get(name)
        if then == here[name]:
            continue
        if then is None or then.path != path:
            facts = True
        else:
            ways[path] = _way(tree / path, tree, then, _origin(tree), here[name])
    return to_run(tree, ways, facts=facts)


def _way(inside: Path, holder: Path, then: Submodule, origin: str, was: Submodule | None) -> Way:
    """How the filled submodule ``inside`` of ``holder``, whose own address is ``origin``, gets to ``then`` from ``was``.
    The recorded address takes the place of the one that its copy has when it changes, or when that one does not give all
    the versions."""
    # As the copy says it: `git remote get-url` would show what a setting puts in its place, such as a password.
    copy, address = _origin(inside), _as_git_reads(then.address, origin or str(holder))
    changes = was is not None and was.address != then.address

    def by(used: str, asked: list[str]) -> Way:
        if not _has(inside, then.commit, "origin" if used == copy else used):
            return Way([Lacking(inside, then.commit, asked)])
        here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
        displaced, below = [], []
        for name, path in filled(inside, harness=True).items():
            if name not in there or there[name].path != path:
                displaced.append(inside / path)
        for name, each in there.items():
            folder = inside / each.path
            if not (folder / ".git").exists() or folder in displaced:
                continue
            if _another(inside, name, folder):
                displaced.append(folder)
            else:
                below.append(_way(folder, inside, each, used, here.get(name)))
        itself = [(inside, then.commit)] if _head(inside) != then.commit else []
        return Way(
            [one for way in below for one in way.lacking],
            [*itself, *(one for way in below for one in way.moves)],
            used != copy or any(way.corrected for way in below),
            [*displaced, *(one for way in below for one in way.displaced)],
        )

    if changes or address == copy:
        return by(address, [address])
    found = by(copy, [copy])
    return by(address, [copy, address]) if found.lacking else found


def _origin(inside: Path) -> str:
    return git_in(inside, "config", "--get", "remote.origin.url").stdout.strip().rstrip("/")


def _as_git_reads(address: str, base: str) -> str:
    """The ``address`` of a submodule: one that starts with ``./`` or ``../`` is read from ``base``, the address of what
    holds it."""
    if not address.startswith(("./", "../")):
        return address.rstrip("/")
    sep = "/"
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
