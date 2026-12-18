"""``scripts/project/verify.sh``: what its test verbs run, and how they end."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from _trial import write_python

BRICK = Path(__file__).resolve().parents[1] / "project" / "verify.sh"
SETTINGS = Path(__file__).resolve().parent / "pytest.ini"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A tree with the brick, the settings of the tests and one test that passes."""
    root = tmp_path / "tree"
    (root / "scripts" / "project").mkdir(parents=True)
    (root / "scripts" / "tests").mkdir()
    shutil.copy2(BRICK, root / "scripts" / "project" / "verify.sh")
    shutil.copy2(SETTINGS, root / "scripts" / "tests" / "pytest.ini")
    (root / "scripts" / "tests" / "test_one.py").write_text("def test_one() -> None:\n    pass\n", encoding="utf-8")
    write_python(root)
    return root


def verify(tree: Path, *args: str, changed: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    # As the gate starts it: as many workers as the machine has.
    env = {key: value for key, value in os.environ.items() if key != "PYTEST_XDIST_AUTO_NUM_WORKERS"}
    if changed is not None:
        listing = tree.parent / "changed-files"
        listing.write_text("".join(f"{path}\n" for path in changed), encoding="utf-8")
        env.update(SPH_BASE="HEAD", SPH_CHANGED_FILES=str(listing))
    return subprocess.run(
        ["bash", "scripts/project/verify.sh", *args], cwd=str(tree), env=env, capture_output=True, text=True
    )


@pytest.mark.parametrize("broken", ["test_broken.py", "conftest.py"])
def test_a_test_that_cannot_be_collected_fails(tree: Path, broken: str) -> None:
    """pytest has codes of its own for a module or a conftest it cannot import; for the gate each is a failed test,
    never a tool that is missing (2)."""
    (tree / "scripts" / "tests" / broken).write_text("import no_such_module\n", encoding="utf-8")
    result = verify(tree, "test", "scripts/tests")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "rerun:" in result.stderr


@pytest.mark.parametrize(
    ("changed", "runs"),
    [(["docs/x.md"], False), (["scripts/try_harness.py"], True), (["SPHarness/scripts/bricks.py"], True), (None, True)],
    ids=["docs", "scripts", "harness", "unknown"],
)
def test_the_impacted_tests(tree: Path, changed: list[str] | None, runs: bool) -> None:
    result = verify(tree, "test-impacted", changed=changed)
    assert result.returncode == 0, result.stdout + result.stderr
    assert ("1 passed" in result.stdout) is runs
