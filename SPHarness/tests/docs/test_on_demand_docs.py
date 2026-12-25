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
        "When the user changes a finding listed as settled, or an answer that they gave on a finding, until the merge, read",
        IMPLEMENTERS,
        (
            'or their own decision on a finding, a "skip" or a follow-up included',
            "until the merge, the loop closed or not",
            "`set`, as for an answer of the action `triage`",
            "make the change, or undo the fix, and commit it like a review fix",
            "`close-round --fixed <F-x,F-y>`, with every accepted finding whose fix is committed",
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
        "| [implement-cases.md](implement-cases.md) | an implement session offers follow-ups, changes a finding "
        "already decided, or a finish answers `blocked` or `question` |"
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
        "by its number in the phase's latest message and the first words of that question",
        "The user's answer: <number> \"<the question's first words>\" — <their answer>",
        'Settled: <number> "<the question\'s first words>" — <the answer> — <the decision of the user that settles it, '
        "or why no other answer holds>",
        "for the user's own answers only",
        'The user corrects: "<the question\'s first words>" — <their new answer> — in place of: <the answer that the '
        "phase received>",
        "the last one of the entry's `history`, in the epic's ledger, that has a `sent` time",
        "When there is none, the phase never had an answer: it gets the ordinary line",
        "For a phase that did not ask the question",
        "also holds the question and what both answers mean, in words",
        'The user gives it back: "<their words>"',
        'The user takes over: "<their words>"',
        "may also tell the phase to merge its base, with what changed for it",
        "never report a notice as the user's words",
        "[phase: question] <phase> · #<N> From the user: ",
        "Recommended: A — <why> Whose: <the user's | the orchestrator's> — <why> Blocks: <merge | pull-request> Always "
        "the user's: <issue | publication | principle | surface>",
        "`[phase: report]`",
        "`[phase: user leads]`, whose line ends with ` · this phase` or ` · the whole task`",
        "`[phase: given back]`",
        "Every question is numbered, from 1 in each message, one alone included",
        "no other line starts with a number and a point",
        "`Blocks: merge`",
        "`Story's choice: <option>` stands in place of `Recommended:`",
        "The orchestrator shows it to the user: on its card, it marks that option `(plan's choice)`, beside its own "
        "choice, `(my view)`, with no recommended label on any option",
        "`Whose:` says `the orchestrator's` in two cases only",
        "a merge, a publication, an issue filed",
    ),
    "In a led phase": (
        "end the turn on `[phase: question]` instead",
        "A session with no question tool (`claude -p`) answers an order to ask with the question in its form",
        "In a phase run as a process (one with no address), an action that Claude Code refused ends the turn on "
        "`[phase: question]`: the action, why it is needed, and `Whose: the user's`",
        "The phase does not get it done another way",
        "When `run_reviewers.py` answers with `limit`, this account refused",
        "End the turn on `[phase: question]`",
        "`Whose: the user's`. Once it is answered, run the command again",
        "In every led plan, run as a session or as a process: before it asks the alignment check, a plan commits its "
        "story and its review record and pushes its branch, and its question gives the link to the story at that commit",
        "a link that still opens once the finish has deleted the branch",
        "settles nothing. Ask again",
        "an answer whose first words are not those of your question of that number",
        "marked `(orchestrator's answer)`",
        "`orchestrator's answer: <the option chosen> — <that decision or reason>`",
        "and that of `cap` too",
        "`The user corrects:` is the user's decision, whatever phase asked the question",
        "Change what the old answer decided where it is recorded, then what was built on it, and say in your next "
        "message what changed",
        "the row of the story's `Decisions`, and the line of an alignment answer in the review record; the mark "
        "`(orchestrator's answer)` goes",
        '"Changing a settled finding"',
        "An answer that the orchestrator corrects itself comes in its own words",
        "the mark `(orchestrator's answer)` stays",
        "What cannot be undone, an issue filed or a merge, is reported instead",
        "ask, and change nothing meanwhile",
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
        "**A phase resumed.**",
        "the line that opens with `You were resumed:`",
        "It reads again the pages it follows",
        "opens with `Your turn was cut when your process stopped:`",
        "It then does what a turn cut by a take-over does",
        "A question that waited for its answer when it stopped is asked again",
        "in this session, or by telling the orchestrator, whose message then quotes them",
        "led_phase.py lead --to orchestrator",
        "`[phase: given back]`, sent alone, then end the turn on the question that waits",
        "Without the user's words, the phase stays theirs",
        "*In an epic*, send neither your questions nor your report: **end your turn on them**",
        "Only a take-over and a give-back are sent, each alone and at once",
        "a plan whose task joined its epic during that plan goes on sending them",
        "*Outside an epic*",
        "each question and each report is sent there with `SendMessage`, in its form, and ends the turn as well",
        "A take-over, a give-back and the report of a phase that the user led are sent at once, before any card",
        "The address is the last one received",
        "is passed on at once when a question waits for the orchestrator",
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
        "A phase whose session has stopped is resumed by that same launch, with its whole conversation",
        "`--fresh` starts a new session anyway",
        "`--resume <id>` resumes the recorded session of that id, one that a rebuilt worktree set aside included, on "
        "the user's word only",
        "`--account credits|subscription` says what pays for the phase; without it, the mode does",
        "`--model <id>` runs it on another model than its agent's",
        "Read `launch_error`",
        "a session of the phase is already running, do not start a second one",
        "In an epic, the watch",
        "records its questions and its reports in the ledger, and wakes you",
        "Outside an epic, its questions and its reports come as messages, which wake you",
        "The setting `epic_phases`",
        "A change of the setting counts for the phases started after it: a phase that runs keeps its mode to its end",
        "In API mode (below), every phase is a process, whatever the setting says",
        "without `--led`, which is for a session that starts: `setup_task.py <N> --no-launch` for the first one, "
        "`next_step.py` without `--launch` for a later one",
        "as a background command of your session",
        "run_phase.py --work-dir <worktree> --issue <N> --start <phase> [--model <id>]",
        "Its `result` is the phase's last message, read as a message of the phase",
        "Each entry of `denied` is an action that was refused: one question to the user",
        "a refusal that the phase did not ask about is asked all the same",
        "A `rule` that is `null`, a command that holds a `*`",
        "only a take-over of the phase does it",
        "--resume <session_id> [--allow <rule>]…",
        "A refused action that the user allowed goes in `--allow`, its `rule`, for that turn alone, and the answer also "
        "tells the phase: if a command is refused again, run it again as separate commands",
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
        "With each question that you reword, the last check's included, give your own view, apart from the phase's "
        "recommendation and signed as yours (`My view:`)",
        "An alignment card has no recommended label, shows the plan's choice marked on its option, follows your "
        "message with your signed view, written before the card is put up, and ends its question on that view's line",
        "each of its questions keeps the words that open it",
        "A take-over is for one phase: at its report, start the next one, lead it, and tell the user so in one line",
        "start no further phase of it",
        "**Take a phase back only when the user said so**, and quote their words",
        "`claude agents` lists it",
        "tell the user to close the card that the phase shows them, if one is open",
        "A phase that you started is in the task's session record",
        "you close the one that ran the finish, with the command of its report, once the task is merged",
        "A session opened by hand in the worktree is in no record",
    ),
    "API mode and quota mode": (
        "one mode for the whole repository on this machine",
        "in **quota mode**, the user's Claude subscription; in **API mode**, their API credits",
        "Every orchestrator of the repository follows it",
        "never switch to API mode without the user's yes",
        "**API mode ends by itself when the quota is back**, whether the quota was its reason or the user ordered it "
        "while the quota was fine",
        '**API mode lasts until "quota mode" only when the user asks to keep it.**',
        "A task that no orchestrator leads stays on the subscription",
        "*API mode*: confirm on a card, then run `api_mode.py set credits`",
        "The card says: the phases started from now on, by any orchestrator of the repository",
        "without the claude.ai connectors",
        "one that the user takes over goes on on the subscription",
        "about what a task costs",
        "an alert at every $30 of the total, and no cap: the only hard limit is the one that they set on their "
        "Anthropic account",
        "never ask for the key",
        "`api_mode.py set credits --keep`, when API mode is on already too",
        "*Quota mode*: run `api_mode.py set subscription` at once, and say so",
        "Only when its `on_credits` names phases, which stay on the credits, one card offers to continue them",
        "--resume <session_id> --account subscription`",
        "**Look** with `api_mode.py check` before you start a phase",
        "measures the quota every half hour, and its events say the same",
        "The orchestrator of a task outside an epic runs that watch too, on the number of the task",
        "`propose`: ask on one card whether to go to API mode",
        "On the yes, `check` again, for the card may have waited, and another orchestrator may have asked too: when "
        "`mode` is `credits`, API mode is on already: say so. When `sparing` is `false`, the quota has recovered: say "
        'so, and stay in quota mode. Else, `set credits`, even after a "no" given to another orchestrator',
        "An API mode that the user orders is always set, whatever the quota",
        "On the no, `decline`",
        "`returned`: the quota is back",
        "Tell the user at once",
        "**Start a phase in API mode** by the `--led` launch, whatever `epic_phases` says",
        "gives `run`, the whole command to run as a background command",
        "**A phase keeps its account** to its report",
        "Resumed after its report, for a correction, it takes the account of the mode",
        "when a phase starts, the account that pays for it; when it ends, its `cost` and the `total` so far",
        "an `alert`, a step of $30 that the total has passed, at once",
        "a step told once is not told again",
        "`api_mode.py spent --issue <N>`",
        "the epic's number for each of its tasks, which have no alert of their own",
        "each line of `warnings`",
        "the bill is in the Anthropic Console",
        "**The credits are refused**",
        "keeps its account until the user says so",
        "or add credits, or raise the limit set on their Anthropic account, as `error` says, then try again",
        "**The subscription reaches its limit in the middle of a phase**: run `check`",
        "`key` is `false`: there is no API mode, and the phase waits for the reset",
        "`propose`: the card of API mode, which also names this phase",
        "propose to continue this phase alone on the credits",
        "the figures do not show that limit, for one model can have its own: send `Go on.` once, on the subscription",
        "when `sparing` is now `false`, the quota is back, and the phase goes on on the subscription",
        "a session waits for the reset",
        "no `set`, no `decline`",
        "**A take-over** of a phase on the credits gives a session on the subscription",
        "say so before you do it",
    ),
}


