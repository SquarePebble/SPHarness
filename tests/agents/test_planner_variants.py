"""The two planners render for every lane, and route by the declared target.

``sph-create-plan`` and ``sph-diagnose-task`` share one body and branch on the
task's ``kind``, ``target`` and lane at render time. Every branch must
render, and what depends on the lane is what the lane asks for: the phase that
the plan hands off to, the reviewers, the docs to maintain, the way to an epic.
"""

from __future__ import annotations

import argparse
import inspect
import re

import pytest

from SPHarness.tests.agents._rendered import agents_for, collapsed, holders, plan_roster, section

import plan_review  # type: ignore[import-not-found]  # isort: skip
from launchers.phases import LANE_PHASES, PHASE_WORD  # type: ignore[import-not-found]  # isort: skip

PLANNERS = ("sph-create-plan", "sph-diagnose-task")
LABEL_SETS = [
    ["kind:feature", "target:product"],
    ["kind:feature", "target:factory"],
    ["kind:bug", "target:product"],
    ["kind:bug", "target:factory"],
    [],
]
_NEXT_CMD_RE = re.compile(r'--next-cmd\s+"?([^"\s]+)')


def _render(labels: list[str] | None) -> dict[str, str]:
    agents = agents_for(labels)
    return {stem: (agents / f"{stem}.md").read_text(encoding="utf-8") for stem in PLANNERS}


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_planners_render_for_every_lane(labels: list[str]) -> None:
    for text in _render(labels).values():
        assert "[[" not in text
        assert "[%" not in text


@pytest.mark.parametrize(
    ("labels", "phase"),
    [
        (["kind:feature", "target:product"], "implement-task"),
        (["kind:feature", "target:factory"], "implement-setup-task"),
        (["kind:bug", "target:factory"], "implement-setup-task"),
        # No declared target: the agent resolves the phase at run time.
        ([], "{{NEXT_PHASE}}"),
    ],
)
def test_the_plan_hands_off_to_the_phase_of_the_declared_target(labels: list[str], phase: str) -> None:
    """With no declared target, the agent also gets the command that declares it."""
    plan = _render(labels)["sph-create-plan"]
    assert _NEXT_CMD_RE.findall(plan) == [phase]
    assert ("--add-label target:" in plan) is (labels == [])


@pytest.mark.parametrize(
    "labels", [*LABEL_SETS, None], ids=lambda labels: "+".join(labels or ["unbound"]) or "no-labels"
)
def test_the_phases_of_a_lane_are_those_of_the_launchers(labels: list[str] | None) -> None:
    """The diagnosis hands off to the fix; the setup asks its question with the word of each
    lane's first phase."""
    agents = agents_for(labels)
    diagnosis = (agents / "sph-diagnose-task.md").read_text(encoding="utf-8")
    assert _NEXT_CMD_RE.findall(diagnosis) == [LANE_PHASES["bug-product"][1]]
    setup = collapsed((agents / "sph-setup-task.md").read_text(encoding="utf-8"))
    for lane, (first, _) in LANE_PHASES.items():
        named = "`" + lane.replace("-", "` · `") + "`"
        assert f"`{PHASE_WORD[first]}` for {named}" in setup


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_planner_maintains_the_docs_of_the_product_only(labels: list[str]) -> None:
    for stem, text in _render(labels).items():
        assert ("**Docs to maintain.**" in text) is ("target:factory" not in labels), stem


EPIC_PAGE = '`SPHarness/docs/create-epic.md`, "A task that proves too large"'


@pytest.mark.parametrize(
    "labels", [*LABEL_SETS, None], ids=lambda labels: "+".join(labels or ["unbound"]) or "no-labels"
)
def test_the_planner_of_a_feature_alone_has_the_way_to_an_epic(labels: list[str] | None) -> None:
    """The page, and the script of the session that leads the epic; a bug's planner and the diagnosis have neither."""
    for stem, text in _render(labels).items():
        feature = stem == "sph-create-plan" and (labels is None or "kind:bug" not in labels)
        assert (EPIC_PAGE in collapsed(text)) is feature, stem
        assert ("epic_session.py" in text) is feature, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_roster_follows_the_lane(labels: list[str]) -> None:
    """A factory plan has two reviewers, a product (or unknown) plan the dev proxy too; a diagnosis its two. The
    delta auditor, which the script adds, and the cut auditor are in none."""
    rendered = _render(labels)
    expected = {"sph-plan-concrete-planner", "sph-plan-scope-guardian"}
    if "target:factory" not in labels:
        expected.add("sph-plan-dev-proxy")
    assert set(plan_roster(rendered["sph-create-plan"])) == expected
    assert set(plan_roster(rendered["sph-diagnose-task"])) == {
        "sph-diag-root-cause-skeptic",
        "sph-diag-fix-minimalist",
    }


@pytest.mark.parametrize(
    "labels", [*LABEL_SETS, None], ids=lambda labels: "+".join(labels or ["unbound"]) or "no-labels"
)
def test_a_planner_knows_the_script_of_its_review(labels: list[str] | None) -> None:
    """Every command of ``plan_review.py``, with options that it takes, and every action that it can answer."""
    parser = plan_review.build_parser()
    [commands] = [action.choices for action in parser._actions if isinstance(action, argparse._SubParsersAction)]
    actions = set(re.findall(r'(?:_answer\(|"action": )\s*"([a-z-]+)"', inspect.getsource(plan_review)))
    assert {"draft", "judge-change", "finalize"} <= actions
    for stem, text in _render(labels).items():
        calls = re.findall(r"plan_review\.py ([a-z]+) (--[^\n`<]*)", text)
        assert {command for command, _ in calls} == set(commands), stem
        for command, options in calls:
            assert set(re.findall(r"--[a-z-]+", options)) <= set(commands[command]._option_string_actions), command
        steps = section(text, "**What is next.**", "**Status line.**")
        assert {action for action in actions if f"| `{action}` |" not in steps} == set(), stem


def test_no_other_agent_names_the_script() -> None:
    assert set(holders("plan_review.py")) == set(PLANNERS)
