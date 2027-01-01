#!/usr/bin/env python3
"""Watch the phases of an epic with no call of a model, and wake the session that leads it when there is something to do.

Usage, from any checkout, ``<N>`` being an epic or a task led alone::

    SPHarness/sph SPHarness/scripts/epic_watch.py wait --issue <N>
    SPHarness/sph SPHarness/scripts/epic_watch.py look --issue <N>
    SPHarness/sph SPHarness/scripts/epic_watch.py handled --issue <N> --through <id>

``wait`` is a background command of the session that leads: its end wakes the
session. ``SPHarness/docs/lead-epic.md``, "Watch", says when to run each.

- ``wait`` looks every 3 minutes, and measures the use of the subscription
  every 30 (``api_mode.py check``), until an event that wakes is there. On an
  epic, it follows meanwhile the conversations of the phases, on this machine,
  and looks at once when one ended its turn on a question or a report. It
  gathers what comes within 4 minutes of the first event that wakes, then
  prints ``{"status", "events"}``. Two events that wake end it with no
  gathering: a question that blocks a merge, and a message that could not be
  read, or not be written in the ledger. ``status`` is ``"events"``, ``events``
  being every event not handled, those that wake nobody included; or
  ``"replaced"``, with no event: another ``wait`` of the same issue was
  started. A ``wait`` that starts gives every event not handled, whoever was
  told of it before; one that runs is not ended by an event that ``look`` has
  given meanwhile.
- ``look`` looks once, now, measures nothing, and prints ``{"events"}``, every
  event not handled.
- ``handled`` looks at nothing: the events up to ``<id>`` are never given again.
  It prints ``{"left", "watch"}``: the number of the others, and whether a
  ``wait`` of the issue runs on this machine.

An event is ``{"id", "task", "wakes", "text"}``: ``id`` grows and is never used
twice; ``task`` is ``null`` for the mode, the cost and an outage. It is what
differs from one look to the next, kept until it is handled: what goes away and
comes back is two events.

**The messages of the phases of an epic.** ``wait`` and ``look`` record each
question and each report that ended a turn in the epic's ledger
(``epic_ledger.py``), before they give its event, whose text names the entries:
those of the task's current session or run, and of each one followed before, as
long as the task lists it, else until its report. With none of them, the one
that spoke last is read: its phase ended before the first look. One that an
earlier setup set aside is not. What the ledger could not take, GitHub out of
reach for instance, is told once, the whole message in the event; each look
tries again, and the event that names the entries then wakes nobody. For a task
led alone, nothing is recorded.

What wakes: a task that becomes done, dropped, ready, blocked or unready; a
pull request merged or closed; a message of a phase, in one of the forms of
``SPHarness/docs/led-phase.md``, "The messages", that ended its turn and that
no ``SendMessage`` of the turn delivered, a process's excepted; a session
stopped or gone, or a phase silent for over an hour, when the phase was at
work; API mode to propose; the return to quota mode; a new step of the cost on
the credits; six failed looks in a row, once until a look succeeds. What is
only told, with the next wake-up: a pull request opened, a change of phase, a
task that starts to run or is added to the epic, a message that was delivered
or is a process's, a session stopped or gone that was not at work.

A phase is **at work** unless it waits or the user leads it: Claude Code itself
stops a session left idle for hours. It waits on a question card, or once a
turn it asked or reported, until its orchestrator writes to it, or its user
takes it over: what else it says to the user meanwhile changes nothing. Its
silence wakes once, and its stop once more. Only the task's current session is
watched (``current``, ``epic_state.py``), and, once the task is in its next
phase, the one of the phase before, until a session or a run of the next one is
there: its report comes after the hand-off. One run as a process wakes for a
silent turn only: the background command that runs it ends with its turn. The
time that the Mac slept, as ``wait`` saw it, is no silence.

The first look, with no file, gives what stands and would otherwise never be
said: a message that ended a turn, a silent phase, API mode to propose.

A look that reads only a part counts as failed, and changes nothing but what it
tells of a message; so does one of which a command does not answer within a
minute. One that ``wait`` started on a message, before its time, is not counted
among the failed ones. The state is one file of this machine,
``.sph/epics/<prefix>-<N>.watch.json`` of the main checkout, never committed,
written and read here only, under a lock.

Exit codes: 0; 2, ``{"error", "detail"}``: bad arguments, project settings or a
file of the watch that cannot be used, or, for ``look`` alone, a look that failed.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import api_mode  # type: ignore[import-not-found]
import epic_ledger  # type: ignore[import-not-found]
import epic_state  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import led_phase  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import quota  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from epic_docs import Epic, Failure, Parser  # type: ignore[import-not-found]
from launchers import sessions, transcripts  # type: ignore[import-not-found]
from launchers.phases import REPORT_LINE, WAITING_LINES, deciding_line  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    atomic_write,
    get_main_worktree,
    output_json,
    read_object,
    time_limit,
)

LOOK_EVERY = timedelta(minutes=3)
MEASURE_EVERY = timedelta(minutes=30)
GATHER = timedelta(minutes=4)
# The reviewers of a phase run as one command, silent for up to 45 minutes: less than an hour is no sign.
SILENCE = timedelta(hours=1)
# What a command of a look may take: the file is locked meanwhile.
COMMAND_S = 60.0
# ``wait`` was not seen running for so long: the machine slept.
ASLEEP = timedelta(minutes=10)
# So many failed looks in a row are an event.
OUTAGE = 6
# How often ``wait`` reads its file: what ``look`` gave meanwhile, or another ``wait``; and the sizes of the
# conversations that it follows.
TICK_S = 5

pause = time.sleep  # the tests' own

STATUSES = {
    "done": "is done",
    "dropped": "was dropped: its issue is closed as not planned",
    "ready": "is ready to start",
    "blocked": "is blocked",
    "unready": "is unready: its labels declare no complete lane",
}


class _UnreadError(Exception):
    """A look that could not read everything."""


@dataclass(frozen=True)
class Watch:
    """The watch of one epic, or of one task led alone."""

    issue: int
    names: task_names.TaskNames
    main: Path

    @property
    def path(self) -> Path:
        """Its file, beside the directory where the epic's documents are edited."""
        return self.main / f"{self.names.epic_work_dir(self.issue)}.watch.json"

    @property
    def repo(self) -> api_mode.Repository:
        return api_mode.Repository(self.main)


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #


