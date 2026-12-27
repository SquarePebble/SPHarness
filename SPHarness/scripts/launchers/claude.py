"""Launcher for Claude Code: the phase pin, and the next phase's session.

A hand-off ends with one question; on the user's yes, ``build_payload``
starts the next phase's session in the background::

    claude --bg --agent sph-<phase> -n "<title>" --remote-control "<title>" \
        "Start the <phase> phase."

with the worktree as ``cwd`` and ``stdin`` closed. The session runs as the
phase's agent, on that agent's model, in the user's own permission mode,
with Remote Control on: it is listed once in the desktop app's sidebar and
on the phone, by its name, and starts working at once. ``<title>`` is
``<prefix>_<N> <phase word> <short name>``. Every session started is recorded
(``launchers/sessions.py``) so that the finish removes it.

Every ``claude`` call in this module closes ``stdin``, has a timeout and
never raises: a failed launch is a ``launch_error`` and a command the user
can run by hand. The output parsed (``backgrounded · <id>``,
``claude agents --json``, ``No session matching``) is that of Claude Code
2.1.335; it is read here only.

The sweep removes the background sessions the pipeline started
whose worktree is gone, and shows the notices of the sessions the
archive guard (``session_guard.py``) found archived. It also marks archived
the conversations of the task worktrees that are gone
(:func:`archive_conversation`).

The pin — ``agent``, ``effortLevel`` and the context limit
(``autoCompactWindow``, ``idleCompaction``) in the worktree's
``.claude/settings.local.json`` — is still written at every hand-off: a
session opened by hand in the desktop app runs as the phase's agent, and
every session of the phase, launched ones included, has the limit.

A reviewer run — ``claude -p --agent <reviewer>``, started by
``run_reviewers.py`` — has here its command line, the reading of its
stream-json events, and the two ways to ask the subscription's quota:
``/usage`` and a tiny probe run. When the person's settings name a command
that prints an API key, the pin write and each review deny that command to
the agents (:func:`deny_key_command`).
"""

from __future__ import annotations

import contextlib
import itertools
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

import models  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    LONG_AGENTS,
    PHASE_TO_AGENT,
    PHASE_WORD,
    REPORT_LINE,
    WAITING_LINES,
    deciding_line,
    phase_lines,
    phase_name,
    phase_word,
    resolve_agent_for_next_cmd,
)

# Separate import block on purpose: ``utils`` is a sibling top-level module
# under ``SPHarness/scripts/``, not part of the ``launchers`` package. Not an isort
# ``I001`` violation — verify with ``ruff check --select I001`` before
# "fixing" it. (``models`` and ``project_settings`` are siblings too, but
# isort sorts them into the block above.)
from utils import atomic_write, is_worktree, last_line  # type: ignore[import-not-found]

# Mode for a freshly created pin file. Owner-only because this file can
# carry an ``env`` block with a token, and because a fresh worktree has no
# existing mode to honour. An existing file's mode is copied, not replaced.
_PRIVATE_MODE = 0o600


def _is_linked_worktree(work_dir: str) -> bool:
    """Return ``True`` if ``work_dir`` is a **linked git worktree**.

    A linked worktree's ``.git`` is a **file** holding a ``gitdir:``
    pointer; the main checkout's — and any second clone's — is a directory,
    and a throwaway path has none. That one ``stat`` is the actual
    containment check, so it runs first.

    ``utils.is_worktree`` alone is **not** sufficient and must not be used
    as if it were: it is ``resolve() != get_main_worktree().resolve()``,
    i.e. "is not the main checkout". It answers ``True`` for any throwaway
    path, and since ``get_main_worktree()`` takes no ``cwd``, even for this
    repo's main checkout when called from inside a different repo. It is
    kept here as the explicit statement of intent, after the real check.
    """
    if not (Path(work_dir) / ".git").is_file():
        return False
    return is_worktree(work_dir)


def _read_settings(target: Path, what: str) -> dict | None:
    """Return ``target``'s settings dict, or ``None`` to leave it alone.

    ``None`` means "do not write anything, skip ``what``" (the phase pin, or the deny rules). The user's bytes
    are never modified by this function or by anything downstream of a
    ``None``: this file holds the user's own ``permissions`` decisions, so
    anything we do not fully understand is left alone.

    Three outcomes:

    * **absent** → ``{}``; there is nothing to preserve, so the caller
      writes a fresh file.
    * **present and a JSON object** → the parsed dict, for a shallow merge.
      Decoded as ``utf-8-sig`` so a leading BOM — which several editors
      write by default, and which is *valid* — parses instead of being
      treated as corruption.
    * **anything else** → ``None`` with a warning naming the file, the
      reason, and the remedy. That covers unreadable (``OSError``:
      ``EACCES``, ``EINTR``, a lock, ``EIO`` on a network mount),
      unparseable (``ValueError``, which subsumes ``json.JSONDecodeError``
      *and* ``UnicodeDecodeError``), and parsed-but-not-an-object
      (``null``, ``[1, 2]``, ``"x"`` — a shallow merge would raise outside
      any guard).

    The skip is **terminal, not transient**: nothing repairs the file, so
    every later handoff re-reads it and refuses again. That is why the
    warnings name the remedy explicitly.
    """
    if not target.exists():
        return {}
    try:
        raw = target.read_bytes()
    except OSError as exc:
        print(
            f"warning: could not read {target} ({exc}); leaving it untouched "
            f"and skipping {what} — fix the file's permissions",
            file=sys.stderr,
        )
        return None
    try:
        parsed = json.loads(raw.decode("utf-8-sig"))
    except ValueError as exc:
        print(
            f"warning: {target} does not parse as JSON ({exc}); leaving it "
            f"untouched and skipping {what} — every later handoff "
            f"will skip too until it is repaired; "
            f"`rm {target}` recreates it at 0600",
            file=sys.stderr,
        )
        return None
    if not isinstance(parsed, dict):
        print(
            f"warning: {target} is not a JSON object "
            f"(got {type(parsed).__name__}); leaving it untouched and "
            f"skipping {what} — every later handoff will skip too "
            f"until it is repaired; `rm {target}` recreates it at 0600",
            file=sys.stderr,
        )
        return None
    return parsed


def _pinned(settings: dict, agent: str, effort: str | None, limit: int | None) -> dict:
    """``settings`` with ``agent`` (its effort and its context limit) pinned.

    The pin owns exactly four keys: ``agent``; ``effortLevel``, ``effort``;
    ``autoCompactWindow``, ``limit``, the size near which Claude Code may
    summarise the conversation; and ``idleCompaction``, ``false`` with a
    ``limit``, so that a conversation left idle is not summarised below it.
    One whose value is ``None`` is removed, so a phase never inherits the
    previous phase's. It never writes ``model``; a ``model`` already in the
    file is the user's and is kept.
    """
    owned = {
        "agent": agent,
        "effortLevel": effort,
        "autoCompactWindow": limit,
        "idleCompaction": None if limit is None else False,
    }
    merged = {**settings, **owned}
    return {key: value for key, value in merged.items() if key not in owned or value is not None}


def _context_limit(work_dir: str, agent: str) -> tuple[int | None, str | None]:
    """The context limit to pin for ``agent`` in the worktree ``work_dir``, and what to tell the user of a setting that
    cannot be used: no limit is then pinned, and the hand-off goes on."""
    if agent not in LONG_AGENTS or not _is_linked_worktree(work_dir):
        return None, None
    main = project_settings.main_checkout_of(work_dir)
    if main is None:
        return None, None
    try:
        return project_settings.phase_context_limit(main), None
    except project_settings.SettingsError as exc:
        return None, f"the harness sets no context limit for this phase: {exc}"


def _render(settings: dict) -> str:
    """The on-disk form of ``settings``."""
    return json.dumps(settings, indent=2) + "\n"


def _late_render(target: Path, change: Callable[[dict], dict]) -> str | None:
    """Re-render from ``target``'s current bytes, or ``None`` to keep the first.

    Shrinks — it does not close — the read-modify-write race against the
    live Claude Code session that owns this file: the handoff normally runs
    from inside a session on this very worktree, so a permission the user
    approves between our first read and the publish would otherwise be
    dropped. Silent by design: the first read already warned about anything
    wrong, and anything unreadable or unparseable here simply leaves the
    first render standing. ``utf-8-sig`` for the same reason as
    ``_read_settings``.
    """
    try:
        parsed = json.loads(target.read_bytes().decode("utf-8-sig"))
    except OSError, ValueError:
        return None
    return _render(change(parsed))


