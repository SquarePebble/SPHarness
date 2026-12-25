"""The two planners render for every lane, and route by the declared target.

``sph-create-plan`` and ``sph-diagnose-task`` share one body and branch on the
task's ``kind``, ``target`` and lane at render time. Every branch must
render, and what depends on the lane is what the lane asks for: the phase that
the plan hands off to, the reviewers, the docs to maintain, the way to an epic.
"""

from __future__ import annotations

import re

import pytest

from SPHarness.tests.agents._rendered import agents_for, collapsed, section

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


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_planner_maintains_the_docs_of_the_product_only(labels: list[str]) -> None:
    for stem, text in _render(labels).items():
        assert ("**Docs to maintain.**" in text) is ("target:factory" not in labels), stem


EPIC_PAGE = '`SPHarness/docs/epics.md`, "A task that proves too large"'


@pytest.mark.parametrize(
    "labels", [*LABEL_SETS, None], ids=lambda labels: "+".join(labels or ["unbound"]) or "no-labels"
)
def test_the_planner_of_a_feature_alone_has_the_way_to_an_epic(labels: list[str] | None) -> None:
    """The page, and the script of the session that leads the epic; a bug's planner and the diagnosis have neither."""
    for stem, text in _render(labels).items():
        feature = stem == "sph-create-plan" and (labels is None or "kind:bug" not in labels)
        assert (EPIC_PAGE in collapsed(text)) is feature, stem
        assert ("epic_session.py" in text) is feature, stem


def _roster(text: str) -> set[str]:
    """The reviewers that a planner lists in its REVIEW step."""
    return set(re.findall(r"^- `(sph-[a-z-]+)`", section(text, "## REVIEW", "## TRIAGE"), re.MULTILINE))


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_roster_follows_the_lane(labels: list[str]) -> None:
    """A factory plan has two reviewers, a product (or unknown) plan the dev proxy too; a diagnosis its two; the delta
    auditor is in both, and the cut auditor in none."""
    rendered = _render(labels)
    expected = {"sph-plan-concrete-planner", "sph-plan-scope-guardian", "sph-plan-delta-auditor"}
    if "target:factory" not in labels:
        expected.add("sph-plan-dev-proxy")
    assert _roster(rendered["sph-create-plan"]) == expected
    assert _roster(rendered["sph-diagnose-task"]) == {
        "sph-diag-root-cause-skeptic",
        "sph-diag-fix-minimalist",
        "sph-plan-delta-auditor",
    }
