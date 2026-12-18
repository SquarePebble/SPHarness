"""Tests for ``SPHarness/scripts/run_reviewers.py``: the reviewers as processes, the account they run on.

``claude`` is the fake of ``conftest.py``, which plays the events a test
scripts and records each run. The clock and the delays are injected.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample
from SPHarness.tests.conftest import FakeClaude, write_settings

A, B = "sph-review-edge-case-hunter", "sph-review-fit-auditor"
LIGHT, FAST = "sph-plan-delta-auditor", "sph-finish-task"
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SETTINGS = Path(".claude") / "settings.local.json"


# The events, as Claude Code prints them.
def init(source: str) -> dict:
    return {"type": "system", "subtype": "init", "apiKeySource": source}


def retry(status: int) -> dict:
    return {"type": "system", "subtype": "api_retry", "attempt": 1, "error_status": status}


def limits(week: float = 0.1, five: float = 0.1, status: str = "allowed", **changes: Any) -> dict:
    """A ``rate_limit_event``; by default the week resets in 5.5 days (day 2), the 5-hour window in an hour."""
    windows = {
        "five_hour": {"utilization": five, "resetsAt": (NOW + timedelta(hours=1)).timestamp(), "status": "allowed"},
        "seven_day": {"utilization": week, "resetsAt": (NOW + timedelta(days=5.5)).timestamp(), "status": "allowed"},
    }
    info = {"status": status, "isUsingOverage": False, "unifiedWindows": windows, **changes}
    return {"type": "rate_limit_event", "rate_limit_info": info}


def done(text: str = "a report") -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "api_error_status": None, "result": text}


def failed(status: int | None, text: str = "API Error") -> dict:
    return {"type": "result", "subtype": "success", "is_error": True, "api_error_status": status, "result": text}


ANSWER = {"type": "stream_event", "event": {}}
OTHER = {"type": "system", "subtype": "status"}
KEYED = [init("apiKeyHelper"), ANSWER, done("from the credits")]
SUBSCRIPTION = [init("none"), ANSWER, limits(), done("from the subscription")]


def usage(week: float, day: int, five: float = 10) -> list[dict]:
    return [
        {"text": "You are using your subscription.\n"},
        {"text": f"Current session: {five:g}% used · 1h of 5h · resets at 10pm (Europe/Paris)"},
        {"text": f"Current week (all models): {week:g}% used · day {day} of 7 · resets Dec 24 (Europe/Paris)"},
    ]


NO_LINES = [{"text": "You are using your subscription."}]
SPARE = usage(99, 1)  # the subscription needs sparing: the batch starts on the credits


class Reviews:
    """A worktree of the sample with two rendered reviewers, and the calls of the script there."""

    def __init__(self, sample: Sample, work: Path, claude: FakeClaude, capsys: pytest.CaptureFixture[str]) -> None:
        self.main, self.work, self.claude, self._capsys = sample.main, work, claude, capsys
        self.folder = work / ".sph" / "review" / "SMP-7"
        self.ran = sample.root / "the-command-ran"
        # What it prints is in no text of the command: "SECRETKEY".
        self.command = f"touch {self.ran}; printf %s%s SECRET KEY"
        self.marker = sample.main / ".git" / "sph-reviewer-credits.json"
        self.reading = sample.main / ".git" / "sph-reviewer-quota.json"
        (work / ".claude" / "agents").mkdir(parents=True, exist_ok=True)
        for agent in (A, B, LIGHT, FAST):
            (work / ".claude" / "agents" / f"{agent}.md").write_text("# an agent\n", encoding="utf-8")
        (self.folder / "prompts").mkdir(parents=True)
        claude.script(keyed=KEYED, subscription=SUBSCRIPTION, usage=SPARE)

    def set_key(self) -> None:
        write_settings(self.main, {"reviewer_api_key_helper": self.command}, "settings.local.json")

    def prompt(self, agent: str, text: str = "Review it.") -> str:
        path = self.folder / "prompts" / f"{agent}.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def call(self, *agents: str) -> dict:
        """The script's answer for ``agents``, each with its prompt."""
        import run_reviewers  # type: ignore[import-not-found]

        runs = [part for agent in agents for part in ("--run", agent, self.prompt(agent))]
        assert run_reviewers.main(["--issue", "7", *runs]) == 0
        self.out, self.err = self._capsys.readouterr()
        return json.loads(self.out)

    def names(self) -> list[str]:
        return [run["name"] for run in self.claude.runs()]

    def report(self, run: dict) -> str:
        return (self.work / run["report_file"]).read_text(encoding="utf-8")


