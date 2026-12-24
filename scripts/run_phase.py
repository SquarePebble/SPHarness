#!/usr/bin/env python3
"""Run a phase of a task as a ``claude -p`` process: start it, answer it, wait for it, or turn it into a session.

The way an orchestrator leads the phases of an epic when the setting
``epic_phases`` is ``"processes"`` (``SPHarness/docs/led-phase.md``, "Leading a
phase"). The phase is prepared first, as for a session: ``setup_task.py
--no-launch``, or ``next_step.py`` without ``--launch``.

Usage, from the main checkout or any checkout of the repository::

    python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --start <phase> [--model <id>]
    python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --resume <session id> [--allow <rule>]…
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
     "error": null, "warnings": []}

``warnings``, for ``--start`` and ``--resume`` only: each session of the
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
show as it is.

Exit codes: 0 when the run or the launch was attempted, whatever its ``ok`` or
``launch_error``. 1, ``{"error", "detail"}``, nothing run: an unknown phase; an
empty message; a session id that the task's record does not hold; for
``--resume``, a run that still works or was taken over, or whose last turn a
take-over cut (its session may have started); for ``--take-over``, a
run already taken over; ``"set aside"`` for ``--wait`` and ``--take-over`` on a
run that an earlier setup left; for ``--start`` and ``--resume``, another run of
the task that still works, a set-aside one included, or a session open in the
worktree that may work on its phase: one of the same phase, or one whose phase
cannot be told (a recorded session of another phase, which has ended its phase,
does not count). 2: bad arguments, no such worktree, project settings that cannot be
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
from pathlib import Path
from typing import Any, BinaryIO, NoReturn

import task_names  # type: ignore[import-not-found]
from launchers import claude as launcher  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    UnknownPhaseError,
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
PHASE_LINE = "[phase: "
TAKEN_OVER = "a take-over stopped it"
NOT_ENDED = "the turn did not end: its process is gone (stopped, or the Mac slept)"
NO_RESULT = "Claude Code ended without finishing the turn"


class _Refused(Exception):
    """Exit 1: nothing run."""

    def __init__(self, error: str, detail: str) -> None:
        super().__init__(error)
        self.error, self.detail = error, detail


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

    def take(self, line: str) -> None:
        event = launcher.read_event(line)
        if event.session_id is not None:
            self.session_id, self.permission_mode = event.session_id, event.permission_mode
        self.said = event.text or self.said
        if event.result is not None:
            self.result = event.result
            self.answer = event.result.text if event.result.text.strip() else self.answer
            if any(line.startswith(PHASE_LINE) for line in event.result.text.splitlines()):
                self.marked = event.result.text
            self.denials += [each for each in event.result.denials if each not in self.denials]
        if line.strip() and not line.lstrip().startswith("{"):
            self.other = [*self.other[-4:], line.strip()]


class _Events:
    """The events file of a turn, read as it grows. Once opened, the file is read through the same handle to its end:
    the finish of a task deletes the runs' files while its own turn still works, and that turn's report must still
    be read."""

    def __init__(self, path: Path) -> None:
        self._path = path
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


def _spawn(argv: list[str], work: Path, message: str, events: Path) -> subprocess.Popen[bytes]:
    """Start ``argv`` detached in ``work``, ``message`` on its standard input, its output to ``events``. Raises
    ``OSError``."""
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
            env={**os.environ, launcher.PHASE_WAIT_ENV: str(launcher.PHASE_WAIT_MS)},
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


def events_path(record: Path, session_id: str) -> Path:
    """The events of the run ``session_id`` of the record at ``record``."""
    return sessions.runs_dir(record) / f"{session_id}.jsonl"


def outcome_path(record: Path, session_id: str) -> Path:
    """The outcome of the last turn of the run ``session_id`` of the record at ``record``."""
    return events_path(record, session_id).with_suffix(".outcome.json")


def written_outcome(record: Path, session_id: str) -> dict[str, Any] | None:
    """The outcome written for the last turn of the run ``session_id`` of the record at ``record``, or ``None``."""
    with contextlib.suppress(OSError, ValueError):
        found = json.loads(outcome_path(record, session_id).read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else None
    return None


def cut_by_take_over(record: Path, session_id: str) -> bool:
    """Whether the last turn of the run ``session_id`` was cut by a take-over: one whose session did not start leaves
    it so, and the run is not resumed as a process."""
    written = written_outcome(record, session_id)
    return written is not None and written.get("error") == TAKEN_OVER


@dataclass(frozen=True)
class _Task:
    work: Path
    issue: int
    record: Path

    def events(self, session_id: str) -> Path:
        return events_path(self.record, session_id)

    def outcome(self, session_id: str) -> Path:
        return outcome_path(self.record, session_id)

    def written(self, session_id: str) -> dict[str, Any] | None:
        """The outcome written for the last turn of ``session_id``, or ``None``."""
        return written_outcome(self.record, session_id)


def _outcome(
    session_id: str | None, phase: str, mode: str | None, seen: _Seen, error: str, cut: str | None = None
) -> dict[str, Any]:
    """The outcome of a turn from what its events said; ``error`` when it gave no result, ``cut`` when its process
    did not end by itself, whatever result it gave before."""
    result = seen.result
    if result is None or result.is_error:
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
        record = sessions.load(task.record)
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


def _follow_to_the_end(
    task: _Task, run: dict[str, Any], events: _Events, process: subprocess.Popen[bytes] | None, gone: bool = False
) -> dict[str, Any]:
    """Follow the turn of ``run`` to the end of its process, which may give several results; its outcome, written.
    A process of this script that ends with an error or by a signal was stopped. One that was ``gone`` already, with no
    outcome written, ended well when an answer of the turn holds a line of a phase, its question or its report, else
    did not end its turn: a process killed after an answer of its own work looks the same. A process followed to its
    end by another script tells nothing more."""
    pid, started = run["pid"], run["started"]
    alive = _running(process) if process is not None else _alive(pid, started)
    try:
        events.follow(alive, lambda _seen: False)
    finally:
        events.close()
    cut = NOT_ENDED if gone and events.seen.marked is None else None
    error = NOT_ENDED
    if process is not None:
        code = _end(process, 0)
        error = _no_result(events.seen, code)
        cut = error if code != 0 else None
    outcome = _outcome(run["session_id"], run["phase"], run["permission_mode"], events.seen, error, cut)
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


def _refuse_beside(task: _Task, record: dict[str, Any], phase: str, *, new: bool = False) -> list[str]:
    """Refuse to run the phase ``phase`` beside a run of the task that works, a set-aside one included, or a session
    open in the worktree that may work on it. Else the warnings: such a session that has stopped, and that the record
    does not hold; for a ``new`` run, the phase's own one that has stopped too, whose conversation it leaves behind."""
    working = next((run for run in sessions.runs(record) if sessions.run_works(run)), None)
    if working is not None:
        raise _Refused("a run works", f"the {working['phase']} run {working['session_id']} still works")
    aside = next((run for run in sessions.earlier_runs(record) if sessions.run_works(run)), None)
    if aside is not None:
        raise _Refused(
            "a run works",
            f"the {aside['phase']} run {aside['session_id']}, set aside by a rebuilt worktree, still works",
        )
    word = phase_word(phase)
    entries = launcher.listing()
    blocking = _blocking_session(task, record, entries, word)
    if blocking is not None:
        raise _Refused("a session is open", blocking)
    work, kept, listed = str(task.work), task.record.parent, entries or []
    own = launcher.own_stopped(listed, work, task.issue, record, kept, word, led=True) if new else []
    return [*own, *launcher.stopped_unrecorded(listed, work, record, kept, word)]