@pytest.mark.parametrize("heading", LED_RULES)
def test_the_led_phase_page_holds_its_contract(harness_alone: Path, heading: str) -> None:
    text = (harness_alone / LED_PHASE).read_text(encoding="utf-8")
    in_order(collapsed(text.split(f"\n## {heading}\n")[1].split("\n## ")[0]), list(LED_RULES[heading]))


def test_the_led_phase_page_names_the_lines_of_a_resume() -> None:
    """The page tells a resumed phase what to do by the openings of the two lines that the launcher writes."""
    from launchers import claude as launcher  # type: ignore[import-not-found]

    assert launcher.RESUMED_LINE.startswith("You were resumed:")
    assert launcher.TURN_CUT_LINE.startswith("Your turn was cut when your process stopped:")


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
    "Where the epic stands": (
        "epic_state.py --issue <N>",
        "what pays for those that start now (`account`)",
        "the counts of the ledger (`ledger`)",
        "Read it again before each decision",
        'With `account` at `"credits"`, API mode, every phase that starts is a process on the user\'s API credits',
    ),
    "Start from a discussion": (
        "point to `/sph-setup-task`",
        "which other ones change the same files",
        '"blocked by" link',
        "spawn `sph-plan-cut-auditor` with the `Agent` tool",
        '"Create one"',
        "the yes starts the tasks",
    ),
    "Take an epic over": (
        "`epic_ledger.py summary --issue <N>`",
        "the orders in force say what the user allowed and which tasks they lead",
        "settled and never sent, are sent first, each marked `sent`",
        "whose `history` holds an answer already sent is sent as a correction: with the line `The user corrects:` when "
        "its answer is the user's, else in your own words",
        "**An epic made before the ledger**",
        "an `answers.md` or a hand-written `questions.md` and no `ledger.json`, is read with them",
        "moved into the ledger once, now: each order in force with `order`, each open to-do with `todo`, each "
        "question still open with `ask`. Push it at once",
        "The settled questions stay in the old page",
        "**Another session leads it?**",
        "ask the user before you go on",
        "A `running` task whose phase an order in force says the user leads",
        "gets your address alone",
        "nothing more until its report: you lead it from its next phase",
        "and each `done` one that still has a session, read the last message of its session, its `last`",
        "First run `epic_watch.py look`",
        "an entry that is `set_aside` is an earlier setup's",
        "never answer it, wait for it or resume it as the task's current one",
        "One with a `resume` is offered to the user",
        "a session that is `stopped`",
        "is resumed first, by its `resume`",
        "Never answer it while it is stopped",
        "asks its waiting question again",
        "a question waits: answer it, or ask the user",
        "`[orchestrator] session <your session's name>`, the `address` of `epic_state.py`, then `Go on.`",
        "`working`: run `run_phase.py --work-dir <worktree> --issue <T> --wait <session_id>` as a background command",
        "One that has `ended`: `--wait` gives its outcome at once, handled as a message received",
        "no session is left: the launch (`next_step.py … --launch --led`) resumes the phase's session when its "
        "conversation is kept, else starts its phase again",
        'goes through "After a plan" first',
        "or the task is at work on another computer",
        "Ask the user",
        "setup_task.py <T> --led --next-cmd <phase>`",
        "the question also offers to resume it",
        "Start the watch when a phase runs",
        "it gives first what the session before you did not handle",
        "Close the sessions left by the tasks that are `done`",
        "or `dropped`",
    ),
    "The round": (
        "Ask the user last",
        "`python SPHarness/scripts/epic_watch.py look --issue <N>` and `epic_state.py`, side by side",
        "what it gives no longer wakes you while you do the rest, even when a card stays open for hours",
        "A plan may have added tasks to the epic",
        "**Push the ledger** when a phase has ended since the last push",
        "that holds more than the ledger is asked about once: before a task that needs it starts, else at the end of "
        "the epic",
        "One that changes only `ledger.json` is asked about at the end of the epic alone",
        "`gh pr view <url> --json files`",
        "**Take what the phases sent**, from the ledger, never typed again",
        "add your rewording and your view: `state --id Q-<n> --rewording … --view …`",
        "*a question that the ledger already holds in other words*",
        "then `withdraw` the older one",
        "*a message that could not be read*",
        "record its questions with `ask`, then `withdraw` it",
        "do what it asks, then `done --id R-<n>`",
        "A phase that an order in force says the user leads is left alone until its report",
        "**Answer the questions** that you may answer alone",
        "**Do your to-dos that are due now**",
        "Start what is `ready`",
        "while `free` allows",
        "--led`",
        "In API mode, its `run` is the command that runs the phase. Say in one line which account pays for it",
        "The user's yes to the epic is the yes to each of these sessions",
        "on a blocker that `epic_state.py` calls `done`",
        "without asking",
        "**Tell the user what waits for them**: the notice",
        "while the user unstacks, the next card. Never while a discussion is open",
        "**Settle the watch**: `epic_watch.py handled --issue <N> --through <id>`, the last event you acted on, then "
        'start `wait` when none runs, `"watch": false` in its answer, and a phase does',
        "with no watch, a question waits until your next round",
        "After you changed the mode of the account, `look` first",
        "the one of its agent",
        "in the order of `models`",
        "no order in force allows it",
        "ask the user before the first phase, once for the whole epic",
        "the reviewers keep their own models either way",
        "On their no, the phase runs on your model: `--model <yours>`",
    ),
    "Answer or ask": (
        "a decision that the user already took settles the question, or only one answer is sensible",
        "Each merge is always theirs",
        "are asked on cards, in this session, **one card, one question**",
        "with what you recommend and why",
        "each choice marked on its option (below)",
        'It ends with `Not clear? Answer "explain".`: a card has four options at most, so "explain" is typed in its '
        "free text",
        "No new card while one is open or its discussion goes on",
        "When the user prefers to answer in the session of the phase, order it to ask",
        "**Before every card, a message** to the user, written before the question tool is called, never left to your "
        "thinking",
        "the question's context in plain words",
        "the links, since a card shows none; what the phase settled by itself; and your own view, signed, on a line "
        "of its own, `My view: <the answer> — <why>`",
        'that line itself and its why, never a paraphrase such as "I recommend it"',
        "Every card has it, the last check's and the ones of an unstacking included",
        "**The card holds your view too**, so that it is seen where the message is not",
        "its options say who chose them, in their labels and in the user's language: yours `(my view)`; the phase's "
        "recommendation `(the phase's choice)`, or in an alignment check the story's `(plan's choice)`",
        "When they differ both marks show, so that the user sees at a glance where you depart from the phase",
        "when they agree, one option carries both. No other recommended label",
        "**Your own view**, for each question, the last check's included, apart from the phase's recommendation and "
        "signed as yours",
        "above all where you disagree or the phase missed something",
        "as its entry's `view` in the ledger (`state --view`), and show it before its card, whenever that comes",
        "Review the question itself, not only its options: propose an answer that the phase did not offer",
        "say when a question is badly framed, or needs no question at all",
        "add what the phase missed, in its own task or against the epic",
        '("A, telling it also to …")',
        "The user always decides",
        "`Story's choice: <option>` is shown, that option marked `(plan's choice)` on the card, beside your "
        "`(my view)`, with no recommended label",
        "Your signed view goes in the message before the card and ends its question",
        "**Judgment with the whole epic in view**",
        "a finish, a cut of a task, new tasks or an epic, a follow-up, a change of scope, a release",
        "an overlap, the order, a duplicate, a file another task changes",
        "Tell the user whether it is useful, and why",
        '"Before a merge"',
        "**A free answer on a card opens a discussion**",
        "pass nothing on to the phase before the user settles",
        "`state --note`",
        "**A discussion is never interrupted.**",
        "wait silently",
        "An end of the watch says at most one line, what arrived, without its content",
        "What waits is shown once the discussion is settled",
        "**Each message that waits for an answer** holds the whole open question again, with its options",
        "**Each answer that you gave alone** is recorded with `settle --by orchestrator`",
        "the user can disagree while it is easy to change",
        "**Every instruction of your own**",
        "record it with `instruct` before you send it, with what it rests on",
        "answer the user in the language they write in",
        "Write the epic's documents, the issues and your messages to the phases in English",
    ),
    "The ledger": (
        "written only by `python SPHarness/scripts/epic_ledger.py`",
        "The user does not read it: they ask you, and you answer from `summary` and `show`",
        "**Questions**, every question of a phase, those that you answer alone included",
        "The watch records them",
        "`--blocks merge`",
        "`--blocks pull-request`",
        "`--always-user`",
        "with the number of the phase's latest message and any mark it carries that the entry lacked",
        "A repeat of a question settled and not sent yet stays `settled`: send its answer, never ask it again",
        "`ask` is for what the watch does not record",
        "(`--original`)",
        "`--same-as`",
        "A question that only the user may answer stays theirs: `state` does not move it to you",
        "`--rests-on` an order in force or a question that the user settled, or `--only-answer`",
        "`sent` once the message reached the phase",
        "`withdraw --why` when no phase waits on it any more",
        "An answer settled and not sent yet that no phase waits for any more is withdrawn too, never marked `sent`",
        "names the question by its number in the phase's latest message and its first words",
        "**When the user corrects an answer**, or disagrees with one that you gave in their place",
        "with `correct --reason`",
        "Send it with the line `The user corrects:`",
        "it goes to the phase of the task that is at work now, a later one than the one that asked included",
        "at the end of its turn, and the user is told so",
        "between two phases, it goes to the phase that ended, resumed, which corrects its story before the next one "
        "starts",
        "when no phase will come, the task merged: `withdraw --why`",
        "with `instruct --rests-on` that question",
        "Then look at what rests on the corrected answer",
        "an instruction not sent is withdrawn, and one already sent is followed by another",
        "You never correct an answer of the user's on your own",
        "**Reports**, `R-<n>`",
        "`done --id R-<n>`, which drops the text",
        "**Instructions**",
        "**Orders**",
        "in the user's own words, and only from them; `lift`",
        "**To-dos**",
        "`todo --for orchestrator|user`",
        "When the note of a done one proves wrong or incomplete, `amend --note` replaces it",
        "**The notice.**",
        "one plain sentence, never a card, whatever runs",
        "the count per task and phase, from `summary`'s `notice`",
        '"answer" or "ignore for now"',
        "Not for the user's own answers, nor between the cards of an unstacking, nor during a discussion",
        "The same line goes to the phone as a push",
        "**Unstacking.**",
        "`next --after <its id>`",
        "Each card comes after its text",
        "and `My view:`, the entry's `view`",
        "a question that blocks a merge, then one that blocks a pull request, the implementations', the plans' and "
        "diagnoses', your own about the epic, then the user's to-dos, the oldest first",
        "Each card is answered before the next one is asked, and each answer goes to its phase at once",
        "is the next card of that round: `next --after` gives it first",
        '"not yet" leaves it open',
        "**When it is pushed**",
        'at the end of a phase, when the user says "ignore for now", and before you stop',
        "at once when an order is given or lifted",
        "Never at each question",
        "A write after a push opens the directory again",
        "the ledger gathers in one pull request",
        "every command of the ledger stops, `the ledger's pull request was closed unmerged`",
        "on their yes only, delete the branch",
    ),
    "Before a merge": (
        '"Finish the task?" is checked before it is asked, and the question says what was found',
        "The merge stays the user's",
        "pr_ready.py --pr <P> --work-dir <worktree>`",
        "`gh pr view <P> --json baseRefName,mergeStateStatus`",
        "`git log --name-only origin/<branch>..origin/<base>`",
        "review_ledger.py show --issue <T> --root <worktree>`",
        "the story's manual checks are done and their trials cleaned up",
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
        "with no call of a model: a background command of your session (the Bash tool's `run_in_background`)",
        "python SPHarness/scripts/epic_watch.py wait --issue <N>",
        "whose first step is `look`, and whose last ones are `handled` and a new `wait`",
        "An event is given again until it is handled",
        "is recorded in the ledger by `wait` and `look`",
        "gathers what comes within 4 minutes",
        "Two messages end it at once: a question that blocks a merge, and a message that could not be read",
        "**One that is not in the ledger yet**",
        "**One that a phase sent you all the same**",
        "Never type it there",
        "**Start it** when the first phase starts, and again at the end of each round",
        "**Stop it** when no phase runs, for a pause, or at the end",
        "**`replaced`**: another `wait` of the epic was started. Never start one again on that answer",
        "else another session leads the epic now: say so, and lead no more",
        "**An end of the watch is silent.**",
        "it writes only `·`",
        "recalls them in one line",
        "That is the only reminder: none comes on a timer",
        "During a discussion, one line at most",
        "It writes more only for something new: a question, a phase that stopped or fell silent in the middle of its "
        "work, a merge, a proposal of API mode, the return to quota mode, an alert of the cost, a watch that can no "
        "longer read the state",
        "**A phase that stopped, or said nothing for one hour, in the middle of its work** is an event, once: report "
        "it to the user, with the likely cause",
        "When its session then dies, that is one more event",
        "A phase that asked or reported waits until you write to it, even when it talks with the user meanwhile",
        "take over, then give back with no question left, is at work again",
        "a permission",
        "a usage limit",
        "propose API mode, or to continue this phase on the credits",
        "waits for the lock",
        "no session",
        "it is resumed, or started again",
        "nothing of that | unknown",
        "Name a cause only when you see it",
        "**A process** wakes you by an event for a silent turn only",
        "One that ended with `ok: false` is resumed with `Go on.`",
        "after the reset time for a usage limit, once for an error",
        "When its `error` says that the API credits were refused, the user is asked first",
        "One whose last turn did not end, its process stopped, is resumed with `Go on.` too",
        "`run_phase.py` adds the two lines",
        "is never resumed",
    ),
    "What the user can do": (
        "talk to a phase, take it over",
        "give it back",
        "A process is taken over at once, even in the middle of a turn",
        "first tells the user what the stop cut",
        "an order like any other, recorded and pushed at once",
        'they may say "API mode", which you confirm on a card, or "quota mode", set at once',
    ),
    "When something stops": (
        "open the app, then type `/sph-epic <N>` in a session on the main checkout",
        "This needs the computer",
        "your session shows offline in the app and on the phone",
        "they leave the phone too",
        "The phases run outside it",
        "go on by itself",
        "resumes each one, with its conversation, and starts again only one whose conversation is gone",
    ),
    "The last line of a message": (
        "ends with one of these lines when one applies",
        "`Waiting for you.` — a question or a to-do waits for the user",
        "`Paused: tell me to go on.`",
        "`The epic is over.`",
        "no line says when you will write next",
        "is the single `·`",
    ),
    "The end": ("push the ledger", "offer to close the epic's issue, and close it on the user's yes"),
    "The tools": ("`SendMessage`", "the watch, and stopping it", "optional", "`PushNotification`"),
}


