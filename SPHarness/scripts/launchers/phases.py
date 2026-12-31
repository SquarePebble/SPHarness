"""The phases: the agent of each, and the two phases of each lane (single source of truth).

Both ``launchers/phase_launch.py`` (used by ``setup_task.py`` and friends) and
``next_step.py`` import this module to validate ``--next-cmd`` values and
resolve them to the ``sph-<phase>`` agent that lives under
``.claude/agents/``.

Keeping the mapping in one module makes the canonical name set
grep-able. The ``sph-<phase>`` convention (every value is
``f"sph-{key}"``) is enforced by
``SPHarness/tests/launchers/test_phase_mapping.py::test_phase_to_agent_values_match_sph_prefix``;
the mapping stays as an explicit dict so that adding a new phase
remains a single-line, reviewable change.

Which phases a lane has is said here alone, :data:`LANE_PHASES`: the
scripts and the agent templates take a next phase from it.

Public names (``PHASE_TO_AGENT``, ``PHASE_WORD``, ``phase_name``,
``phase_word``, ``resolve_agent_for_next_cmd``, ``UnknownPhaseError``, ``phase_lines``, ``deciding_line``,
``read_message``, ``WAITING_LINES``…) are intentional — they are imported across modules (``phase_launch.py``,
``next_step.py``, ``epic_ledger.py``, tests). Ruff's ``PLC2701`` would
flag underscore-prefixed names as private-import violations.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise


def phase_name(next_cmd: str) -> str:
    """A ``--next-cmd`` value as its phase name: exactly one leading ``/`` is stripped.

    ``/create-plan`` and ``create-plan`` both give ``create-plan``;
    ``//create-plan`` stays ``/create-plan``, an unknown phase — it is a
    caller bug, not a name to heal.
    """
    return next_cmd[1:] if next_cmd.startswith("/") else next_cmd


class UnknownPhaseError(ValueError):
    """Raised by ``resolve_agent_for_next_cmd`` for an unknown phase.

    Subclass of ``ValueError`` so legacy ``except ValueError`` blocks
    keep working. The ``value`` and ``known`` attributes let callers (``next_step.py``, ``setup_task.py``) write the
    ``detail`` of their JSON error without re-parsing the exception message.

    Attributes:
        value: The original ``next_cmd`` input that failed resolution
            (e.g. ``"/bogus"`` if the caller passed the slash form).
        known: The list of known phase names — what the caller should
            display as recovery hints. Accepts any ``Sequence[str]`` so
            tuple-based callers (test fixtures) don't trigger mypy
            noise.
    """

    def __init__(self, value: str, known: Sequence[str]) -> None:
        # ``known`` is normalised to ``list`` so callers can rely on
        # standard list operations (sorted, indexing) without surprise.
        known_list = list(known)
        # Comma-separated rendering reads more cleanly than ``repr(list)``.
        super().__init__(f"Unknown phase {value!r}; known phases: {', '.join(known_list)}")
        self.value = value
        self.known = known_list


# Static — phase name → agent file stem (without ``.md``). Every entry is
# ``"<phase>": f"sph-<phase>"`` by convention (pinned by a regression test
# in SPHarness/tests/launchers/test_phase_mapping.py).
PHASE_TO_AGENT: dict[str, str] = {
    "setup-task": "sph-setup-task",
    "create-plan": "sph-create-plan",
    # Bug × product lane replaces create-plan with diagnose-task.
    "diagnose-task": "sph-diagnose-task",
    "implement-task": "sph-implement-task",
    # The implement phases run the review loop on their own PR —
    # there is no separate review or verify phase.
    "implement-setup-task": "sph-implement-setup-task",
    "finish-task": "sph-finish-task",
    "release": "sph-release",
    # The move of the project to a published version of the harness, set up by /sph-update-harness.
    "update-harness": "sph-update-harness",
}

# The agents whose session keeps its whole conversation, up to the setting ``phase_context_limit``: those that discuss
# with the user or write the code, which a summary would make lose what was said or tried.
LONG_AGENTS = frozenset(
    PHASE_TO_AGENT[phase] for phase in ("create-plan", "diagnose-task", "implement-task", "implement-setup-task")
)


def resolve_agent_for_next_cmd(next_cmd: str) -> str:
    """Return the ``sph-<phase>`` agent name for a ``--next-cmd`` value.

    Accepts either the slash form (``"/create-plan"`` — what older
    callers pass) or the bare phase name (``"create-plan"``). Raises
    ``UnknownPhaseError`` (a ``ValueError`` subclass) on any unknown
    phase. There is **no** silent fallback.

    Args:
        next_cmd: ``"/create-plan"`` or ``"create-plan"`` etc.

    Returns:
        The matching agent file stem (e.g. ``"sph-create-plan"``).

    Raises:
        UnknownPhaseError: if ``next_cmd`` is not in ``PHASE_TO_AGENT``.
            The exception's ``.value`` and ``.known`` attributes carry
            the raw input and the list of accepted phases so callers
            don't have to re-parse the message.
    """
    phase = phase_name(next_cmd)
    if phase in PHASE_TO_AGENT:
        return PHASE_TO_AGENT[phase]
    raise UnknownPhaseError(next_cmd, sorted(PHASE_TO_AGENT))


# The two phases of each lane: its plan, then its implementation.
LANE_PHASES: dict[str, tuple[str, str]] = {
    "feature-product": ("create-plan", "implement-task"),
    "feature-factory": ("create-plan", "implement-setup-task"),
    "bug-product": ("diagnose-task", "implement-task"),
    "bug-factory": ("create-plan", "implement-setup-task"),
}
# What a refusal of :func:`not_of_lane` is called, the same from every script.
NOT_OF_LANE = "not a phase of the lane"


def first_phase(lane: str | None) -> str:
    """The phase after the setup, ``create-plan`` when no lane is known."""
    return LANE_PHASES[lane][0] if lane in LANE_PHASES else "create-plan"


def implement_phase(target: str | None) -> str | None:
    """The implementation phase of the lanes of ``target``; ``None`` when no target is known."""
    return next((last for lane, (_, last) in LANE_PHASES.items() if lane.partition("-")[2] == target), None)


def not_of_lane(next_cmd: str, lane: str | None) -> str | None:
    """Why the phase of a ``--next-cmd`` value is refused for a task of ``lane``; ``None`` when it is one of the
    lane's, is of no lane (``finish-task``, ``update-harness``…), or no lane is known."""
    phase = phase_name(next_cmd)
    if lane not in LANE_PHASES or phase in LANE_PHASES[lane]:
        return None
    if all(phase not in phases for phases in LANE_PHASES.values()):
        return None
    plan, implementation = LANE_PHASES[lane]
    return (
        f"{phase} is not a phase of this task: its lane is {lane}, whose phases are {plan} then {implementation}. "
        "The labels of its issue declare its lane: to change the phase, change them."
    )


