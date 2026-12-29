"""Tests for ``SPHarness/scripts/run_reviewers.py``: the account of the reviewers, their runs, and a whole round.

``claude`` is the fake of ``conftest.py``, which plays the events a test
scripts and records each run, in the process of the tests and on their clock
(``SPHarness/tests/_in_process.py``): nobody waits. Two tests are on real
processes: how one is read and stopped, and what a stopped call leaves. A round
goes through the real ledger, in a repository with no origin.
"""

from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._in_process import Clock, Machine, Played
from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample, write_files
from SPHarness.tests.conftest import FakeClaude, shared_sample, write_settings
from SPHarness.tests.review_loop._ledger import _finding

A, B = "sph-review-edge-case-hunter", "sph-review-fit-auditor"
LIGHT, FAST = "sph-plan-delta-auditor", "sph-finish-task"
HELPER, VERIFIER = "sph-review-runner", "sph-review-finding-verifier"
ACCOUNTS = {"credits": "the API credits", "subscription": "the subscription"}
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SETTINGS = Path(".claude") / "settings.local.json"
# What every process of a reviewer is given, on either account.
EXCLUSION = {"claudeMdExcludes": ["**/SPHarness/docs/method.md"]}


# The events, as Claude Code prints them.
def init(source: str) -> dict:
    return {"type": "system", "subtype": "init", "apiKeySource": source}


def retry(status: int | None) -> dict:
    return {"type": "system", "subtype": "api_retry", "attempt": 1, "error_status": status}


def limits(
    week: float = 0.1, five: float = 0.1, status: str = "allowed", ends: datetime = NOW + timedelta(hours=1),
    **changes: Any,
) -> dict:  # fmt: skip
    """A ``rate_limit_event``; the week resets in 5.5 days (day 2), the 5-hour window at ``ends``."""
    windows = {
        "five_hour": {"utilization": five, "resetsAt": ends.timestamp(), "status": "allowed"},
        "seven_day": {"utilization": week, "resetsAt": (NOW + timedelta(days=5.5)).timestamp(), "status": "allowed"},
    }
    info = {"status": status, "isUsingOverage": False, "unifiedWindows": windows, **changes}
    return {"type": "rate_limit_event", "rate_limit_info": info}


def done(text: str = "a report") -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "api_error_status": None, "result": text}


def failed(status: int | None, text: str = "API Error") -> dict:
    return {"type": "result", "subtype": "success", "is_error": True, "api_error_status": status, "result": text}


# What the events say of a sub-agent, known by the call that starts it.
def starts(agent: str) -> dict:
    call = {"type": "tool_use", "id": f"call-{agent}", "name": "Agent", "input": {"subagent_type": agent}}
    return {"type": "assistant", "parent_tool_use_id": None, "message": {"content": [call]}}


def hands_back(agent: str, report: str) -> dict:
    call = {"type": "tool_use", "id": "a-call", "name": "SubagentHandback", "input": {"message": report}}
    return {"type": "assistant", "parent_tool_use_id": f"call-{agent}", "message": {"content": [call]}}


def ends(agent: str, text: str = "This agent's report was delivered to you as a message.") -> dict:
    """Its last words: the framed text of the tool, and its own, alone, beside."""
    part = {"type": "tool_result", "tool_use_id": f"call-{agent}", "content": [{"type": "text", "text": "[framed]"}]}
    said = {"status": "completed", "content": [{"type": "text", "text": text}]}
    return {"type": "user", "parent_tool_use_id": None, "message": {"content": [part]}, "tool_use_result": said}


def dies(agent: str, status: int | None = None, said: str = "refused") -> dict:
    """Stopped by an API error, as Claude Code words it, or by something else."""
    error = "it broke" if status is None else f"API Error: {said} (error type rate_limit, HTTP {status}, model m)"
    part = {"type": "tool_result", "tool_use_id": f"call-{agent}", "is_error": True, "content": error}
    said = f"Error: {error}"
    return {"type": "user", "parent_tool_use_id": None, "message": {"content": [part]}, "tool_use_result": said}


def retries(agent: str, status: int) -> dict:
    retry = {"attempt": 1, "error_status": status}
    return {"type": "tool_progress", "parent_tool_use_id": f"call-{agent}", "subagent_retry": retry}


def reports(*agents: str) -> list[dict]:
    """Each of ``agents`` started, then its report handed back."""
    given = [event for agent in agents for event in (hands_back(agent, f"report of {agent}"), ends(agent))]
    return [*map(starts, agents), *given]


# The words of the API once the limit that the user set on their account is reached, and once the credits are used up.
SPEND_LIMIT = "You have reached your specified API usage limits. You will regain access on 2027-01-01 at 00:00 UTC."
BALANCE = "Credit balance is too low"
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
        (work / ".claude" / "agents").mkdir(parents=True, exist_ok=True)
        for agent in (A, B, LIGHT, FAST, HELPER, VERIFIER):
            (work / ".claude" / "agents" / f"{agent}.md").write_text("# an agent\n", encoding="utf-8")
        (self.folder / "prompts").mkdir(parents=True)
        claude.script(keyed=KEYED, subscription=SUBSCRIPTION, usage=SPARE)

    def set_key(self) -> None:
        write_settings(self.main, {"reviewer_api_key_helper": self.command}, "settings.local.json")

    def prompt(self, agent: str, text: str = "Review it.") -> str:
        path = self.folder / "prompts" / f"{agent}.md"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def call(self, *agents: str, options: tuple[str, ...] = ()) -> dict:
        """The script's answer for ``agents``, each with its prompt, and ``options``."""
        import run_reviewers  # type: ignore[import-not-found]

        runs = [part for agent in agents for part in ("--run", agent, self.prompt(agent))]
        assert run_reviewers.main(["--issue", "7", *options, *runs]) == 0
        self.out, self.err = self._capsys.readouterr()
        return json.loads(self.out)

    def names(self) -> list[str]:
        return [run["name"] for run in self.claude.runs()]

    def report(self, run: dict) -> str:
        return (self.work / run["report_file"]).read_text(encoding="utf-8")


@pytest.fixture
def clock(machine: Machine, monkeypatch: pytest.MonkeyPatch) -> Clock:
    """The script is on the clock of the test: it reads a process that is played line by line, with no thread."""
    import quota  # type: ignore[import-not-found]
    import run_reviewers  # type: ignore[import-not-found]

    real = run_reviewers._Process.line

    def line(process: Any, timeout: float) -> str | None:
        if not isinstance(process._popen, Played):
            return real(process, timeout)
        said = process._popen.line(max(timeout, 0))
        if said == "":
            raise queue.Empty
        return said

    monkeypatch.setattr(run_reviewers._Process, "line", line)
    monkeypatch.setattr(run_reviewers, "time", machine.clock)
    monkeypatch.setattr(quota, "now", lambda: NOW)
    return machine.clock


@pytest.fixture
def reviews(
    sample: Sample,
    sample_worktree: Path,
    fake_claude: FakeClaude,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    clock: Clock,
) -> Reviews:
    monkeypatch.chdir(sample_worktree)
    return Reviews(sample, sample_worktree, fake_claude, capsys)


