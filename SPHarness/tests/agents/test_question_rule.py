"""A question is written for the user, says what its IDs are, and is explained on request.

The rules live in the ``ask_format()`` macro, which the two planners and the two implement agents render, and no other
agent. Which agents hold them is tested, by their titles; what they say is checked by reading.
"""

from __future__ import annotations

import pytest

from SPHarness.tests.agents._rendered import agents_dir, section

ASKING_AGENTS = {"sph-create-plan", "sph-diagnose-task", "sph-implement-task", "sph-implement-setup-task"}


def _holders(text: str) -> set[str]:
    return {path.stem for path in agents_dir().glob("*.md") if text in path.read_text(encoding="utf-8")}


@pytest.mark.parametrize(
    "title", ["**decision format**", "**Step back.**", "**Not clear?**", "**IDs.**", "`SPHarness/docs/explaining.md`"]
)
def test_the_agents_that_ask_hold_the_rules_of_a_question(title: str) -> None:
    """Each rule by its title, and the page that explains a question."""
    assert _holders(title) == ASKING_AGENTS


def test_the_product_agents_may_write_an_explanation() -> None:
    """``.sph/explain/`` is in what a planner may write, and in the edit scope of the product implement agent; the
    factory's own places hold ``.sph/``."""
    for stem, start, end in (
        ("sph-create-plan", "# sph-create-plan", "## Start"),
        ("sph-diagnose-task", "# sph-diagnose-task", "## Start"),
        ("sph-implement-task", "**Edit scope.**", "**Docs.**"),
    ):
        text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
        assert "`.sph/explain/`" in section(text, start, end), stem
