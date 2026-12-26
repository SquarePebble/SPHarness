"""The sweep of the sessions whose worktree is gone.

``claude`` is the fake on ``PATH`` (``SPHarness/tests/conftest.py``): the sweep runs
its real commands against it. The records go to ``_record_under_tmp``, the
guard's files and the notices to ``$SPH_SESSIONS_DIR``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_NAMES, SAMPLE_SETTINGS, Sample
from SPHarness.tests.conftest import (
    FakeClaude,
    is_archived,
    write_conversation,
    write_notice,
    write_settings,
)


def _launcher() -> Any:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    return claude_launcher


def _sessions() -> Any:
    from launchers import sessions  # type: ignore[import-not-found]

    return sessions


@pytest.fixture
def main(sample: Sample) -> Path:
    """The sample's main checkout, ``<tmp>/sample/repo``: its worktrees go to ``<tmp>/sample/repo-worktrees``."""
    return sample.main


def _worktree(main: Path, issue: int) -> Path:
    return main.parent / f"{main.name}-worktrees" / SAMPLE_NAMES.branch(issue)


def _entry(main: Path, issue: int = 42, *, sid: str = "aaaa1111", word: str = "sph-plan", **changes: Any) -> dict:
    entry = {
        "id": sid,
        "sessionId": f"{sid}-4003-8f18-00aa9692ed24",
        "kind": "background",
        "name": f"SMP_{issue} {word} a b",
        "cwd": str(_worktree(main, issue)),
        "state": "working",
        "pid": 4242,
        "startedAt": 1765227723000,
    }
    entry.update(changes)
    return entry


def _removed(fake_claude: FakeClaude) -> list[str]:
    return [call[1] for call in fake_claude.calls() if call[:1] == ["rm"]]


def _ghost_case(case: str, main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict, Path]:
    """The listing entry of ``case``, and the main checkout given to the sweep."""
    if case == "ghost":
        return _entry(main), main
    if case == "ghost through a link":
        alias = tmp_path / "alias"
        alias.symlink_to(main.parent)
        return _entry(main), alias / main.name
    if case == "another name":
        return _entry(main, name="SMP_42 review a b"), main
    if case == "another number":
        return _entry(main, name="SMP_43 sph-plan a b"), main
    if case == "outside the worktrees":
        return _entry(main, cwd=str(tmp_path / "elsewhere" / "SMP_42")), main
    if case == "worktree exists":
        _worktree(main, 42).mkdir(parents=True)
        return _entry(main), main
    if case == "own session after /clear":  # a new session id, the same job
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "8106c72e-de71-482b-b6ff-f23244229314")
        monkeypatch.setenv("CLAUDE_JOB_DIR", str(tmp_path / "jobs" / "aaaa1111"))
        return _entry(main), main
    assert case == "own session"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "aaaa1111-4003-8f18-00aa9692ed24")
    return _entry(main), main


@pytest.mark.parametrize(
    ("case", "ghost"),
    [
        ("ghost", True),
        ("ghost through a link", True),
        ("another name", False),
        ("another number", False),
        ("outside the worktrees", False),
        ("worktree exists", False),
        ("own session", False),
        ("own session after /clear", False),
    ],
)
def test_only_a_pipeline_session_whose_worktree_is_gone_is_removed(
    main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude, case: str, ghost: bool
) -> None:
    """A background session, under a pipeline name, whose own worktree directory is gone; never this session."""
    entry, given = _ghost_case(case, main, tmp_path, monkeypatch)
    fake_claude.agents([entry])
    result = _launcher().sweep(given)
    assert _removed(fake_claude) == (["aaaa1111"] if ghost else [])
    expected = ["Removed a session whose worktree is gone: SMP_42 sph-plan a b (aaaa1111)."] if ghost else []
    assert result == {"lines": expected, "listing_error": None}


