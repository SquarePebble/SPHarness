"""The sweep: it removes the background sessions of the pipeline whose worktree is gone, but those that another session
leads, marks archived the conversations of the removed worktrees, and shows the notices of the archive guard
(``session_guard.py``).

What a ghost is and when the sweep runs: ``SPHarness/docs/sessions.md``, "The sweep"; how long a notice stays:
"Archiving a session".
"""

from __future__ import annotations

import os
import shlex
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import project_settings  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import claude_cli, sessions, transcripts  # type: ignore[import-not-found]
from launchers.phases import PHASE_WORD  # type: ignore[import-not-found]

# The sweep runs at the end of a finish, under the caller's 300 s command
# timeout: its listing and its removals get less than the usual 30 s.
SWEEP_TIMEOUT_S = 15


def ghosts(main_dir: str | Path, entries: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int]]:
    """The entries of ``entries`` that are ghosts (``SPHarness/docs/sessions.md``, "The sweep"), each with its issue.
    The directories are compared through their parent, resolved: the worktree itself is gone. An entry that cannot be
    read (a number too long, a path with a NUL) is no ghost."""
    known = _worktrees_dirs(main_dir)
    found = []
    for entry in entries:
        try:
            issue = _ghost_issue(known, entry)
        except ValueError, OSError:
            continue
        if issue is not None and not claude_cli.is_current_session(entry["id"]):
            found.append((entry, issue))
    return found


def _worktrees_dirs(main_dir: str | Path) -> set[str]:
    """The worktrees directories of ``main_dir``, resolved: the default one, where older worktrees may be, and the
    one that the settings give now, left out when they cannot be read."""
    known = {os.path.realpath(project_settings.default_worktrees_dir(main_dir))}
    try:
        known.add(os.path.realpath(project_settings.worktrees_dir(main_dir)))
    except project_settings.SettingsError:
        pass
    return known


def in_worktree_of(main_dir: str | Path, issue: int | str, entry: dict[str, Any]) -> bool:
    """Whether the listed session ``entry`` is in the worktree of the task ``issue`` of ``main_dir``, or below it, there
    or gone, as the settings give the names and the directories now. Raises ``project_settings.SettingsError``."""
    branch = task_names.names(main=main_dir).branch(issue)
    return any(claude_cli.open_in(os.path.join(known, branch), entry) for known in _worktrees_dirs(main_dir))


def _ghost_issue(known: set[str], entry: dict[str, Any]) -> int | None:
    """The issue of ``entry`` when it is a pipeline session whose worktree, under one of ``known``, is gone."""
    name, cwd = entry.get("name"), entry.get("cwd")
    names = task_names.names()
    parsed = names.parse_session(name) if isinstance(name, str) else None
    if parsed is None or parsed[1] not in PHASE_WORD.values() or not isinstance(cwd, str) or not cwd:
        return None
    issue = parsed[0]
    where = Path(cwd)
    if where.name != names.branch(issue) or os.path.realpath(where.parent) not in known:
        return None
    return issue if _gone(where) else None


def _gone(path: Path) -> bool:
    """``path`` does not exist; one that cannot be looked at (EACCES, an I/O error) is not gone."""
    try:
        os.stat(path)
    except FileNotFoundError, NotADirectoryError:
        return True
    except OSError:
        return False
    return False


def _archive_removed_worktrees(main_dir: str | Path) -> list[str]:
    """Mark archived the conversations of every task worktree of ``main_dir`` that is gone. Its failures are one line,
    and no ``Warning:``: the sweep comes back to the same worktrees each time, and a warning keeps the session of a
    finish open."""
    names = task_names.names()
    failed = []
    for root in sorted(_worktrees_dirs(main_dir)):
        for conversation, where in transcripts._conversations_under(Path(root)):
            if not where.parts or names.issue_from_dir(where.parts[0]) is None or not _gone(Path(root, where.parts[0])):
                continue
            error = transcripts.archive_conversation(conversation)
            if error is not None:
                failed.append(error)
    if not failed:
        return []
    return [
        f"{len(failed)} conversation{'s' if len(failed) > 1 else ''} of removed worktrees may stay listed in the "
        f"desktop app: {failed[0]}{', and others' if len(failed) > 1 else ''}."
    ]


def _notice_line(main_dir: str | Path, notice: dict[str, Any], led: dict[str, Any] | None) -> tuple[str, bool]:
    """The line of a notice, with the command that resumes its phase while it is not over; and whether the notice waits:
    its phase is not over, or a record that cannot be used does not tell. ``led``, when another session led it, says
    which one and on what model.

    The phase is over (``SPHarness/docs/sessions.md``, "Archiving a session") when the worktree is gone, when the task's
    record does not end with this session, or when it holds a run of the implementation, which follows the other phases.
    """
    when = datetime.fromisoformat(notice["at"]).astimezone().strftime("%Y-%m-%d %H:%M")
    line = (
        f"{notice['title']} ({notice['id']}) was archived on {when} while its task was running: "
        "the pipeline stopped it and started its removal."
    )
    if not Path(notice["worktree"]).is_dir():
        return line, False
    try:
        record = sessions.load(sessions.record_path(main_dir, notice["issue"]))
    except sessions.UnusableRecord as exc:
        return f"{line} Whether its phase is over cannot be told: {exc}.", True
    ids = [entry["id"] for entry in record["sessions"]]
    implementation = PHASE_WORD["implement-task"]
    went_on = PHASE_WORD.get(notice["phase"]) != implementation and any(
        PHASE_WORD.get(run["phase"]) == implementation for run in sessions.runs(record)
    )
    if not ids or ids[-1] != notice["id"] or went_on:
        return line, False
    command = [
        "python", "SPHarness/scripts/next_step.py", "--next-cmd", notice["phase"], "--work-dir", notice["worktree"],
        "--issue", str(notice["issue"]), "--launch",
    ]  # fmt: skip
    if led is not None:
        command += ["--led", *([] if led["model"] is None else ["--model", led["model"]])]
        line += f' It was led, started by the session "{led["leader"]}": the one that leads now resumes it or starts it again.'
    return f"{line} To resume or start that phase again: {shlex.join(command)}", True


