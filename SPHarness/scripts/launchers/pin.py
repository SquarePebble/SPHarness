"""The phase pin, and the rules that deny the agents the command of the API key: what the harness writes in a checkout's
``.claude/settings.local.json``.

The keys of the pin, who reads them and the traps: ``SPHarness/docs/harness.md``, "GUI launch surface (Claude Code
Desktop)". The key: ``SPHarness/docs/rules.md``, "The reviewers' API key".
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import project_settings  # type: ignore[import-not-found]
from launchers.phases import LONG_AGENTS, PHASE_TO_AGENT  # type: ignore[import-not-found]

from utils import atomic_write, is_worktree, private_mode  # type: ignore[import-not-found]


def _is_linked_worktree(work_dir: str) -> bool:
    """Whether ``work_dir`` is a linked git worktree: its ``.git`` is a file, where the main checkout's, or a second
    clone's, is a directory, and a throwaway path has none.

    ``utils.is_worktree`` alone does not tell: its docstring says for which paths it answers ``True``. It comes after
    the real check, as the statement of what is meant.
    """
    if not (Path(work_dir) / ".git").is_file():
        return False
    return is_worktree(work_dir)


def _read_settings(target: Path, what: str) -> dict | None:
    """The settings that ``target`` holds, ``{}`` when it is absent; or ``None``, with a warning that names the remedy,
    to leave the file alone and skip ``what``.

    The file holds the user's own ``permissions``: one that cannot be read or parsed (``ValueError`` covers bad JSON and
    bad UTF-8), or that is no JSON object, is never written over. Nothing repairs it, so every later hand-off refuses it
    again. A leading BOM, which several editors write, is valid: hence ``utf-8-sig``.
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
    """``settings`` with the four keys of the pin, and no other, changed. One whose value is ``None`` is removed, so
    that a phase never inherits the previous one's. A ``model`` there is the user's, and stays."""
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


def _write_phase_agent(work_dir: str, agent: str, effort: str | None, limit: int | None) -> bool:
    """Pin ``agent``, its ``effort`` and its context ``limit`` (:func:`_pinned`) in the worktree ``work_dir``; whether
    it was written, which the callers give as ``phase_agent_pinned``.

    Two guards, in this order. The agent's file must be in the worktree, one of ``~/.claude/agents/`` does not count: it
    is looked for first, since that starts no process, and a warning says that it is missing, for Claude Code falls back
    to its default agent without a word. ``work_dir`` must be a linked worktree: no warning, a main checkout is never
    pinned by design.

    Best-effort: a hand-off never fails because of this write. Its warnings go to stderr, for stdout carries the
    callers' JSON.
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
    """Write ``change`` of the settings of ``<claude_dir>/settings.local.json``: never through a symlink, and never over
    a file that cannot be used (:func:`_read_settings`). The file keeps its mode; a new one is its owner's alone.
    ``what`` names the change in the warnings.

    ``change`` answers its argument itself when there is nothing to change: nothing is then written. ``False`` when the
    write was refused or failed.
    """
    target = claude_dir / "settings.local.json"
    # A link at ``.claude`` would let the write land in another checkout while reporting success; one at the file
    # would be replaced by a file, when the user chose to share it.
    for suspect in (claude_dir, target):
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
    try:
        atomic_write(target, json.dumps(changed, indent=2) + "\n", mode=private_mode(target))
    except OSError as exc:
        print(f"warning: could not write {target} ({exc})", file=sys.stderr)
        return False
    return True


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


def pinned_phase(work_dir: str | Path) -> str | None:
    """The phase pinned in the worktree ``work_dir``; ``None`` when there is none, or none that can be read."""
    try:
        pin = json.loads((Path(work_dir) / ".claude" / "settings.local.json").read_text(encoding="utf-8-sig"))
    except OSError, ValueError:
        return None
    agent = pin.get("agent") if isinstance(pin, dict) else None
    return next((phase for phase, pinned in PHASE_TO_AGENT.items() if pinned == agent), None)