def test_a_stopped_ghost_is_removed(main: Path, fake_claude: FakeClaude) -> None:
    """The listing includes the stopped sessions, and a stopped ghost is removed like a running one."""
    fake_claude.agents([_entry(main, state="stopped")])
    _launcher().sweep(main)
    assert fake_claude.calls() == [["agents", "--json", "--all"], ["rm", "aaaa1111"]]


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ("{not json", "its output is not JSON"),
        ('{"id": "x"}', "its output is not a list"),
        ("process", "error: unknown option '--all'"),
        ("not found", "claude was not found"),
    ],
)
def test_an_unreadable_listing_removes_nothing(
    main: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude, answer: str, error: str
) -> None:
    """Nothing removed, nothing raised, ``listing_error`` says why; the notices are still taken."""
    claude_launcher = _launcher()
    if answer == "process":
        failed = subprocess.CompletedProcess(["claude"], 1, "", "error: unknown option '--all'\n")
        monkeypatch.setattr(claude_launcher, "_claude", lambda *_a, **_k: failed)
    elif answer == "not found":
        monkeypatch.setattr(claude_launcher, "_claude", lambda *_a, **_k: "claude was not found")
    else:
        fake_claude.agents(answer)
    write_notice(main)
    result = claude_launcher.sweep(main)
    assert result["listing_error"] == error
    assert _removed(fake_claude) == []
    [line] = result["lines"]
    assert line.startswith("SMP_42 sph-implem a b (bbbb2222) was archived on ")


def test_without_a_main_checkout_nothing_runs(fake_claude: FakeClaude) -> None:
    """No main checkout, no ``claude`` command, no line."""
    assert _launcher().sweep(None) == {"lines": [], "listing_error": None}
    assert fake_claude.calls() == []


def test_a_failed_removal_is_a_warning_line(main: Path, fake_claude: FakeClaude) -> None:
    """The other ghosts are still removed. The lines: the removed sessions, the failed removals, the notices."""
    fake_claude.agents([_entry(main, 42, sid="aaaa1111"), _entry(main, 43, sid="bbbb2222", word="sph-implem")])
    fake_claude.fail_rm("aaaa1111")
    write_notice(main, id="cccc3333")
    *lines, notice = _launcher().sweep(main)["lines"]
    assert sorted(_removed(fake_claude)) == ["aaaa1111", "bbbb2222"]
    assert lines == [
        "Removed a session whose worktree is gone: SMP_43 sph-implem a b (bbbb2222).",
        "Warning: the session SMP_42 sph-plan a b (aaaa1111) could not be removed (error: the removal failed): "
        "its worktree is gone; remove it with claude rm aaaa1111.",
    ]
    assert notice.startswith("SMP_42 sph-implem a b (cccc3333) was archived on ")


def test_a_removed_session_is_set_aside_with_its_conversation(
    main: Path, fake_claude: FakeClaude, _record_under_tmp: Path
) -> None:
    """It leaves the task's current sessions for ``earlier_sessions``, with the conversation of its last ``/clear``,
    read before its guard's files are deleted: it can be resumed on a command that names it. The record keeps its
    short name and its other sessions."""
    sessions = _sessions()
    path = _record_under_tmp / "SMP_42.json"
    record = sessions.empty()
    record["short_name"] = "a b"
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan a b")
    sessions.add_session(record, phase="implement-task", id="bbbb2222", session_id=None, title="SMP_42 sph-implem a b")
    sessions.save(path, record)
    directory = sessions.sessions_dir(main)
    sessions.write_guard_state(directory, "aaaa1111", "connected")
    sessions.write_guard_state(directory, "bbbb2222", "connected")
    assert sessions.write_cleared_session(directory, "aaaa1111", "8106c72e-x")
    fake_claude.agents([_entry(main)])
    assert _launcher().sweep(main)["lines"] == [
        "Removed a session whose worktree is gone: SMP_42 sph-plan a b (aaaa1111)."
    ]
    assert sessions.load(path) == {
        "short_name": "a b",
        "sessions": [
            {"phase": "implement-task", "id": "bbbb2222", "session_id": None, "title": "SMP_42 sph-implem a b"}
        ],
        "earlier_sessions": [
            {"phase": "create-plan", "id": "aaaa1111", "session_id": "8106c72e-x", "title": "SMP_42 sph-plan a b"}
        ],
    }
    assert sessions.read_guard_state(directory, "aaaa1111") is None
    assert sessions.read_cleared_session(directory, "aaaa1111") is None
    assert sessions.read_guard_state(directory, "bbbb2222") == "connected"


def test_a_ghost_without_a_record_is_removed_and_creates_no_file(
    main: Path, fake_claude: FakeClaude, _record_under_tmp: Path
) -> None:
    """Neither a record nor a lock file is created for it."""
    fake_claude.agents([_entry(main)])
    assert _launcher().sweep(main)["lines"] == [
        "Removed a session whose worktree is gone: SMP_42 sph-plan a b (aaaa1111)."
    ]
    assert list(_record_under_tmp.iterdir()) == []


