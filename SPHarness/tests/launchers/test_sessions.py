"""The record of the sessions a task's hand-offs started."""

from __future__ import annotations

import errno
import json
import os
import subprocess
from pathlib import Path

import pytest


def _sessions():
    from launchers import sessions  # type: ignore[import-not-found]

    return sessions


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def test_record_path_is_under_the_git_common_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SPH_SESSIONS_DIR")
    sessions = _sessions()
    repo = _repo(tmp_path)
    assert sessions.record_path(str(repo), 466) == (repo / ".git").resolve() / "sph-sessions" / "SMP_466.json"


def test_record_path_is_none_for_a_missing_dir(tmp_path: Path) -> None:
    assert _sessions().record_path(str(tmp_path / "missing"), 1) is None


def test_a_missing_record_is_empty_and_silent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sessions = _sessions()
    assert sessions.load(tmp_path / "SMP_1.json") == {"short_name": None, "sessions": []}
    assert sessions.load(None) == {"short_name": None, "sessions": []}
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        '{"short_name": 3, "sessions": []}',
        '{"short_name": "x", "sessions": {}}',
        '{"short_name": "x", "sessions": [{"phase": "create-plan"}]}',
        '{"short_name": "x", "sessions": [{"phase": "p", "id": "", "session_id": null, "title": "t"}]}',
        '{"short_name": "x", "sessions": [{"phase": "p", "id": "i", "session_id": 4, "title": "t"}]}',
    ],
)
def test_a_record_that_cannot_be_used_is_never_taken_for_an_empty_one(tmp_path: Path, content: str) -> None:
    """Whoever loads it to save it gets the reason, its path and the way out; whoever only reads it, the reason."""
    sessions = _sessions()
    path = tmp_path / "SMP_1.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(sessions.UnusableRecord) as refused:
        sessions.load(path)
    assert str(path) in str(refused.value) and "merge the task's base" in str(refused.value)
    record, problem = sessions.read(path)
    assert record == {"short_name": None, "sessions": []} and problem
    assert path.read_text(encoding="utf-8") == content


def test_a_file_that_cannot_be_read_is_no_empty_record(tmp_path: Path) -> None:
    path = tmp_path / "SMP_1.json"
    path.mkdir()  # a directory: reading it raises OSError
    with pytest.raises(_sessions().UnusableRecord, match="cannot be read"):
        _sessions().load(path)
    record, problem = _sessions().read(path)
    assert record == {"short_name": None, "sessions": []}
    assert problem is not None and problem.startswith("it cannot be read")


def test_what_the_record_holds_beyond_this_code_is_kept(tmp_path: Path) -> None:
    """A newer harness, in another worktree, may write keys that this one does not know."""
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    run = {**sessions.runs(_run(sessions))[0], "new": 1}
    written = {
        "new": {"a": [1]},
        "short_name": "x",
        "sessions": [{**_session("aaaa1111"), "new": 2}],
        "earlier_sessions": [{**_session("bbbb2222"), "new": 3}],
        "runs": [run],
        "earlier_runs": [{**run, "session_id": "run-0", "new": 4}],
    }
    path.write_text(json.dumps(written), encoding="utf-8")
    assert sessions.read(path)[1] is None
    assert sessions.save(path, sessions.load(path))
    assert json.loads(path.read_text(encoding="utf-8")) == written


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    sessions = _sessions()
    path = tmp_path / "deep" / "sph-sessions" / "SMP_7.json"
    record = sessions.empty()
    sessions.resolve_short_name(record, "import old recipes", "ignored")
    sessions.add_session(record, phase="create-plan", id="d689aff2", session_id="d689aff2-full", title="T")
    assert sessions.save(path, record) is True
    assert json.loads(path.read_text()) == {
        "short_name": "import old recipes",
        "sessions": [{"phase": "create-plan", "id": "d689aff2", "session_id": "d689aff2-full", "title": "T"}],
    }
    assert sessions.load(path) == record
    assert list(path.parent.iterdir()) == [path]  # no temporary file left


