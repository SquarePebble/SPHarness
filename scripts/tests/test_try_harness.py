"""``scripts/try_harness.py``: a harness tried on complete sample projects, what it says and what it leaves."""

from __future__ import annotations

import importlib.util
import os
import signal
import subprocess
import time
from pathlib import Path
from types import ModuleType

import pytest
from _trial import COMMAND, Tree, Trial, git, make_project

from SPHarness.tests._sample import SAMPLE_BRICKS, Sample, write_files

SETUP = ["worktree", "harness", "worktree.sh"]
CHECKS = ["sync", "check_project", "harness checks", "check", "tests"]
STEPS = [*SETUP, *CHECKS]
NAME = "repo"
# A verify.sh whose test-all waits, the first time only, until it is stopped: the path of $SAMPLE_WAIT then holds the
# process id of the child it waits for.
WAITING_VERIFY = """\
case "$1" in
    check | test | test-impacted) ;;
    test-all)
        if [ ! -e "$SAMPLE_WAIT" ]; then
            sleep 300 &
            echo "$!" >"$SAMPLE_WAIT.tmp" && mv "$SAMPLE_WAIT.tmp" "$SAMPLE_WAIT"
            wait
        fi
        ;;
    *) exit 2 ;;
esac
"""


def state(project: Sample) -> dict[str, str]:
    """What the trial must leave as it was in a project: its main checkout, refs, stash, worktrees and origin."""

    def out(*args: str, cwd: Path | None = None) -> str:
        return project.git(*args, cwd=cwd).stdout

    return {
        "head": out("rev-parse", "HEAD"),
        "status": out("status", "--porcelain=v1", "--untracked-files=all", "--ignored"),
        "refs": out("for-each-ref", "--format=%(refname) %(objectname)"),
        "stash": out("stash", "list"),
        "worktrees": out("worktree", "list", "--porcelain"),
        "origin": out("for-each-ref", "--format=%(refname) %(objectname)", cwd=project.origin),
        "config": out("config", "--local", "--list"),
    }


def stale_registration(project: Sample) -> None:
    """A worktree of the project whose directory is gone: its registration stays until git prunes it."""
    gone = project.root / "gone"
    project.git("worktree", "add", "-q", "--detach", str(gone))
    subprocess.run(["rm", "-rf", str(gone)], check=True)
    assert "prunable" in project.git("worktree", "list", "--porcelain").stdout


def assert_left_nothing(tree: Tree, project: Sample, before: dict[str, str]) -> None:
    assert state(project) == before
    assert sorted(path.name for path in tree.work.iterdir()) == ["last.log", "lock"]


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


def load_command() -> ModuleType:
    """``scripts/try_harness.py`` imported, for a test of one of its functions."""
    spec = importlib.util.spec_from_file_location("try_harness", COMMAND)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def wait_for(path: Path, process: subprocess.Popen[str], timeout: float = 300) -> int:
    """The number written in ``path``, once it is there; fails when ``process`` ends first."""
    end = time.monotonic() + timeout
    while not path.exists():
        assert process.poll() is None, process.communicate()
        assert time.monotonic() < end, "the brick never started"
        time.sleep(0.2)
    return int(path.read_text(encoding="utf-8"))


def gone(pid: int, timeout: float = 20) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def kill_group(pid: int) -> None:
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except ProcessLookupError:
        pass


# --------------------------------------------------------------------------- #
# A harness that passes
# --------------------------------------------------------------------------- #


def test_a_passing_trial_leaves_nothing(tree: Tree, project: Sample, tmp_path: Path) -> None:
    stale_registration(project)
    before = state(project)
    tree.list_projects("# the projects of this machine", "", project.main)

    trial = tree.run()

    assert trial.lines[0] == NAME
    assert trial.steps() == dict.fromkeys(STEPS, "ok"), trial.out
    assert "  ok   worktree.sh" in trial.lines
    assert f"{NAME}: ok" in trial.lines
    assert trial.lines[-1] == f"trial: 1 of 1 projects passed — log: {tree.work / 'last.log'}"
    assert trial.code == 0, trial.out + trial.err
    assert_left_nothing(tree, project, before)
    copy = tree.work / NAME
    logged = (tmp_path / "bricks.log").read_text(encoding="utf-8").splitlines()
    assert f"worktree.sh {project.main} {copy}" in logged
    assert "verify.sh check" in logged
    assert "verify.sh test-all" in logged
    log = (tree.work / "last.log").read_text(encoding="utf-8")
    assert "nothing is missing" in log