def test_a_led_session_is_never_swept(main: Path, fake_claude: FakeClaude) -> None:
    """Its finish removed the worktree, and the record: it may still have its report to send, and the one who leads
    closes it, on the user's yes when they lead it. Once it is closed, nothing of it is kept."""
    sessions = _sessions()
    directory = sessions.sessions_dir(main)
    assert sessions.write_leader(directory, "aaaa1111", "the epic", None)
    fake_claude.agents([_entry(main), _entry(main, 43, sid="bbbb2222")])
    assert _launcher().sweep(main)["lines"] == [
        "Removed a session whose worktree is gone: SMP_43 sph-plan a b (bbbb2222)."
    ]
    assert sessions.leaders(directory) == {"aaaa1111": {"leader": "the epic", "model": None}}
    # Stopped, by a restart of the Mac for instance, it is in no list of the running ones: the sweep names it.
    fake_claude.agents([{key: value for key, value in _entry(main).items() if key != "pid"}])
    [line] = _launcher().sweep(main)["lines"]
    assert line.startswith("The session SMP_42 sph-plan a b (aaaa1111)") and "claude rm aaaa1111" in line
    assert _removed(fake_claude) == ["bbbb2222"]
    fake_claude.agents("not json")
    _launcher().sweep(main)
    assert list(sessions.leaders(directory)) == ["aaaa1111"]  # an unread listing is no closed session
    fake_claude.agents([])
    assert _launcher().sweep(main)["lines"] == []
    assert sessions.leaders(directory) == {}


def test_the_model_of_a_recorded_led_session_outlives_its_job(main: Path, fake_claude: FakeClaude) -> None:
    """Its job removed (an archive), a session that a task's record still holds keeps the model of its first launch,
    for its resume; once no record holds it, it is forgotten."""
    sessions = _sessions()
    directory = sessions.sessions_dir(main)
    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id="a-full", title="SMP_42 sph-plan a b")
    sessions.save(directory / "SMP_42.json", record)
    assert sessions.write_leader(directory, "aaaa1111", "the epic", "claude-x")
    fake_claude.agents([])
    _launcher().sweep(main)
    assert sessions.leaders(directory) == {"aaaa1111": {"leader": "the epic", "model": "claude-x"}}
    (directory / "SMP_42.json").unlink()  # the finish deleted the record
    _launcher().sweep(main)
    assert sessions.leaders(directory) == {}


# --------------------------------------------------------------------------- #
# The conversations of the removed worktrees
# --------------------------------------------------------------------------- #


def test_the_conversations_of_the_removed_worktrees_are_archived(main: Path, fake_claude: FakeClaude) -> None:
    """Every one started in a task worktree that is gone, or beneath it, a ghost session removed or not: they leave
    the desktop app's list. Those of a worktree that is there, a sibling whose number extends a removed one's
    included, and of any other directory are the user's."""
    write_settings(main, {**SAMPLE_SETTINGS, "worktrees_dir": "../custom/{project}"})
    fake_claude.agents([_entry(main, 42)])
    _worktree(main, 420).mkdir(parents=True)
    gone = [
        write_conversation(_worktree(main, 42), "with-a-ghost"),
        write_conversation(_worktree(main, 7), "resumed", {"archived": False, "at": "x", "by": "cli"}),
        write_conversation(_worktree(main, 7) / ".trial" / "repo-worktrees" / "SMP_420", "beneath"),
        write_conversation(main.parent / "custom" / "repo" / "SMP_43", "in-the-directory-of-the-settings"),
    ]
    kept = [
        write_conversation(_worktree(main, 420), "sibling"),
        write_conversation(_worktree(main, 420) / "docs" / "gone", "beneath-a-kept-one"),
        write_conversation(main, "main-checkout"),
        write_conversation(_worktree(main, 7).with_name("notes"), "no-task"),
        write_conversation(_worktree(main, 7).with_name("SMP_7-old"), "no-task-either"),
        write_conversation(main.parent / "elsewhere" / "SMP_7", "elsewhere"),
    ]
    before = [path.read_bytes() for path in gone]
    assert _launcher().sweep(main)["lines"] == [
        "Removed a session whose worktree is gone: SMP_42 sph-plan a b (aaaa1111)."
    ]
    assert [path.stem for path in gone if not is_archived(path)] == []
    assert [path.stem for path in kept if is_archived(path)] == []
    assert [path.read_bytes() for path in gone] == before


