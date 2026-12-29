"""The conversations that Claude Code keeps, one file for each session: where one is, what it tells of its session (its
cost, its size, its turns, whether its phase waits), and the mark that hides it from the desktop app.

Claude Code does not promise their form: what cannot be read is as if it were not there. When a conversation is resumed,
and when it is marked: ``SPHarness/docs/sessions.md``, "The resume" and "The conversations".
"""

from __future__ import annotations

import contextlib
import itertools
import json
import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

from launchers import claude_cli  # type: ignore[import-not-found]
from launchers.phases import WAITING_LINES, deciding_line, phase_lines  # type: ignore[import-not-found]

from utils import atomic_write  # type: ignore[import-not-found]


def conversation_file(session: object) -> Path | None:
    """The file of the conversation that Claude Code keeps for the session whose full id is ``session``, under its
    configuration directory; ``None`` when there is none: then Claude Code cannot resume it."""
    if not isinstance(session, str) or not re.fullmatch(r"[\w-]+", session):
        return None
    try:
        return next(_projects_dir().glob(f"*/{session}.jsonl"), None)
    except OSError:
        return None


def _projects_dir() -> Path:
    """Where Claude Code keeps the conversations, in one folder per directory they were started in."""
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def archive_conversation(conversation: Path) -> str | None:
    """Mark archived the conversation whose file is ``conversation``: ``None``, or why it could not be. The mark,
    ``<id>/archived.json`` beside it, whose form was read in Claude Code 2.1.355, is written over only when its form is
    known (``SPHarness/docs/sessions.md``, "The conversations"). Never raises."""
    mark = conversation.with_suffix("") / "archived.json"
    try:
        held = json.loads(mark.read_text(encoding="utf-8")) if mark.exists() else {}
        if isinstance(held, dict) and held.get("archived") is True:
            return None
        if not isinstance(held, dict) or not held.keys() <= {"archived", "at", "by"}:
            raise ValueError(f"{mark} has a form that the harness does not know")
        at = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        # Written as the desktop app does, the one form seen to hide a conversation.
        atomic_write(mark, json.dumps({"archived": True, "at": at, "by": "sdk"}, separators=(",", ":")))
    except (OSError, ValueError, RecursionError) as exc:
        return f"the conversation {conversation.stem} could not be marked archived ({exc})"
    return None


def _conversations_under(top: Path) -> Iterator[tuple[Path, Path]]:
    """The conversations started in the directory ``top``, a resolved path, or beneath it: the file of each, with the
    directory it was started in, relative to ``top``.

    That directory is the first one its lines record. The name of its folder, the directory's with ``-`` for all but
    letters and digits, only narrows the search: two directories may share it. A conversation that cannot be read, or
    that records no directory, is left out.
    """
    name = re.sub(r"[^A-Za-z0-9]", "-", str(top))
    try:
        folders = sorted(_projects_dir().iterdir())
    except OSError:
        return
    for folder in folders:
        if folder.name != name and not folder.name.startswith(f"{name}-"):
            continue
        for conversation in sorted(folder.glob("*.jsonl")):
            try:
                started_in = _started_in(conversation)
                where = None if started_in is None else Path(os.path.realpath(started_in))
            except OSError, ValueError:
                continue
            if where is not None and where.is_relative_to(top):
                yield conversation, where.relative_to(top)


def _started_in(conversation: Path) -> str | None:
    """The first directory that the lines of ``conversation`` record; raises ``OSError`` when it cannot be read."""
    with conversation.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError, RecursionError:
                continue
            if isinstance(event, dict) and isinstance(event.get("cwd"), str):
                return event["cwd"]
    return None


def archive_worktree(work_dir: str | Path) -> tuple[int, list[str]]:
    """Mark archived every conversation started in the worktree ``work_dir`` or beneath it: how many are, and why each
    of the others could not be."""
    found = _conversations_under(Path(os.path.realpath(work_dir)))
    answers = [archive_conversation(conversation) for conversation, _where in found]
    failed = [answer for answer in answers if answer is not None]
    return len(answers) - len(failed), failed


