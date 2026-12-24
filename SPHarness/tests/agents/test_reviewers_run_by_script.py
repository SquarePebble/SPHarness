"""Every phase that has reviewers asks ``run_reviewers.py`` first: it runs them, or leaves them to be spawned.

The way to run them is one macro, ``run_reviewers()``, rendered in the
planners and in the implement agents' review loop; ``epics.md`` points to it.
"""

from __future__ import annotations

import re

import pytest

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, section

import render_agents  # type: ignore[import-not-found]  # isort: skip

PLANNERS = ("sph-create-plan", "sph-diagnose-task")
IMPLEMENT_AGENTS = ("sph-implement-task", "sph-implement-setup-task")
HEADING = "**Running reviewers.**"
PROMPTS = ".sph/review/SMP-<N>/prompts/"
VERIFIER = "sph-review-finding-verifier"


def _raw(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def _block(stem: str) -> str:
    """How to run reviewers, from its heading at the start of a line to the end of its last point."""
    raw = _raw(stem)
    start = re.search(rf"^{re.escape(HEADING)}", raw, re.MULTILINE)
    assert start, stem
    return collapsed(raw[start.start() : raw.index("\n\n", raw.index("\n6. ", start.start()))])


@pytest.mark.parametrize("stem", (*PLANNERS, *IMPLEMENT_AGENTS))
def test_the_phase_asks_the_script_who_runs_its_reviewers(stem: str) -> None:
    """The prompt files, the script in the background, the message, the sub-agents or the reports, a failed reviewer,
    exit 2."""
    block = _block(stem)
    in_order(
        block,
        [
            f"`{PROMPTS}<agent>.md`",
            "`run_in_background`",
            "never a shell `&` nor `nohup`",
            "python SPHarness/scripts/run_reviewers.py --issue <N> --run <agent> <its prompt file>",
            "`message`",
            "ask nothing about it",
            "`spawn` lists the reviewers that you start",
            "in one message, as parallel `Agent` calls",
            "Your whole prompt is in the file <its prompt file>: read it first",
            "`runs` lists those that the script ran",
            "`report_file`",
            "`ok: false`",
            "When both are empty, the account of this phase, led by another session, reached its limit and nothing was "
            "started: end the turn on a question to that session",
            "end your turn (**Waiting for the user.**, point 3)",
            "is run once more, alone, from point 2",
            "When a usage limit stopped a sub-agent, add `--limit-reached` to the command",
            "in a led phase starts nothing (point 3)",
            "once that session has answered, run the command again without `--limit-reached`",
            "ask the user whether to go on without it",
            "Exit 2",
            "point 4",
            "show its `detail`",
            "`Try again`",
            "`Stop here`",
        ],
    )
    assert len(re.findall(rf"^{re.escape(HEADING)}", _raw(stem), re.MULTILINE)) == 1


def test_no_other_agent_runs_reviewers() -> None:
    for stem in sorted(render_agents.ORCHESTRATORS | render_agents.SUBAGENTS):
        assert ("run_reviewers.py" in _raw(stem)) is (stem in (*PLANNERS, *IMPLEMENT_AGENTS)), stem


@pytest.mark.parametrize("stem", (*PLANNERS, *IMPLEMENT_AGENTS))
def test_no_reviewer_is_spawned_without_the_script(stem: str) -> None:
    """Outside the block that asks the script, the one agent spawned is the finish."""
    body = _raw(stem).split("\n---\n", 1)[1]
    for paragraph in re.split(r"\n\n|\n- ", body):
        text = collapsed(paragraph)
        if re.search(r"\b[Ss]pawn", text) and "`spawn` lists the reviewers that you start" not in text:
            assert "sph-finish-task" in text or "the sub-agent again" in text, (stem, text)


@pytest.mark.parametrize("stem", PLANNERS)
def test_the_planner_runs_a_round_in_one_call_and_the_check_alone(stem: str) -> None:
    raw = _raw(stem)
    review = collapsed(section(raw, "## REVIEW", "## TRIAGE"))
    assert "in **one call** of the script" in review
    assert HEADING in review
    check = collapsed(section(raw, "**The check.**", "## FINALIZE"))
    assert "Run `sph-plan-delta-auditor` alone (**Running reviewers.**, in REVIEW)" in check


@pytest.mark.parametrize("stem", (*PLANNERS, "sph-implement-task"))
def test_the_phase_may_write_the_prompt_files(stem: str) -> None:
    """The factory implement agent already may: its paths hold ``.sph/``."""
    raw = _raw(stem)
    where = raw.index("You write no") if stem in PLANNERS else raw.index("**Edit scope.**")
    assert PROMPTS in collapsed(raw[where : raw.index("\n\n", where)])


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_the_review_loop_gives_the_verifier_the_reports(stem: str) -> None:
    """Reviewers and verifier the same way; an answer ``add`` refuses is asked for again, once."""
    review = collapsed(section(_raw(stem), "#### Action `review`", "#### Action `triage`"))
    in_order(
        review,
        [
            "exactly the agents of `roster`, in one call",
            "`brief` as its whole prompt",
            f"Run `{VERIFIER}` alone",
            "`verifier_input` folder",
            "the report of each reviewer of the round",
            "its `report_file`, or a sub-agent's raw output, verbatim",
            "run it once more",
            "lists findings in `dropped`, consolidate again with them in the list",
            "your first prompt, its earlier answer and the error of `add`",
            "`add --issue <N> --fallback`",
        ],
    )


def test_the_verifier_reads_the_reports_its_prompt_gives() -> None:
    raw = _raw(VERIFIER)
    given = collapsed(section(raw, "## Input", "## What to do"))
    assert "gives each reviewer's report" in given
    assert "its text, or the file that holds it" in given
    assert "never its subfolders" in given
    assert "Never empty `dropped` to make it accepted" in collapsed(raw[raw.index("## Output") :])
    assert "each reviewer's report, which your prompt gives or names" in collapsed(
        section(raw, "6. **Dropped findings.**", "7. ")
    )


def test_the_check_of_a_cut_runs_the_same_way() -> None:
    """``epics.md``, "A task that proves too large", sends to the block in the prompt of the planner that reads it."""
    text = (HARNESS_DOCS / "epics.md").read_text(encoding="utf-8")
    check = collapsed(section(text, "2. **Have it checked**", "3. "))
    assert f"run `sph-plan-cut-auditor` once, alone, as {HEADING} in your own prompt says" in check
    assert "pawn" not in check
