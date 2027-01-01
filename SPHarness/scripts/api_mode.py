#!/usr/bin/env python3
"""The account that pays for the phases an orchestrator leads: the person's API credits, or their subscription.

Usage, from any checkout of the repository::

    SPHarness/sph SPHarness/scripts/api_mode.py state
    SPHarness/sph SPHarness/scripts/api_mode.py check
    SPHarness/sph SPHarness/scripts/api_mode.py set credits [--keep]
    SPHarness/sph SPHarness/scripts/api_mode.py set subscription
    SPHarness/sph SPHarness/scripts/api_mode.py decline
    SPHarness/sph SPHarness/scripts/api_mode.py spent --issue <N>

Two modes, one for the whole repository on this machine: "API mode"
(``credits``), in which each phase that an orchestrator starts runs on the
person's API credits, its reviewers included, and "quota mode"
(``subscription``). What the orchestrator does with them is
``SPHarness/docs/leading-a-phase.md``, "API mode and quota mode". A phase that runs
keeps its account.

- ``state`` measures nothing: ``{"mode", "key", "window_ends", "keep",
  "on_credits"}``. ``mode`` is ``"credits"`` or ``"subscription"``, the latter
  with no key command set (``reviewer_api_key_helper``); ``key`` says whether
  one is. ``window_ends``: the time from which API mode may end with no
  shortage seen (``check``); ``keep``: whether the user asked to keep it; both
  ``null`` in quota mode. ``on_credits``: the current runs on the credits of
  every task of the repository, the latest of each phase, not taken over, whose
  last message is no ``[phase: report]``, each ``{"task", "phase",
  "session_id", "status"}`` (``"working"`` or ``"ended"``, its turn).
- ``check`` measures the subscription (``quota.py``), and adds ``use`` (the
  measure in words, ``null`` when it cannot be read), ``sparing`` (whether the
  subscription needs it, ``null`` when nothing says it), ``propose`` (API mode is
  to be proposed to the user), ``returned`` (this call has just switched back
  to quota mode) and ``why`` (the reason of either, else ``null``). It proposes
  when the subscription needs sparing, in quota mode, unless a "no" still
  holds; once it has expired, only a new measure proposes again. It returns, in
  API mode, when the subscription does not need sparing and either did at the
  last ``set`` or ``check``, or the 5-hour window that was open at the ``set``
  has started again: an API mode asked for while the quota was fine ends too.
  One that the user keeps does not return. A use that cannot be read changes
  nothing. With no key command it measures nothing, and ends an API mode that
  was on: a command set again later, for the reviewers alone, does not bring
  it back.
- ``set`` changes the mode, and gives the object of ``state``. ``set credits``
  reads the use first, so that the next ``check`` can tell a change. With
  ``--keep``, API mode lasts until ``set subscription``, or a ``set credits``
  without it.
- ``decline`` records the user's "no" to a proposal: ``{"until"}``, the end of
  the 5-hour window when that window alone was the reason, a time already past
  when it has started again meanwhile, else the next day.
- ``spent`` gives ``{"issue", "total", "phases", "alert"}``, in dollars, for an
  epic or a task: ``phases`` lists its runs on the credits, ``{"task",
  "phase", "session_id", "cost"}``. ``alert`` is the highest multiple of
  :data:`ALERT_STEP` that the total has reached and that no call has given
  yet, else ``null``; giving it marks it as told. A task of an epic has none
  of its own: its epic's total has it.

Two files hold this, in the git common directory that the checkouts share,
never committed, each written under a lock. ``sph-api-mode.json``: the mode,
whether the subscription needed sparing at the last look, the "no" that holds,
the end of the window open when API mode was set, the wish to keep it.
``sph-api-runs.json``, for each run of ``run_phase.py``: its task, its phase,
its epic, its account, its cost on the credits, that of its reviewers included,
and the last total of its conversation; and the last alert of each epic or task. It outlives the tasks'
records, which the finish deletes; a run that it does not hold is on the
subscription. The amounts are Claude Code's own estimate, never the bill.

Exit codes: 0; 1, ``{"error", "detail"}``, nothing changed: ``no key`` for
``set credits`` with no key command, or a file that cannot be read or written;
2, bad arguments or project settings.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from functools import cached_property
from pathlib import Path
from typing import Any, NoReturn

import harness_env  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import quota  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]
from launchers.phases import PHASE_WORD, REPORT_LINE  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

CREDITS = "credits"
SUBSCRIPTION = "subscription"
ACCOUNTS = (CREDITS, SUBSCRIPTION)
ACCOUNT_WORDS = {CREDITS: "the API credits", SUBSCRIPTION: "the subscription"}
# The account of a run of ``run_phase.py``, in its environment: its reviewers follow it.
ACCOUNT_ENV = "SPH_PHASE_ACCOUNT"
# The user is alerted each time the total passes one more step, in dollars.
ALERT_STEP = 30

KEY_PAGE = 'SPHarness/docs/install.md, "The reviewers on API credits"'


class Refused(Exception):
    """Exit 1: nothing changed."""

    def __init__(self, error: str, detail: str) -> None:
        super().__init__(f"{error}: {detail}")
        self.error, self.detail = error, detail


class NoKeyError(Refused):
    """The credits are asked for, and the person set no key command."""

    def __init__(self) -> None:
        super().__init__(
            "no key", f"no command prints an API key on this machine (reviewer_api_key_helper): see {KEY_PAGE}"
        )


@dataclass(frozen=True)
class Repository:
    """The repository whose phases are paid, by its main checkout."""

    main: Path

    @classmethod
    def of(cls, where: str | Path) -> Repository:
        """The repository that ``where`` is in; ``task_names.require_names`` has found it."""
        main = project_settings.main_checkout_of(where)
        assert main is not None
        return cls(main)

    @cached_property
    def common(self) -> Path:
        """The git common directory, which the checkouts share."""
        found = project_settings.git_common_dir(self.main)
        assert found is not None
        return found

    @property
    def mode_file(self) -> Path:
        return self.common / "sph-api-mode.json"

    @property
    def runs_file(self) -> Path:
        return self.common / "sph-api-runs.json"

    def key_command(self) -> str | None:
        """The command that prints the key, never run here; raises ``project_settings.SettingsError``."""
        return project_settings.reviewer_api_key_helper(self.main)


# --------------------------------------------------------------------------- #
# The two files
# --------------------------------------------------------------------------- #


def _load(path: Path, empty: dict[str, Any], valid: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    """The object of ``path``, ``empty`` when it does not exist; :class:`Refused` when it cannot be used."""
    try:
        return utils.read_object(path, empty, valid)
    except ValueError as exc:
        raise Refused("a file of the API mode cannot be read", str(exc)) from None


def _save(path: Path, data: dict[str, Any]) -> None:
    try:
        utils.atomic_write(path, json.dumps(data, indent=2) + "\n")
    except OSError as exc:
        raise Refused("a file of the API mode cannot be written", f"{path}: {exc}") from None


def _time(value: object) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) else None


def _valid_mode(data: dict[str, Any]) -> bool:
    """A file with neither ``window_ends`` nor ``keep``, which an older script wrote, is one too. An older script, in a
    checkout not updated yet, leaves both there and reads neither: its ``check`` can end a mode that the user keeps."""
    try:
        kept = (data["offer_until"], data["no_until"], data.get("window_ends"))
        times = all(at is None or at.tzinfo is not None for at in map(_time, kept))
        flags = data["sparing"] in (True, False, None) and data.get("keep", False) in (True, False)
        said = isinstance(data.get("back"), (str, type(None)))
        return times and flags and said and data["mode"] in ACCOUNTS
    except KeyError, ValueError, TypeError:
        return False


def _mode(repo: Repository) -> dict[str, Any]:
    """The mode's file: ``mode``; ``sparing``, whether the subscription needed it at the last look; ``offer_until``,
    the end of the 5-hour window when it alone was the reason then; ``no_until``, how long the user's "no" holds:
    past that time, until the next measure, on which alone API mode is proposed again. In API mode, ``window_ends``,
    the end of the 5-hour window open when it was set, past which a fine use ends it, ``None`` when an older script set
    it; ``keep``, the user's wish that nothing but their word ends it. In quota mode, ``back``, why :func:`check` came
    back to it, ``None`` when it did not."""
    empty = {
        "mode": SUBSCRIPTION, "sparing": None, "offer_until": None, "no_until": None, "window_ends": None, "keep": False,
        "back": None,
    }  # fmt: skip
    return empty | _load(repo.mode_file, empty, _valid_mode)


def _amount(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def _number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_run(entry: Any) -> bool:
    return (
        isinstance(entry, dict)
        and _number(entry.get("task"))
        and isinstance(entry.get("phase"), str)
        and (entry.get("epic") is None or _number(entry["epic"]))
        and entry.get("account") in ACCOUNTS
        and _amount(entry.get("cost"))
        and _amount(entry.get("last_total"))
    )


def _valid_runs(data: dict[str, Any]) -> bool:
    runs, alerts = data.get("runs"), data.get("alerts")
    return (
        isinstance(runs, dict)
        and all(map(_valid_run, runs.values()))
        and isinstance(alerts, dict)
        and all(map(_amount, alerts.values()))
    )


def _runs(repo: Repository) -> dict[str, Any]:
    return _load(repo.runs_file, {"runs": {}, "alerts": {}}, _valid_runs)


# --------------------------------------------------------------------------- #
# The mode
# --------------------------------------------------------------------------- #


def current(repo: Repository) -> tuple[str, str | None]:
    """The account of the mode, the subscription with no key command; and, when its file cannot be read, why the
    subscription is taken."""
    if repo.key_command() is None:
        return SUBSCRIPTION, None
    try:
        return _mode(repo)["mode"], None
    except Refused as refused:
        return SUBSCRIPTION, f"{refused.error}, so this runs on the subscription: {refused.detail}"


def choose(repo: Repository, given: str | None) -> tuple[str, str | None]:
    """The account of a phase that starts: ``given``, else :func:`current`'s, with its warning. Raises
    :class:`NoKeyError`."""
    if given is None:
        return current(repo)
    if given == CREDITS and repo.key_command() is None:
        raise NoKeyError
    return given, None


def require_choice(repo: Repository, given: str | None) -> tuple[str, str | None]:
    """:func:`choose`; on a refusal, print its JSON and exit: 1 with no key command, 2 on settings that cannot be
    used. Only a script's ``main`` calls it."""
    try:
        return choose(repo, given)
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    except NoKeyError as refused:
        utils.output_json({"error": refused.error, "detail": refused.detail})
        sys.exit(1)


