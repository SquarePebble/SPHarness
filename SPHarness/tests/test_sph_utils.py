"""Tests for SPHarness/scripts/utils.py workflow helper functions."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS

# Add SPHarness/scripts to path so we can import utils
sys.path.insert(0, str(HARNESS_SCRIPTS))

from utils import atomic_write, find_pr_for_branch, get_changed_files  # type: ignore[import-not-found]  # noqa: E402

# --- find_pr_for_branch tests ---


def test_find_pr_for_branch_found(monkeypatch):
    """Returns PR info when a PR exists for the branch."""

    def fake_run(cmd, **kwargs):
        result = MagicMock(returncode=0, stderr="")
        result.stdout = json.dumps([{"number": 42, "url": "https://github.com/org/repo/pull/42", "state": "OPEN"}])
        return result

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = find_pr_for_branch("SMP_51")
    assert result is not None
    assert result["pr_number"] == 42
    assert result["url"] == "https://github.com/org/repo/pull/42"


def test_find_pr_for_branch_finds_one_from_the_users_fork(monkeypatch):
    """A clone of a fork opens its pull requests upstream; the documents of an epic never take one from a fork."""
    import utils  # type: ignore[import-not-found]

    answer = json.dumps([{"number": 42, "url": "https://github.com/org/repo/pull/42", "isCrossRepository": True}])
    monkeypatch.setattr(utils, "run", lambda cmd, **_kwargs: subprocess.CompletedProcess(cmd, 0, answer, ""))
    found = utils.find_pr_for_branch("SMP_51")
    assert found is not None and found["pr_number"] == 42
    assert utils.open_pr("SMP-47-docs") is None


def test_find_pr_for_branch_gh_error(monkeypatch):
    """Returns None on gh CLI error."""

    def fake_run(cmd, **kwargs):
        result = MagicMock(returncode=1, stdout="", stderr="not found")
        return result

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = find_pr_for_branch("SMP_51")
    assert result is None


# --- get_changed_files tests ---


def test_get_changed_files_diffs_against_the_base_on_origin(monkeypatch):
    """The diff is against ``origin/<base>``, which a local branch of that name may not exist for."""
    seen = []

    def fake_run(cmd, **kwargs):
        seen.append(cmd)
        return MagicMock(returncode=0, stdout="a.py\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert get_changed_files("beta-test") == ["a.py"]
    assert seen == [["git", "diff", "--name-only", "origin/beta-test...HEAD"]]


def test_get_changed_files_git_error(monkeypatch):
    """Returns empty list on git error."""

    def fake_run(cmd, **kwargs):
        result = MagicMock(returncode=1, stdout="", stderr="error")
        return result

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = get_changed_files("trunk")
    assert result == []


# --- atomic_write tests ---


def test_atomic_write_writes_the_text_with_a_plain_files_mode(tmp_path):
    import os

    target = tmp_path / "new" / "dir" / "out.json"
    atomic_write(target, "{}\n")
    assert target.read_text(encoding="utf-8") == "{}\n"
    umask = os.umask(0)
    os.umask(umask)
    assert target.stat().st_mode & 0o777 == 0o666 & ~umask
    assert sorted(p.name for p in target.parent.iterdir()) == ["out.json"]


def test_atomic_write_leaves_no_temporary_file_on_failure(tmp_path, monkeypatch):
    import os

    def boom(src, dst):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="replace failed"):
        atomic_write(tmp_path / "out.json", "{}")
    assert list(tmp_path.iterdir()) == []


def test_atomic_write_puts_its_temporary_file_where_it_is_told(tmp_path, monkeypatch):
    """A file that a crash would leave there is never taken for one of the target's directory."""
    import os

    target, aside = tmp_path / "documents" / "ledger.json", tmp_path / "aside"
    aside.mkdir()
    seen = []
    real = os.replace

    def replace(src, dst):
        seen.append(Path(src).parent)
        real(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    atomic_write(target, "{}\n", tmp_dir=aside)
    assert (seen, target.read_text(encoding="utf-8")) == ([aside], "{}\n")
    assert list(aside.iterdir()) == []


def test_a_command_past_the_time_limit_is_killed() -> None:
    """In the block alone."""
    import utils  # type: ignore[import-not-found]

    with utils.time_limit(0.2), pytest.raises(subprocess.TimeoutExpired):
        utils.run(["sleep", "30"])
    assert utils.run(["sleep", "0.3"]).returncode == 0


@pytest.mark.parametrize("content", ["not json", "[]", '{"a": 2}', "[" * 100_000])
def test_a_file_of_the_harness_that_cannot_be_used_is_named(tmp_path: Path, content: str) -> None:
    import utils  # type: ignore[import-not-found]

    path = tmp_path / "file.json"
    assert utils.read_object(path, {"a": 0}, lambda _: False) == {"a": 0}
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="file.json"):
        utils.read_object(path, {}, lambda found: found.get("a") == 1)
    path.write_text('{"a": 1}', encoding="utf-8")
    assert utils.read_object(path, {}, lambda found: found.get("a") == 1) == {"a": 1}
