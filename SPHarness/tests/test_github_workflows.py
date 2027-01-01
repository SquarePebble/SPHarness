"""The harness's workflow, ``SPHarness/install/workflows/sph-harness.yml``: the original of the one that a project
gets. A project tests its own."""

from __future__ import annotations

import pytest
import yaml

from SPHarness.tests._paths import HARNESS_INSTALL

WORKFLOWS = HARNESS_INSTALL / "workflows"
# The harness's entry point: every check of a change.
_VERIFY = "SPHarness/sph SPHarness/scripts/verify.py"
# The one check that runs before anything is installed, on the Python of the workflow.
_LANE_CHECK = "python SPHarness/scripts/verify.py --lane-check"
# The one way to build the harness's environment, `.sph/venv`, on CI as on a developer's machine.
_SETUP = "python SPHarness/scripts/harness_env.py --setup"
# What a line of a `run:` of `sph-harness.yml` may be; no other install. What the project lacks is a project check of the
# harness's tests: a `check_project.py` here would look twice.
_HARNESS_RUN_STARTS = (_SETUP, _VERIFY, _LANE_CHECK)
# The harness's minimum Python, written once.
_VERSION_FILE = "SPHarness/scripts/.python-version"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# sph-harness.yml — the harness's checks: the lane check, doc drift, the harness tests
# ---------------------------------------------------------------------------


def _runs(job: dict) -> list[str]:
    return [step["run"] for step in job["steps"] if "run" in step]


@pytest.fixture(name="harness")
def harness_fixture() -> dict:
    return _load("sph-harness.yml")


def test_the_harness_workflow_has_its_two_jobs(harness: dict) -> None:
    """The job names GitHub shows as checks, with the harness's name in front."""
    assert {name: job["name"] for name, job in harness["jobs"].items()} == {
        "lane-check": "SPH Lane Check",
        "harness": "SPH Harness tests",
    }


def test_the_harness_checks_run_on_prs_to_every_branch(harness: dict) -> None:
    """No ``branches`` and no path filter: a skipped check would read as passing."""
    assert harness[True] == {"pull_request": {"types": ["opened", "synchronize", "reopened"]}}  # YAML 1.1: `on` is true


def test_a_newer_push_cancels_the_run_of_the_pull_request(harness: dict) -> None:
    """One group for each pull request, by its number: two forks may use the same branch name."""
    assert harness["concurrency"] == {
        "group": "sph-harness-${{ github.event.pull_request.number }}",
        "cancel-in-progress": True,
    }


def test_every_run_is_a_command_of_the_harness(harness: dict) -> None:
    """The harness's workflow calls no script of the project's, and installs nothing else."""
    lines = [
        f"{name}: {line.strip()}"
        for name, job in harness["jobs"].items()
        for run in _runs(job)
        for line in run.splitlines()
        if line.strip() and not line.strip().startswith(_HARNESS_RUN_STARTS)
    ]
    assert not lines, "\n".join(lines)


def test_lane_check_job_spec(harness: dict) -> None:
    job = harness["jobs"]["lane-check"]
    # Own least-privilege permissions block; the OTHER jobs stay
    # `contents: read`-only — this one needs the labels.
    assert job["permissions"] == {"contents": "read", "issues": "read"}

    checkout = job["steps"][0]
    assert "actions/checkout" in checkout["uses"]
    # The change set is origin/main...HEAD — must reach the merge base.
    assert checkout["with"]["fetch-depth"] == 0

    # ubuntu-latest's system Python is older than the
    # harness's and its scripts use newer syntax, so without this step the
    # fail-closed job blocks every PR with a SyntaxError. The
    # version is the harness's own file.
    setup_python = next(s for s in job["steps"] if "setup-python" in s.get("uses", ""))
    assert setup_python["with"] == {"python-version-file": _VERSION_FILE}

    # The one command of the job: it installs nothing beside its token.
    [run_step] = [s for s in job["steps"] if "run" in s]
    # `gh` reads GH_TOKEN; preinstalled on ubuntu-latest, no install step.
    assert run_step["env"]["GH_TOKEN"] == "${{ github.token }}"
    assert run_step["run"].startswith(_LANE_CHECK)
    # Detached-HEAD fallback: a pull_request checkout has an
    # empty `git branch --show-current`; GITHUB_HEAD_REF is the PR's
    # source branch on every pull_request event.
    # `head_ref` is attacker-controlled on fork PRs and Actions expands
    # `${{ }}` BEFORE the shell sees the line — script injection. It must
    # reach the shell through an env var, never direct interpolation.
    assert run_step["env"]["HEAD_REF"] == "${{ github.head_ref }}"
    assert '--branch "$HEAD_REF"' in run_step["run"]
    assert "${{" not in run_step["run"]


