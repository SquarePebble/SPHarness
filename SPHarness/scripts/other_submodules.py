"""The project's own submodules, all but ``SPHarness/``, kept with a tree that a script moves to another commit.

Git moves the commit that a project records for a submodule, not its folder: after a
merge, a filled one holds the former version, and one that is no longer recorded
stays there, to be taken for a repository of the project's own. The finish
(``finish_task.py``), which merges a base into a worktree and may undo it, moves
them too, by one rule, the same in both directions and for the submodules of a
submodule:

- one that only changes version is checked out at the new one;
- one whose place the new commit does not give it is **set aside** whole, before git
  moves anything, in a directory that the caller gives. It is put back as soon as a
  commit gives it a place again, the same one or another, with all that its folder
  held, the files that git ignores included. Nothing is ever deleted here;
- one that was not filled stays empty, but for one that takes the place of another.

:func:`held` is asked before anything moves: the work that a move would take out of
sight stops it. :func:`carry` is the move. Both raise
``harness_submodule.GitError`` when git cannot answer. A submodule is known by the
name that ``.gitmodules`` gives it, which outlives a change of its place.
"""

from __future__ import annotations

import contextlib
import os
import shlex
import shutil
from collections.abc import Callable, Collection
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

import harness_submodule  # type: ignore[import-not-found]
from harness_submodule import answer  # type: ignore[import-not-found]

from utils import atomic_write, git_in, last_line  # type: ignore[import-not-found]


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


def by_hand(tree: Path, commit: str) -> tuple[list[str], list[str]]:
    """For who moves ``tree`` to ``commit`` by hand: the command to run before, which clears the folders of those that
    have no place there, and the one to run after, which fills the others; no command where there is nothing to do."""
    before, there = filled(tree), recorded(tree, commit)
    gone = _without_place(tree, commit)
    wanted = [each.path for name, each in there.items() if name in before or each.path in before.values()]
    return (
        [f"rm -rf {shlex.join(gone)}"] if gone else [],
        [f"git submodule update --init --recursive -- {shlex.join(wanted)}"] if wanted else [],
    )


def held(tree: Path, commit: str, *, files: bool) -> str | None:
    """Why the submodules of ``tree`` cannot follow it to ``commit``: the first one that would move or go, and that holds
    work, with how to save it. ``None`` when none does.

    Work is a commit on no branch of its origin, but for what the project records, there or here; and the files that are
    not committed: always for one that would go, and with ``files`` for one that would only move, whose files stay in
    its folder.
    """
    here, there = recorded(tree), recorded(tree, commit)
    for name, path in filled(tree).items():
        inside, after = tree / path, there.get(name)
        if after == (path, _commit_of(inside)):
            continue
        known = {here[name].commit, *([after.commit] if after is not None else [])}
        found = _work(tree, path, known, files=files or after is None)
        if found is None and after is not None and _has(inside, after.commit):
            found = held(inside, after.commit, files=files)
        elif found is None:
            found = _work_beneath(inside)
        if found is not None:
            return found
    return None


def carry(tree: Path, commit: str, move: Callable[[], str | None], aside: Path) -> str | None:
    """Move ``tree`` to ``commit`` by ``move``, which gives ``None`` or why it could not, with its submodules. The ones
    that lose their place go to the directory ``aside``, on the disk of ``tree``, and come back from it. ``None``, or why
    it could not: a move that did not start leaves everything where it was. :func:`held` was asked before."""
    before, there = filled(tree), recorded(tree, commit)
    away = {name: path for name, path in before.items() if name not in there or there[name].path != path}
    try:
        for name, path in away.items():
            _set_aside(tree, path, _kept(aside, name))
        why = move()
        if why is not None:
            for name, path in away.items():
                _put_back(_kept(aside, name), tree / path)
            return why
        for name, (path, _commit) in recorded(tree).items():
            if _kept(aside, name).exists() and not _is_filled(tree / path):
                _put_back(_kept(aside, name), tree / path)
    except OSError as exc:
        return f"a submodule could not be moved: {exc}"
    empty = []
    for name, (path, wanted) in recorded(tree).items():
        inside, aside_of_it = tree / path, aside / f"{quote(name, safe='')}.inside"
        if not _is_filled(inside):
            empty += [path] if name in before or path in before.values() else []
        # At its commit already, it may lack one of its own, when the move was cut between the two.
        elif _commit_of(inside) != wanted or aside_of_it.exists():
            if not _has(inside, wanted):
                return f"{inside}: its origin does not give {wanted[:10]}, the commit that the project records"
            why = carry(inside, wanted, _checkout(inside, wanted), aside_of_it)
            if why is not None:
                return why
    return _fill(tree, empty)


def _without_place(tree: Path, commit: str) -> list[str]:
    """The paths of the filled submodules of ``tree``, and of those that they hold, that have no place there any more
    once it is at ``commit``."""
    there = recorded(tree, commit)
    found = []
    for name, path in filled(tree).items():
        if name not in there or there[name].path != path:
            found.append(path)
        elif _has(tree / path, there[name].commit):
            found += [f"{path}/{beneath}" for beneath in _without_place(tree / path, there[name].commit)]
    return found