_EMPTY = {"next": 1, "watch": None, "failed": 0, "measured": None, "awake": None, "events": [], "seen": None}


def _valid(data: dict[str, Any]) -> bool:
    """Whether ``data`` is what :func:`_load` returns: ``next``, the id of the next event; ``watch``, the ``wait`` that
    runs; ``failed``, how many looks failed in a row; ``measured``, when the quota was last; ``awake``, when the machine
    was last seen to have slept; ``events``, those not handled; ``seen``, the last look, ``None`` before the first."""
    try:
        times = [data["measured"], data["awake"], *(event["at"] for event in data["events"])]
        return (
            all(at is None or datetime.fromisoformat(at).tzinfo is not None for at in times)
            and all(isinstance(event["id"], int) and {"task", "wakes", "text", "given"} <= set(event)
                    for event in data["events"])
            and isinstance(data["next"], int)
            and isinstance(data["failed"], int)
            and "watch" in data
            and (data["seen"] is None or {"tasks", "mode", "propose", "step"} <= set(data["seen"]))
        )  # fmt: skip
    except KeyError, TypeError, ValueError:
        return False


def _load(watch: Watch) -> dict[str, Any]:
    try:
        return read_object(watch.path, {**_EMPTY, "events": []}, _valid)
    except ValueError as exc:
        raise Failure("the file of the watch cannot be used", str(exc)) from None


@contextlib.contextmanager
def _changing(watch: Watch) -> Iterator[dict[str, Any]]:
    """The file's content, written back at the end under its lock; left as it was when the block raises."""
    with sessions.locked(watch.path):
        data = _load(watch)
        yield data
        try:
            atomic_write(watch.path, json.dumps(data, indent=2) + "\n")
        except OSError as exc:
            raise Failure("the file of the watch cannot be used", f"{watch.path}: {exc}") from None


def _add(data: dict[str, Any], task: int | None, wakes: bool, text: str, *, at_once: bool = False) -> None:
    """``at_once``: when it wakes, ``wait`` gathers nothing before it gives it."""
    event = {"id": data["next"], "task": task, "wakes": wakes, "text": text, "at_once": at_once}
    data["events"].append({**event, "at": quota.now().isoformat(), "given": False})
    data["next"] += 1


