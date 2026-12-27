"""``SPHarness/scripts/pr_ready.py``, the readiness verdict of ``finish-task``.

``utils.run`` is patched with a runner that hands ``gh`` to the fake GitHub (``SPHarness/tests/_fake_github.py``) and
passes ``git`` on to the real ``utils.run``: a real git repository in ``tmp_path``
serves the local check: the sample project, on the task branch of issue 485,
with or without the harness as a submodule; each is built once per run and
copied for each test (``SPHarness/tests/_sample.py``). The clock and the sleep are the module's ``_now`` /
``_sleep`` hooks, driven by a fake clock, so no test sleeps.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._ci_runs import Clock, ci_run
from SPHarness.tests._fake_github import FakeGitHub, Response
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    HarnessOrigin,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
)

PR = 485
BRANCH = SAMPLE_NAMES.branch(PR)


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #


@dataclass
class Repo:
    origin: Path
    work: Path

    def git(self, *args: str, cwd: Path | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=str(cwd or self.work), capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def commit(self, name: str, cwd: Path | None = None) -> str:
        where = cwd or self.work
        (where / name).write_text(f"{name}\n")
        self.git("add", name, cwd=where)
        self.git("commit", "-q", "-m", name, cwd=where)
        return self.git("rev-parse", "HEAD", cwd=where)


def _build_repo(root: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    """The sample under ``root``, its main checkout on the task branch ``SMP_485``, pushed."""
    sample = make_sample(root, monkeypatch, files={".gitignore": "ignored.txt\n"})
    r = Repo(origin=sample.origin, work=sample.main)
    r.git("checkout", "-q", "-b", BRANCH)
    r.git("push", "-q", "-u", "origin", BRANCH)
    return r


def _build_harness(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The repository of :func:`_build_repo`, its ``SPHarness/`` made a submodule, on the base and on the branch, both
    pushed."""
    r = _build_repo(root, monkeypatch)
    (r.work / "SPHarness").mkdir()
    (r.work / "SPHarness" / "tool.py").write_text("1\n")
    r.git("add", "-A")
    r.git("commit", "-q", "-m", "the harness")
    make_submodule(root, r.work)
    r.git("push", "-q", "origin", f"HEAD:{SAMPLE_BASE}")
    r.git("fetch", "-q", "origin")


