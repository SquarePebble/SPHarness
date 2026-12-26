"""The record of the sessions the pipeline started for a task.

One JSON file per task, ``<git common dir>/sph-sessions/<prefix>_<N>.json``:
under the repository's shared git directory, so it is never committed, is
the same file from every worktree of the repository, and outlives the
task's worktree until the finish deletes it::

    {
      "short_name": "import old recipes",
      "sessions": [
        {"phase": "create-plan", "id": "d689aff2",
         "session_id": "d689aff2-…", "title": "<prefix>_17 sph-plan import old recipes"}
      ],
      "runs": [
        {"phase": "implement-task", "session_id": "5e21…", "pid": 4242,
         "started": "Mon Dec 21 10:00:00 2026", "model": null,
         "permission_mode": "auto", "taken_over": null}
      ]
    }

``runs`` holds the phases run as ``claude -p`` processes
(``run_phase.py``), one entry per run: ``pid`` and ``started`` are the
process of the turn that works and the time it started, both ``null``
once the turn has ended; ``taken_over`` is the session id of the session
that a take-over started from the run, else ``null``. A record with no
run holds no ``runs`` key; every writer keeps the key as it found it.
``earlier_runs``, in the same form, holds the runs of an earlier setup of
the issue, whose worktree was removed without the finish
(:func:`set_aside_runs`): kept, with their conversations, to go back to
one, never read as the task's current runs; a record that never set one
aside holds no such key. ``earlier_sessions``, in the form of ``sessions``,
holds that earlier setup's sessions the same way (:func:`set_aside_sessions`),
each ``session_id`` its conversation: a set-aside session or run is resumed
only on a command that names it, which moves it back
(:func:`bring_back_session`, :func:`bring_back_run`).
``moved``, ``[<commit left>, <commit reached>]``, is there while a setup
moved the task's worktree forward and no session was told
(:func:`note_move`): the next session or run that goes on there is, then the
key goes.
Any other key, at the top level or in an entry, was written by a newer harness
in another worktree: it is kept as it was found. A record that cannot be used
is never written over (:class:`UnusableRecord`).
The files of the runs, their events and the outcome of their last turn,
are in ``<prefix>_<N>.runs/`` beside the record (:func:`runs_dir`), which
the finish deletes with it.

The same directory (``SPH_SESSIONS_DIR`` replaces it, for the
tests) holds, never committed, the archive guard's files:
``guard/<id>``, one word per session (``connected`` or ``archived``);
``guard/<id>.cleared``, the session id the session ``<id>`` got at its
last ``/clear``; ``guard/<id>.pid``, the session's process; and
``notices.jsonl``, one line per session the guard found archived,
which each sweep reads, and leaves there while its phase can be resumed.

Nothing here knows about Claude Code: ``launchers/claude.py`` starts the
sessions and sweeps the ghosts, ``finish_task.py`` removes them,
``session_guard.py`` writes the guard's files.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import subprocess
import sys
from collections.abc import Callable, Collection, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import task_names  # type: ignore[import-not-found]

from utils import git_common_dir  # type: ignore[import-not-found]

SHORT_NAME_MAX = 40
SESSIONS_DIR_ENV = "SPH_SESSIONS_DIR"
GUARD_STATES = ("connected", "archived")
_SESSION_KEYS = ("phase", "id", "session_id", "title")
_RUN_KEYS = ("phase", "session_id", "pid", "started", "model", "permission_mode", "taken_over")
_NOTICES = "notices.jsonl"
# The ``error`` of the outcome of a turn that a take-over cut.
TAKEN_OVER = "a take-over stopped it"
# The ``error`` of a script that stops on a record that cannot be used.
UNUSABLE = "the session record cannot be used"


class UnusableRecord(Exception):
    """The record at a path exists and cannot be used: which one, why, and the way out."""

    def __init__(self, path: Path, problem: str) -> None:
        super().__init__(
            f"the session record {path} cannot be used ({problem}): it is left as it is, for it may name sessions of the "
            "task. If a newer harness wrote it, merge the task's base; else move the file away, once no session of the "
            "task runs"
        )


def sessions_dir(work_dir: str | Path) -> Path | None:
    """The directory of the records and of the guard's files, or ``None`` when ``work_dir`` is not in a repository.

    ``<git common dir>/sph-sessions``, or ``$SPH_SESSIONS_DIR`` when it is set
    and not empty: the variable replaces the directory, not the check.
    """
    if not Path(work_dir).is_dir():
        return None
    common = git_common_dir(Path(work_dir))
    if common is None:
        return None
    chosen = os.environ.get(SESSIONS_DIR_ENV, "")
    return Path(chosen) if chosen else common / "sph-sessions"


def record_path(work_dir: str | Path, issue: int | str) -> Path | None:
    """Where the record of ``issue`` lives, or ``None`` when ``work_dir`` is not in a repository."""
    directory = sessions_dir(work_dir)
    return None if directory is None else directory / task_names.names().sessions_record(issue)


def empty() -> dict[str, Any]:
    return {"short_name": None, "sessions": []}


def _valid_session(entry: Any) -> bool:
    if not isinstance(entry, dict) or not set(entry) >= set(_SESSION_KEYS):
        return False
    if not all(isinstance(entry[key], str) and entry[key] for key in ("phase", "id", "title")):
        return False
    return entry["session_id"] is None or isinstance(entry["session_id"], str)


def _text_or_none(value: Any) -> bool:
    return value is None or (isinstance(value, str) and bool(value))


def _valid_run(entry: Any) -> bool:
    if not isinstance(entry, dict) or not set(entry) >= set(_RUN_KEYS):
        return False
    if not all(isinstance(entry[key], str) and entry[key] for key in ("phase", "session_id", "permission_mode")):
        return False
    pid = entry["pid"]
    if not (pid is None or (isinstance(pid, int) and not isinstance(pid, bool) and pid > 0)):
        return False
    return all(_text_or_none(entry[key]) for key in ("started", "model", "taken_over"))


def _valid(record: Any) -> bool:
    if not isinstance(record, dict) or not isinstance(record.get("sessions"), list):
        return False
    if not (record.get("short_name") is None or isinstance(record["short_name"], str)):
        return False
    for key in ("runs", "earlier_runs"):
        if key in record and not (isinstance(record[key], list) and all(map(_valid_run, record[key]))):
            return False
    if "earlier_sessions" in record and not (
        isinstance(record["earlier_sessions"], list) and all(map(_valid_session, record["earlier_sessions"]))
    ):
        return False
    if "moved" in record and not (
        isinstance(record["moved"], list)
        and len(record["moved"]) == 2
        and all(isinstance(commit, str) and commit for commit in record["moved"])
    ):
        return False
    return all(_valid_session(entry) for entry in record["sessions"])


def read(path: Path | None) -> tuple[dict[str, Any], str | None]:
    """The record at ``path`` and ``None``; or an empty record and why the file cannot be used.

    A file that does not exist is an empty record with no problem.
    """
    if path is None or not path.exists():
        return empty(), None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return empty(), f"it cannot be read ({exc})"
    if not _valid(record):
        return empty(), "it is not a session record"
    record.setdefault("short_name", None)
    return record, None


def load(path: Path | None) -> dict[str, Any]:
    """The record at ``path``, for one who saves it; an empty one when it does not exist. Raises
    :class:`UnusableRecord`: a save would lose what the file holds."""
    record, problem = read(path)
    if path is not None and problem is not None:
        raise UnusableRecord(path, problem)
    return record


def runs_dir(path: Path) -> Path:
    """The directory of the files of the runs of the record at ``path``: each run's events and the outcome of its
    last turn."""
    return path.with_name(f"{path.stem}.runs")


def events_path(path: Path, session_id: str) -> Path:
    """The events of the run ``session_id`` of the record at ``path``."""
    return runs_dir(path) / f"{session_id}.jsonl"


def outcome_path(path: Path, session_id: str) -> Path:
    """The outcome of the last turn of the run ``session_id`` of the record at ``path``."""
    return events_path(path, session_id).with_suffix(".outcome.json")


def written_outcome(path: Path, session_id: str) -> dict[str, Any] | None:
    """The outcome written for the last turn of the run ``session_id`` of the record at ``path``, or ``None``."""
    with contextlib.suppress(OSError, ValueError):
        found = json.loads(outcome_path(path, session_id).read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else None
    return None


def cut_by_take_over(path: Path, session_id: str) -> bool:
    """Whether the last turn of the run ``session_id`` of the record at ``path`` was cut by a take-over: one whose
    session did not start leaves it so, and the run is not resumed as a process."""
    return (written_outcome(path, session_id) or {}).get("error") == TAKEN_OVER


def lock_path(path: Path) -> Path:
    """The lock file beside the record at ``path``."""
    return path.with_name(f"{path.name}.lock")


@contextlib.contextmanager
def locked(path: Path | None) -> Iterator[None]:
    """Hold the record's exclusive lock (``flock``) for a load, a launch and a save.

    Two hand-offs of one task then run one after the other, and the second
    sees the session the first one started. Best-effort: with no record
    path, a lock file that cannot be opened, or a filesystem where ``flock``
    fails, it runs unlocked.
    """
    if path is None:
        yield
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path(path), "a")  # noqa: SIM115 — held across the yield
    except OSError:
        yield
        return
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
        except OSError:
            yield
            return
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def save(path: Path, record: dict[str, Any]) -> bool:
    """Write ``record`` to ``path`` through a temporary sibling; ``False`` with a warning when it cannot be written."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        print(f"warning: the session record {path} could not be written ({exc})", file=sys.stderr)
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        return False
    return True


