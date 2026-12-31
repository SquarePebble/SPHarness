"""A project with a submodule of its own, the library, which holds another one: what the finish says of them, and what its
readers (``SPHarness/scripts/other_submodules.py``) tell, start from it.

It is built once per run on a sample (:func:`add_library`), with a commit of the base for each way in which the base may
change the library (:func:`add_ways`): a test takes the one that it needs, and makes none of them again.

Its layout, beside the sample's: the bare repositories ``library.git``, ``nested.git``, the library's own submodule,
``elsewhere.git``, where the library was moved, with a version that the former address lacks, and ``fork.git``. The
worktree has both submodules filled, with files that git ignores.

The address that a committed ``.gitmodules`` gives is that of the build, which git maps to the copy of the test
(``copy_state`` of ``SPHarness/tests/_sample.py``): a test takes an address from :meth:`Library.address`, never from the
path of its copy. A submodule asks the same address, as after git's own clone (:func:`_ask_as_recorded`).
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    Recorded,
    Sample,
    built_state,
    commit_on,
    copy_state,
    make_sample,
    read_only_state,
    write_files,
)

LIBRARY = "my lib"
NESTED = f"{LIBRARY}/dep"
MOVED = "vendor/lib"
BRANCH = SAMPLE_NAMES.branch(42)

# How the base changes the library. In the first ones, each submodule keeps its place, with all that it holds: the finish
# gives the commands. For the others, it gives the facts.
IN_PLACE = ("another version", "another version of its own submodule", "another address", "one more")
OUT_OF_PLACE = (
    *("a version without its own submodule", "removed", "renamed", "renamed, at another address"),
    *("a fork at its place", "plain files at its place"),
)
WAYS = (*IN_PLACE, *OUT_OF_PLACE)
# What the build says: the directory where it was made, and its ways.
_BUILT = "library.json"


@dataclass(frozen=True)
class Way:
    """What the base did in one of the :data:`WAYS`: its ``commit``, and what a worktree ``holds`` once this is merged and
    its submodules follow, the text of a file by its path, ``None`` for one that is not there."""

    commit: str
    holds: dict[str, str | None]


@dataclass
class Library:
    """The project under ``root``, and its library."""

    root: Path

    @property
    def origin(self) -> Path:
        return self.root / "origin.git"

    @property
    def main(self) -> Path:
        return self.root / "repo"

    @property
    def work(self) -> Path:
        """The worktree of the task."""
        return self.root / "repo-worktrees" / BRANCH

    @property
    def inside(self) -> Path:
        """The folder of the library in the worktree."""
        return self.work / LIBRARY

    @property
    def repository(self) -> Path:
        return self.root / "library.git"

    @property
    def nested(self) -> Path:
        return self.root / "nested.git"

    def git(self, *args: str, cwd: Path | None = None) -> str:
        """``git <args>``, in the worktree by default."""
        done = subprocess.run(["git", *args], cwd=cwd or self.work, capture_output=True, text=True, check=False)
        assert done.returncode == 0, f"git {args}: {done.stderr}"
        return done.stdout.strip()

    def declared(self, repository: Path | None = None) -> str:
        """The ``.gitmodules`` of the project's base, or of the ``repository`` of a submodule."""
        return self.git("show", f"{SAMPLE_BASE}:.gitmodules", cwd=repository or self.origin) + "\n"

    def address(self, name: str) -> str:
        """The address of the repository ``name``, ``library.git`` for one, as a ``.gitmodules`` gives it."""
        return f"file://{self._built()['root']}/{name}"

    def way(self, how: str) -> Way:
        return Way(**self._built()["ways"][how])

    def _built(self) -> dict[str, Any]:
        built: dict[str, Any] = json.loads((self.root / _BUILT).read_text(encoding="utf-8"))
        return built

    def base_takes(self, how: str) -> Way:
        """The base changes the library as ``how`` says, and something else, pushed from another computer."""
        way = self.way(how)
        self.git("update-ref", f"refs/heads/{SAMPLE_BASE}", way.commit, cwd=self.origin)
        return way

    def base(self, files: Mapping[str, str | Recorded | None]) -> str:
        """The base gets one more commit, with ``files``, and the worktree fetches it; the commit."""
        made = commit_on(self.origin, SAMPLE_BASE, files)
        self.fetch()
        return made

    def fetch(self) -> None:
        self.git("fetch", "-q", "--no-recurse-submodules", "origin")

    def version(self, files: Mapping[str, str | Recorded | None], *, branch: str = SAMPLE_BASE) -> Recorded:
        """A new version of the library, pushed to its repository."""
        return Recorded(commit_on(self.repository, branch, files))

    def merge(self, *, push: bool = False) -> None:
        """The base, merged by hand in the worktree; the folders of the submodules stay as they were."""
        self.fetch()
        self.git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}")
        if push:
            self.git("push", "-q", "origin", BRANCH)

    def fill(self, *paths: str, cwd: Path | None = None) -> None:
        """Git's own update of the submodules, at every depth."""
        self.git("submodule", "--quiet", "update", "--init", "--recursive", *(["--", *paths] if paths else []), cwd=cwd)

    def head(self, inside: Path | None = None) -> str:
        """The commit that is checked out in the library of the worktree, or in another folder."""
        return self.git("rev-parse", "HEAD", cwd=inside or self.inside)

    def files(self) -> dict[str, bytes]:
        """The files of the worktree and of its submodules, the ignored ones and the links to git included, but for what
        the gate says."""
        found = {path.relative_to(self.work).as_posix(): path for path in self.work.rglob("*") if path.is_file()}
        return {name: path.read_bytes() for name, path in found.items() if not name.startswith(".sph/verify/")}

    def status(self, tree: Path | None = None) -> str:
        """What git says of ``tree``, whatever a setting hides of its submodules."""
        return self.git("status", "--porcelain", "--ignore-submodules=none", cwd=tree)


