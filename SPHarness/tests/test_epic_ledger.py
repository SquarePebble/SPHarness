"""``epic_ledger.py``: what is under way between the user and the orchestrator, kept by one script.

What the entries become is tested on a documents' directory that is open already, a plain one (the fixture ``ledger``):
the script asks nothing of git there. How the ledger goes through that directory and the remote is tested on the real git (``git_ledger``): the sample
project and its bare origin, set up as in ``test_epic_docs.py``. GitHub is the fake (``SPHarness/tests/_fake_github.py``)
in both.
"""

from __future__ import annotations

import io
import json
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import SAMPLE_BASE, Sample
from SPHarness.tests.test_epic_docs import BRANCH, Docs, Runner, make_docs

EPIC = 47
DOCUMENTS = f"docs/epics/SMP-{EPIC}"
LEDGER = f"{DOCUMENTS}/ledger.json"
QUESTION = "Keep the cache?\nA. Keep it — faster\nB. Drop it — simpler\nRecommended: A"
EXPLANATION: dict[str, Any] = {
    "task": "#10, Speed up the build, so that a change is seen at once",
    "question": "Do we keep the cache of the build?",
    "why": "The build is slow without it, and it was wrong twice this week.",
    "options": [
        {"label": "Keep it", "does": "A build takes one minute."},
        {"label": "Drop it", "does": "A build takes five minutes, and is never wrong."},
    ],
    "example": "On Monday, an old page was shown for an hour.",
    "settled": "The cache is emptied each night.",
    "links": ["[The plan](https://example.org/plan)"],
    "view": {"answer": "A, telling it to test the emptying", "why": "you build ten times a day"},
    "my_option": "A",
    "phase_option": "A",
}


class Ledger(Docs):
    """The documents' sample, with the ledger's script run from its main checkout."""

    def __call__(self, *args: str, code: int = 0) -> dict[str, Any]:
        import epic_ledger  # type: ignore[import-not-found]

        result = epic_ledger.main([args[0], "--issue", str(EPIC), *args[1:]])
        out = json.loads(self._capsys.readouterr().out)
        assert result == code, out
        self.asked_for_the_documents()
        return dict(out)

    def write(self, *args: str) -> dict[str, Any]:
        """Run a command that changes an entry: it answers the id and the state alone. The entry, as it is written."""
        out = self(*args)
        entry = self.entry(out["id"])
        state = "sent" if entry.get("withdrawn") is None else "withdrawn"  # of an instruction, which holds none
        assert out == {"id": args[args.index("--id") + 1], "state": entry.get("state", state)}
        return entry

    def ask(self, *more: str, task: int = 10, phase: str = "create-plan", whose: str = "user", **kw: Any) -> str:
        number = [] if phase == "epic" or "--number" in more else ["--number", "1"]
        args = ["--task", str(task), "--phase", phase, "--whose", whose, *number]
        if "--original" not in more:
            args += ["--original", kw.pop("original", QUESTION)]
        out = self("ask", *args, *more, **kw)
        return str(out["id"])

    def entry(self, entry_id: str) -> dict[str, Any]:
        [found] = self("show", "--id", entry_id)["entries"]
        return dict(found)

    def given(self, text: str, *args: str, code: int = 0) -> dict[str, Any]:
        """Run a command with ``text`` on its standard input."""
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr("sys.stdin", io.StringIO(text))
            return self(*args, code=code)

    def explain(self, question: str, /, **changed: Any) -> dict[str, Any]:
        """Record :data:`EXPLANATION`, some of its keys changed."""
        out = self.given(json.dumps({**EXPLANATION, **changed}), "explain", "--id", question)
        assert out == {"id": question, "state": self.entry(question)["state"]}
        return out

    def file(self) -> dict[str, Any] | None:
        """The ledger in the documents' directory, ``None`` when it is not there."""
        path = self.work / LEDGER
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def label_reads(self) -> int:
        """How many times the epic's labels were read on GitHub."""
        return len(self.github.asked("issue", "view"))


@pytest.fixture
def git_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Ledger:
    return make_docs(Ledger, tmp_path, monkeypatch, capsys)


@pytest.fixture
def ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Ledger:
    """A ledger whose documents' directory is there, a plain one: any command of git fails the test."""
    import epic_docs  # type: ignore[import-not-found]
    import epic_ledger  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    def no_git(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"this ledger has no repository: {cmd}")

    sample = Sample.at((tmp_path / "sample").resolve(), dict(os.environ))
    github = FakeGitHub(only={"issue view"})
    github.add(EPIC, labels=["scale:epic"])
    runner = Runner(no_git, github)
    monkeypatch.setattr(utils, "run", runner)
    monkeypatch.setattr(epic_ledger, "get_main_worktree", lambda: sample.main)
    monkeypatch.setattr(epic_docs, "is_open", lambda epic: True)
    ledger = Ledger(sample, runner, capsys)
    (ledger.work / DOCUMENTS).mkdir(parents=True)
    return ledger


def _unchanged(ledger: Ledger, *args: str) -> dict[str, Any]:
    """Run a refused command: exit 1, ``{"error", "detail"}``, and the ledger as it was."""
    before = ledger.file()
    out = ledger(*args, code=1)
    assert set(out) == {"error", "detail"} and out["detail"]
    assert ledger.file() == before
    return out


# --------------------------------------------------------------------------- #
# Questions
# --------------------------------------------------------------------------- #


def test_ask_records_the_question_as_the_phase_sent_it(ledger: Ledger) -> None:
    out = ledger(
        "ask",
        *("--task", "10", "--phase", "create-plan", "--number", "2", "--whose", "user"),
        *("--original", QUESTION),
    )
    assert out == {"id": "Q-1", "state": "for-user", "status": "added"}
    entry = ledger.entry("Q-1")
    assert {key: entry[key] for key in ("kind", "tasks", "phase", "number", "original", "explanation")} == {
        "kind": "question",
        "tasks": [10],
        "phase": "create-plan",
        "number": 2,
        "original": QUESTION,
        "explanation": None,
    }
    assert {key: entry[key] for key in ("whose", "state", "repeats", "notes", "answer", "sent", "withdrawn")} == {
        "whose": "user",
        "state": "for-user",
        "repeats": [],
        "notes": [],
        "answer": None,
        "sent": None,
        "withdrawn": None,
    }
    assert entry["received"].endswith("Z")
    assert ledger.ask(whose="orchestrator", original="Which name?") == "Q-2"
    assert ledger.entry("Q-2")["state"] == "for-orchestrator"


@pytest.mark.parametrize("original", [None, "", "  \n"])
def test_a_question_without_its_original_text_is_refused(git_ledger: Ledger, original: str | None) -> None:
    args = ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user"]
    _unchanged(git_ledger, "ask", *args, *([] if original is None else ["--original", original]))
    assert git_ledger.file() is None
    assert not git_ledger.work.exists()


def test_a_number_is_required_but_for_the_orchestrators_own_question(ledger: Ledger) -> None:
    _unchanged(ledger, "ask", "--task", "10", "--phase", "create-plan", "--whose", "user", "--original", QUESTION)
    own = ledger.ask(phase="epic", task=EPIC, original="Release now?")
    assert ledger.entry(own)["number"] is None
    _unchanged(ledger, "ask", "--task", "47", "--phase", "epic", "--number", "1", "--whose", "user", "--original", "?")


def test_a_repeat_of_a_waiting_question_is_not_added_twice(ledger: Ledger) -> None:
    first = ledger.ask()
    before = ledger.file()
    out = ledger(
        "ask", "--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user", "--original", QUESTION
    )
    assert out == {"id": first, "state": "for-user", "status": "known"}
    assert ledger.file() == before
    # Another task, another phase, or a question closed since: a new one.
    assert ledger.ask(task=11) != first
    assert ledger.ask(phase="implement-task") != first
    ledger("withdraw", "--id", first, "--why", "the phase was started again")
    assert ledger.ask() not in (first,)


def test_a_repeat_is_known_by_its_words_and_its_options(ledger: Ledger) -> None:
    """As a message of a phase is: what the phase recommends does not count."""
    first = ledger.ask()
    assert ledger.ask(original=QUESTION.replace("Recommended: A", "Recommended: B — smaller")) == first
    assert ledger.ask(original=QUESTION.replace("simpler", "smaller")) != first
    own = ledger.ask(phase="epic", task=EPIC, original="Release now?")
    assert ledger.ask(phase="epic", task=EPIC, original="Release  now?") == own


def test_a_repeat_that_recommends_something_else_takes_the_place_of_the_first(ledger: Ledger) -> None:
    """The user decides on what the phase thinks now. A question may become the user's, never stop being theirs."""
    first = ledger.ask(whose="orchestrator")
    ledger.explain(first)
    ledger("settle", "--id", first, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "B breaks it")
    now = QUESTION.replace("Recommended: A", "Recommended: B — the user's wish")
    assert ledger.ask(original=f"{now} ", whose="user") == first
    entry = ledger.entry(first)
    assert entry["original"].strip() == now and [each["text"] for each in entry["repeats"]] == [QUESTION]
    assert (entry["whose"], entry["state"], entry["answer"]) == ("user", "for-user", None)
    assert entry["explanation"] is None
    ledger.explain(first, phase_option="B")
    ledger.ask(original=now.replace(" ", "  ").replace("'", "\u2019"), whose="orchestrator")
    entry = ledger.entry(first)
    assert (entry["whose"], entry["explanation"]["phase_option"], len(entry["repeats"])) == ("user", "B", 1)
    # The reason of what it recommends, then why it is asked: the explanation rests on both.
    reason = now.replace("the user's wish", "smaller")
    for text in (reason, reason.replace("Recommended:", "Why asked: the disk is full\nRecommended:")):
        assert ledger.ask(original=text) == first
        assert ledger.entry(first)["explanation"] is None
        ledger.explain(first, phase_option="B")
    assert len(ledger("show", "--kind", "question")["entries"]) == 1


def test_a_repeat_in_other_words_is_linked_to_its_question(ledger: Ledger) -> None:
    first = ledger.ask()
    out = ledger(
        "ask",
        *("--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user"),
        *("--original", "Question 1 still waits: keep the cache?", "--same-as", first),
    )
    assert out == {"id": first, "state": "for-user", "status": "known"}
    entry = ledger.entry(first)
    assert [repeat["text"] for repeat in entry["repeats"]] == ["Question 1 still waits: keep the cache?"]
    assert entry["original"] == QUESTION
    assert len(ledger("show", "--kind", "question")["entries"]) == 1


