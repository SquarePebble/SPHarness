"""``scripts/impacted_tests.py`` on this repository: the files of the harness that its tools and their tests use.

Its rules, on a sample tree, are in ``test_verify_brick.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from conftest import ROOT, run

CALLED_FOR = 3


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        # What scripts/try_harness.py imports.
        ("SPHarness/scripts/bricks.py", CALLED_FOR),
        ("SPHarness/scripts/gate_helpers.py", CALLED_FOR),
        ("SPHarness/scripts/harness_env.py", CALLED_FOR),
        ("SPHarness/scripts/harness_submodule.py", CALLED_FOR),
        ("SPHarness/scripts/project_settings.py", CALLED_FOR),
        ("SPHarness/scripts/verify.py", CALLED_FOR),
        ("SPHarness/scripts/verify_lock.py", CALLED_FOR),
        # What it starts by its path.
        ("SPHarness/scripts/sync_project.py", CALLED_FOR),
        ("SPHarness/scripts/check_project.py", CALLED_FOR),
        # What one of those imports inside a function.
        ("SPHarness/scripts/render_agents.py", CALLED_FOR),
        # What the tests import.
        ("SPHarness/tests/_sample.py", CALLED_FOR),
        # What none of them uses.
        ("SPHarness/scripts/review_ledger.py", 0),
    ],
)
def test_what_scripts_uses_of_the_harness(tmp_path: Path, changed: str, code: int) -> None:
    listing = tmp_path / "changed-files"
    listing.write_text(f"{changed}\n", encoding="utf-8")
    result = run(ROOT, sys.executable, "scripts/impacted_tests.py", str(listing))
    assert result.returncode == code, result.stdout + result.stderr