def test_only_the_lane_check_job_holds_an_issues_token(harness: dict) -> None:
    """The lane check must not have been grafted onto another job."""
    for name, job in harness["jobs"].items():
        if name == "lane-check":
            continue
        assert "issues" not in job.get("permissions", {}), f"job {name} must not hold an issues-scoped token"
        assert "--lane-check" not in str(job)


def test_the_lane_check_alone_has_a_token(harness: dict) -> None:
    """No package is ever near one."""
    holders = [
        step.get("name")
        for job in harness["jobs"].values()
        for step in job["steps"]
        if "token" in str(step.get("env", {})).lower()
    ]
    assert holders == ["Lane check"]


def test_doc_drift_runs_in_the_job_that_has_the_environment(harness: dict) -> None:
    job = harness["jobs"]["harness"]
    step = next(s for s in job["steps"] if "--doc-drift" in s.get("run", ""))
    assert step["name"] == "Doc drift"
    assert step["run"].startswith(f"{_VERIFY} --doc-drift")
    # The change set is the PR's base...HEAD: the fetch must reach the merge base.
    assert job["steps"][0]["with"]["fetch-depth"] == 0
    # The task branch reaches the shell through an env var, like the lane check's.
    assert step["env"] == {"HEAD_REF": "${{ github.head_ref }}"}
    assert '--branch "$HEAD_REF"' in step["run"]
    assert "${{" not in step["run"]


def test_the_harness_tests_run_whatever_doc_drift_gave(harness: dict) -> None:
    """One push shows every failure. ``always()`` would go on in a cancelled run."""
    conditions = {step["name"]: step["if"] for step in harness["jobs"]["harness"]["steps"] if "if" in step}
    assert conditions == {"Run the harness tests": "${{ !cancelled() }}"}


def test_the_harness_tests_job_always_runs(harness: dict) -> None:
    """No condition, a time limit, the last step the harness's own run of its tests."""
    job = harness["jobs"]["harness"]
    assert "if" not in job
    assert job["timeout-minutes"] == 20
    assert [run.strip() for run in _runs(job)][-1] == f"{_VERIFY} --harness-tests"


def test_the_harness_tests_job_builds_the_harness_environment_only(harness: dict) -> None:
    """The harness's Python and environment, built before doc drift, which needs PyYAML, and the tests; none of the
    project's requirements."""
    job = harness["jobs"]["harness"]
    setup_python = next(s for s in job["steps"] if "setup-python" in s.get("uses", ""))
    assert setup_python["with"] == {
        "python-version-file": _VERSION_FILE,
        "cache": "pip",
        "cache-dependency-path": "SPHarness/scripts/requirements.txt",
    }
    assert [run.strip() for run in _runs(job)] == [
        _SETUP,
        f'{_VERIFY} --doc-drift --branch "$HEAD_REF"',
        f"{_VERIFY} --harness-tests",
    ]


def test_the_harness_tests_job_has_a_read_only_token(harness: dict) -> None:
    """It `pip install`s third-party packages."""
    assert harness["jobs"]["harness"]["permissions"] == {"contents": "read"}


def test_every_checkout_drops_its_credentials(harness: dict) -> None:
    """No token is left in the git credential store."""
    checkouts = {
        name: [
            step["with"].get("persist-credentials")
            for step in job["steps"]
            if "actions/checkout" in step.get("uses", "")
        ]
        for name, job in harness["jobs"].items()
    }
    assert checkouts == {"lane-check": [False], "harness": [False]}


def test_every_checkout_takes_the_submodules(harness: dict) -> None:
    """The harness may be one: without it, ``SPHarness/`` is empty and no command of the workflow is there."""
    checkouts = {
        name: [step["with"].get("submodules") for step in job["steps"] if "actions/checkout" in step.get("uses", "")]
        for name, job in harness["jobs"].items()
    }
    assert checkouts == {"lane-check": [True], "harness": [True]}