def require_processes(repo: Repository) -> bool:
    """Whether each led phase runs as a process whatever pays for it: the setting ``epic_phases``. On settings that cannot
    be used, print the JSON of the stop and exit 2. Only a script's ``main`` calls it."""
    try:
        return project_settings.epic_phases(repo.main) == "processes"
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None


def _next_day(now: datetime) -> datetime:
    """The start of tomorrow, on this machine's clock."""
    return datetime.combine(now.astimezone().date() + timedelta(days=1), time()).astimezone()


def _window_ends(use: quota.Use) -> datetime | None:
    """When the 5-hour window starts again, when it alone is why ``use`` needs sparing: a "no" then holds until there."""
    measure = use.measure
    if measure is None or measure.week_spares or measure.five_hour < quota.FIVE_HOUR_LIMIT:
        return None
    return measure.five_hour_ends or quota.now() + quota.FIVE_HOURS


def _words(use: quota.Use) -> str | None:
    said = [
        *(["the subscription has reached its limit"] if use.refused else []),
        *([str(use.measure)] if use.measure else []),
    ]
    return "; ".join(said) or None


def state(repo: Repository) -> dict[str, Any]:
    key = repo.key_command() is not None
    kept = _mode(repo) if key else {"mode": SUBSCRIPTION}
    on = kept["mode"] == CREDITS
    return {
        "mode": kept["mode"],
        "key": key,
        "window_ends": kept["window_ends"] if on else None,
        "keep": kept["keep"] if on else None,
        "on_credits": on_credits(repo),
    }