def start(task: _Task, phase: str, model: str | None) -> dict[str, Any]:
    agent = resolve_agent_for_next_cmd(phase)
    phase = phase_name(phase)
    message = f"[orchestrator]\n\nStart the {phase} phase."
    with sessions.locked(task.record):
        record = sessions.load(task.record)
        warnings = _refuse_beside(task, record, phase, new=True)
        # Under the lock until the run is recorded: a second start waits, then sees it working.
        for mode in (launcher.AUTO_MODE, launcher.EDITS_MODE):
            session_id = str(uuid.uuid4())
            path = task.events(session_id)
            argv = launcher.phase_run_argv(agent, session_id, resume=False, permission_mode=mode, model=model)
            try:
                process = _spawn(argv, task.work, message, path)
            except OSError as exc:
                seen = _Seen()
                return {**_outcome(None, phase, None, seen, f"claude could not be run ({exc})"), "warnings": warnings}
            events = _Events(path)
            told = events.follow(_running(process), lambda seen: seen.session_id is not None, FIRST_EVENT_S)
            ended = process.poll() is not None
            if told and (events.seen.permission_mode == launcher.AUTO_MODE or mode != launcher.AUTO_MODE):
                break
            _end(process, 0)
            events.close()
            path.unlink(missing_ok=True)
            if mode == launcher.AUTO_MODE and (told or ended):
                continue  # not run in auto mode: once more, with file edits allowed
            error = _no_result(events.seen, process.returncode) if ended else f"no first event in {FIRST_EVENT_S} s"
            return {**_outcome(None, phase, None, events.seen, error), "warnings": warnings}
        run = sessions.add_run(
            record,
            phase=phase,
            session_id=events.seen.session_id or session_id,
            pid=process.pid,
            started=sessions.process_started(process.pid),
            model=model,
            permission_mode=events.seen.permission_mode or mode,
        )
        sessions.save(task.record, record)
    return {**_follow_to_the_end(task, dict(run), events, process), "warnings": warnings}


