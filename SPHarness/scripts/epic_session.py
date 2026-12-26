#!/usr/bin/env python3
"""Start the session that leads an epic, in the main checkout.

A task's plan that made its task part of an epic runs this, when the user
started the task by hand (``SPHarness/docs/create-epic.md``, "A task that proves too
large"). The session is started the way the phases are, in the background
with Remote Control on, so that it shows in the desktop app's sidebar and on
the phone, at the top level::

    claude --bg -n "<name>" --remote-control "<name>" "/sph-epic <E>"

with the main checkout of the repository of the current directory as
``cwd``, even when this runs in a worktree. ``<name>`` is
``<prefix>_<E> epic <short name>``, the short name being the first three
words of the epic's title, lower-cased, as for a phase. The session is
recorded nowhere: no finish removes it.

Usage::

    python SPHarness/scripts/epic_session.py --issue E --title T

Output: JSON ``{"session", "name", "launch_error", "message"}``;
``message`` is the text to show the user as it is.

- started: ``session`` is its short id, ``launch_error`` is ``null``;
- a session of that name is already listed by ``claude agents --json``, its
  process stopped or not: it starts nothing, ``session`` is that session's id, ``launch_error`` is
  ``null``, and ``message`` says that it runs;
- the listing cannot be read: it starts nothing, ``session`` is ``null``,
  ``launch_error`` says why, and ``message`` holds the line to start it by
  hand;
- the launch failed: ``session`` is ``null``, ``launch_error`` says why,
  and ``message`` holds the line to start it by hand.

Exit codes: 0 in all these cases; 2 on bad arguments, on project settings
that cannot give the prefix, or outside a git repository — before anything
runs.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import task_names  # type: ignore[import-not-found]
from issue_links import positive  # type: ignore[import-not-found]
from launchers import claude as claude_launcher  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]

from utils import main_checkout_of, output_json  # type: ignore[import-not-found]

PHASE_WORD = "epic"
_UNREADABLE = "the running sessions could not be read (claude agents --json): a session of the epic may run already"


def _title(raw: str) -> str:
    """argparse ``type`` for ``--title``: not blank."""
    if not raw.strip():
        raise argparse.ArgumentTypeError("the epic's title is blank")
    return raw


def launch_argv(issue: int, name: str) -> list[str]:
    """The launch command: the session named ``name``, its first message the command that takes the epic over."""
    return ["claude", "--bg", "-n", name, "--remote-control", name, f"/sph-epic {issue}"]


def start(main_dir: Path, issue: int, name: str) -> dict[str, object]:
    """Start the session ``name`` in ``main_dir`` unless one of that name is listed; the payload of the module's docstring."""
    argv = launch_argv(issue, name)
    manual = claude_launcher.manual_command(str(main_dir), argv)
    common = {"title": name, "manual": manual, "removable": False, "refused": None, "recorded": True}
    # The whole listing: one whose process stopped is woken, with its conversation, by opening it.
    entries = claude_launcher.listing()
    if entries is None:
        message = claude_launcher._launch_message(
            started=None, running=None, error=None, warnings=[_UNREADABLE], **common
        )
        return {"session": None, "name": name, "launch_error": _UNREADABLE, "message": message}
    listed = next((entry for entry in entries if entry.get("name") == name), None)
    if listed is not None:
        short, full = listed.get("id"), listed.get("sessionId")
        running = short if isinstance(short, str) else full if isinstance(full, str) else "?"
        message = claude_launcher._launch_message(
            started=None, running=running, error=None, **{**common, "removable": isinstance(short, str)}
        )
        return {"session": running, "name": name, "launch_error": None, "message": message}
    started, error = claude_launcher.launch_session(str(main_dir), argv)
    message = claude_launcher._launch_message(
        started=started, running=None, error=error, **{**common, "recorded": False}
    )
    return {"session": started, "name": name, "launch_error": error, "message": message}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start the session that leads an epic, in the main checkout.")
    parser.add_argument("--issue", type=positive, required=True, help="The epic's issue number.")
    parser.add_argument("--title", type=_title, required=True, help="The epic's title: its first three words name it.")
    args = parser.parse_args(argv)
    names = task_names.require_names()
    main_dir = main_checkout_of(Path.cwd())
    if main_dir is None:
        output_json({"error": "no main checkout", "detail": f"{Path.cwd()} is in no git repository"})
        return 2
    short_name = sessions.resolve_short_name({}, None, args.title)
    output_json(start(main_dir, args.issue, names.session_name(args.issue, PHASE_WORD, short_name)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