@pytest.mark.parametrize("heading", LEAD_RULES)
def test_the_lead_epic_page_holds_its_rules(harness_alone: Path, heading: str) -> None:
    text = (harness_alone / LEAD_EPIC).read_text(encoding="utf-8")
    in_order(collapsed(text.split(f"\n## {heading}\n")[1].split("\n## ")[0]), list(LEAD_RULES[heading]))


def test_the_lead_epic_page_has_no_sign_of_life_line(harness_alone: Path) -> None:
    """An end of the watch is silent: no line promises when the orchestrator writes next."""
    assert "Next sign of life" not in (harness_alone / LEAD_EPIC).read_text(encoding="utf-8")


def test_the_command_and_the_rules_name_the_lead_epic_page(harness_alone: Path) -> None:
    """The command runs in the session that receives it, and names the two sections it starts at."""
    command = collapsed((harness_alone / "SPHarness/install/commands/sph-epic.md").read_text(encoding="utf-8"))
    in_order(command, ["without the `Agent` tool", LEAD_EPIC, '"Take an epic over"', '"Start from a discussion"'])
    rules = (harness_alone / "SPHarness/docs/rules.md").read_text(encoding="utf-8")
    assert "| [lead-epic.md](lead-epic.md) | you received `/sph-epic`: you lead an epic |" in rules


