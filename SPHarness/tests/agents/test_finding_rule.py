"""Every reviewer reports real consequences only, and a story holds what its readers need, no more.

``finding_rule()``, ``no_test_run()``, ``plan_holds()`` and ``story_size()`` of ``_macros.md.j2``, and the rule of the
progress notes, reach each agent that applies them. Which agents hold them is tested, by their titles; what they
say is checked by reading.
"""

from __future__ import annotations

from SPHarness.tests.agents._rendered import agents_dir, holders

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
# The reviewers of the code that hold `Bash`.
CODE_REVIEWERS = frozenset(
    {
        "sph-review-correctness-hunter",
        "sph-review-edge-case-hunter",
        "sph-review-fit-auditor",
        "sph-review-acceptance-auditor",
        "sph-review-regression-proof",
    }
)
_REVIEWER_PREFIXES = ("sph-plan-", "sph-diag-", "sph-review-")


def test_every_reviewer_holds_the_finding_rule() -> None:
    """The reviewers, and only they, each once; the helper that starts them reports nothing."""
    stems = {path.stem for path in agents_dir().glob("*.md")}
    assert {stem for stem in stems if stem.startswith(_REVIEWER_PREFIXES)} - {"sph-review-runner"} == REVIEWERS
    assert holders("**Real consequences only.**") == dict.fromkeys(REVIEWERS, 1)


def test_every_code_reviewer_with_a_shell_holds_the_rule_on_tests() -> None:
    """One of them once ran the tests again, and its whole round waited."""
    assert holders("**No test run.**") == dict.fromkeys(CODE_REVIEWERS, 1)


def test_the_planner_and_the_concrete_planner_say_what_a_plan_holds() -> None:
    assert holders("**What a plan holds.**") == {"sph-create-plan": 1, "sph-plan-concrete-planner": 1}


def test_both_planners_hold_the_size_of_a_story() -> None:
    assert holders("**The size of a story.**") == {"sph-create-plan": 1, "sph-diagnose-task": 1}


def test_both_implementers_hold_the_rule_of_the_progress_notes() -> None:
    assert holders("**Progress notes.**") == {"sph-implement-task": 1, "sph-implement-setup-task": 1}