def _repository(root: Path, name: str, files: Mapping[str, str | Recorded | None]) -> Recorded:
    """The bare repository ``name`` under ``root``, with one commit."""
    subprocess.run(["git", "init", "-q", "--bare", "-b", SAMPLE_BASE, str(root / name)], check=True)
    return Recorded(commit_on(root / name, SAMPLE_BASE, files, start=None))


def _submodule(name: str, path: str, address: str) -> str:
    return f'[submodule "{name}"]\n\tpath = {path}\n\turl = {address}\n'


def add_library(root: Path) -> None:
    """Give the project under ``root``, whose main checkout is on its base, its library: empty there. Before its worktree
    is made."""
    nested = _repository(root, "nested.git", {".gitignore": "*.log\n", "dep.py": "1\n"})
    first: dict[str, str | Recorded | None] = {".gitignore": "*.log\n", "lib.py": "1\n", "dep": nested}
    below = _submodule("dep", "dep", f"file://{root / 'nested.git'}")
    library = _repository(root, "library.git", {**first, ".gitmodules": below})
    declared = _submodule(LIBRARY, LIBRARY, f"file://{root / 'library.git'}")
    commit_on(root / "origin.git", SAMPLE_BASE, {".gitmodules": declared, LIBRARY: library}, message="a library")
    subprocess.run(["git", "pull", "-q", "--ff-only", "--no-recurse-submodules"], cwd=root / "repo", check=True)


