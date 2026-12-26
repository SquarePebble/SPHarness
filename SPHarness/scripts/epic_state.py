#!/usr/bin/env python3
"""Where an epic stands: its tasks, what is ready to start, what runs, what waits. Read-only.

Usage::

    python SPHarness/scripts/epic_state.py --issue <N> [--task <T>]... [--full]

Run it from any checkout. Nothing stores this state: it is read from GitHub,
from git and from the open sessions each time, so a session that takes the epic
over finds the same answer. The page ``SPHarness/docs/lead-epic.md`` says what
to do with it.

**Three forms**, which differ by ``tasks``. ``--full`` gives every task whole, as
the list below says. ``--task``, repeatable, gives the tasks that it names, whole.
With neither, the **short form**, what each step of the round reads:

- ``tasks`` holds every task that is not ``done`` nor ``dropped``, and one that is
  while its worktree exists or a session of it is open: its finish may still ask.
  ``finished``, ``{"done", "dropped"}``, counts them all, those included;
- a task has ``number``, ``title``, ``status``, then, when it is neither ``null``
  nor empty, ``open_blockers``, ``abandoned_blockers``, ``phase``, ``pr`` and
  ``sessions``; a ``running`` one always has ``worktree``, ``null`` included.
  ``sessions`` stays ``null`` when the sessions could not be read;
- ``sessions`` leaves out each entry that is not open (``stopped``, ``ended``,
  ``taken over``), is not ``current`` and has no ``resume``. An entry has ``kind``,
  ``status`` and ``last``, whose ``text`` is cut at 200 characters, ``…`` added;
  then, when it is neither ``null`` nor false, ``id``, ``session_id``, ``name``,
  ``account``, ``set_aside``, ``current`` and ``resume``.

JSON:

- ``issue``, ``title``, ``documents`` (their directory on the base branch);
- ``at_once``, ``stronger_model`` and ``phases``, the settings
  ``epic_tasks_at_once``, ``epic_stronger_model`` and ``epic_phases``; ``models``, the families of models from the weakest
  to the strongest;
- ``account``: what pays for the phases that start now, the mode's
  (``api_mode.py``): ``"credits"``, which wins over ``phases``, or
  ``"subscription"``;
- ``waiting``: the documents' open pull request, ``{"url", "head",
  "ledger_only"}``, ``ledger_only`` true when it changes ``ledger.json`` and
  nothing else; ``null`` when there is none, ``"unknown"`` when GitHub could not
  say;
- ``address``: the name of the session that runs this, which it gives to the
  phases it leads; ``null`` when it has none of its own, with a warning;
- ``ledger``: what is under way between the user and the orchestrator, the
  counts of ``epic_ledger.py summary``: ``{"for_user": {"questions",
  "in_discussion", "todos"}, "for_orchestrator": {"questions", "reports",
  "todos", "unsent"}, "orders", "notice"}``, each the length of its list but ``notice``,
  ``summary``'s own; ``null`` with a warning when the ledger cannot be read;
- ``context``: the conversation of the session that runs this, ``{"tokens",
  "limit"}``: its size at its last request, and the setting
  ``epic_context_limit``, the size from which its user is told to start it
  afresh, ``null`` when the setting is ``false``. ``null`` outside a session of
  Claude Code, and, with a warning, when the conversation cannot be read;
- ``watch``: whether an ``epic_watch.py wait`` of this issue runs on this
  machine: with none, nothing says that a phase asked or reported;
- ``tasks``, in the epic's order: ``number``, ``title``, ``lane``, ``status``,
  ``open_blockers`` (numbers, then ``"<owner>/<repo>#<N>"`` for those of another
  repository), ``abandoned_blockers`` (closed as not planned),
  ``branch``, ``worktree``, ``phase`` (the one pinned in the worktree),
  ``story`` (whether it is there), ``pr`` (``{"number", "url", "state"}``),
  ``changed`` (the paths changed since the task left its base, what is not
  committed or not tracked included), ``sessions`` (those open in the worktree,
  or where it was, open meaning that its process runs; then the sessions of the task's record that are not open,
  ``status`` ``"stopped"``; then the task's phases run as processes, the
  current ones first: ``kind``, ``"session"`` or ``"process"``; ``id``, the
  short one that ``claude rm`` takes, or ``null``; ``session_id``, its
  conversation; ``name``, ``status``, and ``last``, the last thing it said and
  when its last event was, ``{"at", "text"}``, in UTC, ``text`` ``null`` while
  it said nothing; ``set_aside``, true for one that an earlier setup of the task
  left, never the task's current one; ``current``, true for one at most, the
  latest recorded session or run of the task's current phase; ``resume``, the
  command line that resumes it, or ``null``. A process has ``id`` and ``name`` ``null``, and ``status``
  ``"working"``, ``"ended"`` or ``"taken over"``, and ``account``, what pays for
  it, ``null`` when that cannot be read). What does not apply is
  ``null``, or an empty list;
- ``free``: how many tasks may start now, ``at_once`` less the running ones;
- ``warnings``: a blocker that the token cannot see, a stopped session of a
  task's worktree that its record does not hold, which may wait on a question, an ``address`` that would not
  do and why, a ledger or this session's conversation that could not be read, the
  orders in force and the open to-dos of the ledger whose tasks are all over
  (finished, with no worktree left), or, once every task is, all of them, or
  sessions that could not be read: every ``sessions`` is then ``null``, never an
  empty list.

``resume`` is given to a session or a run of the task's current phase, the
one its worktree is pinned to (any phase when there is no worktree), that is
not open and whose conversation Claude Code keeps, when it is set aside or the
latest current one (an older one was left behind on purpose, an earlier phase
is over); a run also has to
have ended, and its last turn not to be cut by a take-over. For a session it is
``next_step.py … --launch --led --resume <id>``, for a run ``run_phase.py …
--resume <session id>``, its message on standard input.

``status`` is the first that applies:

- ``dropped``: closed as not planned;
- ``done``: closed; or its pull request is merged, even while GitHub still shows
  the issue open, unless it was reopened. It blocks no other task;
- ``running``: its branch is on ``origin``, or its worktree exists;
- ``blocked``: a blocker is open, abandoned or hidden;
- ``unready``: its labels declare no complete lane;
- ``ready``.

Exit codes: 0 = done; 1 = the issue is not an epic, or a ``--task`` is not a task
of it; 2 = bad arguments (``--task`` with ``--full`` included), or git,
``gh`` or the project's settings failed (the branches included: without them, a
running task would look ready). 1 and 2 print ``{"error", "detail"}``.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import api_mode  # type: ignore[import-not-found]
import epic_docs  # type: ignore[import-not-found]
import epic_ledger  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import models  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
import what_next  # type: ignore[import-not-found]
from epic_docs import Epic, Failure, changes  # type: ignore[import-not-found]
from launchers import claude  # type: ignore[import-not-found]
from launchers import sessions as records  # type: ignore[import-not-found]
from launchers.phases import PHASE_WORD  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    get_main_worktree,
    last_line,
    output_json,
    run_git,
    worktrees,
)

# The ``status`` of an entry of ``sessions`` that is not open.
NOT_OPEN = ("stopped", "ended", "taken over")
FINISHED = ("done", "dropped")
# How much of a phase's last message the short form gives: the line that opens it, and what it is about.
LAST_CHARACTERS = 200


# --------------------------------------------------------------------------- #
# What GitHub says
# --------------------------------------------------------------------------- #


def _epic(issue: int, alone: bool) -> dict[str, Any]:
    try:
        epic = issue_links.read_epic(issue)
    except issue_links.LinkError as exc:
        raise Failure(f"issue #{issue} could not be read", str(exc)) from None
    if not targets.is_epic(epic["labels"]) and not alone:
        raise Failure("not an epic", f"issue #{issue} has no label {targets.EPIC_LABEL}", code=1)
    return epic


def _pull_requests(branches: list[str]) -> list[dict[str, Any] | None]:
    """The pull request that tells where the task of each branch stands: the open one, else a merged one, else the
    newest. One that cannot be read is an error: a merged task would look like one that runs."""
    try:
        read = issue_links.read_pull_requests(branches)
    except issue_links.LinkError as exc:
        raise Failure("the tasks' pull requests could not be read", str(exc)) from None
    return [
        next((pr for state in ("OPEN", "MERGED") for pr in found if pr["state"] == state), found[0] if found else None)
        for found in read
    ]


# --------------------------------------------------------------------------- #
# What git says
# --------------------------------------------------------------------------- #


def _base(task: dict[str, Any], setting: str, names: task_names.TaskNames) -> str:
    try:
        return task_base.of_task(task["labels"], setting, names)
    except task_base.TaskBaseError as exc:
        raise Failure(f"the base of #{task['number']} could not be read", str(exc)) from None


def _changed(work: Path, base: str) -> list[str]:
    """The paths changed in the worktree since it left ``base``."""
    fork = run_git(["-C", str(work), "merge-base", f"origin/{base}", "HEAD"], check=False)
    if fork.returncode != 0:
        raise Failure(f"git merge-base failed in {work}", last_line(fork))
    return changes(work, fork.stdout.strip())


# --------------------------------------------------------------------------- #
# The state
# --------------------------------------------------------------------------- #


def _watch_lock(issue: int, names: task_names.TaskNames, main: Path) -> Path:
    return main / f"{names.epic_work_dir(issue)}.watch.running"


@contextlib.contextmanager
def watching(issue: int, names: task_names.TaskNames, main: Path) -> Iterator[None]:
    """Say, as long as the block runs, that a watch of ``issue`` runs: a shared lock (``flock``), which a second watch,
    in the place of the first, holds too, and which the system frees however its holder ends. Best-effort."""
    path = _watch_lock(issue, names, main)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a")  # noqa: SIM115 — held across the yield
    except OSError:
        yield
        return
    with handle:
        with contextlib.suppress(OSError):
            fcntl.flock(handle, fcntl.LOCK_SH)
        yield


def watched(issue: int, names: task_names.TaskNames, main: Path) -> bool:
    """Whether a watch of ``issue`` runs on this machine (:func:`watching`)."""
    try:
        with open(_watch_lock(issue, names, main)) as handle:
            # More than once: another script that asks the same holds the lock for an instant.
            for _ in range(3):
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    time.sleep(0.02)
                else:
                    return False
            return True
    except OSError:
        return False


def _ledger(
    epic: Epic, waiting: dict[str, Any] | str | None, tasks: list[dict[str, Any]], warnings: list[str]
) -> dict[str, Any] | None:
    """The counts of the epic's ledger, read where ``waiting``, the documents' open pull request, says; ``None``, said
    in ``warnings``, when it cannot be read. What it leaves open for those of ``tasks`` that are over is said there too."""
    try:
        ledger = epic_ledger.read(epic, None if waiting == "unknown" else waiting is not None)
    except Failure as failure:
        warnings.append(f"the ledger could not be read: {failure.error}: {failure.detail}")
        return None
    left = _left_open(ledger, tasks)
    if left:
        warnings.append(
            f"the ledger still holds {', '.join(left)}, whose tasks are over: lift each order and close each to-do "
            "that is done with"
        )
    return epic_ledger.counts(ledger)


def _left_open(ledger: dict[str, Any], tasks: list[dict[str, Any]]) -> list[str]:
    """The orders in force and the open to-dos whose tasks are all over, finished with no worktree left; all of them once
    every one of ``tasks`` is, those that name no task included."""
    told = epic_ledger.summary(ledger)
    still = [*told["orders"], *told["for_orchestrator"]["todos"], *told["for_user"]["todos"]]
    over = {task["number"] for task in tasks if task["status"] in FINISHED and task["worktree"] is None}
    every = bool(tasks) and len(over) == len(tasks)
    return [entry["id"] for entry in still if every or (entry["tasks"] and over.issuperset(entry["tasks"]))]


def _context(limit: int | None, warnings: list[str]) -> dict[str, int | None] | None:
    """The size of the conversation of the session this runs in, beside its ``limit``; ``None`` outside a session, and,
    said in ``warnings``, when it cannot be read."""
    own = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not own:
        return None
    size = claude.context_size(own)
    if size is None:
        warnings.append("the size of this session's conversation could not be read")
        return None
    return {"tokens": size, "limit": limit}


def _done(task: dict[str, Any], pr: dict[str, Any] | None) -> bool:
    if task["state"] == "closed":
        return task["state_reason"] != "not_planned"
    return pr is not None and pr["state"] == "MERGED" and task["state_reason"] != "reopened"


def _status(task: dict[str, Any], done: bool, running: bool, lane: str, waits: bool) -> str:
    if done:
        return "done"
    if task["state"] == "closed":
        return "dropped"
    if running:
        return "running"
    if waits:
        return "blocked"
    return "ready" if lane else "unready"


def _run_status(run: dict[str, Any]) -> str:
    if run["taken_over"] is not None:
        return "taken over"
    return "working" if records.run_works(run) else "ended"


@dataclass(frozen=True)
class _Where:
    """What the command that resumes a phase of a task names: its worktree, or where it was, its issue and title,
    and its record."""

    work: Path
    issue: int
    title: str
    record: Path | None
    # The phase the worktree is pinned to, the task's current one; ``None`` when it cannot be told (no worktree).
    phase: str | None = None

    def current(self, phase: str) -> bool:
        """Whether ``phase`` is the task's current phase: an earlier one is over, and is never resumed by itself."""
        return self.phase is None or PHASE_WORD.get(phase) == PHASE_WORD.get(self.phase)

    def latest(self, entries: list[dict[str, Any]]) -> dict[str, Any] | None:
        """The latest of ``entries``, recorded sessions or runs, of the task's current phase."""
        return next((entry for entry in reversed(entries) if self.current(entry["phase"])), None)