@pytest.mark.parametrize("target", ["Q-9", "closed", "other-task", "other-phase", "O-1"])
def test_a_repeat_names_an_open_question_of_its_task_and_phase(ledger: Ledger, target: str) -> None:
    first = ledger.ask()
    ledger("order", "--words", "#10 is not cut short")
    if target == "closed":
        ledger("settle", "--id", first, "--by", "user", "--answer", "A")
        ledger("sent", "--id", first)
    task, phase = (
        (11 if target == "other-task" else 10),
        ("diagnose-task" if target == "other-phase" else "create-plan"),
    )
    same = first if target in ("closed", "other-task", "other-phase") else target
    args = ["--task", str(task), "--phase", phase, "--number", "1", "--whose", "user"]
    _unchanged(ledger, "ask", *args, "--original", "again?", "--same-as", same)


@pytest.mark.parametrize(
    "args",
    [
        ["--task", "10", "--phase", "release", "--number", "1", "--whose", "user", "--original", "?"],
        ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "nobody", "--original", "?"],
        ["--task", "x", "--phase", "create-plan", "--number", "1", "--whose", "user", "--original", "?"],
        ["--task", "10", "--phase", "create-plan", "--number", "1", "--original", "?"],
        ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user", "--blocks", "a-release"],
    ],
)
def test_bad_arguments_are_an_error_in_json(ledger: Ledger, args: list[str]) -> None:
    out = ledger("ask", *args, code=2)
    assert out["error"] == "bad arguments"
    assert ledger.file() is None


def test_a_question_marked_always_the_users_goes_to_the_user(ledger: Ledger) -> None:
    """The mark is the orchestrator's, the ``Whose:`` the phase's: a question that only the user may answer waits for
    the user, whatever the phase thought."""
    marked = ledger.ask("--always-user", "issue", whose="orchestrator")
    finish = ("--blocks", "merge", "--always-user", "merge")
    merge = ledger.ask(*finish, whose="orchestrator", phase="implement-task", original="Finish?")
    assert ledger.entry(marked)["state"] == ledger.entry(merge)["state"] == "for-user"
    assert ledger.entry(marked)["always_user"] == "issue"
    assert ledger.entry(merge)["blocks"] == "merge"


# --------------------------------------------------------------------------- #
# Answers given in the user's place
# --------------------------------------------------------------------------- #


def _settled_by_user(ledger: Ledger) -> str:
    question = ledger.ask(original="Which lane?")
    ledger("settle", "--id", question, "--by", "user", "--answer", "feature")
    return question


def test_the_orchestrator_answers_on_what_it_names(ledger: Ledger) -> None:
    order = ledger("order", "--words", "the plans run on the agents' own model")["id"]
    decided = _settled_by_user(ledger)
    on_order = ledger.ask(whose="orchestrator", original="Which model?")
    on_question = ledger.ask(whose="user", original="Lane of the follow-up?")
    alone = ledger.ask(whose="orchestrator", original="Go on?")

    settled = ledger.write(
        "settle", "--id", on_order, "--by", "orchestrator", "--answer", "A", "--rests-on", order, "--why", "the order"
    )
    assert settled["state"] == "settled"
    assert {key: settled["answer"][key] for key in ("by", "text", "rests_on", "only_answer", "why")} == {
        "by": "orchestrator",
        "text": "A",
        "rests_on": order,
        "only_answer": False,
        "why": "the order",
    }
    # A question whose phase said it is the user's needs an entry to rest on.
    ledger(
        "settle", "--id", on_question, "--by", "orchestrator", "--answer", "B", "--rests-on", decided, "--why", "same"
    )
    out = ledger.write(
        "settle", "--id", alone, "--by", "orchestrator", "--answer", "yes", "--only-answer", "--why", "no other"
    )
    assert (out["answer"]["only_answer"], out["answer"]["rests_on"]) == (True, None)


@pytest.mark.parametrize(
    "case",
    [
        "no-why",
        "no-basis",
        "both-bases",
        "unknown-basis",
        "lifted-order",
        "orchestrators-answer",
        "open-question",
        "instruction",
        "only-answer-on-users",
        "always-user-issue",
        "always-user-publication",
        "always-user-principle",
        "always-user-surface",
        "always-user-merge",
        "blocks-merge",
    ],
)
def test_an_answer_in_the_users_place_is_refused_without_its_ground(ledger: Ledger, case: str) -> None:
    order = ledger("order", "--words", "go on")["id"]
    whose = "user" if case in ("only-answer-on-users", "blocks-merge") else "orchestrator"
    marks = []
    if case.startswith("always-user-"):
        marks = ["--always-user", case.removeprefix("always-user-")]
    elif case == "blocks-merge":
        marks = ["--blocks", "merge"]
    question = ledger.ask(*marks, whose=whose)
    basis = {
        "no-why": ["--rests-on", order],
        "no-basis": ["--why", "it seems right"],
        "both-bases": ["--rests-on", order, "--only-answer", "--why", "both"],
        "unknown-basis": ["--rests-on", "O-9", "--why", "w"],
        "orchestrators-answer": [],
        "open-question": [],
        "instruction": [],
        "only-answer-on-users": ["--only-answer", "--why", "w"],
    }.get(case, ["--rests-on", order, "--why", "w"])
    if case == "lifted-order":
        ledger("lift", "--id", order, "--why", "the user changed their mind")
    if case == "orchestrators-answer":
        other = ledger.ask(whose="orchestrator", original="Other?")
        ledger("settle", "--id", other, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "w")
        basis = ["--rests-on", other, "--why", "w"]
    if case == "open-question":
        basis = ["--rests-on", ledger.ask(original="Open?"), "--why", "w"]
    if case == "instruction":
        made = ledger("instruct", "--task", "10", "--phase", "create-plan", "--text", "fix it if small", "--why", "w")
        basis = ["--rests-on", made["id"], "--why", "w"]
    _unchanged(ledger, "settle", "--id", question, "--by", "orchestrator", "--answer", "A", *basis)
    # The user answers it all the same.
    assert ledger.write("settle", "--id", question, "--by", "user", "--answer", "A")["answer"]["by"] == "user"


@pytest.mark.parametrize("basis", ["order", "only-answer"])
def test_what_a_question_blocks_does_not_say_who_answers_it(ledger: Ledger, basis: str) -> None:
    """A question of a review that holds the merge, the orchestrator's by its ``Whose:``: an earlier decision, or the
    one sensible answer, settles it."""
    order = ledger("order", "--words", "fix what the review finds")["id"]
    question = ledger.ask("--blocks", "merge", whose="orchestrator", phase="implement-task", original="Fix F-2?")
    assert ledger.entry(question)["state"] == "for-orchestrator"
    assert ledger.write("state", "--id", question, "--to", "for-user")["state"] == "for-user"
    assert ledger.write("state", "--id", question, "--to", "for-orchestrator")["state"] == "for-orchestrator"
    ground = ["--rests-on", order] if basis == "order" else ["--only-answer"]
    settled = ledger.write("settle", "--id", question, "--by", "orchestrator", "--answer", "fix", *ground, "--why", "w")
    assert (settled["state"], settled["blocks"]) == ("settled", "merge")


def test_a_closed_question_is_never_settled_again(ledger: Ledger) -> None:
    settled = _settled_by_user(ledger)
    withdrawn = ledger.ask(original="Withdrawn?")
    ledger("withdraw", "--id", withdrawn, "--why", "the user took the phase over")
    for question in (settled, withdrawn):
        _unchanged(ledger, "settle", "--id", question, "--by", "user", "--answer", "B")
    _unchanged(ledger, "settle", "--id", "Q-9", "--by", "user", "--answer", "B")
    _unchanged(ledger, "settle", "--id", ledger.ask(original="Empty?"), "--by", "user", "--answer", " ")


def test_an_answer_is_sent_once(ledger: Ledger) -> None:
    settled = _settled_by_user(ledger)
    waiting = ledger.ask(original="Open?")
    made = ledger(
        "instruct", "--task", "10", "--phase", "create-plan", "--text", "fix it if small", "--why", "an order"
    )
    # The orchestrator's own question about the epic goes to no phase: nothing to send.
    own = ledger.ask(phase="epic", task=EPIC, original="Release now?")
    ledger("settle", "--id", own, "--by", "user", "--answer", "yes")
    unsent = ledger("summary")["for_orchestrator"]["unsent"]
    assert [entry["id"] for entry in unsent] == [settled, made["id"]]

    _unchanged(ledger, "sent", "--id", waiting)
    _unchanged(ledger, "sent", "--id", own)
    assert ledger.write("sent", "--id", settled)["sent"]
    assert ledger.write("sent", "--id", made["id"])["sent"]
    for entry in (settled, made["id"]):
        _unchanged(ledger, "sent", "--id", entry)
    assert ledger("summary")["for_orchestrator"]["unsent"] == []


# --------------------------------------------------------------------------- #
# Instructions, withdrawals, notes
# --------------------------------------------------------------------------- #


def test_an_instruction_is_recorded_with_what_it_rests_on(ledger: Ledger) -> None:
    order = ledger("order", "--words", "fix the small findings")["id"]
    out = ledger(
        "instruct",
        *("--task", "10", "--phase", "implement-task", "--text", "fix it if small"),
        *("--why", "the user's order", "--rests-on", order),
    )
    assert out == {"id": "I-1"}
    entry = ledger.entry("I-1")
    assert {key: entry[key] for key in ("kind", "tasks", "phase", "text", "rests_on", "why", "sent")} == {
        "kind": "instruction",
        "tasks": [10],
        "phase": "implement-task",
        "text": "fix it if small",
        "rests_on": order,
        "why": "the user's order",
        "sent": None,
    }
    _unchanged(ledger, "instruct", "--task", "10", "--phase", "implement-task", "--text", "fix it")
    _unchanged(
        ledger,
        "instruct",
        "--task",
        "10",
        "--phase",
        "implement-task",
        "--text",
        "x",
        "--why",
        "w",
        "--rests-on",
        "O-9",
    )