def _ready(repo: Repository) -> bool:
    """Whether a key command is set. What :func:`state` could not read is refused here, before anything changes."""
    key = repo.key_command() is not None
    if key:
        _mode(repo)
    _runs(repo)
    return key


def _look(kept: dict[str, Any], use: quota.Use, asked: datetime) -> None:
    """Keep in the mode what ``use``, measured from ``asked`` on, says, and end a "no" that had expired then: whether the subscription needs sparing, ``None`` when nothing says it, and
    then until when a "no" said from now on holds. A use found fine leaves that time as it is: a card may still wait
    for its answer."""
    kept["sparing"] = use.spares
    if (no_until := _time(kept["no_until"])) is not None and asked >= no_until:
        kept["no_until"] = None
    if use.spares:
        ends = _window_ends(use)
        kept["offer_until"] = None if ends is None else ends.isoformat()


def _put(
    kept: dict[str, Any], account: str, use: quota.Use | None = None, keep: bool = False, back: str | None = None
) -> None:
    """Put ``account`` in the mode, ``back`` being why the quota is, when it is the reason; on the credits, with the end of the 5-hour window that ``use`` found open, or 5
    hours from now, longer than any window, when it gives none or one already over."""
    ends = None
    if account == CREDITS:
        at, measure = quota.now(), None if use is None else use.measure
        ends = None if measure is None else measure.five_hour_ends
        ends = (at + quota.FIVE_HOURS if ends is None or ends <= at else ends).isoformat()
    kept |= {"mode": account, "window_ends": ends, "keep": keep, "back": back}


