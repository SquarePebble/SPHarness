"""The agents that another session can lead: their hooks, the tool that answers it, the page they read.

The four of them, and no other: setup, the finish, the release and the move
of the harness always have the user in front of them, and a reviewer never asks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests.agents._rendered import agents_dir, section
from SPHarness.tests.agents.test_agent_tools import ALL_AGENTS, _claude_tools, _frontmatter
from SPHarness.tests.agents.test_claude_settings import (
    EMPTY,
    GUARD,
    MISSING,
    OLDER,
    REFUSES,
    run_hook,
    with_launcher,
)
from SPHarness.tests.conftest import write_harness_python, write_step

LED = ("sph-create-plan", "sph-diagnose-task", "sph-implement-setup-task", "sph-implement-task")
SCRIPT = "SPHarness/scripts/led_phase.py"
PAGE = "SPHarness/docs/led-phase.md"
# ``SendMessage`` reaches a session of the desktop app through the app's own tool: without it in the agent's list, the
# message fails.
MESSAGE_TOOLS = {"SendMessage", "mcp__ccd_session_mgmt__send_message"}
# The command of the archive guard's hooks, guards included, on the other script.
COMMAND = GUARD.replace("session_guard.py", "led_phase.py") + " hook"


def _text(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def _command() -> str:
    """The command of a rendered agent: every hook of the four agents runs the same one (the test right below)."""
    command: str = _frontmatter(LED[0])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    return command


@pytest.mark.parametrize("stem", LED)
def test_an_agent_that_can_be_led_has_the_two_hooks_and_the_tools(stem: str) -> None:
    run: dict[str, Any] = {"hooks": [{"type": "command", "command": COMMAND, "timeout": 10}]}
    assert _frontmatter(stem)["hooks"] == {
        "UserPromptSubmit": [run],
        "PreToolUse": [{"matcher": "AskUserQuestion", **run}],
    }
    assert _claude_tools(stem) >= MESSAGE_TOOLS


@pytest.mark.parametrize("stem", LED)
def test_an_agent_that_can_be_led_names_the_page_with_the_lines_that_lead_it(stem: str) -> None:
    rule = section(_text(stem), "**Led by another session.**", "## ")
    for named in ("`[orchestrator]`", "`[orchestrator: ask the user]`", f"`{PAGE}`"):
        assert named in rule, (stem, named)


def test_no_other_agent_can_be_led() -> None:
    for stem in set(ALL_AGENTS) - set(LED):
        assert "hooks" not in _frontmatter(stem), stem
        assert not _claude_tools(stem) & MESSAGE_TOOLS, stem
        assert PAGE not in _text(stem), stem
        assert "[orchestrator" not in _text(stem), stem


def test_the_hook_runs_the_script_and_keeps_its_refusal(tmp_path: Path, hostile_project: Path) -> None:
    """On the harness's environment, whatever the project's is; the script's exit 2, which refuses the card, is the
    hook's."""
    write_step(with_launcher(tmp_path), SCRIPT, REFUSES)
    write_harness_python(tmp_path)
    assert run_hook(tmp_path, _command()) == (2, "", "said hook")


def test_a_hook_that_cannot_work_blocks_nothing(tmp_path: Path) -> None:
    """Exit 2 alone blocks: a missing script, launcher or environment is its message and another code, a removed worktree
    exit 0."""
    assert run_hook(tmp_path / "removed", _command()) == (0, "", "")
    no_script = tmp_path / "no-script"
    no_script.mkdir()
    empty = EMPTY.replace("session_guard.py", "led_phase.py").replace("$CLAUDE_PROJECT_DIR", str(no_script))
    assert run_hook(no_script, _command()) == (1, "", empty + "\n")
    no_launcher = tmp_path / "no-launcher"
    write_step(no_launcher, SCRIPT, "")
    assert run_hook(no_launcher, _command()) == (1, "", OLDER.replace("$CLAUDE_PROJECT_DIR", str(no_launcher)) + "\n")
    no_environment = with_launcher(tmp_path / "no-environment")
    write_step(no_environment, SCRIPT, "")
    missing = MISSING.replace("$CLAUDE_PROJECT_DIR", str(no_environment))
    assert run_hook(no_environment, _command()) == (127, "", missing + "\n")