def test_a_question_that_no_phase_waits_on_is_withdrawn_with_why(ledger: Ledger) -> None:
    question = ledger.ask()
    _unchanged(ledger, "withdraw", "--id", question)
    out = ledger.write("withdraw", "--id", question, "--why", "the user answered in the phase's session")
    assert (out["state"], out["withdrawn"]["why"], out["answer"]) == (
        "withdrawn",
        "the user answered in the phase's session",
        None,
    )
    _unchanged(ledger, "withdraw", "--id", question, "--why", "again")
    delivered = _settled_by_user(ledger)
    ledger("sent", "--id", delivered)
    _unchanged(ledger, "withdraw", "--id", delivered, "--why", "settled and sent")


def test_a_discussion_leaves_notes(ledger: Ledger) -> None:
    question = ledger.ask()
    _unchanged(ledger, "state", "--id", question)
    out = ledger.write("state", "--id", question, "--to", "in-discussion", "--note", "the user asks what A costs")
    assert out["state"] == "in-discussion"
    ledger("state", "--id", question, "--note", "A costs a day")
    assert [note["text"] for note in ledger.entry(question)["notes"]] == ["the user asks what A costs", "A costs a day"]
    ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    _unchanged(ledger, "state", "--id", question, "--to", "for-user")
    assert len(ledger.write("state", "--id", question, "--note", "said after")["notes"]) == 3


# --------------------------------------------------------------------------- #
# Orders and to-dos
# --------------------------------------------------------------------------- #


def test_an_order_is_the_users_words_until_lifted(ledger: Ledger) -> None:
    _unchanged(ledger, "order")
    _unchanged(ledger, "order", "--words", "")
    out = ledger("order", "--words", "#10 and #11 are not cut short", "--task", "10", "--task", "11")
    assert out == {"id": "O-1"}
    entry = ledger.entry("O-1")
    assert (entry["words"], entry["tasks"], entry["state"], entry["lifted"]) == (
        "#10 and #11 are not cut short",
        [10, 11],
        "in-force",
        None,
    )
    _unchanged(ledger, "lift", "--id", "O-1")
    lifted = ledger.write("lift", "--id", "O-1", "--why", "the user said so")
    assert (lifted["state"], lifted["lifted"]["why"]) == ("lifted", "the user said so")
    _unchanged(ledger, "lift", "--id", "O-1", "--why", "again")
    _unchanged(ledger, "lift", "--id", "Q-1", "--why", "no such order")


def test_a_text_is_read_from_the_standard_input(ledger: Ledger, monkeypatch: pytest.MonkeyPatch) -> None:
    """As it is, whatever a shell would do with it: the words of a phase and of the user hold anything."""
    text = 'Keep `rm -rf x` and $(x)?\nA. It\'s "yes"\n\n  B. no \\ $HOME'
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{text}\n"))  # a heredoc ends its text with a line break
    question = ledger.ask("--original", "-")
    assert ledger.entry(question)["original"] == text
    monkeypatch.setattr("sys.stdin", io.StringIO(f"{text}\n"))
    assert ledger.entry(ledger("order", "--words", "-")["id"])["words"] == text
    # One text for each command: the input can be read once. An empty one is refused as any other.
    args = ("settle", "--id", question, "--by", "orchestrator", "--only-answer")
    assert ledger(*args, "--answer", "-", "--why", "-", code=2)["error"] == "bad arguments"
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))
    _unchanged(ledger, "todo", "--for", "user", "--text", "-")


def test_a_todo_is_done_once(ledger: Ledger) -> None:
    _unchanged(ledger, "todo", "--for", "user")
    mine = ledger("todo", "--for", "orchestrator", "--text", "check the pull request before the merge", "--task", "10")
    theirs = ledger("todo", "--for", "user", "--text", "approve the prompt in #10's session")
    assert (mine, theirs) == ({"id": "T-1"}, {"id": "T-2"})
    assert (ledger.entry("T-1")["for"], ledger.entry("T-1")["state"], ledger.entry("T-2")["tasks"]) == (
        "orchestrator",
        "open",
        [],
    )
    out = ledger.write("done", "--id", "T-2", "--note", "approved")
    assert (out["state"], out["done"]["note"]) == ("done", "approved")
    assert ledger.write("done", "--id", "T-1")["done"]["note"] is None
    _unchanged(ledger, "done", "--id", "T-1")


# --------------------------------------------------------------------------- #
# Corrections
# --------------------------------------------------------------------------- #


def _correct(ledger: Ledger, question: str, answer: str, *more: str, by: str = "user") -> dict[str, Any]:
    return ledger.write("correct", "--id", question, "--by", by, "--answer", answer, "--reason", "a wrong click", *more)


def test_a_corrected_answer_replaces_the_old_one_kept_in_history(ledger: Ledger) -> None:
    question = _settled_by_user(ledger)
    assert ledger.entry(question)["history"] == []
    first = ledger.entry(question)["answer"]
    sent = ledger.write("sent", "--id", question)["sent"]
    out = _correct(ledger, question, "bug")
    assert (out["state"], out["sent"], out["withdrawn"]) == ("settled", None, None)
    assert set(out["answer"]) == set(first)
    assert (out["answer"]["by"], out["answer"]["text"]) == ("user", "bug")
    [old] = out["history"]
    assert old.pop("at").endswith("Z")
    assert old == {"answer": first, "sent": sent, "withdrawn": None, "reason": "a wrong click"}
    # An answer not sent yet is corrected too; the oldest comes first.
    _correct(ledger, question, "feature, after all")
    entry = ledger.entry(question)
    assert entry["answer"]["text"] == "feature, after all"
    assert [(old["answer"]["text"], old["sent"]) for old in entry["history"]] == [("feature", sent), ("bug", None)]


def test_a_corrected_answer_is_sent_again(ledger: Ledger) -> None:
    question = _settled_by_user(ledger)
    ledger("sent", "--id", question)
    _correct(ledger, question, "bug")
    unsent = ledger("summary")["for_orchestrator"]["unsent"]
    assert [(entry["id"], len(entry["history"])) for entry in unsent] == [(question, 1)]
    args = ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user"]
    assert ledger("ask", *args, "--original", "Which lane?") == {"id": question, "state": "settled", "status": "known"}
    assert ledger.write("sent", "--id", question)["sent"]
    _unchanged(ledger, "sent", "--id", question)
    assert ledger("summary")["for_orchestrator"]["unsent"] == []
    # The orchestrator's own question about the epic goes to no phase, corrected or not.
    own = ledger.ask(phase="epic", task=EPIC, original="Release now?")
    ledger("settle", "--id", own, "--by", "user", "--answer", "yes")
    _correct(ledger, own, "no")
    _unchanged(ledger, "sent", "--id", own)
    assert ledger("summary")["for_orchestrator"]["unsent"] == []


def test_a_correction_is_refused_without_its_ground(ledger: Ledger) -> None:
    order = ledger("order", "--words", "go on")["id"]
    users = _settled_by_user(ledger)
    waiting = ledger.ask(original="Open?")
    withdrawn = ledger.ask(original="Withdrawn?")
    ledger("withdraw", "--id", withdrawn, "--why", "the phase was started again")
    grounded = ["--rests-on", order, "--why", "the order"]

    def refused(question: str, *args: str) -> None:
        _unchanged(ledger, "correct", "--id", question, *args)

    by_user = ["--by", "user", "--answer", "B", "--reason", "r"]
    for question in (waiting, withdrawn, "Q-9", order):
        refused(question, *by_user)
    refused(users, "--by", "user", "--answer", "B")
    refused(users, "--by", "user", "--reason", "r")
    refused(users, "--by", "user", "--answer", " ", "--reason", "r")
    refused(users, "--by", "user", "--answer", "B", "--reason", " ")
    # The orchestrator never replaces the user's answer, whatever its ground.
    by_orchestrator = ["--by", "orchestrator", "--answer", "B", "--reason", "r"]
    refused(users, *by_orchestrator, *grounded)

    # Its own, it corrects on the grounds that ``settle`` asks, by the same code.
    own = ledger.ask(whose="orchestrator", original="Name?")
    said_users = ledger.ask(whose="user", original="Lane of the follow-up?")
    for question in (own, said_users):
        ledger("settle", "--id", question, "--by", "orchestrator", "--answer", "A", *grounded)
    refused(own, *by_orchestrator)
    refused(own, *by_user, "--only-answer")
    refused(said_users, *by_orchestrator, "--only-answer", "--why", "w")
    assert _correct(ledger, own, "B", "--only-answer", "--why", "no other", by="orchestrator")["answer"]["text"] == "B"
    # The user's answer replaces the orchestrator's, and stays theirs from then on.
    ledger("sent", "--id", said_users)
    assert _correct(ledger, said_users, "C")["answer"]["by"] == "user"
    refused(said_users, *by_orchestrator, *grounded)


def test_the_note_of_a_done_todo_is_amended(ledger: Ledger) -> None:
    todo = ledger("todo", "--for", "user", "--text", "approve the prompt")["id"]
    _unchanged(ledger, "amend", "--id", todo, "--note", "not done yet")
    first = ledger.write("done", "--id", todo)["done"]
    out = ledger.write("amend", "--id", todo, "--note", "a permission")
    assert (out["state"], out["done"]) == ("done", {"note": "a permission", "at": first["at"]})
    [old] = out["history"]
    assert (old["done"], old["at"][-1]) == (first, "Z")
    ledger("amend", "--id", todo, "--note", "a usage limit")
    entry = ledger.entry(todo)
    assert entry["done"]["note"] == "a usage limit"
    assert [old["done"]["note"] for old in entry["history"]] == [None, "a permission"]
    _unchanged(ledger, "amend", "--id", todo)
    _unchanged(ledger, "amend", "--id", todo, "--note", " ")
    _unchanged(ledger, "amend", "--id", _settled_by_user(ledger), "--note", "a question")


def test_an_entry_from_before_the_history_is_corrected(ledger: Ledger) -> None:
    question = _settled_by_user(ledger)
    todo = ledger("todo", "--for", "user", "--text", "approve the prompt")["id"]
    ledger("done", "--id", todo, "--note", "a permission")
    before = ledger.file()
    assert before is not None
    for entry in before["entries"]:
        del entry["history"]
    (ledger.work / LEDGER).write_text(json.dumps(before), encoding="utf-8")
    assert [entry["id"] for entry in ledger("summary")["for_orchestrator"]["unsent"]] == [question]
    assert _correct(ledger, question, "bug")["history"][0]["answer"]["text"] == "feature"
    assert ledger.write("amend", "--id", todo, "--note", "a limit")["history"][0]["done"]["note"] == "a permission"