def _write_phase_agent(work_dir: str, agent: str, effort: str | None, limit: int | None) -> bool:
    """Pin ``agent`` into ``<work_dir>/.claude/settings.local.json``.

    The pin also carries the phase's ``effortLevel`` (``effort``;
    removed when ``None``). Frontmatter ``effort:`` reaches sub-agents but
    not the main session, so this key is the main session's only path. So
    are the two keys of the context limit (``limit``; removed when
    ``None``), for a launched session, one resumed and a process alike. The
    settings pin fixes the **agent**, not the model: frontmatter decides the
    model on the CLI surface (and for sub-agents), while the Claude GUI's
    model picker decides the main session's and must be set by hand — the
    handoff names it as ``phase_model``. A settings ``model``
    key loses to the GUI picker, so this writer never sets one.

    The Claude Code **GUI** has no ``--agent`` flag, so the only way to
    boot a GUI session as a phase orchestrator is the ``agent`` settings
    key, which Claude Code reads at *session* start. Writing it at every
    handoff keeps the worktree pinned to the phase the pipeline just
    handed off to. ``--agent`` overrides that key in a CLI session, which
    obeys the others. See ``SPHarness/docs/harness.md`` → "GUI launch surface
    (Claude Code Desktop)".

    Guards, in this order (the order is load-bearing):

    1. the phase agent file must exist at
       ``<work_dir>/.claude/agents/<agent>.md`` — a pure filesystem check,
       first so it short-circuits before any subprocess. An unknown agent
       name falls back to the default agent *silently*, and the GUI
       displays no agent name, so a bad pin would be invisible. This skip
       warns on stderr: it is a real anomaly, not a designed no-op.
       (Project-scoped agents only; user-scope ``~/.claude/agents/`` is
       out of scope.)
    2. ``work_dir`` must be a **linked worktree** — see
       ``_is_linked_worktree``. Silent: it is the designed no-op for
       ``--no-worktree`` and the main-checkout phases, which the caller
       reports via ``phase_agent_pinned``.

    ``agent`` is always replaced (the other keys of :func:`_pinned` set or
    removed); every other top-level key is preserved
    (shallow merge). This file is **not** machine-written — Claude Code
    persists the user's per-project ``permissions`` decisions (and
    ``model``, ``env``, …) in it. Two consequences, both deliberate:

    * anything we cannot read, or cannot parse as a JSON object, is **left
      exactly as it is** and the pin is skipped;
    * a **symlink** is **refused**, not followed, at any of the three paths
      this function touches: ``.claude``, the settings file, and the temp
      sibling. Those three are the writes, so refusing them keeps the writes
      inside ``work_dir``. (Stated as the enumeration it is, rather than as
      an invariant: an earlier phrasing claimed containment "by
      construction" while the temp was still missing from the list.)

    Best-effort by contract — a handoff must never break because of this
    write, hence the suppressed temp cleanup. Warnings go to
    ``sys.stderr``; ``stdout`` carries the JSON payload that
    ``next_step.py`` callers parse.

    **No ``fsync``** before the replace, matching the project's gate, which
    writes its seed status the same way — the in-repo atomic-write
    precedent. A crash between the write and the replace can therefore
    publish a short file; re-running the handoff repairs it, and diverging
    from the precedent for that is not worth it.

    Returns:
        ``True`` if the file was written, ``False`` on any skip or failure —
        surfaced to callers as the ``phase_agent_pinned`` payload key. The
        handoff prose must not assert the pin without consulting it.
    """
    claude_dir = Path(work_dir) / ".claude"
    if not (claude_dir / "agents" / f"{agent}.md").is_file():
        print(
            f"warning: no {agent}.md under {claude_dir / 'agents'}; not pinning the phase agent",
            file=sys.stderr,
        )
        return False
    if not _is_linked_worktree(work_dir):
        return False

    if not _change_settings(claude_dir, lambda settings: _pinned(settings, agent, effort, limit), "the phase pin"):
        return False
    _deny_key_command_at_the_pin(work_dir)
    return True


def _change_settings(claude_dir: Path, change: Callable[[dict], dict], what: str) -> bool:
    """Write ``change`` of the settings of ``<claude_dir>/settings.local.json``, with the guards that
    :func:`_write_phase_agent` states: no write through a symlink, a file that cannot be used left as it is, the
    late re-read. ``what`` names the change in the warnings.

    ``change`` answers its argument itself when there is nothing to change:
    nothing is then written. ``False`` when the write was refused or failed.
    """
    target = claude_dir / "settings.local.json"
    tmp = target.with_suffix(f"{target.suffix}.{os.getpid()}.tmp")
    # Refuse a symlink at any of the three paths this function writes to or
    # through; never follow one. Each was found the hard way: a link at
    # ``.claude`` let the write land in the main checkout while reporting
    # success, and a link at the *temp* name — reachable via a leftover temp
    # plus a reused PID — sent the merged settings outside the worktree and
    # then renamed the link onto the pin file, leaving the worktree
    # permanently unpinnable. ``write_text`` follows links, so this check is
    # what keeps the writes inside ``work_dir``.
    for suspect in (claude_dir, target, tmp):
        if suspect.is_symlink():
            print(
                f"warning: {suspect} is a symlink; refusing to write through "
                f"it, because the write would leave the checkout: skipping {what}",
                file=sys.stderr,
            )
            return False

    settings = _read_settings(target, what)
    if settings is None:
        return False

    changed = change(settings)
    if changed is settings:
        return True
    content = _render(changed)
    try:
        # Ordinary high-level file operations only: ``write_text`` writes
        # fully or raises, and ``copymode`` is one call for "keep whatever
        # mode the user chose". Hand-rolled descriptor-level writing was
        # tried here and produced two distinct defects (a discarded
        # partial-write result, and a temp that followed a symlink), so it
        # is deliberately not used.
        tmp.write_text(content, encoding="utf-8")
        late = _late_render(target, change)
        if late is not None and late != content:
            tmp.write_text(late, encoding="utf-8")
        # Non-fatal on purpose: the content is already written and
        # ``os.replace`` needs only directory permission, so a mode failure
        # (``EPERM`` on a chmod-hostile mount, a settings file owned by
        # another uid, or a ``FileNotFoundError`` if the live session
        # replaced ``target`` between the check and the stat) degrades to
        # "published at the default mode" rather than "not pinned at all",
        # which would be permanent for that worktree.
        #
        # It warns, though: silence here is sticky. One failure publishes at
        # ``0o666 & ~umask``, Claude Code may then persist an ``env`` token
        # into that same file, and every later handoff faithfully copies the
        # widened mode forward — so a transient failure would otherwise
        # leave a secrets-bearing file world-readable for good, with an
        # empty stderr and ``phase_agent_pinned: True``.
        try:
            if target.exists():
                shutil.copymode(target, tmp)  # keep a deliberate chmod
            else:
                tmp.chmod(_PRIVATE_MODE)  # fresh file: owner-only
        except OSError as exc:
            print(
                f"warning: could not set the mode of {target} ({exc}); "
                f"publishing it at the default mode rather than skipping "
                f"{what} — check the mode if the file holds secrets",
                file=sys.stderr,
            )
        os.replace(tmp, target)
    except OSError as exc:
        print(f"warning: could not write {target} ({exc})", file=sys.stderr)
        return False
    finally:
        # ``missing_ok=True`` only covers FileNotFoundError; EACCES on the
        # directory or EIO on a network mount would otherwise propagate out
        # of this ``finally`` and break the handoff.
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
    return True


# --------------------------------------------------------------------------- #
# The reviewer runs: the key's command denied to the agents
# --------------------------------------------------------------------------- #


def key_command_rules(command: str) -> list[str]:
    """The deny rules of the command that prints the API key: as written, and with more arguments.

    They stop an accidental read, not a determined one: a variant of the
    command passes.
    """
    return [f"Bash({command})", f"Bash({command}:*)"]


def keyed_run_settings(command: str, allow: Sequence[str] = ()) -> dict[str, Any]:
    """The settings a keyed run is given with ``--settings``: Claude Code runs ``command`` itself to get the key,
    and the run's agent may not. ``allow``: the rules allowed for this turn of a phase, which has one ``--settings``."""
    permissions = {**({"allow": list(allow)} if allow else {}), "deny": key_command_rules(command)}
    return {"apiKeyHelper": command, "permissions": permissions}


def deny_key_command(command: str, *trees: str | Path) -> None:
    """Deny ``command`` to the agents of each checkout of ``trees``, in its ``.claude/settings.local.json``.

    Only ``permissions.deny`` changes, by the rules that are not there yet;
    a file that does not exist is created with them alone. Best-effort, as
    the pin is: what cannot be written is a warning on stderr.
    """
    rules = key_command_rules(command)

    def denied(settings: dict) -> dict:
        permissions = settings.get("permissions", {})
        deny = permissions.get("deny", []) if isinstance(permissions, dict) else None
        if not isinstance(deny, list):
            print(
                "warning: permissions.deny of a .claude/settings.local.json is no list; leaving it untouched: the "
                "command that prints the reviewers' API key is not denied there",
                file=sys.stderr,
            )
            return settings
        missing = [rule for rule in rules if rule not in deny]
        if not missing:
            return settings
        return {**settings, "permissions": {**permissions, "deny": [*deny, *missing]}}

    for tree in dict.fromkeys(Path(os.path.realpath(tree)) for tree in trees):
        claude_dir = tree / ".claude"
        try:
            claude_dir.mkdir(exist_ok=True)
        except OSError as exc:
            print(f"warning: could not create {claude_dir} ({exc})", file=sys.stderr)
            continue
        _change_settings(claude_dir, denied, "the rules that deny the command of the reviewers' API key")