@pytest.fixture
def reviews(
    sample: Sample,
    sample_worktree: Path,
    fake_claude: FakeClaude,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Reviews:
    import run_reviewers  # type: ignore[import-not-found]

    monkeypatch.chdir(sample_worktree)
    monkeypatch.setattr(run_reviewers, "_now", lambda: NOW)
    return Reviews(sample, sample_worktree, fake_claude, capsys)


@pytest.fixture
def delays(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Set the script's delays, in seconds."""
    import run_reviewers  # type: ignore[import-not-found]

    def put(**values: float) -> None:
        for name, value in values.items():
            monkeypatch.setattr(run_reviewers, name, value)

    return put


def _marker(reason: str, at: datetime = NOW) -> dict:
    return {"refused_at": at.isoformat(), "retry_after": (at + timedelta(hours=1)).isoformat(), "reason": reason}


def _stored(week: float = 10, five: float = 10, observed: datetime = NOW, week_resets: timedelta | None = None) -> dict:
    return {
        "observed_at": observed.isoformat(),
        "five_hour": {"utilization": five, "resets_at": (NOW + timedelta(hours=1)).isoformat()},
        "seven_day": {
            "utilization": week,
            "resets_at": (NOW + (week_resets if week_resets is not None else timedelta(days=5.5))).isoformat(),
        },
    }


def test_no_setting_runs_on_the_subscription(reviews: Reviews, tmp_path: Path) -> None:
    """No ``--settings``, no measure, no file of the script's own: a marker that is there is neither read nor
    written."""
    reviews.marker.write_text(json.dumps(_marker("401")), encoding="utf-8")
    before = reviews.marker.read_bytes()
    answer = reviews.call(A, B)
    assert sorted(reviews.names()) == [f"subscription:{A}", f"subscription:{B}"]
    assert not any("--settings" in run["args"] for run in reviews.claude.runs())
    assert [(run["ok"], run["auth"], run["fell_back"], run["error"]) for run in answer["runs"]] == [
        (True, "subscription", False, None)
    ] * 2
    assert answer["message"] == "Reviewers on the subscription."
    assert reviews.marker.read_bytes() == before
    assert not reviews.reading.exists()
    assert list(tmp_path.glob("sph-reviewer-*")) == []


def test_keyed_run_passes_the_command_and_never_runs_it(reviews: Reviews) -> None:
    """One settings file for the keyed runs, the user's only, outside the worktree, gone at the end; the command
    never runs, and what it would print is nowhere."""
    reviews.set_key()
    answer = reviews.call(A, B)
    assert [run["auth"] for run in answer["runs"]] == ["credits", "credits"]
    keyed = [run["settings"] for run in reviews.claude.runs() if run["name"].startswith("keyed:")]
    assert len(keyed) == 2
    assert keyed[0] == keyed[1]
    assert keyed[0]["mode"] == 0o600
    assert keyed[0]["data"] == {
        "apiKeyHelper": reviews.command,
        "permissions": {"deny": [f"Bash({reviews.command})", f"Bash({reviews.command}:*)"]},
    }
    path = Path(keyed[0]["path"])
    assert not path.is_relative_to(reviews.work)
    assert not path.exists()
    assert not reviews.ran.exists()
    written = [reviews.out, reviews.err, *(reviews.report(run) for run in answer["runs"])]
    assert not any("SECRETKEY" in text or reviews.command in text for text in written)


@pytest.mark.parametrize(
    ("steps", "reason"),
    [
        pytest.param([init("apiKeyHelper"), failed(401)], "401", id="api-error"),
        pytest.param([init("apiKeyHelper"), ANSWER, failed(529)], "529", id="late-api-error"),
        *(
            pytest.param([init("apiKeyHelper"), retry(status), {"sleep": 60}], str(status), id=f"retry-{status}")
            for status in (401, 402, 403)
        ),
        pytest.param([{"sleep": 60}], "stalled", id="silent"),
        pytest.param([init("apiKeyHelper"), {"sleep": 60}], "stalled", id="silent-after-init"),
        pytest.param([OTHER, init("apiKeyHelper"), OTHER, retry(500), {"sleep": 60}], "stalled", id="system-events"),
    ],
)
def test_refused_key_falls_back(reviews: Reviews, delays: Callable[..., None], steps: list[dict], reason: str) -> None:
    """Stopped at the refusal, not at the run's end, and run again on the subscription; the marker rests the key."""
    reviews.set_key()
    delays(FIRST_ANSWER_S=1.5 if reason == "stalled" else 30)
    reviews.claude.script(**{"usage": SPARE, "keyed": KEYED, f"keyed:{A}": steps, "subscription": SUBSCRIPTION})
    start = time.monotonic()
    answer = reviews.call(A, B)
    assert time.monotonic() - start < 25
    first, second = answer["runs"]
    assert (first["ok"], first["auth"], first["fell_back"]) == (True, "subscription", True)
    assert reviews.report(first) == "from the subscription"
    assert (second["ok"], second["auth"], second["fell_back"]) == (True, "credits", False)
    again = [run for run in reviews.claude.runs() if run["name"] == f"subscription:{A}"]
    assert len(again) == 1
    assert "--settings" not in again[0]["args"]
    assert json.loads(reviews.marker.read_text(encoding="utf-8")) == _marker(reason)
    assert "API credits were refused" in answer["message"]
    assert A in answer["message"]
    assert B not in answer["message"]


def test_a_keyed_run_that_answered_may_think(reviews: Reviews, delays: Callable[..., None]) -> None:
    """The net is for the first answer: a long silence after it stops nothing."""
    reviews.set_key()
    delays(FIRST_ANSWER_S=2.5)
    reviews.claude.script(usage=SPARE, keyed=[init("apiKeyHelper"), ANSWER, {"sleep": 3}, done("thought")])
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["auth"], run["fell_back"]) == (True, "credits", False)
    assert not reviews.marker.exists()


def test_marker_holds_the_key_back(reviews: Reviews) -> None:
    """Before its time: the subscription, with no measure, and the message says until when. Past it, or unreadable:
    the measure decides."""
    reviews.set_key()
    marker = _marker("401", NOW - timedelta(minutes=59))
    reviews.marker.write_text(json.dumps(marker), encoding="utf-8")
    answer = reviews.call(A)
    assert reviews.names() == [f"subscription:{A}"]
    until = datetime.fromisoformat(marker["retry_after"]).astimezone().strftime("%H:%M")
    assert f"rest until {until}" in answer["message"]
    for content in (json.dumps(_marker("401", NOW - timedelta(hours=1))), "not json", "[]", '{"retry_after": 3}'):
        reviews.marker.write_text(content, encoding="utf-8")
        assert reviews.call(A)["runs"][0]["auth"] == "credits", content


@pytest.mark.parametrize(
    ("steps", "error"),
    [
        pytest.param([init("apiKeyHelper"), ANSWER, {"exit": 1}], "exit 1", id="crash"),
        pytest.param([init("apiKeyHelper"), ANSWER, failed(None, "max turns")], "max turns", id="no-api-error"),
        pytest.param([init("apiKeyHelper"), ANSWER, done("")], "empty report", id="empty"),
    ],
)
def test_other_failures_are_not_refusals(reviews: Reviews, steps: list[dict], error: str) -> None:
    """A keyed run that fails without the API refusing it: no second run, no marker."""
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=steps, subscription=SUBSCRIPTION)
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["report_file"], run["fell_back"]) == (False, None, False)
    assert error in run["error"]
    assert reviews.names() == ["usage", f"keyed:{A}"]
    assert not reviews.marker.exists()


