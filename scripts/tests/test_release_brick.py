"""The release step, ``scripts/project/release.sh``, and its dry run, ``scripts/project/release_dry_run.sh``: the
harness tried on every listed project before the version is published, the version put back when the trial does not
pass.

Every brick runs in the test's isolated environment, as ``Tree.start`` runs the trial: never through
``conftest.run``, whose ``HOME`` is the machine's, so that no trial of a test waits for the lock of the run that
started the tests.
"""

from __future__ import annotations

import signal
from pathlib import Path

import pytest
from _trial import WAITING_VERIFY, Tree, Trial, git, gone, kill_group, make_project, wait_for

from SPHarness.tests._sample import Sample

RELEASE = "scripts/project/release.sh"
DRY_RUN = "scripts/project/release_dry_run.sh"
NEW = "2026.12.18.2"
NAME = "repo"
LIST_KEY = '"trial_projects"'


def brick(tree: Tree, name: str, *args: str) -> Trial:
    return tree.run_command("bash", name, *args)


def version(tree: Tree) -> bytes | None:
    path = tree.harness / "VERSION"
    return path.read_bytes() if path.exists() else None


def with_version(tree: Tree) -> bytes:
    """The tree's harness at a published version, committed."""
    (tree.harness / "VERSION").write_text("2026.12.01.1\n", encoding="utf-8")
    git(tree.root, "add", "SPHarness/VERSION")
    git(tree.root, "commit", "-q", "-m", "a version")
    return b"2026.12.01.1\n"


def changed(tree: Tree) -> list[str]:
    """The paths that git sees changed in the tree."""
    return [line[3:] for line in git(tree.root, "status", "--porcelain", "--untracked-files=all").stdout.splitlines()]


def is_trial_line(line: str, tree: Tree) -> bool:
    return line.startswith("trial: ") and line.endswith(f" — log: {tree.work / 'last.log'}")


# --------------------------------------------------------------------------- #
# The release step
# --------------------------------------------------------------------------- #


def test_a_trial_that_passes_lets_the_version_out(tree: Tree, project: Sample) -> None:
    tree.list_projects(project.main)

    result = brick(tree, RELEASE, NEW)

    assert result.code == 0, result.out + result.err
    assert version(tree) == f"{NEW}\n".encode()
    assert changed(tree) == ["SPHarness/VERSION"]
    [verdict, trial] = result.lines
    assert verdict == f"{NAME}: ok"
    assert trial == f"trial: 1 of 1 projects passed — log: {tree.work / 'last.log'}"


def test_a_trial_that_fails_refuses_the_release(tree: Tree, project: Sample) -> None:
    """The tried harness starts the project's verify.sh with a verb it knows: the project's checks fail."""
    before = with_version(tree)
    tree.change("scripts/check_project.py", 'UNKNOWN_VERB = "no-such-verb"', 'UNKNOWN_VERB = "check"')
    tree.list_projects(project.main)

    result = brick(tree, RELEASE, NEW)

    assert result.code == 1, result.out + result.err
    assert version(tree) == before
    assert "SPHarness/VERSION" not in changed(tree)
    verdict, *failed, trial = result.lines
    assert verdict == f"{NAME}: {len(failed)} failed"
    assert "  FAIL check_project — exit 1" in failed
    assert all(line.startswith("  FAIL ") for line in failed)
    assert is_trial_line(trial, tree)
    assert trial.startswith("trial: 0 of 1 projects passed")


def test_a_failure_leaves_no_version_when_there_was_none(tree: Tree, project: Sample, tmp_path: Path) -> None:
    moved = tmp_path / "moved"
    moved.mkdir()
    tree.list_projects(moved, project.main)
    assert version(tree) is None

    result = brick(tree, RELEASE, NEW)

    assert result.code == 1
    assert version(tree) is None
    assert result.lines[0] == "moved: 1 failed"
    assert result.lines[1].startswith("  FAIL worktree — ")
    assert result.lines[2] == f"{NAME}: ok"
    assert is_trial_line(result.lines[3], tree)
    assert len(result.lines) == 4


