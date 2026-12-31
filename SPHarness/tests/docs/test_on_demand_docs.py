"""The pages read on demand are reached, and what they and the prompts name exists.

A rare procedure lives in a page instead of a system prompt (``SPHarness/docs/agent-templates.md``, "What a prompt
holds"). Each such page has its row in the table of ``rules.md`` and is named by the prompt that sends to it; a path or
an option that it names exists; and every citation of a section, `` `<page>`, "<Section>" ``, leads to a heading or a
bold label of that page. What a page says is checked by reading.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Mapping
from pathlib import Path

import pytest

from SPHarness.tests.agents._rendered import agents_dir, collapsed
from SPHarness.tests.agents.test_prompts_match_code import _PATH_RE, unknown_flags

DOCS = "SPHarness/docs"
SIDE_FILES = (
    f"{DOCS}/epics.md",
    f"{DOCS}/create-epic.md",
    f"{DOCS}/planner-issues.md",
    f"{DOCS}/implement-cases.md",
    f"{DOCS}/issue-links.md",
    f"{DOCS}/led-phase.md",
    f"{DOCS}/principles-interview.md",
)
# The page that a command names, and no agent: the session that received the command follows it.
LEAD_EPIC = f"{DOCS}/lead-epic.md"
# Its other page, for a session that leads a phase.
LEADING = f"{DOCS}/leading-a-phase.md"
# How a question is explained to the user, for both of them.
EXPLAINED = f"{DOCS}/explained-cards.md"
# The page that the command of an adoption names: the session that received it follows it.
ADOPTION = f"{DOCS}/adoption.md"
# The pages for whoever changes the harness, or a session that goes wrong: the table alone sends to them.
BY_THE_TABLE = (
    f"{DOCS}/adversarial-review.md",
    f"{DOCS}/harness.md",
    f"{DOCS}/sessions.md",
    f"{DOCS}/quality-gate.md",
    f"{DOCS}/harness-tests.md",
    f"{DOCS}/harness-files.md",
)


@pytest.mark.parametrize("doc", SIDE_FILES)
def test_a_rendered_prompt_points_to_the_side_file(doc: str) -> None:
    assert any(doc in path.read_text(encoding="utf-8") for path in agents_dir().glob("*.md"))


def test_the_command_of_an_epic_points_to_its_page_and_to_where_it_starts(harness_alone: Path) -> None:
    command = collapsed((harness_alone / "SPHarness/install/commands/sph-epic.md").read_text(encoding="utf-8"))
    page = (harness_alone / LEAD_EPIC).read_text(encoding="utf-8")
    assert LEAD_EPIC in command
    for section in ("Take an epic over", "Start from a discussion"):
        assert f'"{section}"' in command and f"\n## {section}\n" in page, section


def test_the_command_of_an_adoption_points_to_its_page(harness_alone: Path) -> None:
    command = collapsed((harness_alone / "SPHarness/install/commands/sph-adopt.md").read_text(encoding="utf-8"))
    assert ADOPTION in command and '"Where the adoption stands"' in command
    page = (harness_alone / ADOPTION).read_text(encoding="utf-8")
    assert re.findall(r"^## (.+)$", page, re.MULTILINE) == [
        "Where the adoption stands",
        "How it asks",
        "The interview",
        "The decisions",
        "What it writes",
        "The pull request",
        "The finish",
        "The tasks that follow",
    ]


@pytest.mark.parametrize("doc", (*SIDE_FILES, LEAD_EPIC, LEADING, EXPLAINED, ADOPTION, *BY_THE_TABLE))
def test_the_side_file_has_its_row_in_the_table_of_the_rules(harness_alone: Path, doc: str) -> None:
    name = Path(doc).name
    assert f"\n| [{name}]({name}) | " in (harness_alone / DOCS / "rules.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("doc", (*SIDE_FILES, LEAD_EPIC, LEADING, ADOPTION))
def test_paths_and_flags_named_in_the_side_file_exist(harness_alone: Path, doc: str) -> None:
    text = (harness_alone / doc).read_text(encoding="utf-8")
    paths = [path for path in _PATH_RE.findall(text) if path.startswith("SPHarness/")]
    assert paths, "no path found: the scan is broken"
    assert not [path for path in paths if not (harness_alone / path).exists()]
    assert unknown_flags({doc: text}) == []


def test_a_phase_run_as_a_process_outwaits_the_reviewers() -> None:
    """The ceiling of the background waits of ``run_phase.py``'s processes is above the time limit of the reviewers'
    script."""
    import run_reviewers  # type: ignore[import-not-found]
    from launchers import claude_cli  # type: ignore[import-not-found]

    assert claude_cli.PHASE_WAIT_ENV == "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"
    assert claude_cli.PHASE_WAIT_MS > run_reviewers.DEADLINE_S * 1000


# --- the citations of a section ---------------------------------------------

# A page of the harness, as a path in a code span or as a link, then the quoted section, and any that " and " adds.
CITATION = re.compile(
    r"(?:`(?P<path>SPHarness/docs/[\w./-]+\.md)`|\]\((?P<link>[\w./-]+\.md)(?:#[\w-]+)?\))"
    r',? \(?(?P<sections>"[^"]+"(?: and "[^"]+")*)'
)
HEADING = re.compile(r"^#+ (.+)$", re.MULTILINE)
# The two stars of a path, `SPHarness/**/*.md`, open no label.
BOLD = re.compile(r"(?<!/)\*\*(?=[^\s*/])(.+?)\*\*", re.DOTALL)


def labels(page: str) -> list[str]:
    """The headings and the bold labels of ``page``, with no backquote."""
    return [collapsed(label).replace("`", "") for label in (*HEADING.findall(page), *BOLD.findall(page))]


def dead_citations(texts: Mapping[str, str], pages: Mapping[str, str]) -> tuple[int, list[str]]:
    """How many sections ``texts`` cite, and those that no heading nor bold label of their page starts with. ``pages``
    is every page by its path below the docs; a link counts from the directory of the page that holds it."""
    known = {name: labels(text) for name, text in pages.items()}
    count, dead = 0, []
    for name, text in texts.items():
        for match in CITATION.finditer(collapsed(text)):
            if match["path"]:
                page = match["path"].removeprefix(f"{DOCS}/")
            else:
                page = posixpath.normpath(posixpath.join(posixpath.dirname(name), match["link"]))
            for section in re.findall(r'"([^"]+)"', match["sections"]):
                count += 1
                if not any(label.startswith(section.replace("`", "")) for label in known.get(page, [])):
                    dead.append(f'{name}: {page}, "{section}"')
    return count, dead


def test_every_section_that_is_cited_exists(harness_alone: Path) -> None:
    """The templates are read as they are written: each lane's branch is there."""

    def read(place: str, names: str) -> dict[str, str]:
        base = harness_alone / place
        return {path.relative_to(base).as_posix(): path.read_text(encoding="utf-8") for path in base.rglob(names)}

    pages = read(DOCS, "*.md")
    in_pages, dead_in_pages = dead_citations(pages, pages)
    in_agents, dead_in_agents = dead_citations(read("SPHarness/scripts/agent_templates", "*.j2"), pages)
    assert in_pages and in_agents, "no citation found: the scan is broken"
    _, dead_in_commands = dead_citations(read("SPHarness/install/commands", "*.md"), pages)
    assert [*dead_in_pages, *dead_in_agents, *dead_in_commands] == []


