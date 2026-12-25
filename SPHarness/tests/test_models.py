"""Tests for ``SPHarness/scripts/models.py`` — the per-phase model policy."""

from __future__ import annotations

import re
import sys

import pytest

from SPHarness.tests._paths import AGENT_TEMPLATES, HARNESS_DOCS, HARNESS_SCRIPTS

TEMPLATES_DIR = AGENT_TEMPLATES

# Module-scope import needs ``SPHarness/scripts`` on ``sys.path`` before the
# per-test conftest fixture fires (same idiom as ``test_render_agents.py``).
sys.path.insert(0, str(HARNESS_SCRIPTS))

import models  # type: ignore[import-not-found]  # noqa: E402
import render_agents  # type: ignore[import-not-found]  # noqa: E402
from launchers.phases import PHASE_TO_AGENT  # type: ignore[import-not-found]  # noqa: E402

_ODD_LANES = (None, "", "not-a-lane", "feature-nope")

_PLANNING = ["sph-create-plan", "sph-diagnose-task"]
# The class of every other agent, whatever the lane.
_FLAT_TABLE = {
    "sph-plan-concrete-planner": "deep",
    "sph-plan-dev-proxy": "deep",
    "sph-plan-scope-guardian": "frontier",
    "sph-plan-delta-auditor": "light",
    "sph-plan-cut-auditor": "deep",
    "sph-diag-root-cause-skeptic": "deep",
    "sph-diag-fix-minimalist": "frontier",
    "sph-implement-task": "deep",
    "sph-implement-setup-task": "deep",
    "sph-review-edge-case-hunter": "deep",
    "sph-review-correctness-hunter": "deep",
    "sph-review-fit-auditor": "frontier",
    "sph-review-acceptance-auditor": "frontier",
    "sph-review-regression-proof": "frontier",
    "sph-review-finding-verifier": "deep",
    "sph-review-runner": "frontier",
    "sph-finish-task": "fast",
    "sph-setup-task": "light",
    "sph-release": "fast",
    "sph-update-harness": "fast",
}

# --- resolve() -------------------------------------------------------------


def test_stems_match_registry_and_templates() -> None:
    assert models.STEMS == render_agents.ORCHESTRATORS | render_agents.SUBAGENTS
    assert set(render_agents._discover_stems(TEMPLATES_DIR)) == models.STEMS


def test_phase_agents_have_policy_rows() -> None:
    assert set(PHASE_TO_AGENT.values()) <= models.STEMS


@pytest.mark.parametrize("stem", _PLANNING)
def test_planning_kind_gate(stem: str) -> None:
    for lane in ("bug-product", "bug-factory"):
        assert models.resolve(lane, stem) == "deep"
    for lane in ("feature-product", "feature-factory"):
        assert models.resolve(lane, stem) == "frontier"
    for lane in _ODD_LANES:
        assert models.resolve(lane, stem) == "deep"


def test_flat_rows_are_lane_invariant() -> None:
    for stem in _FLAT_TABLE:
        seen = {models.resolve(lane, stem) for lane in (*models.LANES, None)}
        assert len(seen) == 1, stem


def test_flat_table_literal() -> None:
    """The whole table, with a lane and without."""
    for lane in ("feature-factory", None):
        assert {stem: models.resolve(lane, stem) for stem in models.STEMS - set(_PLANNING)} == _FLAT_TABLE


def test_unknown_stem_raises() -> None:
    with pytest.raises(models.ModelPolicyError, match="sph-nope"):
        models.resolve(None, "sph-nope")
    assert issubclass(models.ModelPolicyError, ValueError)


def test_only_the_diverging_lane_has_its_own_file() -> None:
    lane_files = {p.stem for p in (HARNESS_DOCS / "lanes").glob("*.md")}
    assert lane_files == {"bug-product"}
    assert lane_files <= set(models.LANES)


# --- class → model ---------------------------------------------------------


def _names_a_ranked_family(value: str) -> bool:
    """An alias of a family, or a full id that holds ``claude-<family>-`` and more, at its start or after a provider's
    prefix ending in a dot (Bedrock's ``us.anthropic.``): the session that leads an epic reads the family of a phase's
    model from either, and compares it with its own in the order of ``FAMILIES``."""
    if value in models.FAMILIES:
        return True
    families = "|".join(map(re.escape, models.FAMILIES))
    return re.search(rf"(?:^|\.)claude-(?:{families})-\S", value) is not None


def test_every_model_names_a_ranked_family() -> None:
    for value in models.MODELS.values():
        assert _names_a_ranked_family(value), value


@pytest.mark.parametrize(
    "value",
    [
        "opus",
        "haiku",
        "claude-opus-4-8",
        "claude-sonnet-5-6",
        "claude-fable-5-2",
        "claude-opus-4-1@20250805",  # Vertex
        "us.anthropic.claude-opus-4-1-20250805-v1:0",  # Bedrock, with a region
        "anthropic.claude-sonnet-4-5-20250929-v1:0",  # Bedrock, without one
    ],
)
def test_an_alias_or_a_pinned_id_is_accepted(value: str) -> None:
    assert _names_a_ranked_family(value)


@pytest.mark.parametrize(
    "value",
    ["claude-nope-1", "gpt", "opusx", "claude-opus", "claude-opus-", "opus-5-6", "", "us.anthropic.claude-nope-1-v1:0"],
)
def test_a_value_of_no_ranked_family_is_rejected(value: str) -> None:
    assert not _names_a_ranked_family(value)


# --- effort -------------------------------------------------------------


def test_class_effort_literals() -> None:
    assert models.CLASS_EFFORT == {
        "deep": "high",
        "frontier": "high",
        "light": "medium",
        "fast": None,
    }
    assert models.effort_for("fast") is None
    assert models.effort_for("light") == "medium"
    with pytest.raises(KeyError):
        models.effort_for("nope")