def test_a_trial_that_crashes_says_why(tree: Tree, project: Sample, tmp_path: Path) -> None:
    """The copies' place cannot be made: the trial stops on an error that it did not foresee."""
    before = with_version(tree)
    (tmp_path / "temp" / "sph-trial").write_text("not a directory\n", encoding="utf-8")
    tree.list_projects(project.main)

    result = brick(tree, RELEASE, NEW)

    assert result.code == 1, result.out + result.err
    assert version(tree) == before
    error, trial = result.lines
    assert error.startswith("error: ") and "sph-trial" in error, error
    assert is_trial_line(trial, tree)
    assert "Traceback" in (tree.work / "last.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("settings", [None, '{"trial_projects": []}', '{"trial_projects": ["a/relative/path"]}'])
def test_no_list_refuses_the_release(tree: Tree, settings: str | None) -> None:
    before = with_version(tree)
    if settings is not None:
        tree.settings.parent.mkdir(parents=True, exist_ok=True)
        tree.settings.write_text(settings, encoding="utf-8")

    result = brick(tree, RELEASE, NEW)

    assert result.code == 1
    assert str(tree.settings) in result.out
    if settings != '{"trial_projects": ["a/relative/path"]}':
        assert LIST_KEY in result.out
    assert version(tree) == before
    assert changed(tree) == []
    assert not (tree.trial / "work").exists()


def test_a_stopped_release_puts_the_version_back(tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = make_project(tmp_path / "project", monkeypatch, files={"scripts/project/verify.sh": WAITING_VERIFY})
    waiting = tmp_path / "waiting"
    monkeypatch.setenv("SAMPLE_WAIT", str(waiting))
    before = with_version(tree)
    tree.list_projects(project.main)

    process = tree.start_command("bash", RELEASE, NEW)
    child = wait_for(waiting, process)
    try:
        assert version(tree) == f"{NEW}\n".encode()
        process.send_signal(signal.SIGTERM)
        out, err = process.communicate(timeout=120)
        stopped = gone(child)
    finally:
        kill_group(child)

    assert process.returncode == 1, out + err
    assert version(tree) == before
    assert stopped, "the project's tests still run"
    assert not (tree.copies / NAME).exists()
    assert "trial: interrupted by SIGTERM" in out
    # The trial is over: the tree's lock and the machine's are free, a new trial of the tree runs at once.
    moved = tmp_path / "moved"
    moved.mkdir()
    tree.list_projects(moved)
    again = tree.run()
    assert again.code == 1, again.out + again.err
    assert "moved: 1 failed" in again.lines


@pytest.mark.parametrize("name", [RELEASE, DRY_RUN])
def test_a_brick_that_cannot_run(tree: Tree, project: Sample, name: str) -> None:
    before = with_version(tree)
    tree.list_projects(project.main)

    missing = brick(tree, name)
    assert missing.code == 2
    assert "Usage" in missing.err

    (tree.root / ".sph" / "venv" / "bin" / "python").unlink()
    no_python = brick(tree, name, NEW)
    assert no_python.code == 2
    assert "harness_env.py --setup" in no_python.err

    assert version(tree) == before
    assert changed(tree) == []
    assert not (tree.trial / "work").exists()


# --------------------------------------------------------------------------- #
# Its dry run
# --------------------------------------------------------------------------- #


def test_the_dry_run_says_the_trial_will_run(tree: Tree, tmp_path: Path) -> None:
    tree.list_projects(tmp_path / "one", tmp_path / "two")

    result = brick(tree, DRY_RUN, NEW)

    assert result.code == 0, result.out + result.err
    [line] = result.lines
    assert " 2 projects " in line
    assert str(tree.settings) in line
    assert version(tree) is None
    assert changed(tree) == []
    assert not (tree.trial / "work").exists()


@pytest.mark.parametrize("settings", [None, '{"trial_projects": ["a/relative/path"]}'])
def test_the_dry_run_refuses_without_a_list(tree: Tree, settings: str | None) -> None:
    if settings is not None:
        tree.settings.parent.mkdir(parents=True, exist_ok=True)
        tree.settings.write_text(settings, encoding="utf-8")

    result = brick(tree, DRY_RUN, NEW)

    assert result.code == 1
    assert str(tree.settings) in result.out
    assert changed(tree) == []