def test_a_correction_that_no_phase_waits_for_stays_settled(ledger: Ledger) -> None:
    """The task is merged: no phase will receive the corrected answer, but it is still what the user decided."""
    question = _settled_by_user(ledger)
    ledger("sent", "--id", question)
    _correct(ledger, question, "bug")
    _unchanged(ledger, "withdraw", "--id", question)
    out = ledger.write("withdraw", "--id", question, "--why", "the task is merged")
    assert (out["state"], out["sent"], out["withdrawn"]["why"]) == ("settled", None, "the task is merged")
    assert ledger("summary")["for_orchestrator"]["unsent"] == []
    _unchanged(ledger, "sent", "--id", question)
    _unchanged(ledger, "withdraw", "--id", question, "--why", "again")
    # A repeat of its text is a new question, and the answer is still a basis.
    repeat = ledger.ask(original="Which lane?")
    assert repeat != question
    ledger("settle", "--id", repeat, "--by", "orchestrator", "--answer", "bug", "--rests-on", question, "--why", "same")
    # It is corrected again: the withdrawal goes to the history with its answer.
    again = _correct(ledger, question, "feature")
    assert (again["withdrawn"], again["history"][-1]["withdrawn"]["why"]) == (None, "the task is merged")
    assert question in [entry["id"] for entry in ledger("summary")["for_orchestrator"]["unsent"]]


def test_an_answer_that_never_reached_its_phase_is_withdrawn_as_before(ledger: Ledger) -> None:
    question = _settled_by_user(ledger)
    _correct(ledger, question, "bug")
    assert ledger.write("withdraw", "--id", question, "--why", "the phase was started again")["state"] == "withdrawn"


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #


def test_summary_says_what_waits_for_whom(ledger: Ledger) -> None:
    empty = ledger("summary")
    assert empty == {
        "for_user": {"questions": [], "in_discussion": [], "todos": []},
        "for_orchestrator": {"questions": [], "reports": [], "todos": [], "unsent": [], "to_explain": []},
        "orders": [],
        "notice": {"count": 0, "by_task": []},
    }
    plan = ledger.ask(task=10)
    plan_2 = ledger.ask(task=10, original="Second?")
    implement = ledger.ask(task=11, phase="implement-task", original="Fix F-1?")
    discussed = ledger.ask(task=11, phase="implement-task", original="Fix F-2?")
    ledger("state", "--id", discussed, "--to", "in-discussion")
    ledger.explain(plan_2, phase_option=None)
    mine = ledger.ask(whose="orchestrator", original="Name?")
    order = ledger("order", "--words", "pause")["id"]
    ledger("lift", "--id", ledger("order", "--words", "old")["id"], "--why", "w")
    their_todo = ledger("todo", "--for", "user", "--text", "open the link", "--task", "12", "--task", "10")["id"]
    my_todo = ledger("todo", "--for", "orchestrator", "--text", "close the sessions")["id"]
    ledger("done", "--id", ledger("todo", "--for", "user", "--text", "done already")["id"])

    out = ledger("summary")
    # What waits for its explanation, the discussion too; and no entry repeats one that is recorded.
    assert out["for_orchestrator"].pop("to_explain") == [plan, implement, discussed]
    assert all("explanation" not in entry for entry in out["for_user"]["questions"])
    ids = {
        part: {key: [entry["id"] for entry in entries] for key, entries in out[part].items()}
        for part in ("for_user", "for_orchestrator")
    }
    assert ids == {
        "for_user": {"questions": [plan, plan_2, implement], "in_discussion": [discussed], "todos": [their_todo]},
        "for_orchestrator": {"questions": [mine], "reports": [], "todos": [my_todo], "unsent": []},
    }
    assert [entry["id"] for entry in out["orders"]] == [order]
    # In the order the user is asked: the implementation, then the plan, then the to-do.
    assert out["notice"] == {
        "count": 4,
        "by_task": [
            {"task": 11, "phase": "implement-task", "count": 1},
            {"task": 10, "phase": "create-plan", "count": 2},
            {"task": 12, "phase": None, "count": 1},
        ],
    }


def test_next_unstacks_in_the_users_order(ledger: Ledger) -> None:
    assert ledger("next") == {"entry": None}
    todo = ledger("todo", "--for", "user", "--text", "try it on the phone")["id"]
    own = ledger.ask(phase="epic", task=EPIC, original="Release now?")
    plan = ledger.ask(task=10, original="Plan?")
    diagnosis = ledger.ask(task=13, phase="diagnose-task", original="Cause?")
    setup = ledger.ask(task=11, phase="implement-setup-task", original="Fix?")
    pull = ledger.ask("--blocks", "pull-request", task=12, phase="implement-task", original="Before the PR?")
    merge = ledger.ask("--blocks", "merge", task=11, phase="implement-task", original="Finish?")
    implement = ledger.ask(task=12, phase="implement-task", original="Fix F-2?")
    ledger.ask(whose="orchestrator", original="Mine?")

    order = [merge, pull, setup, implement, plan, diagnosis, own, todo]
    assert ledger("next")["entry"]["id"] == merge
    seen, after = [], None
    while True:
        out = ledger("next", *(["--after", after] if after else []))
        if out["entry"] is None:
            break
        after = out["entry"]["id"]
        seen.append(after)
        if after.startswith("Q-"):  # each card is answered before the next one; the to-do is "not yet"
            ledger("settle", "--id", after, "--by", "user", "--answer", "A")
    assert seen == order
    # A to-do answered "not yet" stays open, and is given again by the next unstacking.
    assert ledger("next")["entry"]["id"] == todo
    _unchanged(ledger, "next", "--after", "Q-99")


def test_show_filters_the_entries(ledger: Ledger) -> None:
    question = ledger.ask()
    _settled_by_user(ledger)
    ledger("order", "--words", "go")
    ledger("todo", "--for", "user", "--text", "look")
    assert [entry["id"] for entry in ledger("show")["entries"]] == [question, "Q-2", "O-1", "T-1"]
    assert [entry["id"] for entry in ledger("show", "--kind", "question", "--state", "settled")["entries"]] == ["Q-2"]
    assert [entry["id"] for entry in ledger("show", "--state", "open")["entries"]] == ["T-1"]


def _ids(entries: list[dict[str, Any]]) -> list[str]:
    return [entry["id"] for entry in entries]


def test_what_the_ledger_holds_for_one_task(ledger: Ledger) -> None:
    """What names it, another task beside it or not; in the summary, the orders that name no task hold for it too."""
    ledger.ask(task=10)
    ledger.ask(task=11)
    ledger.ask(task=11, whose="orchestrator", original="Which name?")
    ledger.ask(phase="epic", task=EPIC, original="Go on?")
    ledger("order", "--words", "pause")
    ledger("order", "--words", "both", "--task", "10", "--task", "11")
    ledger("order", "--words", "the other one", "--task", "11")
    ledger("order", "--words", "over")
    ledger("lift", "--id", "O-4", "--why", "w")
    ledger("todo", "--for", "user", "--text", "look", "--task", "11", "--task", "10")
    ledger("todo", "--for", "user", "--text", "of no task")
    ledger("instruct", "--task", "10", "--phase", "create-plan", "--text", "fix it", "--why", "w")
    assert _ids(ledger("show", "--task", "10")["entries"]) == ["Q-1", "O-2", "T-1", "I-1"]
    assert _ids(ledger("show", "--task", str(EPIC))["entries"]) == ["Q-4"]
    assert _ids(ledger("show", "--task", "11", "--kind", "question", "--state", "for-user")["entries"]) == ["Q-2"]

    out = ledger("summary", "--task", "10")
    assert (_ids(out["for_user"]["questions"]), _ids(out["for_user"]["todos"])) == (["Q-1"], ["T-1"])
    assert out["for_orchestrator"]["questions"] == []
    assert _ids(out["for_orchestrator"]["unsent"]) == ["I-1"]
    assert _ids(out["orders"]) == ["O-1", "O-2"]
    assert out["notice"] == {
        "count": 2,
        "by_task": [{"task": 10, "phase": "create-plan", "count": 1}, {"task": 11, "phase": None, "count": 1}],
    }
    assert set(out) == set(ledger("summary"))
    assert ledger("summary")["notice"]["count"] == 5
    assert _ids(ledger("summary", "--task", "99")["orders"]) == ["O-1"]


def test_what_rests_on_an_answer(ledger: Ledger) -> None:
    """The present answers alone: one that was corrected since rests on something else."""
    basis, other, moved = (ledger.ask(original=f"Question {n}?", phase="diagnose-task") for n in range(3))
    grounded = ["--by", "orchestrator", "--answer", "A", "--why", "same", "--rests-on", basis]
    ledger("settle", "--id", basis, "--by", "user", "--answer", "A")
    for question in (other, moved):
        ledger("settle", "--id", question, *grounded)
    ledger("instruct", "--task", "11", "--phase", "create-plan", "--text", "t", "--why", "w", "--rests-on", basis)
    ledger("instruct", "--task", "11", "--phase", "create-plan", "--text", "t", "--why", "w")
    ledger.ask(original="Open?")
    assert _ids(ledger("show", "--rests-on", basis)["entries"]) == [other, moved, "I-1"]
    ledger("correct", "--id", moved, "--by", "user", "--answer", "B", "--reason", "r")
    assert _ids(ledger("show", "--rests-on", basis)["entries"]) == [other, "I-1"]
    assert _ids(ledger("show", "--rests-on", basis, "--task", "11")["entries"]) == ["I-1"]
    assert ledger("show", "--rests-on", moved)["entries"] == []
    assert _unchanged(ledger, "show", "--rests-on", "Q-9")["error"] == "unknown id"
    _unchanged(ledger, "show", "--id", "Q-9")


# --------------------------------------------------------------------------- #
# The explanations and the cards
# --------------------------------------------------------------------------- #

