"""Every phase that has reviewers starts them by one command, ``run_reviewers.py``, and none itself.

The way to run them is one macro, ``run_reviewers()``, rendered in the planners and, for a whole round, in the
implement agents' review loop; ``epics.md`` points to it by its title.
"""

from __future__ import annotations

import re

import pytest

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests.agents._rendered import agents_dir, section

PLANNERS = ("sph-create-plan", "sph-diagnose-task")
IMPLEMENT_AGENTS = ("sph-implement-task", "sph-implement-setup-task")
TITLE = "**Running reviewers.**"
COMMAND = "python SPHarness/scripts/run_reviewers.py --issue <N>"
PROMPTS = ".sph/review/SMP-<N>/prompts/"


def _raw(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def _holders(text: str) -> set[str]:
    return {path.stem for path in agents_dir().glob("*.md") if text in path.read_text(encoding="utf-8")}


def test_a_planner_runs_the_reviewers_it_names_and_an_implementer_a_round() -> None:
    """No other agent runs one, and each waits for the command with the tool's own option."""
    assert _holders("SPHarness/scripts/run_reviewers.py") == {*PLANNERS, *IMPLEMENT_AGENTS}
    assert _holders(f"{COMMAND} --run <agent> <its prompt file>") == set(PLANNERS)
    assert _holders(f"{COMMAND} --round\n") == set(IMPLEMENT_AGENTS)
    for stem in (*PLANNERS, *IMPLEMENT_AGENTS):
        [start] = re.finditer(rf"^{re.escape(TITLE)}", _raw(stem), re.MULTILINE)
        before = _raw(stem)[start.start() :].split(COMMAND)[0]
        assert "`run_in_background`" in before, stem


@pytest.mark.parametrize("stem", PLANNERS)
def test_a_planner_may_write_the_prompt_files(stem: str) -> None:
    """An implement agent writes none: the ledger does."""
    assert PROMPTS in section(_raw(stem), f"# {stem}", "## Start")
    assert not any(PROMPTS in _raw(agent) for agent in IMPLEMENT_AGENTS)


def test_the_implementers_leave_the_steps_of_a_round_to_the_script() -> None:
    for command in ("start-round", "consolidate", "add"):
        assert not _holders(f"review_ledger.py {command}") & set(IMPLEMENT_AGENTS), command


def test_the_check_of_a_cut_names_the_block_of_the_planners() -> None:
    assert TITLE in (HARNESS_DOCS / "epics.md").read_text(encoding="utf-8")
