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

SIDE_FILES = (
    "SPHarness/docs/epics.md",
    "SPHarness/docs/planner-issues.md",
    "SPHarness/docs/implement-cases.md",
    "SPHarness/docs/issue-links.md",
    "SPHarness/docs/led-phase.md",
)
# The page that a command names, and no agent: the session that received the command follows it.
LEAD_EPIC = "SPHarness/docs/lead-epic.md"


@pytest.mark.parametrize("doc", SIDE_FILES)
def test_a_rendered_prompt_points_to_the_side_file(doc: str) -> None:
    assert any(doc in path.read_text(encoding="utf-8") for path in agents_dir().glob("*.md"))


@pytest.mark.parametrize("doc", (*SIDE_FILES, LEAD_EPIC))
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
        "`[orchestrator] session <name>`. One received later replaces it",
        "- `[orchestrator: ask the user]` — ask the user, on your own card",
        "The order holds for that turn only",
        "`Start the <phase> phase.`",
        "The user's answer: <number> — <their answer>",
        "Settled: <number> — <the answer> — <the decision of the user that settles it, or why no other answer holds>",
        'The user gives it back: "<their words>"',
        'The user takes over: "<their words>"',
        "may also tell the phase to merge its base, with what changed for it",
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
        "In a phase run as a process (one with no address), an action that Claude Code refused ends the turn on "
        "`[phase: question]`: the action, why it is needed, and `Whose: the user's`",
        "The phase does not get it done another way",
        "before it asks the alignment check, a plan commits its story and its review record and pushes its branch, "
        "and its question gives the link to the story at that commit",
        "settles nothing. Ask again",
        "marked `(orchestrator's answer)`",
        "`orchestrator's answer: <the option chosen> — <that decision or reason>`",
        "and that of `cap` too",
        "finish the step you are in",
        "merge the base of the task",
        "Then go on where you were",
        "answer them in text, and take what they say into account",
        "Your questions still go to the orchestrator",
        "The next question or report repeats what they said",
        "or when an `[orchestrator]` message holds `The user takes over:` with their words",
        "led_phase.py lead --to user",
        "they give it back by telling the orchestrator, the only way once a later phase runs",
        "`Your turn was cut by this take-over.`",
        "It first tells the user what the stop cut: the step it was in, and the files left uncommitted",
        "A step whose effects stay in the worktree — a review, the tests, files being written — it starts again",
        "a step that may have acted outside it — a push, a pull request, a comment, an issue — it reports, and waits "
        "for the user",
        "in this session, or by telling the orchestrator, whose message then quotes them",
        "led_phase.py lead --to orchestrator",
        "Without the user's words, the phase stays theirs",
        "each question and each report is sent there with `SendMessage`, in its form, and ends the turn as well",
        "The address is the last one received",
        "A take-over, a give-back and the report of a phase that the user led are sent at once, before any card",
        "A remark is sent at once when a question waits for the orchestrator",
        "With no question waiting, go on with your work: the next message repeats it",
        "When `SendMessage` fails, send it to the `from-name`, then to the `from`, of the orchestrator's last message",
        "A phase that got no address, as one run by `claude -p`, only ends its turn",
        "A led phase starts no other session: run the hand-off without `--launch`",
        "end on `[phase: report]`, which names the next phase",
        "this phase → without `--launch` too; the whole task → with `--launch`",
        "never run its `close_session`",
        "Put that command in your report: the orchestrator runs it",
    ),
    "Leading a phase": (
        "setup_task.py <N> --led`",
        "--launch --led`",
        "`--model <id>` runs it on another model than its agent's",
        "Read `launch_error`",
        "a session of the phase is already running, do not start a second one",
        "Its questions and its reports come as messages, which wake you",
        "The setting `epic_phases`",
        "A change of the setting counts for the phases started after it: a phase that runs keeps its mode to its end",
        "without `--led`, which is for a session that starts: `setup_task.py <N> --no-launch` for the first one, "
        "`next_step.py` without `--launch` for a later one",
        "as a background command of your session",
        "run_phase.py --work-dir <worktree> --issue <N> --start <phase> [--model <id>]",
        "Its `result` is the phase's last message, read as a message of the phase",
        "Each entry of `denied` is an action that was refused: one question to the user",
        "a refusal that the phase did not ask about is asked all the same",
        "A `rule` that is `null` cannot be allowed for a turn",
        "For a command that holds a `*`",
        "only a take-over of the phase does it",
        "For a chained command (`&&`, `||`, `;`, `|`, a new line), whose refusal names every part, the user's yes is "
        "an answer that tells the phase to run it again as separate commands",
        "--resume <session_id> [--allow <rule>]…",
        "A refused action that the user allowed goes in `--allow`, its `rule`, for that turn alone",
        "with a plan's last check, the link that its question gives",
        "at the report of a plan, the link to its story at the last commit of its branch",
        "once a pull request exists, its link",
        "**The user takes a process over** when they say so: at once, even in the middle of a turn",
        "--take-over <session_id>",
        '[orchestrator] session <your session\'s name> The user takes over: "<their words>"',
        '`ok: false`, "a take-over stopped it": no error, nothing to resume',
        "the next phase runs as a process again. A run taken over is never resumed",
        "puts text of its own around a message",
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
        "A phase that you started is in the task's session record",
        "you close the one that ran the finish, with the command of its report, once the task is merged",
        "A session opened by hand in the worktree is in no record",
    ),
}


