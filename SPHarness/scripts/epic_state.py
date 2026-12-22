#!/usr/bin/env python3
"""Where an epic stands: its tasks, what is ready to start, what runs, what waits. Read-only.

Usage::

    python SPHarness/scripts/epic_state.py --issue <N>

Run it from any checkout. Nothing stores this state: it is read from GitHub,
from git and from the open sessions each time, so a session that takes the epic
over finds the same answer. The page ``SPHarness/docs/lead-epic.md`` says what
to do with it.

JSON:

- ``issue``, ``title``, ``documents`` (their directory on the base branch);
- ``at_once``, ``stronger_model`` and ``phases``, the settings
  ``epic_tasks_at_once``, ``epic_stronger_model`` and ``epic_phases``; ``models``, the families of models from the weakest
  to the strongest;
- ``waiting``: the documents' open pull request, ``{"url", "head"}``, ``null``
  when there is none, ``"unknown"`` when GitHub could not say;
- ``address``: the name of the session that runs this, which it gives to the
  phases it leads; ``null`` when it has none of its own, with a warning;
- ``ledger``: what is under way between the user and the orchestrator, the
  counts of ``epic_ledger.py summary``: ``{"for_user": {"questions",
  "in_discussion", "todos"}, "for_orchestrator": {"questions", "todos",
  "unsent"}, "orders", "notice"}``, each the length of its list but ``notice``,
  ``summary``'s own; ``null`` with a warning when the ledger cannot be read;
- ``tasks``, in the epic's order: ``number``, ``title``, ``lane``, ``status``,
  ``open_blockers``, ``abandoned_blockers`` (closed as not planned),
  ``branch``, ``worktree``, ``phase`` (the one pinned in the worktree),
  ``story`` (whether it is there), ``pr`` (``{"number", "url", "state"}``),
  ``changed`` (the paths changed since the task left its base, what is not
  committed or not tracked included), ``sessions`` (those open in the worktree,
  or where it was, then the task's phases run as processes: ``kind``,
  ``"session"`` or ``"process"``; ``id``, the short one that ``claude rm``
  takes, or ``null``; ``session_id``, ``name``, ``status``, and ``last``, the
  last thing it said and when its last event was, ``{"at", "text"}``, in UTC,
  ``text`` ``null`` while it said nothing. A process has ``id`` and ``name``
  ``null``, and ``status`` ``"working"``, ``"ended"`` or ``"taken over"``). What
  does not apply is ``null``, or an empty list;
- ``free``: how many tasks may start now, ``at_once`` less the running ones;
- ``warnings``: a blocker that the token cannot see, an ``address`` that would not
  do and why, a ledger that could not be read, or sessions that could not
  be read: every ``sessions`` is then ``null``, never an empty list.

``status`` is the first that applies:

- ``dropped``: closed as not planned;
- ``done``: closed; or its pull request is merged, even while GitHub still shows
  the issue open, unless it was reopened. It blocks no other task;
- ``running``: its branch is on ``origin``, or its worktree exists;
- ``blocked``: a blocker is open, abandoned or hidden;
- ``unready``: its labels declare no complete lane;
- ``ready``.

Exit codes: 0 = done; 1 = the issue is not an epic; 2 = bad arguments, or git,
``gh`` or the project's settings failed (the branches included: without them, a
running task would look ready). 1 and 2 print ``{"error", "detail"}``.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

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

from utils import (  # type: ignore[import-not-found]
    PrReadError,
    get_main_worktree,
    last_line,
    output_json,
    prs_of,
    run_git,
    worktrees,
)

PR_WORKERS = 8


# --------------------------------------------------------------------------- #
# What GitHub says
# --------------------------------------------------------------------------- #


def _epic(issue: int) -> dict[str, Any]:
    try:
        epic = issue_links.read_epic(issue)
    except issue_links.LinkError as exc:
        raise Failure(f"issue #{issue} could not be read", str(exc)) from None
    if not targets.is_epic(epic["labels"]):
        raise Failure("not an epic", f"issue #{issue} has no label {targets.EPIC_LABEL}", code=1)
    return epic


def _pull_request(branch: str) -> dict[str, Any] | None:
    """The pull request that tells where the task of ``branch`` stands: the open one, else a merged one, else the
    newest."""
    found = prs_of(branch, ("number", "url", "state"), "--state", "all", stdin=subprocess.DEVNULL)
    return next(
        (pr for state in ("OPEN", "MERGED") for pr in found if pr["state"] == state), found[0] if found else None
    )


def _pull_requests(branches: list[str]) -> list[dict[str, Any] | None]:
    """:func:`_pull_request` of each branch, read at once. One that cannot be read is an error: a merged task would
    look like one that runs."""
    with ThreadPoolExecutor(max_workers=PR_WORKERS) as pool:
        try:
            return list(pool.map(_pull_request, branches))
        except PrReadError as exc:
            raise Failure("the tasks' pull requests could not be read", str(exc)) from None


def _waiting(branch: str) -> dict[str, str] | str | None:
    try:
        found = prs_of(branch, ("url", "headRefOid"))
    except PrReadError:
        return "unknown"
    return {"url": found[0]["url"], "head": found[0]["headRefOid"]} if found else None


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


def _ledger(epic: Epic, waiting: dict[str, str] | str | None, warnings: list[str]) -> dict[str, Any] | None:
    """The counts of the epic's ledger, read where ``waiting``, the documents' open pull request, says; ``None``, said
    in ``warnings``, when it cannot be read."""
    try:
        return epic_ledger.counts(epic_ledger.read(epic, None if waiting == "unknown" else waiting is not None))
    except Failure as failure:
        warnings.append(f"the ledger could not be read: {failure.error}: {failure.detail}")
        return None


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


def _sessions(where: Path, entries: list[dict[str, Any]] | None, record: dict[str, Any]) -> list[dict[str, Any]] | None:
    if entries is None:
        return None
    runs = records.runs(record)
    # Claude Code lists a working ``claude -p`` among its sessions: it is the run, not a session opened by hand. A run
    # taken over is a session again, under the same id, and is listed as one.
    own = {run["session_id"] for run in runs if run["taken_over"] is None}
    processes = [
        {
            "kind": "process",
            "id": None,
            "session_id": run["session_id"],
            "name": None,
            "status": _run_status(run),
            "last": claude.last_message(run["session_id"]),
        }
        for run in runs
    ]
    return [
        {
            "kind": "session",
            "id": entry.get("id"),
            "session_id": entry.get("sessionId"),
            "name": entry.get("name"),
            "status": entry.get("status"),
            "last": claude.last_message(entry.get("sessionId")),
        }
        for entry in entries
        if claude.open_in(str(where), entry) and entry.get("sessionId") not in own
    ] + processes


def state(issue: int, names: task_names.TaskNames, main: Path) -> dict[str, Any]:
    """The JSON of :func:`main`. Raises :class:`Failure`, or ``project_settings.SettingsError``."""
    at_once = project_settings.epic_tasks_at_once(main)
    stronger = project_settings.epic_stronger_model(main)
    phases = project_settings.epic_phases(main)
    setting = task_base.setting(main, names)
    places = project_settings.worktrees_dir(main)

    epic = _epic(issue)
    remote = what_next.task_branches()
    if isinstance(remote, str):
        raise Failure("the branches could not be read", remote)
    made = worktrees(main)
    if made is None:
        raise Failure("the worktrees could not be read", "git worktree list failed")
    tasks = epic["tasks"]
    prs = _pull_requests([names.branch(task["number"]) for task in tasks])
    entries = claude.open_sessions()
    warnings = [] if entries is not None else ["the open sessions could not be read (claude agents --json)"]
    address, why = claude.leader_address(entries)
    if why is not None and entries is not None:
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
        waits_for = [ref for ref in task["blocked_by"] if ref["number"] not in done]
        open_blockers = [ref["number"] for ref in waits_for if ref["state"] != "closed"]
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
                "changed": [] if work is None else _changed(work, _base(task, setting, names)),
                "sessions": _sessions(
                    work or places / branch,
                    entries,
                    records.read(None if kept is None else kept / names.sessions_record(number))[0],
                ),
            }
        )
    running = sum(task["status"] == "running" for task in told)
    waiting = _waiting(names.epic_docs_branch(issue))
    ledger = _ledger(Epic(issue, names, main, setting), waiting, warnings)
    return {
        "issue": epic["issue"],
        "title": epic["title"],
        "documents": names.epic_dir(issue),
        "at_once": at_once,
        "stronger_model": stronger,
        "phases": phases,
        "models": list(models.FAMILIES),
        "waiting": waiting,
        "address": address or None,
        "ledger": ledger,
        "tasks": told,
        "free": max(0, at_once - running),
        "warnings": warnings,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise Failure("bad arguments", message)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description="Where an epic stands: its tasks, what is ready, what runs, what waits.")
    parser.add_argument("--issue", type=issue_links.positive, required=True, help="The epic's issue")
    try:
        args = parser.parse_args(argv)
        result = state(args.issue, task_names.require_names(), get_main_worktree())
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