# The word a session title and setup's question use for a phase
# (``<prefix>_<N> <word> <short name>``, "start the sph-plan session?"). The mapping
# is total over ``PHASE_TO_AGENT`` so that no caller needs a "no word"
# branch; the words of ``setup-task``, ``finish-task`` and ``release`` never
# appear in a title. The words are the harness's own: the sweep knows a
# leftover session by its name, so another pipeline in the same repository,
# with other words, keeps its sessions.
PHASE_WORD: dict[str, str] = {
    "setup-task": "sph-setup",
    "create-plan": "sph-plan",
    "diagnose-task": "sph-diag",
    "implement-task": "sph-implem",
    "implement-setup-task": "sph-implem",
    "finish-task": "sph-finish",
    "release": "sph-release",
    "update-harness": "sph-update",
}


def phase_word(next_cmd: str) -> str:
    """The word of :data:`PHASE_WORD` for a ``--next-cmd`` value; ``UnknownPhaseError`` like
    ``resolve_agent_for_next_cmd``."""
    phase = phase_name(next_cmd)
    if phase in PHASE_WORD:
        return PHASE_WORD[phase]
    raise UnknownPhaseError(next_cmd, sorted(PHASE_TO_AGENT))


# How the first line of a message of a led phase opens (SPHarness/docs/led-phase.md, "The messages").
_PHASE_LINE = "[phase: "
# Those after which the phase waits for its orchestrator; the others say who leads it.
REPORT_LINE = "[phase: report]"
WAITING_LINES = frozenset({"[phase: question]", REPORT_LINE})


