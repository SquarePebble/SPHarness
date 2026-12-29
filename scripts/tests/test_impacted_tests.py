"""``scripts/impacted_tests.py`` on this repository: the files of the harness that its tools and their tests use.

Its rules, on a sample tree, are in ``test_verify_brick.py``.
"""

from __future__ import annotations

import json
import sys

from conftest import ROOT, run

USED = (
    # What scripts/try_harness.py imports.
    "SPHarness/scripts/bricks.py",
    "SPHarness/scripts/gate_helpers.py",
    "SPHarness/scripts/harness_env.py",
    "SPHarness/scripts/harness_submodule.py",
    "SPHarness/scripts/project_settings.py",
    "SPHarness/scripts/verify.py",
    "SPHarness/scripts/verify_lock.py",
    # What it starts by its path.
    "SPHarness/scripts/sync_project.py",
    "SPHarness/scripts/check_project.py",
    # What one of those imports inside a function.
    "SPHarness/scripts/render_agents.py",
    # What the tests import.
    "SPHarness/tests/_sample.py",
)


def test_what_scripts_uses_of_the_harness() -> None:
    """Read by a process of its own, which imports none of them: the code is read once, for every file."""
    listed = "import json, impacted_tests; print(json.dumps(sorted(impacted_tests.used_files())))"
    result = run(ROOT, sys.executable, "-c", listed, PYTHONPATH=str(ROOT / "scripts"))
    assert result.returncode == 0, result.stderr
    used = json.loads(result.stdout)
    assert [path for path in USED if path not in used] == []
    assert "SPHarness/scripts/review_ledger.py" not in used
