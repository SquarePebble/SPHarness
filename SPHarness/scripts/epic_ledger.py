#!/usr/bin/env python3
"""The ledger of an epic: what is under way between the user and the session that leads it.

Usage::

    SPHarness/sph SPHarness/scripts/epic_ledger.py <command> --issue <E> [options]

Run it from any checkout. It is the one writer of ``docs/epics/<prefix>-<E>/ledger.json``,
``{"version": 1, "epic": <E>, "entries": [...]}``, with ``words`` once they are recorded, and prints one JSON object. The page
``SPHarness/docs/lead-epic.md``, "The ledger", says when each command is run. What the phases asked and
reported is recorded by the watch, ``epic_watch.py``, through :func:`record`: no command types it again.

**Where.** It writes in the directory where the documents are edited, opened
as ``epic_docs.py open`` opens it, and neither commits nor pushes:
``epic_docs.py push`` does, and the next write opens the directory again. It
reads that directory when it is there; else the branch of the documents' open
pull request, where the base refused a direct push; else the base on the
remote. A ledger that does not exist reads as empty. Where the documents' pull
request was closed unmerged and its branch holds changes of the ledger, every
command is refused, as ``epic_docs.py open`` is: the base's ledger is older. Every read and write holds
the lock of the documents, which ``epic_docs.py`` holds for ``open`` and
``push``, and a write replaces the file at once: two writers in turn lose
nothing.

**Texts.** Any of them, given as ``-``, is read from the standard input, whole but for the line break that ends it: one
for each command. The words of a phase or of the user go in by that way, in a quoted heredoc, as they are.
``explain`` and ``words`` read a JSON object there.

**Commands.** One that changes an entry answers ``{"id", "state"}``, never the
entry, which ``show --id`` gives; an instruction, which holds no ``state``, is
``sent`` or ``withdrawn``. Its text arguments are checked by the script: one that is
missing where it is required, or empty, is a refusal (exit 1).

- ``init`` → ``{"status": "created" | "exists"}``: an empty ledger, when there is none.
- ``ask --task <T> --phase create-plan|diagnose-task|implement-task|implement-setup-task|epic [--number <k>]
  --whose user|orchestrator --original <text>
  [--blocks merge|pull-request] [--always-user issue|publication|principle|surface|merge] [--same-as Q-<n>]`` →
  ``{"id", "state", "status": "added" | "known"}``. ``--original`` is the one question as the phase sent it,
  its options included. ``--number`` is its number in the phase's message: required, but for phase ``epic``
  (the orchestrator's own question about the epic), where it is ``null``. ``--whose`` is the phase's
  ``Whose:`` line, and gives the first state, ``for-user`` or ``for-orchestrator``; a question marked
  ``--always-user`` is ``for-user`` whatever it says. ``--blocks`` says what waits for the answer, never who gives it.
  ``known``: a question of the same
  task and phase, with the same words and the same options, that a phase still waits on is there already, whatever its
  spaces, its line ``Why asked:`` and what follows its options, ``Recommended:`` for instance — open, or settled with its answer not sent yet, whose
  answer is then to be sent, not asked again, but for the user's yes to "Finish the task?", never sent
  (``SPHarness/docs/lead-epic.md``, "Before a merge"). The entry takes the ``--number`` given, the phase's latest, and the marks
  given that it lacks (a mark is never taken away); a text that says something else beside its words and its options
  takes the place of the old one, kept in ``repeats``; the explanation then goes, but when only what ends the message,
  after its last question, differs; an answer not sent, whoever gave it, is dropped (kept in ``notes``), and the question
  asked again, when the option recommended is another one, or cannot be read in both texts, the reason after its dash
  aside; ``--whose user`` makes it the user's, and nothing makes it the orchestrator's again. An answer of the orchestrator's, not sent, on a question that becomes the
  user's, is dropped (kept in ``notes``), and the question goes back to the user. ``--same-as`` names
  such a question of the same task and phase that this one repeats in other words: its text is added to that entry's
  ``repeats``, as are the number and the marks, and the answer is ``known``.
- ``state --id Q-<n> [--to for-user|for-orchestrator|in-discussion] [--note <text>]
  [--blocks merge|pull-request] [--always-user issue|publication|principle|surface|merge]`` →
  ``{"id", "state"}``.
  ``--to`` is refused on a settled or withdrawn question, and ``--to for-orchestrator`` on one marked
  ``--always-user``, or that blocks a merge and whose ``whose`` is ``user``; a note is kept on any. A mark
  is added, with what it does in ``ask``, but on a question that no phase waits on any more: withdrawn, or settled and
  sent.
- ``explain --id Q-<n>``, a JSON object on the standard input → ``{"id", "state"}``: the explanation of a question, whole,
  in place of the one that it had; refused on a withdrawn one. Every key is required, no other is accepted, and no text
  is empty; ``detail`` names each key at fault. The keys: ``task``, the task named in full, which holds ``#<N>``, the
  question's, but for phase ``epic``; ``question``; ``why``; ``options``, 2 to 4 ``{"label", "does"}``, lettered A to D by
  their order; ``example`` and ``settled``, a text or ``null``; ``links``, a list of texts, which may be empty; ``view``,
  ``{"answer", "why"}``; ``my_option`` and ``phase_option``, the letter of an option or ``null``. When the phase's text
  recommends a letter, ``phase_option`` is that one.
- ``explain --guide`` → ``{"to_explain", "guide"}``: the ids that ``summary`` gives under that name, and the page
  ``SPHarness/docs/explained-cards.md``, whole: what each key must say. It writes nothing.
- ``words``, a JSON object on the standard input, or ``--english`` → ``{"status": "recorded"}``: the fixed words of the
  cards, in the user's language, in place of the old ones. The keys are those of :data:`WORDS`, which holds the English
  ones: all of them, no other, none empty.
- ``settle --id Q-<n> --by user|orchestrator --answer <text> [--rests-on <id>] [--only-answer] [--why <text>]``
  → ``{"id", "state"}``. ``--by orchestrator`` needs ``--why`` and one basis: ``--rests-on`` an order in force or a
  question that the user settled, or ``--only-answer``. A question whose ``whose`` is ``user`` takes only
  ``--rests-on``; one marked ``--always-user``, or that blocks a merge and whose ``whose`` is ``user``, is never settled
  by the orchestrator.
- ``correct --id Q-<n> --by user|orchestrator --answer <text> --reason <text> [--rests-on <id>] [--only-answer]
  [--why <text>]`` → ``{"id", "state"}``: a new answer in place of the one of a settled question, sent or not, on the
  grounds that ``settle`` asks. ``--reason`` is why the answer changed; the old answer goes to ``history``.
  ``--by orchestrator`` never replaces the user's answer. The new one is to be sent, as any answer.
- ``sent --id Q-<n>|I-<n>`` → ``{"id", "state"}``: its answer, or the instruction, reached its phase. Once per answer: a
  corrected one is sent again.
- ``withdraw --id Q-<n>|I-<n> --why <text>`` → ``{"id", "state"}``: a question that no phase waits on any more, open
  or settled with its answer not sent; or an instruction not sent. It leaves ``unsent``, never sent. A
  corrected answer whose ``history`` holds one that was sent stays ``settled``: it is still what was decided,
  a basis and open to ``correct``.
- ``instruct --task <T> --phase <phase> --text <text> --why <text> [--rests-on <id>]`` → ``{"id": "I-<n>"}``:
  an instruction that the orchestrator gives a phase on its own.
- ``order --words <text> [--task <T>]...`` → ``{"id": "O-<n>"}``: the user's own words, in force.
  ``lift --id O-<n> --why <text>`` → ``{"id", "state"}``, lifted.
- ``todo --for orchestrator|user --text <text> [--task <T>]...`` → ``{"id": "T-<n>"}``, open.
  ``done --id T-<n>|R-<n> [--note <text>]`` → ``{"id", "state"}``, done: a to-do, or a report once handled, whose text is
  then dropped.
  ``amend --id T-<n> --note <text>`` → ``{"id", "state"}``: a new note in place of the one of a done to-do, whose time
  stays; the old one goes to ``history``.
- ``summary [--task <T>]`` → ``{"for_user": {"questions", "in_discussion", "todos"}, "for_orchestrator": {"questions",
  "reports", "todos", "unsent", "to_explain"}, "orders", "notice": {"count", "by_task": [{"task", "phase", "count"}]}}``: lists of
  entries, without their ``explanation``; ``reports``, those not handled; ``unsent``, the settled questions and the
  instructions not sent; ``to_explain``, the ids of the questions for the user or in discussion that have no explanation
  yet; ``notice``, the questions for
  the user and the user's open to-dos, by task and phase, in the order :func:`queue` gives them (a to-do
  under its first task, phase ``null``). ``--task`` gives the same shape with only the entries whose ``tasks`` name
  it, other tasks beside it or not, and the orders in force that name no task; ``notice`` counts those.
- ``next [--after <id>]...`` → ``{"entry", "missing", "message", "card"}``, or ``{"entry": null}`` when nothing waits: the
  first of :func:`queue` that no ``--after`` names, one for each card shown already, answered or not. A question that
  arrived meanwhile comes first when its rank is higher. ``entry`` is without its ``explanation``. ``missing`` lists what
  is not recorded yet, ``explanation`` (never of a to-do) and ``words``: ``message`` and ``card`` are then ``null``.
  ``message``, in Markdown, is shown before the card; ``card`` is one question as the question tool takes it,
  ``{"question", "header", "multiSelect", "options": [{"label", "description"}]}``.
- ``card --id Q-<n>|T-<n>`` → what ``next`` answers, for that entry: an open to-do of the user, or a question for the
  user, in discussion or settled. Refused for any other.
- ``show [--id <id>] [--kind question|instruction|order|todo|report] [--state <state>] [--task <T>]
  [--rests-on <id>]`` → ``{"entries": [...]}``, those that pass every filter given. ``--task``: whose ``tasks`` name
  it. ``--rests-on``: the questions whose present answer, and the instructions, rest on that entry.

**An entry**: ``id``, ``kind``, ``received`` (UTC, ISO 8601), ``tasks`` (the issues it names), and by kind:

- a question: ``phase``, ``number``, ``original``, ``repeats`` (``[{"text", "at"}]``, its other texts), ``explanation``
  (``null``, or what ``explain`` read), ``whose``, ``blocks``, ``always_user``, ``state`` (``for-user``, ``for-orchestrator``,
  ``in-discussion``, ``settled``, ``withdrawn``), ``notes`` (``[{"text", "at"}]``), ``answer`` (``null``, or
  ``{"by", "text", "rests_on", "only_answer", "why", "at"}``), ``sent`` and ``withdrawn``
  (``null``, or its time; ``{"why", "at"}``), ``history``, the answers that were corrected
  (``[{"answer", "sent", "withdrawn", "reason", "at"}]``); ``context``, what its message said before its first
  question, and ``message``, the mark of the last message that held it, both ``null`` for one recorded with ``ask``. A
  message whose questions could not be read is one question, its ``number`` ``null``, that holds it whole;
- a report: ``phase``, ``text``, the whole message, ``null`` once handled, ``message``, its mark, ``state``
  (``open``, ``done``), ``done`` (``null``, or ``{"note", "at"}``);
- an instruction: ``phase``, ``text``, ``rests_on``, ``why``, ``sent``, ``withdrawn`` (``null``, or
  ``{"why", "at"}``);
- an order: ``words``, ``state`` (``in-force``, ``lifted``), ``lifted`` (``null``, or ``{"why", "at"}``);
- a to-do: ``for`` (``orchestrator``, ``user``), ``text``, ``state`` (``open``, ``done``), ``done``
  (``null``, or ``{"note", "at"}``), ``history``, the notes that were amended (``[{"done", "at"}]``).

A ``history`` has the oldest first, and its ``at`` is when the answer or the note was replaced. An entry
written before a field existed may lack it: nothing of it was corrected, it has no explanation, or no message is known;
it may hold ``rewording`` and ``view``, which the explanation replaced.

Exit codes: 0 done; 1 refused, ``{"error", "detail"}``: a guard, a missing or
empty text, an explanation or words that are not whole, an entry that has no card, an unknown id, a question already settled or withdrawn, a
correction of a question that is not settled or of the user's answer by the
orchestrator, an answer already sent, a basis that is not an order in force nor
a question the user settled, an order already lifted, a to-do or a report already done, or a to-do
still open for ``amend``, an issue that is not an epic, a ledger left in a pull
request closed unmerged; 2 bad arguments, a ledger that cannot be read or
written, or git, ``gh`` or the project's settings failed.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import textwrap
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import epic_docs  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from epic_docs import Epic, Failure  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    ALWAYS_USER,
    BLOCKS,
    LETTERS,
    has_storys_choice,
    read_message,
    recommended_letter,
    same_question,
    same_recommendation,
    same_text,
    without_ending,
)

from utils import atomic_write, get_main_worktree, last_line, run_git, strict_json  # type: ignore[import-not-found]

LEDGER = epic_docs.LEDGER
VERSION = 1
PHASES = ("create-plan", "diagnose-task", "implement-task", "implement-setup-task", "epic")
IMPLEMENTATIONS = ("implement-task", "implement-setup-task")
PLANS = ("create-plan", "diagnose-task")
PREFIXES = {"question": "Q", "instruction": "I", "order": "O", "todo": "T", "report": "R"}
QUESTION_STATES = ("for-user", "for-orchestrator", "in-discussion", "settled", "withdrawn")
CLOSED = ("settled", "withdrawn")
STATES = (*QUESTION_STATES, "in-force", "lifted", "open", "done")
# The free texts, and the commands where each is required.
TEXTS = ("original", "note", "answer", "why", "text", "words", "reason")
REQUIRED = {
    "ask": ("original",),
    "settle": ("answer",),
    "correct": ("answer", "reason"),
    "withdraw": ("why",),
    "instruct": ("text", "why"),
    "order": ("words",),
    "lift": ("why",),
    "todo": ("text",),
    "amend": ("note",),
}

# The marks, which ``state`` adds to a question that a phase still waits on.
ENTRY_CHANGES = ("blocks", "always_user")

# The page that says how an explanation is written: ``explain --guide`` gives it whole.
GUIDE = Path(__file__).resolve().parent.parent / "docs" / "explained-cards.md"
# The fixed words of a card, in English; ``words`` records those of the user's language.
WORDS = {
    "view": "My view:",
    "explain": 'Not clear? Answer "explain".',
    "my_mark": "(my view)",
    "phase_mark": "(the phase's choice)",
    "plan_mark": "(plan's choice)",
    "example": "Example:",
    "settled": "Settled by the phase itself:",
    "links": "Links:",
    "done": "Done",
    "not_yet": "Not yet",
}

Ledger = dict[str, Any]
Entry = dict[str, Any]


def _refused(error: str, detail: str) -> Failure:
    return Failure(error, detail, code=1)


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- #
# Reading and writing
# --------------------------------------------------------------------------- #


def _relative(epic: Epic) -> str:
    return f"{epic.documents}/{LEDGER}"


def _empty(epic: Epic) -> Ledger:
    return {"version": VERSION, "epic": epic.issue, "entries": []}


def _parse(text: str, where: str) -> Ledger:
    try:
        ledger = json.loads(text)
    except ValueError as exc:
        raise Failure("the ledger cannot be read", f"{where}: {exc}") from None
    if not isinstance(ledger, dict) or ledger.get("version") != VERSION or not isinstance(ledger.get("entries"), list):
        raise Failure("the ledger cannot be read", f"{where}: not a ledger of version {VERSION}")
    return ledger


def load(epic: Epic, pull_request: bool | None = None) -> Ledger:
    """The ledger as it stands: in the documents' directory, else on the remote, where a new directory would start
    from. ``pull_request`` is whether the documents have an open one, when the caller read it already. The caller
    holds :func:`epic_docs.locked`."""
    if epic_docs.is_open(epic):
        path = epic.work / _relative(epic)
        return _parse(path.read_text(encoding="utf-8"), str(path)) if path.is_file() else _empty(epic)
    commit = epic_docs.starting_point(epic, pull_request)
    where = ["-C", str(epic.main)]
    listed = run_git([*where, "ls-tree", "--name-only", commit, "--", _relative(epic)], check=False)
    if listed.returncode != 0:
        raise Failure("git ls-tree failed", last_line(listed))
    if not listed.stdout.strip():
        return _empty(epic)
    shown = run_git([*where, "show", f"{commit}:{_relative(epic)}"], check=False)
    if shown.returncode != 0:
        raise Failure("git show failed", last_line(shown))
    return _parse(shown.stdout, f"{commit[:10]}:{_relative(epic)}")


def read(epic: Epic, pull_request: bool | None = None, *, check: bool = False) -> Ledger:
    """:func:`load`, under the documents' lock. ``check``: first refuse an issue that is not an epic, unless the
    documents' directory is open, which was made for an epic only."""
    with epic_docs.locked(epic):
        if check and not epic_docs.is_open(epic):
            epic_docs.require_epic(epic)
        return load(epic, pull_request)