def test_the_conversations_that_cannot_be_archived_are_one_line(main: Path, fake_claude: FakeClaude) -> None:
    """The sweep comes back to the same worktrees every time: one line, that is no warning, which would keep the
    session of every later finish open. The others are archived all the same."""
    for issue in (7, 8):
        write_conversation(_worktree(main, issue), f"unknown-{issue}", "not json")
    other = write_conversation(_worktree(main, 9), "other")
    [line] = _launcher().sweep(main)["lines"]
    assert line.startswith("2 conversations") and "unknown-7" in line
    assert is_archived(other)


# --------------------------------------------------------------------------- #
# The notices
# --------------------------------------------------------------------------- #


@pytest.fixture
def paris(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def _record_ids(records: Path, *ids: str) -> None:
    sessions = _sessions()
    record = sessions.empty()
    record["short_name"] = "a b"
    for sid in ids:
        sessions.add_session(record, phase="implement-task", id=sid, session_id=None, title=f"SMP_42 sph-implem {sid}")
    sessions.save(records / "SMP_42.json", record)


@pytest.fixture
def archived(main: Path, fake_claude: FakeClaude, _record_under_tmp: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The implementation of the task 42 was archived while it ran, after its plan ended: its notice is left, beside
    the record, which this gives."""
    monkeypatch.setenv("SPH_SESSIONS_DIR", str(_record_under_tmp))
    _worktree(main, 42).mkdir(parents=True)
    _record_ids(_record_under_tmp, "aaaa1111", "bbbb2222")
    write_notice(main, short_name="print menu")
    return _record_under_tmp / "SMP_42.json"


@pytest.mark.usefixtures("paris")
def test_a_notice_with_a_command_is_printed_by_every_sweep(main: Path, archived: Path) -> None:
    """The session that the first sweep told may be read by nobody."""
    expected = [
        "SMP_42 sph-implem a b (bbbb2222) was archived on 2026-12-08 22:02 while its task was running: "
        "the pipeline stopped it and started its removal. To resume or start that phase again: "
        f"python SPHarness/scripts/next_step.py --next-cmd implement-task --work-dir {_worktree(main, 42)} --issue 42 "
        "--title 'print menu' --launch"
    ]
    assert _launcher().sweep(main)["lines"] == expected
    write_notice(main, short_name="print menu")  # the guard says it again
    assert _launcher().sweep(main)["lines"] == expected
    assert _launcher().sweep(main)["lines"] == expected


@pytest.mark.parametrize(
    "settled",
    [
        "resumed by the launch",
        "run as a process",
        "the next phase run as a process",
        "connected again",
        "in a terminal",
    ],
)
def test_a_notice_stays_until_its_phase_is_resumed_or_over(
    main: Path, archived: Path, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch, settled: str
) -> None:
    write_conversation(_worktree(main, 42), "full")
    record = json.loads(archived.read_text(encoding="utf-8"))
    record["sessions"][-1]["session_id"] = "full"
    archived.write_text(json.dumps(record), encoding="utf-8")
    assert [len(_launcher().sweep(main)["lines"]) for _ in range(2)] == [1, 1]
    if settled == "resumed by the launch":
        fake_claude.background("bbbb2222")  # the same short id again, as Claude Code gives it
        payload = _launcher().build_payload(str(_worktree(main, 42)), 42, "t", next_cmd="implement-task", launch=True)
        assert payload["message"].startswith("Resumed ")
    elif settled.endswith("run as a process"):
        import api_mode  # type: ignore[import-not-found]
        import run_phase  # type: ignore[import-not-found]

        fake_claude.agents([])
        fake_claude.script(phase=[{"init": None}, {"say": "done"}])
        work = _worktree(main, 42)
        task = run_phase._Task(work, 42, archived, api_mode.Repository.of(main))
        run_phase.start(task, "create-plan" if settled.startswith("the next") else "implement-task", None, None)
        assert _sessions().runs(_sessions().load(archived))
    elif settled == "in a terminal":  # with no Remote Control: the guard's start of a session forgets its state
        _sessions().forget_guard_state(archived.parent, "bbbb2222", cleared=False)
    else:
        assert _sessions().write_guard_state(archived.parent, "bbbb2222", "connected")
    assert _launcher().sweep(main)["lines"] == []


def test_a_notice_whose_record_cannot_be_used_stays(main: Path, archived: Path) -> None:
    """Whether its phase is over cannot be told; what the record says once it is repaired decides. The one who led
    the phase is not forgotten meanwhile."""
    usable = archived.read_text(encoding="utf-8")
    _sessions().write_leader(archived.parent, "bbbb2222", "the epic", None)
    archived.write_text("{truncated", encoding="utf-8")
    for _ in range(2):
        [line] = _launcher().sweep(main)["lines"]
        assert "(bbbb2222) was archived on" in line and "next_step.py" not in line
    archived.write_text(usable, encoding="utf-8")
    [line] = _launcher().sweep(main)["lines"]
    assert line.endswith(" --launch --led")


def test_a_notice_written_while_the_next_phase_runs_as_a_process_is_printed_once(
    main: Path, fake_claude: FakeClaude, _record_under_tmp: Path
) -> None:
    """The plan's session, still open, is archived and works once more after the implementation has started: the plan is
    over, though no later session is recorded."""
    _worktree(main, 42).mkdir(parents=True)
    record = _sessions().empty()
    _sessions().add_session(record, phase="create-plan", id="bbbb2222", session_id=None, title="SMP_42 sph-plan a b")
    _sessions().add_run(
        record, phase="implement-task", session_id="r", pid=None, started=None, model=None, permission_mode="auto"
    )
    _sessions().save(_record_under_tmp / "SMP_42.json", record)
    write_notice(main, phase="create-plan")
    [line] = _launcher().sweep(main)["lines"]
    assert line.endswith("the pipeline stopped it and started its removal.")
    assert _launcher().sweep(main)["lines"] == []


def test_a_notice_of_a_phase_that_is_over_is_printed_once(main: Path, archived: Path) -> None:
    assert len(_launcher().sweep(main)["lines"]) == 1
    _record_ids(archived.parent, "bbbb2222", "cccc3333")
    [line] = _launcher().sweep(main)["lines"]
    assert line.endswith("the pipeline stopped it and started its removal.")
    assert _launcher().sweep(main)["lines"] == []


def test_the_notice_of_a_led_phase_starts_it_again_led(
    main: Path, fake_claude: FakeClaude, _record_under_tmp: Path
) -> None:
    """On the model it had, and by the session that led it: run as by hand, it would ask on cards of its own."""
    _worktree(main, 42).mkdir(parents=True)
    _record_ids(_record_under_tmp, "bbbb2222")
    _sessions().write_leader(_sessions().sessions_dir(main), "bbbb2222", "the epic", "claude-x")
    write_notice(main)
    [line] = _launcher().sweep(main)["lines"]
    assert '"the epic"' in line and "the one that leads now" in line
    assert line.endswith(" --launch --led --model claude-x")


def test_a_notice_without_a_short_name_uses_the_title(
    main: Path, fake_claude: FakeClaude, _record_under_tmp: Path
) -> None:
    _worktree(main, 42).mkdir(parents=True)
    _record_ids(_record_under_tmp, "bbbb2222")
    write_notice(main, short_name=None)
    [line] = _launcher().sweep(main)["lines"]
    assert line.endswith("--title 'SMP_42 sph-implem a b' --launch")


def test_a_notice_of_a_session_no_longer_recorded_has_no_command(main: Path, fake_claude: FakeClaude) -> None:
    """The record is gone (a finish with --keep-worktree)."""
    _worktree(main, 42).mkdir(parents=True)
    write_notice(main)
    [line] = _launcher().sweep(main)["lines"]
    assert line.endswith("the pipeline stopped it and started its removal.")


def test_a_notice_whose_date_cannot_be_shown_is_skipped(
    main: Path,
    fake_claude: FakeClaude,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The sweep never raises: a notice it cannot write out is skipped, with a warning on stderr."""
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        write_notice(main, at="0001-01-01T00:00:00+00:00")
        write_notice(main, id="cccc3333")
        lines = _launcher().sweep(main)["lines"]
    finally:
        monkeypatch.undo()
        time.tzset()
    assert [line.split()[4] for line in lines] == ["(cccc3333)"]
    assert "warning: a notice of an archived session could not be shown" in capsys.readouterr().err


@pytest.mark.usefixtures("paris")
def test_a_notice_of_a_task_that_is_gone_has_no_command(
    main: Path, fake_claude: FakeClaude, _record_under_tmp: Path
) -> None:
    """The worktree no longer exists: the line ends after "removal."."""
    _record_ids(_record_under_tmp, "bbbb2222")
    write_notice(main)
    assert _launcher().sweep(main)["lines"] == [
        "SMP_42 sph-implem a b (bbbb2222) was archived on 2026-12-08 22:02 while its task was running: "
        "the pipeline stopped it and started its removal."
    ]


# --------------------------------------------------------------------------- #
# The pieces
# --------------------------------------------------------------------------- #


def test_background_sessions_keeps_the_background_ones_with_an_id(fake_claude: FakeClaude) -> None:
    fake_claude.agents(
        [
            {"kind": "interactive", "sessionId": "i", "pid": 1},
            {"kind": "background", "id": "aaaa1111"},
            {"kind": "background"},
            {"kind": "background", "id": 3},
            "garbage",
        ]
    )
    assert _launcher().background_sessions() == ([{"kind": "background", "id": "aaaa1111"}], None)


def test_remove_sessions_runs_at_most_a_few_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dozens of ghosts never start dozens of ``claude`` processes at once; each id gets its own answer, in order.

    Through the module's ``remove_session``, so that a test that patches it sees its fake."""
    import threading

    claude_launcher = _launcher()
    lock = threading.Lock()
    running = [0, 0]  # now, most
    timeouts: list[int] = []
    ids = [f"{n:08d}" for n in range(40)]

    def remove_session(session: str, timeout: int = 0) -> str | None:
        with lock:
            running[0] += 1
            running[1] = max(running[1], running[0])
            timeouts.append(timeout)
        time.sleep(0.02 if session == ids[0] else 0.01)  # the first one is not the first to end
        with lock:
            running[0] -= 1
        return None if session == ids[1] else f"boom {session}"

    monkeypatch.setattr(claude_launcher, "remove_session", remove_session)
    expected = [None if session == ids[1] else f"boom {session}" for session in ids]
    assert claude_launcher.remove_sessions(ids, timeout=7) == expected
    assert timeouts == [7] * 40
    assert 1 < running[1] <= claude_launcher.REMOVE_WORKERS


def test_remove_session_detached(monkeypatch: pytest.MonkeyPatch) -> None:
    """``claude rm <id>`` in its own process session, every stream closed, not waited for."""
    claude_launcher = _launcher()
    seen: dict = {}

    class Popen:
        def __init__(self, argv: list[str], **kwargs: Any) -> None:
            seen.update(argv=argv, **kwargs)

    monkeypatch.setattr(claude_launcher.subprocess, "Popen", Popen)
    claude_launcher.remove_session_detached("aaaa1111")
    assert seen["argv"] == ["claude", "rm", "aaaa1111"]
    assert seen["start_new_session"] is True
    for stream in ("stdin", "stdout", "stderr"):
        assert seen[stream] is subprocess.DEVNULL


def test_remove_session_detached_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    claude_launcher = _launcher()

    def popen(*_a: Any, **_k: Any) -> None:
        raise FileNotFoundError("claude")

    monkeypatch.setattr(claude_launcher.subprocess, "Popen", popen)
    claude_launcher.remove_session_detached("aaaa1111")


def test_remove_session_detached_really_runs(fake_claude: FakeClaude) -> None:
    _launcher().remove_session_detached("aaaa1111")
    deadline = time.monotonic() + 10
    while ["rm", "aaaa1111"] not in fake_claude.calls() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert ["rm", "aaaa1111"] in fake_claude.calls()


def test_ghosts_in_the_known_worktrees_dirs(main: Path, tmp_path: Path, fake_claude: FakeClaude) -> None:
    """A gone <prefix>_<N> under the default directory or the one the settings give is a ghost; elsewhere it is not."""
    write_settings(main, {**SAMPLE_SETTINGS, "worktrees_dir": "../custom/{project}"})
    fake_claude.agents(
        [
            _entry(main, 42, sid="aaaa1111"),
            _entry(main, 43, sid="bbbb2222", cwd=str(main.parent / "custom" / "repo" / "SMP_43")),
            _entry(main, 44, sid="cccc3333", cwd=str(tmp_path / "elsewhere" / "SMP_44")),
            _entry(main, 45, sid="dddd4444", cwd=str(main.parent / "custom" / "repo" / "SMP_46")),
        ]
    )
    _launcher().sweep(main)
    assert sorted(_removed(fake_claude)) == ["aaaa1111", "bbbb2222"]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"worktrees_dir": null}',
        "[" * 1_000_000 + "]" * 1_000_000,  # RecursionError in json.loads
    ],
)
def test_unreadable_settings_keep_the_default_dir(main: Path, fake_claude: FakeClaude, content: str) -> None:
    """Settings that cannot be read leave the default directory; the sweep does not raise."""
    write_settings(main, content)
    fake_claude.agents([_entry(main, 42)])
    result = _launcher().sweep(main)
    assert _removed(fake_claude) == ["aaaa1111"]
    assert result["listing_error"] is None


