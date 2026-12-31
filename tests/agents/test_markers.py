"""The markers that an agent, a page or a script writes and that another one reads back, word for word.

One table: each marker, then every agent, page and script that writes it or reads it back. The sentences around a marker
are free to change. A script's side is what the script parses or writes, never its text, where a comment would do.

The script that holds the review ledger reads ``Principle:``, ``[discuss]`` and ``orchestrator's answer:``:
the tests of ``SPHarness/tests/review_loop/`` prove what it does with them. A sentence that the user alone reads is no
marker.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import NamedTuple

import pytest

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests.agents._rendered import agents_dir, collapsed
from SPHarness.tests.agents.test_finding_rule import REVIEWERS
from SPHarness.tests.test_render_agents import principles_readers

import api_mode  # type: ignore[import-not-found]  # isort: skip
import check_doc_drift  # type: ignore[import-not-found]  # isort: skip
import epic_ledger  # type: ignore[import-not-found]  # isort: skip
import led_phase  # type: ignore[import-not-found]  # isort: skip
import plan_review  # type: ignore[import-not-found]  # isort: skip
import release  # type: ignore[import-not-found]  # isort: skip
import run_phase  # type: ignore[import-not-found]  # isort: skip
from launchers import phase_launch, phases, sessions  # type: ignore[import-not-found]  # isort: skip
from review_loop import changes  # type: ignore[import-not-found]  # isort: skip

PLANNERS = ("sph-create-plan", "sph-diagnose-task")
IMPLEMENTERS = ("sph-implement-task", "sph-implement-setup-task")
LED = (*PLANNERS, *IMPLEMENTERS)
HUNTER, FIT = "sph-review-correctness-hunter", "sph-review-fit-auditor"
CODE_REVIEWERS = (
    HUNTER,
    FIT,
    "sph-review-edge-case-hunter",
    "sph-review-acceptance-auditor",
    "sph-review-regression-proof",
)
VERIFIER, MERGER = "sph-review-finding-verifier", "sph-review-runner"
# The page of a phase that is led, that of the session that leads one, and that of the session that leads an epic.
LED_PAGE, LEADING_PAGE, LEAD_PAGE = "led-phase.md", "leading-a-phase.md", "lead-epic.md"
REVIEW_PAGE = "adversarial-review.md"
RULES_PAGE, PHASES_PAGE = "rules.md", "phase-protocols.md"
INTERVIEW_PAGE = "principles-interview.md"

Script = Callable[[str], bool]


class Marker(NamedTuple):
    text: str
    agents: tuple[str, ...] = ()
    pages: tuple[str, ...] = ()
    scripts: tuple[Script, ...] = ()


def _leads(marker: str) -> bool:
    return all(led_phase._LEADS.fullmatch(line) for line in (marker, f"{marker} session one"))


def _opens_a_message(marker: str) -> bool:
    return phases.phase_lines(f"Before it.\n{marker} plan") == [marker]


def _opens_a_check(marker: str) -> bool:
    return plan_review._Section.of([f"{marker} 1"], 1, "").kind == plan_review.CHECK


def _waits(marker: str) -> bool:
    return marker in phases.WAITING_LINES


MARKERS = (
    # The lines of a led phase.
    Marker(
        "[orchestrator]",
        LED,
        (LED_PAGE, LEADING_PAGE, LEAD_PAGE, RULES_PAGE),
        (_leads, lambda it: run_phase._leader(f"{it} session a") == "a"),
    ),
    Marker(
        "[orchestrator: ask the user]", LED, (LED_PAGE, LEADING_PAGE, RULES_PAGE), (lambda it: it == led_phase._ASKS,)
    ),
    Marker("[phase: question]", (), (LED_PAGE,), (_opens_a_message, _waits)),
    Marker(
        "[phase: report]",
        (),
        (LED_PAGE, "create-epic.md"),
        (_opens_a_message, _waits, lambda it: it == api_mode.REPORT_LINE),
    ),
    Marker("[phase: user leads]", (), (LED_PAGE,), (_opens_a_message,)),
    Marker("[phase: given back]", (), (LED_PAGE, LEADING_PAGE), (_opens_a_message,)),
    Marker("· this phase", (), (LED_PAGE,)),
    Marker("· the whole task", (), (LED_PAGE, LEADING_PAGE)),
    Marker("From the user:", (), (LED_PAGE,)),
    Marker("Recommended:", (), (LED_PAGE,)),
    Marker("Why asked:", (), (LED_PAGE,), (lambda it: it == phases.WHY_ASKED,)),
    Marker("Whose:", (), (LED_PAGE, LEADING_PAGE, LEAD_PAGE)),
    Marker("Story's choice:", (), (LED_PAGE, LEAD_PAGE), (phases.has_storys_choice,)),
    Marker("The user's answer:", (), (LED_PAGE, LEADING_PAGE, LEAD_PAGE)),
    Marker("Settled:", (), (LED_PAGE,)),
    Marker("The user corrects:", (), (LED_PAGE, LEAD_PAGE)),
    Marker("The user gives it back:", (), (LED_PAGE, LEADING_PAGE)),
    Marker("The user takes over:", (), (LED_PAGE, LEADING_PAGE)),
    Marker("(orchestrator's answer)", (), (LED_PAGE,)),
    Marker("orchestrator's answer:", (), (LED_PAGE,)),
    # The openings of what a script tells a phase that was stopped.
    Marker("You were resumed:", (), (LED_PAGE,), (lambda it: phase_launch.RESUMED_LINE.startswith(it),)),
    Marker("Your worktree was moved forward:", (), (LED_PAGE,), (lambda it: phase_launch.MOVED_LINE.startswith(it),)),
    Marker(
        "Your turn was cut when your process stopped:",
        (),
        (LED_PAGE,),
        (lambda it: phase_launch.TURN_CUT_LINE.startswith(it),),
    ),
    Marker("Your turn was cut by this take-over.", (), (LED_PAGE,), (lambda it: it == run_phase.CUT_LINE,)),
    Marker("a take-over stopped it", (), (LEADING_PAGE,), (lambda it: it == sessions.TAKEN_OVER,)),
    Marker(
        "the API credits were refused", (), (LEADING_PAGE, LEAD_PAGE), (lambda it: it == run_phase.CREDITS_REFUSED,)
    ),
    # The refusal that sends the release agent back to its dry run.
    Marker(
        "changed since the approved dry run",
        ("sph-release",),
        (),
        (lambda it: it in str(release._base_changed("trunk", "")),),
    ),
    # What a card shows of who chose an option.
    Marker("(plan's choice)", PLANNERS, (LEADING_PAGE, LEAD_PAGE), (lambda it: it == epic_ledger.WORDS["plan_mark"],)),
    Marker("(the phase's choice)", (), (LEADING_PAGE, LEAD_PAGE), (lambda it: it == epic_ledger.WORDS["phase_mark"],)),
    Marker("(my view)", (), (LEADING_PAGE, LEAD_PAGE), (lambda it: it == epic_ledger.WORDS["my_mark"],)),
    Marker("My view:", (), (LEADING_PAGE, LEAD_PAGE), (lambda it: it == epic_ledger.WORDS["view"],)),
    # What a story and its review record hold.
    Marker("(planner's call)", (*PLANNERS, "sph-plan-scope-guardian")),
    Marker(
        "Principle accepted:",
        tuple(principles_readers(None)),
        (RULES_PAGE, REVIEW_PAGE, PHASES_PAGE, INTERVIEW_PAGE),
    ),
    Marker(
        "Impact list",
        ("sph-plan-dev-proxy",),
        (INTERVIEW_PAGE, REVIEW_PAGE, PHASES_PAGE),
        (lambda it: it == plan_review.IMPACT_LIST,),
    ),
    Marker("Agreed outside the product:", ("sph-implement-task",), (INTERVIEW_PAGE, PHASES_PAGE)),
    Marker("Interview: next step", ("sph-create-plan",), (INTERVIEW_PAGE, RULES_PAGE)),
    Marker(
        "story_hash:", (), (REVIEW_PAGE,), (lambda it: plan_review._HASH.fullmatch(f"{it} {'0' * 40}") is not None,)
    ),
    Marker("## Check after round", ("sph-plan-delta-auditor",), (REVIEW_PAGE,), (_opens_a_check,)),
    Marker(
        "Doc-OK:",
        (*PLANNERS, "sph-implement-task"),
        (RULES_PAGE, PHASES_PAGE),
        (lambda it: check_doc_drift.DOC_OK_RE.match(f"- {it} docs/product/a.md — a reason") is not None,),
    ),
    Marker(
        "Test-rework:",
        PLANNERS,
        (REVIEW_PAGE,),
        (lambda it: changes._REWORK_RE.search(f"# A story\n\n{it} a reason\n") is not None,),
    ),
    Marker(
        "Verified by:",
        ("sph-create-plan", "sph-plan-concrete-planner", "sph-review-acceptance-auditor"),
        (PHASES_PAGE, REVIEW_PAGE),
    ),
    Marker(
        "Progress notes",
        (*IMPLEMENTERS, HUNTER, FIT, "sph-review-acceptance-auditor", VERIFIER, "sph-review-regression-proof"),
        ("lanes/bug-product.md", PHASES_PAGE, REVIEW_PAGE),
    ),
    # What the title of a finding starts with.
    Marker("Principle:", (*principles_readers(None), MERGER), (REVIEW_PAGE,)),
    Marker("Hypothetical:", (*PLANNERS, *REVIEWERS), (REVIEW_PAGE,)),
    Marker("Pre-existing:", (*IMPLEMENTERS, HUNTER, VERIFIER, MERGER), (REVIEW_PAGE,)),
    Marker("Altitude:", (*IMPLEMENTERS, FIT, VERIFIER, MERGER), (REVIEW_PAGE,)),
    Marker("[discuss]", (*IMPLEMENTERS, *CODE_REVIEWERS, VERIFIER, MERGER), (REVIEW_PAGE,)),
)


@pytest.mark.parametrize("marker", MARKERS, ids=lambda marker: marker.text)
def test_a_marker_is_the_same_for_all_that_write_it_or_read_it_back(marker: Marker) -> None:
    texts = {
        path.name: collapsed(path.read_text(encoding="utf-8"))
        for path in (
            *(agents_dir() / f"{stem}.md" for stem in marker.agents),
            *(HARNESS_DOCS / name for name in marker.pages),
        )
    }
    assert [name for name, text in texts.items() if marker.text not in text] == []
    assert all(script(marker.text) for script in marker.scripts)


def test_the_page_gives_the_words_of_the_cards_that_the_script_takes() -> None:
    page = (HARNESS_DOCS / LEAD_PAGE).read_text(encoding="utf-8")
    [words] = re.findall(r"<<'SPH_WORDS'\n(.*?)^SPH_WORDS$", page, re.MULTILINE | re.DOTALL)
    assert json.loads(words) == epic_ledger.WORDS
