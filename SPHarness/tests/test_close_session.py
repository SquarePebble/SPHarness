"""``SPHarness/scripts/close_session.py``: a session of a task is closed, and no other one.

``claude`` is the fake on ``PATH``: what the script ran is read in its log.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample
from SPHarness.tests.conftest import FakeClaude, write_harness_python, write_settings

ISSUE = 42


class Closing:
    """The sample, whose task 42 has a recorded session, ``aaaa1111``, and the calls of the script on it."""

    def __init__(self, sample: Sample, claude: FakeClaude, capsys: pytest.CaptureFixture[str]) -> None:
        from launchers import sessions  # type: ignore[import-not-found]

        self.main, self.claude, self._capsys = sample.main, claude, capsys
        self.worktree = sample.main.parent / f"{sample.main.name}-worktrees" / f"SMP_{ISSUE}"
        self.record_path = sessions.record_path(sample.main, ISSUE)
        record = sessions.empty()
        sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan a b")
        sessions.save(self.record_path, record)

    def listed(self, sid: str, cwd: Path) -> dict:
        return {"id": sid, "sessionId": f"{sid}-full", "kind": "background", "name": "a b", "cwd": str(cwd)}

    def call(self, *args: str) -> tuple[int, dict]:
        import close_session  # type: ignore[import-not-found]

        try:
            code = close_session.main(["--issue", str(ISSUE), *args])
        except SystemExit as stopped:
            code = int(stopped.code or 0)
        out = json.loads(self._capsys.readouterr().out)
        assert set(out) == {"closed", "message"} and out["message"]
        assert out["closed"] is (code == 0)
        return code, out

    def changes(self) -> list[list[str]]:
        """What the script ran of ``claude``, but the listing."""
        return [call for call in self.claude.calls() if call != ["agents", "--json", "--all"]]


@pytest.fixture
def closing(
    request: pytest.FixtureRequest,
    fake_claude: FakeClaude,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Closing:
    """Run from a directory outside the repository, as every test is: the script finds it from its own path. The sample is
    the one that the tests share, or, for a test that ``writes``, a copy."""
    sample: Sample = request.getfixturevalue("sample" if "writes" in request.fixturenames else "still_sample")
    import close_session  # type: ignore[import-not-found]

    monkeypatch.setattr(close_session, "REPO_ROOT", sample.main)
    return Closing(sample, fake_claude, capsys)


def test_a_session_of_the_task_is_closed(closing: Closing) -> None:
    """The recorded one, wherever it is; and, once the finish has deleted the record and the worktree, the one listed
    in that worktree or below it."""
    closing.claude.agents([closing.listed("aaaa1111", closing.main)])
    assert closing.call("aaaa1111")[0] == 0
    closing.record_path.unlink()
    beneath = closing.listed("cccc3333", closing.worktree / "docs")
    closing.claude.agents([closing.listed("bbbb2222", closing.worktree), beneath])
    assert not closing.worktree.exists()
    assert closing.call("bbbb2222")[0] == 0
    assert closing.call("cccc3333")[0] == 0
    assert closing.changes() == [["rm", "aaaa1111"], ["rm", "bbbb2222"], ["rm", "cccc3333"]]


@pytest.mark.parametrize(
    "given",
    ["dddd4444", "eeee5555", "ffff6666", "aaaa", "bbbb2222-full", "9999aaaa", "--discard-unpushed", "-- --all", ""],
    ids=["another task", "the main checkout", "a name that only starts the same", "cut short", "a full id", "unknown",
         "an option", "an option as the id", "empty"],
)  # fmt: skip
def test_any_other_id_is_refused(closing: Closing, given: str) -> None:
    closing.claude.agents(
        [
            closing.listed("aaaa1111", closing.worktree),
            closing.listed("bbbb2222", closing.worktree),
            closing.listed("dddd4444", closing.worktree.with_name("SMP_43")),
            closing.listed("eeee5555", closing.main),
            closing.listed("ffff6666", closing.worktree.with_name("SMP_420")),
        ]
    )
    code, _out = closing.call(*(given.split() or [""]))
    assert code == (2 if given == "--discard-unpushed" else 1)  # the parser refuses an option
    assert closing.changes() == []


def test_a_recorded_session_gone_from_the_list_is_closed(closing: Closing) -> None:
    """Closed earlier. An id that nothing holds is not: a wrong one would read as closed."""
    closing.claude.agents([])
    assert closing.call("aaaa1111")[0] == 0
    code, out = closing.call("bbbb2222")
    assert code == 1 and "no such session is listed" in out["message"]
    assert closing.changes() == []


def test_a_list_that_cannot_be_read_closes_nothing(closing: Closing) -> None:
    closing.claude.agents("{not json")
    assert closing.call("aaaa1111")[0] == 1
    assert closing.changes() == []


def test_a_removal_that_fails_is_said(closing: Closing) -> None:
    closing.claude.agents([closing.listed("aaaa1111", closing.worktree)])
    closing.claude.fail_rm("aaaa1111")
    code, out = closing.call("aaaa1111")
    assert code == 1 and "the removal failed" in out["message"]


def test_its_own_session_is_closed_detached(closing: Closing, monkeypatch: pytest.MonkeyPatch) -> None:
    """A child of the session would die with it, before the session has left the list."""
    from launchers import claude_cli  # type: ignore[import-not-found]

    detached: list[str] = []
    monkeypatch.setattr(claude_cli, "remove_session_detached", detached.append)
    monkeypatch.setenv("CLAUDE_JOB_DIR", "/x/.claude/jobs/aaaa1111")
    closing.claude.agents([closing.listed("aaaa1111", closing.worktree)])
    assert closing.call("aaaa1111")[0] == 0
    assert detached == ["aaaa1111"] and closing.changes() == []


def _copied(tree: Path) -> Path:
    """The scripts, copied in ``tree``: a script finds its project from its own path."""
    scripts = tree / "SPHarness" / "scripts"
    ignored = shutil.ignore_patterns("__pycache__", "agent_templates")
    shutil.copytree(HARNESS_SCRIPTS, scripts, ignore=ignored, dirs_exist_ok=True)
    return scripts


@pytest.mark.parametrize("built", [True, False], ids=["built", "missing"])
@pytest.mark.usefixtures("writes")
def test_a_python_that_is_too_old_hands_over_to_the_harness_one(closing: Closing, tmp_path: Path, built: bool) -> None:
    """The home directory's ``python``, where the session of a finish runs it, may be older than the project's."""
    scripts, log = _copied(closing.main), tmp_path / "handed"
    (scripts / ".python-version").write_text("99.0\n", encoding="utf-8")
    if built:
        write_harness_python(closing.main, f'#!/bin/sh\necho "$@" > "{log}"\n')
    given = [str(scripts / "close_session.py"), "--issue", str(ISSUE), "aaaa1111"]
    result = subprocess.run([sys.executable, *given], cwd=tmp_path, capture_output=True, text=True, check=False)
    if built:
        assert (result.returncode, log.read_text(encoding="utf-8").split()) == (0, ["-E", "-s", *given])
    else:
        assert result.returncode == 1
        out = json.loads(result.stdout)
        assert out["closed"] is False and "harness_env.py --setup" in out["message"]
    assert closing.claude.calls() == []


@pytest.mark.usefixtures("writes")
def test_the_script_runs_from_outside_the_repository(closing: Closing, tmp_path: Path) -> None:
    """As the session of a finish does: its shell is in the home directory, its worktree gone. The settings read are
    those of the project that holds the script."""
    scripts = _copied(closing.main)
    outside = tmp_path / "home"
    outside.mkdir()
    closing.record_path.unlink()
    closing.claude.agents([closing.listed("bbbb2222", closing.worktree)])
    command = [sys.executable, str(scripts / "close_session.py"), "--issue", str(ISSUE), "bbbb2222"]
    result = subprocess.run(command, cwd=outside, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert closing.changes() == [["rm", "bbbb2222"]]
    write_settings(closing.main, "not json")
    result = subprocess.run(command, cwd=outside, capture_output=True, text=True, check=False)
    assert (result.returncode, json.loads(result.stdout)["error"]) == (2, "bad project settings")
    assert closing.changes() == [["rm", "bbbb2222"]]
