#!/usr/bin/env python3
"""The ledger of an epic: what is under way between the user and the session that leads it.

Usage::

    python SPHarness/scripts/epic_ledger.py <command> --issue <E> [options]

Run it from any checkout. It is the one writer of ``docs/epics/<prefix>-<E>/ledger.json``,
``{"version": 1, "epic": <E>, "entries": [...]}``, and prints one JSON object. The page
``SPHarness/docs/lead-epic.md``, "The ledger", says when each command is run.

**Where.** It writes in the directory where the documents are edited, opened
as ``epic_docs.py open`` opens it, and neither commits nor pushes:
``epic_docs.py push`` does, and the next write opens the directory again. It
reads that directory when it is there; else the branch of the documents' open
pull request, where the base refused a direct push; else the base on the
remote. A ledger that does not exist reads as empty. Where the documents' pull
request was closed unmerged and its branch holds changes of the ledger, every
command is refused: the base's ledger is older. Every read and write holds
the lock of the documents, which ``epic_docs.py`` holds for ``open`` and
``push``, and a write replaces the file at once: two writers in turn lose
nothing.

**Commands.** Its text arguments are checked by the script: one that is
missing where it is required, or empty, is a refusal (exit 1).

- ``init`` → ``{"status": "created" | "exists"}``: an empty ledger, when there is none.
- ``ask --task <T> --phase create-plan|diagnose-task|implement-task|implement-setup-task|epic [--number <k>]
  --whose user|orchestrator --original <text> [--rewording <text>] [--view <text>]
  [--blocks merge|pull-request] [--always-user issue|publication|principle|surface] [--same-as Q-<n>]`` →
  ``{"id", "state", "status": "added" | "known"}``. ``--original`` is the one question as the phase sent it,
  its options included. ``--number`` is its number in the phase's message: required, but for phase ``epic``
  (the orchestrator's own question about the epic), where it is ``null``. ``--whose`` is the phase's
  ``Whose:`` line, and gives the first state, ``for-user`` or ``for-orchestrator``; a question marked
  ``--always-user`` or ``--blocks merge`` is ``for-user`` whatever it says. ``known``: a question of the same
  task, phase and original text that a phase still waits on is there already — open, or settled with its
  answer not sent yet, whose answer is then to be sent, not asked again. The entry takes the ``--number``
  given, the phase's latest, and the marks given that it lacks (a mark is never taken away); nothing else is
  written. ``--same-as`` names such a question of the same task and phase that this one repeats in other
  words: its text is added to that entry's ``repeats``, as are the number and the marks, and the answer is
  ``known``.
- ``state --id Q-<n> [--to for-user|for-orchestrator|in-discussion] [--note <text>]`` → the entry. ``--to`` is
  refused on a settled or withdrawn question, and ``--to for-orchestrator`` on one marked ``--always-user`` or
  ``--blocks merge``; a note is kept on any.
- ``settle --id Q-<n> --by user|orchestrator --answer <text> [--rests-on <id>] [--only-answer] [--why <text>]``
  → the entry. ``--by orchestrator`` needs ``--why`` and one basis: ``--rests-on`` an order in force or a
  question that the user settled, or ``--only-answer``. A question whose ``whose`` is ``user`` takes only
  ``--rests-on``; one marked ``--always-user`` or ``--blocks merge`` is never settled by the orchestrator.
- ``sent --id Q-<n>|I-<n>`` → the entry: its answer, or the instruction, reached its phase. Once.
- ``withdraw --id Q-<n>|I-<n> --why <text>`` → the entry: a question that no phase waits on any more, open
  or settled with its answer not sent; or an instruction not sent. It leaves ``unsent``, never sent.
- ``instruct --task <T> --phase <phase> --text <text> --why <text> [--rests-on <id>]`` → ``{"id": "I-<n>"}``:
  an instruction that the orchestrator gives a phase on its own.
- ``order --words <text> [--task <T>]...`` → ``{"id": "O-<n>"}``: the user's own words, in force.
  ``lift --id O-<n> --why <text>`` → the entry, lifted.
- ``todo --for orchestrator|user --text <text> [--task <T>]...`` → ``{"id": "T-<n>"}``, open.
  ``done --id T-<n> [--note <text>]`` → the entry, done.
- ``summary`` → ``{"for_user": {"questions", "in_discussion", "todos"}, "for_orchestrator": {"questions",
  "todos", "unsent"}, "orders", "notice": {"count", "by_task": [{"task", "phase", "count"}]}}``: lists of
  entries; ``unsent``, the settled questions and the instructions not sent; ``notice``, the questions for
  the user and the user's open to-dos, by task and phase, in the order :func:`queue` gives them (a to-do
  under its first task, phase ``null``).
- ``next [--after <id>]`` → ``{"entry": <entry> | null}``: the first of :func:`queue`; with ``--after``, the
  entry of the last card, answered: a question still waiting before it in the same order, which arrived
  meanwhile, else the first one after it.
- ``show [--id <id>] [--kind question|instruction|order|todo] [--state <state>]`` → ``{"entries": [...]}``.

**An entry**: ``id``, ``kind``, ``received`` (UTC, ISO 8601), ``tasks`` (the issues it names), and by kind:

- a question: ``phase``, ``number``, ``original``, ``repeats`` (``[{"text", "at"}]``), ``rewording``,
  ``view``, ``whose``, ``blocks``, ``always_user``, ``state`` (``for-user``, ``for-orchestrator``,
  ``in-discussion``, ``settled``, ``withdrawn``), ``notes`` (``[{"text", "at"}]``), ``answer`` (``null``, or
  ``{"by", "text", "rests_on", "only_answer", "why", "at"}``), ``sent`` and ``withdrawn``
  (``null``, or its time; ``{"why", "at"}``);
- an instruction: ``phase``, ``text``, ``rests_on``, ``why``, ``sent``, ``withdrawn`` (``null``, or
  ``{"why", "at"}``);
- an order: ``words``, ``state`` (``in-force``, ``lifted``), ``lifted`` (``null``, or ``{"why", "at"}``);
- a to-do: ``for`` (``orchestrator``, ``user``), ``text``, ``state`` (``open``, ``done``), ``done``
  (``null``, or ``{"note", "at"}``).

Exit codes: 0 done; 1 refused, ``{"error", "detail"}``: a guard, a missing or
empty text, an unknown id, a question already settled or withdrawn, an answer
already sent, a basis that is not an order in force nor a question the user
settled, an order already lifted, a to-do already done, an issue that is not an
epic, a ledger left in a pull request closed unmerged; 2 bad arguments, a ledger that cannot be read or written, or git, ``gh``
or the project's settings failed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import epic_docs  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from epic_docs import Epic, Failure  # type: ignore[import-not-found]

from utils import atomic_write, get_main_worktree, last_line, output_json, run_git  # type: ignore[import-not-found]

LEDGER = "ledger.json"
VERSION = 1
PHASES = ("create-plan", "diagnose-task", "implement-task", "implement-setup-task", "epic")
IMPLEMENTATIONS = ("implement-task", "implement-setup-task")
PLANS = ("create-plan", "diagnose-task")
PREFIXES = {"question": "Q", "instruction": "I", "order": "O", "todo": "T"}
QUESTION_STATES = ("for-user", "for-orchestrator", "in-discussion", "settled", "withdrawn")
CLOSED = ("settled", "withdrawn")
STATES = (*QUESTION_STATES, "in-force", "lifted", "open", "done")
ALWAYS_USER = ("issue", "publication", "principle", "surface")
# The free texts, and the commands where each is required.
TEXTS = ("original", "rewording", "view", "note", "answer", "why", "text", "words")
REQUIRED = {
    "ask": ("original",),
    "settle": ("answer",),
    "withdraw": ("why",),
    "instruct": ("text", "why"),
    "order": ("words",),
    "lift": ("why",),
    "todo": ("text",),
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


def _remote(epic: Epic, pull_request: bool | None) -> str:
    """The commit that holds the ledger on the remote: the branch of the documents' open pull request, else the base.

    Refused when the branch of a pull request closed unmerged holds changes of the ledger: the base's ledger is
    older, and reading it would open answered questions again without a word.
    """
    if pull_request is None:
        pull_request = epic_docs.has_pull_request(epic)
    commit = epic_docs.starting_point(epic, pull_request)
    if not pull_request and _relative(epic) in epic_docs.unmerged_paths(epic, commit):
        detail = (
            f"the branch {epic.branch} holds changes of the ledger that were never merged: its pull request was "
            f"closed. The ledger on {epic.base} is older, so nothing was read nor written. Reopen the pull request, "
            f"or, when that work can go, delete the branch (git push origin --delete {epic.branch})."
        )
        raise _refused("the ledger's pull request was closed unmerged", detail)
    return commit


def load(epic: Epic, pull_request: bool | None = None) -> Ledger:
    """The ledger as it stands: in the documents' directory, else on the remote, where a new directory would start
    from. ``pull_request`` is whether the documents have an open one, when the caller read it already. The caller
    holds :func:`epic_docs.locked`."""
    if epic_docs.is_open(epic):
        path = epic.work / _relative(epic)
        return _parse(path.read_text(encoding="utf-8"), str(path)) if path.is_file() else _empty(epic)
    commit = _remote(epic, pull_request)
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
            epic_docs.open_documents(epic, _remote(epic, None))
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
    """Whether a phase still waits on the question: open, or settled with its answer not sent yet. A question of the
    orchestrator's own about the epic goes to no phase."""
    if question["state"] not in CLOSED:
        return True
    return question["state"] == "settled" and question["sent"] is None and question["phase"] != "epic"