def _save(epic: Epic, ledger: Ledger) -> None:
    """Replace the file at once. The temporary file is beside the directory, never in it: one left by a crash would
    be pushed with the documents."""
    path = epic.work / _relative(epic)
    try:
        atomic_write(path, json.dumps(ledger, indent=2, ensure_ascii=False) + "\n", tmp_dir=epic.work.parent)
    except OSError as exc:
        raise Failure("the ledger could not be written", f"{path}: {exc}") from None


def _write(epic: Epic, change: Callable[[Ledger], tuple[dict[str, Any], bool]]) -> dict[str, Any]:
    """Open the documents' directory, apply ``change`` and save the ledger when it says so, all under the lock."""
    with epic_docs.locked(epic):
        if not epic_docs.is_open(epic):
            epic_docs.require_epic(epic)
            epic_docs.open_documents(epic, epic_docs.starting_point(epic))
        ledger = load(epic)
        answer, changed = change(ledger)
        if changed:
            _save(epic, ledger)
    return answer


# --------------------------------------------------------------------------- #
# Entries
# --------------------------------------------------------------------------- #


def _number(entry: Entry) -> int:
    return int(str(entry["id"]).split("-", 1)[1])


def _add(ledger: Ledger, kind: str, tasks: list[int], **fields: Any) -> Entry:
    numbers = [_number(entry) for entry in ledger["entries"] if entry["kind"] == kind]
    entry = {"id": f"{PREFIXES[kind]}-{max(numbers, default=0) + 1}", "kind": kind, "received": _now(), "tasks": tasks}
    entry.update(fields)
    ledger["entries"].append(entry)
    return entry


