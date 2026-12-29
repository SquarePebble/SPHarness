"""Tool grants and permissions in the rendered agents' frontmatter.

Who may ask the user, who may write, who may spawn sub-agents: these are
read from the frontmatter, never from the prompt text. The registry
(``render_agents.ORCHESTRATORS`` / ``SUBAGENTS``) says which agents exist.
"""

from __future__ import annotations

import pytest
import yaml

from SPHarness.tests.agents._rendered import agents_dir

import render_agents  # type: ignore[import-not-found]  # isort: skip

PLANNERS = ("sph-create-plan", "sph-diagnose-task")
PUBLISHING_TOOL = "mcp__claude-artifacts__publish_files"
IMPLEMENT_AGENTS = ("sph-implement-task", "sph-implement-setup-task")
# The agents that talk to the user: they hold the question tool, nobody else does.
# Setup asks its one question too; sph-finish-task asks when run as its own
# session, sph-release asks its approval, and sph-update-harness asks on a note or a failure. The reviewers do not
# hold it.
INTERACTIVE_AGENTS = (
    *PLANNERS,
    *IMPLEMENT_AGENTS,
    "sph-setup-task",
    "sph-finish-task",
    "sph-release",
    "sph-update-harness",
)
VERIFIER = "sph-review-finding-verifier"
HELPER = "sph-review-runner"
# Sub-agents that read the repository and must not change it.
READ_ONLY_REVIEWERS = (
    "sph-plan-concrete-planner",
    "sph-plan-dev-proxy",
    "sph-plan-scope-guardian",
    "sph-plan-cut-auditor",
    VERIFIER,
)
# The code reviewers that read the repo around the diff: ``Bash`` runs the brief's diff command.
REPO_CODE_REVIEWERS = ("sph-review-correctness-hunter", "sph-review-fit-auditor")
ALL_AGENTS = sorted(render_agents.ORCHESTRATORS | render_agents.SUBAGENTS)


def _frontmatter(stem: str) -> dict:
    text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    return yaml.safe_load(text[4 : text.find("\n---\n", 4)])


def _claude_tools(stem: str) -> set[str]:
    return {tool.strip() for tool in str(_frontmatter(stem).get("tools", "")).split(",")}


@pytest.mark.parametrize("stem", READ_ONLY_REVIEWERS)
def test_reviewers_that_read_the_repo_cannot_change_it(stem: str) -> None:
    assert _claude_tools(stem) == {"Read", "Glob", "Grep"}


def test_question_tool_is_held_by_the_interactive_agents_only() -> None:
    assert set(INTERACTIVE_AGENTS) == render_agents.ORCHESTRATORS
    for stem in ALL_AGENTS:
        assert ("AskUserQuestion" in _claude_tools(stem)) is (stem in INTERACTIVE_AGENTS), stem


def test_planners_hold_only_the_publishing_artifact_tool() -> None:
    """``Artifact`` in ``tools:`` loads every tool of its server, read again on each request; a planner
    names the one that publishes a page."""
    for stem in ALL_AGENTS:
        held = {tool for tool in _claude_tools(stem) if "artifact" in tool.lower()}
        assert held == ({PUBLISHING_TOOL} if stem in PLANNERS else set()), stem


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_implement_agents_can_spawn_the_finish(stem: str) -> None:
    assert "Agent" in _claude_tools(stem)


def test_the_finish_alone_receives_no_entry_file() -> None:
    """It only runs a script. The other agents work from ``AGENTS.md``, which this key drops whole."""
    assert [stem for stem in ALL_AGENTS if "omitClaudeMd" in _frontmatter(stem)] == ["sph-finish-task"]
    assert _frontmatter("sph-finish-task")["omitClaudeMd"] is True


def test_the_helper_starts_reviewers_and_does_nothing_else() -> None:
    """It reads the reports and spawns: it asks nobody, runs nothing and writes nothing. No reviewer spawns."""
    assert _claude_tools(HELPER) == {"Read", "Agent"}
    assert HELPER in render_agents.SUBAGENTS
    assert {stem for stem in render_agents.SUBAGENTS if "Agent" in _claude_tools(stem)} == {HELPER}


@pytest.mark.parametrize("stem", REPO_CODE_REVIEWERS)
def test_new_code_reviewers_hold_the_hunters_tools(stem: str) -> None:
    assert _claude_tools(stem) == {"Bash", "Read", "Grep", "Glob"}
    assert _claude_tools(stem) == _claude_tools("sph-review-edge-case-hunter")