def _back(kept: dict[str, Any], spares: bool, asked: datetime) -> str | None:
    """Why the quota is back, by a use measured from ``asked`` on, for the API mode ``kept``; ``None`` when it is not,
    or when the user keeps that mode."""
    if kept["mode"] != CREDITS or kept["keep"] or spares:
        return None
    if kept["sparing"]:
        return "the subscription needed sparing and no longer does"
    ends = _time(kept["window_ends"])
    if ends is None or asked < ends:
        return None
    return "the 5-hour window that was open when API mode was set has started again"


def _end_with_the_key(repo: Repository) -> None:
    """End, with no key command, the API mode that was on. A mode that cannot be read is left: it is none already."""
    try:
        mode = _mode(repo)["mode"]
    except Refused:
        return
    if mode == CREDITS:
        set_mode(repo, SUBSCRIPTION)


def _proposes(kept: dict[str, Any]) -> bool:
    """Whether API mode is to be proposed, by what the mode's file holds: the subscription needed sparing at the last
    measure, in quota mode, and no "no" held then."""
    return kept["mode"] == SUBSCRIPTION and kept["sparing"] is True and kept["no_until"] is None


def check(repo: Repository) -> dict[str, Any]:
    told: dict[str, Any] = {"use": None, "sparing": None, "propose": False, "returned": False, "why": None}
    if _ready(repo):
        asked, use, back = quota.now(), quota.read(), None
        told["use"], told["sparing"] = _words(use), use.spares
        with sessions.locked(repo.mode_file):
            kept, spares = _mode(repo), use.spares
            if spares is not None:
                back = _back(kept, spares, asked)
                told["returned"] = back is not None
                if back is not None:
                    told["why"] = f"{back}; {told['use']}"
                    _put(kept, SUBSCRIPTION, back=told["why"])
                elif kept["mode"] == CREDITS and kept["window_ends"] is None:
                    _put(kept, CREDITS, keep=kept["keep"])  # set by an older script: its window counts from this look
                _look(kept, use, asked)
                told["propose"] = _proposes(kept)
                _save(repo.mode_file, kept)
        if told["propose"]:
            told["why"] = told["use"]
    else:
        _end_with_the_key(repo)
    return {**state(repo), **told}


def set_mode(repo: Repository, account: str, keep: bool = False) -> dict[str, Any]:
    if not _ready(repo) and account == CREDITS:
        raise NoKeyError
    asked, use = quota.now(), quota.read() if account == CREDITS else None
    with sessions.locked(repo.mode_file):
        kept = _mode(repo)
        _put(kept, account, use, keep)
        if use is not None:
            kept["no_until"] = None
            _look(kept, use, asked)
        _save(repo.mode_file, kept)
    return state(repo)


def decline(repo: Repository) -> dict[str, Any]:
    with sessions.locked(repo.mode_file):
        kept = _mode(repo)
        until = _time(kept["offer_until"]) or _next_day(quota.now())
        kept["no_until"] = until.isoformat()
        _save(repo.mode_file, kept)
    return {"until": until.isoformat()}


# --------------------------------------------------------------------------- #
# The runs: their account, their cost
# --------------------------------------------------------------------------- #


def run_of(repo: Repository, session_id: str) -> dict[str, Any] | None:
    """What is kept of the run ``session_id``, ``None`` when nothing is: it is on the subscription then. Raises
    :class:`Refused`."""
    return _runs(repo)["runs"].get(session_id)


