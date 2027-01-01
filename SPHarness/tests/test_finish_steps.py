"""The steps of ``SPHarness/scripts/finish_task.py`` that need no repository of their own, called directly: what each one
does, and the lines that it adds to the report.

- What it says of the project's own submodules is told on what their readers give (``other_submodules.py``): here these
  functions are replaced, and ``SPHarness/tests/test_other_submodules.py`` proves them on a real repository.
- The task is on plain directories, on the fake GitHub; its sessions are recorded beside the sample that the tests share,
  which nothing writes in.

The whole command, on a real repository, is in ``SPHarness/tests/test_finish_task.py``.
"""

from __future__ import annotations

import shlex
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_PRODUCT,
    SAMPLE_SETTINGS,
    SAMPLE_TESTS,
    write_files,
)
from SPHarness.tests.conftest import (
    FakeClaude,
    Sample,
    harness_missing,
    is_archived,
    write_conversation,
    write_harness_python,
    write_notice,
    write_settings,
)

ISSUE = 42
BRANCH = SAMPLE_NAMES.branch(ISSUE)
PLAN = {"phase": "create-plan", "id": "aaaa1111", "session_id": "aaaa1111-full", "title": "SMP_42 sph-plan a b"}
IMPLEM = {"phase": "implement-task", "id": "bbbb2222", "session_id": "bbbb2222-full", "title": "SMP_42 sph-implem a b"}
PR = {"number": 7, "url": "https://github.com/acme/sample/pull/7", "base": SAMPLE_BASE, "state": "OPEN", "merge": None}


@dataclass
class Step:
    """A task on plain directories, and what a step that is called on it does: ``done``, the lines of the report."""

    module: Any
    task: Any
    gh: FakeGitHub
    done: list[str] = field(default_factory=list)
    # ``claude rm`` is faked: the ids it was given, and its answer per id (``None`` = removed).
    removed: list[str] = field(default_factory=list)
    rm_errors: dict[str, str] = field(default_factory=dict)

    @property
    def warnings(self) -> list[str]:
        return [line for line in self.done if line.startswith("Warning:")]

    def with_harness(self, name: str, body: str = "") -> None:
        """The main checkout has the script ``name`` of the harness, and its interpreter."""
        write_files(self.task.main_dir, {f"SPHarness/scripts/{name}": body})
        write_harness_python(self.task.main_dir)


@pytest.fixture
def step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Step:
    import finish_task  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    main = tmp_path / "repo"
    work = tmp_path / "repo-worktrees" / BRANCH
    for each in (main, work):
        each.mkdir(parents=True)
    github, real = FakeGitHub(), subprocess.run
    task = finish_task.Task(work_dir=work, main_dir=main, branch=BRANCH, issue=ISSUE, setting=SAMPLE_BASE)
    made = Step(finish_task, task, github)

    def run(cmd: list[str], **given: Any) -> Any:
        given.setdefault("capture_output", True)
        return github(cmd, **given) if cmd[0] == "gh" else real(cmd, text=True, **given)

    def remove_session(session: str, timeout: int = 0) -> str | None:
        made.removed.append(session)
        return made.rm_errors.get(session)

    monkeypatch.setattr(utils, "run", run)
    monkeypatch.setattr(finish_task, "run", run)
    monkeypatch.setattr(finish_task.claude_cli, "remove_session", remove_session)
    return made


# --------------------------------------------------------------------------- #
# The main checkout after the merge
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ('print("a first line")\nprint("the last one")\nprint()\n', ["the last one"]),
        # A project with no ``after_merge``: ``verify.py`` prints nothing, and the finish reports nothing.
        ("", []),
    ],
    ids=["it speaks", "it is silent"],
)
def test_the_last_line_of_the_after_merge_step_is_reported(step: Step, body: str, said: list[str]) -> None:
    step.with_harness("verify.py", body)
    step.module._after_merge(step.task, step.done)
    assert step.done == said


def test_a_failed_after_merge_step_is_a_warning_that_names_the_command(step: Step) -> None:
    """It can be pasted, whatever the worktree's path holds."""
    step.with_harness("verify.py", "print('the seed did not start')\nraise SystemExit(1)\n")
    task = replace(step.task, work_dir=step.task.work_dir.with_name("a b"))
    step.module._after_merge(task, step.done)
    [warning] = step.warnings
    assert f"SPHarness/sph SPHarness/scripts/verify.py --after-merge '{task.work_dir}'" in warning
    assert "the seed did not start" in warning


def test_a_failed_render_is_a_warning(step: Step) -> None:
    step.with_harness("render_agents.py", "raise SystemExit('error: no model policy row')\n")
    step.module._render_main(step.task, step.done)
    [warning] = step.warnings
    assert "the agents could not be rendered on main (error: no model policy row)" in warning


def test_without_the_harness_environment_each_step_is_a_warning(step: Step) -> None:
    """The render and the after-merge step are skipped, each with the message."""
    write_files(step.task.main_dir, {"SPHarness/scripts/render_agents.py": "", "SPHarness/scripts/verify.py": ""})
    step.module._render_main(step.task, step.done)
    step.module._after_merge(step.task, step.done)
    assert len(step.done) == len(step.warnings) == 2
    assert all(harness_missing(step.task.main_dir) in line for line in step.done)


