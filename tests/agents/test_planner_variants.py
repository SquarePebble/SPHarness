"""The two planners render for every lane, and route by the declared target.

``sph-create-plan`` and ``sph-diagnose-task`` share one body and branch on the
task's ``kind``, ``target`` and lane at render time. Every branch must
render, and the phase the plan hands off to is the one the target declares.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from SPHarness.tests.agents._rendered import agents_for, collapsed, section
from SPHarness.tests.agents._rendered import in_order as _in_order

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
    plan = _render(labels)["sph-create-plan"]
    assert _NEXT_CMD_RE.findall(plan) == [phase]


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_task_of_an_epic_is_sent_to_its_page(harness_alone: Path, labels: list[str]) -> None:
    """The key of ``context.py``, the page and its section, which exists: an epic has no story to read."""
    heading = "A task of an epic"
    assert f"\n## {heading}\n" in (harness_alone / "SPHarness/docs/epics.md").read_text(encoding="utf-8")
    for stem, text in _render(labels).items():
        point = collapsed(section(text, "- **A task of an epic**", "- **Links unknown"))
        assert "`epic` is not null" in point, stem
        assert f'`SPHarness/docs/epics.md`, "{heading}"' in point, stem


def _durable(text: str) -> str:
    return collapsed(section(text, "**Durable decisions.**", "**Follow-ups.**"))


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_durable_decision_goes_to_the_owner_of_its_doc(labels: list[str]) -> None:
    """The owner of a doc comes from ``targets.py``; no label is hard-coded."""
    for stem, text in _render(labels).items():
        section = _durable(text)
        assert "SPHarness/scripts/targets.py" in section, stem
        # The first column may be `neutral` or `unknown`: the owner is mapped to a declarable target,
        # and classify() matches by prefix, so the path is repo-relative.
        assert "`product` or `factory`" in section, stem
        assert "repo-relative" in section, stem
        assert "target:factory" not in section, stem
        assert "target:product" not in section, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_durable_route_names_both_rule_files(labels: list[str]) -> None:
    """A rule of the method goes to ``rules.md``, a rule of this project to ``docs/project/rules.md``."""
    for stem, text in _render(labels).items():
        durable = _durable(text)
        assert "`SPHarness/docs/rules.md` (a rule of the method)" in durable, stem
        assert "`docs/project/rules.md` (a rule of this project)" in durable, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_diagnosis_never_records_a_durable_decision_in_the_fix(labels: list[str]) -> None:
    """A diagnosis offers a follow-up only; a plan may record the decision in its own story."""
    rendered = _render(labels)
    diagnosis = _durable(rendered["sph-diagnose-task"])
    assert "follow-up" in diagnosis
    assert "acceptance criterion" not in diagnosis
    plan = _durable(rendered["sph-create-plan"])
    assert "follow-up" in plan
    assert "acceptance criterion" in plan


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_doc_criterion_is_a_manual_check_in_a_product_story(labels: list[str]) -> None:
    """A product (or unlabelled) plan verifies a doc criterion by a named manual check."""
    text = _render(labels)["sph-create-plan"]
    if "target:factory" in labels:
        assert "a doc is not code" not in collapsed(text)
        assert "**Docs to maintain.**" not in text
        return
    assert "a doc is not code" in collapsed(text)
    assert "manual check" in collapsed(section(text, "**Docs to maintain.**", "**Status line.**"))


_KEEP = {"sph-create-plan": "keep discussing", "sph-diagnose-task": "keep diagnosing"}
_CONTRACT = {
    "sph-create-plan": "a `Contracts` entry",
    "sph-diagnose-task": "the `Root cause`, the `Fix plan` or an `Acceptance` entry",
}


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_no_next_step_question_is_left(labels: list[str]) -> None:
    """The question, its options and its "once per version" bookkeeping are gone."""
    for stem, text in _render(labels).items():
        flat = collapsed(text)
        assert "next-step question" not in flat.lower(), stem
        for gone in ("`Finalize`", "`Review`", f"`{_KEEP[stem].capitalize()}`", "once per version", "story vN", "`vN`"):
            assert gone not in flat, (stem, gone)


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_planner_goes_on_by_itself(labels: list[str]) -> None:
    """A stable story is reviewed, a clean round opens the alignment check, both without asking."""
    for stem, text in _render(labels).items():
        opening = collapsed(text[: text.index("## Start")])
        assert "It goes on by itself where nothing is left to decide" in opening, stem
        assert f'("{_KEEP[stem]}", "review", "finalize", "show' in opening, stem
        assert text.index("**Status line.**") < text.index("**The automatic steps.**"), stem
        steps = collapsed(section(text, "**The automatic steps.**", "## REVIEW"))
        _in_order(
            steps,
            [
                "in the same turn, without asking",
                f"1. *In {_MODE[stem].removeprefix('## ')}, the story looks stable and no round has read it as it "
                "stands*",
                "no question to the user is waiting for its answer",
                "what the story holds, with a link to it, and start REVIEW: round 1, or the next round",
                "A session that resumes on a story whose hash matches the record's last `story_hash:` line goes on",
                "with no review and no question",
                "2. *A round is over*",
                "its `discuss` answers integrated",
                "its check (TRIAGE) run when it is due",
                "no `critical` (deferred ones included) or `discuss` finding is `open` in the review record",
                "give the round's summary and start FINALIZE, at the alignment check",
                "goes back to FINALIZE where it stopped",
                "asks only about what the round changed",
            ],
        )


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_what_stops_the_automatic_steps(labels: list[str]) -> None:
    """An open `critical` or `discuss` finding, a discussion in progress; a change the user sends
    while a review runs is taken in before the alignment check."""
    for stem, text in _render(labels).items():
        steps = collapsed(section(text, "**The automatic steps.**", "## REVIEW"))
        _in_order(
            steps,
            [
                "an open `critical` or `discuss` finding",
                "step 2 does not start: ask about that point, in a question whose options are the ways to settle it",
                "a discussion in progress",
                "asked a question, objected or put forward an idea that is not settled, asked to wait",
                "the issue says that the subject must be discussed",
                "Neither step starts before the user says so, in any words",
                "Unless the user asked to wait, the turn ends on a question that holds the open point",
                "an option to go on that names the step it starts: the review, or the alignment check",
                "An answer to your question, or an instruction you carried out, is not a discussion",
                "a disagreement inside the alignment check is settled there",
                "**A change the user sends while a review runs**",
                "once the round is triaged, before step 2",
                f"It counts as an edit in {_MODE[stem].removeprefix('## ')}",
                f"changes behaviour, scope or {_CONTRACT[stem]}",
                "step 1 starts the next round, not the check",
            ],
        )
        assert "or say what is missing" not in steps, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_status_line_keeps_its_state(labels: list[str]) -> None:
    """The state line stays, as information only; its `next:` menu goes."""
    for stem, text in _render(labels).items():
        status = collapsed(section(text, "**Status line.**", "**Read as it stands.**"))
        assert "] story · changed since last review: yes · last review: round 1 · open criticals: 1" in status, stem
        assert "never asks: what the user can do next is a question (**Waiting for the user.**)" in status, stem
        assert "next:" not in status, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_triage_ends_on_the_second_step(labels: list[str]) -> None:
    """A round's `discuss` questions, then the check, then step 2; a later round starts by step 1, by FINALIZE or
    on request."""
    for stem, text in _render(labels).items():
        triage = collapsed(section(text, "## TRIAGE", "## FINALIZE"))
        _in_order(
            triage,
            [
                "After the round, ask its `discuss` questions",
                "run the check when it is due",
                "go on to step 2 of the automatic steps",
                "A later round starts by step 1, by FINALIZE, or on the user's request",
            ],
        )
        assert "run round 2 right after" not in triage, stem
        assert "No round follows by itself" not in triage, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_advisory_questions_stand_alone(labels: list[str]) -> None:
    """No advisory review question is left; a contract changed at the alignment check runs the check."""
    for stem, text in _render(labels).items():
        advisory = collapsed(section(text, "### Advisory questions", "### Commit and hand off"))
        _in_order(
            advisory,
            [
                f"{_CONTRACT[stem]} changed at the alignment check after a round, run the check",
                "`critical` findings are still `open`",
            ],
        )
        assert "run a review before shipping?" not in collapsed(text), stem
        assert "skip the next two questions" not in advisory, stem
        assert "story version" not in advisory, stem
        assert "The story changed since its last review" not in advisory, stem


EPIC_PAGE = '`SPHarness/docs/epics.md`, "A task that proves too large"'


@pytest.mark.parametrize(
    "labels", [*LABEL_SETS, None], ids=lambda labels: "+".join(labels or ["unbound"]) or "no-labels"
)
def test_a_feature_too_large_becomes_an_epic(labels: list[str] | None) -> None:
    """A feature's planner sends a task that may be too large to the epic page, may write the epic's documents, and
    ends a plan started by hand on the session that leads the epic; a bug's planner and the diagnosis never make an
    epic, and keep the Iceberg issue."""
    for stem, text in _render(labels).items():
        flat = collapsed(text)
        assert "split" + ".md" not in flat, stem
        assert "`Split`" not in flat, stem
        assert "sph-plan-cut-auditor" not in collapsed(_roster(text)), stem
        feature = stem == "sph-create-plan" and (labels is None or "kind:bug" not in labels)
        if not feature:
            assert "a bug never becomes an epic" in flat.lower(), stem
            assert "Iceberg issue" in flat, stem
            assert EPIC_PAGE not in flat, stem
            assert "epic_session.py" not in flat, stem
            continue
        size = collapsed(section(text, "**Size: one task, or an epic?**", "**The story.**"))
        _in_order(size, ["at least two perimeters that each ship alone", f"read {EPIC_PAGE}", "the user's yes"])
        intro = collapsed(text[: text.index("The session is a loop")])
        assert "the epic's documents, through `epic_docs.py`" in intro
        finale = collapsed(section(text, "### Commit and hand off", "python SPHarness/scripts/next_step.py"))
        _in_order(
            finale,
            [
                "**A task made part of an epic.**",
                "A plan started by hand that joined an epic that the user leads by hand ends as any other",
                "Any other plan started by hand runs `epic_session.py` again",
                "without `--launch`",
                "`SPHarness/docs/epics.md`",
            ],
        )
        assert flat.count("python SPHarness/scripts/next_step.py") == 1, "the hand-off's command is written once"


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_every_alignment_question_shows_the_plans_choice(labels: list[str]) -> None:
    """The story's option is marked `(plan's choice)`, no option is recommended, and no "don't care" option is left
    beside the mark; `Explain first` is gone."""
    for stem, text in _render(labels).items():
        question = collapsed(section(text, "**The question.**", "**An answer that differs from the story**"))
        for fragment in ("The story's option carries `(plan's choice)` at the end of its label", "2 to 3 options"):
            assert fragment in question, (stem, fragment)
        assert "with no recommended label." in question, stem
        assert "Don't care, follow the plan" not in text, stem
        assert "Explain first" not in text, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_every_alignment_question_says_it_is_the_last_check(labels: list[str]) -> None:
    """Each question opens with the check's words and its number, then a durable decision's mark; a diagnosis
    with no fix to come has its own words."""
    no_fix = "`Last check before closing the diagnosis, question <k> of <n>`"
    for stem, text in _render(labels).items():
        question = collapsed(section(text, "**The question.**", "**An answer that differs from the story**"))
        _in_order(
            question,
            [
                "Every question of the check opens with",
                "`Last check before the implementation, question <k> of <n>`",
                "**[Durable decision]** right after",
                "A question asked again keeps its number",
            ],
        )
        assert (no_fix in question) is (stem == "sph-diagnose-task"), stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_failed_commit_or_push_stops_before_the_launch(labels: list[str]) -> None:
    """A failed commit or push ends on `Try again` / `Stop here`, before the banner."""
    for stem, text in _render(labels).items():
        handoff = collapsed(text[text.index("### Commit and hand off") :])
        _in_order(
            handoff,
            [
                "the commit or the push fails",
                "with no banner and no hand-off",
                "`Try again` runs this step again",
                "`Stop here` ends the phase",
                "✅",
                "--launch",
            ],
        )
        assert 'the user\'s next "finalize"' not in handoff, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_session_that_did_not_run_the_last_review_counts_the_story_as_changed(labels: list[str]) -> None:
    """A resumed session tells a change by the story hash."""
    for text in _render(labels).values():
        status = collapsed(section(text, "**Status line.**", "**The automatic steps.**"))
        _in_order(
            status,
            [
                "a story never reviewed counts as changed",
                "did not run the last review, a story whose hash differs from the record's last `story_hash:` line",
            ],
        )


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_review_record_is_committed_whenever_it_exists(labels: list[str]) -> None:
    """The alignment check writes the record even without a review; it ships with the story."""
    for text in _render(labels).values():
        commit = collapsed(section(text, "### Commit and hand off", "When there is nothing to commit"))
        assert "when the record does not exist" in commit
        assert "when no review was run" not in commit


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_picking_the_plans_choice_still_routes_the_follow_ups(labels: list[str]) -> None:
    """The plan's choice asks nothing more, but drops no durable route nor follow-up."""
    for text in _render(labels).values():
        question = collapsed(section(text, "**The question.**", "**An answer that differs from the story**"))
        _in_order(
            question,
            [
                "Picking the plan's choice is an answer that matches the story",
                "no follow-up question",
                'noted "plan\'s choice"',
                "still marked and routed",
                "`Follow-ups` entries",
            ],
        )


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_triage_drops_what_does_not_matter(labels: list[str]) -> None:
    """Triage rejects hypothetical cases and implementation details, asks only the forks that matter,
    settles the others as a planner's call, and checks the correction at the cap."""
    for stem, text in _render(labels).items():
        triage = collapsed(section(text, "## TRIAGE", "## FINALIZE"))
        for fragment in (
            "`rejected — hypothetical`",
            "`rejected — implementation detail`",
            f"changes neither behaviour, scope nor {_CONTRACT[stem]}",
            "`(planner's call)`",
            "`## Check after round <n>`",
        ):
            assert fragment in triage, (stem, fragment)
        assert "never yours: batch them all" not in triage, stem
        _in_order(triage, ["`rejected — implementation detail`", "From round 2 on, the story changes only"])


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_planner_judges_a_reviewers_discuss(labels: list[str]) -> None:
    """A `discuss` finding is a reviewer's proposal the planner judges; three cases never
    reach the user (already answered, an option shown broken, no behaviour/scope/contract change); only what is left
    is asked; the old filter and the cheap-revert clause are gone; the in-place list covers case 1's row. Evidence
    against the user's own choice goes to the user. A contract changed by case 1 or 2 is checked."""
    for stem, text in _render(labels).items():
        triage = collapsed(section(text, "## TRIAGE", "## FINALIZE"))
        _in_order(
            triage,
            [
                "a `discuss` finding is a reviewer's proposal, not a verdict: you judge it.",
                "It is **not** a question for the user when",
                "1. the user already answered it, in the issue or in an answer of this task",
                "write the row as their choice, citing the answer, state `resolved`;",
                "2. the reviewer's evidence shows one option breaks something (a test, a run, a contract)",
                "that is a false sentence of the story, not a choice — correct it, state `resolved`;",
                f"3. it changes neither behaviour, scope nor {_CONTRACT[stem]}",
                "one of your own calls (**Your own calls.**, above)",
                "`(planner's call)` row, state `resolved`",
                "Only what is left goes to the user",
                "each is `open` until they answer",
            ],
        )
        assert "goes to the user only when the choice changes behaviour" not in triage, stem
        assert "could change it back cheaply" not in triage, stem
        in_place = collapsed(section(text, "**From round 2 on", "**The review record**"))
        assert "the row of a `discuss` finding you settled — a `(planner's call)`, or the user's choice of case 1" in (
            in_place
        ), stem
        _in_order(
            triage,
            [
                f"3. it changes neither behaviour, scope nor {_CONTRACT[stem]}",
                "Evidence that the user's own choice breaks something is neither case 1 nor case 2: it goes to the user.",
                "Only what is left goes to the user",
            ],
        )
        check = collapsed(section(text, "**The check.**", "## FINALIZE"))
        assert (
            "or while triaging it, by a `discuss` finding you settled under case 1 or 2: any other edit you made while "
            "triaging its findings does not count"
        ) in check, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_check_is_announced_and_finalize_goes_on(labels: list[str]) -> None:
    """The delta auditor's prompt announces the check, and a check run from FINALIZE
    goes on to the advisory questions instead of going back to step 2. The check follows any round, not
    only the third. It runs at the same moments, said without the next-step question."""
    for stem, text in _render(labels).items():
        check = collapsed(section(text, "**The check.**", "## FINALIZE"))
        _in_order(check, ["It is due, once a round has run", "when the last round accepted a `critical` or `redesign`"])
        assert "the cap" not in check, stem
        _in_order(check, ["its prompt announcing the check", "`## Check after round <n>`", "the unified diff"])
        _in_order(
            check,
            [
                "right after the round's correction and its `discuss` answers, before step 2",
                "in FINALIZE, before the advisory questions",
                "then go on to step 2 — or, for a check run from FINALIZE, to the advisory questions",
            ],
        )


def _roster(text: str) -> str:
    return section(text, "A review is always the whole roster", "Each returns ranked findings")


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_round_1_roster_follows_the_lane(labels: list[str]) -> None:
    """Factory plans get two reviewers, product (and unknown) plans the dev proxy too; diagnoses
    their two; the cut auditor in no round; no critic, no premise checker."""
    rendered = _render(labels)
    plan, diagnosis = _roster(rendered["sph-create-plan"]), _roster(rendered["sph-diagnose-task"])
    reviewers = set(re.findall(r"^- `(sph-[a-z-]+)`", plan, re.MULTILINE))
    expected = {"sph-plan-concrete-planner", "sph-plan-scope-guardian", "sph-plan-delta-auditor"}
    if "target:factory" not in labels:
        expected.add("sph-plan-dev-proxy")
    assert reviewers == expected
    assert set(re.findall(r"^- `(sph-[a-z-]+)`", diagnosis, re.MULTILINE)) == {
        "sph-diag-root-cause-skeptic",
        "sph-diag-fix-minimalist",
        "sph-plan-delta-auditor",
    }
    for text in rendered.values():
        assert "sph-plan-" + "critic" not in text and "sph-plan-" + "premise" not in text
        assert "in every round after round 1" in collapsed(_roster(text))
        assert "(a session that resumes), run the round without this reviewer" in collapsed(_roster(text))


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_check_needs_a_round(labels: list[str]) -> None:
    """With no review round, there is nothing to check — FINALIZE starts a round instead."""
    for stem, text in _render(labels).items():
        check = collapsed(section(text, "**The check.**", "## FINALIZE"))
        assert "once a round has run" in check, stem
        advisory = collapsed(section(text, "### Advisory questions", "### Commit and hand off"))
        _in_order(advisory, ["changed at the alignment check after a round, run the check"])


_MODE = {"sph-create-plan": "## DISCUSS", "sph-diagnose-task": "## DIAGNOSE"}


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_planner_settles_its_own_calls_at_every_moment(labels: list[str]) -> None:
    """A choice that changes neither behaviour, scope nor a contract is the planner's own
    call at every moment, never asked; TRIAGE points to that rule; the alignment check lists the calls, asks none
    of them but a durable one."""
    for stem, text in _render(labels).items():
        _in_order(text, ["**Asking the user.**", "**Your own calls.**", _MODE[stem]])
        own = collapsed(section(text, "**Your own calls.**", _MODE[stem]))
        for fragment in (
            f"changes neither behaviour, scope nor {_CONTRACT[stem]}",
            "at intake, while drafting, after a review and at FINALIZE",
            "without asking",
            "`(planner's call)`",
            "the alternative you rejected",
            "A durable decision is still asked at the alignment check",
        ):
            assert fragment in own, (stem, fragment)
        triage = collapsed(section(text, "## TRIAGE", "## FINALIZE"))
        for fragment in (
            f"changes neither behaviour, scope nor {_CONTRACT[stem]}",
            "`(planner's call)`",
            "**Your own calls.**",
        ):
            assert fragment in triage, (stem, fragment)
        ask = collapsed(section(text, "**What to ask.**", "**The question.**"))
        for fragment in (
            "The text of the first question lists each `(planner's call)` row",
            "with no question of its own",
            "No question asks a planner's call, except a durable one",
            "A reopened call has its row rewritten in place, marked as the user's choice",
        ):
            assert fragment in ask, (stem, fragment)


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_story_no_round_has_read_is_reviewed_by_itself(labels: list[str]) -> None:
    """Never reviewed, an edit that matters since its last round, or a resumed session whose story hash differs
    (or has no line): no round has read the story as it stands. Triage corrections and answers do not count."""
    for stem, text in _render(labels).items():
        read = collapsed(section(text, "**Read as it stands.**", "**The automatic steps.**"))
        mode = _MODE[stem].removeprefix("## ")
        _in_order(
            read,
            [
                "when it was never reviewed",
                f"when an edit in {mode} changed behaviour, scope or {_CONTRACT[stem]} since its last round",
                "a wording edit is not such a change",
                "nor the corrections of a round's triage, its `discuss` answers, the triage of a check or the "
                "answers of the alignment check, which the check covers",
                "in a session that resumes, when its hash differs from the record's last `story_hash:` line, or "
                "the record has none",
                "A session that did not run the last round goes by the hash alone",
            ],
        )


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_every_section_of_the_record_ends_with_the_story_hash(labels: list[str]) -> None:
    """A round, a check, the alignment answers and a skipped review each end with `story_hash: <h>`, the output
    of `git hash-object` once the section's corrections are in; a resumed session compares it."""
    for stem, text in _render(labels).items():
        hashed = collapsed(section(text, "**The story hash.**", "After the round, ask"))
        _in_order(
            hashed,
            [
                "a round, a check, the alignment answers, a skipped review",
                "ends with one line `story_hash: <h>`",
                "`git hash-object docs/stories/",
                "once that section's corrections and answers are in the story",
                "An edit that starts no round — a wording edit, FINALIZE's own edits (a follow-up's issue number) — "
                "appends a new `story_hash:` line to the record's last section",
                "A session that resumes runs the same command and compares it with the record's last "
                "`story_hash:` line",
                "the same → the story is as the record leaves it",
                "different, or no such line (a record written before the line existed)",
                "step 1 starts a round, without the delta auditor",
            ],
        )
        answers = collapsed(section(text, "**An answer that differs from the story**", "**Durable decisions.**"))
        assert "in a section that ends with its `story_hash:` line" in answers, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_the_check_no_longer_follows_an_edit(labels: list[str]) -> None:
    """An edit in DISCUSS/DIAGNOSE starts a round, which holds the delta auditor: it is not a cause of the check."""
    for stem, text in _render(labels).items():
        check = collapsed(section(text, "**The check.**", "## FINALIZE"))
        mode = _MODE[stem].removeprefix("## ")
        assert "changed since the last round or check by a `discuss` answer or an answer of the alignment check" in (
            check
        ), stem
        assert f"An edit in {mode} is not among its causes: one that matters starts a round (step 1)" in check, stem
        assert "whatever the cause" not in check, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_finalize_reviews_a_story_no_round_has_read(labels: list[str]) -> None:
    """ "Finalize" starts a round by itself. The way out, the user's explicit word, is a rule of
    `planner-issues.md` that the planners name (``SPHarness/tests/docs/test_on_demand_docs.py``)."""
    for stem, text in _render(labels).items():
        finalize = collapsed(section(text, "## FINALIZE", "### Alignment check"))
        _in_order(
            finalize,
            [
                "In this order: the review the story still needs, the alignment check",
                '"Finalize" on a story that no round has read as it stands',
                "starts REVIEW by itself, with no question",
            ],
        )
        assert "## Review skipped" not in finalize, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_a_change_of_the_users_surface_is_never_the_planners_call(labels: list[str]) -> None:
    """Not one of its own calls, with a link to the rule; not settled by the third case of a `discuss`; asked at
    the alignment check."""
    for stem, text in _render(labels).items():
        own = collapsed(section(text, "**Your own calls.**", _MODE[stem]))
        _in_order(
            own,
            [
                "A change of the user's surface — what the user is asked and how they approve or give something; "
                "where the things they open or edit are kept — is never one of your own calls",
                "ask it at the alignment check",
                '`SPHarness/docs/rules.md`, "Asking the user"',
            ],
        )
        triage = collapsed(section(text, "## TRIAGE", "**From round 2 on"))
        assert (
            f"3. it changes neither behaviour, scope nor {_CONTRACT[stem]}, nor the user's surface: it is one of"
            in (triage)
        ), stem
        ask = collapsed(section(text, "**What to ask.**", "**The question.**"))
        _in_order(ask, ["every durable decision (below)", "every change of the user's surface"])
        check = collapsed(section(text, "### Alignment check", "**What to ask.**"))
        assert (
            "The user's \"skip alignment\" skips the questions, or ends them, but for every change of the user's "
            "surface, which is still asked"
        ) in check, stem


@pytest.mark.parametrize("labels", LABEL_SETS, ids=lambda labels: "+".join(labels) or "no-labels")
def test_an_unknown_target_is_asked(labels: list[str]) -> None:
    """No `target:*` label, two, or an unknown one: a question, whose answer sets the label and removes the others;
    a failed lookup is an error."""
    plan = collapsed(_render(labels)["sph-create-plan"])
    if any(label.startswith("target:") for label in labels):
        assert "which target the task has" not in plan
        return
    nxt = plan[plan.index("### Next phase") : plan.index("### Commit and hand off")]
    _in_order(
        nxt,
        [
            "no `target:*` label",
            "two of them, or one whose value is neither",
            "ask in one question which target the task has, options `factory`",
            "and `product`",
            "The answer is the declaration: add the label it names and remove every other `target:*` label",
            "--add-label target:<the answer>",
            "--remove-label target:<each other one>",
            "A failed lookup is an error",
            "`Try again` runs `context.py` again",
        ],
    )
    assert "print the two commands" not in nxt
    assert "and wait" not in nxt
