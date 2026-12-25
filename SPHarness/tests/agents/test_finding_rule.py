"""Every reviewer reports real consequences only, and a plan stops at what it holds.

``finding_rule()`` and ``plan_holds()`` of ``_macros.md.j2`` reach each agent that applies them. Which agents hold them
is tested, by their titles; what they say is checked by reading.
"""

from __future__ import annotations

from SPHarness.tests.agents._rendered import agents_dir

REVIEWERS = frozenset(
    {
        "sph-plan-concrete-planner",
        "sph-plan-dev-proxy",
        "sph-plan-scope-guardian",
        "sph-plan-cut-auditor",
        "sph-plan-delta-auditor",
        "sph-diag-root-cause-skeptic",
        "sph-diag-fix-minimalist",
        "sph-review-correctness-hunter",
        "sph-review-edge-case-hunter",
        "sph-review-fit-auditor",
        "sph-review-acceptance-auditor",
        "sph-review-regression-proof",
        "sph-review-finding-verifier",
    }
)
_REVIEWER_PREFIXES = ("sph-plan-", "sph-diag-", "sph-review-")


def _holders(title: str) -> dict[str, int]:
    """How many times each agent that holds ``title`` does."""
    texts = {path.stem: path.read_text(encoding="utf-8") for path in agents_dir().glob("*.md")}
    return {stem: text.count(title) for stem, text in texts.items() if title in text}


def test_every_reviewer_holds_the_finding_rule() -> None:
    """The reviewers, and only they, each once; the helper that starts them reports nothing."""
    stems = {path.stem for path in agents_dir().glob("*.md")}
    assert {stem for stem in stems if stem.startswith(_REVIEWER_PREFIXES)} - {"sph-review-runner"} == REVIEWERS
    assert _holders("**Real consequences only.**") == dict.fromkeys(REVIEWERS, 1)


def test_the_planner_and_the_concrete_planner_say_what_a_plan_holds() -> None:
    assert _holders("**What a plan holds.**") == {"sph-create-plan": 1, "sph-plan-concrete-planner": 1}
