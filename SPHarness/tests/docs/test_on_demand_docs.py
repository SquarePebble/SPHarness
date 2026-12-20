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

import re
from pathlib import Path

import pytest

from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, section
from SPHarness.tests.agents.test_planner_variants import _MODE
from SPHarness.tests.agents.test_principles import _render as render_agents_for
from SPHarness.tests.agents.test_prompts_match_code import _PATH_RE, unknown_flags
from SPHarness.tests.test_render_agents import _EVERY_LANE_LABELS

SIDE_FILES = (
    "SPHarness/docs/split.md",
    "SPHarness/docs/epics.md",
    "SPHarness/docs/planner-issues.md",
    "SPHarness/docs/implement-cases.md",
    "SPHarness/docs/issue-links.md",
    "SPHarness/docs/led-phase.md",
)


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


@pytest.mark.parametrize(
    "labels",
    [None, *_EVERY_LANE_LABELS],
    ids=lambda labels: "unbound" if labels is None else "+".join(labels) or "no-labels",
)
def test_each_planner_names_the_page_with_its_case(labels: list[str] | None) -> None:
    """In every lane: the case, then the page and its section; the principle's rule is linked where it is applied."""
    agents = render_agents_for(labels)
    for stem, mode in _MODE.items():
        text = collapsed(agents[stem])
        for doc, heading, case, _ in MOVED:
            assert f'{case} `{doc}`, "{heading}"' in text, (stem, doc)
        calls = collapsed(section(agents[stem], "**Your own calls.**", mode))
        assert SOURCES_OF_TRUTH in calls, stem
        triage = text[text.index("None of this settles a `Principle:` finding") :]
        assert SOURCES_OF_TRUTH in triage[: triage.index("**From round 2 on")], stem


IMPLEMENT_CASES = "SPHarness/docs/implement-cases.md"
IMPLEMENTERS = ("sph-implement-task", "sph-implement-setup-task")
# Each rule that left the implement agents: its section, the case that names it in the prompt, the agents that name
# it, the rule's steps in their order in the section, and a fragment of the moved passage that no prompt holds.
MOVED_FROM_IMPLEMENT = [
    (
        "Offering the follow-ups",
        "When it lists `candidates` or `malformed` lines, read",
        IMPLEMENTERS,
        (
            "lists `candidates` or `malformed` lines",
            "**Sort the `candidates`.**",
            "A `user-follow-up` candidate is recommended for filing",
            "**Show the drafts, then ask once.**",
            "the `malformed` lines, for information",
            "**Record every candidate** as the user answered",
            "review_ledger.py followup --issue <N> --keys <K1,K2> --title",
            "--drop '<reason>'",
            "A filing that fails records nothing",
        ),
        "**Sort the `candidates`.**",
    ),
    (
        "Changing a settled finding",
        "When the user changes a finding listed as settled, until the merge, read",
        IMPLEMENTERS,
        (
            "until the merge, the loop closed or not",
            "`set`, as for an answer of the action `triage`",
            "make the change, or undo the fix, and commit it like a review fix",
            "`close-round`",
            "`next-round` and its action, down to the same offer to finish",
            "While a round is being reviewed, first finish recording it (`add`)",
        ),
        "make the change, or undo the fix",
    ),
    (
        "A finish that is blocked or asks",
        "When the `status` is `blocked` or `question`, read",
        (*IMPLEMENTERS, "sph-diagnose-task"),
        (
            "- **`blocked`** — nothing was merged or removed",
            "fix it in this session",
            "as a review fix is fixed: a failing test first when code changes, the gate, a commit, a push",
            'Then ask "Finish the task?" again',
            "- **`question`** — ask the user `question`, with the `answers` as the options",
            "spawn the sub-agent again with the `run` command of the answer chosen as `<command>`",
            "a `null` command means stop and leave everything as it is",
        ),
        "nothing was merged or removed",
    ),
]


def test_the_implement_page_opens_on_what_it_holds_and_the_rules_list_it(harness_alone: Path) -> None:
    text = collapsed((harness_alone / IMPLEMENT_CASES).read_text(encoding="utf-8"))
    opening = text[: text.index("## ")]
    in_order(
        opening,
        [
            "`sph-implement-task` and `sph-implement-setup-task`",
            "`sph-diagnose-task` and `sph-update-harness` for their finish",
        ],
    )
    rules = (harness_alone / "SPHarness/docs/rules.md").read_text(encoding="utf-8")
    assert (
        "| [implement-cases.md](implement-cases.md) | an implement session offers follow-ups, changes a settled "
        "finding, or a finish answers `blocked` or `question` |"
    ) in rules


