#!/usr/bin/env python3
"""Run a phase of a task as a ``claude -p`` process: start it, answer it, wait for it, or turn it into a session.

The way an orchestrator leads the phases of an epic when the setting
``epic_phases`` is ``"processes"``, and any phase that it starts in API mode
(``SPHarness/docs/led-phase.md``, "Leading a phase" and "API mode and quota
mode"). The phase is prepared first, as for a session: ``setup_task.py
--no-launch``, or ``next_step.py`` without ``--launch``.

Usage, from the main checkout or any checkout of the repository::

    python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --start <phase> [--model <id>] [--account <account>]
    python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --resume <session id> [--allow <rule>]… [--account <account>]
    python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --wait <session id>
    python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --take-over <session id>

- ``--start`` runs the phase's agent (``<phase>`` bare or with its ``/``) in
  the worktree as ``claude -p``, its message ``[orchestrator]``, a blank
  line, then ``Start the <phase> phase.``. The run keeps its conversation and
  loads the MCP servers of a session of the phase. It runs in auto mode, every
  permission prompt refused; when Claude Code does not run it in auto mode
  (its first event names another mode, or it ends before that event), that
  first process is stopped before any tool call and the run starts again,
  once, with file edits allowed (``acceptEdits``). The process waits up to an
  hour for the work it runs in the background, its reviewers included.
- ``--resume`` runs one more turn, its message read from standard input, with
  the run's model and permission mode; each ``--allow`` rule is allowed for
  that turn only. When the last turn did not end (its process stopped, the Mac
  slept), two lines follow the message after a blank line: that the phase was
  resumed, and that its turn was cut (``launchers/claude.py``). A run that a
  rebuilt worktree set aside (the record's ``earlier_runs``) is resumed too,
  and is then the task's current run again; ``--wait`` and ``--take-over``
  refuse it.
- ``--take-over`` stops the run's process when a turn still works, then
  continues its conversation as a background session, with the phase's agent
  and the run's model, named as the phase's session and with Remote Control;
  its first message is read from standard input, with the line ``Your turn was
  cut by this take-over.`` added when a turn was cut.

``--account credits|subscription`` says what pays for the turn. Without it, a
start takes the account of the repository's mode (``api_mode.py``), and a
resume the run's own, or the mode's once the phase has given its report. On
another account than before, a resume asks for auto mode again. On the credits:

- the turn reads the command of the key in a settings file, ``<git common
  dir>/sph-run-settings/<session id>.json``, mode 0600, gone at the end of the
  turn; the key itself is never read here;
- its cost is counted as the events give it, in the file of ``api_mode.py``;
- a turn that the credits refuse (``quota.py``, ``refusal``), or that has no
  first answer in 2 minutes, is stopped: ``ok`` false, ``error``
  opening with ``the API credits were refused``. Nothing goes on elsewhere by
  itself.

A take-over goes on on the subscription, whatever paid for the run.

The process runs detached, in its own process session: it outlives this
script and the session that runs it. Its events go to a file beside the
task's record (``launchers/sessions.py``), ``<record>.runs/<session id>.jsonl``;
this script follows that file and, at the end of the turn, writes the turn's
outcome beside it (``<session id>.outcome.json``) and clears the run's ``pid``
in the record, under the record's lock.

``--start``, ``--resume`` and ``--wait`` block until the turn ends, then print
its outcome::

    {"session_id": "…", "phase": "create-plan", "ok": true, "result": "<the last message>",
     "permission_mode": "auto", "denied": [{"tool": "Bash", "input": {…}, "rule": "Bash(<command>)"}],
     "error": null, "warnings": [], "account": "credits", "cost": 9.8, "total": 41.2, "alert": 30}

``account`` paid for the turn (``null`` when it cannot be read). On the
credits, in dollars, ``cost`` is the phase's so far, ``total`` that of its epic,
or of its task outside an epic, and ``alert`` the step that this total has just
passed, else ``null``; all three are ``null`` on the subscription.

``warnings``, for ``--start`` and ``--resume`` only: a mode, a cost or an epic
that could not be read or kept; Claude Code paying with another key than the
account asked for; each session of the
worktree that may be of this phase, that has stopped and that the task's record
does not hold; for ``--start``, the phase's own recorded session too, stopped,
its conversation kept, with the command that resumes it. It holds nothing back,
but may wait on a question of the user.
``denied``: the actions refused during the turn, each with the rule that
``--allow`` takes, in Claude Code's own forms (``launchers/claude.py``,
``denied_rule``). ``result`` is the turn's last answer that holds a line of a
phase, else its last answer: the process may run more turns of the agent, for
its background work, after the phase's question. ``ok`` is false when Claude
Code failed or was stopped, after an answer too, ``error`` saying why, ``result`` then what the phase said last, or ``null``.
``--wait`` on a turn that has ended prints its outcome at once; on one whose
process is gone with no outcome written, it writes the outcome itself, ``ok``
false, and clears ``pid``.

``--take-over`` prints ``{"session", "stopped", "launch_error", "message"}``:
``stopped`` tells whether a working turn was cut, ``message`` is the text to
show as it is. Once that session has started, the phase's own older session,
stopped, leaves the list, its conversation kept: ``message`` says so, with the
command that resumes it.

Exit codes: 0 when the run or the launch was attempted, whatever its ``ok`` or
``launch_error``. 1, ``{"error", "detail"}``, nothing run: an unknown phase; an
empty message; ``"the session record cannot be used"``, the file left as it is; a session id that the task's record does not hold; for
``--resume``, a run that still works or was taken over, or whose last turn a
take-over cut (its session may have started); for ``--take-over``, a
run already taken over; ``"set aside"`` for ``--wait`` and ``--take-over`` on a
run that an earlier setup left; for ``--start`` and ``--resume``, another run of
the task that still works, a set-aside one included, or a session open in the
worktree that may work on its phase: one of the same phase, or one whose phase
cannot be told (a recorded session of another phase, which has ended its phase,
does not count); ``"no key"`` for ``--account credits`` with no key command set;
for the credits and every ``--resume``, a file of ``api_mode.py`` that cannot be
read. 2: bad arguments, no such worktree, project settings that cannot be
read.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO, NoReturn

import api_mode  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import quota  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import claude as launcher  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    PHASE_WORD,
    UnknownPhaseError,
    phase_lines,
    phase_name,
    phase_word,
    resolve_agent_for_next_cmd,
)

from utils import output_json  # type: ignore[import-not-found]

# How long Claude Code may take to give its first event, the session id and the permission mode.
FIRST_EVENT_S = 120
# How often the events file is read.
POLL_S = 0.2
# How often a process that this script did not start is checked to be the run's.
CHECK_S = 5
# How long a process may take to end once it is told to stop.
EXIT_S = 5

CUT_LINE = "Your turn was cut by this take-over."
NOT_ENDED = "the turn did not end: its process is gone (stopped, or the Mac slept)"
NO_RESULT = "Claude Code ended without finishing the turn"
CREDITS_REFUSED = "the API credits were refused"


# --------------------------------------------------------------------------- #
# The events of a turn
# --------------------------------------------------------------------------- #


@dataclass
class _Seen:
    """What the events of a turn said, so far."""

    session_id: str | None = None
    permission_mode: str | None = None
    said: str | None = None
    # A ``result`` ends one turn of the agent, not the process, which may run more of them for its background work:
    # the last one says whether it failed, and each one's refusals add. The turn's message is its last answer that
    # holds a line of a phase (``[phase: question]``, ``[phase: report]``…), else its last answer with a text: a reply
    # to a late notice never hides the phase's question.
    result: launcher.RunResult | None = None
    answer: str | None = None
    marked: str | None = None
    denials: list[dict[str, Any]] = field(default_factory=list)
    other: list[str] = field(default_factory=list)  # the lines that are no event: Claude Code's own errors
    key_source: str | None = None  # what pays for the turn
    answered: bool = False  # the API answered
    refused: str | None = None  # why the API refuses to go on: read on the credits only
    cost: float = 0  # the total of the conversation

    def take(self, line: str) -> None:
        event = launcher.read_event(line)
        if event.session_id is not None:
            self.session_id, self.permission_mode = event.session_id, event.permission_mode
        self.key_source = self.key_source or event.key_source
        self.answered = self.answered or event.answered
        self.refused = self.refused or _refusal(event)
        self.said = event.text or self.said
        if event.result is not None:
            self.result = event.result
            self.cost = max(self.cost, event.result.cost or 0)
            self.answer = event.result.text if event.result.text.strip() else self.answer
            if phase_lines(event.result.text):
                self.marked = event.result.text
            self.denials += [each for each in event.result.denials if each not in self.denials]
        if line.strip() and not line.lstrip().startswith("{"):
            self.other = [*self.other[-4:], line.strip()]


def _refusal(event: launcher.RunEvent) -> str | None:
    """Why ``event`` says that the credits are refused, by the rule of :func:`quota.refusal`, or ``None``."""
    if quota.refusal(event.retry_status, ended=False) is not None:
        return f"error {event.retry_status}"
    result = event.result
    if result is None or not result.is_error:
        return None
    status = result.api_error_status
    if quota.refusal(status, result.text, ended=True) is None:
        return None
    return ": ".join(filter(None, ["" if status is None else f"error {status}", result.text.strip()]))


class _Events:
    """The events file of a turn, read as it grows. Once opened, the file is read through the same handle to its end:
    the finish of a task deletes the runs' files while its own turn still works, and that turn's report must still
    be read. ``count`` is given each new total of the conversation's cost."""

    def __init__(self, path: Path, count: Callable[[float], None] | None = None) -> None:
        self._path = path
        self.count = count
        self._counted = 0.0
        self._handle: BinaryIO | None = None
        self._partial = b""
        self.seen = _Seen()

    def read(self) -> None:
        """Take the complete lines written since the last read."""
        try:
            if self._handle is None:
                self._handle = open(self._path, "rb")  # noqa: SIM115 -- kept open across reads, closed by close()
            data = self._handle.read()
        except OSError:
            return
        *lines, self._partial = (self._partial + data).split(b"\n")
        for line in lines:
            self.seen.take(line.decode("utf-8", "replace"))
        if self.count is not None and self.seen.cost > self._counted:
            self._counted = self.seen.cost
            self.count(self._counted)

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def follow(self, alive: Callable[[], bool], until: Callable[[_Seen], bool], within: float | None = None) -> bool:
        """Read until ``until`` holds (``True``), or the process is gone or ``within`` seconds have passed
        (``False``)."""
        deadline = None if within is None else time.monotonic() + within
        while True:
            running = alive()
            self.read()
            if until(self.seen):
                return True
            if not running or (deadline is not None and time.monotonic() > deadline):
                return False
            time.sleep(POLL_S)