SAMPLE_PAGES = {
    "boats.md": "# Boats\n\n## The `sail` and the mast\n\n**A long\nvoyage.** It starts.\n",
    "deep/ports.md": "# Ports\n\nThe files `ports/**/*.md`.\n\n### Docks\n\n**The pier.** Long.\n",
}


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("an-agent", 'read `SPHarness/docs/boats.md`, "The sail\nand the mast"'),
        ("an-agent", 'read `SPHarness/docs/boats.md` "The `sail`"'),
        ("a-page.md", '[boats.md](boats.md), "A long voyage" and "Boats"'),
        ("a-page.md", '[ports](deep/ports.md#docks) "Docks" and "The pier"'),
        ("a-page.md", '[boats.md](boats.md) ("Boats")'),
        ("deep/ports.md", '[boats.md](../boats.md), "The sail"'),
        ("an-agent", '`docs/project/rules.md`, "A section of the project"'),
    ],
)
def test_a_citation_that_leads_somewhere_passes(name: str, text: str) -> None:
    assert dead_citations({name: text}, SAMPLE_PAGES)[1] == []


@pytest.mark.parametrize(
    ("text", "dead"),
    [
        ('read `SPHarness/docs/boats.md`, "The rudder"', 'x: boats.md, "The rudder"'),
        ('[boats.md](boats.md), "Boats" and "The rudder"', 'x: boats.md, "The rudder"'),
        ('[boats.md](boats.md), "Docks"', 'x: boats.md, "Docks"'),
        ('[gone.md](gone.md), "Boats"', 'x: gone.md, "Boats"'),
    ],
)
def test_a_citation_of_a_section_that_does_not_exist_is_named(text: str, dead: str) -> None:
    assert dead_citations({"x": text}, SAMPLE_PAGES)[1] == [dead]