@pytest.fixture
def repo(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    """A copy of the repository of :func:`_build_repo`, or of :func:`_build_harness` when the test takes ``harness``;
    git isolated."""
    if "harness" in request.fixturenames:
        state = built_state("pr-ready-harness", lambda work: _build_harness(work, monkeypatch))
    else:
        state = built_state("pr-ready-repo", lambda work: _build_repo(work, monkeypatch))
    sample = Sample.at(tmp_path.resolve(), copy_state(state, tmp_path, monkeypatch))
    return Repo(origin=sample.origin, work=sample.main)


def check(name: str, bucket: str) -> dict[str, str]:
    state = {"pass": "SUCCESS", "skipping": "SKIPPED", "pending": "IN_PROGRESS", "fail": "FAILURE"}
    return {"name": name, "state": state.get(bucket, "WHATEVER"), "bucket": bucket, "link": f"https://ci/{name}"}


GREEN = [
    check("Tests (100% Coverage)", "pass"),
    check("Ruff Lint & Format", "pass"),
    check("Optional check", "skipping"),
]


# What the verdict asks GitHub: it changes nothing there.
READS = {"pr view", "run list", "pr checks"}
DONE = [ci_run("Project checks"), ci_run("Harness checks", number=2, workflow=2)]


class Runner:
    """Stands in for ``utils.run``: ``git`` is the real one, ``gh`` the fake GitHub. ``gh_calls`` holds when each of
    its commands was run."""

    def __init__(
        self, real_run: Callable[..., subprocess.CompletedProcess[str]], clock: Clock, github: FakeGitHub
    ) -> None:
        self.real_run = real_run
        self.clock = clock
        self.github = github
        self.gh_calls: list[tuple[float, list[str]]] = []

    @property
    def pr(self) -> dict[str, Any]:
        """The one pull request."""
        [[pr]] = self.github.prs.values()
        return pr

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            return self.real_run(cmd, **kwargs)
        self.gh_calls.append((self.clock.t, cmd))
        return self.github(cmd, **kwargs)

    def times(self, sub: str) -> list[float]:
        return [t for t, cmd in self.gh_calls if cmd[2] == sub]


@pytest.fixture
def env(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, Runner, Clock, Any]:
    import pr_ready  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    clock = Clock()
    github = FakeGitHub(runs=DONE, only=READS)
    github.add_pr(BRANCH, PR, headRefOid=repo.head(), checks=GREEN)
    fake = Runner(utils.run, clock, github)
    monkeypatch.setattr(utils, "run", fake)
    monkeypatch.setattr(pr_ready, "_now", clock.now)
    monkeypatch.setattr(pr_ready, "_sleep", clock.sleep)
    return repo, fake, clock, pr_ready


KEYS = {"status", "pr", "head_sha", "base", "checks", "failed", "pending", "running", "blockers", "local", "detail"}


def run_main(capsys: pytest.CaptureFixture[str], module: Any, *args: str) -> tuple[int, dict[str, Any]]:
    rc = module.main(list(args))
    out = capsys.readouterr().out
    data = json.loads(out)
    assert set(data) == KEYS, data
    assert set(data["checks"]) == {"total", "passed", "skipped", "pending", "failed"}
    assert set(data["local"]) == {"uncommitted", "unpushed", "harness_unpushed"}
    assert isinstance(data["detail"], str) and data["detail"]
    return rc, data


def ready_args(repo: Repo, wait: int = 0) -> list[str]:
    return ["--pr", str(PR), "--work-dir", str(repo.work), "--wait", str(wait)]


# --------------------------------------------------------------------------- #
# Ready
# --------------------------------------------------------------------------- #


def test_ready_when_all_green(env, capsys) -> None:
    repo, fake, clock, pr_ready = env
    (repo.work / "ignored.txt").write_text("a gitignored file never blocks\n")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert rc == 0
    assert out["status"] == "ready"
    assert out["pr"] == PR
    assert out["head_sha"] == repo.head()
    assert out["checks"] == {"total": 3, "passed": 2, "skipped": 1, "pending": 0, "failed": 0}
    assert out["failed"] == [] and out["pending"] == [] and out["blockers"] == []
    assert out["local"] == {"uncommitted": [], "unpushed": 0, "harness_unpushed": 0}
    # A ready verdict returns at once: no wait.
    assert clock.sleeps == []
    # gh reads the repository of the worktree it checks.
    assert all(call.cwd == str(repo.work) for call in fake.github.log)
    assert all(call.check is False for call in fake.github.log)


def test_ready_with_has_hooks(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), mergeStateStatus="HAS_HOOKS")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (0, "ready")


# --------------------------------------------------------------------------- #
# Failed
# --------------------------------------------------------------------------- #