# --------------------------------------------------------------------------- #
# The processes
# --------------------------------------------------------------------------- #


def _spawn(argv: list[str], work: Path, message: str, events: Path, account: str) -> subprocess.Popen[bytes]:
    """Start ``argv`` detached in ``work``, ``message`` on its standard input, its output to ``events``, told the
    ``account`` that pays for it. Raises ``OSError``."""
    events.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile() as stdin, open(events, "wb") as out:
        stdin.write(message.encode("utf-8"))
        stdin.seek(0)
        return subprocess.Popen(
            argv,
            cwd=work,
            stdin=stdin,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env={
                **os.environ,
                launcher.PHASE_WAIT_ENV: str(launcher.PHASE_WAIT_MS),
                api_mode.ACCOUNT_ENV: account,
            },
        )


def _signal(pid: int, number: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, number)


def _stop(pid: int, started: str | None) -> None:
    """Stop the process ``pid`` that started at ``started``, and its group: ``SIGTERM``, then ``SIGKILL``."""
    for number in (signal.SIGTERM, signal.SIGKILL):
        if sessions.process_started(pid) != started:
            return
        _signal(pid, number)
        deadline = time.monotonic() + EXIT_S
        while time.monotonic() < deadline and sessions.process_started(pid) == started:
            time.sleep(POLL_S)


