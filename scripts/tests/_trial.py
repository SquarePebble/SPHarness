"""What the tests of ``scripts/try_harness.py`` share: a task tree of this repository, the projects it tries, a fake ``gh``.

No test reaches the network or a real project. Everything is built in the
test's temporary directory:

- :func:`make_tree`: a task tree, a git checkout that holds the command and a
  copy of this repository's ``SPHarness/``, the harness that is tried; a test
  changes that copy to try another harness. Its ``.sph/venv`` runs the
  interpreter of the tests, which has the harness's packages.
- :func:`make_project`: a complete sample project (``SPHarness/tests/_sample.py``)
  with a local origin, the harness as a plain directory or as a submodule.
- ``gh`` is a fake first on ``PATH``: it answers the labels of the lanes.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DIR
from SPHarness.tests._sample import (
    SAMPLE_BRICKS,
    SAMPLE_ENTRY_FILES,
    Sample,
    make_sample,
    make_submodule,
    write_files,
)

COMMAND = Path(__file__).resolve().parents[1] / "try_harness.py"
LABELS = ["kind:bug", "kind:feature", "target:product", "target:factory"]
# The sample's own prefix is in the harness's tests, whose project checks would find it there: a tried project has one
# that the harness never writes.
SETTINGS = {"project_prefix": "QZT"}
IDENTITY = ("-c", "user.name=Tree Author", "-c", "user.email=tree@example.invalid")
# The parts of a task tree that are not the tried harness: what git and the tools leave beside the code.
_CACHES = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".git")


def git(where: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """``git <args>`` in ``where``, as a fixed author, in the isolated environment of the process."""
    return subprocess.run(["git", *IDENTITY, *args], cwd=str(where), capture_output=True, text=True, check=check)


def write_python(tree: Path) -> None:
    """``<tree>/.sph/venv/bin/python``: a wrapper of the tests' interpreter, which has the harness's packages."""
    python = tree / ".sph" / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(0o755)


@dataclass
class Tree:
    """A task tree of this repository: the command, the harness it tries, and how to run it."""

    root: Path

    @property
    def harness(self) -> Path:
        return self.root / "SPHarness"

    @property
    def trial(self) -> Path:
        """The local folder, in the main checkout of the repository."""
        main = Path(git(self.root, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()).parent
        return main / ".trial"

    @property
    def work(self) -> Path:
        """This tree's directory under ``.trial/work/``."""
        return self.trial / "work" / self.root.name

    def list_projects(self, *lines: str | Path) -> None:
        """Write the list ``.trial/projects``."""
        listing = self.trial / "projects"
        listing.parent.mkdir(parents=True, exist_ok=True)
        listing.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    def change(self, relative: str, old: str, new: str) -> None:
        """Change the tried harness: ``old`` becomes ``new`` in ``SPHarness/<relative>``."""
        path = self.harness / relative
        text = path.read_text(encoding="utf-8")
        assert old in text, f"{old!r} is not in {path}"
        path.write_text(text.replace(old, new), encoding="utf-8")

    def start(self, *args: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [sys.executable, str(self.root / "scripts" / "try_harness.py"), *args],
            cwd=str(self.root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def run(self, *args: str) -> Trial:
        process = self.start(*args)
        out, err = process.communicate(timeout=600)
        return Trial(process.returncode, out, err)

    def worktree(self, name: str) -> Tree:
        """Another task tree of the same repository, a worktree beside this one."""
        other = self.root.parent / name
        git(self.root, "worktree", "add", "-q", "--detach", str(other))
        write_python(other)
        return Tree(other)


@dataclass
class Trial:
    """A finished run of the command."""

    code: int
    out: str
    err: str

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()

    def steps(self) -> dict[str, str]:
        """The verdict of each step, by its name, for a run of one project."""
        verdicts: dict[str, str] = {}
        for line in self.lines:
            for verdict in ("ok", "FAIL", "skipped"):
                if line.startswith(f"  {verdict} "):
                    name = line[len(verdict) + 3 :].strip().split(" — ")[0].removesuffix(" (none)")
                    verdicts[name] = verdict
        return verdicts


def make_tree(root: Path, harness: Path) -> Tree:
    """A task tree ``root``: a git repository, one commit, that holds the command and a copy of ``harness``."""
    root.mkdir(parents=True)
    shutil.copytree(harness, root / "SPHarness", symlinks=True, ignore=_CACHES)
    (root / "scripts").mkdir()
    shutil.copy2(COMMAND, root / "scripts" / "try_harness.py")
    (root / ".gitignore").write_text(".sph/venv\n.trial/\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the tree")
    write_python(root)
    return Tree(root)


def make_project(
    root: Path, monkeypatch: pytest.MonkeyPatch, *, submodule: bool = False, files: dict[str, str] | None = None
) -> Sample:
    """A complete sample project under ``root``, its main checkout ``<root>/repo``: the harness of this repository in
    ``SPHarness/``, what ``sync_project.py`` writes, the bricks, the entry files and ``files``; pushed to its origin. The
    main checkout holds ``local.txt``, untracked, which its worktree brick copies."""
    sample = make_sample(
        root, monkeypatch, settings=SETTINGS, files={**SAMPLE_BRICKS, **SAMPLE_ENTRY_FILES, **(files or {})}
    )
    shutil.copytree(HARNESS_DIR, sample.main / "SPHarness", symlinks=True, ignore=_CACHES)
    subprocess.run(
        [sys.executable, "SPHarness/scripts/sync_project.py"], cwd=str(sample.main), check=True, capture_output=True
    )
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the harness")
    sample.git("push", "-q")
    if submodule:
        make_submodule(sample.root, sample.main)
    write_files(sample.main, {"local.txt": "only in the main checkout\n"})
    return sample
