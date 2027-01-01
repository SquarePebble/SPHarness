#!/usr/bin/env python3
"""A phase that another session leads asks that session, not the user: its question card is refused.

Usage::

    SPHarness/sph SPHarness/scripts/led_phase.py lead --to user|orchestrator
    led_phase.py hook        (run by the hooks of the agents that can be led)

How a phase is led, and what it does then, is ``SPHarness/docs/led-phase.md``.
Here is only who leads a session, and whether its question card may show.

``hook`` reads the hook's JSON on stdin:

- ``UserPromptSubmit``: a prompt that holds a line of the orchestrator
  (``[orchestrator]``, with or without ``session <id>``, or
  ``[orchestrator: ask the user]``, alone on its line) makes the session led.
  The second one is an order to ask, which the next prompt ends. A line inside
  a notice of Claude Code or the report of a sub-agent is a quotation, and
  counts for nothing. Once the user leads, no prompt changes who leads;
- ``PreToolUse`` of ``AskUserQuestion``: exit 2, with the reason on stderr,
  when the orchestrator leads and gave no order to ask.

Every other case is exit 0, with nothing printed: an event or a state that
cannot be read, a state that cannot be written. The hook never blocks a
session because it cannot work.

``lead`` is run by the phase when the user takes over, or gives the phase
back. It prints ``{"lead": ...}``; exit 1 with ``{"error", "detail"}`` in a session
that nobody leads, or when the state cannot be written.

The state is ``.sph/led/<session id>.json`` under the root of the tree that
holds this script, ignored by git: ``{"lead": "orchestrator" | "user", "ask":
true | false}``. No file: the session is not led. The hook takes the session
from its JSON, ``lead`` from ``CLAUDE_CODE_SESSION_ID``; a ``/clear`` gives the
session a new id, which is not led until the next line of the orchestrator.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

import harness_env  # type: ignore[import-not-found]

from utils import atomic_write, output_json  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[2]
LEADERS = ("user", "orchestrator")
REFUSED = (
    "This phase is led by another session: nobody sees a question card here. Read SPHarness/docs/led-phase.md, then "
    "end your turn on the question in the form that the page gives."
)

_SESSION_ID = re.compile(r"[\w-]+")
_LEADS = re.compile(r"\[orchestrator\](?: session \S.*)?")
_ASKS = "[orchestrator: ask the user]"
# What Claude Code itself hands to the session: a notice, the report of a sub-agent. A message of another session has
# a tag of its own.
_HANDED = re.compile(r"^<(task-notification|agent-message)\b.*?(?:^</\1>|\Z)", re.MULTILINE | re.DOTALL)


def _path(session: object, root: Path | None = None) -> Path | None:
    """Where the state of ``session`` is, under ``root``, by default the tree of this script; ``None`` for an id that is
    no file name."""
    if not isinstance(session, str) or not _SESSION_ID.fullmatch(session):
        return None
    return (root or REPO_ROOT) / ".sph" / "led" / f"{session}.json"


def _read(path: Path) -> dict[str, Any] | None:
    """The state, or ``None`` for a session that nobody leads, or whose state cannot be read."""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return state if isinstance(state, dict) and state.get("lead") in LEADERS else None


def _write(path: Path, lead: str, *, ask: bool = False) -> None:
    atomic_write(path, json.dumps({"lead": lead, "ask": ask}) + "\n")


def _lines(prompt: str) -> list[str]:
    """Those of ``prompt`` that a person or another session wrote."""
    return [line.strip() for line in _HANDED.sub("", prompt).splitlines()]


def of_the_orchestrator(prompt: str) -> bool:
    """Whether ``prompt``, a message that a session received, is one of its orchestrator."""
    return any(line == _ASKS or _LEADS.fullmatch(line) for line in _lines(prompt))


def _on_prompt(path: Path, prompt: str) -> None:
    ask = _ASKS in _lines(prompt)
    state = _read(path)
    if state is None:
        if not of_the_orchestrator(prompt):
            return
    elif state["lead"] == "user" or state.get("ask") is ask:
        return
    _write(path, "orchestrator", ask=ask)


def hook() -> int:
    try:
        event = json.loads(sys.stdin.read())
    except OSError, ValueError:
        return 0
    path = _path(event.get("session_id")) if isinstance(event, dict) else None
    if path is None:
        return 0
    name, prompt = event.get("hook_event_name"), event.get("prompt")
    if name == "UserPromptSubmit" and isinstance(prompt, str):
        try:
            _on_prompt(path, prompt)
        except OSError:
            return 0
    elif name == "PreToolUse" and event.get("tool_name") == "AskUserQuestion":
        state = _read(path)
        if state is not None and state["lead"] == "orchestrator" and state.get("ask") is not True:
            print(REFUSED, file=sys.stderr)
            return 2
    return 0


def lead(to: str) -> int:
    path = _path(os.environ.get("CLAUDE_CODE_SESSION_ID"))
    if path is None or _read(path) is None:
        output_json({"error": "nobody leads this session", "detail": "there is nothing to take over or to give back"})
        return 1
    try:
        _write(path, to)
    except OSError as exc:
        output_json({"error": "the state could not be written", "detail": str(exc)})
        return 1
    output_json({"lead": to})
    return 0


def leader(work: Path | None, session: object) -> str | None:
    """Who leads ``session``, open in the worktree ``work`` (``None``: the tree of this script): one of
    :data:`LEADERS`, or ``None`` when no message of an orchestrator ever reached it."""
    path = _path(session, work)
    state = None if path is None else _read(path)
    return None if state is None else state["lead"]


def led_by_the_orchestrator() -> bool:
    """Whether another session leads this one now: not a session that the user leads, or took over."""
    return leader(None, os.environ.get("CLAUDE_CODE_SESSION_ID")) == "orchestrator"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Who leads this session, and whether its question card may show")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("hook", help="Run by the hooks of the agents; the hook's JSON on stdin")
    leads = commands.add_parser("lead", help="The user takes the phase over, or gives it back")
    leads.add_argument("--to", choices=LEADERS, required=True)
    args = parser.parse_args(argv)
    return hook() if args.command == "hook" else lead(args.to)


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
