"""What the tests of this repository's scripts share: its root, git run apart from the machine's settings, and the
fixtures of the tests of ``scripts/try_harness.py`` (what they build is in ``_trial.py``)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from _trial import LABELS, Tree, make_project, make_tree

from SPHarness.tests import _time_limit
from SPHarness.tests._sample import Sample, run_directory, use_states

# Each test has the limit of time of the harness's.
pytest_runtest_protocol = _time_limit.pytest_runtest_protocol

ROOT = Path(__file__).resolve().parents[2]


def environment() -> dict[str, str]:
    """That of the test (:func:`_isolated`): a program started with it, a nested pytest first, finds nothing of the run
    that started the test, neither its temporary space nor its workers. No global or system git settings (a signing key,
    hooks, another default branch), an identity of its own, and none of the gate's variables: a test that starts a brick
    must not hand it the change set of the run that started the test."""
    return {
        **{key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "SPH_"))},
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }


def run(cwd: Path, *command: str, **variables: str) -> subprocess.CompletedProcess[str]:
    """``command`` in ``cwd`` with ``variables`` set, its output captured; never raises on its exit code."""
    env = {**environment(), **variables}
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True, check=False)


def trap_python(directory: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The terminal's ``PYTHONPATH`` becomes a trap: each Python that reads it writes its arguments, one line, in the file
    given back, empty for now. A Python started isolated writes nothing."""
    trap = directory / "trap"
    trap.mkdir()
    log = trap / "python.log"
    log.touch()
    (trap / "sitecustomize.py").write_text(
        f"import sys\n\nwith open({str(log)!r}, 'a') as log:\n    print(*sys.orig_argv[1:], file=log)\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(trap))
    return log


def git(cwd: Path, *args: str) -> str:
    """``git args`` in ``cwd``, its output stripped; a failure fails the test with git's message."""
    result = run(cwd, "git", *args)
    assert result.returncode == 0, f"git {' '.join(args)}: {result.stderr}"
    return result.stdout.strip()


@pytest.fixture(scope="session", autouse=True)
def _shared_states(tmp_path_factory: pytest.TempPathFactory) -> None:
    """The tree and the projects are built once per run, inside the first test that needs each (``_sample.py``)."""
    use_states(run_directory(tmp_path_factory))


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A fake ``gh`` and a fake ``claude``, logged in, first on ``PATH``, the bricks' log, no worker for a nested pytest, no change set handed down,
    the machine's lock and temporary space of the test's own, and a temporary working directory."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text(f"#!/bin/sh\necho '{json.dumps([{'name': name} for name in LABELS])}'\n", encoding="utf-8")
    gh.chmod(0o755)
    claude = bin_dir / "claude"
    claude.write_text("#!/bin/sh\necho '{\"loggedIn\": true}'\n", encoding="utf-8")
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("SAMPLE_LOG", str(tmp_path / "bricks.log"))
    # Git reads no configuration of the developer; make_sample sets its own later, which holds the same.
    gitconfig = tmp_path / "gitconfig"
    gitconfig.write_text('[advice]\n\tdetachedHead = false\n[protocol "file"]\n\tallow = always\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gitconfig))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    # The system's temporary space is the test's own: the trial makes its copies there.
    temp = tmp_path / "temp"
    temp.mkdir()
    monkeypatch.setenv("TMPDIR", str(temp))
    monkeypatch.setattr(tempfile, "tempdir", None)
    # The trial's harness checks and verify.sh run pytest with -n auto inside these tests, which already share the cores:
    # it runs its tests itself.
    monkeypatch.setenv("PYTEST_XDIST_AUTO_NUM_WORKERS", "0")
    # The machine's lock of heavy runs is the test's own, under its HOME: no trial of a test takes, or skips, the lock
    # of the run that started the tests.
    for name in ("SPH_BASE", "SPH_CHANGED_FILES", "SPH_VERIFY_LOCK", "SPH_VERIFY_LOCK_HELD", "VIRTUAL_ENV"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(name, raising=False)
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    yield


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return make_tree(tmp_path / "tree")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    return make_project(tmp_path / "project", monkeypatch)