@pytest.fixture
def delays(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Set the script's delays, in seconds."""
    import quota  # type: ignore[import-not-found]
    import run_reviewers  # type: ignore[import-not-found]

    def put(**values: float) -> None:
        for name, value in values.items():
            monkeypatch.setattr(run_reviewers if hasattr(run_reviewers, name) else quota, name, value)

    return put


def _marker(reason: str, at: datetime = NOW) -> dict:
    return {"refused_at": at.isoformat(), "retry_after": (at + timedelta(hours=1)).isoformat(), "reason": reason}


def test_one_reviewer_is_a_process_of_its_own(reviews: Reviews, tmp_path: Path) -> None:
    """With no key: on the subscription, with no measure. A marker that is there is neither read nor written, and an
    earlier round's report is replaced."""
    reviews.marker.write_text(json.dumps(_marker("401")), encoding="utf-8")
    before = reviews.marker.read_bytes()
    report = reviews.folder / "reports" / f"{A}.md"
    report.parent.mkdir()
    report.write_text("an earlier round", encoding="utf-8")
    answer = reviews.call(A)
    assert (answer["spawn"], answer["message"], answer["denied"]) == ([], "Reviewers on the subscription.", [])
    assert answer["runs"] == [
        {
            "agent": A,
            "ok": True,
            "report_file": f".sph/review/SMP-7/reports/{A}.md",
            "auth": "subscription",
            "fell_back": False,
            "error": None,
        }
    ]
    assert reviews.report(answer["runs"][0]) == "from the subscription"
    [run] = reviews.claude.runs()
    assert (run["name"], run["stdin"]) == (f"subscription:{A}", "Review it.")
    assert reviews.marker.read_bytes() == before
    assert list(tmp_path.glob("sph-reviewer-*")) == []


def test_several_reviewers_go_under_one_helper(reviews: Reviews) -> None:
    """One process, told whom to start and not to merge. A report is the reviewer's own text: what it handed back,
    else its last words when they are a report. Another file of the folder stays."""
    other = reviews.folder / "reports" / f"{LIGHT}.md"
    other.parent.mkdir()
    other.write_text("an earlier round", encoding="utf-8")
    text = "### Fit-Auditor findings\n\n1. An é."
    events = [init("none"), starts(A), starts(B), hands_back(A, "Nothing to say.\n"), ends(A), ends(B, text), done()]
    reviews.claude.script(**{f"subscription:{HELPER}": events})
    answer = reviews.call(A, B)
    assert [(run["agent"], run["ok"], run["auth"]) for run in answer["runs"]] == [
        (A, True, "subscription"),
        (B, True, "subscription"),
    ]
    assert [reviews.report(run) for run in answer["runs"]] == ["Nothing to say.\n", text]
    assert other.read_text(encoding="utf-8") == "an earlier round"
    [run] = reviews.claude.runs()
    assert all(str(reviews.folder / "prompts" / f"{agent}.md") in run["stdin"] for agent in (A, B))
    assert "Merge the findings: no." in run["stdin"]
    for agent in (A, B):
        assert f"{agent} started" in reviews.err and f"{agent} ended" in reviews.err


def test_a_reviewer_that_gives_no_report_failed(reviews: Reviews) -> None:
    """It ends on words that are no report, on an error, or was never started; the others' reports are there."""
    first = [starts(A), starts(B), ends(A, "I could not read it."), dies(B)]
    again = [starts(A), ends(A, "I could not read it."), starts(B), *reports(B)[1:]]
    reviews.claude.script(**{f"subscription:{HELPER}": [init("none"), *first, *again, done()]})
    answer = reviews.call(A, B, LIGHT)
    assert [(run["agent"], run["ok"], run["error"]) for run in answer["runs"]] == [
        (A, False, "it ended without a report"),
        (B, True, None),
        (LIGHT, False, "it did not run"),
    ]
    assert "limit" not in answer


@pytest.fixture
def opened_again(reviews: Reviews, monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of ``A`` is opened again as soon as it started: its prompt is written again, the same."""
    import run_reviewers  # type: ignore[import-not-found]

    tell = run_reviewers._tell

    def tell_and_open(line: str) -> None:
        if line == f"{A} started":
            prompt = reviews.folder / "prompts" / f"{A}.md"
            run_reviewers.utils.atomic_write(prompt, prompt.read_text(encoding="utf-8"))
        tell(line)

    monkeypatch.setattr(run_reviewers, "_tell", tell_and_open)


@pytest.mark.usefixtures("opened_again")
@pytest.mark.parametrize("agents", [(A,), (A, B)], ids=["alone", "under the helper"])
@pytest.mark.parametrize("report", [True, False])
def test_a_report_whose_prompt_was_replaced_meanwhile_is_not_kept(
    reviews: Reviews, agents: tuple[str, ...], report: bool
) -> None:
    """It would pass for one of the new review. With a report or none, the reviewer is not run again."""
    events = [starts(A), *reports(B), *([hands_back(A, "late"), ends(A)] if report else [dies(A)])]
    reviews.claude.script(
        **{
            f"subscription:{A}": SUBSCRIPTION if report else [init("none"), failed(None)],
            f"subscription:{HELPER}": [init("none"), *events, done()],
        }
    )
    answer = reviews.call(*agents)
    assert [run["ok"] for run in answer["runs"]] == [agent != A for agent in agents]
    assert "replaced" in answer["runs"][0]["error"]
    assert not (reviews.folder / "reports" / f"{A}.md").exists()
    assert len(reviews.names()) == 1


@pytest.mark.usefixtures("opened_again")
def test_a_reviewer_that_failed_beside_a_replaced_one_runs_again_without_it(reviews: Reviews) -> None:
    reviews.claude.script(
        **{
            f"subscription:{HELPER}": [init("none"), *reports(A), starts(B), dies(B), done()],
            f"subscription:{HELPER}@2": [init("none"), *reports(B), done()],
        }
    )
    answer = reviews.call(A, B)
    assert [run["ok"] for run in answer["runs"]] == [False, True]
    [_, second] = reviews.claude.runs()
    assert A not in second["stdin"] and B in second["stdin"]


def test_each_process_carries_the_same_terms(reviews: Reviews) -> None:
    """The person's own permission mode, what waits for an approval refused, and every sub-agent in the foreground;
    what was refused is listed, once, a change of a file by its path alone."""
    denial = {"tool_name": "Bash", "tool_use_id": "t", "tool_input": {"command": "make"}}
    writes = [
        {"tool_name": "Write", "tool_use_id": "t", "tool_input": {"file_path": "/a/b.md", "content": text}}
        for text in ("one", "two")
    ]
    end = done() | {"permission_denials": [denial, denial, *writes]}
    helper = [init("none"), *reports(A, B), end]
    reviews.claude.script(**{f"subscription:{HELPER}": helper, f"subscription:{A}": [init("none"), end]})
    for agents in ((A, B), (A,)):
        assert reviews.call(*agents)["denied"] == [
            {"tool": "Bash", "input": {"command": "make"}},
            {"tool": "Write", "input": {"file_path": "/a/b.md"}},
        ]
    for run in reviews.claude.runs():
        assert run["args"][run["args"].index("--permission-prompts") + 1] == "none"
        assert "--permission-mode" not in run["args"]
        assert run["background"] == "1"


def test_no_reviewer_process_on_the_subscription_receives_the_method(reviews: Reviews) -> None:
    """Alone or under the helper: the page is for the session that leads a phase, and ``AGENTS.md`` imports it. The
    measures of the quota are given no settings."""
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=[init("apiKeyHelper"), failed(401)], subscription=SUBSCRIPTION)
    reviews.call(A)
    reviews.claude.script(subscription=[init("none"), *reports(A, B), done()])
    reviews.call(A, B)
    runs = {run["name"]: run.get("settings") for run in reviews.claude.runs()}
    assert runs["usage"] is None
    for name in (f"subscription:{A}", f"subscription:{HELPER}"):
        assert runs[name] == {"path": None, "mode": None, "data": EXCLUSION}


def test_keyed_run_passes_the_command_and_never_runs_it(reviews: Reviews) -> None:
    """One settings file for the keyed runs, the user's only, outside the worktree, gone at the end; the command
    never runs, and what it would print is nowhere."""
    reviews.set_key()
    reviews.claude.script(
        **{
            "usage": SPARE,
            f"keyed:{HELPER}": KEYED,
            f"keyed:{HELPER}@2": [init("apiKeyHelper"), *reports(A, B), done()],
        }
    )
    answer = reviews.call(A, B)
    assert [run["auth"] for run in answer["runs"]] == ["credits", "credits"]
    keyed = [run["settings"] for run in reviews.claude.runs() if run["name"].startswith("keyed:")]
    assert len(keyed) == 2
    assert keyed[0] == keyed[1]
    assert keyed[0]["mode"] == 0o600
    assert keyed[0]["data"] == {
        **EXCLUSION,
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
        pytest.param([init("apiKeyHelper"), ANSWER, failed(429)], "429", id="limit"),
        pytest.param([init("apiKeyHelper"), failed(400, BALANCE)], f"400: {BALANCE}", id="balance"),
        pytest.param([init("apiKeyHelper"), failed(400, SPEND_LIMIT)], f"400: {SPEND_LIMIT}", id="spend-limit"),
        *(
            pytest.param([init("apiKeyHelper"), retry(status), {"sleep": 60}], str(status), id=f"retry-{status}")
            for status in (401, 402, 403)
        ),
        pytest.param([{"sleep": 600}], "stalled", id="silent"),
        pytest.param([OTHER, init("apiKeyHelper"), OTHER, retry(None), {"sleep": 600}], "stalled", id="no-network"),
    ],
)
def test_refused_key_falls_back(reviews: Reviews, clock: Clock, steps: list[dict], reason: str) -> None:
    """Stopped at the refusal, not at the run's end, and run again on the subscription; the marker rests the key."""
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=steps, subscription=SUBSCRIPTION)
    answer = reviews.call(A)
    assert clock.monotonic() == (120 if reason == "stalled" else 0)
    [run] = answer["runs"]
    assert (run["ok"], run["auth"], run["fell_back"]) == (True, "subscription", True)
    assert reviews.report(run) == "from the subscription"
    assert reviews.names() == ["usage", f"keyed:{A}", f"subscription:{A}"]
    assert reviews.claude.runs()[-1]["settings"]["data"] == EXCLUSION
    assert json.loads(reviews.marker.read_text(encoding="utf-8")) == _marker(reason)
    assert "API credits were refused" in answer["message"] and A in answer["message"]
    assert reason == "stalled" or f"(error {reason})" in answer["message"]


def test_a_real_process_is_read_as_it_speaks_and_stopped(
    reviews: Reviews, machine: Machine, delays: Callable[..., None]
) -> None:
    """At the refusal, or when it says nothing for too long: killed, the others being read to their end."""
    machine.real = True
    reviews.set_key()
    reviews.claude.script(
        usage=SPARE, keyed=[init("apiKeyHelper"), retry(401), {"sleep": 60}], subscription=SUBSCRIPTION
    )
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["fell_back"], reviews.report(run)) == (True, True, "from the subscription")
    assert reviews.names() == ["usage", f"keyed:{A}", f"subscription:{A}"]
    assert not _alive(reviews.claude.runs()[1]["pid"])
    reviews.marker.unlink()
    reviews.claude.script(usage=SPARE, keyed=[{"sleep": 60}], subscription=SUBSCRIPTION)
    delays(FIRST_ANSWER_S=0.2)
    assert reviews.call(A)["runs"][0]["fell_back"] is True
    assert json.loads(reviews.marker.read_text(encoding="utf-8"))["reason"] == "stalled"


