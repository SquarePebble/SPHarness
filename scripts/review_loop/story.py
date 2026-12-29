"""The story: its discoveries, and what each line of them must look like."""

from __future__ import annotations

import re
from typing import Any

import task_names  # type: ignore[import-not-found]

from .store import LedgerError, _Ctx

_FOUND_HEADING = "### Found during implementation"
_SECTION_END_RE = re.compile(r"^#{1,3}\s")
_TAIL = r"(?P<tail>Blocked by #(?P<blocker>\d+)|Free)\.?"
_ENTRY_RE = re.compile(rf"^- D-(?P<n>\d+) — (?P<title>.+?) — (?P<line>.+)\. {_TAIL}$")
_STRUCK_RE = re.compile(rf"^- ~~D-(?P<n>\d+) — (?P<title>.+?) — (?P<line>.+)\. {_TAIL}~~(?:\s.*)?$")


def _story_entries(text: str) -> list[list[str]]:
    """The raw lines of each ``- `` entry of the ``### Found during implementation`` sections.

    Lines inside a code fence are never a heading nor an entry (a story may
    quote the format); every section of that name is read.
    """
    entries: list[list[str]] = []
    inside = False
    fence: str | None = None
    current: list[str] | None = None
    for line in text.splitlines():
        stripped = line.lstrip()
        if fence is not None:
            if stripped.startswith(fence):
                fence = None
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            current = None
            continue
        if not inside or _SECTION_END_RE.match(line):
            inside = line.rstrip() == _FOUND_HEADING
            current = None
            continue
        if line.startswith("- "):
            current = [line.rstrip()]
            entries.append(current)
        elif current is not None and line.strip() and line[0].isspace():
            current.append(line.rstrip())
        else:
            current = None
    return entries


def _story(ctx: _Ctx) -> str:
    """The story in the worktree, empty when there is none."""
    path = ctx.root / task_names.names().story_path(ctx.issue)
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""
    except UnicodeDecodeError as exc:
        raise LedgerError(1, "the story is not valid UTF-8", path=str(path)) from exc


def _discoveries(text: str, issue: int) -> tuple[dict[int, dict[str, Any]], list[str]]:
    """``(entries, malformed)`` of the discovery section of the story ``text``; no section → nothing.

    A struck entry (absorbed into the story's scope) is read, so that its
    number stays taken, and left out.
    """
    parsed: list[tuple[str, int, dict[str, Any], bool]] = []
    malformed: list[str] = []
    for lines in _story_entries(text):
        if not lines[0].startswith(("- D-", "- ~~D-")):
            continue
        raw = "\n".join(lines)
        joined = " ".join(part.strip() for part in lines)
        struck = joined.startswith("- ~~")
        m = (_STRUCK_RE if struck else _ENTRY_RE).match(joined)
        if m is None or (m.group("blocker") is not None and int(m.group("blocker")) != issue):
            malformed.append(raw)
            continue
        item = {"title": m.group("title"), "line": m.group("line"), "blocked": m.group("blocker") is not None}
        parsed.append((raw, int(m.group("n")), item, struck))
    counts: dict[int, int] = {}
    for _raw, n, _item, _struck in parsed:
        counts[n] = counts.get(n, 0) + 1
    entries: dict[int, dict[str, Any]] = {}
    for raw, n, item, struck in parsed:
        if counts[n] > 1:
            malformed.append(raw)
        elif not struck:
            entries[n] = item
    order = {raw: i for i, raw in enumerate("\n".join(lines) for lines in _story_entries(text))}
    malformed.sort(key=order.__getitem__)
    return entries, malformed