@pytest.mark.parametrize("heading", LED_RULES)
def test_the_led_phase_page_holds_its_contract(harness_alone: Path, heading: str) -> None:
    text = (harness_alone / LED_PHASE).read_text(encoding="utf-8")
    in_order(collapsed(text.split(f"\n## {heading}\n")[1].split("\n## ")[0]), list(LED_RULES[heading]))


def test_a_phase_run_as_a_process_outwaits_the_reviewers() -> None:
    """The ceiling of the background waits of ``run_phase.py``'s processes is above the time limit of the reviewers'
    script."""
    import run_reviewers  # type: ignore[import-not-found]
    from launchers import claude  # type: ignore[import-not-found]

    assert claude.PHASE_WAIT_ENV == "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"
    assert claude.PHASE_WAIT_MS > run_reviewers.DEADLINE_S * 1000


def test_the_rules_list_the_led_phase(harness_alone: Path) -> None:
    """The on-demand table names the page with its case, and "Asking the user" the phase that asks another session."""
    rules = (harness_alone / "SPHarness/docs/rules.md").read_text(encoding="utf-8")
    assert "| [led-phase.md](led-phase.md) | a message holds a line of the orchestrator, `[orchestrator" in rules
    assert "[led-phase.md](led-phase.md)" in rules[rules.index("## Asking the user") :]


