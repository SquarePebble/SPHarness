"""Tests for ``SPHarness/scripts/utils.py`` additions made by factory tasks.

Factory-classified on purpose (``SPHarness/tests/``), like ``SPHarness/tests/test_sph_utils.py``,
the older tests of the same module.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import write_files
from SPHarness.tests.conftest import write_harness_python


def test_run_env_is_merged_over_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    """``env=`` overlays the given keys on ``os.environ`` — never replaces it."""
    import utils

    monkeypatch.setenv("SAMPLE_UTILS_BASE", "kept")
    monkeypatch.setenv("SAMPLE_UTILS_OVERRIDE", "old")
    result = utils.run(
        [
            sys.executable,
            "-c",
            "import os; print(os.environ['SAMPLE_UTILS_BASE'], "
            "os.environ['SAMPLE_UTILS_OVERRIDE'], os.environ['SAMPLE_UTILS_NEW'])",
        ],
        env={"SAMPLE_UTILS_OVERRIDE": "new", "SAMPLE_UTILS_NEW": "added"},
    )
    assert result.stdout.split() == ["kept", "new", "added"]


@pytest.mark.parametrize(
    ("branch", "expected"),
    [("SMP_369", 369), ("trunk", None)],
)
def test_get_issue_from_branch_accepts_only_pure_digits(branch: str, expected: int | None) -> None:
    """Only ``<prefix>_<digits>`` names an issue, as in ``change_set.task_issue``."""
    import utils

    assert utils.get_issue_from_branch(branch) == expected


def test_the_render_of_the_agents_in_a_hostile_project(tmp_path: Path, hostile_project: Path) -> None:
    """Another checkout's own renderer, which needs the packages of the harness."""
    import utils

    write_harness_python(tmp_path)
    check = "import sys\nimport jinja2, yaml\nsys.exit(0 if sys.argv[1] == '--work-dir' else 'its arguments')\n"
    write_files(tmp_path, {"SPHarness/scripts/render_agents.py": check})
    assert utils.render_agents(tmp_path) is None


def _gh_answers(
    monkeypatch: pytest.MonkeyPatch, stdout: str, returncode: int = 0
) -> list[tuple[list[str], dict[str, Any]]]:
    """Make ``utils.run`` answer every command with ``stdout``; return the recorded calls."""
    import utils

    calls: list[tuple[list[str], dict[str, Any]]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((list(cmd), kwargs))
        return subprocess.CompletedProcess(cmd, returncode, stdout, "gh: boom")

    monkeypatch.setattr(utils, "run", fake_run)
    return calls


def test_read_issue_reduces_labels_to_names_and_nulls_to_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    import utils

    calls = _gh_answers(
        monkeypatch, '{"number": 7, "title": null, "body": null, "labels": [{"name": "kind:bug"}], "state": "OPEN"}'
    )

    out = utils.read_issue(7, "number,title,body,labels,state", stdin=subprocess.DEVNULL)

    assert out == {"number": 7, "title": "", "body": "", "labels": ["kind:bug"], "state": "OPEN"}
    [(cmd, kwargs)] = calls
    assert cmd == ["gh", "issue", "view", "7", "--json", "number,title,body,labels,state"]
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["check"] is False


def test_read_issue_defaults_to_the_labels_and_takes_null_labels(monkeypatch: pytest.MonkeyPatch) -> None:
    import utils

    calls = _gh_answers(monkeypatch, '{"labels": null}')

    assert utils.read_issue(7) == {"labels": []}
    assert calls[0][0][-1] == "labels"


def test_read_issue_takes_a_directory_and_a_time_limit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A limit reached is a failed read, as any other."""
    import utils

    calls = _gh_answers(monkeypatch, '{"labels": []}')
    utils.read_issue(7, cwd=str(tmp_path), timeout=10.0)
    assert (calls[0][1]["cwd"], calls[0][1]["timeout"]) == (str(tmp_path), 10.0)

    def hangs(cmd: list[str], **_kwargs: Any) -> None:
        raise subprocess.TimeoutExpired(cmd, 10.0)

    monkeypatch.setattr(utils, "run", hangs)
    with pytest.raises(utils.IssueReadError) as exc:
        utils.read_issue(7, timeout=10.0)
    assert exc.value.error == "Failed to fetch issue #7" and "timed out" in exc.value.detail


@pytest.mark.parametrize(
    ("stdout", "returncode", "fields", "error"),
    [
        pytest.param("", 1, "labels", "Failed to fetch issue #7", id="gh-failed"),
        pytest.param("not json", 0, "labels", "Invalid JSON from gh CLI", id="unparseable"),
        pytest.param("[]", 0, "labels", "Invalid JSON from gh CLI", id="not-an-object"),
        pytest.param('{"labels": [null]}', 0, "labels", "Invalid JSON from gh CLI", id="malformed-label"),
        pytest.param('{"title": "t"}', 0, "number,title", "Invalid JSON from gh CLI", id="no-number"),
    ],
)
def test_read_issue_raises_on_an_unusable_answer(
    monkeypatch: pytest.MonkeyPatch, stdout: str, returncode: int, fields: str, error: str
) -> None:
    import utils

    _gh_answers(monkeypatch, stdout, returncode)

    with pytest.raises(utils.IssueReadError) as exc:
        utils.read_issue(7, fields)

    assert exc.value.error == error
    assert exc.value.detail == ("gh: boom" if returncode else stdout)


def test_read_issue_says_that_gh_cannot_be_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """As any failed read: a script prints it as its error, not a traceback."""
    import utils

    def boom(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("no gh here")

    monkeypatch.setattr(utils, "run", boom)
    with pytest.raises(utils.IssueReadError) as exc:
        utils.read_issue(7)
    assert (exc.value.error, exc.value.detail) == ("Failed to fetch issue #7", "no gh here")


def test_table_cell_escapes_the_backslash_before_the_pipe() -> None:
    import utils

    assert utils.table_cell("a|b") == "a\\|b"
    assert utils.table_cell("a\\|b") == "a\\\\\\|b"


def test_git_common_dir_is_none_for_a_missing_dir_or_outside_a_repo(tmp_path) -> None:
    import utils

    assert utils.git_common_dir(tmp_path / "missing") is None
    outside = tmp_path / "plain"
    outside.mkdir()
    (outside / ".git").write_text("not a gitdir pointer\n")
    assert utils.git_common_dir(outside) is None


def test_a_script_prints_its_texts_as_they_are(capsys: pytest.CaptureFixture[str]) -> None:
    """An agent shows them as it reads them. Half of a character, which a file name may hold, still gives a JSON."""
    import utils  # type: ignore[import-not-found]

    utils.output_json({"title": "Accélérer — déjà"})
    assert "Accélérer — déjà" in capsys.readouterr().out
    utils.output_json({"title": "é", "path": "a\udce9"})
    assert json.loads(capsys.readouterr().out) == {"title": "é", "path": "a\udce9"}