FRENCH = {
    "view": "Mon avis :",
    "explain": "Pas clair ? Répondez « explique ».",
    "my_mark": "(mon avis)",
    "phase_mark": "(le choix de la phase)",
    "plan_mark": "(le choix du plan)",
    "example": "Exemple :",
    "settled": "Déjà réglé par la phase :",
    "links": "Liens :",
    "done": "Fait",
    "not_yet": "Pas encore",
}


def _labels(shown: dict[str, Any]) -> list[str]:
    return [option["label"] for option in shown["card"]["options"]]


def test_a_question_is_not_shown_without_its_explanation(ledger: Ledger) -> None:
    question = ledger.ask()

    def missing(*expected: str) -> None:
        for shown in (ledger("next"), ledger("card", "--id", question)):
            assert shown["entry"]["id"] == question and "explanation" not in shown["entry"]
            assert shown["missing"] == list(expected)
            assert (shown["message"] is None, shown["card"] is None) == (bool(expected), bool(expected))

    missing("explanation", "words")
    ledger("words", "--english")
    missing("explanation")
    ledger.explain(question)
    missing()
    # One in discussion, or settled and corrected by the user, is shown again; next does not give it.
    ledger("state", "--id", question, "--to", "in-discussion")
    assert ledger("next") == {"entry": None}
    assert ledger("card", "--id", question)["card"]
    ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    assert ledger("card", "--id", question)["card"]
    ledger("withdraw", "--id", question, "--why", "the phase was started again")
    order = ledger("order", "--words", "go")["id"]
    for refused in (question, ledger.ask(whose="orchestrator", original="Name?"), order, "Q-9"):
        _unchanged(ledger, "card", "--id", refused)
    assert ledger.given(json.dumps(EXPLANATION), "explain", "--id", question, code=1)["error"]


@pytest.mark.parametrize(
    ("change", "key"),
    [
        ({"why": ...}, "why"),
        ({"rewording": "Keep it?"}, "rewording"),
        ({"question": " "}, "question"),
        ({"example": ""}, "example"),
        ({"settled": ["a", "b"]}, "settled"),
        ({"task": "The build"}, "task"),
        ({"task": "#101, The build"}, "task"),
        ({"options": EXPLANATION["options"][:1]}, "options"),
        ({"options": (EXPLANATION["options"] * 3)[:5]}, "options"),
        ({"options": ["Keep it", "Drop it"]}, "options.A"),
        ({"options": [{"label": "Keep it"}, EXPLANATION["options"][1]]}, "options.A.does"),
        ({"links": "https://example.org"}, "links"),
        ({"links": [""]}, "links"),
        ({"view": "A"}, "view"),
        ({"view": {"answer": "A", "why": ""}}, "view.why"),
        ({"my_option": "C"}, "my_option"),
        ({"my_option": "AB"}, "my_option"),
        ({"phase_option": "B"}, "phase_option"),
        ({"phase_option": None}, "phase_option"),
    ],
)
def test_an_explanation_is_whole_or_refused(ledger: Ledger, change: dict[str, Any], key: str) -> None:
    question = ledger.ask()
    ledger.explain(question)
    before = ledger.file()
    given = {name: value for name, value in {**EXPLANATION, **change}.items() if value is not ...}
    out = ledger.given(json.dumps(given), "explain", "--id", question, code=1)
    assert set(out) == {"error", "detail"} and re.search(rf"(^|; ){re.escape(key)} ", out["detail"]), out
    assert ledger.file() == before


@pytest.mark.parametrize("text", ["", "keep it", "[]", '{"task": "\\ud83d"}', '{"why": "a", "why": "b"}'])
def test_what_is_no_object_is_refused(ledger: Ledger, text: str) -> None:
    question = ledger.ask()
    before = ledger.file()
    for args in (("explain", "--id", question), ("words",)):
        assert ledger.given(text, *args, code=1)["error"] == "not a JSON object"
    assert ledger.file() == before


def test_each_card_of_an_unstacking_is_ready(ledger: Ledger) -> None:
    """Two questions of one message, each with its own whole explanation: the second is as complete as the first."""
    form = "[phase: question] create-plan · #10\n"
    asked = "{}. {}\n   A. Yes — x\n   B. No — y\n   Recommended: B — y\n   Whose: the user's — x\n"
    _record(ledger, ("m-1", form + asked.format(1, "Keep the cache?") + asked.format(2, "Empty it at night?")))
    ledger("words", "--english")
    second = {
        "task": "#10, Accélérer le build, pour voir un changement tout de suite",
        "question": "Vider le cache chaque nuit ?",
        "why": "Il était périmé lundi.",
        "example": None,
        "settled": None,
        "links": [],
    }
    ledger.explain("Q-1", phase_option="B")
    ledger.explain("Q-2", phase_option="B", **second)

    first = ledger("next")
    assert first["message"] == (
        "#10, Speed up the build, so that a change is seen at once\n\n"
        "The build is slow without it, and it was wrong twice this week.\n\n"
        "Do we keep the cache of the build?\n\n"
        "- **A. Keep it (my view)** — A build takes one minute.\n"
        "- **B. Drop it (the phase's choice)** — A build takes five minutes, and is never wrong.\n\n"
        "Example: On Monday, an old page was shown for an hour.\n\n"
        "Settled by the phase itself: The cache is emptied each night.\n\n"
        "Links:\n\n- [The plan](https://example.org/plan)\n\n"
        "My view: A, telling it to test the emptying — you build ten times a day"
    )
    assert first["card"] == {
        "question": "#10, Speed up the build, so that a change is seen at once\n\n"
        "Do we keep the cache of the build?\n\n"
        "My view: A, telling it to test the emptying — you build ten times a day\n\n"
        'Not clear? Answer "explain".',
        "header": "#10",
        "multiSelect": False,
        "options": [
            {"label": "A. Keep it (my view)", "description": "A build takes one minute."},
            {
                "label": "B. Drop it (the phase's choice)",
                "description": "A build takes five minutes, and is never wrong.",
            },
        ],
    }

    import epic_ledger  # type: ignore[import-not-found]

    assert epic_ledger.main(["next", "--issue", str(EPIC), "--after", "Q-1"]) == 0
    raw = ledger._capsys.readouterr().out  # noqa: SLF001
    assert "Accélérer le build" in raw and " — " in raw
    then = json.loads(raw)
    assert then["entry"]["id"] == "Q-2"
    assert then["message"].split("\n\n") == [
        second["task"],
        second["why"],
        second["question"],
        first["message"].split("\n\n")[3],
        first["message"].split("\n\n")[-1],
    ]
    assert then["card"]["question"].split("\n\n") == [
        second["task"],
        second["question"],
        *first["card"]["question"].split("\n\n")[-2:],
    ]
    assert then["card"]["options"] == first["card"]["options"]


@pytest.mark.parametrize(
    ("line", "mine", "phases", "labels"),
    [
        ("Recommended: A", "B", "A", ["A. Keep it (the phase's choice)", "B. Drop it (my view)"]),
        ("Recommended: A", "A", "A", ["A. Keep it (my view) (the phase's choice)", "B. Drop it"]),
        ("Story\u2019s choice: B", "B", "B", ["A. Keep it", "B. Drop it (my view) (plan's choice)"]),
        ("Whose: the user's", None, None, ["A. Keep it", "B. Drop it"]),
        ("Recommended: the first one", None, "A", ["A. Keep it (the phase's choice)", "B. Drop it"]),
    ],
    ids=["they differ", "they agree", "a plan's", "none", "read by the orchestrator"],
)
def test_the_options_say_who_chose_them(
    ledger: Ledger, line: str, mine: str | None, phases: str | None, labels: list[str]
) -> None:
    ledger("words", "--english")
    ledger.explain(ledger.ask(original=QUESTION.replace("Recommended: A", line)), my_option=mine, phase_option=phases)
    shown = ledger("next")
    assert _labels(shown) == labels
    assert all(f"- **{label}** — " in shown["message"] for label in labels)


def test_the_cards_speak_the_users_language(ledger: Ledger) -> None:
    question = ledger.ask()
    ledger.explain(question)
    before = ledger.file()
    for wrong, key in (
        ({name: text for name, text in FRENCH.items() if name != "done"}, "done"),
        ({**FRENCH, "links": " "}, "links"),
        ({**FRENCH, "title": "Question"}, "title"),
    ):
        assert key in ledger.given(json.dumps(wrong), "words", code=1)["detail"]
    assert ledger.file() == before
    assert ledger.given(json.dumps(FRENCH), "words") == {"status": "recorded"}
    shown = ledger("next")
    for text in (shown["message"], shown["card"]["question"]):
        assert "\n\nMon avis : A, telling it to test the emptying — you build ten times a day" in text
    assert shown["card"]["question"].endswith("\n\nPas clair ? Répondez « explique ».")
    assert all(f"\n\n{FRENCH[key]}" in shown["message"] for key in ("example", "settled", "links"))
    assert _labels(shown) == ["A. Keep it (mon avis) (le choix de la phase)", "B. Drop it"]
    assert ledger("words", "--english") == {"status": "recorded"}
    assert _labels(ledger("next")) == ["A. Keep it (my view) (the phase's choice)", "B. Drop it"]


def test_a_todo_of_the_user_has_its_card(ledger: Ledger) -> None:
    text = "Open the preview of #12 on your phone, and say whether the button is there"
    todo = ledger("todo", "--for", "user", "--text", text, "--task", "12")["id"]
    assert (ledger("next")["missing"], ledger("next")["card"]) == (["words"], None)
    ledger.given(json.dumps(FRENCH), "words")
    shown = ledger("next")
    assert (shown["entry"]["id"], shown["missing"], shown["message"]) == (todo, [], text)
    assert shown["card"] == {
        "question": f"{text}\n\nPas clair ? Répondez « explique ».",
        "header": "#12",
        "multiSelect": False,
        "options": [{"label": "Fait", "description": ""}, {"label": "Pas encore", "description": ""}],
    }
    assert ledger("card", "--id", todo) == shown
    of_none = ledger("todo", "--for", "user", "--text", "Update the app")["id"]
    assert ledger("card", "--id", of_none)["card"]["header"] == "epic"
    mine = ledger("todo", "--for", "orchestrator", "--text", "close the sessions")["id"]
    ledger("done", "--id", todo)
    for refused in (mine, todo):
        _unchanged(ledger, "card", "--id", refused)


