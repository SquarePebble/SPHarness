"""The rules of the move's agent, ``sph-update-harness``, and of its command, ``/sph-update-harness``.

The move is mechanical: the agent asks the user only on a note or a failure, writes no code of the project, runs the
verbs of ``update_harness.py`` from the main checkout's harness, and the two install commands only through ``sync``.
"""

from __future__ import annotations

import re

from SPHarness.tests._paths import HARNESS_INSTALL
from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, rendered_root, section

import update_harness  # type: ignore[import-not-found]  # isort: skip

AGENT = "sph-update-harness"
HAND_OFF = "File an issue and abandon this move"


def _agent() -> str:
    return (agents_dir() / f"{AGENT}.md").read_text(encoding="utf-8")


def _verbs() -> set[str]:
    """The verbs that ``update_harness.py`` defines."""
    parser = update_harness._parser()
    [verbs] = [action for action in parser._actions if action.dest == "verb"]
    return set(verbs.choices)


def test_every_verb_runs_from_the_main_checkouts_harness() -> None:
    text = _agent()
    script = f"{rendered_root().resolve()}/SPHarness/scripts/update_harness.py"
    calls = re.findall(r"python (\S*SPHarness/scripts/update_harness\.py) (\w+)", text)
    assert {verb for _, verb in calls} == _verbs() - {"start"}
    assert {path for path, _ in calls} == {script}


def test_the_install_commands_run_only_through_sync() -> None:
    text = _agent()
    for command in ("sync_project.py", "check_project.py", "harness_env.py"):
        assert command not in text, command
    assert "never run them yourself, by name" in collapsed(text)


def test_a_note_and_a_failure_ask_the_user_and_hand_off_on_yes() -> None:
    text = collapsed(_agent())
    move = section(_agent(), "## 1. Move", "## 2. Sync and check")
    assert all(option in collapsed(move) for option in (f"`{HAND_OFF}`", "`Go on`", "`Stop here`"))
    sync = collapsed(section(_agent(), "## 2. Sync and check", "## 3. Commit"))
    assert f"options `{HAND_OFF}` · `Stop here`" in sync
    assert "with a first option, `Try again`" in sync
    assert "handoff --failure-file .sph/explain/" in sync and "handoff --notes" in sync
    in_order(sync, ["handoff --failure-file", "Then run the finish", "`/sph-setup-task --issue <issue>`"])
    assert "A stop keeps the task." in text
    assert "change no file of it yourself" in text and "You change no file of the project yourself" in text


def test_the_rights_are_shown_before_the_finish_is_asked() -> None:
    text = collapsed(section(_agent(), "## 4. Offer the finish", "## Reference map"))
    in_order(text, ["the change of the agents' rights comes first", "Finish the task?"])


def test_the_command_asks_the_rollback_and_the_open_move() -> None:
    page = collapsed((HARNESS_INSTALL / "commands" / f"{AGENT}.md").read_text(encoding="utf-8"))
    assert "python SPHarness/scripts/update_harness.py start" in page
    statuses = ("started", "current", "unknown", "rollback", "not-submodule", "open-move", "error", "wrong-place")
    source = (update_harness.HERE / "update_harness.py").read_text(encoding="utf-8")
    for status in statuses:
        assert f"`{status}`" in page, status
        assert f'"{status}"' in source, status
    assert '**"Roll the harness back from `<from>` to `<to>`?"**' in page
    assert "`--tag <the tag of to> --rollback`" in page
    assert "options are its `answers`" in page and "run the `run` of the one chosen" in page