def _running(process: subprocess.Popen[bytes]) -> Callable[[], bool]:
    """Whether ``process``, which this script started, still runs."""
    return lambda: process.poll() is None


def _alive(pid: int | None, started: str | None) -> Callable[[], bool]:
    """Whether the process ``pid`` that started at ``started`` lives: ``ps`` asked every :data:`CHECK_S` seconds, a
    signal 0 in between."""
    checked = [0.0]

    def alive() -> bool:
        if pid is None:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        if time.monotonic() - checked[0] < CHECK_S:
            return True
        checked[0] = time.monotonic()
        return sessions.process_started(pid) == started

    return alive


def _end(process: subprocess.Popen[bytes], grace: float) -> int:
    """Give ``process`` ``grace`` seconds to end, then kill its group."""
    with contextlib.suppress(subprocess.TimeoutExpired):
        return process.wait(timeout=grace)
    _signal(process.pid, signal.SIGKILL)
    return process.wait()


# --------------------------------------------------------------------------- #
# The run's files and its outcome
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Task:
    work: Path
    issue: int
    record: Path
    repo: api_mode.Repository

    def follow(self, session_id: str) -> _Events:
        """The events of the last turn of ``session_id``, a run that is recorded: what it costs is counted."""
        return _Events(self.events(session_id), self.counter(session_id))

    def counter(self, session_id: str) -> Callable[[float], None]:
        return lambda total: api_mode.count(self.repo, session_id, total)

    def settings(self, session_id: str) -> Path:
        """The settings file of a turn of ``session_id`` on the credits, which holds the command of the key, never the
        key: apart from the task's record and its runs' files, which the finish deletes while its own turn works."""
        return self.repo.common / "sph-run-settings" / f"{session_id}.json"

    def events(self, session_id: str) -> Path:
        return sessions.events_path(self.record, session_id)

    def outcome(self, session_id: str) -> Path:
        return sessions.outcome_path(self.record, session_id)

    def written(self, session_id: str) -> dict[str, Any] | None:
        """The outcome written for the last turn of ``session_id``, or ``None``."""
        return sessions.written_outcome(self.record, session_id)


def _outcome(
    session_id: str | None,
    phase: str,
    mode: str | None,
    seen: _Seen,
    error: str,
    cut: str | None = None,
    refused: str | None = None,
) -> dict[str, Any]:
    """The outcome of a turn from what its events said; ``error`` when it gave no result, ``cut`` when its process
    did not end by itself, whatever result it gave before; ``refused`` when the credits were, before all."""
    result = seen.result
    if refused is not None:
        why, ok, text = refused, False, seen.said
    elif result is None or result.is_error:
        why = error if result is None else (result.text.strip() or "Claude Code failed and gave no reason")
        ok, text = False, seen.said
    elif cut is not None:
        why, ok, text = cut, False, seen.said
    else:
        why, ok, text = None, True, seen.marked or seen.answer or result.text
    denied = [{**each, "rule": launcher.denied_rule(each["tool"], each["input"])} for each in seen.denials]
    return {
        "session_id": session_id,
        "phase": phase,
        "ok": ok,
        "result": text,
        "permission_mode": mode,
        "denied": denied,
        "error": why,
    }


