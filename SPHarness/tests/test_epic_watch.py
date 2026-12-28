"""``epic_watch.py``: the background command that wakes the session that leads, only when there is something to do.

The state is read for real, on the sample project, the fake GitHub and the fake ``claude`` of ``test_epic_state.py``.
The clock and the pauses are the test's: nothing sleeps, and what happens meanwhile is played at its minute. ``claude``
is played in the process (``SPHarness/tests/_in_process.py``).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._conversation import ARRIVED, says, sent
from SPHarness.tests._in_process import Clock, Machine
from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_NAMES, write_files
from SPHarness.tests.conftest import FakeClaude, write_settings
from SPHarness.tests.test_api_mode import usage
from SPHarness.tests.test_epic_state import EPIC, LANE, State, make_state

START = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
QUESTION = "[phase: question] implement-task · #10\n1. Which one?\n   Whose: the user's — a choice"
REPORT = "✅ Pushed.\n\n[phase: report] implement-task · #10"
FINE = usage(10, 2)
SHORT = usage(10, 2, five=85)


class Watch:
    """The epic of ``test_epic_state``, its first task being implemented in a session, and the watch of it."""

    def __init__(
        self,
        state: State,
        claude: FakeClaude,
        home: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        machine: Machine,
    ) -> None:
        import api_mode  # type: ignore[import-not-found]
        import epic_state  # type: ignore[import-not-found]
        import epic_watch  # type: ignore[import-not-found]
        import quota  # type: ignore[import-not-found]
        from launchers import sessions  # type: ignore[import-not-found]

        self.state, self.github, self.claude, self.module = state, state.github, claude, epic_watch
        self.sessions, self.api_mode, self.machine = sessions, api_mode, machine
        self.main = state.sample.main
        self.repo = api_mode.Repository(self.main)
        self.now = START
        self.plan: list[tuple[datetime, Callable[[], object]]] = []
        self._home, self._capsys, self._monkeypatch = home, capsys, monkeypatch
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))
        monkeypatch.setattr(quota, "now", lambda: self.now)
        monkeypatch.setattr(epic_watch, "pause", self._pause)
        # A look of the ``wait`` finds the lock of its own watch held, and tries again after a pause.
        monkeypatch.setattr(epic_state, "time", Clock())
        self.file = self.main / ".sph" / "epics" / f"{SAMPLE_NAMES.ref(EPIC)}.watch.json"
        self.usage(FINE)

    def _pause(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        while self.plan and self.plan[0][0] <= self.now:
            self.plan.pop(0)[1]()
        assert self.now - START < timedelta(days=2), "the watch never ends"

    def at(self, minutes: float, what: Callable[[], object]) -> None:
        """``what`` happens ``minutes`` after the start of the test."""
        self.plan.append((START + timedelta(minutes=minutes), what))
        self.plan.sort(key=lambda planned: planned[0])

    def _stamp(self) -> str:
        return self.now.isoformat().replace("+00:00", "Z")

    def minutes(self) -> float:
        return (self.now - START) / timedelta(minutes=1)

    # -- the command ----------------------------------------------------------

    def run(self, command: str, *args: str, issue: int = EPIC, code: int = 0) -> dict[str, Any]:
        self._capsys.readouterr()
        result = self.module.main([command, "--issue", str(issue), *args])
        out = json.loads(self._capsys.readouterr().out)
        assert result == code, out
        return out

    def wait(self, issue: int = EPIC) -> list[dict[str, Any]]:
        out = self.run("wait", issue=issue)
        assert out["status"] == "events"
        return out["events"]

    def look(self, issue: int = EPIC) -> list[dict[str, Any]]:
        return self.run("look", issue=issue)["events"]

    def settle(self, issue: int = EPIC) -> None:
        """What stands is seen and handled."""
        self.handled(self.look(issue), issue)

    def handled(self, events: list[dict[str, Any]], issue: int = EPIC) -> int:
        return self.run("handled", "--through", str(events[-1]["id"] if events else 0), issue=issue)["left"]

    def slow(self) -> None:
        """A look every ten minutes, for what takes hours."""
        self._monkeypatch.setattr(self.module, "LOOK_EVERY", timedelta(minutes=10))

    def wait_cut(self) -> None:
        """A ``wait`` that is stopped once it saw something, before it says it."""

        def pause(seconds: float) -> None:
            if json.loads(self.file.read_text(encoding="utf-8"))["events"]:
                raise KeyboardInterrupt
            self._pause(seconds)

        with self._monkeypatch.context() as patched, pytest.raises(KeyboardInterrupt):
            patched.setattr(self.module, "pause", pause)
            self.wait()

    def quiet_until(self, minutes: float) -> None:
        """An event that wakes at ``minutes``, the only one: the watch must go on until there."""
        self.slow()
        self.at(minutes, lambda: self.pull_request("CLOSED", 90, number=11))

    def patch(self, target: object, name: str, value: object) -> None:
        self._monkeypatch.setattr(target, name, value)

    def ledger_file(self) -> Path:
        name = SAMPLE_NAMES.epic_dir(EPIC)
        return self.main / SAMPLE_NAMES.epic_work_dir(EPIC) / name / "ledger.json"

    def ledger(self) -> list[dict[str, Any]]:
        """What was recorded."""
        path = self.ledger_file()
        return json.loads(path.read_text(encoding="utf-8"))["entries"] if path.is_file() else []

    # -- the world ------------------------------------------------------------

    def usage(self, answer: list[dict]) -> None:
        self.claude.script(usage=answer, probe=[])

    def pull_request(self, state: str, at: int, number: int = 10) -> None:
        """The one pull request of the task, in the state it now has."""
        self.github.prs.clear()
        self.state.pull_request(number, state, at)

    def pin(self, agent: str, number: int = 10) -> None:
        work = self.state.sample.worktrees / SAMPLE_NAMES.branch(number)
        write_files(work, {".claude/settings.local.json": json.dumps({"agent": agent})})

    def phase(self, number: int = 10) -> None:
        """The task at work in the session ``s-<number>`` of its phase, led."""
        if not (self.state.sample.worktrees / SAMPLE_NAMES.branch(number)).exists():
            self.state.worktree(number)
        self.pin("sph-implement-task", number)
        self.record(number, "implement-task", f"s-{number}")
        self.leads("orchestrator", number)

    def record(self, number: int, phase: str, session: str) -> None:
        path = self.sessions.record_path(self.main, number)
        record = self.sessions.load(path)
        self.sessions.add_session(record, phase=phase, id=f"{session}-id", session_id=session, title=f"the {session}")
        self.sessions.save(path, record)

    def leads(self, leader: str | None, number: int = 10) -> None:
        work = self.state.sample.worktrees / SAMPLE_NAMES.branch(number)
        if leader is not None:
            write_files(work, {f".sph/led/s-{number}.json": json.dumps({"lead": leader, "ask": False})})

    def open(self, *names: str) -> None:
        """The sessions whose process runs."""
        work = self.state.sample.worktrees / SAMPLE_NAMES.branch(10)
        places = {name: str(work.with_name(SAMPLE_NAMES.branch(int(name[2:4])))) for name in names}
        self.claude.agents([
            {"id": f"{name}-id", "sessionId": name, "name": f"the {name}", "cwd": places[name], "status": "idle",
             "pid": 1}
            for name in names
        ])  # fmt: skip

    def says(self, session: str, part: dict[str, Any], stop: str = "tool_use", before: Sequence[dict] = ()) -> None:
        """What the conversation holds more, now."""
        self._write(session, [*before, says(f"m-{next(_IDS)}", part, at=self._stamp(), stop=stop)])

    def _write(self, session: str, events: list[dict]) -> None:
        lines = [json.dumps(event) for event in events]
        path = self._home / "projects" / "p" / f"{session}.jsonl"
        before = path.read_text(encoding="utf-8") if path.exists() else ""
        write_files(self._home, {f"projects/p/{session}.jsonl": before + "\n".join(lines) + "\n"})

    def works(self, session: str = "s-10") -> None:
        self.says(session, {"type": "tool_use", "id": "t", "name": "Bash", "input": {}})

    def ends(self, text: str, session: str = "s-10", *, arrived: bool = False) -> None:
        """The turn ends on ``text``, a message of its own each time; ``arrived``: at the one who leads."""
        before = sent(text, at=self._stamp(), **ARRIVED) if arrived else []
        self.says(session, {"type": "text", "text": text}, "end_turn", before)

    def hears(self, text: str, session: str = "s-10") -> None:
        """A message it receives."""
        event = {"type": "user", "timestamp": self._stamp(), "message": {"role": "user", "content": text}}
        self._write(session, [event])

    def asks_on_a_card(self) -> None:
        self.says("s-10", {"type": "tool_use", "id": "t-card", "name": "AskUserQuestion", "input": {}})


_IDS = iter(range(10**9))


def shape(events: list[dict[str, Any]]) -> list[tuple[int | None, bool]]:
    return [(event["task"], event["wakes"]) for event in events]


@pytest.fixture
def watch(
    fake_claude: FakeClaude,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    machine: Machine,
) -> Watch:
    state = make_state(tmp_path, monkeypatch, capsys, worktrees=(10,))
    state.add(10)
    state.add(11)
    watch = Watch(state, fake_claude, tmp_path / "claude", monkeypatch, capsys, machine)
    watch.phase()
    watch.open("s-10")
    watch.works()
    return watch


# --------------------------------------------------------------------------- #
# What wakes, and what is only told
# --------------------------------------------------------------------------- #


def test_what_wakes_nobody_is_told_with_the_next_wake_up(watch: Watch) -> None:
    """A pull request opened, a change of phase, a task that starts to run, one added to the epic."""
    watch.settle()
    watch.at(4, lambda: watch.pull_request("OPEN", 9))
    watch.at(8, lambda: watch.pin("sph-create-plan"))
    watch.at(12, lambda: watch.state.branch(11))
    watch.at(16, lambda: watch.state.add(12))
    watch.at(40, watch.works)
    watch.at(50, lambda: watch.pull_request("CLOSED", 9))
    events = watch.wait()
    assert watch.minutes() >= 50
    assert shape(events) == [(10, False), (10, False), (11, False), (12, False), (10, True)]
    assert "https://github.com/acme/sample/pull/9" in events[0]["text"]
    assert [event["id"] for event in events] == sorted({event["id"] for event in events})
    assert all(set(event) == {"id", "task", "wakes", "text"} for event in events)


def _merge(watch: Watch) -> None:
    watch.pull_request("MERGED", 9)


def _close(watch: Watch, reason: str) -> None:
    watch.github.issues[11].state, watch.github.issues[11].state_reason = "CLOSED", reason


def _block(watch: Watch) -> None:
    watch.github.issues[11].blocked_by = [10]


def _block_outside(watch: Watch) -> None:
    watch.github.add(901, repo="acme/library")
    watch.github.issues[11].blocked_by = [901]


def _unlabel(watch: Watch) -> None:
    watch.github.issues[11].labels = []


@pytest.mark.parametrize(
    ("change", "wakes", "word"),
    [
        (_merge, [10, 10], "merged"),
        (lambda watch: watch.pull_request("CLOSED", 9), [10], "closed"),
        (lambda watch: _close(watch, "COMPLETED"), [11], "done"),
        (lambda watch: _close(watch, "NOT_PLANNED"), [11], "dropped"),
        (_block, [11], "blocked by #10"),
        (_block_outside, [11], "blocked by acme/library#901"),
        (_unlabel, [11], "unready"),
    ],
    ids=["merged", "closed", "done", "dropped", "blocked", "blocked outside", "unready"],
)
def test_a_task_that_changes_wakes(watch: Watch, change: Callable, wakes: list[int], word: str) -> None:
    watch.pull_request("OPEN", 9)
    watch.settle()
    watch.at(4, lambda: change(watch))
    events = watch.wait()
    assert [event["task"] for event in events if event["wakes"]] == wakes
    assert any(word in event["text"] for event in events)


def test_a_task_that_becomes_ready_wakes(watch: Watch) -> None:
    _block(watch)
    watch.settle()
    watch.at(4, lambda: _merge(watch))
    events = watch.wait()
    assert (11, True) in shape(events)
    assert any("ready" in event["text"] for event in events if event["task"] == 11)


# --------------------------------------------------------------------------- #
# The session of a phase
# --------------------------------------------------------------------------- #


def test_a_message_that_reached_nobody_wakes(watch: Watch) -> None:
    """Once for each: the same words said again in a later turn are a new one."""
    watch.settle()
    watch.at(4, lambda: watch.ends(QUESTION))
    [event] = watch.wait()
    assert shape([event]) == [(10, True)]
    assert "the s-10" in event["text"] and "[phase: question]" in event["text"]
    assert watch.handled([event]) == 0
    watch.at(30, lambda: watch.ends(QUESTION))
    [again] = watch.wait()
    assert watch.minutes() >= 30 and shape([again]) == [(10, True)] and again["id"] > event["id"]


def test_a_message_that_arrived_wakes_nobody(watch: Watch) -> None:
    watch.settle()
    watch.at(4, lambda: watch.ends(QUESTION, arrived=True))
    watch.quiet_until(130)
    events = watch.wait()
    assert watch.minutes() >= 130
    assert shape(events) == [(10, False), (11, True)]


@pytest.mark.parametrize("leader", ["orchestrator", None])
@pytest.mark.parametrize("alone", [False, True], ids=["in an epic", "led alone"])
def test_a_phase_at_work_that_says_nothing_wakes_once(watch: Watch, alone: bool, leader: str | None) -> None:
    """Over an hour, once per silence. A session that this one started as led is led before any message of it is seen
    there: a session that nobody leads is the user's."""
    issue = 10 if alone else EPIC
    (watch.state.sample.worktrees / SAMPLE_NAMES.branch(10) / ".sph/led/s-10.json").unlink()
    if leader is None:
        watch.sessions.write_leader(watch.sessions.sessions_dir(watch.main), "s-10-id", "the epic", None)
    watch.leads(leader)
    watch.slow()
    watch.settle(issue)
    [event] = watch.wait(issue)
    assert 60 < watch.minutes() < 80
    assert shape([event]) == [(10, True)] and "the s-10" in event["text"]
    watch.handled([event], issue)

    def resumed() -> None:
        watch.works()
        watch.open("s-10")

    watch.at(110, resumed)
    [event] = watch.wait(issue)
    assert 170 < watch.minutes() < 190
    assert shape([event]) == [(10, True)]


