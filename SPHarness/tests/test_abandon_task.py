"""Behaviour of ``SPHarness/scripts/abandon_task.py``.

On the throwaway repository and the fake GitHub of the finish's tests (``test_finish_task.py``): a bare origin, a main
checkout on its base, the worktree of issue 42 on its branch, whose pull request is open.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_BASE
from SPHarness.tests.conftest import FakeClaude, is_archived, write_conversation, write_settings
from SPHarness.tests.test_finish_task import (
    BRANCH,
    IMPLEM,
    ISSUE,
    KEYS,
    PLAN,
    PR,
    Env,
    _fork_pr,
    _harness,
    _in_own_session,
    _on_the_merge,
    _record_sessions,
    assert_cleaned,
    local_branch,
    make_env,
    make_world,
)

KEEP, CLOSE, STOP = "abandon, and leave the issue open", "abandon, and close the issue as not planned", "stop"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return _abandoning(make_env(make_world(tmp_path, monkeypatch), monkeypatch), monkeypatch)


@pytest.fixture
def sub_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return _abandoning(make_env(make_world(tmp_path, monkeypatch, submodule=True), monkeypatch), monkeypatch)


def _abandoning(env: Env, monkeypatch: pytest.MonkeyPatch) -> Env:
    """The run starts in the worktree, whose own script it is (``make_env``), as in a task."""
    import abandon_task  # type: ignore[import-not-found]

    monkeypatch.chdir(env.world.work)
    env.module = abandon_task
    env.gh.only = {*env.gh.only, "pr close"}
    return env


def abandon(env: Env, capsys: pytest.CaptureFixture[str], *flags: str, cwd: Path | None = None) -> dict[str, Any]:
    """A run, typed in the worktree while it is there, else in the main checkout. It never merges."""
    os.chdir(cwd or (env.world.work if env.world.work.is_dir() else env.world.main))
    rc = env.module.main(list(flags))
    out = json.loads(capsys.readouterr().out)
    assert set(out) == KEYS, out
    assert rc == {"done": 0, "blocked": 1, "error": 2, "question": 3}[out["status"]]
    assert env.gh.asked("pr", "merge") == []
    return out


def yes(
    env: Env, capsys: pytest.CaptureFixture[str], out: dict[str, Any], answer: str = KEEP, cwd: Path | None = None
) -> dict[str, Any]:
    """The run of the command that the question ``out`` gives for ``answer``."""
    [command] = [each["run"] for each in out["answers"] if each["answer"] == answer]
    words = shlex.split(command)
    assert words[0] == "python" and words[1].endswith("SPHarness/scripts/abandon_task.py")
    return abandon(env, capsys, *words[2:], cwd=cwd)


def assert_in_place(env: Env) -> None:
    """Nothing was closed nor removed."""
    assert env.gh.asked("pr", "close") == env.gh.asked("issue", "close") == []
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads() and local_branch(env)


def _process(env: Env, session: str, *entries: dict[str, Any]) -> subprocess.Popen[bytes]:
    """A phase of the task that works as a process, in the task's record with the sessions ``entries``."""
    from launchers import sessions  # type: ignore[import-not-found]

    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
    record = {"short_name": "a b", "sessions": list(entries)}
    started = sessions.process_started(process.pid)
    sessions.add_run(
        record, phase="implement-task", session_id=session, pid=process.pid, started=started, model=None,
        permission_mode="auto",
    )  # fmt: skip
    path = sessions.record_path(env.world.main, ISSUE)
    assert path is not None and sessions.save(path, record)
    return process


# --------------------------------------------------------------------------- #
# A task whose pull request is open
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("answer", [KEEP, CLOSE])
def test_a_task_is_abandoned_on_one_yes(env: Env, capsys, answer: str) -> None:
    record = _record_sessions(env, PLAN, IMPLEM)
    conversation = write_conversation(env.world.work, "aaaa1111-full")
    asked = abandon(env, capsys)
    assert (asked["status"], asked["pr"]) == ("question", PR)
    assert [each["answer"].partition(":")[0] for each in asked["answers"]] == [KEEP, CLOSE, STOP]
    assert asked["answers"][-1]["run"] is None
    assert f"PR #{PR} is closed" in asked["message"] and "SMP_42 sph-implem a b" in asked["message"]
    assert_in_place(env)
    assert env.removed == [] and record.exists()

    out = yes(env, capsys, asked, answer)
    assert out["status"] == "done", out
    assert env.pr["state"] == "CLOSED"
    assert_cleaned(env)
    assert env.removed == ["aaaa1111", "bbbb2222"] and not record.exists()
    assert is_archived(conversation)
    assert f"Worktree removed: {env.world.work}" in out["message"].splitlines()
    closed = answer == CLOSE
    assert (env.issue.state, env.issue.state_reason) == (("CLOSED", "NOT_PLANNED") if closed else ("OPEN", None))