def test_a_save_that_fails_warns_and_returns_false(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sessions = _sessions()
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert sessions.save(blocker / "sph-sessions" / "SMP_1.json", sessions.empty()) is False
    assert "could not be written" in capsys.readouterr().err


def test_short_name_precedence() -> None:
    sessions = _sessions()
    record = sessions.empty()
    assert sessions.resolve_short_name(record, None, "Weekly Menu printer paper sizes") == "weekly menu printer"
    # the stored one wins over the title
    assert sessions.resolve_short_name(record, "", "Other Title Words Here") == "weekly menu printer"
    # the argument wins over the stored one
    assert sessions.resolve_short_name(record, "import recipes", "Other") == "import recipes"
    assert record["short_name"] == "import recipes"
    # a blank argument does not count
    assert sessions.resolve_short_name(record, "   ", "Other") == "import recipes"


def test_short_name_is_normalized_and_stored() -> None:
    sessions = _sessions()
    record = sessions.empty()
    name = sessions.resolve_short_name(record, "  import \t old\n recipes  ", "x")
    assert name == "import old recipes"
    assert record["short_name"] == name
    long = "word " * 20
    cut = sessions.resolve_short_name(record, long, "x")
    assert len(cut) <= 40 and not cut.endswith(" ") and cut.startswith("word word")


def test_locked_is_exclusive_and_released(tmp_path: Path) -> None:
    import fcntl

    sessions = _sessions()
    path = tmp_path / "deep" / "SMP_1.json"
    with sessions.locked(path):
        with open(sessions.lock_path(path), "a") as other:
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with open(sessions.lock_path(path), "a") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # released


def test_locked_runs_unlocked_when_flock_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A filesystem where ``flock`` fails runs the body unlocked, and never unlocks."""
    import fcntl

    sessions = _sessions()
    operations: list[int] = []

    def failing_flock(handle: object, operation: int) -> None:
        operations.append(operation)
        if operation == fcntl.LOCK_EX:
            raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))

    monkeypatch.setattr(sessions.fcntl, "flock", failing_flock)
    ran: list[bool] = []
    with sessions.locked(tmp_path / "SMP_1.json"):
        ran.append(True)
    assert ran == [True]
    assert operations == [fcntl.LOCK_EX]


def test_a_body_error_propagates_when_flock_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """On the unlocked fallback, an error raised by the body still reaches the caller."""
    import fcntl

    sessions = _sessions()

    def failing_flock(handle: object, operation: int) -> None:
        if operation == fcntl.LOCK_EX:
            raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))

    monkeypatch.setattr(sessions.fcntl, "flock", failing_flock)
    with pytest.raises(ValueError, match="from the body"):
        with sessions.locked(tmp_path / "SMP_1.json"):
            raise ValueError("from the body")


def test_locked_without_a_path_or_a_usable_directory_does_not_lock(tmp_path: Path) -> None:
    sessions = _sessions()
    with sessions.locked(None):
        pass
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with sessions.locked(blocker / "SMP_1.json"):  # the directory cannot be made: no lock, no error
        pass


# --------------------------------------------------------------------------- #
# The sessions directory, the guard state, the notices
# --------------------------------------------------------------------------- #


def test_the_sessions_directory_is_under_the_git_common_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty variable counts as none."""
    monkeypatch.setenv("SPH_SESSIONS_DIR", "")
    repo = _repo(tmp_path)
    assert _sessions().sessions_dir(repo) == (repo / ".git").resolve() / "sph-sessions"


def test_the_sessions_directory_can_be_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``SPH_SESSIONS_DIR`` holds the records, the guard states and the notices; not outside a repository."""
    sessions = _sessions()
    chosen = tmp_path / "chosen"
    monkeypatch.setenv("SPH_SESSIONS_DIR", str(chosen))
    repo = _repo(tmp_path)
    assert sessions.sessions_dir(repo) == chosen
    assert sessions.record_path(repo, 498) == chosen / "SMP_498.json"
    assert sessions.write_guard_state(chosen, "abcd1234", "connected")
    assert (chosen / "guard" / "abcd1234").read_text(encoding="utf-8") == "connected"
    assert sessions.append_notice(chosen, _notice())
    assert (chosen / "notices.jsonl").exists()
    plain = tmp_path / "plain"
    plain.mkdir()
    assert sessions.sessions_dir(plain) is None
    assert sessions.record_path(plain, 1) is None


def test_the_guard_state(tmp_path: Path) -> None:
    sessions = _sessions()
    assert sessions.read_guard_state(tmp_path, "abcd1234") is None
    for state in ("connected", "archived", "connected"):
        assert sessions.write_guard_state(tmp_path, "abcd1234", state)
        assert sessions.read_guard_state(tmp_path, "abcd1234") == state
    assert sorted(path.name for path in (tmp_path / "guard").iterdir()) == ["abcd1234"]  # no temporary file left
    sessions.forget_guard_state(tmp_path, "abcd1234")
    assert sessions.read_guard_state(tmp_path, "abcd1234") is None
    sessions.forget_guard_state(tmp_path, "abcd1234")  # already gone: nothing to do


def test_a_guard_state_that_cannot_be_used(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sessions = _sessions()
    (tmp_path / "guard").mkdir()
    (tmp_path / "guard" / "abcd1234").write_text("something else", encoding="utf-8")
    assert sessions.read_guard_state(tmp_path, "abcd1234") is None
    (tmp_path / "guard" / "abcd1234").unlink()
    (tmp_path / "guard" / "abcd1234").mkdir()  # a directory: it cannot be read, written or deleted as a file
    assert sessions.read_guard_state(tmp_path, "abcd1234") is None
    assert sessions.write_guard_state(tmp_path, "abcd1234", "connected") is False
    sessions.forget_guard_state(tmp_path, "abcd1234")
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert sessions.write_guard_state(blocker, "abcd1234", "connected") is False
    assert capsys.readouterr().err == ""


def test_the_move_to_archived_is_made_once(tmp_path: Path) -> None:
    """Of two hooks that both saw ``connected``, only the first one moves the state (and writes the notice)."""
    sessions = _sessions()
    sessions.write_guard_state(tmp_path, "abcd1234", "connected")
    assert sessions.claim_archive(tmp_path, "abcd1234") is True
    assert sessions.read_guard_state(tmp_path, "abcd1234") == "archived"
    assert sessions.claim_archive(tmp_path, "abcd1234") is False
    # Connected again, then archived again: a new move.
    sessions.write_guard_state(tmp_path, "abcd1234", "connected")
    assert sessions.claim_archive(tmp_path, "abcd1234") is True
    # A session that starts again forgets everything.
    sessions.forget_guard_state(tmp_path, "abcd1234")
    assert list((tmp_path / "guard").iterdir()) == []


def test_the_cleared_id_round_trips(tmp_path: Path) -> None:
    """Written then read gives the id back, with no temporary file left; missing reads ``None``."""
    sessions = _sessions()
    assert sessions.read_cleared_session(tmp_path, "abcd1234") is None
    assert sessions.write_cleared_session(tmp_path, "abcd1234", "8106c72e-de71")
    assert sessions.read_cleared_session(tmp_path, "abcd1234") == "8106c72e-de71"
    assert sessions.write_cleared_session(tmp_path, "abcd1234", "9999ffff-newer")
    assert sessions.read_cleared_session(tmp_path, "abcd1234") == "9999ffff-newer"
    assert sorted(path.name for path in (tmp_path / "guard").iterdir()) == ["abcd1234.cleared"]


def test_a_cleared_id_that_cannot_be_written_or_read_is_silent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A ``.cleared`` path that is a directory reads ``None`` and cannot be written; no temporary left."""
    sessions = _sessions()
    (tmp_path / "guard" / "abcd1234.cleared").mkdir(parents=True)
    assert sessions.read_cleared_session(tmp_path, "abcd1234") is None
    assert sessions.write_cleared_session(tmp_path, "abcd1234", "8106c72e-de71") is False
    assert sorted(path.name for path in (tmp_path / "guard").iterdir()) == ["abcd1234.cleared"]
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert sessions.write_cleared_session(blocker, "abcd1234", "8106c72e-de71") is False
    # A session id that cannot be encoded: False, and no temporary file left.
    (tmp_path / "guard" / "abcd1234.cleared").rmdir()
    assert sessions.write_cleared_session(tmp_path, "abcd1234", "8106c72e-\udcff") is False
    assert list((tmp_path / "guard").iterdir()) == []
    assert capsys.readouterr().err == ""


def test_the_session_process_round_trips(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``guard/<id>.pid`` holds the session's process; kept with ``cleared=False``."""
    sessions = _sessions()
    assert sessions.read_session_process(tmp_path, "abcd1234") is None
    assert sessions.write_session_process(tmp_path, "abcd1234", "64004")
    assert sessions.read_session_process(tmp_path, "abcd1234") == "64004"
    assert sorted(path.name for path in (tmp_path / "guard").iterdir()) == ["abcd1234.pid"]
    assert sessions.write_cleared_session(tmp_path, "abcd1234", "8106c72e-de71")
    assert sessions.write_guard_state(tmp_path, "abcd1234", "connected")
    sessions.forget_guard_state(tmp_path, "abcd1234", cleared=False)
    assert sorted(path.name for path in (tmp_path / "guard").iterdir()) == ["abcd1234.cleared", "abcd1234.pid"]
    sessions.forget_guard_state(tmp_path, "abcd1234")
    assert list((tmp_path / "guard").iterdir()) == []
    (tmp_path / "guard" / "abcd1234.pid").mkdir()
    assert sessions.read_session_process(tmp_path, "abcd1234") is None
    assert sessions.write_session_process(tmp_path, "abcd1234", "64004") is False
    assert capsys.readouterr().err == ""


def _notice(**changes: object) -> dict:
    notice = {
        "at": "2026-12-08T21:02:03+00:00",
        "issue": 498,
        "id": "7e61b548",
        "phase": "implement-setup-task",
        "title": "SMP_498 sph-implem print menu twice",
        "short_name": "print menu twice",
        "worktree": "/x/sample-worktrees/SMP_498",
    }
    notice.update(changes)
    return notice


def test_the_notices_are_taken_once(tmp_path: Path) -> None:
    sessions = _sessions()
    assert sessions.take_notices(tmp_path) == []
    first, second = _notice(), _notice(id="aaaa1111", short_name=None)
    assert sessions.append_notice(tmp_path, first)
    assert sessions.append_notice(tmp_path, second)
    assert sessions.take_notices(tmp_path) == [first, second]
    assert sessions.take_notices(tmp_path) == []
    assert list(tmp_path.iterdir()) == []  # the file is deleted, and nothing is left


@pytest.mark.parametrize(
    "line",
    [
        "{not json",
        "[]",
        json.dumps({**_notice(), "issue": "498"}),
        json.dumps({**_notice(), "id": ""}),
        json.dumps({**_notice(), "at": "yesterday"}),
        json.dumps({**_notice(), "at": "2026-12-08T21:02:03"}),
        json.dumps({key: value for key, value in _notice().items() if key != "phase"}),
    ],
)
def test_a_broken_notice_line_is_skipped(tmp_path: Path, capsys: pytest.CaptureFixture[str], line: str) -> None:
    """A line that does not parse is skipped, with a warning on stderr; the others are taken."""
    sessions = _sessions()
    good = _notice()
    (tmp_path / "notices.jsonl").write_text(f"{json.dumps(good)}\n{line}\n\n", encoding="utf-8")
    assert sessions.take_notices(tmp_path) == [good]
    assert "warning: a notice" in capsys.readouterr().err


def test_the_notices_of_a_session_are_dropped_and_the_others_kept(tmp_path: Path) -> None:
    sessions = _sessions()
    sessions.drop_notices(tmp_path, ["7e61b548"])
    assert list(tmp_path.iterdir()) == []
    kept = _notice(id="aaaa1111")
    for notice in (_notice(), kept):
        assert sessions.append_notice(tmp_path, notice)
    sessions.drop_notices(tmp_path, ["7e61b548"])
    assert sessions.take_notices(tmp_path) == [kept]


def test_a_notice_file_that_cannot_be_read(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sessions = _sessions()
    (tmp_path / "notices.jsonl").write_bytes(b"\xff\xfe not utf-8\n")
    assert sessions.take_notices(tmp_path) == []
    assert "warning: the notices" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_drop_sessions_keeps_the_rest_of_the_record(tmp_path: Path) -> None:
    """The removed ids leave the record; the short name and the other sessions stay."""
    sessions = _sessions()
    path = tmp_path / "SMP_42.json"
    record = sessions.empty()
    record["short_name"] = "a b"
    for sid in ("aaaa1111", "bbbb2222", "cccc3333"):
        sessions.add_session(record, phase="create-plan", id=sid, session_id=None, title=f"SMP_42 sph-plan {sid}")
    sessions.save(path, record)
    sessions.drop_sessions(path, ["aaaa1111", "cccc3333"])
    assert sessions.load(path) == {
        "short_name": "a b",
        "sessions": [
            {"phase": "create-plan", "id": "bbbb2222", "session_id": None, "title": "SMP_42 sph-plan bbbb2222"}
        ],
    }


def test_drop_sessions_creates_no_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """No record, a record that cannot be used, no path: nothing is written, no lock either."""
    sessions = _sessions()
    sessions.drop_sessions(None, ["aaaa1111"])
    sessions.drop_sessions(tmp_path / "SMP_1.json", ["aaaa1111"])
    assert list(tmp_path.iterdir()) == []
    broken = tmp_path / "SMP_2.json"
    broken.write_text("{not json", encoding="utf-8")
    sessions.drop_sessions(broken, ["aaaa1111"])
    assert sorted(path.name for path in tmp_path.iterdir()) == ["SMP_2.json"]
    assert broken.read_text(encoding="utf-8") == "{not json"
    assert capsys.readouterr().err == ""


# --------------------------------------------------------------------------- #
# The runs: the phases run as processes
# --------------------------------------------------------------------------- #


def _run(sessions, **changes: object) -> dict:
    record = sessions.empty()
    sessions.add_run(
        record, phase="create-plan", session_id="run-1", pid=None, started=None, model=None, permission_mode="auto"
    )
    sessions.runs(record)[0].update(changes)
    return record


def test_a_record_with_no_run_has_no_runs_key(tmp_path: Path) -> None:
    """An older record is read as one with no run, and saved as it was: the hand-off's saves stay what they were."""
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    path.write_text('{"short_name": "x", "sessions": []}', encoding="utf-8")
    record = sessions.load(path)
    assert record == {"short_name": "x", "sessions": []}
    assert sessions.runs(record) == []
    assert sessions.locate_run(record, "run-1") is None


@pytest.mark.on_machine
def test_one_entry_per_run_updated_by_each_turn(tmp_path: Path) -> None:
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    record = _run(sessions, pid=os.getpid(), started=sessions.process_started(os.getpid()), model="claude-x")
    assert sessions.save(path, record)
    loaded = sessions.load(path)
    run, set_aside = sessions.locate_run(loaded, "run-1")
    assert not set_aside
    assert run == {
        "phase": "create-plan",
        "session_id": "run-1",
        "pid": os.getpid(),
        "started": sessions.process_started(os.getpid()),
        "model": "claude-x",
        "permission_mode": "auto",
        "taken_over": None,
    }
    sessions.end_turn(run)  # the turn has ended: no process
    assert (run["pid"], run["started"]) == (None, None)
    assert sessions.save(path, loaded)
    assert sessions.locate_run(sessions.load(path), "run-1")[0]["pid"] is None


@pytest.mark.on_machine
def test_a_run_works_while_its_process_lives_and_started_then() -> None:
    """A process number that the system gave again to another process is not the run's."""
    sessions = _sessions()
    started = sessions.process_started(os.getpid())
    assert started
    assert sessions.run_works(sessions.runs(_run(sessions, pid=os.getpid(), started=started))[0])
    assert not sessions.run_works(sessions.runs(_run(sessions, pid=os.getpid(), started="Mon Jan  1 00:00:00 2001"))[0])
    assert not sessions.run_works(sessions.runs(_run(sessions))[0])
    gone = subprocess.Popen(["true"])
    gone.wait()
    assert not sessions.run_works(sessions.runs(_run(sessions, pid=gone.pid, started=started))[0])


@pytest.mark.on_machine
def test_a_process_start_does_not_depend_on_the_time_zone(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Mac's zone may change while a turn works: the run's process stays the one that started then."""
    sessions = _sessions()
    monkeypatch.setenv("TZ", "UTC0")
    there = sessions.process_started(os.getpid())
    monkeypatch.setenv("TZ", "Asia/Tokyo")
    assert sessions.process_started(os.getpid()) == there


def test_an_earlier_setups_runs_are_set_aside_and_kept(tmp_path: Path) -> None:
    """A worktree built again: the runs of the setup before it are no current run of the task, and are kept, with
    their ids, to go back to their conversations."""
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    record = _run(sessions)
    assert sessions.set_aside_runs(record)
    assert sessions.runs(record) == [] and "runs" not in record
    assert [run["session_id"] for run in record["earlier_runs"]] == ["run-1"]
    assert not sessions.set_aside_runs(record)
    assert sessions.save(path, record)
    loaded = sessions.load(path)
    assert loaded["earlier_runs"] == record["earlier_runs"]
    assert sessions.locate_run(loaded, "run-1") == (loaded["earlier_runs"][0], True)


def test_every_writer_keeps_the_runs(tmp_path: Path) -> None:
    """A hand-off's load and save, and a drop of sessions, leave the runs as they were."""
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    record = _run(sessions)
    sessions.add_session(record, phase="create-plan", id="abcd1234", session_id=None, title="T")
    assert sessions.save(path, record)
    handed = sessions.load(path)
    sessions.resolve_short_name(handed, None, "a title")
    sessions.add_session(handed, phase="implement-task", id="efgh5678", session_id=None, title="U")
    assert sessions.save(path, handed)
    sessions.drop_sessions(path, ["abcd1234"])
    assert sessions.runs(sessions.load(path)) == sessions.runs(record)
    assert [entry["id"] for entry in sessions.load(path)["sessions"]] == ["efgh5678"]


@pytest.mark.parametrize(
    "run",
    [
        {"phase": "create-plan"},
        {"phase": "create-plan", "session_id": "", "pid": None, "started": None, "model": None,
         "permission_mode": "auto", "taken_over": None},
        {"phase": "create-plan", "session_id": "s", "pid": "12", "started": None, "model": None,
         "permission_mode": "auto", "taken_over": None},
        {"phase": "create-plan", "session_id": "s", "pid": True, "started": None, "model": None,
         "permission_mode": "auto", "taken_over": None},
        {"phase": "create-plan", "session_id": "s", "pid": None, "started": None, "model": None,
         "permission_mode": None, "taken_over": None},
    ],
)  # fmt: skip
def test_a_record_with_a_bad_run_cannot_be_used(tmp_path: Path, run: dict) -> None:
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    path.write_text(json.dumps({"short_name": "x", "sessions": [], "runs": [run]}), encoding="utf-8")
    assert sessions.read(path) == (sessions.empty(), "it is not a session record")


# --------------------------------------------------------------------------- #
# The sessions an earlier setup left, set aside
# --------------------------------------------------------------------------- #


def _session(sid: str, phase: str = "create-plan", full: str | None = None) -> dict:
    return {"phase": phase, "id": sid, "session_id": full, "title": f"SMP_7 sph-plan {sid}"}


def test_a_record_without_earlier_sessions_gets_none(tmp_path: Path) -> None:
    """An older record has no ``earlier_sessions``, and every writer saves it without one."""
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    path.write_text('{"short_name": "x", "sessions": []}', encoding="utf-8")
    record = sessions.load(path)
    sessions.add_session(record, phase="create-plan", id="abcd1234", session_id=None, title="T")
    assert sessions.save(path, record)
    assert "earlier_sessions" not in json.loads(path.read_text(encoding="utf-8"))
    assert sessions.earlier_sessions(record) == []


def test_the_sessions_set_aside_are_kept_with_their_conversation(tmp_path: Path) -> None:
    """Set aside, a session leaves the current ones and keeps its ids; its conversation is the one of its last
    ``/clear`` when the guard recorded one. Read and saved again, the record keeps them."""
    sessions = _sessions()
    path, guard = tmp_path / "SMP_7.json", tmp_path / "guard-dir"
    record = sessions.empty()
    record["sessions"] = [_session("aaaa1111", full="aaaa1111-full"), _session("bbbb2222", full="bbbb2222-full")]
    assert sessions.write_cleared_session(guard, "bbbb2222", "cleared-conversation")
    moved = sessions.set_aside_sessions(record, guard)
    assert [entry["id"] for entry in moved] == ["aaaa1111", "bbbb2222"]
    assert record["sessions"] == []
    assert [entry["session_id"] for entry in record["earlier_sessions"]] == ["aaaa1111-full", "cleared-conversation"]
    assert sessions.save(path, record)
    assert sessions.load(path) == record


def test_only_the_sessions_named_are_set_aside(tmp_path: Path) -> None:
    """The sweep names the ones it removed; one already set aside has its conversation brought up to date."""
    sessions = _sessions()
    guard = tmp_path / "guard-dir"
    record = sessions.empty()
    record["sessions"] = [_session("aaaa1111"), _session("bbbb2222")]
    record["earlier_sessions"] = [_session("cccc3333", full="old")]
    assert sessions.write_cleared_session(guard, "cccc3333", "new")
    sessions.set_aside_sessions(record, guard, ["bbbb2222", "cccc3333"])
    assert [entry["id"] for entry in record["sessions"]] == ["aaaa1111"]
    assert [(entry["id"], entry["session_id"]) for entry in record["earlier_sessions"]] == [
        ("cccc3333", "new"),
        ("bbbb2222", None),
    ]


def test_a_session_is_found_by_either_id_and_brought_back(tmp_path: Path) -> None:
    sessions = _sessions()
    record = sessions.empty()
    record["sessions"] = [_session("aaaa1111", full="aaaa1111-full")]
    record["earlier_sessions"] = [_session("bbbb2222", full="bbbb2222-full")]
    assert sessions.find_session(record, "aaaa1111-full") == (record["sessions"][0], False)
    found, set_aside = sessions.find_session(record, "bbbb2222")
    assert set_aside and found["id"] == "bbbb2222"
    assert sessions.find_session(record, "nothing") is None
    sessions.bring_back_session(record, found)
    assert [entry["id"] for entry in record["sessions"]] == ["aaaa1111", "bbbb2222"]
    assert record["earlier_sessions"] == []


def test_set_aside_recorded_creates_no_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """As the drop it replaces for the sweep: no record, a record that cannot be used, no path: nothing written."""
    sessions = _sessions()
    sessions.set_aside_recorded(None, tmp_path, ["aaaa1111"])
    sessions.set_aside_recorded(tmp_path / "SMP_1.json", tmp_path, ["aaaa1111"])
    assert list(tmp_path.iterdir()) == []
    broken = tmp_path / "SMP_2.json"
    broken.write_text("{not json", encoding="utf-8")
    sessions.set_aside_recorded(broken, tmp_path, ["aaaa1111"])
    assert sorted(path.name for path in tmp_path.iterdir()) == ["SMP_2.json"]
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("earlier", ["not a list", [{"phase": "create-plan"}], [{**_session("a"), "id": ""}]])
def test_a_record_with_bad_earlier_sessions_cannot_be_used(tmp_path: Path, earlier: object) -> None:
    sessions = _sessions()
    path = tmp_path / "SMP_7.json"
    path.write_text(json.dumps({"short_name": "x", "sessions": [], "earlier_sessions": earlier}), encoding="utf-8")
    assert sessions.read(path) == (sessions.empty(), "it is not a session record")


def test_a_set_aside_run_is_located_and_brought_back() -> None:
    sessions = _sessions()
    record = _run(sessions)
    sessions.set_aside_runs(record)
    run, set_aside = sessions.locate_run(record, "run-1")
    assert set_aside and sessions.runs(record) == []
    sessions.bring_back_run(record, run)
    assert sessions.locate_run(record, "run-1") == (run, False)
    assert record["earlier_runs"] == [] and sessions.runs(record) == [run]
