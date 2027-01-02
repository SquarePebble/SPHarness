"""The ``claude -p`` runs, their command lines and what they print; the short ``claude`` commands, which start, list and
remove the sessions; and which session this one is.

What runs a command here never raises, closes ``stdin`` and has a time limit, but for :func:`remove_session_detached`,
for which nobody waits. The output of the short commands (``backgrounded · <id>``, ``claude agents --json``, ``No
session matching``) is read here only, as Claude Code 2.1.335 prints it; that of ``claude auth status``, as 2.1.358 does.

How a session is started and listed: ``SPHarness/docs/harness.md``, "The launch"; how it ends:
``SPHarness/docs/sessions.md``.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import subprocess
import tempfile
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import models  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]

from utils import last_line  # type: ignore[import-not-found]

# --------------------------------------------------------------------------- #
# The runs of ``claude -p``: their command lines, their events, the quota
# --------------------------------------------------------------------------- #

# A run that is nobody's session: it leaves nothing in the list of the sessions to resume.
_RUN = ("claude", "-p", "--no-session-persistence")
_STREAM = ("--output-format", "stream-json", "--verbose")
# What ``apiKeySource`` says of a run on the key's command, and of one on the subscription.
KEY_SOURCES = {"apiKeyHelper": "credits", "none": "subscription"}
# In the environment of a reviewer run: its own sub-agents run in the foreground, so it waits for all of them in one
# request, where the end of each would wake it.
REVIEWER_ENV = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}
# The settings of every reviewer run, its sub-agents included. ``AGENTS.md`` imports the page that says how a session
# leads a task: a reviewer leads nothing, and would read the pages it names. The rest of ``AGENTS.md`` stays.
REVIEWER_SETTINGS = {"claudeMdExcludes": ["**/SPHarness/docs/method.md"]}


def reviewer_argv(agent: str, effort: str | None, settings: str | None = None) -> list[str]:
    """A reviewer run, its prompt on standard input; ``settings``, the file of a keyed run, which holds
    ``REVIEWER_SETTINGS`` too: Claude Code takes one ``--settings``.

    No MCP server: a reviewer's tools name none, and loading them costs it
    time and context. ``--effort`` because the effort of an agent's frontmatter reaches a
    sub-agent only. No permission mode, so the user's own; what would wait for an approval is refused.
    """
    return [
        *_RUN,
        "--agent",
        agent,
        *(["--effort", effort] if effort else []),
        "--strict-mcp-config",
        "--permission-prompts",
        "none",
        *_STREAM,
        "--include-partial-messages",
        "--settings",
        settings or json.dumps(REVIEWER_SETTINGS),
    ]


def usage_argv() -> list[str]:
    """Claude Code's own ``/usage``: no model call, and no MCP server, which would outlive a call stopped in time."""
    return [*_RUN, "--strict-mcp-config", "/usage"]


def probe_argv() -> list[str]:
    """The smallest run on the subscription, for the quota its ``rate_limit_event`` holds: the cheapest model, no
    tool, no MCP server, no settings, a one-line system prompt."""
    return [
        *_RUN,
        "--model",
        models.model_for("fast"),
        "--system-prompt",
        "Answer ok.",
        "--tools",
        "",
        "--strict-mcp-config",
        "--setting-sources",
        "",
        *_STREAM,
        "ok",
    ]


@dataclass(frozen=True)
class Window:
    """One window of the subscription's quota: the percentage used, and when it starts again."""

    used: float
    resets_at: datetime


@dataclass(frozen=True)
class Reading:
    """The two windows of the subscription's quota, as a run on it reports them."""

    five_hour: Window
    seven_day: Window


@dataclass(frozen=True)
class RunResult:
    """The end of a run: its report, or its error; ``denials``, the actions refused during it, each
    ``{"tool", "input"}``; ``cost``, the total of its conversation so far in dollars, the earlier turns included, as
    Claude Code estimates it."""

    is_error: bool
    api_error_status: int | None
    text: str
    denials: tuple[dict[str, Any], ...] = ()
    cost: float | None = None


@dataclass(frozen=True)
class SubagentEvent:
    """What one line says of a sub-agent of the run, known by the tool call that started it (``call``).

    ``started``: the name of the agent that the call starts. ``report``: what
    it handed back, word for word. ``ended``: it is over, ``text`` being the
    last words of one that ended well and ``error`` why the other did not.
    ``status``: the HTTP error that it ended on, or is about to retry on.
    """

    call: str
    started: str | None = None
    report: str | None = None
    ended: bool = False
    text: str | None = None
    error: str | None = None
    status: int | None = None