@pytest.mark.parametrize("answered", [True, False])
def test_the_deadline_counts_from_the_start_of_the_call(
    reviews: Reviews, delays: Callable[..., None], answered: bool
) -> None:
    """The measure alone takes more than the call may: the run is stopped, and a run with no answer by then is not
    moved."""
    reviews.set_key()
    delays(DEADLINE_S=0.5, FIRST_ANSWER_S=0.5)
    steps = [init("apiKeyHelper"), *([ANSWER] if answered else []), {"sleep": 60}]
    reviews.claude.script(usage=[{"sleep": 1}, *SPARE], keyed=steps, subscription=SUBSCRIPTION)
    start = time.monotonic()
    [run] = reviews.call(A)["runs"]
    assert time.monotonic() - start < 20
    assert (run["ok"], run["fell_back"]) == (False, False)
    assert "stopped" in run["error"]
    assert f"subscription:{A}" not in reviews.names()


def test_batch_runs_in_parallel_and_reports(reviews: Reviews) -> None:
    """Each run waits for the others to be there; the prompt is the standard input; a failed run leaves no report."""
    prompts = {A: "--- a/file\n+++ b/file\nAn é.", B: "Another prompt."}
    reports = reviews.folder / "reports"
    reports.mkdir()
    for agent in (A, B, LIGHT):
        (reports / f"{agent}.md").write_text("an earlier round", encoding="utf-8")
    together = {"together": 3}
    reviews.claude.script(
        **{
            f"subscription:{A}": [together, init("none"), {"sleep": 0.3}, done("report of A")],
            f"subscription:{B}": [together, {"exit": 4}],
            f"subscription:{FAST}": [together, init("elsewhere"), done("report of F")],
        }
    )
    import run_reviewers  # type: ignore[import-not-found]

    runs = [part for agent in (A, B) for part in ("--run", agent, reviews.prompt(agent, prompts[agent]))]
    assert run_reviewers.main(["--issue", "7", *runs, "--run", FAST, reviews.prompt(FAST)]) == 0
    answer = json.loads(reviews._capsys.readouterr().out)
    where = ".sph/review/SMP-7/reports"
    assert answer["runs"] == [
        {
            "agent": A,
            "ok": True,
            "report_file": f"{where}/{A}.md",
            "auth": "subscription",
            "fell_back": False,
            "error": None,
        },
        {
            "agent": B,
            "ok": False,
            "report_file": None,
            "auth": None,
            "fell_back": False,
            "error": "the run ended without a report (exit 4)",
        },
        {
            "agent": FAST,
            "ok": True,
            "report_file": f"{where}/{FAST}.md",
            "auth": "elsewhere",
            "fell_back": False,
            "error": None,
        },
    ]
    assert {path.name: path.read_text(encoding="utf-8") for path in reports.iterdir()} == {
        f"{A}.md": "report of A",
        f"{FAST}.md": "report of F",
        f"{LIGHT}.md": "an earlier round",
    }
    started = {run["name"].partition(":")[2]: run for run in reviews.claude.runs()}
    for agent, prompt in prompts.items():
        assert started[agent]["stdin"] == prompt
        assert Path(started[agent]["cwd"]) == reviews.work.resolve()
        assert started[agent]["args"][-3:] == ["stream-json", "--verbose", "--include-partial-messages"]


