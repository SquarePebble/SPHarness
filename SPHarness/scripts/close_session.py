#!/usr/bin/env python3
"""Close a background session of a task: it leaves the list, its conversation kept.

Usage, from any directory, the repository being the one that holds this script::

    python <path>/SPHarness/scripts/close_session.py --issue <N> <id>

``<id>`` is the session's short id, whole. It is closed only when it is one of the
task ``<N>``'s: the task's record holds it (``launchers/sessions.py``), or
``claude agents --json --all`` gives that id in the task's worktree or below it,
there or gone. Any other one is refused, and nothing is run: this command
may be allowed without a prompt, where ``claude rm``, which closes any session
and takes an option that drops unpushed work, is not. It gets the id alone. The
session that this runs in is closed by a process of its own.

The ``python`` of the directory it runs in, often the home directory, may be older
than the harness's minimum: the script then goes on on the harness's own
interpreter (``harness_env.py``). So it parses on any ``python3``, and imports the
rest of the harness only after that.

Output: JSON, ``closed`` and ``message``. Exit 0: the session is closed, or the
record holds it and it has left the list already. 1, ``closed`` false: it is
refused, an id that nothing holds included, whether it is a wrong one or was
closed earlier; a ``python`` too old, and no environment of the
harness; the list cannot be read; ``claude rm`` failed.
2: bad arguments, in the same form; project settings that cannot give the prefix, or a repository that git cannot
read (the JSON stop ``bad project settings``).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import NoReturn

import harness_env  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[2]


def _answer(message: str, *, closed: bool = False) -> int:
    print(json.dumps({"closed": closed, "message": message}, indent=2))
    return 0 if closed else 1


class _Parser(argparse.ArgumentParser):
    """A bad argument is refused in the form of every answer."""

    def error(self, message: str) -> NoReturn:
        _answer(f"Nothing was closed: {message}.")
        raise SystemExit(2)


def close(main: Path, issue: int, session: str) -> int:
    """Close ``session`` when it is one of the task ``issue``'s, in the repository of the main checkout ``main``; the
    exit code."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]  # noqa: PLC0415
    from launchers import sessions  # type: ignore[import-not-found]  # noqa: PLC0415

    record, _problem = sessions.read(sessions.record_path(main, issue))
    recorded = any(entry["id"] == session for entry in [*record["sessions"], *sessions.earlier_sessions(record)])
    jobs, why = claude_launcher.background_sessions()
    if jobs is None:
        return _answer(f"Nothing was closed: the sessions could not be read (claude agents --json --all: {why}).")
    job = next((job for job in jobs if job["id"] == session), None)
    if job is None:
        if recorded:
            return _answer(f"The session {session} was closed already.", closed=True)
        return _answer(f"Nothing was closed: no such session is listed, {session!r}, and task #{issue} records none.")
    if not recorded and not claude_launcher.in_worktree_of(main, issue, job):
        return _answer(f"Nothing was closed: the session {session} is not one of task #{issue}: {job.get('name')!r}.")
    if claude_launcher.is_current_session(session):
        claude_launcher.remove_session_detached(session)
        return _answer(f"The session {session}, which this runs in, is closing.", closed=True)
    failed = claude_launcher.remove_session(session)
    if failed is not None:
        return _answer(f"The session {session} could not be closed: {failed}.")
    return _answer(f"The session {session} is closed; its conversation is kept.", closed=True)


def main(argv: list[str] | None = None) -> int:
    missing = harness_env.reach_minimum()
    if missing is not None:
        return _answer(f"Nothing was closed: this Python is too old, and {missing}")
    import project_settings  # type: ignore[import-not-found]  # noqa: PLC0415
    import task_names  # type: ignore[import-not-found]  # noqa: PLC0415

    parser = _Parser(description="Close a background session of a task.")
    parser.add_argument("--issue", type=int, required=True, help="the task's issue number")
    parser.add_argument("session", metavar="ID", help="the short id of the session")
    args = parser.parse_args(argv)
    task_names.require_names(REPO_ROOT)
    return close(project_settings.main_checkout_of(REPO_ROOT) or REPO_ROOT, args.issue, args.session)


if __name__ == "__main__":
    sys.exit(main())