def normalize(text: str) -> str:
    """Runs of whitespace become one space, the ends are trimmed, cut to :data:`SHORT_NAME_MAX` and trimmed again."""
    return " ".join(text.split())[:SHORT_NAME_MAX].strip()


def resolve_short_name(record: dict[str, Any], given: str | None, title: str) -> str:
    """``given`` when not empty, else the stored name, else the title's first three words, lower-cased.

    The name used is stored in ``record``.
    """
    for candidate in (given, record.get("short_name"), " ".join(title.split()[:3]).lower()):
        name = normalize(candidate or "")
        if name:
            break
    record["short_name"] = name
    return name


def note_move(record: dict[str, Any], before: str, after: str) -> None:
    """Note that a setup moved the task's worktree from the commit ``before`` to ``after``, for the next session or run
    that goes on there. A move that no session was told yet keeps its first commit."""
    record["moved"] = [record.get("moved", [before])[0], after]


def move_told(record: dict[str, Any]) -> None:
    """The move noted, if any, is told, or of no use: a new one reads the worktree as it is."""
    record.pop("moved", None)


def add_session(record: dict[str, Any], *, phase: str, id: str, session_id: str | None, title: str) -> None:
    """Append one launched session to ``record``."""
    record["sessions"].append({"phase": phase, "id": id, "session_id": session_id, "title": title})


