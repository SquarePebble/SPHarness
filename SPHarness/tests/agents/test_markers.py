"""The markers that an agent, a page or a script writes and that another one reads back, word for word.

One table: each marker, then every agent, page and script that writes it or reads it back. The sentences around a marker
are free to change. A script's side is what the script parses or writes, never its text, where a comment would do.

The script that holds the review ledger reads ``Principle:``, ``[discuss]`` and ``orchestrator's answer:``:
``SPHarness/tests/test_review_ledger.py`` proves what it does with them. A sentence that the user alone reads is no
marker.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import pytest

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests.agents._rendered import agents_dir, collapsed

import api_mode  # type: ignore[import-not-found]  # isort: skip
import check_doc_drift  # type: ignore[import-not-found]  # isort: skip
import led_phase  # type: ignore[import-not-found]  # isort: skip
import run_phase  # type: ignore[import-not-found]  # isort: skip
from launchers import claude, phases  # type: ignore[import-not-found]  # isort: skip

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
PLAN_REVIEWERS = (
    "sph-plan-concrete-planner",
    "sph-plan-cut-auditor",
    "sph-plan-delta-auditor",
    "sph-plan-dev-proxy",
    "sph-plan-scope-guardian",
    "sph-diag-fix-minimalist",
    "sph-diag-root-cause-skeptic",
)
VERIFIER, MERGER = "sph-review-finding-verifier", "sph-review-runner"
# The reviewers that answer for the principles, in a render with no task bound.
PRINCIPLES = (HUNTER, FIT, "sph-plan-dev-proxy", "sph-diag-fix-minimalist")
LED_PAGE, LEAD_PAGE, REVIEW_PAGE = "led-phase.md", "lead-epic.md", "adversarial-review.md"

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


def _waits(marker: str) -> bool:
    return marker in phases.WAITING_LINES


MARKERS = (
    # The lines of a led phase.
    Marker(
        "[orchestrator]", LED, (LED_PAGE, LEAD_PAGE), (_leads, lambda it: run_phase._leader(f"{it} session a") == "a")
    ),
    Marker("[orchestrator: ask the user]", LED, (LED_PAGE,), (lambda it: it == led_phase._ASKS,)),
    Marker("[phase: question]", (), (LED_PAGE,), (_opens_a_message, _waits)),
    Marker("[phase: report]", (), (LED_PAGE,), (_opens_a_message, _waits, lambda it: it == api_mode.REPORT_LINE)),
    Marker("[phase: user leads]", (), (LED_PAGE,), (_opens_a_message,)),
    Marker("[phase: given back]", (), (LED_PAGE,), (_opens_a_message,)),
    Marker("· this phase", (), (LED_PAGE,)),
    Marker("· the whole task", (), (LED_PAGE,)),
    Marker("From the user:", (), (LED_PAGE,)),
    Marker("Recommended:", (), (LED_PAGE,)),
    Marker("Whose:", (), (LED_PAGE,)),
    Marker("Story's choice:", (), (LED_PAGE, LEAD_PAGE)),
    Marker("The user's answer:", (), (LED_PAGE,)),
    Marker("Settled:", (), (LED_PAGE,)),
    Marker("The user corrects:", (), (LED_PAGE, LEAD_PAGE)),
    Marker("The user gives it back:", (), (LED_PAGE,)),
    Marker("The user takes over:", (), (LED_PAGE,)),
    Marker("(orchestrator's answer)", (), (LED_PAGE,)),
    Marker("orchestrator's answer:", (), (LED_PAGE,)),
    # The openings of what a script tells a phase that was stopped.
    Marker("You were resumed:", (), (LED_PAGE,), (lambda it: claude.RESUMED_LINE.startswith(it),)),
    Marker(
        "Your turn was cut when your process stopped:",
        (),
        (LED_PAGE,),
        (lambda it: claude.TURN_CUT_LINE.startswith(it),),
    ),
    Marker("Your turn was cut by this take-over.", (), (LED_PAGE,), (lambda it: it == run_phase.CUT_LINE,)),
    # What a card shows of who chose an option.
    Marker("(plan's choice)", PLANNERS, (LED_PAGE, LEAD_PAGE)),
    Marker("(my view)", (), (LED_PAGE, LEAD_PAGE)),
    Marker("My view:", (), (LED_PAGE, LEAD_PAGE)),
    # What a story and its review record hold.
    Marker("(planner's call)", (*PLANNERS, "sph-plan-scope-guardian")),
    Marker("Principle accepted:", (*LED, *PRINCIPLES, VERIFIER), ("rules.md",)),
    Marker("story_hash:", PLANNERS, ("planner-issues.md", REVIEW_PAGE)),
    Marker("## Check after round", (*PLANNERS, "sph-plan-delta-auditor"), (REVIEW_PAGE,)),
    Marker(
        "Doc-OK:",
        (*PLANNERS, "sph-implement-task"),
        ("rules.md", "phase-protocols.md"),
        (lambda it: check_doc_drift.DOC_OK_RE.match(f"- {it} docs/product/a.md — a reason") is not None,),
    ),
    Marker(
        "Verified by:",
        ("sph-create-plan", "sph-plan-concrete-planner", "sph-review-acceptance-auditor"),
        ("phase-protocols.md",),
    ),
    # What the title of a finding starts with.
    Marker("Principle:", (*LED, *PRINCIPLES, VERIFIER, MERGER), (REVIEW_PAGE,)),
    Marker("Hypothetical:", (*PLANNERS, *PLAN_REVIEWERS, *CODE_REVIEWERS, VERIFIER), (REVIEW_PAGE,)),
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
