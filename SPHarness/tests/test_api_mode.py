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
LIMIT = ["--limit-reached"]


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
    assert mode.call("state") == {"mode": "subscription", "key": True, "on_credits": []}
    assert mode.call("set", "credits", use=FINE) == {"mode": "credits", "key": True, "on_credits": []}
    monkeypatch.chdir(sample_worktree)
    assert mode.call("state")["mode"] == "credits"
    assert mode.call("set", "subscription")["mode"] == "subscription"
    monkeypatch.chdir(mode.main)
    assert mode.call("state")["mode"] == "subscription"
    assert KEY not in mode.repo.mode_file.read_text(encoding="utf-8")


def test_with_no_key_command_there_is_no_api_mode(mode: Mode) -> None:
    """Refused with the page to read; a mode set before the key went reads as the subscription, and nothing is
    measured; the look ends that mode, so that a key set again, for the reviewers alone, does not bring it back."""
    mode.call("set", "credits", use=FINE)
    settings = mode.main / ".sph" / "settings.local.json"
    key, runs = settings.read_text(encoding="utf-8"), len(mode.claude.runs())
    settings.unlink()
    out = mode.call("set", "credits", use=WEEK)
    assert (mode.code, out["error"]) == (1, "no key")
    assert 'SPHarness/docs/install.md, "The reviewers on API credits"' in out["detail"]
    assert mode.call("state") == {"mode": "subscription", "key": False, "on_credits": []}
    nothing = {"use": None, "sparing": None, "propose": False, "returned": False, "why": None}
    assert mode.call("check", use=WEEK) == {"mode": "subscription", "key": False, "on_credits": [], **nothing}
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
    for args in ([], ["set", "api"], ["spent"]):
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


# Each reason to propose API mode: the look that finds it, and until when it counts, ``None`` when the figures tell. A
# limit that stopped a phase may not be in them, for one model can have its own: it then counts until the next day.
REASONS = {
    "window-alone": ([], WINDOW, None),
    "window-with-no-end": ([], usage(10, 2, five=80, elapsed="x"), None),
    "week": ([], WEEK, None),
    "both": ([], BOTH, None),
    "limit-window-alone": (LIMIT, WINDOW, None),
    "limit-both": (LIMIT, BOTH, None),
    "limit-figures-fine": (LIMIT, FINE, _tomorrow(NOW)),
    "limit-not-read": (LIMIT, UNREAD, _tomorrow(NOW)),
}
# A "no" to these holds until the 5-hour window starts again; to the others, until the next day.
UNTIL_THE_WINDOW = {
    "window-alone": WINDOW_ENDS,
    "window-with-no-end": NOW + timedelta(hours=5),
    "limit-window-alone": WINDOW_ENDS,
}


@pytest.fixture(params=REASONS)
def reason(request: pytest.FixtureRequest) -> str:
    return request.param


def _propose(mode: Mode, reason: str) -> datetime | None:
    """The look that proposes API mode for ``reason``, an older proposal in the file; when the reason ends."""
    args, use, ends = REASONS[reason]
    mode.at(NOW - timedelta(days=1))
    mode.call("check", use=WINDOW)
    mode.at(NOW)
    out = mode.call("check", *args, use=use)
    assert (out["propose"], out["sparing"]) == (True, True)
    assert ("has reached its limit" in out["why"]) is bool(args)
    return ends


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
        assert mode.call("check", use=WEEK)["propose"] is False
    mode.at(max(until, said))
    assert mode.call("check", use=WEEK)["propose"] is True


def test_a_yes_looks_again(mode: Mode, reason: str) -> None:
    """The reason still there, API mode is set; gone while the card waited, the need is gone."""
    ends = _propose(mode, reason)
    use = REASONS[reason][1]
    if ends is None:
        assert mode.call("check", use=use)["sparing"] is True
    else:
        mode.at(ends - timedelta(minutes=1))
        assert mode.call("check", use=FINE)["sparing"] is True
        assert mode.call("check", use=UNREAD)["sparing"] is True
        mode.at(ends)
    assert mode.call("check", use=FINE)["sparing"] is False


def test_the_return_once_the_reason_is_gone(mode: Mode, reason: str) -> None:
    ends = _propose(mode, reason)
    mode.call("set", "credits", use=REASONS[reason][1])
    if ends is not None:
        mode.at(ends - timedelta(minutes=1))
        for use in (FINE, UNREAD):
            assert mode.call("check", use=use)["mode"] == "credits"
        mode.at(ends)
        assert mode.call("check", use=WEEK)["mode"] == "credits"  # another reason came
    out = mode.call("check", use=FINE)
    assert (out["mode"], out["returned"]) == ("subscription", True) and "has reached its limit" not in out["why"]


@pytest.mark.parametrize("args", [[], LIMIT], ids=["window-fills", "limit-of-the-window"])
def test_a_window_that_fills_later_does_not_shorten_a_limit(mode: Mode, args: list[str]) -> None:
    """The limit that the figures did not show still counts, for the return as for the "no"."""
    mode.call("check", *LIMIT, use=FINE)
    mode.call("check", *args, use=WINDOW)
    assert mode.call("check", use=FINE)["sparing"] is True
    assert datetime.fromisoformat(mode.call("decline")["until"]) == _tomorrow(NOW)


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
