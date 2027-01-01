"""``epic_state.py``: where an epic stands, read from GitHub, git and the open sessions.

Git is real, the sample project and its origin; GitHub is the stateful fake of
:mod:`SPHarness.tests._fake_github`, and ``claude`` the conftest's fake.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._conversation import requested
from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._in_process import Machine
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    Sample,
    state_key,
    write_files,
)
from SPHarness.tests.conftest import FakeClaude, shared_sample, write_settings

EPIC = 47
LANE = ["kind:feature", "target:product"]
PR_URL = "https://github.com/acme/sample/pull/"


def _push(sample: Sample, number: int) -> None:
    sample.git("push", "-q", "origin", f"HEAD:refs/heads/{SAMPLE_NAMES.branch(number)}")


def set_up(sample: Sample, number: int) -> Path:
    """The branch of the task ``number`` on the origin of ``sample``, and its worktree."""
    _push(sample, number)
    work = sample.worktrees / SAMPLE_NAMES.branch(number)
    sample.git("worktree", "add", "-q", "-b", SAMPLE_NAMES.branch(number), str(work))
    return work


class State:
    """The sample, its GitHub with one epic, and the script run from its main checkout."""

    def __init__(
        self,
        sample: Sample,
        github: FakeGitHub,
        real_run: Callable[..., subprocess.CompletedProcess[str]],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.sample = sample
        self.github = github
        self._real_run = real_run
        self._capsys = capsys
        github.add(EPIC, title="The epic", labels=["scale:epic"])

    def run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        listing = cmd[:2] == ["git", "ls-remote"] and "ls-remote" in self.github.refuse
        return self._real_run(cmd, **kwargs) if cmd[0] == "git" and not listing else self.github(cmd, **kwargs)

    def __call__(self, *args: str, code: int = 0) -> dict[str, Any]:
        """Every task whole, without arguments."""
        import epic_state  # type: ignore[import-not-found]

        result = epic_state.main(list(args) or ["--issue", str(EPIC), "--full"])
        out = json.loads(self._capsys.readouterr().out)
        assert result == code, out
        return out

    def short(self) -> dict[str, Any]:
        """What the session that leads the epic reads at each step."""
        return self("--issue", str(EPIC))

    def statuses(self) -> dict[int, str]:
        return {task["number"]: task["status"] for task in self()["tasks"]}

    def task(self, number: int) -> dict[str, Any]:
        return next(task for task in self()["tasks"] if task["number"] == number)

    def add(self, number: int, **issue: Any) -> None:
        self.github.add(number, title=f"Task {number}", parent=EPIC, **{"labels": LANE, **issue})

    def branch(self, number: int) -> None:
        """The task's branch, on the origin alone."""
        _push(self.sample, number)

    def worktree(self, number: int) -> Path:
        """The task as its setup leaves it: its branch on the origin, and its worktree."""
        work = self.sample.worktrees / SAMPLE_NAMES.branch(number)
        return work if work.is_dir() else set_up(self.sample, number)

    def pull_request(self, number: int, state: str, at: int = 9) -> None:
        pr = {"number": at, "url": f"{PR_URL}{at}", "state": state}
        self.github.prs.setdefault(SAMPLE_NAMES.branch(number), []).insert(0, pr)


def make_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    worktrees: tuple[int, ...] = (),
) -> State:
    """The sample, its GitHub holding one epic, run from its main checkout; ``worktrees``, the tasks that are as their
    setup leaves them (:meth:`State.worktree`)."""
    import utils  # type: ignore[import-not-found]

    def build(sample: Sample) -> None:
        for number in worktrees:
            set_up(sample, number)

    files, name = {".gitignore": "*.log\n.claude/\n"}, f"epic-{state_key(worktrees)}"
    sample = shared_sample(name, build, tmp_path / "sample", monkeypatch, files=files)
    state = State(sample, FakeGitHub(), utils.run, capsys)
    monkeypatch.setattr(utils, "run", state.run)
    monkeypatch.chdir(sample.main)
    return state


@pytest.fixture
def task_10() -> None:
    """The task 10 of ``epic`` is set up already, in the state that the tests share: :meth:`State.worktree` gives it."""


@pytest.fixture
def epic(
    request: pytest.FixtureRequest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    machine: Machine,
) -> State:
    worktrees = (10,) if "task_10" in request.fixturenames else ()
    return make_state(tmp_path, monkeypatch, capsys, worktrees=worktrees)


