#!/usr/bin/env python3
"""Choose the account the reviewers run on, and run them when it is the person's API credits.

Usage, from the task's worktree:
    python SPHarness/scripts/run_reviewers.py --issue <N> [--limit-reached] --run <agent> <prompt file> [--run …]

Prints one JSON object: ``spawn``, the reviewers that the caller starts
itself, as sub-agents on its session's subscription; ``runs``, those that
this script ran on the credits, in the order of the arguments, each with
its ``agent``, ``ok``, ``report_file``, ``auth``, ``fell_back`` and
``error``; and ``message``, one line for the user. One of the two lists is
empty.

**The account.** With no ``reviewer_api_key_helper`` in the person's local
settings (``project_settings.py``), the subscription. With it, the credits
only when the subscription needs sparing: the week's use is ahead of
:data:`DAILY_PACE` percent a day, or the 5-hour window is at
:data:`FIVE_HOUR_LIMIT` percent, or its limit is reached. When its quota
cannot be read, the credits come first. ``--limit-reached`` says that a
sub-agent was just stopped by a limit, which the figures may not show (one
model can have its own): the credits are then taken with no measure.

**A run on the credits** is a ``claude -p --agent <reviewer>`` process, all
those of the call at once: a sub-agent has no credential of its own. It
reads its prompt file on its standard input, and its report is written to
``<review folder>/reports/<agent>.md``, the review folder being the task's
(``task_names.review_dir``). One that the credits refuse is run again on the
subscription, and the credits then rest for an hour: a marker in the git
common directory, which the checkouts share.

**The key.** This script never runs the command that prints it and never
sees the key: Claude Code runs the command itself, named by a settings file
outside the repository that only the runs on the credits are given, and
that is gone when the call ends. Each call denies that command to the
agents.

Exit codes: 0 when ``spawn`` is given or every run was attempted, whatever
its ``ok``; 2, with ``{"error", "detail"}`` and nothing started, on bad
arguments or settings.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NoReturn

import models  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import claude as launcher  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

# The pace rule: the share of the week's quota that a day may use, and the use of the 5-hour window that leaves the
# rest to the sessions that talk to the user.
DAILY_PACE = 15
FIVE_HOUR_LIMIT = 80

# From the start of the call, the measure included: a run still going is stopped.
DEADLINE_S = 45 * 60
# A keyed run with no answer by then is stopped: the secret store may be waiting for an approval.
FIRST_ANSWER_S = 120
USAGE_TIMEOUT_S = 30
PROBE_TIMEOUT_S = 60
# How long a process may take to end once it has nothing more to say.
EXIT_S = 5

REST = timedelta(hours=1)
WEEK = timedelta(days=7)

# The CLI retries these up to ten times; none passes by itself.
REFUSED_STATUS = frozenset({401, 402, 403})
LIMIT_STATUS = 429
# The week's quota, in percent, once it is spent: the subscription refuses, whatever the day.
SPENT = 100


def _now() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- #
# The processes
# --------------------------------------------------------------------------- #


class _Process:
    """A ``claude`` process in its own group, its output read line by line by a thread."""

    def __init__(self, argv: list[str], cwd: str | Path, prompt: Path | None) -> None:
        with open(prompt if prompt is not None else os.devnull, "rb") as stdin:
            self._popen = subprocess.Popen(
                argv,
                cwd=cwd,
                stdin=stdin,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
            )
        self._lines: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self._popen.stdout is not None
        with contextlib.suppress(OSError, ValueError):
            for line in self._popen.stdout:
                self._lines.put(line)
        self._lines.put(None)

    def line(self, timeout: float) -> str | None:
        """The next line, ``None`` at the end of the output; ``queue.Empty`` after ``timeout`` seconds."""
        return self._lines.get(timeout=max(timeout, 0))

    def end(self, grace: float = 0) -> int | None:
        """Give the process ``grace`` seconds to end, then kill its group — the key's command is a child of it."""
        with contextlib.suppress(subprocess.TimeoutExpired):
            return self._popen.wait(timeout=grace)
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self._popen.pid, signal.SIGKILL)
        return self._popen.wait()


