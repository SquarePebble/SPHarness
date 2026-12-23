"""Tests for ``SPHarness/scripts/run_phase.py``: a phase of a task run as a ``claude -p`` process.

``claude`` is the fake of ``conftest.py``: it plays the turns a test scripts (``phase:<mode>``, ``resume``) and
records each run. A turn that must still work when the test acts is started by the script run as a process of its
own, as the orchestrator runs it.
"""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample, write_files
from SPHarness.tests.conftest import FakeClaude

ISSUE = 7
MODEL = "claude-test-1"
STARTED = "[orchestrator]\n\nStart the create-plan phase."
TAKEN_OVER = "a take-over stopped it"
NOT_ENDED = "the turn did not end"


def done(text: str = "[phase: report] create-plan · #7", denials: list | None = None) -> dict:
    return {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "api_error_status": None,
        "result": text,
        "permission_denials": denials or [],
    }


def denial(tool: str, **given: Any) -> dict:
    return {"tool_name": tool, "tool_use_id": "toolu_1", "tool_input": given}


QUESTION = [{"init": None}, {"say": "Let me look."}, done("[phase: question] create-plan · #7")]


class Phases:
    """The sample's main checkout and a worktree, and the calls of the script from the main checkout."""

    def __init__(self, sample: Sample, work: Path, claude: FakeClaude, capsys: pytest.CaptureFixture[str]) -> None:
        self.main, self.work, self.claude, self._capsys = sample.main, work, claude, capsys
        from launchers import sessions  # type: ignore[import-not-found]

        self.sessions = sessions
        self.record_path = sessions.record_path(work, ISSUE)
        record = sessions.empty()
        record["short_name"] = "a b"
        sessions.save(self.record_path, record)

    def call(self, *args: str, stdin: str = "") -> tuple[int, dict]:
        import run_phase  # type: ignore[import-not-found]

        sys.stdin = io.StringIO(stdin)
        try:
            code = run_phase.main(["--work-dir", str(self.work), "--issue", str(ISSUE), *args])
        finally:
            sys.stdin = sys.__stdin__
        out = self._capsys.readouterr().out
        return code, json.loads(out)

    def background(self, *args: str, stdin: str | None = None) -> subprocess.Popen[str]:
        """The script run as a process of its own, as the orchestrator's background command."""
        process = subprocess.Popen(
            [sys.executable, str(HARNESS_SCRIPTS / "run_phase.py"), "--work-dir", str(self.work), "--issue",
             str(ISSUE), *args],
            cwd=self.main,
            stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )  # fmt: skip
        if process.stdin is not None:
            process.stdin.write(stdin or "")
            process.stdin.close()
        return process

    def record(self) -> dict:
        return self.sessions.load(self.record_path)

    def run(self, index: int = -1) -> dict:
        return self.sessions.runs(self.record())[index]

    def working(self, timeout: float = 20) -> dict:
        """The run, once a turn of it works."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            runs = self.sessions.runs(self.record())
            if runs and runs[-1]["pid"] is not None:
                return runs[-1]
            time.sleep(0.05)
        raise AssertionError("no turn works")

    def outcome_file(self, session_id: str) -> Path:
        return self.record_path.with_name(f"{self.record_path.stem}.runs") / f"{session_id}.outcome.json"


@pytest.fixture
def phases(
    sample: Sample,
    sample_worktree: Path,
    fake_claude: FakeClaude,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Phases:
    import run_phase  # type: ignore[import-not-found]

    monkeypatch.chdir(sample.main)
    for name, value in {"POLL_S": 0.02, "EXIT_S": 2, "CHECK_S": 0}.items():
        monkeypatch.setattr(run_phase, name, value)
    fake_claude.agents([])
    return Phases(sample, sample_worktree, fake_claude, capsys)


def _ended(process: subprocess.Popen[str]) -> dict:
    out, err = process.communicate(timeout=60)
    assert process.returncode == 0, err
    return json.loads(out)


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _until(check: Callable[[], bool], timeout: float = 20) -> None:
    deadline = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


# --------------------------------------------------------------------------- #
# Start, resume, wait
# --------------------------------------------------------------------------- #


def test_start_runs_the_phase_detached_in_auto_mode(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    code, out = phases.call("--start", "/create-plan", "--model", MODEL)
    assert code == 0
    [run] = phases.claude.runs()
    session_id = run["args"][run["args"].index("--session-id") + 1]
    assert out == {
        "session_id": session_id,
        "phase": "create-plan",
        "ok": True,
        "result": "[phase: question] create-plan · #7",
        "permission_mode": "auto",
        "denied": [],
        "error": None,
        "warnings": [],
    }
    args = run["args"]
    assert args[:1] == ["-p"]
    assert args[args.index("--agent") + 1] == "sph-create-plan"
    assert args[args.index("--model") + 1] == MODEL
    assert args[args.index("--permission-mode") + 1] == "auto"
    assert args[args.index("--permission-prompts") + 1] == "none"
    # Its conversation is kept, and it loads the MCP servers of a session.
    assert "--no-session-persistence" not in args and "--strict-mcp-config" not in args
    assert run["stdin"] == STARTED
    assert Path(run["cwd"]).resolve() == phases.work.resolve()
    assert run["group"] == run["pid"]  # detached: a process session of its own
    assert run["wait"] == "3600000"
    assert phases.record()["runs"] == [
        {
            "phase": "create-plan",
            "session_id": session_id,
            "pid": None,
            "started": None,
            "model": MODEL,
            "permission_mode": "auto",
            "taken_over": None,
        }
    ]


def test_resume_keeps_the_run_and_allows_a_rule_for_one_turn(phases: Phases) -> None:
    refused = [denial("Bash", command="git push origin x", description="d"), denial("Write", file_path="/a/b.md"),
               denial("Grep", pattern="x", path="/a/"), denial("Read", file_path="/a/c.md"),
               denial("Edit", file_path="/app/[slug]/p?.tsx"), denial("Bash", command="rm -rf dist/*"),
               denial("Bash", command="cd x && git push origin x"),
               denial("WebFetch", url="https://example.com")]  # fmt: skip
    phases.claude.script(phase=QUESTION, resume=[{"init": None}, done("[phase: question] again", refused)])
    _code, started = phases.call("--start", "create-plan", "--model", MODEL)
    session_id = started["session_id"]
    code, out = phases.call("--resume", session_id, "--allow", "Bash(git push origin x)", stdin="The user's answer")
    assert code == 0
    assert out["ok"] is True and out["result"] == "[phase: question] again"
    assert out["denied"] == [
        {
            "tool": "Bash",
            "input": {"command": "git push origin x", "description": "d"},
            "rule": "Bash(git push origin x)",
        },
        {"tool": "Write", "input": {"file_path": "/a/b.md"}, "rule": "Edit(//a/b.md)"},
        {"tool": "Grep", "input": {"pattern": "x", "path": "/a/"}, "rule": "Read(//a/**)"},
        {"tool": "Read", "input": {"file_path": "/a/c.md"}, "rule": "Read(//a/c.md)"},
        # A rule allows that action and nothing wider: a file's pattern characters are escaped, and a command that
        # holds a "*", which a rule reads as "anything", gets none: only a take-over does it.
        {"tool": "Edit", "input": {"file_path": "/app/[slug]/p?.tsx"}, "rule": "Edit(//app/\\[slug]/p\\?.tsx)"},
        {"tool": "Bash", "input": {"command": "rm -rf dist/*"}, "rule": None},
        # A chained command gets its exact rule too: no parsing tells its parts, and the phase runs them again one by
        # one if the whole is refused again.
        {"tool": "Bash", "input": {"command": "cd x && git push origin x"}, "rule": "Bash(cd x && git push origin x)"},
        {"tool": "WebFetch", "input": {"url": "https://example.com"}, "rule": "WebFetch"},
    ]
    turn = phases.claude.runs()[-1]
    args = turn["args"]
    assert args[args.index("--resume") + 1] == session_id
    assert args[args.index("--model") + 1] == MODEL
    assert args[args.index("--permission-mode") + 1] == "auto"
    assert args[args.index("--agent") + 1] == "sph-create-plan"
    assert turn["settings"]["data"] == {"permissions": {"allow": ["Bash(git push origin x)"]}}
    assert turn["stdin"] == "The user's answer"
    # The rule was for that turn only.
    phases.call("--resume", session_id, stdin="Go on.")
    assert "--settings" not in phases.claude.runs()[-1]["args"]
    assert len(phases.sessions.runs(phases.record())) == 1


def test_wait_on_an_ended_turn_prints_its_outcome_at_once(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    code, out = phases.call("--wait", started["session_id"])
    assert (code, {**out, "warnings": []}) == (0, started)  # the warnings are the start's own
    assert len(phases.claude.runs()) == 1


def test_wait_follows_a_working_turn_to_its_end(phases: Phases) -> None:
    phases.claude.script(phase=[{"init": None}, {"sleep": 1}, done("the end")])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    code, out = phases.call("--wait", run["session_id"])
    assert code == 0 and out["ok"] is True and out["result"] == "the end"
    assert _ended(starter) == {**out, "warnings": []}
    assert phases.run()["pid"] is None


def test_wait_on_a_gone_process_writes_that_the_turn_did_not_end(phases: Phases) -> None:
    """The script and the process both stopped: nobody wrote the outcome."""
    phases.claude.script(phase=[{"init": None}, {"say": "Half way."}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    _until(lambda: any(r["name"] == "phase:auto" for r in phases.claude.runs()))
    starter.kill()
    starter.communicate()
    os.killpg(run["pid"], signal.SIGKILL)
    _until(lambda: phases.sessions.process_started(run["pid"]) is None)
    code, out = phases.call("--wait", run["session_id"])
    assert code == 0
    assert out["ok"] is False and out["error"].startswith(NOT_ENDED) and out["result"] == "Half way."
    assert phases.run()["pid"] is None
    assert json.loads(phases.outcome_file(run["session_id"]).read_text(encoding="utf-8")) == out


def test_a_turn_goes_on_after_a_result_until_its_process_ends(phases: Phases) -> None:
    """In ``claude -p``, a ``result`` ends one turn of the agent: the process then runs more of them, for its
    background work (its reviewers' notices), or for a notice left from the turn before, which comes first on a
    resume. The turn is followed to the end of its process, and its outcome is its last answer, with every action
    refused in it. A reply to a late notice never hides the phase's question."""
    git = denial("Bash", command="git push origin x")
    edit = denial("Write", file_path="/a/b.md")
    question = "Round 1 found nothing.\n\n[phase: question] create-plan · #7"
    phases.claude.script(
        phase=[{"init": None}, {"say": "Reviewers started."}, done("", [git]), {"sleep": 3},
               {"say": "All found nothing."}, done(question, [git, edit]),
               done("No response requested.")],
        resume=[done(""), {"init": None}, {"sleep": 3}, done("[phase: report] create-plan · #7")],
    )  # fmt: skip
    code, out = phases.call("--start", "create-plan")
    assert code == 0 and out["ok"] is True and out["result"] == question
    assert [each["rule"] for each in out["denied"]] == ["Bash(git push origin x)", "Edit(//a/b.md)"]
    code, out = phases.call("--resume", out["session_id"], stdin="Go on.")
    assert code == 0 and out["ok"] is True and out["result"] == "[phase: report] create-plan · #7"


def _events_say(phases: Phases, session_id: str, text: str) -> None:
    events = phases.outcome_file(session_id).with_suffix("").with_suffix(".jsonl")
    _until(lambda: text in events.read_text(encoding="utf-8"))


WAITING = [{"init": None}, {"say": "Reviewers started."}, done("Waiting for the reviewers."), {"sleep": 60}, done()]


def test_a_process_stopped_after_a_result_did_not_end_its_turn(phases: Phases) -> None:
    """The process is killed while it waits for its reviewers, after the result of a first turn of the agent: the
    turn was stopped, whatever that result said."""
    phases.claude.script(phase=WAITING)
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    _events_say(phases, run["session_id"], "Waiting for the reviewers.")
    os.killpg(run["pid"], signal.SIGKILL)
    out = _ended(starter)
    assert out["ok"] is False and out["error"].startswith("Claude Code ended without finishing the turn")
    assert out["result"] == "Reviewers started."


def test_wait_on_a_process_gone_after_a_result_writes_that_the_turn_did_not_end(phases: Phases) -> None:
    phases.claude.script(phase=WAITING)
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    _events_say(phases, run["session_id"], "Waiting for the reviewers.")
    starter.kill()
    starter.communicate()
    os.killpg(run["pid"], signal.SIGKILL)
    _until(lambda: phases.sessions.process_started(run["pid"]) is None)
    code, out = phases.call("--wait", run["session_id"])
    assert code == 0 and out["ok"] is False and out["error"].startswith(NOT_ENDED)


def test_wait_on_a_process_gone_after_its_question_gives_the_question(phases: Phases) -> None:
    """The script that followed the turn stopped, and the process ended its turn on its question: a turn whose answer
    holds a line of a phase ended well, and its question is asked."""
    question = "[phase: question] create-plan · #7"
    phases.claude.script(phase=[{"init": None}, done(question), {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    _events_say(phases, run["session_id"], "[phase: question]")
    starter.kill()
    starter.communicate()
    os.killpg(run["pid"], signal.SIGKILL)
    _until(lambda: phases.sessions.process_started(run["pid"]) is None)
    code, out = phases.call("--wait", run["session_id"])
    assert code == 0 and out["ok"] is True and out["result"] == question and out["error"] is None


def test_a_turn_that_runs_the_finish_still_gives_its_report(phases: Phases) -> None:
    """The finish deletes the task's record and the runs' files while its turn works: the turn's report still
    reaches the orchestrator."""
    import shutil

    report = "[phase: report] implement-task · #7"
    phases.claude.script(phase=QUESTION, resume=[{"init": None}, {"say": "Finishing."}, {"sleep": 1}, done(report)])
    _code, started = phases.call("--start", "create-plan")
    resumer = phases.background("--resume", started["session_id"], stdin="Finish it.")
    phases.working()
    _until(lambda: any(r["name"] == "resume:auto" for r in phases.claude.runs()))
    phases.record_path.unlink()
    shutil.rmtree(phases.sessions.runs_dir(phases.record_path))
    out = _ended(resumer)
    assert out["ok"] is True and out["result"] == report and out["error"] is None


def test_a_failed_turn_is_not_ok(phases: Phases) -> None:
    failed = {**done("API Error: overloaded"), "is_error": True}
    phases.claude.script(phase=[{"init": None}, {"say": "Working."}, failed])
    _code, out = phases.call("--start", "create-plan")
    assert out["ok"] is False and out["error"] == "API Error: overloaded" and out["result"] == "Working."


# --------------------------------------------------------------------------- #
# Not in auto mode
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "first",
    [
        [{"init": "default"}, {"sleep": 30}, done("never")],
        [{"text": "auto mode is not available for this account"}, {"exit": 1}],
    ],
    ids=["another mode", "refused before its first event"],
)
def test_a_run_not_in_auto_mode_runs_again_with_edits_allowed(phases: Phases, first: list) -> None:
    phases.claude.script(**{"phase:auto": first, "phase:acceptEdits": QUESTION, "resume": [{"init": None}, done()]})
    code, out = phases.call("--start", "create-plan")
    assert code == 0 and out["ok"] is True and out["permission_mode"] == "acceptEdits"
    names = [run["name"] for run in phases.claude.runs()]
    assert names == ["phase:auto", "phase:acceptEdits"]
    second = phases.claude.runs()[1]["args"]
    assert [run["session_id"] for run in phases.sessions.runs(phases.record())] == [
        second[second.index("--session-id") + 1]
    ]
    assert phases.run()["permission_mode"] == "acceptEdits"
    assert _gone(phases.claude.runs()[0]["pid"])
    # The next turn uses that mode directly.
    phases.call("--resume", out["session_id"], stdin="Go on.")
    resumed = phases.claude.runs()[-1]["args"]
    assert resumed[resumed.index("--permission-mode") + 1] == "acceptEdits"


# --------------------------------------------------------------------------- #
# The take-over
# --------------------------------------------------------------------------- #

TAKE_OVER = '[orchestrator] session SMP_1 epic x\n\nThe user takes over: "mine"'


def test_a_take_over_cuts_a_working_turn_and_starts_the_session(phases: Phases) -> None:
    phases.claude.script(phase=[{"init": None}, {"say": "Reviewing."}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan", "--model", MODEL)
    run = phases.working()
    session_id = run["session_id"]
    _until(lambda: "Reviewing." in phases.outcome_file(session_id).with_suffix("").with_suffix(".jsonl").read_text())
    phases.claude.background("abcd1234")
    phases.claude.agents([{"id": "abcd1234", "sessionId": session_id, "name": "SMP_7 sph-plan a b", "cwd": "/x"}])
    code, out = phases.call("--take-over", session_id, stdin=TAKE_OVER)
    assert code == 0
    assert out["session"] == "abcd1234" and out["stopped"] is True and out["launch_error"] is None
    assert "abcd1234" in out["message"]
    _until(lambda: _gone(run["pid"]))  # stopped; its parent, the script that followed it, reaps it
    # The cut turn's outcome is the take-over's, written once: the script that followed it writes nothing.
    cut = _ended(starter)
    assert cut["ok"] is False and cut["error"] == TAKEN_OVER and cut["result"] == "Reviewing."
    assert {**phases.call("--wait", session_id)[1], "warnings": []} == cut
    title = "SMP_7 sph-plan a b"
    bg = next(call for call in phases.claude.calls() if call[:1] == ["--bg"])
    assert bg == ["--bg", "--resume", session_id, "--agent", "sph-create-plan", "-n", title, "--remote-control",
                  title, "--model", MODEL, "--permission-mode", "auto",
                  f"{TAKE_OVER}\n\nYour turn was cut by this take-over."]  # fmt: skip
    record = phases.record()
    assert record["sessions"] == [{"phase": "create-plan", "id": "abcd1234", "session_id": session_id, "title": title}]
    # A led session: no sweep removes it once its worktree is gone.
    leaders = phases.sessions.leaders(phases.record_path.parent)
    assert leaders == {"abcd1234": {"leader": "SMP_1 epic x", "model": MODEL}}
    assert phases.run()["taken_over"] == session_id and phases.run()["pid"] is None
    # The run is the session's now.
    code, refused = phases.call("--resume", session_id, stdin="Go on.")
    assert code == 1 and refused["error"] == "taken over"


def test_a_take_over_whose_session_did_not_start_still_tells_the_cut(phases: Phases) -> None:
    """The take-over cut the turn, then its session did not start: the run is not resumed beside a session that may
    run, and the take-over that follows tells the session that its turn was cut."""
    phases.claude.script(phase=[{"init": None}, {"say": "Reviewing."}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    session_id = run["session_id"]
    _events_say(phases, session_id, "Reviewing.")
    code, out = phases.call("--take-over", session_id, stdin=TAKE_OVER)
    assert code == 0 and out["session"] is None and out["launch_error"] and out["stopped"] is True
    assert _ended(starter)["error"] == TAKEN_OVER
    code, refused = phases.call("--resume", session_id, stdin="Go on.")
    assert code == 1 and refused["error"] == "taken over"
    phases.claude.background("abcd1234")
    phases.claude.agents([{"id": "abcd1234", "sessionId": session_id, "name": "SMP_7 sph-plan a b", "cwd": "/x"}])
    code, out = phases.call("--take-over", session_id, stdin=TAKE_OVER)
    assert code == 0 and out["session"] == "abcd1234" and out["stopped"] is True
    bg = [call for call in phases.claude.calls() if call[:1] == ["--bg"]][-1]
    assert bg[-1] == f"{TAKE_OVER}\n\nYour turn was cut by this take-over."


def test_a_take_over_of_a_turn_whose_process_died_tells_the_cut(phases: Phases) -> None:
    """The run's process died in the middle of its turn, with the script that followed it (the Mac slept): the
    take-over tells the session that its turn was cut, as when it stops one."""
    phases.claude.script(phase=[{"init": None}, {"say": "Reviewing."}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    session_id = run["session_id"]
    _events_say(phases, session_id, "Reviewing.")
    starter.kill()
    starter.communicate()
    os.killpg(run["pid"], signal.SIGKILL)
    _until(lambda: phases.sessions.process_started(run["pid"]) is None)
    phases.claude.background("abcd1234")
    phases.claude.agents([{"id": "abcd1234", "sessionId": session_id, "name": "SMP_7 sph-plan a b", "cwd": "/x"}])
    code, out = phases.call("--take-over", session_id, stdin=TAKE_OVER)
    assert code == 0 and out["stopped"] is True
    bg = [call for call in phases.claude.calls() if call[:1] == ["--bg"]][-1]
    assert bg[-1] == f"{TAKE_OVER}\n\nYour turn was cut by this take-over."
    assert phases.run()["pid"] is None


def test_a_take_over_of_an_ended_turn_cuts_nothing(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    phases.claude.background("abcd1234")
    code, out = phases.call("--take-over", started["session_id"], stdin=TAKE_OVER)
    assert code == 0 and out["stopped"] is False
    bg = next(call for call in phases.claude.calls() if call[:1] == ["--bg"])
    assert bg[-1] == TAKE_OVER
    assert "--model" not in bg
    code, again = phases.call("--take-over", started["session_id"], stdin=TAKE_OVER)
    assert code == 1 and again["error"] == "taken over"


# --------------------------------------------------------------------------- #
# The refusals: nothing run
# --------------------------------------------------------------------------- #


def test_the_refusals_run_nothing(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    assert phases.call("--start", "nope")[0] == 1
    for action in ("--resume", "--wait", "--take-over"):
        code, out = phases.call(action, "no-such-run", stdin="x")
        assert (code, out["error"]) == (1, "no such run")
    assert phases.claude.runs() == []
    _code, started = phases.call("--start", "create-plan")
    code, out = phases.call("--resume", started["session_id"], stdin="  \n")
    assert (code, out["error"]) == (1, "empty message")
    assert len(phases.claude.runs()) == 1


def test_no_start_and_no_resume_beside_a_working_run(phases: Phases) -> None:
    phases.claude.script(phase=[{"init": None}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    try:
        code, out = phases.call("--start", "implement-task")
        assert (code, out["error"]) == (1, "a run works")
        code, out = phases.call("--resume", run["session_id"], stdin="Go on.")
        assert (code, out["error"]) == (1, "a run works")
        assert len(phases.claude.runs()) == 1
    finally:
        os.killpg(run["pid"], signal.SIGKILL)
        starter.communicate(timeout=60)


@pytest.mark.parametrize(
    ("name", "recorded", "refused"),
    [
        ("someone's session", False, True),
        ("SMP_7 sph-plan a b", False, True),
        ("SMP_7 sph-plan a b", True, True),
        ("SMP_7 sph-implem a b", True, False),
    ],
    ids=["unknown", "same phase, by hand", "same phase, recorded", "another phase, recorded"],
)
def test_start_beside_a_session_open_in_the_worktree(phases: Phases, name: str, recorded: bool, refused: bool) -> None:
    """A recorded session of another phase has ended its phase: an implementation starts beside the plan's."""
    phases.claude.script(phase=QUESTION)
    phases.claude.agents([{"id": "ffff0000", "sessionId": "s-1", "name": name, "cwd": str(phases.work), "pid": 4242}])
    if recorded:
        record = phases.record()
        phase = "create-plan" if "plan" in name else "implement-task"
        phases.sessions.add_session(record, phase=phase, id="ffff0000", session_id="s-1", title=name)
        phases.sessions.save(phases.record_path, record)
    code, out = phases.call("--start", "create-plan")
    if refused:
        assert (code, out["error"]) == (1, "a session is open")
        assert phases.claude.runs() == []
    else:
        assert code == 0 and out["ok"] is True


def test_a_stopped_session_of_the_worktree_that_no_record_holds_is_a_warning(phases: Phases) -> None:
    """With no process, it holds back neither a start nor a resume; it may wait on a question of the user."""
    phases.claude.script(phase=QUESTION, resume=QUESTION)
    entry = {"id": "ffff0000", "sessionId": "s-1", "name": "someone's session", "cwd": str(phases.work)}
    phases.claude.agents([{**entry, "state": "blocked"}])
    code, started = phases.call("--start", "create-plan")
    assert code == 0 and started["ok"] is True
    code, resumed = phases.call("--resume", started["session_id"], stdin="Go on.")
    assert code == 0 and resumed["ok"] is True
    for out in (started, resumed):
        [warning] = out["warnings"]
        assert "someone's session" in warning and "claude rm ffff0000" in warning


def test_start_names_the_phases_own_stopped_session(
    phases: Phases, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run starts without its conversation, which may end on a question: the command that resumes it is given."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    write_files(tmp_path / "claude", {"projects/p/s-1.jsonl": "{}\n"})
    record = phases.record()
    title = "SMP_7 sph-plan a b"
    phases.sessions.add_session(record, phase="create-plan", id="ffff0000", session_id="s-1", title=title)
    phases.sessions.save(phases.record_path, record)
    entry = {"id": "ffff0000", "sessionId": "s-1", "name": title, "cwd": str(phases.work), "state": "blocked"}
    phases.claude.agents([entry])
    phases.claude.script(phase=QUESTION)
    code, out = phases.call("--start", "create-plan")
    assert code == 0 and out["ok"] is True
    [warning] = out["warnings"]
    assert title in warning and "--launch --led --resume ffff0000" in warning


def test_start_refuses_when_the_sessions_cannot_be_read(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    phases.claude.agents("not json")
    code, out = phases.call("--start", "create-plan")
    assert (code, out["error"]) == (1, "a session is open")
    assert phases.claude.runs() == []


@pytest.mark.parametrize(
    "args",
    [
        ["--issue", "7"],
        ["--issue", "7", "--start", "create-plan", "--resume", "x"],
        ["--issue", "7", "--wait", "x", "--model", "m"],
        ["--issue", "7", "--start", "create-plan", "--allow", "Edit"],
    ],
)
def test_bad_arguments_are_exit_2(phases: Phases, args: list[str]) -> None:
    import run_phase  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as caught:
        run_phase.main(["--work-dir", str(phases.work), *args])
    assert caught.value.code == 2


def test_no_such_worktree_is_exit_2(phases: Phases) -> None:
    import run_phase  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as caught:
        run_phase.main(["--work-dir", str(phases.work / "missing"), "--issue", "7", "--wait", "x"])
    assert caught.value.code == 2


# --------------------------------------------------------------------------- #
# The runs that a rebuilt worktree set aside, and the resume of a cut turn
# --------------------------------------------------------------------------- #


def _set_aside(phases: Phases) -> None:
    """A worktree built again: the setup moves the runs of the one before it to ``earlier_runs``."""
    with phases.sessions.locked(phases.record_path):
        record = phases.record()
        phases.sessions.set_aside_runs(record)
        phases.sessions.save(phases.record_path, record)


def _cut_and_gone(phases: Phases, script: list, said: str) -> dict:
    """A turn whose process was killed, with the script that followed it: nobody wrote its outcome. The run."""
    phases.claude.script(phase=script, resume=[{"init": None}, done("[phase: report] create-plan · #7")])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    _events_say(phases, run["session_id"], said)
    starter.kill()
    starter.communicate()
    os.killpg(run["pid"], signal.SIGKILL)
    _until(lambda: phases.sessions.process_started(run["pid"]) is None)
    return run


def _resumed_lines() -> str:
    from launchers import claude as launcher  # type: ignore[import-not-found]

    return f"\n\n{launcher.RESUMED_LINE}\n\n{launcher.TURN_CUT_LINE}"


def test_start_refuses_beside_a_set_aside_run_that_works(phases: Phases) -> None:
    """Set aside, a run whose process works still works in the worktree: no second run starts beside it."""
    phases.claude.script(phase=[{"init": None}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    try:
        _set_aside(phases)
        code, out = phases.call("--start", "create-plan")
        assert (code, out) == (
            1,
            {
                "error": "a run works",
                "detail": f"the create-plan run {run['session_id']}, set aside by a rebuilt worktree, still works",
            },
        )
        assert len(phases.claude.runs()) == 1
    finally:
        os.killpg(run["pid"], signal.SIGKILL)
        starter.communicate(timeout=60)
    # Its turn's end, followed by the command that started it before the rebuild, is still written.
    [aside] = phases.record()["earlier_runs"]
    assert aside["pid"] is None and phases.outcome_file(run["session_id"]).exists()


def test_a_set_aside_run_is_resumed_only_by_resume_and_comes_back(phases: Phases) -> None:
    """``--wait`` and ``--take-over`` would read an earlier setup's outcome as the current phase's: they refuse it.
    ``--resume`` resumes it, and once its process started it is the task's current run again. Its turn ended on its
    question: the message goes as it is."""
    phases.claude.script(phase=QUESTION, resume=[{"init": None}, done("[phase: report] create-plan · #7")])
    _code, started = phases.call("--start", "create-plan")
    session_id = started["session_id"]
    _set_aside(phases)
    detail = f"the run {session_id} is an earlier setup's, set aside: only --resume brings it back"
    for action in ("--wait", "--take-over"):
        assert phases.call(action, session_id, stdin="x") == (1, {"error": "set aside", "detail": detail})
    code, out = phases.call("--resume", session_id, stdin="The user's answer")
    assert code == 0 and out["ok"] is True
    assert phases.claude.runs()[-1]["stdin"] == "The user's answer"
    record = phases.record()
    assert [run["session_id"] for run in record["runs"]] == [session_id] and record["earlier_runs"] == []


def test_a_set_aside_run_is_not_resumed_beside_a_run_that_works(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    _set_aside(phases)
    phases.claude.script(phase=[{"init": None}, {"sleep": 60}, done()])
    starter = phases.background("--start", "create-plan")
    working = phases.working()
    try:
        code, out = phases.call("--resume", started["session_id"], stdin="Go on.")
        assert (code, out["error"]) == (1, "a run works") and working["session_id"] in out["detail"]
    finally:
        os.killpg(working["pid"], signal.SIGKILL)
        starter.communicate(timeout=60)


def test_resume_after_a_turn_that_did_not_end_adds_the_two_lines(phases: Phases) -> None:
    """Its outcome says so: the process was stopped after the result of a first turn of the agent."""
    phases.claude.script(phase=WAITING, resume=[{"init": None}, done("[phase: report] create-plan · #7")])
    starter = phases.background("--start", "create-plan")
    run = phases.working()
    _events_say(phases, run["session_id"], "Waiting for the reviewers.")
    os.killpg(run["pid"], signal.SIGKILL)
    _ended(starter)
    code, _out = phases.call("--resume", run["session_id"], stdin="Go on.")
    assert code == 0
    assert phases.claude.runs()[-1]["stdin"] == "Go on." + _resumed_lines()


def test_resume_after_a_process_gone_in_its_turn_adds_the_two_lines(phases: Phases) -> None:
    """Gone with no outcome, its events hold no line of a phase: its turn did not end, and its outcome is written."""
    run = _cut_and_gone(phases, [{"init": None}, {"say": "Half way."}, {"sleep": 60}, done()], "Half way.")
    code, out = phases.call("--resume", run["session_id"], stdin="Go on.\n")
    assert code == 0 and out["ok"] is True
    assert phases.claude.runs()[-1]["stdin"] == "Go on." + _resumed_lines()


def test_resume_after_a_process_gone_after_its_question_adds_nothing(phases: Phases) -> None:
    """The turn ended on its question before its process went: the message is its answer, as it is."""
    question = "[phase: question] create-plan · #7"
    run = _cut_and_gone(phases, [{"init": None}, done(question), {"sleep": 60}, done()], "[phase: question]")
    code, _out = phases.call("--resume", run["session_id"], stdin="The user's answer")
    assert code == 0
    assert phases.claude.runs()[-1]["stdin"] == "The user's answer"


def test_resume_refuses_beside_a_session_open_in_the_worktree(phases: Phases) -> None:
    """As --start: a rebuilt worktree's setup started a session of the phase there; a run set aside is not resumed
    beside it."""
    phases.claude.script(phase=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    _set_aside(phases)
    phases.claude.agents(
        [{"id": "ffff0000", "sessionId": "s-1", "name": "SMP_7 sph-plan a b", "cwd": str(phases.work), "pid": 4242}]
    )
    code, out = phases.call("--resume", started["session_id"], stdin="Go on.")
    assert (code, out["error"]) == (1, "a session is open")
    assert len(phases.claude.runs()) == 1


def test_a_resume_that_cannot_run_keeps_the_cut(phases: Phases, monkeypatch: pytest.MonkeyPatch) -> None:
    """claude could not be run: the outcome of the cut turn stays, and the next resume still tells it."""
    import run_phase  # type: ignore[import-not-found]

    run = _cut_and_gone(phases, [{"init": None}, {"say": "Half way."}, {"sleep": 60}, done()], "Half way.")

    def no_claude(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("no claude")

    with monkeypatch.context() as patched:
        patched.setattr(run_phase, "_spawn", no_claude)
        code, out = phases.call("--resume", run["session_id"], stdin="Go on.")
    assert code == 0 and out["ok"] is False
    phases.call("--resume", run["session_id"], stdin="Go on.")
    assert phases.claude.runs()[-1]["stdin"] == "Go on." + _resumed_lines()