def test_a_question_of_the_epic_needs_no_number(ledger: Ledger) -> None:
    ledger("words", "--english")
    own = ledger.ask(phase="epic", task=EPIC, original="Release now?")
    ledger.explain(own, task="The epic of the reports", phase_option=None)
    assert ledger("next")["card"]["header"] == "epic"


def test_a_question_from_before_the_explanations_is_explained(ledger: Ledger) -> None:
    question = ledger.ask()
    before = ledger.file()
    assert before is not None
    [old] = before["entries"]
    del old["explanation"]
    old |= {"rewording": "The cache?", "view": "A: faster"}
    (ledger.work / LEDGER).write_text(json.dumps(before), encoding="utf-8")
    ledger("words", "--english")
    assert ledger("summary")["for_orchestrator"]["to_explain"] == [question]
    assert ledger("next")["missing"] == ["explanation"]
    assert (ledger.entry(question)["rewording"], ledger.entry(question)["view"]) == ("The cache?", "A: faster")
    ledger.explain(question)
    assert ledger("next")["card"] and ledger("summary")["for_orchestrator"]["to_explain"] == []


def test_a_list_in_an_option_stays_under_it(ledger: Ledger) -> None:
    """What an abandon loses is a list, which must not read as more options."""
    ledger("words", "--english")
    does = "This is lost:\n- the branch\n\n- the pull request"
    ledger.explain(ledger.ask(), options=[{"label": "Abandon it", "does": does}, EXPLANATION["options"][1]])
    shown = ledger("next")
    listed = "** — This is lost:\n  - the branch\n\n  - the pull request\n- **B. Drop it** — "
    assert listed in shown["message"]
    assert shown["card"]["options"][0]["description"] == does


def test_the_guide_is_the_page_and_its_example_is_accepted(ledger: Ledger) -> None:
    import epic_ledger  # type: ignore[import-not-found]

    ledger.ask(whose="orchestrator", original="Name?")
    question = ledger.ask(task=12)
    before = ledger.file()
    out = ledger("explain", "--guide")
    page = epic_ledger.GUIDE.read_text(encoding="utf-8")
    assert epic_ledger.GUIDE.name == "explained-cards.md"
    assert out == {"to_explain": [question], "guide": page}
    assert ledger.file() == before
    assert all(f"`{key}`" in page for key in EXPLANATION)
    [example] = re.findall(r"^```json\n(.*?)^```$", page, re.MULTILINE | re.DOTALL)
    ledger("ask", *("--task", "12", "--phase", "create-plan", "--number", "1", "--whose", "user"),
           *("--original", QUESTION.replace("Recommended: A", "Recommended: B")))  # fmt: skip
    ledger.given(example, "explain", "--id", question)
    assert ledger.entry(question)["explanation"] == json.loads(example)
    for args in ([], ["--guide", "--id", question]):
        assert ledger("explain", *args, code=2)["error"] == "bad arguments"


# --------------------------------------------------------------------------- #
# Where it is written and read
# --------------------------------------------------------------------------- #


def test_init_writes_an_empty_ledger_once(ledger: Ledger) -> None:
    assert ledger("init") == {"status": "created"}
    assert ledger.file() == {"version": 1, "epic": EPIC, "entries": []}
    ledger("order", "--words", "go")
    assert ledger("init") == {"status": "exists"}
    assert len(ledger.file()["entries"]) == 1  # type: ignore[index]


def test_writes_go_to_the_documents_directory_and_are_pushed_by_epic_docs(git_ledger: Ledger) -> None:
    head = git_ledger.head(SAMPLE_BASE)
    question = git_ledger.ask()
    # Only the directory of the documents, nothing committed nor pushed.
    assert git_ledger.file() is not None
    assert git_ledger.sample.git("status", "--porcelain", cwd=git_ledger.sample.main).stdout == ""
    assert git_ledger.sample.git("rev-parse", "HEAD", cwd=git_ledger.work).stdout.strip() == head
    assert git_ledger.head(SAMPLE_BASE) == head
    assert sorted(path.name for path in git_ledger.work.parent.iterdir()) == [f"SMP-{EPIC}", f"SMP-{EPIC}.lock"]

    assert git_ledger.push()["status"] == "pushed"
    assert not git_ledger.work.exists()
    assert json.loads(git_ledger.remote(LEDGER) or "")["entries"][0]["id"] == question
    # Read from the base once pushed, then written again in a directory opened from it.
    assert git_ledger.entry(question)["state"] == "for-user"
    assert not git_ledger.work.exists()
    git_ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    assert [entry["id"] for entry in git_ledger.file()["entries"]] == [question]  # type: ignore[index]


def test_an_absent_ledger_reads_as_empty_and_opens_nothing(git_ledger: Ledger) -> None:
    assert git_ledger("show") == {"entries": []}
    assert git_ledger("next") == {"entry": None}
    assert not git_ledger.work.exists()


def test_the_ledger_waiting_in_the_documents_pull_request_is_the_one_read(git_ledger: Ledger) -> None:
    """Where the base refuses direct pushes: what was pushed is on the documents' branch, not on the base."""
    hook = git_ledger.sample.origin / "hooks" / "update"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f'#!/bin/sh\n[ "$1" != refs/heads/{SAMPLE_BASE} ] || exit 1\n', encoding="utf-8")
    hook.chmod(0o755)
    question = git_ledger.ask()
    assert git_ledger.push()["status"] == "pull-request"
    assert git_ledger.remote(LEDGER) is None and git_ledger.remote(LEDGER, BRANCH) is not None
    assert git_ledger.entry(question)["state"] == "for-user"
    git_ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    assert git_ledger.push()["status"] == "pull-request"
    assert json.loads(git_ledger.remote(LEDGER, BRANCH) or "")["entries"][0]["state"] == "settled"