@pytest.mark.real_paths
@pytest.mark.parametrize(
    ("paths", "files", "shipped"),
    [
        # The product's tests and docs ship in no release; its code does.
        (None, [f"{SAMPLE_TESTS}/test_load.py", "docs/product/glossary.md", f"{SAMPLE_PRODUCT}/core/load.py"], True),
        (None, ["SPHarness/scripts/x.py", "SPHarness/docs/rules.md"], False),
        # GitHub gives the list of files page by page.
        (None, [*(f"SPHarness/scripts/{n}.py" for n in range(100)), f"{SAMPLE_PRODUCT}/core/load.py"], True),
        # The harness's own repository ships the harness.
        ({"shipped": ["SPHarness/"]}, ["SPHarness/docs/rules.md"], True),
    ],
    ids=["product code", "factory alone", "on the second page", "the harness shipped"],
)
def test_a_release_ships_what_the_main_checkouts_setting_says(
    step: Step, paths: dict[str, list[str]] | None, files: list[str], shipped: bool
) -> None:
    write_settings(step.task.main_dir, {**SAMPLE_SETTINGS, **({"paths": paths} if paths else {})})
    write_settings(step.task.work_dir, {**SAMPLE_SETTINGS, "paths": {"factory": ["src/", "SPHarness/"]}})
    step.gh.add_pr(BRANCH, 7, files=[{"path": path} for path in files])
    assert step.module._touches_shipped(step.task, PR, step.done) is shipped
    assert step.done == []


@pytest.mark.real_paths
def test_paths_that_cannot_be_used_suggest_no_release(step: Step) -> None:
    """The merge is done by then: a warning says why."""
    settings = {key: value for key, value in SAMPLE_SETTINGS.items() if key != "paths"}
    path = write_settings(step.task.main_dir, settings)
    step.gh.add_pr(BRANCH, 7, files=[{"path": f"{SAMPLE_PRODUCT}/a.py"}])
    assert step.module._touches_shipped(step.task, PR, step.done) is False
    [warning] = step.warnings
    assert f"{path}: paths is missing" in warning


def test_the_protected_branches_are_never_deleted(step: Step) -> None:
    """``main``, ``master`` (always), the setting's base and the PR's base."""
    for branch, setting, pr_base in (
        ("main", SAMPLE_BASE, None),
        ("master", SAMPLE_BASE, None),
        (SAMPLE_BASE, SAMPLE_BASE, None),
        ("beta-test", "beta-test", None),
        ("integration", SAMPLE_BASE, "integration"),
    ):
        step.task.branch, step.task.setting = branch, setting
        with pytest.raises(step.module.Stop) as exc:
            step.module._delete_remote_branch(step.task, "", [], pr_base)
        assert "protected" in exc.value.message


# --------------------------------------------------------------------------- #
# The issue: its base label, and its closing
# --------------------------------------------------------------------------- #


def _labelled(step: Step, *bases: str, state: str = "OPEN") -> Any:
    """The task's issue, with the labels of ``bases``, which the repository has."""
    issue = step.gh.add(
        ISSUE, labels=["kind:feature", "target:factory", *(f"base:{base}" for base in bases)], state=state
    )
    step.gh.labels = [*issue.labels]
    return issue


def test_an_issue_that_says_the_base_is_not_edited(step: Step) -> None:
    _labelled(step, SAMPLE_BASE)
    step.module._record_base(step.task, PR, step.done)
    assert step.gh.asked("issue", "edit") == step.gh.asked("label") == step.gh.asked("issue", "close") == []
    assert step.done == []


def test_an_issue_already_closed_is_not_closed_again(step: Step) -> None:
    """The default branch is not read for it."""
    _labelled(step, "integration", state="CLOSED")
    step.module._record_base(step.task, {**PR, "base": "integration"}, step.done)
    assert step.gh.asked("issue", "close") == step.gh.asked("repo", "view") == []


def test_another_default_branch_closes_a_merge_into_the_setting_base(step: Step) -> None:
    """The default branch is read from GitHub, not taken for the setting."""
    issue = _labelled(step, SAMPLE_BASE)
    step.gh.default_branch = "develop"
    step.module._record_base(step.task, PR, step.done)
    assert issue.state == "CLOSED" and step.done == ["Issue #42 closed: merged into trunk."]


@pytest.mark.parametrize(
    ("refused", "command"),
    [
        ("issue view", "gh issue edit 42 --add-label base:integration"),
        ("label list", "gh label create base:integration"),
        ("repo view", "gh issue close 42 --comment"),
        ("issue close", "gh issue close 42 --comment"),
    ],
)
def test_a_failed_label_or_close_is_a_warning(step: Step, refused: str, command: str) -> None:
    """It names the command to run by hand, and stops nothing."""
    _labelled(step, *([] if refused == "label list" else ["integration"]))
    step.gh.refuse = {refused}
    step.module._record_base(step.task, {**PR, "base": "integration"}, step.done)
    assert any(command in line for line in step.warnings), step.done


