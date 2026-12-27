"""Tests for SPHarness/scripts/utils.py workflow helper functions."""

from __future__ import annotations

import json
import re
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


def _fork_pr(number: int, owner: str | None) -> dict:
    return {
        "number": number,
        "url": f"https://github.com/org/repo/pull/{number}",
        "isCrossRepository": True,
        "headRepositoryOwner": None if owner is None else {"login": owner},
    }


def _github(monkeypatch, prs: list[dict], address: str | None):
    """``utils``, where ``gh pr list`` answers ``prs`` and ``address`` is the one of ``origin``."""
    import utils  # type: ignore[import-not-found]

    def run(cmd, **_kwargs):
        if cmd[0] == "gh":
            return subprocess.CompletedProcess(cmd, 0, json.dumps(prs), "")
        return subprocess.CompletedProcess(cmd, 0 if address else 2, f"{address or ''}\n", "")

    monkeypatch.setattr(utils, "run", run)
    return utils


@pytest.mark.parametrize(
    "address",
    [
        "https://github.com/me/sample.git",
        "https://github.com/ME/sample/",
        "git@github.com:Me/sample.git",
        "ssh://git@github.com/me/sample",
    ],
)
def test_find_pr_for_branch_finds_one_from_the_users_fork(monkeypatch, address):
    """A clone of a fork opens its pull requests upstream, where a stranger may use the same branch name; the documents
    of an epic never take one from a fork."""
    utils = _github(monkeypatch, [_fork_pr(43, "stranger"), _fork_pr(44, None), _fork_pr(42, "me")], address)
    found = utils.find_pr_for_branch("SMP_51")
    assert found is not None and found["pr_number"] == 42
    assert utils.open_pr("SMP-47-docs") is None


def test_a_strangers_pull_request_is_none_of_the_branch(monkeypatch):
    utils = _github(monkeypatch, [_fork_pr(43, "stranger")], "https://github.com/me/sample.git")
    assert utils.open_pr("SMP_51", forks=True) is None


@pytest.mark.parametrize("address", [None, "sample.git", "https://github.com/sample.git"])
def test_a_fork_that_cannot_be_told_from_a_strangers_is_not_none(monkeypatch, address):
    """The address of ``origin`` gives no owner: nobody may read "no pull request"."""
    utils = _github(monkeypatch, [_fork_pr(43, "stranger")], address)
    with pytest.raises(utils.PrReadError):
        utils.open_pr("SMP_51", forks=True)
    utils = _github(monkeypatch, [], address)
    assert utils.open_pr("SMP_51", forks=True) is None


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
        seen.append(Path(src))
        real(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    atomic_write(target, "{}\n", tmp_dir=aside)
    [temporary] = seen
    assert (temporary.parent, target.read_text(encoding="utf-8")) == (aside, "{}\n")
    # The name that the ignore rules know, whatever the directory.
    assert re.fullmatch(r"ledger\.json\..+\.tmp", temporary.name)
    assert list(aside.iterdir()) == []


def test_atomic_write_gives_the_mode_asked_for(tmp_path):
    """To a new file and to one that has another mode, whatever the umask."""
    target = tmp_path / "out.json"
    for mode in (0o600, 0o664):
        atomic_write(target, "{}\n", mode=mode)
        assert target.stat().st_mode & 0o777 == mode


@pytest.mark.parametrize("mode", [None, 0o640])
def test_atomic_write_leaves_the_file_private_when_its_mode_cannot_be_set(tmp_path, monkeypatch, mode):
    """A disk that refuses ``chmod`` can still be written, and exposes nothing."""
    import os

    def refuse(*_args, **_kwargs):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(os, "chmod", refuse)
    target = tmp_path / "out.json"
    atomic_write(target, "{}\n", mode=mode)
    assert target.read_text(encoding="utf-8") == "{}\n"
    assert target.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.iterdir()) == [target]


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