def _no_result(seen: _Seen, code: int | None) -> str:
    said = f": {seen.other[-1]}" if seen.other else ""
    return f"{NO_RESULT} (exit {code}){said}"


def _close_turn(task: _Task, run: dict[str, Any], pid: int | None, outcome: dict[str, Any]) -> dict[str, Any]:
    """Write the outcome of the turn of process ``pid`` and clear the run's ``pid``, under the record's lock; the
    outcome that holds: one already written for that turn (a take-over's) wins, and a turn that is not the run's
    last any more changes nothing."""
    session_id = run["session_id"]
    with sessions.locked(task.record):
        try:
            record = sessions.load(task.record)
        except sessions.UnusableRecord:  # damaged while the turn worked: its outcome is still the caller's
            return outcome
        # A set-aside run too: the command that started its turn before the worktree was built again follows it.
        located = sessions.locate_run(record, session_id)
        if located is None:
            return outcome
        current = located[0]
        written = task.written(session_id)
        if current["pid"] != pid:
            # Closed by another (a take-over, a wait), or a later turn works: that turn's outcome is not this one's.
            return written if current["pid"] is None and written is not None else outcome
        if written is not None:
            return written
        try:
            task.outcome(session_id).write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            print(f"warning: the outcome of the turn could not be written ({exc})", file=sys.stderr)
        sessions.end_turn(current)
        sessions.save(task.record, record)
    return outcome


def _seconds_since(started: str | None) -> float:
    """How long ago the process that ``ps`` says ``started`` then (``sessions.process_started``) began; 0 when it
    cannot be told."""
    try:
        began = datetime.strptime(started or "", "%a %b %d %H:%M:%S %Y").replace(tzinfo=UTC)
    except ValueError:
        return 0
    return max((datetime.now(UTC) - began).total_seconds(), 0)


def _refused_text(why: str, session_id: str | None) -> str:
    said = f"{CREDITS_REFUSED} ({why})"
    if session_id is None or launcher.conversation_file(session_id) is None:
        return f"{said}; Claude Code kept no conversation of it: start the phase again (--start)"
    return said


def _until_refused(run: dict[str, Any], events: _Events, alive: Callable[[], bool]) -> str | None:
    """Follow the turn of ``run``, on the credits, to the end of its process, or until the credits refuse it: why, or
    ``None``."""
    first = max(quota.FIRST_ANSWER_S - _seconds_since(run["started"]), 0)
    if not events.follow(alive, lambda seen: seen.answered or seen.refused is not None, first):
        return quota.NO_ANSWER if alive() else None
    events.follow(alive, lambda seen: seen.refused is not None)
    return events.seen.refused


def _follow_to_the_end(
    task: _Task,
    run: dict[str, Any],
    events: _Events,
    process: subprocess.Popen[bytes] | None,
    account: str | None,
    gone: bool = False,
) -> dict[str, Any]:
    """Follow the turn of ``run`` to the end of its process, which may give several results; its outcome, written.
    A process of this script that ends with an error or by a signal was stopped. One that was ``gone`` already, with no
    outcome written, ended well when an answer of the turn holds a line of a phase, its question or its report, else
    did not end its turn: a process killed after an answer of its own work looks the same. A process followed to its
    end by another script tells nothing more. One that the credits refuse is stopped there."""
    pid, started, session_id = run["pid"], run["started"], run["session_id"]
    alive = _running(process) if process is not None else _alive(pid, started)
    refused = None
    try:
        if account == api_mode.CREDITS:
            why = _until_refused(run, events, alive)
            refused = None if why is None else _refused_text(why, session_id)
        else:
            events.follow(alive, lambda _seen: False)
    finally:
        events.close()
    if refused is not None and pid is not None:
        _stop(pid, started)
    cut = NOT_ENDED if gone and events.seen.marked is None else None
    error = NOT_ENDED
    if process is not None:
        code = _end(process, 0)
        error = _no_result(events.seen, code)
        cut = error if code != 0 else None
    task.settings(session_id).unlink(missing_ok=True)
    outcome = _outcome(session_id, run["phase"], run["permission_mode"], events.seen, error, cut, refused)
    return _close_turn(task, run, pid, outcome)


# --------------------------------------------------------------------------- #
# The actions
# --------------------------------------------------------------------------- #


def _blocking_session(
    task: _Task, record: dict[str, Any], entries: list[dict[str, Any]] | None, word: str
) -> str | None:
    """Why a session of ``entries``, the listing, open in the worktree may work on the phase ``word``, or ``None``."""
    if entries is None:
        return "the running sessions could not be read (claude agents --json): one may work in this worktree"
    for entry, known in launcher.sessions_beside(launcher.with_process(entries), str(task.work), record):
        if known is None or known == word:
            name, which = entry.get("name"), entry.get("id") or entry.get("sessionId")
            return f'a session of the task is open in the worktree: "{name}" (session {which})'
    return None


