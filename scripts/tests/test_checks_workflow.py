"""``.github/workflows/checks.yml``: a push to a pull request stops the project checks of the push before."""

from __future__ import annotations

import yaml
from conftest import ROOT


def test_a_push_stops_the_run_of_the_push_before() -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8"))
    assert workflow["concurrency"] == {
        "group": "checks-${{ github.event.pull_request.number }}",
        "cancel-in-progress": True,
    }