def add_ways(root: Path) -> None:
    """The base's :data:`WAYS`, each on no branch of the project but on a reference of its own. Once its submodules are
    filled: git would have the new versions in their copies, where they are to be fetched."""

    def at(name: str) -> str:
        return f"file://{root / name}"

    def tip(name: str) -> Recorded:
        shown = subprocess.run(
            ["git", "rev-parse", SAMPLE_BASE], cwd=root / name, capture_output=True, text=True, check=True
        )
        return Recorded(shown.stdout.strip())

    library, declared = tip("library.git"), Library(root).declared()
    subprocess.run(["git", "clone", "-q", "--bare", str(root / "library.git"), str(root / "elsewhere.git")], check=True)
    # Each on a branch of its own: the base of a repository moves only in the test that moves it.
    second = Recorded(commit_on(root / "library.git", "second", {"lib.py": "2\n"}))
    elsewhere = Recorded(commit_on(root / "elsewhere.git", SAMPLE_BASE, {"lib.py": "2\n", "there": "alone\n"}))
    fork = _repository(root, "fork.git", {"lib.py": "the fork's\n"})
    dep = Recorded(commit_on(root / "nested.git", "second", {"dep.py": "2\n"}))
    below = Recorded(commit_on(root / "library.git", "below", {"lib.py": "2\n", "dep": dep}))
    without = Recorded(commit_on(root / "library.git", "without", {"lib.py": "2\n", "dep": None, ".gitmodules": None}))
    renamed = declared.replace(f"path = {LIBRARY}", f"path = {MOVED}")
    gone: dict[str, str | Recorded | None] = {LIBRARY: None, ".gitmodules": None}
    lib, new = f"{LIBRARY}/lib.py", {f"{LIBRARY}/lib.py": "2\n", f"{NESTED}/dep.py": "1\n"}
    there = {lib: None, f"{MOVED}/lib.py": "2\n", f"{MOVED}/dep/dep.py": "1\n"}
    ways: dict[str, tuple[Mapping[str, str | Recorded | None], Mapping[str, str | None]]] = {
        "another version": ({LIBRARY: second}, {**new, f"{LIBRARY}/mine.log": "mine\n"}),
        "another version of its own submodule": (
            {LIBRARY: below},
            {lib: "2\n", f"{NESTED}/dep.py": "2\n", f"{NESTED}/mine.log": "mine too\n"},
        ),
        "another address": (
            {LIBRARY: elsewhere, ".gitmodules": declared.replace("library.git", "elsewhere.git")},
            new,
        ),
        # An empty one stays so: filling it is the project's step.
        "one more": (
            {"more": library, ".gitmodules": f"{declared}{_submodule('more', 'more', at('library.git'))}"},
            {"more/lib.py": None, lib: "1\n", f"{LIBRARY}/mine.log": "mine\n"},
        ),
        "a version without its own submodule": ({LIBRARY: without}, {lib: "2\n", f"{NESTED}/dep.py": None}),
        "removed": (gone, {lib: None}),
        "renamed": ({LIBRARY: None, ".gitmodules": renamed, MOVED: second}, there),
        "renamed, at another address": (
            {LIBRARY: None, ".gitmodules": renamed.replace("library.git", "elsewhere.git"), MOVED: elsewhere},
            there,
        ),
        "a fork at its place": (
            {LIBRARY: fork, ".gitmodules": _submodule("fork", LIBRARY, at("fork.git"))},
            {lib: "the fork's\n"},
        ),
        "plain files at its place": ({**gone, lib: "plain\n"}, {lib: "plain\n"}),
    }
    made = {}
    for number, how in enumerate(WAYS):
        files, holds = ways[how]
        commit = commit_on(root / "origin.git", f"way-{number}", {**files, "theirs.txt": "theirs\n"})
        made[how] = {"commit": commit, "holds": dict(holds)}
        # On no branch, as a commit that nobody pushed to the project yet: the finish reads the branches of origin.
        for command in (
            ["update-ref", f"refs/ways/{number}", commit],
            ["update-ref", "-d", f"refs/heads/way-{number}"],
        ):
            subprocess.run(["git", *command], cwd=root / "origin.git", check=True)
    write_files(root, {_BUILT: json.dumps({"root": str(root), "ways": made})})


def fill_worktree(root: Path) -> None:
    """The submodules of the worktree, filled, with files that git ignores."""
    library = Library(root)
    library.fill()
    write_files(library.inside, {"mine.log": "mine\n", "dep/mine.log": "mine too\n"})


def _ask_as_recorded(library: Library) -> None:
    """The submodules of a copy ask the address that the project records, where ``copy_state`` had them ask the copy's own:
    git maps the first to the second."""
    for config in (library.main / ".git").rglob("modules/**/config"):
        text = config.read_text(encoding="utf-8")
        config.write_text(text.replace(f"file://{library.root}/", library.address("")), encoding="utf-8")


def library_copy(state: Path, root: Path, monkeypatch: pytest.MonkeyPatch) -> Library:
    """The test's own copy of ``state``, a project with its library, under ``root``."""
    copy_state(state, root, monkeypatch)
    library = Library(root.resolve())
    _ask_as_recorded(library)
    return library


def _state(monkeypatch: pytest.MonkeyPatch) -> Path:
    def build(work: Path) -> None:
        sample: Sample = make_sample(work, monkeypatch)
        add_library(sample.root)
        library = Library(sample.root)
        library.git("worktree", "add", "-q", "-b", BRANCH, str(library.work), cwd=library.main)
        fill_worktree(sample.root)
        add_ways(sample.root)
        # Every commit of the base is here: the one that a test looks at is not to fetch.
        library.git("fetch", "-q", "--no-recurse-submodules", "origin", "refs/ways/*:refs/ways/*")
        write_files(library.work, {"feature.txt": "mine\n"})
        library.git("add", "feature.txt")
        library.git("commit", "-q", "-m", "a feature")
        library.git("push", "-q", "-u", "origin", BRANCH)

    return built_state("library", build)


def library_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Library:
    """The project with its library and the worktree of a task, a copy of the test's own."""
    return library_copy(_state(monkeypatch), tmp_path, monkeypatch)


def read_only_library(monkeypatch: pytest.MonkeyPatch) -> Library:
    """The same, shared by the tests that only read it: no commit is to fetch, and nothing can be written."""
    return Library(read_only_state(_state(monkeypatch), monkeypatch)[0])