class _Processes:
    """The processes of the call, so that they all end with it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._live: set[_Process] = set()
        self._closed = False

    @contextlib.contextmanager
    def started(self, argv: list[str], cwd: str | Path, prompt: Path | None = None) -> Any:
        with self._lock:
            if self._closed:
                raise OSError("the call is ending")
            process = _Process(argv, cwd, prompt)
            self._live.add(process)
        try:
            yield process
        finally:
            process.end()
            with self._lock:
                self._live.discard(process)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            live = list(self._live)
        for process in live:
            process.end()


# --------------------------------------------------------------------------- #
# The marker of refused credits
# --------------------------------------------------------------------------- #


class _Marker:
    """``sph-reviewer-credits.json``, in the git common directory, which the checkouts share; never committed."""

    def __init__(self, common: Path) -> None:
        self._path = common / "sph-reviewer-credits.json"
        self._lock = threading.Lock()
        self.retry_after: datetime | None = None  # what this call wrote last

    def resting_until(self) -> datetime | None:
        """When the credits may be tried again; ``None`` when they may now, or the marker cannot be read."""
        try:
            until = datetime.fromisoformat(json.loads(self._path.read_text(encoding="utf-8"))["retry_after"])
            return until if _now() < until else None
        except OSError, ValueError, TypeError, KeyError, RecursionError:
            return None

    def refuse(self, reason: str) -> None:
        """Rest the credits; a write that fails is a warning, never the end of a run."""
        with self._lock:
            now = _now()
            self.retry_after = now + REST
            marker = {"refused_at": now.isoformat(), "retry_after": self.retry_after.isoformat(), "reason": reason}
            try:
                utils.atomic_write(self._path, json.dumps(marker, indent=2) + "\n")
            except OSError as exc:
                print(f"warning: could not write {self._path} ({exc})", file=sys.stderr)


# --------------------------------------------------------------------------- #
# The measure and the pace rule
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Measure:
    """The use of the subscription: both windows in percent, and the day of the quota's week, 1 to 7."""

    five_hour: float
    week: float
    day: int

    @classmethod
    def of(cls, reading: launcher.Reading) -> _Measure:
        now = _now()
        day = (now - (reading.seven_day.resets_at - WEEK)) // timedelta(days=1) + 1
        five_hour = 0.0 if now >= reading.five_hour.resets_at else reading.five_hour.used
        return cls(five_hour, reading.seven_day.used, min(max(day, 1), 7))

    @property
    def pace(self) -> int:
        return min(SPENT, DAILY_PACE * self.day)

    @property
    def spares(self) -> bool:
        """The subscription needs sparing."""
        return self.week >= SPENT or self.week > self.pace or self.five_hour >= FIVE_HOUR_LIMIT

    def __str__(self) -> str:
        side = f"{'above' if self.week > self.pace else 'within'} the pace line of {self.pace} %"
        return (
            f"this week's use is {self.week:g} % on day {self.day} of 7, "
            f"{f'all of its quota, {side}' if self.week >= SPENT else side}, and "
            f"the 5-hour window is at {self.five_hour:g} % (limit {FIVE_HOUR_LIMIT} %)"
        )


# --------------------------------------------------------------------------- #
# The batch
# --------------------------------------------------------------------------- #


@dataclass
class _Job:
    agent: str
    effort: str | None
    prompt: Path
    report: Path
    auth: str | None = None
    fell_back: bool = False  # run again on the subscription, the credits having refused it
    error: str | None = "the run did not end"


@dataclass(frozen=True)
class _End:
    """How one attempt ended: a ``report``, an ``error``, or the credits ``refused`` (why)."""

    report: str | None = None
    error: str | None = None
    refused: str | None = None


