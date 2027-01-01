"""Every phase that has reviewers starts them by one command, ``run_reviewers.py``, and none itself.

The way to run them is one macro, ``run_reviewers()``, rendered in the planners and, for a whole round, in the
implement agents' review loop; ``create-epic.md`` points to it by its title.
"""

from __future__ import annotations

import re

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests.agents._rendered import agents_dir, holders, section

PLANNERS = ("sph-create-plan", "sph-diagnose-task")
IMPLEMENT_AGENTS = ("sph-implement-task", "sph-implement-setup-task")
TITLE = "**Running reviewers.**"
COMMAND = "SPHarness/sph SPHarness/scripts/run_reviewers.py --issue <N>"
PROMPTS = ".sph/review/SMP-<N>/prompts/"


def _raw(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def test_a_planner_runs_the_reviewers_it_names_and_an_implementer_a_round() -> None:
    """No other agent runs one, and each waits for the command with the tool's own option."""
    assert set(holders("SPHarness/scripts/run_reviewers.py")) == {*PLANNERS, *IMPLEMENT_AGENTS}
    assert set(holders(f"{COMMAND} --run <agent> <its prompt file>")) == set(PLANNERS)
    assert set(holders(f"{COMMAND} --round\n")) == set(IMPLEMENT_AGENTS)
    for stem in (*PLANNERS, *IMPLEMENT_AGENTS):
        [start] = re.finditer(rf"^{re.escape(TITLE)}", _raw(stem), re.MULTILINE)
        before = _raw(stem)[start.start() :].split(COMMAND)[0]
        assert "`run_in_background`" in before, stem


def test_the_planner_of_a_feature_alone_writes_a_prompt() -> None:
    """That of the reviewer of a cut, which is in no round; the scripts write the others."""
    assert set(holders(PROMPTS)) == {"sph-create-plan"}
    assert PROMPTS in section(_raw("sph-create-plan"), "# sph-create-plan", "## Start")
    assert f"{PROMPTS}sph-plan-cut-auditor.md" in _raw("sph-create-plan")


def test_the_implementers_leave_the_steps_of_a_round_to_the_script() -> None:
    for command in ("start-round", "consolidate", "add"):
        assert not set(holders(f"review_ledger.py {command}")) & set(IMPLEMENT_AGENTS), command


def test_the_check_of_a_cut_names_the_block_of_the_planners() -> None:
    assert TITLE in (HARNESS_DOCS / "create-epic.md").read_text(encoding="utf-8")
