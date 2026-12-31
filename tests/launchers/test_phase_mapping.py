"""Phase-name → agent-name mapping (single source of truth).

Lives in ``SPHarness/scripts/launchers/phases.py`` and is imported by both
``phase_launch.py`` and ``next_step.py``. The mapping covers every phase the
pipeline knows about; ``resolve_agent_for_next_cmd`` accepts either
the slash form (``"/create-plan"``) or the bare phase name and raises
``ValueError`` for anything it does not know.
"""

from __future__ import annotations

from pathlib import Path

import pytest


def test_phase_to_agent_values_match_sph_prefix() -> None:
    """Every value is ``sph-<key>`` — the static-agent file convention."""
    from launchers.phases import PHASE_TO_AGENT  # type: ignore[import-not-found]

    for phase, agent in PHASE_TO_AGENT.items():
        assert agent == f"sph-{phase}", f"Expected mapping {phase!r} → 'sph-{phase}', got {agent!r}"


def test_resolve_bare_phase_name() -> None:
    """Bare phase name resolves to the sph-prefixed agent."""
    from launchers.phases import PHASE_TO_AGENT, resolve_agent_for_next_cmd  # type: ignore[import-not-found]

    for phase in PHASE_TO_AGENT:
        assert resolve_agent_for_next_cmd(phase) == f"sph-{phase}"


def test_resolve_slash_phase_name() -> None:
    """Slash form (back-compat for callers that pass /create-plan)."""
    from launchers.phases import PHASE_TO_AGENT, resolve_agent_for_next_cmd  # type: ignore[import-not-found]

    for phase in PHASE_TO_AGENT:
        assert resolve_agent_for_next_cmd(f"/{phase}") == f"sph-{phase}"


@pytest.mark.parametrize("bogus", ["foo", "/nope", "/"])
def test_resolve_unknown_phase_raises(bogus: str) -> None:
    """Unknown phase raises ValueError naming the value and listing known phases.

    Note: the empty string ``""`` is intentionally excluded from this
    parametrise list. It would make
    ``bogus in msg`` vacuously true (every string contains ``""``),
    silently masking a regression in error-message formatting. The
    empty-input invariant is pinned at the CLI layer instead by
    ``test_empty_or_whitespace_next_cmd_rejected``
    in ``test_next_step_cli.py``.
    """
    from launchers.phases import (  # type: ignore[import-not-found]
        PHASE_TO_AGENT,
        resolve_agent_for_next_cmd,
    )

    with pytest.raises(ValueError) as excinfo:
        resolve_agent_for_next_cmd(bogus)

    msg = str(excinfo.value)
    # The message must name the invalid value AND list known phases (so the
    # user can see what they meant to type).
    assert repr(bogus) in msg or bogus in msg
    for phase in PHASE_TO_AGENT:
        assert phase in msg


def test_resolve_strips_only_leading_slash() -> None:
    """``//create-plan`` is not valid — we strip exactly one leading slash."""
    from launchers.phases import resolve_agent_for_next_cmd  # type: ignore[import-not-found]

    with pytest.raises(ValueError):
        resolve_agent_for_next_cmd("//create-plan")


def test_resolve_raises_unknown_phase_error_specifically() -> None:
    """``resolve_agent_for_next_cmd`` raises ``UnknownPhaseError``, not plain ``ValueError``."""
    from launchers.phases import (  # type: ignore[import-not-found]
        UnknownPhaseError,
        resolve_agent_for_next_cmd,
    )

    with pytest.raises(UnknownPhaseError) as excinfo:
        resolve_agent_for_next_cmd("bogus-phase")
    assert excinfo.value.value == "bogus-phase"
    assert "create-plan" in excinfo.value.known


def test_every_phase_has_a_word() -> None:
    """Every phase has the word its session titles and buttons use."""
    from launchers.phases import PHASE_TO_AGENT, PHASE_WORD, phase_word  # type: ignore[import-not-found]

    assert set(PHASE_WORD) == set(PHASE_TO_AGENT)
    assert PHASE_WORD == {
        "setup-task": "sph-setup",
        "create-plan": "sph-plan",
        "diagnose-task": "sph-diag",
        "implement-task": "sph-implem",
        "implement-setup-task": "sph-implem",
        "finish-task": "sph-finish",
        "release": "sph-release",
        "update-harness": "sph-update",
    }
    assert phase_word("/implement-setup-task") == "sph-implem"
    assert phase_word("create-plan") == "sph-plan"