@pytest.mark.parametrize(
    ("event", "said"),
    [
        pytest.param(retries(B, 403), "403", id="retry"),
        pytest.param(dies(B, 429), "429", id="end"),
        pytest.param(dies(B, 400, SPEND_LIMIT), SPEND_LIMIT, id="spend-limit"),
        pytest.param(dies(B, 429, "You have reached your API usage limits."), "your API usage limits", id="tier-cap"),
    ],
)
def test_a_refused_reviewer_moves_what_is_left(reviews: Reviews, event: dict, said: str) -> None:
    """The credits refuse one reviewer of the helper: the report given is kept, the others run on the subscription,
    and the words of the API are told."""
    reviews.set_key()
    keyed = [init("apiKeyHelper"), *reports(A), starts(B), event, {"sleep": 60}]
    again = [init("none"), *reports(B), done()]
    reviews.claude.script(usage=SPARE, keyed=keyed, subscription=again)
    answer = reviews.call(A, B)
    assert [(run["ok"], run["auth"], run["fell_back"]) for run in answer["runs"]] == [
        (True, "credits", False),
        (True, "subscription", True),
    ]
    assert said in json.loads(reviews.marker.read_text(encoding="utf-8"))["reason"] and said in answer["message"]
    assert f"its report is there: `{reviews.folder / 'reports' / A}.md`" in reviews.claude.runs()[-1]["stdin"]


@pytest.mark.parametrize("who", ["reviewer", "helper"])
def test_the_limit_of_the_subscription_takes_the_credits(reviews: Reviews, who: str) -> None:
    """The figures did not show it. With no key, or credits at rest, there is no other account: ``limit``."""
    stop = [starts(B), dies(B, 429)] if who == "reviewer" else [failed(429, "You've hit your limit")]
    script = {
        "usage": usage(0, 1),
        "subscription": [init("none"), *reports(A), *stop],
        "keyed": [init("apiKeyHelper"), *reports(B), done()],
    }
    reviews.claude.script(**script)
    answer = reviews.call(A, B)
    assert answer["limit"] is True
    assert [run["ok"] for run in answer["runs"]] == [True, False]
    assert ("429" if who == "reviewer" else "hit your limit") in answer["runs"][1]["error"]
    reviews.set_key()
    answer = reviews.call(A, B)
    assert "limit" not in answer
    assert [(run["ok"], run["auth"], run["fell_back"]) for run in answer["runs"]] == [
        (True, "subscription", False),
        (True, "credits", False),
    ]
    reviews.marker.write_text(json.dumps(_marker("402")), encoding="utf-8")
    assert reviews.call(A, B)["limit"] is True


def test_the_message_and_the_marker_give_the_same_time(reviews: Reviews, monkeypatch: pytest.MonkeyPatch) -> None:
    """The credits rest from the refusal, however long the other runs take after it."""
    import quota  # type: ignore[import-not-found]

    later = timedelta(minutes=12)
    monkeypatch.setattr(quota, "now", lambda: NOW + later if reviews.marker.exists() else NOW)
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=[init("apiKeyHelper"), failed(401)], subscription=SUBSCRIPTION)
    until = (NOW + timedelta(hours=1)).astimezone().strftime("%H:%M")
    assert f"rest until {until}" in reviews.call(A)["message"]
    assert f"rest until {until}" in reviews.call(A)["message"]


def test_a_limit_the_caller_saw_takes_the_credits(reviews: Reviews) -> None:
    """``--limit-reached``: a reviewer was stopped by a limit that the measure may not show. No measure then; with
    no key, or credits at rest, the subscription is tried again."""
    reviews.claude.script(usage=usage(0, 1), keyed=KEYED, subscription=SUBSCRIPTION)
    assert reviews.call(A, options=("--limit-reached",))["runs"][0]["auth"] == "subscription"
    reviews.set_key()
    answer = reviews.call(A, options=("--limit-reached",))
    assert answer["runs"][0]["auth"] == "credits"
    assert "the subscription has reached its limit" in answer["message"]
    assert reviews.names() == [f"subscription:{A}", f"keyed:{A}"]
    reviews.marker.write_text(json.dumps(_marker("402")), encoding="utf-8")
    assert reviews.call(A, options=("--limit-reached",))["runs"][0]["auth"] == "subscription"