# What the session that leads an epic relies on, by section, in the order of the page.
LEAD_RULES = {
    "Where the epic stands": ("epic_state.py --issue <N>", "Read it again before each decision"),
    "Start from a discussion": (
        "point to `/sph-setup-task`",
        "which other ones change the same files",
        '"blocked by" link',
        "spawn `sph-plan-cut-auditor` with the `Agent` tool",
        '"Create one"',
        "the yes starts the tasks",
    ),
    "Take an epic over": (
        "**Another session leads it?**",
        "ask the user before you go on",
        "A `running` task whose phase `answers.md` says the user leads",
        "gets your address alone",
        "nothing more until its report: you lead it from its next phase",
        "and each `done` one that still has a session, read the last message of its session, its `last`",
        "a question waits: answer it, or ask the user",
        "`[orchestrator] session <your session's name>`, the `address` of `epic_state.py`, then `Go on.`",
        "`working`: run `run_phase.py --work-dir <worktree> --issue <T> --wait <session_id>` as a background command",
        "One that has `ended`: `--wait` gives its outcome at once, handled as a message received",
        "no session is left: start its phase again",
        'goes through "After a plan" first',
        "or the task is at work on another computer",
        "Ask the user",
        "setup_task.py <T> --led --next-cmd <phase>`",
        "Make the wake-up again",
        "close the sessions left by the tasks that are `done`",
        "or `dropped`",
    ),
    "The round": (
        "Ask the user last",
        "A plan may have added tasks to the epic",
        "Push `answers.md`",
        "asked about once: before a task that needs it starts, else at the end of the epic",
        "Look for a question that never arrived",
        "or whose process has `ended`, read its `last`",
        "A phase whose `answers.md` says the user leads is left alone until its report",
        "Start what is `ready`",
        "while `free` allows",
        "--led`",
        "The user's yes to the epic is the yes to each of these sessions",
        "on a blocker that `epic_state.py` calls `done`",
        "without asking",
        "the one of its agent",
        "in the order of `models`",
        "ask the user before the first phase, once for the whole epic",
        "the reviewers keep their own models either way",
        "On their no, the phase runs on your model: `--model <yours>`",
    ),
    "Answer or ask": (
        "a decision that the user already took settles the question, or only one answer is sensible",
        "Each merge is always theirs",
        "are asked on cards, in this session",
        "with what you recommend and why",
        "When the user prefers to answer in the session of the phase, order it to ask",
        "**Each answer that you gave alone** is in your next message, with what it rests on",
        "push them when a phase ends, not one by one",
        "Push these at once",
        "the answers gather in one pull request",
    ),
    "After a plan": (
        "A plan changes no code, so it is never held",
        "one at a time, in the epic's order",
        "the files that the stories of the tasks being implemented name",
        "`changed` of every running task",
        "Else hold it, say so to the user",
        "compare again after each merge",
        "A held one does not count",
        "**A held implementation that is released**",
        "merge its base and to correct its story before it writes anything",
    ),
    "After a merge": (
        "**Close the sessions**",
        "not before its finish is over",
        "The finish is over when the `last` of its session is its report",
        "`claude rm <id>`",
        "One with no `id` was opened by hand: it is the user's",
        "One that the user leads is closed only on their yes",
        "A process has nothing to close",
        "**Tell the running tasks that need it** to merge their base, and what changed for them",
        "**Read the rest of the plan again**",
        "A decision or a task to change is the user's",
    ),
    "Watch": (
        "`CronCreate`",
        "every 30 minutes",
        "remove it (`CronDelete`) when none runs",
        "after 30 days",
        "**A phase with nothing new for one hour** is reported to the user, once, with the likely cause",
        "a permission",
        "a usage limit",
        "waits for the lock",
        "no session",
        "nothing of that | unknown",
        "Name a cause only when you see it",
        "**A process** is watched the same way: its `last` says since when it is silent",
        "One that ended with `ok: false` is resumed with `Go on.`",
        "after the reset time for a usage limit, once for an error",
        "is never resumed",
    ),
    "What the user can do": (
        "talk to a phase, take it over",
        "give it back",
        "A process is taken over at once, even in the middle of a turn",
        "first tells the user what the stop cut",
    ),
    "When something stops": (
        "open the app, then type `/sph-epic <N>` in a session on the main checkout",
        "This needs the computer",
        "the last line of your last",
        "they leave the phone too",
        "The phases run outside it",
        "go on by itself",
    ),
    "The last line of a message": (
        "`Next sign of life: before <HH:MM>` — one hour from now",
        "`Waiting for you.`",
        "`Paused: tell me to go on.`",
        "`The epic is over.`",
    ),
    "The end": ("push `answers.md`", "offer to close the epic's issue, and close it on the user's yes"),
}


@pytest.mark.parametrize("heading", LEAD_RULES)
def test_the_lead_epic_page_holds_its_rules(harness_alone: Path, heading: str) -> None:
    text = (harness_alone / LEAD_EPIC).read_text(encoding="utf-8")
    in_order(collapsed(text.split(f"\n## {heading}\n")[1].split("\n## ")[0]), list(LEAD_RULES[heading]))


def test_the_command_and_the_rules_name_the_lead_epic_page(harness_alone: Path) -> None:
    """The command runs in the session that receives it, and names the two sections it starts at."""
    command = collapsed((harness_alone / "SPHarness/install/commands/sph-epic.md").read_text(encoding="utf-8"))
    in_order(command, ["without the `Agent` tool", LEAD_EPIC, '"Take an epic over"', '"Start from a discussion"'])
    rules = (harness_alone / "SPHarness/docs/rules.md").read_text(encoding="utf-8")
    assert "| [lead-epic.md](lead-epic.md) | you received `/sph-epic`: you lead an epic |" in rules