def _did_not_end(written: dict[str, Any] | None) -> bool:
    """Whether the outcome ``written`` is that of a turn cut before its end: by a take-over, or a process gone."""
    error = None if written is None else written.get("error")
    return isinstance(error, str) and error.startswith((TAKEN_OVER, NOT_ENDED, NO_RESULT))


def _run_of(record: dict[str, Any], session_id: str, *, set_aside: bool = False) -> tuple[dict[str, Any], bool]:
    """The run ``session_id`` of ``record``, and whether an earlier setup left it, set aside; one set aside is refused
    unless ``set_aside``: only a resume brings it back."""
    located = sessions.locate_run(record, session_id)
    if located is None:
        raise _Refused("no such run", f"the task's record holds no run {session_id}")
    if located[1] and not set_aside:
        raise _Refused(
            "set aside", f"the run {session_id} is an earlier setup's, set aside: only --resume brings it back"
        )
    return located


def _close_gone_turn(task: _Task, run: dict[str, Any]) -> None:
    """The process of the turn of ``run`` is gone with no outcome written (the Mac slept): the turn is read to its end
    now, its outcome written, and the run has no process any more. It ended when an answer holds a line of a phase."""
    events = _Events(task.events(run["session_id"]))
    events.read()
    events.close()
    cut = None if events.seen.marked is not None else NOT_ENDED
    ended = _outcome(run["session_id"], run["phase"], run["permission_mode"], events.seen, NOT_ENDED, cut)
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


def resume(task: _Task, session_id: str, message: str, allow: list[str]) -> dict[str, Any]:
    with sessions.locked(task.record):
        record = sessions.load(task.record)
        run, set_aside = _run_of(record, session_id, set_aside=True)
        if run["taken_over"] is not None:
            raise _Refused("taken over", f"the run {session_id} was taken over: it is the session's now")
        if sessions.run_works(run):
            raise _Refused("a run works", f"a turn of the run {session_id} still works")
        warnings = _refuse_beside(task, record, run["phase"])
        if cut_by_take_over(task.record, session_id):
            raise _Refused(
                "taken over",
                f"a take-over cut the run {session_id}, and its session may have started: take it over again",
            )
        if _last_turn_cut(task, run):
            message = "\n\n".join([message.rstrip("\n"), launcher.RESUMED_LINE, launcher.TURN_CUT_LINE])
        agent = resolve_agent_for_next_cmd(run["phase"])
        argv = launcher.phase_run_argv(
            agent, session_id, resume=True, permission_mode=run["permission_mode"], model=run["model"], allow=allow
        )
        try:
            process = _spawn(argv, task.work, message, task.events(session_id))
        except OSError as exc:
            error = f"claude could not be run ({exc})"
            failed = _outcome(session_id, run["phase"], run["permission_mode"], _Seen(), error)
            return {**failed, "warnings": warnings}
        # Only now: a turn that could not start leaves the last one's outcome, and its cut, as they were.
        task.outcome(session_id).unlink(missing_ok=True)
        run["pid"], run["started"] = process.pid, sessions.process_started(process.pid)
        if set_aside:  # the task's current run again, once its process has started
            sessions.bring_back_run(record, run)
        sessions.save(task.record, record)
    outcome = _follow_to_the_end(task, dict(run), _Events(task.events(session_id)), process)
    return {**outcome, "warnings": warnings}