def test_a_passing_trial_with_the_harness_as_a_submodule(tree: Tree, tmp_path: Path, monkeypatch) -> None:
    project = make_project(tmp_path / "project", monkeypatch, submodule=True)
    recorded = project.git("ls-tree", "HEAD", "SPHarness").stdout
    modules = (project.main / ".gitmodules").read_bytes()
    before = state(project)

    trial = tree.run("--project", str(project.main))

    assert trial.steps() == dict.fromkeys(STEPS, "ok"), trial.out
    assert trial.code == 0
    assert "ok: SPHarness/, at the commit the project records" in (tree.work / "last.log").read_text(encoding="utf-8")
    assert_left_nothing(tree, project, before)
    assert project.git("ls-tree", "HEAD", "SPHarness").stdout == recorded
    assert (project.main / ".gitmodules").read_bytes() == modules


def test_a_resync_is_a_note(tree: Tree, project: Sample) -> None:
    """A changed slash command calls for a re-sync, which an upgrade does: the trial does it and says so."""
    tree.change("install/commands/sph-what-next.md", "\n", "\nOne more line.\n")

    trial = tree.run("--project", str(project.main))

    assert trial.steps()["sync"] == "ok"
    sync = trial.lines.index("  ok   sync")
    assert any(
        ".claude/commands/sph-what-next.md" in line for line in trial.lines[sync:] if line.startswith("  note: ")
    )
    assert trial.code == 0, trial.out


# --------------------------------------------------------------------------- #
# A harness that fails
# --------------------------------------------------------------------------- #


def test_a_defect_of_the_harness_fails_its_step(tree: Tree, project: Sample) -> None:
    """Case 1: the tried harness starts the project's verify.sh with a verb it knows, so the brick looks broken."""
    tree.change("scripts/check_project.py", 'UNKNOWN_VERB = "no-such-verb"', 'UNKNOWN_VERB = "check"')
    before = state(project)

    trial = tree.run("--project", str(project.main))

    steps = trial.steps()
    assert steps["check_project"] == "FAIL"
    line = fail_line(trial, "check_project")
    assert line == "  FAIL check_project — exit 1"
    tail = tail_after(trial, line)
    assert 0 < len(tail) <= 15
    assert tail[-1] == "      1 missing"
    assert "missing: scripts/project/verify.sh" in (tree.work / "last.log").read_text(encoding="utf-8")
    assert (steps["check"], steps["tests"]) == ("ok", "ok")
    assert trial.lines[-2] == f"{NAME}: {sum(v == 'FAIL' for v in steps.values())} failed"
    assert trial.lines[-1].startswith("trial: 0 of 1 projects passed — log: ")
    assert trial.code == 1
    assert_left_nothing(tree, project, before)


def test_a_new_demand_fails_without_its_patch_and_passes_with_it(tree: Tree, project: Sample) -> None:
    """Case 2: the tried harness asks every project's rules for one more section; the adaptation is a patch."""
    tree.change("scripts/check_project.py", '"Doc maintenance")', '"Doc maintenance", "Tests")')
    rules = "docs/project/rules.md"
    text = (project.main / rules).read_text(encoding="utf-8")
    before = state(project)

    without = tree.run("--project", str(project.main))
    assert without.steps()["check_project"] == "FAIL"
    assert f'missing: {rules}, section "Tests"' in (tree.work / "last.log").read_text(encoding="utf-8")
    assert not any("the patch changes" in line for line in without.lines)
    assert without.code == 1

    section = '\n## Tests\n\nThe method\'s rule: [SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Tests".\n'
    patch = make_patch(project, tree.trial / "patches", {rules: text + section})
    assert state(project) == before
    adapted = tree.run("--project", str(project.main), "--patch", str(patch))
    assert adapted.steps() == {**dict.fromkeys(STEPS, "ok"), "patch": "ok"}, adapted.out
    assert adapted.lines.index("  ok   patch") == adapted.lines.index("  ok   harness") + 1
    assert adapted.code == 0

    wrong = make_patch(project, tree.trial / "other", {rules: text + section.replace("## Tests", "## Test")})
    misled = tree.run("--project", str(project.main), "--patch", str(wrong))
    assert misled.steps()["check_project"] == "FAIL"
    touched = f"      the patch changes what this step reads: {rules}"
    assert touched in tail_after(misled, fail_line(misled, "check_project"))
    assert misled.steps()["check"] == "ok"
    assert misled.code == 1
    assert_left_nothing(tree, project, before)