def _sessions_of(record: dict[str, Any], phase: str) -> list[dict[str, Any]]:
    """The recorded sessions of the phase ``phase``, by its word: the two implement phases are one."""
    return [entry for entry in record["sessions"] if PHASE_WORD.get(entry["phase"]) == phase_word(phase)]


def _refuse_beside(task: _Task, record: dict[str, Any], phase: str, *, new: bool = False) -> list[str]:
    """Refuse to run the phase ``phase`` beside a run of the task that works, a set-aside one included, or a session
    open in the worktree that may work on it. Else the warnings: such a session that has stopped, and that the record
    does not hold; for a ``new`` run, the phase's own one that has stopped too, whose conversation it leaves behind."""
    working = next((run for run in sessions.runs(record) if sessions.run_works(run)), None)
    if working is not None:
        raise api_mode.Refused("a run works", f"the {working['phase']} run {working['session_id']} still works")
    aside = next((run for run in sessions.earlier_runs(record) if sessions.run_works(run)), None)
    if aside is not None:
        raise api_mode.Refused(
            "a run works",
            f"the {aside['phase']} run {aside['session_id']}, set aside by a rebuilt worktree, still works",
        )
    word = phase_word(phase)
    entries = launcher.listing()
    blocking = _blocking_session(task, record, entries, word)
    if blocking is not None:
        raise api_mode.Refused("a session is open", blocking)
    work, kept, listed = str(task.work), task.record.parent, entries or []
    own = launcher.own_stopped(listed, work, task.issue, record, kept, word, led=True) if new else []
    return [*own, *launcher.stopped_unrecorded(listed, work, record, kept, word)]


def _epic(issue: int) -> tuple[int | None, str | None]:
    """The epic whose total a phase of the task ``issue`` adds to, its parent, or ``None``; and why it could not be
    read, as a warning."""
    try:
        parent = issue_links.read_links(issue, stdin=subprocess.DEVNULL)["parent"]
    except (issue_links.LinkError, OSError, subprocess.SubprocessError) as exc:
        why = str(exc) or repr(exc)
        return None, f"the epic of #{issue} could not be read ({why}): this phase's cost counts for the task alone"
    return (parent["number"] if parent is not None and targets.is_epic(parent["labels"]) else None), None


def _payer(task: _Task, account: str, seen: _Seen) -> list[str]:
    """The warning that Claude Code pays with something else than ``account``, once the person set a key command."""
    source = seen.key_source
    paid = None if source is None else launcher.KEY_SOURCES.get(source, source)
    if paid in (None, account) or task.repo.key_command() is None:
        return []
    return [
        f"this phase was to run on {api_mode.ACCOUNT_WORDS[account]}, and Claude Code pays it with "
        f"{api_mode.ACCOUNT_WORDS.get(paid, f'{paid}, a key that it takes first')}"
    ]


def _turn_settings(task: _Task, session_id: str, account: str, allow: list[str]) -> str | None:
    """On the credits, write the settings file of the turn, the user's only, and deny the key's command to the agents
    of both checkouts; its path. ``None`` on the subscription. Raises ``OSError``."""
    command = task.repo.key_command() if account == api_mode.CREDITS else None
    if command is None:
        return None
    launcher.deny_key_command(command, task.work, task.repo.main)
    path = task.settings(session_id)
    path.parent.mkdir(exist_ok=True)
    path.unlink(missing_ok=True)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="utf-8") as file:
        json.dump(launcher.keyed_run_settings(command, allow), file)
    return str(path)


def _start_turn(
    task: _Task,
    session_id: str,
    message: str,
    *,
    phase: str,
    resume: bool,
    mode: str,
    model: str | None,
    account: str,
    allow: list[str],
) -> subprocess.Popen[bytes]:
    """Start the process of one turn of ``session_id``. Raises ``OSError``, no file of the turn left."""
    try:
        argv = launcher.phase_run_argv(
            resolve_agent_for_next_cmd(phase),
            session_id,
            resume=resume,
            permission_mode=mode,
            model=model,
            allow=allow,
            settings=_turn_settings(task, session_id, account, allow),
        )
        return _spawn(argv, task.work, message, task.events(session_id), account)
    except OSError:
        with contextlib.suppress(OSError):
            task.settings(session_id).unlink(missing_ok=True)
        raise