def earlier_sessions(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The sessions of ``record`` that an earlier setup left, set aside; an empty list when it has none."""
    return record.get("earlier_sessions", [])


def conversation(directory: Path | None, entry: dict[str, Any]) -> str | None:
    """The conversation of the recorded session ``entry``: the session id that the archive guard recorded at its last
    ``/clear``, in ``directory``, else the record's ``session_id``; ``None`` when neither is known."""
    cleared = None if directory is None else read_cleared_session(directory, entry["id"])
    return cleared or entry["session_id"]


def set_aside_sessions(
    record: dict[str, Any], directory: Path | None, ids: Collection[str] | None = None
) -> list[dict[str, Any]]:
    """Move the sessions ``ids`` of ``record``, every one when ``None``, to its ``earlier_sessions``: an earlier
    setup's, kept to be resumed on a command that names them, never read as the task's current ones. Each entry's
    ``session_id`` becomes its :func:`conversation`, read in ``directory`` before the guard's files go; an entry of
    ``ids`` already set aside has its conversation brought up to date. The sessions moved."""
    moved = [entry for entry in record["sessions"] if ids is None or entry["id"] in ids]
    for entry in [*moved, *(e for e in earlier_sessions(record) if ids is not None and e["id"] in ids)]:
        follow_conversation(record, entry, conversation(directory, entry))
    if moved:
        record["sessions"] = [entry for entry in record["sessions"] if not any(entry is each for each in moved)]
        record.setdefault("earlier_sessions", []).extend(moved)
    return moved


def follow_conversation(record: dict[str, Any], entry: dict[str, Any], session_id: str | None) -> None:
    """Record ``session_id`` as the conversation of the session ``entry``; the run that a take-over made it from, which
    names it by its conversation (``taken_over``), follows."""
    old = entry["session_id"]
    entry["session_id"] = session_id
    if old is not None and session_id is not None and old != session_id:
        for run in [*runs(record), *earlier_runs(record)]:
            if run["taken_over"] == old:
                run["taken_over"] = session_id


def find_session(record: dict[str, Any], given: str) -> tuple[dict[str, Any], bool] | None:
    """The latest recorded session whose short ``id`` or full ``session_id`` is ``given``, current first, and whether
    it is set aside; ``None`` when the record holds none."""
    for entries, set_aside in ((record["sessions"], False), (earlier_sessions(record), True)):
        found = next((entry for entry in reversed(entries) if given in (entry["id"], entry["session_id"])), None)
        if found is not None:
            return found, set_aside
    return None


def bring_back_session(record: dict[str, Any], entry: dict[str, Any]) -> None:
    """Move the recorded session ``entry``, set aside or current, to the end of the task's current ``sessions``: the
    phase's latest one."""
    if "earlier_sessions" in record:
        record["earlier_sessions"] = [each for each in earlier_sessions(record) if each is not entry]
    record["sessions"] = [*(each for each in record["sessions"] if each is not entry), entry]


def runs(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The runs of ``record``, an empty list when it has none."""
    return record.get("runs", [])


def earlier_runs(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The runs of ``record`` that an earlier setup left, set aside; an empty list when it has none."""
    return record.get("earlier_runs", [])


def set_aside_runs(record: dict[str, Any]) -> bool:
    """Move the runs of ``record`` to its ``earlier_runs``: an earlier setup's, whose worktree was removed without the
    finish. Their files and conversations are kept; whether there were any."""
    earlier = record.pop("runs", [])
    if earlier:
        record.setdefault("earlier_runs", []).extend(earlier)
    return bool(earlier)


def locate_run(record: dict[str, Any], session_id: str) -> tuple[dict[str, Any], bool] | None:
    """The run of ``record`` whose conversation is ``session_id``, current or set aside, and whether it is set aside;
    or ``None``."""
    for found, set_aside in ((runs(record), False), (earlier_runs(record), True)):
        run = next((run for run in found if run["session_id"] == session_id), None)
        if run is not None:
            return run, set_aside
    return None


def bring_back_run(record: dict[str, Any], run: dict[str, Any]) -> None:
    """Move the set-aside run ``run`` back to the end of the task's current ``runs``."""
    record["earlier_runs"] = [each for each in earlier_runs(record) if each is not run]
    record.setdefault("runs", []).append(run)


def add_run(
    record: dict[str, Any],
    *,
    phase: str,
    session_id: str,
    pid: int | None,
    started: str | None,
    model: str | None,
    permission_mode: str,
) -> dict[str, Any]:
    """Append one run to ``record``, not taken over; the entry."""
    entry = {
        "phase": phase,
        "session_id": session_id,
        "pid": pid,
        "started": started,
        "model": model,
        "permission_mode": permission_mode,
        "taken_over": None,
    }
    record.setdefault("runs", []).append(entry)
    return entry


def end_turn(run: dict[str, Any]) -> None:
    """The turn of ``run`` has ended: it has no process."""
    run["pid"] = run["started"] = None


def process_started(pid: int) -> str | None:
    """When the process ``pid`` started, as ``ps`` says it; ``None`` when there is no such process, one that has
    ended and waits for its parent to read its status, or when ``ps`` fails.

    With the number, it tells a process from a later one that the system gave the same number to.
    """
    try:
        result = subprocess.run(
            ["ps", "-o", "stat=", "-o", "lstart=", "-p", str(pid)],
            capture_output=True,
            text=True,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC0"},  # the same time, whatever the Mac's zone is now
            stdin=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    state, _, started = " ".join(result.stdout.split()).partition(" ")
    return started if result.returncode == 0 and started and not state.startswith("Z") else None


def run_works(run: dict[str, Any]) -> bool:
    """Whether a turn of ``run`` still works: its process lives, and is the one that started then."""
    return run["pid"] is not None and run["started"] is not None and process_started(run["pid"]) == run["started"]


def _change_existing(path: Path | None, change: Callable[[dict[str, Any]], object]) -> None:
    """Apply ``change`` to the record at ``path`` and save it, under its lock.

    A record that does not exist or cannot be used is left alone, and no
    file is created for it: neither the record nor its lock.
    """
    if path is None or not path.exists() or read(path)[1] is not None:
        return
    with locked(path):
        record, problem = read(path)
        if problem is not None:
            return
        change(record)
        save(path, record)


def set_aside_recorded(path: Path | None, directory: Path | None, ids: Collection[str]) -> None:
    """:func:`set_aside_sessions` of the sessions ``ids`` in the record at ``path``, under its lock; a record that does
    not exist or cannot be used is left alone."""
    _change_existing(path, lambda record: set_aside_sessions(record, directory, ids))


def drop_sessions(path: Path | None, ids: Collection[str]) -> None:
    """Take the sessions ``ids`` out of the record at ``path``, under its lock; a record that does not exist or cannot
    be used is left alone."""

    def drop(record: dict[str, Any]) -> None:
        record["sessions"] = [entry for entry in record["sessions"] if entry["id"] not in ids]

    _change_existing(path, drop)


def recorded_ids(directory: Path | None) -> set[str]:
    """The short ids of every session that a task's record of ``directory`` holds, current or set aside; a record that
    cannot be used holds none."""
    found: set[str] = set()
    if directory is None:
        return found
    with contextlib.suppress(OSError):
        for path in directory.glob("*.json"):
            record, problem = read(path)
            if problem is None:
                found |= {entry["id"] for entry in [*record["sessions"], *earlier_sessions(record)]}
    return found


# --------------------------------------------------------------------------- #
# The archive guard's files. Every function here is silent and
# never raises: the guard runs before every shell command of every session.
# --------------------------------------------------------------------------- #


def _guard_path(directory: Path, session: str) -> Path:
    return directory / "guard" / session


def _claim_path(directory: Path, session: str) -> Path:
    """Created (``O_EXCL``) by the one hook that moves the state to ``archived``."""
    return directory / "guard" / f"{session}.archived"


def _cleared_path(directory: Path, session: str) -> Path:
    """The session id ``session`` got at its last ``/clear``."""
    return directory / "guard" / f"{session}.cleared"


def _process_path(directory: Path, session: str) -> Path:
    """The process (``CLAUDE_PID``) of ``session``, recorded by its hooks."""
    return directory / "guard" / f"{session}.pid"


def _read_guard_file(path: Path) -> str | None:
    """The stripped text of ``path``, or ``None`` when it cannot be read."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError, ValueError:
        return None


def _write_guard_file(path: Path, text: str) -> bool:
    """Write ``text`` to ``path`` through a temporary sibling; ``False``, and no temporary left, when it cannot."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError, ValueError:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        return False
    return True


def read_guard_state(directory: Path, session: str) -> str | None:
    """``connected``, ``archived``, or ``None`` (no state, or one that cannot be read)."""
    state = _read_guard_file(_guard_path(directory, session))
    return state if state in GUARD_STATES else None


def write_guard_state(directory: Path, session: str, state: str) -> bool:
    """Write ``state`` through a temporary sibling; ``False`` when it cannot be written.

    ``connected`` also forgets an earlier move to ``archived``, so that a
    later archive is reported again.
    """
    if not _write_guard_file(_guard_path(directory, session), state):
        return False
    if state == "connected":
        with contextlib.suppress(OSError):
            _claim_path(directory, session).unlink(missing_ok=True)
    return True


def claim_archive(directory: Path, session: str) -> bool:
    """Move the state of ``session`` from ``connected`` to ``archived``: ``True`` for the one call that does it.

    Two hooks of one session (two sub-agents) can find it archived at the
    same time; only the one that creates the claim file reports it. When
    the claim cannot be written at all, the archive is reported all the same.
    """
    claim = _claim_path(directory, session)
    try:
        claim.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return False
    except OSError:
        return True
    write_guard_state(directory, session, "archived")
    return True


def read_cleared_session(directory: Path, session: str) -> str | None:
    """The session id recorded at the last ``/clear`` of ``session``, or ``None`` (none, or one that cannot be read)."""
    return _read_guard_file(_cleared_path(directory, session))


def write_cleared_session(directory: Path, session: str, session_id: str) -> bool:
    """Record ``session_id`` as the id ``session`` got at its ``/clear``; ``False`` when it cannot be written."""
    return _write_guard_file(_cleared_path(directory, session), session_id + "\n")


def read_session_process(directory: Path, session: str) -> str | None:
    """The process recorded for ``session``, or ``None`` (none, or one that cannot be read)."""
    return _read_guard_file(_process_path(directory, session))


def write_session_process(directory: Path, session: str, process: str) -> bool:
    """Record ``process`` (its ``CLAUDE_PID``) as the process of ``session``; ``False`` when it cannot be written."""
    return _write_guard_file(_process_path(directory, session), process + "\n")


def _led_path(directory: Path, session: str) -> Path:
    return directory / "led" / session


def write_leader(directory: Path, session: str, leader: str, model: str | None) -> bool:
    """Record that the session named ``leader`` leads ``session``, started on ``model`` (``None``: its agent's); ``False``
    when it cannot be written. A file of its own: it outlives the task's record, which the finish deletes."""
    return _write_guard_file(_led_path(directory, session), json.dumps({"leader": leader, "model": model}) + "\n")


def leaders(directory: Path) -> dict[str, dict[str, Any]]:
    """What :func:`write_leader` recorded, by session; one that cannot be read is left out."""
    found = {}
    with contextlib.suppress(OSError):
        for path in sorted((directory / "led").iterdir()):
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                led = json.loads(path.read_text(encoding="utf-8"))
                found[path.name] = {"leader": led["leader"], "model": led["model"]}
    return found


def forget_leaders(directory: Path, ended: Collection[str]) -> None:
    """Delete what :func:`write_leader` recorded of the sessions ``ended``."""
    for session in ended:
        with contextlib.suppress(OSError):
            _led_path(directory, session).unlink(missing_ok=True)


def forget_guard_state(directory: Path, session: str, *, cleared: bool = True) -> None:
    """Delete the guard's files of ``session``; its ``.cleared`` and ``.pid`` files only when ``cleared`` is true.

    The guard's ``SessionStart`` passes ``cleared=False``: the id recorded
    at a ``/clear`` outlives a restart of the session in its job, and the
    recorded process is never missing — the guard rewrites it when it
    changed, and a rewrite that fails leaves the last one.
    """
    paths = [_guard_path(directory, session), _claim_path(directory, session)]
    if cleared:
        paths += [_cleared_path(directory, session), _process_path(directory, session)]
    for path in paths:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)


def append_notice(directory: Path, notice: dict[str, Any]) -> bool:
    """Append ``notice`` as one line of ``notices.jsonl``; ``False`` when it cannot be written."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with open(directory / _NOTICES, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(notice) + "\n")
    except OSError:
        return False
    return True


def _valid_notice(notice: Any) -> bool:
    if not isinstance(notice, dict) or not isinstance(notice.get("issue"), int):
        return False
    if not all(isinstance(notice.get(key), str) and notice[key] for key in ("at", "id", "phase", "title", "worktree")):
        return False
    if "short_name" not in notice or not (notice["short_name"] is None or isinstance(notice["short_name"], str)):
        return False
    try:
        return datetime.fromisoformat(notice["at"]).tzinfo is not None
    except ValueError:
        return False


def take_notices(directory: Path) -> list[dict[str, Any]]:
    """The pending notices, taken: the file is renamed to a name of this run, read, then deleted. The caller puts back
    those that are not settled (:func:`append_notice`): the guard may append one meanwhile, which is not lost.

    No file is no notice. A line that does not parse is skipped, with a
    warning on stderr.
    """
    taken = directory / f"{_NOTICES}.{os.getpid()}.taken"
    try:
        os.replace(directory / _NOTICES, taken)
    except OSError:
        return []
    try:
        text = taken.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"warning: the notices of archived sessions could not be read ({exc})", file=sys.stderr)
        text = ""
    with contextlib.suppress(OSError):
        taken.unlink()
    notices = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            notice = json.loads(line)
        except ValueError:
            notice = None
        if _valid_notice(notice):
            notices.append(notice)
        else:
            print(f"warning: a notice of an archived session was skipped: {line}", file=sys.stderr)
    return notices


def drop_notices(directory: Path, ended: Collection[str]) -> None:
    """Take the notices of the sessions ``ended`` away: their phase goes on. The others stay."""
    for notice in take_notices(directory):
        if notice["id"] not in ended:
            append_notice(directory, notice)