@pytest.mark.parametrize("alone", [False, True], ids=["in an epic", "led alone"])
@pytest.mark.parametrize("why", ["question", "report", "card", "the user leads", "nobody leads"])
def test_a_phase_that_waits_or_is_the_users_wakes_nobody(watch: Watch, why: str, alone: bool) -> None:
    issue = 10 if alone else EPIC
    if why == "question":
        watch.ends(QUESTION, arrived=True)
    elif why == "report":
        watch.ends(REPORT, arrived=True)
    elif why == "card":
        watch.asks_on_a_card()
    elif why == "the user leads":
        watch.leads("user")
    else:
        (watch.state.sample.worktrees / SAMPLE_NAMES.branch(10) / ".sph/led/s-10.json").unlink()
    watch.slow()
    watch.settle(issue)
    watch.at(80, watch.open)  # as Claude Code does with a session left idle
    watch.at(150, lambda: watch.pull_request("CLOSED", 9))
    events = watch.wait(issue)
    assert watch.minutes() >= 150
    assert shape(events) == [(10, False), (10, True)]
    assert "the s-10" in events[0]["text"]


@pytest.mark.parametrize("waits_on", [QUESTION, REPORT], ids=["question", "report"])
def test_a_phase_that_waits_still_does_after_a_chat_with_the_user(watch: Watch, waits_on: str) -> None:
    """Until its orchestrator writes to it: its last turn, which ended on plain text, is not its work."""
    watch.ends(waits_on, arrived=True)
    watch.hears("Why this one?")
    watch.ends("Because it is simpler.")
    watch.slow()
    watch.settle()
    watch.at(90, lambda: watch.hears("[orchestrator]\n\nSettled: 1 A, it is simpler."))
    [event] = watch.wait()
    assert 150 < watch.minutes() < 170
    assert shape([event]) == [(10, True)] and "silent" in event["text"]


