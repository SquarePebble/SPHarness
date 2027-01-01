"""A real-git fixture for the ``SPHarness/scripts/worktree-setup.sh`` tests, built on the sample project.

:func:`make_repo` builds the sample (``SPHarness/tests/_sample.py``: a bare
``origin`` on the base ``trunk``, its clone, the sample's settings, product
and git identity, git isolated in ``Repo.env`` and in the process
environment) and adds, tracked, a copy of ``SPHarness/scripts/worktree-setup.sh``, of the
two modules that it asks, with the ones that they import, and a
``.gitignore``; then the untracked items a project's worktree brick may
link or copy: ``venv/``, ``config/<x>``, ``.mypy_cache/`` and
``.testmondata``. Without the project's brick ``worktree.sh`` in the clone, the
script links and copies none of them.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS, WORKTREE_SETUP
from SPHarness.tests._sample import SAMPLE_BASE, Sample, make_sample
from SPHarness.tests.conftest import harness_python

BASH = "/bin/bash" if Path("/bin/bash").exists() else (shutil.which("bash") or "bash")

# The modules that the script starts, then those that they import. Their names here also select these tests for a change
# of one.
_MODULES = (
    "harness_submodule.py",
    "harness_env.py",
    "utils.py",
    "task_names.py",
    "project_settings.py",
    "processes.py",
)

_TRACKED = {
    **{f"SPHarness/scripts/{name}": (HARNESS_SCRIPTS / name).read_text(encoding="utf-8") for name in _MODULES},
    # As the harness's own: it is a repository by itself once it is a submodule.
    "SPHarness/.gitignore": "__pycache__/\n",
    "SPHarness/scripts/worktree-setup.sh": WORKTREE_SETUP.read_text(encoding="utf-8"),
    ".gitignore": "venv\nvenv/\nconfig/\n.mypy_cache/\n.testmondata\n__pycache__/\n",
}


@dataclass
class Repo(Sample):
    """The sample, with the worktree script: :attr:`clone` is its main checkout."""

    @property
    def clone(self) -> Path:
        return self.main

    def setup(
        self, branch: str, directory: Path | str | None = None, base: str = SAMPLE_BASE
    ) -> subprocess.CompletedProcess[str]:
        """The script for the task branch ``branch`` on ``base``, in ``directory`` (by default :attr:`worktrees`), after
        the fetch of its caller, ``setup_task.py``."""
        self.git("fetch", "-q", "origin")
        return self.run(branch, str(self.worktrees if directory is None else directory), base)

    def run(self, *args: str, python: str | None = None) -> subprocess.CompletedProcess[str]:
        """The script alone, with ``args``, then the main checkout and the Python that its caller gives."""
        return self.raw(*args, str(self.clone), python or str(harness_python()))

    def raw(self, *args: str) -> subprocess.CompletedProcess[str]:
        """The script alone, with raw arguments. Whatever it answers, no error is on stdout: ``setup_task.py`` shows stderr."""
        result = subprocess.run(
            [BASH, str(self.clone / "SPHarness" / "scripts" / "worktree-setup.sh"), *args],
            cwd=str(self.clone),
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert not [line for line in result.stdout.splitlines() if line.startswith("Error:")], result.stdout
        return result


def make_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    """The sample under ``tmp_path``, plus the tracked script and ``.gitignore``, pushed; untracked seed sources."""
    sample = make_sample(tmp_path, monkeypatch, files=_TRACKED)
    repo = Repo(root=sample.root, origin=sample.origin, main=sample.main, env=sample.env, settings=sample.settings)
    clone = repo.clone

    # Untracked seed sources.
    (clone / "venv" / "bin").mkdir(parents=True)
    (clone / "venv" / "bin" / "python").write_text("#!/bin/sh\nexit 0\n")
    (clone / "config").mkdir()
    (clone / "config" / "secrets.yaml").write_text("x: 1\n")
    (clone / ".mypy_cache").mkdir()
    (clone / ".mypy_cache" / "cache.json").write_text("{}")
    (clone / ".testmondata").write_text("testmon")
    return repo
