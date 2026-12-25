#!/usr/bin/env python3
"""Watch the phases of an epic with no call of a model, and wake the session that leads it when there is something to do.

Usage, from any checkout, ``<N>`` being an epic or a task led alone::

    python SPHarness/scripts/epic_watch.py wait --issue <N>
    python SPHarness/scripts/epic_watch.py look --issue <N>
    python SPHarness/scripts/epic_watch.py handled --issue <N> --through <id>

``wait`` is a background command of the session that leads: its end wakes the
session. ``SPHarness/docs/lead-epic.md``, "Watch", says when to run each.

- ``wait`` looks every 3 minutes, and measures the use of the subscription
  every 30 (``api_mode.py check``), until an event that wakes is there. It
  gathers what comes within 2 minutes of it, then prints ``{"status",
  "events"}``. ``status`` is ``"events"``, ``events`` being every event not
  handled, those that wake nobody included; or ``"replaced"``, with no event:
  another ``wait`` of the same issue was started. A ``wait`` that starts gives
  every event not handled, whoever was told of it before; one that runs is not
  ended by an event that ``look`` has given meanwhile.
- ``look`` looks once, now, measures nothing, and prints ``{"events"}``, every
  event not handled.
- ``handled`` looks at nothing: the events up to ``<id>`` are never given again.
  It prints ``{"left"}``, the number of the others.

An event is ``{"id", "task", "wakes", "text"}``: ``id`` grows and is never used
twice; ``task`` is ``null`` for the mode, the cost and an outage. It is what
differs from one look to the next, kept until it is handled: what goes away and
comes back is two events.

What wakes: a task that becomes done, dropped, ready, blocked or unready; a pull
request merged or closed; a message of a phase, in one of the forms of
``SPHarness/docs/led-phase.md``, "The messages", that ended its turn and that no
``SendMessage`` of the turn delivered; a session stopped or gone, or a phase
silent for over an hour, when the phase was at work; API mode to propose; the
return to quota mode; a new step of the cost on the credits; six failed looks in
a row, once until a look succeeds. What is only told, with the next wake-up: a
pull request opened, a change of phase, a task that starts to run or is added to
the epic, a message that was delivered, a session stopped or gone that was not
at work.

A phase is **at work** unless its last turn ended on a message in a form or on a
question card, or the user leads it: Claude Code itself stops a session left
idle for hours. Only the task's current session is watched (``current``,
``epic_state.py``). One run as a process gives an event for a silent turn only:
the background command that runs it ends with its turn.

The first look, with no file, gives what stands and would otherwise never be
said: a message that ended a turn, a silent phase, API mode to propose.

A look that reads only a part counts as failed, and changes nothing. The state
is one file of this machine, ``.sph/epics/<prefix>-<N>.watch.json`` of the main
checkout, never committed, written and read here only, under a lock.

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
from typing import Any, NoReturn

import api_mode  # type: ignore[import-not-found]
import epic_state  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import led_phase  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import quota  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from epic_docs import Failure  # type: ignore[import-not-found]
from launchers import claude, sessions  # type: ignore[import-not-found]
from launchers.phases import phase_lines  # type: ignore[import-not-found]

from utils import atomic_write, get_main_worktree, output_json  # type: ignore[import-not-found]

LOOK_EVERY = timedelta(minutes=3)
MEASURE_EVERY = timedelta(minutes=30)
GATHER = timedelta(minutes=2)
# The reviewers of a phase run as one command, silent for up to 45 minutes: less than an hour is no sign.
SILENCE = timedelta(hours=1)
# So many failed looks in a row are an event.
OUTAGE = 6
# How often ``wait`` reads its file: what ``look`` gave meanwhile, or another ``wait``.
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


def _valid(data: Any) -> bool:
    """Whether ``data`` is what :func:`_load` returns: ``next``, the id of the next event; ``watch``, the ``wait`` that
    runs; ``failed``, how many looks failed in a row; ``measured``, when the quota was last; ``events``, those not
    handled; ``seen``, the last look, ``None`` before the first."""
    try:
        times = [event["at"] for event in data["events"]] + [data["measured"] or "2026-01-01T00:00:00+00:00"]
        return (
            all(datetime.fromisoformat(at).tzinfo is not None for at in times)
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
        data = json.loads(watch.path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"next": 1, "watch": None, "failed": 0, "measured": None, "events": [], "seen": None}
    except (OSError, ValueError, RecursionError) as exc:
        raise Failure("the file of the watch cannot be used", f"{watch.path}: {exc}") from None
    if not _valid(data):
        raise Failure(
            "the file of the watch cannot be used", f"{watch.path}: it does not hold what the harness writes there"
        )
    return data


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


def _add(data: dict[str, Any], task: int | None, wakes: bool, text: str) -> None:
    event = {"id": data["next"], "task": task, "wakes": wakes, "text": text}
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
        state = epic_state.state(watch.issue, watch.names, watch.main, alone=True)
        standing = api_mode.standing(watch.repo, watch.issue)
    except (Failure, api_mode.Refused) as exc:
        raise _UnreadError(f"{exc.error}: {exc.detail}") from None
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        raise _UnreadError(f"git or gh could not be run: {str(exc) or repr(exc)}") from None
    if any(task["sessions"] is None for task in state["tasks"]):
        raise _UnreadError("the open sessions could not be read (claude agents --json)")
    return state, standing


def _look(watch: Watch, *, count: bool) -> None:
    """Look, and keep what changed. A look that fails changes nothing, but for the count of them, with ``count``.

    The lock is held while it reads: a look that began first would else write its older state over a newer one, and
    give what it undoes as events.
    """
    failed = None
    with _changing(watch) as data:
        try:
            state, standing = _read(watch)
        except _UnreadError as exc:
            if not count:
                raise
            failed = str(exc)
        if failed is not None:
            data["failed"] += 1
            if data["failed"] == OUTAGE:
                _add(data, None, True, f"the last {OUTAGE} looks failed, the watch goes on: {failed}")
            return
        data["failed"] = 0
        _compare(watch, data, state, standing)


def _compare(watch: Watch, data: dict[str, Any], state: dict[str, Any], standing: dict[str, Any]) -> None:
    """Add to ``data`` what differs from its last look, then keep this one."""
    before = data["seen"]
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
            "pr": task["pr"],
            "session": _compare_session(task, old, launched, add),
        }
    if standing["propose"] and not (before and before["propose"]):
        _add(data, None, True, "API mode is to be proposed: the subscription needs sparing")
    if before is not None and (before["mode"], standing["mode"]) == (api_mode.CREDITS, api_mode.SUBSCRIPTION):
        _add(data, None, True, "the phases are back in quota mode: those that start now run on the subscription")
    if before is not None and standing["step"] > before["step"]:
        whole = "epic" if state["documents"] else "task"
        _add(data, None, True, f"what the {whole} spent on the API credits has passed ${standing['step']}")
    data["seen"] = {"tasks": tasks, **standing}


def _compare_task(task: dict[str, Any], old: dict[str, Any], add: Callable[[bool, str], None]) -> None:
    name, status, phase = f"#{task['number']} ({task['title']})", task["status"], task["phase"]
    starts = status != old["status"] and status == "running"
    if starts:
        add(False, f"{name} runs{'' if phase is None else f': {phase}'}")
    elif status != old["status"]:
        blockers = [f"#{number}" for number in [*task["open_blockers"], *task["abandoned_blockers"]]]
        by = f" by {', '.join(blockers)}" if status == "blocked" and blockers else ""
        add(True, f"{name} {STATUSES[status]}{by}")
    if phase is not None and phase != old["phase"] and not starts:
        add(False, f"{name} is now in the phase {phase}")
    pr, known = task["pr"], old["pr"]
    if pr is not None and (known is None or (pr["number"], pr["state"]) != (known["number"], known["state"])):
        opened = pr["state"] == "OPEN"
        what = "is open" if opened else "was merged" if pr["state"] == "MERGED" else "was closed unmerged"
        add(not opened, f"the pull request of {name} {what}: {pr['url']}")


def _at_work(work: str | None, session: dict[str, Any], turn: claude.Turn | None, launched: dict[str, Any]) -> bool:
    """Whether nobody waits for this phase, nor leads it by hand. A conversation that cannot be read is at work: a
    phase that died and is not told is lost. A session that no message of an orchestrator reached is the user's, but
    one that the launch of a led phase started."""
    leader = None if work is None else led_phase.leader(Path(work), session["session_id"])
    if leader == "user" or (leader is None and session["id"] not in launched):
        return False
    return turn is None or not (turn.ended and (turn.asked or phase_lines(turn.text or "")))


def _is_silent(last: dict[str, Any] | None) -> bool:
    try:
        return last is not None and quota.now() - datetime.fromisoformat(last["at"]) > SILENCE
    except TypeError, ValueError:
        return False


def _compare_session(
    task: dict[str, Any], old: dict[str, Any] | None, launched: dict[str, Any], add: Callable[[bool, str], None]
) -> dict[str, Any] | None:
    """Add what the session of the task's current phase gives, and return what to keep of it: ``quiet``, whether its
    silence, or its stop in the middle of its work, was told."""
    known = None if old is None else old["session"]
    session = next((entry for entry in task["sessions"] if entry["current"]), None)
    if session is None:
        if known is not None and old is not None:
            _gone(task, old, known, launched, add)
        return None
    process = session["kind"] == "process"
    key, stopped = session["id"] or session["session_id"], session["status"] == "stopped"
    same = known is not None and known["key"] == key
    turn = None if process else claude.last_turn(session["session_id"])
    named = f"the process {session['session_id']}" if process else f'the session "{session["name"]}"'
    named = f"{named} of #{task['number']}"
    since = f"its last event was at {session['last']['at']}" if session["last"] else "it said nothing"
    if process:
        quiet, stops = session["status"] == "working" and _is_silent(session["last"]), False
    else:
        stops = stopped and (not known["stopped"] if same else old is not None)
        already = same and stopped and known["quiet"]
        quiet = _at_work(task["worktree"], session, turn, launched) and (
            stops or already or _is_silent(session["last"])
        )
    if quiet and not (same and known["quiet"]):
        add(True, f"{named} {'has stopped' if stopped else 'is silent'} in the middle of its work: {since}")
    elif stops:
        add(False, f"{named} has stopped: {since}")
    message = None
    if turn is not None and turn.ended and (lines := phase_lines(turn.text or "")):
        message = turn.mark or turn.at
        if known is None or message != known["message"]:
            reached = (
                "a message sent to you" if turn.delivered else "a message that did not reach you: read its last one"
            )
            add(not turn.delivered, f"{named} ended its turn on {lines[-1]}, {reached}")
    return {
        "key": key,
        "id": session["id"],
        "session_id": session["session_id"],
        "name": session["name"],
        "process": process,
        "stopped": stopped,
        "quiet": quiet,
        "message": message or (known["message"] if known is not None else None),
    }


def _gone(
    task: dict[str, Any],
    old: dict[str, Any],
    known: dict[str, Any],
    launched: dict[str, Any],
    add: Callable[[bool, str], None],
) -> None:
    """The session ``known`` was the task's current one, and none is. It is gone when nothing of the task holds it any
    more, in the same phase: the next phase, the finish of the task and a rebuilt worktree set it apart."""
    held = {entry[key] for entry in task["sessions"] for key in ("id", "session_id")}
    if known["process"] or known["key"] in held or task["status"] != "running" or task["phase"] != old["phase"]:
        return
    turn = claude.last_turn(known["session_id"])
    wakes = _at_work(task["worktree"], known, turn, launched) and not known["quiet"]
    where = "in the middle of its work" if wakes else "after its work"
    add(wakes, f'the session "{known["name"]}" of #{task["number"]} is gone {where}: nothing lists it any more')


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
    own = uuid.uuid4().hex
    with _changing(watch) as data:
        data["watch"] = own
        for event in data["events"]:
            event["given"] = False
    looked, due = None, quota.now()
    while True:
        data = _load(watch)
        if data["watch"] != own:
            return {"status": "replaced", "events": []}
        if quota.now() >= due:
            _measure(watch)
            looked = quota.now()
            due = looked + LOOK_EVERY
            _look(watch, count=True)
            data = _load(watch)
        waking = [
            datetime.fromisoformat(event["at"]) for event in data["events"] if event["wakes"] and not event["given"]
        ]
        if waking:
            gathered = min(waking) + GATHER
            if looked is not None and looked >= gathered:
                return {"status": "events", "events": _told(data)}
            due = min(due, gathered)
        pause(TICK_S)


def look(watch: Watch) -> dict[str, Any]:
    try:
        _look(watch, count=False)
    except _UnreadError as exc:
        raise Failure("the look failed", str(exc)) from None
    with _changing(watch) as data:
        for event in data["events"]:
            event["given"] = True
        return {"events": _told(data)}


def handled(watch: Watch, through: int) -> dict[str, Any]:
    with _changing(watch) as data:
        data["events"] = [event for event in data["events"] if event["id"] > through]
        return {"left": len(data["events"])}


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise Failure("bad arguments", message)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = _Parser(description="Watch the phases of an epic, or of a task led alone, with no call of a model.")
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
    sys.exit(main())