def test_a_phase_given_back_with_no_question_left_is_at_work(watch: Watch) -> None:
    """Its orchestrator has written nothing since its question, which the user answered while they led it."""
    watch.ends(QUESTION, arrived=True)
    watch.hears("I give it back.")
    watch._write("s-10", sent("[phase: given back] implement-task · #10", at=watch._stamp(), **ARRIVED))
    watch.works()
    watch.settle()
    watch.at(4, watch.open)
    [event] = watch.wait()
    assert watch.minutes() < 11 and shape([event]) == [(10, True)] and "has stopped" in event["text"]


def test_a_phase_whose_conversation_cannot_be_read_is_silent_an_hour_after_it_was_seen(watch: Watch) -> None:
    (watch._home / "projects/p/s-10.jsonl").unlink()
    watch.slow()
    watch.settle()
    [event] = watch.wait()
    assert 60 < watch.minutes() < 80
    assert shape([event]) == [(10, True)] and "it said nothing" in event["text"]


@pytest.mark.parametrize("how", ["stopped", "gone"])
def test_a_phase_that_dies_after_its_silence_was_told_wakes_once_more(watch: Watch, how: str) -> None:
    """Everyone believes it slow, and it can be resumed at once."""
    watch.slow()
    watch.settle()
    watch.handled(watch.wait())

    def dies() -> None:
        watch.open()
        if how == "gone":
            watch.sessions.record_path(watch.main, 10).unlink()

    watch.at(100, dies)
    [event] = watch.wait()
    assert 100 <= watch.minutes() < 120
    assert shape([event]) == [(10, True)] and how in event["text"]
    watch.handled([event])
    if how == "stopped":
        watch.at(130, lambda: watch.sessions.record_path(watch.main, 10).unlink())
    watch.quiet_until(190)
    assert shape(watch.wait()) == [*([(10, False)] if how == "stopped" else []), (11, True)]
    assert watch.minutes() >= 190


def test_a_session_that_stops_in_its_work_wakes(watch: Watch) -> None:
    """At once, without waiting for the hour; one whose turn ended on another text works too, on its reviewers."""
    watch.ends("The reviewers run.")
    watch.settle()
    watch.at(4, watch.open)
    [event] = watch.wait()
    assert watch.minutes() < 11
    assert shape([event]) == [(10, True)] and "the s-10" in event["text"]


def test_a_session_resumed_and_stopped_again_between_two_looks_wakes_again(watch: Watch) -> None:
    watch.settle()
    watch.at(4, watch.open)
    [event] = watch.wait()
    watch.handled([event])
    watch.at(30, watch.works)
    [again] = watch.wait()
    assert 30 <= watch.minutes() < 40
    assert shape([again]) == [(10, True)] and "has stopped" in again["text"]