class _Batch:
    def __init__(
        self, work: Path, main: Path, common: Path, jobs: list[_Job], command: str | None, limit_reached: bool
    ) -> None:
        self._deadline = time.monotonic() + DEADLINE_S
        self._work = work
        self._main = main
        self._marker = _Marker(common)
        self._jobs = jobs
        self._command = command
        self._limit_reached = limit_reached
        self._processes = _Processes()
        self._settings: Path | None = None
        self._why = ""
        self._refusals: list[str] = []

    def run(self) -> dict[str, Any]:
        """Choose the account, run the jobs when it is the credits; the answer of the script."""
        if self._command is not None:
            launcher.deny_key_command(self._command, self._work, self._main)
        for job in self._jobs:
            job.report.parent.mkdir(parents=True, exist_ok=True)
            job.report.unlink(missing_ok=True)
        if not self._choose():
            agents = [job.agent for job in self._jobs]
            return {"spawn": agents, "runs": [], "message": f"Reviewers on the subscription{self._why}."}
        try:
            settings = self._write_settings()
        except OSError as exc:
            for job in self._jobs:
                job.error = f"the settings of the runs on the credits could not be written ({exc})"
        else:
            workers = [threading.Thread(target=self._work_on, args=(job, settings), daemon=True) for job in self._jobs]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()
        return {"spawn": [], "runs": [self._said(job) for job in self._jobs], "message": self._message()}

    def close(self) -> None:
        """End every process of the call and remove the keyed runs' settings file."""
        self._processes.close()
        if self._settings is not None:
            self._settings.unlink(missing_ok=True)

    # -- the account ---------------------------------------------------------

    def _choose(self) -> bool:
        """Whether the reviewers run on the credits; :attr:`_why` says it to the user."""
        if self._command is None:
            return False
        until = self._marker.resting_until()
        if until is not None:
            self._why = f": the API credits were refused and rest until {_clock(until)}"
            return False
        measure = "refused" if self._limit_reached else self._usage() or self._probe()
        if measure == "refused":
            self._why = ": the subscription has reached its limit"
            return True
        if measure is None:
            self._why = ": the subscription's quota could not be read, so the credits come first"
            return True
        assert isinstance(measure, _Measure)
        self._why = f": {measure}"
        return measure.spares

    def _usage(self) -> _Measure | None:
        found = launcher.read_usage(launcher.quota_output(launcher.usage_argv(), USAGE_TIMEOUT_S))
        return None if found is None else _Measure(*found)

    def _probe(self) -> _Measure | str | None:
        measure: _Measure | None = None
        for line in launcher.quota_output(launcher.probe_argv(), PROBE_TIMEOUT_S).splitlines():
            event = launcher.read_event(line)
            if event.reading is not None:
                measure = _Measure.of(event.reading)
            if event.limit_reached or (event.result is not None and event.result.api_error_status == LIMIT_STATUS):
                return "refused"
        return measure

    def _write_settings(self) -> str:
        """Write the settings of the runs on the credits, the user's only, outside the repository; their path."""
        assert self._command is not None
        handle, name = tempfile.mkstemp(prefix="sph-reviewer-", suffix=".json")  # mode 0600
        self._settings = Path(name)
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(launcher.keyed_run_settings(self._command), file)
        return name

    # -- a run ---------------------------------------------------------------

    def _work_on(self, job: _Job, settings: str) -> None:
        try:
            end = self._attempt(job, settings)
            if end.refused is not None and time.monotonic() < self._deadline:
                job.fell_back = True
                end = self._attempt(job, None)
            if end.report is not None:
                job.report.write_text(end.report, encoding="utf-8")
            job.error = end.error if end.refused is None else f"the API credits were refused ({end.refused})"
        except Exception as exc:  # noqa: BLE001 — one run never takes the others with it
            job.error = f"the run failed: {type(exc).__name__}"

    def _attempt(self, job: _Job, settings: str | None) -> _End:
        """One process for ``job``: on the credits with their ``settings`` file, else on the subscription."""
        job.auth = None
        argv = launcher.reviewer_argv(job.agent, job.effort, settings)
        try:
            with self._processes.started(argv, self._work, job.prompt) as process:
                return self._follow(process, job, keyed=settings is not None)
        except OSError as exc:
            return _End(error=f"claude could not be run ({exc})")

    def _follow(self, process: _Process, job: _Job, keyed: bool) -> _End:
        first_answer = time.monotonic() + FIRST_ANSWER_S if keyed else None
        while (now := time.monotonic()) < self._deadline:
            until = self._deadline if first_answer is None else min(self._deadline, first_answer)
            try:
                line = process.line(until - now)
            except queue.Empty:
                if time.monotonic() < self._deadline:
                    return self._refused("stalled")
                break
            if line is None:
                return _End(error=f"the run ended without a report (exit {process.end(EXIT_S)})")
            event = launcher.read_event(line)
            if event.answered:
                first_answer = None
            if event.key_source is not None:
                job.auth = launcher.KEY_SOURCES.get(event.key_source, event.key_source)
            if keyed and event.retry_status in REFUSED_STATUS:
                return self._refused(str(event.retry_status))
            if event.result is not None:
                process.end(EXIT_S)
                return self._ended(event.result, keyed)
        return _End(error=f"stopped: still going {DEADLINE_S // 60} minutes after the start of the call")

    def _ended(self, result: launcher.RunResult, keyed: bool) -> _End:
        if keyed and result.is_error and result.api_error_status is not None:
            return self._refused(str(result.api_error_status))
        if result.is_error:
            return _End(error=result.text.strip() or "the run failed and gave no reason")
        if not result.text.strip():
            return _End(error="the run gave an empty report")
        return _End(report=result.text)

    def _refused(self, reason: str) -> _End:
        self._marker.refuse(reason)
        self._refusals.append(reason)
        return _End(refused=reason)

    # -- the answer ----------------------------------------------------------

    def _said(self, job: _Job) -> dict[str, Any]:
        ok = job.error is None
        return {
            "agent": job.agent,
            "ok": ok,
            "report_file": job.report.relative_to(self._work).as_posix() if ok else None,
            "auth": job.auth,
            "fell_back": job.fell_back,
            "error": job.error,
        }

    def _message(self) -> str:
        said = [f"Reviewers on the API credits{self._why}."]
        if self._refusals and self._marker.retry_after is not None:
            why = ", ".join(
                "no answer in 2 minutes" if reason == "stalled" else f"error {reason}"
                for reason in dict.fromkeys(self._refusals)
            )
            again = [job.agent for job in self._jobs if job.fell_back]
            then = f"; run again on the subscription: {', '.join(again)}" if again else ""
            said.append(
                f"The API credits were refused ({why}) and rest until {_clock(self._marker.retry_after)}{then}."
            )
        # A key of the environment comes before the setting and before the subscription, and Claude Code says nothing.
        others = {job.auth for job in self._jobs} - {None, *launcher.KEY_SOURCES.values()}
        for other in sorted(filter(None, others)):
            paid = ", ".join(job.agent for job in self._jobs if job.auth == other)
            said.append(f"Paid by {other}, which Claude Code takes before your setting: {paid}.")
        return " ".join(said)