def _notice_lines(main_dir: str | Path, directory: Path, led: dict[str, dict[str, Any]]) -> tuple[list[str], set[str]]:
    """The lines of the notices of ``directory``, the latest one of each session, and the sessions of those that wait
    (:func:`_notice_line`), which go back to be shown again: the session that is told now may be read by nobody. One
    that would wait, and whose session the guard no longer holds as archived, is dropped: it was resumed by hand, with
    Remote Control or not. One that cannot be written out (a date out of range) is skipped with a warning."""
    lines, waiting = [], set()
    for session, notice in {notice["id"]: notice for notice in sessions.take_notices(directory)}.items():
        try:
            line, waits_on = _notice_line(main_dir, notice, led.get(session))
        except Exception as exc:  # noqa: BLE001 — a notice must never stop the sweep
            print(f"warning: a notice of an archived session could not be shown ({exc}): {notice}", file=sys.stderr)
            continue
        if waits_on and sessions.read_guard_state(directory, session) != "archived":
            continue
        lines.append(line)
        if waits_on:
            sessions.append_notice(directory, notice)
            waiting.add(session)
    return lines, waiting


def sweep(main_dir: str | Path | None) -> dict[str, Any]:
    """Sweep the repository of ``main_dir``; with none, nothing runs.

    Returns ``lines`` (in order: removed, not removed, led and stopped, conversations not marked archived, notices) and
    ``listing_error`` (why the listing could not be read, else ``None``). Never raises: what goes wrong inside is a
    warning line.
    """
    if main_dir is None:
        return {"lines": [], "listing_error": None}
    try:
        return _sweep(main_dir)
    except Exception as exc:  # noqa: BLE001 — the sweep never fails the script that calls it
        return {
            "lines": [f"Warning: the sweep of the ghost sessions stopped ({type(exc).__name__}: {exc})."],
            "listing_error": None,
        }


def _sweep(main_dir: str | Path) -> dict[str, Any]:
    directory = sessions.sessions_dir(main_dir)
    # Before the listing: one that starts meanwhile is in neither, and is not forgotten below.
    led = sessions.leaders(directory)
    entries, listing_error = claude_cli.background_sessions(SWEEP_TIMEOUT_S)
    # Not one that another session leads: it is only named, once it has stopped.
    gone = ghosts(main_dir, entries or [])
    found = [(entry, issue) for entry, issue in gone if entry["id"] not in led]
    errors = claude_cli.remove_sessions([entry["id"] for entry, _issue in found], timeout=SWEEP_TIMEOUT_S)
    closed = [
        f"The session {entry['name']} ({entry['id']}), which another one led, has stopped and its worktree is gone: "
        f"close it with claude rm {entry['id']}."
        for entry, _issue in gone
        if entry["id"] in led and "pid" not in entry
    ]
    removed: list[str] = []
    failed: list[str] = []
    dropped: dict[int, list[str]] = {}
    for (entry, issue), error in zip(found, errors, strict=True):
        name, session = entry["name"], entry["id"]
        if error is not None:
            failed.append(
                f"Warning: the session {name} ({session}) could not be removed ({error}): "
                f"its worktree is gone; remove it with claude rm {session}."
            )
            continue
        removed.append(f"Removed a session whose worktree is gone: {name} ({session}).")
        dropped.setdefault(issue, []).append(session)
    for issue, ids in dropped.items():
        # Kept with its conversation, read before the guard's files go, to be resumed on a command that names it.
        sessions.set_aside_recorded(sessions.record_path(main_dir, issue), directory, ids)
        for session in ids:
            sessions.forget_guard_state(directory, session)
    unmarked = _archive_removed_worktrees(main_dir)
    notices, waiting = _notice_lines(main_dir, directory, led)
    if entries is not None:
        # Kept while a task's record holds the session: a resume of it, its job removed, runs on that model again; and
        # while its notice waits, which gives them.
        ended = set(led) - {entry["id"] for entry in entries} - sessions.recorded_ids(directory) - waiting
        sessions.forget_leaders(directory, ended)
    return {
        "lines": [*removed, *failed, *closed, *unmarked, *notices],
        "listing_error": listing_error,
    }


def sweep_and_warn(main_dir: str | Path | None) -> list[str]:
    """:func:`sweep` for a script: its lines; a listing that cannot be read is a ``warning:`` on stderr."""
    result = sweep(main_dir)
    if result["listing_error"] is not None:
        print(
            f"warning: the running sessions could not be read ({result['listing_error']}): "
            "no ghost session was looked for",
            file=sys.stderr,
        )
    return result["lines"]