def test_a_settings_file_that_cannot_be_written_fails_the_runs(
    reviews: Reviews, monkeypatch: pytest.MonkeyPatch
) -> None:
    import run_reviewers  # type: ignore[import-not-found]

    real = run_reviewers.tempfile.mkstemp

    def full(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("prefix") == "sph-reviewer-":
            raise OSError("no space left")
        return real(*args, **kwargs)

    reviews.set_key()
    monkeypatch.setattr(run_reviewers.tempfile, "mkstemp", full)
    [run] = reviews.call(A, options=("--limit-reached",))["runs"]
    assert (run["ok"], run["report_file"]) == (False, None)
    assert "no space left" in run["error"]
    assert reviews.names() == []


@pytest.mark.parametrize("answer", [ANSWER, retry(500)], ids=["answer", "server-error"])
def test_a_keyed_run_that_answered_may_think(reviews: Reviews, answer: dict) -> None:
    """The net is for the first answer, an error of the server included: a long silence after it stops nothing."""
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=[init("apiKeyHelper"), answer, {"sleep": 600}, done("thought")])
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["auth"], run["fell_back"]) == (True, "credits", False)
    assert not reviews.marker.exists()


def test_marker_holds_the_key_back(reviews: Reviews) -> None:
    """Before its time: the subscription, with no measure, and the message says until when. Past it, or
    unreadable: the measure decides."""
    reviews.set_key()
    marker = _marker("401", NOW - timedelta(minutes=59))
    reviews.marker.write_text(json.dumps(marker), encoding="utf-8")
    answer = reviews.call(A)
    assert reviews.names() == [f"subscription:{A}"]
    until = datetime.fromisoformat(marker["retry_after"]).astimezone().strftime("%H:%M")
    assert f"rest until {until}" in answer["message"]
    unreadable = ("not json", "{}", '{"retry_after": "2026-12-19"}')
    for content in (json.dumps(_marker("401", NOW - timedelta(hours=1))), *unreadable):
        reviews.marker.write_text(content, encoding="utf-8")
        assert reviews.call(A)["runs"][0]["auth"] == "credits", content


@pytest.mark.parametrize(
    ("steps", "error"),
    [
        pytest.param([init("apiKeyHelper"), ANSWER, {"exit": 1}], "exit 1", id="crash"),
        pytest.param([init("apiKeyHelper"), ANSWER, failed(None, "max turns")], "max turns", id="no-api-error"),
        pytest.param([init("apiKeyHelper"), failed(400, "Prompt is too long")], "too long", id="prompt-too-long"),
        pytest.param([init("apiKeyHelper"), ANSWER, failed(529, "Overloaded")], "Overloaded", id="overloaded"),
        pytest.param([init("apiKeyHelper"), ANSWER, done("")], "empty report", id="empty"),
    ],
)
def test_other_failures_are_not_refusals(reviews: Reviews, steps: list[dict], error: str) -> None:
    """A keyed run that fails without the API refusing it is run once more, on the same account, and leaves no
    marker."""
    reviews.set_key()
    reviews.claude.script(usage=SPARE, keyed=steps, subscription=SUBSCRIPTION)
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["report_file"], run["fell_back"]) == (False, None, False)
    assert error in run["error"]
    assert reviews.names() == ["usage", f"keyed:{A}", f"keyed:{A}"]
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
    [run] = reviews.call(A)["runs"]
    assert (run["ok"], run["fell_back"]) == (False, False)
    assert "stopped" in run["error"]
    assert f"subscription:{A}" not in reviews.names()


def test_a_key_that_claude_code_took_elsewhere_is_named(reviews: Reviews) -> None:
    reviews.claude.script(subscription=[init("ANTHROPIC_API_KEY"), *reports(A, B), done()])
    answer = reviews.call(A, B)
    assert [run["auth"] for run in answer["runs"]] == ["ANTHROPIC_API_KEY"] * 2
    assert answer["message"].endswith(
        f"Paid by ANTHROPIC_API_KEY, which Claude Code takes before your setting: {A}, {B}."
    )


def test_effort_from_the_model_policy(reviews: Reviews) -> None:
    """``--effort`` of the agent's class; none for a class without one. No run loads an MCP server."""
    reviews.set_key()
    for agent in (A, LIGHT, FAST):
        reviews.call(agent)
    runs = {run["name"].partition(":")[2]: run["args"] for run in reviews.claude.runs() if "settings" in run}
    assert runs[A][runs[A].index("--effort") + 1] == "high"
    assert runs[LIGHT][runs[LIGHT].index("--effort") + 1] == "medium"
    assert "--effort" not in runs[FAST]
    assert all("--strict-mcp-config" in args for args in runs.values())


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
        (["--run", A, prompt, "--round"], "--round"),
        (["--run", A, prompt, "--without", B], "--without"),
        (["--run", A, prompt, "--force-full"], "--force-full"),
        (["--round", "--limit-reached"], "--limit-reached"),
        (["--round", "--without", "sph-no-such-agent"], "sph-no-such-agent"),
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


@pytest.mark.parametrize("call", ["--run", "--round"])
def test_a_helper_that_is_not_rendered_is_said(reviews: Reviews, call: str) -> None:
    """A worktree whose agents are older than this script: the error gives the command that renders them."""
    (reviews.work / ".claude" / "agents" / f"{HELPER}.md").unlink()
    runs = [part for agent in (A, B) for part in ("--run", agent, reviews.prompt(agent))]
    answer = _refusal(reviews, "--issue", "7", *(["--round"] if call == "--round" else runs))
    assert HELPER in answer["detail"] and "render_agents.py" in answer["detail"]


def test_a_refused_setting_starts_nothing(reviews: Reviews) -> None:
    """The key in the tracked file, which everyone reads."""
    path = write_settings(reviews.main, {"project_prefix": "SMP", "reviewer_api_key_helper": "print-a-key"})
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
    ("script", "measured", "keyed"),
    [
        # /usage, at the boundaries of the two limits
        pytest.param({"usage": usage(30, 2)}, ["usage"], False, id="day-2-on-its-line"),
        pytest.param({"usage": usage(30.5, 2)}, ["usage"], True, id="day-2-above"),
        pytest.param({"usage": usage(99, 7)}, ["usage"], False, id="day-7-not-spent"),
        pytest.param({"usage": usage(100, 7)}, ["usage"], True, id="day-7-spent"),
        pytest.param({"usage": usage(0, 1, five=79)}, ["usage"], False, id="five-hour-under"),
        pytest.param({"usage": usage(0, 1, five=80)}, ["usage"], True, id="five-hour-at-the-limit"),
        # the probe: day 2 of its week, so a line at 30
        pytest.param({"usage": NO_LINES, "probe": [limits(0.31), done()]}, PROBED, True, id="probe-above"),
        pytest.param({"usage": NO_LINES, "probe": [limits(0.1, 0.8), done()]}, PROBED, True, id="probe-five-hour"),
        pytest.param({"usage": [{"exit": 1}], "probe": [limits(0.30), done()]}, PROBED, False, id="usage-failed"),
        pytest.param(
            {"usage": [{"sleep": 600}, *SPARE], "probe": [limits(), done()]}, PROBED, False, id="usage-too-long"
        ),
        pytest.param({"usage": NO_LINES, "probe": [limits(status="rejected")]}, PROBED, True, id="probe-rejected"),
        pytest.param({"usage": NO_LINES, "probe": [failed(429)]}, PROBED, True, id="probe-429"),
        # no measure: the credits come first
        pytest.param({"usage": NO_LINES, "probe": [limits(unifiedWindows=None), done()]}, PROBED, True, id="no-event"),
    ],
)
def test_pace_rule_picks_the_account(reviews: Reviews, script: dict, measured: list[str], keyed: bool) -> None:
    """The probe is asked only when ``/usage`` gave nothing."""
    reviews.set_key()
    reviews.claude.script(keyed=KEYED, subscription=SUBSCRIPTION, **script)
    answer = reviews.call(A)
    assert reviews.names() == [*measured, f"{'keyed' if keyed else 'subscription'}:{A}"]
    assert [run["auth"] for run in answer["runs"]] == ["credits" if keyed else "subscription"]
    assert answer["message"].startswith(f"Reviewers on the {'API credits' if keyed else 'subscription'}: ")
    for run in reviews.claude.runs()[: len(measured)]:
        assert not Path(run["cwd"]).is_relative_to(reviews.work.resolve())