def account_of(repo: Repository, session_id: str) -> str | None:
    """The account of the run ``session_id``, ``None`` with a warning when the runs cannot be read."""
    try:
        run = run_of(repo, session_id)
    except Refused as refused:
        print(f"warning: {refused}", file=sys.stderr)
        return None
    return SUBSCRIPTION if run is None else run["account"]


def put_run(
    repo: Repository,
    session_id: str,
    *,
    task: int,
    phase: str,
    account: str,
    epic: int | None,
    goes_on_from: float | None = None,
) -> None:
    """Keep that the run ``session_id`` is on ``account`` from now on; its costs so far stay. ``goes_on_from``, when
    known, is the total of its conversation from which its next turn counts: what it holds more than the last one was
    spent on the account before. Raises :class:`Refused`."""
    with sessions.locked(repo.runs_file):
        kept = _runs(repo)
        old = kept["runs"].get(session_id, {"cost": 0, "last_total": 0, "epic": None, "account": None})
        start = old["last_total"] if goes_on_from is None else goes_on_from
        unseen = max(start - old["last_total"], 0) if old["account"] == CREDITS else 0
        kept["runs"][session_id] = {
            "task": task,
            "phase": phase,
            "epic": old["epic"] if epic is None else epic,
            "account": account,
            "cost": old["cost"] + unseen,
            "last_total": start,
        }
        _save(repo.runs_file, kept)


def count(repo: Repository, session_id: str, total: float) -> None:
    """Take the ``total`` of the conversation of the run ``session_id``, which Claude Code gave with a result: only
    what it adds to the last one counts, for the run's cost when it is on the credits. A total read twice adds
    nothing. What cannot be kept is a warning: the next total holds it."""
    try:
        with sessions.locked(repo.runs_file):
            kept = _runs(repo)
            run = kept["runs"].get(session_id)
            if run is None or total <= run["last_total"]:
                return
            if run["account"] == CREDITS:
                run["cost"] += total - run["last_total"]
            run["last_total"] = total
            _save(repo.runs_file, kept)
    except Refused as refused:
        print(f"warning: the cost of the phase could not be counted: {refused}", file=sys.stderr)


def add_reviewers(repo: Repository, session_id: str, cost: float) -> None:
    """Add to the cost of the run ``session_id``, on the credits, that of reviewers that it started as processes of
    their own: the total of its conversation does not hold them, so its last one stays as it is. What cannot be kept is
    a warning."""
    try:
        with sessions.locked(repo.runs_file):
            kept = _runs(repo)
            run = kept["runs"].get(session_id)
            if run is None or run["account"] != CREDITS:
                return
            run["cost"] += cost
            _save(repo.runs_file, kept)
    except Refused as refused:
        print(f"warning: the cost of the reviewers could not be counted: {refused}", file=sys.stderr)


def _owner(run: dict[str, Any]) -> int:
    """The epic or the task whose total ``run`` adds to."""
    return run["epic"] if run["epic"] is not None else run["task"]