def test_effort_from_the_model_policy(reviews: Reviews) -> None:
    """``--effort`` of the agent's class; none for a class without one."""
    reviews.call(A, LIGHT, FAST)
    runs = {run["args"][run["args"].index("--agent") + 1]: run["args"] for run in reviews.claude.runs()}
    assert runs[A][runs[A].index("--effort") + 1] == "high"
    assert runs[LIGHT][runs[LIGHT].index("--effort") + 1] == "medium"
    assert "--effort" not in runs[FAST]


def _refusal(reviews: Reviews, *args: str) -> dict:
    import run_reviewers  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as exc:
        run_reviewers.main(list(args))
    assert exc.value.code == 2
    assert reviews.claude.runs() == []
    return json.loads(reviews._capsys.readouterr().out)


def test_refusals(reviews: Reviews) -> None:
    """Exit 2 with ``error`` and ``detail``, nothing started, no report removed."""
    prompt = reviews.prompt(A)
    report = reviews.folder / "reports" / f"{A}.md"
    report.parent.mkdir()
    report.write_text("an earlier round", encoding="utf-8")
    (reviews.folder / "latin").write_bytes(b"\xe9")
    unrendered = "sph-review-correctness-hunter"
    for runs, named in (
        ([], "--run"),
        (["--run", A], "--run"),
        (["--run", "../agent", prompt], "../agent"),
        (["--run", "sph-no-such-agent", prompt], "sph-no-such-agent"),
        (["--run", unrendered, prompt], f"{unrendered}.md"),
        (["--run", A, prompt, "--run", A, prompt], "twice"),
        (["--run", A, prompt, "--run", B, str(reviews.folder / "missing")], "missing"),
        (["--run", A, str(reviews.folder / "latin")], "latin"),
    ):
        answer = _refusal(reviews, "--issue", "7", *runs)
        assert answer["error"] == "bad arguments", runs
        assert named in answer["detail"], runs
    assert report.read_text(encoding="utf-8") == "an earlier round"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("settings.local.json", {"reviewer_api_key_helper": 3}),
        ("settings.local.json", '{"trial_projects": [],}'),
        ("settings.json", {"project_prefix": "SMP", "reviewer_api_key_helper": "print-a-key"}),
    ],
)
def test_a_refused_setting_starts_nothing(reviews: Reviews, name: str, content: object) -> None:
    path = write_settings(reviews.main, content, name)  # type: ignore[arg-type]
    answer = _refusal(reviews, "--issue", "7", "--run", A, reviews.prompt(A))
    assert answer["error"] == "bad project settings"
    assert str(path) in answer["detail"]


