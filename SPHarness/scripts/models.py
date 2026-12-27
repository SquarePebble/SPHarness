#!/usr/bin/env python3
"""Per-phase model policy by lane.

The single source of truth for which model — and how much thinking
effort — each pipeline agent runs on. The renderer
(``render_agents.py``) resolves every agent's frontmatter from here;
the Claude launcher's GUI pin writes the phase's ``effortLevel`` from
here. This module imports nothing from the renderer (one-way
dependency).

The policy speaks four **classes**; ``MODELS`` maps each class to a
Claude Code alias (``opus``, ``sonnet``, ``haiku``), which runs the newest
model of its family that the installed Claude Code knows, or to a full
model id, which pins that model.

The rendered frontmatter is the visible resolved table::

    grep -h '^model:' .claude/agents/*.md
"""

from __future__ import annotations

import targets  # type: ignore[import-not-found]

# --- classes: the policy's own vocabulary -----------------------------------
# deep     — the best code-grounded model: implementation, critique, concrete planning, hunting, root cause
# frontier — the best general reasoner: planning conversation, consolidation, judgment
# light    — checklists: delta-auditor, setup-task
# fast     — mechanical: finish, release, the move of the harness

# Every lane, derived from targets.py (tuples → stable order).
LANES: tuple[str, ...] = tuple(f"{k}-{t}" for k in targets.KINDS for t in targets.TARGETS)

# --- class → model ----------------------------------------------------------
# An alias follows the installed Claude Code: each build runs the newest model of
# the family that it knows, at full context, so a new model needs no change here.
# To pin a model, held back from a newer one that is worse, write its full ID
# in the cell instead, such as ``"deep": "claude-opus-4-8"``: every build that
# knows it runs it. Either way the value names its family, which the session
# that leads an epic reads: a full ID holds ``claude-<family>-``, after a
# provider's prefix when it has one (Bedrock's ``us.anthropic.``).
MODELS: dict[str, str] = {
    "deep": "opus",
    "frontier": "opus",  # "claude-fable-5-2" model diversity across reviewers
    "light": "sonnet",
    "fast": "haiku",
}

# The families of models, from the weakest to the strongest: the session that leads an epic compares a phase's model
# with its own, and never runs a stronger one unless the user allowed it (SPHarness/docs/lead-epic.md).
FAMILIES: tuple[str, ...] = ("haiku", "sonnet", "opus", "fable")

# --- thinking effort per class ----------------------------------------------
# Claude Code frontmatter ``effort`` / settings ``effortLevel`` vocabulary
# (low | medium | high | xhigh | max). None = do not set.
CLASS_EFFORT: dict[str, str | None] = {
    "deep": "high",
    "frontier": "high",
    "light": "medium",
    "fast": None,
}

# --- the table -------------------------------------------------------------
# The planning orchestrators are the only lane-dependent rows.
_PLANNING: frozenset[str] = frozenset({"sph-create-plan", "sph-diagnose-task"})

# Lane-invariant rows; reviewers are deliberately mixed across classes.
_FLAT: dict[str, str] = {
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

STEMS: frozenset[str] = frozenset(_FLAT) | _PLANNING


class ModelPolicyError(ValueError):
    """Raised by :func:`resolve` for a stem with no policy row.

    ``stem`` is the offending agent, which the message names too
    (``next_step.py`` gives it as the ``detail`` of its JSON error).
    """

    def __init__(self, stem: str) -> None:
        super().__init__(f"no model policy row for agent {stem!r}")
        self.stem = stem


def effort_for(cls: str) -> str | None:
    """``CLASS_EFFORT[cls]`` — ``KeyError`` on an unknown class (programmer error)."""
    return CLASS_EFFORT[cls]


def _planning_class(lane: str | None) -> str:
    """Class of a planning orchestrator under ``lane``.

    Exact membership in :data:`LANES`: a ``bug-*`` lane → ``deep`` (causal
    chain); any other lane → ``frontier`` (conversation); anything else
    (``None``, ``""``, an unknown label) → ``deep``. A lane label is data
    and never raises (same stance as ``targets.parse_axes``).
    """
    if lane is None or lane not in LANES:
        return "deep"
    return "deep" if lane.startswith("bug-") else "frontier"


def resolve(lane: str | None, stem: str) -> str:
    """Class for ``stem`` under ``lane`` — always a key of :data:`MODELS`.

    Raises:
        ModelPolicyError: for an unknown ``stem`` (a stem is code, not data).
    """
    if stem in _PLANNING:
        return _planning_class(lane)
    try:
        return _FLAT[stem]
    except KeyError:
        raise ModelPolicyError(stem) from None


def model_for(cls: str) -> str:
    """``MODELS[cls]`` — ``KeyError`` on an unknown class (programmer error)."""
    return MODELS[cls]