def test_the_session_of_the_run_closes_last(env: Env, capsys, monkeypatch) -> None:
    _in_own_session(env, monkeypatch)
    out = yes(env, capsys, abandon(env, capsys))
    assert env.removed == ["aaaa1111"]
    assert out["close_session"] == "claude rm bbbb2222"


@pytest.mark.parametrize(
    ("flags", "closed", "answers"),
    [
        (["--keep-issue"], False, [KEEP, STOP]),
        (["--close-issue"], False, [CLOSE, STOP]),
        ([], True, ["abandon the task", STOP]),
    ],
    ids=["keep", "close", "already closed"],
)
def test_what_is_known_of_the_issue_leaves_one_yes(env: Env, capsys, flags, closed: bool, answers: list[str]) -> None:
    if closed:
        env.gh.close(ISSUE)
    asked = abandon(env, capsys, *flags)
    assert [each["answer"].partition(":")[0] for each in asked["answers"]] == answers
    assert yes(env, capsys, asked, answers[0])["status"] == "done"
    assert len(env.gh.asked("issue", "close")) == (flags == ["--close-issue"])
    assert_cleaned(env)


def test_a_strangers_pull_request_is_left_alone(env: Env, capsys) -> None:
    stranger = _fork_pr("stranger")
    env.gh.prs[BRANCH].insert(0, stranger)
    assert yes(env, capsys, abandon(env, capsys))["status"] == "done"
    assert (stranger["state"], env.pr["state"]) == ("OPEN", "CLOSED")


# --------------------------------------------------------------------------- #
# What the question names
# --------------------------------------------------------------------------- #


def test_the_question_names_what_nothing_keeps(env: Env, capsys) -> None:
    """With no pull request, a commit that is pushed is lost with its branch too."""
    env.gh.prs.clear()
    theirs = env.world.push_from_elsewhere(BRANCH, "elsewhere.txt")
    many = [f"here-{number}.txt" for number in range(12)]
    for name in many:
        env.world.commit(name)
    (env.world.work / "new").mkdir()
    (env.world.work / "new" / "notes.txt").write_text("not committed\n")
    asked = abandon(env, capsys)
    assert asked["status"] == "question"
    for name in ("new/notes.txt", *many, "elsewhere.txt", "feature.txt"):
        assert name in asked["message"], name
    assert env.world.branch_head() == theirs
    assert yes(env, capsys, asked)["status"] == "done"
    assert_cleaned(env)


@pytest.mark.parametrize("state", ["OPEN", "CLOSED"])
def test_what_a_pull_request_holds_is_not_lost(env: Env, capsys, state: str) -> None:
    env.pr.update(headRefOid=env.world.branch_head(), state=state)
    asked = abandon(env, capsys)
    assert "No commit of the branch is lost" in asked["message"] and "feature.txt" not in asked["message"]


@pytest.mark.parametrize("work", ["commit", "file"])
def test_the_question_names_the_work_inside_the_submodule(sub_env: Env, capsys, work: str) -> None:
    """Made there, and never recorded by the project: only the submodule of the worktree holds it."""
    inside = sub_env.world.work / "SPHarness"
    if work == "commit":
        commit = _harness(sub_env).commit_inside(sub_env.world.work)
        named = commit[:10]
    else:
        (inside / "new.py").write_text("mine\n")
        named = "new.py"
    asked = abandon(sub_env, capsys)
    assert named in asked["message"], asked["message"]
    # Another one, after the question.
    if work == "commit":
        sub_env.world.git("commit", "-q", "--amend", "-m", "amended", cwd=inside)
    else:
        (inside / "later.py").write_text("mine\n")
    again = yes(sub_env, capsys, asked)
    assert again["status"] == "question" and ("amended" if work == "commit" else "later.py") in again["message"]
    assert_in_place(sub_env)
    assert yes(sub_env, capsys, again)["status"] == "done"
    assert_cleaned(sub_env)