def _find(ledger: Ledger, entry_id: str, *kinds: str) -> Entry:
    found = next((entry for entry in ledger["entries"] if entry["id"] == entry_id), None)
    if found is None or (kinds and found["kind"] not in kinds):
        what = " or ".join(kinds) if kinds else "entry"
        raise _refused("unknown id", f"no {what} {entry_id} in the ledger")
    return found


def _waits(question: Entry) -> bool:
    """Whether a phase still waits on the question: open, or settled with its answer neither sent yet nor withdrawn. A
    question of the orchestrator's own about the epic goes to no phase."""
    if question["state"] not in CLOSED:
        return True
    unsent = question["sent"] is None and question["withdrawn"] is None
    return question["state"] == "settled" and unsent and question["phase"] != "epic"


def _users(question: Entry) -> bool:
    """Whether only the user may answer the question: one marked so, or one of theirs that a merge waits for."""
    return question["always_user"] is not None or (question["blocks"] == "merge" and question["whose"] == "user")


def _open_question(ledger: Ledger, entry_id: str) -> Entry:
    question = _find(ledger, entry_id, "question")
    if question["state"] in CLOSED:
        raise _refused(f"the question is {question['state']}", f"{entry_id} is {question['state']} already")
    return question


def _basis(ledger: Ledger, entry_id: str) -> None:
    """Refused unless ``entry_id`` is an order in force or a question that the user settled."""
    entry = _find(ledger, entry_id)
    if entry["kind"] == "order" and entry["state"] == "in-force":
        return
    if entry["kind"] == "question" and entry["state"] == "settled" and entry["answer"]["by"] == "user":
        return
    detail = f"{entry_id} is neither an order in force nor a question that the user settled"
    raise _refused("not a basis", detail)


def _rank(question: Entry) -> int:
    """The place of a question in the order the user is asked."""
    if question["blocks"] == "merge":
        return 0
    if question["blocks"] == "pull-request":
        return 1
    if question["phase"] in IMPLEMENTATIONS:
        return 2
    if question["phase"] in PLANS:
        return 3
    return 4


def _key(entry: Entry) -> tuple[int, int, str, int]:
    if entry["kind"] == "question":
        return (0, _rank(entry), entry["received"], _number(entry))
    return (1, 0, entry["received"], _number(entry))