def _deny_key_command_at_the_pin(work_dir: str) -> None:
    """:func:`deny_key_command` for the worktree ``work_dir`` and its main checkout, when the person's settings name
    the command. Settings that cannot be used are a warning: the pin is written all the same."""
    main = project_settings.main_checkout_of(work_dir)
    if main is None:
        return
    try:
        command = project_settings.reviewer_api_key_helper(main)
    except project_settings.SettingsError as exc:
        print(f"warning: the command of the reviewers' API key is not denied to the agents: {exc}", file=sys.stderr)
        return
    if command is not None:
        deny_key_command(command, work_dir, main)


# --------------------------------------------------------------------------- #
# The reviewer runs: their command lines, their events, the quota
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
    ``settings``: the file of a turn on the credits (:func:`keyed_run_settings`), which holds those rules itself; such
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
# Starting the next phase's session
# --------------------------------------------------------------------------- #

LAUNCH_TIMEOUT_S = 60
CLAUDE_TIMEOUT_S = 30
_BACKGROUNDED = re.compile(r"^backgrounded\s+·\s+(\S+)")
_NO_SESSION = "No session matching"
_BY_HAND = "To start it by hand (such a session is not recorded: archiving it does not stop it):"
_BY_HAND_RESUME = "To resume it by hand:"
_MAY_HAVE_STARTED = "It may have started anyway: look for it with claude agents before starting it by hand."
# The first message of a phase that was resumed, and the line added when its last turn did not end. The agents act on
# them (``SPHarness/docs/led-phase.md``).
RESUMED_LINE = (
    "You were resumed: your process had stopped, and your conversation is kept. Read again the pages you follow, "
    "then go on; ask again a question that was waiting for its answer. Background work that you were waiting for "
    "(reviewers, a command) died with your process: start it again."
)
MOVED_LINE = (
    "Your worktree was moved forward: a setup took the commits that origin had, from {before} to {after}. Read again "
    "what you rely on there, the story included: git diff {before} {after}"
)
TURN_CUT_LINE = (
    "Your turn was cut when your process stopped: first tell the user what it cut (the step you were in, the files "
    "left uncommitted); start again a step whose effects stay in the worktree, and report one that may have acted "
    "outside it (a push, a pull request, a comment, an issue) and wait."
)


def session_title(issue: int | str, next_cmd: str, short_name: str) -> str:
    """``<prefix>_<N> <phase word> <short name>``."""
    return task_names.names().session_name(issue, phase_word(next_cmd), short_name)


def launch_argv(
    agent: str, title: str, next_cmd: str, *, leader: str | None = None, model: str | None = None
) -> list[str]:
    """The launch command: no permission flag, and no model but the one given. With ``leader``, the name of the session
    that leads the phase, its first message makes it led (``SPHarness/docs/led-phase.md``)."""
    led = "" if leader is None else f"[orchestrator] session {leader}\n\n"
    return session_argv(agent, title, f"{led}Start the {phase_name(next_cmd)} phase.", model=model)


def session_argv(
    agent: str,
    title: str,
    message: str,
    *,
    model: str | None = None,
    resume: str | None = None,
    permission_mode: str | None = None,
) -> list[str]:
    """A phase's background session, as its agent, named and with Remote Control, ``message`` its first message. With
    ``resume``, it continues that conversation, under the same id: a phase's process that the user takes over."""
    return [
        "claude",
        "--bg",
        *([] if resume is None else ["--resume", resume]),
        "--agent",
        agent,
        "-n",
        title,
        "--remote-control",
        title,
        *([] if model is None else ["--model", model]),
        *([] if permission_mode is None else ["--permission-mode", permission_mode]),
        message,
    ]


def resumed_message(leader: str | None, ended: bool, moved: Sequence[str] | None = None) -> str:
    """The first message of a resumed session: led by ``leader`` when it is given; the line of the move when its worktree
    was ``moved`` from a commit to another since; the cut line unless its last turn ``ended``."""
    led = "" if leader is None else f"[orchestrator] session {leader}\n\n"
    return led + "\n\n".join([RESUMED_LINE, *moved_lines(moved), *([] if ended else [TURN_CUT_LINE])])


def moved_lines(moved: Sequence[str] | None) -> list[str]:
    """The line that tells a conversation that goes on that its worktree was ``moved``; none when it was not."""
    return [] if moved is None else [MOVED_LINE.format(before=moved[0], after=moved[1])]


def resume_argv(
    agent: str,
    title: str,
    conversation: str,
    message: str,
    *,
    job: bool,
    model: str | None = None,
    permission_mode: str | None = None,
) -> list[str]:
    """The resume of a session whose process stopped. Its job still listed (``job``), it is woken with no other flag, by
    the session id it was started with (``conversation``): the job keeps its agent, its name and Remote Control, and a
    flag would start a copy of it. With no job left, only the conversation is: it is resumed as a take-over is, with
    its agent, ``title``, ``model`` and the ``permission_mode`` of the run that a take-over made it from."""
    if job:
        return ["claude", "--bg", "--resume", conversation, message]
    return session_argv(agent, title, message, model=model, resume=conversation, permission_mode=permission_mode)


def manual_command(work_dir: str, argv: list[str]) -> str:
    """One shell line that starts the same session by hand."""
    return f"cd {shlex.quote(work_dir)} && {shlex.join(argv)}"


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
        return "claude was not found"
    except subprocess.TimeoutExpired as exc:
        cut = _TimedOut(f"timed out after {timeout} s")
        # Bytes, whatever the encoding asked for.
        cut.printed = exc.output.decode("utf-8", "replace") if isinstance(exc.output, bytes) else exc.output or ""
        return cut
    except (OSError, subprocess.SubprocessError) as exc:
        return str(exc) or repr(exc)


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
    """What ``claude agents --json`` lists, ``None`` when it cannot be read: never "nothing is running".

    Not only what runs: Claude Code stops the process of a session left idle for hours, and still lists it here, with no
    ``pid``, while it waits for the user or has work under way. What runs is :func:`with_process` of it.
    """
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
    """The background sessions ``claude agents --json`` lists, running or not: ``sessionId`` by short ``id``.

    ``None`` when the listing cannot be read: never to be taken for "nothing is running".
    """
    entries = listing()
    if entries is None:
        return None
    listed: dict[str, str | None] = {}
    for entry in entries:
        if isinstance(entry.get("id"), str):
            full = entry.get("sessionId")
            listed[entry["id"]] = full if isinstance(full, str) else None
    return listed


def pinned_phase(work_dir: str | Path) -> str | None:
    """The phase pinned in the worktree ``work_dir``; ``None`` when there is none, or none that can be read."""
    try:
        pin = json.loads((Path(work_dir) / ".claude" / "settings.local.json").read_text(encoding="utf-8-sig"))
    except OSError, ValueError:
        return None
    agent = pin.get("agent") if isinstance(pin, dict) else None
    return next((phase for phase, pinned in PHASE_TO_AGENT.items() if pinned == agent), None)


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
    """Mark archived the conversation whose file is ``conversation``: the desktop app lists every conversation it finds
    on the machine, beside the named entry of a session, until it is marked. ``None``, or why it could not be.

    The mark is ``<id>/archived.json`` beside the conversation, which stays: a resume opens it, and unmarks it. No
    command of Claude Code writes it, and its form, read in 2.1.355, is not promised: a mark that already says archived
    is left as it is, and one that holds anything unknown is never written over. Never raises.
    """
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
    """The total cost, in dollars, that Claude Code kept for the conversation whose full id is ``session``, from which
    a resume goes on counting. It writes it when its process ends: a process that is killed leaves the total of the
    turn before. ``None`` when it kept none, in a form that it does not promise."""
    for line in reversed(_conversation_lines(session) or []):
        if '"cost-state"' in line:
            with contextlib.suppress(ValueError, KeyError, TypeError, RecursionError):
                event = json.loads(line)
                if event["type"] == "cost-state":
                    return max(float(event["totalCostUSD"]), 0.0)
    return None


def last_message(session: object) -> dict[str, str | None] | None:
    """What the session whose full id is ``session`` said last, ``{"at", "text"}``, and when, in GitHub's time format.

    Read in the conversation that Claude Code keeps under its configuration directory, whose form it does not promise:
    ``None`` when there is none, or none that can be read. ``text`` is the last text of the agent, a question included,
    ``None`` while it has said nothing, and ``at`` the time of the last event, whatever it was. It is read from its end:
    it holds every output of hours of work.
    """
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
    """The last turn of a conversation, by :func:`last_turn`.

    ``ended``: see :func:`turn_ended`; the rest says nothing of a turn that
    did not. ``asked``: it ended on a question card. ``text``: that of its
    last message, ``None`` when it held none. ``mark`` and ``at``: the own id
    of that message, its time when it has none, and its time. ``delivered``:
    whether a message of the turn, sent to another session and arrived, holds
    the line that says what that text is (``phases.deciding_line``).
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
    counts are all zero. ``None`` when no request can be read, in a form that it does not promise."""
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
    return [part for part in _parts(event) if part.get("type") == "tool_use" and part.get("name") == tool]


