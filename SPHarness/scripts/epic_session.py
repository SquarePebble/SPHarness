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

    SPHarness/sph SPHarness/scripts/epic_session.py --issue E --title T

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

import harness_env  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from issue_links import positive  # type: ignore[import-not-found]
from launchers import phase_launch, sessions  # type: ignore[import-not-found]

from utils import main_checkout_of, output_json  # type: ignore[import-not-found]

PHASE_WORD = "epic"


def _title(raw: str) -> str:
    """argparse ``type`` for ``--title``: not blank."""
    if not raw.strip():
        raise argparse.ArgumentTypeError("the epic's title is blank")
    return raw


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
    name = names.session_name(args.issue, PHASE_WORD, short_name)
    output_json(phase_launch.start_session(main_dir, name, f"/sph-epic {args.issue}"))
    return 0


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
