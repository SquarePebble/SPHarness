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
from SPHarness.tests.conftest import FakeClaude, write_conversation, write_settings, write_step

ISSUE = 7
MODEL = "claude-test-1"
STARTED = "[orchestrator]\n\nStart the create-plan phase."
TAKEN_OVER = "a take-over stopped it"
NOT_ENDED = "the turn did not end"


# What the outcome of a run on the subscription says of its account.
SUBSCRIPTION = {"account": "subscription", "cost": None, "total": None, "alert": None}


def done(
    text: str = "[phase: report] create-plan · #7", denials: list | None = None, cost: float | None = None
) -> dict:
    result = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "api_error_status": None,
        "result": text,
        "permission_denials": denials or [],
    }
    return result if cost is None else {**result, "total_cost_usd": cost}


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
        except SystemExit as stopped:
            code = int(stopped.code or 0)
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
        **SUBSCRIPTION,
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
    assert run["account"] == "subscription"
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


def test_a_refused_change_of_a_file_is_given_with_its_path_alone(phases: Phases) -> None:
    """What the user allows is the path; two contents refused on one file are one question. A command stays whole."""
    command = "python - <<'X'\n" + "print(1)\n" * 50 + "X"
    refused = [
        denial("Write", file_path="/a/b.md", content="one"), denial("Write", file_path="/a/b.md", content="two"),
        denial("Edit", file_path="/a/b.md", old_string="x", new_string="y"),
        denial("NotebookEdit", notebook_path="/a/n.ipynb", new_source="z"), denial("Bash", command=command),
    ]  # fmt: skip
    phases.claude.script(phase=[{"init": None}, done("[phase: question] create-plan · #7", refused)])
    _code, out = phases.call("--start", "create-plan")
    assert out["denied"] == [
        {"tool": "Write", "input": {"file_path": "/a/b.md"}, "rule": "Edit(//a/b.md)"},
        {"tool": "Edit", "input": {"file_path": "/a/b.md"}, "rule": "Edit(//a/b.md)"},
        {"tool": "NotebookEdit", "input": {"notebook_path": "/a/n.ipynb"}, "rule": "Edit(//a/n.ipynb)"},
        {"tool": "Bash", "input": {"command": command}, "rule": f"Bash({command})"},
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
    assert {**json.loads(phases.outcome_file(run["session_id"]).read_text(encoding="utf-8")), **SUBSCRIPTION} == out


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


@pytest.mark.parametrize("started", [True, False])
def test_a_take_over_removes_the_phases_older_session(phases: Phases, started: bool) -> None:
    """The phase had a session that has stopped, before its run: the one of the take-over has the same name, and takes
    its place in the app. The conversation of the old one is kept, and the message says how to come back to it."""
    write_conversation(phases.work, "s-1")
    record = phases.record()
    title = "SMP_7 sph-plan a b"
    phases.sessions.add_session(record, phase="create-plan", id="ffff0000", session_id=None, title=title)
    phases.sessions.save(phases.record_path, record)
    old = {"id": "ffff0000", "sessionId": "s-1", "kind": "background", "name": title, "cwd": str(phases.work)}
    phases.claude.agents([old])
    phases.claude.script(phase=QUESTION)
    _code, run = phases.call("--start", "create-plan")
    if started:
        phases.claude.background("abcd1234")
    code, out = phases.call("--take-over", run["session_id"], stdin=TAKE_OVER)
    assert code == 0 and out["session"] == ("abcd1234" if started else None)
    changes = [call[:2] if call[0] == "rm" else call[:1] for call in phases.claude.calls() if call[0] in ("--bg", "rm")]
    assert changes == ([["--bg"], ["rm", "ffff0000"]] if started else [["--bg"]])
    entry = phases.record()["sessions"][0]
    assert (entry["id"], entry["session_id"]) == ("ffff0000", "s-1" if started else None)
    assert ("--launch --led --resume ffff0000" in out["message"]) is started


# --------------------------------------------------------------------------- #
# The refusals: nothing run
# --------------------------------------------------------------------------- #


def test_the_refusals_run_nothing(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION)
    assert phases.call("--start", "nope")[0] == 2
    for action in ("--resume", "--wait", "--take-over"):
        code, out = phases.call(action, "no-such-run", stdin="x")
        assert (code, out["error"]) == (1, "no such run")
    assert phases.claude.runs() == []
    _code, started = phases.call("--start", "create-plan")
    code, out = phases.call("--resume", started["session_id"], stdin="  \n")
    assert (code, out["error"]) == (2, "empty message")
    assert len(phases.claude.runs()) == 1


def test_nothing_runs_on_a_record_that_cannot_be_used(phases: Phases) -> None:
    """The runs that it names may still work: none starts beside them, and none is said to be unknown."""
    phases.claude.script(phase=QUESTION)
    phases.record_path.write_text("{truncated", encoding="utf-8")
    for action in (["--start", "create-plan"], ["--resume", "run-1"], ["--wait", "run-1"], ["--take-over", "run-1"]):
        code, out = phases.call(*action, stdin="x")
        assert (code, out["error"]) == (1, "the session record cannot be used")
        assert str(phases.record_path) in out["detail"]
    assert phases.claude.runs() == [] and not any(call[0] == "--bg" for call in phases.claude.calls())
    assert phases.record_path.read_text(encoding="utf-8") == "{truncated"


def test_a_turn_ends_with_its_outcome_when_the_record_cannot_be_used(phases: Phases) -> None:
    phases.claude.script(phase=[{"init": None}, {"sleep": 1}, done("the end")])
    starter = phases.background("--start", "create-plan")
    phases.working()
    phases.record_path.write_text("{truncated", encoding="utf-8")
    out = _ended(starter)
    assert out["ok"] is True and out["result"] == "the end"
    assert phases.record_path.read_text(encoding="utf-8") == "{truncated"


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


def test_no_take_over_beside_another_run_that_works(phases: Phases) -> None:
    """The session would work beside that run: nothing starts, and the run goes on."""
    phases.claude.script(phase=QUESTION)
    _code, ended = phases.call("--start", "create-plan")
    phases.claude.script(phase=[{"init": None}, {"sleep": 60}, done()])
    starter = phases.background("--start", "implement-task")
    working = phases.working()
    try:
        code, out = phases.call("--take-over", ended["session_id"], stdin=TAKE_OVER)
        assert (code, out["error"]) == (1, "a run works") and working["session_id"] in out["detail"]
        assert not any(call[0] == "--bg" for call in phases.claude.calls())
        assert phases.sessions.run_works(phases.run())
        assert phases.run(0)["taken_over"] is None
    finally:
        os.killpg(working["pid"], signal.SIGKILL)
        starter.communicate(timeout=60)


@pytest.mark.parametrize(
    ("name", "refused"),
    [("SMP_7 sph-plan a b", True), ("SMP_7 sph-implem a b", False), ("a name of the user", False)],
    ids=["same phase", "another phase", "unknown"],
)
def test_a_take_over_beside_an_open_session(phases: Phases, name: str, refused: bool) -> None:
    """A first take-over that failed may have started its session late, unrecorded: a second one starts no other
    session of the phase, and stops nothing. Any other session is the user's own business."""
    phases.claude.script(phase=QUESTION)
    _code, run = phases.call("--start", "create-plan")
    phases.claude.agents([{"id": "ffff0000", "sessionId": "s-1", "name": name, "cwd": str(phases.work), "pid": 4242}])
    phases.claude.background("abcd1234")
    code, out = phases.call("--take-over", run["session_id"], stdin=TAKE_OVER)
    started = any(call[0] == "--bg" for call in phases.claude.calls())
    if refused:
        assert (code, out["error"], started) == (1, "a session is open", False)
        assert "ffff0000" in out["detail"]
        assert phases.run()["taken_over"] is None
    else:
        assert (code, out["session"], started) == (0, "abcd1234", True)


def test_no_run_beside_a_set_aside_session_that_is_open(phases: Phases) -> None:
    """A session that an earlier setup left works in the same worktree, whatever its phase and whatever starts this
    one: no run starts or goes on, and a take-over stops nothing. The way out is said."""
    phases.claude.script(phase=QUESTION, resume=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    session_id, title = started["session_id"], "SMP_7 sph-implem a b"
    record = phases.record()
    record["earlier_sessions"] = [{"phase": "implement-task", "id": "ffff0000", "session_id": "s-1", "title": title}]
    turn = subprocess.Popen(["sleep", "60"], start_new_session=True)
    try:
        phases.sessions.save(phases.record_path, record)
        phases.claude.agents(
            [{"id": "ffff0000", "sessionId": "s-1", "name": title, "cwd": str(phases.work), "pid": 4242}]
        )
        for action in (["--start", "create-plan"], ["--resume", session_id], ["--take-over", session_id]):
            code, out = phases.call(*action, stdin=TAKE_OVER)
            assert (code, out["error"]) == (1, "a session is open"), action
            assert "claude rm ffff0000" in out["detail"]
        # The run at work, too.
        record["runs"][0].update(pid=turn.pid, started=phases.sessions.process_started(turn.pid))
        phases.sessions.save(phases.record_path, record)
        code, out = phases.call("--take-over", session_id, stdin=TAKE_OVER)
        assert (code, out["error"]) == (1, "a session is open")
        assert turn.poll() is None and phases.sessions.run_works(phases.run())
    finally:
        turn.kill()
        turn.wait()
    assert len(phases.claude.runs()) == 1 and not any(call[0] == "--bg" for call in phases.claude.calls())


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
    from launchers import phase_launch  # type: ignore[import-not-found]

    return f"\n\n{phase_launch.RESUMED_LINE}\n\n{phase_launch.TURN_CUT_LINE}"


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


def _moved(phases: Phases) -> None:
    """A setup moved the task's kept worktree forward since."""
    record = {**phases.record(), "moved": ["1111111", "2222222"]}
    phases.record_path.write_text(json.dumps(record), encoding="utf-8")


def test_a_resumed_run_is_told_once_that_its_worktree_was_moved(phases: Phases) -> None:
    phases.claude.script(phase=QUESTION, resume=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    _moved(phases)
    for told in (True, False):
        assert phases.call("--resume", started["session_id"], stdin="Go on.")[0] == 0
        message = phases.claude.runs()[-1]["stdin"]
        assert ("1111111" in message and "2222222" in message) is told
        assert message.startswith("Go on.") and (told or message == "Go on.")


def test_a_take_over_tells_that_the_worktree_was_moved(phases: Phases) -> None:
    """Not lost while its session did not start."""
    phases.claude.script(phase=QUESTION)
    _code, started = phases.call("--start", "create-plan")
    _moved(phases)
    assert phases.call("--take-over", started["session_id"], stdin=TAKE_OVER)[1]["session"] is None
    phases.claude.background("abcd1234")
    assert phases.call("--take-over", started["session_id"], stdin=TAKE_OVER)[1]["session"] == "abcd1234"
    bg = [call for call in phases.claude.calls() if call[:1] == ["--bg"]][-1]
    assert "1111111" in bg[-1] and "2222222" in bg[-1]
    assert bg[-1].startswith(f"{TAKE_OVER}\n\n")
    assert "moved" not in phases.record()


def test_a_new_run_leaves_no_move_to_tell(phases: Phases) -> None:
    """It reads the worktree as it is."""
    phases.claude.script(phase=QUESTION)
    phases.call("--start", "create-plan")
    _moved(phases)
    assert phases.call("--start", "create-plan")[0] == 0
    assert "moved" not in phases.record()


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


# --------------------------------------------------------------------------- #
# On the person's API credits
# --------------------------------------------------------------------------- #

EPIC = 5
KEYED = {"init": None, "pays": "apiKeyHelper"}
ANSWER = {"type": "stream_event", "event": {}}
ASKS = "[phase: question] create-plan · #7"


def retry(status: int) -> dict:
    return {"type": "system", "subtype": "api_retry", "attempt": 1, "error_status": status}


def failed(status: int | None, text: str = "API Error") -> dict:
    return {**done(text), "is_error": True, "api_error_status": status}


class Credits:
    """The phases of the sample with a key command that must never run, their task a sub-issue of an epic."""

    def __init__(self, phases: Phases) -> None:
        import api_mode  # type: ignore[import-not-found]

        self.phases, self.module = phases, api_mode
        self.repo = api_mode.Repository.of(phases.main)
        self.ran = phases.main.parent / "the-command-ran"
        self.command = f"touch {self.ran}; printf %s%s SECRET KEY"
        self.files = self.repo.common / "sph-run-settings"

    def mode(self, account: str) -> None:
        self.repo.mode_file.write_text(
            json.dumps({"mode": account, "sparing": None, "offer_until": None, "no_until": None}), encoding="utf-8"
        )

    def start(self, *turn: dict, options: tuple[str, ...] = ("--account", "credits"), **turns: list) -> dict:
        """A run started, on the credits by default, whose first turn is ``turn``: its outcome."""
        self.phases.claude.script(phase=[KEYED, ANSWER, *(turn or (done(ASKS, cost=2),))], **turns)
        code, out = self.phases.call("--start", "create-plan", *options)
        assert code == 0
        return out

    def last(self) -> dict:
        return self.phases.claude.runs()[-1]

    def left(self) -> list[Path]:
        return sorted(self.files.glob("*")) if self.files.exists() else []


@pytest.fixture
def credits(phases: Phases, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Credits:
    import issue_links  # type: ignore[import-not-found]

    found = Credits(phases)
    write_settings(phases.main, {"reviewer_api_key_helper": found.command}, "settings.local.json")
    parent = {"number": EPIC, "state": "open", "labels": ["scale:epic"]}
    monkeypatch.setattr(issue_links, "read_links", lambda _issue, **_given: {"parent": parent})
    # For the script run as a process of its own: no GitHub.
    write_step(tmp_path / "no-gh", "gh", "#!/bin/sh\nexit 1\n")
    monkeypatch.setenv("PATH", f"{tmp_path / 'no-gh'}{os.pathsep}{os.environ['PATH']}")
    return found


def test_a_run_on_the_credits_gets_the_keys_command_in_its_file_only(credits: Credits) -> None:
    """The mode's account by default; a file of the user's only, gone at the end of the turn; the command never runs,
    is denied in both checkouts and in no output; the task's record does not say the account, which an older harness
    could not read."""
    credits.mode("credits")
    out = credits.start(options=())
    run = credits.last()
    assert (out["account"], out["cost"], out["total"], out["warnings"]) == ("credits", 2, 2, [])
    rules = [f"Bash({credits.command})", f"Bash({credits.command}:*)"]
    assert run["settings"]["mode"] == 0o600
    assert run["settings"]["data"] == {"apiKeyHelper": credits.command, "permissions": {"deny": rules}}
    assert "--include-partial-messages" in run["args"]
    assert run["account"] == "credits"
    assert not Path(run["settings"]["path"]).is_relative_to(credits.phases.work)
    assert credits.left() == [] and not credits.ran.exists()
    for tree in (credits.phases.main, credits.phases.work):
        settings = json.loads((tree / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        assert settings["permissions"]["deny"] == rules
    assert set(credits.phases.run()) == {
        "phase", "session_id", "pid", "started", "model", "permission_mode", "taken_over",
    }  # fmt: skip
    events = credits.phases.sessions.events_path(credits.phases.record_path, out["session_id"])
    for text in (json.dumps(out), json.dumps(run["args"]), events.read_text(encoding="utf-8")):
        assert credits.command not in text


def test_the_account_asked_for_wins_and_the_credits_need_a_key(credits: Credits) -> None:
    credits.mode("credits")
    assert credits.start(options=("--account", "subscription"))["account"] == "subscription"
    assert "--settings" not in credits.last()["args"]
    (credits.phases.main / ".sph" / "settings.local.json").unlink()
    runs = len(credits.phases.claude.runs())
    code, out = credits.phases.call("--start", "create-plan", "--account", "credits")
    assert (code, out["error"]) == (1, "no key") and len(credits.phases.claude.runs()) == runs
    assert credits.start(options=())["account"] == "subscription"


def test_a_resume_keeps_the_account_unless_it_is_changed(credits: Credits) -> None:
    """Whatever the mode; a run set aside by a rebuilt worktree too. A change asks for auto mode again, with the
    fall-back of a start: one account may have it and the other not."""
    asks = [KEYED, done(ASKS)]
    turns = {"resume": asks, "phase:auto": [{"init": "default"}, {"sleep": 30}]}
    credits.mode("subscription")
    session_id = credits.start(**{**turns, "phase:acceptEdits": asks})["session_id"]
    assert credits.phases.run()["permission_mode"] == "acceptEdits"

    def resume(*options: str) -> tuple[str, str, list | None]:
        out = credits.phases.call("--resume", session_id, *options, stdin="Go on.")[1]
        settings = credits.last().get("settings")
        return out["account"], out["permission_mode"], settings and settings["data"]["permissions"].get("allow")

    _set_aside(credits.phases)
    assert resume("--allow", "WebFetch") == ("credits", "acceptEdits", ["WebFetch"])
    assert resume("--account", "subscription") == ("subscription", "auto", None)
    credits.mode("credits")
    assert resume("--allow", "WebFetch") == ("subscription", "auto", ["WebFetch"])
    assert "apiKeyHelper" not in credits.last()["settings"]["data"]
    refusing = [{"init": "default"}, {"sleep": 30}]
    credits.phases.claude.script(**{"resume:auto": refusing, "resume:acceptEdits": asks})
    assert resume("--account", "credits") == ("credits", "acceptEdits", None)
    assert credits.phases.run()["permission_mode"] == "acceptEdits" and credits.left() == []


def test_a_resume_after_the_report_takes_the_account_of_the_mode(credits: Credits) -> None:
    session_id = credits.start(done(), resume=[KEYED, done()])["session_id"]
    assert credits.phases.call("--resume", session_id, stdin="Correct it.")[1]["account"] == "subscription"
    credits.mode("credits")
    assert credits.phases.call("--resume", session_id, stdin="Correct it.")[1]["account"] == "credits"


def test_files_that_cannot_be_read(credits: Credits) -> None:
    """A mode that cannot be read is the subscription, with a warning; runs that cannot be read stop a resume, whose
    account would be lost, and a start on the credits."""
    credits.repo.mode_file.write_text("not json", encoding="utf-8")
    out = credits.start(options=())
    assert out["account"] == "subscription" and str(credits.repo.mode_file) in " ".join(out["warnings"])
    credits.repo.runs_file.write_text("not json", encoding="utf-8")
    runs = len(credits.phases.claude.runs())
    for args in (["--resume", out["session_id"]], ["--start", "create-plan", "--account", "credits"]):
        code, refused = credits.phases.call(*args, stdin="Go on.")
        assert code == 1 and str(credits.repo.runs_file) in refused["detail"], args
    assert len(credits.phases.claude.runs()) == runs


def test_the_settings_file_outlives_the_finish_and_not_the_turn(credits: Credits) -> None:
    """The finish deletes the record and the runs' files while its own turn works: Claude Code still has its file, and
    the cost is still counted for the epic."""
    import shutil

    last = [KEYED, ANSWER, {"say": "Finishing."}, {"sleep": 2}, done(cost=3.5)]
    session_id = credits.start(resume=last)["session_id"]
    resumer = credits.phases.background("--resume", session_id, stdin="Finish it.")
    _until(lambda: any(run["name"] == "resume:auto" for run in credits.phases.claude.runs()))
    credits.phases.working()
    credits.phases.record_path.unlink()
    shutil.rmtree(credits.phases.sessions.runs_dir(credits.phases.record_path))
    assert credits.left() == [credits.files / f"{session_id}.json"]
    out = _ended(resumer)
    assert out["ok"] is True and (out["cost"], out["total"]) == (3.5, 3.5)
    assert credits.left() == []
    assert credits.module.spent(credits.repo, EPIC)["total"] == 3.5


@pytest.mark.parametrize(
    ("steps", "why"),
    [
        *(
            pytest.param([retry(status), {"sleep": 60}], f"(error {status})", id=f"retry-{status}")
            for status in (401, 402, 403)
        ),
        pytest.param([{"say": "Half way."}, retry(402), {"sleep": 60}], "(error 402)", id="in the middle"),
        pytest.param([failed(429, "rate limited"), {"sleep": 60}], "(error 429: rate limited)", id="429-spent"),
        pytest.param([failed(400, "Your credit balance is too low"), {"sleep": 60}], "credit balance", id="balance"),
        pytest.param(
            [failed(400, "You have reached your specified API usage limits."), {"sleep": 60}],
            "(error 400: You have reached your specified API usage limits.)",
            id="spend-limit",
        ),
        pytest.param([{"sleep": 60}], "(no answer in 2 minutes)", id="silent"),
    ],
)
def test_refused_credits_end_the_turn_at_once(
    credits: Credits, monkeypatch: pytest.MonkeyPatch, steps: list, why: str
) -> None:
    """Stopped at the refusal, the account kept, and the resume tells the phase that its turn was cut."""
    import quota  # type: ignore[import-not-found]

    limit = quota.FIRST_ANSWER_S
    if steps == [{"sleep": 60}]:
        # Long enough for the fake to start on a loaded machine.
        monkeypatch.setattr(quota, "FIRST_ANSWER_S", 4)
    credits.phases.claude.script(phase=[KEYED, *steps], resume=[KEYED, done()])
    begun = time.monotonic()
    out = credits.phases.call("--start", "create-plan", "--account", "credits")[1]
    assert time.monotonic() - begun < 30
    assert out["ok"] is False and out["error"].startswith("the API credits were refused") and why in out["error"]
    # The fake keeps no conversation: with none, there is nothing to resume.
    assert "--start" in out["error"] and out["account"] == "credits"
    assert _gone(credits.last()["pid"]) and credits.left() == []
    # The turn that answers has the real limit: stopped before the fake has started, it would leave no trace.
    monkeypatch.setattr(quota, "FIRST_ANSWER_S", limit)
    assert credits.phases.call("--resume", out["session_id"], stdin="Go on.")[1]["account"] == "credits"
    assert credits.last()["stdin"] == "Go on." + _resumed_lines()


def test_refused_credits_with_a_conversation_say_nothing_of_a_start(credits: Credits) -> None:
    session_id = credits.start(resume=[KEYED, retry(401), {"sleep": 60}])["session_id"]
    write_conversation(credits.phases.work, session_id)
    error = credits.phases.call("--resume", session_id, stdin="Go on.")[1]["error"]
    assert error == "the API credits were refused (error 401)"


def test_a_refusal_that_no_script_followed_cuts_the_turn_too(credits: Credits) -> None:
    """The orchestrator is gone with its background command; the next one resumes the run at once."""
    session_id = credits.start(resume=[KEYED, failed(400, "Your credit balance is too low")])["session_id"]
    credits.phases.call("--resume", session_id, stdin="Go on.")
    credits.phases.sessions.outcome_path(credits.phases.record_path, session_id).unlink()
    record = credits.phases.sessions.load(credits.phases.record_path)
    run = credits.phases.sessions.runs(record)[0]
    run["pid"], run["started"] = 999_999, "long ago"
    credits.phases.sessions.save(credits.phases.record_path, record)
    credits.phases.claude.script(resume=[KEYED, done(ASKS)])
    assert credits.phases.call("--resume", session_id, stdin="Go on.")[1]["ok"] is True
    assert credits.last()["stdin"] == "Go on." + _resumed_lines()


@pytest.mark.parametrize("steps", [[retry(429), ANSWER], [retry(500)]], ids=["rate-limit", "server-error"])
def test_a_rate_limit_that_a_retry_gets_past_and_a_long_thought_are_no_refusal(
    credits: Credits, monkeypatch: pytest.MonkeyPatch, steps: list
) -> None:
    """Nor is an API that answers with server errors alone: it is not silent."""
    import quota  # type: ignore[import-not-found]

    monkeypatch.setattr(quota, "FIRST_ANSWER_S", 4)
    credits.phases.claude.script(phase=[KEYED, *steps, {"sleep": 5}, done(ASKS)])
    out = credits.phases.call("--start", "create-plan", "--account", "credits")[1]
    assert out["ok"] is True and out["error"] is None


def test_a_refusal_of_the_subscription_is_claude_codes_to_retry(credits: Credits) -> None:
    out = credits.start(retry(401), done(ASKS), options=("--account", "subscription"))
    assert out["ok"] is True


def test_the_cost_is_that_of_the_turns_on_the_credits(credits: Credits) -> None:
    """The total of a conversation holds its earlier turns. A turn's several results, one cut before its first, and a
    change of account count nothing twice; the phases of the epic add up, and each step is given once."""
    out = credits.start(done("Waiting.", cost=10), done(ASKS, cost=31))
    first = out["session_id"]
    assert (out["cost"], out["total"], out["alert"]) == (31, 31, 30)
    script = credits.phases.claude.script

    def resume(total: float | None, *options: str) -> tuple:
        script(resume=[KEYED, ANSWER, *([{"exit": 1}] if total is None else [done(cost=total)])])
        out = credits.phases.call("--resume", first, *options, stdin="Go on.")[1]
        return out["cost"], out["total"], out["alert"]

    assert resume(None) == (31, 31, None)
    assert resume(40, "--account", "subscription") == (None, None, None)
    assert resume(42, "--account", "credits") == (33, 33, None)
    out = credits.start(done(cost=60))
    assert (out["cost"], out["total"], out["alert"]) == (60, 93, 90)
    assert credits.module.spent(credits.repo, EPIC)["alert"] is None


def test_the_cost_goes_on_from_the_total_that_claude_code_kept(credits: Credits) -> None:
    """It keeps the total of a conversation when its process ends, and a resume starts again from there: from less than
    was counted when the process was killed after a result, from 0 when none was kept, from more when it spent after
    its last result."""
    session_id = credits.start(done("Waiting.", cost=9), {"exit": 1})["session_id"]
    conversation = write_conversation(credits.phases.work, session_id)

    def resume(kept: float | None, *steps: dict) -> float:
        if kept is not None:
            state = {"type": "cost-state", "sessionId": session_id, "totalCostUSD": kept}
            with conversation.open("a", encoding="utf-8") as file:
                file.write(json.dumps(state) + "\n")
        credits.phases.claude.script(resume=[KEYED, ANSWER, *steps])
        return credits.phases.call("--resume", session_id, stdin="Go on.")[1]["cost"]

    assert resume(None, done(ASKS, cost=2)) == 11
    assert resume(1.5, done(ASKS, cost=4)) == 13.5
    assert resume(5, done(ASKS, cost=6)) == 15.5


def test_a_wait_beside_the_script_that_started_the_turn_counts_once(credits: Credits) -> None:
    credits.phases.claude.script(phase=[KEYED, ANSWER, done("Waiting.", cost=5), {"sleep": 2}, done(ASKS, cost=8)])
    starter = credits.phases.background("--start", "create-plan", "--account", "credits")
    run = credits.phases.working()
    code, out = credits.phases.call("--wait", run["session_id"])
    assert code == 0 and (out["account"], out["cost"], out["total"]) == ("credits", 8, 8)
    assert _ended(starter)["cost"] == 8


def test_an_epic_that_cannot_be_read_leaves_the_cost_to_the_task(
    credits: Credits, monkeypatch: pytest.MonkeyPatch
) -> None:
    import issue_links  # type: ignore[import-not-found]

    def unread(_issue: int, **_given: Any) -> dict:
        raise issue_links.LinkError("no answer")

    monkeypatch.setattr(issue_links, "read_links", unread)
    out = credits.start()
    assert "counts for the task alone" in " ".join(out["warnings"])
    assert credits.module.spent(credits.repo, ISSUE)["total"] == 2


@pytest.mark.parametrize("account", ["credits", "subscription"])
def test_another_key_that_pays_is_a_warning(credits: Credits, account: str) -> None:
    """Claude Code takes a key of the environment first, and says nothing. With no key command set, nor does this."""
    credits.phases.claude.script(phase=[{"init": None, "pays": "ANTHROPIC_API_KEY"}, done(ASKS)])
    out = credits.phases.call("--start", "create-plan", "--account", account)[1]
    assert "ANTHROPIC_API_KEY" in " ".join(out["warnings"])
    (credits.phases.main / ".sph" / "settings.local.json").unlink()
    assert credits.phases.call("--start", "create-plan")[1]["warnings"] == []


def test_a_take_over_goes_on_with_no_key(credits: Credits) -> None:
    """The phone shows a session of the subscription only; what the cut turn cost is counted."""
    credits.phases.claude.script(
        phase=[KEYED, ANSWER, done("Waiting.", cost=4), {"say": "Reviewing."}, {"sleep": 60}, done()]
    )
    starter = credits.phases.background("--start", "create-plan", "--account", "credits")
    session_id = credits.phases.working()["session_id"]
    _events_say(credits.phases, session_id, "Reviewing.")
    credits.phases.claude.background("abcd1234")
    code, out = credits.phases.call("--take-over", session_id, stdin=TAKE_OVER)
    assert code == 0 and out["session"] == "abcd1234"
    _ended(starter)
    [launched] = [call for call in credits.phases.claude.calls() if call[:1] == ["--bg"]]
    assert "--settings" not in launched and credits.left() == []
    assert credits.module.spent(credits.repo, ISSUE)["total"] == 4