def _arrived(event: dict[str, Any]) -> set[str]:
    """The calls whose result ``event`` holds, but those that failed. A message to a session that is not found is no
    error of its tool: its answer says ``success`` false."""
    answer = event.get("toolUseResult")
    if isinstance(answer, dict) and answer.get("success") is False:
        return set()
    return {
        part["tool_use_id"]
        for part in _parts(event)
        if part.get("type") == "tool_result" and part.get("is_error") is not True and _text(part.get("tool_use_id"))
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
            refused |= {part.get("tool_use_id") for part in _parts(event) if part.get("is_error") is True}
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
    text, at = _said(last.event), _text(last.event.get("timestamp"))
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
            text = text or _said(event)
        else:
            before = before or (heard if heard.ends else None)
            if _on_end_turn(event):
                break
        sent |= _sent(event, arrived)
    asked, delivered = bool(_calls(last.event, _QUESTION_TOOL)), deciding_line(text or "") in sent
    return Turn(True, asked, text, mark, at, delivered), before, itertools.chain(past, events)


def _mark(event: dict[str, Any]) -> str | None:
    return _text(event["message"].get("id")) or _text(event.get("uuid")) or _text(event.get("timestamp"))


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
        if lines := _sent(event, arrived) | set(phase_lines(_said(event) or "") if ended else []):
            return not lines.isdisjoint(WAITING_LINES)
    return False


def turn_ended(session: object) -> bool:
    """Whether the last turn of the conversation ``session`` ended, as its conversation shows it.

    The lines that are no message — system, hook and summary entries, a
    sub-agent's — are skipped. The turn ended when the last message is the
    agent's, stopped on ``end_turn``, or on a call of the question tool,
    which waits for its answer. Anything else is a turn cut short, a
    conversation that cannot be read included, and a message that arrived
    with no answer: one that Claude Code marks as its own (``isMeta``), as a
    message of another session, too. A cut told for nothing costs a look, one
    not told loses work.
    """
    turn = last_turn(session)
    return turn is not None and turn.ended


def open_in(work_dir: str, entry: dict[str, Any]) -> bool:
    """Whether the listed session ``entry`` is open in the worktree ``work_dir``: there, or in a directory below it."""
    cwd = entry.get("cwd")
    return isinstance(cwd, str) and Path(os.path.realpath(cwd)).is_relative_to(os.path.realpath(work_dir))


def leader_address(entries: list[dict[str, Any]] | None) -> tuple[str, str | None]:
    """The address of the session this runs in, for the phase that it is about to lead: its name, the one thing by which
    a session out of the desktop app reaches one of the app. ``("", why there is none)`` when a message sent there
    would reach nobody, or another session. ``entries`` is what :func:`listing` gave: a session of the same name whose
    process stopped counts, since a message sent by that name could go to it."""
    own = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not own:
        return "", "this runs in no session of Claude Code: a led phase needs the session that leads it"
    if entries is None:
        return "", "the running sessions could not be read (claude agents --json), so the phase has no address to ask"
    names = [entry.get("name") for entry in entries if entry.get("sessionId") == own]
    if not names or not isinstance(names[0], str) or not names[0].strip():
        return "", "this session has no name in claude agents --json, so the phase has no address to ask"
    if sum(entry.get("name") == names[0] for entry in entries) > 1:
        return "", f'another open session is named "{names[0]}" too: rename this one, then start the phase again'
    return names[0], None


def sessions_beside(
    entries: list[dict[str, Any]], work_dir: str, record: dict[str, Any]
) -> list[tuple[dict[str, Any], str | None]]:
    """The sessions of ``entries`` that may work where a phase of the task of ``record`` runs, each with its phase
    word, ``None`` when it cannot be told: a recorded session by its id, any other open in ``work_dir`` or below it,
    its phase read in its name. The session that this runs in is left out."""
    recorded = {entry["id"]: PHASE_WORD.get(entry["phase"]) for entry in record["sessions"]}
    found = []
    for entry in entries:
        short, full, name = (entry.get(key) for key in ("id", "sessionId", "name"))
        known = recorded.get(short) if isinstance(short, str) else None
        if known is None:
            if not open_in(work_dir, entry):
                continue
            parsed = task_names.names().parse_session(name) if isinstance(name, str) else None
            known = parsed[1] if parsed is not None and parsed[1] in PHASE_WORD.values() else None
        own = isinstance(full, str) and full == os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not own and not (isinstance(short, str) and is_current_session(short)):
            found.append((entry, known))
    return found


def sessions_of(record: dict[str, Any], word: str | None) -> list[dict[str, Any]]:
    """The current sessions of ``record`` whose phase has the word ``word``: the two implement phases are one."""
    return [entry for entry in record["sessions"] if PHASE_WORD.get(entry["phase"]) == word]


def _beside(
    entries: list[dict[str, Any]] | None, work_dir: str, word: str, record: dict[str, Any], *, others: bool
) -> tuple[str | None, list[str]]:
    """What already runs, of ``entries``, where a phase is prepared for the one who leads it.

    ``(the id of a session of the phase ``word``, or None, the warnings)``, the full id of one opened in the app or in
    a terminal, which has no short one. A recorded session is known by its id, one
    started with the manual line by its name and its directory. Any other session open in ``work_dir``, or in a
    directory below it, is a warning, with its phase when it is known: an implementation may be at work where a plan is
    prepared. The session that this runs in is left out, and so is one of another phase that is over
    (:func:`_phase_over`): it commits nothing more. Without ``others``, no other session is looked at.
    """
    if entries is None:
        return None, [
            "the running sessions could not be read (claude agents --json): make sure that none works on this phase "
            "before you start one."
        ]
    warnings = []
    for entry, known in sessions_beside(entries, work_dir, record):
        short, full, name = (entry.get(key) for key in ("id", "sessionId", "name"))
        if known == word and (short or full):
            return short or full, []
        if not others or (known is not None and _phase_over(entry)):
            continue
        which = "session" if known is None else f"{known} session"
        warnings.append(
            f'another {which} is open in this worktree: "{name}" (session {short or full}). Look at what it '
            "does: both would commit here."
        )
    return None, warnings


def _phase_over(entry: dict[str, Any]) -> bool:
    """Whether the phase of the listed session ``entry`` is over: Claude Code lists it as done, or its last turn ended on
    its report. Claude Code reads its state in what the session says, and may take a report that names the next phase
    for a question."""
    if entry.get("state") == "done":
        return True
    turn = last_turn(entry.get("sessionId"))
    return turn is not None and deciding_line(turn.text or "") == REPORT_LINE


def kept_conversation(entries: list[dict[str, Any]], directory: Path | None, entry: dict[str, Any]) -> str | None:
    """The conversation of the recorded session ``entry``: the record's (``sessions.conversation``), else the one that
    ``entries``, the listing, gives its short id: the record lacks it when the listing failed at the first launch."""
    recorded = sessions.conversation(directory, entry)
    if recorded is not None:
        return recorded
    listed = open_as(entries, entry, None)
    full = None if listed is None else listed.get("sessionId")
    return full if isinstance(full, str) else None


def stopped_unrecorded(
    entries: list[dict[str, Any]],
    work_dir: str,
    record: dict[str, Any],
    directory: Path | None,
    word: str | None = None,
) -> list[str]:
    """A warning for each session of ``entries`` that has no process, in ``work_dir`` or below it, and that ``record``
    does not hold, current or set aside: it holds nothing back, but it may wait on a question that nobody would see.
    With ``word``, those that are known to be of another phase are left out."""
    recorded = [
        (each, sessions.conversation(directory, each))
        for each in [*record["sessions"], *sessions.earlier_sessions(record)]
    ]
    stopped = [
        entry
        for entry in entries
        if "pid" not in entry
        and not any(open_as([entry], each, conversation) is not None for each, conversation in recorded)
    ]
    return [
        f"a {'' if known is None else f'{known} '}session that the record of the task does not hold has stopped: "
        f'"{entry.get("name")}" (session {entry.get("id")}), in {entry.get("cwd")}. It may hold a question that waits '
        f"for you: open it to read it, or remove it with claude rm {entry.get('id')}."
        for entry, known in sessions_beside(stopped, work_dir, record)
        if word is None or known is None or known == word
    ]


def resume_command(work_dir: str, issue: int | str, entry: dict[str, Any], *, led: bool) -> str:
    """The command that resumes the recorded session ``entry``; ``led`` by the session that runs it."""
    return shlex.join([
        "python", "SPHarness/scripts/next_step.py", "--next-cmd", entry["phase"], "--work-dir", work_dir,
        "--issue", str(issue), "--launch", *(["--led"] if led else []), "--resume", entry["id"],
    ])  # fmt: skip


def own_stopped(
    entries: list[dict[str, Any]],
    work_dir: str,
    issue: int | str,
    record: dict[str, Any],
    directory: Path | None,
    word: str,
    *,
    led: bool = False,
    running: bool = False,
) -> list[str]:
    """The warning, or none, on the latest session of the phase ``word`` that ``record`` holds, when ``entries``, the
    listing, does not show it open and its conversation is kept: what starts a new one leaves behind what it said, and
    a question that it may wait on. It gives the command that resumes it, ``led`` by the one who reads it or not; none
    when the phase is already ``running`` in another session, beside which the launch would refuse it."""
    mine = sessions_of(record, word)
    if not mine:
        return []
    latest, conversation = mine[-1], kept_conversation(entries, directory, mine[-1])
    if conversation_file(conversation) is None or open_as(with_process(entries), latest, conversation) is not None:
        return []
    if running:
        return [
            f'"{latest["title"]}" (session {latest["id"]}), the recorded session of this phase, has stopped, and its '
            "conversation is kept: it may hold a question that waits for you, and the session that runs does not know it."
        ]
    command = resume_command(work_dir, issue, latest, led=led)
    leads = "" if led else " (a session that leads the phase adds --led)"
    return [
        f'"{latest["title"]}" (session {latest["id"]}), the session of this phase, has stopped, and its conversation is '
        f"kept: a new one starts without it. To resume it instead{leads}: {command}"
    ]


def remove_session(session: str, timeout: int = CLAUDE_TIMEOUT_S) -> str | None:
    """``claude rm <id>``: ``None`` when it is gone (removed now, or already); else why it failed."""
    result = _claude(["claude", "rm", session], timeout)
    if isinstance(result, str):
        return result
    if result.returncode == 0 or _NO_SESSION in f"{result.stdout}\n{result.stderr}":
        return None
    return last_line(result)


def remove_replaced(
    path: Path | None,
    record: dict[str, Any],
    replaced: Sequence[dict[str, Any]],
    work_dir: str,
    issue: int | str,
    *,
    led: bool,
) -> list[str]:
    """Remove the stopped jobs of the recorded sessions ``replaced``, whose place a new session of the phase has just
    taken: two entries of one name in the app, and opening the old one would put two sessions in the worktree. The
    lines to show, with the command that resumes each, ``led`` or not. Its conversation is saved in ``record``, at
    ``path``, before: without one to come back to, or when it cannot be removed, the job stays, and its line says how to
    remove it."""
    if path is None or not replaced:
        return []
    jobs, why = background_sessions()
    if jobs is None:
        ways = ", ".join(f"claude rm {entry['id']}" for entry in replaced)
        return [
            f"the stopped sessions could not be read (claude agents --json --all: {why}): those of the phase that the new "
            f"one replaces may still be listed. Do not open them; remove them with {ways}."
        ]
    stopped = [job for job in jobs if "pid" not in job]
    lines = []
    for entry in replaced:
        conversation = kept_conversation(jobs, path.parent, entry)
        # By its conversation too: a resume by hand, or one that timed out, left it a job of another id.
        held = [job for job in stopped if open_as([job], entry, conversation) is not None]
        stopped = [job for job in stopped if job not in held]
        for job in held:
            failed: str | None = "no conversation of it is kept"
            if conversation_file(conversation) is not None:
                sessions.follow_conversation(record, entry, conversation)
                failed = (
                    remove_session(job["id"]) if sessions.save(path, record) else "its conversation was not recorded"
                )
            which = (
                f'"{entry["title"]}" (session {job["id"]}), a stopped session of the phase that the new one replaces,'
            )
            lines.append(
                f"{which} was removed from the list, its conversation kept. To resume it, once the new one is closed: "
                f"{resume_command(work_dir, issue, entry, led=led)}"
                if failed is None
                else f"{which} was not removed ({failed}): do not open it, it would work beside the new one; remove it "
                f"with claude rm {job['id']}."
            )
    return lines


def _launch_message(
    *,
    title: str,
    manual: str,
    started: str | None,
    running: str | None,
    removable: bool,
    refused: str | None,
    error: str | None,
    recorded: bool,
    warnings: Sequence[str] = (),
    resumed: bool = False,
    run: str | None = None,
    on_credits: bool = False,
) -> str:
    """``removable``: ``claude rm`` takes the id ``running``. ``refused``: why the launch was not even tried.
    ``resumed``: the session was resumed, with its conversation, rather than started. ``run``: the command of a phase
    that runs as a process, for which no session starts, because of the credits (``on_credits``) or of the setting."""
    said = [f"Warning: {line}" for line in warnings]
    if run is not None:
        why = (
            "On the API credits, as a process" if on_credits else 'As a process (the setting epic_phases: "processes")'
        )
        return "\n".join([f"{why}: no session starts. Run it in the background:", f"  {run}", *said])
    if running is not None:
        line = f'"{title}" is already running (session {running}). Open it and tell it to go on.'
        archived = f"If you archived it, it cannot be opened: remove it with claude rm {running}, then start it again."
        return "\n".join([line, *([archived] if removable else []), *said])
    if refused is not None:
        return "\n".join([f"Not started: {refused}.", *said])
    if started is not None:
        lines = [
            (
                f'Resumed "{title}" (session {started}), with its whole conversation.'
                if resumed
                else f'Started "{title}" (session {started}).'
            )
            + " It is in the desktop app's sidebar and on the phone.",
            f"In a terminal: claude attach {started}",
        ]
        if not recorded:
            lines.append(f"Not recorded: archiving it does not stop it (claude rm {started}).")
        return "\n".join([*lines, *said])
    if error is None:
        return "\n".join([f"Not started. {_BY_HAND}", f"  {manual}", *said])
    by_hand = _BY_HAND_RESUME if resumed else _BY_HAND
    return "\n".join([f"The session did not start: {error}", _MAY_HAVE_STARTED, by_hand, f"  {manual}", *said])


def open_as(entries: list[dict[str, Any]], entry: dict[str, Any], conversation: str | None) -> dict[str, Any] | None:
    """The listed session of ``entries`` that is the recorded session ``entry``: by its short id, or by its
    conversation."""
    return next(
        (
            each
            for each in entries
            if each.get("id") == entry["id"] or (conversation is not None and each.get("sessionId") == conversation)
        ),
        None,
    )


def _own(listed: dict[str, Any]) -> bool:
    """Whether the listed session ``listed`` is the one that this runs in."""
    short, full = listed.get("id"), listed.get("sessionId")
    return (isinstance(full, str) and full == os.environ.get("CLAUDE_CODE_SESSION_ID")) or (
        isinstance(short, str) and is_current_session(short)
    )


def set_aside_open(
    entries: list[dict[str, Any]], record: dict[str, Any], directory: Path | None
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The sessions of ``record`` that an earlier setup left, set aside, that ``entries`` lists open: each entry with its
    listed session."""
    found = []
    for entry in sessions.earlier_sessions(record):
        listed = open_as(entries, entry, sessions.conversation(directory, entry))
        if listed is not None:
            found.append((entry, listed))
    return found


def _set_aside_open(entries: list[dict[str, Any]], record: dict[str, Any], directory: Path | None) -> str | None:
    """Why no launch starts: a session that an earlier setup of the task left still runs where it would; or ``None``.

    The way out named is the listed session's own: ``claude rm`` of its short id, or, opened by hand (no short id),
    closing it. The session that this runs in, when it is such a session, is told so: it starts no phase."""
    for entry, listed in set_aside_open(entries, record, directory):
        if _own(listed):
            return (
                f'this session, "{entry["title"]}", is one that an earlier setup of the task left, set aside: it '
                "starts no phase of the task; tell the user, who may resume it as the task's current one"
            )
        short = listed.get("id")
        way = (
            f"remove it with claude rm {short}"
            if isinstance(short, str) and short
            else f"close it (session {listed.get('sessionId')}, opened by hand)"
        )
        return (
            f'"{entry["title"]}", a session that an earlier setup of the task left, is open '
            f"(session {short or listed.get('sessionId')}): both would work in this worktree; {way}, then launch again"
        )
    return None


def _resume_refusal(
    entries: list[dict[str, Any]], work_dir: str, word: str, record: dict[str, Any], entry: dict[str, Any], kept: str
) -> str | None:
    """Why the recorded session ``entry``, whose conversation is ``kept``, is not resumed now: it would run beside
    itself, a run of the task that works, or another session open in the worktree that may work on the phase ``word``
    (the rule of a phase run as a process); ``None`` when nothing stands in the way."""
    listed = open_as(entries, entry, kept)
    if listed is not None:
        return (
            f'the conversation of "{entry["title"]}" is open again (session {listed.get("id") or listed.get("sessionId")})'
            ": open that one rather than resume it"
        )
    for run in [*sessions.runs(record), *sessions.earlier_runs(record)]:
        if sessions.run_works(run):
            return f"the {run['phase']} run {run['session_id']} of the task still works: a resume would run beside it"
    for other, known in sessions_beside(entries, work_dir, record):
        if known is None or known == word:
            which = other.get("id") or other.get("sessionId")
            return f'another session is open in the worktree: "{other.get("name")}" (session {which})'
    return None


@dataclass
class _Launch:
    """What a launch did: the session it started or resumed, or why not."""

    title: str
    manual: str
    started: str | None = None
    running: str | None = None
    refused: str | None = None
    error: str | None = None
    resumed: bool = False
    run: str | None = None  # the command that runs the phase as a process, when no session starts


def phase_run_command(work_dir: str, issue: int | str, phase: str, account: str, model: str | None) -> str:
    """The command that runs ``phase`` as a process on ``account``, for a background command of the orchestrator."""
    return shlex.join([
        "python", "SPHarness/scripts/run_phase.py", "--work-dir", work_dir, "--issue", str(issue), "--start", phase,
        "--account", account, *([] if model is None else ["--model", model]),
    ])  # fmt: skip


def _taken_mode(record: dict[str, Any], entry: dict[str, Any]) -> str | None:
    """The permission mode of the run that a take-over made the recorded session ``entry`` from, else ``None``."""
    made = {entry["session_id"], entry["id"]} - {None}
    run = next(
        (run for run in [*sessions.runs(record), *sessions.earlier_runs(record)] if run["taken_over"] in made), None
    )
    return None if run is None else run["permission_mode"]


def _resume(
    work_dir: str,
    record: dict[str, Any],
    entry: dict[str, Any],
    conversation: str,
    *,
    agent: str,
    leader: str | None,
    led_dir: Path | None,
    warnings: list[str],
) -> _Launch:
    """Resume the recorded session ``entry`` from ``conversation``, in one of two forms: its job, when Claude Code still
    lists it, woken with no flag, else its conversation with its agent, its title and the model of its first launch.
    A job that does not have the phase's name, made by hand or renamed, may not have its model either: it is removed
    (:func:`_put_back`), and its conversation resumed in the second form.
    On success the entry takes the id printed and the conversation resumed, and is the phase's latest session, a set-aside
    one the task's current one again; its old job, still listed under another id, is removed (:func:`_remove_old`).
    ``warnings`` receives what was removed. A job woken keeps its id: another one printed is a copy, removed
    (:func:`_drop_copy`), and nothing is resumed. The notices of the phase's archived sessions are settled: a session
    resumed may take the same id again, so the record alone does not say it."""
    of_phase = {entry["id"], *(each["id"] for each in sessions_of(record, PHASE_WORD.get(entry["phase"])))}
    jobs, why = background_sessions()
    if jobs is None:
        refused = (
            f"the stopped sessions could not be read (claude agents --json --all: {why}), so the way to resume it "
            "cannot be told: one way would start a copy of it"
        )
        return _Launch(title=entry["title"], manual="", refused=refused, error=refused)
    # Who led it, and the model of its first launch, which that one recorded; else none: its agent's.
    led = (sessions.leaders(led_dir).get(entry["id"]) or {}) if led_dir is not None else {}
    model = led.get("model")
    job = _job_of(jobs, entry["id"], conversation)
    old = next((each for each in jobs if each["id"] == entry["id"] and each is not job), None)
    if job is not None and job.get("name") != entry["title"]:
        # Once the job is gone, nothing else may give its conversation: the record may lack it.
        sessions.follow_conversation(record, entry, conversation)
        refused = _put_back(entry, job, conversation, model, warnings)
        if refused is not None:
            return _Launch(title=entry["title"], manual="", refused=refused, error=refused)
        job = None
    message = resumed_message(leader, turn_ended(conversation), record.get("moved"))
    # A job is woken by the session id it was started with, which its listing gives: it then continues the
    # conversation of its last ``/clear``. Woken by that conversation's id, Claude Code starts another job.
    woken = job.get("sessionId") if job is not None and isinstance(job.get("sessionId"), str) else None
    argv = (
        resume_argv(agent, entry["title"], woken or conversation, message, job=True)
        if job is not None
        else resume_argv(
            agent,
            entry["title"],
            conversation,
            message,
            job=False,
            model=model,
            permission_mode=_taken_mode(record, entry),
        )
    )
    done = _Launch(title=entry["title"], manual=manual_command(work_dir, argv), resumed=True)
    done.started, done.error = launch_session(work_dir, argv)
    if job is not None and done.started is not None and done.started != job["id"]:
        refused = _drop_copy(entry["title"], job["id"], done.started)
        return _Launch(title=entry["title"], manual="", refused=refused, error=refused)
    if done.started is not None:
        sessions.move_told(record)
        entry["id"] = done.started
        sessions.follow_conversation(record, entry, conversation)
        # The phase as it stands now: its latest session, the one a later launch resumes.
        sessions.bring_back_session(record, entry)
        if led_dir is not None:
            sessions.drop_notices(led_dir, of_phase)
        # Under a new id, it keeps the model and the leader that were recorded under the one it had.
        leads = leader or led.get("leader")
        if leads and led_dir is not None:
            sessions.write_leader(led_dir, done.started, leads, model)
        if old is not None and old["id"] != done.started:
            warnings.append(_remove_old(entry, old, conversation, done.started))
    return done


def _named(job: dict[str, Any]) -> str:
    """How a message says the name that the listing gives ``job``, or that it gives none."""
    return f'named "{job["name"]}"' if job.get("name") else "with no name"


def _begun_before(job: dict[str, Any], conversation: str) -> str:
    """What to say of ``job``, that holds the phase's recorded id without its name, when it was started with another
    conversation than ``conversation``, the one resumed; else ``""``. It is the phase's, renamed after a ``/clear``, or
    one made by hand from the conversation that came before it, with work of its own: the listing does not tell which."""
    began = job.get("sessionId")
    if began == conversation or conversation_file(began) is None:
        return ""
    return (
        " The conversation resumed is the one of the phase's last /clear; that session was started with the one before "
        "it, kept too: if you went on with that one by hand, what you did is there "
        f"(claude --resume {began})."
    )


def _put_back(
    entry: dict[str, Any], job: dict[str, Any], conversation: str, model: str | None, warnings: list[str]
) -> str | None:
    """Remove ``job``, that holds the phase of the recorded session ``entry`` without its name, for the caller to resume
    ``conversation`` under it, on ``model`` (``None``: its agent's). ``None``, with a line in ``warnings``, true whether
    that resume then succeeds or fails; or why nothing can be resumed: a flag on a job still listed starts a copy of it,
    and one that has a process may be at work."""
    short, was = job["id"], _named(job)
    held = f'the conversation of "{entry["title"]}" is held by a session {was} (session {short})'
    if "pid" in job:
        return (
            f"{held}, which Claude Code has just started again: open it and tell it to go on; or, once its turn has "
            f"ended, remove it with claude rm {short}, then launch again"
        )
    failed = remove_session(short)
    if failed is not None:
        return f"{held}, which could not be removed ({failed}): remove it with claude rm {short}, then launch again"
    more = (
        _begun_before(job, conversation)
        if short == entry["id"]
        else " A /clear made in it is not followed: neither the record nor Claude Code's list tells it."
    )
    warnings.append(
        f"the phase's session was {was} (session {short}). It was removed, its conversation kept, to be resumed as "
        f'"{entry["title"]}" on {"its agent's model" if model is None else f"the model of its first launch, {model}"}.'
        f"{more}"
    )
    return None


def _remove_old(entry: dict[str, Any], old: dict[str, Any], conversation: str, started: str) -> str:
    """Remove ``old``, the job that the record held for the phase of ``entry``, now resumed from ``conversation`` as the
    session ``started``: opened, it would work beside it, on the same conversation when it has the phase's name. What to
    say of it; one that has a process may be at work, and stays."""
    short = old["id"]
    before = "" if old.get("name") == entry["title"] else _begun_before(old, conversation)
    which = f"the phase's old session, {_named(old)} (session {short}),"
    failed = "it runs" if "pid" in old else remove_session(short)
    if failed is None:
        goes_on = "the phase" if before else "its conversation"
        return f"{which} was removed: {goes_on} goes on in the session {started}.{before}"
    beside = "work" if before else "continue the same conversation"
    return (
        f"{which} was not removed ({failed}): do not open it, it would {beside} beside the session {started}; "
        f"remove it with claude rm {short}.{before}"
    )


def _job_of(jobs: list[dict[str, Any]], short: str, conversation: str) -> dict[str, Any] | None:
    """The job that holds the phase for the recorded session ``short``, whose conversation is ``conversation``: the one
    started with that conversation, whatever its id and its name, since a resume that timed out, or one done by hand, is
    a job that the record does not hold; else the recorded one, which goes on with the conversation of its last
    ``/clear``."""
    holding = [job for job in jobs if job.get("sessionId") == conversation]
    recorded = [job for job in jobs if job["id"] == short]
    both = [job for job in holding if job["id"] == short]
    return next(iter([*both, *holding, *recorded]), None)


def _drop_copy(title: str, short: str, copy: str) -> str:
    """Remove the session ``copy``, that Claude Code started in place of waking the job ``short``, named ``title``, and
    say why nothing was resumed. Claude Code does so while it holds that session: its process runs, or has just died and is
    about to be started again. ``claude rm`` keeps the copy's conversation, which the desktop app would list as a second
    phase: it is marked archived."""
    full = (listed_sessions() or {}).get(copy)
    failed = remove_session(copy)
    conversation = conversation_file(full)
    unmarked = (
        "its conversation, not found, could not be marked archived: the desktop app may list it"
        if conversation is None
        else archive_conversation(conversation)
    )
    dropped = (
        "it started a copy of it, which was removed"
        if failed is None
        else f"it started a copy of it, which could not be removed ({failed}): remove it with claude rm {copy}"
    )
    return (
        f'Claude Code already runs "{title}" (session {short}), or is starting it again; {dropped}'
        f"{'' if unmarked is None else f'; {unmarked}'}. Launch again in a moment; if the answer is the same, open the "
        f"session (in the app, or claude attach {short}) and tell it to go on"
    )


NO_SUCH_SESSION = "no such session"
ANOTHER_PHASE = "another phase"


def named_session(record: dict[str, Any], given: str, phase: str) -> tuple[dict[str, Any] | None, str | None]:
    """The recorded session that ``--resume given`` names for the phase ``phase``, current or set aside, and ``None``;
    or ``None`` and why it names none: :data:`NO_SUCH_SESSION`, or :data:`ANOTHER_PHASE` for a session of another phase
    word. ``next_step.py`` asks it before it renders, the launch again under the record's lock."""
    found = sessions.find_session(record, given)
    if found is None:
        return None, NO_SUCH_SESSION
    if PHASE_WORD.get(found[0]["phase"]) != phase_word(phase):
        return None, ANOTHER_PHASE
    return found[0], None


def _launch_or_resume(
    work_dir: str,
    record: dict[str, Any],
    done: _Launch,
    argv: list[str],
    *,
    mine: list[dict[str, Any]],
    listed: set[Any],
    entries: list[dict[str, Any]],
    every: list[dict[str, Any]],
    word: str,
    phase: str,
    agent: str,
    leader: str | None,
    model: str | None,
    fresh: bool,
    resume: str | None,
    beside: Path | None,
    warnings: list[str],
    title_shown: str,
    run: str | None,
    unaddressed: str | None,
) -> _Launch:
    """The launch of :func:`build_payload` once nothing refused it: a session of the phase still open (``listed``, the
    ids of the open ones) is pointed to; else the session named by ``resume``, or the phase's latest one unless
    ``fresh``, is resumed when its conversation is kept; else a new session starts (``argv``), and is recorded, or,
    given ``run``, none does: the phase runs by that command. ``unaddressed``: why this session cannot lead another.
    ``entries`` are the open sessions of the listing ``every``."""
    done.running = next((entry["id"] for entry in reversed(mine) if entry["id"] in listed), None)
    if done.running is not None:
        return done
    target = mine[-1] if mine and not fresh else None
    if resume is not None:
        target, wrong = named_session(record, resume, phase)
        if target is None:
            done.refused = done.error = (
                f"the task's record holds no session {resume}"
                if wrong == NO_SUCH_SESSION
                else f"the session {resume} is of another phase than {phase}"
            )
            return done
    if target is not None:
        conversation = kept_conversation(every, beside, target)
        lost = (
            "the record holds no id of"
            if conversation is None
            else "Claude Code no longer keeps"
            if conversation_file(conversation) is None
            else None
        )
        if lost is None and conversation is not None:
            done.refused = done.error = unaddressed or _resume_refusal(
                entries, work_dir, word, record, target, conversation
            )
            if done.error is not None:
                return done
            return _resume(
                work_dir, record, target, conversation, agent=agent, leader=leader, led_dir=beside, warnings=warnings
            )
        if resume is not None:
            done.refused = done.error = f'{lost} the conversation of "{target["title"]}" (session {target["id"]})'
            return done
        warnings.append(f'"{target["title"]}" (session {target["id"]}) was not resumed: {lost} its conversation.')
    if run is not None:
        done.run = run
        return done
    done.started, done.error = launch_session(work_dir, argv)
    if done.started is not None:
        sessions.move_told(record)
        full = (listed_sessions() or {}).get(done.started)
        sessions.add_session(record, phase=phase, id=done.started, session_id=full, title=title_shown)
        if leader and beside is not None:
            sessions.write_leader(beside, done.started, leader, model)
    return done


def build_payload(
    work_dir: str,
    issue: int | str,
    title: str,
    *,
    next_cmd: str,
    lane: str | None = None,
    short_name: str | None = None,
    launch: bool = False,
    led: bool = False,
    model: str | None = None,
    fresh: bool = False,
    resume: str | None = None,
    account: str = "subscription",
    as_process: bool = False,
) -> dict:
    """Pin the next phase's agent and, with ``launch``, start its session, or resume it.

    Order: the agent (an unknown phase raises ``UnknownPhaseError``, a
    ``ValueError``, before anything runs), the model and effort for ``lane``, the pin, then the record: the short name is
    resolved (``short_name``, else the stored one, else the title's first
    three words) and stored. With ``launch``, a session of this phase that
    is recorded and still has its process is reported and nothing starts. Otherwise
    the phase's latest recorded session, stopped, is resumed with its whole
    conversation when Claude Code keeps it (:func:`_resume`), unless
    something would run beside it; with no session to resume, a new one is
    started and recorded, with a warning when the latest one could not be
    resumed. ``fresh`` starts a new one anyway, which takes the place of the
    phase's stopped ones (:func:`remove_replaced`); ``resume`` names the
    recorded session to resume, current or set aside, by its short or full
    id. No launch starts while a session that an earlier setup left is
    open. In a task's worktree, a session of this phase that is open there
    and that the record does not hold counts as running too: one started with
    the manual line, or by a launch that passed its time limit. Without ``launch``,
    ``message`` says the same, and names any other session open there, unless
    its phase is over: the caller may be
    about to start the phase itself. The pin is always written first.

    With ``led`` too, the session that runs this leads the phase: the first
    message gives its address (:func:`leader_address`), and nothing starts when it
    has none, nor beside a session of the phase opened by hand, while its
    process runs. ``model`` replaces the agent's own. On the ``account``
    ``"credits"``, a led phase that would start a new session starts none, since
    Remote Control refuses an API key: ``run`` is the command that runs it as a
    process. ``as_process``, the setting ``epic_phases``, does the same on any account. A stopped session is resumed all the same, on the subscription.

    Wherever the listing is read, a stopped session of the phase, or of one
    that its name does not say, that the record does not hold is named in a
    warning (:func:`stopped_unrecorded`). Without ``launch``, so is the
    phase's latest recorded session, stopped, its conversation kept
    (:func:`own_stopped`): the line to start by hand would start a new one;
    with no command when the phase already runs in another session.

    A record that cannot be located or saved never fails the call: a
    session that started without being recorded is reported as such. One that
    cannot be used is left as it is, and nothing starts: the sessions that it
    names may still work.

    Returns ``agent``, ``phase_agent_pinned``, ``phase_model``,
    ``launch_error`` (why the launch failed, else ``None``), ``run`` (else ``None``) and
    ``message`` (the text to show the user as it is).
    """
    agent = resolve_agent_for_next_cmd(next_cmd)
    phase = phase_name(next_cmd)
    # ``agent`` is a PHASE_TO_AGENT value here, and every one has a policy
    # row (SPHarness/tests/test_models.py). The model is resolved BEFORE the
    # settings write: a class lacking a model row would otherwise leave the
    # pin written and then raise.
    model_class = models.resolve(lane, agent)
    effort = models.effort_for(model_class)
    phase_model = models.model_for(model_class)
    limit, limit_warning = _context_limit(work_dir, agent)
    pinned = _write_phase_agent(work_dir, agent, effort, limit)
    if limit is not None and not pinned:
        # Said here too: nobody is shown the error output, where the write says why.
        limit_warning = (
            f"the context limit of this phase could not be written in {Path(work_dir) / '.claude' / 'settings.local.json'}: "
            "it has none, or an earlier one. If that file is damaged or is a link, repair or remove it, then run this again."
        )

    path = sessions.record_path(work_dir, issue)
    # The guard's files and the leaders sit beside the record (``sessions.sessions_dir``).
    beside = None if path is None else path.parent
    # Load, check, launch and save under the record's lock: a second hand-off
    # of the task waits, then sees the session this one started.
    with sessions.locked(path):
        unusable = None
        try:
            record = sessions.load(path)
        except sessions.UnusableRecord as exc:
            record, unusable = sessions.empty(), str(exc)
        name = sessions.resolve_short_name(record, short_name, title)
        title_shown = session_title(issue, phase, name)
        leader = None
        warnings: list[str] = []
        # One session per phase word — the two implement phases share one worktree.
        word = phase_word(phase)
        mine = sessions_of(record, word)
        earlier = sessions.earlier_sessions(record)
        refused = unusable if launch else None
        looked = refused is None and _is_linked_worktree(work_dir)
        # Listed once for all that follows, and only when something below reads it.
        reads = led or looked or (launch and (mine or earlier or resume))
        every = listing() if refused is None and reads else []
        entries = None if every is None else with_process(every)
        done = _Launch(title=title_shown, manual="", refused=refused, error=refused)
        by_process = led and (account == "credits" or as_process)
        run = phase_run_command(work_dir, issue, phase, account, model) if by_process else None
        unaddressed = None
        if led and refused is None:
            leader, unaddressed = leader_address(every)
            # A process has no address to be given: only a session to resume needs one then.
            done.refused = done.error = unaddressed if run is None else None
        argv = launch_argv(agent, title_shown, phase, leader=leader or None, model=model)
        done.manual = manual_command(work_dir, argv)
        if launch and done.error is None and entries is not None:
            done.refused = done.error = _set_aside_open(entries, record, beside)
        if looked and done.error is None:
            # An earlier setup's session that is open is named as such, never as the phase that runs.
            aside = set_aside_open(entries, record, beside) if entries is not None else []
            # A plain launch says nothing of the other sessions: the user, who starts the next phase, knows them.
            done.running, warnings = _beside(
                None if entries is None else [each for each in entries if not any(each is open_one for _entry, open_one in aside)],
                work_dir, word, record, others=led or not launch,
            )  # fmt: skip
            warnings += [
                f'"{entry["title"]}", a session that an earlier setup of the task left, set aside, is open in this '
                f"worktree (session {listed.get('id') or listed.get('sessionId')}): it is not the task's current one."
                for entry, listed in aside
                if not _own(listed)
            ]
        if limit_warning is not None:
            warnings.append(limit_warning)
        if unusable is None:
            warnings += stopped_unrecorded(every or [], work_dir, record, beside, word)
        elif not launch:
            warnings.append(f"{unusable}.")
        if looked and not launch and every is not None:
            warnings += own_stopped(every, work_dir, issue, record, beside, word, running=done.running is not None)
        listed = {entry.get("id") for entry in entries or []}
        if launch and done.error is None and done.running is None:
            if entries is None and (mine or earlier or resume):
                recorded_id = mine[-1]["id"] if mine else resume or earlier[-1]["id"]
                done.refused = done.error = (
                    "the running sessions could not be read (claude agents --json), and a session of the task "
                    f"is recorded ({recorded_id}): not starting a second one"
                )
            else:
                done = _launch_or_resume(
                    work_dir, record, done, argv, mine=mine, listed=listed, entries=entries or [], every=every or [], word=word,
                    phase=phase, agent=agent, leader=leader or None, model=model, fresh=fresh, resume=resume,
                    beside=beside, warnings=warnings, title_shown=title_shown, run=run, unaddressed=unaddressed,
                )  # fmt: skip
                if fresh and done.started is not None:
                    warnings += remove_replaced(path, record, mine, work_dir, issue, led=led)
        recorded = path is not None and unusable is None and sessions.save(path, record)

    return {
        "agent": agent,
        "phase_agent_pinned": pinned,
        # The desktop app's model picker decides a session opened by hand
        # there; the payload names the phase's model for it.
        "phase_model": phase_model,
        "launch_error": done.error,
        "run": done.run,
        "message": _launch_message(
            title=done.title,
            manual=done.manual,
            started=done.started,
            running=done.running,
            removable=done.running in listed,
            refused=done.refused,
            error=done.error,
            recorded=recorded,
            warnings=warnings,
            resumed=done.resumed,
            run=done.run,
            on_credits=account == "credits",
        ),
    }


# --------------------------------------------------------------------------- #
# The sweep of the ghost sessions, and the guard's removal
# --------------------------------------------------------------------------- #

# The sweep runs at the end of a finish, under the caller's 300 s command
# timeout: its listing and its removals get less than the usual 30 s.
SWEEP_TIMEOUT_S = 15
# At most this many ``claude rm`` at once: a sweep may find dozens of ghosts.
REMOVE_WORKERS = 6


def background_sessions(timeout: int = CLAUDE_TIMEOUT_S) -> tuple[list[dict[str, Any]] | None, str | None]:
    """The background sessions of ``claude agents --json --all``, stopped ones included, that have an ``id``.

    ``(entries, None)``, or ``(None, why the listing could not be read)``.
    It is no answer to "what runs": without ``--all`` too, a session may be
    listed with no process (:func:`listing`).
    """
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


def _session_match(short_id: str) -> tuple[bool, bool, str]:
    """``(the job directory is named short_id, the session id starts with it, the session id)``.

    The two tests of :func:`is_current_session` and :func:`is_guarded_session`,
    in one place so that the two rules cannot drift.
    """
    job = os.environ.get("CLAUDE_JOB_DIR", "")
    current = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    return bool(job) and Path(job).name == short_id, bool(current) and current.startswith(short_id), current


def is_current_session(short_id: str) -> bool:
    """The session this runs in is the one whose listing ``id`` is ``short_id``.

    A background session's ``$CLAUDE_JOB_DIR`` ends with that id and keeps
    it across ``/clear``, which gives the session a new
    ``CLAUDE_CODE_SESSION_ID``; otherwise that id starts the
    session id, as it does until a ``/clear``.

    A ``claude`` started from that session's shell inherits its
    ``$CLAUDE_JOB_DIR`` and is taken for the session too, on purpose: the
    finish and the sweep then spare its parent. The archive
    guard uses the stricter :func:`is_guarded_session`.
    """
    by_job, by_id, _current = _session_match(short_id)
    return by_job or by_id


def is_guarded_session(short_id: str, directory: Path) -> bool:
    """The archive guard's test of "this process is the pipeline session ``short_id``".

    The session id starts with ``short_id``; or ``$CLAUDE_JOB_DIR`` is named
    ``short_id`` and ``directory/guard/<short_id>.cleared`` holds the
    session id, which the guard recorded at a ``/clear`` of that job. A
    ``claude`` started from the session's shell shares the job but has
    another id, and registered none: it is not the session. Never raises.
    """
    by_job, by_id, current = _session_match(short_id)
    if by_id:
        return True
    return by_job and bool(current) and sessions.read_cleared_session(directory, short_id) == current


def is_clearing_session(short_id: str, directory: Path) -> bool:
    """A ``/clear`` (``SessionStart`` with ``source: clear``) is the pipeline session ``short_id``'s own.

    ``$CLAUDE_JOB_DIR`` is named ``short_id`` and ``CLAUDE_PID`` is set and
    is the process the session's hooks recorded in
    ``directory/guard/<short_id>.pid``: a ``/clear`` keeps the session's
    process, and a ``claude`` started from its shell runs in another
    one. Never raises.
    """
    by_job, _by_id, _current = _session_match(short_id)
    process = os.environ.get("CLAUDE_PID", "")
    return by_job and bool(process) and sessions.read_session_process(directory, short_id) == process


def ghosts(main_dir: str | Path, entries: list[dict[str, Any]]) -> list[tuple[dict[str, Any], int]]:
    """The entries of ``entries`` that are ghosts, each with its issue.

    A background session named ``<prefix>_<N> <phase word> …`` whose ``cwd`` is
    a directory named ``<prefix>_<N>`` that no longer exists, in one of the
    worktrees directories of ``main_dir`` (:func:`_worktrees_dirs`), and
    that is not the session this runs in. The directories are compared
    through their parent, resolved: the worktree itself is gone. An entry
    that cannot be read (a number too long, a path with a NUL) is no ghost.
    """
    known = _worktrees_dirs(main_dir)
    found = []
    for entry in entries:
        try:
            issue = _ghost_issue(known, entry)
        except ValueError, OSError:
            continue
        if issue is not None and not is_current_session(entry["id"]):
            found.append((entry, issue))
    return found


def _worktrees_dirs(main_dir: str | Path) -> set[str]:
    """The worktrees directories of ``main_dir``, resolved: the default one, where the worktrees made
    before the settings are, and the one the settings give now — left out when they cannot be read."""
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
    return any(open_in(os.path.join(known, branch), entry) for known in _worktrees_dirs(main_dir))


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
    """Mark archived the conversations of every task worktree of ``main_dir`` that is gone.

    Its failures are one line, and no ``Warning:``: the sweep comes back to the same worktrees each time, and a
    conversation that can never be marked would keep the session of every later finish open.
    """
    names = task_names.names()
    failed = []
    for root in sorted(_worktrees_dirs(main_dir)):
        for conversation, where in _conversations_under(Path(root)):
            if not where.parts or names.issue_from_dir(where.parts[0]) is None or not _gone(Path(root, where.parts[0])):
                continue
            error = archive_conversation(conversation)
            if error is not None:
                failed.append(error)
    if not failed:
        return []
    return [
        f"{len(failed)} conversation{'s' if len(failed) > 1 else ''} of removed worktrees may stay listed in the "
        f"desktop app: {failed[0]}{', and others' if len(failed) > 1 else ''}."
    ]


def _notice_line(main_dir: str | Path, notice: dict[str, Any], led: dict[str, Any] | None) -> tuple[str, bool]:
    """The line of a notice, the archived session and the command that resumes its phase while it is not over; and
    whether the notice waits: its phase is not over, or a record that cannot be used does not tell.
    ``led``, when another session led it, says which one and on what model.

    The phase is over when the worktree is gone, or when the task's record
    does not end with this session: it is gone (the task was finished),
    it no longer holds the session, or a later session of
    the task was launched; or when the record holds a run of the implementation, which follows the other phases.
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
    """Remove the ghost sessions of the repository of ``main_dir``, mark archived the conversations of its removed task
    worktrees and show the notices, each until its phase is resumed or over.

    Returns ``lines`` (in order: removed, not removed, led and stopped, conversations not
    marked archived, notices) and ``listing_error`` (why the listing could not be read, else
    ``None``). Each session removed is set aside in its task's record, with
    its conversation, and loses its guard state. With no ``main_dir`` nothing runs. Never raises: what
    goes wrong inside is a warning line.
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
    entries, listing_error = background_sessions(SWEEP_TIMEOUT_S)
    # A led session outlives its worktree: it may have its report to send, and the one who leads it closes it.
    gone = ghosts(main_dir, entries or [])
    found = [(entry, issue) for entry, issue in gone if entry["id"] not in led]
    errors = remove_sessions([entry["id"] for entry, _issue in found], timeout=SWEEP_TIMEOUT_S)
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


def remove_session_detached(session: str) -> None:
    """``claude rm <id>`` in its own process session, every stream closed, not waited for; never raises.

    The archive guard runs it from a hook of the session it removes: a
    child of that session would die with it and leave it listed as stopped.
    """
    with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
        subprocess.Popen(
            ["claude", "rm", session],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