def test_the_sleep_of_the_machine_is_no_silence(watch: Watch) -> None:
    """Nobody worked: the hour starts when the machine wakes, even when the network comes back after it."""
    watch.settle()
    watch.slow()

    def sleeps() -> None:
        watch.now += timedelta(hours=8)
        watch.github.refuse = {"epic"}

    watch.at(4, sleeps)
    watch.at(500, lambda: watch.github.refuse.clear())
    [event] = watch.wait()
    assert 484 + 60 < watch.minutes() < 484 + 80
    assert shape([event]) == [(10, True)] and "silent" in event["text"]


def test_a_silence_already_told_is_not_told_again_after_a_sleep(watch: Watch) -> None:
    watch.slow()
    watch.settle()
    watch.handled(watch.wait())

    def sleeps() -> None:
        watch.now += timedelta(hours=8)

    watch.at(100, sleeps)
    watch.quiet_until(580 + 90)
    assert shape(watch.wait()) == [(11, True)]
    assert watch.minutes() >= 580 + 90


def test_a_look_just_after_a_sleep_takes_it_for_no_silence(watch: Watch, monkeypatch: pytest.MonkeyPatch) -> None:
    """Even before the one of the ``wait``, whose measure comes first."""
    watch.settle()
    measure, given = watch.module._measure, []

    def meanwhile(of: Any) -> None:
        if watch.minutes() > 480:
            monkeypatch.setattr(watch.module, "_measure", measure)
            given.append(watch.look())
        measure(of)

    def sleeps() -> None:
        watch.now += timedelta(hours=8)

    monkeypatch.setattr(watch.module, "_measure", meanwhile)
    watch.at(4, sleeps)
    watch.at(490, lambda: watch.pull_request("CLOSED", 9))
    assert shape(watch.wait()) == [(10, True)]
    assert given == [[]]


def test_a_session_that_is_gone_wakes(watch: Watch) -> None:
    """Its record too, as when it is removed by hand."""
    watch.settle()

    def gone() -> None:
        watch.sessions.record_path(watch.main, 10).unlink()
        watch.open()

    watch.at(4, gone)
    [event] = watch.wait()
    assert watch.minutes() < 11 and shape([event]) == [(10, True)]


def test_a_session_that_is_not_the_phases_gives_no_event(watch: Watch) -> None:
    """Of an earlier phase, opened by hand, set aside by a rebuilt worktree."""
    record = watch.sessions.load(path := watch.sessions.record_path(watch.main, 10))
    record["earlier_sessions"] = [{**record["sessions"][0], "id": "aside-id", "session_id": "s-10-aside"}]
    watch.sessions.save(path, record)
    others = ("s-10-plan", "s-10-aside", "s-10-hand")
    record["sessions"].insert(0, {**record["sessions"][0], "phase": "create-plan", "id": "s-10-plan-id",
                                  "session_id": "s-10-plan"})  # fmt: skip
    watch.sessions.save(path, record)
    for name in others:
        watch.works(name)
    watch.open("s-10", *others)
    watch.ends(QUESTION, arrived=True)
    watch.settle()
    watch.at(4, lambda: watch.ends(QUESTION, "s-10-hand"))
    watch.at(100, lambda: watch.open("s-10"))
    watch.quiet_until(130)
    assert shape(watch.wait()) == [(11, True)]
    assert watch.minutes() >= 130


def test_the_next_phases_session_replaces_the_one_before(watch: Watch) -> None:
    """Its removal by the finish of the plan is no stop."""
    watch.settle()

    def next_phase() -> None:
        watch.record(10, "implement-setup-task", "s-10-next")
        watch.works("s-10-next")
        write_files(
            watch.state.sample.worktrees / SAMPLE_NAMES.branch(10),
            {".sph/led/s-10-next.json": json.dumps({"lead": "user", "ask": False})},
        )
        watch.open("s-10-next")

    watch.at(4, next_phase)
    watch.quiet_until(100)
    assert shape(watch.wait()) == [(11, True)]
    assert watch.minutes() >= 100


def test_a_report_after_the_hand_off_that_reached_nobody_wakes(watch: Watch) -> None:
    """The task is in its next phase, which has no session yet: the leading session starts it on that report."""
    path = watch.sessions.record_path(watch.main, 10)
    path.unlink()
    watch.pin("sph-create-plan")
    watch.record(10, "create-plan", "s-10")
    watch.settle()
    watch.at(4, lambda: watch.pin("sph-implement-task"))
    watch.at(20, lambda: watch.ends(REPORT))
    events = watch.wait()
    assert 20 <= watch.minutes() < 30
    assert shape(events) == [(10, False), (10, True)] and "R-1" in events[1]["text"]
    watch.handled(events)

    def next_session() -> None:
        watch.record(10, "implement-task", "s-10-next")
        watch.works("s-10-next")
        watch.open("s-10-next")
        write_files(watch.state.sample.worktrees / SAMPLE_NAMES.branch(10),
                    {".sph/led/s-10-next.json": json.dumps({"lead": "orchestrator", "ask": False})})  # fmt: skip

    watch.at(40, next_session)
    watch.at(60, lambda: watch.ends(QUESTION, "s-10-next"))
    [event] = watch.wait()
    assert watch.minutes() >= 60 and "the s-10-next" in event["text"]


def _process(watch: Watch) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    """The phase is a process, ``run-1``, which works: the path of the task's record, the record, and its run."""
    path = watch.sessions.record_path(watch.main, 10)
    record = watch.sessions.empty()
    pid = watch.machine.idle().pid
    run = watch.sessions.add_run(record, phase="implement-task", session_id="run-1", pid=pid,
                                 started=watch.sessions.process_started(pid), model=None,
                                 permission_mode="auto")  # fmt: skip
    watch.sessions.save(path, record)
    watch.open()
    watch.works("run-1")
    return path, record, run