def test_call_denies_the_key_command(reviews: Reviews) -> None:
    """In the worktree and in the main checkout, once, the rest kept; nothing without the setting."""
    mine = {"agent": "sph-implement-task", "permissions": {"allow": ["Bash(git status)"]}}
    (reviews.work / SETTINGS).write_text(json.dumps(mine), encoding="utf-8")
    reviews.call(A)
    assert json.loads((reviews.work / SETTINGS).read_text(encoding="utf-8")) == mine
    assert not (reviews.main / SETTINGS).exists()
    reviews.set_key()
    rules = [f"Bash({reviews.command})", f"Bash({reviews.command}:*)"]
    for _ in range(2):
        reviews.call(A)
        assert json.loads((reviews.work / SETTINGS).read_text(encoding="utf-8")) == {
            "agent": "sph-implement-task",
            "permissions": {"allow": ["Bash(git status)"], "deny": rules},
        }
        assert json.loads((reviews.main / SETTINGS).read_text(encoding="utf-8")) == {"permissions": {"deny": rules}}


PROBED = ["usage", "probe"]


@pytest.mark.parametrize(
    ("script", "stored", "measured", "keyed"),
    [
        # /usage, at the boundaries of the two limits
        pytest.param({"usage": usage(15, 1)}, None, ["usage"], False, id="day-1-on-its-line"),
        pytest.param({"usage": usage(16, 1)}, None, ["usage"], True, id="day-1-above"),
        pytest.param({"usage": usage(30, 2)}, None, ["usage"], False, id="day-2-on-its-line"),
        pytest.param({"usage": usage(30.5, 2)}, None, ["usage"], True, id="day-2-above"),
        pytest.param({"usage": usage(100, 7)}, None, ["usage"], False, id="day-7-capped-at-100"),
        pytest.param({"usage": usage(0, 1, five=79)}, None, ["usage"], False, id="five-hour-under"),
        pytest.param({"usage": usage(0, 1, five=80)}, None, ["usage"], True, id="five-hour-at-the-limit"),
        pytest.param({"usage": usage(0, 1)}, _stored(week=99), ["usage"], False, id="usage-before-the-reading"),
        # the last reading: day 2 of its week, so a line at 30
        pytest.param({"usage": NO_LINES}, _stored(week=30), ["usage"], False, id="reading-on-its-line"),
        pytest.param({"usage": NO_LINES}, _stored(week=31), ["usage"], True, id="reading-above"),
        pytest.param({"usage": [{"exit": 1}]}, _stored(week=31), ["usage"], True, id="usage-failed"),
        pytest.param({"usage": [{"sleep": 60}]}, _stored(week=31), ["usage"], True, id="usage-too-long"),
        pytest.param({"usage": NO_LINES}, _stored(five=80), ["usage"], True, id="reading-five-hour"),
        pytest.param(
            {"usage": NO_LINES},
            {**_stored(), "five_hour": {"utilization": 95, "resets_at": NOW.isoformat()}},
            ["usage"],
            False,
            id="five-hour-window-reset",
        ),
        pytest.param(
            {"usage": NO_LINES}, _stored(observed=NOW - timedelta(hours=1)), ["usage"], False, id="reading-of-an-hour"
        ),
        # the probe
        pytest.param({"usage": NO_LINES, "probe": [limits(0.31), done()]}, None, PROBED, True, id="probe-above"),
        pytest.param({"usage": NO_LINES, "probe": [limits(0.30), done()]}, None, PROBED, False, id="probe-within"),
        pytest.param(
            {"usage": NO_LINES, "probe": [limits(0.30), done()]},
            _stored(week=99, observed=NOW - timedelta(minutes=61)),
            PROBED,
            False,
            id="reading-too-old",
        ),
        pytest.param(
            {"usage": NO_LINES, "probe": [limits(0.30), done()]},
            _stored(week=99, week_resets=timedelta(0)),
            PROBED,
            False,
            id="reading-of-last-week",
        ),
        pytest.param(
            {"usage": NO_LINES, "probe": [limits(status="rejected")]}, None, PROBED, True, id="probe-rejected"
        ),
        pytest.param({"usage": NO_LINES, "probe": [failed(429)]}, None, PROBED, True, id="probe-429"),
        # no measure
        pytest.param({"usage": NO_LINES, "probe": [failed(500)]}, None, PROBED, True, id="probe-failed"),
        pytest.param(
            {"usage": NO_LINES, "probe": [limits(unifiedWindows=None), done()]}, None, PROBED, True, id="no-event"
        ),
    ],
)
def test_pace_rule_picks_the_account(
    reviews: Reviews,
    delays: Callable[..., None],
    script: dict,
    stored: dict | None,
    measured: list[str],
    keyed: bool,
) -> None:
    """Each source is asked only when the one before gave nothing; the batch starts on the account the rule says."""
    reviews.set_key()
    delays(USAGE_TIMEOUT_S=1.5 if script["usage"] == [{"sleep": 60}] else 30)
    if stored is not None:
        reviews.reading.write_text(json.dumps(stored), encoding="utf-8")
    reviews.claude.script(keyed=KEYED, subscription=SUBSCRIPTION, **script)
    answer = reviews.call(A)
    assert reviews.names() == [*measured, f"{'keyed' if keyed else 'subscription'}:{A}"]
    assert answer["runs"][0]["auth"] == ("credits" if keyed else "subscription")
    assert answer["message"].startswith(f"Reviewers on the {'API credits' if keyed else 'subscription'}: ")
    for run in reviews.claude.runs()[: len(measured)]:
        assert not Path(run["cwd"]).is_relative_to(reviews.work.resolve())


