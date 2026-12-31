"""What keeps the harness's tests light: the limit on the files that a test leaves, their deletion, and the repository
that tests share with no copy (``SPHarness/docs/harness-tests.md``, "A light test").

The limit and the deletion are pytest's and the conftest's: a small harness of its own runs them, by pytest as a person
runs it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from SPHarness.tests._sample import built_state, make_sample, read_only_state, write_files
from SPHarness.tests.conftest import FILES, run_small_harness

MODULE = "SPHarness/tests/test_writes.py"


def _run(root: Path, body: str) -> subprocess.CompletedProcess[str]:
    write_files(root, {MODULE: f"import pytest\n\n{body}"})
    return run_small_harness(root)


def _leaves(count: int, end: str = "", marker: str = "") -> str:
    """A test that leaves ``count`` files and directories: ``many/deep``, and files in the second."""
    lines = [
        *([marker] if marker else []),
        "def test_writes(tmp_path):",
        "    there = tmp_path / 'many' / 'deep'",
        "    there.mkdir(parents=True)",
        f"    for number in range({count - 2}):",
        "        (there / str(number)).touch()",
        *([f"    {end}"] if end else []),
    ]
    return "\n".join(lines) + "\n"


def test_a_test_that_leaves_too_many_files_ends_in_an_error(small_harness: Path) -> None:
    """Directories count too. The error says all that is needed to correct the test, for its files are deleted."""
    result = _run(small_harness, _leaves(FILES + 1))
    assert result.returncode == 1 and "1 passed, 1 error" in result.stdout, result.stdout
    for said in (str(FILES + 1), str(FILES), "many_files", "many/deep"):
        assert said in result.stdout, said


@pytest.mark.parametrize(
    ("body", "ended"),
    [
        (_leaves(FILES), "1 passed"),
        (_leaves(FILES + 1, marker='@pytest.mark.many_files("its subject")'), "1 passed"),
        # It has its own failure to say.
        pytest.param(
            *(_leaves(FILES + 1, end="assert False"), "1 failed"),
            marks=pytest.mark.many_files("those of the failed test, which are kept"),
        ),
        (_leaves(2, marker="@pytest.mark.many_files"), "1 error"),
        (_leaves(2, marker='@pytest.mark.many_files(" ")'), "1 error"),
    ],
    ids=["at the limit", "a marker and its reason", "a failed test", "no reason", "an empty reason"],
)
def test_the_limit_and_its_marker(small_harness: Path, body: str, ended: str) -> None:
    result = _run(small_harness, body)
    assert f" {ended} in " in result.stdout.splitlines()[-1], result.stdout
    assert ("says why the test needs them" in result.stdout) is (ended == "1 error")


def test_only_a_test_that_failed_in_its_own_body_keeps_its_files(
    small_harness: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = "\n".join(
        [
            "def test_passed(tmp_path):",
            "    (tmp_path / 'written').touch()",
            "def test_failed(tmp_path):",
            "    (tmp_path / 'written').touch()",
            "    assert False",
        ]
    )
    there = tmp_path / "files"
    monkeypatch.setenv("PYTEST_ADDOPTS", f"--basetemp={there}")
    result = _run(small_harness, f"{body}\n")
    assert "1 failed, 1 passed" in result.stdout, result.stdout
    # But for the links to the last directory of each name, which pytest makes.
    assert sorted(each.parent.name for each in there.glob("test_*/written") if not each.parent.is_symlink()) == [
        "test_failed0"
    ]


def _read_only(monkeypatch: pytest.MonkeyPatch) -> Path:
    def build(work: Path) -> None:
        make_sample(work, monkeypatch)

    return read_only_state(built_state("light-tests", build), monkeypatch)[0] / "repo"


@pytest.mark.parametrize("what", ["a new file", "a tracked file", "a commit", "a branch"])
def test_nothing_can_be_written_in_the_repository_that_tests_share(monkeypatch: pytest.MonkeyPatch, what: str) -> None:
    """The next test that takes it finds it as it was; what only reads it works there."""

    def git(*args: str, check: bool = True) -> str:
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=check).stdout

    repo = _read_only(monkeypatch)
    before = git("for-each-ref"), git("status", "--porcelain")
    if what.endswith("file"):
        with pytest.raises(PermissionError):
            (repo / ("new.txt" if what == "a new file" else "README.md")).write_text("mine\n")
    else:
        command = ["commit", "-q", "--allow-empty", "-m", "mine"] if what == "a commit" else ["branch", "mine"]
        with pytest.raises(subprocess.CalledProcessError):
            git(*command)
    assert _read_only(monkeypatch) == repo
    assert (git("for-each-ref"), git("status", "--porcelain")) == before
    assert before[1] == "" and git("remote", "get-url", "origin").strip() == str(repo.parent / "origin.git")
    assert git("ls-remote", "origin", "trunk") != ""