def _latest(entries: list[dict[str, Any]]) -> dict[str | None, int]:
    """The place of the latest entry of each phase word."""
    return {PHASE_WORD.get(entry["phase"]): index for index, entry in enumerate(entries)}


def _run_resume(where: _Where, run: dict[str, Any]) -> str:
    return shlex.join([
        "python", "SPHarness/scripts/run_phase.py", "--work-dir", str(where.work), "--issue", str(where.issue),
        "--resume", run["session_id"],
    ])  # fmt: skip


def _stopped(
    where: _Where, entries: list[dict[str, Any]], listing: list[dict[str, Any]], record: dict[str, Any]
) -> list[dict[str, Any]]:
    """The sessions of ``record``, current then set aside, that no open session of ``entries`` is; ``listing`` is what
    Claude Code lists, open or not."""
    guard = None if where.record is None else where.record.parent
    current = record["sessions"]
    latest = _latest(current)
    found = []
    for index, (entry, set_aside) in enumerate([*((e, False) for e in current), *((e, True) for e in
                                                records.earlier_sessions(record))]):  # fmt: skip
        conversation = claude.kept_conversation(listing, guard, entry)
        if claude.open_as(entries, entry, conversation) is not None:
            continue
        resumable = conversation is not None and claude.conversation_file(conversation) is not None
        found.append(
            {
                "kind": "session",
                "id": entry["id"],
                "session_id": conversation,
                "name": entry["title"],
                "status": "stopped",
                "last": claude.last_message(conversation),
                "set_aside": set_aside,
                "current": entry is where.latest(current),
                "resume": claude.resume_command(str(where.work), where.issue, where.title, entry, led=True)
                if resumable
                and (
                    where.current(entry["phase"]) and (set_aside or latest.get(PHASE_WORD.get(entry["phase"])) == index)
                )
                else None,
            }
        )
    return found


