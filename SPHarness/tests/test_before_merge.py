"""``before_merge.py``: whether the pull request of a task can be merged as it stands, and why not.

Git is real: the sample project, its origin and the task's worktree. The review is played by the commands of
``review_ledger.py``, through the driver of its own tests, and GitHub is the fake of ``test_pr_ready.py``, which also
lists the task's pull request here.
"""

from __future__ import annotations

import importlib
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._ci_runs import Clock, ci_run
from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_NAMES, Sample, make_sample, write_files
from SPHarness.tests.test_pr_ready import GREEN, FakeGh, check, ok
from SPHarness.tests.test_review_ledger import BRANCH, ISSUE, Ledger, _asked, _finding, _obj

PR = 9
URL = f"https://github.com/acme/sample/pull/{PR}"
CODE = "src/sample/hello.py"


class GitHub(FakeGh):
    """The pull request of the task, whose head is the branch's on the origin; ``states`` are the merge states of the
    next readings, the last one kept."""

    def __init__(self, sample: Sample, real_run: Callable[..., subprocess.CompletedProcess[str]], clock: Clock) -> None:
        super().__init__(real_run, clock)
        self.sample = sample
        self.states = ["CLEAN"]
        self.listed: tuple[int, str] | None = None

    def head(self) -> str:
        return self.sample.git("rev-parse", BRANCH, cwd=self.sample.origin).stdout.strip()

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "pr", "list"]:
            assert cmd[cmd.index("--head") + 1] == BRANCH
            pr = {"number": PR, "url": URL, "baseRefName": SAMPLE_BASE, "headRefOid": self.head()}
            code, out = self.listed or (0, json.dumps([pr]))
            return subprocess.CompletedProcess(cmd, code, out, "gh: Bad Gateway (HTTP 502)" if code else "")
        if cmd[:3] == ["gh", "pr", "view"]:
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            mergeable = "UNKNOWN" if state == "UNKNOWN" else "MERGEABLE"
            view = self.view(headRefOid=self.head(), baseRefName=SAMPLE_BASE, mergeStateStatus=state)
            self.views = [ok({**view, "mergeable": mergeable})]
        return super().__call__(cmd, **kwargs)


class Task:
    """A task whose code is written and whose pull request is open, and the script run from the main checkout."""

    def __init__(self, sample: Sample, work: Path, github: GitHub, led: Ledger) -> None:
        self.sample = sample
        self.work = work
        self.github = github
        self.led = led

    def commit(self, files: dict[str, str]) -> None:
        write_files(self.work, files)
        self.sample.git("add", "-A", cwd=self.work)
        self.sample.git("commit", "-q", "-m", "work", cwd=self.work)

    def push(self) -> None:
        self.sample.git("push", "-q", "origin", BRANCH, cwd=self.work)

    def __call__(self, issue: int = ISSUE, code: int = 0) -> dict[str, Any]:
        """The answer, on the branch as it is pushed now."""
        import before_merge  # type: ignore[import-not-found]

        self.push()
        self.led.capsys.readouterr()
        result = before_merge.main(["--issue", str(issue)])
        out = json.loads(self.led.capsys.readouterr().out)
        assert result == code, out
        if code:
            assert set(out) == {"error", "detail"} and out["detail"]
        else:
            assert out["clear"] is (out["why"] == [])
        return dict(out)


@pytest.fixture
def task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Task:
    import pr_ready  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    sample = make_sample(tmp_path / "sample", monkeypatch)
    work = sample.worktrees / BRANCH
    sample.git("worktree", "add", "-q", "-b", BRANCH, str(work))
    clock = Clock()
    github = GitHub(sample, utils.run, clock)
    monkeypatch.setattr(utils, "run", github)
    monkeypatch.setattr(pr_ready, "_now", clock.now)
    monkeypatch.setattr(pr_ready, "_sleep", clock.sleep)
    monkeypatch.chdir(sample.main)
    made = Task(sample, work, github, Ledger(importlib.import_module("review_ledger"), work, capsys, monkeypatch))
    made.commit({CODE: "1\n", "docs/epics/SMP-47/README.md": "mine\n"})
    return made