def _step(kept: dict[str, Any], issue: int) -> int:
    """The highest multiple of :data:`ALERT_STEP` that the total of the epic or task ``issue`` has reached."""
    return int(sum(run["cost"] for run in kept["runs"].values() if _owner(run) == issue) // ALERT_STEP) * ALERT_STEP


def standing(repo: Repository, issue: int) -> dict[str, Any]:
    """What the watch of the epic or task ``issue`` compares from one look to the next, with no measure and nothing
    marked as told: ``mode``; ``back``, why :func:`check` ended the last API mode, ``None`` when it did not; ``propose``, whether API mode is to be proposed; ``step``, that of its total. Raises
    :class:`Refused` when a file cannot be read: a mode or a cost is never guessed there."""
    kept = None if repo.key_command() is None else _mode(repo)
    return {
        "mode": SUBSCRIPTION if kept is None else kept["mode"],
        "back": None if kept is None else kept["back"],
        "propose": kept is not None and _proposes(kept),
        "step": _step(_runs(repo), issue),
    }


def spent(repo: Repository, issue: int) -> dict[str, Any]:
    with sessions.locked(repo.runs_file):
        kept = _runs(repo)
        mine = {
            key: run
            for key, run in kept["runs"].items()
            if issue in (_owner(run), run["task"]) and (run["cost"] or run["account"] == CREDITS)
        }
        reached = _step(kept, issue)
        alert = reached if reached > kept["alerts"].get(str(issue), 0) else None
        if alert is not None:
            kept["alerts"][str(issue)] = alert
            _save(repo.runs_file, kept)
    return {
        "issue": issue,
        "total": round(sum(run["cost"] for run in mine.values()), 2),
        "phases": [
            {"task": run["task"], "phase": run["phase"], "session_id": key, "cost": round(run["cost"], 2)}
            for key, run in mine.items()
        ],
        "alert": alert,
    }


def paid(repo: Repository, session_id: str) -> dict[str, Any]:
    """What the outcome of a turn of the run ``session_id`` says of its account: ``account``; and on the credits
    ``cost``, the phase's, ``total`` and ``alert``, those of :func:`spent` for its epic, or its task outside an epic.
    ``None`` for each on the subscription, and for ``account`` too when the runs cannot be read."""
    said: dict[str, Any] = {"account": None, "cost": None, "total": None, "alert": None}
    try:
        run = run_of(repo, session_id)
        said["account"] = SUBSCRIPTION if run is None else run["account"]
        if run is not None and run["account"] == CREDITS:
            whole = spent(repo, _owner(run))
            said |= {"cost": round(run["cost"], 2), "total": whole["total"], "alert": whole["alert"]}
    except Refused as refused:
        print(f"warning: {refused}", file=sys.stderr)
    return said


def reported(record: Path, session_id: str) -> bool:
    """Whether the last message of the run ``session_id`` of the task's record is its report: its phase is over."""
    result = (sessions.written_outcome(record, session_id) or {}).get("result")
    return isinstance(result, str) and any(line.startswith(REPORT_LINE) for line in result.splitlines())


def on_credits(repo: Repository) -> list[dict[str, Any]]:
    """The ``on_credits`` of ``state``: of each phase of a task, its latest run alone."""
    directory, names = sessions.sessions_dir(repo.main), task_names.names()  # one git call for every task's record
    if directory is None:
        return []
    records: dict[int, tuple[Path, dict[str | None, dict[str, Any]]]] = {}
    found = []
    for session_id, kept in _runs(repo)["runs"].items():
        if kept["account"] != CREDITS:
            continue
        task = kept["task"]
        if task not in records:
            path = directory / names.sessions_record(task)
            records[task] = path, {PHASE_WORD.get(run["phase"]): run for run in sessions.runs(sessions.read(path)[0])}
        path, latest = records[task]
        run = next((run for run in latest.values() if run["session_id"] == session_id), None)
        if run is None or run["taken_over"] is not None:
            continue
        works = sessions.run_works(run)
        if works or not (reported(path, session_id) or sessions.cut_by_take_over(path, session_id)):
            status = "working" if works else "ended"
            found.append({"task": task, "phase": kept["phase"], "session_id": session_id, "status": status})
    return found


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise task_names.stop_with("bad arguments", message)


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(description="The account that pays for the phases an orchestrator leads.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("state", help="the mode, and the phases on the credits; measures nothing")
    commands.add_parser("check", help="measure the subscription: propose API mode, or come back from it")
    setting = commands.add_parser("set", help="change the mode, on the user's word")
    setting.add_argument("account", choices=ACCOUNTS)
    setting.add_argument("--keep", action="store_true", help='API mode lasts until the user says "quota mode"')
    commands.add_parser("decline", help='the user said "no" to a proposal')
    spending = commands.add_parser("spent", help="what an epic or a task spent on the credits")
    spending.add_argument("--issue", type=int, required=True, help="the epic's or the task's issue number")
    args = parser.parse_args(argv)
    if args.command == "set" and args.keep and args.account != CREDITS:
        setting.error("--keep is for the credits only")
    return args


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    task_names.require_names()
    repo = Repository.of(Path.cwd())
    actions: dict[str, Callable[[], dict[str, Any]]] = {
        "state": lambda: state(repo),
        "check": lambda: check(repo),
        "set": lambda: set_mode(repo, args.account, args.keep),
        "decline": lambda: decline(repo),
        "spent": lambda: spent(repo, args.issue),
    }
    try:
        answer = actions[args.command]()
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None
    except Refused as refused:
        utils.output_json({"error": refused.error, "detail": refused.detail})
        return 1
    utils.output_json(answer)
    return 0


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