def test_a_process_wakes_for_a_silent_turn_only(watch: Watch) -> None:
    """The background command that runs it ends with its turn, and has woken the session."""
    path, record, run = _process(watch)
    watch.slow()
    watch.settle()
    [event] = watch.wait()
    assert 60 < watch.minutes() < 80 and shape([event]) == [(10, True)] and "run-1" in event["text"]
    watch.handled([event])

    def ends() -> None:
        watch.ends(QUESTION, "run-1")
        watch.sessions.end_turn(run)
        watch.sessions.save(path, record)

    def resumed() -> None:
        """Its process has just started, and wrote nothing yet: the last event is of the turn before."""
        run["pid"] = watch.machine.idle().pid
        run["started"] = watch.sessions.process_started(run["pid"])
        watch.sessions.save(path, record)

    watch.at(100, ends)
    watch.at(180, resumed)
    watch.quiet_until(210)
    assert shape(watch.wait()) == [(10, False), (11, True)]
    assert watch.minutes() >= 210


# --------------------------------------------------------------------------- #
# The questions and the reports, in the ledger
# --------------------------------------------------------------------------- #


def _asks(words: str, *more: str, phase: str = "implement-task") -> str:
    return "\n".join([f"[phase: question] {phase}", f"1. {words}", "   Whose: the user's — a choice", *more])


MERGE = _asks("Finish the task?", "   Blocks: merge")
UNREAD = "[phase: question] implement-task · #10\nWhich one?"


def test_two_phases_that_end_together_wake_once(watch: Watch) -> None:
    """Three minutes apart, and between two looks: nothing is copied, each event names the entries."""
    watch.phase(11)
    watch.open("s-10", "s-11")
    watch.works("s-11")
    watch.settle()
    seen: list[float] = []
    record = watch.module.epic_ledger.record

    def recorded(*args: Any) -> Any:
        seen.append(watch.minutes())
        return record(*args)

    watch.patch(watch.module.epic_ledger, "record", recorded)
    watch.at(4, lambda: watch.ends(f"Pushed.\n\n{QUESTION}"))
    watch.at(7, lambda: watch.ends(REPORT, "s-11"))
    events = watch.wait()
    assert shape(events) == [(10, True), (11, True)] and watch.minutes() < 9
    assert "Q-1" in events[0]["text"] and "R-1" in events[1]["text"]
    assert 4 <= seen[0] <= 4.5
    [question, report] = watch.ledger()
    assert (question["tasks"], question["number"], question["context"]) == ([10], 1, "Pushed.")
    assert (report["tasks"], report["text"]) == ([11], REPORT)


@pytest.mark.parametrize("text", [MERGE, UNREAD], ids=["blocks a merge", "cannot be read"])
def test_a_question_that_cannot_wait_ends_it_at_once(watch: Watch, text: str) -> None:
    watch.settle()
    watch.at(4, lambda: watch.ends(text))
    [event] = watch.wait()
    assert shape([event]) == [(10, True)] and "Q-1" in event["text"]
    assert watch.minutes() <= 4.5


@pytest.mark.parametrize("how", ["process", "sent"])
def test_a_message_already_received_is_recorded_and_wakes_nobody(watch: Watch, how: str) -> None:
    if how == "process":
        _process(watch)
    watch.settle()
    watch.at(4, lambda: watch.ends(MERGE, "run-1" if how == "process" else "s-10", arrived=how == "sent"))
    watch.quiet_until(30)
    assert shape(watch.wait()) == [(10, False), (11, True)]
    assert watch.minutes() >= 30
    assert [entry["blocks"] for entry in watch.ledger()] == ["merge"]


def test_a_message_answered_by_hand_is_not_recorded(watch: Watch) -> None:
    """Sent, received, then answered before any look."""
    watch.settle()
    watch.ends(QUESTION, arrived=True)
    watch.hears("[orchestrator]\n\nSettled: 1 A.")
    watch.works()
    assert watch.look() == [] and watch.ledger() == []


def test_a_question_after_a_give_back_sent_alone_wakes(watch: Watch) -> None:
    watch.settle()

    def given_back() -> None:
        watch._write("s-10", sent("[phase: given back] implement-task · #10", at=watch._stamp(), **ARRIVED))
        watch.ends(QUESTION)

    watch.at(4, given_back)
    assert shape(watch.wait()) == [(10, True)]


def _hangs(watch: Watch, *words: str) -> None:
    """The command of git that holds ``words`` never ends: only the limit of the look ends it, here at once
    (``test_sph_utils.py`` proves that the limit kills a real one)."""
    import processes  # type: ignore[import-not-found]

    real = watch.state._real_run

    def run(cmd: list[str], **kwargs: Any) -> Any:
        if not set(words) <= set(cmd):
            return real(cmd, **kwargs)
        assert processes._limit_s == watch.module.COMMAND_S, "nothing would end it"
        raise subprocess.TimeoutExpired(cmd, processes._limit_s)

    watch.patch(watch.state, "_real_run", run)


@pytest.mark.parametrize("what", ["github", "the ledger", "a command that hangs"])
def test_a_message_that_could_not_be_recorded_is_told_whole(watch: Watch, what: str) -> None:
    """At once, and once; then recorded once, by the first look that can, with an event that wakes nobody."""
    watch.settle()
    text = f"Pushed.\n\n{QUESTION}"

    def breaks() -> None:
        if what == "github":
            watch.github.refuse.add("epic")
        elif what == "the ledger":
            watch.github.refuse.add("labels")
        else:
            _hangs(watch, "worktree", "add")
        watch.ends(text)

    before = watch.state._real_run
    watch.at(4, breaks)
    [event] = watch.wait()
    assert shape([event]) == [(10, True)] and watch.minutes() <= 4.5
    assert event["text"].endswith(text) and "not in the ledger yet: " in event["text"]
    watch.handled([event])
    watch.at(7, lambda: watch.ends(MERGE))
    [other] = watch.wait()
    assert other["text"].endswith(MERGE) and 7 <= watch.minutes() <= 7.5
    watch.handled([other])
    watch.github.refuse.clear()
    watch.patch(watch.state, "_real_run", before)
    events = watch.look()
    assert shape(events) == [(10, False), (10, False)]
    assert ["Q-1" in events[0]["text"], "Q-2" in events[1]["text"]] == [True, True]
    assert len(watch.ledger()) == 2
    watch.handled(events)
    assert watch.look() == []


def test_a_message_in_an_outage_does_not_hasten_what_is_said_of_it(watch: Watch) -> None:
    """The looks that a message starts are not counted among those that failed."""
    watch.settle()
    watch.github.refuse.add("epic")
    for minute in (4, 5, 6, 7, 8):
        watch.at(minute, lambda: watch.ends(QUESTION, arrived=True))
    events = watch.wait()
    assert [event["task"] for event in events] == [10] * 5 + [None]
    assert watch.minutes() >= 15