def test_failed_check_stops_at_once(env, capsys) -> None:
    """A bucket outside the known ones is a failure."""
    repo, fake, clock, pr_ready = env
    fake.pr["checks"] = [check("Tests shard 1/4", "pass"), check("Tests shard 2/4", "pending"), check("Lint", "weird")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert rc == 1
    assert out["status"] == "failed"
    assert out["failed"] == [{"name": "Lint", "link": "https://ci/Lint", "log": True}]
    assert out["pending"] == ["Tests shard 2/4"]
    assert out["checks"] == {"total": 3, "passed": 1, "skipped": 0, "pending": 1, "failed": 1}
    assert out["head_sha"] == repo.head()
    assert "Lint" in out["detail"]
    # At the first reading, even while another check is pending.
    assert clock.sleeps == []
    assert fake.times("checks") == [0.0]


def test_a_failed_check_is_said_while_a_run_is_unfinished(env, capsys) -> None:
    """The failure is known: nobody waits for the end of the runs to hear of it."""
    repo, fake, clock, pr_ready = env
    fake.github.runs = [ci_run("Harness checks", "in_progress")]
    fake.pr["checks"] = [check("Lane check", "fail")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert (rc, out["status"]) == (1, "failed")
    assert clock.sleeps == []


@pytest.mark.parametrize(("name", "shown"), [("Harness checks", "Harness checks"), ("", "run 7")])
def test_a_run_that_never_started_is_a_failure(env, capsys, name: str, shown: str) -> None:
    """GitHub ends it with no job, so no check says it, and often gives it no name; it will not move by itself."""
    repo, fake, clock, pr_ready = env
    fake.github.runs = [DONE[0], ci_run(name, conclusion="startup_failure", number=7, workflow=2)]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert (rc, out["status"]) == (1, "failed")
    assert out["failed"] == [{"name": f"{shown} (startup_failure)", "link": "https://ci/runs/7", "log": False}]
    assert shown in out["detail"]
    assert out["checks"] == {"total": 3, "passed": 2, "skipped": 1, "pending": 0, "failed": 0}
    assert clock.sleeps == []


@pytest.mark.parametrize(("status", "verdict"), [("completed", "ready"), ("in_progress", "pending")])
def test_a_newer_run_of_the_workflow_replaces_the_one_that_never_started(
    env, capsys, status: str, verdict: str
) -> None:
    """On the same commit, as after a pull request closed and reopened; ``gh`` lists the most recent first."""
    repo, fake, _clock, pr_ready = env
    dead = ci_run("Harness checks", conclusion="startup_failure", number=2, workflow=2)
    fake.github.runs = [ci_run("Harness checks", status, number=3, workflow=2), dead]
    _rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (out["status"], out["failed"]) == (verdict, [])


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "action_required", "stale", "a_new_one", ""])
def test_a_run_that_did_not_end_well_is_a_failure(env, capsys, conclusion: str) -> None:
    """Whatever GitHub ends it with, it may have no job, and then no check says it: here they are all green."""
    repo, fake, _clock, pr_ready = env
    fake.github.runs = [DONE[0], ci_run("Harness checks", conclusion=conclusion, number=7, workflow=2)]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (1, "failed")
    ((name, link, log),) = [(each["name"], each["link"], each["log"]) for each in out["failed"]]
    assert "Harness checks" in name and conclusion in name
    assert (link, log) == ("https://ci/runs/7", False)
    assert name in out["detail"]


@pytest.mark.parametrize("conclusion", ["success", "skipped", "neutral"])
def test_a_run_that_ended_well_lets_the_pr_through(env, capsys, conclusion: str) -> None:
    repo, fake, _clock, pr_ready = env
    fake.github.runs = [DONE[0], ci_run("Harness checks", conclusion=conclusion, number=7, workflow=2)]
    _rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert out["status"] == "ready"


def test_a_failed_run_whose_check_is_listed_is_named_once(env, capsys) -> None:
    """Its check has the log. Another run, whose id only starts the same, is not said by it."""
    repo, fake, _clock, pr_ready = env
    said = {**check("Lint", "fail"), "link": "https://ci/runs/71/job/3"}
    ended = [ci_run("Harness checks", conclusion="failure", number=number, workflow=number) for number in (71, 7)]
    fake.github.runs, fake.pr["checks"] = ended, [said]
    _rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert [(each["link"], each["log"]) for each in out["failed"]] == [
        ("https://ci/runs/71/job/3", True),
        ("https://ci/runs/7", False),
    ]


def test_only_a_commit_replaces_a_run_with_no_name(env, capsys) -> None:
    """GitHub files it under a workflow of its own: a newer run of the real one does not say that it is replaced."""
    repo, fake, _clock, pr_ready = env
    nameless = ci_run("", conclusion="startup_failure", number=2, workflow=1434900)
    fake.github.runs = [ci_run("Harness checks", number=3, workflow=2), nameless]
    _rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert out["status"] == "failed"
    assert "push a commit" in out["detail"] and "again" not in out["detail"]


# --------------------------------------------------------------------------- #
# Pending
# --------------------------------------------------------------------------- #


def test_last_reading_at_wait_deadline(env, capsys) -> None:
    repo, fake, clock, pr_ready = env
    assert pr_ready.POLL_S == 15
    fake.pr["checks"] = [check("Tests (100% Coverage)", "pending"), check("Lint", "pass")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=40))
    assert (rc, out["status"]) == (4, "pending")
    assert out["pending"] == ["Tests (100% Coverage)"]
    assert out["checks"] == {"total": 2, "passed": 1, "skipped": 0, "pending": 1, "failed": 0}
    assert "Tests (100% Coverage)" in out["detail"]
    # Every POLL_S, the last sleep cut so that the last reading starts at t = --wait.
    assert fake.times("view") == [0.0, 15.0, 30.0, 40.0]
    assert clock.sleeps == [15.0, 15.0, 10.0]
    assert clock.t == 40.0
    # --wait 0: one reading, no sleep.
    clock.t, clock.sleeps[:] = 0.0, []
    fake.gh_calls.clear()
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=0))
    assert (rc, out["status"]) == (4, "pending")
    assert fake.times("view") == [0.0]
    assert clock.sleeps == []