def test_a_write_that_fails_leaves_the_ledger_as_it_was(ledger: Ledger, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger.ask()
    before = (ledger.work / LEDGER).read_text(encoding="utf-8")

    def fails(*_args: Any) -> None:
        raise OSError("no space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", fails)
        out = ledger("order", "--words", "go", code=2)
    assert "no space left" in out["detail"]
    assert (ledger.work / LEDGER).read_text(encoding="utf-8") == before
    assert sorted(path.name for path in ledger.work.parent.iterdir()) == [f"SMP-{EPIC}", f"SMP-{EPIC}.lock"]
    assert [path for path in ledger.work.rglob("*") if path.is_file()] == [ledger.work / LEDGER]


def test_writers_in_turn_lose_nothing(ledger: Ledger, monkeypatch: pytest.MonkeyPatch) -> None:
    import epic_ledger  # type: ignore[import-not-found]

    ledger("init")
    codes: list[int] = []

    def write(words: str) -> None:
        codes.append(epic_ledger.main(["order", "--issue", str(EPIC), "--words", words]))

    writers = [threading.Thread(target=write, args=(f"order {n}",)) for n in range(6)]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(60)
    ledger._capsys.readouterr()  # noqa: SLF001
    assert codes == [0] * 6
    entries = ledger.file()["entries"]  # type: ignore[index]
    assert sorted(entry["words"] for entry in entries) == [f"order {n}" for n in range(6)]
    assert sorted(entry["id"] for entry in entries) == [f"O-{n}" for n in range(1, 7)]


def test_only_an_epic_has_a_ledger(git_ledger: Ledger) -> None:
    git_ledger.github.issue(EPIC).labels = ["kind:feature", "target:product"]
    assert git_ledger("summary", code=1)["error"] == "not an epic"
    assert git_ledger("order", "--words", "go", code=1)["error"] == "not an epic"
    assert not git_ledger.work.exists()


def test_a_ledger_that_cannot_be_read_is_an_error(ledger: Ledger) -> None:
    ledger("init")
    (ledger.work / LEDGER).write_text("<<<<<<< ours\n", encoding="utf-8")
    assert ledger("summary", code=2)["error"] == "the ledger cannot be read"
    assert ledger("order", "--words", "go", code=2)["error"] == "the ledger cannot be read"


# --------------------------------------------------------------------------- #
# What the code review asked
# --------------------------------------------------------------------------- #


def test_an_open_directory_reads_the_epics_labels_no_more(ledger: Ledger) -> None:
    """The directory is made for an epic only: once it is there, no command asks GitHub again."""
    ledger.ask()
    reads = ledger.label_reads()
    ledger.ask(original="Second?")
    ledger("summary")
    ledger("next")
    assert ledger.label_reads() == reads


def test_a_repeat_of_an_answer_not_yet_sent_is_the_same_question(ledger: Ledger) -> None:
    """The answer is sent, never asked again; once it is sent, the same text is a new question."""
    first = ledger.ask()
    ledger("settle", "--id", first, "--by", "user", "--answer", "A")
    args = ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user"]
    assert ledger("ask", *args, "--original", QUESTION) == {"id": first, "state": "settled", "status": "known"}
    linked = ledger("ask", *args, "--original", "Still waiting: keep the cache?", "--same-as", first)
    assert linked == {"id": first, "state": "settled", "status": "known"}
    assert len(ledger("show", "--kind", "question")["entries"]) == 1
    ledger("sent", "--id", first)
    assert ledger.ask() != first


@pytest.mark.parametrize("by", ["user", "orchestrator"])
@pytest.mark.parametrize("through", ["ask", "record"])
def test_an_answer_given_on_what_the_phase_said_before_is_not_sent(ledger: Ledger, through: str, by: str) -> None:
    """The phase asks again, its recommendation changed for a reason that whoever answered has not seen: the question
    is asked again, the old answer in its notes."""
    form = "[phase: question] create-plan · #10\n1. {}\n   Whose: the {}'s — x"
    now = QUESTION.replace("Recommended: A", "Recommended: B")

    def asked(mark: str, text: str) -> str:
        if through == "ask":
            return ledger.ask(original=text, whose=by)
        [[entry]] = _record(ledger, (mark, form.format(text, by)))
        return str(entry)

    question = asked("m-1", QUESTION)
    ground = [] if by == "user" else ["--only-answer", "--why", "w"]
    ledger("settle", "--id", question, "--by", by, "--answer", "A, and measure it", *ground)
    # The same text again: its answer still holds, and is to be sent.
    assert asked("m-2", QUESTION) == question
    assert ledger.entry(question)["state"] == "settled"
    assert asked("m-3", now) == question
    entry = ledger.entry(question)
    assert (entry["state"], entry["answer"]) == (f"for-{by}", None)
    assert "A, and measure it" in entry["notes"][-1]["text"]
    assert ledger("summary")["for_orchestrator"]["unsent"] == []
    _unchanged(ledger, "sent", "--id", question)


def test_an_answer_of_the_users_that_is_dropped_is_theirs_to_give_again(ledger: Ledger) -> None:
    """A question of the orchestrator's that they put to the user: settling it in the user's place is no longer open."""
    question = ledger.ask(whose="orchestrator")
    ledger("state", "--id", question, "--to", "for-user")
    ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    ledger.ask(original=QUESTION.replace("Recommended: A", "Recommended: B"), whose="orchestrator")
    assert (ledger.entry(question)["state"], ledger.entry(question)["answer"]) == ("for-user", None)


@pytest.mark.parametrize(
    ("before", "after", "sent"),
    [
        ("Recommended: A — measured", "Recommended: A — measured twice", True),
        ("Recommended: A — measured", "Recommended: A — measured\nBlocks: pull-request", True),
        ("Story's choice: A", "Story\u2019s choice: A.", True),
        ("Recommended: A — measured", "Recommended: A, with a test — measured", False),
        ("Recommended: A — measured", "Whose: the user's — a taste", False),
        ("Whose: the user's — x", "Whose: the user's — a taste", False),
    ],
    ids=["a reason", "a mark", "a point", "a precision", "no more", "none"],
)
def test_an_answer_holds_while_the_same_option_is_recommended(
    ledger: Ledger, before: str, after: str, sent: bool
) -> None:
    """The user chose to be asked again only when that option changes, or cannot be read."""
    asked = QUESTION.replace("Recommended: A", "{}")
    question = ledger.ask(original=asked.format(before))
    ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    assert ledger.ask(original=asked.format(after)) == question
    entry = ledger.entry(question)
    assert (entry["state"], entry["original"]) == ("settled" if sent else "for-user", asked.format(after))
    assert [each["id"] for each in ledger("summary")["for_orchestrator"]["unsent"]] == ([question] if sent else [])


@pytest.mark.parametrize("mark", [["--always-user", "issue"], ["--blocks", "merge"]])
def test_a_question_only_the_user_answers_stays_with_the_user(ledger: Ledger, mark: list[str]) -> None:
    question = ledger.ask(*mark, phase="implement-task", original="Finish the task?")
    _unchanged(ledger, "state", "--id", question, "--to", "for-orchestrator")
    assert ledger.write("state", "--id", question, "--to", "in-discussion")["state"] == "in-discussion"


def test_a_repeat_adds_the_marks_it_carries(ledger: Ledger) -> None:
    """A mark forgotten the first time is caught the second; a mark is never taken away."""
    question = ledger.ask(whose="orchestrator", phase="implement-task", original="Finish the task?")
    args = ["--task", "10", "--phase", "implement-task", "--number", "1", "--whose", "orchestrator"]
    out = ledger("ask", *args, "--original", "Finish the task?", "--blocks", "merge")
    assert out == {"id": question, "state": "for-orchestrator", "status": "known"}
    ledger("ask", *args, "--original", "Finish the task?", "--blocks", "pull-request")
    ledger("ask", *args, "--original", "Again: finish?", "--same-as", question, "--always-user", "publication")
    entry = ledger.entry(question)
    assert (entry["blocks"], entry["always_user"], entry["state"]) == ("merge", "publication", "for-user")
    _unchanged(
        ledger, "settle", "--id", question, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "w"
    )


def test_a_repeat_brings_the_number_of_the_phases_latest_message(ledger: Ledger) -> None:
    """The phases number their questions in each message, and the answer names that number."""
    question = ledger.ask("--number", "2")
    args = ["--task", "10", "--phase", "create-plan", "--whose", "user"]
    assert ledger("ask", *args, "--number", "1", "--original", QUESTION)["status"] == "known"
    assert ledger.entry(question)["number"] == 1
    ledger("ask", *args, "--number", "3", "--original", "Question 3 still waits", "--same-as", question)
    assert ledger.entry(question)["number"] == 3


def test_an_answer_that_no_phase_waits_for_is_withdrawn_not_sent(ledger: Ledger) -> None:
    settled = _settled_by_user(ledger)
    made = ledger("instruct", "--task", "10", "--phase", "create-plan", "--text", "fix it if small", "--why", "w")["id"]
    _unchanged(ledger, "withdraw", "--id", made)
    for entry in (settled, made):
        out = ledger.write("withdraw", "--id", entry, "--why", "the user took the phase over and answered there")
        assert out["withdrawn"]["why"] == "the user took the phase over and answered there"
        assert out["sent"] is None
        _unchanged(ledger, "sent", "--id", entry)
        _unchanged(ledger, "withdraw", "--id", entry, "--why", "again")
    assert ledger.entry(settled)["answer"]["text"] == "feature"  # the answer stays, as history
    assert ledger("summary")["for_orchestrator"]["unsent"] == []
    sent = ledger("instruct", "--task", "10", "--phase", "create-plan", "--text", "x", "--why", "w")["id"]
    ledger("sent", "--id", sent)
    _unchanged(ledger, "withdraw", "--id", sent, "--why", "sent already")


def test_an_unstacking_shows_each_card_once(ledger: Ledger) -> None:
    """Cards left without an answer: each one shown is named, and none is given twice."""
    first, second = ledger.ask(original="Plan 1?"), ledger.ask(original="Plan 2?")
    assert ledger("next", "--after", first)["entry"]["id"] == second
    assert ledger("next", "--after", first, "--after", second) == {"entry": None}
    merge = ledger.ask("--blocks", "merge", task=11, phase="implement-task", original="Finish the task?")
    assert ledger("next", "--after", first, "--after", second)["entry"]["id"] == merge
    # Asked again since its card, it is no longer among those shown.
    assert ledger("next", "--after", second, "--after", merge)["entry"]["id"] == first


def test_a_question_that_arrives_during_an_unstacking_is_its_next_card(ledger: Ledger) -> None:
    """It comes before the rest in the order: a merge waits for it."""
    first = ledger.ask(original="Plan 1?")
    second = ledger.ask(original="Plan 2?")
    assert ledger("next")["entry"]["id"] == first
    ledger("settle", "--id", first, "--by", "user", "--answer", "A")
    merge = ledger.ask("--blocks", "merge", task=11, phase="implement-task", original="Finish the task?")
    assert ledger("next", "--after", first)["entry"]["id"] == merge
    ledger("settle", "--id", merge, "--by", "user", "--answer", "Finish it")
    assert ledger("next", "--after", merge)["entry"]["id"] == second


def test_a_ledger_left_in_a_closed_pull_request_stops_the_reads(git_ledger: Ledger) -> None:
    """Where the base refuses direct pushes, the base's ledger is older: reading it would open answered questions
    again without a word."""
    git_ledger.refuse_by("remote")
    question = git_ledger.ask()
    git_ledger("settle", "--id", question, "--by", "user", "--answer", "A")
    assert git_ledger.push()["status"] == "pull-request"
    assert git_ledger.pr is not None
    git_ledger.pr["state"] = "CLOSED"
    for args in (["summary"], ["order", "--words", "go"]):
        out = git_ledger(*args, code=1)
        assert out["error"] == "the ledger's pull request was closed unmerged"
        assert BRANCH in out["detail"]
    # Nor can the directory be opened to edit another document: the ledger would then be read from it.
    assert git_ledger.open(code=1)["error"] == "the ledger's pull request was closed unmerged"
    assert not git_ledger.work.exists()
    assert git_ledger("summary", code=1)["error"] == "the ledger's pull request was closed unmerged"
    # Once the user let that work go, the base is read.
    git_ledger.sample.git("push", "-q", "origin", f":refs/heads/{BRANCH}")
    assert git_ledger("summary")["for_user"]["questions"] == []


def test_a_repeat_that_marks_a_question_the_users_takes_back_the_orchestrators_answer(ledger: Ledger) -> None:
    """An answer given in the user's place, not sent yet, never reaches the phase on a question only the user
    answers; one that the user gave stays."""
    question = ledger.ask(whose="orchestrator", original="Rename the setting?")
    ledger("settle", "--id", question, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "w")
    args = ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "orchestrator"]
    out = ledger("ask", *args, "--original", "Rename the setting?", "--always-user", "surface")
    assert out == {"id": question, "state": "for-user", "status": "known"}
    entry = ledger.entry(question)
    assert entry["answer"] is None
    assert "A" in entry["notes"][-1]["text"]
    assert ledger("summary")["for_orchestrator"]["unsent"] == []
    # The same through --same-as, on a merge.
    merge = ledger.ask(whose="orchestrator", phase="implement-task", original="Finish?")
    ledger("settle", "--id", merge, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "w")
    more = ["--task", "10", "--phase", "implement-task", "--number", "1", "--whose", "orchestrator"]
    ledger("ask", *more, "--original", "Finish, again?", "--same-as", merge, "--always-user", "merge")
    assert (ledger.entry(merge)["state"], ledger.entry(merge)["answer"]) == ("for-user", None)
    # The user's own answer is theirs: it stays, to be sent.
    users = _settled_by_user(ledger)
    user_args = ["--task", "10", "--phase", "create-plan", "--number", "1", "--whose", "user"]
    assert ledger("ask", *user_args, "--original", "Which lane?", "--always-user", "issue")["state"] == "settled"
    assert ledger.entry(users)["answer"]["by"] == "user"


# --------------------------------------------------------------------------- #
# What the phases send, recorded by the watch
# --------------------------------------------------------------------------- #

FORM = """The plan is pushed: [the story](https://example.org/story).
1. read, then 2. write

[phase: question] create-plan · #10
From the user: keep it short.
1. Keep the cache?
   A. Keep it — faster
   B. Drop it — simpler
   Recommended: A — measured
   Whose: the orchestrator's — one answer
2. File an issue for the rest?
   Whose: the orchestrator's — one answer
   Always the user's: issue
3. Finish the task?
   Whose: the orchestrator's — one answer
   Blocks: merge
   Always the user's: merge
"""
CONTEXT = "The plan is pushed: [the story](https://example.org/story).\n1. read, then 2. write\n\nFrom the user: keep it short."


