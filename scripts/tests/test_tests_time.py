"""``scripts/tests_time.py``: what the harness's tests take, said on the pull request of a task."""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import ROOT

from SPHarness.tests._fake_github import PULL_URL, FakeGitHub

OWN, HEAD = "XX_50", "a" * 40
START = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
# The tasks merged, the last one first. GitHub lists them by their number.
MERGED = {"XX_1": 21, "XX_4": 24, "XX_2": 22, "XX_3": 23}

Kept = tuple[str, str, bool, int]


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """The tool, its main checkout in the test's directory, with a reference of 100 s on GitHub and in Docker."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    module = importlib.import_module("tests_time")
    monkeypatch.setattr(module, "REFERENCE", {module.GITHUB: 100, "docker": 100})
    monkeypatch.setattr(module.tests_place, "main_checkout", lambda tree: tmp_path / "main")
    return module


@pytest.fixture
def github(tool: Any, monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    """The task's pull request, 50, open, and those of :data:`MERGED`."""
    github = FakeGitHub()
    github.add_pr(OWN, 50, headRefOid=HEAD)
    for days, (branch, number) in enumerate(MERGED.items()):
        merged = (START - timedelta(days=days)).isoformat()
        github.add_pr(branch, number, state="MERGED", mergedAt=merged)
    monkeypatch.setattr(tool.utils, "run_gh", github.gh)
    monkeypatch.setattr(tool.pr_ready, "run_gh", github.gh)
    return github


@pytest.fixture
def say(tool: Any, github: FakeGitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Callable[..., list[str]]:
    """The lines of the text, once the runs of GitHub took ``steps``, the most recent first, and this machine kept
    ``kept``, the oldest first: branch, place, alone, seconds."""

    def lines(steps: list[tuple[str, int]], kept: list[Kept], head: str = HEAD) -> list[str]:
        github.runs = [_run(tool, index, *step, head) for index, step in enumerate(steps, 1)]
        file = tmp_path / "main" / tool.verify.TIMES
        file.parent.mkdir(parents=True, exist_ok=True)
        names = ("branch", "where", "alone", "seconds")
        times = [{"at": START.isoformat(), **dict(zip(names, time, strict=True))} for time in kept]
        file.write_text("".join(f"{json.dumps(time)}\n" for time in times) + '{"cut', encoding="utf-8")
        assert tool.main(["--pr", "50"]) == 0
        return capsys.readouterr().out.splitlines()

    return lines


def _run(tool: Any, number: int, branch: str, seconds: int, head: str) -> dict[str, Any]:
    step = {
        "name": tool.STEP,
        "conclusion": "success",
        "startedAt": START.isoformat(),
        "completedAt": (START + timedelta(seconds=seconds)).isoformat(),
    }
    jobs = [{"steps": []}, {"steps": [{**step, "name": "Another step", "completedAt": START.isoformat()}, step]}]
    return {"databaseId": number, "headBranch": branch, "headSha": head, "conclusion": "success", "jobs": jobs}


def _docker(times: dict[str, int], *, alone: bool = True) -> list[Kept]:
    return [(branch, "docker", alone, seconds) for branch, seconds in times.items()]


def test_the_text(say: Callable[..., list[str]]) -> None:
    others = dict.fromkeys(MERGED, 124)
    when = f"{START.astimezone():%d %B at %H:%M}"

    # Each last time, the one of the last task merged, the reference. The median is below the threshold.
    steps = [(OWN, 300), (OWN, 90), *others.items(), ("XX_1", 900)]
    kept = [("XX_1", "docker", True, 900), *_docker(others), (OWN, "machine", True, 5), (OWN, "docker", True, 300)]
    lines = say(steps, kept)
    assert lines[0] == "Time of the harness's tests"
    assert [line for line in lines if line.startswith("- ")] == [
        "- GitHub: 5 min 00 s; before, 2 min 04 s (#21); reference, 1 min 40 s.",
        f"- This machine, in Docker: 5 min 00 s, {when}; before, 2 min 04 s (#21); reference, 1 min 40 s.",
    ]
    assert not _heavy(lines)

    # The median of five reaches it, whatever a run that was not alone took, then with one time missing.
    heavy = {**others, "XX_1": 125, "XX_3": 125}
    kept = [*_docker(heavy), (OWN, "docker", True, 125), *_docker({OWN: 10, "XX_1": 10}, alone=False)]
    lines = say([(OWN, 125), *heavy.items()], kept, head="b" * 40)
    assert [line.partition(":")[0] for line in _heavy(lines)] == [
        "The tests have grown heavy (GitHub)",
        "The tests have grown heavy (This machine, in Docker)",
    ]
    assert lines[2].startswith("- GitHub: 2 min 05 s, not that of the last push; ")
    assert f": 10 s, {when}, beside another run; its last run alone, 2 min 05 s; before, 2 min 05 s (#21)" in lines[3]
    del heavy["XX_2"]
    assert not _heavy(say([(OWN, 900), *heavy.items()], [*_docker(heavy), (OWN, "docker", True, 900)]))

    # On this machine without Docker, there is no reference, and the times of Docker count for nothing.
    lines = say([], [*_docker(others), (OWN, "machine", False, 60)])
    assert lines[2:4] == [
        "- GitHub: no time yet for this task; none before; reference, 1 min 40 s.",
        f"- This machine, without Docker: 1 min 00 s, {when}, beside another run; none of its runs was alone; "
        "none before; no reference.",
    ]


def _heavy(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("The tests have grown heavy")]


def test_what_is_missing_is_said(say: Callable[..., list[str]], github: FakeGitHub) -> None:
    """One read that fails leaves the others; a comment that cannot be written, the text."""
    github.refuse = {"run list", "pr comment"}
    lines = say([(OWN, 60)], _docker({"XX_1": 70, OWN: 80}))
    unread = (
        "- GitHub: the time of this task could not be read; the time before could not be read; reference, 1 min 40 s."
    )
    assert lines[2] == unread
    assert "1 min 20 s" in lines[3] and "before, 1 min 10 s (#21)" in lines[3]
    assert any(line.startswith("Could not be read: gh run list failed") for line in lines)
    assert lines[-1].startswith("This text could not be written on the pull request: gh pr comment failed")

    # What was not read is never said to be missing, and one read does not stop the next one.
    github.refuse = {"run view"}
    github.during("run view", github.refuse.clear, after=True)
    lines = say([(OWN, 60), ("XX_1", 70)], [])
    assert lines[2].startswith("- GitHub: the time of this task could not be read; before, 1 min 10 s (#21)")

    github.explode = {"pr view", "pr list"}
    lines = say([(OWN, 60)], _docker({OWN: 80}))
    assert lines[2] == unread
    assert "in Docker: the time of this task could not be read; the time before could not be read" in lines[3]
    assert any("gh pr view could not run" in line and "gh pr list could not run" in line for line in lines)


def test_one_comment(say: Callable[..., list[str]], github: FakeGitHub) -> None:
    pr = github.pr(50)
    pr["comments"] = [{"body": "Mine: Time of the harness's tests", "url": f"{PULL_URL}50#issuecomment-1"}]
    say([(OWN, 60)], [])
    lines = say([(OWN, 61)], [])
    assert [comment["body"] for comment in pr["comments"][1:]] == ["\n".join(lines)]
    assert "1 min 01 s" in lines[2]


def test_the_step_of_the_workflow(tool: Any) -> None:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / tool.WORKFLOW).read_text(encoding="utf-8"))
    assert tool.STEP in [step.get("name") for job in workflow["jobs"].values() for step in job["steps"]]