def phase_lines(text: str) -> list[str]:
    """The lines of ``text`` that open a message of a led phase, ``[phase: question]``, ``[phase: report]``…, each up
    to its bracket. Any line may: the phase may say something before."""
    return [f"{line.partition(']')[0]}]" for line in text.splitlines() if line.startswith(_PHASE_LINE)]


def deciding_line(text: str) -> str | None:
    """The line of :func:`phase_lines` that says what the message ``text`` is: the last one after which the phase
    waits, else the last one; ``None`` when it has none."""
    lines = phase_lines(text)
    return next((line for line in reversed(lines) if line in WAITING_LINES), lines[-1] if lines else None)


# What a question may block, the strongest first, and what makes one always the user's.
BLOCKS = ("merge", "pull-request")
ALWAYS_USER = ("issue", "publication", "principle", "surface", "merge")
_WHOSE = {"the user's": "user", "the orchestrator's": "orchestrator"}
# The lines of a question that are not its words nor its options: why it is asked, what the phase recommends, then whose
# it is.
WHY_ASKED = "Why asked:"
_STORYS_CHOICE = "Story's choice:"
_RECOMMENDS = ("Recommended:", _STORYS_CHOICE)
_AFTER_OPTIONS = (WHY_ASKED, *_RECOMMENDS, "Whose:", "Blocks:", "Always the user's:")
# The letters of the options that a card can hold.
LETTERS = "ABCD"
# What starts an option: its letter, in bold or in brackets, with a point, a colon or a dash; or the mark of a list. A
# letter alone is a word.
_OPTION = re.compile(r"(?:[*_(\[]*[A-Z](?:[*_]*[.:)\]]+[*_]*|[*_]+|[*_]*\s*[:—–-])|[-*•])\s")
_NUMBERED = re.compile(r"^(\d+)\.(?!\d)[ \t]*", re.MULTILINE)


@dataclass(frozen=True)
class Question:
    """One question of a message, ``text`` being what the phase sent, without its number."""

    number: int
    text: str
    whose: str
    blocks: str | None = None
    always_user: str | None = None


@dataclass(frozen=True)
class Message:
    """A message after which a led phase waits: ``kind``, ``"question"`` or ``"report"``; ``phase``, the one that its
    line names, if any. For a question, ``context``, what it says before the first one, and ``questions``; or
    ``problem``, why they cannot be read, with neither."""

    kind: str
    phase: str | None
    context: str | None = None
    questions: tuple[Question, ...] = ()
    problem: str | None = None


def read_message(text: str) -> Message | None:
    """The message ``text`` of a phase, read as ``SPHarness/docs/led-phase.md``, "The messages", writes it; ``None``
    when no line of it is a question's nor a report's. The questions are read whole or not at all: a part left out
    would be lost."""
    decides = deciding_line(text)
    if decides not in WAITING_LINES:
        return None
    lines = text.splitlines()
    at = max(index for index, line in enumerate(lines) if line.startswith(decides))
    phase = lines[at][len(decides) :].partition("·")[0].strip() or None
    if decides == REPORT_LINE:
        return Message("report", phase)
    asked = "\n".join(lines[at + 1 :])
    found = list(_NUMBERED.finditer(asked))
    numbers = [int(each[1]) for each in found]
    try:
        # They need not start at 1 nor follow each other: some of the questions may be answered already.
        if not found or any(after <= before for before, after in pairwise([0, *numbers])):
            raise ValueError(
                "its questions are not all numbered at the start of a line, in growing order from 1 or more"
            )
        before = "\n".join([*lines[:at], *asked[: found[0].start()].splitlines()]).strip()
        if any(line.startswith("Whose:") for line in _lines(before)):
            raise ValueError(f"a line `Whose:` stands before question {numbers[0]}, the first one that can be read")
        ends = [*(each.start() for each in found[1:]), len(asked)]
        questions = tuple(
            _question(int(each[1]), asked[each.end() : end].strip()) for each, end in zip(found, ends, strict=True)
        )
    except ValueError as exc:
        return Message("question", phase, problem=str(exc))
    return Message("question", phase, before or None, questions)