def test_the_message_gives_the_measure_or_says_there_is_none(reviews: Reviews) -> None:
    reviews.set_key()
    reviews.claude.script(keyed=KEYED, usage=usage(31, 2, five=42))
    message = reviews.call(A)["message"]
    for part in ("31 %", "day 2 of 7", "above the pace line of 30 %", "42 %"):
        assert part in message, part
    reviews.claude.script(keyed=KEYED, usage=NO_LINES, probe=[])
    assert "could not be read, so the credits come first" in reviews.call(A)["message"]


def test_the_probe_is_recorded(reviews: Reviews) -> None:
    """A probe takes the reading, so the next batch within the hour takes none."""
    reviews.set_key()
    reviews.claude.script(keyed=KEYED, usage=NO_LINES, probe=[limits(0.31), done()])
    reviews.call(A)
    assert json.loads(reviews.reading.read_text(encoding="utf-8")) == _stored(week=31)
    reviews.call(A)
    assert reviews.names() == ["usage", "probe", f"keyed:{A}", "usage", f"keyed:{A}"]


def test_subscription_run_records_the_reading(reviews: Reviews) -> None:
    """With the setting only; its fields only; an event that cannot be read replaces nothing."""
    event = limits(0.2, 0.3)
    reviews.claude.script(usage=usage(0, 1), subscription=[init("none"), event, done()])
    reviews.call(A)
    assert not reviews.reading.exists()
    reviews.set_key()
    reviews.call(A)
    stored = _stored(week=20, five=30)
    assert json.loads(reviews.reading.read_text(encoding="utf-8")) == stored
    unreadable = limits(0.9, unifiedWindows={"seven_day": {"utilization": 0.9}})
    reviews.claude.script(usage=usage(0, 1), subscription=[init("none"), unreadable, done()])
    reviews.call(A)
    assert json.loads(reviews.reading.read_text(encoding="utf-8")) == stored


