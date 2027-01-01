#!/usr/bin/env python3
"""Run the reviewers of a phase, on the account that its rule chooses: a whole code-review round, or those given.

Usage, from the task's worktree:
    SPHarness/sph SPHarness/scripts/run_reviewers.py --issue <N> --round [--without <agent> …] [<flags of start-round>]
    SPHarness/sph SPHarness/scripts/run_reviewers.py --issue <N> [--limit-reached] --run <agent> <prompt file> [--run …]

It works in silence for up to 45 minutes, so the caller runs it in the
background: it is woken once, by its end. On the error output, one line for
each reviewer that starts or ends.

**A process.** Several reviewers are the sub-agents of one ``claude -p``
process, whose agent, the helper ``sph-review-runner``, starts them all and
merges their findings. One that runs alone, the finding verifier included, is
a process of its own. What a reviewer reports is read word for word in the
events of the process and written to ``<review folder>/reports/<agent>.md``,
the review folder being the task's (``task_names.review_dir``). The processes
take the person's own permission mode; what would wait for an approval is
refused.

**--round** runs a whole code-review round with the review ledger
(``review_ledger.py``): it starts one, runs its reviewers, consolidates their
findings, runs the finding verifier and records its answer. When a round is
open on the same head, it goes on with it instead: only the reviewers with no
report run, less those of ``--without``, and a flag of ``start-round`` starts
the round again. Each step that fails is done once more; a verifier that gives
no answer the ledger takes leaves the round recorded unverified. It prints one
JSON object:

- the round is recorded, exit 0: the answer of ``add``, and ``message``, one
  line for the user on the account. When they say something, ``reason`` and
  ``discarded`` (``start-round``), ``missing`` and ``invalid``
  (``consolidate``), and ``denied``, the actions refused to the agents (as ``run_phase.py`` gives them);
- it is not, exit 1: ``error``, ``message`` and ``hint``. ``failed`` lists the
  reviewers that gave no report, each with its ``error``; ``limit`` is true
  when the account refuses and there is no other one to go on with. The round
  is left open. What ``start-round`` refuses, or has nothing to do for, is its
  own answer.

**--run** runs the reviewers given and prints ``runs``, in the order of the
arguments, each with its ``agent``, ``ok``, ``report_file``, ``auth``,
``fell_back`` and ``error``; ``message``; ``denied``; and ``spawn``, always
empty. ``limit`` is there, true, as above. A reviewer that fails has been run
twice. When its prompt file was written again while it ran, the review was
opened again: its report is not kept, and it is not run again.

**The account.** With no ``reviewer_api_key_helper`` in the person's local
settings (``project_settings.py``), the subscription. With it, the credits
only when the subscription needs sparing, by the rule of ``quota.py``. When
its quota cannot be read, the credits come first. It is chosen before the
reviewers and again before the finding verifier. When the account refuses on
the way, what is left runs on the other one: refused credits (``quota.py``,
``refusal``) rest for an hour, by a marker in the git common directory, which
the checkouts share; the limit of the subscription takes the credits, unless
they rest. ``--limit-reached`` says that a reviewer was just stopped by a
limit, which the figures may not show (one model can have its own): the
credits are then taken with no measure.

**In a led phase** the reviewers follow the phase's account, with no measure. A
phase run as a process is told its account by its environment
(``run_phase.py``); a session that an orchestrator leads (``led_phase.py``) is
on the subscription. That account changes on the user's word only: when it
refuses, what is left does not run, and with ``--limit-reached`` nothing starts,
``runs`` is empty: the phase asks its orchestrator. What the reviewers of a
phase on the credits cost is added to its run (``api_mode.py``). A session that
the user leads, or took over, follows the rule above.

**The key.** This script never runs the command that prints it and never
sees the key: Claude Code runs the command itself, named by a settings file
outside the repository that only the processes on the credits are given, and
that is gone when the call ends. Each call denies that command to the
agents.

Exit codes: those of ``--round`` above; 0 when every run was attempted,
whatever its ``ok``; 2, with ``{"error", "detail"}`` and nothing started, on
bad arguments or settings, or when the helper is not rendered; 2 also, in the
middle of a round, when the ledger is corrupt or fails unexpectedly: its own
answer, the round left as it is.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, NoReturn

import api_mode  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import led_phase  # type: ignore[import-not-found]
import models  # type: ignore[import-not-found]
import processes  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import quota  # type: ignore[import-not-found]
import review_ledger  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import claude_cli, pin  # type: ignore[import-not-found]
from review_loop import recording, rounds, store  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

# From the start of the call, the measures included: a process still going is stopped.
DEADLINE_S = 45 * 60
# How long a process may take to end once it has nothing more to say.
EXIT_S = 5
# How often a step that fails is done: a reviewer, the merge of the findings, the finding verifier.
TRIES = 2
REPLACED = "its prompt was replaced while it ran: the review was opened again, and this report is not of it"

HELPER = "sph-review-runner"
VERIFIER = recording.VERIFIER

# A report in the last words of a reviewer that handed none back: its heading, or that it found nothing.
_REPORT = re.compile(r"^[ \t]*No findings\b|^### .*\bfindings\b", re.MULTILINE | re.IGNORECASE)
# A fenced ``json`` block. A string in it holds no line break, so no line of it opens with the closing fence.
_BLOCK = re.compile(r"^[ \t]*```json[ \t]*\n(.*?)^[ \t]*```", re.MULTILINE | re.DOTALL)


# --------------------------------------------------------------------------- #
# The processes
# --------------------------------------------------------------------------- #


class _Process:
    """A ``claude`` process in its own group, its output read line by line by a thread."""

    def __init__(self, argv: list[str], cwd: Path, prompt: Path) -> None:
        with open(prompt, "rb") as stdin:
            self._popen = subprocess.Popen(
                argv,
                cwd=cwd,
                env={**os.environ, **claude_cli.REVIEWER_ENV},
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
        processes.signal_group(self._popen.pid, signal.SIGKILL)
        return self._popen.wait()


# --------------------------------------------------------------------------- #
# The reviewers
# --------------------------------------------------------------------------- #


@dataclass
class _Job:
    """A reviewer to run: ``error`` is ``None`` once its report is written; ``failures``, how often it ended without
    one."""

    agent: str
    prompt: Path
    report: Path
    error: str | None = "it did not run"
    failures: int = 0
    auth: str | None = None
    limited: bool = False  # its last run ended on a limit of the account, which no other one replaces
    fell_back: bool = False  # run again on the subscription, the credits having refused it
    asked: tuple[int, int] | None = None  # which file its prompt was when the run was asked, when that counts

    @property
    def replaced(self) -> bool:
        return self.asked is not None and _which_file(self.prompt) != self.asked


def _left(jobs: list[_Job]) -> list[_Job]:
    """Those of ``jobs`` that are still to run: they have no report, and their prompt is still the file given."""
    for job in jobs:
        if job.error is not None and job.replaced:
            job.error = REPLACED
    return [job for job in jobs if job.error not in (None, REPLACED)]


def _which_file(path: Path) -> tuple[int, int] | None:
    """What tells a file from another one written at the same place, its text the same or not."""
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_ino, found.st_mtime_ns


@dataclass(frozen=True)
class _End:
    """How a process ended: its last ``text``, or an ``error``; ``refused`` when its account wants no more of it."""

    text: str = ""
    error: str | None = None
    refused: bool = False


class _Reviewers:
    """The processes of the call, on the account chosen, and what is to be said of them."""

    def __init__(
        self, work: Path, main: Path, common: Path, folder: Path, command: str | None, limit_reached: bool
    ) -> None:
        self._folder = folder
        self._deadline = time.monotonic() + DEADLINE_S
        self._work = work
        self._main = main
        self._marker = quota.Marker(common)
        self._command = command
        self._limit_reached = limit_reached
        # With no key command there is no other account to ask for: a limit changes nothing to the usual rule.
        self.phase = None if limit_reached and command is None else _phase_account()
        if self.phase == api_mode.CREDITS and command is None:
            raise ValueError(
                "this phase is on the API credits and reviewer_api_key_helper is not in .sph/settings.local.json"
            )
        if command is not None:
            pin.deny_key_command(command, work, main)
        self._settings: Path | None = None
        self._process: _Process | None = None
        self._keyed: bool | None = None
        self._moved = False
        self._paid: dict[str, list[str]] = {}
        self._cost = 0.0
        self._said: list[str] = []
        self.denied: list[dict[str, Any]] = []
        self.limit = False

    @property
    def stopped(self) -> bool:
        """Nothing more runs in this call: its account refuses, or its time is over."""
        return self.limit or time.monotonic() >= self._deadline

    @property
    def message(self) -> str:
        # A key of the environment comes before the setting and before the subscription, and Claude Code says nothing.
        others = [
            f"Paid by {key}, which Claude Code takes before your setting: {', '.join(agents)}."
            for key, agents in sorted(self._paid.items())
            if key not in claude_cli.KEY_SOURCES.values()
        ]
        return " ".join([*self._said, *others])

    def close(self) -> None:
        """End the process that is there, remove the settings file, and count what was spent."""
        if self._process is not None:
            self._process.end()
        if self._settings is not None:
            self._settings.unlink(missing_ok=True)
        if self.phase == api_mode.CREDITS and self._cost:
            session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
            api_mode.add_reviewers(api_mode.Repository(self._main), session, self._cost)

    # -- the account ---------------------------------------------------------

    def choose(self, who: str) -> None:
        """Choose the account of ``who``, by its rule; say it, unless ``who`` follows on the same one."""
        before, self._moved = self._keyed, False
        if self.phase is not None:
            self._keyed = self.phase == api_mode.CREDITS
            why = ", the account of this phase"
        else:
            self._keyed, why = self._by_the_rule()
        if self._keyed != before:
            self._said.append(f"{who} on {_account(self._keyed)}{why}.")

    def _by_the_rule(self) -> tuple[bool, str]:
        """Whether the account is the credits, and why, for the user."""
        if self._command is None:
            return False, ""
        until = self._marker.resting_until()
        if until is not None:
            return False, f": the API credits were refused and rest until {_clock(until)}"
        use = quota.Use(refused=True) if self._limit_reached else quota.read()
        if use.refused:
            why = ": the subscription has reached its limit"
        elif use.measure is None:
            why = ": the subscription's quota could not be read, so the credits come first"
        else:
            why = f": {use.measure}"
        return use.spares is not False, why

    def _refuse(self, reason: str) -> _End:
        """The credits refuse; they rest, unless they are the account of a led phase, which only the user changes."""
        if self.phase is None:
            self._marker.refuse(reason)
        why = quota.NO_ANSWER if reason == "stalled" else f"error {reason}"
        return _End(error=f"the API credits were refused ({why})", refused=True)

    def _move(self, end: _End, left: list[_Job]) -> bool:
        """The account refused, as ``end`` says: go to the other one, when the call may, and say it."""
        if time.monotonic() >= self._deadline:
            return False
        said = f"{(end.error or '')[:1].upper()}{(end.error or '')[1:].rstrip('.')}"
        if self._keyed and self._marker.retry_after is not None:
            said += f" and rest until {_clock(self._marker.retry_after)}"
        if self.phase is not None:
            self._said.append(f"{said}. The account of this phase changes on the user's word only.")
        elif not self._other_account():
            self._said.append(f"{said}. There is no other account to go on with.")
        else:
            for job in left:
                job.fell_back = job.fell_back or bool(self._keyed)
            self._keyed, self._moved = not self._keyed, True
            what = f"run again on {_account(self._keyed)}: {', '.join(job.agent for job in left)}"
            self._said.append(f"{said}; {what if left else f'the merge goes on, on {_account(self._keyed)}'}.")
            return True
        self.limit = True
        return False

    def _other_account(self) -> bool:
        """Whether the call may go to the other account: once, never in a led phase, and to credits that do not rest."""
        if self.phase is not None or self._moved:
            return False
        return bool(self._keyed or (self._command and self._marker.resting_until() is None))

    def _keyed_settings(self) -> str:
        """The settings file of the processes on the credits, the user's only, outside the repository; its path."""
        if self._settings is None:
            assert self._command is not None
            handle, name = tempfile.mkstemp(prefix="sph-reviewer-", suffix=".json")  # mode 0600
            self._settings = Path(name)
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump({**claude_cli.REVIEWER_SETTINGS, **pin.keyed_run_settings(self._command)}, file)
        return str(self._settings)

    # -- what runs -----------------------------------------------------------

    def alone(self, job: _Job) -> None:
        """Run ``job`` as a process of its own, on the account chosen, and write its report."""
        end = self._run(job.agent, lambda: job.prompt, [job])
        text = end.text.strip()
        if text:
            self._save(job, end.text)
        else:
            job.error = end.error or "it gave an empty report"
            job.failures += 1
            _left([job])

    def under_the_helper(self, jobs: list[_Job], take: Callable[[str], str | None] | None, note: str | None) -> str:
        """Run those of ``jobs`` that have no report, under one helper; ``""``, or the error that is left.

        ``take`` is given the helper's answer, once every reviewer has its
        report, and returns what is wrong with it. ``note`` is what the
        helper is told beside, such as the error of an earlier answer.
        """
        error, told = "", note
        for _ in range(TRIES):
            end = self._run(HELPER, partial(self._helper_prompt, jobs, take is not None, told), jobs, take is not None)
            left = _left(jobs)
            if end.error is not None:
                error = f"{HELPER} failed: {end.error}"
                for job in left:
                    if not job.failures:
                        job.error = end.error if self.stopped else error
            elif not left:
                error = (take(end.text) if take is not None else None) or ""
                told = "\n\n".join(filter(None, [note, f"Your earlier answer was refused: {error}"]))
                if not error:
                    return ""
            else:
                error = f"no report from {', '.join(job.agent for job in left)}"
            # One that ended twice without a report has had its second chance under the helper.
            if self.stopped or (left and all(job.failures >= TRIES for job in left)):
                break
            if take is None and not left:
                return ""
        return error

    def _helper_prompt(self, jobs: list[_Job], merge: bool, note: str | None) -> Path:
        """Write the prompt of the helper: each reviewer, to start or its report there, and whether to merge."""
        lines = ["The reviewers, in their order:", ""]
        for job in jobs:
            if job.error == REPLACED:
                continue
            todo = f"its report is there: `{job.report}`" if job.error is None else f"start it: `{job.prompt}`"
            lines.append(f"- `{job.agent}` — {todo}")
        lines += ["", f"Merge the findings: {'yes' if merge else 'no'}.", *(["", note] if note else [])]
        path = store.prompt_file(self._folder, HELPER)
        utils.atomic_write(path, "\n".join(lines) + "\n")
        return path

    def _run(self, agent: str, prompt: Callable[[], Path], jobs: list[_Job], merge: bool = False) -> _End:
        """A process of ``agent`` for ``jobs``, with the prompt that ``prompt`` gives; again on the other account when
        the one chosen refuses and something is left to do: a report, or to ``merge`` them."""
        while True:
            end = self._attempt(agent, prompt(), jobs)
            left = _left(jobs)
            if not end.refused or not (left or merge) or not self._move(end, left):
                return end

    def _attempt(self, agent: str, prompt: Path, jobs: list[_Job]) -> _End:
        try:
            settings = self._keyed_settings() if self._keyed else None
        except OSError as exc:
            return _End(error=f"the settings of the runs on the credits could not be written ({exc})")
        effort = models.effort_for(models.resolve(None, agent))
        try:
            self._process = _Process(claude_cli.reviewer_argv(agent, effort, settings), self._work, prompt)
        except OSError as exc:
            return _End(error=f"claude could not be run ({exc})")
        started = _left(jobs)
        for job in started:
            job.limited = False
        try:
            end = self._follow(self._process, started)
        finally:
            self._process.end()
        stopped = next((job for job in started if job.limited and job.error is not None), None)
        return end if end.refused or stopped is None else self._limit(stopped.error)

    # -- the events ----------------------------------------------------------

    def _follow(self, process: _Process, jobs: list[_Job]) -> _End:
        """Read the events of ``process`` to its end, and what they say of ``jobs``, its sub-agents or itself."""
        limited = False  # Paid extra usage goes on past the subscription's limit: it counts once something ends on it.
        calls: dict[str, _Job] = {}
        first_answer = time.monotonic() + quota.FIRST_ANSWER_S if self._keyed else None
        while (now := time.monotonic()) < self._deadline:
            until = self._deadline if first_answer is None else min(self._deadline, first_answer)
            try:
                line = process.line(until - now)
            except queue.Empty:
                if time.monotonic() < self._deadline:
                    return self._refuse("stalled")
                break
            if line is None:
                return _End(error=f"the run ended without a report (exit {process.end(EXIT_S)})")
            event = claude_cli.read_event(line)
            if event.answered:
                first_answer = None
            if event.key_source is not None:
                self._pays(claude_cli.KEY_SOURCES.get(event.key_source, event.key_source), jobs)
            why = quota.refusal(event.retry_status, ended=False) if self._keyed else None
            if why is not None:
                return self._refuse(why)
            limited = limited or (event.limit_reached and not self._keyed)
            for said in event.subagents:
                refused = self._hear(said, calls, jobs, limited)
                if refused is not None:
                    return refused
            if event.result is not None:
                process.end(EXIT_S)
                return self._ended(event.result, limited)
        return _End(error=f"stopped: still going {DEADLINE_S // 60} minutes after the start of the call")

    def _pays(self, auth: str, jobs: list[_Job]) -> None:
        for job in jobs:
            job.auth = auth
        paid = self._paid.setdefault(auth, [])
        paid += [job.agent for job in jobs if job.agent not in paid]

    def _hear(
        self, said: claude_cli.SubagentEvent, calls: dict[str, _Job], jobs: list[_Job], limited: bool
    ) -> _End | None:
        """What an event says of a sub-agent: its report is written as it comes. The end of the process, when the
        account refuses the sub-agent; a limit, which may be of one model, leaves the others finish when there is no
        other account to run them on."""
        if said.started is not None:
            job = next((job for job in jobs if job.agent == said.started and job.error is not None), None)
            if job is not None:
                calls[said.call] = job
                _tell(f"{job.agent} started")
            return None
        job = calls.get(said.call)
        if job is None:
            return None
        report = said.report
        if report is None and said.text is not None and job.error is not None and _REPORT.search(said.text):
            report = said.text
        if report is not None and report.strip():
            self._save(job, report)
        why = quota.refusal(said.status, said.error or "", ended=said.ended) if self._keyed else None
        if why is not None and said.status != quota.LIMIT_STATUS:
            return self._refuse(why)
        if not said.ended:
            return None
        at_limit = said.status == quota.LIMIT_STATUS or (limited and said.error is not None)
        if at_limit and self._other_account():
            return self._limit(said.error)
        if job.error not in (None, REPLACED):
            job.limited = at_limit
            job.failures += 1
            job.error = said.error or "it ended without a report"
        _tell(f"{job.agent} ended: {job.error or 'its report is there'}")
        return None

    def _limit(self, error: str | None) -> _End:
        """The end of a process one of whose sub-agents met a limit of the account."""
        why = quota.refusal(quota.LIMIT_STATUS, error or "", ended=True) if self._keyed else None
        return _End(error=error, refused=True) if why is None else self._refuse(why)

    def _save(self, job: _Job, report: str) -> None:
        if job.replaced:
            job.error = REPLACED
            return
        utils.atomic_write(job.report, report)
        job.error = None

    def _ended(self, result: claude_cli.RunResult, limited: bool) -> _End:
        self._cost += result.cost or 0
        for each in result.denials:
            if each not in self.denied:
                self.denied.append(each)
        if not result.is_error:
            return _End(text=result.text)
        why = quota.refusal(result.api_error_status, result.text, ended=True) if self._keyed else None
        if why is not None:
            return self._refuse(why)
        error = result.text.strip() or "the run failed and gave no reason"
        return _End(error=error, refused=limited or result.api_error_status == quota.LIMIT_STATUS)