def test_phase_word_refuses_an_unknown_phase() -> None:
    from launchers.phases import UnknownPhaseError, phase_word  # type: ignore[import-not-found]

    with pytest.raises(UnknownPhaseError) as info:
        phase_word("/bogus")
    assert info.value.value == "/bogus"


# --------------------------------------------------------------------------- #
# A message of a led phase
# --------------------------------------------------------------------------- #


_TWO = """The plan is pushed. The steps:
1. read
2. write

[phase: question] create-plan · #10
From the user: they want it short.
1. Keep the cache?
   A. Keep it — faster
   Why asked: the build is slow without it
   Recommended: A — measured
   Whose: the user's — a choice of taste
   Always the user's: surface
2. Finish the task?

   Whose: the orchestrator\u2019s. One answer.
   Blocks: merge
   Always the user's: merge

Not clear? Answer "explain"."""


def test_a_question_message_is_read() -> None:
    """From its form line on: a list numbered before it is of what the phase says, as is what the user said."""
    from launchers.phases import Question, read_message  # type: ignore[import-not-found]

    message = read_message(_TWO)
    assert message is not None
    assert (message.kind, message.phase, message.problem) == ("question", "create-plan", None)
    assert message.context == (
        "The plan is pushed. The steps:\n1. read\n2. write\n\nFrom the user: they want it short."
    )
    first, second = message.questions
    assert first == Question(
        1,
        "Keep the cache?\n   A. Keep it — faster\n   Why asked: the build is slow without it\n"
        "   Recommended: A — measured\n   Whose: the user's — a choice of taste\n   Always the user's: surface",
        "user",
        None,
        "surface",
    )
    assert (second.number, second.whose, second.blocks, second.always_user) == (2, "orchestrator", "merge", "merge")
    assert second.text.startswith("Finish the task?") and second.text.endswith('"explain".')


_LEFT = """Your answer to question 1 is recorded. One correction: the link that I gave before was the wrong one.

[phase: question] create-plan · #10
2. Last check before the implementation, question 2 of 3. Where is the setting kept?
   A. In the file of the project — seen by all
   B. In a local file — seen by one
   Story's choice: A
   Whose: the user's — where a setting of theirs lives
3. Last check before the implementation, question 3 of 3. Is the old name still read?
   A. Yes — nothing breaks
   B. No — one name only
   Story's choice: B
   Whose: the user's — it changes what they type

Story: written, reviewed · Branch: pushed"""


def test_the_questions_left_after_a_partial_answer_are_read_under_their_numbers() -> None:
    from launchers.phases import read_message  # type: ignore[import-not-found]

    message = read_message(_LEFT)
    assert message is not None and message.problem is None
    assert [question.number for question in message.questions] == [2, 3]
    assert message.context == _LEFT.partition("\n\n")[0]


def test_the_last_form_line_that_waits_decides() -> None:
    from launchers.phases import read_message  # type: ignore[import-not-found]

    given = read_message(
        "[phase: given back]\n[phase: question] implement-task · #10\n1. Go?\n   Whose: the user's — x"
    )
    assert given is not None and given.kind == "question" and given.context == "[phase: given back]"
    report = read_message("[phase: question] create-plan · #1\n1. a\n[phase: report] create-plan · #1\nDone.")
    assert report is not None and report.kind == "report" and report.questions == ()
    assert read_message("[phase: user leads] create-plan · #1 · this phase") is None
    assert read_message("The reviewers run.") is None