def test_worktree_of_branch(tmp_path: Path, sample: Sample) -> None:
    """The worktree git lists for a branch, wherever it is; the main checkout is never one."""
    import utils  # type: ignore[import-not-found]

    main = sample.main
    elsewhere = tmp_path / "elsewhere" / "SMP_5"
    renamed = tmp_path / "elsewhere" / "other-name"
    for path, name in ((elsewhere, "SMP_5"), (renamed, "SMP_6")):
        sample.git("worktree", "add", "-q", "-b", name, str(path))

    def real(path: Path | None) -> str | None:
        return None if path is None else os.path.realpath(path)

    assert real(utils.worktree_of_branch("SMP_5", main)) == os.path.realpath(elsewhere)
    assert real(utils.worktree_of_branch("SMP_6", main)) == os.path.realpath(renamed)
    assert utils.worktree_of_branch("SMP_7", main) is None
    assert utils.worktree_of_branch("SMP_", main) is None
    assert utils.worktree_of_branch(SAMPLE_BASE, main) is None  # the main checkout's branch
    # A worktree whose directory is gone is still listed by git, so still returned.
    shutil.rmtree(elsewhere)
    assert real(utils.worktree_of_branch("SMP_5", main)) == os.path.realpath(elsewhere)
    # git fails: not a repository.
    assert utils.worktree_of_branch("SMP_5", tmp_path / "nowhere") is None