def _account(keyed: bool | None) -> str:
    return str(api_mode.ACCOUNT_WORDS[api_mode.CREDITS if keyed else api_mode.SUBSCRIPTION])


def _phase_account() -> str | None:
    """The account of the led phase that this call runs in, ``None`` outside one."""
    told = os.environ.get(api_mode.ACCOUNT_ENV)
    if told in api_mode.ACCOUNTS:
        return told
    return api_mode.SUBSCRIPTION if led_phase.led_by_the_orchestrator() else None


def _clock(moment: datetime) -> str:
    return moment.astimezone().strftime("%H:%M")


def _tell(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------- #
# The reviewers given
# --------------------------------------------------------------------------- #


def _given(reviewers: _Reviewers, jobs: list[_Job], work: Path, limit_reached: bool) -> dict[str, Any]:
    """The answer of ``--run``: the ``jobs`` run, one alone as a process, several under a helper."""
    if limit_reached and reviewers.phase is not None:
        name = api_mode.ACCOUNT_WORDS[reviewers.phase]
        said = f"{name[0].upper()}{name[1:]}, this phase's account, reached a limit: no reviewer was started."
        return {"spawn": [], "runs": [], "message": said, "denied": [], "limit": True}
    for job in jobs:
        job.report.unlink(missing_ok=True)
    reviewers.choose("Reviewers")
    if len(jobs) > 1:
        reviewers.under_the_helper(jobs, None, None)
    else:
        for _ in range(TRIES):
            _tell(f"{jobs[0].agent} started")
            reviewers.alone(jobs[0])
            _tell(f"{jobs[0].agent} ended: {jobs[0].error or 'its report is there'}")
            if jobs[0].error in (None, REPLACED) or reviewers.stopped:
                break
    runs = [
        {
            "agent": job.agent,
            "ok": job.error is None,
            "report_file": job.report.relative_to(work).as_posix() if job.error is None else None,
            "auth": job.auth,
            "fell_back": job.fell_back,
            "error": job.error,
        }
        for job in jobs
    ]
    limit = {"limit": True} if reviewers.limit else {}
    return {"spawn": [], "runs": runs, "message": reviewers.message, "denied": reviewers.denied, **limit}


# --------------------------------------------------------------------------- #
# A code-review round
# --------------------------------------------------------------------------- #


class _LeftOpen(Exception):
    """The round is not recorded, and stays open; ``said`` is what the answer adds."""

    def __init__(self, error: str, hint: str, **said: Any) -> None:
        super().__init__(error)
        self.answer = {"error": error, "hint": hint, **{key: value for key, value in said.items() if value}}


class _Refused(Exception):
    """An answer of the review ledger that ends the call, printed as it is."""

    def __init__(self, code: int, answer: dict[str, Any]) -> None:
        super().__init__(answer.get("error"))
        self.code, self.answer = code, answer


class _Round:
    """One code-review round, from its start or from where it was left, to its record in the ledger."""

    def __init__(self, reviewers: _Reviewers, work: Path, issue: int, folder: Path, protected: frozenset[str]) -> None:
        self._reviewers = reviewers
        self._protected = protected
        self._work = work
        self._issue = issue
        self._folder = folder
        self._without: list[str] = []
        self._said: dict[str, Any] = {}

    def run(self, flags: list[str], without: list[str]) -> tuple[int, dict[str, Any]]:
        try:
            out = self._recorded(flags, without)
        except _LeftOpen as left:
            return 1, left.answer | self._besides()
        except _Refused as refused:
            return refused.code, refused.answer
        return 0, out | self._besides()

    def _besides(self) -> dict[str, Any]:
        """What the answer says beside the ledger's own: the account, and what there is to tell."""
        said = {**self._said, "denied": self._reviewers.denied}
        return {"message": self._reviewers.message, **{key: value for key, value in said.items() if value}}

    def _recorded(self, flags: list[str], without: list[str]) -> dict[str, Any]:
        rnd = None if flags else rounds.open_round(self._work, self._issue)
        if rnd is None:
            rnd = self._ledger("start-round", *flags)
            if rnd["status"] != "new":
                raise _Refused(1, rnd)
            self._keep(rnd, "reason", "discarded")
        self._without = [agent for agent in rnd["roster"] if agent in without and not self._has_report(agent)]
        jobs = [self._job(agent) for agent in rnd["roster"] if agent not in self._without]
        verifier = self._job(VERIFIER)
        if rnd.get("consolidated") is None or not verifier.prompt.is_file() or any(job.error for job in jobs):
            self._consolidate(jobs)
        self._reviewers.choose("The finding verifier")
        return self._verify(verifier, jobs)

    def _job(self, agent: str) -> _Job:
        prompt, report = (file(self._folder, agent) for file in (store.prompt_file, store.report_file))
        job = _Job(agent, prompt, report)
        if agent != VERIFIER and self._has_report(agent):
            job.error = None
        return job

    def _has_report(self, agent: str) -> bool:
        return bool(store.report_file(self._folder, agent).is_file())

    # -- the steps -----------------------------------------------------------

    def _consolidate(self, jobs: list[_Job]) -> None:
        """Give the ledger the merged findings of ``jobs``; none runs in a round that only checks the last fixes."""
        if not jobs:
            self._keep(self._go_on("consolidate", given="[]"), "missing", "invalid")
            return
        self._reviewers.choose("Reviewers")
        error = self._merged(jobs, None)
        if error:
            raise self._left_open(jobs, error)

    def _merged(self, jobs: list[_Job], note: str | None) -> str:
        """Run what is left of ``jobs`` and consolidate what the helper merged; ``""``, or the error."""

        def take(text: str) -> str | None:
            block = _block(text)
            if block is None:
                return "it holds no fenced json block"
            code, out = self._answer("consolidate", given=block)
            if code == 0:
                self._keep(out, "missing", "invalid")
                return None
            if code != 1:
                raise _Refused(code, out)
            if out.get("valid"):
                raise self._failed(out)
            return _words(out)

        return self._reviewers.under_the_helper(jobs, take, note)

    def _left_open(self, jobs: list[_Job], error: str) -> _LeftOpen:
        """Why the round is not recorded: the account refuses, the time is over, a reviewer failed, or ``error``."""
        if self._reviewers.limit:
            error = "the account of the reviewers refuses, and there is no other one to go on with"
            return _LeftOpen(error, self._resume(), limit=True)
        failed = [{"agent": job.agent, "error": job.error} for job in jobs if job.error is not None]
        if self._reviewers.stopped:
            return _LeftOpen(
                f"the round was stopped {DEADLINE_S // 60} minutes after its start", self._resume(), failed=failed
            )
        if not failed:
            return _LeftOpen(f"the findings could not be merged: {error}", self._resume())
        return _LeftOpen(
            f"no report from {', '.join(each['agent'] for each in failed)}, after {TRIES} tries",
            f"{self._resume()}; add --without <agent> for each one to go on without",
            failed=failed,
        )

    def _resume(self) -> str:
        """How to go on with the round: its flags are kept in it, and starting it with one again would discard it."""
        without = "".join(f" --without {agent}" for agent in self._without)
        command = f"SPHarness/sph SPHarness/scripts/run_reviewers.py --issue {self._issue} --round{without}"
        return f"the round is left open: run `{command}`, with no other flag, it goes on from there"

    def _failed(self, out: dict[str, Any]) -> _LeftOpen:
        """The ledger could not do its work, for a reason that no agent's answer explains."""
        told = {key: value for key, value in out.items() if key not in ("error", "hint", "valid")}
        return _LeftOpen(out["error"], "; then ".join(filter(None, [out.get("hint"), self._resume()])), **told)

    def _verify(self, verifier: _Job, jobs: list[_Job]) -> dict[str, Any]:
        """Run the finding verifier and record its answer; once more when it is not one, else record unverified."""
        for last in (False, True):
            prompt = verifier.prompt.read_text(encoding="utf-8")
            _tell(f"{VERIFIER} started")
            verifier.error = "it did not run"
            self._reviewers.alone(verifier)
            _tell(f"{VERIFIER} ended: {verifier.error or 'its answer is there'}")
            if verifier.error is not None:
                if self._reviewers.stopped:
                    raise self._left_open([], "")
                continue
            text = verifier.report.read_text(encoding="utf-8")
            block = _block(text)
            if block is not None:
                code, out = self._answer("add", given=block)
                if code == 0:
                    self._said.pop("dropped", None)
                    return out
                if code != 1:
                    raise _Refused(code, out)
            else:
                out = {"error": "it holds no fenced json block"}
            dropped = out.get("dropped")
            if dropped:
                self._said["dropped"] = dropped  # until an answer is recorded: the user hears of what may be lost
            if last:
                break
            if dropped and jobs:
                left_out = "\n".join(f"- {each}" for each in dropped)
                note = f"The finding verifier says that your merge left out these findings. Hold them:\n\n{left_out}"
                if self._merged(jobs, note):
                    if self._reviewers.stopped:
                        raise self._left_open(jobs, "")
                    break
            else:
                utils.atomic_write(
                    verifier.prompt,
                    f"{prompt}\nYou answered this round already. Your earlier answer:\n\n{text}\n\n"
                    f"It was refused: {_words(out)}\n\nAnswer again, with the corrected block.\n",
                )
        return self._go_on("add", "--fallback")

    # -- the ledger ----------------------------------------------------------

    def _answer(self, command: str, *options: str, given: str = "") -> tuple[int, dict[str, Any]]:
        argv = [command, "--issue", str(self._issue), *options]
        code, out = review_ledger.answer(argv, self._protected, lambda: given)
        return code, out

    def _ledger(self, command: str, *options: str, given: str = "") -> dict[str, Any]:
        """The answer of one command of the ledger; its refusal ends the call."""
        code, out = self._answer(command, *options, given=given)
        if code != 0:
            raise _Refused(code, out)
        return out

    def _go_on(self, command: str, *options: str, given: str = "") -> dict[str, Any]:
        """The same once the round is started: a refusal leaves it open."""
        try:
            return self._ledger(command, *options, given=given)
        except _Refused as refused:
            if refused.code != 1:
                raise
            raise self._failed(refused.answer) from None

    def _keep(self, out: dict[str, Any], *keys: str) -> None:
        self._said |= {key: out.get(key) for key in keys}


def _block(text: str) -> str | None:
    """The last fenced ``json`` block of ``text``."""
    found = _BLOCK.findall(text)
    return found[-1] if found else None


def _words(refusal: dict[str, Any]) -> str:
    """A refusal of the ledger, for the agent whose answer it refuses."""
    return json.dumps({key: value for key, value in refusal.items() if key != "hint"}, ensure_ascii=False)


@contextlib.contextmanager
def _one_at_a_time(folder: Path) -> Iterator[bool]:
    """Whether this call is the only one that runs a round in ``folder``, until its end."""
    with open(folder / "round.lock", "a", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise task_names.stop_with("bad arguments", message)


def _parse(argv: list[str] | None) -> tuple[argparse.Namespace, list[str]]:
    """The arguments, and those of them that are flags of ``start-round``."""
    parser = _Parser(description="Run the reviewers of a phase, on the account that its rule chooses.")
    parser.add_argument("--issue", type=int, required=True, help="the task's issue number")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--round", action="store_true", help="run a whole code-review round, or go on with the open one")
    what.add_argument(
        "--run",
        nargs=2,
        action="append",
        metavar=("AGENT", "PROMPT_FILE"),
        help="a reviewer and the file that holds its prompt; once per reviewer",
    )
    parser.add_argument(
        "--limit-reached",
        action="store_true",
        help="with --run: a reviewer was stopped by a limit of the subscription: take the credits, with no measure",
    )
    parser.add_argument(
        "--without",
        action="append",
        default=[],
        metavar="AGENT",
        help="with --round: go on without the report of this reviewer; once per reviewer",
    )
    flags = [
        parser.add_argument(flag, action="store_true", help="with --round: the flag of review_ledger.py start-round")
        for flag in ("--force-full", "--fixed-no-commit")
    ]
    args = parser.parse_args(argv)
    given = [flag.option_strings[0] for flag in flags if getattr(args, flag.dest)]
    if args.round and args.limit_reached:
        parser.error("--limit-reached goes with --run")
    if not args.round and (given or args.without):
        parser.error(f"{' and '.join([*given, *(['--without'] if args.without else [])])} goes with --round")
    for agent in args.without:
        if agent not in models.STEMS:
            parser.error(f"--without {agent}: no agent of the harness has this name")
    return args, given


def _jobs(runs: list[list[str]], work: Path, folder: Path) -> list[_Job]:
    """The jobs, every argument checked; :class:`ValueError` says what is wrong."""
    jobs: list[_Job] = []
    for agent, given in runs:
        if agent not in models.STEMS:
            raise ValueError(f"{agent}: no agent of the harness has this name")
        _rendered(work, agent)
        if agent in (job.agent for job in jobs):
            raise ValueError(f"{agent}: given twice")
        prompt = Path(os.path.abspath(given))
        try:
            prompt.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"{agent}: its prompt file cannot be read: {given} ({exc})") from None
        jobs.append(_Job(agent, prompt, store.report_file(folder, agent), asked=_which_file(prompt)))
    return jobs


def _rendered(work: Path, agent: str) -> None:
    path = work / ".claude" / "agents" / f"{agent}.md"
    if not path.is_file():
        raise ValueError(
            f"{agent}: not rendered, {path} is missing: run SPHarness/sph SPHarness/scripts/render_agents.py, then this again"
        )


def _interrupted(number: int, _frame: object) -> NoReturn:
    raise SystemExit(128 + number)


@contextlib.contextmanager
def _ending(reviewers: _Reviewers) -> Iterator[None]:
    """Whatever ends the call, a signal included, leaves no process and no settings file behind."""
    signals = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
    before = {number: signal.signal(number, _interrupted) for number in signals}
    try:
        yield
    finally:
        for number in signals:  # a second signal does not stop the cleaning
            signal.signal(number, signal.SIG_IGN)
        reviewers.close()
        for number, handler in before.items():
            signal.signal(number, handler)


def main(argv: list[str] | None = None) -> int:
    args, flags = _parse(argv)
    names = task_names.require_names()
    work = utils.get_repo_root()
    main_checkout = project_settings.main_checkout_of(work)
    common = project_settings.git_common_dir(work)
    assert main_checkout is not None and common is not None  # require_names found the repository
    protected = task_base.protected(task_base.require_setting(main_checkout, names))
    jobs: list[_Job] = []
    folder = store.review_folder(work, args.issue)
    try:
        if args.round or len(args.run) > 1:
            _rendered(work, HELPER)
        if args.round:
            _rendered(work, VERIFIER)
        else:
            jobs = _jobs(args.run, work, folder)
    except ValueError as exc:
        raise task_names.stop_with("bad arguments", str(exc)) from None
    try:
        command = project_settings.reviewer_api_key_helper(main_checkout)
        reviewers = _Reviewers(work, main_checkout, common, folder, command, args.limit_reached)
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    except ValueError as exc:
        raise task_names.stop_with("bad project settings", str(exc)) from None
    with _ending(reviewers):
        if not args.round:
            code, answer = 0, _given(reviewers, jobs, work, args.limit_reached)
        else:
            with _one_at_a_time(folder) as alone:
                if alone:
                    code, answer = _Round(reviewers, work, args.issue, folder, protected).run(flags, args.without)
                else:
                    hint = (
                        "wait for its end: it wakes the session that started it. A session that did not, such as one "
                        "that was resumed, is not woken: run `sleep 300` in the background, then this command again"
                    )
                    code, answer = 1, {"error": "a review round of this task is already running", "hint": hint}
    utils.output_json(answer)
    return code


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