# --------------------------------------------------------------------------- #
# What changed since the question
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("change", ["file", "commit", "pushed", "issue"])
def test_what_appears_after_the_question_is_asked_again(env: Env, capsys, change: str) -> None:
    """The phases are stopped by then, and nothing else is touched. One pushed to the pull request is kept by it, and is
    asked all the same: nobody saw it."""
    _record_sessions(env, PLAN)
    asked = abandon(env, capsys)
    if change == "file":
        (env.world.work / "late.txt").write_text("not committed\n")
    elif change == "commit":
        env.world.commit("late.txt")
    elif change == "pushed":
        env.world.push_from_elsewhere(BRANCH, "late.txt")
    else:
        env.gh.close(ISSUE)
    out = yes(env, capsys, asked)
    assert out["status"] == "question"
    assert "The phases of the task are stopped" in out["message"]
    assert env.removed == ["aaaa1111"] and env.pr["state"] == "OPEN"
    assert_in_place(env)
    if change in ("file", "commit"):
        assert "late.txt" in out["message"]
    assert yes(env, capsys, out, out["answers"][0]["answer"])["status"] == "done"
    assert_cleaned(env)


def test_a_phase_stopped_for_nothing_can_be_resumed(env: Env, capsys) -> None:
    """The user stops at the second question: the record still names the session and its conversation."""
    from launchers import sessions  # type: ignore[import-not-found]

    record = _record_sessions(env, PLAN)
    assert sessions.write_cleared_session(record.parent, PLAN["id"], "after-the-clear")
    asked = abandon(env, capsys)
    (env.world.work / "late.txt").write_text("not committed\n")
    assert yes(env, capsys, asked)["status"] == "question"
    [kept] = sessions.earlier_sessions(sessions.load(record))
    assert (kept["id"], kept["session_id"]) == (PLAN["id"], "after-the-clear")


@pytest.mark.parametrize("work", ["file", "commit"])
def test_an_agreed_abandon_asks_only_about_commits(env: Env, capsys, work: str) -> None:
    """Its caller's card has said that the files are lost."""
    (env.world.work / "notes.txt").write_text("not committed\n")
    if work == "commit":
        env.world.commit("here-only.txt")
    out = abandon(env, capsys, "--agreed", "--keep-issue")
    if work == "commit":
        assert out["status"] == "question" and "here-only.txt" in out["message"]
        assert_in_place(env)
        out = yes(env, capsys, out)
    assert out["status"] == "done"
    assert_cleaned(env)


# --------------------------------------------------------------------------- #
# From the main checkout, and the phases
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("worktree", [True, False])
def test_a_task_is_abandoned_by_its_number_from_the_main_checkout(env: Env, capsys, worktree: bool) -> None:
    main = env.world.main
    if not worktree:
        env.world.git("worktree", "remove", "--force", str(env.world.work))
        env.world.git("branch", "-q", "-D", BRANCH)
    asked = abandon(env, capsys, "--issue", str(ISSUE), cwd=main)
    assert asked["status"] == "question"
    assert (str(env.world.work) in asked["message"]) is worktree
    out = yes(env, capsys, asked, CLOSE, cwd=main)
    assert out["status"] == "done", out
    assert ("Worktree removed" in out["message"]) is worktree
    assert env.pr["state"] == "CLOSED" and env.issue.state_reason == "NOT_PLANNED"
    assert_cleaned(env)


def test_a_phase_at_work_is_named_then_stopped(env: Env, capsys, fake_claude: FakeClaude) -> None:
    """A process, a session of the record and one started by hand in the worktree."""
    by_hand = {"id": "dddd4444", "kind": "background", "name": "SMP_42 sph-plan by hand", "pid": 1}
    recorded = {"id": PLAN["id"], "kind": "background", "name": PLAN["title"], "pid": 2}
    fake_claude.agents([{**entry, "cwd": str(env.world.work)} for entry in (by_hand, recorded)])
    process = _process(env, "5e21-run", PLAN)
    try:
        asked = abandon(env, capsys)
        for name in ("SMP_42 sph-plan by hand", PLAN["title"], "the phase implement-task, run as a process"):
            assert f"{name} (works now)" in asked["message"], asked["message"]
        assert process.poll() is None and env.removed == []
        assert yes(env, capsys, asked)["status"] == "done"
        assert process.wait(timeout=10) != 0
    finally:
        process.kill()
    assert set(env.removed) >= {"aaaa1111", "dddd4444"}
    assert_cleaned(env)