def test_a_question_is_the_same_whatever_its_spaces_its_apostrophes_and_its_recommendation() -> None:
    from launchers.phases import same_question  # type: ignore[import-not-found]

    one = "Keep the user's cache?\n   A. Yes\n   Story's choice: A — fast\n   Whose: the user's — x"
    assert same_question(one, "Keep the user\u2019s  cache?\nA. Yes\nStory\u2019s choice: B — small")
    assert not same_question(one, one.replace("A. Yes", "A. No"))
    # Why it is asked does not count either, wherever the line stands: the options after it still do.
    why = "\n   Why asked: the build is slow"
    for before in ("\n   Story's", "\n   A. Yes"):
        asked = one.replace(before, f"{why}{before}")
        assert same_question(one, asked) and same_question(asked, asked.replace("slow", "slow, and often stale"))
        assert not same_question(asked, asked.replace("A. Yes", "A. No"))
        wrapped = asked.replace("slow", "slow,\n   and often stale")
        assert same_question(one, wrapped) and not same_question(wrapped, wrapped.replace("A. Yes", "A. No"))
    # The options that stand after it, whatever their form.
    for option in ("A) {}", "**A.** {}", "**A** {}", "(A) {}", "A: {}", "A : {}", "**A** : {}", "A — {}", "- {}"):
        asked = f"Keep the cache?\n   Why asked: it is slow\n   {option}\n   Recommended: A\n   Whose: the user's — x"
        assert not same_question(asked.format("Yes"), asked.format("No")), option
    more = "Keep the cache?\n   Why asked: it is slow.\n   A {} build hides it\n   A. Yes\n   Whose: the user's — x"
    assert same_question(more.format("fast"), more.format("long"))


@pytest.mark.parametrize(
    ("line", "letter"),
    [
        ("Recommended: A", "A"),
        ("Recommended: B — measured", "B"),
        ("Story\u2019s choice: C. Keep it — measured", "C"),
        ("Recommended: A, with a test — measured", "A"),
        ("Recommended: A local file — seen by one", None),
        ("Recommended: A, B and D — together", None),
        ("Recommended: A, and B for the old files — both are needed", None),
        ("Recommended: E — the fifth one", None),  # a card has four options at most
        ("Recommended: neither", None),
        ("Whose: the user's — a taste", None),
        ("Recommended: A\nRecommended: B", None),
    ],
)
def test_the_letter_that_a_question_recommends(line: str, letter: str | None) -> None:
    from launchers.phases import recommended_letter  # type: ignore[import-not-found]

    assert recommended_letter(f"Keep the cache?\n   A. Yes\n   {line}") == letter


@pytest.mark.parametrize(
    "asked",
    [
        "Which one?\n   Whose: the user's — x",
        "Which one?\n   Whose: the user's — x\n1. And this?\n   Whose: the user's — x",
        "1. Which one?\n   Whose: the user's — x\n[phase: question] create-plan · #10\n"
        "2. And this?\n   Whose: the user's — x",
        "2. Which one?\n   Whose: the user's — x\n1. And this?\n   Whose: the user's — x",
        "1. Which one?\n   Whose: the user's — x\n1. And this?\n   Whose: the user's — x",
        "1. Which one?\n   A. This",
        "1. Which one?\n   Whose: nobody's — x",
        "1. Which one?\n   Whose: the user's — x\n   Whose: the orchestrator's — x",
        "1. Which one?\n   Whose: the user's — x\n   Blocks: a release",
        "1. Which one?\n   Whose: the user's — x\n   Always the user's: money",
    ],
    ids=[
        "no number",
        "the first with no number",
        "the first under an earlier form line",
        "going back",
        "twice",
        "no whose",
        "whose?",
        "two whose",
        "blocks?",
        "always?",
    ],
)
def test_a_question_message_that_cannot_be_read_says_why(asked: str) -> None:
    from launchers.phases import read_message  # type: ignore[import-not-found]

    message = read_message(f"[phase: question] create-plan · #10\n{asked}")
    assert message is not None and message.problem and message.questions == ()


def test_the_page_gives_the_form_that_is_read(harness_alone: Path) -> None:
    """A phase writes its message as the page shows it: the values of its form are those that the parser knows."""
    from launchers.phases import ALWAYS_USER, BLOCKS  # type: ignore[import-not-found]

    page = (harness_alone / "SPHarness/docs/led-phase.md").read_text(encoding="utf-8")
    assert f"\n   Blocks: <{' | '.join(BLOCKS)}>\n" in page
    assert f"\n   Always the user's: <{' | '.join(ALWAYS_USER)}>\n" in page
