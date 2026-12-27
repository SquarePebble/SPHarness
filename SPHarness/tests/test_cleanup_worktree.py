"""Tests for ``SPHarness/scripts/cleanup_worktree.py`` — the worktree removal.

The script un-registers and deletes a task's linked worktree, and never
touches its branch. Ownership is proven against the main worktree's
registration before anything is removed: the main checkout, a
subdirectory, an unrelated clone or an unprovable path is refused. The
main worktree is resolved with a fallback, since the process cwd (often
the worktree itself) may be gone.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_NAMES, make_sample

SCRIPT = HARNESS_SCRIPTS / "cleanup_worktree.py"
BRANCH = SAMPLE_NAMES.branch(77)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def main_and_worktree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """The sample's main checkout, on its base, its settings tracked, and a linked worktree of the task ``BRANCH``; git
    isolated."""
    sample = make_sample(tmp_path, monkeypatch)
    work = sample.worktrees / BRANCH
    _git(sample.main, "worktree", "add", "-q", "-b", BRANCH, str(work))
    return sample.main, work


def _branches(main: Path) -> list[str]:
    return _git(main, "branch", "--format=%(refname:short)").split()


def _run_main(monkeypatch: pytest.MonkeyPatch, capsys, argv: list[str]) -> dict:
    import cleanup_worktree

    monkeypatch.setattr("sys.argv", ["cleanup_worktree.py", *argv])
    cleanup_worktree.main()
    return json.loads(capsys.readouterr().out)


def _refused(monkeypatch: pytest.MonkeyPatch, capsys, work: Path) -> tuple[int, dict]:
    """The removal of ``work``, which fails: its exit code and its error."""
    with pytest.raises(SystemExit) as stopped:
        _run_main(monkeypatch, capsys, ["--work-dir", str(work), "--issue", "77", "--force"])
    out = json.loads(capsys.readouterr().out)
    assert list(out) == ["error", "detail"]
    return int(stopped.value.code or 0), out


def test_removal_keeps_the_branch(main_and_worktree, monkeypatch, capsys) -> None:
    """The removal's JSON, key for key; the branch stays."""
    main, work = main_and_worktree
    monkeypatch.chdir(main)
    out = _run_main(monkeypatch, capsys, ["--work-dir", str(work), "--issue", "77", "--force"])
    assert out == {
        "status": "removed",
        "worktree_path": str(work),
        "worktree_remove_error": None,
        "branch_deleted": False,
        "branch_delete_error": None,
        "branch_absent": False,
        "message": "Worktree SMP_77 fully cleaned up.",
    }
    assert not work.exists()
    assert BRANCH in _branches(main)


def test_launched_from_inside_the_worktree_still_removes_it(main_and_worktree) -> None:
    """Process cwd == work_dir: the main worktree is resolved before removal."""
    main, work = main_and_worktree
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--work-dir", str(work), "--issue", "77", "--force"],
        cwd=work,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["status"] == "removed", out
    assert out["message"] == f"Worktree {BRANCH} fully cleaned up."
    assert not work.exists()
    assert BRANCH in _branches(main)


@pytest.mark.real_task_names
def test_dir_gone_errors(main_and_worktree, monkeypatch, capsys) -> None:
    """A missing dir is a bad argument: the stop of every script, exit 2."""
    import shutil

    main, work = main_and_worktree
    monkeypatch.chdir(main)
    shutil.rmtree(work)
    code, out = _refused(monkeypatch, capsys, work)
    assert (code, out["error"]) == (2, "directory not found") and str(work) in out["detail"]


# --- Never rmtree the main checkout or an unregistered path ------------------


def test_refuses_an_unrelated_clone(main_and_worktree, monkeypatch, capsys) -> None:
    """An unrelated clone that happens to be on the task branch is not registered in this
    repo's worktree list — refuse."""
    main, work = main_and_worktree
    other = main.parent / "unrelated"
    other.mkdir()
    _git(other, "init", "-q", "-b", SAMPLE_BASE)
    (other / "a.txt").write_text("x\n")
    _git(other, "add", ".")
    _git(other, "commit", "-q", "-m", "init")
    _git(other, "checkout", "-q", "-b", BRANCH)
    monkeypatch.chdir(main)  # the process runs from THIS repo's main checkout
    code, out = _refused(monkeypatch, capsys, other)
    assert code == 1 and "not a registered linked worktree" in out["detail"]
    assert other.exists()