@pytest.mark.parametrize("twice", [False, True], ids=["one message", "two of the same question"])
def test_a_watch_stopped_before_it_kept_its_file_records_nothing_twice(watch: Watch, twice: bool) -> None:
    watch.settle()
    watch.ends(QUESTION)
    if twice:
        watch.ends(f"It still waits.\n\n{QUESTION}")
    before = watch.file.read_text(encoding="utf-8")
    events = watch.look()
    ledger = watch.ledger()
    watch.file.write_text(before, encoding="utf-8")
    assert shape(watch.look()) == shape(events) == [(10, True)] * (2 if twice else 1)
    assert watch.ledger() == ledger and len(ledger) == 1
    assert [note["text"] for note in ledger[0]["notes"]] == (["It still waits."] if twice else [])


def test_each_message_between_two_looks_is_recorded(watch: Watch) -> None:
    """One that the leading session wrote over included; a question asked again keeps its entry."""
    watch.settle()
    watch.ends(QUESTION)
    watch.hears("[orchestrator]\n\nAnother task was merged.")
    again = QUESTION.replace("1. Which one?", "1. And this?\n   Whose: the user's — x\n2. Which one?")
    watch.ends(f"{again}\n   Blocks: pull-request")
    events = watch.look()
    assert shape(events) == [(10, True), (10, True)]
    first, second = watch.ledger()
    assert (first["id"], first["number"], first["blocks"]) == ("Q-1", 2, "pull-request")
    assert second["original"].startswith("And this?")
    assert "Q-2, Q-1" in events[1]["text"]


@pytest.mark.parametrize("kind", ["session", "process"])
def test_the_report_after_the_finish_is_recorded(watch: Watch, kind: str) -> None:
    """The finish deleted the record of the task and its worktree before the phase reported."""
    if kind == "process":
        _process(watch)
    watch.settle()
    watch.sessions.record_path(watch.main, 10).unlink()
    watch.state.sample.git("worktree", "remove", "--force", str(watch.state.sample.worktrees / SAMPLE_NAMES.branch(10)))
    watch.open()
    watch.look()
    # Its line names no phase that the ledger knows: the last one that the watch saw.
    watch.ends("[phase: report] the finish · #10\nMerged.", "run-1" if kind == "process" else "s-10")
    last = watch.look()[-1]
    assert (last["task"], last["wakes"]) == (10, kind == "session") and "R-1" in last["text"]
    [report] = watch.ledger()
    assert (report["kind"], report["phase"]) == ("report", "implement-task")
    watch.handled([last])
    watch.ends(QUESTION, "run-1" if kind == "process" else "s-10")
    assert watch.look() == []  # over: it is not followed any more


def test_the_report_of_the_finish_is_recorded_after_another_one(watch: Watch) -> None:
    """The user said "Not now" to the finish, the phase reported, then they had it finish."""
    watch.settle()
    watch.ends(REPORT)
    watch.handled(watch.look())
    watch.sessions.record_path(watch.main, 10).unlink()
    watch.open()
    watch.look()
    watch.ends("[phase: report] implement-task · #10\nMerged.")
    assert "R-2" in watch.look()[-1]["text"]


def test_a_process_that_finishes_its_task_stays_one(watch: Watch) -> None:
    """The finish deletes the record of the task, and Claude Code lists a working ``claude -p`` as a session."""
    _process(watch)
    watch.settle()
    watch.sessions.record_path(watch.main, 10).unlink()
    work = watch.state.sample.worktrees / SAMPLE_NAMES.branch(10)
    watch.claude.agents(
        [{"id": None, "sessionId": "run-1", "name": None, "cwd": str(work), "status": "busy", "pid": 1}]
    )
    watch.look()
    watch.ends(REPORT, "run-1")
    last = watch.look()[-1]
    assert "R-1" in last["text"] and "the process run-1" in last["text"] and not last["wakes"]


def test_the_report_of_a_phase_is_recorded_once_the_next_one_runs(watch: Watch) -> None:
    """A plan that its user leads for the whole task starts the next session itself."""
    path = watch.sessions.record_path(watch.main, 10)
    path.unlink()
    watch.pin("sph-create-plan")
    watch.record(10, "create-plan", "s-10")
    watch.settle()
    watch.pin("sph-implement-task")
    watch.record(10, "implement-task", "s-10-next")
    watch.works("s-10-next")
    watch.open("s-10", "s-10-next")
    watch.settle()
    watch.ends(REPORT.replace("implement-task", "create-plan"))
    [event] = watch.look()
    assert "the s-10" in event["text"] and watch.ledger()[0]["phase"] == "create-plan"


@pytest.mark.parametrize("arrived", [False, True], ids=["reached nobody", "sent to who led it"])
def test_the_report_of_a_plan_that_ended_before_the_first_look(watch: Watch, arrived: bool) -> None:
    """A plan started by hand makes its task part of the epic, hands off, and starts the session that leads the epic. A
    report that was sent was handled by who led that plan, over since."""
    watch.sessions.record_path(watch.main, 10).unlink()
    watch.record(10, "create-plan", "s-10")
    watch.works("s-10-hand")
    watch.now += timedelta(minutes=1)
    watch.ends(REPORT, arrived=arrived)
    watch.open("s-10", "s-10-hand")
    events = watch.look()
    assert shape(events) == ([] if arrived else [(10, True)])
    assert [entry["id"] for entry in watch.ledger()] == ([] if arrived else ["R-1"])
    watch.handled(events)
    assert watch.look() == []


def test_a_question_asked_in_its_form_and_on_a_card_is_told(watch: Watch) -> None:
    """In a folder never trusted, no hook refuses the card."""
    watch.settle()
    card = {"type": "tool_use", "id": "t-card", "name": "AskUserQuestion", "input": {}}
    watch._write("s-10", [says("m-card", {"type": "text", "text": QUESTION}, card, at=watch._stamp(), stop="tool_use")])
    [event] = watch.look()
    assert event["wakes"] and "Q-1" in event["text"]