def _conversation_lines(session: object) -> list[str] | None:
    path = conversation_file(session)
    try:
        return None if path is None else path.read_text(encoding="utf-8").split("\n")
    except OSError, ValueError:
        return None


def kept_cost(session: object) -> float | None:
    """The total cost, in dollars, that Claude Code kept for the conversation whose full id is ``session``, from which a
    resume goes on counting. It writes it when its process ends: a process that is killed leaves the total of the turn
    before. ``None`` when it kept none."""
    for line in reversed(_conversation_lines(session) or []):
        if '"cost-state"' in line:
            with contextlib.suppress(ValueError, KeyError, TypeError, RecursionError):
                event = json.loads(line)
                if event["type"] == "cost-state":
                    return max(float(event["totalCostUSD"]), 0.0)
    return None


def last_message(session: object) -> dict[str, str | None] | None:
    """What the session whose full id is ``session`` said last, ``{"at", "text"}``, and when, in GitHub's time format;
    ``None`` when no conversation can be read. ``text`` is the last text of the agent, a question included, ``None``
    while it has said nothing, and ``at`` the time of the last event, whatever it was. It is read from its end: it holds
    every output of hours of work."""
    lines = _conversation_lines(session)
    if lines is None:
        return None
    at = text = None
    for line in reversed(lines):
        try:
            event = json.loads(line)
            message = event.get("message") or {}
            at = at or event.get("timestamp")
            if message.get("role") == "assistant":
                text = next((part["text"] for part in reversed(message["content"]) if part.get("type") == "text"), None)
        except ValueError, KeyError, TypeError, AttributeError:
            continue
        if at and text:
            break
    return {"at": at, "text": text} if at else None


# The tool by which a phase asks the user: a turn that stopped on its call waits for an answer, and did not stop short.
_QUESTION_TOOL = "AskUserQuestion"
# The tool by which it writes to the session that leads it.
_SEND_TOOL = "SendMessage"


@dataclass(frozen=True)
class Turn:
    """A turn of a conversation: the last one (:func:`last_turn`), or one that ended on a question or a report
    (:func:`messages`).

    ``ended``: see :func:`turn_ended`; the rest says nothing of a turn that did not. ``asked``: it ended on a question
    card. ``text``: that of its last message, ``None`` when it held none. ``mark`` and ``at``: the own id of that
    message, its time when it has none, and its time. ``delivered``: whether a message of the turn, sent to another
    session and arrived, holds the line that says what that text is (``phases.deciding_line``).
    """

    ended: bool
    asked: bool = False
    text: str | None = None
    mark: str | None = None
    at: str | None = None
    delivered: bool = False


def _events(session: object) -> Iterator[dict[str, Any]]:
    """The events of the conversation ``session``, but a sub-agent's, the last one first."""
    for line in reversed(_conversation_lines(session) or []):
        try:
            event = json.loads(line)
        except ValueError, RecursionError:
            continue
        if isinstance(event, dict) and not event.get("isSidechain"):
            yield event


# What a request read, new or kept in the cache: together, the size of the conversation that it carried.
_INPUT_COUNTS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def context_size(session: object) -> int | None:
    """The size, in tokens, of the conversation whose full id is ``session``: what its last request read. Claude Code
    writes an answer on several lines, each with the counts of its one request, and writes itself some answers whose
    counts are all zero. ``None`` when no request can be read."""
    for event in _events(session):
        if event.get("type") == "assistant":
            with contextlib.suppress(KeyError, TypeError):
                usage = event["message"]["usage"]
                if size := sum(usage[count] for count in _INPUT_COUNTS):
                    return size
    return None


def _is_message(event: dict[str, Any]) -> bool:
    return event.get("type") in ("user", "assistant") and isinstance(event.get("message"), dict)


