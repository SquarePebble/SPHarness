"""The programs played in the process of the tests say what the real ones do (``SPHarness/tests/_in_process.py``)."""

from __future__ import annotations

import os
import signal
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._in_process import Machine
from SPHarness.tests.conftest import FakeClaude


def test_a_played_claude_is_the_one_of_path(machine: Machine, fake_claude: FakeClaude, tmp_path: Path) -> None:
    """The same answers, codes, logs and records, but for the process: its number, and the time that it takes."""
    fake_claude.agents([{"id": "a"}])
    fake_claude.fail_rm("a")
    steps: list[dict] = [{"say": "one"}, {"sleep": 0.01}, {"text": "two"}, {"exit": 3}]
    fake_claude.script(phase=[{"init": None}, *steps], usage=steps)
    phase = ["claude", "-p", "--permission-mode", "auto", "--session-id", "s"]
    told = []
    for real in (True, False):
        machine.real, logged = real, (len(fake_claude.calls()), len(fake_claude.runs()))
        said: list[Any] = []
        for command in (
            ["claude", "agents"],
            ["claude", "rm", "a"],
            ["claude", "rm", "b"],
            phase,
            ["claude", "-p", "/usage"],
        ):
            done = subprocess.run(
                command, cwd=tmp_path, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False
            )
            said.append((done.returncode, done.stdout, done.stderr))
        runs = [
            {key: run[key] for key in run if key not in ("pid", "group")} for run in fake_claude.runs()[logged[1] :]
        ]
        told.append((said, fake_claude.calls()[logged[0] :], runs))
    assert told[0] == told[1]
    assert [code for code, _, _ in told[1][0]] == [0, 1, 0, 3, 3]


def test_a_played_process_ends_by_its_signal_and_by_the_clock(machine: Machine, fake_claude: FakeClaude) -> None:
    from launchers import sessions  # type: ignore[import-not-found]

    fake_claude.script(probe=[{"text": "one"}, {"sleep": 600}, {"text": "two"}])
    with pytest.raises(subprocess.TimeoutExpired) as stopped:
        subprocess.run(["claude", "-p"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
    assert stopped.value.output == b"one\n" and machine.clock.monotonic() == 30
    process = subprocess.Popen(["claude", "-p"], stdin=subprocess.DEVNULL, start_new_session=True)
    assert sessions.process_started(process.pid)
    os.killpg(process.pid, signal.SIGTERM)
    assert (process.wait(), sessions.process_started(process.pid)) == (-signal.SIGTERM, None)
    with pytest.raises(ProcessLookupError):
        os.kill(process.pid, 0)