def _clock(moment: datetime) -> str:
    return moment.astimezone().strftime("%H:%M")


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise task_names.stop_with("bad arguments", message)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(
        description="Choose the account of the reviewers, and run them when it is the person's API credits."
    )
    parser.add_argument("--issue", type=int, required=True, help="the task's issue number")
    parser.add_argument(
        "--limit-reached",
        action="store_true",
        help="a sub-agent was stopped by a limit of the subscription: take the credits, with no measure",
    )
    parser.add_argument(
        "--run",
        nargs=2,
        action="append",
        required=True,
        metavar=("AGENT", "PROMPT_FILE"),
        help="a reviewer and the file that holds its prompt; once per reviewer",
    )
    return parser.parse_args(argv)


def _jobs(runs: list[list[str]], work: Path, reports: Path) -> list[_Job]:
    """The jobs, every argument checked; :class:`ValueError` says what is wrong."""
    jobs: list[_Job] = []
    for agent, given in runs:
        try:
            effort = models.effort_for(models.resolve(None, agent))
        except models.ModelPolicyError:
            raise ValueError(f"{agent}: no agent of the harness has this name") from None
        rendered = work / ".claude" / "agents" / f"{agent}.md"
        if not rendered.is_file():
            raise ValueError(f"{agent}: not rendered, {rendered} is missing")
        if agent in (job.agent for job in jobs):
            raise ValueError(f"{agent}: given twice")
        prompt = Path(os.path.abspath(given))
        try:
            prompt.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"{agent}: its prompt file cannot be read: {given} ({exc})") from None
        jobs.append(_Job(agent, effort, prompt, reports / f"{agent}.md"))
    return jobs


def _interrupted(number: int, _frame: object) -> NoReturn:
    raise SystemExit(128 + number)


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    names = task_names.require_names()
    work = utils.get_repo_root()
    main_checkout = project_settings.main_checkout_of(work)
    common = project_settings.git_common_dir(work)
    assert main_checkout is not None and common is not None  # require_names found the repository
    try:
        command = project_settings.reviewer_api_key_helper(main_checkout)
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    try:
        jobs = _jobs(args.run, work, work / names.review_dir(args.issue) / "reports")
    except ValueError as exc:
        raise task_names.stop_with("bad arguments", str(exc)) from None
    batch = _Batch(work, main_checkout, common, jobs, command, args.limit_reached)
    signals = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
    before = {number: signal.signal(number, _interrupted) for number in signals}
    try:
        answer = batch.run()
    finally:
        for number in signals:  # a second signal does not stop the cleaning
            signal.signal(number, signal.SIG_IGN)
        batch.close()
        for number, handler in before.items():
            signal.signal(number, handler)
    utils.output_json(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
