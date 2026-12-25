"""Tests for ``SPHarness/scripts/api_mode.py``: the mode of the phases that an orchestrator leads, and their cost.

``claude`` is the fake of ``conftest.py``, which answers ``/usage`` as a test scripts it; the clock is injected.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import Sample
from SPHarness.tests.conftest import FakeClaude, write_settings

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
EPIC, TASK, OTHER = 5, 7, 8
KEY = "print-the-key --now"


def usage(week: float, day: int, five: float = 10, elapsed: str = "1h of 5h") -> list[dict]:
    return [
        {"text": f"Current session: {five:g}% used · {elapsed} · resets at 10pm (Europe/Paris)"},
        {"text": f"Current week (all models): {week:g}% used · day {day} of 7 · resets Dec 24 (Europe/Paris)"},
    ]


FINE = usage(10, 2)
WEEK = usage(31, 2)  # ahead of 15 % a day
WINDOW = usage(10, 2, five=80, elapsed="3h 25m of 5h")
BOTH = usage(31, 2, five=80, elapsed="3h 25m of 5h")
UNREAD = [{"text": "You are using your subscription."}]
REJECTED = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}
WINDOW_ENDS = NOW + timedelta(hours=1, minutes=35)


class Mode:
    """The sample's main checkout with a key command, and the calls of the script there."""

    def __init__(self, sample: Sample, claude: FakeClaude, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        import api_mode  # type: ignore[import-not-found]
        import quota  # type: ignore[import-not-found]
        from launchers import sessions  # type: ignore[import-not-found]

        self.main, self.claude, self.sessions, self.module = sample.main, claude, sessions, api_mode
        self._capsys, self._monkeypatch, self._quota = capsys, monkeypatch, quota
        self.repo = api_mode.Repository.of(sample.main)
        self.at(NOW)

    def at(self, now: datetime) -> None:
        self._monkeypatch.setattr(self._quota, "now", lambda: now)

    def call(self, *args: str, use: list[dict] | None = None, probe: list[dict] | None = None) -> dict:
        self.claude.script(usage=UNREAD if use is None else use, probe=probe or [])
        self.code = self.module.main(list(args))
        return json.loads(self._capsys.readouterr().out)

    def run(self, session_id: str, *, task: int = TASK, account: str = "credits", epic: int | None = None) -> None:
        self.module.put_run(self.repo, session_id, task=task, phase="create-plan", account=account, epic=epic)

    def record(self, session_id: str, task: int = TASK, phase: str = "create-plan", **changes: Any) -> Path:
        """Put the run ``session_id`` in the task's record; its path."""
        path = self.sessions.record_path(self.main, task)
        record = self.sessions.load(path)
        entry = self.sessions.add_run(
            record, phase=phase, session_id=session_id, pid=None, started=None, model=None,
            permission_mode="auto",
        )  # fmt: skip
        entry.update(changes)
        self.sessions.save(path, record)
        return path

    def says(self, path: Path, session_id: str, result: str, **more: Any) -> None:
        outcome = self.sessions.outcome_path(path, session_id)
        outcome.parent.mkdir(exist_ok=True)
        outcome.write_text(json.dumps({"ok": True, "result": result, **more}), encoding="utf-8")


@pytest.fixture
def mode(
    sample: Sample, fake_claude: FakeClaude, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Mode:
    monkeypatch.chdir(sample.main)
    write_settings(sample.main, {"reviewer_api_key_helper": KEY}, "settings.local.json")
    return Mode(sample, fake_claude, capsys, monkeypatch)


# --------------------------------------------------------------------------- #
# The mode
# --------------------------------------------------------------------------- #


def test_the_mode_is_the_repositorys(mode: Mode, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Quota mode until it is set; read from another checkout; the key's command is nowhere."""
    quota_mode = {"mode": "subscription", "key": True, "window_ends": None, "keep": None, "on_credits": []}
    assert mode.call("state") == quota_mode
    ends = (NOW + timedelta(hours=4)).isoformat()
    api_mode = {"mode": "credits", "key": True, "window_ends": ends, "keep": False, "on_credits": []}
    assert mode.call("set", "credits", use=FINE) == api_mode
    monkeypatch.chdir(sample_worktree)
    assert mode.call("state")["mode"] == "credits"
    assert mode.call("set", "subscription") == quota_mode
    monkeypatch.chdir(mode.main)
    assert mode.call("state")["mode"] == "subscription"
    assert KEY not in mode.repo.mode_file.read_text(encoding="utf-8")


def test_with_no_key_command_there_is_no_api_mode(mode: Mode) -> None:
    """Refused with the page to read; a mode set before the key went reads as the subscription, and nothing is
    measured; the look ends that mode, one that the user keeps too, so that a key set again, for the reviewers alone,
    does not bring it back."""
    mode.call("set", "credits", "--keep", use=FINE)
    settings = mode.main / ".sph" / "settings.local.json"
    key, runs = settings.read_text(encoding="utf-8"), len(mode.claude.runs())
    settings.unlink()
    out = mode.call("set", "credits", use=WEEK)
    assert (mode.code, out["error"]) == (1, "no key")
    assert 'SPHarness/docs/install.md, "The reviewers on API credits"' in out["detail"]
    quota_mode = {"mode": "subscription", "key": False, "window_ends": None, "keep": None, "on_credits": []}
    assert mode.call("state") == quota_mode
    nothing = {"use": None, "sparing": None, "propose": False, "returned": False, "why": None}
    assert mode.call("check", use=WEEK) == {**quota_mode, **nothing}
    assert len(mode.claude.runs()) == runs
    settings.write_text(key, encoding="utf-8")
    assert mode.call("state")["mode"] == "subscription"


def test_a_look_with_no_key_command_leaves_a_mode_that_cannot_be_read(mode: Mode) -> None:
    (mode.main / ".sph" / "settings.local.json").unlink()
    mode.repo.mode_file.write_text("not json", encoding="utf-8")
    assert (mode.call("check")["mode"], mode.code) == ("subscription", 0)
    assert mode.repo.mode_file.read_text(encoding="utf-8") == "not json"


def test_a_look_says_whether_the_subscription_needs_sparing(mode: Mode) -> None:
    """The second look, after the user's yes: neither API mode already on nor a "no" given to another orchestrator
    makes a quota that is still short look recovered."""
    assert mode.call("check", use=WEEK)["sparing"] is True
    mode.call("decline")
    out = mode.call("check", use=WEEK)
    assert (out["propose"], out["sparing"]) == (False, True)
    mode.call("set", "credits", use=WEEK)
    out = mode.call("check", use=WEEK)
    assert (out["mode"], out["propose"], out["sparing"]) == ("credits", False, True)
    assert mode.call("check", use=UNREAD)["sparing"] is None
    assert mode.call("check", use=FINE)["sparing"] is False


@pytest.mark.parametrize("content", ["not json", "{}", '{"mode": "credits"}', "[]"])
def test_a_mode_that_cannot_be_read_is_refused(mode: Mode, content: str) -> None:
    mode.repo.mode_file.write_text(content, encoding="utf-8")
    for args in (["state"], ["check"], ["set", "credits"], ["set", "subscription"], ["decline"]):
        out = mode.call(*args, use=WEEK)
        assert mode.code == 1 and str(mode.repo.mode_file) in out["detail"], args
    assert mode.repo.mode_file.read_text(encoding="utf-8") == content


def test_bad_arguments_are_exit_2(mode: Mode) -> None:
    for args in ([], ["set", "api"], ["set", "subscription", "--keep"], ["spent"]):
        with pytest.raises(SystemExit) as stop:
            mode.module.main(args)
        assert stop.value.code == 2, args


@pytest.mark.parametrize(
    ("use", "probe", "said"),
    [
        pytest.param(WEEK, [], "31 %", id="week"),
        pytest.param(WINDOW, [], "80 %", id="window"),
        pytest.param(UNREAD, [REJECTED], "has reached its limit", id="limit"),
    ],
)
def test_api_mode_is_proposed_when_the_subscription_needs_sparing(
    mode: Mode, use: list[dict], probe: list[dict], said: str
) -> None:
    out = mode.call("check", use=use, probe=probe)
    assert (out["mode"], out["propose"], out["returned"]) == ("subscription", True, False)
    assert said in out["why"] and out["use"] == out["why"]


def test_api_mode_is_not_proposed_otherwise(mode: Mode) -> None:
    """While the quota is fine, with no use read, and in API mode."""
    out = mode.call("check", use=FINE)
    assert (out["propose"], out["why"]) == (False, None) and "10 %" in out["use"]
    out = mode.call("check", use=UNREAD)
    assert (out["propose"], out["use"]) == (False, None)
    mode.call("set", "credits", use=WEEK)
    assert mode.call("check", use=WEEK)["propose"] is False


def _tomorrow(now: datetime) -> datetime:
    day = now.astimezone().date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day).astimezone()


# Each reason to propose API mode, as the look reads it: the use, and the answer of the probe when that use is not read.
REASONS = {
    "window-alone": (WINDOW, None),
    "window-with-no-end": (usage(10, 2, five=80, elapsed="x"), None),
    "week": (WEEK, None),
    "both": (BOTH, None),
    "limit": (UNREAD, [REJECTED]),
}
# A "no" to these holds until the 5-hour window starts again; to the others, until the next day.
UNTIL_THE_WINDOW = {"window-alone": WINDOW_ENDS, "window-with-no-end": NOW + timedelta(hours=5)}


@pytest.fixture(params=REASONS)
def reason(request: pytest.FixtureRequest) -> str:
    return request.param


def _look(mode: Mode, reason: str, *args: str) -> dict:
    use, probe = REASONS[reason]
    return mode.call(*(args or ["check"]), use=use, probe=probe)


def _propose(mode: Mode, reason: str) -> None:
    """The look that proposes API mode for ``reason``, an older proposal, whose window is long past, in the file."""
    mode.at(NOW - timedelta(days=1))
    mode.call("check", use=WINDOW)
    mode.call("check", use=FINE)
    mode.at(NOW)
    assert _look(mode, reason)["propose"] is True


@pytest.mark.parametrize("late", [pytest.param(False, id="at-once"), pytest.param(True, id="late")])
def test_how_long_a_no_holds(mode: Mode, reason: str, late: bool) -> None:
    """Said late, the window has started again, and another orchestrator has looked and found the use fine."""
    _propose(mode, reason)
    said = WINDOW_ENDS + timedelta(minutes=20) if late else NOW
    if late:
        mode.at(said)
        mode.call("check", use=FINE)
    until = UNTIL_THE_WINDOW.get(reason, _tomorrow(said))
    assert datetime.fromisoformat(mode.call("decline")["until"]) == until
    if until > said:
        mode.at(until - timedelta(minutes=1))
        assert _look(mode, reason)["propose"] is False
    mode.at(max(until, said))
    assert _look(mode, reason)["propose"] is True


def test_a_yes_looks_again(mode: Mode, reason: str) -> None:
    """The reason still there, API mode is set; gone while the card waited, the need is gone."""
    _propose(mode, reason)
    assert _look(mode, reason)["sparing"] is True
    assert mode.call("check", use=FINE)["sparing"] is False


def test_the_return_once_the_reason_is_gone(mode: Mode, reason: str) -> None:
    _propose(mode, reason)
    _look(mode, reason, "set", "credits")
    assert _look(mode, reason)["mode"] == "credits"
    out = mode.call("check", use=FINE)
    assert (out["mode"], out["returned"]) == ("subscription", True)


def test_a_no_said_in_api_mode_follows_the_last_look(mode: Mode) -> None:
    """The user goes back to quota mode while the subscription still needs sparing: the "no" holds for what the last
    look found, not for the older proposal; a use that cannot be read changes nothing."""
    mode.call("check", use=WINDOW)
    mode.call("set", "credits", use=WINDOW)
    mode.call("check", use=BOTH)
    mode.call("check", use=UNREAD)
    mode.call("set", "subscription")
    assert datetime.fromisoformat(mode.call("decline")["until"]) == _tomorrow(NOW)
    mode.call("set", "credits", use=WINDOW)
    mode.call("set", "subscription")
    assert datetime.fromisoformat(mode.call("decline")["until"]) == WINDOW_ENDS


def test_the_return_is_on_a_change_seen_in_api_mode_once(mode: Mode) -> None:
    mode.call("set", "credits", use=BOTH)
    # One window recovers while the other does not; a use that cannot be read; then both are fine.
    for use in (WINDOW, WEEK, UNREAD):
        out = mode.call("check", use=use)
        assert (out["mode"], out["returned"], out["why"]) == ("credits", False, None)
    out = mode.call("check", use=FINE)
    assert (out["mode"], out["returned"]) == ("subscription", True) and "10 %" in out["why"]
    assert mode.call("check", use=FINE)["returned"] is False


def test_an_api_mode_set_while_the_quota_was_fine_lasts_until_a_change(mode: Mode) -> None:
    mode.call("check", use=WEEK)  # an older look: the one of ``set`` replaces it
    mode.call("set", "credits", use=FINE)
    assert mode.call("check", use=FINE)["mode"] == "credits"
    assert mode.call("check", use=WEEK)["mode"] == "credits"
    assert mode.call("check", use=FINE)["returned"] is True


def test_an_api_mode_set_with_no_use_read_forgets_an_older_look(mode: Mode) -> None:
    """The subscription needed sparing in quota mode, long ago: no change was seen in API mode."""
    mode.call("check", use=WEEK)
    mode.call("set", "credits", use=UNREAD)
    assert mode.call("check", use=FINE)["mode"] == "credits"
    mode.call("check", use=WEEK)
    assert mode.call("check", use=FINE)["returned"] is True


# The last answer of ``/usage`` before the window restarts, and the first one after: both fine.
LATE, RESTARTED = usage(10, 2, elapsed="4h 59m of 5h"), usage(10, 2, five=1, elapsed="1m of 5h")


def _probed(ends: datetime) -> list[dict]:
    """The probe's answer: a fine use, its 5-hour window ending at ``ends``."""
    windows = {
        "five_hour": {"utilization": 0.1, "resetsAt": ends.timestamp(), "status": "allowed"},
        "seven_day": {"utilization": 0.1, "resetsAt": (NOW + timedelta(days=5.5)).timestamp(), "status": "allowed"},
    }
    return [{"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": windows}}]


@pytest.mark.parametrize(
    ("use", "probe", "ends"),
    [
        pytest.param(FINE, [], NOW + timedelta(hours=4), id="given"),
        pytest.param(usage(10, 2, elapsed="x"), [], NOW + timedelta(hours=5), id="not-given"),
        pytest.param(UNREAD, [], NOW + timedelta(hours=5), id="no-use-read"),
        pytest.param(UNREAD, _probed(NOW - timedelta(minutes=1)), NOW + timedelta(hours=5), id="already-over"),
    ],
)
def test_an_api_mode_ends_when_the_window_of_its_order_has_restarted(
    mode: Mode, use: list[dict], probe: list[dict], ends: datetime
) -> None:
    """Set to get ahead of a shortage that never came: the quota is back with the next window, and the user is told
    that this is why."""
    mode.call("set", "credits", use=use, probe=probe)
    mode.at(ends - timedelta(minutes=1))
    out = mode.call("check", use=LATE)
    assert (out["mode"], out["returned"], out["why"]) == ("credits", False, None)
    mode.at(ends)
    out = mode.call("check", use=RESTARTED)
    assert (out["mode"], out["returned"]) == ("subscription", True)
    assert "window" in out["why"].split(";")[0] and "started again" in out["why"] and out["use"] in out["why"]


def test_a_week_that_needs_sparing_holds_the_api_mode_past_the_window(mode: Mode) -> None:
    mode.call("set", "credits", use=FINE)
    mode.at(NOW + timedelta(hours=6))
    for use in (WEEK, UNREAD):
        out = mode.call("check", use=use)
        assert (out["mode"], out["returned"]) == ("credits", False)
    assert mode.call("check", use=FINE)["returned"] is True


@pytest.mark.parametrize("use", [FINE, WEEK], ids=["fine", "short"])
def test_an_api_mode_that_the_user_keeps_lasts_until_quota_mode(mode: Mode, use: list[dict]) -> None:
    """Neither a shortage that is over nor the restart of the window ends it: "quota mode" does, or an order given
    again without the wish."""

    def lasts() -> None:
        assert mode.call("set", "credits", "--keep", use=use)["keep"] is True
        for look in (WEEK, FINE):
            out = mode.call("check", use=look)
            assert (out["mode"], out["returned"]) == ("credits", False)
        mode.at(NOW + timedelta(hours=6))
        assert mode.call("check", use=FINE)["mode"] == "credits"

    lasts()
    assert mode.call("set", "subscription")["mode"] == "subscription"
    mode.at(NOW)
    lasts()
    assert mode.call("set", "credits", use=WEEK)["keep"] is False
    assert mode.call("check", use=FINE)["returned"] is True


def test_a_mode_set_by_an_older_script_is_read(mode: Mode) -> None:
    """Its file holds neither the window nor the wish. A shortage seen and gone ends it, as before; with none, the
    window counts from the first look that finds it."""

    def older(sparing: bool | None) -> None:
        kept = {"mode": "credits", "sparing": sparing, "offer_until": None, "no_until": None}
        mode.repo.mode_file.write_text(json.dumps(kept), encoding="utf-8")

    older(True)
    assert mode.call("state")["mode"] == "credits"
    assert mode.call("check", use=FINE)["returned"] is True
    older(None)
    assert mode.call("check", use=FINE)["mode"] == "credits"
    mode.at(NOW + timedelta(hours=5))
    assert mode.call("check", use=FINE)["returned"] is True


# --------------------------------------------------------------------------- #
# The phases on the credits
# --------------------------------------------------------------------------- #


def test_on_credits_lists_the_phases_that_still_spend(mode: Mode) -> None:
    """Of every task; none that is on the subscription, was taken over, was cut by a take-over that started nothing,
    was replaced by a later run of its phase, gave its report, was set aside by a rebuilt worktree, or whose record the
    finish deleted."""
    started = mode.sessions.process_started(os.getpid())
    for session_id in ("replaced", "works", "asks", "gone"):
        mode.run(session_id)
    for task, session_id in enumerate(("taken", "cut", "over"), 20):
        mode.run(session_id, task=task)
    mode.run("other", task=OTHER)
    mode.run("quota", account="subscription")
    mode.record("replaced")
    mode.record("works", pid=os.getpid(), started=started)
    mode.says(mode.record("asks", phase="implement-task"), "asks", "[phase: question] implement-task · #7")
    mode.record("taken", 20, taken_over="s-1")
    mode.says(mode.record("cut", 21), "cut", "Reviewing.", ok=False, error="a take-over stopped it")
    mode.says(mode.record("over", 22), "over", "Done.\n[phase: report] create-plan · #7")
    mode.record("quota", 23)
    path = mode.record("other", OTHER)
    want = [
        {"task": TASK, "phase": "create-plan", "session_id": "works", "status": "working"},
        {"task": TASK, "phase": "create-plan", "session_id": "asks", "status": "ended"},
    ]
    assert mode.call("state")["on_credits"] == [
        *want, {"task": OTHER, "phase": "create-plan", "session_id": "other", "status": "ended"},
    ]  # fmt: skip
    record = mode.sessions.load(path)
    mode.sessions.set_aside_runs(record)
    mode.sessions.save(path, record)
    assert mode.call("state")["on_credits"] == want


# --------------------------------------------------------------------------- #
# What they cost
# --------------------------------------------------------------------------- #


def test_the_total_is_the_epics_or_the_tasks(mode: Mode) -> None:
    """An epic's holds every phase of its tasks; a task outside an epic has its own. Each step is given once, several
    crossed at once as one, and a task of an epic has none of its own."""
    mode.run("plan", epic=EPIC)
    mode.run("build", task=OTHER, epic=EPIC)
    mode.run("alone", task=9)
    mode.run("quota", account="subscription", epic=EPIC)
    for session_id, total in (("plan", 20.5), ("build", 9.25), ("alone", 31), ("quota", 100)):
        mode.module.count(mode.repo, session_id, total)
    out = mode.call("spent", "--issue", str(EPIC))
    assert (out["issue"], out["total"], out["alert"]) == (EPIC, 29.75, None)
    assert out["phases"] == [
        {"task": TASK, "phase": "create-plan", "session_id": "plan", "cost": 20.5},
        {"task": OTHER, "phase": "create-plan", "session_id": "build", "cost": 9.25},
    ]
    mode.module.count(mode.repo, "build", 80)
    task = mode.call("spent", "--issue", str(OTHER))
    assert (task["total"], task["alert"]) == (80, None)
    assert mode.call("spent", "--issue", str(EPIC))["alert"] == 90
    assert mode.call("spent", "--issue", str(EPIC))["alert"] is None
    assert mode.call("spent", "--issue", "9")["alert"] == 30


def test_only_what_a_total_adds_on_the_credits_counts(mode: Mode) -> None:
    """The total of a conversation holds its earlier turns, whatever paid for them; one read twice adds nothing."""

    def cost() -> float:
        return mode.call("spent", "--issue", str(TASK))["total"]

    mode.run("s", account="subscription")
    mode.module.count(mode.repo, "s", 4)
    assert cost() == 0
    mode.run("s")
    for total in (5, 5, 4.5):
        mode.module.count(mode.repo, "s", total)
    assert cost() == 1
    mode.run("s", account="subscription")
    mode.module.count(mode.repo, "s", 9)
    mode.run("s")
    mode.module.count(mode.repo, "s", 9.5)
    assert cost() == 1.5


def test_runs_that_cannot_be_read_are_refused(mode: Mode) -> None:
    """And nothing changes: not the mode either."""
    mode.call("set", "credits", use=WEEK)
    before = mode.repo.mode_file.read_bytes()
    mode.repo.runs_file.write_text('{"runs": {"s": {}}, "alerts": {}}', encoding="utf-8")
    for args in (["state"], ["check"], ["set", "subscription"], ["spent", "--issue", "7"]):
        out = mode.call(*args, use=FINE)
        assert mode.code == 1 and str(mode.repo.runs_file) in out["detail"], args
    assert mode.repo.mode_file.read_bytes() == before


# --------------------------------------------------------------------------- #
# What stands, for the watch
# --------------------------------------------------------------------------- #


def test_what_stands_is_read_with_no_measure(mode: Mode) -> None:
    """API mode is to be proposed as long as the last measure says so and no "no" holds; once one has expired, on a
    new measure alone: the window that ended it has started again, and the last one is of the window before."""

    def stands() -> tuple[str, bool]:
        found = mode.module.standing(mode.repo, EPIC)
        return found["mode"], found["propose"]

    assert stands() == ("subscription", False)
    mode.call("check", use=WINDOW)
    measured = len(mode.claude.runs())
    assert stands() == ("subscription", True)
    until = datetime.fromisoformat(mode.call("decline")["until"])
    assert stands() == ("subscription", False)
    mode.at(until)
    assert stands() == ("subscription", False)
    assert len(mode.claude.runs()) == measured
    assert mode.call("check", use=FINE)["propose"] is False
    assert stands() == ("subscription", False)
    assert mode.call("check", use=WEEK)["propose"] is True
    assert stands() == ("subscription", True)
    mode.call("set", "credits", use=WINDOW)
    assert stands() == ("credits", False)
    (mode.main / ".sph" / "settings.local.json").unlink()
    assert stands() == ("subscription", False)


def test_the_step_that_stands_is_no_alert(mode: Mode) -> None:
    """It is there at each look, whoever was given the alert, and gives none itself."""
    mode.run("plan", epic=EPIC)
    assert mode.module.standing(mode.repo, EPIC)["step"] == 0
    mode.module.count(mode.repo, "plan", 65)
    assert [mode.module.standing(mode.repo, EPIC)["step"] for _ in range(2)] == [60, 60]
    assert mode.module.standing(mode.repo, TASK)["step"] == 0  # its epic's
    assert mode.call("spent", "--issue", str(EPIC))["alert"] == 60
    assert mode.module.standing(mode.repo, EPIC)["step"] == 60


@pytest.mark.parametrize("name", ["mode_file", "runs_file"])
def test_what_stands_is_never_guessed(mode: Mode, name: str) -> None:
    getattr(mode.repo, name).write_text("not json", encoding="utf-8")
    with pytest.raises(mode.module.Refused):
        mode.module.standing(mode.repo, EPIC)