def test_the_message_gives_the_measure_or_says_there_is_none(reviews: Reviews) -> None:
    reviews.set_key()
    reviews.claude.script(keyed=KEYED, usage=usage(31, 2, five=42))
    message = reviews.call(A)["message"]
    for part in ("31 %", "day 2 of 7", "above the pace line of 30 %", "42 %"):
        assert part in message, part
    reviews.claude.script(keyed=KEYED, usage=usage(100, 3, five=42))
    message = reviews.call(A)["message"]
    for part in ("100 %", "day 3 of 7", "all of its quota", "pace line of 45 %", "42 %"):
        assert part in message, part
    reviews.claude.script(keyed=KEYED, usage=NO_LINES, probe=[])
    assert "could not be read, so the credits come first" in reviews.call(A)["message"]


def test_a_measure_that_cannot_run_is_no_measure(reviews: Reviews, monkeypatch: pytest.MonkeyPatch) -> None:
    """No temporary directory for it: the credits come first, the call does not fail."""
    import run_reviewers  # type: ignore[import-not-found]

    def full(*_args: Any, **_kwargs: Any) -> Any:
        raise OSError("no space left")

    reviews.set_key()
    monkeypatch.setattr(run_reviewers.tempfile, "mkdtemp", full)
    answer = reviews.call(A)
    assert "could not be read, so the credits come first" in answer["message"]
    assert [run["auth"] for run in answer["runs"]] == ["credits"]


def test_the_measure_starts_no_mcp_server(reviews: Reviews) -> None:
    """One would outlive a measure stopped at its time limit."""
    reviews.set_key()
    reviews.claude.script(usage=NO_LINES, probe=[limits(), done()])
    reviews.call(A)
    assert reviews.names()[:2] == PROBED
    assert all("--strict-mcp-config" in run["args"] for run in reviews.claude.runs())


def test_a_run_falls_back_once(reviews: Reviews) -> None:
    """The subscription refuses too: the run failed, with its reason; the credits still rest."""
    reviews.set_key()
    reviews.claude.script(
        usage=SPARE,
        keyed=[init("apiKeyHelper"), failed(402)],
        subscription=[init("none"), limits(status="rejected"), failed(429, "limit reached")],
    )
    answer = reviews.call(A)
    [run] = answer["runs"]
    assert (run["ok"], run["auth"], run["fell_back"], run["error"]) == (False, "subscription", True, "limit reached")
    assert answer["limit"] is True
    assert reviews.names() == ["usage", f"keyed:{A}", f"subscription:{A}"]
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


# --------------------------------------------------------------------------- #
# In a led phase
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("account", ["credits", "subscription"])
def test_the_reviewers_of_a_run_follow_its_account(
    reviews: Reviews, monkeypatch: pytest.MonkeyPatch, account: str
) -> None:
    """With no measure, whatever the quota. Its limit reached, nothing starts: the phase asks. It refuses on the way:
    the reports given stay, the others have the error, no other account is taken, and the credits do not rest."""
    reviews.set_key()
    monkeypatch.setenv("SPH_PHASE_ACCOUNT", account)
    mine, other = ("keyed", "subscription") if account == "credits" else ("subscription", "keyed")
    stopped = [*reports(A), starts(B), dies(B, 429), done("One gave no report.")]
    reviews.claude.script(**{mine: [ANSWER, done("alone")], f"{mine}:{HELPER}": stopped, other: SUBSCRIPTION})
    answer = reviews.call(A)
    assert answer["runs"][0]["ok"] and f"{ACCOUNTS[account]}, the account of this phase" in answer["message"]
    answer = reviews.call(A, B)
    assert answer["limit"] is True and "429" in answer["runs"][1]["error"]
    assert [run["ok"] for run in answer["runs"]] == [True, False]
    assert reviews.names() == [f"{mine}:{A}", f"{mine}:{HELPER}"]
    answer = reviews.call(A, options=("--limit-reached",))
    assert (answer["spawn"], answer["runs"], answer["limit"]) == ([], [], True)
    assert ACCOUNTS[account][1:] in answer["message"]
    assert len(reviews.names()) == 2 and not reviews.marker.exists()


def test_with_no_key_a_limit_in_a_led_phase_changes_nothing(reviews: Reviews, monkeypatch: pytest.MonkeyPatch) -> None:
    """There is no other account to ask for: the reviewer is run once more, as in any phase."""
    monkeypatch.setenv("SPH_PHASE_ACCOUNT", "subscription")
    assert reviews.call(A, options=("--limit-reached",))["runs"][0]["auth"] == "subscription"


def test_a_phase_on_the_credits_with_no_key_starts_nothing(reviews: Reviews, monkeypatch: pytest.MonkeyPatch) -> None:
    """The setting went away on the way: the reviewers never go to another account in silence."""
    monkeypatch.setenv("SPH_PHASE_ACCOUNT", "credits")
    answer = _refusal(reviews, "--issue", "7", "--run", A, reviews.prompt(A))
    assert "reviewer_api_key_helper" in answer["detail"]


@pytest.mark.parametrize("account", ["credits", "subscription"])
def test_the_cost_of_the_reviewers_is_the_phases(
    reviews: Reviews, monkeypatch: pytest.MonkeyPatch, account: str
) -> None:
    """On the credits alone, and beside the total of its conversation, which does not hold them."""
    import api_mode  # type: ignore[import-not-found]

    reviews.set_key()
    monkeypatch.setenv("SPH_PHASE_ACCOUNT", account)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-1")
    repo = api_mode.Repository(reviews.main)
    api_mode.put_run(repo, "s-1", task=7, phase="implement", account=account, epic=None)
    api_mode.count(repo, "s-1", 2.0)
    paid = [done() | {"total_cost_usd": 0.75}]
    reviews.claude.script(keyed=paid, subscription=paid)
    reviews.call(A)
    api_mode.count(repo, "s-1", 3.0)
    assert api_mode.paid(repo, "s-1")["cost"] == (3.75 if account == "credits" else None)


