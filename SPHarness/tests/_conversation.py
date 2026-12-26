"""The events of a conversation as Claude Code writes them, whose form it does not promise: written once for the tests."""

from __future__ import annotations

from typing import Any

AT = "2026-12-25T10:00:00Z"
# What Claude Code writes beside the answer of a ``SendMessage`` that found its session.
ARRIVED = {"toolUseResult": {"success": True, "message": "sent"}}


def says(message: str, *parts: dict[str, Any], at: str = AT, stop: str = "end_turn") -> dict[str, Any]:
    """An event of the agent; Claude Code writes one for each part of a message, under the message's id."""
    said = {"role": "assistant", "id": message, "stop_reason": stop, "content": list(parts)}
    return {"type": "assistant", "timestamp": at, "message": said}


def requested(message: str, new: int, written: int, read: int, **more: object) -> dict[str, Any]:
    """An event of the agent with the counts of its request: the tokens read ``new``, ``written`` to the cache, and
    ``read`` in it. ``more`` is added to the event."""
    event = {**says(message, stop="tool_use"), **more}
    event["message"]["usage"] = {
        "input_tokens": new,
        "cache_creation_input_tokens": written,
        "cache_read_input_tokens": read,
        "output_tokens": 900,
    }
    return event


def sent(message: str, part: dict[str, Any] | None = None, *, at: str = AT, **result: object) -> list[dict[str, Any]]:
    """A message sent to another session, and what the tool answered: ``part``, more of its result, ``result`` of its
    event."""
    call = {"type": "tool_use", "id": "t-1", "name": "SendMessage", "input": {"to": "the epic", "message": message}}
    answer = {"type": "tool_result", "tool_use_id": "t-1", "content": [{"type": "text", "text": "…"}], **(part or {})}
    back = {"type": "user", "timestamp": at, "message": {"role": "user", "content": [answer]}, **result}
    return [says("m-send", call, at=at, stop="tool_use"), back]