def _record(ledger: Ledger, *messages: tuple[str, str], phases: tuple[str | None, ...] = ("implement-task",)) -> list:
    """The ids of the entries that hold each message, ``(mark, text)``, of one conversation of the task."""
    import epic_docs  # type: ignore[import-not-found]
    import epic_ledger  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    epic = epic_docs.Epic(EPIC, task_names.require_names(), ledger.sample.main, SAMPLE_BASE)
    received = [epic_ledger.Received(10, mark, text, phases) for mark, text in messages]
    [told] = epic_ledger.record(epic, [received])
    return [[entry["id"] for entry in entries] for entries in told]


def test_a_message_of_a_phase_is_recorded_question_by_question(ledger: Ledger) -> None:
    assert _record(ledger, ("m-1", FORM)) == [["Q-1", "Q-2", "Q-3"]]
    entries = ledger("show")["entries"]
    kept = ("number", "whose", "blocks", "always_user", "state")
    assert [tuple(entry[key] for key in kept) for entry in entries] == [
        (1, "orchestrator", None, None, "for-orchestrator"),
        (2, "orchestrator", None, "issue", "for-user"),
        (3, "orchestrator", "merge", "merge", "for-user"),
    ]
    assert all((entry["context"], entry["message"], entry["phase"]) == (CONTEXT, "m-1", "create-plan")
               for entry in entries)  # fmt: skip
    assert entries[0]["original"] == (
        "Keep the cache?\n   A. Keep it — faster\n   B. Drop it — simpler\n   Recommended: A — measured\n"
        "   Whose: the orchestrator's — one answer"
    )
    assert ledger.write("settle", "--id", "Q-1", "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "x")
    # One recorded by hand has neither, and a message of one question alone has no context.
    by_hand = ledger.entry(ledger.ask(original="Another?"))
    assert (by_hand["context"], by_hand["message"]) == (None, None)
    [[alone]] = _record(ledger, ("m-2", "[phase: question] create-plan · #10\n1. This?\n   Whose: the user's — x"))
    assert ledger.entry(alone)["context"] is None


@pytest.mark.parametrize(
    "asked",
    ["Which one?", "1. This?", "1. This?\n   Whose: mine", "1. This?\n   Whose: the user's — x\n   Blocks: the release"],
    ids=["no number", "no whose", "whose?", "blocks?"],
)  # fmt: skip
def test_a_message_that_cannot_be_read_is_recorded_whole(ledger: Ledger, asked: str) -> None:
    text = f"Pushed.\n\n[phase: question] create-plan · #10\n{asked}"
    assert _record(ledger, ("m-1", text)) == [["Q-1"]]
    entry = ledger.entry("Q-1")
    assert (entry["original"], entry["number"], entry["whose"], entry["state"]) == (
        text, None, "user", "for-orchestrator",
    )  # fmt: skip
    assert entry["notes"][0]["text"]
    _unchanged(
        ledger, "settle", "--id", "Q-1", *("--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "x")
    )


def test_a_report_waits_until_it_is_handled(ledger: Ledger) -> None:
    text = "Done.\n\n[phase: report] create-plan · #10\nNext: implement-task."
    assert _record(ledger, ("m-1", text)) == [["R-1"]]
    [report] = ledger("summary")["for_orchestrator"]["reports"]
    assert (report["phase"], report["text"], report["message"], report["done"]) == ("create-plan", text, "m-1", None)
    done = ledger.write("done", "--id", "R-1", "--note", "implementation started")
    assert (done["state"], done["text"], done["done"]["note"]) == ("done", None, "implementation started")
    assert ledger("summary")["for_orchestrator"]["reports"] == []
    assert ledger("show", "--kind", "report")["entries"] == [done]
    _unchanged(ledger, "done", "--id", "R-1")


def test_the_phase_is_the_one_the_message_names_when_it_is_known(ledger: Ledger) -> None:
    def phase(named: str, *phases: str | None) -> str:
        mark = f"m-{named}-{phases}"
        [[made]] = _record(ledger, (mark, f"[phase: report] {named} · #10\nDone."), phases=phases)
        return str(ledger.entry(made)["phase"])

    assert phase("diagnose-task", "implement-task") == "diagnose-task"
    assert phase("the plan", "implement-task", "create-plan") == "implement-task"
    assert phase("the plan", None, "create-plan") == "create-plan"


def test_a_message_is_never_recorded_twice(ledger: Ledger) -> None:
    """What stopped before the watch kept its own file gives it again: two messages of the same question included,
    where the entry holds the mark of the last one only."""
    again = FORM.replace("The plan is pushed", "The plan is corrected")
    first = _record(ledger, ("m-1", FORM), ("m-2", again))
    assert first == [["Q-1", "Q-2", "Q-3"]] * 2
    before = ledger.file()
    assert _record(ledger, ("m-1", FORM), ("m-2", again)) == [[], ["Q-1", "Q-2", "Q-3"]]
    assert ledger.file() == before
    assert [note["text"] for note in ledger.entry("Q-1")["notes"]] == [CONTEXT.replace("pushed", "corrected")]


def test_a_question_asked_again_keeps_its_entry(ledger: Ledger) -> None:
    """The same words and options: neither the spaces nor what the phase recommends count. One that no phase waits on
    any more, or of the same message, is another question."""
    form = "[phase: question] implement-task · #10\n"
    one = "{}. Finish  the task?\n   A. Yes\n   Recommended: A — {}\n   Whose: the orchestrator's — x\n"
    _record(ledger, ("m-1", form + one.format(1, "CI is green")))
    ledger("settle", "--id", "Q-1", "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "x")
    other = "1. Another?\n   Whose: the user's — x\n"
    repeated = one.format(2, "it was corrected").replace("  the", " the") + "   Always the user's: merge\n"
    assert _record(ledger, ("m-2", form + other + repeated)) == [["Q-2", "Q-1"]]
    entry = ledger.entry("Q-1")
    assert (entry["number"], entry["always_user"], entry["state"], entry["message"]) == (2, "merge", "for-user", "m-2")
    ledger("withdraw", "--id", "Q-1", "--why", "asked again later")
    twice = one.format(1, "x") + one.format(2, "x")
    assert _record(ledger, ("m-3", form + twice)) == [["Q-3", "Q-4"]]


def test_the_questions_left_after_a_partial_answer_keep_their_entries(ledger: Ledger) -> None:
    form = "[phase: question] create-plan · #10\n"
    first = "1. Which cache?\n   A. None\n   Story's choice: A\n   Whose: the user's — x\n"
    left = (
        "2. Where is the setting kept?\n   A. In a local file\n   Story's choice: A\n   Whose: the user's — x\n"
        "3. Is the old name read?\n   A. No\n   Story's choice: A\n   Whose: the user's — x\n\n"
        "Story: written, reviewed · Branch: pushed"
    )
    said = "Your answer to question 1 is recorded. One correction: the link was the wrong one."
    assert _record(ledger, ("m-1", form + first + left)) == [["Q-1", "Q-2", "Q-3"]]
    ledger("settle", "--id", "Q-1", "--by", "user", "--answer", "A")
    ledger("sent", "--id", "Q-1")
    ledger.explain("Q-3")
    assert _record(ledger, ("m-2", f"{said}\n\n{form}{left}")) == [["Q-2", "Q-3"]]
    entries = ledger("show")["entries"]
    assert [(entry["id"], entry["number"]) for entry in entries] == [("Q-1", 1), ("Q-2", 2), ("Q-3", 3)]
    assert entries[2]["explanation"] == EXPLANATION
    assert [[note["text"] for note in entry["notes"]] for entry in entries] == [[], [said], [said]]


def test_what_ends_a_message_after_its_last_question_does_not_clear_the_view(ledger: Ledger) -> None:
    """The text of the last question holds it: a question that becomes the last one, or no longer is, has not changed."""
    form = "[phase: question] create-plan · #10\n"
    asked = "{}. {}\n   A. Yes\n   Recommended: A — x\n   Whose: the user's — x\n"
    kept, end = asked.format(2, "Keep the cache?"), "\nStory: written · Branch: pushed"
    first = form + asked.format(1, "Which lane?") + kept + asked.format(3, "Which name?") + end
    _record(ledger, ("m-1", first))
    ledger.explain("Q-2")
    for mark, text, whole in (
        ("m-2", form + kept + end, True),
        ("m-3", form + kept + asked.format(4, "Which page?") + end, False),
    ):
        assert _record(ledger, (mark, text))[0][0] == "Q-2"
        entry = ledger.entry("Q-2")
        assert entry["explanation"] == EXPLANATION
        assert entry["original"].endswith("Branch: pushed") is whole


def test_state_adds_the_marks_that_the_phase_forgot(ledger: Ledger) -> None:
    question = ledger.ask(whose="orchestrator", original="Which name?")
    assert ledger.write("state", "--id", question, "--blocks", "pull-request")["state"] == "for-orchestrator"
    ledger("settle", "--id", question, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "x")
    assert ledger.write("state", "--id", question, "--blocks", "merge")["state"] == "settled"
    entry = ledger.write("state", "--id", question, "--always-user", "merge")
    assert (entry["always_user"], entry["state"], entry["answer"]) == ("merge", "for-user", None)
    assert ledger.write("state", "--id", question, "--blocks", "pull-request")["blocks"] == "merge"
    assert ledger.write("state", "--id", question, "--always-user", "issue")["always_user"] == "merge"
    _unchanged(ledger, "state", "--id", question, "--always-user", "surface", "--to", "for-orchestrator")


@pytest.mark.parametrize("option", ["--blocks", "--always-user"])
@pytest.mark.parametrize("closed", ["sent", "withdrawn"])
def test_a_question_that_no_phase_waits_on_takes_no_change(ledger: Ledger, closed: str, option: str) -> None:
    question = ledger.ask(whose="orchestrator")
    if closed == "sent":
        ledger("settle", "--id", question, "--by", "orchestrator", "--answer", "A", "--only-answer", "--why", "x")
        ledger("sent", "--id", question)
    else:
        ledger("withdraw", "--id", question, "--why", "x")
    value = {"--blocks": "merge", "--always-user": "issue"}.get(option, "x")
    _unchanged(ledger, "state", "--id", question, option, value)
    ledger("state", "--id", question, "--note", "a note is kept on any")