@dataclass(frozen=True)
class RunEvent:
    """What one line of a run's stream-json output says, of what the harness reads there.

    ``answered``: the API answered, with an error too, or the run ended; a
    retry with no status is a network that does not answer. ``key_source``: the
    ``apiKeySource`` of its ``init``; ``session_id`` and ``permission_mode``,
    its ``session_id`` and ``permissionMode``. ``retry_status``: the error the
    CLI is about to retry on. ``limit_reached``: the subscription's limit.
    ``text``: the last text of an answer of the agent. ``subagents``: what it
    says of the sub-agents of the run.
    """

    answered: bool = False
    key_source: str | None = None
    session_id: str | None = None
    permission_mode: str | None = None
    text: str | None = None
    retry_status: int | None = None
    limit_reached: bool = False
    reading: Reading | None = None
    result: RunResult | None = None
    subagents: tuple[SubagentEvent, ...] = ()


def read_event(line: str) -> RunEvent:
    """Read one line of a run's output; a line that is no event, or one of another shape, says nothing. Never
    raises: these fields are no documented contract, read as Claude Code 2.1.352 prints them."""
    try:
        event = json.loads(line)
    except ValueError, RecursionError:
        return RunEvent()
    if not isinstance(event, dict):
        return RunEvent()
    kind = event.get("type")
    if kind == "system":
        if event.get("subtype") == "init":
            source, session, mode = (_text(event.get(key)) for key in ("apiKeySource", "session_id", "permissionMode"))
            return RunEvent(key_source=source, session_id=session, permission_mode=mode)
        status = _status(event.get("error_status")) if event.get("subtype") == "api_retry" else None
        return RunEvent(answered=status is not None, retry_status=status)
    if kind == "rate_limit_event":
        info = event.get("rate_limit_info")
        info = info if isinstance(info, dict) else {}
        return RunEvent(answered=True, limit_reached=info.get("status") == "rejected", reading=_reading(info))
    if kind == "result":
        text = event.get("result")
        result = RunResult(
            is_error=event.get("is_error") is not False,
            api_error_status=_status(event.get("api_error_status")),
            text=text if isinstance(text, str) else "",
            denials=_denials(event.get("permission_denials")),
            cost=_number(event.get("total_cost_usd")),
        )
        return RunEvent(answered=True, result=result)
    # A sub-agent's answer comes in the same stream, with the tool call that started it: never the agent's own words.
    own = kind == "assistant" and event.get("parent_tool_use_id") is None
    return RunEvent(
        answered=kind in ("stream_event", "assistant"),
        text=_said(event) if own else None,
        subagents=tuple(_subagents(kind, event)),
    )


# The status in the words of a sub-agent that an API error ended: "(error type rate_limit, HTTP 429, model …)".
_HTTP_STATUS = re.compile(r"\bHTTP (\d{3})\b")


def _subagents(kind: object, event: dict[str, Any]) -> Iterator[SubagentEvent]:
    """What ``event`` says of the run's sub-agents: the call that starts one, its hand-back, its retries, its end."""
    parent = _text(event.get("parent_tool_use_id"))
    if kind == "tool_progress" and parent is not None:
        retry = event.get("subagent_retry")
        if isinstance(retry, dict):
            yield SubagentEvent(parent, status=_status(retry.get("error_status")))
    for part in _parts(event):
        given = part.get("input") if isinstance(part.get("input"), dict) else {}
        call = _text(part.get("id"))
        if kind == "assistant" and part.get("type") == "tool_use":
            if parent is None and part.get("name") == "Agent" and call is not None:
                yield SubagentEvent(call, started=_text(given.get("subagent_type")))
            elif parent is not None and part.get("name") == "SubagentHandback":
                yield SubagentEvent(parent, report=_text(given.get("message")))
        call = _text(part.get("tool_use_id"))
        if kind == "user" and parent is None and part.get("type") == "tool_result" and call is not None:
            yield _end_of_subagent(call, part, event.get("tool_use_result"))