def test_last_reading_never_starts_after_the_deadline(env, capsys, monkeypatch) -> None:
    """A reading that overruns the deadline is the last one."""
    repo, fake, clock, pr_ready = env
    fake.pr["checks"] = [check("Tests (100% Coverage)", "pending")]
    original = fake.__call__

    def slow(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        result = original(cmd, **kwargs)
        if cmd[:3] == ["gh", "pr", "checks"]:
            clock.t += 20.0  # a slow reading
        return result

    import utils  # type: ignore[import-not-found]

    monkeypatch.setattr(utils, "run", slow)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=30))
    assert (rc, out["status"]) == (4, "pending")
    # 0 → ends at 20; the next one is due at 15, already late: starts at 20, ends at 40 > 30.
    assert fake.times("view") == [0.0, 20.0]
    assert clock.sleeps == []


def test_no_checks_reported_is_pending(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr["checks"] = []
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=15))
    assert (rc, out["status"]) == (4, "pending")
    assert out["checks"]["total"] == 0
    assert "no check" in out["detail"]
    # An empty JSON list is "no check reported" too.
    fake.github.answers["pr checks"] = [(0, "[]", "")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (4, "pending")


def test_a_run_whose_checks_are_not_listed_yet_is_pending(env, capsys) -> None:
    """A run that waits for the one it replaces to end lists no check: the green ones are not all of them."""
    repo, fake, clock, pr_ready = env
    waiting = [DONE[0], ci_run("Harness checks", "pending", number=2, workflow=2)]
    fake.github.runs = waiting
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (4, "pending")
    assert out["checks"]["passed"] == 2 and out["pending"] == []
    assert "Harness checks" in out["detail"] and "Project checks" not in out["detail"]
    # The runs of the head alone, read before the checks: a run that ends between the two reads has listed its own.
    reads = [cmd[1:3] for _, cmd in fake.gh_calls]
    assert reads == [["pr", "view"], ["run", "list"], ["pr", "checks"]]
    command = fake.gh_calls[1][1]
    assert command[command.index("--commit") + 1] == repo.head()

    # Within one wait, the run ends.
    fake.github.answers["run list"] = [waiting, DONE]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=30))
    assert (rc, out["status"]) == (0, "ready")
    assert clock.sleeps == [15.0]


@pytest.mark.parametrize("status", ["queued", "in_progress", "something_new"])
def test_a_run_that_is_not_completed_is_pending(env, capsys, status: str) -> None:
    repo, fake, _clock, pr_ready = env
    fake.github.runs = [ci_run("Harness checks", status)]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (4, "pending")


def test_checks_of_no_run_are_enough(env, capsys) -> None:
    """A project whose checks come from elsewhere than GitHub Actions."""
    repo, fake, _clock, pr_ready = env
    fake.github.runs = []
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (0, "ready")


@pytest.mark.parametrize("state", ["BLOCKED", "SOMETHING_NEW"])
def test_merge_state_not_clean_is_pending(env, capsys, state: str) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), mergeStateStatus=state)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=30))
    assert (rc, out["status"]) == (4, "pending")
    assert f"mergeStateStatus {state}" in out["detail"]
    assert out["blockers"] == []
    assert out["checks"]["passed"] == 2


def test_mergeable_unknown_is_pending(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), mergeable="UNKNOWN")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=15))
    assert (rc, out["status"]) == (4, "pending")
    assert "mergeable UNKNOWN" in out["detail"]


# --------------------------------------------------------------------------- #
# Blocked
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        ({"state": "CLOSED"}, "closed"),
        ({"isDraft": True, "mergeStateStatus": "DRAFT"}, "draft"),
        ({"mergeable": "CONFLICTING"}, "conflict"),
        ({"mergeStateStatus": "DIRTY"}, "conflict"),
    ],
    ids=["closed", "draft", "conflicting", "dirty"],
)
def test_pr_side_blockers(env, capsys, fields: dict[str, Any], code: str) -> None:
    repo, fake, clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), **fields)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert rc == 3
    assert out["status"] == "blocked"
    assert out["blockers"] == [code]
    assert out["head_sha"] == repo.head()
    assert clock.sleeps == []
    if code in ("closed", "draft"):
        # Rules 1-3 decide before the checks are read.
        assert fake.times("checks") == []
        assert out["checks"]["total"] == 0