def test_a_patch_that_does_not_apply(tree: Tree, project: Sample) -> None:
    patch = broken_patch(tree.root)
    stale_registration(project)
    before = state(project)

    trial = tree.run("--project", str(project.main), "--patch", str(patch))

    assert trial.steps() == {
        "worktree": "ok",
        "harness": "ok",
        "patch": "FAIL",
        **dict.fromkeys(["worktree.sh", *CHECKS], "skipped"),
    }
    assert tail_after(trial, fail_line(trial, "patch"))
    assert trial.code == 1
    assert_left_nothing(tree, project, before)


def test_a_patch_that_moves_a_file_names_its_old_path(tree: Tree, project: Sample) -> None:
    """The patch is applied to the index too: a brick that lists the project's files with git sees the moved one."""
    rules = "docs/project/rules.md"
    verify = "scripts/project/verify.sh"
    listed = 'if [ "$1" = check ]; then git ls-files --error-unmatch RULES.md >/dev/null || exit 1; fi\n'
    files = {"RULES.md": (project.main / rules).read_text(encoding="utf-8"), verify: SAMPLE_BRICKS[verify] + listed}
    patch = make_patch(project, tree.trial / "patches", files, removed=(rules,))
    assert "rename from docs/project/rules.md" in patch.read_text(encoding="utf-8")

    trial = tree.run("--project", str(project.main), "--patch", str(patch))

    assert trial.steps()["check_project"] == "FAIL"
    touched = f"      the patch changes what this step reads: {rules}, {verify}"
    assert touched in tail_after(trial, fail_line(trial, "check_project"))
    assert trial.steps()["check"] == "ok", trial.out
    assert trial.code == 1


def test_a_copy_registered_with_relative_paths_is_unregistered(
    tree: Tree, project: Sample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user's git may register worktrees by relative paths; the trial registers its copy by absolute ones, and
    changes nothing in the project's configuration."""
    stale_registration(project)
    before = state(project)
    for key, value in {"COUNT": "1", "KEY_0": "worktree.useRelativePaths", "VALUE_0": "true"}.items():
        monkeypatch.setenv(f"GIT_CONFIG_{key}", value)
    patch = broken_patch(tree.root)
    for _ in range(2):
        trial = tree.run("--project", str(project.main), "--patch", str(patch))
        assert trial.steps()["worktree"] == "ok", trial.out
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
    tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = tmp_path / "left"
    brick = 'sleep 300 &\necho "$!" >"$SAMPLE_LEFT"\necho "a child left running"\nexit 1\n'
    project = make_project(tmp_path / "project", monkeypatch, files={"scripts/project/worktree.sh": brick})
    monkeypatch.setenv("SAMPLE_LEFT", str(left))

    process = tree.start("--project", str(project.main))
    try:
        out, _ = process.communicate(timeout=120)
    finally:
        process.kill()
        if left.exists():
            kill_group(int(left.read_text(encoding="utf-8")))
    trial = Trial(process.returncode, out, "")
    assert trial.steps()["worktree.sh"] == "FAIL"
    assert "      a child left running" in trial.lines
    assert gone(int(left.read_text(encoding="utf-8"))), "the child the step left still runs"


# --------------------------------------------------------------------------- #
# Interruptions, leftovers, two runs at once
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("sent", "code"), [(signal.SIGINT, 130), (signal.SIGTERM, 143)], ids=["INT", "TERM"])
def test_an_interruption_leaves_nothing(
    tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sent: signal.Signals, code: int
) -> None:
    project = make_project(tmp_path / "project", monkeypatch, files={"scripts/project/verify.sh": WAITING_VERIFY})
    stale_registration(project)
    before = state(project)
    waiting = tmp_path / "waiting"
    monkeypatch.setenv("SAMPLE_WAIT", str(waiting))

    process = tree.start("--project", str(project.main))
    child = wait_for(waiting, process)
    try:
        process.send_signal(sent)
        out, _ = process.communicate(timeout=60)
    finally:
        kill_group(child)
    assert process.returncode == code
    assert gone(child), "the step's child still runs"
    *_, interrupted, last = out.splitlines()
    assert interrupted.startswith(f"trial: interrupted by {sent.name} — log: ")
    assert last == f"trial: 0 of 1 projects passed — log: {tree.work / 'last.log'}"
    assert_left_nothing(tree, project, before)