def _is_filled(inside: Path) -> bool:
    return (inside / ".git").exists()


def _commit_of(inside: Path) -> str:
    return str(answer(inside, "rev-parse", "HEAD").strip())


def _kept(aside: Path, name: str) -> Path:
    """Where the submodule ``name`` is while it has no place."""
    return aside / quote(name, safe="")


def _work(tree: Path, path: str, known: Collection[str], *, files: bool) -> str | None:
    """The work that the submodule of ``tree`` at ``path`` holds, in words; the commits of ``known`` are none, nor is
    what the history of ``tree`` records."""
    inside = tree / path
    recorded_once = harness_submodule.ever_recorded(tree, path)
    found = harness_submodule.held(inside, {*recorded_once, *known}, files=files)
    return None if found is None else f"{inside} was left as it is: it holds {found}"


def _work_beneath(inside: Path) -> str | None:
    """The commits of the submodules of ``inside``, at any depth, that are on no branch of their origins. Their files
    are in the status of ``inside``."""
    for name, path in filled(inside).items():
        found = _work(inside, path, {recorded(inside)[name].commit}, files=False) or _work_beneath(inside / path)
        if found is not None:
            return found
    return None


def _has(inside: Path, commit: str) -> bool:
    """Whether the submodule ``inside`` holds ``commit``, fetched when it does not."""
    there = ("cat-file", "-e", f"{commit}^{{commit}}")
    # The commit alone last: it may be on no branch any more.
    for fetch in (("fetch", "--quiet"), ("fetch", "--quiet", "origin", commit)):
        if git_in(inside, *there).returncode == 0:
            return True
        git_in(inside, *fetch)
    return bool(git_in(inside, *there).returncode == 0)


def _checkout(inside: Path, commit: str) -> Callable[[], str | None]:
    """The move of a submodule. Git's own update of submodules replaces, without a word, an ignored file that the new
    version tracks: this refuses it."""

    def move() -> str | None:
        done = git_in(inside, "checkout", "--quiet", "--detach", "--no-overwrite-ignore", commit)
        return None if done.returncode == 0 else f"{inside} could not be brought to {commit[:10]}: {last_line(done)}"

    return move


def _fill(tree: Path, paths: list[str]) -> str | None:
    """Fill the empty submodules of ``tree`` at ``paths``, and not the ones that they hold."""
    if not paths:
        return None
    done = git_in(tree, "submodule", "--quiet", "init", "--", *paths)
    if done.returncode == 0:
        done = git_in(tree, "submodule", "--quiet", "update", "--checkout", "--", *paths)
    if done.returncode == 0:
        return None
    return f"{', '.join(paths)}: {last_line(done)}; run: git submodule update --init -- {shlex.join(paths)}"


def _set_aside(tree: Path, path: str, kept: Path) -> None:
    """Move the folder of a submodule to ``kept``. Cut anywhere, it is a working submodule in one place or the other."""
    inside = tree / path
    for folder, repository in _links(inside):
        atomic_write(folder / ".git", f"gitdir: {repository}\n")
    if kept.exists():  # an older copy: the user filled this one since
        number = next(n for n in range(1, 10_000) if not kept.with_name(f"{kept.name}.{n}").exists())
        kept.rename(kept.with_name(f"{kept.name}.{number}"))
    kept.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(inside, kept)
    parent = inside.parent
    while parent != tree and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent


def _put_back(kept: Path, inside: Path) -> None:
    """Move a folder set aside to its place, the former one or another. Cut anywhere, what is left can be moved again, or
    works where it is."""
    with contextlib.suppress(FileNotFoundError):
        inside.rmdir()  # git makes an empty one; anything else there refuses
    inside.parent.mkdir(parents=True, exist_ok=True)
    links = [(folder.relative_to(kept), repository) for folder, repository in _links(kept)]
    place = inside.parent.resolve() / inside.name
    for folder, repository in links:
        # From elsewhere: git, started in the folder or beside the repository, would first look for the former place.
        there = os.path.relpath(place / folder, repository)
        answer(kept.parent, "config", "-f", str(repository / "config"), "core.worktree", there)
    shutil.move(kept, inside)
    for folder, repository in links:  # as git writes it
        atomic_write(inside / folder / ".git", f"gitdir: {os.path.relpath(repository, place / folder)}\n")


def _links(inside: Path) -> list[tuple[Path, Path]]:
    """The folder ``inside`` of a submodule and those of the submodules that it holds, each with its repository, which
    git keeps in the project's: the file ``.git`` of the folder names it. A folder that holds its repository has none."""
    found: list[tuple[Path, Path]] = []
    for root, below, files in os.walk(inside):
        if ".git" in below:
            below.remove(".git")
        if ".git" not in files:
            continue
        folder = Path(root)
        text = (folder / ".git").read_text(encoding="utf-8").strip()
        repository = (folder / text.removeprefix("gitdir: ")).resolve()
        # Another one's, such as a worktree that someone made there, is not to be touched.
        if not found or repository.is_relative_to(found[0][1]):
            found.append((folder, repository))
    return found
