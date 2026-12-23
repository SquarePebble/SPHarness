"""Tests for ``SPHarness/scripts/epic_session.py`` — the session that leads an epic.

The script runs as a subprocess from a worktree of the sample project, with the fake ``claude`` of the conftest first
on ``PATH``: what it lists, what it starts and the directory each call ran in are the fake's.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_PREFIX, Sample
from SPHarness.tests.conftest import FakeClaude

SCRIPT = HARNESS_SCRIPTS / "epic_session.py"
TITLE = "Recipe search for the whole family"
NAME = f"{SAMPLE_PREFIX}_47 epic recipe search for"
ARGV = ["--bg", "-n", NAME, "--remote-control", NAME, "/sph-epic 47"]


def _run(cwd: Path, *args: str) -> tuple[int, dict[str, Any]]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), *args], cwd=str(cwd), capture_output=True, text=True, check=False
    )
    return result.returncode, json.loads(result.stdout)


def _bg_calls(fake_claude: FakeClaude) -> list[tuple[list[str], str]]:
    return [
        (call, cwd) for call, cwd in zip(fake_claude.calls(), fake_claude.cwds(), strict=True) if call[:1] == ["--bg"]
    ]


def _main(sample: Sample) -> str:
    return os.path.realpath(sample.main)


def test_it_starts_the_session_in_the_main_checkout(
    sample: Sample, sample_worktree: Path, fake_claude: FakeClaude
) -> None:
    fake_claude.background("e1c2")

    rc, out = _run(sample_worktree, "--issue", "47", "--title", TITLE)

    assert rc == 0
    assert out["session"] == "e1c2"
    assert out["name"] == NAME
    assert out["launch_error"] is None
    assert "e1c2" in out["message"]
    [(call, cwd)] = _bg_calls(fake_claude)
    assert call == ARGV
    assert os.path.realpath(cwd) == _main(sample)


@pytest.mark.parametrize("alive", [{"pid": 4242, "status": "idle"}, {}], ids=["runs", "waits with no process"])
def test_a_session_of_that_name_that_is_listed_is_not_started_twice(
    sample: Sample, sample_worktree: Path, fake_claude: FakeClaude, alive: dict[str, object]
) -> None:
    """One whose process Claude Code stopped while it waited is woken by opening it: a second one would lead the epic
    beside it."""
    fake_claude.background("e1c2")
    entry = {"id": "ab12", "sessionId": "ab12-full", "name": NAME, "cwd": str(sample.main), "state": "blocked"}
    fake_claude.agents([{**entry, **alive}])

    rc, out = _run(sample_worktree, "--issue", "47", "--title", TITLE)

    assert rc == 0
    assert (out["session"], out["launch_error"]) == ("ab12", None)
    assert "already running" in out["message"]
    assert _bg_calls(fake_claude) == []


def test_a_listing_that_cannot_be_read_starts_nothing(
    sample: Sample, sample_worktree: Path, fake_claude: FakeClaude
) -> None:
    fake_claude.background("e1c2")
    fake_claude.agents("not json")

    rc, out = _run(sample_worktree, "--issue", "47", "--title", TITLE)

    assert rc == 0
    assert out["session"] is None
    assert "claude agents --json" in out["launch_error"]
    assert "/sph-epic 47" in out["message"]
    assert f"cd {_main(sample)}" in out["message"] or f"cd {sample.main}" in out["message"]
    assert _bg_calls(fake_claude) == []


def test_a_launch_that_fails_gives_the_line_to_start_it_by_hand(
    sample: Sample, sample_worktree: Path, fake_claude: FakeClaude
) -> None:
    rc, out = _run(sample_worktree, "--issue", "47", "--title", TITLE)

    assert rc == 0
    assert out["session"] is None
    assert out["launch_error"]
    assert "/sph-epic 47" in out["message"]
    assert len(_bg_calls(fake_claude)) == 1


def test_bad_arguments_stop_it_before_anything_runs(sample_worktree: Path, fake_claude: FakeClaude) -> None:
    for args in (["--issue", "0", "--title", TITLE], ["--issue", "47", "--title", " "], ["--issue", "47"]):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), *args], cwd=str(sample_worktree), capture_output=True, text=True, check=False
        )
        assert result.returncode == 2, args
    assert fake_claude.calls() == []