def test_blockers_list_every_code(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), isDraft=True, mergeable="CONFLICTING")
    (repo.work / "notes.txt").write_text("x\n")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (3, "blocked")
    assert out["blockers"] == ["draft", "conflict", "uncommitted"]


def test_a_base_that_is_not_the_tasks_blocks(env) -> None:
    """At the first reading, before the checks, beside the other blockers; a merged or closed pull request has gone where
    it goes, and a caller that gives no base compares nothing."""
    repo, fake, clock, pr_ready = env

    def evaluate(**given: str) -> dict[str, Any]:
        return pr_ready.evaluate(PR, str(repo.work), 180, **given)

    out = evaluate(base="integration")
    assert (out["status"], out["blockers"], out["base"]) == ("blocked", ["base-changed"], SAMPLE_BASE)
    assert "integration" in out["detail"] and SAMPLE_BASE in out["detail"]
    assert fake.times("checks") == [] and clock.sleeps == []
    fake.pr.update(isDraft=True, mergeable="CONFLICTING")
    (repo.work / "notes.txt").write_text("x\n")
    assert evaluate(base="integration")["blockers"] == ["base-changed", "draft", "conflict", "uncommitted"]
    (repo.work / "notes.txt").unlink()
    fake.pr.update(isDraft=False, mergeable="MERGEABLE")
    assert (evaluate(base=SAMPLE_BASE)["status"], evaluate()["status"]) == ("ready", "ready")
    for state in ("MERGED", "CLOSED"):
        fake.pr["state"] = state
        assert evaluate(base="integration")["blockers"] == [state.lower()]