def test_a_run_that_was_opened_again_is_a_session_to_stop(env: Env, capsys, fake_claude: FakeClaude) -> None:
    """Its process has ended, and the user resumed its conversation by hand in the worktree."""
    _process(env, "5e21-run").kill()
    entry = {"id": "eeee5555", "sessionId": "5e21-run", "kind": "background", "name": "by hand", "pid": 1}
    fake_claude.agents([{**entry, "cwd": str(env.world.work)}])
    asked = abandon(env, capsys)
    assert "by hand (works now)" in asked["message"]
    assert yes(env, capsys, asked)["status"] == "done"
    assert "eeee5555" in env.removed


def test_the_phase_that_runs_it_is_not_stopped(env: Env, capsys, monkeypatch) -> None:
    """A diagnosis run as a process abandons its own task."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "5e21-run")
    process = _process(env, "5e21-run")
    try:
        asked = abandon(env, capsys)
        assert "works now" not in asked["message"]
        assert yes(env, capsys, asked)["status"] == "done"
        assert process.poll() is None
    finally:
        process.kill()
    assert_cleaned(env)


def test_a_session_that_cannot_be_stopped_ends_the_run(env: Env, capsys) -> None:
    """It would write in a removed worktree."""
    _record_sessions(env, PLAN)
    asked = abandon(env, capsys)
    env.rm_errors[PLAN["id"]] = "it does not answer"
    out = yes(env, capsys, asked)
    assert out["status"] == "error" and f"claude rm {PLAN['id']}" in out["message"]
    assert_in_place(env)


# --------------------------------------------------------------------------- #
# What it refuses
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("flags", [(), ("--agreed", "--close-issue")], ids=["asking", "agreed"])
def test_the_merged_pull_request_of_the_task_is_the_finishs(env: Env, capsys, flags: tuple[str, ...]) -> None:
    env.gh.merge(PR)
    env.gh.close(ISSUE)
    out = abandon(env, capsys, *flags)
    assert (out["status"], out["pr"]) == ("blocked", PR) and "/sph-finish-task" in out["message"]
    assert_in_place(env)


@pytest.mark.parametrize("state", ["OPEN", "CLOSED"])
def test_a_pull_request_later_than_the_merged_one_is_the_tasks(env: Env, capsys, state: str) -> None:
    """The branch went on after its merge. Once the abandon has closed the later one, a new run still ends it."""
    env.gh.merge(PR)
    env.world.commit("later.txt")
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)
    later = env.gh.add_pr(BRANCH, PR + 1, baseRefName=SAMPLE_BASE, headRefOid=env.world.branch_head(), state=state)
    asked = abandon(env, capsys)
    assert (asked["status"], asked["pr"]) == ("question", PR + 1)
    # The user decides on what is true: a part of the work is merged, and stays so.
    assert f"PR #{PR} of this branch is merged into {SAMPLE_BASE}" in asked["message"]
    out = yes(env, capsys, asked)
    assert out["status"] == "done"
    assert not [text for text in (asked["message"], out["message"]) if "othing of it" in text]
    assert (later["state"], env.pr["state"]) == ("CLOSED", "MERGED")
    assert_cleaned(env)


@pytest.mark.parametrize("head", ["the merged one's", "the merge"])
def test_a_later_pull_request_that_adds_nothing_is_not_the_tasks(env: Env, capsys, head: str) -> None:
    """Opened by mistake once the task was delivered, then closed: the finish cleans up after the merged one."""
    merged = env.world.branch_head()
    env.gh.merge(PR)
    base = env.world.git("rev-parse", f"refs/heads/{SAMPLE_BASE}", cwd=env.world.origin)
    commit = merged if head == "the merged one's" else base
    env.gh.add_pr(BRANCH, PR + 1, baseRefName="other", headRefOid=commit, state="CLOSED")
    out = abandon(env, capsys)
    assert (out["status"], out["pr"]) == ("blocked", PR), out["message"]
    assert_in_place(env)


def test_a_merged_pull_request_that_nothing_attributes_is_named(tmp_path: Path, monkeypatch, capsys) -> None:
    """GitHub leaves the issue open after a merge into a branch that is not the default one."""
    world = make_world(tmp_path, monkeypatch, base="integration", settings={"base_branch": "integration"})
    env = _abandoning(make_env(world, monkeypatch), monkeypatch)
    _on_the_merge(env)
    asked = abandon(env, capsys)
    assert asked["status"] == "question" and f"PR #{PR} of this branch is merged into integration" in asked["message"]
    assert "othing of it" not in asked["message"]
    assert yes(env, capsys, asked)["status"] == "done"
    assert_cleaned(env)


@pytest.mark.parametrize(
    ("flags", "said"),
    [
        ((), "--issue <N>"),
        (("--issue", "77"), "nothing to abandon"),
        (("--issue", "43"), "not on the task branch"),
    ],
    ids=["main checkout with no number", "nothing there", "another branch"],
)
def test_what_is_no_task_to_abandon_is_refused(env: Env, capsys, flags: tuple[str, ...], said: str) -> None:
    other = env.world.work.with_name("SMP_43")
    env.world.git("worktree", "add", "-q", "-b", "scratch", str(other), f"origin/{SAMPLE_BASE}")
    env.gh.add(77)
    out = abandon(env, capsys, *flags, cwd=env.world.main)
    assert out["status"] == "error" and said in out["message"]
    assert other.is_dir()
    assert_in_place(env)


@pytest.mark.parametrize("unread", ["pr list", "issue view", "git", "record"])
def test_what_cannot_be_read_changes_nothing(env: Env, capsys, unread: str) -> None:
    """It is never taken for nothing to lose, nor for no phase at work."""
    if unread == "git":
        env.runner.fail_git = ("ls-remote",)
    elif unread == "record":
        _record_sessions(env, PLAN).write_text("{truncated", encoding="utf-8")
    else:
        env.gh.refuse = {unread}
    out = abandon(env, capsys, "--agreed", "--close-issue")
    assert out["status"] == "error" and "Nothing was changed" in out["message"]
    assert env.removed == []
    assert_in_place(env)


@pytest.mark.parametrize(
    "flags",
    [("--agreed",), ("--issue", "42", "--work-dir", "x"), ("--yes", "abc", "--agreed", "--keep-issue"), ("--merge",)],
)
def test_bad_arguments_are_an_error_object(env: Env, capsys, flags: tuple[str, ...]) -> None:
    out = abandon(env, capsys, *flags)
    assert out["status"] == "error" and "bad arguments" in out["message"]
    assert env.gh.calls == []


@pytest.mark.real_task_names
@pytest.mark.parametrize("flags", [(), ("--issue", "42")])
def test_bad_settings_stop_it_before_anything(tmp_path: Path, monkeypatch, capsys, flags: tuple[str, ...]) -> None:
    env = _abandoning(make_env(make_world(tmp_path, monkeypatch), monkeypatch), monkeypatch)
    path = write_settings(env.world.main, "not json")
    assert env.module.main(list(flags)) == 2
    out = json.loads(capsys.readouterr().out)
    assert set(out) == KEYS | {"error", "detail"}
    assert (out["status"], out["error"]) == ("error", "bad project settings") and out["detail"].startswith(str(path))
    assert env.gh.calls == [] and env.world.work.is_dir()


# --------------------------------------------------------------------------- #
# A step that fails, and the run after it
# --------------------------------------------------------------------------- #


def test_a_worktree_that_cannot_be_removed_is_removed_by_the_next_run(env: Env, capsys, monkeypatch) -> None:
    import cleanup_worktree  # type: ignore[import-not-found]

    remove = cleanup_worktree.remove_worktree
    monkeypatch.setattr(cleanup_worktree, "remove_worktree", lambda work_dir: "a file is locked")
    out = yes(env, capsys, abandon(env, capsys), CLOSE)
    assert out["status"] == "error" and "a file is locked" in out["message"]
    for said in (f"PR #{PR} closed", "closed as not planned", f"Remote branch {BRANCH} deleted"):
        assert said in out["message"], said
    assert f"/sph-abandon-task {ISSUE}" in out["message"]
    assert env.world.work.is_dir() and local_branch(env)

    monkeypatch.setattr(cleanup_worktree, "remove_worktree", remove)
    asked = abandon(env, capsys, "--issue", str(ISSUE), cwd=env.world.main)
    assert yes(env, capsys, asked, "abandon the task", cwd=env.world.main)["status"] == "done"
    assert_cleaned(env)


def test_a_directory_that_cannot_be_deleted_is_left_to_the_user_and_named(env: Env, capsys) -> None:
    """Git and the fallback deleted what they could, the proof that it was the task's worktree included."""
    stuck = env.world.work / "stuck"
    stuck.mkdir()
    (stuck / "output.txt").write_text("x")
    stuck.chmod(0o555)
    try:
        assert yes(env, capsys, abandon(env, capsys))["status"] == "error"
        main = env.world.main
        asked = abandon(env, capsys, "--issue", str(ISSUE), cwd=main)
        assert asked["status"] == "question" and f"The directory {env.world.work}" in asked["message"]
        out = yes(env, capsys, asked, cwd=main)
        assert out["status"] == "done" and not local_branch(env)
        [warning] = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
        assert str(env.world.work) in warning and stuck.is_dir()
    finally:
        stuck.chmod(0o755)


