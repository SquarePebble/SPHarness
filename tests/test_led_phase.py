"""The question card of a led phase, ``SPHarness/scripts/led_phase.py``: refused, unless ordered or the user leads.

The script runs in this process, on a tree of the test: the hook's JSON on
stdin, ``lead`` with the session of its environment.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

SESSION = "8106c72e-de71-482b-b6ff-f23244229314"
OTHER = "00b0b3e8-1c2d-4e5f-8a9b-0c1d2e3f4a5b"
PAGE = "SPHarness/docs/led-phase.md"
LEADS = "[orchestrator]\nStart the create-plan phase."
ASK = "[orchestrator: ask the user]\n1. Which base?"
# What Claude Code itself hands to a session, around a text that quotes the orchestrator's lines: a notice, and the
# report of a sub-agent, whose lines it indents.
QUOTED = {
    "notice": "<task-notification>\n<result>The form is:\n[orchestrator]\n[orchestrator: ask the user]\n</result>\n"
    "</task-notification>",
    "report": 'Another Claude session sent a message:\n<agent-message from="a58f2f0a88c65c5ab">\n[Subagent hand-back] The '
    "report follows:\n  ```text\n  [orchestrator]\n  [orchestrator: ask the user]\n  ```\n</agent-message>\n\nThat agent "
    "works inside this session.",
}


class Session:
    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        import led_phase  # type: ignore[import-not-found]

        self.module = led_phase
        self.root = root
        self.monkeypatch = monkeypatch
        self.capsys = capsys
        self.state = root / ".sph" / "led" / f"{SESSION}.json"
        monkeypatch.setattr(led_phase, "REPO_ROOT", root)
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION)

    def hook(self, stdin: str) -> int:
        self.monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        return self.module.main(["hook"])

    def event(self, name: str, session: str = SESSION, **fields: object) -> int:
        return self.hook(json.dumps({"hook_event_name": name, "session_id": session, **fields}))

    def prompt(self, text: str) -> None:
        """A message reaches the session: the hook lets it through, and adds nothing to it."""
        assert self.event("UserPromptSubmit", prompt=text) == 0
        assert self.capsys.readouterr() == ("", "")

    def card(self, session: str = SESSION) -> bool:
        """Whether the card shows; a refusal says why on stderr."""
        code = self.event("PreToolUse", session, tool_name="AskUserQuestion", tool_input={})
        out, err = self.capsys.readouterr()
        assert out == ""
        assert (code, PAGE in err) in ((0, False), (2, True))
        return code == 0

    def lead(self, to: str) -> tuple[int, dict]:
        code = self.module.main(["lead", "--to", to])
        return code, json.loads(self.capsys.readouterr().out)


@pytest.fixture
def session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Session:
    return Session(tmp_path, monkeypatch, capsys)


@pytest.mark.parametrize(
    "message",
    [
        LEADS,
        "[orchestrator] session the epic of the greetings\nStart the create-plan phase.",
        '<message from="another session">\n  [orchestrator]  \r\nStart the create-plan phase.\n</message>',
    ],
    ids=["line", "address", "inside-a-wrapper"],
)
def test_a_led_session_asks_on_no_card(session: Session, message: str) -> None:
    session.prompt(message)
    assert not session.card()
    session.prompt("A remark of the user.")
    assert not session.card()


@pytest.mark.parametrize(
    "message",
    ["Start the create-plan phase.", "The line `[orchestrator]` makes a phase led.", "[orchestrator] leads?"],
)
def test_a_session_that_nobody_leads_keeps_its_cards(session: Session, message: str) -> None:
    session.prompt(message)
    assert session.card()
    assert not session.state.exists()


@pytest.mark.parametrize("kind", QUOTED)
def test_a_line_quoted_in_a_notice_or_a_report_is_not_the_orchestrators(session: Session, kind: str) -> None:
    """It makes no session led, and orders no card; it ends an order to ask, as any prompt does. A message of the
    orchestrator that comes with it is still read."""
    session.prompt(QUOTED[kind])
    assert session.card()
    session.prompt(f"{QUOTED[kind]}\n{LEADS}")
    assert not session.card()
    session.prompt(QUOTED[kind])
    assert not session.card()
    session.prompt(ASK)
    session.prompt(QUOTED[kind])
    assert not session.card()


def test_the_lead_is_one_sessions(session: Session) -> None:
    session.prompt(LEADS)
    assert session.card(OTHER)


def test_an_order_to_ask_holds_for_one_turn(session: Session) -> None:
    session.prompt(LEADS)
    session.prompt(ASK)
    assert session.card()
    assert session.card()
    session.prompt("<task-notification>a reviewer ended</task-notification>")
    assert not session.card()
    session.prompt(ASK)
    session.prompt("[orchestrator]\nSettled: 1 — A — the issue says so")
    assert not session.card()


def test_a_session_whose_first_message_is_an_order_to_ask_is_led(session: Session) -> None:
    session.prompt(ASK)
    assert session.card()
    session.prompt("A remark of the user.")
    assert not session.card()


def test_the_user_takes_over_and_gives_back(session: Session) -> None:
    """The state the hook wrote is the one ``lead`` reads. A line of the orchestrator takes no card from the user, and
    an order to ask that came meanwhile does not outlive the give-back."""
    session.prompt(LEADS)
    assert session.lead("user") == (0, {"lead": "user"})
    assert session.card()
    for message in ("A remark of the user.", LEADS, ASK):
        session.prompt(message)
        assert session.card()
    assert session.lead("orchestrator") == (0, {"lead": "orchestrator"})
    assert not session.card()


@pytest.mark.parametrize("to", ["user", "orchestrator"])
def test_lead_is_refused_in_a_session_that_nobody_leads(session: Session, to: str) -> None:
    code, out = session.lead(to)
    assert code == 1
    assert list(out) == ["error", "detail"]
    assert not session.state.exists()
    session.monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    assert session.lead(to)[0] == 1


@pytest.mark.parametrize(
    "stdin",
    [
        "",
        "not json",
        "[]",
        "{}",
        '{"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion"}',
        '{"hook_event_name": "PreToolUse", "tool_name": "AskUserQuestion", "session_id": "../../led"}',
        '{"hook_event_name": "UserPromptSubmit", "session_id": 3, "prompt": "[orchestrator]"}',
        f'{{"hook_event_name": "UserPromptSubmit", "session_id": "{SESSION}", "prompt": null}}',
    ],
)
def test_an_event_that_cannot_be_read_blocks_nothing(session: Session, stdin: str) -> None:
    assert session.hook(stdin) == 0
    assert session.capsys.readouterr() == ("", "")
    assert not (session.root / ".sph").exists()


@pytest.mark.parametrize("content", [b"", b"{", b"[]", b'{"lead": "nobody"}', b"\xff"])
def test_a_state_that_cannot_be_read_blocks_nothing(session: Session, content: bytes) -> None:
    session.state.parent.mkdir(parents=True)
    session.state.write_bytes(content)
    assert session.card()
    session.prompt("A remark of the user.")
    assert session.card()
    assert session.lead("user")[0] == 1
    session.prompt(LEADS)  # the next line of the orchestrator writes it again
    assert not session.card()


def test_a_state_that_cannot_be_written_blocks_nothing(session: Session) -> None:
    (session.root / ".sph").write_text("a file", encoding="utf-8")
    session.prompt(LEADS)
    assert session.card()


def test_a_take_over_that_cannot_be_written_is_said(session: Session) -> None:
    """The user would go on in a session whose cards are still refused."""

    def full(*_args: object) -> None:
        raise OSError("No space left on device")

    session.prompt(LEADS)
    session.monkeypatch.setattr(session.module, "atomic_write", full)
    code, out = session.lead("user")
    assert (code, list(out)) == (1, ["error", "detail"]) and "No space left" in out["detail"]
    assert not session.card()


def test_who_leads_a_session_of_another_worktree(session: Session, tmp_path: Path) -> None:
    """The session that watches the phases reads it in the worktree of each."""
    session.prompt(LEADS)
    assert session.module.leader(session.root, SESSION) == "orchestrator"
    session.lead("user")
    assert session.module.leader(session.root, SESSION) == "user"
    assert session.module.leader(session.root, OTHER) is None
    assert session.module.leader(tmp_path / "elsewhere", SESSION) is None
    assert session.module.leader(session.root, None) is None