def test_a_base_with_a_problem_skips_the_label_and_the_close(step: Step) -> None:
    """A PR merged by hand into a task branch."""
    _labelled(step)
    step.module._record_base(step.task, {**PR, "base": "SMP_12"}, step.done)
    assert step.gh.calls == [] and len(step.warnings) == 1 and "SMP_12" in step.warnings[0]


# --------------------------------------------------------------------------- #
# The sessions of the task, and their conversations
# --------------------------------------------------------------------------- #


@pytest.fixture
def listed(step: Step, still_sample: Sample, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Step:
    """The task's main checkout is a repository, by which its records are found; they are in the test's directory."""
    monkeypatch.setenv("SPH_SESSIONS_DIR", str(tmp_path / "sph-sessions"))
    step.task.main_dir, step.task.work_dir = still_sample.main, still_sample.worktrees / BRANCH
    return step


def _record(step: Step, *entries: dict[str, Any]) -> Path:
    from launchers import sessions  # type: ignore[import-not-found]

    path = sessions.record_path(step.task.main_dir, ISSUE)
    assert path is not None and sessions.save(path, {"short_name": "a b", "sessions": list(entries)})
    return Path(path)


def test_every_session_of_the_task_is_removed_and_named(listed: Step) -> None:
    """The record is deleted afterwards, with the files of its runs."""
    from launchers import sessions  # type: ignore[import-not-found]

    record = _record(listed, PLAN, IMPLEM)
    runs = sessions.runs_dir(record)
    write_files(runs, {"run-1.jsonl": "{}\n"})  # the events of a phase run as a process
    path, own = listed.module._remove_sessions(listed.task, listed.done)
    assert (path, own) == (record, None) and sorted(listed.removed) == ["aaaa1111", "bbbb2222"]
    # In the order of the record.
    assert listed.done == ["Session removed: SMP_42 sph-plan a b.", "Session removed: SMP_42 sph-implem a b."]
    listed.module._delete_record(path, listed.done)
    assert not record.exists() and not runs.exists() and len(listed.done) == 2


def test_the_sessions_are_removed_in_parallel(listed: Step, monkeypatch: pytest.MonkeyPatch) -> None:
    """So a slow ``claude rm`` does not add up per session."""
    _record(listed, PLAN, IMPLEM)
    barrier = threading.Barrier(2, timeout=5)

    def remove_session(session: str, timeout: int = 0) -> str | None:
        barrier.wait()  # raises BrokenBarrierError when the calls run one after another
        return None

    monkeypatch.setattr(listed.module.claude_cli, "remove_session", remove_session)
    listed.module._remove_sessions(listed.task, listed.done)
    assert len(listed.done) == 2


def test_a_failed_removal_is_a_warning(listed: Step) -> None:
    _record(listed, PLAN, IMPLEM)
    listed.rm_errors["aaaa1111"] = "claude was not found"
    listed.module._remove_sessions(listed.task, listed.done)
    assert listed.done == [
        "Warning: the session SMP_42 sph-plan a b could not be removed (claude was not found); "
        "remove it with claude rm aaaa1111.",
        "Session removed: SMP_42 sph-implem a b.",
    ]


def test_a_record_that_cannot_be_deleted_is_a_warning(step: Step, tmp_path: Path) -> None:
    record = tmp_path / "SMP_42.json"
    record.mkdir()
    step.module._delete_record(record, step.done)
    assert step.warnings and f"the session record {record} could not be deleted" in step.warnings[0]


def test_an_unusable_record_is_kept_with_a_warning(listed: Step) -> None:
    """It is the only list of the task's sessions: the warning says how to find them."""
    record = _record(listed, PLAN)
    record.write_text("{truncated", encoding="utf-8")
    assert listed.module._remove_sessions(listed.task, listed.done) == (None, None)
    assert listed.removed == [] and record.read_text(encoding="utf-8") == "{truncated"
    [warning] = listed.warnings
    assert str(record) in warning and "claude agents" in warning and "claude rm <id>" in warning


@pytest.mark.parametrize(
    "variables",
    [
        {"CLAUDE_CODE_SESSION_ID": "bbbb2222-full"},
        # Its id changed with /clear.
        {
            "CLAUDE_CODE_SESSION_ID": "8106c72e-de71-482b-b6ff-f23244229314",
            "CLAUDE_JOB_DIR": "/Users/x/.claude/jobs/bbbb2222",
        },
    ],
    ids=["as recorded", "cleared"],
)
def test_the_session_of_the_run_is_kept_and_every_guard_state_goes(
    listed: Step, monkeypatch: pytest.MonkeyPatch, variables: dict[str, str]
) -> None:
    from launchers import sessions  # type: ignore[import-not-found]

    record = _record(listed, PLAN, IMPLEM)
    for entry in (PLAN, IMPLEM):
        sessions.write_guard_state(record.parent, entry["id"], "connected")
        assert sessions.write_cleared_session(record.parent, entry["id"], f"{entry['id']}-cleared")
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    assert listed.module._remove_sessions(listed.task, listed.done) == (record, "bbbb2222")
    assert listed.removed == ["aaaa1111"]
    assert list((record.parent / "guard").iterdir()) == []


def test_a_session_added_meanwhile_stays_in_the_record(listed: Step, monkeypatch: pytest.MonkeyPatch) -> None:
    """The record is trimmed under its lock from its current content, not from the copy read first."""
    from launchers import sessions  # type: ignore[import-not-found]

    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbb2222-full")
    record = _record(listed, PLAN, IMPLEM)

    def remove_and_hand_off(session: str, timeout: int = 0) -> str | None:
        with sessions.locked(record):
            current = sessions.load(record)
            current["sessions"].append({**IMPLEM, "id": "dddd4444", "session_id": "dddd4444-full"})
            sessions.save(record, current)
        return None

    monkeypatch.setattr(listed.module.claude_cli, "remove_session", remove_and_hand_off)
    listed.module._remove_sessions(listed.task, listed.done)
    assert [entry["id"] for entry in sessions.read(record)[0]["sessions"]] == ["bbbb2222", "dddd4444"]


def test_the_conversations_of_the_worktree_are_archived(step: Step) -> None:
    """Every one started in it or beneath it, recorded or not: the desktop app lists each until it is marked. They are kept
    as they are, and a sibling task's are left alone."""
    work = step.task.work_dir
    ours = [
        write_conversation(work, "aaaa1111-full", {"archived": False, "at": "x", "by": "cli"}),
        write_conversation(work, "bbbb2222-full"),
        write_conversation(work, "opened-by-hand"),
        write_conversation(work / ".trial" / "repo", "beneath"),
    ]
    other = work.with_name(f"{work.name}0")
    other.mkdir()
    sibling = write_conversation(other, "sibling")
    before = [path.read_bytes() for path in ours]
    step.module._archive_conversations(step.task, step.done)
    assert [path.stem for path in ours if not is_archived(path)] == []
    assert [path.read_bytes() for path in ours] == before and not is_archived(sibling)
    [line] = step.done
    assert line.startswith("4 conversations") and "claude --resume" in line


def test_a_conversation_that_cannot_be_archived_is_a_warning(step: Step) -> None:
    write_conversation(step.task.work_dir, "unknown", "not json")
    step.module._archive_conversations(step.task, step.done)
    [warning] = step.warnings
    assert "unknown" in warning


@pytest.mark.parametrize("left", ["an old conversation", "no listing", "a phase to start again"])
def test_what_the_sweep_alone_finds_does_not_keep_the_session(
    listed: Step, fake_claude: FakeClaude, capsys: pytest.CaptureFixture[str], left: str
) -> None:
    """It meets it at every finish, or says it again at the next one: nothing to act on in this report."""
    from launchers import sessions  # type: ignore[import-not-found]

    main = listed.task.main_dir
    if left == "an old conversation":  # of a worktree removed long ago
        write_conversation(listed.task.work_dir.with_name("SMP_7"), "unknown", "not json")
    elif left == "no listing":
        fake_claude.agents("{not json")
    else:
        notice = write_notice(main, 43, id="eeee5555", worktree=str(Path.cwd()))
        entry = {"phase": notice["phase"], "id": notice["id"], "session_id": None, "title": notice["title"]}
        assert sessions.save(sessions.record_path(main, 43), {"short_name": "a b", "sessions": [entry]})
    lines = listed.module.sweep.sweep_and_warn(main)
    assert not listed.module._to_act_on(lines), lines
    said = {"an old conversation": "unknown", "no listing": "", "a phase to start again": "--next-cmd implement-task"}
    assert any(said[left] in line for line in lines) is (left != "no listing")
    assert ("the running sessions could not be read" in capsys.readouterr().err) is (left == "no listing")


def test_a_finished_session_is_closed_by_the_script_that_checks_it(step: Step, monkeypatch: pytest.MonkeyPatch) -> None:
    """The main checkout's, by its whole path: the session's shell is in no directory of the project any more. Without the
    script or its launcher, or once the settings no longer give the worktree, which the script would take for no task's, ``claude rm``."""
    module, main = step.module, step.task.main_dir
    write_settings(main, SAMPLE_SETTINGS)
    assert module._close_command(step.task, None) is None
    assert module._close_command(step.task, "bbbb2222") == "claude rm bbbb2222"
    step.with_harness("close_session.py")
    assert module._close_command(step.task, "bbbb2222") == "claude rm bbbb2222"
    launcher, script = main / "SPHarness" / "sph", main / "SPHarness" / "scripts" / "close_session.py"
    launcher.touch()
    assert module._close_command(step.task, "bbbb2222") == f"{launcher} {script} --issue 42 bbbb2222"
    monkeypatch.setattr(module.sweep, "_worktrees_dirs", lambda main_dir: {"/elsewhere"})
    assert module._close_command(step.task, "bbbb2222") == "claude rm bbbb2222"


def test_unblocked_issues_that_cannot_be_read_stop_nothing(step: Step) -> None:
    step.gh.refuse = {"bulk"}
    said = step.module._unblocked(step.task)
    assert "What this merge unblocked could not be read" in said and not step.module._to_act_on([said])


# --------------------------------------------------------------------------- #
# The wait
# --------------------------------------------------------------------------- #


@pytest.fixture
def wait(step: Step, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., dict[str, Any]]:
    """One run that ends on a wait, ``minutes`` after the first one: what the last one left is in a file of the test."""
    monkeypatch.setattr(step.module, "_own_file", lambda task, name: tmp_path / name)
    monkeypatch.setattr(step.module, "_SCRIPT", step.task.work_dir / "SPHarness" / "scripts" / "finish_task.py")

    def run(minutes: float, head: str = "a" * 40) -> dict[str, Any]:
        monkeypatch.setattr(step.module, "_now", lambda: 1_000_000.0 + minutes * 60)
        args = step.module.argparse.Namespace(
            merge_anyway=False, discard_local_work=False, keep_worktree=False, merged_pr=None, delete_pushed=None
        )
        found: dict[str, Any] = step.module.waiting(step.task, args, PR, {"head_sha": head, "detail": "pending"})
        return found

    return run


def test_a_long_wait_becomes_a_question(step: Step, wait: Callable[..., dict[str, Any]]) -> None:
    runs = [wait(minutes) for minutes in (0, 10, 20, 31, 34, 50, 61)]
    assert [run["status"] for run in runs] == [
        *("waiting", "waiting", "waiting", "question", "waiting", "waiting", "question")
    ]
    command = f"SPHarness/sph SPHarness/scripts/finish_task.py --work-dir {step.task.work_dir}"
    assert runs[0]["run"] == command
    assert runs[-1]["answers"] == [
        {"answer": "keep waiting", "run": command},
        {"answer": "stop and leave everything as it is", "run": None},
        {"answer": "merge anyway", "run": f"{command} --merge-anyway"},
    ]
    assert runs[-1]["message"].endswith("Keep waiting, stop, or merge anyway?")


def test_the_wait_starts_again_for_a_new_commit_and_after_a_pause(wait: Callable[..., dict[str, Any]]) -> None:
    assert [wait(minutes)["status"] for minutes in (0, 25)] == ["waiting", "waiting"]
    # A new commit: its CI has just started. Then nobody ran finish-task for two hours: that was not a wait.
    assert [wait(minutes, "b" * 40)["status"] for minutes in (35, 155)] == ["waiting", "waiting"]


# --------------------------------------------------------------------------- #
# The advice on a PR that goes to another base
# --------------------------------------------------------------------------- #

# The two ways out, for a task of ``trunk`` whose PR goes to ``integration``.
TAKE_THE_NEW = [
    "git merge origin/integration",
    "git commit --allow-empty",
    "gh issue edit 42 --add-label base:integration --remove-label base:trunk",
]
BACK_TO_THE_OLD = "gh pr edit 7 --base trunk"


@pytest.mark.parametrize(
    ("new", "heads", "labels", "ways"),
    [
        ("integration", [SAMPLE_BASE], ["base:trunk"], [*TAKE_THE_NEW, BACK_TO_THE_OLD]),
        ("integration", [], ["base:trunk"], TAKE_THE_NEW),
        ("SMP_12", [SAMPLE_BASE], ["base:trunk"], [BACK_TO_THE_OLD]),
        # Its base is the setting's: there is no label to remove.
        ("integration", [SAMPLE_BASE], [], [*TAKE_THE_NEW[:2], TAKE_THE_NEW[2].partition(" --r")[0], BACK_TO_THE_OLD]),
    ],
    ids=["both", "the old base gone", "the new base of a task", "no label"],
)
def test_the_ways_out_of_a_changed_base(
    step: Step, monkeypatch: pytest.MonkeyPatch, new: str, heads: list[str], labels: list[str], ways: list[str]
) -> None:
    """Those that exist, and what the new base did to the submodules, in case it is right."""
    module, others = step.module, step.module.other_submodules
    monkeypatch.setattr(module.harness_submodule, "is_submodule", lambda tree: False)
    monkeypatch.setattr(module.task_base, "remote_heads", lambda main, names: dict.fromkeys(heads, "c" * 40))
    monkeypatch.setattr(module, "_head", lambda task: "HEAD")
    monkeypatch.setattr(module, "_fetched_base", lambda task, base: base)
    monkeypatch.setattr(others, "done_by", lambda tree, head, base: {"lib": f"lib: changed by {base}"})
    monkeypatch.setattr(others, "filled", lambda tree: {})
    message = module._base_advice(step.task, {**PR, "base": new}, SAMPLE_BASE, labels)
    assert [way for way in [*TAKE_THE_NEW, BACK_TO_THE_OLD] if way in message] == [
        way for way in ways if way in [*TAKE_THE_NEW, BACK_TO_THE_OLD]
    ]
    assert sorted(ways, key=message.index) == ways  # the label lets the merge through: last
    assert ("--remove-label" in message) is (bool(labels) and new == "integration")
    # Nothing for a branch that cannot be a base.
    assert ("lib: changed by" in message) is (new == "integration")
    said = message.partition(f"If {new} is right: ")[2]
    assert ("lib: changed by integration" in said and "before any git add -A" in said) is (new == "integration")
    assert "submodule update" not in message and "rm -rf" not in message


# --------------------------------------------------------------------------- #
# What is said of the project's own submodules, on what their readers give
# --------------------------------------------------------------------------- #

LIBRARY = "my lib"
NO_COMMAND = "no command is right in every layout"
IN_THE_SESSION = "In the implement session: "
IN_THE_WORKTREE = "To bring it to what the project records, run in the worktree: "
LATER = "Nothing is to run"
GUARDED = "that the new version tracks: put them aside"
LOST = "loses the files that git ignores there"


@dataclass
class Readers:
    """What the readers of ``other_submodules`` answer: nothing, until the test says it."""

    module: Any
    patch: pytest.MonkeyPatch

    def say(self, **answers: Any) -> None:
        """What each function answers; an exception is raised."""
        for name, answer in answers.items():

            def give(*_: Any, _answer: Any = answer, **__: Any) -> Any:
                if isinstance(_answer, Exception):
                    raise _answer
                return _answer

            self.patch.setattr(self.module, name, give)

    def work(self, held: dict[str, list[str]]) -> None:
        """The work that the folders hold, by their paths."""
        self.patch.setattr(
            self.module, "work_in", lambda inside, versions=True: held.get(f"{inside.parent.name}/{inside.name}", [])
        )


@pytest.fixture
def readers(step: Step, monkeypatch: pytest.MonkeyPatch) -> Readers:
    readers = Readers(step.module.other_submodules, monkeypatch)
    readers.say(in_conflict=[], behind=[], filled={LIBRARY: LIBRARY}, done_by={}, changed={})
    readers.work({})
    monkeypatch.setattr(step.module.harness_submodule, "recorded", lambda tree, commit=None: None)
    monkeypatch.setattr(step.module, "_state", lambda task: {})
    return readers


def _held(step: Step, path: str = LIBRARY) -> dict[str, list[str]]:
    return {f"{step.task.work_dir.name}/{path}": [f"{path} holds 1 file(s)"]}


@pytest.mark.parametrize("harness", [False, True], ids=["directory", "submodule"])
@pytest.mark.parametrize("guarded", [False, True])
def test_the_commands_of_a_merge_by_hand_are_given_whole(
    step: Step, readers: Readers, monkeypatch: pytest.MonkeyPatch, guarded: bool, harness: bool
) -> None:
    """The merge, the harness when it is a submodule, the project's own, then the gate."""
    if harness:
        monkeypatch.setattr(step.module.harness_submodule, "recorded", lambda tree, commit=None: "c" * 40)
    readers.say(by_hand=readers.module.Run(["first", "second"], guarded, [], False, []), changed={LIBRARY: [LIBRARY]})
    readers.work(_held(step))
    out = step.module._other_submodules(step.task, PR, "tip", "trunk", "git merge origin/trunk")
    assert (out["status"], out["failed"]) == ("blocked", [])
    message = out["message"]
    assert f"trunk changed submodules of the project ({LIBRARY})" in message.splitlines()[0]
    update = "git submodule update --init SPHarness && " if harness else ""
    assert (
        f"{IN_THE_SESSION}git fetch origin && git merge origin/trunk && {update}first && second, then "
        "SPHarness/sph SPHarness/scripts/verify.py --commit; then commit and push."
    ) in message.splitlines()
    assert (GUARDED in message) is guarded
    assert message.index(f"Work to save first: {LIBRARY} holds 1 file(s).") < message.index(IN_THE_SESSION)
    assert NO_COMMAND not in message and "rm -rf" not in message


def test_a_commit_that_changes_no_submodule_stops_nothing(step: Step, readers: Readers) -> None:
    assert step.module._other_submodules(step.task, PR, "tip", "trunk", "git merge origin/trunk") is None


def test_a_submodule_that_does_not_keep_its_place_is_told_with_no_command(step: Step, readers: Readers) -> None:
    """What the base did, the work to save, each once, before what asks to delete a folder."""
    below = [step.task.work_dir / LIBRARY / "dep"]
    readers.say(
        by_hand=readers.module.Run([], False, [], True, below),
        done_by={LIBRARY: f"{LIBRARY}: moved to vendor/lib"},
        changed={LIBRARY: [LIBRARY, "vendor/lib"]},
    )
    readers.work(_held(step))
    message = step.module._other_submodules(step.task, PR, "tip", "trunk", "git merge origin/trunk")["message"]
    lines = message.splitlines()
    assert f"({LIBRARY}, vendor/lib)" in lines[0]
    at = lines.index(f"  - {LIBRARY}: moved to vendor/lib")
    assert lines[at + 1] == f"  - {LIBRARY}/dep: does not keep its place in the new version"
    assert message.count("Work to save first") == 1
    assert message.index("Work to save first") < message.index(NO_COMMAND)
    assert LOST in message and "before any git add -A or commit" in message
    assert f"{IN_THE_SESSION}git fetch origin && git merge origin/trunk, then bring the folders in line" in message
    assert "git submodule" not in message and "rm -rf" not in message


@pytest.mark.parametrize("facts", [False, True])
def test_a_missing_version_leaves_nothing_to_run(step: Step, readers: Readers, facts: bool) -> None:
    """Which one, of which submodule, and who was asked; not even the merge."""
    lacking = readers.module.Lacking(step.task.work_dir / LIBRARY, "1" * 40, ["file:///a.git", "file:///b.git"])
    readers.say(
        by_hand=readers.module.Run([], False, [lacking], facts, []),
        done_by={"more": "more: removed"},
        changed={LIBRARY: [LIBRARY]},
    )
    message = step.module._other_submodules(step.task, PR, "tip", "trunk", "git merge origin/trunk")["message"]
    assert f"The version 1111111111 of {LIBRARY} could not be fetched from file:///a.git, nor from file:///b.git:" in (
        message
    )
    assert LATER in message and IN_THE_SESSION not in message
    assert "git merge" not in message and "git submodule" not in message
    assert ("more: removed" in message) is facts


def test_what_the_base_did_is_said_of_a_conflict_as_facts(step: Step, readers: Readers, monkeypatch: Any) -> None:
    """No command: the merge does not exist yet, and who solves the conflict decides what it holds. Nothing when it did
    nothing, and a doubt is said."""
    from harness_submodule import GitError  # type: ignore[import-not-found]

    monkeypatch.setattr(step.module, "_fetched_base", lambda task, base: base)
    assert step.module._submodules_changed(step.task, SAMPLE_BASE, "HEAD") == []
    readers.say(done_by={LIBRARY: f"{LIBRARY}: removed", "new": "new: added"})
    readers.work(_held(step))
    lines = step.module._submodules_changed(step.task, SAMPLE_BASE, "HEAD")
    assert lines[1:3] == [f"  - {LIBRARY}: removed", "  - new: added"]
    said = "\n".join(lines)
    assert "before any git add -A or commit" in said and LOST in said
    assert [line for line in lines if line.startswith("Work to save")] == [
        f"Work to save first: {LIBRARY} holds 1 file(s)."
    ]
    assert "rm -rf" not in said and "submodule update" not in said
    readers.say(done_by=GitError("no answer"))
    [line] = step.module._submodules_changed(step.task, SAMPLE_BASE, "HEAD")
    assert "could not be read (no answer)" in line


def _way(readers: Readers, *lacking: Any) -> Any:
    return readers.module.Way(list(lacking))


def test_each_submodule_left_behind_is_said_with_why(step: Step, readers: Readers) -> None:
    """A commit would record the former version again: only one at another version may be the task's own move."""
    behind = readers.module.Behind
    whys = ["version", "below", "replaced", "misled"]
    left = [behind(why, f"{why} it", why) for why in whys]
    left += [behind("vendor/lib", "moved it", "moved"), behind(None, "gone it", "gone")]
    readers.say(behind=left, in_conflict=["both"], to_run=readers.module.Run([], False, [], True, []))
    lines = step.module._others_off_record(step.task)
    assert lines[0].startswith("- both is in conflict: decide which version to keep")
    said = {each.why: [line for line in lines if line.startswith(f"- {each.folder} ")] for each in left}
    assert [why for why, found in said.items() if len(found) != 1] == []
    assert [why for why, [line] in said.items() if f"git add -f -- {shlex.quote(why + ' it')}" in line] == ["version"]
    assert "was moved to vendor/lib" in said["moved"][0]
    assert "is no longer the folder that its repository serves" in said["misled"][0]
    assert "is the folder of a submodule that the project no longer has there" in said["gone"][0]
    assert NO_COMMAND in lines[-2] and LOST in lines[-1]


def test_a_submodule_in_conflict_alone_gets_no_command(step: Step, readers: Readers) -> None:
    readers.say(in_conflict=[LIBRARY])
    [line] = step.module._others_off_record(step.task)
    assert "is in conflict" in line and "git" not in line


@pytest.mark.parametrize("lacks", [False, True])
def test_the_commands_for_what_was_left_behind(step: Step, readers: Readers, lacks: bool) -> None:
    lacking = [readers.module.Lacking(step.task.work_dir / LIBRARY, "1" * 40, ["file:///a.git"])] if lacks else []
    left = [readers.module.Behind(LIBRARY, LIBRARY, "version", _way(readers, *lacking))]
    run = readers.module.Run([] if lacks else ["first", "second"], not lacks, lacking, False, [])
    readers.say(behind=left, to_run=run)
    readers.work(_held(step))
    lines = step.module._others_off_record(step.task)
    assert f"Work to save first: {LIBRARY} holds 1 file(s)." in lines
    assert (lines[-1] == f"{IN_THE_WORKTREE}first && second") is not lacks
    said = "\n".join(lines)
    assert (GUARDED in said, LATER in said, LOST in said, "could not be fetched" in said) == (not lacks, *[lacks] * 3)


def test_a_doubt_on_the_submodules_is_said_before_a_commit(step: Step, readers: Readers) -> None:
    """Beside the files that are not committed, as when ``.gitmodules`` is in conflict."""
    from harness_submodule import GitError  # type: ignore[import-not-found]

    readers.say(in_conflict=GitError("git cannot read .gitmodules"))
    local = {"uncommitted": ["UU .gitmodules"], "unpushed": 0, "harness_unpushed": 0}
    verdict = {"detail": "local work", "failed": [], "blockers": ["uncommitted"], "local": local, "head_sha": "HEAD"}
    message = step.module.blocked(step.task, PR, verdict, SAMPLE_BASE, [])["message"]
    assert "could not be read (git cannot read .gitmodules): look before a commit." in message


@pytest.mark.parametrize("submodule", [False, True], ids=["directory", "submodule"])
def test_the_advice_on_a_conflict_names_the_base(
    step: Step, readers: Readers, monkeypatch: pytest.MonkeyPatch, submodule: bool
) -> None:
    """And the command of the harness when it is a submodule. Beside a changed base, which one is right is not known: no
    advice then sends its commits into the branch."""
    monkeypatch.setattr(step.module, "_fetched_base", lambda task, base: base)
    monkeypatch.setattr(step.module.harness_submodule, "is_submodule", lambda tree: submodule)
    monkeypatch.setattr(step.module.harness_submodule, "is_empty", lambda tree: False)
    monkeypatch.setattr(step.module, "_base_advice", lambda *_: "the ways out")
    local = {"uncommitted": [], "unpushed": 0, "harness_unpushed": 0}
    verdict = {"detail": "conflict", "failed": [], "blockers": ["conflict"], "local": local, "head_sha": "HEAD"}
    pr = {**PR, "base": "integration"}
    lines = step.module.blocked(step.task, pr, verdict, "integration", [])["message"].splitlines()
    then = "then run git submodule update --init SPHarness, " if submodule else ""
    assert f"- conflict: merge origin/integration into the branch in the implement session, {then}and push" in lines
    changed = {**verdict, "blockers": ["base-changed", "conflict"]}
    message = step.module.blocked(step.task, pr, changed, SAMPLE_BASE, [])["message"]
    assert "- base-changed: the ways out" in message.splitlines() and "- conflict:" not in message


COMMAND = "GITHUB_BASE_REF=before SPHarness/sph SPHarness/scripts/verify.py --commit --branch SMP_42"


def _kept(step: Step) -> str | None:
    """Why the gate cannot run in the main checkout after the merge."""
    said: str | None = step.module._kept_from_the_gate(step.task, SAMPLE_BASE, "in the main checkout", COMMAND)
    return said


def test_a_main_checkout_that_is_what_the_base_records_lets_the_gate_run(
    step: Step, readers: Readers, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(step.module.harness_submodule, "changed_files", lambda tree, apart: [])
    assert _kept(step) is None


def test_the_files_of_a_main_checkout_are_named_apart_from_a_submodule_left_behind(
    step: Step, readers: Readers, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the work that the submodule holds, and the commands."""
    asked = []

    def changed_files(tree: Path, apart: set[str]) -> list[str]:
        asked.append(apart)
        return ["?? mine.txt"]

    monkeypatch.setattr(step.module.harness_submodule, "changed_files", changed_files)
    readers.say(
        behind=[readers.module.Behind(LIBRARY, LIBRARY, "version", _way(readers))],
        to_run=readers.module.Run(["first"], True, [], False, []),
    )
    readers.work({f"{step.task.main_dir.name}/{LIBRARY}": [f"{LIBRARY} holds 1 file(s)"]})
    line = _kept(step)
    assert line is not None and asked == [{LIBRARY}]
    files = line.partition("files that are not committed")[2].partition(")")[0]
    assert "mine.txt" in files and LIBRARY not in files
    assert f"{LIBRARY} holds 1 file(s)" in line and GUARDED in line
    assert line.endswith(f"Run it in the main checkout, without those files: first && {COMMAND}")


@pytest.mark.parametrize("why", ["moved", "lacking"])
def test_a_main_checkout_with_no_command_still_gets_the_gates(
    step: Step, readers: Readers, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """For once the folders are what the base records; whoever brings them there later has no other word on what is
    lost."""
    monkeypatch.setattr(step.module.harness_submodule, "changed_files", lambda tree, apart: [])
    lacking = [readers.module.Lacking(step.task.main_dir / LIBRARY, "1" * 40, ["file:///a.git"])]
    if why == "moved":
        left, run = readers.module.Behind("vendor/lib", LIBRARY, "moved"), readers.module.Run([], False, [], True, [])
    else:
        left = readers.module.Behind(LIBRARY, LIBRARY, "version", _way(readers, *lacking))
        run = readers.module.Run([], False, lacking, False, [])
    readers.say(behind=[left], to_run=run)
    line = _kept(step)
    assert line is not None and line.endswith(
        f"Once these folders are what trunk records, run it in the main checkout: {COMMAND}"
    )
    assert LOST in line and LATER not in line and "git submodule" not in line
    assert (f"{LIBRARY}, moved to vendor/lib" in line and NO_COMMAND in line) is (why == "moved")
    assert ("could not be fetched" in line) is (why == "lacking")
