"""The fixtures of the tests of ``scripts/try_harness.py``; what they build is in ``_trial.py``."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from _trial import LABELS, Tree, gate_helpers, make_project, make_tree

from SPHarness.tests._paths import HARNESS_DIR
from SPHarness.tests._sample import Sample


@pytest.fixture(scope="session")
def harness(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of this repository's ``SPHarness/``, made once: the trees copy it."""
    root = tmp_path_factory.mktemp("harness")
    gate_helpers.copy_harness(HARNESS_DIR, root)
    return root / HARNESS_DIR.name


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A fake ``gh`` first on ``PATH``, the bricks' log, one worker for a nested pytest, no change set handed down,
    and a temporary working directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!/bin/sh\necho '{json.dumps([{'name': name} for name in LABELS])}'\n", encoding="utf-8")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("SAMPLE_LOG", str(tmp_path / "bricks.log"))
    # Git reads no configuration of the developer; make_sample sets its own later, which holds the same.
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text('[advice]\n\tdetachedHead = false\n[protocol "file"]\n\tallow = always\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    # The trial's harness checks run pytest with -n auto inside these tests, which already share the cores.
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "1")
    for name in ("SPH_BASE", "SPH_CHANGED_FILES", "VIRTUAL_ENV", "PYTHONPATH"):
        monkeypatch.delenv(name, raising=False)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(name, raising=False)
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    yield


@pytest.fixture
def tree(tmp_path: Path, harness: Path) -> Tree:
    return make_tree(tmp_path / "tree", harness)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    return make_project(tmp_path / "project", monkeypatch)