def _told(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [{key: event[key] for key in ("id", "task", "wakes", "text")} for event in data["events"]]


# --------------------------------------------------------------------------- #
# One look
# --------------------------------------------------------------------------- #


def _read(watch: Watch) -> tuple[dict[str, Any], dict[str, Any]]:
    """The state, ``epic_state.state``'s, and what stands of the mode and the cost; :class:`_UnreadError` when a part of
    them cannot be read."""
    try:
        with time_limit(COMMAND_S):
            state = epic_state.state(watch.issue, watch.names, watch.main, alone=True, brief=True)
        standing = api_mode.standing(watch.repo, watch.issue)
    except (Failure, api_mode.Refused) as exc:
        raise _UnreadError(f"{exc.error}: {exc.detail}") from None
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        raise _UnreadError(f"git or gh could not be run: {str(exc) or repr(exc)}") from None
    if any(task["sessions"] is None for task in state["tasks"]):
        raise _UnreadError("the open sessions could not be read (claude agents --json)")
    return state, standing


def _look(watch: Watch, *, strict: bool = False, count: bool = True, alive: datetime | None = None) -> bool:
    """Look, keep what changed, and say whether it could read everything. One that could not raises, with ``strict``,
    and changes nothing; else it only tells the messages of the phases that it finds, and is counted, with ``count``.
    ``alive`` is when the watch was last seen running, now when it has just started.

    The lock is held while it reads: a look that began first would else write its older state over a newer one, and
    give what it undoes as events.
    """
    failed, alive = None, alive or quota.now()
    with _changing(watch) as data:
        try:
            state, standing = _read(watch)
        except _UnreadError as exc:
            if strict:
                raise
            failed = str(exc)
        if quota.now() - alive > ASLEEP:
            data["awake"] = quota.now().isoformat()
        if failed is not None:
            data["failed"] += count
            if count and data["failed"] == OUTAGE:
                _add(data, None, True, f"the last {OUTAGE} looks failed, the watch goes on: {failed}")
        else:
            data["failed"] = 0
            _compare(watch, data, state, standing)
        _record(watch, data, failed)
    return failed is None


def _compare(watch: Watch, data: dict[str, Any], state: dict[str, Any], standing: dict[str, Any]) -> None:
    """Add to ``data`` what differs from its last look, then keep this one."""
    before, whole = data["seen"], state["documents"] is not None
    tasks = {}
    launched = sessions.leaders(directory) if (directory := sessions.sessions_dir(watch.main)) else {}
    for task in state["tasks"]:
        number = task["number"]
        old = None if before is None else before["tasks"].get(str(number))

        def add(wakes: bool, text: str, number: int = number) -> None:
            _add(data, number, wakes, text)

        if before is not None and old is None:
            add(False, f"#{number} ({task['title']}) was added to the epic: {task['status']}")
        elif old is not None:
            _compare_task(task, old, add)
        tasks[str(number)] = {
            "status": task["status"],
            "phase": task["phase"],
            "last_phase": task["phase"] or (None if old is None else old.get("last_phase", old["phase"])),
            "pr": task["pr"],
            "session": _compare_session(task, old, launched, data["awake"], add, recorded=whole),
            "conversations": _followed(task, old) if whole else {},
        }
    if standing["propose"] and not (before and before["propose"]):
        _add(data, None, True, "API mode is to be proposed: the subscription needs sparing")
    if before is not None and (before["mode"], standing["mode"]) == (api_mode.CREDITS, api_mode.SUBSCRIPTION):
        why = f": {standing['back']}" if standing["back"] else ""
        said = f"the phases are back in quota mode{why}. Those that start now run on the subscription"
        _add(data, None, True, said)
    if before is not None and standing["step"] > before["step"]:
        _add(
            data,
            None,
            True,
            f"what the {'epic' if whole else 'task'} spent on the API credits has passed ${standing['step']}",
        )
    data["seen"] = {"tasks": tasks, **standing}


def _compare_task(task: dict[str, Any], old: dict[str, Any], add: Callable[[bool, str], None]) -> None:
    name, status, phase = f"#{task['number']} ({task['title']})", task["status"], task["phase"]
    starts = status != old["status"] and status == "running"
    if starts:
        add(False, f"{name} runs{'' if phase is None else f': {phase}'}")
    elif status != old["status"]:
        # One of another repository is told as text already.
        named = [*task["open_blockers"], *task["abandoned_blockers"]]
        blockers = [f"#{each}" if isinstance(each, int) else each for each in named]
        by = f" by {', '.join(blockers)}" if status == "blocked" and blockers else ""
        add(True, f"{name} {STATUSES[status]}{by}")
    if phase is not None and phase != old["phase"] and not starts:
        add(False, f"{name} is now in the phase {phase}")
    pr, known = task["pr"], old["pr"]
    if pr is not None and (known is None or (pr["number"], pr["state"]) != (known["number"], known["state"])):
        opened = pr["state"] == "OPEN"
        what = "is open" if opened else "was merged" if pr["state"] == "MERGED" else "was closed unmerged"
        add(not opened, f"the pull request of {name} {what}: {pr['url']}")


def _at_work(work: str | None, session: dict[str, Any], launched: dict[str, Any]) -> bool:
    """Whether nobody waits for this phase, nor leads it by hand. A conversation that cannot be read is at work: a
    phase that died and is not told is lost. A session that no message of an orchestrator reached is the user's, but
    one that the launch of a led phase started."""
    leader = None if work is None else led_phase.leader(Path(work), session["session_id"])
    if leader == "user" or (leader is None and session["id"] not in launched):
        return False
    return not transcripts.waits(session["session_id"], led_phase.of_the_orchestrator)


def _is_silent(last: str, *since: str | None) -> bool:
    """Whether the last event, at ``last``, is over an hour old, counted from each time of ``since`` that is known."""
    try:
        return all(quota.now() - datetime.fromisoformat(at) > SILENCE for at in (last, *since) if at)
    except TypeError, ValueError:
        return False


def _key(session: dict[str, Any]) -> str:
    """What names a session from one look to the next: its short id, which outlives a ``/clear``, when it has one."""
    return session["id"] or session["session_id"]


def _watched(task: dict[str, Any], known: dict[str, Any] | None) -> dict[str, Any] | None:
    """The task's current session; with none, the ``known`` one as long as the task holds it, a phase whose report
    comes after its hand-off. A process is not followed so: its end has woken the session that leads."""
    current = next((entry for entry in task["sessions"] if entry["current"]), None)
    if current is not None or known is None or known["process"]:
        return current
    held = (entry for entry in task["sessions"] if entry["kind"] == "session" and not entry["set_aside"])
    return next((entry for entry in held if _key(entry) == _key(known)), None)


def _compare_session(
    task: dict[str, Any],
    old: dict[str, Any] | None,
    launched: dict[str, Any],
    awake: str | None,
    add: Callable[[bool, str], None],
    *,
    recorded: bool,
) -> dict[str, Any] | None:
    """Add what the session of the task gives, but the questions and reports that are ``recorded``
    (:func:`_record`), and return what to keep of it: ``first``, when it was first seen, from
    which a silence counts when nothing it said can be read; ``last``, when its last event was; ``working``, since when its process was seen at work, ``""`` when it already was at the first look, ``None`` when
    it is not; ``quiet``, whether its silence, or its stop in the middle of its work, was told."""
    known = None if old is None else old["session"]
    session = _watched(task, known)
    if session is None:
        if known is not None and old is not None:
            _gone(task, known, launched, add)
        return None
    process = session["kind"] == "process"
    stopped, last = session["status"] == "stopped", (session["last"] or {}).get("at")
    same, now = known is not None and _key(known) == _key(session), quota.now().isoformat()
    first = known["first"] if same else now
    # A session that spoke since the last look has a new silence, or a new stop, to tell.
    told = same and known["quiet"] and known["last"] == last
    turn = None if process else transcripts.last_turn(session["session_id"])
    named = _named(task["number"], session["session_id"], session["name"], process)
    since = "it said nothing" if last is None else f"its last event was at {last}"
    working, stops = None, False
    if process:
        if session["status"] == "working":
            before = known["working"] if same else None
            working = before if before is not None else "" if known is None else now
        quiet = working is not None and (told or _is_silent(last or first, awake, working))
    else:
        stops = stopped and (not known["stopped"] or known["last"] != last if same else old is not None)
        quiet = _at_work(task["worktree"], session, launched) and (stops or told or _is_silent(last or first, awake))
    if quiet and (stops or not told):
        add(True, f"{named} {'has stopped' if stopped else 'is silent'} in the middle of its work: {since}")
    elif stops:
        add(False, f"{named} has stopped: {since}")
    message = None
    if turn is not None and turn.ended and (line := deciding_line(turn.text or "")):
        message = turn.mark
        if (known is None or message != known["message"]) and not (recorded and line in WAITING_LINES):
            reached = (
                "a message sent to you" if turn.delivered else "a message that did not reach you: read its last one"
            )
            add(not turn.delivered, f"{named} ended its turn on {line}, {reached}")
    return {
        "id": session["id"],
        "session_id": session["session_id"],
        "name": session["name"],
        "process": process,
        "stopped": stopped,
        "first": first,
        "last": last,
        "working": working,
        "quiet": quiet,
        "message": message or (known["message"] if known is not None else None),
    }


def _named(task: int, conversation: str, name: str | None, process: bool) -> str:
    return f"{f'the process {conversation}' if process else f'the session "{name}"'} of #{task}"


def _gone(
    task: dict[str, Any], known: dict[str, Any], launched: dict[str, Any], add: Callable[[bool, str], None]
) -> None:
    """The session ``known`` was watched, and the task has none to watch. It is gone when nothing of the task holds it
    any more: the finish of the task and a rebuilt worktree set it apart."""
    held = {entry[key] for entry in task["sessions"] for key in ("id", "session_id")}
    if known["process"] or _key(known) in held or task["status"] != "running":
        return
    at_work = _at_work(task["worktree"], known, launched)
    where = "in the middle of its work" if at_work else "after its work"
    stop_told = known["stopped"] and known["quiet"]
    add(
        at_work and not stop_told,
        f'the session "{known["name"]}" of #{task["number"]} is gone {where}: nothing lists it any more',
    )


# --------------------------------------------------------------------------- #
# The messages of the phases of an epic
# --------------------------------------------------------------------------- #


def _followed(task: dict[str, Any], old: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """The conversations of the task whose messages are recorded, by their own id, which a ``/clear`` changes:
    ``named``, what an event calls it; ``process``; ``read``, whether to read it now; ``mark``, that of the last
    message recorded, or of the turn from which it is followed; ``listed``, whether the task lists it; ``report``, whether
    a report was the last one recorded since it does not: one before may be followed by the report of the finish;
    ``told``, the marks of those told, and not recorded yet."""
    new: dict[str, Any] = {"process": False, "mark": None, "report": False, "told": []}
    kept: dict[str, dict[str, Any]] = {}
    if old is not None and "conversations" in old:
        kept = {conversation: dict(one) for conversation, one in old["conversations"].items()}
    elif old is not None and (known := old["session"]) is not None and known["session_id"] is not None:
        # A file from before the messages were recorded: what it told was handled by hand.
        named = _named(task["number"], known["session_id"], known["name"], known["process"])
        kept[known["session_id"]] = {**new, "named": named, "process": known["process"], "mark": known["message"]}
    taken_over = {entry["session_id"] for entry in task["sessions"] if entry["status"] == "taken over"}
    listed: dict[str, dict[str, Any]] = {}
    for entry in task["sessions"]:
        # A run taken over is a session again, under the same id.
        if entry["session_id"] is not None and entry["status"] != "taken over":
            listed.setdefault(entry["session_id"], entry)
    late = None if kept or any(entry["current"] for entry in listed.values()) else _ended_before(task, listed)
    for conversation, entry in listed.items():
        if entry["current"] or conversation in kept or conversation == late:
            # During its finish, which deletes the record of the task, a working run is listed as a session.
            run = conversation not in taken_over and kept.get(conversation, new)["process"]
            process = entry["kind"] == "process" or run
            named = _named(task["number"], conversation, entry["name"], process)
            kept[conversation] = {**kept.get(conversation, new), "named": named, "process": process}
    for conversation, one in kept.items():
        turn = transcripts.last_turn(conversation) if conversation == late else None
        if turn is not None and turn.delivered:
            one["mark"] = turn.mark
        if one["mark"] is None:
            one["mark"] = transcripts.starting_mark(conversation, led_phase.of_the_orchestrator)
        one["listed"] = conversation in listed
        one["report"] = one["report"] and not one["listed"]
        one["read"] = not listed[conversation]["set_aside"] if conversation in listed else not one["report"]
    return kept


def _ended_before(task: dict[str, Any], listed: dict[str, dict[str, Any]]) -> str | None:
    """The conversation of a running task that no look has followed and that has none to watch: that of its last phase,
    which ended and handed off before the first look. What it sent was handled by the one who led it."""
    if task["status"] != "running":
        return None
    spoke = {name: entry["last"]["at"] for name, entry in listed.items() if entry["last"] and not entry["set_aside"]}
    return max(spoke, key=lambda name: spoke[name] or "", default=None)


def _to_read(data: dict[str, Any]) -> Iterator[tuple[int, dict[str, Any], str, dict[str, Any]]]:
    """Each conversation to read, as the last look kept it: its task's number, its task, its id and what is kept."""
    for number, task in (data["seen"] or {"tasks": {}})["tasks"].items():
        for conversation, kept in task.get("conversations", {}).items():
            if kept["read"]:
                yield int(number), task, conversation, kept


def _record(watch: Watch, data: dict[str, Any], failed: str | None) -> None:
    """Write in the ledger the messages of the phases since the last ones, and add the event of each. ``failed`` is why
    the look could not read everything: the ledger, which may need GitHub too, is then not tried."""
    found = [
        (number, kept, turns, [epic_ledger.Received(number, turn.mark, turn.text, phases) for turn in turns])
        for number, task, conversation, kept in _to_read(data)
        for phases in [(task["phase"], task["last_phase"])]
        if (turns := transcripts.messages(conversation, kept["mark"], led_phase.of_the_orchestrator))
    ]
    if not found:
        return
    held: list[list[list[dict[str, Any]]]] = []
    if failed is None:
        try:
            epic = Epic(watch.issue, watch.names, watch.main, task_base.setting(watch.main, watch.names))
            with time_limit(COMMAND_S):
                held = epic_ledger.record(epic, [received for *_, received in found])
        except Failure as exc:
            failed = f"{exc.error}: {exc.detail}"
        except (OSError, subprocess.SubprocessError) as exc:
            failed = f"git or gh could not be run: {str(exc) or repr(exc)}"
    for index, (number, kept, turns, _received) in enumerate(found):
        told = kept["told"]
        for place, turn in enumerate(turns):
            wakes, line = not kept["process"] and not turn.delivered, deciding_line(turn.text)
            if failed is None:
                entries = held[index][place]
                names = ", ".join(entry["id"] for entry in entries) or "already there"
                unread = ", which could not be read" if any(map(epic_ledger.unread, entries)) else ""
                text = f"{kept['named']} ended its turn on {line}{unread}. In the ledger: {names}"
                _add(data, number, wakes and turn.mark not in told, text, at_once=any(map(epic_ledger.urgent, entries)))
            elif turn.mark not in told:
                kept["told"] = [*kept["told"], turn.mark]
                text = (
                    f"{kept['named']} ended its turn on {line}, which is not in the ledger yet: {failed}. The message:"
                )
                _add(data, number, wakes, f"{text}\n\n{turn.text}", at_once=True)
        if failed is None:
            over = not kept["listed"] and deciding_line(turns[-1].text) == REPORT_LINE
            kept |= {"mark": turns[-1].mark, "report": over, "told": []}


class _Sizes:
    """The sizes of the conversations that ``wait`` follows between two looks."""

    def __init__(self) -> None:
        self._paths: dict[str, Path] = {}
        self._last: dict[str, int] = {}
        self._read: dict[str, int] = {}

    def _size(self, conversation: str) -> int:
        """-1 when its file is not there. Its place is looked for once: that reads all the folders of Claude Code."""
        try:
            return self._paths[conversation].stat().st_size
        except KeyError, OSError:
            path = transcripts.conversation_file(conversation)
        if path is None:
            return -1
        self._paths[conversation] = path
        try:
            return path.stat().st_size
        except OSError:
            return -1

    def spoke(self, data: dict[str, Any]) -> bool:
        """Whether a phase ended its turn on a question or a report that no look has seen: a conversation is read once
        it has changed, then rested from one call to the next."""
        found = False
        for _number, _task, conversation, kept in _to_read(data):
            size = self._size(conversation)
            rests, self._last[conversation] = self._last.get(conversation) == size, size
            if not rests or self._read.get(conversation) == size:
                continue
            self._read[conversation] = size
            turn = transcripts.last_turn(conversation)
            if turn is not None and turn.ended and deciding_line(turn.text or "") in WAITING_LINES:
                found = found or turn.mark not in (kept["mark"], *kept["told"])
        return found


# --------------------------------------------------------------------------- #
# The commands
# --------------------------------------------------------------------------- #


def _measure(watch: Watch) -> None:
    """Measure the use of the subscription when the last measure is old: what it changes is in the mode's file, which
    each look reads. The time is kept with the state: a watch started again at each wake-up measures no more often."""
    with _changing(watch) as data:
        last = data["measured"]
        if last is not None and quota.now() - datetime.fromisoformat(last) < MEASURE_EVERY:
            return
        data["measured"] = quota.now().isoformat()
    # A file of the mode that cannot be read fails the look that follows.
    with contextlib.suppress(api_mode.Refused, OSError, subprocess.SubprocessError):
        api_mode.check(watch.repo)


def wait(watch: Watch) -> dict[str, Any]:
    with epic_state.watching(watch.issue, watch.names, watch.main):
        return _wait(watch)


def _wait(watch: Watch) -> dict[str, Any]:
    own, sizes = uuid.uuid4().hex, _Sizes()
    with _changing(watch) as data:
        data["watch"] = own
        for event in data["events"]:
            event["given"] = False
    looked, due, alive = None, quota.now(), quota.now()
    while True:
        # Read again after a look too: another ``wait`` may have started meanwhile.
        data = _load(watch)
        if data["watch"] != own:
            return {"status": "replaced", "events": []}
        if quota.now() - alive > ASLEEP:  # kept at once: a ``look`` may come before this one's own
            with _changing(watch) as data:
                data["awake"] = quota.now().isoformat()
            alive = quota.now()
        timely = quota.now() >= due
        if timely or sizes.spoke(data):
            if timely:
                _measure(watch)
            started = quota.now()
            # One that a message started, and that fails, leaves the next one at its time.
            if _look(watch, count=timely, alive=alive) or timely:
                looked, due = started, started + LOOK_EVERY
            alive = quota.now()
            continue
        fresh = [event for event in data["events"] if event["wakes"] and not event["given"]]
        if fresh:
            gathered = min(datetime.fromisoformat(event["at"]) for event in fresh) + GATHER
            if any(event.get("at_once") for event in fresh) or (looked is not None and looked >= gathered):
                return {"status": "events", "events": _told(data)}
            due = min(due, gathered)
        alive = quota.now()
        pause(TICK_S)


def look(watch: Watch) -> dict[str, Any]:
    try:
        _look(watch, strict=True)
    except _UnreadError as exc:
        raise Failure("the look failed", str(exc)) from None
    with _changing(watch) as data:
        for event in data["events"]:
            event["given"] = True
        return {"events": _told(data)}


def handled(watch: Watch, through: int) -> dict[str, Any]:
    with _changing(watch) as data:
        data["events"] = [event for event in data["events"] if event["id"] > through]
        return {"left": len(data["events"]), "watch": epic_state.watched(watch.issue, watch.names, watch.main)}


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = Parser(description="Watch the phases of an epic, or of a task led alone, with no call of a model.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, says in (
        ("wait", "look until there is something to do, then say what"),
        ("look", "look once, now, and give every event not handled"),
        ("handled", "never give the events up to an id again"),
    ):
        command = commands.add_parser(name, help=says)
        command.add_argument(
            "--issue", type=issue_links.positive, required=True, help="the epic, or the task led alone"
        )
        if name == "handled":
            command.add_argument("--through", type=int, required=True, help="the id of the last event handled")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _parse(argv)
        watch = Watch(args.issue, task_names.require_names(), get_main_worktree())
        if args.command == "handled":
            answer = handled(watch, args.through)
        else:
            answer = wait(watch) if args.command == "wait" else look(watch)
    except Failure as failure:
        output_json({"error": failure.error, "detail": failure.detail})
        return 2
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        output_json({"error": "git could not be run", "detail": str(exc) or repr(exc)})
        return 2
    output_json(answer)
    return 0


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