# --- remove_worktree is itself a gatekeeper ----------------------------------


def test_remove_worktree_refuses_the_main_checkout(main_and_worktree, monkeypatch) -> None:
    import cleanup_worktree

    main, _work = main_and_worktree
    monkeypatch.chdir(main)
    error = cleanup_worktree.remove_worktree(main)
    assert error is not None and "main checkout" in error
    assert main.exists() and (main / ".git").exists()


def test_remove_worktree_refuses_an_unregistered_path(main_and_worktree, monkeypatch) -> None:
    import cleanup_worktree

    main, work = main_and_worktree
    sub = work / "sub"
    sub.mkdir()
    monkeypatch.chdir(main)
    error = cleanup_worktree.remove_worktree(sub)
    assert error is not None and "not a registered linked worktree" in error
    assert sub.exists()


def test_remove_worktree_refuses_an_unreadable_registration(main_and_worktree, monkeypatch) -> None:
    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)
    monkeypatch.setattr(cleanup_worktree, "_registered_branch", lambda mw, wd: ("unreadable", None))
    error = cleanup_worktree.remove_worktree(work)
    assert error is not None and "unreadable" in error
    assert work.exists()


def test_remove_worktree_refuses_when_main_undeterminable(main_and_worktree, monkeypatch) -> None:
    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)

    def boom():
        raise RuntimeError("No git worktrees found")

    # remove_worktree resolves the main worktree via the fallback.
    monkeypatch.setattr(cleanup_worktree, "_main_worktree_or_fallback", boom)
    error = cleanup_worktree.remove_worktree(work)
    assert error is not None and "Could not determine main worktree" in error
    assert work.exists()


# --- The main-worktree fallback resolves from the script's own location ------


def test_main_worktree_or_fallback_uses_script_location(main_and_worktree, monkeypatch) -> None:
    """When the cwd lookup fails, the fallback anchors at the script's repo, from any of its checkouts."""
    import cleanup_worktree

    def boom():
        raise RuntimeError("cwd gone")

    monkeypatch.setattr(cleanup_worktree, "get_main_worktree", boom)
    main, work = main_and_worktree
    for checkout in (main, work):
        script = checkout / "SPHarness" / "scripts" / "cleanup_worktree.py"
        monkeypatch.setattr(cleanup_worktree, "__file__", str(script))
        assert cleanup_worktree._main_worktree_or_fallback().resolve() == main.resolve()


def test_main_worktree_or_fallback_reraises_when_both_fail(monkeypatch) -> None:
    """If the fallback listing also fails, the original error propagates."""
    import cleanup_worktree

    def boom():
        raise RuntimeError("boom-original")

    monkeypatch.setattr(cleanup_worktree, "get_main_worktree", boom)
    real_run = subprocess.run

    def fake_run(cmd, *a, **k):
        if "worktree" in cmd and "list" in cmd:
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="fatal")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(cleanup_worktree.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="boom-original"):
        cleanup_worktree._main_worktree_or_fallback()


# --- _registered_branch compares resolved paths ------------------------------


def test_registered_branch_resolves_symlinked_paths(main_and_worktree, tmp_path) -> None:
    """A path reaching the worktree through a symlink still matches its
    registration (byte-different string, same resolved directory)."""
    import cleanup_worktree

    main, work = main_and_worktree
    alias = tmp_path / "alias"
    alias.symlink_to(work.parent)  # alias -> <repo>-worktrees
    via_link = alias / work.name
    assert str(via_link) != str(work)
    kind, branch = cleanup_worktree._registered_branch(main, via_link)
    assert kind == "branch" and branch == BRANCH


# --- A leftover dir from a partially failed remove is retryable --------------