def test_a_file_from_before_the_ledger_was_written_by_the_watch(watch: Watch) -> None:
    """What it told was handled by hand; the next message is recorded."""
    watch.ends(QUESTION)
    watch.settle()
    watch.ledger_file().unlink()
    data = json.loads(watch.file.read_text(encoding="utf-8"))
    for task in data["seen"]["tasks"].values():
        del task["conversations"], task["last_phase"]
    data["seen"]["tasks"]["10"]["session"]["message"] = watch.module.transcripts.last_turn("s-10").mark
    watch.file.write_text(json.dumps(data), encoding="utf-8")
    assert watch.look() == [] and watch.ledger() == []
    watch.ends(REPORT)
    assert shape(watch.look()) == [(10, True)] and [entry["id"] for entry in watch.ledger()] == ["R-1"]


def test_nothing_of_a_task_led_alone_is_recorded(watch: Watch) -> None:
    """Its messages are told as they always were, and seen at the next look."""
    watch.settle(10)
    watch.at(4, lambda: watch.ends(MERGE))
    [event] = watch.wait(10)
    assert shape([event]) == [(10, True)] and "did not reach you" in event["text"]
    assert 10 <= watch.minutes() < 11
    assert watch.ledger() == []


def test_whether_a_watch_runs(watch: Watch) -> None:
    """A second one, which replaces the first, included; one that was killed runs no more."""
    import epic_state  # type: ignore[import-not-found]

    def runs() -> bool:
        said = watch.run("handled", "--through", "0")["watch"]
        assert epic_state.state(EPIC, SAMPLE_NAMES, watch.main)["watch"] is said
        return bool(said)

    assert runs() is False
    watch.settle()
    seen: list[bool] = []

    def second() -> None:
        seen.append(runs())
        watch.pull_request("CLOSED", 9)
        watch.wait()
        seen.append(runs())  # the first one has not seen yet that it was replaced

    watch.at(4, second)
    assert watch.run("wait")["status"] == "replaced"
    assert seen == [True, True] and runs() is False
    code = (
        "import sys, time, pathlib, epic_state, task_names\n"
        f"with epic_state.watching({EPIC}, task_names.TaskNames({SAMPLE_NAMES.prefix!r}), pathlib.Path(sys.argv[1])):\n"
        "    print('runs', flush=True)\n"
        "    time.sleep(60)\n"
    )
    argv = [sys.executable, "-c", code, str(watch.main)]
    with subprocess.Popen(
        argv, env={**os.environ, "PYTHONPATH": str(HARNESS_SCRIPTS)}, stdout=subprocess.PIPE
    ) as other:
        assert other.stdout is not None and other.stdout.readline()
        assert runs() is True
        other.kill()
    assert runs() is False


# --------------------------------------------------------------------------- #
# The mode and the cost
# --------------------------------------------------------------------------- #


@pytest.fixture
def keyed(watch: Watch) -> Watch:
    write_settings(watch.main, {"reviewer_api_key_helper": "print-the-key"}, "settings.local.json")
    watch.leads("user")  # nothing of the phase wakes, and nothing of it is recorded
    return watch


def test_api_mode_is_proposed_once_then_again_after_a_no_that_expired(keyed: Watch) -> None:
    """The use is measured every half hour, never by ``look``; whatever the number of measures, one proposal stands.
    The second one is given even when the watch that saw it was stopped before it said so."""
    keyed.settle()
    assert keyed.claude.runs() == []
    keyed.slow()
    keyed.at(10, lambda: keyed.usage(SHORT))
    [event] = keyed.wait()
    assert 30 <= keyed.minutes() < 45
    assert shape([event]) == [(None, True)] and "API mode" in event["text"]
    keyed.handled([event])
    keyed.at(130, lambda: keyed.api_mode.decline(keyed.repo))
    measures = len(keyed.claude.runs())
    keyed.wait_cut()
    [again] = keyed.wait()
    assert "API mode" in again["text"]
    # The "no" held until the 5-hour window started again, four hours after the last measure before it.
    assert keyed.minutes() > 300
    assert 6 <= len(keyed.claude.runs()) - measures <= keyed.minutes() / 30


def test_the_return_to_quota_mode_wakes(keyed: Watch) -> None:
    """Whoever switched it, and even when the watch that saw it was stopped before it said so."""
    keyed.usage(SHORT)
    keyed.api_mode.check(keyed.repo)
    keyed.settle()
    keyed.api_mode.set_mode(keyed.repo, "credits")
    assert keyed.look() == []
    keyed.usage(FINE)
    assert keyed.api_mode.check(keyed.repo)["returned"] is True
    keyed.wait_cut()
    [event] = keyed.wait()
    assert shape([event]) == [(None, True)] and "quota mode" in event["text"]


