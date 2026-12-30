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
import project_settings  # type: ignore[import-not-found]
from harness_submodule import answer  # type: ignore[import-not-found]

from utils import git_in, last_line  # type: ignore[import-not-found]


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
    the copy of another submodule, and nothing brings it in line but a new one. With no ``path``, the folder is the
    former place of one that is gone, or that is filled elsewhere: nothing takes its place."""

    path: str | None
    folder: str
    itself: bool
    afresh: bool


class Bring(NamedTuple):
    """What :func:`to_recorded` gives: the ``commands``; whether they start with an ``rm``; whether one stops on an
    ignored file that it would replace, ``guarded``, or git's update replaces it without a word, ``unguarded``; the
    versions that are ``lacking``, and then no ``rm``: the commands are for once they can be had."""

    commands: list[str]
    deletes: bool
    guarded: bool
    unguarded: bool
    lacking: list[Lacking]


class _Way(NamedTuple):
    """How a filled submodule gets to a version: whether git's own update does it, ``in_place``; the versions that are
    ``lacking``; the folders of those that it holds and that the version has not there, ``gone``; the ``moves``, each
    folder to check out at another commit, the outer ones first; whether its copy asks a ``former`` address."""

    in_place: bool
    lacking: list[Lacking]
    gone: list[Path]
    moves: list[tuple[Path, str]] = []
    former: bool = False


class ByHand(NamedTuple):
    """What :func:`by_hand` gives: the commands to run ``first`` and ``last``; whether one of these stops on an ignored
    file that it would replace, ``guarded``; the versions that are ``lacking``, and then no command."""

    first: list[str]
    last: list[str]
    guarded: bool
    lacking: list[Lacking]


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
    there too, at every depth, which are untracked files to git."""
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
            # Another submodule may be there since, filled.
            if said and _copy_of(former) == copies / name and former.is_relative_to(tree.resolve()):
                found.append(Behind(each.path, str(former.relative_to(tree.resolve())), True, True))
    if gone:
        known = {each.folder for each in found}
        afresh = [tree / each.folder for each in found if each.afresh]
        holders = [tree, *(each for each in _every(tree) if each not in afresh)]
        folders = [str(each.relative_to(tree)) for holder in holders for each in _gone_from(holder)]
        found += [Behind(None, each, True, True) for each in folders if each not in known]
    return found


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


def to_recorded(tree: Path, left: list[Behind]) -> Bring:
    """What to run in ``tree`` to bring all the submodules ``left``, of :func:`behind`, to what its index records, at
    once: one may take the place of another.

    A copy goes on asking the address that it was made with: it is corrected first, and so for a submodule below, whose
    holder says the address once it is updated. Git leaves the folder of one that is gone or moved: it is deleted first,
    with its copy, but only when every version can be had.

    Git's update replaces, without a word, an ignored file that the new version tracks: each folder is checked out first
    by a command that refuses it and names the file."""
    known = {each.path: each for each in recorded(tree).values()}
    kept = [each for each in left if each.path is not None]
    ways = {
        each: _way(tree, each.folder, known[each.path], known[each.path], origin=_origin(tree), corrected=True)
        for each in kept
    }
    lacking = [each for way in ways.values() for each in way.lacking]
    old = [tree / each.folder for each in left if each.afresh]
    old += [folder for each, way in ways.items() if not each.afresh for folder in way.gone]
    commands = [] if lacking or not old else [_delete(tree, old), *_served_again(tree, old)]
    deletes = bool(commands)
    if not kept:
        return Bring(commands, deletes, False, False, lacking)
    moves = [move for each, way in ways.items() if not (lacking or each.afresh) for move in way.moves]
    commands += _checkouts(tree, moves)
    where = f"-- {shlex.join(str(each.path) for each in kept)}"
    update = _update(tree, [str(each.path) for each in kept])
    if lacking or any(each.afresh or way.former for each, way in ways.items()):
        commands += [f"git submodule init {where}", f"git submodule sync {where}"]
    if lacking or not all(each.afresh or way.in_place for each, way in ways.items()):
        commands += [f"{update} {where}", f"git submodule sync --recursive {where}"]
    commands.append(f"{update} --recursive {where}")
    # A version that is not there yet cannot be checked out: git's update alone brings it, in the folders that stay.
    unguarded = bool(lacking) and any(each.folder == each.path for each in kept)
    return Bring(commands, deletes, bool(moves), unguarded, lacking)


def _checkouts(tree: Path, moves: list[tuple[Path, str]]) -> list[str]:
    return [
        f"git -C {shlex.quote(str(folder.relative_to(tree)))} checkout -q --detach --no-overwrite-ignore {commit}"
        for folder, commit in moves
    ]


