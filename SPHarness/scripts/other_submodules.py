"""The project's own submodules, all but ``SPHarness/``, which the finish never touches.

Git moves the commit that a project records for a submodule, not its folder, which
holds files that only this worktree has. So when a commit that the finish
(``finish_task.py``) would bring to a worktree changes any of them, in any way — its
version, its place, its address, a new one, one that goes —, the finish stops before
it does anything (:func:`changed`). It names the work that their folders hold
(:func:`work_in`) and gives the commands that do it by hand (:func:`by_hand`), unless a
version cannot be had. None of them deletes: a folder that is to go is named, and the
user deletes it. When the base also conflicts with the branch, or when it may not
be the right one, it says what the base did (:func:`done_by`), and gives no command: who
solves the conflict decides what the merge holds.

Git also leaves the folder as it was after a merge by hand and in the main checkout:
:func:`behind` tells it, and :func:`bring` what to run.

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
    """A version of a submodule, in its folder ``inside``, that neither the address ``asked`` that its copy has nor the
    recorded ``address``, as git reads it, could give."""

    inside: Path
    commit: str
    asked: str
    address: str


class Behind(NamedTuple):
    """A submodule whose files are not what is recorded: its ``name``, the ``path`` where it is recorded and the
    ``folder`` where its files are, another one when it moved. ``itself``, or only one that it holds, is at another
    version. ``misled``: its repository, or the one of a submodule below, serves another folder. With no ``path``, the
    folder is the former place of one that is gone, or that is filled elsewhere."""

    name: str
    path: str | None
    folder: str
    itself: bool = True
    misled: bool = False


class Bring(NamedTuple):
    """What brings submodules to what is recorded: the folders that the user deletes ``before``, for something else takes
    their place, the ``commands``, and the folders that are left ``after`` them; whether a command stops on an ignored
    file that it would replace, ``guarded``. Or the versions that are ``lacking``, and then nothing else: what they hold
    cannot be read, and an update would fail."""

    before: list[str]
    commands: list[str]
    after: list[str]
    guarded: bool
    lacking: list[Lacking]


class _Way(NamedTuple):
    """How a filled submodule gets to a version: what is ``lacking``; the folders below to delete ``before`` and
    ``after``; the ``moves``, each folder to check out at another commit, the outer ones first; whether an address is to
    be ``corrected``, its own or one below."""

    lacking: list[Lacking]
    before: list[Path] = []
    after: list[Path] = []
    moves: list[tuple[Path, str]] = []
    corrected: bool = False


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
            itself, misled = _head(inside) != each.commit, _misled(inside)
            if itself or misled or _left_behind(inside):
                found.append(Behind(name, each.path, each.path, itself, misled))
        elif (copies / name / "config").is_file():
            # The copy still says where its files are.
            said = git_in(tree, "config", "-f", str(copies / name / "config"), "--get", "core.worktree").stdout.strip()
            former = (copies / name / said).resolve()
            # Another submodule may be there since, filled.
            if said and _copy_of(former) == copies / name and former.is_relative_to(tree.resolve()):
                found.append(Behind(name, each.path, str(former.relative_to(tree.resolve()))))
    if gone:
        # Not below one at another version: what is left there is known once it is at the recorded one.
        other = [tree / each.folder for each in found if each.itself]
        holders = [tree, *(each for each in _every(tree) if not any(each.is_relative_to(one) for one in other))]
        folders = [str(each.relative_to(tree)) for holder in holders for each in _gone_from(holder)]
        found += [Behind("", None, each) for each in folders if each not in {one.folder for one in found}]
    return found


def _misled(inside: Path) -> bool:
    """Whether the repository of the submodule ``inside``, or of one below, serves another folder, as after a merge that
    was filled in, then undone."""
    if not project_settings.same_file(_serves(inside), inside):
        return True
    return any(_misled(inside / path) for path in filled(inside, harness=True).values())


def _every(tree: Path) -> list[Path]:
    """The folders of the filled submodules of ``tree``, and of those that they hold."""
    found = [tree / path for path in filled(tree).values()]
    for each in found:  # it grows: the ones below come after
        found += [each / path for path in filled(each, harness=True).values()]
    return found


def _gone_from(holder: Path) -> list[Path]:
    """The folders in ``holder`` that git tracks no more and that a submodule left there: their repository is a copy that
    git keeps for it. A clone of the user's is none, nor a worktree that they made of a submodule."""
    copies = _git_dir(holder) / "modules"
    # A repository that is not tracked is listed as a directory.
    listed = answer(holder, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return [
        folder
        for folder in (holder / each.rstrip("/") for each in sorted(listed) if each.endswith("/"))
        if (copy := _copy_of(folder)) is not None and copy.is_relative_to(copies) and _common_dir(folder) == copy
    ]


def _common_dir(folder: Path) -> Path:
    """The git directory that all the worktrees of the repository of ``folder`` share."""
    return Path(answer(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()).resolve()


def _copy_of(folder: Path) -> Path | None:
    """The git directory of ``folder``, ``None`` when it is no repository of its own."""
    return _git_dir(folder) if (folder / ".git").exists() else None


def _git_dir(tree: Path) -> Path:
    return Path(answer(tree, "rev-parse", "--absolute-git-dir").strip()).resolve()


def _another(holder: Path, name: str, folder: Path) -> bool:
    """Whether the filled ``folder`` has the repository of another submodule of ``holder`` than ``name``."""
    copy, copies = _git_dir(folder), _git_dir(holder) / "modules"
    return copy != copies / name and copy.is_relative_to(copies)


def bring(tree: Path, left: list[Behind], commit: str | None = None) -> Bring:
    """What to run in ``tree`` to bring all the submodules ``left``, at once, to what its index records, or its
    ``commit`` once it is there.

    A copy goes on asking the address that it was made with: it is corrected, and so for a submodule below, whose holder
    says the address once it is updated. Git's update replaces, without a word, an ignored file that the new version
    tracks: each folder is checked out first by a command that refuses it and names the file. Nothing is deleted: git
    keeps the repository of a submodule outside its folder, and fills its new place from it."""
    here, known = recorded(tree), recorded(tree, commit)
    kept = [(each, known[each.name]) for each in left if each.path is not None]
    places = {then.path for then in known.values()}
    before = [each.folder for each, then in kept if each.folder == then.path and _taken(tree, each, then)]
    ways = {each: _way(tree / each.folder, tree, then, _origin(tree), here.get(each.name)) for each, then in kept}
    lacking = [one for way in ways.values() for one in way.lacking]
    if lacking:
        return Bring([], [], [], False, lacking)
    if commit is not None:
        gone = [each.folder for each in left if each.path is None and each.folder not in places]
        before += [folder for folder in gone if _files_at(tree, commit, folder)]
    after = [each.folder for each in left if each.folder != each.path and each.folder not in {*before, *places}]
    # What is filled afresh has nothing below that is in the way.
    stay = {each: way for each, way in ways.items() if each.folder == each.path and each.folder not in before}
    before += [str(folder.relative_to(tree)) for way in stay.values() for folder in way.before]
    after += [str(folder.relative_to(tree)) for way in stay.values() for folder in way.after]
    moves = [move for way in stay.values() for move in way.moves]
    commands = [
        f"git -C {shlex.quote(str(folder.relative_to(tree)))} checkout -q --no-recurse-submodules --detach "
        f"--no-overwrite-ignore {version}"
        for folder, version in moves
    ]
    if kept:
        where = f"-- {shlex.join(str(each.path) for each, _ in kept)}"
        held = any(_held_back(tree, each.name) for each, _ in kept)
        # Only then: it also fills what such a setting leaves empty below.
        update = "git submodule update --init" + (" --checkout" if held else "")
        if len(stay) < len(ways) or any(way.corrected for way in ways.values()):
            commands += [f"git submodule init {where}", f"git submodule sync {where}"]
            commands += [f"{update} {where}", f"git submodule sync --recursive {where}"]
        commands.append(f"{update} --recursive {where}")
    return Bring(before, commands, after, bool(moves), [])


def _taken(tree: Path, each: Behind, then: Submodule) -> bool:
    """Whether the folder of ``each`` is the one of another submodule, whose place it takes."""
    return _another(tree, each.name, tree / each.folder) and _head(tree / each.folder) != then.commit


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


def by_hand(tree: Path, commit: str) -> Bring:
    """What to run in ``tree`` once it is brought to ``commit`` by hand, for its filled submodules to be what is recorded
    there; the folders to delete ``before`` are to go before that."""
    here, there, folders = recorded(tree), recorded(tree, commit), filled(tree)
    left = [
        Behind(name, there[name].path if name in there else None, path)
        for name, path in folders.items()
        if here[name] != there.get(name)
    ]
    # One that comes where another one is filled.
    left += [
        Behind(name, each.path, each.path)
        for name, each in there.items()
        if name not in folders and each.path in folders.values()
    ]
    return bring(tree, left, commit)


def _way(inside: Path, holder: Path, then: Submodule, origin: str, was: Submodule | None) -> _Way:
    """How the filled submodule ``inside`` of ``holder``, whose own address is ``origin``, gets to ``then`` from ``was``.
    The recorded address takes the place of the one that its copy has when it changes, or when that one does not give
    all the versions."""
    # As the copy says it: `git remote get-url` would show what a setting puts in its place, such as a password.
    asked, address = _origin(inside), _as_git_reads(then.address, origin or str(holder))
    changes = was is not None and was.address != then.address and address != asked

    def by(used: str) -> _Way:
        if not _has(inside, then.commit, "origin" if used == asked else used):
            return _Way([Lacking(inside, then.commit, asked, address)], corrected=used != asked)
        here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
        before, after, below = [], [], []
        for name, each in there.items():
            folder = inside / each.path
            if not (folder / ".git").exists():
                continue
            if _another(inside, name, folder):
                before.append(folder)
            else:
                below.append(_way(folder, inside, each, used, here.get(name)))
        places = {each.path for each in there.values()}
        for path in (path for path in filled(inside, harness=True).values() if path not in places):
            (before if _files_at(inside, then.commit, path) else after).append(inside / path)
        return _Way(
            [one for way in below for one in way.lacking],
            [*before, *(one for way in below for one in way.before)],
            [*after, *(one for way in below for one in way.after)],
            [
                *([(inside, then.commit)] if _head(inside) != then.commit else []),
                *(one for way in below for one in way.moves),
            ],
            changes or used != asked or any(way.corrected for way in below),
        )

    if address == asked:
        return by(asked)
    if changes:
        return by(address)
    found = by(asked)
    return by(address) if found.lacking else found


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
