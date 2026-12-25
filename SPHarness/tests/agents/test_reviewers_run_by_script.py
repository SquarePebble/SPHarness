"""Every phase that has reviewers starts them by one command, ``run_reviewers.py``, and none itself.

The way to run them is one macro, ``run_reviewers()``, rendered in the
planners and, for a whole round, in the implement agents' review loop;
``epics.md`` points to it. The helper that the script runs starts them.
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
HELPER = "sph-review-runner"
# What every answer of the command has in common, for both forms of it.
LIMIT = (
    "`limit` is true",
    "end the turn on a question to that session",
    "else ask the user",
)
FAILS = ("Exit 2", "point 4", "show its `detail`", "`Try again`", "`Stop here`")


def _raw(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def _block(stem: str) -> str:
    """How to run reviewers, from its heading at the start of a line to the end of its last point."""
    raw = _raw(stem)
    assert len(re.findall(rf"^{re.escape(HEADING)}", raw, re.MULTILINE)) == 1, stem
    start = re.search(rf"^{re.escape(HEADING)}", raw, re.MULTILINE)
    assert start, stem
    return collapsed(raw[start.start() : raw.index("\n\n", raw.index("\n5. ", start.start()))])


@pytest.mark.parametrize("stem", PLANNERS)
def test_a_planner_runs_its_reviewers_by_one_command(stem: str) -> None:
    """The prompt files, the command in the background, the reports, a failed reviewer, exit 2."""
    in_order(
        _block(stem),
        [
            "You start no reviewer yourself",
            f"`{PROMPTS}<agent>.md`",
            "`run_in_background`",
            "never a shell `&` nor `nohup`",
            "python SPHarness/scripts/run_reviewers.py --issue <N> --run <agent> <its prompt file>",
            "end your turn (**Waiting for the user.**, point 3)",
            "`message`",
            "ask nothing about it",
            "`denied`",
            "read, in one message, the `report_file` of each of `runs`, and no other file of that folder",
            "`ok: false` gave no report after two tries",
            *LIMIT,
            "run from point 2 those that gave no report, alone",
            "to go on without it",
            *FAILS,
        ],
    )


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_an_implement_agent_runs_a_round_by_one_command(stem: str) -> None:
    """The command in the background, what its answer tells the user, a round recorded, one left open, exit 2."""
    in_order(
        _block(stem),
        [
            "You start no reviewer yourself",
            "`run_in_background`",
            "never a shell `&` nor `nohup`",
            "python SPHarness/scripts/run_reviewers.py --issue <N> --round",
            "change nothing in the worktree",
            "end your turn (**Waiting for the user.**, point 3)",
            *("`message`", "`reason`", "`discarded`", "`missing`", "`denied`", "`fallback`"),
            "Exit 0: the round is recorded",
            "Exit 1: it is not",
            "it starts only the reviewers that gave no report",
            *LIMIT,
            "`failed`",
            "`--without <agent>`",
            *FAILS,
        ],
    )


def test_no_other_agent_runs_reviewers() -> None:
    command = "python SPHarness/scripts/run_reviewers.py"
    for stem in sorted(render_agents.ORCHESTRATORS | render_agents.SUBAGENTS):
        assert (command in _raw(stem)) is (stem in (*PLANNERS, *IMPLEMENT_AGENTS)), stem


@pytest.mark.parametrize("stem", (*PLANNERS, *IMPLEMENT_AGENTS))
def test_the_one_agent_that_a_phase_spawns_is_the_finish(stem: str) -> None:
    body = _raw(stem).split("\n---\n", 1)[1]
    for paragraph in re.split(r"\n\n|\n- ", body):
        text = collapsed(paragraph)
        if re.search(r"\b[Ss]pawn|`Agent` call", text):
            assert "sph-finish-task" in text or "the sub-agent again" in text, (stem, text)


def test_the_helper_starts_every_reviewer_in_one_message() -> None:
    raw = collapsed(_raw(HELPER))
    for told in (
        "**in one message**, as parallel `Agent` calls",
        "Your whole prompt is in the file <its prompt file>: read it first, then do what it asks.",
        "is started once more, alone, with the same prompt",
        "**When the prompt says not to merge**",
    ):
        assert told in raw, told


@pytest.mark.parametrize("stem", PLANNERS)
def test_the_planner_runs_a_round_in_one_call_and_the_check_alone(stem: str) -> None:
    raw = _raw(stem)
    review = collapsed(section(raw, "## REVIEW", "## TRIAGE"))
    assert "in **one call** of the command" in review
    assert HEADING in review
    check = collapsed(section(raw, "**The check.**", "## FINALIZE"))
    assert "Run `sph-plan-delta-auditor` alone (**Running reviewers.**, in REVIEW)" in check


@pytest.mark.parametrize("stem", PLANNERS)
def test_a_planner_may_write_the_prompt_files(stem: str) -> None:
    """An implement agent writes none: the ledger does."""
    raw = _raw(stem)
    where = raw.index("You write no")
    assert PROMPTS in collapsed(raw[where : raw.index("\n\n", where)])
    assert not any(PROMPTS in _raw(agent) for agent in IMPLEMENT_AGENTS)


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_the_loop_goes_from_one_answer_to_the_next(stem: str) -> None:
    """``next-round`` is run once, to enter; then each action ends on a command whose answer holds ``next``."""
    raw = _raw(stem)
    loop = collapsed(raw[raw.index("**The loop.**") :])
    assert "do that one, without running `next-round` again" in loop
    triage = collapsed(section(raw, "#### Action `triage`", "#### Action `fix-then-review`"))
    in_order(triage, ["When `user` is empty, the round is closed: do `next`", "close-round --issue <N>"])
    fix = collapsed(section(raw, "#### Action `fix-then-review`", "#### Action `ask-user`"))
    assert "then do the action `review`" in fix and "`--fixed-no-commit`" in fix
    assert "A `decision` that is not null is the option already chosen for that finding" in fix
    for done_by_the_script in ("review_ledger.py start-round", "review_ledger.py consolidate", "review_ledger.py add"):
        assert done_by_the_script not in loop


def test_the_verifier_reads_the_reports_its_prompt_names() -> None:
    raw = _raw(VERIFIER)
    given = collapsed(section(raw, "## Input", "## What to do"))
    assert "names a folder and the file of each reviewer's report" in given
    assert "never its subfolders" in given
    assert "a key of `diffs`" in given
    assert "Never empty `dropped` to make it accepted" in collapsed(raw[raw.index("## Output") :])
    assert "each reviewer's report, whose file your prompt names" in collapsed(
        section(raw, "6. **Dropped findings.**", "7. ")
    )


def test_the_check_of_a_cut_runs_the_same_way() -> None:
    """``epics.md``, "A task that proves too large", sends to the block in the prompt of the planner that reads it."""
    text = (HARNESS_DOCS / "epics.md").read_text(encoding="utf-8")
    check = collapsed(section(text, "2. **Have it checked**", "3. "))
    assert f"run `sph-plan-cut-auditor` once, alone, as {HEADING} in your own prompt says" in check
    assert "pawn" not in check