def _question(number: int, text: str) -> Question:
    """The question ``text``; ``ValueError`` when a line of its form is missing, there twice, or of an unknown value."""

    lines = _lines(text)

    def value(name: str, known: Sequence[str]) -> str | None:
        # The value, then its reason, after whatever punctuation.
        said = [line.removeprefix(name).strip() for line in lines if line.startswith(name)]
        given = [next((one for one in known if re.match(rf"{one}(?![\w-])", each)), None) for each in said]
        if len(given) > 1 or None in given:
            raise ValueError(f"question {number}: one line `{name}` at most, its value one of: {', '.join(known)}")
        return given[0] if given else None

    whose = value("Whose:", tuple(_WHOSE))
    if whose is None:
        raise ValueError(f"question {number} has no line `Whose:`")
    return Question(number, text, _WHOSE[whose], value("Blocks:", BLOCKS), value("Always the user's:", ALWAYS_USER))


def _lines(text: str) -> list[str]:
    """The lines of ``text``, their curly apostrophes made straight: a phase may write either."""
    return [line.strip().replace("\u2019", "'") for line in text.splitlines()]


def same_text(one: str, other: str) -> bool:
    """Whether two texts are the same, spaces and the form of the apostrophes aside."""
    return " ".join(_lines(one)).split() == " ".join(_lines(other)).split()


def without_ending(text: str) -> str:
    """The text of a question without what ends its message, which the text of the last one holds: what follows a
    blank line after the last line of its form."""
    lines = _lines(text)
    form = [index for index, line in enumerate(lines) if line.startswith(_AFTER_OPTIONS)]
    if not form:
        return text
    return "\n".join(lines[: next((index for index in range(form[-1], len(lines)) if not lines[index]), len(lines))])


def _recommended(text: str) -> str | None:
    """The option that the text of a question recommends, without the reason that follows its dash; ``None`` when it is
    missing, given twice or empty."""
    said = [line.partition(":")[2] for line in _lines(text) if line.startswith(_RECOMMENDS)]
    return re.split(r"\s[—–-]\s", said[0].strip())[0].strip(" .") or None if len(said) == 1 else None


def same_recommendation(one: str, other: str) -> bool:
    """Whether two texts of a question recommend the same option, whatever its reason. One whose recommendation cannot
    be read recommends nothing that can be compared."""
    recommended = _recommended(one)
    return recommended is not None and recommended == _recommended(other)


def recommended_letter(text: str) -> str | None:
    """The letter, among the four that a card can hold, of the one option that the text of a question recommends;
    ``None`` when it names none by its letter, or several."""
    recommended = _recommended(text) or ""
    named = re.findall(r"(?<!\w)[A-Z](?!\w)", recommended)
    opens = re.match(rf"[{LETTERS}](?:$|\s*[.,;:()])", recommended)
    return recommended[0] if opens and len(named) == 1 else None


def has_storys_choice(text: str) -> bool:
    """Whether the text of a question gives the story's option: one of an alignment check."""
    return any(line.startswith(_STORYS_CHOICE) for line in _lines(text))


def same_question(one: str, other: str) -> bool:
    """Whether two texts are the same question: the same words and the same options, spaces, the form of the
    apostrophes and the line that says why it is asked aside."""

    def asked(text: str) -> str:
        kept = []
        why = False  # in the reason, which may go on over several lines: up to an option or a blank line
        for line in _lines(text):
            why = line.startswith(WHY_ASKED) or (why and bool(line) and not _OPTION.match(line))
            if line.startswith(_AFTER_OPTIONS) and not line.startswith(WHY_ASKED):
                break
            if not why:
                kept.append(line)
        return "\n".join(kept)

    return same_text(asked(one), asked(other))
