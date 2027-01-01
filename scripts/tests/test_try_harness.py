"""``scripts/try_harness.py``: a harness tried on complete sample projects, what it says and what it leaves.

A whole trial takes seconds: the few that run to their end each check all that such a run says. A test that needs a
trial to start, not to pass, gives it a patch that does not apply (:func:`broken_patch`).
"""

from __future__ import annotations

import contextlib
import fcntl
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from _trial import (
    WAITING_BRICK,
    Tree,
    Trial,
    change_base,
    gone,
    kill_group,
    load_command,
    make_project,
    make_tree,
    wait_for,
)
from conftest import trap_python

from SPHarness.tests._sample import SAMPLE_BRICKS, Sample, write_files

SETUP = ["worktree", "harness", "worktree.sh"]
CHECKS = ["sync", "check_project", "harness checks", "check", "tests"]
STEPS = [*SETUP, *CHECKS]
NAME = "repo"


def state(project: Sample) -> dict[str, str]:
    """What the trial must leave as it was in a project: its main checkout, refs, stash, worktrees and origin."""

    def out(*args: str, cwd: Path | None = None) -> str:
        return project.git(*args, cwd=cwd).stdout

    return {
        "status": out("status", "--porcelain=v1", "--untracked-files=all", "--ignored"),
        "refs": out("for-each-ref", "--format=%(refname) %(objectname)"),  # the stash is one
        "worktrees": out(
            "worktree", "list", "--porcelain"
        ),  # with the commit and the branch of each, the main one's too
        "origin": out("for-each-ref", "--format=%(refname) %(objectname)", cwd=project.origin),
        "config": (project.main / ".git" / "config").read_text(encoding="utf-8"),
    }


def stale_registration(project: Sample) -> None:
    """A worktree of the project whose directory is gone: its registration stays until git prunes it."""
    gone = project.root / "gone"
    project.git("worktree", "add", "-q", "--detach", str(gone))
    shutil.rmtree(gone)
    assert "prunable" in project.git("worktree", "list", "--porcelain").stdout


def assert_left_nothing(tree: Tree, project: Sample, before: dict[str, str]) -> None:
    assert state(project) == before
    assert sorted(path.name for path in tree.work.iterdir()) == ["last.log", "lock"]
    assert not tree.copies.exists() or not any(tree.copies.iterdir())


def make_patch(project: Sample, directory: Path, files: dict[str, str], removed: tuple[str, ...] = ()) -> Path:
    """The patch that writes ``files`` over the project's base and removes ``removed``, in ``directory``; the main
    checkout is left as it was."""
    touched = [*files, *removed]
    before = {path: (project.main / path).read_bytes() for path in touched if (project.main / path).exists()}
    write_files(project.main, files)
    for path in removed:
        (project.main / path).unlink()
    project.git("add", "-A", "--", *touched)
    text = project.git("diff", "--cached").stdout
    project.git("reset", "-q")
    for path in touched:
        if path in before:
            (project.main / path).write_bytes(before[path])
        else:
            (project.main / path).unlink()
    directory.mkdir(parents=True, exist_ok=True)
    patch = directory / "change.patch"
    patch.write_text(text, encoding="utf-8")
    return patch


def broken_patch(directory: Path) -> Path:
    """A patch that does not apply on the sample: the project stops at the step ``patch``, before any check."""
    patch = directory / "broken.patch"
    patch.write_text(
        "diff --git a/README.md b/README.md\n--- a/README.md\n+++ b/README.md\n"
        "@@ -1 +1 @@\n-Not what the file holds.\n+Something else.\n",
        encoding="utf-8",
    )
    return patch


def tail_after(trial: Trial, line: str) -> list[str]:
    """The lines indented by 6 spaces right after ``line``."""
    lines = trial.lines
    start = lines.index(line) + 1
    end = start
    while end < len(lines) and lines[end].startswith("      "):
        end += 1
    return lines[start:end]


def fail_line(trial: Trial, step: str) -> str:
    [line] = [line for line in trial.lines if line.startswith(f"  FAIL {step} — ")]
    return line


def broken_trial(tree: Tree, project: Sample) -> dict[str, str]:
    """The steps of a trial that stops before the project's bricks and checks."""
    return tree.run("--project", str(project.main), "--patch", str(broken_patch(tree.root))).steps()


SETUP_ALONE = {
    "worktree": "ok",
    "harness": "ok",
    "patch": "FAIL",
    **dict.fromkeys(["worktree.sh", *CHECKS], "skipped"),
}
RULES = "docs/project/rules.md"
TESTS_SECTION = '\n## Tests\n\nThe method\'s rule: [SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Tests".\n'