def test_a_reviewed_pull_request_that_is_green_is_clear(task: Task) -> None:
    """The base moved, elsewhere: how much is told, and it is no reason. The documents of an epic never are."""
    task.led.round(_obj([_finding(severity="nice-to-have", verdict=None, evidence=None)]))
    task.sample.push_from_elsewhere({"elsewhere.py": "1\n", "docs/epics/SMP-47/README.md": "theirs\n"})
    before = task.sample.git("status", "--porcelain", "--branch", cwd=task.work).stdout
    out = task()
    assert out == {
        "issue": ISSUE,
        "pr": PR,
        "url": URL,
        "clear": True,
        "why": [],
        "ready": {"status": "ready", "detail": out["ready"]["detail"]},
        "base": {"branch": SAMPLE_BASE, "files": 2, "shared": []},
        "review": {
            "clean": True,
            "rounds": 1,
            "findings": 1,
            "fixed": 0,
            "skipped": 1,
            "left": [],
            "unreviewed": False,
            "why": out["review"]["why"],
        },
    }
    assert task.sample.git("status", "--porcelain", "--branch", cwd=task.work).stdout == before


@pytest.mark.parametrize("bucket", ["fail", "pending"])
def test_a_check_that_fails_or_runs_is_a_reason_said_with_no_wait(task: Task, bucket: str) -> None:
    task.led.round(_obj())
    task.github.checks = [ok([*GREEN, check("Slow", bucket)])]
    out = task()
    [why] = out["why"]
    assert out["ready"]["status"] == {"fail": "failed", "pending": "pending"}[bucket]
    assert out["ready"]["detail"] in why and "Slow" in why
    assert task.github.clock.sleeps == []


@pytest.mark.parametrize("listed", [GREEN, []], ids=["others-listed", "none-listed"])
def test_a_run_with_no_check_listed_yet_is_not_waited_for(task: Task, listed: list[dict[str, str]]) -> None:
    task.led.round(_obj())
    task.github.checks = [ok(listed)]
    task.github.runs = [ok([ci_run("Slow", "queued")])]
    assert task()["ready"]["status"] == "pending"
    assert task.github.clock.sleeps == []


def test_a_state_that_github_computes_is_read_again(task: Task) -> None:
    task.led.round(_obj())
    task.github.states = ["UNKNOWN", "UNKNOWN", "CLEAN"]
    assert task()["clear"] is True
    task.github.states = ["UNKNOWN"]
    started = task.github.clock.t
    assert task()["ready"]["status"] == "pending"
    assert task.github.clock.t - started == 30


def test_a_file_that_the_base_changed_too_is_a_reason(task: Task) -> None:
    task.led.round(_obj())
    task.sample.push_from_elsewhere({CODE: "2\n", "elsewhere.py": "1\n"})
    out = task()
    assert out["base"] == {"branch": SAMPLE_BASE, "files": 2, "shared": [CODE]}
    [why] = out["why"]
    assert CODE in why


def test_a_review_that_is_not_over_is_a_reason(task: Task) -> None:
    out = task()
    assert (out["clear"], out["review"]["clean"], out["review"]["rounds"]) == (False, False, 0)
    assert out["review"]["unreviewed"] is True
    task.led.start()
    task.led.add(_obj([_asked()]))
    task.led.commit_ledger()
    out = task()
    assert (out["review"]["clean"], out["review"]["left"], out["review"]["unreviewed"]) == (False, ["F-001"], False)
    [why] = out["why"]
    assert "F-001" in why


def test_code_after_the_last_round_of_a_loop_that_asks_for_another_is_a_reason(task: Task) -> None:
    task.led.round(_obj())
    task.commit({CODE: "2\n"})
    out = task()
    assert (out["review"]["clean"], out["review"]["unreviewed"], len(out["why"])) == (False, True, 1)


def test_code_pushed_from_elsewhere_is_code_that_no_round_read(task: Task) -> None:
    """The worktree is behind the pull request, whose head is what the merge takes."""
    task.led.round(_obj())
    task.push()
    task.sample.push_from_elsewhere({CODE: "2\n"}, BRANCH)
    task.led.monkeypatch.setattr(task, "push", lambda: None)
    out = task()
    assert (out["ready"]["status"], out["clear"]) == ("ready", False)
    assert (out["review"]["clean"], out["review"]["unreviewed"]) == (False, True)