def test_conflict_comes_after_a_failed_check(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), mergeable="CONFLICTING")
    fake.pr["checks"] = [check("Lint", "fail")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (1, "failed")
    assert out["blockers"] == ["conflict"]


def test_untracked_file_blocks(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    (repo.work / "notes.txt").write_text("x\n")
    (repo.work / "ignored.txt").write_text("gitignored: not listed\n")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (3, "blocked")
    assert out["blockers"] == ["uncommitted"]
    assert out["local"]["uncommitted"] == ["?? notes.txt"]
    assert fake.times("checks") == []


def test_unpushed_commit_blocks_before_waiting(env, capsys) -> None:
    repo, fake, clock, pr_ready = env
    pr_head = repo.head()
    repo.commit("local1.txt")
    repo.commit("local2.txt")
    fake.pr.update(headRefOid=pr_head)
    fake.pr["checks"] = [check("Tests (100% Coverage)", "pending")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert (rc, out["status"]) == (3, "blocked")
    assert out["blockers"] == ["unpushed"]
    assert out["local"] == {"uncommitted": [], "unpushed": 2, "harness_unpushed": 0}
    assert "2" in out["detail"]
    # At the first reading, before any wait.
    assert clock.sleeps == []


def test_worktree_dirtied_during_wait_blocks(env, capsys) -> None:
    repo, fake, clock, pr_ready = env
    fake.pr["checks"] = [check("Tests (100% Coverage)", "pending")]
    clock.on_sleep.append(lambda: (repo.work / "late.txt").write_text("x\n"))
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert (rc, out["status"]) == (3, "blocked")
    assert out["blockers"] == ["uncommitted"]
    assert out["local"]["uncommitted"] == ["?? late.txt"]
    assert fake.times("view") == [0.0, 15.0]


def test_merged_with_local_work_reports_both(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    pr_head = repo.head()
    repo.commit("local.txt")
    (repo.work / "notes.txt").write_text("x\n")
    fake.pr.update(headRefOid=pr_head, state="MERGED", mergeable="UNKNOWN", mergeStateStatus="UNKNOWN")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (3, "blocked")
    assert out["blockers"] == ["merged", "uncommitted", "unpushed"]
    assert out["local"] == {"uncommitted": ["?? notes.txt"], "unpushed": 1, "harness_unpushed": 0}


# --------------------------------------------------------------------------- #
# The harness as a submodule
# --------------------------------------------------------------------------- #


@pytest.fixture
def harness(repo: Repo) -> HarnessOrigin:
    """The sample's ``SPHarness/`` made a submodule, on the base and on the branch, both pushed: ``repo`` is a copy of
    that state when a test takes this fixture."""
    return HarnessOrigin.at(repo.origin.parent)


def _made_inside(repo: Repo) -> str:
    """A commit made in the submodule, which its origin does not have, recorded by the project; the project's."""
    repo.commit("mine.py", cwd=repo.work / "SPHarness")
    repo.git("commit", "-q", "-m", "record it", "SPHarness")
    return repo.head()


def test_an_unpublished_commit_of_the_submodule_blocks(env, capsys, harness: HarnessOrigin) -> None:
    """Recorded by the PR's head, the worktree behind it: the project's status is clean."""
    repo, fake, clock, pr_ready = env
    head = _made_inside(repo)
    repo.git("push", "-q", "--no-recurse-submodules", "origin", BRANCH)
    repo.git("reset", "-q", "--hard", "HEAD~1")
    repo.git("submodule", "--quiet", "update", "--init", "SPHarness")
    fake.pr.update(headRefOid=head, baseRefName=SAMPLE_BASE)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=180))
    assert (rc, out["status"]) == (3, "blocked")
    assert out["blockers"] == ["harness-unpushed"]
    assert out["local"] == {"uncommitted": [], "unpushed": 0, "harness_unpushed": 1}
    assert "1 commit(s) inside SPHarness/ that are on no branch of its origin" in out["detail"]
    assert clock.sleeps == [] and fake.times("checks") == []


def test_a_merged_pr_still_shows_the_commit_it_brought(env, capsys, harness: HarnessOrigin) -> None:
    """The base records it once merged, a merge not fetched here: it is the task's all the same, and only the worktree
    holds it."""
    repo, fake, _clock, pr_ready = env
    head = _made_inside(repo)
    base = repo.git("rev-parse", f"origin/{SAMPLE_BASE}")
    merge = repo.git("commit-tree", f"{head}^{{tree}}", "-p", base, "-p", head, "-m", "merge")
    repo.git("push", "-q", "--no-recurse-submodules", "origin", f"{head}:{BRANCH}", f"{merge}:{SAMPLE_BASE}")
    repo.git("update-ref", f"refs/remotes/origin/{SAMPLE_BASE}", base)
    view = {"state": "MERGED", "baseRefName": SAMPLE_BASE, "mergeCommit": {"oid": "a" * 40}}
    fake.pr.update(headRefOid=head, **view)
    _rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert out["blockers"] == ["merged", "harness-unpushed"]


def test_a_submodule_that_cannot_be_read_is_a_failed_read(env, capsys, harness: HarnessOrigin) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=repo.head(), baseRefName=SAMPLE_BASE)
    inside = repo.work / "SPHarness" / ".git"
    real = fake.real_run

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["git", "-C", str(inside.parent)] and cmd[3] == "rev-list":
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: bad object")
        return real(cmd, **kwargs)

    fake.real_run = run
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "fatal: bad object" in out["detail"]


# --------------------------------------------------------------------------- #
# Failures
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "response",
    [(1, "", "GraphQL: Could not resolve to a PullRequest"), (0, "not json", ""), (0, "[1, 2]", "")],
    ids=["exit-1", "not-json", "not-an-object"],
)
def test_gh_view_unreadable_is_error(env, capsys, response: Response) -> None:
    repo, fake, _clock, pr_ready = env
    fake.github.answers["pr view"] = [response]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=30))
    assert rc == 2
    assert out["status"] == "error"
    assert out["head_sha"] is None
    assert out["pr"] == PR
    assert "gh pr view" in out["detail"]
    # Retried at every poll while --wait lasts.
    assert fake.times("view") == [0.0, 15.0, 30.0]


def test_gh_view_without_head_is_a_failed_read(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid=None)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "headRefOid" in out["detail"]


@pytest.mark.parametrize(
    "response",
    [(1, "", "HTTP 502: Bad Gateway"), (0, '{"not": "a list"}', "")],
    ids=["gh-error", "not-a-list"],
)
def test_checks_unreadable_is_a_failed_read(env, capsys, response: Response) -> None:
    repo, fake, _clock, pr_ready = env
    fake.github.answers["pr checks"] = [response]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "gh pr checks" in out["detail"]