def test_leftover_dir_after_failed_remove_is_cleaned_on_retry(main_and_worktree, monkeypatch, capsys) -> None:
    """A partially failed ``git worktree remove`` can drop the
    registration (and its admin dir) yet leave the worktree directory — with its
    ``.git`` file — behind. A re-run recognises that leftover via its ``.git``
    file's gitdir and removes it (no ``git worktree remove``).

    The leftover state is built deterministically: relying on git's
    partial-failure order — which subdir it deletes before hitting a locked one —
    is platform- and version-dependent (macOS kept ``.git``, the Linux CI runner
    deleted it first), so instead we save the ``.git`` file, run a real successful
    ``git worktree remove --force``, then recreate exactly the surviving state."""
    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)
    # Save the worktree's .git file, then remove the worktree for real. This
    # succeeds and prunes both the admin dir and the directory itself.
    saved_dotgit = (work / ".git").read_text()
    subprocess.run(
        ["git", "-C", str(main), "worktree", "remove", str(work), "--force"],
        check=True,
        capture_output=True,
    )
    common = cleanup_worktree._git_common_dir(main)
    assert common is not None
    admin = Path(common) / "worktrees" / BRANCH
    # Recreate exactly the leftover a partial failure would leave: the directory
    # with its original .git file plus a content file, registration dropped and
    # admin dir gone.
    work.mkdir(parents=True, exist_ok=True)
    (work / ".git").write_text(saved_dotgit)
    (work / "leftover.txt").write_text("x\n")
    assert cleanup_worktree._registered_branch(main, work)[0] == "absent"
    assert not admin.exists()
    # The re-run proves the leftover is ours and removes it (no git worktree remove).
    out = _run_main(monkeypatch, capsys, ["--work-dir", str(work), "--issue", "77", "--force"])
    assert out["status"] == "removed", out
    assert not work.exists()


def test_absent_leftover_with_foreign_gitdir_is_refused(main_and_worktree, monkeypatch, capsys) -> None:
    """An 'absent' dir whose ``.git`` gitdir points into another repo is
    not ours — refuse and leave it (and its contents) intact."""
    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)
    subprocess.run(
        ["git", "-C", str(main), "worktree", "remove", str(work), "--force"],
        check=True,
        capture_output=True,
    )
    work.mkdir(parents=True, exist_ok=True)
    other = main.parent / "elsewhere"
    (work / ".git").write_text(f"gitdir: {other}/.git/worktrees/SMP_77\n")
    (work / "keep.txt").write_text("keep\n")
    error = cleanup_worktree.remove_worktree(work)
    assert error is not None and "not a registered linked worktree" in error
    assert work.exists() and (work / "keep.txt").exists()


# --- A plain-``mv``'d worktree keeps a live admin dir → refuse ---------------


def test_mvd_worktree_with_live_admin_dir_is_refused(main_and_worktree, monkeypatch, capsys) -> None:
    """A worktree relocated with plain ``mv`` (not ``git worktree move``)
    keeps a *live* admin dir registered under its old path. Its new path looks
    unregistered ('absent') and its ``.git`` gitdir still resolves under this
    repo's ``worktrees/``, so the gitdir alone would prove it ours and rmtree it.
    The admin dir still existing must refuse it, preserving its uncommitted
    work."""
    main, work = main_and_worktree
    monkeypatch.chdir(main)
    (work / "wip.txt").write_text("precious\n")  # uncommitted work we must not lose
    moved = work.parent / "SMP_77_moved"
    work.rename(moved)  # plain mv: <common>/worktrees/SMP_77 admin dir stays live
    # sanity: the moved path is unregistered, its .git still points into our repo
    assert cleanup_worktree_module()._registered_branch(main, moved)[0] == "absent"
    assert _refused(monkeypatch, capsys, moved)[0] == 1
    assert moved.exists() and (moved / "wip.txt").read_text() == "precious\n"


def cleanup_worktree_module():
    import cleanup_worktree

    return cleanup_worktree


# --- The defensive branches of the leftover path -----------------------------