def queue(ledger: Ledger) -> list[Entry]:
    """What waits for the user, in the order they are asked: a question that blocks a merge, then one that blocks a
    pull request, the implementations', the plans' and diagnoses', the orchestrator's own about the epic; then the
    user's open to-dos. The oldest first within each."""
    waiting = [
        entry
        for entry in ledger["entries"]
        if (entry["kind"] == "question" and entry["state"] == "for-user")
        or (entry["kind"] == "todo" and entry["for"] == "user" and entry["state"] == "open")
    ]
    return sorted(waiting, key=_key)


# --------------------------------------------------------------------------- #
# The commands that write
# --------------------------------------------------------------------------- #


def _take_back(question: Entry, why: str) -> None:
    """Drop the answer of a settled question, not sent yet, as only a question that a phase waits on is changed: it is
    kept in the notes with ``why``, and the question goes back to who answers it, the user when the answer was theirs."""
    answer = question["answer"]
    note = f"The {answer['by']}'s answer, {answer['text']!r}, was dropped before it was sent: {why}."
    question["notes"].append({"text": note, "at": _now()})
    question["answer"] = None
    question["state"] = "for-user" if answer["by"] == "user" else _first_state(question)


def _first_state(question: Entry) -> str:
    return "for-user" if question["whose"] == "user" or _users(question) else "for-orchestrator"


def _mark(question: Entry, blocks: str | None, always_user: str | None, whose: str | None = None) -> None:
    """Add the marks given that the question lacks; one is never taken away, nor is a question that is the user's. One
    that they, or ``whose``, make the user's goes back to the user."""
    becomes = whose == "user" and question["whose"] == "orchestrator"
    if becomes:
        question["whose"] = "user"
    if blocks is not None and (question["blocks"] is None or BLOCKS.index(blocks) < BLOCKS.index(question["blocks"])):
        question["blocks"] = blocks
    if always_user is not None and question["always_user"] is None:
        question["always_user"] = always_user
    users = becomes or _users(question)
    if users and question["state"] == "for-orchestrator":
        question["state"] = "for-user"
    if users and question["state"] == "settled" and question["answer"]["by"] == "orchestrator":
        _take_back(question, "the question is now the user's")