# --------------------------------------------------------------------------- #
# The sweep never raises, "gone" means gone
# --------------------------------------------------------------------------- #


def test_a_malformed_listing_entry_is_skipped(main: Path, fake_claude: FakeClaude) -> None:
    """No name, no directory, no id, a name too long for ``int``, a ``cwd`` with a NUL: skipped; the real ghost
    is still removed."""
    fake_claude.agents(
        [
            _entry(main, sid="bbbb2222", name=f"SMP_{'9' * 5000} sph-plan x"),
            _entry(main, sid="cccc3333", cwd=str(main.parent / "bad\x00dir" / "SMP_42")),
            _entry(main, sid="dddd4444", name=None),
            _entry(main, sid="eeee5555", cwd=None),
            _entry(main, id=""),
            _entry(main),
        ]
    )
    assert _launcher().sweep(main)["lines"] == [
        "Removed a session whose worktree is gone: SMP_42 sph-plan a b (aaaa1111)."
    ]
    assert _removed(fake_claude) == ["aaaa1111"]


def test_a_notice_without_a_short_name_key_is_skipped(
    main: Path, fake_claude: FakeClaude, capsys: pytest.CaptureFixture[str]
) -> None:
    """The key must be there (``null`` is allowed); a notice without it is a broken line."""
    notice = write_notice(main)
    sessions = _sessions()
    directory = sessions.sessions_dir(main)
    (directory / "notices.jsonl").write_text(
        json.dumps({key: value for key, value in notice.items() if key != "short_name"}) + "\n", encoding="utf-8"
    )
    assert _launcher().sweep(main)["lines"] == []
    assert "warning: a notice of an archived session was skipped" in capsys.readouterr().err


