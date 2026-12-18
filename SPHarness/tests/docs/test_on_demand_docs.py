"""The on-demand docs a prompt points to name scripts and flags that exist, and hold the rules that left a prompt.

A rare procedure lives in a side file instead of a system prompt. It keeps
the cross-checks the prompts have (``SPHarness/tests/agents/test_prompts_match_code.py``):
a path of the harness or a CLI flag named there exists, and a prompt still
points to the file. A rule that moved from a prompt to a page is still
reached: the page holds it, and the prompt names the page and its section
with the case that calls for it (``SPHarness/docs/agent-templates.md``,
"What a prompt holds").
"""

from __future__ import annotations

from pathlib import Path

import pytest

from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, section
from SPHarness.tests.agents.test_planner_variants import _MODE
from SPHarness.tests.agents.test_principles import _render as render_agents_for
from SPHarness.tests.agents.test_prompts_match_code import _PATH_RE, unknown_flags
from SPHarness.tests.test_render_agents import _EVERY_LANE_LABELS

SIDE_FILES = ("SPHarness/docs/split.md", "SPHarness/docs/planner-issues.md")


@pytest.mark.parametrize("doc", SIDE_FILES)
def test_a_rendered_prompt_points_to_the_side_file(doc: str) -> None:
    assert any(doc in path.read_text(encoding="utf-8") for path in agents_dir().glob("*.md"))


@pytest.mark.parametrize("doc", SIDE_FILES)
def test_paths_and_flags_named_in_the_side_file_exist(harness_alone: Path, doc: str) -> None:
    text = (harness_alone / doc).read_text(encoding="utf-8")
    paths = [path for path in _PATH_RE.findall(text) if path.startswith("SPHarness/")]
    assert paths, "no path found: the scan is broken"
    assert not [path for path in paths if not (harness_alone / path).exists()]
    assert unknown_flags({doc: text}) == []


SOURCES_OF_TRUTH = '`SPHarness/docs/rules.md`, "Sources of truth"'
# Each rule that left the planners: the page, its section, the case that names them in the prompt, and the rule's
# steps, in their order in the section.
MOVED = [
    (
        "SPHarness/docs/planner-issues.md",
        "Finalize before a review",
        "When the user says explicitly, in any words, to finalize without a review, read",
        (
            "The one way out is the user's explicit word, in any words, to finalize without a review",
            "a row of the story's `Decisions` saying that the user skipped the review",
            "a section `## Review skipped` in the review record, ending with its `story_hash:` line",
            "go on to the alignment check",
        ),
    ),
]


@pytest.mark.parametrize(("doc", "heading", "steps"), [(doc, heading, steps) for doc, heading, _, steps in MOVED])
def test_the_page_holds_the_rule_that_left_the_planners(
    harness_alone: Path, doc: str, heading: str, steps: tuple[str, ...]
) -> None:
    text = (harness_alone / doc).read_text(encoding="utf-8")
    rule = collapsed(text[text.index(f"\n## {heading}\n") :].split("\n## ", 2)[1])
    in_order(rule, list(steps))


@pytest.mark.parametrize(
    "labels",
    [None, *_EVERY_LANE_LABELS],
    ids=lambda labels: "unbound" if labels is None else "+".join(labels) or "no-labels",
)
def test_each_planner_names_the_page_with_its_case(tmp_path: Path, labels: list[str] | None) -> None:
    """In every lane: the case, then the page and its section; the principle's rule is linked where it is applied."""
    agents = render_agents_for(tmp_path, labels)
    for stem, mode in _MODE.items():
        text = collapsed(agents[stem])
        for doc, heading, case, _ in MOVED:
            assert f'{case} `{doc}`, "{heading}"' in text, (stem, doc)
        calls = collapsed(section(agents[stem], "**Your own calls.**", mode))
        assert SOURCES_OF_TRUTH in calls, stem
        triage = text[text.index("None of this settles a `Principle:` finding") :]
        assert SOURCES_OF_TRUTH in triage[: triage.index("**From round 2 on")], stem