def lead(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, cached: int = 0) -> None:
    """Run in the session ``0c28-own``, whose last request read ``cached`` tokens and two more."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "0c28-own")
    write_files(tmp_path / "claude", {"projects/p/0c28-own.jsonl": json.dumps(requested("m-1", 2, 0, cached)) + "\n"})


@pytest.mark.usefixtures("task_10")
def test_each_task_has_the_first_status_that_applies(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    epic.add(10, state="CLOSED")
    epic.worktree(10)  # closed, its worktree still there
    epic.add(11, state="CLOSED", state_reason="NOT_PLANNED")
    epic.add(12, blocked_by=[10, 16])  # running, whatever it waits for
    epic.branch(12)
    epic.add(13, blocked_by=[10, 12])
    epic.add(14, blocked_by=[11])
    epic.add(15, labels=["kind:feature"])
    epic.add(16, labels=LANE, blocked_by=[10])
    epic.add(17, blocked_by=[90])
    epic.github.hidden = {90}
    fake_claude.agents([{"sessionId": "0c28-own", "name": "the epic of the greetings", "cwd": "/elsewhere", "pid": 1}])
    lead(tmp_path, monkeypatch)
    epic.github.add(99, title="not of the epic", labels=LANE)

    out = epic()
    assert (out["issue"], out["title"], out["documents"]) == (EPIC, "The epic", SAMPLE_NAMES.epic_dir(EPIC))
    assert out["address"] == "the epic of the greetings"
    found = {task["number"]: task["status"] for task in out["tasks"]}
    assert found == {
        10: "done",
        11: "dropped",
        12: "running",
        13: "blocked",
        14: "blocked",
        15: "unready",
        16: "ready",
        17: "blocked",
    }
    assert list(found) == [10, 11, 12, 13, 14, 15, 16, 17]  # the epic's own order
    tasks = {task["number"]: task for task in out["tasks"]}
    assert (tasks[13]["open_blockers"], tasks[13]["abandoned_blockers"]) == ([12], [])
    assert (tasks[14]["open_blockers"], tasks[14]["abandoned_blockers"]) == ([], [11])
    assert (tasks[15]["lane"], tasks[16]["lane"]) == (None, "feature-product")
    # Only its blocked status shows a blocker that nobody can see: it is said.
    [warning] = out["warnings"]
    assert warning.startswith("#17 ")
    # What does not apply is null, or an empty list.
    not_there = {"branch": None, "worktree": None, "phase": None, "story": None, "pr": None}
    assert {key: tasks[16][key] for key in (*not_there, "changed", "sessions")} == {
        **not_there,
        "changed": [],
        "sessions": [],
    }


def test_an_open_blocker_of_another_repository_blocks_a_task(epic: State) -> None:
    epic.github.add(901, repo="acme/library")
    epic.github.add(900, repo="acme/library", state="CLOSED", state_reason="NOT_PLANNED")
    epic.add(10, blocked_by=[901, 11])
    epic.add(11, blocked_by=[900])
    task = epic.task(10)
    assert (task["status"], task["open_blockers"]) == ("blocked", [11, "acme/library#901"])
    assert (task["abandoned_blockers"], epic.task(11)["status"]) == ([], "ready")


@pytest.mark.usefixtures("task_10")
def test_a_merged_task_is_done_before_github_closes_its_issue(epic: State) -> None:
    """Else it would be started again, and what waits for it would not start."""
    epic.add(10)
    epic.worktree(10)
    epic.add(11, blocked_by=[10])
    epic.pull_request(10, "CLOSED", at=8)
    assert epic.statuses() == {10: "running", 11: "blocked"}
    epic.pull_request(10, "MERGED")
    assert epic.statuses() == {10: "done", 11: "ready"}
    assert epic.task(10)["pr"] == {"number": 9, "url": f"{PR_URL}9", "state": "MERGED"}
    # Reopened, it is work to do again, and its next pull request is the one that counts.
    epic.github.issues[10].state_reason = "REOPENED"
    assert epic.statuses() == {10: "running", 11: "blocked"}
    epic.pull_request(10, "OPEN", at=12)
    assert epic.task(10)["pr"]["number"] == 12


@pytest.mark.usefixtures("task_10")
def test_a_running_task_says_what_it_changed_and_where_it_is(epic: State, fake_claude: FakeClaude) -> None:
    epic.add(10)
    work = epic.worktree(10)
    git = epic.sample.git
    write_files(work, {"committed.py": "1\n", ".claude/settings.local.json": '{"agent": "sph-implement-task"}'})
    git("add", "-A", cwd=work)
    git("commit", "-q", "-m", "work", cwd=work)
    git("mv", "README.md", "READ.md", cwd=work)
    write_files(work, {"new/not tracked.py": "1\n", "ignored.log": "", "src/sample/__init__.py": "edited\n"})
    # The base moves: what it brings is no change of the task.
    write_files(epic.sample.main, {"elsewhere.py": "1\n"})
    git("add", "-A")
    git("commit", "-q", "-m", "elsewhere")
    git("push", "-q")
    task = epic.task(10)
    assert task["changed"] == [
        "READ.md",
        "README.md",
        "committed.py",
        "new/not tracked.py",
        "src/sample/__init__.py",
    ]
    assert (task["branch"], task["worktree"]) == (SAMPLE_NAMES.branch(10), str(work))
    assert (task["phase"], task["story"], task["status"]) == ("implement-task", False, "running")
    write_files(work, {SAMPLE_NAMES.story_path(10): "# The story\n", ".claude/settings.local.json": "not json"})
    task = epic.task(10)
    assert (task["phase"], task["story"]) == (None, True)
    assert SAMPLE_NAMES.story_path(10) in task["changed"]


@pytest.mark.usefixtures("task_10")
def test_the_last_message_of_a_session(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A question that never reached the one who leads is found there, and since when nothing happened; the form of the
    conversation is Claude Code's: what cannot be read is ``null``."""
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    epic.add(10)
    entry = {"sessionId": "0c28-own", "cwd": str(epic.worktree(10)), "name": "a", "status": "idle", "pid": 4242}
    fake_claude.agents([entry])
    assert epic.task(10)["sessions"][0]["last"] is None

    def event(at: str, role: str, *content: dict[str, str]) -> str:
        return json.dumps({"timestamp": at, "message": {"role": role, "content": list(content)}})

    # A phase stopped at its very first command has said nothing: since when is known all the same.
    mute = [event("2026-12-20T09:59:00Z", "user"), event("2026-12-20T09:59:30Z", "assistant", {"type": "tool_use"})]
    write_files(tmp_path / "claude", {"projects/any-name/0c28-own.jsonl": "\n".join(mute)})
    assert epic.task(10)["sessions"][0]["last"] == {"at": "2026-12-20T09:59:30Z", "text": None}
    said = [
        event("2026-12-20T10:00:00Z", "assistant", {"type": "text", "text": "I start."}),
        event("2026-12-20T10:01:00Z", "assistant", {"type": "text", "text": "[phase: question]"}, {"type": "tool_use"}),
        "cut in the mid",
        event("2026-12-20T10:02:00Z", "user", {"type": "tool_result"}),
        json.dumps({"type": "a line of another kind"}),
    ]
    write_files(tmp_path / "claude", {"projects/any-name/0c28-own.jsonl": "\n".join(said)})
    assert epic.task(10)["sessions"][0]["last"] == {"at": "2026-12-20T10:02:00Z", "text": "[phase: question]"}