def start(task: _Task, phase: str, model: str | None, given: str | None) -> dict[str, Any]:
    resolve_agent_for_next_cmd(phase)  # an unknown phase is refused first
    phase = phase_name(phase)
    message = f"[orchestrator]\n\nStart the {phase} phase."
    account, warning = api_mode.choose(task.repo, given)
    said = [] if warning is None else [warning]
    try:
        api_mode.run_of(task.repo, "")
    except api_mode.Refused as unreadable:
        if account == api_mode.CREDITS:
            raise
        said.append(f"what this phase costs will not be kept: {unreadable}")
    epic, warning = _epic(task.issue) if account == api_mode.CREDITS else (None, None)
    said += [] if warning is None else [warning]

    def unstarted(seen: _Seen, error: str) -> dict[str, Any]:
        nothing = {"account": account, "cost": None, "total": None, "alert": None}
        return {**_outcome(None, phase, None, seen, error), **nothing, "warnings": said}

    with sessions.locked(task.record):
        record = sessions.load(task.record)
        said += _refuse_beside(task, record, phase, new=True)
        # Under the lock until the run is recorded: a second start waits, then sees it working.
        for mode in (launcher.AUTO_MODE, launcher.EDITS_MODE):
            session_id = str(uuid.uuid4())
            path = task.events(session_id)
            try:
                process = _start_turn(
                    task, session_id, message, phase=phase, resume=False, mode=mode, model=model, account=account,
                    allow=[],
                )  # fmt: skip
            except OSError as exc:
                return unstarted(_Seen(), f"claude could not be run ({exc})")
            events = _Events(path)
            told = events.follow(_running(process), lambda seen: seen.session_id is not None, FIRST_EVENT_S)
            ended = process.poll() is not None
            if told and (events.seen.permission_mode == launcher.AUTO_MODE or mode != launcher.AUTO_MODE):
                break
            _end(process, 0)
            events.close()
            path.unlink(missing_ok=True)
            task.settings(session_id).unlink(missing_ok=True)
            if mode == launcher.AUTO_MODE and (told or ended):
                continue  # not run in auto mode: once more, with file edits allowed
            if ended:
                return unstarted(events.seen, _no_result(events.seen, process.returncode))
            if account == api_mode.CREDITS:
                return unstarted(events.seen, _refused_text(quota.NO_ANSWER, None))
            return unstarted(events.seen, f"no first event in {FIRST_EVENT_S} s")
        run = sessions.add_run(
            record,
            phase=phase,
            session_id=session_id,
            pid=process.pid,
            started=sessions.process_started(process.pid),
            model=model,
            permission_mode=events.seen.permission_mode or mode,
        )
        sessions.move_told(record)  # a new conversation reads the worktree as it is
        sessions.save(task.record, record)
        # The phase goes on: the notices of its archived sessions are settled.
        sessions.drop_notices(task.record.parent, {entry["id"] for entry in _sessions_of(record, phase)})
        try:
            api_mode.put_run(task.repo, session_id, task=task.issue, phase=phase, account=account, epic=epic)
        except api_mode.Refused as unkept:
            if account == api_mode.CREDITS:
                said.append(f"the account of this phase could not be kept: {unkept}")
    events.count = task.counter(session_id)
    outcome = _follow_to_the_end(task, dict(run), events, process, account)
    warnings = [*said, *_payer(task, account, events.seen)]
    return {**outcome, "warnings": warnings, **api_mode.paid(task.repo, session_id)}


def _did_not_end(written: dict[str, Any] | None) -> bool:
    """Whether the outcome ``written`` is that of a turn cut before its end: by a take-over, a process gone, or credits
    refused."""
    error = None if written is None else written.get("error")
    return isinstance(error, str) and error.startswith((sessions.TAKEN_OVER, NOT_ENDED, NO_RESULT, CREDITS_REFUSED))


def _run_of(record: dict[str, Any], session_id: str, *, set_aside: bool = False) -> tuple[dict[str, Any], bool]:
    """The run ``session_id`` of ``record``, and whether an earlier setup left it, set aside; one set aside is refused
    unless ``set_aside``: only a resume brings it back."""
    located = sessions.locate_run(record, session_id)
    if located is None:
        raise api_mode.Refused("no such run", f"the task's record holds no run {session_id}")
    if located[1] and not set_aside:
        raise api_mode.Refused(
            "set aside", f"the run {session_id} is an earlier setup's, set aside: only --resume brings it back"
        )
    return located