def ask_for_tests_section(tree: Tree) -> None:
    """The tried harness asks every project's rules for one more section."""
    tree.change("scripts/check_project.py", '"Doc maintenance")', '"Doc maintenance", "Tests")')


# --------------------------------------------------------------------------- #
# A harness that passes
# --------------------------------------------------------------------------- #


def test_a_passing_trial_leaves_nothing(tmp_path: Path, project: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """What a new demand of the harness asks of the project is a patch. And, on the way: a repository, whose main checkout
    may carry the harness's name, and a project whose checks refuse a path that holds it; two leftovers of killed runs, a
    copy that the temporary space lost, whose registration stays in the project, and a copy that an older trial made in
    the tree's directory of ``.trial/work/``; a lock of the machine that cannot be had; a ``PYTHONPATH`` of the terminal,
    which nothing that the trial starts reads."""
    tree = make_tree(tmp_path / "SPHarness")
    ask_for_tests_section(tree)
    looks = 'case "$PWD" in *SPHarness*) echo "the harness is in $PWD"; exit 1 ;; esac\n'
    change_base(project, {"scripts/project/verify.sh": looks + SAMPLE_BRICKS["scripts/project/verify.sh"]})
    text = (project.main / RULES).read_text(encoding="utf-8")
    patch = make_patch(project, tree.trial / "patches", {RULES: text + TESTS_SECTION})
    stale_registration(project)
    before = state(project)
    copy, older = tree.copies / NAME, tree.work / "older"
    for left in (copy, older):
        project.git("worktree", "add", "-q", "--detach", str(left))
    shutil.rmtree(copy)
    # The copy's origin is the project's real one: a trial asks GitHub for nothing but the labels it has.
    calls, gh = tmp_path / "gh.log", tmp_path / "bin" / "gh"
    first, rest = gh.read_text(encoding="utf-8").split("\n", 1)
    gh.write_text(f"{first}\necho \"$*\" >>'{calls}'\n{rest}", encoding="utf-8")
    monkeypatch.setenv("SPH_VERIFY_LOCK", "relative.lock")
    tree.list_projects(project.main)
    log = trap_python(tmp_path, monkeypatch)

    trial = tree.run("--patch", str(patch))

    assert trial.lines[0] == NAME
    assert trial.steps() == {**dict.fromkeys(STEPS, "ok"), "patch": "ok"}, trial.out
    assert trial.lines.index("  ok   patch") == trial.lines.index("  ok   harness") + 1
    assert "  ok   worktree.sh" in trial.lines
    assert f"{NAME}: ok" in trial.lines
    assert trial.lines[-1] == f"trial: 1 of 1 projects passed — log: {tree.work / 'last.log'}"
    assert trial.code == 0, trial.out + trial.err
    assert log.read_text(encoding="utf-8") == ""
    assert_left_nothing(tree, project, before)
    assert not older.exists()
    assert tree.copies.is_relative_to(tempfile.gettempdir()) and "SPHarness" not in str(tree.copies)
    logged = (tmp_path / "bricks.log").read_text(encoding="utf-8").splitlines()
    assert f"worktree.sh {project.main} {copy}" in logged
    assert "verify.sh check" in logged
    assert "verify.sh test-all" in logged
    assert "nothing is missing" in (tree.work / "last.log").read_text(encoding="utf-8")
    asked = calls.read_text(encoding="utf-8").splitlines()
    assert asked and all(line.startswith("label list ") for line in asked)
    assert not [line for line in asked if "scale:epic" in line]
    warnings = trial.err.splitlines()
    assert len(warnings) == 2, trial.err
    assert warnings[0].startswith("[verify] warning: no lock relative.lock (not an absolute path)")
    assert warnings[1] == warnings[0]


def test_a_list_with_a_stale_entry_and_the_harness_as_a_submodule(
    tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stale entry fails, the next project is tried. A changed slash command calls for a re-sync, which an upgrade
    does: the trial does it and says so."""
    stale = tmp_path / "moved"
    stale.mkdir()
    project = make_project(tmp_path / "project", monkeypatch, submodule=True)
    tree.change("install/commands/sph-what-next.md", "\n", "\nOne more line.\n")
    before = state(project)
    tree.list_projects(stale, project.main)

    trial = tree.run()

    assert trial.lines[0] == "moved"
    assert trial.lines[1].startswith("  FAIL worktree — ")
    assert "moved: 1 failed" in trial.lines
    tried = Trial(trial.code, "\n".join(trial.lines[trial.lines.index(NAME) :]), trial.err)
    assert tried.steps() == dict.fromkeys(STEPS, "ok"), trial.out
    notes = [line for line in tried.lines[tried.lines.index("  ok   sync") :] if line.startswith("  note: ")]
    assert any(".claude/commands/sph-what-next.md" in line for line in notes)
    assert f"{NAME}: ok" in tried.lines
    assert trial.lines[-1].startswith("trial: 1 of 2 projects passed — log: ")
    assert trial.code == 1
    assert "ok: SPHarness/, at the commit the project records" in (tree.work / "last.log").read_text(encoding="utf-8")
    assert_left_nothing(tree, project, before)


# --------------------------------------------------------------------------- #
# A harness that fails
# --------------------------------------------------------------------------- #


def test_a_harness_that_asks_for_more_fails_its_step(tree: Tree, project: Sample) -> None:
    ask_for_tests_section(tree)
    before = state(project)

    trial = tree.run("--project", str(project.main))

    # The harness's own check of the installation says the same thing; the project's check and tests run all the same.
    assert trial.steps() == {**dict.fromkeys(STEPS, "ok"), "check_project": "FAIL", "harness checks": "FAIL"}, trial.out
    line = fail_line(trial, "check_project")
    assert line == "  FAIL check_project — exit 1"
    tail = tail_after(trial, line)
    assert 0 < len(tail) <= 15
    assert tail[-1] == "      1 missing"
    assert not any("the patch changes" in line for line in trial.lines)
    assert f'missing: {RULES}, section "Tests"' in (tree.work / "last.log").read_text(encoding="utf-8")
    assert trial.lines[-2] == f"{NAME}: 2 failed"
    assert trial.lines[-1].startswith("trial: 0 of 1 projects passed — log: ")
    assert trial.code == 1
    assert_left_nothing(tree, project, before)


def test_a_patch_that_moves_a_file_names_its_old_path(tree: Tree, project: Sample) -> None:
    """The patch is applied to the index too: a brick that lists the project's files with git sees the moved one."""
    verify = "scripts/project/verify.sh"
    listed = 'if [ "$1" = check ]; then git ls-files --error-unmatch RULES.md >/dev/null || exit 1; fi\n'
    files = {"RULES.md": (project.main / RULES).read_text(encoding="utf-8"), verify: SAMPLE_BRICKS[verify] + listed}
    before = state(project)
    patch = make_patch(project, tree.trial / "patches", files, removed=(RULES,))
    assert "rename from docs/project/rules.md" in patch.read_text(encoding="utf-8")

    trial = tree.run("--project", str(project.main), "--patch", str(patch))

    assert trial.steps()["check_project"] == "FAIL"
    touched = f"      the patch changes what this step reads: {RULES}, {verify}"
    assert touched in tail_after(trial, fail_line(trial, "check_project"))
    assert trial.steps()["check"] == "ok", trial.out
    assert trial.code == 1
    assert_left_nothing(tree, project, before)


def test_a_patch_that_does_not_apply(tree: Tree, project: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """The project stops there. The user's git may register worktrees by relative paths; the trial registers its copy by
    absolute ones, and changes nothing in the project's configuration."""
    stale_registration(project)
    before = state(project)
    for key, value in {"COUNT": "1", "KEY_0": "worktree.useRelativePaths", "VALUE_0": "true"}.items():
        monkeypatch.setenv(f"GIT_CONFIG_{key}", value)

    trial = tree.run("--project", str(project.main), "--patch", str(broken_patch(tree.root)))

    assert trial.steps() == SETUP_ALONE
    assert tail_after(trial, fail_line(trial, "patch"))
    assert trial.code == 1
    assert_left_nothing(tree, project, before)


def test_a_copy_git_registered_by_relative_paths_is_found(project: Sample, tmp_path: Path) -> None:
    """A copy that git registered by relative paths, as a repository with relative worktrees does, is removed with its
    registration."""
    copy = tmp_path / "work" / "copy"
    project.git("-c", "worktree.useRelativePaths=true", "worktree", "add", "-q", "--detach", str(copy))
    assert not (copy / ".git").read_text(encoding="utf-8").startswith("gitdir: /")
    command = load_command()
    assert command._admin_directory(copy) is not None
    command.remove_copy(copy)
    assert not copy.exists()
    assert str(copy) not in project.git("worktree", "list", "--porcelain").stdout


def test_a_process_a_step_leaves_running_does_not_hold_the_trial(
    tree: Tree, project: Sample, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = tmp_path / "left"
    brick = 'sleep 300 &\necho "$!" >"$SAMPLE_LEFT"\necho "a child left running"\nexit 1\n'
    change_base(project, {"scripts/project/worktree.sh": brick})
    monkeypatch.setenv("SAMPLE_LEFT", str(left))

    process = tree.start("--project", str(project.main))
    try:
        out, _ = process.communicate(timeout=120)
        stopped = left.exists() and gone(int(left.read_text(encoding="utf-8")))
    finally:
        process.kill()
        if left.exists():
            kill_group(int(left.read_text(encoding="utf-8")))
    trial = Trial(process.returncode, out, "")
    assert trial.steps()["worktree.sh"] == "FAIL"
    assert "      a child left running" in trial.lines
    assert stopped, "the child the step left still runs"


# --------------------------------------------------------------------------- #
# Interruptions, leftovers, two runs at once
# --------------------------------------------------------------------------- #


def test_a_stopped_trial_leaves_nothing_and_a_live_one_is_left_alone(
    tree: Tree, project: Sample, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    change_base(project, WAITING_BRICK)
    stale_registration(project)
    before = state(project)
    waiting, copy = tmp_path / "waiting", tree.copies / NAME
    monkeypatch.setenv("SAMPLE_WAIT", str(waiting))
    other = tree.worktree("other")
    started = [tree.start("--project", str(project.main))]
    children = [wait_for(waiting, started[0])]
    try:
        # The other tree's trial, and another one of this tree, while it runs. The machine's lock is the first run's: the
        # other tree's trial takes a lock of its own, so that this test stays about the tree's lock and the copies.
        log = (tree.work / "last.log").read_bytes()
        again = tree.run("--project", str(project.main))
        assert again.code == 2
        assert "another run" in again.err
        with monkeypatch.context() as patched:
            patched.setenv("SPH_VERIFY_LOCK", str(tmp_path / "other.lock"))
            assert broken_trial(other, project) == SETUP_ALONE
        assert copy.is_dir()
        assert (tree.work / "last.log").read_bytes() == log
        assert str(copy) in project.git("worktree", "list").stdout

        for sent, code in ((signal.SIGTERM, 143), (signal.SIGINT, 130)):
            if sent != signal.SIGTERM:
                waiting.unlink()
                started.append(tree.start("--project", str(project.main)))
                children.append(wait_for(waiting, started[-1]))
            started[-1].send_signal(sent)
            out, _ = started[-1].communicate(timeout=60)
            assert started[-1].returncode == code
            assert gone(children[-1]), "the step's child still runs"
            *_, interrupted, last = out.splitlines()
            assert interrupted.startswith(f"trial: interrupted by {sent.name} — log: ")
            assert last == f"trial: 0 of 1 projects passed — log: {tree.work / 'last.log'}"
            assert_left_nothing(tree, project, before)

        # Killed, it leaves its copy, which the next trial removes, another tree's too.
        waiting.unlink()
        started.append(tree.start("--project", str(project.main)))
        children.append(wait_for(waiting, started[-1]))
        started[-1].kill()
        started[-1].communicate()
        kill_group(children[-1])
        assert copy.is_dir()
        assert project.git("worktree", "list", "--porcelain").stdout != before["worktrees"]
        assert broken_trial(other, project) == SETUP_ALONE
        assert_left_nothing(tree, project, before)
        assert_left_nothing(other, project, before)
    finally:
        for process in started:
            process.kill()
            process.wait()
        for child in children:
            kill_group(child)


def test_a_signal_that_comes_while_a_step_starts_stops_the_step(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The step is there, and the trial does not wait for it yet: it goes with the trial all the same, by the signal that
    asks it to end."""
    command = load_command()
    real, started = subprocess.Popen, []

    def popen(*args: Any, **given: Any) -> Any:
        started.append(real(*args, **given))
        # To this thread, the only one of a trial: the process of the tests may have others, which hold no signal.
        signal.pthread_kill(threading.get_ident(), signal.SIGTERM)
        return started[-1]

    monkeypatch.setattr(subprocess, "Popen", popen)
    with (
        open(tmp_path / "log", "w", encoding="utf-8") as log,
        pytest.raises(command.processes.Stopped),
        command.processes.stoppable(),
    ):
        command.Runner(log).run(["sleep", "60"], tmp_path)
    try:
        assert started[0].poll() == -signal.SIGTERM
    finally:
        kill_group(started[0].pid)


# --------------------------------------------------------------------------- #
# The machine's lock of heavy runs
# --------------------------------------------------------------------------- #


@contextlib.contextmanager
def machine_lock(path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The machine's lock is ``path``, which the block holds as another heavy run would, its holder written in it."""
    monkeypatch.setenv("SPH_VERIFY_LOCK", str(path))
    with open(path, "a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.write("pid 1 (verify.py --commit in another tree)\n")
        handle.flush()
        yield


def test_a_trial_waits_for_the_machine_then_gives_up(
    tree: Tree, project: Sample, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree.change("scripts/verify_lock.py", "INTERVAL = 1.0", "INTERVAL = 0.02")
    lock, args = tmp_path / "machine.lock", ("--project", str(project.main), "--patch", str(broken_patch(tree.root)))
    with machine_lock(lock, monkeypatch):
        process = tree.start(*args)
        try:
            assert process.stderr is not None
            waiting = process.stderr.readline()
            assert waiting.startswith("[verify] waiting for pid 1 (verify.py --commit in another tree)"), waiting
            assert str(lock) in waiting
            time.sleep(0.3)
            assert process.poll() is None
            assert not (tree.work / "last.log").exists()
            assert not (tree.copies / NAME).exists()
        except BaseException:
            process.kill()
            raise
    out, err = process.communicate(timeout=600)
    assert Trial(process.returncode, out, err).steps() == SETUP_ALONE, out + err

    (tree.work / "last.log").unlink()
    tree.change("scripts/verify_lock.py", "WAIT_LIMIT = 45 * 60.0", "WAIT_LIMIT = 0.1")
    with machine_lock(lock, monkeypatch):
        trial = tree.run(*args)
    assert trial.code == 2
    assert trial.out == ""
    assert "[verify] gave up waiting for the lock" in trial.err
    assert not (tree.work / "last.log").exists()
    assert not (tree.copies / NAME).exists()


# --------------------------------------------------------------------------- #
# What cannot be tried
# --------------------------------------------------------------------------- #


def test_nothing_to_try(tree: Tree) -> None:
    """No list: no file, no key, an empty list. The old file of the list is not read."""
    tree.trial.mkdir(parents=True, exist_ok=True)
    (tree.trial / "projects").write_text("/somewhere/a-project\n", encoding="utf-8")
    trial = tree.run()
    [line] = trial.lines
    assert line.startswith("no project to try: "), line
    assert str(tree.settings) in line
    assert '"trial_projects"' in line
    assert trial.code == 2
    assert not (tree.trial / "work").exists()
    for settings in ("{}", '{"trial_projects": []}'):
        tree.settings.parent.mkdir(parents=True, exist_ok=True)
        tree.settings.write_text(settings, encoding="utf-8")
        assert load_command().listed(tree.root) == []


@pytest.mark.parametrize(
    "settings",
    [
        "{not json",
        "[]",
        '{"trial_projects": "/a/project"}',
        '{"trial_projects": [3]}',
        '{"trial_projects": ["a/relative/project"]}',
        '{"trial_projects": ["/one/repo", "/two/repo"]}',
    ],
    ids=["broken", "not-an-object", "not-a-list", "not-a-string", "relative", "one-name-twice"],
)
def test_a_list_that_is_refused(tmp_path: Path, settings: str) -> None:
    path = tmp_path / ".sph" / "settings.local.json"
    path.parent.mkdir()
    path.write_text(settings, encoding="utf-8")
    with pytest.raises(load_command().Refused, match=f"^{re.escape(str(path))}"):
        load_command().listed(tmp_path)


def test_what_is_refused_before_anything_is_made(tree: Tree, tmp_path: Path) -> None:
    """A project given reads no list; a patch needs one project."""
    some, missing = tmp_path / "some.patch", tmp_path / "no.patch"
    some.write_text("", encoding="utf-8")
    listing = str(tree.settings)
    for settings, args, told, untold in (
        ("{not json", (), f"error: {listing}", None),
        ("{not json", ("--project", str(tmp_path)), "not the root of a git checkout", listing),
        ('{"trial_projects": ["/one", "/two"]}', ("--patch", str(some)), "--patch", None),
        ("{}", ("--project", str(tree.root), "--patch", str(missing)), "no.patch", None),
    ):
        tree.settings.parent.mkdir(parents=True, exist_ok=True)
        tree.settings.write_text(settings, encoding="utf-8")
        trial = tree.run(*args)
        assert (trial.code, trial.out) == (2, "")
        assert told in trial.err and (untold is None or untold not in trial.err), trial.err
    assert not (tree.trial / "work").exists()