ISSUE_LINKS = "SPHarness/docs/issue-links.md"
# The rule that left setup: its section, the case that names it in the prompt, its steps in their order in the
# section, and fragments of the moved passage that the prompt no longer holds.
MOVED_FROM_SETUP = (
    "A setup stopped by a blocker",
    "- **Exit 3 with `answers`**: a stop on a blocker, not a failure; read",
    (
        "When `setup_task.py` exits 3 with `answers`",
        "a stop for the user's decision, not a failure",
        "prints `message` as it is",
        "asks one question whose options are the `answers`, their labels as written",
        "More than 4 answers",
        '"reopen a blocker first", followed by a question that names them',
        "runs the `run` of the answer chosen, with no second confirmation",
        "`null` stops",
        "after `set it up anyway` (a timeout of 300000 ms), reads its result as setup's step 4 says",
        "After a reopen, it goes to setup's step 1 with `--issue <M>`",
        "with no question before it",
    ),
    ("More than 4 answers", "reopen a blocker first"),
)


@pytest.mark.parametrize(
    ("doc", "heading", "steps"),
    [
        *((doc, heading, steps) for doc, heading, _, steps in MOVED),
        *((IMPLEMENT_CASES, heading, steps) for heading, _, _, steps, _ in MOVED_FROM_IMPLEMENT),
        (ISSUE_LINKS, MOVED_FROM_SETUP[0], MOVED_FROM_SETUP[2]),
    ],
)
def test_the_page_holds_the_rule_that_left_a_prompt(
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
def test_each_implement_agent_names_the_page_with_its_case(labels: list[str] | None) -> None:
    """In every lane: the case, then the page and its section; the moved passage is gone from every prompt."""
    agents = render_agents_for(labels)
    for heading, case, stems, _, gone in MOVED_FROM_IMPLEMENT:
        for stem in stems:
            text = collapsed(agents[stem])
            assert f'{case} `{IMPLEMENT_CASES}`, "{heading}"' in text, (stem, heading)
            assert gone not in text, (stem, heading)


def test_the_split_page_files_a_split_changed_only_by_the_users_answers(harness_alone: Path) -> None:
    """The exception to the question at FINALIZE, with its limits."""
    text = collapsed((harness_alone / "SPHarness/docs/split.md").read_text(encoding="utf-8"))
    review = text[text.index("## 3. Review") : text.index("## 4. File")]
    in_order(
        review,
        [
            "run one more before filing it?",
            "when the section changed only by lines that record the user's own answers",
            "the pick of `Follow-ups handed over:`, a line or a row that writes an alignment or `discuss` answer down",
            "this session wrote them since the last review and holds the text that review read",
            "the split is filed without the question, and the planner says so",
            "A session that resumes, which cannot see what changed, asks as before",
            "so does a brief whose scope changed to carry an answer",
        ],
    )


def test_the_issue_links_page_and_the_rules_name_the_setups_stop(harness_alone: Path) -> None:
    """The page's opening and its bullet on the stop lead to the section; the on-demand table names the case."""
    text = collapsed((harness_alone / ISSUE_LINKS).read_text(encoding="utf-8"))
    assert "or when a setup stops on a blocker" in text[: text.index("## ")]
    choosing = text[text.index("## Choosing what to start") : text.index(f"## {MOVED_FROM_SETUP[0]}")]
    assert f'the setup agent asks them as "{MOVED_FROM_SETUP[0]}" says' in choosing
    rules = (harness_alone / "SPHarness/docs/rules.md").read_text(encoding="utf-8")
    assert (
        "| [issue-links.md](issue-links.md) | you file an issue from a task, record a discovery, read what blocks an "
        "issue, or a setup stops on a blocker |"
    ) in rules


@pytest.mark.parametrize(
    "labels",
    [None, *_EVERY_LANE_LABELS],
    ids=lambda labels: "unbound" if labels is None else "+".join(labels) or "no-labels",
)
def test_setup_names_the_page_with_its_case(labels: list[str] | None) -> None:
    """In every lane: the case, then the page and its section; the moved steps are gone from the prompt."""
    text = collapsed(render_agents_for(labels)["sph-setup-task"])
    heading, case, _, gone = MOVED_FROM_SETUP
    assert f'{case} `{ISSUE_LINKS}`, "{heading}"' in text
    assert not [fragment for fragment in gone if fragment in text]


LED_PHASE = "SPHarness/docs/led-phase.md"
# What an orchestrator and a led phase rely on, by section, in the order of the page.
LED_RULES = {
    "The messages": (
        "- `[orchestrator]` — it leads, or it answers",
        "`[orchestrator] session <id>`",
        "- `[orchestrator: ask the user]` — ask the user, on your own card",
        "The order holds for that turn only",
        "`Start the <phase> phase.`",
        "The user's answer: <number> — <their answer>",
        "Settled: <number> — <the answer> — <the decision of the user that settles it, or why no other answer holds>",
        'The user gives it back: "<their words>"',
        "never report a notice as the user's words",
        "[phase: question] <phase> · #<N> From the user: ",
        "Recommended: A — <why> Whose: <the user's | the orchestrator's> — <why>",
        "`[phase: report]`",
        "`[phase: user leads]`, whose line ends with ` · this phase` or ` · the whole task`",
        "`[phase: given back]`",
        "`Story's choice: <option>` stands in place of `Recommended:`",
        "does not show that line to the user",
        "`Whose:` says `the orchestrator's` in two cases only",
        "a merge, a publication, an issue filed",
    ),
    "In a led phase": (
        "end the turn on `[phase: question]` instead",
        "A session with no question tool (`claude -p`) answers an order to ask with the question in its form",
        "settles nothing. Ask again",
        "marked `(orchestrator's answer)`",
        "`orchestrator's answer: <the option chosen> — <that decision or reason>`",
        "and that of `cap` too",
        "answer them in text, and take what they say into account",
        "Your questions still go to the orchestrator",
        "The next question or report repeats what they said",
        "led_phase.py lead --to user",
        "they give it back by telling the orchestrator, the only way once a later phase runs",
        "in this session, or by telling the orchestrator, whose message then quotes them",
        "led_phase.py lead --to orchestrator",
        "Without the user's words, the phase stays theirs",
        "A take-over, a give-back and the report of a phase that the user led are sent at once, before any card",
        "A remark is sent at once when a question waits for the orchestrator",
        "With no question waiting, go on with your work: the next message repeats it",
        "**When the orchestrator did not start your session,** nothing wakes it: send every question, and the report",
        "send it to the name of the orchestrator's session",
        "A led phase starts no other session: run the hand-off without `--launch`",
        "end on `[phase: report]`, which names the next phase",
        "this phase → without `--launch` too; the whole task → with `--launch`",
        "never run its `close_session`",
    ),
    "Leading a phase": (
        "setup_task.py <N> --no-launch`",
        "without `--launch`",
        "a session of the phase is already running",
        "| Start | `start_session` in the task's worktree",
        "| Receive | the last message of the turn that ended | the field `result` of its JSON |",
        "| Answer | `SendMessage` to the session | the same command, with `--resume <session_id>` and the answer |",
        "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=",
        "claude -p --agent sph-<phase> --output-format json '<message>'",
        "in single quotes, a `'` in it written `'\\''`",
        "may put text of its own around your message",
        "means that the phase still works",
        "resumed with `[orchestrator]` and `Go on.`",
        "a decision that the user already took",
        "only one answer is sensible",
        "Everything else, and any doubt, is the user's",
        "short, with your own recommendation and why",
        "The alignment check is asked with no recommendation, and each of its questions keeps the words that open it",
        "A take-over is for one phase: at its report, start the next one, lead it, and tell the user so in one line",
        "start no further phase of it",
        "**Take a phase back only when the user said so**, and quote their words",
        "`claude agents` lists it",
        "tell the user to close the card that the phase shows them, if one is open",
        "The launcher does not see a led session",
        "would start a second session of the phase",
    ),
}


@pytest.mark.parametrize("heading", LED_RULES)
def test_the_led_phase_page_holds_its_contract(harness_alone: Path, heading: str) -> None:
    text = (harness_alone / LED_PHASE).read_text(encoding="utf-8")
    in_order(collapsed(text.split(f"\n## {heading}\n")[1].split("\n## ")[0]), list(LED_RULES[heading]))


def test_a_led_claude_p_run_outwaits_the_reviewers(harness_alone: Path) -> None:
    """The ceiling that the page gives is above the time limit of the reviewers' script."""
    import run_reviewers  # type: ignore[import-not-found]

    text = (harness_alone / LED_PHASE).read_text(encoding="utf-8")
    [ceiling] = re.findall(r"CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=(\d+)", text)
    assert int(ceiling) > run_reviewers.DEADLINE_S * 1000


def test_the_rules_list_the_led_phase(harness_alone: Path) -> None:
    """The on-demand table names the page with its case, and "Asking the user" the phase that asks another session."""
    rules = (harness_alone / "SPHarness/docs/rules.md").read_text(encoding="utf-8")
    assert "| [led-phase.md](led-phase.md) | a message holds a line of the orchestrator, `[orchestrator" in rules
    assert "[led-phase.md](led-phase.md)" in rules[rules.index("## Asking the user") :]