def _messages(session: object) -> Iterator[dict[str, Any]]:
    """The events of the conversation ``session`` that are a message of the agent, or one it received, the last one
    first. A line that is none is skipped: a system, hook or summary entry."""
    return filter(_is_message, _events(session))


def _received(event: dict[str, Any]) -> str:
    """What ``event`` gave to the agent as a message, never what a tool answered. Claude Code writes one that came in
    the middle of a turn as an attachment."""
    attached = event.get("attachment")
    if event.get("type") == "user" and isinstance(event.get("message"), dict):
        content = event["message"].get("content")
    elif isinstance(attached, dict) and attached.get("type") == "queued_command":
        content = attached.get("prompt")
    else:
        return ""
    parts = content if isinstance(content, list) else [{"type": "text", "text": content}]
    texts = [part.get("text") for part in parts if isinstance(part, dict) and part.get("type") == "text"]
    return "\n".join(text for text in texts if isinstance(text, str))


def _calls(event: dict[str, Any], tool: str) -> list[dict[str, Any]]:
    return [part for part in claude_cli._parts(event) if part.get("type") == "tool_use" and part.get("name") == tool]


def _arrived(event: dict[str, Any]) -> set[str]:
    """The calls whose result ``event`` holds, but those that failed. A message to a session that is not found is no
    error of its tool: its answer says ``success`` false."""
    answer = event.get("toolUseResult")
    if isinstance(answer, dict) and answer.get("success") is False:
        return set()
    return {
        part["tool_use_id"]
        for part in claude_cli._parts(event)
        if part.get("type") == "tool_result"
        and part.get("is_error") is not True
        and claude_cli._text(part.get("tool_use_id"))
    }


def _sent(event: dict[str, Any], arrived: set[str]) -> set[str]:
    """The forms (``phases.phase_lines``) of the messages that ``event`` sent to another session, of those ``arrived``."""
    inputs = [call.get("input") for call in _calls(event, _SEND_TOOL) if call.get("id") in arrived]
    messages = [given.get("message") for given in inputs if isinstance(given, dict)]
    return {line for message in messages if isinstance(message, str) for line in phase_lines(message)}


def last_turn(session: object) -> Turn | None:
    """The last turn of the conversation ``session``; ``None`` when there is none, or none that can be read.

    Claude Code writes one event for each part of a message, under the message's id. The turn goes back to the end of
    the one before: a message delivered in a turn that was cut, then went on, was delivered all the same.
    """
    events = _heard(session)
    last = next(events, None)
    if last is None:
        return None
    return _turn(last, events)[0] if last.ends else Turn(ended=False)


class _Heard(NamedTuple):
    """A message of a conversation read from its end: its ``event``; ``ends``, whether a turn ended on it, on
    ``end_turn`` or on a question card, but one that was refused, after which the turn went on; ``answered``, whether
    the orchestrator wrote after it."""

    event: dict[str, Any]
    ends: bool
    answered: bool


def _heard(session: object, answers: Callable[[str], bool] = lambda _text: False) -> Iterator[_Heard]:
    """The messages of the conversation ``session``, the last one first; ``answers`` knows those of the orchestrator."""
    refused: set[object] = set()
    answered = False
    for event in _events(session):
        answered = answered or answers(_received(event))
        if not _is_message(event):
            continue
        ends = False
        if event["type"] == "user":
            refused |= {part.get("tool_use_id") for part in claude_cli._parts(event) if part.get("is_error") is True}
        else:
            ends = _on_end_turn(event) or any(call.get("id") not in refused for call in _calls(event, _QUESTION_TOOL))
        yield _Heard(event, ends, answered)


def _on_end_turn(event: dict[str, Any]) -> bool:
    return event["type"] == "assistant" and event["message"].get("stop_reason") == "end_turn"


