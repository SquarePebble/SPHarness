"""The agents that another session can lead: their hooks, the tool that answers it, the page they read.

The four of them, and no other: setup, the finish, the release and the move
of the harness always have the user in front of them, and a reviewer never asks.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests.agents._rendered import agents_dir, collapsed
from SPHarness.tests.agents.test_agent_tools import ALL_AGENTS, _claude_tools, _frontmatter
from SPHarness.tests.agents.test_claude_settings import EMPTY, GUARD, MISSING
from SPHarness.tests.conftest import write_harness_python, write_step

LED = ("sph-create-plan", "sph-diagnose-task", "sph-implement-setup-task", "sph-implement-task")
SCRIPT = "SPHarness/scripts/led_phase.py"
PAGE = "SPHarness/docs/led-phase.md"
# ``SendMessage`` reaches a session of the desktop app through the app's own tool: without it in the agent's list, the
# message fails.
MESSAGE_TOOLS = {"SendMessage", "mcp__ccd_session_mgmt__send_message"}
# The command of the archive guard's hooks, guards included, on the other script.
COMMAND = GUARD.replace("session_guard.py", "led_phase.py").replace('led_phase.py"; fi', 'led_phase.py" hook; fi')


def _text(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def _commands(stem: str) -> list[str]:
    hooks = _frontmatter(stem)["hooks"]
    return [hook["command"] for groups in hooks.values() for group in groups for hook in group["hooks"]]


@pytest.mark.parametrize("stem", LED)
def test_an_agent_that_can_be_led_has_the_two_hooks_and_the_tools(stem: str) -> None:
    run: dict[str, Any] = {"hooks": [{"type": "command", "command": COMMAND, "timeout": 10}]}
    assert _frontmatter(stem)["hooks"] == {
        "UserPromptSubmit": [run],
        "PreToolUse": [{"matcher": "AskUserQuestion", **run}],
    }
    assert _claude_tools(stem) >= MESSAGE_TOOLS


@pytest.mark.parametrize("stem", LED)
def test_an_agent_that_can_be_led_names_the_page_with_its_case(stem: str) -> None:
    """The lines that make it led, then the page, read in place of the question tool and of the hand-off."""
    text = collapsed(_text(stem))
    start = text.index("**Led by another session.**")
    rule = text[start : start + 700]
    for fragment in (
        "`[orchestrator]`",
        "`[orchestrator: ask the user]`",
        f"read `{PAGE}` and apply it",
        "in place of the question tool",
        "your hand-off",
    ):
        assert fragment in rule, (stem, fragment)


def test_no_other_agent_can_be_led() -> None:
    for stem in set(ALL_AGENTS) - set(LED):
        assert "hooks" not in _frontmatter(stem), stem
        assert not _claude_tools(stem) & MESSAGE_TOOLS, stem
        assert PAGE not in _text(stem), stem
        assert "[orchestrator" not in _text(stem), stem


def _run(project: Path, command: str) -> tuple[int, str, str]:
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}
    result = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, check=False)
    return result.returncode, result.stdout, result.stderr


@pytest.mark.parametrize("stem", LED)
def test_the_hook_runs_the_script_and_keeps_its_refusal(tmp_path: Path, stem: str) -> None:
    """On the harness's environment; the script's exit 2, which refuses the card, is the hook's."""
    write_step(tmp_path, SCRIPT, "")
    write_harness_python(tmp_path, '#!/bin/sh\necho "$@" >&2\nexit 2\n')
    for command in _commands(stem):
        assert _run(tmp_path, command) == (2, "", f"{tmp_path / SCRIPT} hook\n")


@pytest.mark.parametrize("stem", LED)
def test_a_hook_that_cannot_work_blocks_nothing(tmp_path: Path, stem: str) -> None:
    """Exit 2 alone blocks: a missing script or environment is its message and exit 1, a removed worktree exit 0."""
    for command in _commands(stem):
        assert _run(tmp_path / "removed", command) == (0, "", "")
        no_script = tmp_path / "no-script"
        no_script.mkdir(exist_ok=True)
        empty = EMPTY.replace("session_guard.py", "led_phase.py").replace("$CLAUDE_PROJECT_DIR", str(no_script))
        assert _run(no_script, command) == (1, "", empty + "\n")
        no_environment = tmp_path / "no-environment"
        write_step(no_environment, SCRIPT, "")
        missing = MISSING.replace("$CLAUDE_PROJECT_DIR", str(no_environment))
        assert _run(no_environment, command) == (1, "", missing + "\n")