def wait(task: _Task, session_id: str) -> dict[str, Any]:
    with sessions.locked(task.record):
        run = dict(_run_of(sessions.load(task.record), session_id)[0])
        works = sessions.run_works(run)
        written = task.written(session_id)
    if written is not None and not works:
        return written
    # A turn that works is followed; one whose process is gone is read to its end: its outcome written now.
    return _follow_to_the_end(task, run, _Events(task.events(session_id)), None, gone=not works)


def _leader(message: str) -> str | None:
    """The session that leads the phase, named in the message's ``[orchestrator] session <name>`` line."""
    found = re.search(r"^\[orchestrator\] session (.+?)\s*$", message, re.MULTILINE)
    return found.group(1) if found else None


def take_over(task: _Task, session_id: str, message: str) -> dict[str, Any]:
    with sessions.locked(task.record):
        record = sessions.load(task.record)
        run = _run_of(record, session_id)[0]
        if run["taken_over"] is not None:
            raise _Refused("taken over", f"the run {session_id} was already taken over (session {run['taken_over']})")
        agent = resolve_agent_for_next_cmd(run["phase"])
        working = sessions.run_works(run)
        if not working and run["pid"] is not None and task.written(session_id) is None:
            _close_gone_turn(task, run)
        # A turn that did not end, cut by a take-over whose session did not start or by its process gone, is told to
        # the session all the same.
        stopped = working or _did_not_end(task.written(session_id))
        if working:
            _stop(run["pid"], run["started"])
            events = _Events(task.events(session_id))
            events.read()
            events.close()
            outcome = _outcome(session_id, run["phase"], run["permission_mode"], events.seen, TAKEN_OVER)
            outcome["ok"], outcome["error"] = False, TAKEN_OVER
            try:
                task.outcome(session_id).write_text(json.dumps(outcome, indent=2) + "\n", encoding="utf-8")
            except OSError as exc:
                print(f"warning: the outcome of the turn could not be written ({exc})", file=sys.stderr)
            sessions.end_turn(run)
        short_name = record.get("short_name") or str(task.issue)
        title = launcher.session_title(task.issue, run["phase"], short_name)
        first = f"{message}\n\n{CUT_LINE}" if stopped else message
        argv = launcher.session_argv(
            agent, title, first, model=run["model"], resume=session_id, permission_mode=run["permission_mode"]
        )
        started, error = launcher.launch_session(str(task.work), argv)
        if started is not None:
            # The session continues the run's conversation, under the same id: it is its conversation when the listing
            # cannot say, and the run names the session by it.
            full = (launcher.listed_sessions() or {}).get(started) or session_id
            sessions.add_session(record, phase=run["phase"], id=started, session_id=full, title=title)
            run["taken_over"] = full
            leader = _leader(message)
            if leader is not None:  # a led session: no sweep removes it once its worktree is gone
                sessions.write_leader(task.record.parent, started, leader, run["model"])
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
    args = parser.parse_args(argv)
    if args.model is not None and args.start is None:
        parser.error("--model goes with --start")
    if args.allow and args.resume is None:
        parser.error("--allow goes with --resume")
    if not args.work_dir.strip():
        parser.error("--work-dir is empty")
    return args


def _message() -> str:
    message = sys.stdin.read()
    if not message.strip():
        raise _Refused("empty message", "the message, on standard input, is empty")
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
    task = _Task(work, args.issue, record)
    try:
        if args.start is not None:
            answer = start(task, args.start, args.model)
        elif args.resume is not None:
            answer = resume(task, args.resume, _message(), args.allow)
        elif args.wait is not None:
            answer = wait(task, args.wait)
        else:
            answer = take_over(task, args.take_over, _message())
    except UnknownPhaseError as exc:
        output_json({"error": "unknown phase", "detail": str(exc)})
        return 1
    except _Refused as refused:
        output_json({"error": refused.error, "detail": refused.detail})
        return 1
    output_json(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