def _repeat(question: Entry, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    """A question received again: it takes the number of the phase's latest message, which the answer names, and the
    marks it carries that the entry lacks. ``known``, and whether the entry changed."""
    before = copy.deepcopy(question)
    if args.number is not None:
        question["number"] = args.number
    if args.same_as is None:
        _replace(question, args.original)
    _mark(question, args.blocks, args.always_user, args.whose)
    return {"id": question["id"], "state": question["state"], "status": "known"}, question != before


def _replace(question: Entry, text: str) -> None:
    """``text``, the same question asked again, takes the place of the old one, kept in ``repeats``, when it differs by
    more than its spaces and the form of its apostrophes: by what the phase recommends, or
    says of it. The explanation, which rests on the old one, then goes, but for a difference in what ends the message
    alone. An answer not sent goes with it only when the phase no longer recommends the same option."""
    if same_text(question["original"], text):
        return
    question["repeats"].append({"text": question["original"], "at": _now()})
    if not same_text(without_ending(question["original"]), without_ending(text)):
        question["explanation"] = None
        if question["state"] == "settled" and not same_recommendation(question["original"], text):
            _take_back(question, "the phase asked the question again and no longer recommends the same option")
    question["original"] = text


def _add_question(ledger: Ledger, task: int, **fields: Any) -> Entry:
    question = {
        "phase": None, "number": None, "original": None, "repeats": [], "explanation": None,
        "whose": "user", "blocks": None, "always_user": None, "state": None, "notes": [], "answer": None,
        "sent": None, "withdrawn": None, "history": [], "context": None, "message": None, **fields,
    }  # fmt: skip
    if question["state"] is None:
        question["state"] = _first_state(question)
    return _add(ledger, "question", [task], **question)


def _asked_already(
    ledger: Ledger, task: int, phase: str | None, number: int | None, text: str, mark: str | None = None
) -> Entry | None:
    """The question that ``text`` asks again: one of the same task and phase that the phase still waits on, not of the
    same message, ``mark``. A message that could not be read, which has no ``number``, is compared whole."""
    whole = number is None and phase != PHASES[-1]
    for entry in ledger["entries"]:
        if entry["kind"] != "question" or (entry["tasks"][:1], entry["phase"]) != ([task], phase):
            continue
        if (mark is not None and entry.get("message") == mark) or (entry["number"] is None) != (number is None):
            continue
        same = entry["original"].strip() == text.strip() if whole else same_question(entry["original"], text)
        if same and _waits(entry):
            return entry
    return None


def _ask(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    if args.same_as is not None:
        target = _find(ledger, args.same_as, "question")
        if not _waits(target):
            raise _refused(f"the question is {target['state']}", f"no phase waits on {args.same_as} any more")
        if (target["tasks"][:1], target["phase"]) != ([args.task], args.phase):
            raise _refused("not the same question", f"{args.same_as} is a question of another task or phase")
        target["repeats"].append({"text": args.original, "at": _now()})
        return _repeat(target, args)[0], True
    known = _asked_already(ledger, args.task, args.phase, args.number, args.original)
    if known is not None:
        return _repeat(known, args)
    entry = _add_question(
        ledger,
        args.task,
        phase=args.phase,
        number=args.number,
        original=args.original,
        whose=args.whose,
        blocks=args.blocks,
        always_user=args.always_user,
    )
    return {"id": entry["id"], "state": entry["state"], "status": "added"}, True


def _told(entry: Entry) -> dict[str, Any]:
    """What a command that changes ``entry`` answers: who typed it needs no more. An instruction holds no ``state``."""
    if entry["kind"] == "instruction":
        return {"id": entry["id"], "state": "sent" if entry.get("withdrawn") is None else "withdrawn"}
    return {"id": entry["id"], "state": entry["state"]}


def _state(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    question = _find(ledger, args.id, "question")
    if any(getattr(args, name) is not None for name in ENTRY_CHANGES):
        if not _waits(question):
            raise _refused(f"the question is {question['state']}", f"no phase waits on {args.id} any more")
        _mark(question, args.blocks, args.always_user)
    if args.to is not None:
        question = _open_question(ledger, args.id)
        if args.to == "for-orchestrator" and _users(question):
            mark = question["always_user"] or "a merge"
            raise _refused("always the user's", f"{args.id} is about {mark}: it stays with the user")
        question["state"] = args.to
    if args.note is not None:
        question["notes"].append({"text": args.note, "at": _now()})
    return _told(question), True


def _answer(ledger: Ledger, question: Entry, args: argparse.Namespace) -> dict[str, Any]:
    """The answer that ``settle`` or ``correct`` writes; refused when it is given in the user's place without its
    ground."""
    if args.by == "orchestrator":
        if _users(question):
            mark = question["always_user"] or "a merge"
            raise _refused("always the user's", f"{args.id} is about {mark}: only the user answers it")
        if question["whose"] == "user" and args.rests_on is None:
            detail = f"the phase said {args.id} is the user's: answer it only on an entry that settles it, --rests-on"
            raise _refused("the user's question", detail)
        if args.rests_on is not None:
            _basis(ledger, args.rests_on)
    return {
        "by": args.by,
        "text": args.answer,
        "rests_on": args.rests_on,
        "only_answer": args.only_answer,
        "why": args.why,
        "at": _now(),
    }


def _settle(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    question = _open_question(ledger, args.id)
    question["answer"] = _answer(ledger, question, args)
    question["state"] = "settled"
    return _told(question), True


def _correct(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    """A new answer to a settled question, to be sent again; the old one is kept in the history."""
    question = _find(ledger, args.id, "question")
    if question["state"] != "settled":
        detail = f"{args.id} is {question['state']}: only a settled answer is corrected"
        raise _refused(f"the question is {question['state']}", detail)
    if args.by == "orchestrator" and question["answer"]["by"] == "user":
        raise _refused("the user's answer", f"the user answered {args.id}: only they correct it")
    answer = _answer(ledger, question, args)
    old = {key: question[key] for key in ("answer", "sent", "withdrawn")}
    question.setdefault("history", []).append({**old, "reason": args.reason, "at": _now()})
    question.update(answer=answer, sent=None, withdrawn=None)
    return _told(question), True


def _sent(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    entry = _find(ledger, args.id, "question", "instruction")
    if entry["kind"] == "question" and (entry["state"] != "settled" or entry["phase"] == "epic"):
        why = "no phase waits on it" if entry["phase"] == "epic" else f"it is {entry['state']}, not settled"
        raise _refused("nothing to send", f"{args.id}: {why}")
    if entry.get("withdrawn") is not None:
        raise _refused("nothing to send", f"{args.id} was withdrawn: no phase waits on it")
    if entry["sent"] is not None:
        raise _refused("sent already", f"{args.id} was sent at {entry['sent']}")
    entry["sent"] = _now()
    return _told(entry), True


def _withdraw(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    """A question, or an instruction, that no phase waits on any more: open, or settled and not sent. A corrected answer
    whose phase had received an earlier one stays settled: it is still what was decided."""
    entry = _find(ledger, args.id, "question", "instruction")
    if entry["kind"] == "question":
        if not _waits(entry):
            raise _refused(f"the question is {entry['state']}", f"no phase waits on {args.id}: nothing to withdraw")
        if entry["state"] != "settled" or all(old["sent"] is None for old in entry.get("history", [])):
            entry["state"] = "withdrawn"
    elif entry["sent"] is not None or entry.get("withdrawn") is not None:
        why = f"it was sent at {entry['sent']}" if entry["sent"] is not None else "it was withdrawn already"
        raise _refused("nothing to withdraw", f"{args.id}: {why}")
    entry["withdrawn"] = {"why": args.why, "at": _now()}
    return _told(entry), True


def _instruct(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    if args.rests_on is not None:
        _basis(ledger, args.rests_on)
    entry = _add(
        ledger,
        "instruction",
        [args.task],
        phase=args.phase,
        text=args.text,
        rests_on=args.rests_on,
        why=args.why,
        sent=None,
        withdrawn=None,
    )
    return {"id": entry["id"]}, True


def _order(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    entry = _add(ledger, "order", list(args.task), words=args.words, state="in-force", lifted=None)
    return {"id": entry["id"]}, True


def _lift(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    order = _find(ledger, args.id, "order")
    if order["state"] != "in-force":
        raise _refused("the order is lifted", f"{args.id} was lifted already")
    order["state"] = "lifted"
    order["lifted"] = {"why": args.why, "at": _now()}
    return _told(order), True


def _todo(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    entry = _add(ledger, "todo", list(args.task), text=args.text, state="open", done=None, history=[])
    entry["for"] = args.for_
    return {"id": entry["id"]}, True


def _done(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    entry = _find(ledger, args.id, "todo", "report")
    if entry["state"] != "open":
        raise _refused("done already", f"{args.id} is done already")
    entry["state"] = "done"
    entry["done"] = {"note": args.note, "at": _now()}
    if entry["kind"] == "report":
        entry["text"] = None  # the conversation of its phase and its story keep the rest
    return _told(entry), True


def _amend(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    """A new note for a done to-do, whose time stays; the old one is kept in the history."""
    todo = _find(ledger, args.id, "todo")
    if todo["state"] != "done":
        raise _refused("the to-do is open", f"{args.id} is not done: it has no note to amend")
    old = todo["done"]
    todo.setdefault("history", []).append({"done": old, "at": _now()})
    todo["done"] = {"note": args.note, "at": old["at"]}
    return _told(todo), True


# --------------------------------------------------------------------------- #
# The explanations
# --------------------------------------------------------------------------- #


def _given_object(verb: str) -> dict[str, Any]:
    """The JSON object of the standard input."""
    try:
        given = strict_json(sys.stdin.read())
    except ValueError as exc:
        raise _refused("not a JSON object", f"{verb} reads a JSON object on the standard input: {exc}") from None
    if not isinstance(given, dict):
        raise _refused("not a JSON object", f"{verb} reads a JSON object on the standard input")
    return given


def _keys(given: Any, keys: Sequence[str], where: str = "") -> list[str]:
    """What is wrong with the keys of ``given``, an object that holds each of ``keys`` and no other. ``where``, before
    the name of a key, is the place of the object."""
    if not isinstance(given, dict):
        return [f"{where.rstrip('.')} is not an object"]
    missing = [f"{where}{key} is missing" for key in keys if key not in given]
    return missing + [f"{where}{key} is not a key of it" for key in given if key not in keys]


def _texts(given: Any, keys: Sequence[str], where: str = "", *, null: bool = False) -> list[str]:
    """What is wrong with the texts of ``given`` under ``keys``; ``null``: each may be ``None``."""
    if not isinstance(given, dict):
        return []
    wrong = [key for key in keys if key in given and not _is_text(given[key]) and not (null and given[key] is None)]
    return [f"{where}{key} is empty or not a text{', nor null' if null else ''}" for key in wrong]


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _faults(question: Entry, given: dict[str, Any]) -> list[str]:
    """What is wrong with ``given`` as the explanation of ``question``, each fault with its key."""
    faults = _keys(
        given,
        ("task", "question", "why", "options", "example", "settled", "links", "view", "my_option", "phase_option"),
    )
    faults += _texts(given, ("task", "question", "why")) + _texts(given, ("example", "settled"), null=True)
    number = question["tasks"][0]
    named = _is_text(given.get("task")) and re.search(rf"#{number}(?!\d)", given["task"])
    if question["phase"] != PHASES[-1] and _is_text(given.get("task")) and not named:
        faults.append(f"task does not hold #{number}, the question's task")

    options = given.get("options")
    letters = ""
    if isinstance(options, list) and 2 <= len(options) <= len(LETTERS):
        letters = LETTERS[: len(options)]
        for letter, option in zip(letters, options, strict=True):
            where = f"options.{letter}."
            faults += _keys(option, ("label", "does"), where) + _texts(option, ("label", "does"), where)
    elif "options" in given:
        faults.append(f"options is not a list of 2 to {len(LETTERS)}")
    links = given.get("links", [])
    if not isinstance(links, list) or not all(map(_is_text, links)):
        faults.append("links is not a list of texts")
    if "view" in given:
        faults += _keys(given["view"], ("answer", "why"), "view.") + _texts(given["view"], ("answer", "why"), "view.")

    for key in ("my_option", "phase_option"):
        if letters and given.get(key) is not None and given[key] not in list(letters):
            faults.append(f"{key} is neither null nor the letter of an option, {', '.join(letters)}")
    recommended = recommended_letter(question["original"])
    if recommended is not None and "phase_option" in given and given["phase_option"] != recommended:
        faults.append(f"phase_option is not {recommended}, the letter that the phase recommends")
    return faults


def _explain(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    question = _find(ledger, args.id, "question")
    if question["state"] == "withdrawn":
        raise _refused("the question is withdrawn", f"{args.id} is withdrawn: it is shown to nobody")
    faults = _faults(question, args.given)
    if faults:
        raise _refused("not an explanation", "; ".join(faults))
    question["explanation"] = args.given
    return _told(question), True


def _words(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    faults = _keys(args.given, tuple(WORDS)) + _texts(args.given, tuple(WORDS))
    if faults:
        raise _refused("not the words of the cards", "; ".join(faults))
    ledger["words"] = args.given
    return {"status": "recorded"}, True


WRITES: dict[str, Callable[[Ledger, argparse.Namespace], tuple[dict[str, Any], bool]]] = {
    "ask": _ask,
    "state": _state,
    "settle": _settle,
    "correct": _correct,
    "sent": _sent,
    "withdraw": _withdraw,
    "instruct": _instruct,
    "order": _order,
    "lift": _lift,
    "todo": _todo,
    "done": _done,
    "amend": _amend,
    "explain": _explain,
    "words": _words,
}


# --------------------------------------------------------------------------- #
# What the phases send
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Received:
    """A message of a phase, a question's or a report's, as the watch read it in its conversation: ``mark`` names it;
    ``phases`` are those of its task, for a message that names none that the ledger knows, the best first."""

    task: int
    mark: str
    text: str
    phases: tuple[str | None, ...] = ()


def record(epic: Epic, conversations: Sequence[Sequence[Received]]) -> list[list[list[Entry]]]:
    """Write in the ledger the messages of each of ``conversations``, the oldest first, all at once; for each one, the
    entries that hold it.

    None is written twice, whatever stopped after an earlier call: in a conversation, all that comes before a message
    whose mark the ledger holds, and that message, are there already.
    """

    def change(ledger: Ledger) -> tuple[dict[str, Any], bool]:
        told, changed = [], False
        for received in conversations:
            held = [[entry for entry in ledger["entries"] if entry.get("message") == one.mark] for one in received]
            new = max((index for index, entries in enumerate(held) if entries), default=-1) + 1
            told.append([*held[:new], *(_receive(ledger, one) for one in received[new:])])
            changed = changed or new < len(received)
        return {"told": told}, changed

    return list(_write(epic, change)["told"])


def unread(entry: Entry) -> bool:
    """Whether the entry, of a phase, is a message whose questions could not be read."""
    return entry["kind"] == "question" and entry["number"] is None


def urgent(entry: Entry) -> bool:
    """Whether the session that leads is told of the entry with no delay: a question that blocks a merge, or a message
    that could not be read, for nobody knows what it blocks."""
    return unread(entry) or (entry["kind"] == "question" and entry["blocks"] == "merge")


def _receive(ledger: Ledger, received: Received) -> list[Entry]:
    message = read_message(received.text)
    assert message is not None, "only a question or a report is recorded"
    named = (message.phase, *received.phases)
    where = {
        "phase": next((phase for phase in named if phase in PHASES[:-1]), message.phase),
        "message": received.mark,
    }
    if message.kind == "report":
        return [_add(ledger, "report", [received.task], **where, text=received.text, state="open", done=None)]
    if message.problem is not None:
        whole = _asked_already(ledger, received.task, where["phase"], None, received.text, received.mark)
        if whole is None:
            note = f"This message could not be read, so it is here whole: {message.problem}."
            fields = {"state": "for-orchestrator", "notes": [{"text": note, "at": _now()}]}
            whole = _add_question(ledger, received.task, **where, original=received.text, **fields)
        whole["message"] = received.mark
        return [whole]
    entries = []  # those of the message, in its order
    for asked in message.questions:
        entry = _asked_already(ledger, received.task, where["phase"], asked.number, asked.text, received.mark)
        if entry is None:
            entry = _add_question(
                ledger,
                received.task,
                **where,
                number=asked.number,
                original=asked.text,
                whose=asked.whose,
                blocks=asked.blocks,
                always_user=asked.always_user,
                context=message.context,
            )
        else:
            entry |= {"number": asked.number, "message": received.mark}
            _replace(entry, asked.text)
            _mark(entry, asked.blocks, asked.always_user, asked.whose)
            said = [entry.get("context"), *(note["text"] for note in entry["notes"])]
            if message.context is not None and message.context not in said:
                entry["notes"].append({"text": message.context, "at": _now()})
        entries.append(entry)
    return entries


def _read_text(args: argparse.Namespace) -> None:
    """Put the standard input in the place of the text given as ``-``, but for the line break that a heredoc ends with."""
    given = [name for name in TEXTS if getattr(args, name, None) == "-"]
    if len(given) > 1:
        options = " and ".join(f"--{name}" for name in given)
        raise Failure("bad arguments", f"{options}: only one text of a command is read from the standard input")
    for name in given:
        setattr(args, name, sys.stdin.read().removesuffix("\n"))


def _checked(args: argparse.Namespace) -> None:
    """The refusals that the arguments alone decide, before anything is opened."""
    for name in TEXTS:
        value = getattr(args, name, None)
        if value is None and name in REQUIRED.get(args.verb, ()):
            raise _refused("a text is missing", f"--{name} is required")
        if value is not None and not value.strip():
            raise _refused("a text is empty", f"--{name} is empty")
    if args.verb == "ask" and (args.phase == "epic") != (args.number is None):
        detail = "phase epic has no --number" if args.phase == "epic" else "--number is required but for phase epic"
        raise _refused("the question's number", detail)
    if args.verb == "state" and all(getattr(args, name) is None for name in ("to", "note", *ENTRY_CHANGES)):
        options = ", ".join(f"--{name.replace('_', '-')}" for name in ("to", "note", *ENTRY_CHANGES))
        raise _refused("nothing to change", f"give at least one of {options}")
    if args.verb in ("settle", "correct"):
        if args.by == "user" and (args.rests_on is not None or args.only_answer):
            raise _refused("the user's answer has no basis", "--rests-on and --only-answer are for the orchestrator")
        if args.by == "orchestrator":
            if args.why is None:
                raise _refused("a text is missing", "an answer in the user's place needs --why")
            if (args.rests_on is None) == (not args.only_answer):
                raise _refused("one basis", "an answer in the user's place needs one of --rests-on, --only-answer")


# --------------------------------------------------------------------------- #
# The commands that read
# --------------------------------------------------------------------------- #


def _names(entry: Entry, task: int) -> bool:
    return task in entry["tasks"]


def summary(ledger: Ledger, task: int | None = None) -> dict[str, Any]:
    """The JSON of ``summary``. With ``task``, that of a ledger that would hold only what is about it: the entries that
    name it, and the orders that name no task, which hold for all of them."""
    if task is not None:
        kept = [e for e in ledger["entries"] if _names(e, task) or (e["kind"] == "order" and not e["tasks"])]
        ledger = {**ledger, "entries": kept}
    to_explain = [entry["id"] for entry in ledger["entries"] if _to_explain(entry)]
    ledger = {**ledger, "entries": [_bare(entry) for entry in ledger["entries"]]}
    entries = ledger["entries"]

    def questions(state: str) -> list[Entry]:
        return [entry for entry in entries if entry["kind"] == "question" and entry["state"] == state]

    def todos(who: str) -> list[Entry]:
        return [
            entry for entry in entries if entry["kind"] == "todo" and entry["for"] == who and entry["state"] == "open"
        ]

    unsent = [
        entry
        for entry in entries
        if (entry["kind"] == "instruction" or (entry["kind"] == "question" and entry["state"] == "settled"))
        and entry["phase"] != "epic"
        and entry["sent"] is None
        and entry.get("withdrawn") is None
    ]
    by_task: list[dict[str, Any]] = []
    for entry in queue(ledger):
        first = entry["tasks"][0] if entry["tasks"] else None
        phase = entry["phase"] if entry["kind"] == "question" else None
        group = next((group for group in by_task if (group["task"], group["phase"]) == (first, phase)), None)
        if group is None:
            by_task.append({"task": first, "phase": phase, "count": 1})
        else:
            group["count"] += 1
    return {
        "for_user": {
            "questions": questions("for-user"),
            "in_discussion": questions("in-discussion"),
            "todos": todos("user"),
        },
        "for_orchestrator": {
            "questions": questions("for-orchestrator"),
            "reports": [entry for entry in entries if entry["kind"] == "report" and entry["state"] == "open"],
            "todos": todos("orchestrator"),
            "unsent": unsent,
            "to_explain": to_explain,
        },
        "orders": [entry for entry in entries if entry["kind"] == "order" and entry["state"] == "in-force"],
        "notice": {"count": sum(group["count"] for group in by_task), "by_task": by_task},
    }


def counts(ledger: Ledger) -> dict[str, Any]:
    """:func:`summary` with each list replaced by its length: what ``epic_state.py`` gives as ``ledger``."""
    told = summary(ledger)
    return {
        "for_user": {key: len(value) for key, value in told["for_user"].items()},
        "for_orchestrator": {key: len(value) for key, value in told["for_orchestrator"].items()},
        "orders": len(told["orders"]),
        "notice": told["notice"],
    }


def _to_explain(entry: Entry) -> bool:
    """Whether the entry is a question for the user that has no explanation yet. One written before the explanations
    has no such field."""
    asked = entry["kind"] == "question" and entry["state"] in ("for-user", "in-discussion")
    return asked and entry.get("explanation") is None


def _bare(entry: Entry) -> Entry:
    """The entry without its explanation, whose text is in the card, or in ``show``."""
    return {key: value for key, value in entry.items() if key != "explanation"}


def _guide(ledger: Ledger) -> dict[str, Any]:
    try:
        guide = GUIDE.read_text(encoding="utf-8")
    except OSError as exc:
        raise Failure("the guide cannot be read", str(exc)) from None
    return {"to_explain": summary(ledger)["for_orchestrator"]["to_explain"], "guide": guide}


def _next(ledger: Ledger, shown: list[str]) -> dict[str, Any]:
    for entry_id in shown:
        _find(ledger, entry_id, "question", "todo")
    entry = next((entry for entry in queue(ledger) if entry["id"] not in shown), None)
    return {"entry": None} if entry is None else _shown(ledger, entry)


def _card(ledger: Ledger, entry_id: str) -> dict[str, Any]:
    entry = _find(ledger, entry_id, "question", "todo")
    if entry["kind"] == "todo" and (entry["for"], entry["state"]) != ("user", "open"):
        raise _refused("no card", f"{entry_id} is not an open to-do of the user")
    if entry["kind"] == "question" and entry["state"] not in ("for-user", "in-discussion", "settled"):
        raise _refused("no card", f"{entry_id} is {entry['state']}: it is not asked to the user")
    return _shown(ledger, entry)


def _shown(ledger: Ledger, entry: Entry) -> dict[str, Any]:
    """What ``next`` and ``card`` answer for ``entry``: its message and its card, or what is missing to make them."""
    words = ledger.get("words")
    explained = entry["kind"] == "todo" or entry.get("explanation") is not None
    missing = [name for name, there in (("explanation", explained), ("words", words is not None)) if not there]
    message, card = None, None
    if not missing:
        message, card = _todo_card(entry, words) if entry["kind"] == "todo" else _question_card(entry, words)
    return {"entry": _bare(entry), "missing": missing, "message": message, "card": card}


def _question_card(question: Entry, words: dict[str, str]) -> tuple[str, dict[str, Any]]:
    """The message, in Markdown, and the card of an explained question, as the question tool takes it."""
    told = question["explanation"]
    phase_mark = words["plan_mark" if has_storys_choice(question["original"]) else "phase_mark"]
    options = []
    for letter, option in zip(LETTERS, told["options"], strict=False):
        marks = [words["my_mark"]] if letter == told["my_option"] else []
        marks += [phase_mark] if letter == told["phase_option"] else []
        options.append({"label": " ".join([f"{letter}. {option['label']}", *marks]), "description": option["does"]})
    view = f"{words['view']} {told['view']['answer']} — {told['view']['why']}"
    message = [
        told["task"],
        told["why"],
        told["question"],
        # The other lines of a text go under its option: a list there is no more options.
        "\n".join(f"- **{it['label']}** — {textwrap.indent(it['description'], '  ').lstrip()}" for it in options),
    ]
    message += [f"{words[key]} {told[key]}" for key in ("example", "settled") if told[key] is not None]
    if told["links"]:
        message.append("\n".join([words["links"], "", *(f"- {link}" for link in told["links"])]))
    asked = "\n\n".join([told["task"], told["question"], view, words["explain"]])
    return "\n\n".join([*message, view]), _as_card(question, asked, options)


def _todo_card(todo: Entry, words: dict[str, str]) -> tuple[str, dict[str, Any]]:
    options = [{"label": words[key], "description": ""} for key in ("done", "not_yet")]
    return todo["text"], _as_card(todo, f"{todo['text']}\n\n{words['explain']}", options)


def _as_card(entry: Entry, question: str, options: list[dict[str, str]]) -> dict[str, Any]:
    of_the_epic = not entry["tasks"] or entry.get("phase") == PHASES[-1]
    header = "epic" if of_the_epic else f"#{entry['tasks'][0]}"
    return {"question": question, "header": header, "multiSelect": False, "options": options}


def _show(ledger: Ledger, args: argparse.Namespace) -> dict[str, Any]:
    entries = ledger["entries"]
    if args.id is not None:
        entries = [_find(ledger, args.id)]
    if args.kind is not None:
        entries = [entry for entry in entries if entry["kind"] == args.kind]
    if args.state is not None:
        entries = [entry for entry in entries if entry.get("state") == args.state]
    if args.task is not None:
        entries = [entry for entry in entries if _names(entry, args.task)]
    if args.rests_on is not None:
        _find(ledger, args.rests_on)
        entries = [entry for entry in entries if _rests_on(entry) == args.rests_on]
    return {"entries": entries}


def _rests_on(entry: Entry) -> str | None:
    """The entry that an instruction, or the present answer of a question, rests on."""
    if entry["kind"] == "question":
        entry = entry["answer"] or {}
    basis = entry.get("rests_on")
    return None if basis is None else str(basis)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = epic_docs.Parser(
        description="The ledger of an epic: what is under way between the user and the orchestrator."
    )
    verbs = parser.add_subparsers(dest="verb", required=True, parser_class=epic_docs.Parser)

    def verb(name: str, what: str) -> argparse.ArgumentParser:
        made = verbs.add_parser(name, help=what, description=what)
        made.add_argument("--issue", type=issue_links.positive, required=True, help="The epic's issue")
        return made

    def text(made: argparse.ArgumentParser, *flags: str) -> None:
        for flag in flags:
            made.add_argument(flag, help="A text, checked by the script; - reads it from the standard input")

    def marks(made: argparse.ArgumentParser) -> None:
        made.add_argument("--blocks", choices=BLOCKS)
        made.add_argument("--always-user", choices=ALWAYS_USER)

    verb("init", "Write an empty ledger when there is none.")
    made = verb("ask", "Record a question of a phase.")
    made.add_argument("--task", type=issue_links.positive, required=True)
    made.add_argument("--phase", choices=PHASES, required=True)
    made.add_argument("--number", type=issue_links.positive, help="Its number in the phase's message")
    made.add_argument("--whose", choices=("user", "orchestrator"), required=True, help="The phase's Whose: line")
    text(made, "--original")
    marks(made)
    made.add_argument("--same-as", help="The open question that this one repeats in other words")
    made = verb("state", "Move a question, or add to it a note or a mark.")
    made.add_argument("--id", required=True)
    made.add_argument("--to", choices=("for-user", "for-orchestrator", "in-discussion"))
    text(made, "--note")
    marks(made)
    for name, what in (
        ("settle", "Record the answer to a question."),
        ("correct", "Replace the answer of a settled question."),
    ):
        made = verb(name, what)
        made.add_argument("--id", required=True)
        made.add_argument("--by", choices=("user", "orchestrator"), required=True)
        made.add_argument("--rests-on", help="The order in force, or the question the user settled, that it rests on")
        made.add_argument("--only-answer", action="store_true", help="Only one answer is sensible")
        text(made, "--answer", "--why")
        if name == "correct":
            text(made, "--reason")
    made = verb("sent", "Record that an answer or an instruction reached its phase.")
    made.add_argument("--id", required=True)
    made = verb("withdraw", "Close a question that no phase waits on any more.")
    made.add_argument("--id", required=True)
    text(made, "--why")
    made = verb("instruct", "Record an instruction that the orchestrator gives a phase on its own.")
    made.add_argument("--task", type=issue_links.positive, required=True)
    made.add_argument("--phase", choices=PHASES[:-1], required=True)
    made.add_argument("--rests-on")
    text(made, "--text", "--why")
    made = verb("order", "Record an order of the user, in their words.")
    made.add_argument("--task", type=issue_links.positive, action="append", default=[])
    text(made, "--words")
    made = verb("lift", "Lift an order.")
    made.add_argument("--id", required=True)
    text(made, "--why")
    made = verb("todo", "Record a to-do of the orchestrator or of the user.")
    made.add_argument("--for", dest="for_", choices=("orchestrator", "user"), required=True)
    made.add_argument("--task", type=issue_links.positive, action="append", default=[])
    text(made, "--text")
    made = verb("done", "Close a to-do, or a report once handled.")
    made.add_argument("--id", required=True)
    text(made, "--note")
    made = verb("amend", "Replace the note of a done to-do.")
    made.add_argument("--id", required=True)
    text(made, "--note")
    made = verb("explain", "Record the explanation of a question, a JSON object on the standard input.")
    which = made.add_mutually_exclusive_group(required=True)
    which.add_argument("--id")
    which.add_argument("--guide", action="store_true", help="Give how to write one, and the questions that lack it")
    made = verb("words", "Record the fixed words of the cards, a JSON object on the standard input.")
    made.add_argument("--english", action="store_true", help="The English ones: nothing is read")
    made = verb("summary", "What waits for the user, what the orchestrator must do, the orders in force.")
    made.add_argument(
        "--task", type=issue_links.positive, help="Only what names this task, and the orders that name none"
    )
    made = verb("next", "What to ask the user next.")
    made.add_argument("--after", action="append", default=[], help="An entry whose card was shown already; repeatable")
    made = verb("card", "The message and the card of one entry, that next does not give.")
    made.add_argument("--id", required=True)
    made = verb("show", "The entries.")
    made.add_argument("--id")
    made.add_argument("--kind", choices=tuple(PREFIXES))
    made.add_argument("--state", choices=STATES)
    made.add_argument("--task", type=issue_links.positive, help="The entries that name this task")
    made.add_argument("--rests-on", help="The questions whose present answer, and the instructions, rest on this entry")
    return parser.parse_args(argv)


def _run(epic: Epic, args: argparse.Namespace) -> dict[str, Any]:
    _read_text(args)
    _checked(args)
    if args.verb == "explain" and args.guide:
        return _guide(read(epic, check=True))
    if args.verb in ("explain", "words"):
        args.given = dict(WORDS) if args.verb == "words" and args.english else _given_object(args.verb)
    if args.verb in WRITES:
        return _write(epic, lambda ledger: WRITES[args.verb](ledger, args))
    if args.verb == "init":

        def init(ledger: Ledger) -> tuple[dict[str, Any], bool]:
            exists = (epic.work / _relative(epic)).is_file()
            return {"status": "exists" if exists else "created"}, not exists

        return _write(epic, init)
    ledger = read(epic, check=True)
    if args.verb == "summary":
        return summary(ledger, args.task)
    if args.verb == "next":
        return _next(ledger, args.after)
    if args.verb == "card":
        return _card(ledger, args.id)
    return _show(ledger, args)


@epic_docs.answers()
def main(argv: Sequence[str] | None = None) -> dict[str, Any]:
    args = _arguments(argv)
    names = task_names.require_names()
    main_dir = get_main_worktree()
    return _run(Epic(args.issue, names, main_dir, task_base.require_setting(main_dir, names)), args)


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