@pytest.mark.parametrize(
    "response",
    [(1, "", "HTTP 502: Bad Gateway"), (0, "not json", ""), (0, '{"not": "a list"}', "")],
    ids=["gh-error", "not-json", "not-a-list"],
)
def test_runs_unreadable_is_a_failed_read(env, capsys, response: Response) -> None:
    """Never ready on a doubt."""
    repo, fake, _clock, pr_ready = env
    fake.github.answers["run list"] = [response]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "gh run list" in out["detail"]


def test_checks_json_read_whatever_the_exit_code(env, capsys) -> None:
    """``gh pr checks`` may exit 8 on pending checks: stdout is still read."""
    repo, fake, _clock, pr_ready = env
    fake.github.answers["pr checks"] = [(8, json.dumps([check("Tests (100% Coverage)", "pending")]), "")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (4, "pending")


def test_late_failure_keeps_last_verdict(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.github.answers["pr checks"] = [[check("Tests (100% Coverage)", "pending")], (1, "", "HTTP 502")]
    rc, out = run_main(capsys, pr_ready, *ready_args(repo, wait=30))
    assert (rc, out["status"]) == (4, "pending")
    assert out["pending"] == ["Tests (100% Coverage)"]
    assert fake.times("view") == [0.0, 15.0, 30.0]


def test_head_still_missing_is_a_failed_read(env, capsys) -> None:
    repo, fake, _clock, pr_ready = env
    fake.pr.update(headRefOid="1234567890123456789012345678901234567890")
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "1234567890123456789012345678901234567890" in out["detail"]


def test_git_status_failure_is_a_failed_read(env, capsys, monkeypatch) -> None:
    repo, fake, _clock, pr_ready = env
    original = fake.__call__

    def broken(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:1] == ["git"] and "status" in cmd:
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: index file corrupt")
        return original(cmd, **kwargs)

    import utils  # type: ignore[import-not-found]

    monkeypatch.setattr(utils, "run", broken)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "git status" in out["detail"]


@pytest.mark.parametrize(
    ("command", "rc", "stdout"),
    [("merge-base", 128, ""), ("rev-list", 128, "")],
    ids=["merge-base-error", "rev-list-error"],
)
def test_ancestry_failure_is_a_failed_read(env, capsys, monkeypatch, command: str, rc: int, stdout: str) -> None:
    repo, fake, _clock, pr_ready = env
    pr_head = repo.head()
    repo.commit("local.txt")
    fake.pr.update(headRefOid=pr_head)
    original = fake.__call__

    def broken(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:1] == ["git"] and command in cmd:
            return subprocess.CompletedProcess(cmd, rc, stdout, "fatal: broken")
        return original(cmd, **kwargs)

    import utils  # type: ignore[import-not-found]

    monkeypatch.setattr(utils, "run", broken)
    code, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (code, out["status"]) == (2, "error")
    assert command in out["detail"]


@pytest.mark.parametrize(
    "case",
    [
        "missing-pr",
        "zero-pr",
        "negative-wait",
        "work-dir-absent",
        "outside-git",
        "git-dir",
    ],
)
def test_bad_arguments_are_errors(env, capsys, tmp_path: Path, case: str) -> None:
    repo, fake, clock, pr_ready = env
    outside = tmp_path / "plain"
    outside.mkdir()
    work = str(repo.work)
    args = {
        "missing-pr": ["--work-dir", work],
        "zero-pr": ["--pr", "0", "--work-dir", work],
        "negative-wait": ["--pr", str(PR), "--work-dir", work, "--wait", "-1"],
        "work-dir-absent": ["--pr", str(PR), "--work-dir", str(tmp_path / "nope")],
        "outside-git": ["--pr", str(PR), "--work-dir", str(outside)],
        "git-dir": ["--pr", str(PR), "--work-dir", str(repo.work / ".git")],
    }[case]
    rc, out = run_main(capsys, pr_ready, *args)
    assert rc == 2
    assert out["status"] == "error"
    assert out["head_sha"] is None
    # At once: no wait, no gh call.
    assert clock.sleeps == []
    assert fake.gh_calls == []


def test_unexpected_exception_is_error(env, capsys, monkeypatch) -> None:
    repo, _fake, _clock, pr_ready = env

    def boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("unexpected")

    monkeypatch.setattr(pr_ready, "run_gh", boom)
    rc, out = run_main(capsys, pr_ready, *ready_args(repo))
    assert (rc, out["status"]) == (2, "error")
    assert "unexpected" in out["detail"]
    assert out["pr"] == PR
