"""The release step, ``scripts/project/release.sh``: the version in ``SPHarness/VERSION``, and nothing else."""

from __future__ import annotations

import shutil
from pathlib import Path

from conftest import ROOT, run

BRICK = "scripts/project/release.sh"


def _tree(tmp_path: Path) -> Path:
    """A main checkout in small: the brick, the harness with a version, and a file of the project."""
    (tmp_path / "scripts" / "project").mkdir(parents=True)
    shutil.copy(ROOT / BRICK, tmp_path / BRICK)
    (tmp_path / "SPHarness").mkdir()
    (tmp_path / "SPHarness" / "VERSION").write_text("2026.12.01.1\n", encoding="utf-8")
    (tmp_path / "SPHarness" / "README.md").write_text("The harness.\n", encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("The project.\n", encoding="utf-8")
    return tmp_path


def _files(tree: Path) -> dict[str, bytes]:
    return {str(path.relative_to(tree)): path.read_bytes() for path in sorted(tree.rglob("*")) if path.is_file()}


def test_the_version_is_written_and_nothing_else(tmp_path: Path) -> None:
    tree = _tree(tmp_path)
    before = _files(tree)
    result = run(tree, "bash", BRICK, "2026.12.18.2")
    assert result.returncode == 0, result.stderr
    after = _files(tree)
    assert after.pop("SPHarness/VERSION") == b"2026.12.18.2\n"
    before.pop("SPHarness/VERSION")
    assert after == before


def test_a_harness_with_no_version_gets_one(tmp_path: Path) -> None:
    tree = _tree(tmp_path)
    (tree / "SPHarness" / "VERSION").unlink()
    assert run(tree, "bash", BRICK, "2026.12.18.1").returncode == 0
    assert (tree / "SPHarness" / "VERSION").read_text(encoding="utf-8") == "2026.12.18.1\n"


def test_no_version_given_is_a_wrong_call(tmp_path: Path) -> None:
    tree = _tree(tmp_path)
    before = _files(tree)
    result = run(tree, "bash", BRICK)
    assert result.returncode == 2
    assert "Usage" in result.stderr
    assert _files(tree) == before
