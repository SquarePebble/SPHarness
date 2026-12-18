"""``.github/workflows/release.yml``: on a version tag, the tree to publish checked alone, then published.

The check job installs third-party packages, so its token is read-only; the publish job holds the one token that can
push, and installs nothing.
"""

from __future__ import annotations

import pytest
import yaml
from conftest import ROOT

_VERSION_FILE = "SPHarness/scripts/.python-version"
_PUBLISH = 'python scripts/publish_release.py --tag "$TAG"'


@pytest.fixture(name="workflow")
def workflow_fixture() -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))


def _runs(job: dict) -> list[str]:
    return [step["run"].strip() for step in job["steps"] if "run" in step]


def _uses(job: dict, action: str) -> list[dict]:
    return [step for step in job["steps"] if step.get("uses", "").startswith(f"actions/{action}@")]


def test_it_starts_on_a_version_tag(workflow: dict) -> None:
    assert workflow[True] == {"push": {"tags": ["v*"]}}  # YAML 1.1: `on` is true


def test_its_runs_are_queued_one_at_a_time(workflow: dict) -> None:
    assert workflow["concurrency"] == {"group": "release", "cancel-in-progress": False}


def test_it_checks_then_publishes(workflow: dict) -> None:
    assert list(workflow["jobs"]) == ["check", "publish"]
    assert "needs" not in workflow["jobs"]["check"]
    assert workflow["jobs"]["publish"]["needs"] == "check"
    assert "if" not in workflow["jobs"]["publish"]


def test_only_the_publish_job_can_write(workflow: dict) -> None:
    assert "permissions" not in workflow
    assert workflow["jobs"]["check"]["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["publish"]["permissions"] == {"contents": "write"}


def test_the_check_runs_on_the_tree_to_publish_alone(workflow: dict) -> None:
    job = workflow["jobs"]["check"]
    [checkout] = _uses(job, "checkout")
    assert checkout["with"] == {"path": "source", "persist-credentials": False}
    [python] = _uses(job, "setup-python")
    assert python["with"] == {"python-version-file": f"published/{_VERSION_FILE}"}
    extract, setup, check = _runs(job)
    assert 'git -C source archive "$TAG:SPHarness" | tar -x -C published/SPHarness' in extract
    assert "git -C published/SPHarness init" in extract
    assert "commit" in extract
    assert (setup, check) == (
        "python SPHarness/scripts/harness_env.py --setup --lint",
        ".sph/venv/bin/python SPHarness/scripts/verify.py --harness-checks",
    )
    working = [step.get("working-directory") for step in job["steps"] if "run" in step]
    assert working == [None, "published", "published"]


def test_the_publish_job_runs_the_script_and_installs_nothing(workflow: dict) -> None:
    job = workflow["jobs"]["publish"]
    [checkout] = _uses(job, "checkout")
    assert checkout["with"] == {"fetch-depth": 0}
    [python] = _uses(job, "setup-python")
    assert python["with"] == {"python-version-file": _VERSION_FILE}
    assert _runs(job) == [_PUBLISH]
    assert [step["uses"].split("@")[0] for step in job["steps"] if "uses" in step] == [
        "actions/checkout",
        "actions/setup-python",
    ]


def test_the_tag_reaches_the_shell_through_the_environment(workflow: dict) -> None:
    """Never ``${{ }}`` in a ``run:``: Actions expands it before the shell reads the line."""
    steps = [step for job in workflow["jobs"].values() for step in job["steps"] if "run" in step]
    assert all("${{" not in step["run"] for step in steps)
    assert [step["env"]["TAG"] for step in steps if "$TAG" in step["run"]] == ["${{ github.ref_name }}"] * 2


def test_the_release_commit_has_an_identity(workflow: dict) -> None:
    [step] = [step for step in workflow["jobs"]["publish"]["steps"] if "run" in step]
    assert {key for key in step["env"] if key.startswith("GIT_")} == {
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
    }