def test_the_sessions_of_a_task(epic: State, fake_claude: FakeClaude) -> None:
    """Those open in its worktree or below, and those left where it was; a name that only starts the same is another
    task's. A listing that cannot be read is never "none"."""
    epic.add(1)
    epic.add(10, state="CLOSED")
    (epic.worktree(1) / "docs").mkdir(exist_ok=True)
    places = epic.sample.worktrees

    def entry(number: int, where: str, **more: object) -> dict[str, object]:
        full = f"{number}-{where}-session"
        return {"sessionId": full, "name": "a name", "cwd": str(places / where), "status": "idle", "pid": 1, **more}

    fake_claude.agents([entry(1, "SMP_1/docs", id="aaaa1111"), entry(2, "SMP_10"), entry(3, "SMP_100")])
    out = epic()
    assert [task["sessions"] for task in out["tasks"]] == [
        [{"kind": "session", "id": "aaaa1111", "session_id": "1-SMP_1/docs-session", "name": "a name",
          "status": "idle", "last": None, "set_aside": False, "resume": None, "current": False}],
        [{"kind": "session", "id": None, "session_id": "2-SMP_10-session", "name": "a name", "status": "idle",
          "last": None, "set_aside": False, "resume": None, "current": False}],
    ]  # fmt: skip
    # Run outside a session: the phases would have nobody to ask, and it is said.
    assert out["address"] is None
    [warning] = out["warnings"]
    assert "session" in warning
    fake_claude.agents("not json")
    out = epic()
    assert [task["sessions"] for task in out["tasks"]] == [None, None]
    [warning] = out["warnings"]
    assert "sessions" in warning


@pytest.mark.parametrize("full", ["a-full", None], ids=["", "its full id not recorded"])
@pytest.mark.usefixtures("task_10")
def test_a_recorded_session_listed_with_no_process_is_stopped(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, full: str | None
) -> None:
    """Claude Code still lists a session that waits once it stopped its process: it is told once, stopped, with the
    command that resumes it. One that the record does not hold is a warning: it may wait on a question."""
    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    write_files(tmp_path / "claude", {"projects/p/a-full.jsonl": "{}\n"})
    epic.add(10)
    work = epic.worktree(10)
    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id=full, title="SMP_10 sph-plan a")
    sessions.save(sessions.record_path(epic.sample.main, 10), record)
    fake_claude.agents([
        {"id": "aaaa1111", "sessionId": "a-full", "name": "SMP_10 sph-plan a", "cwd": str(work), "state": "blocked"},
        {"id": "bbbb2222", "sessionId": "b-full", "name": "by hand", "cwd": str(work), "state": "blocked"},
    ])  # fmt: skip
    [entry] = epic.task(10)["sessions"]
    [named] = [line for line in epic()["warnings"] if "stopped" in line]
    assert named.startswith("#10") and '"by hand"' in named and "claude rm bbbb2222" in named
    assert (entry["id"], entry["status"]) == ("aaaa1111", "stopped")
    assert entry["resume"].endswith("--launch --led --resume aaaa1111")