@pytest.mark.parametrize("what", ["a discovery", "an open finding"])
def test_what_is_left_is_read_at_the_head_of_the_pull_request(task: Task, what: str) -> None:
    """Recorded from another clone, in the story or in the ledger alone, and not pulled here."""
    path = SAMPLE_NAMES.story_path(ISSUE)
    task.commit({path: "# Story\n"})
    task.led.round(_obj())
    task.push()
    behind = task.sample.git("rev-parse", "HEAD", cwd=task.work).stdout.strip()
    if what == "a discovery":
        found = "# Story\n\n## Follow-ups\n\n### Found during implementation\n\n- D-1 — A gap — found in x. Free.\n"
        task.commit({path: found})
    else:
        task.led.start("--force-full")
        task.led.add(_obj([_asked()]))
        task.led.commit_ledger()
    task.push()
    task.sample.git("reset", "-q", "--hard", behind, cwd=task.work)
    task.led.monkeypatch.setattr(task, "push", lambda: None)
    out = task()
    left = {"a discovery": "D-1", "an open finding": "F-001"}[what]
    assert (out["ready"]["status"], out["clear"], out["review"]["left"]) == ("ready", False, [left])


def test_a_discovery_that_cannot_be_read_is_a_reason_until_it_is_corrected(task: Task) -> None:
    """No script offers it: it would be lost."""
    path = SAMPLE_NAMES.story_path(ISSUE)
    found = "# Story\n\n## Follow-ups\n\n### Found during implementation\n\n"
    task.commit({path: f"{found}- D-1 - A gap found in x\n"})
    task.led.round(_obj())
    out = task()
    assert (out["review"]["clean"], out["review"]["left"]) == (False, [])
    [why] = out["why"]
    assert "- D-1 - A gap found in x" in why
    task.commit({path: f"{found}- ~~D-1 — A gap — found in x. Free.~~ Absorbed: done here.\n"})
    assert task()["clear"] is True


def test_a_discovery_is_left_until_it_has_an_outcome(task: Task) -> None:
    story = "# Story\n\n## Follow-ups\n\n### Found during implementation\n\n- D-1 — A gap — found in x. Free.\n"
    task.commit({SAMPLE_NAMES.story_path(ISSUE): story})
    task.led.round(_obj())
    out = task()
    assert (out["review"]["clean"], out["review"]["left"], len(out["why"])) == (False, ["D-1"], 1)
    task.led.ok("followup", "--keys", "D-1", "--drop", "not worth it")
    task.led.commit_ledger()
    out = task()
    assert (out["clear"], out["review"]["left"]) == (True, [])


def test_a_loop_closed_on_a_fix_that_nobody_read_is_clean_and_says_it(task: Task) -> None:
    """As a factory task ends by rule."""
    axes = {"kind": "feature", "target": "factory", "lane": "feature-factory"}
    task.led.monkeypatch.setattr(task.led.mod, "_task_axes", lambda issue: axes)
    task.led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("accepted", None)})
    assert task()["review"]["left"] == ["F-001"]
    task.commit({CODE: "the fix\n"})
    task.led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    task.led.commit_ledger()
    out = task()
    assert out["clear"] is True
    review = out["review"]
    assert (review["clean"], review["unreviewed"], review["fixed"], review["left"]) == (True, True, 1, [])


def test_a_loop_that_the_user_stopped_is_clean_once_what_it_leaves_has_an_outcome(task: Task) -> None:
    task.led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    task.led.ok("cap", "--decision", "finish", "--note", "good enough")
    task.led.commit_ledger()
    out = task()
    assert (out["clear"], out["review"]["left"]) == (False, ["F-001"])
    task.led.ok("followup", "--keys", "F-001", "--drop", "not worth it")
    task.led.commit_ledger()
    out = task()
    assert (out["clear"], out["review"]["left"], out["review"]["fixed"]) == (True, [], 0)


def test_a_task_with_no_worktree_or_no_open_pull_request(task: Task) -> None:
    assert task(ISSUE + 1, code=1)["error"] == "no worktree"
    task.github.listed = (0, "[]")
    assert task(code=1)["error"] == "no open pull request"


@pytest.mark.parametrize("unread", ["pr list", "pr checks", "origin", "ledger", "arguments"])
def test_what_cannot_be_read_is_an_error(task: Task, unread: str) -> None:
    """Never "clear", nor a reason not to merge."""
    task.led.round(_obj())
    if unread == "pr list":
        task.github.listed = (1, "")
    elif unread == "pr checks":
        task.github.checks = [(1, "", "gh: Bad Gateway (HTTP 502)")]
    elif unread == "origin":
        task.push()
        task.led.monkeypatch.setattr(task, "push", lambda: None)
        task.sample.git("remote", "set-url", "origin", str(task.sample.root / "gone"))
    elif unread == "ledger":
        task.commit({SAMPLE_NAMES.ledger_path(ISSUE): "<<<<<<< ours\n"})
    task(0 if unread == "arguments" else ISSUE, code=2)