def _end_of_subagent(call: str, part: dict[str, Any], result: object) -> SubagentEvent:
    """The end of the sub-agent ``call``, by the ``tool_use_result`` of its event: the text there is its own, the one
    of the tool's result is framed and indented."""
    if isinstance(result, dict) and part.get("is_error") is not True:
        handback, content = result.get("handbackReport"), result.get("content")
        report = _text(handback.get("text")) if isinstance(handback, dict) else None
        texts = [each.get("text") for each in content if isinstance(each, dict)] if isinstance(content, list) else []
        said = "\n".join(text for text in texts if isinstance(text, str))
        return SubagentEvent(call, report=report, ended=True, text=said or None)
    error = _text(result) or _text(part.get("content")) or "it failed and gave no reason"
    status = _HTTP_STATUS.search(error)
    return SubagentEvent(call, ended=True, error=error, status=int(status.group(1)) if status else None)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _said(event: dict[str, Any]) -> str | None:
    """The last text of an ``assistant`` event."""
    return next(
        (part["text"] for part in reversed(_parts(event)) if part.get("type") == "text" and _text(part.get("text"))),
        None,
    )


def _parts(event: dict[str, Any]) -> list[dict[str, Any]]:
    """The parts of the message of an ``assistant`` or ``user`` event."""
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [part for part in content if isinstance(part, dict)] if isinstance(content, list) else []


def _denials(value: object) -> tuple[dict[str, Any], ...]:
    """The refused actions of a ``result``'s ``permission_denials``, each ``{"tool", "input"}``, once. Of a change of a
    file, the input keeps the path alone: it is what the user allows, and the text may be long. Any other action is
    whole: it is what they judge."""
    found: list[dict[str, Any]] = []
    for entry in value if isinstance(value, list) else []:
        if not isinstance(entry, dict) or not _text(entry.get("tool_name")):
            continue
        tool, given = entry["tool_name"], entry.get("tool_input")
        given = given if isinstance(given, dict) else {}
        if tool in _EDITS:
            given = {name: text for name, text in given.items() if name in _FILE_FIELDS}
        action = {"tool": tool, "input": given}
        if action not in found:
            found.append(action)
    return tuple(found)


# The fields of a tool's input that name the file it acts on.
_FILE_FIELDS = ("file_path", "notebook_path", "path")
# Claude Code's rules for files: ``Edit(...)`` covers every tool that changes a file, ``Read(...)`` every one that
# reads; a search names a directory, whose files the rule covers.
_EDITS = frozenset({"Edit", "MultiEdit", "Write", "NotebookEdit"})
_READS = frozenset({"Read", "NotebookRead"})
_SEARCHES = frozenset({"Grep", "Glob"})


def denied_rule(tool: str, given: dict[str, Any]) -> str | None:
    """The permission rule that allows the refused action ``tool`` on ``given``, and nothing wider, in Claude Code's own
    forms: ``Bash(<the command>)`` for a command, ``Edit(//<path>)`` for a change of a file and ``Read(//<path>)`` for
    a read of one (``//`` opens an absolute path there, whose ``*``, ``?`` and ``[`` are escaped: they are patterns
    there), else the tool's name. ``None`` for a command that holds a ``*``, which a rule reads as "anything": only a
    take-over of the phase does it."""
    command = given.get("command")
    if tool == "Bash" and _text(command):
        return None if "*" in command else f"Bash({command})"
    path = next((given[field] for field in _FILE_FIELDS if _text(given.get(field))), None)
    if path is None or tool not in _EDITS | _READS | _SEARCHES:
        return tool
    path = re.sub(r"([*?\[])", r"\\\1", path)
    where = f"/{path}" if path.startswith("/") else path
    if tool in _SEARCHES:
        where = f"{where.rstrip('/')}/**"
    return f"{'Edit' if tool in _EDITS else 'Read'}({where})"