def _processes(where: _Where, record: dict[str, Any], repo: api_mode.Repository) -> list[dict[str, Any]]:
    """The runs of ``record``, current then set aside."""
    current = records.runs(record)
    latest = _latest(current)
    found = []
    for index, (run, set_aside) in enumerate([*((r, False) for r in current), *((r, True) for r in
                                              records.earlier_runs(record))]):  # fmt: skip
        status = _run_status(run)
        resumable = (
            status == "ended"
            and claude.conversation_file(run["session_id"]) is not None
            and not (where.record is not None and records.cut_by_take_over(where.record, run["session_id"]))
            and where.current(run["phase"])
            and (set_aside or latest.get(PHASE_WORD.get(run["phase"])) == index)
        )
        found.append(
            {
                "kind": "process",
                "id": None,
                "session_id": run["session_id"],
                "name": None,
                "status": status,
                "account": api_mode.account_of(repo, run["session_id"]),
                "last": claude.last_message(run["session_id"]),
                "set_aside": set_aside,
                "current": run is where.latest(current) and run["taken_over"] is None,
                "resume": _run_resume(where, run) if resumable else None,
            }
        )
    return found


def _keep_one_current(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``sessions``, one ``current`` at most: a phase that has a session and a run, which no record orders, goes on in
    the one at work, else in the one that spoke last."""

    def rank(entry: dict[str, Any]) -> tuple[bool, str]:
        return entry["status"] not in ("stopped", "ended"), (entry["last"] or {}).get("at") or ""

    current = max((entry for entry in sessions if entry["current"]), key=rank, default=None)
    for entry in sessions:
        entry["current"] = entry is current
    return sessions


def _sessions(
    where: _Where, listing: list[dict[str, Any]] | None, record: dict[str, Any], repo: api_mode.Repository
) -> list[dict[str, Any]] | None:
    if listing is None:
        return None
    entries = claude.with_process(listing)
    guard = None if where.record is None else where.record.parent
    # Claude Code lists a working ``claude -p`` among its sessions: it is the run, not a session opened by hand. A run
    # taken over is a session again, under the same id, and is listed as one.
    own = {
        run["session_id"] for run in [*records.runs(record), *records.earlier_runs(record)] if run["taken_over"] is None
    }
    earlier = [(entry, records.conversation(guard, entry)) for entry in records.earlier_sessions(record)]
    latest = where.latest(record["sessions"])
    conversation = None if latest is None else claude.kept_conversation(listing, guard, latest)
    opened = [
        {
            "kind": "session",
            "id": entry.get("id"),
            "session_id": spoken,
            "name": entry.get("name"),
            "status": entry.get("status"),
            "last": claude.last_message(spoken),
            "set_aside": any(claude.open_as([entry], each, kept) for each, kept in earlier),
            "current": current,
            "resume": None,
        }
        for entry in entries
        if claude.open_in(str(where.work), entry) and entry.get("sessionId") not in own
        for current in [latest is not None and claude.open_as([entry], latest, conversation) is not None]
        # The conversation it goes on in, which a ``/clear`` changes, and which the listing may not say.
        for spoken in [conversation if current else entry.get("sessionId")]
    ]
    return _keep_one_current(opened + _stopped(where, entries, listing, record) + _processes(where, record, repo))


def state(
    issue: int, names: task_names.TaskNames, main: Path, *, alone: bool = False, brief: bool = False
) -> dict[str, Any]:
    """The JSON of :func:`main`. With ``alone``, an issue that is no epic is a task led alone: the one of ``tasks``,
    with no ``documents``, ``waiting``, ``ledger`` nor ``context``. With ``brief``, what is long to read is left out:
    these three last are ``null``, and each ``changed`` is empty. Raises :class:`Failure`, or
    ``project_settings.SettingsError``."""
    at_once = project_settings.epic_tasks_at_once(main)
    stronger = project_settings.epic_stronger_model(main)
    phases = project_settings.epic_phases(main)
    context_limit = project_settings.epic_context_limit(main)
    repo = api_mode.Repository(main)
    account, unread = api_mode.current(repo)
    setting = task_base.setting(main, names)
    places = project_settings.worktrees_dir(main)

    epic = _epic(issue, alone)
    whole = targets.is_epic(epic["labels"])
    remote = what_next.task_branches()
    if isinstance(remote, str):
        raise Failure("the branches could not be read", remote)
    made = worktrees(main)
    if made is None:
        raise Failure("the worktrees could not be read", "git worktree list failed")
    tasks = epic["tasks"] if whole else [epic["own"]]
    prs = _pull_requests([names.branch(task["number"]) for task in tasks])
    listing = claude.listing()
    warnings = [] if listing is not None else ["the open sessions could not be read (claude agents --json)"]
    if unread is not None:
        warnings.append(unread)
    address, why = claude.leader_address(listing)
    if why is not None and listing is not None:
        warnings.append(why)

    done = {task["number"] for task, pr in zip(tasks, prs, strict=True) if _done(task, pr)}
    kept = records.sessions_dir(main)  # one git call for every task's record
    told = []
    for task, pr in zip(tasks, prs, strict=True):
        number = task["number"]
        branch = names.branch(number)
        work = made.get(branch)
        if work is not None and not work.is_dir():
            work = None
        lane = targets.parse_axes(task["labels"])["lane"]
        record_path = None if kept is None else kept / names.sessions_record(number)
        record = records.read(record_path)[0]
        warnings += [
            f"#{number}: {line}"
            for line in claude.stopped_unrecorded(listing or [], str(work or places / branch), record, kept)
        ]
        waits_for = [ref for ref in task["blocked_by"] if ref["number"] not in done]
        open_blockers = [ref["number"] for ref in waits_for if ref["state"] != "closed"]
        open_blockers += [issue_links.shown(ref) for ref in task["outside_blockers"]]
        abandoned = [ref["number"] for ref in waits_for if ref["state_reason"] == "not_planned"]
        hidden = task["hidden_blockers"]
        status = _status(
            task,
            done=number in done,
            running=number in remote or work is not None,
            lane=lane,
            waits=bool(open_blockers or abandoned or hidden),
        )
        if status == "blocked" and hidden:
            warnings.append(f"#{number} has a blocker this token cannot see")
        told.append(
            {
                "number": number,
                "title": task["title"],
                "lane": lane or None,
                "status": status,
                "open_blockers": open_blockers,
                "abandoned_blockers": abandoned,
                "branch": branch if number in remote or work is not None else None,
                "worktree": None if work is None else str(work),
                "phase": None if work is None else claude.pinned_phase(work),
                "story": None if work is None else (work / names.story_path(number)).is_file(),
                "pr": pr,
                "changed": [] if brief or work is None else _changed(work, _base(task, setting, names)),
                "sessions": _sessions(
                    _Where(
                        work or places / branch,
                        number,
                        task["title"],
                        record_path,
                        None if work is None else claude.pinned_phase(work),
                    ),
                    listing,
                    record,
                    repo,
                ),
            }
        )
    running = sum(task["status"] == "running" for task in told)
    full = whole and not brief
    waiting = epic_docs.waiting(names, issue) if full else None
    ledger = _ledger(Epic(issue, names, main, setting), waiting, told, warnings) if full else None
    # Last: Claude Code may start a command before it has written the request that asked for it.
    context = _context(context_limit, warnings) if full else None
    return {
        "issue": epic["issue"],
        "title": epic["title"],
        "documents": names.epic_dir(issue) if whole else None,
        "at_once": at_once,
        "stronger_model": stronger,
        "phases": phases,
        "account": account,
        "models": list(models.FAMILIES),
        "waiting": waiting,
        "address": address or None,
        "ledger": ledger,
        "context": context,
        "watch": watched(issue, names, main),
        "tasks": told,
        "free": max(0, at_once - running),
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- #
# The short form
# --------------------------------------------------------------------------- #


def _given(entry: dict[str, Any], *keys: str) -> dict[str, Any]:
    """What ``entry`` says under ``keys``, ``null``, false and empty left out."""
    return {key: entry[key] for key in keys if entry.get(key)}


def _is_open(session: dict[str, Any]) -> bool:
    return session["status"] not in NOT_OPEN


def _short_session(session: dict[str, Any]) -> dict[str, Any]:
    last = session["last"]
    if last is not None and last["text"] is not None and len(last["text"]) > LAST_CHARACTERS:
        last = {**last, "text": f"{last['text'][:LAST_CHARACTERS]}…"}
    more = _given(session, "id", "session_id", "name", "account", "set_aside", "current", "resume")
    return {"kind": session["kind"], "status": session["status"], "last": last, **more}


def _short_task(task: dict[str, Any]) -> dict[str, Any]:
    told = {key: task[key] for key in ("number", "title", "status")}
    told |= _given(task, "open_blockers", "abandoned_blockers", "phase", "pr")
    if task["status"] == "running":
        told["worktree"] = task["worktree"]
    if task["sessions"] is None:
        return {**told, "sessions": None}
    kept = [each for each in task["sessions"] if _is_open(each) or each["current"] or each["resume"]]
    return {**told, "sessions": [_short_session(each) for each in kept]} if kept else told


def short(whole: dict[str, Any]) -> dict[str, Any]:
    """The short form of ``whole``, the answer of :func:`state`: what each step of the round reads, names and nesting
    kept."""
    tasks = whole["tasks"]
    shown = [
        task
        for task in tasks
        if task["status"] not in FINISHED or task["worktree"] is not None or any(map(_is_open, task["sessions"] or []))
    ]
    finished = {status: sum(task["status"] == status for task in tasks) for status in FINISHED}
    return {**whole, "tasks": [_short_task(task) for task in shown], "finished": finished}


def _named(whole: dict[str, Any], numbers: list[int]) -> dict[str, Any]:
    """``whole`` with the tasks ``numbers`` alone, in the epic's order."""
    unknown = sorted(set(numbers) - {task["number"] for task in whole["tasks"]})
    if unknown:
        listed = ", ".join(f"#{number}" for number in unknown)
        raise Failure("not a task of the epic", f"#{whole['issue']} has no task {listed}", code=1)
    return {**whole, "tasks": [task for task in whole["tasks"] if task["number"] in numbers]}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise Failure("bad arguments", message)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description="Where an epic stands: its tasks, what is ready, what runs, what waits.")
    parser.add_argument("--issue", type=issue_links.positive, required=True, help="The epic's issue")
    form = parser.add_mutually_exclusive_group()
    form.add_argument(
        "--task", type=issue_links.positive, action="append", help="Give this task alone, whole; may be repeated"
    )
    form.add_argument("--full", action="store_true", help="Give every task whole")
    try:
        args = parser.parse_args(argv)
        result = state(args.issue, task_names.require_names(), get_main_worktree())
        if args.task:
            result = _named(result, args.task)
        elif not args.full:
            result = short(result)
    except Failure as failure:
        output_json({"error": failure.error, "detail": failure.detail})
        return failure.code
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        output_json({"error": "git or gh could not be run", "detail": str(exc) or repr(exc)})
        return 2
    output_json(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