def test_leftover_rmtree_failure_is_reported(main_and_worktree, monkeypatch) -> None:
    """The leftover path reports an rmtree failure instead of
    swallowing it (``remove_worktree`` lines ~128-132)."""
    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)
    monkeypatch.setattr(cleanup_worktree, "_registered_branch", lambda mw, wd: ("absent", None))
    monkeypatch.setattr(cleanup_worktree, "_abandoned_worktree_gitdir", lambda mw, wd: True)
    monkeypatch.setattr(cleanup_worktree, "_prune_worktrees", lambda mw: None)

    def boom(*_a, **_k):
        raise OSError("locked subtree")

    monkeypatch.setattr(cleanup_worktree.shutil, "rmtree", boom)
    error = cleanup_worktree.remove_worktree(work)
    assert error is not None and "shutil.rmtree failed" in error and "locked subtree" in error
    assert work.exists()


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root can read a 000 file, so the unreadable-.git branch can't be provoked",
)
def test_abandoned_gitdir_rejects_an_unreadable_dotgit(main_and_worktree, tmp_path) -> None:
    """An unreadable ``.git`` file returns False (lines ~347-349)."""
    import cleanup_worktree

    main, _work = main_and_worktree
    d = tmp_path / "unreadable"
    d.mkdir()
    dotgit = d / ".git"
    dotgit.write_text("gitdir: /somewhere\n")
    os.chmod(dotgit, 0o000)
    try:
        assert cleanup_worktree._abandoned_worktree_gitdir(main, d) is False
    finally:
        os.chmod(dotgit, 0o644)


def test_abandoned_gitdir_rejects_missing_and_empty_gitdir(main_and_worktree, tmp_path) -> None:
    """A ``.git`` file with no ``gitdir:`` line and one with an empty value both return False."""
    import cleanup_worktree

    main, _work = main_and_worktree
    no_line = tmp_path / "no_line"
    no_line.mkdir()
    (no_line / ".git").write_text("something: else\n")
    assert cleanup_worktree._abandoned_worktree_gitdir(main, no_line) is False

    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / ".git").write_text("gitdir:   \n")
    assert cleanup_worktree._abandoned_worktree_gitdir(main, empty) is False


# --- A listing or a removal that fails ---------------------------------------


def test_registered_branch_reports_unreadable_when_list_fails(main_and_worktree, monkeypatch) -> None:
    """A failing ``git worktree list --porcelain`` maps to 'unreadable'."""
    import cleanup_worktree

    main, work = main_and_worktree
    real_run = subprocess.run

    def fake_run(cmd, *a, **k):
        if cmd[:1] == ["git"] and "worktree" in cmd and "list" in cmd:
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="fatal")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(cleanup_worktree.subprocess, "run", fake_run)
    kind, branch = cleanup_worktree._registered_branch(main, work)
    assert kind == "unreadable" and branch is None


def test_remove_worktree_reports_a_git_remove_failure_with_dir_present(main_and_worktree, monkeypatch) -> None:
    """git worktree remove fails and the dir is still present — the error is
    returned (the rmtree fallback also fails), nothing silently dropped."""
    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)
    real_run = subprocess.run

    def fake_run(cmd, *a, **k):
        if cmd[:1] == ["git"] and "worktree" in cmd and "remove" in cmd:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="fatal: cannot remove")
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(cleanup_worktree.subprocess, "run", fake_run)

    def failing_rmtree(*_a, **_k):
        raise OSError("nope")

    monkeypatch.setattr(cleanup_worktree.shutil, "rmtree", failing_rmtree)
    error = cleanup_worktree.remove_worktree(work)
    assert error is not None
    assert "cannot remove" in error and "rmtree failed" in error
    assert work.exists()


# --- The task path: rmtree succeeded but remove_worktree flagged an error ----


def test_removal_error_with_dir_gone_reports_removed_task_path(main_and_worktree, monkeypatch, capsys) -> None:
    """When remove_worktree reports an error but the dir is actually
    gone, prune the stale registration and report ``removed`` with the error
    noted."""
    import shutil

    import cleanup_worktree

    main, work = main_and_worktree
    monkeypatch.chdir(main)

    def fake_remove(wd):
        shutil.rmtree(wd)  # the dir really is gone, registration left stale
        return "git worktree remove hiccup"

    monkeypatch.setattr(cleanup_worktree, "remove_worktree", fake_remove)
    out = _run_main(monkeypatch, capsys, ["--work-dir", str(work), "--issue", "77", "--force"])
    assert out["status"] == "removed"
    assert out["worktree_remove_error"] == "git worktree remove hiccup"
    # the stale registration was pruned
    listing = _git(main, "worktree", "list", "--porcelain")
    assert str(work) not in listing