def _status(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _number(value: object) -> float | None:
    """``value`` when it is a finite number, zero or more."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return float(value)


def _reading(info: dict[str, Any]) -> Reading | None:
    windows = info.get("unifiedWindows")
    if not isinstance(windows, dict):
        return None
    five_hour, seven_day = (_window(windows.get(name)) for name in ("five_hour", "seven_day"))
    return None if five_hour is None or seven_day is None else Reading(five_hour, seven_day)


def _window(value: object) -> Window | None:
    if not isinstance(value, dict):
        return None
    used, resets = _number(value.get("utilization")), _number(value.get("resetsAt"))
    if used is None or resets is None:
        return None
    try:
        return Window(used=round(used * 100, 2), resets_at=datetime.fromtimestamp(resets, UTC))
    except OverflowError, ValueError, OSError:
        return None


_SESSION_LINE = re.compile(r"^Current session: (\d{1,3}(?:\.\d+)?)% used", re.MULTILINE)
_ELAPSED = re.compile(r"^Current session: .*? · (?=\d)(?:(\d+)h ?)?(?:(\d+)m )?of 5h\b", re.MULTILINE)
_WEEK_LINE = re.compile(r"^Current week \(all models\): (\d{1,3}(?:\.\d+)?)% used · day ([1-7]) of 7\b", re.MULTILINE)


def read_usage(text: str) -> tuple[float, float, int] | None:
    """``(5-hour %, week %, day of the week's quota)`` from the text of ``/usage``; ``None`` unless both lines are
    there: at times it gives none. The rest of the text names local paths: nothing of it is kept."""
    session, week = _SESSION_LINE.search(text), _WEEK_LINE.search(text)
    if session is None or week is None:
        return None
    return float(session.group(1)), float(week.group(1)), int(week.group(2))


def session_elapsed(text: str) -> timedelta | None:
    """The time gone in the 5-hour window, from the text of ``/usage`` (``3h 25m of 5h``, either part missing);
    ``None`` when it does not say it."""
    found = _ELAPSED.search(text)
    if found is None:
        return None
    return timedelta(hours=int(found.group(1) or 0), minutes=int(found.group(2) or 0))


# --------------------------------------------------------------------------- #
# A phase run as a process
# --------------------------------------------------------------------------- #

# How long a phase's process waits for the background work it started, its reviewers included: longer than their
# own deadline (``run_reviewers.DEADLINE_S``).
PHASE_WAIT_MS = 60 * 60 * 1000
PHASE_WAIT_ENV = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"
# The mode a phase's process runs in first, and the one it runs in again when Claude Code does not run it in that one.
AUTO_MODE = "auto"
EDITS_MODE = "acceptEdits"


def phase_run_argv(
    agent: str,
    session_id: str,
    *,
    resume: bool,
    permission_mode: str,
    model: str | None = None,
    allow: Sequence[str] = (),
    settings: str | None = None,
) -> list[str]:
    """One turn of a phase run as ``claude -p``, its message on standard input: the conversation ``session_id``,
    started (``--session-id``) or resumed. It keeps its conversation, and loads the MCP servers that a session of the
    phase loads. Anything that would wait for an approval is refused. ``allow``: rules allowed for this turn only.
    ``settings``: the file of a turn on the credits (:func:`pin.keyed_run_settings`), which holds those rules itself; such
    a turn also gives its partial messages, so that one that thinks for long is not taken for one with no answer."""
    if settings is not None:
        given = ["--settings", settings, "--include-partial-messages"]
    else:
        given = ["--settings", json.dumps({"permissions": {"allow": list(allow)}})] if allow else []
    return [
        "claude",
        "-p",
        *(["--resume", session_id] if resume else ["--session-id", session_id]),
        "--agent",
        agent,
        *([] if model is None else ["--model", model]),
        "--permission-mode",
        permission_mode,
        "--permission-prompts",
        "none",
        *given,
        *_STREAM,
    ]


# --------------------------------------------------------------------------- #
# The short commands: the start, the listing and the removal of a session
# --------------------------------------------------------------------------- #

LAUNCH_TIMEOUT_S = 60
CLAUDE_TIMEOUT_S = 30
_BACKGROUNDED = re.compile(r"^backgrounded\s+·\s+(\S+)")
_NO_SESSION = "No session matching"
_NOT_FOUND = "claude was not found"


class _TimedOut(str):
    """Why a command was cut at its time limit, with what it had ``printed`` by then."""

    printed = ""


def _claude(argv: list[str], timeout: int, cwd: str | None = None) -> subprocess.CompletedProcess[str] | str:
    """Run a ``claude`` command; the completed process, or why it could not run (never raises), a :class:`_TimedOut`
    when it was cut."""
    try:
        return subprocess.run(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return _NOT_FOUND
    except subprocess.TimeoutExpired as exc:
        cut = _TimedOut(f"timed out after {timeout} s")
        # Bytes, whatever the encoding asked for.
        cut.printed = exc.output.decode("utf-8", "replace") if isinstance(exc.output, bytes) else exc.output or ""
        return cut
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc) or repr(exc)


INSTALL_CLAUDE = (
    "install it: curl -fsSL https://claude.ai/install.sh | bash — do what it says of your PATH, then, in a new terminal, "
    "run: claude auth login"
)
LOG_CLAUDE_IN = "run: claude auth login"


@dataclass(frozen=True)
class Readiness:
    """Whether ``claude`` can run on this machine: it can when all is empty. ``error``: it is ``missing``, or not logged
    in, and ``to_do``, what the person does about it. ``unread``: why it is not known, which is no reason to refuse."""

    error: str = ""
    to_do: str = ""
    missing: bool = False
    unread: str = ""


def readiness() -> Readiness:
    """``claude auth status``, which calls no model, in the environment as it is: an ``ANTHROPIC_API_KEY`` there is a
    login, as it is for a session. Its answer names the person and their organization: nothing of it is ever given
    back. Never raises."""
    result = _claude(["claude", "auth", "status"], CLAUDE_TIMEOUT_S)
    if result == _NOT_FOUND:
        return Readiness("the claude command is missing", INSTALL_CLAUDE, missing=True)
    if isinstance(result, str):
        return Readiness(unread=f"claude auth status gave no answer: {result}")
    try:
        answer = json.loads(result.stdout)
    except ValueError, RecursionError:
        answer = None
    # Logged out is exit 1, with the same JSON.
    logged_in = answer.get("loggedIn") if isinstance(answer, dict) else None
    if logged_in is False:
        return Readiness("the claude command is not logged in", LOG_CLAUDE_IN)
    if logged_in is not True:
        return Readiness(unread=f"claude auth status gave no answer that can be read (exit {result.returncode})")
    return Readiness()


def quota_output(argv: list[str], timeout: int) -> str:
    """What a command that asks for the quota prints, run in an empty temporary directory, where no project's
    settings nor page is read; ``""`` when it could not be run or did not end in time. Never raises."""
    try:
        with tempfile.TemporaryDirectory(prefix="sph-quota-", ignore_cleanup_errors=True) as directory:
            result = _claude(argv, timeout, cwd=directory)
    except OSError:  # no directory could be made: a full disk
        return ""
    return "" if isinstance(result, str) else result.stdout


def launch_session(work_dir: str, argv: list[str]) -> tuple[str | None, str | None]:
    """Start the session; ``(short id, None)``, or ``(None, launch_error)``. One whose command was cut after it had
    printed the id did start: a command that is cut does not cut the session."""
    if not Path(work_dir).is_dir():
        return None, f"no directory {work_dir}"
    result = _claude(argv, LAUNCH_TIMEOUT_S, cwd=work_dir)
    if not isinstance(result, str) and result.returncode != 0:
        return None, last_line(result)
    if isinstance(result, str):
        printed = result.printed if isinstance(result, _TimedOut) else ""
    else:
        printed = result.stdout or ""
    lines = [line.strip() for line in printed.splitlines() if line.strip()]
    for line in lines:
        match = _BACKGROUNDED.match(line)
        if match:
            return match.group(1), None
    if isinstance(result, str):
        return None, result
    return None, f"unexpected output: {lines[0] if lines else '(none)'}"


def listing() -> list[dict[str, Any]] | None:
    """What ``claude agents --json`` lists, sessions whose process has stopped included: those that run are
    :func:`with_process` of it. ``None`` when it cannot be read: never "nothing is running"."""
    result = _claude(["claude", "agents", "--json"], CLAUDE_TIMEOUT_S)
    if isinstance(result, str) or result.returncode != 0:
        return None
    try:
        entries = json.loads(result.stdout)
    except ValueError:
        return None
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else None


def with_process(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The sessions of ``entries`` that are open: Claude Code gives a ``pid`` to those whose process runs, only."""
    return [entry for entry in entries if "pid" in entry]


def listed_sessions() -> dict[str, str | None] | None:
    """The ``sessionId`` of each session of :func:`listing`, by its short ``id``; ``None`` when the listing cannot be
    read."""
    entries = listing()
    if entries is None:
        return None
    listed: dict[str, str | None] = {}
    for entry in entries:
        if isinstance(entry.get("id"), str):
            full = entry.get("sessionId")
            listed[entry["id"]] = full if isinstance(full, str) else None
    return listed


def open_in(work_dir: str, entry: dict[str, Any]) -> bool:
    """Whether the listed session ``entry`` is open in the worktree ``work_dir``: there, or in a directory below it."""
    cwd = entry.get("cwd")
    return isinstance(cwd, str) and Path(os.path.realpath(cwd)).is_relative_to(os.path.realpath(work_dir))


def remove_session(session: str, timeout: int = CLAUDE_TIMEOUT_S) -> str | None:
    """``claude rm <id>``: ``None`` when it is gone (removed now, or already); else why it failed."""
    result = _claude(["claude", "rm", session], timeout)
    if isinstance(result, str):
        return result
    if result.returncode == 0 or _NO_SESSION in f"{result.stdout}\n{result.stderr}":
        return None
    return last_line(result)


# At most this many ``claude rm`` at once: a sweep may find dozens of ghosts.
REMOVE_WORKERS = 6


def background_sessions(timeout: int = CLAUDE_TIMEOUT_S) -> tuple[list[dict[str, Any]] | None, str | None]:
    """The background sessions of ``claude agents --json --all``, stopped ones included, that have an ``id``:
    ``(entries, None)``, or ``(None, why the listing could not be read)``. What runs is :func:`with_process` of it."""
    result = _claude(["claude", "agents", "--json", "--all"], timeout)
    if isinstance(result, str):
        return None, result
    if result.returncode != 0:
        return None, last_line(result)
    try:
        entries = json.loads(result.stdout)
    except ValueError:
        return None, "its output is not JSON"
    if not isinstance(entries, list):
        return None, "its output is not a list"
    return [
        entry
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("kind") == "background"
        and isinstance(entry.get("id"), str)
        and entry["id"]
    ], None


def remove_sessions(ids: Sequence[str], timeout: int = CLAUDE_TIMEOUT_S) -> list[str | None]:
    """``claude rm`` on each id, at most :data:`REMOVE_WORKERS` at once; one answer per id, in order."""
    if not ids:
        return []
    with ThreadPoolExecutor(max_workers=min(len(ids), REMOVE_WORKERS)) as pool:
        # Through the module's name, so that a test that patches ``remove_session`` sees its fake.
        return list(pool.map(lambda session: remove_session(session, timeout=timeout), ids))


# --------------------------------------------------------------------------- #
# Which session this one is
# --------------------------------------------------------------------------- #


def _session_match(short_id: str) -> tuple[bool, bool, str]:
    """``(the job directory is named short_id, the session id starts with it, the session id)``: the tests of
    :func:`is_current_session`, :func:`is_guarded_session` and :func:`is_clearing_session`, in one place so that they
    cannot drift."""
    job = os.environ.get("CLAUDE_JOB_DIR", "")
    current = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    return bool(job) and Path(job).name == short_id, bool(current) and current.startswith(short_id), current


def is_current_session(short_id: str) -> bool:
    """Whether the session that this runs in is the one listed as ``short_id``: ``$CLAUDE_JOB_DIR`` ends with that id, a
    ``/clear`` or not, and ``CLAUDE_CODE_SESSION_ID`` starts with it until a ``/clear``.

    A ``claude`` started from that session's shell is taken for it, on purpose (``SPHarness/docs/sessions.md``,
    "Archiving a session"). The archive guard has a stricter test, :func:`is_guarded_session`.
    """
    by_job, by_id, _current = _session_match(short_id)
    return by_job or by_id


def is_guarded_session(short_id: str, directory: Path) -> bool:
    """The archive guard's test of "this process is the pipeline session ``short_id``": the session id starts with
    ``short_id``, or the job is that one and ``directory/guard/<short_id>.cleared`` holds the session id. Why the job
    alone is not enough: ``SPHarness/docs/sessions.md``, "Archiving a session". Never raises."""
    by_job, by_id, current = _session_match(short_id)
    if by_id:
        return True
    return by_job and bool(current) and sessions.read_cleared_session(directory, short_id) == current


def is_clearing_session(short_id: str, directory: Path) -> bool:
    """Whether a ``/clear`` (``SessionStart`` with ``source: clear``) is the pipeline session ``short_id``'s own: the
    job is that one, and ``CLAUDE_PID``, which a ``/clear`` keeps, is the process that
    ``directory/guard/<short_id>.pid`` holds. Never raises."""
    by_job, _by_id, _current = _session_match(short_id)
    process = os.environ.get("CLAUDE_PID", "")
    return by_job and bool(process) and sessions.read_session_process(directory, short_id) == process


def remove_session_detached(session: str) -> None:
    """``claude rm <id>`` in its own process session, every stream closed, not waited for; never raises. For a session
    that removes itself, by the archive guard or by ``close_session.py``: a child of that session would die with it and
    leave it listed as stopped."""
    with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
        subprocess.Popen(
            ["claude", "rm", session],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