def test_the_reviewers_of_a_led_session_stay_on_the_subscription(
    reviews: Reviews, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While the orchestrator leads it; once the user took it over, the rule of a task that they lead."""
    import led_phase  # type: ignore[import-not-found]

    reviews.set_key()
    monkeypatch.setattr(led_phase, "REPO_ROOT", reviews.work)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "s-1")
    state = reviews.work / ".sph" / "led" / "s-1.json"
    state.parent.mkdir(parents=True)
    state.write_text('{"lead": "orchestrator", "ask": false}', encoding="utf-8")
    assert reviews.call(A)["runs"][0]["auth"] == "subscription"
    assert reviews.call(A, options=("--limit-reached",))["runs"] == [] and reviews.names() == [f"subscription:{A}"]
    state.write_text('{"lead": "user", "ask": false}', encoding="utf-8")
    assert reviews.call(A)["runs"][0]["auth"] == "credits"


# --------------------------------------------------------------------------- #
# A whole round
# --------------------------------------------------------------------------- #

ROSTER = [A, "sph-review-correctness-hunter", B, "sph-review-acceptance-auditor"]


def answers(value: Any) -> dict:
    """The last words of an agent that answers with one ``json`` block; a finding may hold a fence of its own."""
    return done(f"Here it is.\n\n```json\n{json.dumps(value, indent=1)}\n```\n")


def merged(*titles: str) -> dict:
    """The helper's answer: a must-fix finding per title."""
    one = {"source": A, "severity": "must-fix", "where": "a.py:1", "body": "text\n```json\n{}\n```\nmore"}
    return answers([{**one, "title": title} for title in titles])


def verified(*findings: dict, checks: tuple[dict, ...] = (), **more: Any) -> dict:
    return answers({"mode": "verified", "checks": list(checks), "findings": list(findings), **more})


class Rounds(Reviews):
    """The same worktree, on the branch of a task whose review the real ledger keeps; only the network is away."""

    def __init__(self, reviews: Reviews, monkeypatch: pytest.MonkeyPatch) -> None:
        from review_loop import vcs  # type: ignore[import-not-found]

        self.__dict__.update(reviews.__dict__)
        base = self.git("rev-parse", "HEAD~1")
        monkeypatch.setattr(vcs, "_sync", lambda ctx: self.git("rev-parse", "HEAD"))
        monkeypatch.setattr(vcs, "_merge_base", lambda ctx, head, branch: base)
        monkeypatch.setattr(vcs, "_gh", lambda ctx, *args, stdin=None: "trunk\n")
        axes = {"kind": "feature", "target": "product", "lane": "feature-product"}
        monkeypatch.setattr(vcs, "_task_axes", lambda issue: dict(axes))

    def git(self, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=self.work, capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, path: str, text: str) -> None:
        (self.work / path).parent.mkdir(parents=True, exist_ok=True)
        (self.work / path).write_text(text, encoding="utf-8")
        self.git("add", path)
        self.git("commit", "-q", "-m", f"edit {path}")

    def script(self, account: str = "subscription", **runs: list[dict]) -> None:
        """What the runs of ``helper``, ``helper_2`` (its second one), ``verifier`` and ``verifier_2`` do."""
        names = {"helper": HELPER, "verifier": VERIFIER}
        self.steps = getattr(self, "steps", {"usage": usage(0, 1)}) | {
            f"{account}:{names[key.removesuffix('_2')]}{'@2' if key.endswith('_2') else ''}": steps
            for key, steps in runs.items()
        }
        self.claude.script(**self.steps)

    def round(self, *options: str, code: int = 0) -> dict:
        import run_reviewers  # type: ignore[import-not-found]

        got = run_reviewers.main(["--issue", "7", "--round", *options])
        self.out, self.err = self._capsys.readouterr()
        answer = json.loads(self.out)
        assert got == code, answer
        return answer

    def agents(self) -> list[str]:
        """The agents of the runs so far, in short, the measures left out."""
        words = {HELPER: "helper", VERIFIER: "verifier"}
        return [words[agent] for _, _, agent in (name.partition(":") for name in self.names()) if agent]

    def saved(self, agent: str) -> str:
        return (self.folder / "reports" / f"{agent}.md").read_text(encoding="utf-8")


def _task(sample: Sample) -> None:
    """The task's branch in its worktree, and its two commits."""
    work = sample.root / "wt"
    sample.git("worktree", "add", "-q", "-b", "SMP_7", str(work))
    for path, text in ((".gitignore", ".claude/\n.sph/\n"), ("a.py", "one\n")):
        write_files(work, {path: text})
        sample.git("add", path, cwd=work)
        sample.git("commit", "-q", "-m", f"edit {path}", cwd=work)


@pytest.fixture
def rounds(
    tmp_path: Path,
    fake_claude: FakeClaude,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    machine: Machine,
    clock: Clock,
) -> Rounds:
    sample = shared_sample("review-round", _task, tmp_path / "sample", monkeypatch)
    monkeypatch.chdir(sample.root / "wt")
    found = Rounds(Reviews(sample, sample.root / "wt", fake_claude, capsys), monkeypatch)
    found.script(helper=[init("none"), *reports(*ROSTER), merged("a bug")], verifier=[init("none"), VERIFIED])
    return found


VERIFIED = verified(_finding(title="a bug"))


def test_a_round_goes_from_its_start_to_the_next_action(rounds: Rounds) -> None:
    """Two processes, one answer: the ledger's own, its round committed, the reports as the reviewers wrote them. After
    the fix, a round starts again; one that only checks a text fix starts no helper."""
    answer = rounds.round()
    assert rounds.agents() == ["helper", "verifier"]
    assert (answer["verify_mode"], answer["user"], answer["next"]["action"]) == ("verified", [], "fix-then-review")
    assert [each["id"] for each in answer["findings"].values()] == ["F-001"]
    assert answer["message"] == "Reviewers on the subscription."
    assert not {"missing", "invalid", "denied", "discarded", "failed"} & set(answer)
    assert rounds.git("status", "--porcelain") == ""
    assert [rounds.saved(agent) for agent in ROSTER] == [f"report of {agent}" for agent in ROSTER]
    helper, verifier = rounds.claude.runs()
    assert "Merge the findings: yes." in helper["stdin"]
    assert [agent for agent in ROSTER if f"reports/{agent}.md" in verifier["stdin"]] == ROSTER

    check = {"ref": "F-001", "status": "RESOLVED", "evidence": "a.py:1"}
    rounds.script(
        helper=[init("none"), *reports(*ROSTER), merged()], verifier=[init("none"), verified(checks=(check,))]
    )
    rounds.commit("a.py", "two\n")
    answer = rounds.round()
    assert (answer["findings"], answer["next"]["action"]) == ({}, "done")


def test_a_round_that_checks_a_fix_runs_the_verifier_alone(rounds: Rounds) -> None:
    """The document's fix of a third round, read by no reviewer."""
    rounds.round()
    check = {"ref": "F-001", "status": "RESOLVED", "evidence": "a.py:1"}
    text = _finding(title="a word", where="docs/notes.md:1")
    rounds.script(
        helper=[init("none"), *reports(*ROSTER), merged("a word")],
        verifier=[init("none"), verified(text, checks=(check,))],
    )
    rounds.commit("a.py", "two\n")
    rounds.round()
    rounds.commit("docs/notes.md", "a word\n")
    rounds.script(verifier=[init("none"), verified(checks=(check | {"ref": "F-002"},))])
    before = len(rounds.agents())
    answer = rounds.round()
    assert rounds.agents()[before:] == ["verifier"]
    assert answer["next"]["action"] == "done"
    assert answer["message"] == "The finding verifier on the subscription."


@pytest.mark.parametrize("bad", [done("I found it right."), verified(), done("")], ids=["no-block", "refused", "empty"])
def test_a_verifier_that_gives_no_answer_is_asked_once_more(rounds: Rounds, bad: dict) -> None:
    """It is shown its first answer and the error; refused again, the round is recorded unverified."""
    rounds.script(verifier=[init("none"), bad], verifier_2=[init("none"), VERIFIED])
    assert rounds.round()["verify_mode"] == "verified"
    assert rounds.agents() == ["helper", "verifier", "verifier"]
    first, second = (run["stdin"] for run in rounds.claude.runs()[1:])
    assert second.startswith(first)
    assert bad["result"].strip() in second

    rounds.commit("a.py", "two\n")
    rounds.script(verifier_2=[init("none"), bad], **{"verifier": [init("none"), bad]})
    rounds.steps = {key: steps for key, steps in rounds.steps.items() if not key.endswith("@2")}
    rounds.script()
    assert rounds.round()["verify_mode"] == "fallback"


def test_a_finding_that_the_merge_left_out_goes_back_to_the_helper(rounds: Rounds) -> None:
    """The helper starts no reviewer again: it reads the reports, told what it left out."""
    lost = f"{B}: a leftover"
    rounds.script(
        helper_2=[init("none"), merged("a bug", "a leftover")],
        verifier=[init("none"), verified(_finding(title="a bug"), dropped=[lost])],
        verifier_2=[init("none"), verified(_finding(title="a bug"), _finding("C-2", title="a leftover"))],
    )
    answer = rounds.round()
    assert rounds.agents() == ["helper", "verifier", "helper", "verifier"]
    assert [each["title"] for each in answer["next"]["findings"]] == ["a bug", "a leftover"]
    assert "dropped" not in answer
    again = rounds.claude.runs()[2]["stdin"]
    assert lost in again and "start it" not in again


def test_a_finding_left_out_twice_is_recorded_unverified(rounds: Rounds) -> None:
    rounds.script(
        helper_2=[init("none"), merged("a bug")],
        verifier=[init("none"), verified(_finding(title="a bug"), dropped=["a leftover"])],
    )
    answer = rounds.round()
    assert (answer["verify_mode"], answer["dropped"]) == ("fallback", ["a leftover"])
    assert rounds.agents() == ["helper", "verifier", "helper", "verifier"]


@pytest.mark.parametrize("again", [True, False], ids=["second-answer", "no-second-merge"])
def test_a_finding_left_out_of_an_unverified_round_is_said(rounds: Rounds, again: bool) -> None:
    """The verifier names it in its second answer only, or the helper gives no other merge."""
    lost = verified(_finding(title="a bug"), dropped=["a leftover"])
    if again:
        rounds.script(verifier=[done("I found it right.")], verifier_2=[lost])
    else:
        rounds.script(verifier=[lost], helper_2=[done("Merged.")])
        rounds.steps[f"subscription:{HELPER}@3"] = [done("Merged.")]
        rounds.script()
    answer = rounds.round()
    assert (answer["verify_mode"], answer["dropped"]) == ("fallback", ["a leftover"])


@pytest.mark.parametrize(
    "bad", [done("Merged."), answers([{"title": "a bug"}]), {"exit": 1}], ids=["no-block", "refused", "crash"]
)
def test_a_helper_with_no_usable_answer_is_started_once_more(rounds: Rounds, bad: dict) -> None:
    """With the reports already there; then the round is left open, and the next call only merges."""
    rounds.script(helper=[init("none"), *reports(*ROSTER), bad], helper_2=[init("none"), bad])
    answer = rounds.round(code=1)
    assert rounds.agents() == ["helper", "helper"]
    assert "start it" not in rounds.claude.runs()[1]["stdin"]
    assert "could not be merged" in answer["error"] and "--round" in answer["hint"]
    rounds.steps[f"subscription:{HELPER}@3"] = [init("none"), bad]
    rounds.steps[f"subscription:{HELPER}@4"] = [init("none"), merged("a bug")]
    rounds.script()
    assert rounds.round()["next"]["action"] == "fix-then-review"
    assert rounds.agents() == ["helper"] * 4 + ["verifier"]


@pytest.mark.parametrize("bad", [done("Merged."), {"exit": 1}], ids=["no-block", "crash"])
def test_a_second_answer_of_the_helper_is_enough(rounds: Rounds, bad: dict) -> None:
    rounds.script(helper=[init("none"), *reports(*ROSTER), bad], helper_2=[init("none"), merged("a bug")])
    assert rounds.round()["verify_mode"] == "verified"
    assert rounds.agents() == ["helper", "helper", "verifier"]


def test_a_reviewer_that_fails_leaves_the_round_open(rounds: Rounds) -> None:
    """The next call starts it alone, whether or not it gives its report; or goes on without it."""
    fails = [starts(B), ends(B, "I stop here.")] * 2
    others = [agent for agent in ROSTER if agent != B]
    rounds.script(helper=[init("none"), *reports(*others), *fails, merged("a bug")], helper_2=[*fails, merged()])
    answer = rounds.round(code=1)
    assert answer["failed"] == [{"agent": B, "error": "it ended without a report"}]
    assert "--without" in answer["hint"]
    assert rounds.agents() == ["helper"]
    assert rounds.round(code=1)["failed"][0]["agent"] == B
    second = rounds.claude.runs()[1]["stdin"]
    assert second.count("start it") == 1 and f"`{B}` — start it" in second
    rounds.steps[f"subscription:{HELPER}@3"] = [init("none"), merged("a bug")]
    rounds.script()
    answer = rounds.round("--without", B)
    assert (answer["missing"], answer["verify_mode"]) == ([B], "verified")
    assert "start it" not in rounds.claude.runs()[2]["stdin"] and B not in rounds.claude.runs()[2]["stdin"]
    assert rounds.agents() == ["helper", "helper", "helper", "verifier"]


def test_a_new_head_starts_the_round_again(rounds: Rounds) -> None:
    """The reports are those of another code; so does a flag, on the same head."""
    rounds.script(helper=[init("none"), *reports(A), done("Merged.")])
    rounds.round(code=1)
    rounds.commit("a.py", "two\n")
    rounds.script(helper=[init("none"), *reports(*ROSTER), merged("a bug")])
    del rounds.steps
    rounds.script(helper=[init("none"), *reports(*ROSTER), merged("a bug")], verifier=[init("none"), VERIFIED])
    answer = rounds.round()
    assert answer["discarded"] is True
    assert all(f"`{agent}` — start it" in rounds.claude.runs()[-2]["stdin"] for agent in ROSTER)


def test_what_the_ledger_refuses_is_its_own_answer(rounds: Rounds) -> None:
    """Nothing starts: nothing to review on this head, or a round recorded and not committed."""
    rounds.script(verifier=[init("none"), verified(_finding(title="a bug", needs_user=True))])
    assert rounds.round()["next"] is None
    assert "recorded but not committed" in rounds.round(code=1)["error"]
    assert rounds.agents() == ["helper", "verifier"]


def test_a_second_round_waits_for_the_first(rounds: Rounds) -> None:
    import run_reviewers  # type: ignore[import-not-found]

    with run_reviewers._one_at_a_time(rounds.folder) as alone:
        assert alone
        assert "already running" in rounds.round(code=1)["error"]
    assert rounds.agents() == []


def test_a_round_still_going_at_the_deadline_is_left_open(rounds: Rounds) -> None:
    rounds.script(helper=[init("none"), *reports(A), {"sleep": 3600}])
    answer = rounds.round(code=1)
    assert "stopped" in answer["error"] and "limit" not in answer
    assert [each["agent"] for each in answer["failed"]] == ROSTER[1:]
    assert rounds.agents() == ["helper"] and rounds.saved(A)
    assert "--round`" in answer["hint"]
    rounds.script(helper_2=[init("none"), *reports(*ROSTER[1:]), merged("a bug")])
    assert rounds.round()["verify_mode"] == "verified"
    again = rounds.claude.runs()[1]["stdin"]
    assert again.count("start it") == 3 and f"`{A}` — start it" not in again


def test_the_actions_refused_and_the_findings_on_the_ledger_are_said(rounds: Rounds) -> None:
    denial = {"tool_name": "Bash", "tool_use_id": "t", "tool_input": {"command": "make"}}
    entry = {"source": A, "severity": "must-fix", "where": "docs/stories/SMP-7.review_ledger.json:1", "body": "b"}
    end = answers([{**entry, "title": "on the ledger"}]) | {"permission_denials": [denial]}
    rounds.script(helper=[init("none"), *reports(*ROSTER), end], verifier=[init("none"), verified()])
    answer = rounds.round()
    assert answer["invalid"] == ["on the ledger"]
    assert answer["denied"] == [{"tool": "Bash", "input": {"command": "make"}}]


# -- its accounts ----------------------------------------------------------- #

HELPED = [*reports(*ROSTER), merged("a bug")]


def test_the_account_is_measured_before_the_reviewers_and_before_the_verifier(rounds: Rounds) -> None:
    """The verifier is paid by the account that fresh figures choose, and the message says so."""
    rounds.set_key()
    rounds.script("keyed", helper=HELPED, verifier=[VERIFIED])
    rounds.steps |= {"usage": SPARE, "usage@2": usage(0, 1)}
    rounds.script()
    answer = rounds.round()
    assert rounds.names() == ["usage", f"keyed:{HELPER}", "usage", f"subscription:{VERIFIER}"]
    assert "Reviewers on the API credits" in answer["message"]
    assert "The finding verifier on the subscription" in answer["message"]


@pytest.mark.parametrize("who", ["reviewer", "helper", "verifier"])
@pytest.mark.parametrize("account", ["keyed", "subscription"])
def test_a_refusal_moves_what_is_left_of_a_round(rounds: Rounds, account: str, who: str) -> None:
    """To the other account, with the reports already given; in a led phase, the next test."""
    rounds.set_key()
    status = 402 if account == "keyed" else 429
    other = "subscription" if account == "keyed" else "keyed"
    some, last = reports(*ROSTER[:3]), ROSTER[3]
    first = {
        "reviewer": [*some, starts(last), dies(last, status)],
        "helper": [*some, failed(status)],
        "verifier": HELPED,
    }[who]
    rounds.script(account, helper=first, verifier=[failed(status)])
    rounds.script(other, helper=[*reports(last), merged("a bug")], verifier=[VERIFIED])
    rounds.steps["usage"] = SPARE if account == "keyed" else usage(0, 1)
    rounds.steps["usage@2"] = rounds.steps["usage"]
    rounds.script()
    answer = rounds.round()
    assert answer["verify_mode"] == "verified"
    assert f"{other}:{HELPER if who != 'verifier' else VERIFIER}" in rounds.names()
    if who != "verifier":
        assert [rounds.saved(agent) for agent in ROSTER] == [f"report of {agent}" for agent in ROSTER]


@pytest.mark.parametrize("who", ["reviewer", "helper", "verifier"])
@pytest.mark.parametrize("account", ["credits", "subscription"])
def test_a_refusal_stops_the_round_of_a_led_phase(
    rounds: Rounds, monkeypatch: pytest.MonkeyPatch, account: str, who: str
) -> None:
    """The phase asks; on the yes, the same call goes on from there, on the account it is given."""
    rounds.set_key()
    monkeypatch.setenv("SPH_PHASE_ACCOUNT", account)
    mine, other = ("keyed", "subscription") if account == "credits" else ("subscription", "keyed")
    some, last = reports(*ROSTER[:3]), ROSTER[3]
    first = {
        "reviewer": [*some, starts(last), dies(last, 429), done("One gave no report.")],
        "helper": [*some, failed(429)],
        "verifier": HELPED,
    }[who]
    rounds.script(mine, helper=first, verifier=[failed(429)])
    answer = rounds.round(code=1)
    assert answer["limit"] is True and ACCOUNTS[account][1:] in answer["message"]
    assert all(name.startswith(f"{mine}:") for name in rounds.names())
    before = len(rounds.agents())
    monkeypatch.setenv("SPH_PHASE_ACCOUNT", "subscription" if account == "credits" else "credits")
    rounds.script(other, helper=[*reports(ROSTER[3]), merged("a bug")], verifier=[VERIFIED])
    assert rounds.round()["verify_mode"] == "verified"
    assert rounds.agents()[before:] == (["verifier"] if who == "verifier" else ["helper", "verifier"])


def test_with_no_other_account_a_limit_lets_the_others_finish(rounds: Rounds) -> None:
    """It may be the limit of one model: the next call runs the reviewer that it stopped, alone."""
    others = [agent for agent in ROSTER if agent != B]
    rounds.script(helper=[starts(B), dies(B, 429), *reports(*others), merged("a bug")])
    answer = rounds.round(code=1)
    assert answer["limit"] is True and "no other account" in answer["message"]
    assert "--round" in answer["hint"] and "failed" not in answer
    assert rounds.agents() == ["helper"]
    rounds.script(helper_2=[init("none"), *reports(B), merged("a bug")])
    assert rounds.round()["verify_mode"] == "verified"
    assert rounds.claude.runs()[1]["stdin"].count("start it") == 1


@pytest.mark.parametrize("known", [True, False], ids=["limit-event", "no-sign"])
def test_a_limit_is_known_by_its_own_event_too(rounds: Rounds, known: bool) -> None:
    """The error of the sub-agent may not hold the HTTP status; the event alone stops nothing."""
    rejected = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}
    said = [rejected] if known else []
    rounds.script(helper=[*said, *reports(*ROSTER[:3]), starts(ROSTER[3]), *[dies(ROSTER[3])] * 2, merged("a bug")])
    assert ("limit" in rounds.round(code=1)) is known
    if known:
        rounds.script(helper_2=[rejected, *reports(ROSTER[3]), merged("a bug")])
        assert rounds.round()["verify_mode"] == "verified"