def test_the_sweep_never_raises(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever goes wrong inside, the sweep gives back a warning line, never an exception."""
    claude_launcher = _launcher()

    def boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("unexpected")

    monkeypatch.setattr(claude_launcher, "background_sessions", boom)
    assert claude_launcher.sweep(main) == {
        "lines": ["Warning: the sweep of the ghost sessions stopped (RuntimeError: unexpected)."],
        "listing_error": None,
    }


@pytest.mark.parametrize(("error", "gone"), [(NotADirectoryError, True), (PermissionError, False)])
def test_only_a_worktree_that_does_not_exist_is_gone(
    main: Path, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch, error: type, gone: bool
) -> None:
    """A worktree that cannot be looked at (EACCES, an I/O error) is not taken for gone."""
    import os as real_os

    claude_launcher = _launcher()
    worktree = str(_worktree(main, 42))
    real_stat = real_os.stat

    def stat(path: Any, *a: Any, **k: Any) -> Any:
        if str(path) == worktree:
            raise error(5, "stat failed")
        return real_stat(path, *a, **k)

    monkeypatch.setattr(claude_launcher.os, "stat", stat)
    fake_claude.agents([_entry(main)])
    claude_launcher.sweep(main)
    assert _removed(fake_claude) == (["aaaa1111"] if gone else [])


@pytest.mark.parametrize(
    ("job", "current", "short", "expected"),
    [
        ("/u/.claude/jobs/aaaa1111", "8106c72e-x", "aaaa1111", True),
        ("", "aaaa1111-x", "aaaa1111", True),
        ("/u/.claude/jobs/bbbb2222", "aaaa1111-x", "aaaa1111", True),
        ("/u/.claude/jobs/bbbb2222", "8106c72e-x", "aaaa1111", False),
        ("", "", "aaaa1111", False),
    ],
)
def test_is_current_session(
    monkeypatch: pytest.MonkeyPatch, job: str, current: str, short: str, expected: bool
) -> None:
    """A background session keeps its job (``$CLAUDE_JOB_DIR``) across /clear, not its session id."""
    monkeypatch.setenv("CLAUDE_JOB_DIR", job)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", current)
    assert _launcher().is_current_session(short) is expected


@pytest.mark.parametrize(
    ("job", "current", "cleared", "expected"),
    [
        ("", "aaaa1111-x", None, True),  # the session id starts with the id
        ("/u/.claude/jobs/aaaa1111", "8106c72e-x", "8106c72e-x", True),  # /clear'ed, registered
        ("/u/.claude/jobs/aaaa1111", "8106c72e-x", None, False),  # a nested claude
        ("/u/.claude/jobs/aaaa1111", "8106c72e-x", "9999ffff-y", False),  # registered for another id
        ("/u/.claude/jobs/aaaa1111", "", "", False),  # an empty file, no session id
    ],
)
def test_is_guarded_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, job: str, current: str, cleared: str | None, expected: bool
) -> None:
    """The job directory counts only for the id registered at a ``/clear`` of that job."""
    monkeypatch.setenv("CLAUDE_JOB_DIR", job)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", current)
    path = tmp_path / "guard" / "aaaa1111.cleared"
    if cleared is not None:
        path.parent.mkdir(parents=True)
        path.write_text(cleared + "\n", encoding="utf-8")
    assert _launcher().is_guarded_session("aaaa1111", tmp_path) is expected


@pytest.mark.parametrize(
    ("job", "pid", "recorded", "expected"),
    [
        ("/u/.claude/jobs/aaaa1111", "64004", "64004", True),  # the session's own /clear
        ("/u/.claude/jobs/aaaa1111", "70001", "64004", False),  # a nested claude's /clear
        ("/u/.claude/jobs/aaaa1111", "64004", None, False),  # no process recorded yet
        ("/u/.claude/jobs/aaaa1111", "", "", False),  # no process at all
        ("/u/.claude/jobs/bbbb2222", "64004", "64004", False),  # another job
    ],
)
def test_is_clearing_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, job: str, pid: str, recorded: str | None, expected: bool
) -> None:
    """A /clear is the session's own when its job is the session's and its process the recorded one."""
    monkeypatch.setenv("CLAUDE_JOB_DIR", job)
    monkeypatch.setenv("CLAUDE_PID", pid)
    if recorded is not None:
        path = tmp_path / "guard" / "aaaa1111.pid"
        path.parent.mkdir(parents=True)
        path.write_text(recorded, encoding="utf-8")
    assert _launcher().is_clearing_session("aaaa1111", tmp_path) is expected