def _turn(last: _Heard, events: Iterator[_Heard]) -> tuple[Turn, _Heard | None, Iterator[_Heard]]:
    """The turn that ended on ``last``, the rest of it taken from ``events``; the message that ended the turn before,
    ``None`` when there is none; and what comes before that one. What the turn sent is looked for past the cards that
    were answered, for the phase goes on in the same turn."""
    mark, before = _mark(last.event), None
    text, at = claude_cli._said(last.event), claude_cli._text(last.event.get("timestamp"))
    arrived: set[str] = set()
    sent: set[str] = set()
    past: list[_Heard] = []
    for heard in events:
        event = heard.event
        if before is not None:
            past.append(heard)
        if event["type"] == "user":
            arrived |= _arrived(event)
        elif mark is not None and event["message"].get("id") == mark:
            text = text or claude_cli._said(event)
        else:
            before = before or (heard if heard.ends else None)
            if _on_end_turn(event):
                break
        sent |= _sent(event, arrived)
    asked, delivered = bool(_calls(last.event, _QUESTION_TOOL)), deciding_line(text or "") in sent
    return Turn(True, asked, text, mark, at, delivered), before, itertools.chain(past, events)


def _mark(event: dict[str, Any]) -> str | None:
    return (
        claude_cli._text(event["message"].get("id"))
        or claude_cli._text(event.get("uuid"))
        or claude_cli._text(event.get("timestamp"))
    )


def starting_mark(session: object, answers: Callable[[str], bool]) -> str:
    """The ``mark`` of the last turn of the conversation ``session`` that ended before the last message that ``answers``
    knows, the orchestrator's: what was asked until there was handled. Empty when there is none, for the start."""
    ended = (_mark(heard.event) for heard in _heard(session, answers) if heard.ends and heard.answered)
    return next(ended, None) or ""


def messages(session: object, after: str, answers: Callable[[str], bool]) -> list[Turn]:
    """The turns of the conversation ``session`` that ended on a question or a report (``phases.WAITING_LINES``), the
    oldest first: those since the one whose ``mark`` is ``after``, empty for the start; when it is not there, those
    since :func:`starting_mark`. One that was delivered, and that the orchestrator, whose messages ``answers`` knows,
    wrote after, was handled by hand: it is left out."""
    events, found = _heard(session, answers), []
    last = next((heard for heard in events if heard.ends), None)
    while last is not None and _mark(last.event) != after:
        answered = last.answered
        turn, last, events = _turn(last, events)
        if deciding_line(turn.text or "") in WAITING_LINES and not (turn.delivered and answered):
            found.append(turn)
    if last is None and after:
        return messages(session, starting_mark(session, answers), answers)
    return found[::-1]


def waits(session: object, answers: Callable[[str], bool]) -> bool:
    """Whether the phase in the conversation ``session`` waits for an answer: its last turn ended on a question card, or
    it asked or reported (``phases.WAITING_LINES``), at the end of a turn or by a message that arrived, and nothing
    ended that since: a message that ``answers`` knows, or its user who took it over, or gave it back with no question
    left. What else it said since changes nothing."""
    turn = last_turn(session)
    if turn is not None and turn.asked:
        return True
    arrived: set[str] = set()
    for event in _events(session):
        if answers(_received(event)):
            return False
        if not _is_message(event):
            continue
        arrived |= _arrived(event)
        ended = event["message"].get("stop_reason") == "end_turn"
        if lines := _sent(event, arrived) | set(phase_lines(claude_cli._said(event) or "") if ended else []):
            return not lines.isdisjoint(WAITING_LINES)
    return False


def turn_ended(session: object) -> bool:
    """Whether the last turn of the conversation ``session`` ended: its last message is the agent's, stopped on
    ``end_turn``, or on a call of the question tool, which waits for its answer.

    Anything else is a turn cut short: a conversation that cannot be read, or a message that arrived with no answer, one
    that Claude Code marks as its own (``isMeta``), as a message of another session, included. A cut told for nothing
    costs a look, one not told loses work.
    """
    turn = last_turn(session)
    return turn is not None and turn.ended