def test_an_error_of_one_reviewer_on_the_credits_leaves_the_others(rounds: Rounds) -> None:
    """An overloaded API refuses no account: the helper runs that reviewer once more, and the credits do not rest."""
    rounds.set_key()
    late = [starts(A), dies(A, 529), *reports(*ROSTER)]
    rounds.script("keyed", helper=[*late, merged("a bug")], verifier=[VERIFIED])
    rounds.steps |= {"usage": SPARE, "usage@2": SPARE}
    rounds.script()
    assert rounds.round()["verify_mode"] == "verified"
    assert rounds.agents() == ["helper", "verifier"] and not rounds.marker.exists()


# -- left open -------------------------------------------------------------- #


def test_the_hint_goes_on_with_the_round_that_a_flag_started(rounds: Rounds) -> None:
    """The flag again would discard its reports; what the user agreed to go on without stays in the command."""
    others = [agent for agent in ROSTER if agent != B]
    fails = [starts(B), ends(B, "I stop here.")] * 2
    rounds.script(helper=[*reports(*others), *fails, merged()], helper_2=[merged("a bug")], verifier=[failed(429)])
    hint = rounds.round("--force-full", code=1)["hint"]
    assert "--round`" in hint and "no other flag" in hint
    hint = rounds.round("--without", B, code=1)["hint"]
    assert f"--round --without {B}`" in hint
    rounds.steps[f"subscription:{VERIFIER}@2"] = [VERIFIED]
    rounds.script()
    assert rounds.round("--without", B)["verify_mode"] == "verified"
    assert rounds.agents() == ["helper", "helper", "verifier", "verifier"]


