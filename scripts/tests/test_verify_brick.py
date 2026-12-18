"""The test verbs of ``scripts/project/verify.sh``: this repository's tests, never the harness's.

They run in a copy of the brick, beside a harness whose one test fails and a test of the project that passes: the
brick run on this repository would run this very file again.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from conftest import ROOT, run

BRICK = "scripts/project/verify.sh"


@pytest.fixture(name="tree")
def tree_fixture(tmp_path: Path) -> Path:
    (tmp_path / "scripts" / "project").mkdir(parents=True)
    shutil.copy(ROOT / BRICK, tmp_path / BRICK)
    (tmp_path / ".sph").mkdir()
    (tmp_path / ".sph" / "venv").symlink_to((ROOT / ".sph" / "venv").resolve())
    (tmp_path / "scripts" / "tests").mkdir()
    (tmp_path / "scripts" / "tests" / "test_project.py").write_text("def test_project():\n    pass\n", encoding="utf-8")
    (tmp_path / "SPHarness" / "tests").mkdir(parents=True)
    (tmp_path / "SPHarness" / "tests" / "test_harness.py").write_text(
        "def test_harness():\n    raise AssertionError('the harness test ran')\n", encoding="utf-8"
    )
    return tmp_path


@pytest.mark.parametrize("verb", [("test", "."), ("test", "scripts/tests"), ("test-impacted",), ("test-all",)])
def test_the_verbs_run_the_project_tests_only(tree: Path, verb: tuple[str, ...]) -> None:
    result = run(tree, "bash", BRICK, *verb)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert "test_harness" not in result.stdout


def test_a_failing_test_fails_and_says_how_to_rerun(tree: Path) -> None:
    (tree / "scripts" / "tests" / "test_project.py").write_text(
        "def test_project():\n    assert False\n", encoding="utf-8"
    )
    result = run(tree, "bash", BRICK, "test-all")
    assert result.returncode == 1
    assert "rerun: bash scripts/project/verify.sh test scripts/tests" in result.stderr


def test_test_with_no_path_is_a_wrong_call(tree: Path) -> None:
    assert run(tree, "bash", BRICK, "test").returncode == 2


def test_an_unknown_verb_is_refused(tree: Path) -> None:
    result = run(tree, "bash", BRICK, "test-something")
    assert result.returncode == 2
    assert "1 passed" not in result.stdout
