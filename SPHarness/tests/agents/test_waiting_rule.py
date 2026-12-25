"""A phase never waits for the user without a question, nor asks what has one answer.

The rule is one macro, ``waiting_rule()``, rendered in every orchestrator that
talks to the user and in no sub-agent; the places where a phase used to stop on
text, a menu or a command to type now apply it.
"""

from __future__ import annotations

import re

import pytest

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests.agents._rendered import agents_dir, collapsed, section
from SPHarness.tests.agents._rendered import in_order as _in_order

import render_agents  # type: ignore[import-not-found]  # isort: skip

# Every phase orchestrator talks to the user; the sub-agents never do.
USER_FACING = sorted(render_agents.ORCHESTRATORS)
PLANNERS = ("sph-create-plan", "sph-diagnose-task")
IMPLEMENT_AGENTS = ("sph-implement-task", "sph-implement-setup-task")
HEADING = "**Waiting for the user.**"
ERROR_OPTIONS = ("`Try again`", "`Stop here`")
# Two or more double-quoted words joined by ` · `: a menu of words to type back.
_MENU = re.compile(r'"[^"\n]+"\s*·\s*"[^"\n]+"')


def _raw(stem: str) -> str:
    return (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")


_RULE_START = re.compile(rf"^{re.escape(HEADING)}", re.MULTILINE)


def _rule(stem: str) -> str:
    """The rule, from its heading at the start of a line to the end of its fourth point."""
    raw = _raw(stem)
    match = _RULE_START.search(raw)
    assert match, stem
    start = match.start()
    end = raw.index("\n\n", raw.index("4. ", start))
    return collapsed(raw[start:end])


@pytest.mark.parametrize("stem", USER_FACING)
def test_every_user_facing_orchestrator_renders_the_rule(stem: str) -> None:
    """The four points: a question through the tool, never a menu; one sensible answer is taken; the exceptions;
    the error rule."""
    rule = _rule(stem)
    for fragment in (
        "ends on a question through the question tool, its options what the user can do next",
        "numbered questions with lettered options",
        "never on a menu, a list of words or commands to type back, or a question in plain text",
        "A next step with one sensible answer is not asked: take it, and say so",
        "only when the phase is over",
        "handed off",
        "finished",
        "the wrong agent for the lane",
        "`--auto` with nothing to start",
        "when the user asked to pause",
        "while the reviewers that you started run (you go on when told that they have ended)",
        "when you run as a sub-agent, which never asks",
        "where a rerun is safe once its cause is fixed, ends on a question",
        *ERROR_OPTIONS,
        "An error that this prompt says not to rerun ends the phase: report it and stop",
    ):
        assert fragment in rule, (stem, fragment)
    assert len(_RULE_START.findall(_raw(stem))) == 1, stem


def test_the_rule_is_rendered_in_the_user_facing_orchestrators_only() -> None:
    assert len(USER_FACING) == 8
    for stem in sorted(render_agents.ORCHESTRATORS | render_agents.SUBAGENTS):
        assert bool(_RULE_START.search(_raw(stem))) is (stem in USER_FACING), stem
        if stem not in USER_FACING:
            assert "Waiting for the user" not in collapsed(_raw(stem)), stem


@pytest.mark.parametrize("stem", sorted(render_agents.ORCHESTRATORS | render_agents.SUBAGENTS))
def test_no_agent_asks_through_a_menu_of_words(stem: str) -> None:
    """No `next:` menu line, no double-quoted words joined by ` · `."""
    for line in _raw(stem).splitlines():
        assert not line.lstrip().startswith("next:"), (stem, line)
        assert not _MENU.search(line), (stem, line)


def test_the_factory_implement_agent_asks_when_product_code_is_needed() -> None:
    """Go on without that part, as a discovery, or stop here; no stop on text."""
    scope = collapsed(section(_raw("sph-implement-setup-task"), "**Edit scope.**", "**Discoveries.**"))
    for fragment in (
        "say which part, and ask whether to go on without that part",
        "written down as a discovery (a product follow-up)",
        "or to stop here",
    ):
        assert fragment in scope, fragment
    assert "stop and tell the user" not in scope


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_a_ledger_refusal_follows_the_error_rule(stem: str) -> None:
    """A refusal with no `hint`, and exit 2, end on `Try again` / `Stop here`."""
    ledger = collapsed(section(_raw(stem), "**The ledger.**", "**Asking the user.**"))
    _in_order(ledger, ["when it has none, it is an error", "and so is exit 2", "`Try again` running the command again"])
    assert "stop and show" not in ledger, stem


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_the_implementer_asks_when_the_gate_gave_up_waiting(stem: str) -> None:
    """A pre-commit run that gave up waiting for the machine's lock is put to the user as an error, `Try again` or
    `Stop here` (point 4 of the rule), never rerun by the agent."""
    assert all(option in collapsed(_rule(stem)) for option in ERROR_OPTIONS)
    gate = collapsed(section(_raw(stem), "### 3. Quality gate", "### 4."))
    _in_order(
        gate,
        [
            "Run it in the foreground with a time limit of 3600000 ms: it may first wait for another heavy run of the "
            "machine to end.",
            "One whose output holds `[verify] gave up waiting for the lock`",
            "(it ends on `[verify] FAIL (lock could not run; no test was run)`)",
            "is an error (**Waiting for the user.**, point 4)",
            "never start the run again by yourself",
        ],
    )


@pytest.mark.parametrize("stem", (*IMPLEMENT_AGENTS, "sph-diagnose-task"))
def test_the_finish_offer_follows_the_error_rule(stem: str) -> None:
    """`error` and an answer with no JSON block end on `Try again` / `Stop here`; `Not now` stays a stop."""
    offer = collapsed(_raw(stem)[_raw(stem).index("**The finish runs as a sub-agent.**") :])
    error = offer[offer.index("**`error`**") :]
    _in_order(
        error, ["or an answer with no JSON block", "an error (point 4)", "`Try again` spawning the sub-agent again"]
    )
    assert "print `message` and stop" not in offer, stem
    assert "show it to the user and stop" not in offer, stem
    assert "On `Not now`, stop" in collapsed(_raw(stem)), stem


@pytest.mark.parametrize("stem", PLANNERS)
def test_a_failed_launch_at_the_hand_off_follows_the_error_rule(stem: str) -> None:
    handoff = collapsed(_raw(stem)[_raw(stem).index("next_step.py") :])
    _in_order(
        handoff, ["a non-null `launch_error`", "is an error", "`Try again` runs this command again", "`Stop here`"]
    )


def test_finish_asks_its_question_through_the_tool_as_its_own_session_only() -> None:
    raw = _raw("sph-finish-task")
    loop = collapsed(section(raw, "## The loop", "## Merge anyway"))
    question = loop[loop.index("**`question`**") : loop.index("**`blocked`**")]
    assert "ask the user `question` through the question tool, the `answers` as its options" in question
    assert "with no second confirmation" in question
    assert "print the question with the command of each answer" not in loop
    for status in ("**`blocked`**", "**`error`**"):
        part = loop[loop.index(status) :]
        _in_order(part, ["it is an error", *ERROR_OPTIONS])
    sub_agent = collapsed(section(raw, "## Run as a sub-agent", "## The loop"))
    assert "question tool" not in sub_agent
    assert "Never ask the user" in sub_agent


def test_release_asks_its_approval_through_the_tool() -> None:
    steps = collapsed(_raw("sph-release")[_raw("sph-release").index("1. Run") :])
    _in_order(
        steps,
        [
            "release.py --dry-run",
            "`the release step would refuse` and `the release step's dry run failed`",
            "It is an error",
            "`Try again` runs the dry run again once its cause is fixed, `Stop here` ends the release",
            "show the `tag`, the `head` and, when there is one, the `release_step`",
            'ask "Proceed with this release?" through the question tool',
            "`Release <tag>`",
            "`Don't release`",
            "Only the option `Release <tag>`, chosen in that question, approves",
            "with no second confirmation",
            "release.py --tag <tag> --head <head>",
            "a time limit of 3600000 ms",
            "changed since the approved dry run",
            "give the user its `error` and its `detail`",
            "go back to step 1",
            "On any other `error`, report `error`, `detail` and `state` and stop: do not rerun",
            "stopped by its time limit is never rerun",
            "release.py --state <tag>",
            "no tag on origin, it is a failed release: report its `state` and stop",
        ],
    )
    assert "ask again, the same way" not in steps
    assert "and end your turn" not in steps
    assert "a clear yes in a later message" not in steps


def test_release_ends_on_what_became_of_its_publication() -> None:
    """The wait runs without a question, after a release and after one stopped once its tag was sent; whatever it
    finds, the release is never made again."""
    raw = _raw("sph-release")
    steps = collapsed(raw[raw.index("1. Run") :])
    _in_order(
        steps,
        [
            "On `released`, go on with step 5",
            "sent, not verified",
            "When the `error` is the failed push and `state.remote_tag` is the commit that it was pushing",
            "the release was sent: go on with step 5",
            "When it shows the tag on origin, the release was sent: go on with step 5",
            "5. Without asking, run `python SPHarness/scripts/release.py --wait <tag>`",
            "one final answer",
            "the link of each run that did not end on `success`",
            "nothing is rerun, pushed or tagged again",
        ],
    )
    last = steps[steps.index("5. Without asking") :]
    for value in ("passed", "skipped", "failed", "none", "not started", "pending", "unavailable", "without_run"):
        assert f"`{value}`" in last


def test_setup_asks_the_answers_of_a_blocker_stop_and_runs_the_one_chosen() -> None:
    result = collapsed(_raw("sph-setup-task")[_raw("sph-setup-task").index("## 4. Read the result") :])
    _in_order(
        result,
        [
            "A non-null `launch_error` is an error",
            "`Try again` starts the session",
            "next_step.py",
            "--launch",
            "`Stop here` ends the setup",
            "**Exit 3 with `answers`**: a stop on a blocker, not a failure; read",
            '`SPHarness/docs/issue-links.md`, "A setup stopped by a blocker"',
            "**Exit 3 without `answers`**",
            "print `message` as it is and stop: the phase is over",
            "**Exit 2**",
            "`Try again` goes back to step 2",
            "**Any other failure**",
            "`Try again` runs the setup again",
        ],
    )
    assert "the user runs the command they choose" not in result


def test_rules_state_the_rule_for_people() -> None:
    """`SPHarness/docs/rules.md` has its section, and names the two macros as the rule's full text in the agents."""
    rules = collapsed((HARNESS_DOCS / "rules.md").read_text(encoding="utf-8"))
    part = rules[rules.index("## Asking the user") :]
    for fragment in (
        "question tool",
        "one sensible answer",
        "numbered questions with lettered options",
        "where a rerun is safe once the cause is fixed, with the options `Try again` and `Stop here`",
        "an error that the phase must not rerun (a release that failed half-way) ends the phase",
        "`waiting_rule()`",
        "`ask_format()`",
        "A click on an option runs it, with no second confirmation",
    ):
        assert fragment in part, fragment
    # The one exception, so that the page of the epic and the rule do not contradict each other.
    assert (
        "the notice of the session that leads an epic, which tells the user what waits for them, is a plain sentence "
        "and a push to the phone, never a card, so that it never blocks that session; the questions themselves are "
        'asked on cards ([lead-epic.md](lead-epic.md), "The ledger")'
    ) in part