def _served_again(tree: Path, old: list[Path]) -> list[str]:
    """What gives its repository back to each filled submodule whose own serves one of the ``old`` folders, which are
    deleted, or one below: git fails there until then. The outer ones first."""

    def deleted(folder: Path) -> bool:
        return any(folder.resolve().is_relative_to(each.resolve()) for each in old)

    commands = []
    for holder in [tree, *_every(tree)]:
        for path in filled(holder, harness=holder != tree).values():
            if not deleted(holder / path) and deleted(_serves(holder / path)):
                inside = "" if holder == tree else f"-C {shlex.quote(str(holder.relative_to(tree)))} "
                commands.append(f"git {inside}submodule update --init -- {shlex.quote(path)}")
    return commands


def _delete(tree: Path, folders: list[Path]) -> str:
    """The command that deletes the ``folders`` of submodules below ``tree``, and the copies of their repositories, but
    for one that a submodule filled elsewhere uses."""
    used = {_git_dir(each) for each in _every(tree) if not any(each.is_relative_to(folder) for folder in folders)}
    copies = [copy for copy in map(_git_dir, folders) if copy not in used]
    return f"rm -rf {shlex.join(dict.fromkeys(map(str, [*(each.relative_to(tree) for each in folders), *copies])))}"


def _update(tree: Path, paths: list[str]) -> str:
    """Git's update of the submodules of ``tree`` at ``paths``, which a setting may keep from a checkout of the recorded
    version: the command says it then, and only then, for it also fills what the setting leaves empty below."""
    held = any(_held_back(tree, name) for name, each in recorded(tree).items() if each.path in paths)
    return "git submodule update --init" + (" --checkout" if held else "")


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


def by_hand(tree: Path, commit: str) -> ByHand:
    """What to run in ``tree`` before it is brought to ``commit`` by hand, and after, for its filled submodules to be
    what is recorded there.

    One that only changes version is updated in place. Any other one, and one whose own submodules do more than that, is
    made afresh: its folder and the copy of its repository that git keeps are deleted, for that copy goes on asking the
    former address, and git leaves there the folder of a submodule that is gone. One version that cannot be had is enough
    for no command at all: the update would fail once the base is merged, and what it holds cannot be read."""
    here, there, before = recorded(tree), recorded(tree, commit), filled(tree)
    ways = {
        path: _way(tree, path, here[name], there.get(name), origin=_origin(tree))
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
    moves = [move for way in ways.values() if way.in_place for move in way.moves]
    last += _checkouts(tree, moves)
    if after:
        last += [f"git submodule sync -- {shlex.join(after)}"] if afresh else []
        update = _update(tree, [path for path in ways if path in places])
        last.append(f"{update} --recursive -- {shlex.join(after)}")
    return ByHand(first, last, bool(moves), [])


def _way(
    holder: Path, path: str, now: Submodule, then: Submodule | None, *, origin: str, corrected: bool = False
) -> _Way:
    """How the filled submodule at ``path`` of ``holder``, whose own address is ``origin``, gets from ``now`` to ``then``.
    Git's own update does it when only its commit changes, and so for each one that it holds. Its origin is asked for
    that commit only where the path and the address stay: any other one is cloned. ``corrected``: the recorded address
    takes the place of the one that the copy has, when that one does not give all the versions."""
    inside = holder / path
    if then is None or now.path != then.path:
        return _Way(False, [], [inside])
    corrects = now.address != then.address
    if corrects and not corrected:
        return _Way(False, [], [])
    # As the copy says it: `git remote get-url` would show what a setting puts in its place, such as a password.
    asked, address = _origin(inside), _as_git_reads(then.address, origin or str(holder))

    def by(used: str) -> _Way:
        if not _has(inside, then.commit, "origin" if used == asked else used):
            return _Way(True, [Lacking(holder, then, asked, address)], [], [], corrects or used != asked)
        here, there = recorded(inside, harness=True), recorded(inside, then.commit, harness=True)
        below = [
            _way(inside, each, here[name], there.get(name), origin=used, corrected=corrected)
            for name, each in filled(inside, harness=True).items()
        ]
        return _Way(
            all(way.in_place and not way.former for way in below),
            [each for way in below for each in way.lacking],
            [each for way in below for each in way.gone],
            [
                *([(inside, then.commit)] if _head(inside) != then.commit else []),
                *(move for way in below for move in way.moves),
            ],
            corrects or used != asked,
        )

    found = by(asked)
    return by(address) if found.lacking and corrected and address != asked else found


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
