"""No test of ``SPHarness/tests`` can reach a real session, the repository's own sessions directory, GitHub, or the
developer's settings of git; and a stopped run leaves no fake ``claude`` behind."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from SPHarness.tests import _fake_claude
from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample, write_files
from SPHarness.tests.conftest import (
    SESSION_VARIABLES,
    FakeClaude,
    run_small_harness,
    write_step,
)


def _child(code: str) -> str:
    """What a Python child process prints: it inherits the test's environment."""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def test_claude_is_a_fake_also_in_a_child_process() -> None:
    found = _child("import shutil; print(shutil.which('claude'))")
    assert found == shutil.which("claude")
    assert _fake_claude.MARK in Path(found).read_text(encoding="utf-8")
    listing = _child(
        "import subprocess; print(subprocess.run(['claude', 'agents', '--json', '--all'], "
        "capture_output=True, text=True).stdout)"
    )
    assert json.loads(listing) == []


def test_the_session_variables_are_cleared() -> None:
    code = f"import os; print([os.environ.get(name) for name in {list(SESSION_VARIABLES)!r}])"
    assert _child(code) == str([None] * len(SESSION_VARIABLES))


def test_the_sessions_directory_is_temporary_also_in_a_child_process(sample: Sample) -> None:
    """Asked for a repository, a child process gets no directory of that repository's, its git directory included."""
    code = (
        f"import sys; sys.path.insert(0, {str(HARNESS_SCRIPTS)!r}); "
        "from launchers import sessions; "
        f"print(sessions.sessions_dir({str(sample.main)!r}))"
    )
    directory = Path(_child(code))
    assert not directory.resolve().is_relative_to(sample.root)
    without = code.replace("import sys;", "import os, sys; del os.environ['SPH_SESSIONS_DIR'];", 1)
    assert Path(_child(without)).resolve().is_relative_to(sample.main / ".git"), "the sample proves nothing"


def test_a_fake_claude_ends_with_the_run_that_started_it(
    fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever stopped that run, ``SIGKILL`` included: the fake looks for its process, whose pid it is given."""
    given = os.environ.get("SPH_FAKE_CLAUDE_OWNER")
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait()
    fake_claude.script(probe=[{"sleep": 30}])
    monkeypatch.setenv("SPH_FAKE_CLAUDE_OWNER", str(ended.pid))
    start = time.monotonic()
    subprocess.run(["claude", "-p"], stdin=subprocess.DEVNULL, check=False)
    assert time.monotonic() - start < 10
    assert given == str(os.getpid())


def test_gh_is_a_fake_that_refuses() -> None:
    result = subprocess.run(["gh", "label", "list"], capture_output=True, text=True, check=False)
    assert "the harness's tests reach no GitHub" in result.stderr
    assert result.returncode == 1


@pytest.mark.parametrize(
    "machine",
    [
        pytest.param({"GIT_CONFIG_GLOBAL": "developer.gitconfig"}, id="a file"),
        pytest.param(
            {
                "GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_KEY_0": "commit.gpgsign",
                "GIT_CONFIG_VALUE_0": "true",
                "GIT_CONFIG_KEY_1": "gpg.program",
                "GIT_CONFIG_VALUE_1": "false",
            },
            id="the environment",
        ),
        pytest.param({"GIT_CONFIG_PARAMETERS": "'commit.gpgsign=true' 'gpg.program=false'"}, id="git -c"),
        pytest.param({"GIT_TEMPLATE_DIR": "template"}, id="a template"),
    ],
)
def test_git_reads_no_settings_of_the_developer(
    small_harness: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: dict[str, str]
) -> None:
    """A run of the tests on a machine whose settings sign each commit, with a program that fails, or give each new
    repository a hook that refuses it: a test commits, in a repository of another user too."""
    commits = """\
import subprocess

from SPHarness.tests.conftest import git_commit_all


def test_it_commits(tmp_path, monkeypatch):
    subprocess.run(["git", "init", "-q", str(tmp_path / "repo")], check=True)
    git_commit_all(tmp_path / "repo")
    # What git's own tests use: every repository is another user's, which only a setting declares safe.
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    git_commit_all(tmp_path / "repo")
"""
    signs = "[commit]\n\tgpgsign = true\n[gpg]\n\tprogram = false\n"
    write_files(small_harness, {"SPHarness/tests/test_commits.py": commits})
    write_files(tmp_path, {"developer.gitconfig": signs})
    write_step(tmp_path, "template/hooks/pre-commit", "#!/bin/sh\nexit 1\n")
    for name, value in machine.items():
        monkeypatch.setenv(name, str(tmp_path / value) if (tmp_path / value).exists() else value)
    result = run_small_harness(small_harness)
    assert result.returncode == 0, result.stdout