@pytest.mark.parametrize("why", ["a shortage is over", "the window started again", "the user's order"])
def test_the_return_to_quota_mode_says_why(keyed: Watch, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    """The reason that ``check`` gives, whose answer the watch, which made the measure, does not show."""
    keyed.settle()
    check, answers = keyed.api_mode.check, []

    def checked(repo: Any) -> Any:
        answers.append(check(repo))
        return answers[-1]

    monkeypatch.setattr(keyed.module.api_mode, "check", checked)
    keyed.usage(SHORT if why == "a shortage is over" else FINE)
    keyed.api_mode.set_mode(keyed.repo, "credits")
    assert keyed.look() == []
    keyed.usage(FINE)
    if why == "the user's order":
        keyed.at(4, lambda: keyed.api_mode.set_mode(keyed.repo, "subscription"))
    [event] = keyed.wait()
    [back] = [answer["why"] for answer in answers if answer["returned"]] or [None]
    assert (back is None) == (why == "the user's order")
    assert event["text"].startswith(f"the phases are back in quota mode{'' if back is None else f': {back}'}. ")


def test_a_step_of_the_cost_wakes_once(keyed: Watch) -> None:
    """The highest one passed; what was spent before the watch is known. An alert given elsewhere hides nothing, nor
    does a watch that was stopped before it said so."""
    keyed.api_mode.put_run(keyed.repo, "r", task=10, phase="create-plan", account="credits", epic=EPIC)
    keyed.api_mode.count(keyed.repo, "r", 31)
    keyed.settle()
    keyed.api_mode.count(keyed.repo, "r", 59)
    assert keyed.look() == []

    def spend() -> None:
        keyed.api_mode.count(keyed.repo, "r", 95)
        keyed.api_mode.spent(keyed.repo, EPIC)

    keyed.at(4, spend)
    keyed.wait_cut()
    [event] = keyed.wait()
    assert shape([event]) == [(None, True)] and "$90" in event["text"]
    keyed.handled([event])
    assert keyed.look() == []


# --------------------------------------------------------------------------- #
# Gathered, given again, handled
# --------------------------------------------------------------------------- #


def test_events_that_arrive_together_wake_once(watch: Watch) -> None:
    """What comes within four minutes of the first one is in the same answer, even between two looks."""
    watch.settle()
    watch.at(4, lambda: watch.pull_request("CLOSED", 9))
    watch.at(9.5, lambda: _close(watch, "COMPLETED"))
    events = watch.wait()
    assert shape(events) == [(10, True), (11, True)]
    assert watch.minutes() < 11


def test_what_a_look_gave_does_not_end_the_wait_that_runs(watch: Watch) -> None:
    """A new ``wait`` gives it, for nothing says it was handled."""
    watch.settle()
    watch.at(4, lambda: watch.pull_request("CLOSED", 9))
    given: list[Any] = []
    watch.at(7, lambda: given.extend(watch.look()))
    watch.at(30, lambda: _close(watch, "COMPLETED"))
    watch.ends(QUESTION, arrived=True)
    watch.look()
    events = watch.wait()
    assert (10, True) in shape(given)
    assert watch.minutes() >= 30 and (11, True) in shape(events) and (10, True) in shape(events)
    before = watch.now
    assert watch.wait() == events
    assert watch.now - before < timedelta(minutes=1)  # they are old: nothing to gather


def test_an_event_is_given_until_it_is_handled(watch: Watch) -> None:
    watch.settle()
    watch.pull_request("CLOSED", 9)
    [first] = watch.look()
    assert watch.wait() == [first] == watch.look()
    _close(watch, "COMPLETED")
    [_, second] = watch.look()
    assert watch.handled([first]) == 1
    assert watch.wait() == [second]
    assert watch.handled([second]) == 0
    assert watch.look() == []


def test_the_first_look_gives_what_would_never_be_said(watch: Watch) -> None:
    """A message that ended a turn; not a merge, a pull request or a phase, which stand."""
    watch.pull_request("OPEN", 9)
    _close(watch, "COMPLETED")
    assert watch.look() == []
    watch.file.unlink()
    watch.ends(QUESTION)
    assert shape(watch.look()) == [(10, True)]
    watch.file.unlink()
    watch.hears("[orchestrator]\n\nSettled: 1 A.")
    watch.works()
    watch.now += timedelta(minutes=61)
    assert shape(watch.look()) == [(10, True)]
    watch.file.unlink()
    watch.open()  # it had stopped long before anyone looked
    assert shape(watch.look()) == [(10, True)]


def test_a_new_wait_replaces_the_one_before(watch: Watch) -> None:
    watch.settle()
    events: list[Any] = []

    def second() -> None:
        watch.pull_request("CLOSED", 9)
        events.extend(watch.wait())

    watch.at(4, second)
    assert watch.run("wait") == {"status": "replaced", "events": []}
    assert shape(events) == [(10, True)]


def test_a_wait_replaced_during_its_own_look_gives_nothing(watch: Watch, monkeypatch: pytest.MonkeyPatch) -> None:
    watch.settle()
    watch.pull_request("CLOSED", 9)
    measure, given = watch.module._measure, []

    def another_starts(of: Any) -> None:
        monkeypatch.setattr(watch.module, "_measure", measure)
        given.extend(watch.wait())

    monkeypatch.setattr(watch.module, "_measure", another_starts)
    assert watch.run("wait") == {"status": "replaced", "events": []}
    assert shape(given) == [(10, True)]


# --------------------------------------------------------------------------- #
# What cannot be read
# --------------------------------------------------------------------------- #


def _break(watch: Watch, what: str) -> Callable[[], None]:
    """Make the look fail; how to repair it."""
    if what == "sessions":
        watch.claude.agents("not json")
        return lambda: watch.open("s-10")
    if what == "github":
        watch.github.refuse = {"epic"}
        return watch.github.refuse.clear
    path = watch.repo.mode_file if what == "mode" else watch.repo.runs_file
    path.write_text("not json", encoding="utf-8")
    return path.unlink


@pytest.mark.parametrize("what", ["sessions", "github", "mode", "runs"])
def test_a_look_that_reads_a_part_changes_nothing(keyed: Watch, what: str) -> None:
    """Six in a row are one event, told once until a look succeeds: a night with no network costs one wake-up."""
    keyed.settle()
    before = json.loads(keyed.file.read_text(encoding="utf-8"))
    repair = _break(keyed, what)
    out = keyed.run("look", code=2)
    assert set(out) == {"error", "detail"} and out["detail"]
    assert json.loads(keyed.file.read_text(encoding="utf-8")) == before
    [event] = keyed.wait()
    assert 15 <= keyed.minutes() < 25 and shape([event]) == [(None, True)]
    keyed.handled([event])
    keyed.at(45, repair)
    keyed.at(50, lambda: _break(keyed, what))
    [again] = keyed.wait()
    assert keyed.minutes() > 63 and shape([again]) == [(None, True)]


def test_a_command_that_hangs_fails_the_look(watch: Watch) -> None:
    """The file is locked meanwhile: nothing else would ever end it, nor say it."""
    _hangs(watch, "ls-remote")
    assert "timed out" in watch.run("look", code=2)["detail"]


@pytest.mark.parametrize("content", ["not json", "[]", '{"next": 1}'])
@pytest.mark.parametrize("command", ["wait", "look", "handled"])
def test_a_file_that_cannot_be_used_stops_it(watch: Watch, command: str, content: str) -> None:
    write_files(watch.main, {str(watch.file.relative_to(watch.main)): content})
    out = watch.run(command, *(["--through", "3"] if command == "handled" else []), code=2)
    assert set(out) == {"error", "detail"} and str(watch.file) in out["detail"]
    assert watch.file.read_text(encoding="utf-8") == content


def test_bad_arguments(watch: Watch) -> None:
    for command, args in (("wait", ["--through", "3"]), ("handled", []), ("other", [])):
        assert watch.run(command, *args, code=2)["error"] == "bad arguments"


def test_a_task_led_alone_is_watched(watch: Watch) -> None:
    watch.github.add(5, title="Alone", labels=LANE)
    watch.settle(5)
    watch.at(4, lambda: watch.pull_request("CLOSED", 9, number=5))
    [event] = watch.wait(5)
    assert shape([event]) == [(5, True)]
    assert watch.handled([event], 5) == 0
    assert watch.look() == []  # the epic's watch is another