@pytest.mark.parametrize("roster", [ROSTER, []], ids=["merged", "none-to-run"])
def test_a_failure_outside_leaves_the_round_open(
    rounds: Rounds, monkeypatch: pytest.MonkeyPatch, roster: list[str]
) -> None:
    """The merge is not at fault: the helper is not asked for another, and the answer says how to go on."""
    from review_loop import vcs  # type: ignore[import-not-found]

    with monkeypatch.context() as patch:
        patch.setattr(vcs, "_merge_base", lambda ctx, head, branch: "0" * 40)
        answer = rounds.round(
            *(word for agent in ROSTER if agent not in roster for word in ("--without", agent)), code=1
        )
    assert answer["error"] == "git diff failed" and answer["detail"]
    assert "--round" in answer["hint"] and "message" in answer and "valid" not in answer
    assert rounds.agents() == (["helper"] if roster else [])


def test_a_second_merge_that_is_refused_still_knows_what_was_left_out(rounds: Rounds) -> None:
    lost = f"{B}: a leftover"
    rounds.script(helper_2=[done("Merged.")], verifier=[verified(_finding(title="a bug"), dropped=[lost])])
    rounds.steps[f"subscription:{HELPER}@3"] = [merged("a bug", "a leftover")]
    rounds.script(verifier_2=[verified(_finding(title="a bug"), _finding("C-2", title="a leftover"))])
    assert rounds.round()["verify_mode"] == "verified"
    third = rounds.claude.runs()[3]["stdin"]
    assert lost in third and "was refused" in third


def test_a_verifier_stopped_at_the_deadline_is_no_reviewer_to_go_on_without(rounds: Rounds) -> None:
    rounds.script(verifier=[{"sleep": 3600}])
    answer = rounds.round(code=1)
    assert "stopped" in answer["error"] and "failed" not in answer


def test_a_report_that_finds_nothing_may_open_with_its_verdict(rounds: Rounds) -> None:
    clean = [starts(A), ends(A, "**Verdict**: READY\n\nNo findings.")]
    rounds.script(helper=[*clean, *reports(*ROSTER[1:]), merged("a bug")])
    rounds.round()
    assert rounds.saved(A).endswith("No findings.")