def test_a_leftover_of_a_killed_run_is_removed(tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = make_project(tmp_path / "project", monkeypatch, files={"scripts/project/verify.sh": WAITING_VERIFY})
    stale_registration(project)
    before = state(project)
    waiting = tmp_path / "waiting"
    monkeypatch.setenv("SAMPLE_WAIT", str(waiting))
    process = tree.start("--project", str(project.main))
    child = wait_for(waiting, process)
    process.kill()
    process.communicate()
    kill_group(child)
    assert (tree.work / NAME).is_dir()
    assert state(project)["worktrees"] != before["worktrees"]

    other = tree.worktree("other")
    trial = other.run("--project", str(project.main))

    assert trial.code == 0, trial.out
    assert_left_nothing(tree, project, before)
    assert_left_nothing(other, project, before)


def test_a_live_run_is_left_alone(tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    waiting_project = make_project(
        tmp_path / "waiting-project", monkeypatch, files={"scripts/project/verify.sh": WAITING_VERIFY}
    )
    project = make_project(tmp_path / "project", monkeypatch)
    waiting = tmp_path / "waiting"
    monkeypatch.setenv("SAMPLE_WAIT", str(waiting))
    process = tree.start("--project", str(waiting_project.main))
    child = wait_for(waiting, process)
    try:
        copy = tree.work / NAME
        log = (tree.work / "last.log").read_bytes()
        assert copy.is_dir()

        again = tree.run("--project", str(project.main))
        assert again.code == 2
        assert "another run" in again.err
        other = tree.worktree("other").run("--project", str(project.main))
        assert other.code == 0, other.out

        assert copy.is_dir()
        assert (tree.work / "last.log").read_bytes() == log
        assert str(copy) in git(waiting_project.main, "worktree", "list").stdout
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=60)
        kill_group(child)
    assert process.returncode == 143


# --------------------------------------------------------------------------- #
# What cannot be tried
# --------------------------------------------------------------------------- #


def test_nothing_to_try(tree: Tree) -> None:
    listing = tree.trial / "projects"
    for written in (False, True):
        if written:
            tree.list_projects("# none yet", "")
        trial = tree.run()
        assert trial.lines == [f"no project to try: list them in {listing}"]
        assert trial.code == 2
        assert not (tree.trial / "work").exists()


def test_a_patch_needs_one_project(tree: Tree, project: Sample, tmp_path: Path) -> None:
    patch = tmp_path / "some.patch"
    patch.write_text("", encoding="utf-8")
    tree.list_projects(project.main, tmp_path / "another")
    two = tree.run("--patch", str(patch))
    assert two.code == 2
    assert "--patch" in two.err
    missing = tree.run("--project", str(project.main), "--patch", str(tmp_path / "no.patch"))
    assert missing.code == 2
    assert "no.patch" in missing.err
    for trial in (two, missing):
        assert trial.out == ""
    assert not (tree.trial / "work").exists()


def test_a_stale_entry_of_the_list(tree: Tree, project: Sample, tmp_path: Path) -> None:
    stale = tmp_path / "moved"
    stale.mkdir()
    tree.list_projects(stale, project.main)

    trial = tree.run()

    assert trial.lines[0] == "moved"
    assert trial.lines[1].startswith("  FAIL worktree — ")
    assert "moved: 1 failed" in trial.lines
    assert f"{NAME}: ok" in trial.lines
    assert trial.lines[-1].startswith("trial: 1 of 2 projects passed — log: ")
    assert trial.code == 1


def test_a_project_that_is_not_a_checkout_is_refused(tree: Tree, tmp_path: Path) -> None:
    trial = tree.run("--project", str(tmp_path))
    assert trial.code == 2
    assert trial.out == ""
    assert "not the root of a git checkout" in trial.err