@pytest.mark.parametrize("locked", [False, True])
@pytest.mark.parametrize("there", [False, True])
def test_a_worktree_locked_or_out_of_reach_gives_its_branch_back(env: Env, capsys, locked: bool, there: bool) -> None:
    """On a disk that is not mounted, say: its files cannot be read, and the question says it."""
    if locked:
        env.world.git("worktree", "lock", str(env.world.work))
    if not there:
        env.world.work.rename(env.world.root / "unmounted")
    asked = abandon(env, capsys, "--issue", str(ISSUE), cwd=env.world.main)
    assert ("which is not there" in asked["message"]) is not there
    out = yes(env, capsys, asked, cwd=env.world.main)
    assert out["status"] == "done" and "Warning:" not in out["message"], out
    assert_cleaned(env)


@pytest.mark.parametrize("restarted", [False, True])
def test_a_run_cut_after_the_removal_is_ended_by_the_next(env: Env, capsys, monkeypatch, restarted: bool) -> None:
    """The issue is closed as not planned by then: a merged pull request of earlier work is not taken for the task's."""
    if restarted:
        _on_the_merge(env)
        env.world.commit("again.txt")

    def cut(*_args: Any) -> None:
        raise RuntimeError("cut")

    with monkeypatch.context() as patched:
        patched.setattr(env.module, "_delete_local_branch", cut)
        assert yes(env, capsys, abandon(env, capsys), CLOSE)["status"] == "error"
    assert not env.world.work.exists() and local_branch(env)
    asked = abandon(env, capsys, "--issue", str(ISSUE))
    assert asked["status"] == "question", asked
    assert yes(env, capsys, asked, "abandon the task")["status"] == "done"
    assert_cleaned(env)