def test_a_stopped_session_of_its_name_leaves_no_address(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A phase sends its questions by that name: they could reach the other one."""
    lead(tmp_path, monkeypatch)
    own = {"sessionId": "0c28-own", "name": "the epic of the greetings", "cwd": "/elsewhere", "pid": 4242}
    fake_claude.agents([own, {"id": "ab12", "sessionId": "x", "name": own["name"], "cwd": "/", "state": "blocked"}])
    out = epic()
    assert out["address"] is None
    [warning] = out["warnings"]
    assert "the epic of the greetings" in warning


def test_free_follows_the_setting(epic: State) -> None:
    for number in (10, 11):
        epic.add(number)
        epic.branch(number)
    epic.add(12, state="CLOSED")
    out = epic()
    assert (out["at_once"], out["stronger_model"], out["phases"], out["free"]) == (3, False, "sessions", 1)
    assert out["models"] == ["haiku", "sonnet", "opus", "fable"]
    write_settings(
        epic.sample.main,
        {"epic_tasks_at_once": 1, "epic_stronger_model": True, "epic_phases": "processes"},
        "settings.local.json",
    )
    out = epic()
    assert (out["at_once"], out["stronger_model"], out["phases"], out["free"]) == (1, True, "processes", 0)


@pytest.mark.usefixtures("task_10")
def test_the_account_is_the_modes_and_each_process_has_its_own(epic: State, fake_claude: FakeClaude) -> None:
    """A phase keeps its account when the mode changes. Files that cannot be read: the subscription and a warning for
    the mode, no account for the process."""
    import api_mode  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    fake_claude.agents([])
    repo = api_mode.Repository(epic.sample.main)
    epic.add(10)
    epic.worktree(10)
    record = sessions.empty()
    sessions.add_run(record, phase="create-plan", session_id="run-1", pid=None, started=None, model=None,
                     permission_mode="auto")  # fmt: skip
    sessions.save(sessions.record_path(epic.sample.main, 10), record)
    api_mode.put_run(repo, "run-1", task=10, phase="create-plan", account="credits", epic=EPIC)

    def accounts() -> tuple[str, str | None]:
        out = epic()
        return out["account"], out["tasks"][0]["sessions"][0]["account"]

    assert accounts() == ("subscription", "credits")
    write_settings(epic.sample.main, {"reviewer_api_key_helper": "print-the-key"}, "settings.local.json")
    api_mode.set_mode(repo, "credits")
    assert accounts() == ("credits", "credits")
    for path in (repo.mode_file, repo.runs_file):
        path.write_text("not json", encoding="utf-8")
    assert accounts() == ("subscription", None)
    assert str(repo.mode_file) in " ".join(epic()["warnings"])


@pytest.mark.usefixtures("task_10")
def test_the_runs_of_a_task(epic: State, fake_claude: FakeClaude) -> None:
    """A phase run as a process is an entry of its own, beside the sessions: working, ended, or taken over. Claude Code
    also lists a ``claude -p`` that works among its sessions: that one is the process, not a session opened by hand."""
    import subprocess as sp

    from launchers import sessions  # type: ignore[import-not-found]

    epic.add(10)
    work = epic.worktree(10)
    fake_claude.agents([
        {"id": "aaaa1111", "sessionId": "run-3", "name": "a name", "cwd": str(work), "status": "idle", "pid": 1},
        {"id": None, "sessionId": "run-2", "name": "smp-10-70", "cwd": str(work), "status": "busy", "pid": 2},
    ])  # fmt: skip
    alive = sp.Popen(["sleep", "30"])
    try:
        record = sessions.empty()
        for phase, session_id, pid in (("create-plan", "run-1", None), ("implement-task", "run-2", alive.pid)):
            sessions.add_run(record, phase=phase, session_id=session_id, pid=pid, started=None, model=None,
                             permission_mode="auto")  # fmt: skip
        sessions.runs(record)[1]["started"] = sessions.process_started(alive.pid)
        sessions.add_run(record, phase="implement-task", session_id="run-3", pid=None, started=None, model=None,
                         permission_mode="auto")  # fmt: skip
        sessions.runs(record)[2]["taken_over"] = "run-3"
        sessions.save(sessions.record_path(epic.sample.main, 10), record)
        task = epic.task(10)
    finally:
        alive.kill()
        alive.wait()
    process = {
        "kind": "process", "id": None, "name": None, "account": "subscription", "last": None, "set_aside": False,
        "resume": None, "current": False,
    }  # fmt: skip
    assert task["sessions"] == [
        {
            "kind": "session",
            "id": "aaaa1111",
            "session_id": "run-3",
            "name": "a name",
            "status": "idle",
            "last": None,
            "set_aside": False,
            "resume": None,
            "current": False,
        },
        {**process, "session_id": "run-1", "status": "ended"},
        {**process, "session_id": "run-2", "status": "working"},
        {**process, "session_id": "run-3", "status": "taken over"},
    ]


@pytest.mark.usefixtures("task_10")
def test_each_phase_says_what_resuming_it_needs(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every recorded session and run, open or not, current or set aside. A stopped one whose conversation is kept has
    the command that resumes it when it is the latest current one of its phase, or set aside; an older current one,
    left behind on purpose, has none. One set aside that is open is marked so, and a listed run is a process only."""

    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    epic.add(10)
    work = epic.worktree(10)
    kept = ["old-plan", "new-plan", "aside-plan", "run-ended", "run-aside"]
    write_files(tmp_path / "claude", {f"projects/p/{sid}.jsonl": "{}\n" for sid in kept})
    record = sessions.empty()
    for sid, full in (("oldd0000", "old-plan"), ("neww0000", "new-plan")):
        sessions.add_session(record, phase="create-plan", id=sid, session_id=full, title=f"SMP_10 sph-plan {sid}")
    record["earlier_sessions"] = [
        {"phase": "create-plan", "id": "asid0000", "session_id": "aside-plan", "title": "SMP_10 sph-plan aside"},
        {"phase": "implement-task", "id": "open0000", "session_id": "open-full", "title": "SMP_10 sph-implem o"},
    ]
    for sid in ("run-aside", "run-listed", "run-ended"):
        if sid == "run-ended":  # the runs before it, an earlier setup's
            sessions.set_aside_runs(record)
        sessions.add_run(record, phase="implement-task", session_id=sid, pid=None, started=None, model=None,
                         permission_mode="auto")  # fmt: skip
    sessions.save(sessions.record_path(epic.sample.main, 10), record)
    fake_claude.agents([
        {"id": "open0000", "sessionId": "open-full", "name": "SMP_10 sph-implem o", "cwd": str(work), "status": "idle",
         "pid": 1},
        {"id": None, "sessionId": "run-listed", "name": "smp-10", "cwd": str(work), "status": "busy", "pid": 2},
    ])  # fmt: skip
    found = {(entry["kind"], entry["session_id"]): entry for entry in epic.task(10)["sessions"]}
    assert list(found) == [
        ("session", "open-full"),
        ("session", "old-plan"),
        ("session", "new-plan"),
        ("session", "aside-plan"),
        ("process", "run-ended"),
        ("process", "run-aside"),
        ("process", "run-listed"),
    ]
    assert found["process", "run-listed"]["set_aside"] is True
    assert (found["session", "open-full"]["set_aside"], found["session", "open-full"]["resume"]) == (True, None)
    assert found["session", "old-plan"]["resume"] is None and found["session", "old-plan"]["status"] == "stopped"
    assert found["session", "new-plan"]["resume"] == (
        f"SPHarness/sph SPHarness/scripts/next_step.py --next-cmd create-plan --work-dir {work} --issue 10 "
        "--launch --led --resume neww0000"
    )
    assert found["session", "aside-plan"]["set_aside"] is True
    assert found["session", "aside-plan"]["resume"].endswith(" --launch --led --resume asid0000")
    assert found["process", "run-ended"]["resume"] == (
        f"SPHarness/sph SPHarness/scripts/run_phase.py --work-dir {work} --issue 10 --resume run-ended"
    )
    assert found["process", "run-aside"]["set_aside"] is True and found["process", "run-aside"]["resume"]
    # No conversation kept: nothing to resume.
    assert found["process", "run-listed"]["resume"] is None


def test_the_document_that_waits(epic: State) -> None:
    branch = SAMPLE_NAMES.epic_docs_branch(EPIC)
    assert epic()["waiting"] is None
    ledger, page = ({"path": f"{SAMPLE_NAMES.epic_dir(EPIC)}/{name}"} for name in ("ledger.json", "README.md"))
    pr = {"number": 8, "url": f"{PR_URL}8", "state": "OPEN", "headRefOid": "a" * 40, "files": [ledger]}
    epic.github.prs[branch] = [pr]
    assert epic()["waiting"] == {"url": f"{PR_URL}8", "head": "a" * 40, "ledger_only": True}
    pr["files"] = [page, ledger]
    assert epic()["waiting"]["ledger_only"] is False
    epic.github.refuse = {f"prs:{branch}"}
    assert epic()["waiting"] == "unknown"


def test_an_issue_that_is_no_epic(epic: State) -> None:
    epic.github.add(5, labels=LANE)
    assert epic("--issue", "5", code=1)["error"]


TASK_PRS = f"prs:{SAMPLE_NAMES.branch(10)}"


@pytest.mark.parametrize(
    "unread", ["epic", "ls-remote", TASK_PRS, "nothing:epic", f"nothing:{TASK_PRS}", "base", "arguments"]
)
def test_what_cannot_be_read_is_never_taken_for_a_state(epic: State, unread: str) -> None:
    """A running task would look ready, or a merged one running. ``gh`` that prints nothing and succeeds, which it is not
    known to do, is no answer either."""
    epic.add(10)
    if unread == "arguments":
        out = epic("--issue", "x", code=2)
    elif unread == "base":
        epic.worktree(10)
        epic.sample.git("update-ref", "-d", f"refs/remotes/origin/{SAMPLE_BASE}")
        out = epic(code=2)
    elif unread.startswith("nothing:"):
        epic.github.silent = {unread.removeprefix("nothing:")}
        out = epic(code=2)
        assert "cannot be read" in out["detail"] or "unparseable" in out["detail"]
    else:
        epic.github.refuse = {unread}
        out = epic(code=2)
    assert set(out) == {"error", "detail"} and out["detail"]


def test_a_bad_setting_stops_it(epic: State, capsys: pytest.CaptureFixture[str]) -> None:
    import epic_state  # type: ignore[import-not-found]

    path = write_settings(epic.sample.main, {"epic_tasks_at_once": 0}, "settings.local.json")
    with pytest.raises(SystemExit) as stopped:
        epic_state.main(["--issue", str(EPIC)])
    out = json.loads(capsys.readouterr().out)
    assert (stopped.value.code, out["error"]) == (2, "bad project settings")
    assert str(path) in out["detail"]


def _push_ledger(epic: State, *entries: dict[str, Any]) -> None:
    import epic_ledger  # type: ignore[import-not-found]

    ledger = {"version": 1, "epic": EPIC, "entries": list(entries)}
    write_files(epic.sample.main, {f"{SAMPLE_NAMES.epic_dir(EPIC)}/{epic_ledger.LEDGER}": json.dumps(ledger)})
    epic.sample.git("add", "-A")
    epic.sample.git("commit", "-q", "-m", "the ledger")
    epic.sample.git("push", "-q", "origin", f"HEAD:{SAMPLE_BASE}")


def test_the_ledger_counts_what_waits(epic: State) -> None:
    empty = {
        "for_user": {"questions": 0, "in_discussion": 0, "todos": 0},
        "for_orchestrator": {"questions": 0, "reports": 0, "todos": 0, "unsent": 0, "to_explain": 0},
        "orders": 0,
        "notice": {"count": 0, "by_task": []},
    }
    assert epic()["ledger"] == empty
    entries = [
        {
            "id": "Q-1",
            "kind": "question",
            "received": "2026-01-01T00:00:00Z",
            "tasks": [10],
            "phase": "create-plan",
            "blocks": None,
            "state": "for-user",
            "sent": None,
        },
        {"id": "O-1", "kind": "order", "received": "2026-01-01T00:00:00Z", "tasks": [], "state": "in-force"},
        {"id": "R-1", "kind": "report", "received": "2026-01-01T00:00:00Z", "tasks": [10], "phase": "create-plan",
         "text": "Done.", "message": "m", "state": "open", "done": None},
    ]  # fmt: skip
    _push_ledger(epic, *entries)
    out = epic()["ledger"]
    assert (out["for_user"]["questions"], out["for_orchestrator"]["reports"], out["orders"]) == (1, 1, 1)
    assert out["for_orchestrator"]["to_explain"] == 1
    assert out["notice"] == {"count": 1, "by_task": [{"task": 10, "phase": "create-plan", "count": 1}]}


def test_a_ledger_that_cannot_be_read_is_null_and_said(
    epic: State, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(epic.sample.main, {f"{SAMPLE_NAMES.epic_dir(EPIC)}/ledger.json": "<<<<<<< ours\n"})
    epic.sample.git("add", "-A")
    epic.sample.git("commit", "-q", "-m", "a broken ledger")
    epic.sample.git("push", "-q", "origin", f"HEAD:{SAMPLE_BASE}")
    lead(tmp_path, monkeypatch)
    out = epic()
    assert out["ledger"] is None
    assert any(warning.startswith("the ledger could not be read") for warning in out["warnings"])
    assert out["context"] == {"tokens": 2, "limit": 400000}  # it owes the ledger nothing


def test_what_the_ledger_leaves_open_for_tasks_that_are_over_is_said(epic: State) -> None:
    """An order in force and an open to-do; those that name no task once every one is over. Nothing is closed."""

    def order(entry_id: str, *tasks: int, state: str = "in-force") -> dict[str, Any]:
        return {"id": entry_id, "kind": "order", "received": "2026-01-01T00:00:00Z", "tasks": list(tasks),
                "words": "w", "state": state, "lifted": None}  # fmt: skip

    def todo(entry_id: str, *tasks: int, state: str = "open") -> dict[str, Any]:
        return {"id": entry_id, "kind": "todo", "received": "2026-01-01T00:00:00Z", "tasks": list(tasks),
                "for": "orchestrator", "text": "t", "state": state, "done": None}  # fmt: skip

    def left() -> set[str]:
        return {each for line in epic()["warnings"] for each in re.findall(r"\b[OT]-\d+", line)}

    epic.add(10, state="CLOSED")
    epic.add(11, state="CLOSED", state_reason="NOT_PLANNED")
    epic.add(12)
    epic.add(13, state="CLOSED")
    epic.worktree(13)  # closed, its finish not over
    _push_ledger(
        epic,
        *(order("O-1", 10, 11), order("O-2"), order("O-3", 10, 12), order("O-4", 10, state="lifted"), order("O-5", 13)),
        *(todo("T-1", 11), todo("T-2"), todo("T-3", 12), todo("T-4", 10, state="done"), todo("T-5", EPIC)),
    )
    assert left() == {"O-1", "T-1"}
    epic.github.issues[12].state = "CLOSED"
    assert left() == {"O-1", "O-3", "T-1", "T-3"}
    epic.sample.git("worktree", "remove", "--force", str(epic.sample.worktrees / SAMPLE_NAMES.branch(13)))
    assert left() == {"O-1", "O-2", "O-3", "O-5", "T-1", "T-2", "T-3", "T-5"}


def test_the_documents_pull_request_is_read_once(epic: State) -> None:
    """``waiting`` and the ledger's read take it from the same answer of GitHub."""
    branch = SAMPLE_NAMES.epic_docs_branch(EPIC)
    epic()
    assert sum(branch in call for call in epic.github.select("pr_list")) == 1


@pytest.mark.usefixtures("task_10")
def test_only_the_current_phase_is_offered_its_resume(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worktree is pinned to the implementation: the plan session, stopped after its phase ended, is shown with no
    resume, so that nobody wakes a phase that is over."""
    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    epic.add(10)
    work = epic.worktree(10)
    write_files(work, {".claude/settings.local.json": '{"agent": "sph-implement-task"}'})
    write_files(tmp_path / "claude", {f"projects/p/{sid}.jsonl": "{}\n" for sid in ("plan-full", "impl-full")})
    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="plan0000", session_id="plan-full", title="SMP_10 sph-plan")
    sessions.add_session(record, phase="implement-task", id="impl0000", session_id="impl-full", title="SMP_10 sph-im")
    sessions.save(sessions.record_path(epic.sample.main, 10), record)
    fake_claude.agents([])
    resume = {entry["id"]: entry["resume"] for entry in epic.task(10)["sessions"]}
    assert resume["plan0000"] is None
    assert resume["impl0000"] and resume["impl0000"].endswith("--resume impl0000")
    # Set aside by a rebuilt worktree, the same: only the pinned phase's is offered.
    record["earlier_sessions"], record["sessions"] = record["sessions"], []
    sessions.save(sessions.record_path(epic.sample.main, 10), record)
    resume = {entry["id"]: entry["resume"] for entry in epic.task(10)["sessions"]}
    assert resume["plan0000"] is None
    assert resume["impl0000"] and resume["impl0000"].endswith("--resume impl0000")


@pytest.mark.usefixtures("task_10")
def test_the_current_session_of_a_task_is_the_latest_of_its_phase(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One at most, a session or a run, open or not: never one of an earlier phase, opened by hand, set aside, or a run
    that was taken over. With both of the phase, the one at work, else the one that spoke last."""
    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    epic.add(10)
    work = epic.worktree(10)
    path = sessions.record_path(epic.sample.main, 10)

    def current() -> list[str]:
        return [entry["session_id"] for entry in epic.task(10)["sessions"] if entry["current"]]

    def pin(agent: str) -> None:
        write_files(work, {".claude/settings.local.json": json.dumps({"agent": agent})})

    def spoke(session: str, at: str) -> None:
        event = {"timestamp": at, "message": {"role": "assistant", "content": [{"type": "text", "text": "a"}]}}
        write_files(tmp_path / "claude", {f"projects/p/{session}.jsonl": json.dumps(event)})

    def run(session: str) -> None:
        sessions.add_run(record, phase="implement-task", session_id=session, pid=None, started=None, model=None,
                         permission_mode="auto")  # fmt: skip

    record = sessions.empty()
    for phase, full in (("create-plan", "plan"), ("implement-task", "old"), ("implement-task", "new")):
        sessions.add_session(record, phase=phase, id=f"{full}-id", session_id=full, title=f"SMP_10 {full}")
    record["earlier_sessions"] = [{**record["sessions"][2], "id": "aside-id", "session_id": "aside"}]
    sessions.save(path, record)
    here = {"cwd": str(work), "status": "idle", "pid": 1}
    listed = [{"id": f"{full}-id", "sessionId": full, "name": full, **here} for full in ("plan", "new", "by-hand")]
    fake_claude.agents(listed)
    pin("sph-implement-task")
    assert current() == ["new"]
    fake_claude.agents(listed[:1])
    assert current() == ["new"]  # stopped
    pin("sph-create-plan")
    assert current() == ["plan"]
    pin("sph-implement-task")
    run("run-1")
    sessions.save(path, record)
    spoke("new", "2026-12-20T10:00:00Z")
    spoke("run-1", "2026-12-20T11:00:00Z")
    assert current() == ["run-1"]
    spoke("new", "2026-12-20T12:00:00Z")
    assert current() == ["new"]
    spoke("run-1", "2026-12-20T13:00:00Z")
    fake_claude.agents(listed)
    assert current() == ["new"]  # open
    sessions.runs(record)[0]["taken_over"] = "run-1"
    sessions.save(path, record)
    fake_claude.agents([])
    assert current() == ["new"]


def test_a_task_led_alone_has_the_state_of_an_epics(epic: State) -> None:
    """For the watch: the command still refuses it."""
    import epic_state  # type: ignore[import-not-found]

    epic.github.add(5, title="Alone", labels=LANE)
    epic.worktree(5)
    out = epic_state.state(5, SAMPLE_NAMES, epic.sample.main, alone=True)
    [task] = out["tasks"]
    assert (task["number"], task["title"], task["status"]) == (5, "Alone", "running")
    assert (out["documents"], out["waiting"], out["ledger"]) == (None, None, None)
    assert not any("ledger" in warning for warning in out["warnings"])
    assert epic("--issue", "5", code=1)["error"] == "not an epic"
    epic.add(10)
    whole = epic_state.state(EPIC, SAMPLE_NAMES, epic.sample.main, alone=True)
    assert [task["number"] for task in whole["tasks"]] == [10] and whole["ledger"] is not None


@pytest.mark.usefixtures("task_10")
def test_a_brief_state_reads_nothing_that_is_long(epic: State, monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither the documents, their ledger and their pull request, nor what each task changed."""
    import epic_docs  # type: ignore[import-not-found]
    import epic_state  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    epic.add(10)
    epic.worktree(10)
    whole = epic()
    monkeypatch.setattr(epic_docs, "waiting", None)
    for name in ("_ledger", "_changed", "_base"):
        monkeypatch.setattr(epic_state, name, None)
    brief = epic_state.state(EPIC, task_names.require_names(), epic.sample.main, brief=True)
    assert whole["ledger"] is not None and brief["ledger"] is brief["waiting"] is None
    assert brief["tasks"] == [{**task, "changed": []} for task in whole["tasks"]]


def test_the_size_of_the_conversation_of_the_one_who_leads(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In each form, beside its limit. What cannot be read is ``null`` and said, and changes nothing else; outside a
    session there is nothing to read, and a state read by a script does not read it."""
    import epic_state  # type: ignore[import-not-found]

    epic.add(10)
    # In no session of Claude Code: nothing more is said than the address that is missing.
    outside = epic()
    assert outside["context"] is None and len(outside["warnings"]) == 1

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "0c28-own")
    fake_claude.agents([{"sessionId": "0c28-own", "name": "the epic", "cwd": "/elsewhere", "pid": 1}])
    unread = epic()
    assert unread["context"] is None
    [warning] = unread["warnings"]
    assert "conversation" in warning

    lead(tmp_path, monkeypatch, cached=411000)
    whole = epic()
    assert whole == {**unread, "context": {"tokens": 411002, "limit": 400000}, "warnings": []}
    assert epic.short()["context"] == epic("--issue", str(EPIC), "--task", "10")["context"] == whole["context"]
    write_settings(epic.sample.main, {"epic_context_limit": False}, "settings.local.json")
    assert epic()["context"] == {"tokens": 411002, "limit": None}
    assert epic_state.state(EPIC, SAMPLE_NAMES, epic.sample.main, brief=True)["context"] is None
    epic.github.add(5, title="Alone", labels=LANE)
    assert epic_state.state(5, SAMPLE_NAMES, epic.sample.main, alone=True)["context"] is None


@pytest.mark.usefixtures("task_10")
def test_a_cleared_session_is_read_in_the_conversation_it_goes_on_in(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The listing may still give the one before, and only the archive guard knows the new one."""
    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    epic.add(10)
    work = epic.worktree(10)
    write_files(work, {".claude/settings.local.json": json.dumps({"agent": "sph-implement-task"})})
    path = sessions.record_path(epic.sample.main, 10)
    record = sessions.empty()
    sessions.add_session(record, phase="implement-task", id="aaaa1111", session_id="before", title="SMP_10")
    sessions.save(path, record)
    sessions.write_cleared_session(path.parent, "aaaa1111", "after")
    said = {"timestamp": "2026-12-20T10:00:00Z", "message": {"role": "assistant", "content": []}}
    write_files(tmp_path / "claude", {"projects/p/after.jsonl": json.dumps(said)})
    fake_claude.agents([{"id": "aaaa1111", "sessionId": "before", "name": "a", "cwd": str(work), "pid": 1}])
    [session] = epic.task(10)["sessions"]
    assert (session["current"], session["session_id"]) == (True, "after")
    assert session["last"]["at"] == "2026-12-20T10:00:00Z"


# --------------------------------------------------------------------------- #
# The short form, and the tasks asked for
# --------------------------------------------------------------------------- #


def test_the_short_form_is_what_each_step_reads(
    epic: State, fake_claude: FakeClaude, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    epic.add(10, state="CLOSED")
    epic.add(11, state="CLOSED", state_reason="NOT_PLANNED")
    epic.add(12, state="CLOSED")
    epic.worktree(12)  # its finish may still ask whether the work left there can go
    epic.add(13, state="CLOSED")
    epic.add(14)
    work = epic.worktree(14)
    epic.pull_request(14, "OPEN")
    epic.add(15)
    epic.branch(15)
    epic.add(16, blocked_by=[14, 11])
    epic.add(17)
    write_files(work, {".claude/settings.local.json": '{"agent": "sph-implement-task"}'})
    record = sessions.empty()
    for phase, full in (("create-plan", "plan"), ("implement-task", "old"), ("implement-task", "impl")):
        sessions.add_session(record, phase=phase, id=f"{full}-id", session_id=full, title=f"SMP_14 {full}")
    sessions.save(sessions.record_path(epic.sample.main, 14), record)
    text = "[phase: question] " + "x" * 200
    event = {"timestamp": "2026-12-20T10:00:00Z", "message": {"role": "assistant", "content": [
        {"type": "text", "text": text}]}}  # fmt: skip
    write_files(
        tmp_path / "claude", {f"projects/p/{full}.jsonl": json.dumps(event) + "\n" for full in ("plan", "old", "impl")}
    )
    where = str(epic.sample.worktrees / SAMPLE_NAMES.branch(13))
    fake_claude.agents(
        [{"id": "cccc3333", "sessionId": "c", "name": "finish", "cwd": where, "status": "idle", "pid": 1}]
    )

    whole, out = epic(), epic.short()
    assert {key: value for key, value in out.items() if key not in ("tasks", "finished")} == {
        key: value for key, value in whole.items() if key != "tasks"
    }
    assert out["finished"] == {"done": 3, "dropped": 1}
    resume = next(each["resume"] for each in epic.task(14)["sessions"] if each["id"] == "impl-id")
    assert resume
    assert out["tasks"] == [
        {"number": 12, "title": "Task 12", "status": "done"},
        {"number": 13, "title": "Task 13", "status": "done", "sessions": [
            {"kind": "session", "status": "idle", "last": None, "id": "cccc3333", "session_id": "c", "name": "finish"}]},
        {"number": 14, "title": "Task 14", "status": "running", "phase": "implement-task",
         "pr": {"number": 9, "url": f"{PR_URL}9", "state": "OPEN"}, "worktree": str(work), "sessions": [
            {"kind": "session", "status": "stopped", "last": {"at": "2026-12-20T10:00:00Z", "text": f"{text[:200]}…"},
             "id": "impl-id", "session_id": "impl", "name": "SMP_14 impl", "current": True, "resume": resume}]},
        {"number": 15, "title": "Task 15", "status": "running", "worktree": None},
        {"number": 16, "title": "Task 16", "status": "blocked", "open_blockers": [14], "abandoned_blockers": [11]},
        {"number": 17, "title": "Task 17", "status": "ready"},
    ]  # fmt: skip


def test_the_short_form_of_sessions_that_cannot_be_read(epic: State, fake_claude: FakeClaude) -> None:
    """Never "none" for a task that is shown; a finished one is not shown for it: the warnings say it."""
    epic.add(10)
    epic.add(11, state="CLOSED")
    fake_claude.agents("not json")
    out = epic.short()
    assert out["tasks"] == [{"number": 10, "title": "Task 10", "status": "ready", "sessions": None}]
    assert out["warnings"]


def test_the_tasks_asked_for_are_whole(epic: State) -> None:
    for number in (10, 11, 12):
        epic.add(number, state="CLOSED" if number == 11 else "OPEN")
    whole = epic()
    asked = epic("--issue", str(EPIC), "--task", "12", "--task", "11")
    assert asked == {**whole, "tasks": whole["tasks"][1:]}
    refused = epic("--issue", str(EPIC), "--task", "10", "--task", "99", "--task", "98", code=1)
    assert refused["error"] == "not a task of the epic"
    assert "#98" in refused["detail"] and "#99" in refused["detail"] and "#10" not in refused["detail"]
    assert epic("--issue", str(EPIC), "--task", "10", "--full", code=2)["error"] == "bad arguments"


def test_the_pull_requests_of_the_tasks_are_read_at_once(epic: State) -> None:
    """In one request, whatever their number, and in none for an epic with no task yet, as a creation cut short leaves
    it: GitHub refuses an empty selection. One from a fork, where anyone may give a branch this name, does not count."""
    assert epic.short()["tasks"] == []
    assert epic.github.select("prs") == []
    for number in (10, 11, 12):
        epic.add(number)
    epic.pull_request(10, "MERGED")
    epic.github.prs[SAMPLE_NAMES.branch(11)] = [
        {"number": 7, "url": f"{PR_URL}7", "state": "MERGED", "isCrossRepository": True}
    ]
    assert epic.statuses() == {10: "done", 11: "ready", 12: "ready"}
    assert len(epic.github.select("prs")) == 1
    documents = SAMPLE_NAMES.epic_docs_branch(EPIC)
    assert all(documents in call for call in epic.github.select("pr_list"))
