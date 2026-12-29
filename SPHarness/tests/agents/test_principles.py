"""The principles of the project are read and protected by the agents.

A breach of a principle is the user's decision. The rule, ``principle_rule()``
of ``_macros.md.j2``, reaches every agent that reports or judges one, and
one reviewer answers for the principles in each review. Which agents hold it is tested, by its title; what it says is
checked by reading.
"""

from __future__ import annotations

import pytest

from SPHarness.tests.agents._rendered import agents_for, holders, plan_roster, section
from SPHarness.tests.test_render_agents import _EVERY_LANE_LABELS, principles_readers

import plan_review  # type: ignore[import-not-found]  # isort: skip
from review_loop import rounds  # type: ignore[import-not-found]  # isort: skip

RULE = "**A breach of a principle.**"
# The part of the one reviewer that answers for them.
PART = "**The principles.**"
# The planner's way to the interview that writes the page, and the section of the story that a reviewer checks.
INTERVIEW = "**The principles page.**"
IMPACT = "`Impact list`"
PLANNERS = {"sph-create-plan", "sph-diagnose-task"}
IMPLEMENTERS = {"sph-implement-task", "sph-implement-setup-task"}
FIT, HUNTER = "sph-review-fit-auditor", "sph-review-correctness-hunter"
LANES = [None, *_EVERY_LANE_LABELS]


def _render(labels: list[str] | None) -> dict[str, str]:
    """Every agent with these labels; ``None`` is the render with no task bound."""
    return {path.stem: path.read_text(encoding="utf-8") for path in sorted(agents_for(labels).glob("*.md"))}


@pytest.mark.parametrize("labels", LANES, ids=str)
def test_every_agent_that_reports_or_judges_a_breach_holds_the_rule(labels: list[str] | None) -> None:
    """Once; the implementers hold a short form, and the planners apply it with a link to ``rules.md``."""
    held = {stem: text.count(RULE) for stem, text in _render(labels).items() if RULE in text}
    assert held == dict.fromkeys(principles_readers(labels) - IMPLEMENTERS - PLANNERS, 1)


@pytest.mark.parametrize("labels", LANES, ids=str)
def test_one_plan_reviewer_answers_for_the_principles(labels: list[str] | None) -> None:
    """Exactly one of the reviewers that the lane's planner lists."""
    agents = _render(labels)
    bug_product = labels == ["kind:bug", "target:product"]
    roster = plan_roster(agents["sph-diagnose-task" if bug_product else "sph-create-plan"])
    assert len(roster) > 1
    if bug_product:
        expected = "sph-diag-fix-minimalist"
    elif labels is not None and "target:factory" in labels:
        expected = "sph-plan-concrete-planner"
    else:
        expected = "sph-plan-dev-proxy"
    assert [stem for stem in roster if PART in agents[stem]] == [expected]
    assert [stem for stem in roster if IMPACT in agents[stem]] == ([] if bug_product else [expected])
    # The same one gets the open issues from the script.
    assert plan_review.reader_of_the_principles(roster) == (None if bug_product else expected)


@pytest.mark.parametrize("labels", LANES, ids=str)
def test_a_plan_that_changes_the_page_goes_through_the_interview(labels: list[str] | None) -> None:
    """In every lane that ``sph-create-plan`` may plan; a diagnosis changes no principle."""
    agents = _render(labels)
    assert agents["sph-create-plan"].count(INTERVIEW) == 1
    assert INTERVIEW not in agents["sph-diagnose-task"]


@pytest.mark.parametrize("bug_product", [False, True])
@pytest.mark.parametrize(("mode", "n"), [("full", 1), ("full", 2), ("delta", 3), ("delta", 4), ("check", 2)])
def test_a_code_reviewer_answers_for_the_principles_in_every_round(bug_product: bool, mode: str, n: int) -> None:
    """The correctness hunter from round 2 on, nobody in a ``check`` round. In round 1 it runs beside the fit auditor,
    and its prompt leaves the principles to that one."""
    agents = _render(None)
    holders = {stem for stem in rounds._roster(bug_product, mode, n) if PART in agents[stem]}
    assert holders == (set() if mode == "check" else {FIT, HUNTER} if n == 1 else {HUNTER})


def test_the_implementers_hold_what_is_the_users_alone() -> None:
    """The principles, and the user's own surface."""
    for title in ("**The principles**", "**The user's surface**"):
        assert set(holders(title)) == IMPLEMENTERS, title


@pytest.mark.parametrize("labels", LANES, ids=str)
def test_the_product_agent_alone_has_the_options_of_the_bug_lane(labels: list[str] | None) -> None:
    """The options of a finding's question name the ``bug-product`` lane in every render that may be it."""
    for stem in IMPLEMENTERS:
        text = (agents_for(labels) / f"{stem}.md").read_text(encoding="utf-8")
        triage = section(text, "#### Action `triage`", "#### Action `fix-then-review`")
        expected = stem == "sph-implement-task" and (labels is None or "kind:feature" not in labels)
        assert ("`bug-product`" in triage) is expected, stem