def test_what_git_left_of_a_worktree_is_removed(env: Env, capsys) -> None:
    """Git dropped the worktree and could not delete all of its directory: its files cannot be listed any more."""
    env.world.git("worktree", "remove", "--force", str(env.world.work))
    env.world.work.mkdir()
    gone = env.world.main / ".git" / "worktrees" / env.world.work.name
    (env.world.work / ".git").write_text(f"gitdir: {gone}\n")
    asked = abandon(env, capsys, "--issue", str(ISSUE), cwd=env.world.main)
    assert asked["status"] == "question" and "cannot say whether it holds uncommitted files" in asked["message"]
    assert yes(env, capsys, asked, cwd=env.world.main)["status"] == "done"
    assert_cleaned(env)


@pytest.mark.parametrize("refused", ["issue", "local branch"])
def test_what_is_not_worth_a_stop_is_a_warning(env: Env, capsys, refused: str) -> None:
    asked = abandon(env, capsys)
    if refused == "issue":
        env.gh.refuse = {"issue close"}
    else:
        env.runner.fail_git = ("branch", "-D")
    out = yes(env, capsys, asked, CLOSE)
    assert out["status"] == "done" and not env.world.work.exists()
    [warning] = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
    assert ("gh issue close 42" if refused == "issue" else f"git branch -D {BRANCH}") in warning
    assert out["close_session"] is None


def test_a_pull_request_that_cannot_be_closed_stops_the_run(env: Env, capsys) -> None:
    asked = abandon(env, capsys)
    env.gh.refuse = {"pr close"}
    out = yes(env, capsys, asked, CLOSE)
    assert out["status"] == "error" and f"#{PR}" in out["message"]
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads() and env.issue.state == "OPEN"
