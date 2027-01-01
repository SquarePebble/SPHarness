"""A phase never waits for the user without a question, nor asks what has one answer.

The rule is one macro, ``waiting_rule()``, rendered in every orchestrator that
talks to the user and in no sub-agent. Which agents hold it is tested, by its title and by the labels of its two
options; what it says is checked by reading.
"""

from __future__ import annotations

import re

import pytest

from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, section
from SPHarness.tests.test_verify import GAVE_UP

import render_agents  # type: ignore[import-not-found]  # isort: skip

# At the start of a line: the prompts also name the rule by its title.
TITLE = re.compile(r"^\*\*Waiting for the user\.\*\*", re.MULTILINE)
# The two labels are the same wherever an error is put to the user.
ERROR_OPTIONS = ("`Try again`", "`Stop here`")
# Two or more double-quoted words joined by ` · `: a menu of words to type back.
_MENU = re.compile(r'"[^"\n]+"\s*·\s*"[^"\n]+"')


def _raw(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


def test_every_orchestrator_holds_the_rule_and_no_sub_agent_does() -> None:
    """Once, with the labels of the two options of an error. Every orchestrator talks to the user."""
    assert len(render_agents.ORCHESTRATORS) == 8
    for stem in sorted(render_agents.ORCHESTRATORS):
        [start] = TITLE.finditer(_raw(stem))
        rule = _raw(stem)[start.start() :]
        assert all(option in rule[: rule.index("\n\n", rule.index("\n4. "))] for option in ERROR_OPTIONS), stem
    for stem in sorted(render_agents.SUBAGENTS):
        assert "Waiting for the user" not in collapsed(_raw(stem)), stem


@pytest.mark.parametrize("stem", sorted(render_agents.ORCHESTRATORS | render_agents.SUBAGENTS))
def test_no_agent_asks_through_a_menu_of_words(stem: str) -> None:
    """No `next:` menu line, no double-quoted words joined by ` · `."""
    for line in _raw(stem).splitlines():
        assert not line.lstrip().startswith("next:"), (stem, line)
        assert not _MENU.search(line), (stem, line)


@pytest.mark.parametrize("stem", ["sph-implement-task", "sph-implement-setup-task"])
def test_the_implementer_knows_a_gate_that_gave_up_waiting(stem: str) -> None:
    """By the lines of ``verify.py`` (``SPHarness/tests/test_verify.py``)."""
    gate = collapsed(section(_raw(stem), "### 3. Quality gate", "### 4."))
    in_order(gate, ["`[verify] gave up waiting for the lock`", f"`{GAVE_UP}`"])


def test_the_release_shows_its_dry_run_asks_releases_what_was_approved_then_watches_its_publication() -> None:
    steps = collapsed(_raw("sph-release"))
    in_order(
        steps,
        [
            "`SPHarness/sph SPHarness/scripts/release.py --dry-run`",
            "`Release <tag>`",
            "`Don't release`",
            "`SPHarness/sph SPHarness/scripts/release.py --tag <tag> --head <head>`",
            "`SPHarness/sph SPHarness/scripts/release.py --state <tag>`",
            "`SPHarness/sph SPHarness/scripts/release.py --wait <tag>`",
        ],
    )


def test_the_release_agent_knows_each_answer_on_the_publication() -> None:
    """The values and the lists of ``release.py --wait`` (``SPHarness/tests/test_release.py``)."""
    last = section(_raw("sph-release"), "5. ", "## ")
    for value in ("passed", "skipped", "failed", "none", "not started", "pending", "unavailable"):
        assert f"`{value}`" in last, value
    for name in ("workflow", "expected", "without_run", "unread"):
        assert f"`{name}`" in last, name