def _close_gone_turn(task: _Task, run: dict[str, Any]) -> None:
    """The process of the turn of ``run`` is gone with no outcome written (the Mac slept): the turn is read to its end
    now, its outcome written, and the run has no process any more. It ended when an answer holds a line of a phase."""
    events = task.follow(run["session_id"])
    events.read()
    events.close()
    task.settings(run["session_id"]).unlink(missing_ok=True)
    cut = None if events.seen.marked is not None else NOT_ENDED
    refused = None
    if events.seen.refused is not None and api_mode.account_of(task.repo, run["session_id"]) == api_mode.CREDITS:
        refused = _refused_text(events.seen.refused, run["session_id"])
    ended = _outcome(run["session_id"], run["phase"], run["permission_mode"], events.seen, NOT_ENDED, cut, refused)
    try:
        task.outcome(run["session_id"]).write_text(json.dumps(ended, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"warning: the outcome of the turn could not be written ({exc})", file=sys.stderr)
    sessions.end_turn(run)


def _last_turn_cut(task: _Task, run: dict[str, Any]) -> bool:
    """Whether the last turn of ``run``, which does not work, did not end: its outcome says so, or its process is
    gone with no outcome and its events hold no line of a phase (read as a take-over reads them)."""
    if run["pid"] is not None and task.written(run["session_id"]) is None:
        _close_gone_turn(task, run)
    return _did_not_end(task.written(run["session_id"]))


def _resumed_account(task: _Task, session_id: str, given: str | None) -> tuple[str, str, str | None]:
    """The account that the run ``session_id`` had, the one of its next turn, and the warning that goes with it:
    ``given``, else its own, else the mode's when its phase has given its report and is over. Raises
    ``api_mode.Refused``."""
    kept = api_mode.run_of(task.repo, session_id)
    own = api_mode.SUBSCRIPTION if kept is None else kept["account"]
    if given is None and not api_mode.reported(task.record, session_id):
        given = own
    account, warning = api_mode.choose(task.repo, given)
    return own, account, warning


def resume(task: _Task, session_id: str, message: str, allow: list[str], given: str | None) -> dict[str, Any]:
    with sessions.locked(task.record):
        record = sessions.load(task.record)
        run, set_aside = _run_of(record, session_id, set_aside=True)
        if run["taken_over"] is not None:
            raise api_mode.Refused("taken over", f"the run {session_id} was taken over: it is the session's now")
        if sessions.run_works(run):
            raise api_mode.Refused("a run works", f"a turn of the run {session_id} still works")
        warnings = _refuse_beside(task, record, run["phase"])
        if sessions.cut_by_take_over(task.record, session_id):
            raise api_mode.Refused(
                "taken over",
                f"a take-over cut the run {session_id}, and its session may have started: take it over again",
            )
        # Before the account changes: what the last turn cost is the old one's.
        cut = _last_turn_cut(task, run)
        lines = [
            *([launcher.RESUMED_LINE] if cut else []),
            *launcher.moved_lines(record.get("moved")),
            *([launcher.TURN_CUT_LINE] if cut else []),
        ]
        if lines:
            message = "\n\n".join([message.rstrip("\n"), *lines])
        phase = run["phase"]
        own, account, warning = _resumed_account(task, session_id, given)
        epic, unread = _epic(task.issue) if account == api_mode.CREDITS != own else (None, None)
        warnings = [*filter(None, (warning, unread)), *warnings]
        goes_on_from = launcher.kept_cost(session_id)
        if goes_on_from is None and cut and launcher.conversation_file(session_id) is not None:
            goes_on_from = 0  # killed before Claude Code kept any total
        api_mode.put_run(
            task.repo, session_id, task=task.issue, phase=phase, account=account, epic=epic, goes_on_from=goes_on_from
        )
        # On another account, auto mode is asked again: one account may have it and the other not.
        modes = (run["permission_mode"],) if account == own else (launcher.AUTO_MODE, launcher.EDITS_MODE)
        for mode in modes:
            try:
                process = _start_turn(
                    task, session_id, message, phase=phase, resume=True, mode=mode, model=run["model"],
                    account=account, allow=allow,
                )  # fmt: skip
            except OSError as exc:
                api_mode.put_run(task.repo, session_id, task=task.issue, phase=phase, account=own, epic=None)
                failed = _outcome(session_id, phase, mode, _Seen(), f"claude could not be run ({exc})")
                return {**failed, "warnings": warnings, **api_mode.paid(task.repo, session_id)}
            events = task.follow(session_id)
            if mode == modes[-1]:
                break
            told = events.follow(_running(process), lambda seen: seen.session_id is not None, FIRST_EVENT_S)
            if (told and events.seen.permission_mode == mode) or (not told and process.poll() is None):
                break
            _end(process, 0)
            events.close()
        # Only now: a turn that could not start leaves the last one's outcome, and its cut, as they were.
        task.outcome(session_id).unlink(missing_ok=True)
        run["pid"], run["started"] = process.pid, sessions.process_started(process.pid)
        run["permission_mode"] = mode
        sessions.move_told(record)
        if set_aside:  # the task's current run again, once its process has started
            sessions.bring_back_run(record, run)
        sessions.save(task.record, record)
    outcome = _follow_to_the_end(task, dict(run), events, process, account)
    warnings += _payer(task, account, events.seen)
    return {**outcome, "warnings": warnings, **api_mode.paid(task.repo, session_id)}


def wait(task: _Task, session_id: str) -> dict[str, Any]:
    with sessions.locked(task.record):
        run = dict(_run_of(sessions.load(task.record), session_id)[0])
        works = sessions.run_works(run)
        written = task.written(session_id)
    if written is None or works:
        # A turn that works is followed; one whose process is gone is read to its end: its outcome written now.
        account = api_mode.account_of(task.repo, session_id)
        written = _follow_to_the_end(task, run, task.follow(session_id), None, account, gone=not works)
    return {**written, **api_mode.paid(task.repo, session_id)}


def _leader(message: str) -> str | None:
    """The session that leads the phase, named in the message's ``[orchestrator] session <name>`` line."""
    found = re.search(r"^\[orchestrator\] session (.+?)\s*$", message, re.MULTILINE)
    return found.group(1) if found else None


def take_over(task: _Task, session_id: str, message: str) -> dict[str, Any]:
    with sessions.locked(task.record):
        record = sessions.load(task.record)
        run = _run_of(record, session_id)[0]
        if run["taken_over"] is not None:
            raise api_mode.Refused(
                "taken over", f"the run {session_id} was already taken over (session {run['taken_over']})"
            )
        agent = resolve_agent_for_next_cmd(run["phase"])
        working = sessions.run_works(run)
        if not working and run["pid"] is not None and task.written(session_id) is None:
            _close_gone_turn(task, run)
        # A turn that did not end, cut by a take-over whose session did not start or by its process gone, is told to
        # the session all the same.
        stopped = working or _did_not_end(task.written(session_id))
        if working:
            _stop(run["pid"], run["started"])
            events = task.follow(session_id)
            events.read()
            events.close()
            task.settings(session_id).unlink(missing_ok=True)
            outcome = _outcome(session_id, run["phase"], run["permission_mode"], events.seen, sessions.TAKEN_OVER)
            outcome["ok"], outcome["error"] = False, sessions.TAKEN_OVER
            try:
                task.outcome(session_id).write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
            except OSError as exc:
                print(f"warning: the outcome of the turn could not be written ({exc})", file=sys.stderr)
            sessions.end_turn(run)
        short_name = record.get("short_name") or str(task.issue)
        title = launcher.session_title(task.issue, run["phase"], short_name)
        first = "\n\n".join([message, *launcher.moved_lines(record.get("moved")), *([CUT_LINE] if stopped else [])])
        argv = launcher.session_argv(
            agent, title, first, model=run["model"], resume=session_id, permission_mode=run["permission_mode"]
        )
        replaced, lines = _sessions_of(record, run["phase"]), []
        started, error = launcher.launch_session(str(task.work), argv)
        if started is not None:
            sessions.move_told(record)
            # The session continues the run's conversation, under the same id: it is its conversation when the listing
            # cannot say, and the run names the session by it.
            full = (launcher.listed_sessions() or {}).get(started) or session_id
            sessions.add_session(record, phase=run["phase"], id=started, session_id=full, title=title)
            run["taken_over"] = full
            leader = _leader(message)
            if leader is not None:  # a led session: no sweep removes it once its worktree is gone
                sessions.write_leader(task.record.parent, started, leader, run["model"])
            lines = launcher.remove_replaced(
                task.record, record, replaced, str(task.work), task.issue, led=leader is not None
            )
        recorded = sessions.save(task.record, record)
    text = launcher._launch_message(
        title=title,
        manual=launcher.manual_command(str(task.work), argv),
        started=started,
        running=None,
        removable=False,
        refused=None,
        error=error,
        recorded=recorded,
        warnings=lines,
    )
    return {"session": started, "stopped": stopped, "launch_error": error, "message": text}


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise task_names.stop_with("bad arguments", message)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(description="Run a phase of a task as a claude -p process.")
    parser.add_argument("--work-dir", required=True, help="the task's worktree")
    parser.add_argument("--issue", type=int, required=True, help="the task's issue number")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--start", metavar="PHASE", help="start the phase, bare or with its /")
    action.add_argument("--resume", metavar="SESSION_ID", help="one more turn, its message on standard input")
    action.add_argument("--wait", metavar="SESSION_ID", help="wait for the turn that works, and print its outcome")
    action.add_argument("--take-over", metavar="SESSION_ID", help="turn the run into a session")
    parser.add_argument("--model", help="with --start: the model, else the agent's")
    parser.add_argument("--allow", action="append", default=[], metavar="RULE", help="with --resume: for this turn")
    parser.add_argument(
        "--account",
        choices=api_mode.ACCOUNTS,
        help="with --start or --resume: what pays for the run from this turn on",
    )
    args = parser.parse_args(argv)
    if args.model is not None and args.start is None:
        parser.error("--model goes with --start")
    if args.allow and args.resume is None:
        parser.error("--allow goes with --resume")
    if args.account is not None and args.start is None and args.resume is None:
        parser.error("--account goes with --start or --resume")
    if not args.work_dir.strip():
        parser.error("--work-dir is empty")
    return args


def _message() -> str:
    message = sys.stdin.read()
    if not message.strip():
        raise api_mode.Refused("empty message", "the message, on standard input, is empty")
    return message


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    work = Path(os.path.abspath(args.work_dir))
    if not work.is_dir():
        raise task_names.stop_with("bad arguments", f"no such worktree: {work}")
    task_names.require_names(work)
    record = sessions.record_path(work, args.issue)
    if record is None:
        raise task_names.stop_with("bad arguments", f"not in a git repository: {work}")
    task = _Task(work, args.issue, record, api_mode.Repository.of(work))
    try:
        if args.start is not None:
            answer = start(task, args.start, args.model, args.account)
        elif args.resume is not None:
            answer = resume(task, args.resume, _message(), args.allow, args.account)
        elif args.wait is not None:
            answer = wait(task, args.wait)
        else:
            answer = take_over(task, args.take_over, _message())
    except UnknownPhaseError as exc:
        output_json({"error": "unknown phase", "detail": str(exc)})
        return 1
    except sessions.UnusableRecord as exc:
        output_json({"error": sessions.UNUSABLE, "detail": str(exc)})
        return 1
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    except api_mode.Refused as refused:
        output_json({"error": refused.error, "detail": refused.detail})
        return 1
    output_json(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
