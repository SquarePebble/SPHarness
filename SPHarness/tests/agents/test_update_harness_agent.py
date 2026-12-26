"""The rules of the move's agent, ``sph-update-harness``, and of its command, ``/sph-update-harness``.

The move is mechanical: the agent runs the verbs of ``update_harness.py`` from the main checkout's harness, and the two
install commands only through ``sync``. A note or a failure is put to the user, whose options are the same on each card.
"""

from __future__ import annotations

import re
from pathlib import Path

from SPHarness.tests._paths import AGENT_TEMPLATES, HARNESS_INSTALL
from SPHarness.tests._sample import write_sample_pages
from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, rendered_root, section

import update_harness  # type: ignore[import-not-found]  # isort: skip

AGENT = "sph-update-harness"
HAND_OFF = "`File an issue and abandon this move`"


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


def test_a_note_and_a_failure_ask_the_user_and_hand_off_on_yes() -> None:
    """The gate's whole output is in a file that goes with the worktree; any other failed output goes on the standard
    input."""
    move = collapsed(section(_agent(), "## 1. Move", "## 2. Sync and check"))
    sync = collapsed(section(_agent(), "## 2. Sync and check", "## 3. Commit"))
    assert all(option in move for option in (HAND_OFF, "`Go on`", "`Stop here`"))
    assert all(option in sync for option in (HAND_OFF, "`Try again`", "`Stop here`"))
    in_order(
        sync,
        [
            "`[verify] whole output: .sph/verify/commit.log`",
            "handoff --failure-file - <<'",
            "handoff --failure-file .sph/verify/commit.log`",
            "handoff --notes`",
            "`/sph-setup-task --issue <issue>`",
        ],
    )


def test_no_agent_is_rendered_during_the_move() -> None:
    """The version moved to may not know this phase: its render would remove the move's own agent."""
    assert "render_agents.py" not in section(_agent(), "## 1. Move", "## 3. Commit")


def test_a_session_started_again_on_an_open_pr_reads_its_summary_there() -> None:
    where = collapsed(section(_agent(), "**Where you are.**", "**Which harness runs what.**"))
    in_order(where, ["`pr_number`", "`gh pr view <pr_number> --json body --jq .body`"])


def test_a_blocked_finish_asks() -> None:
    finish = collapsed(section(_agent(), "## 4. Offer the finish", "## Reference map"))
    blocked = finish[finish.index("- **`blocked`**") : finish.index("- **`error`**")]
    assert all(option in blocked for option in ("`Try again`", HAND_OFF, "`Stop here`"))


def test_a_path_with_a_space_is_quoted(tmp_path: Path) -> None:
    import render_agents  # type: ignore[import-not-found]

    root = tmp_path / "a project"
    write_sample_pages(root)
    context = {**render_agents.build_render_context(root, bound=False, fetch=False), "main_checkout": str(root)}
    render_agents.render_all(root, context=context, templates_dir=AGENT_TEMPLATES)
    text = (root / ".claude" / "agents" / f"{AGENT}.md").read_text(encoding="utf-8")
    assert f'python "{root}/SPHarness/scripts/update_harness.py" move' in text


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
    assert "`answers`" in page