# The pages that describe the alignment check, and how each says that it shows the plan's choice.
ALIGNMENT_PAGES = {
    "SPHarness/docs/explaining.md": "no recommended label, the plan's choice marked on its option",
    "SPHarness/docs/phase-protocols.md": "marks the story's option `(plan's choice)`, with no recommended label",
    "SPHarness/docs/adversarial-review.md": "its story's option is marked `(plan's choice)`, and no option is recommended",
}


def test_the_alignment_check_shows_the_plans_choice_everywhere(harness_alone: Path) -> None:
    """Each page that describes it marks the plan's choice; no page nor template keeps the old "don't care" option."""
    for doc, says in ALIGNMENT_PAGES.items():
        assert says in collapsed((harness_alone / doc).read_text(encoding="utf-8")), doc
    places = [
        *(harness_alone / "SPHarness/docs").rglob("*.md"),
        *(harness_alone / "SPHarness/scripts/agent_templates").rglob("*"),
    ]
    named = [
        str(path)
        for path in places
        if path.is_file() and "Don't care, follow the plan" in path.read_text(encoding="utf-8")
    ]
    assert named == []


EPICS = "SPHarness/docs/epics.md"
# What the ledger changes in the page of the epics, by section, in the order of the page.
EPICS_LEDGER_RULES = {
    "What an epic is": (
        "The documents are `README.md` and `ledger.json`",
        "It is written only by `python SPHarness/scripts/epic_ledger.py`, and read through it",
        "An epic made before the ledger has an `answers.md`, and may have a hand-written `questions.md`",
        "it is read with them until its orchestrator moves what is still in force into the ledger, once",
        '"Take an epic over", step 1',
    ),
    "Create one": ("`README.md`", "`python SPHarness/scripts/epic_ledger.py init --issue <N>`"),
    "Change its documents": (
        "But a `ledger.json` among the `changes` is the ledger of the session that leads the epic",
        "push it with the rest, without asking",
        "`open` itself is refused, `the ledger's pull request was closed unmerged`",
        "Ask the user whether that work can go",
    ),
    "A document that waits": (
        "A pull request that changes only `ledger.json` is asked about at the end of the epic alone",
        "`gh pr view <url> --json files`",
    ),
    "A task of an epic": (
        "`python SPHarness/scripts/epic_ledger.py summary --issue <issue>`",
        "never from its file on the base",
        "A link to a pull request that holds more than the ledger",
    ),
    "A task that proves too large": (
        '"I lead this epic by hand": no session, and no order in the ledger',
        "`python SPHarness/scripts/epic_ledger.py order --issue <E>",
        "once the order is pushed",
        "This plan goes on sending its questions and its report with `SendMessage`",
    ),
}


@pytest.mark.parametrize("heading", EPICS_LEDGER_RULES)
def test_the_epics_page_holds_the_ledger(harness_alone: Path, heading: str) -> None:
    text = (harness_alone / EPICS).read_text(encoding="utf-8")
    in_order(collapsed(text.split(f"\n## {heading}\n")[1].split("\n## ")[0]), list(EPICS_LEDGER_RULES[heading]))


@pytest.mark.parametrize("doc", [EPICS, LEAD_EPIC])
def test_answers_md_is_named_only_for_an_epic_made_before_the_ledger(harness_alone: Path, doc: str) -> None:
    paragraphs = collapsed((harness_alone / doc).read_text(encoding="utf-8")).split("`answers.md`")
    assert len(paragraphs) == 2, doc  # named once
    assert "made before the ledger" in paragraphs[0][-200:], doc