def _users(question: Entry) -> bool:
    """Whether only the user may answer the question, by its marks."""
    return question["always_user"] is not None or question["blocks"] == "merge"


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


# The marks of what a question blocks, the strongest first.
BLOCKS = ("merge", "pull-request")


def _repeat(question: Entry, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    """A question received again: it takes the number of the phase's latest message, which the answer names, and the
    marks it carries that the entry lacks; a mark is never taken away. ``known``, and whether the entry changed."""
    before = (question["number"], question["blocks"], question["always_user"], question["state"])
    if args.number is not None:
        question["number"] = args.number
    if args.blocks is not None and (
        question["blocks"] is None or BLOCKS.index(args.blocks) < BLOCKS.index(question["blocks"])
    ):
        question["blocks"] = args.blocks
    if args.always_user is not None and question["always_user"] is None:
        question["always_user"] = args.always_user
    if _users(question) and question["state"] == "for-orchestrator":
        question["state"] = "for-user"
    changed = before != (question["number"], question["blocks"], question["always_user"], question["state"])
    return {"id": question["id"], "state": question["state"], "status": "known"}, changed


def _ask(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    questions = [entry for entry in ledger["entries"] if entry["kind"] == "question"]
    if args.same_as is not None:
        target = _find(ledger, args.same_as, "question")
        if not _waits(target):
            raise _refused(f"the question is {target['state']}", f"no phase waits on {args.same_as} any more")
        if (target["tasks"][:1], target["phase"]) != ([args.task], args.phase):
            raise _refused("not the same question", f"{args.same_as} is a question of another task or phase")
        target["repeats"].append({"text": args.original, "at": _now()})
        return _repeat(target, args)[0], True
    for question in questions:
        same = (question["tasks"][:1], question["phase"], question["original"].strip()) == (
            [args.task],
            args.phase,
            args.original.strip(),
        )
        if same and _waits(question):
            return _repeat(question, args)
    users = args.whose == "user" or args.always_user is not None or args.blocks == "merge"
    entry = _add(
        ledger,
        "question",
        [args.task],
        phase=args.phase,
        number=args.number,
        original=args.original,
        repeats=[],
        rewording=args.rewording,
        view=args.view,
        whose=args.whose,
        blocks=args.blocks,
        always_user=args.always_user,
        state="for-user" if users else "for-orchestrator",
        notes=[],
        answer=None,
        sent=None,
        withdrawn=None,
    )
    return {"id": entry["id"], "state": entry["state"], "status": "added"}, True


def _state(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    question = _find(ledger, args.id, "question")
    if args.to is not None:
        question = _open_question(ledger, args.id)
        if args.to == "for-orchestrator" and _users(question):
            mark = question["always_user"] or "a merge"
            raise _refused("always the user's", f"{args.id} is about {mark}: it stays with the user")
        question["state"] = args.to
    if args.note is not None:
        question["notes"].append({"text": args.note, "at": _now()})
    return question, True


def _settle(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    question = _open_question(ledger, args.id)
    if args.by == "orchestrator":
        if question["always_user"] is not None or question["blocks"] == "merge":
            mark = question["always_user"] or "a merge"
            raise _refused("always the user's", f"{args.id} is about {mark}: only the user answers it")
        if question["whose"] == "user" and args.rests_on is None:
            detail = f"the phase said {args.id} is the user's: answer it only on an entry that settles it, --rests-on"
            raise _refused("the user's question", detail)
        if args.rests_on is not None:
            _basis(ledger, args.rests_on)
    question["state"] = "settled"
    question["answer"] = {
        "by": args.by,
        "text": args.answer,
        "rests_on": args.rests_on,
        "only_answer": args.only_answer,
        "why": args.why,
        "at": _now(),
    }
    return question, True


def _sent(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    entry = _find(ledger, args.id, "question", "instruction")
    if entry["kind"] == "question" and (entry["state"] != "settled" or entry["phase"] == "epic"):
        why = "no phase waits on it" if entry["phase"] == "epic" else f"it is {entry['state']}, not settled"
        raise _refused("nothing to send", f"{args.id}: {why}")
    if entry["kind"] == "instruction" and entry.get("withdrawn") is not None:
        raise _refused("nothing to send", f"{args.id} was withdrawn: no phase waits on it")
    if entry["sent"] is not None:
        raise _refused("sent already", f"{args.id} was sent at {entry['sent']}")
    entry["sent"] = _now()
    return entry, True


def _withdraw(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    """A question, or an instruction, that no phase waits on any more: open, or settled and not sent."""
    entry = _find(ledger, args.id, "question", "instruction")
    if entry["kind"] == "question":
        if not _waits(entry):
            raise _refused(f"the question is {entry['state']}", f"no phase waits on {args.id}: nothing to withdraw")
        entry["state"] = "withdrawn"
    elif entry["sent"] is not None or entry.get("withdrawn") is not None:
        why = f"it was sent at {entry['sent']}" if entry["sent"] is not None else "it was withdrawn already"
        raise _refused("nothing to withdraw", f"{args.id}: {why}")
    entry["withdrawn"] = {"why": args.why, "at": _now()}
    return entry, True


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
    return order, True


def _todo(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    entry = _add(ledger, "todo", list(args.task), text=args.text, state="open", done=None)
    entry["for"] = args.for_
    return {"id": entry["id"]}, True


def _done(ledger: Ledger, args: argparse.Namespace) -> tuple[dict[str, Any], bool]:
    todo = _find(ledger, args.id, "todo")
    if todo["state"] != "open":
        raise _refused("the to-do is done", f"{args.id} is done already")
    todo["state"] = "done"
    todo["done"] = {"note": args.note, "at": _now()}
    return todo, True


WRITES: dict[str, Callable[[Ledger, argparse.Namespace], tuple[dict[str, Any], bool]]] = {
    "ask": _ask,
    "state": _state,
    "settle": _settle,
    "sent": _sent,
    "withdraw": _withdraw,
    "instruct": _instruct,
    "order": _order,
    "lift": _lift,
    "todo": _todo,
    "done": _done,
}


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
    if args.verb == "state" and args.to is None and args.note is None:
        raise _refused("nothing to change", "give --to, --note, or both")
    if args.verb == "settle":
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


def summary(ledger: Ledger) -> dict[str, Any]:
    """The JSON of ``summary``."""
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
        task = entry["tasks"][0] if entry["tasks"] else None
        phase = entry["phase"] if entry["kind"] == "question" else None
        group = next((group for group in by_task if (group["task"], group["phase"]) == (task, phase)), None)
        if group is None:
            by_task.append({"task": task, "phase": phase, "count": 1})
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
            "todos": todos("orchestrator"),
            "unsent": unsent,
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


def _next(ledger: Ledger, after: str | None) -> dict[str, Any]:
    waiting = queue(ledger)
    if after is not None:
        # Each card is answered before the next one is asked: a question still waiting before that entry in the order
        # arrived during the unstacking, and comes first, as a merge waits for it.
        mark = _key(_find(ledger, after, "question", "todo"))
        ahead = [entry for entry in waiting if entry["kind"] == "question" and _key(entry) < mark]
        waiting = ahead or [entry for entry in waiting if _key(entry) > mark]
    return {"entry": waiting[0] if waiting else None}


def _show(ledger: Ledger, args: argparse.Namespace) -> dict[str, Any]:
    entries = ledger["entries"]
    if args.id is not None:
        entries = [_find(ledger, args.id)]
    if args.kind is not None:
        entries = [entry for entry in entries if entry["kind"] == args.kind]
    if args.state is not None:
        entries = [entry for entry in entries if entry.get("state") == args.state]
    return {"entries": entries}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise Failure("bad arguments", message)


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = _Parser(description="The ledger of an epic: what is under way between the user and the orchestrator.")
    verbs = parser.add_subparsers(dest="verb", required=True, parser_class=_Parser)

    def verb(name: str, what: str) -> argparse.ArgumentParser:
        made = verbs.add_parser(name, help=what, description=what)
        made.add_argument("--issue", type=issue_links.positive, required=True, help="The epic's issue")
        return made

    def text(made: argparse.ArgumentParser, *flags: str) -> None:
        for flag in flags:
            made.add_argument(flag, help="A text, checked by the script")

    verb("init", "Write an empty ledger when there is none.")
    made = verb("ask", "Record a question of a phase.")
    made.add_argument("--task", type=issue_links.positive, required=True)
    made.add_argument("--phase", choices=PHASES, required=True)
    made.add_argument("--number", type=issue_links.positive, help="Its number in the phase's message")
    made.add_argument("--whose", choices=("user", "orchestrator"), required=True, help="The phase's Whose: line")
    text(made, "--original", "--rewording", "--view")
    made.add_argument("--blocks", choices=("merge", "pull-request"))
    made.add_argument("--always-user", choices=ALWAYS_USER)
    made.add_argument("--same-as", help="The open question that this one repeats in other words")
    made = verb("state", "Move a question, or add a note to it.")
    made.add_argument("--id", required=True)
    made.add_argument("--to", choices=("for-user", "for-orchestrator", "in-discussion"))
    text(made, "--note")
    made = verb("settle", "Record the answer to a question.")
    made.add_argument("--id", required=True)
    made.add_argument("--by", choices=("user", "orchestrator"), required=True)
    made.add_argument("--rests-on", help="The order in force, or the question the user settled, that it rests on")
    made.add_argument("--only-answer", action="store_true", help="Only one answer is sensible")
    text(made, "--answer", "--why")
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
    made = verb("done", "Close a to-do.")
    made.add_argument("--id", required=True)
    text(made, "--note")
    verb("summary", "What waits for the user, what the orchestrator must do, the orders in force.")
    made = verb("next", "What to ask the user next.")
    made.add_argument("--after")
    made = verb("show", "The entries.")
    made.add_argument("--id")
    made.add_argument("--kind", choices=tuple(PREFIXES))
    made.add_argument("--state", choices=STATES)
    return parser.parse_args(argv)


def _run(epic: Epic, args: argparse.Namespace) -> dict[str, Any]:
    _checked(args)
    if args.verb in WRITES:
        return _write(epic, lambda ledger: WRITES[args.verb](ledger, args))
    if args.verb == "init":

        def init(ledger: Ledger) -> tuple[dict[str, Any], bool]:
            exists = (epic.work / _relative(epic)).is_file()
            return {"status": "exists" if exists else "created"}, not exists

        return _write(epic, init)
    ledger = read(epic, check=True)
    if args.verb == "summary":
        return summary(ledger)
    if args.verb == "next":
        return _next(ledger, args.after)
    return _show(ledger, args)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _arguments(argv)
        names = task_names.require_names()
        main_dir = get_main_worktree()
        result = _run(Epic(args.issue, names, main_dir, task_base.require_setting(main_dir, names)), args)
    except Failure as failure:
        output_json({"error": failure.error, "detail": failure.detail})
        return failure.code
    except (OSError, subprocess.SubprocessError) as exc:
        output_json({"error": "git or gh could not be run", "detail": str(exc) or repr(exc)})
        return 2
    output_json(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