LIMITED = [
    pytest.param([init("none"), limits(status="rejected"), {"sleep": 60}], id="rejected"),
    pytest.param([init("none"), failed(429, "limit reached")], id="429"),
]


@pytest.mark.parametrize("steps", LIMITED)
def test_refused_subscription_moves_to_the_credits(reviews: Reviews, steps: list[dict]) -> None:
    """At the signal, on one settings file for the two runs moved, gone at the end."""
    reviews.set_key()
    reviews.claude.script(usage=usage(0, 1), subscription=steps, keyed=KEYED)
    answer = reviews.call(A, B)
    assert [(run["ok"], run["auth"], run["fell_back"]) for run in answer["runs"]] == [(True, "credits", True)] * 2
    paths = {run["settings"]["path"] for run in reviews.claude.runs() if "settings" in run}
    assert len(paths) == 1
    assert not Path(paths.pop()).exists()
    assert "The subscription reached its limit: run again on the API credits: " in answer["message"]
    assert not reviews.marker.exists()


@pytest.mark.parametrize("key", ["none", "resting", "moved"])
def test_a_limit_with_nowhere_to_go_leaves_the_run_to_finish(reviews: Reviews, key: str) -> None:
    """No setting, credits at rest, a run already moved: the signal stops nothing, and the run may end on the
    account's extra usage; a run that fails on the limit is a failure."""
    if key != "none":
        reviews.set_key()
    if key == "resting":
        reviews.marker.write_text(json.dumps(_marker("402")), encoding="utf-8")
    credits = [init("apiKeyHelper"), retry(402), {"sleep": 60}]
    ended = [init("none"), limits(status="rejected"), ANSWER, done("on the extra usage")]
    reviews.claude.script(usage=SPARE, keyed=credits, subscription=ended)
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["auth"], run["fell_back"]) == (True, "subscription", key == "moved")
    assert reviews.report(run) == "on the extra usage"
    reviews.claude.script(usage=SPARE, keyed=credits, subscription=[init("none"), failed(429, "limit reached")])
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["error"]) == (False, "limit reached")


def test_a_run_moved_to_the_credits_is_not_moved_back(reviews: Reviews) -> None:
    """The credits refused after the subscription: the run failed, and the marker rests the key."""
    reviews.set_key()
    rejected = [init("none"), limits(status="rejected"), {"sleep": 60}]
    reviews.claude.script(usage=usage(0, 1), subscription=rejected, keyed=[init("apiKeyHelper"), failed(402)])
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["fell_back"], run["error"]) == (False, True, "the API credits were refused (402)")
    assert reviews.names() == ["usage", f"subscription:{A}", f"keyed:{A}"]
    assert json.loads(reviews.marker.read_text(encoding="utf-8")) == _marker("402")


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_stopped_call_leaves_nothing_behind(reviews: Reviews, number: signal.Signals) -> None:
    """Its runs are stopped and the keyed runs' settings file is gone."""
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=[init("apiKeyHelper"), ANSWER, {"sleep": 120}])
    call = subprocess.Popen(
        [sys.executable, str(HARNESS_SCRIPTS / "run_reviewers.py"), "--issue", "7", "--run", A, reviews.prompt(A)],
        cwd=reviews.work,
        stdout=subprocess.PIPE,
        text=True,
    )
    end = time.monotonic() + 30
    while f"keyed:{A}" not in reviews.names() and time.monotonic() < end:
        time.sleep(0.05)
    run = reviews.claude.runs()[-1]
    assert run["name"] == f"keyed:{A}"
    assert Path(run["settings"]["path"]).exists()
    call.send_signal(number)
    out, _ = call.communicate(timeout=30)
    assert (call.returncode, out) == (128 + number, "")
    assert not _alive(run["pid"])
    assert not Path(run["settings"]["path"]).exists()
