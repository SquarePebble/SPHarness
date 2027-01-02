"""Tests for ``SPHarness/scripts/setup_task.py``.

The declaration truth table lives in ``test_targets.py``; these pin the
wiring: refusals come before any branch or worktree work, the next phase
follows the lane, and the script prints the text the user reads.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._gitrepo import make_repo
from SPHarness.tests._sample import SAMPLE_BASE, Sample, commit_on, make_sample
from SPHarness.tests.conftest import FakeClaude, write_harness_python, write_settings

AUTH = ["claude", "auth", "status"]


def _logged_in(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(cmd, 0, '{"loggedIn": true}', "")


@pytest.fixture(autouse=True)
def _records(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The session record of every setup, and the sweep's guard files, land in a temporary directory, never in a real
    ``.git``: the main checkout of most tests here is a plain directory, where a real one is always a repository."""
    from launchers import sessions

    records = tmp_path_factory.mktemp("sph-sessions")
    monkeypatch.setattr(sessions, "sessions_dir", lambda _work_dir: records)
    monkeypatch.setattr(sessions, "record_path", lambda _work_dir, issue: records / f"SMP_{issue}.json")
    return records


@pytest.fixture(autouse=True)
def _claude_lists_nothing(fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The sweep's ``claude agents`` is answered here, with nothing listed, and ``claude`` is logged in: no test starts the fake ``claude`` of
    ``PATH``, a process. Every other command is the real one's. A test that gives ``subprocess.run`` its own answers
    replaces this one; the fake's log, read when the test ends, says that none reached ``PATH``."""
    real_run = subprocess.run

    def run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
        if cmd[:2] == ["claude", "agents"]:
            return subprocess.CompletedProcess(cmd, 0, "[]", "")
        if cmd == AUTH:
            return _logged_in(cmd)
        return real_run(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    yield
    assert fake_claude.calls() == [], "the fake claude of PATH ran as a process"


class BaseWorld:
    """What ``task_base`` answers the setup — the branches on origin, the local task branches — and the
    label calls it received (``("ensure", base)``, and ``("set", issue, base, labels)`` for an edit that changes
    something, as ``task_base.set_label`` decides)."""

    def __init__(self) -> None:
        self.origin = {SAMPLE_BASE, "integration", "beta-test"}
        self.branches: set[str] = set()
        self.calls: list[tuple] = []
        self.label_error: str | None = None
        self.origin_error: str | None = None
        self.branch_error: str | None = None
        self.on_ensure: Any = None

    def local_branch(self, where: Any, branch: str) -> bool | str:
        self.calls.append(("local_branch", branch))
        return self.branch_error if self.branch_error is not None else branch in self.branches

    def remote_heads(self, where: Any, branches: list[str]) -> dict[str, str] | str:
        self.calls.append(("remote_heads", tuple(branches)))
        if self.origin_error is not None:
            return self.origin_error
        return {branch: "0" * 40 for branch in branches if branch in self.origin}

    def ensure_label(self, base: str) -> str | None:
        if self.on_ensure is not None:
            self.on_ensure()
        self.calls.append(("ensure", base))
        return self.label_error

    def set_label(self, where: Any, issue: int, base: str, labels: list[str]) -> str | None:
        import task_base

        if task_base.unchanged(labels, base):
            return None
        self.calls.append(("set", issue, base, list(labels)))
        return self.label_error

    def label_calls(self) -> list[tuple]:
        return [call for call in self.calls if call[0] in ("ensure", "set")]


@pytest.fixture(autouse=True)
def base_world(monkeypatch: pytest.MonkeyPatch) -> BaseWorld:
    """The origin checks and the label calls of the setup are answered here; a case changes the world."""
    import project_settings
    import task_base

    world = BaseWorld()
    for name in ("local_branch", "remote_heads", "ensure_label", "set_label"):
        monkeypatch.setattr(task_base, name, getattr(world, name))
    monkeypatch.setattr(project_settings, "processes", _RealRefFormat(project_settings.processes, subprocess.run))
    return world


class _RealRefFormat:
    """``processes`` as ``project_settings`` sees it: ``git check-ref-format`` (the base name check) always runs
    for real, every other call goes to ``subprocess.run`` as the test has it, faked or not."""

    def __init__(self, processes: Any, real_run: Any) -> None:
        self._processes = processes
        self._real_run = real_run

    def run(self, cmd: list[str], **kwargs: Any) -> Any:
        if cmd[:2] == ["git", "check-ref-format"]:
            return self._real_run(cmd, capture_output=True, text=True, check=False)
        return self._processes.run(cmd, **kwargs)


def _make_fake_run(labels: list[str], **switches: Any):
    """``(fake_run, seen_cmds)``: the read of issue 42, which has ``labels``, from the fake GitHub with its
    ``switches``. Any other command is refused."""
    github = FakeGitHub(**switches)
    github.add(42, labels=labels)
    seen: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(list(cmd))
        if cmd[:3] in (["gh", "issue", "view"], ["gh", "api", "graphql"]):
            return github(cmd, **kwargs)
        raise AssertionError(f"unexpected command after refusal: {cmd}")

    return fake_run, seen


# The issue is read with its links, or alone when they cannot be read.
_either_read = pytest.mark.parametrize("refuse", [set(), {"read"}], ids=["with-its-links", "alone"])


@_either_read
def test_undeclared_issue_refuses_with_backfill_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], refuse: set[str]
) -> None:
    """The refusal is enforcement BY CONSTRUCTION: it comes before the fetch/branch/worktree machinery, so a refused
    issue never touches git (the fake raises on any command but a read of the issue)."""
    import setup_task

    import utils

    fake_run, _seen = _make_fake_run(["bug"], refuse=refuse)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--no-worktree"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert "error" in out
    assert set(out["missing"]) == {"kind", "target"}
    # Actionable, with the REAL issue number substituted.
    assert "gh issue edit 42 --add-label" in out["detail"]
    assert "<N>" not in out["detail"]


@pytest.mark.parametrize("how", ["refuse", "explode"])
def test_an_issue_that_cannot_be_read_stops_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    """Neither with its links nor alone: exit 1, before any git command."""
    import setup_task

    import utils

    fake_run, seen = _make_fake_run([], **{how: {"read", "issue view"}})
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--no-worktree"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 1
    assert json.loads(capsys.readouterr().out).keys() == {"error", "detail"}
    assert len(seen) == 2


@_either_read
@pytest.mark.parametrize("labels", [[], ["kind:feature", "target:product"]], ids=["no-lane", "a-lane"])
def test_an_epic_is_never_set_up(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    base_world: BaseWorld,
    labels: list[str],
    refuse: set[str],
) -> None:
    """The stop comes before the lane's check, and nothing is made: the fake refuses any command but the read."""
    import setup_task

    import utils

    fake_run, _seen = _make_fake_run([*labels, "scale:epic"], refuse=refuse)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--no-worktree"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    assert out.keys() == {"stop", "issue", "message"}
    assert (out["stop"], out["issue"]) == ("epic", 42)
    assert base_world.calls == []


def test_new_refuses_the_epic_label(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    import setup_task

    import utils

    fake_run, seen = _make_fake_run([])
    monkeypatch.setattr(utils, "run", fake_run)
    body = tmp_path / "body.md"
    body.write_text("An idea.\n", encoding="utf-8")
    labels = "kind:feature,target:product,scale:epic"
    monkeypatch.setattr(
        "sys.argv", ["setup_task.py", "--new", "--title", "T", "--body-file", str(body), "--labels", labels]
    )
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out)["error"] == "bad arguments"
    assert seen == []


# ---------------------------------------------------------------------------
# The render hook fails loudly at worktree birth
# ---------------------------------------------------------------------------


def _fake_run_success(labels: list[str]):
    """Issue 42 with ``labels`` from the fake GitHub, and every git call OK."""
    github = FakeGitHub()
    github.add(42, labels=labels)
    return _fake_world(github)


def test_render_import_error_fails_loudly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path
) -> None:
    """A missing ``jinja2`` (function-local ImportError) → JSON error + exit 1, with the commands to paste, whatever the
    path holds."""
    import sys

    import setup_task

    import utils

    monkeypatch.setattr(utils, "run", _fake_run_success(["kind:feature", "target:factory"]))
    main = tmp_path / "a project"
    main.mkdir()
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: main)
    monkeypatch.setitem(sys.modules, "render_agents", None)  # import → ImportError
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--no-worktree", "--title", "T"])

    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "agent render failed"
    assert f"SPHarness/sph SPHarness/scripts/render_agents.py --work-dir '{main}', then " in out["detail"]
    assert out["detail"].endswith(f"next_step.py --next-cmd create-plan --work-dir '{main}' --issue 42")


def test_render_render_error_fails_loudly(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path
) -> None:
    """A ``RenderError`` from ``render_all`` → JSON error + exit 1."""
    import render_agents
    import setup_task

    import utils

    def _boom(*_a: Any, **_k: Any) -> None:
        raise render_agents.RenderError("boom")

    monkeypatch.setattr(utils, "run", _fake_run_success(["kind:feature", "target:factory"]))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(render_agents, "render_all", _boom)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--no-worktree", "--title", "T"])

    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "agent render failed"
    assert "boom" in out["detail"]


# ---------------------------------------------------------------------------
# setup_task forwards the labels' lane to the launcher
# ---------------------------------------------------------------------------


def test_setup_task_passes_labels_lane(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path
) -> None:
    import render_agents
    import setup_task
    import targets

    import utils

    labels = ["kind:bug", "target:product"]
    seen: dict = {}

    def build_payload(*_args: Any, **kwargs: Any) -> dict:
        seen.update(kwargs)
        return {"launch_error": None, "message": "fake"}

    monkeypatch.setattr(utils, "run", _fake_run_success(labels))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr(setup_task.phase_launch, "build_payload", build_payload)
    monkeypatch.setattr(
        "sys.argv",
        ["setup_task.py", "42", "--no-worktree", "--title", "T"],
    )

    setup_task.main()
    assert seen["lane"] == targets.parse_axes(labels)["lane"] == "bug-product"
    assert json.loads(capsys.readouterr().out)["launch_error"] is None


# ---------------------------------------------------------------------------
# An unknown `--next-cmd` is refused before any gh or git call
# ---------------------------------------------------------------------------


def test_unknown_phase_is_refused_before_any_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An unknown phase prints the error JSON and exits 2 with no ``gh``
    and no git call — both seams (``utils.run`` and the
    ``worktree-setup.sh`` subprocess) raise."""
    import setup_task
    from launchers.phases import PHASE_TO_AGENT

    import utils

    def no_call(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise AssertionError(f"a command ran before the phase check: {cmd}")

    monkeypatch.setattr(utils, "run", no_call)
    monkeypatch.setattr(setup_task.subprocess, "run", no_call)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: (_ for _ in ()).throw(AssertionError("git")))
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--next-cmd", "made-up-phase"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out == {
        "error": "unknown phase 'made-up-phase' — refusing to set up",
        "detail": "known phases: " + ", ".join(sorted(PHASE_TO_AGENT)),
    }


def test_the_move_of_the_harness_is_a_phase_the_setup_accepts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path
) -> None:
    """``/sph-update-harness`` sets its task up with ``--next-cmd update-harness``: past the phase check."""
    import sys

    import setup_task

    import utils

    monkeypatch.setattr(utils, "run", _fake_run_success(["kind:feature", "target:factory"]))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "render_agents", None)
    monkeypatch.setattr(
        "sys.argv", ["setup_task.py", "42", "--no-worktree", "--title", "T", "--next-cmd", "update-harness"]
    )
    with pytest.raises(SystemExit):
        setup_task.main()
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "agent render failed"
    assert "next_step.py --next-cmd update-harness" in out["detail"]


# ---------------------------------------------------------------------------
# The blocker checks, before any git command
# ---------------------------------------------------------------------------

_TASK = ["kind:feature", "target:factory"]


def _composite_run(gh: FakeGitHub, *, git_ok: bool):
    """The fake GitHub; git answered OK — or raising, to prove no git command ran."""
    git_seen: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh":
            return gh(cmd, **kwargs)
        git_seen.append(list(cmd))
        if not git_ok:
            raise AssertionError(f"a git command ran before the blocker check: {cmd}")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    return fake_run, git_seen


def _run_setup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
    gh: Any,
    argv_extra: list[str],
    *,
    git_ok: bool,
) -> list[list[str]]:
    import render_agents
    import setup_task

    import utils

    gh.issue(42).labels = _TASK
    fake_run, git_seen = _composite_run(gh, git_ok=git_ok)
    monkeypatch.setattr(utils, "run", fake_run)

    def main_worktree() -> Any:
        # Nothing is created before a stop. In this branch-only setup
        # `get_main_worktree` is the first git call of `main`, so a stop comes
        # before it; with a worktree, that read-only call comes first, for the
        # settings check.
        if not git_ok:
            raise AssertionError("get_main_worktree ran before the blocker check")
        return tmp_path

    monkeypatch.setattr(setup_task, "get_main_worktree", main_worktree)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr(
        "sys.argv",
        ["setup_task.py", "42", "--no-worktree", "--title", "T", *argv_extra],
    )
    setup_task.main()
    return git_seen


# The "set it up anyway" answer of a refused ``42 --no-worktree --title T``: the same call, despite the blockers.
_ANYWAY = "SPHarness/sph SPHarness/scripts/setup_task.py 42 --title T --no-worktree --despite-blockers"


@pytest.fixture
def github() -> Any:
    return FakeGitHub()


def test_open_blocker_stops_before_git(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Exit 3 with the ``open_blockers`` object, before any git command."""
    github.add(41, title="First part")
    github.add(42, blocked_by=[41])

    with pytest.raises(SystemExit) as exc:
        _run_setup(monkeypatch, tmp_path, github, [], git_ok=False)

    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    assert out.pop("message").startswith("#41 — First part — open")
    assert out.pop("answers") == [
        {"answer": "set it up anyway", "run": _ANYWAY},
        {"answer": "wait", "run": None},
    ]
    assert out == {
        "stop": "open_blockers",
        "issue": 42,
        "blockers": [{"number": 41, "title": "First part", "state": "open", "state_reason": "", "closed_at": None,
                      "repository": None}],
    }  # fmt: skip


def test_an_open_blocker_of_another_repository_stops_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Named with its repository: its number alone would be read as a local issue."""
    github.add(901, title="Outside", repo="acme/library")
    github.add(42, blocked_by=[901])

    with pytest.raises(SystemExit) as exc:
        _run_setup(monkeypatch, tmp_path, github, [], git_ok=False)

    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    assert out["stop"] == "open_blockers"
    assert [(ref["number"], ref["repository"]) for ref in out["blockers"]] == [(901, "acme/library")]
    assert out["message"].startswith("acme/library#901 — Outside — open")
    assert "wait for acme/library#901 to be done" in out["message"]
    assert [answer["answer"] for answer in out["answers"]] == ["set it up anyway", "wait"]


def test_open_blocker_stop_lists_abandoned(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """The open-blocker stop lists the open and abandoned blockers —
    never a blocker that is done."""
    github.add(39, title="Done", state="CLOSED")
    github.add(40, title="Dropped", state="CLOSED", state_reason="NOT_PLANNED", closed_at="2026-12-03T08:00:00Z")
    github.add(41, title="Open")
    github.add(42, blocked_by=[39, 40, 41])

    with pytest.raises(SystemExit) as exc:
        _run_setup(monkeypatch, tmp_path, github, [], git_ok=False)

    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    assert out["stop"] == "open_blockers"
    assert [ref["number"] for ref in out["blockers"]] == [40, 41]
    # The stop object carries the close time, so the agent only prints.
    assert out["blockers"][0] == {
        "number": 40,
        "title": "Dropped",
        "state": "closed",
        "state_reason": "not_planned",
        "closed_at": "2026-12-03T08:00:00Z",
        "repository": None,
    }


def test_abandoned_blocker_stops(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Every blocker closed, one as ``not_planned`` → the abandoned stop."""
    github.add(39, title="Done", state="CLOSED")
    github.add(40, title="Dropped", state="CLOSED", state_reason="NOT_PLANNED")
    github.add(38, title="Dup", state="CLOSED", state_reason="DUPLICATE")
    github.add(42, blocked_by=[38, 39, 40])

    with pytest.raises(SystemExit) as exc:
        _run_setup(monkeypatch, tmp_path, github, [], git_ok=False)

    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    assert "gh issue reopen 40, then /sph-setup-task --issue 40" in out.pop("message")
    assert out.pop("answers") == [
        {"answer": "set it up anyway", "run": _ANYWAY},
        {"answer": "close this task", "run": 'gh issue close 42 --reason "not planned"'},
        {"answer": "reopen #40 and set it up", "run": "gh issue reopen 40"},
    ]
    assert out == {
        "stop": "abandoned_blockers",
        "issue": 42,
        "blockers": [
            {
                "number": 40,
                "title": "Dropped",
                "state": "closed",
                "state_reason": "not_planned",
                "closed_at": "2026-01-02T00:00:00Z",
                "repository": None,
            }
        ],
    }


def test_open_blocker_stop_answers_every_way_forward(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Open and abandoned blockers: one answer per way the message lists, each with the command it runs;
    the rerun keeps the refused call's own arguments."""
    github.add(39, title="Dropped", state="CLOSED", state_reason="NOT_PLANNED")
    github.add(40, title="Gone too", state="CLOSED", state_reason="NOT_PLANNED")
    github.add(41, title="Open")
    github.add(42, blocked_by=[39, 40, 41])

    with pytest.raises(SystemExit) as exc:
        _run_setup(
            monkeypatch,
            tmp_path,
            github,
            ["--short-name", "two words", "--base", "dev", "--next-cmd", "/create-plan", "--no-launch"],
            git_ok=False,
        )

    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    message = out["message"]
    anyway = (
        "SPHarness/sph SPHarness/scripts/setup_task.py 42 --title T --short-name 'two words' --next-cmd /create-plan "
        "--base dev --no-worktree --no-launch --despite-blockers"
    )
    assert out["answers"] == [
        {"answer": "set it up anyway", "run": anyway},
        {"answer": "close this task", "run": 'gh issue close 42 --reason "not planned"'},
        {"answer": "reopen #39 and set it up", "run": "gh issue reopen 39"},
        {"answer": "reopen #40 and set it up", "run": "gh issue reopen 40"},
        {"answer": "wait", "run": None},
    ]
    # Each answer is a way forward the message already lists.
    for fragment in ("set it up anyway", "close this task", "reopen #39", "reopen #40", "wait for #41"):
        assert fragment in message, fragment


def test_the_rerun_of_a_led_setup_stays_led(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Else the command of the answer would start a phase that nobody leads."""
    import setup_task

    import utils

    github.add(41, title="Open")
    github.add(42, labels=_TASK, blocked_by=[41])
    _worktree_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(utils, "run", _fake_world(github))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    for flags in ("--led --model claude-x", "--led --account credits --model claude-x"):
        if "credits" in flags:
            write_settings(tmp_path, {"reviewer_api_key_helper": "print-the-key"}, "settings.local.json")
        monkeypatch.setattr("sys.argv", ["setup_task.py", "42", *flags.split()])
        with pytest.raises(SystemExit) as exc:
            setup_task.main()
        assert exc.value.code == 3
        answers = json.loads(capsys.readouterr().out)["answers"]
        [anyway] = [a["run"] for a in answers if a["answer"] == "set it up anyway"]
        assert anyway.endswith(f" {flags} --despite-blockers")


def test_despite_blockers_goes_on(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """``--despite-blockers`` skips the stops; setup goes on to git."""
    github.add(41)
    github.add(42, blocked_by=[41])

    git_seen = _run_setup(monkeypatch, tmp_path, github, ["--despite-blockers"], git_ok=True)

    out = json.loads(capsys.readouterr().out)
    assert out["links_warning"] == ""
    assert git_seen


def test_closed_blockers_go_on(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Only GitHub's links count: an open issue that the body names is not
    followed, and the body is not rewritten."""
    github.add(41, state="CLOSED")
    github.add(43)
    body = "intro\n\n- Blocked by: #41, #43"
    github.add(42, blocked_by=[41], body=body)

    git_seen = _run_setup(monkeypatch, tmp_path, github, [], git_ok=True)

    out = json.loads(capsys.readouterr().out)
    assert out["links_warning"] == ""
    assert "links_text" not in out
    assert git_seen
    # The issue is read once, with its links.
    assert (len(github.select("read")), len(github.select("issue view"))) == (1, 0)
    assert github.select("patch") == []
    assert github.issue(42).body == body


@pytest.mark.parametrize("how", ["refuse", "explode", "subprocess"])
def test_links_unread(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    how: str,
) -> None:
    """Links that cannot be read → the issue is read alone, a warning, and setup goes on."""
    import issue_links

    if how == "refuse":
        github.refuse = {"read"}
    elif how == "explode":
        github.explode = {"read"}
    else:

        def boom(*_a: Any, **_k: Any) -> Any:
            raise subprocess.TimeoutExpired("gh", 30)

        monkeypatch.setattr(issue_links, "read_links", boom)

    git_seen = _run_setup(monkeypatch, tmp_path, github, [], git_ok=True)

    out = json.loads(capsys.readouterr().out)
    assert "no blocker was checked" in out["links_warning"]
    assert git_seen
    assert len(github.select("issue view")) == 1


# ---------------------------------------------------------------------------
# The next phase, the user's text, the issue sources (--new, --auto)
# ---------------------------------------------------------------------------


def _fake_world(gh: FakeGitHub):
    """The gh calls and ``git ls-remote`` go to the fake GitHub; any other git command succeeds."""

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh" or cmd[:2] == ["git", "ls-remote"]:
            return gh(cmd, **kwargs)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    return fake_run


def _main(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, gh: Any, labels: list[str], argv: list[str], *, run: Any = None
) -> dict:
    """Run ``main``; return the ``build_payload`` kwargs. Issue 42, when there is one, has ``labels``; ``run`` replaces the fake world of ``utils.run``."""
    import render_agents
    import setup_task

    import utils

    seen: dict = {}

    def build_payload(*args: Any, **kwargs: Any) -> dict:
        seen.update(kwargs, issue=args[1])
        return {"agent": "sph-x", "launch_error": None, "message": "HANDOFF"}

    if 42 in gh.issues:
        gh.issue(42).labels = labels
    monkeypatch.setattr(utils, "run", run or _fake_world(gh))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr(setup_task.phase_launch, "build_payload", build_payload)
    monkeypatch.setattr("sys.argv", ["setup_task.py", *argv])
    setup_task.main()
    return seen


@pytest.mark.parametrize(
    ("labels", "expected"),
    [(["kind:bug", "target:product"], "diagnose-task"), (["kind:bug", "target:factory"], "create-plan")],
)
def test_next_phase_follows_the_lane(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    labels: list[str],
    expected: str,
) -> None:
    github.add(42)
    seen = _main(monkeypatch, tmp_path, github, labels, ["42", "--no-worktree"])
    assert seen["next_cmd"] == expected
    out = json.loads(capsys.readouterr().out)
    assert out["message"].startswith("Task #42 set up.")


@pytest.mark.parametrize("new", [True, False], ids=["new", "existing"])
@pytest.mark.parametrize(
    ("labels", "phase", "taken"),
    [
        (["kind:feature", "target:product"], "/diagnose-task", False),
        (["kind:feature", "target:product"], "implement-setup-task", False),
        (["kind:bug", "target:product"], "create-plan", False),
        (["kind:bug", "target:factory"], "implement-task", False),
        (["kind:bug", "target:product"], "/diagnose-task", True),
        (["kind:feature", "target:factory"], "implement-setup-task", True),
        (["kind:feature", "target:factory"], "update-harness", True),
        (["kind:bug", "target:product"], "finish-task", True),
    ],
)
def test_a_next_phase_of_another_lane_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
    new: bool,
    labels: list[str],
    phase: str,
    taken: bool,
) -> None:
    """Exit 1 with nothing filed, labelled or created; a phase of the lane, or of no lane, is taken."""
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    if not new:
        github.add(42, labels=labels)
    git: list[list[str]] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            git.append(cmd)
        return _fake_world(github)(cmd, **kwargs)

    given = ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(labels)] if new else ["42"]
    argv = [*given, "--no-worktree", "--next-cmd", phase]
    if taken:
        assert _main(monkeypatch, tmp_path, github, labels, argv, run=run)["next_cmd"] == phase
        return
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, labels, argv, run=run)
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert (list(out), out["error"]) == (["error", "detail"], "not a phase of the lane")
    assert github.select("create") == [] and base_world.calls == [] and git == []


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["42", "--auto"],
        ["--auto", "--no-worktree"],
        ["--auto", "--despite-blockers"],
        ["--new", "--title", "T"],
        ["42", "--led", "--no-launch"],
        ["42", "--account", "credits"],
        ["42", "--account", "subscription", "--no-launch"],
        ["42", "--model", "claude-x", "--no-worktree"],
    ],
)
def test_usage_errors_exit_2_before_any_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    import setup_task

    import utils

    def no_call(cmd: list[str], **_kwargs: Any) -> Any:
        raise AssertionError(f"a command ran: {cmd}")

    monkeypatch.setattr(utils, "run", no_call)
    monkeypatch.setattr("sys.argv", ["setup_task.py", *argv])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out)["error"] == "bad arguments"


def test_new_refuses_an_incomplete_lane_before_gh(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    with pytest.raises(SystemExit) as exc:
        _main(
            monkeypatch,
            tmp_path,
            github,
            [],
            ["--new", "--title", "T", "--body-file", str(body), "--labels", "kind:bug"],
        )
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out)["missing"] == ["target"]
    assert github.select("create") == []


@pytest.mark.parametrize("content", [None, "é".encode("latin-1")], ids=["missing", "not-utf-8"])
def test_new_refuses_a_body_it_cannot_read_before_gh(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    content: bytes | None,
) -> None:
    body = tmp_path / "body.md"
    if content is not None:
        body.write_bytes(content)
    argv = ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(_TASK)]
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, _TASK, argv)
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "the body file could not be read" and out["detail"]
    assert github.select("create") == []


def test_new_files_the_issue_then_sets_it_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    body = tmp_path / "body.md"
    body.write_text("the user's text\nverbatim", encoding="utf-8")
    labels = ["kind:feature", "target:factory"]
    seen = _main(
        monkeypatch,
        tmp_path,
        github,
        labels,
        ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(labels), "--no-worktree"],
    )
    created = github.issue(seen["issue"])
    assert (created.title, created.body, created.labels) == (
        "T",
        "the user's text\nverbatim",
        [*labels, f"base:{SAMPLE_BASE}"],
    )
    out = json.loads(capsys.readouterr().out)
    assert (out["branch"], out["links_warning"]) == (f"SMP_{seen['issue']}", "")
    assert seen["lane"] == "feature-factory"
    # What was just written is not read again.
    assert github.select("read") == github.select("issue view") == []


@pytest.mark.parametrize("new", [True, False], ids=["new", "existing"])
def test_a_failure_after_the_issue_is_filed_names_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    new: bool,
) -> None:
    """A --new run that fails once its issue exists says which one, ``filed_issue``, so a rerun takes its number
    instead of filing another; a failed fetch is such a failure, not a traceback. A run on an existing issue
    filed nothing."""
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    labels = ["kind:feature", "target:factory"]
    if not new:
        github.add(42, labels=labels)
    world = _fake_world(github)

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "fetch"]:
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: unable to access origin")
        return world(cmd, **kwargs)

    argv = ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(labels)] if new else ["42"]
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, labels, [*argv, "--no-worktree"], run=run)
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "could not fetch origin"
    if new:
        assert out["filed_issue"] == max(github.issues)
    else:
        assert "filed_issue" not in out


def test_auto_with_nothing_to_start_stops(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, [], ["--auto"])
    assert exc.value.code == 3
    out = json.loads(capsys.readouterr().out)
    assert out["stop"] == "nothing_to_start"
    assert out["message"]
    assert "answers" not in out


def test_auto_sets_up_the_pick(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    github.add(41, state="CLOSED", closed_at="2026-12-01T00:00:00Z")
    github.add(42, title="Next", labels=_TASK, blocked_by=[41])
    import setup_task

    monkeypatch.setattr(setup_task.subprocess, "run", lambda cmd, **_k: subprocess.CompletedProcess(cmd, 0, "", ""))
    monkeypatch.setattr(setup_task, "check_worktrees_dir", lambda _main: tmp_path)
    seen = _main(monkeypatch, tmp_path, github, _TASK, ["--auto"])
    assert seen["issue"] == 42
    assert json.loads(capsys.readouterr().out)["message"].startswith("Auto-picked #42 — unblocked by #41")


# ---------------------------------------------------------------------------
# The setup starts the next phase's session
# ---------------------------------------------------------------------------


def _worktree_setup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
    claude: Any = None,
    *,
    stdout: str = "",
    stderr: str = "",
    returncode: int = 0,
    calls: list[list[str]] | None = None,
    settings: bool = False,
    listing: str | None = None,
) -> Path:
    """``worktree-setup.sh`` exits ``returncode`` printing ``stdout`` and ``stderr``, and the worktree is ``tmp_path/<prefix>_<N>``;
    ``claude`` answers ``claude`` calls. ``calls`` records the script's command lines; with ``settings`` the
    worktrees directory comes from the real settings check, not ``tmp_path``; ``listing`` is what
    ``git worktree list --porcelain`` prints."""
    import setup_task

    def fake_subprocess_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd == AUTH:
            return _logged_in(cmd)
        if cmd[:1] == ["claude"]:
            if claude is not None:
                return claude(cmd, **kwargs)
            if cmd[1:2] == ["agents"]:  # the sweep's listing, with nothing listed
                return subprocess.CompletedProcess(cmd, 0, "[]", "")
            raise AssertionError(f"unexpected claude call {cmd}")
        if calls is not None and cmd[:1] == ["bash"]:
            calls.append(list(cmd))
        if listing is not None and cmd[-3:] == ["worktree", "list", "--porcelain"]:
            return subprocess.CompletedProcess(cmd, 0, listing, "")
        return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)

    monkeypatch.setattr(setup_task.subprocess, "run", fake_subprocess_run)
    if not settings:
        monkeypatch.setattr(setup_task, "check_worktrees_dir", lambda _main: tmp_path)
    return tmp_path / "SMP_42"


def test_setup_starts_the_next_session(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """The session is launched with the short name given; the launch text follows the header."""
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path)
    seen = _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "import old recipes"])
    assert seen["launch"] is True
    assert seen["short_name"] == "import old recipes"
    assert seen["next_cmd"] == "create-plan"
    out = json.loads(capsys.readouterr().out)
    assert out["message"].startswith("Task #42 set up.")
    assert out["message"].endswith("\n\nHANDOFF")
    assert out["launch_error"] is None
    assert out["agent"] == "sph-x"


def test_no_worktree_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    github.add(42, labels=_TASK)
    seen = _main(monkeypatch, tmp_path, github, _TASK, ["42", "--no-worktree", "--short-name", "a b"])
    assert seen["launch"] is False
    out = json.loads(capsys.readouterr().out)
    assert "HANDOFF" not in out["message"]
    assert out["launch_error"] is None


def _launch_for_real(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github: Any, claude: Any, *flags: str, **setup: Any
) -> Path:
    """Run the setup with the real launcher: ``claude`` answers its ``claude`` calls, the worktree is an empty
    directory and no agent is rendered. Returns the worktree; ``setup`` goes to ``_worktree_setup``."""
    import render_agents
    import setup_task

    import utils

    github.add(42, labels=_TASK)
    work_dir = _worktree_setup(monkeypatch, tmp_path, claude=claude, **setup)
    work_dir.mkdir(exist_ok=True)
    monkeypatch.setattr(utils, "run", _fake_world(github))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--short-name", "a b", *flags])
    setup_task.main()  # no SystemExit: exit 0
    return work_dir


def test_no_launch_sets_the_task_up_and_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The real launcher: the worktree is made and pinned to the phase, the short name stored, and no session starts:
    the session that asked for the setup starts the phase itself."""
    from launchers import pin as phase_pin

    claude_calls: list[list[str]] = []

    def claude(cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
        claude_calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    made: list[list[str]] = []
    pinned: list[tuple[Any, ...]] = []

    def pin(*args: Any) -> bool:
        pinned.append(args)
        return True

    monkeypatch.setattr(phase_pin, "_write_phase_agent", pin)
    work_dir = _launch_for_real(monkeypatch, tmp_path, github, claude, "--no-launch", calls=made)
    out = json.loads(capsys.readouterr().out)
    assert len(made) == 1
    assert [args[:2] for args in pinned] == [(str(work_dir), "sph-create-plan")]
    assert (out["agent"], out["phase_agent_pinned"], out["launch_error"]) == ("sph-create-plan", True, None)
    assert [cmd for cmd in claude_calls if "--bg" in cmd] == []
    assert json.loads((_records / "SMP_42.json").read_text()) == {"short_name": "a b", "sessions": []}


def test_a_failed_launch_does_not_fail_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """The real launcher, a ``claude --bg`` that fails: the setup ends normally with ``launch_error``."""
    _launch_for_real(
        monkeypatch,
        tmp_path,
        github,
        lambda cmd, **_k: subprocess.CompletedProcess(cmd, 1, "", "error: no --bg\n"),
    )
    out = json.loads(capsys.readouterr().out)
    assert out["launch_error"] == "error: no --bg"
    assert "\n\nThe session did not start: error: no --bg\n" in out["message"]


def test_setup_prints_no_hand_off_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The real launcher; none of the old keys, no ``/tmp/sph_launch_<N>.sh``."""
    import tempfile

    def claude(cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1] == "--bg":
            return subprocess.CompletedProcess(cmd, 0, "backgrounded · abcd1234 · SMP_42 sph-plan a b\n", "")
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    before = set(Path(tempfile.gettempdir()).glob("sph_launch_*"))
    _launch_for_real(monkeypatch, tmp_path, github, claude)
    out = json.loads(capsys.readouterr().out)
    assert not {"new_context", "same_context", "handoff_text"} & set(out)
    # The five keys of the launch, the two of the pin included.
    assert {"agent", "phase_agent_pinned", "phase_model", "launch_error", "message"} <= set(out)
    assert out["agent"] == "sph-create-plan"
    assert out["phase_agent_pinned"] is False  # no agent file in the fake worktree
    assert out["phase_model"]
    assert 'Started "SMP_42 sph-plan a b" (session abcd1234).' in out["message"]
    assert set(Path(tempfile.gettempdir()).glob("sph_launch_*")) == before
    assert json.loads((_records / "SMP_42.json").read_text())["sessions"][0]["id"] == "abcd1234"


def test_a_led_setup_starts_the_phase_that_this_session_leads(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The real launcher: the first message gives the phase the name of the session that runs the setup."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "0c2847aa-own")
    started: list[list[str]] = []

    def claude(cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1] == "--bg":
            started.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "backgrounded · abcd1234 · SMP_42 sph-plan a b\n", "")
        listing = '[{"sessionId": "0c2847aa-own", "name": "the epic", "pid": 4242}]'
        return subprocess.CompletedProcess(cmd, 0, listing, "")

    _launch_for_real(monkeypatch, tmp_path, github, claude, "--led", "--model", "claude-x")
    assert json.loads(capsys.readouterr().out)["launch_error"] is None
    [cmd] = started
    assert cmd[-3:] == ["--model", "claude-x", "[orchestrator] session the epic\n\nStart the create-plan phase."]


def _no_session(cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
    """``claude`` for a setup that must start no session; this session has no name of its own."""
    assert "--bg" not in cmd
    return subprocess.CompletedProcess(cmd, 0, "[]", "")


def test_a_led_setup_on_the_credits_gives_the_command_to_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The worktree is prepared and no session starts: Remote Control refuses an API key. The command holds the
    account and the model, and the message says it."""
    write_settings(tmp_path, {"reviewer_api_key_helper": "print-the-key"}, "settings.local.json")
    work_dir = _launch_for_real(
        monkeypatch, tmp_path, github, _no_session, "--led", "--account", "credits", "--model", "claude-x"
    )
    out = json.loads(capsys.readouterr().out)
    assert out["run"] == (
        f"SPHarness/sph SPHarness/scripts/run_phase.py --work-dir {work_dir} --issue 42 --start create-plan "
        "--account credits --model claude-x"
    )
    assert out["launch_error"] is None
    assert out["run"] in out["message"] and "no session starts" in out["message"]
    assert json.loads((_records / "SMP_42.json").read_text())["sessions"] == []


def test_a_led_setup_gives_the_command_to_run_when_the_phases_are_processes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    write_settings(tmp_path, {"epic_phases": "processes"}, "settings.local.json")
    work_dir = _launch_for_real(monkeypatch, tmp_path, github, _no_session, "--led")
    out = json.loads(capsys.readouterr().out)
    assert out["run"] == (
        f"SPHarness/sph SPHarness/scripts/run_phase.py --work-dir {work_dir} --issue 42 --start create-plan "
        "--account subscription"
    )
    assert out["launch_error"] is None and out["run"] in out["message"]


def test_the_credits_with_no_key_command_set_nothing_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Refused before anything is created: no command runs."""
    import setup_task

    import utils

    monkeypatch.setattr(utils, "run", _no_session)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(setup_task, "check_worktrees_dir", lambda _main: tmp_path)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--led", "--account", "credits"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert (exc.value.code, json.loads(capsys.readouterr().out)["error"]) == (1, "no key")


def _claude_answers(monkeypatch: pytest.MonkeyPatch, answer: str | None) -> None:
    """``claude auth status`` prints ``answer`` and exits 1, as when it is logged out; ``None``: no ``claude`` is
    found. Every other command is the one that the test has."""
    before = subprocess.run

    def run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
        if cmd[:1] == ["claude"] and answer is None:
            raise FileNotFoundError(2, "No such file or directory", "claude")
        if cmd == AUTH:
            return subprocess.CompletedProcess(cmd, 1, answer, "")
        return before(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)


@pytest.mark.parametrize("logged_out", [False, True], ids=["absent", "logged-out"])
@pytest.mark.parametrize("way", ["42", "new", "auto", "no-launch", "credits"])
def test_without_claude_nothing_is_made(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    base_world: BaseWorld,
    way: str,
    logged_out: bool,
) -> None:
    """Whatever the way in and whatever pays: no ``gh`` command, no label and no git command that writes."""
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    write_settings(tmp_path, {"reviewer_api_key_helper": "print-the-key"}, "settings.local.json")
    argv = {
        "42": ["42"],
        "new": ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(_TASK)],
        "auto": ["--auto"],
        "no-launch": ["42", "--no-launch"],
        "credits": ["42", "--led", "--account", "credits"],
    }[way]
    github.add(42, labels=_TASK)
    made: list[list[str]] = []
    _worktree_setup(monkeypatch, tmp_path, calls=made)
    _claude_answers(monkeypatch, '{"loggedIn": false}' if logged_out else None)
    world, git_seen = _fake_world(github), []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        git_seen.append(cmd)
        return world(cmd, **kwargs)

    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, _TASK, argv, run=run)
    assert exc.value.code == 1
    install = (
        "install it: curl -fsSL https://claude.ai/install.sh | bash — do what it says of your PATH, then, in a new "
        "terminal, run: claude auth login"
    )
    assert json.loads(capsys.readouterr().out) == (
        {"error": "the claude command is not logged in", "detail": "run: claude auth login"}
        if logged_out
        else {"error": "the claude command is missing", "detail": install}
    )
    assert (github.calls, base_world.calls, made, git_seen) == ([], [], [], [])


@pytest.mark.parametrize(
    ("answer", "flags"),
    [(None, ["--no-worktree"]), ("no JSON", []), ("[]", [])],
    ids=["no-worktree", "no-json", "no-object"],
)
def test_a_setup_that_goes_on_without_a_ready_claude(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    answer: str | None,
    flags: list[str],
) -> None:
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path)
    _claude_answers(monkeypatch, answer)
    assert _main(monkeypatch, tmp_path, github, _TASK, ["42", *flags])["issue"] == 42
    assert json.loads(capsys.readouterr().out)["launch_error"] is None


@pytest.mark.parametrize(
    ("flags", "launch"),
    [
        ([], " --launch"),
        (["--no-worktree"], None),
        (["--no-launch"], None),
        (["--led", "--model", "claude-x"], " --launch --led --model claude-x"),
    ],
)
def test_the_render_remedy_launches(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    _records: Path,
    flags: list[str],
    launch: str | None,
) -> None:
    """The remedy after a failed render carries ``--launch`` (not for a branch-only setup, nor with ``--no-launch``),
    led as the setup was, and the short name given is already stored for the session it starts."""
    import sys

    import setup_task

    import utils

    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(utils, "run", _fake_world(github))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "render_agents", None)
    argv = ["setup_task.py", "42", "--short-name", " import   old recipes "]
    monkeypatch.setattr("sys.argv", argv + flags)
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 1
    detail = json.loads(capsys.readouterr().out)["detail"]
    assert detail.endswith(launch) if launch else "--launch" not in detail
    assert "for the launcher" not in detail
    assert json.loads((_records / "SMP_42.json").read_text())["short_name"] == "import old recipes"


def test_a_new_worktree_sets_aside_the_sessions_of_an_earlier_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """A worktree removed without the finish left its sessions recorded; the new setup does not take them for this
    task's, keeps them with their conversation (the one of a ``/clear`` included), and says how to remove them (it
    removes nothing itself)."""
    from launchers import sessions

    old = sessions.empty()
    old["short_name"] = "old name"
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id="a-full", title="SMP_42 sph-plan old name")
    sessions.save(_records / "SMP_42.json", old)
    assert sessions.write_cleared_session(_records, "aaaa1111", "a-cleared")
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path)
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "new name"])
    record = json.loads((_records / "SMP_42.json").read_text())
    assert record == {
        "short_name": "new name",
        "sessions": [],
        "earlier_sessions": [
            {"phase": "create-plan", "id": "aaaa1111", "session_id": "a-cleared", "title": "SMP_42 sph-plan old name"}
        ],
    }
    message = json.loads(capsys.readouterr().out)["message"]
    assert (
        "  Warning:   an earlier setup of #42 left a session that may still run: "
        "SMP_42 sph-plan old name (claude rm aaaa1111)"
    ) in message


def test_a_branch_only_setup_keeps_the_record(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    from launchers import sessions

    old = sessions.empty()
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan x")
    sessions.save(_records / "SMP_42.json", old)
    github.add(42, labels=_TASK)
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--no-worktree"])
    assert len(json.loads((_records / "SMP_42.json").read_text())["sessions"]) == 1
    assert "earlier setup" not in json.loads(capsys.readouterr().out)["message"]


def test_a_setup_rerun_on_an_existing_worktree_keeps_its_sessions(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The worktree was already there (worktree-setup.sh exits 0, "already set up"): its recorded
    sessions are this task's, kept for the already-running check."""
    from launchers import sessions

    live = sessions.empty()
    sessions.add_session(live, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan a b")
    sessions.save(_records / "SMP_42.json", live)
    github.add(42, labels=_TASK)
    kept = f"Worktree {tmp_path}/SMP_42 already set up on SMP_42 tracking origin/SMP_42.\n"
    _worktree_setup(monkeypatch, tmp_path, stdout=kept).mkdir()  # the script reports it "already set up"
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "a b"])
    assert [s["id"] for s in json.loads((_records / "SMP_42.json").read_text())["sessions"]] == ["aaaa1111"]
    assert "earlier setup" not in json.loads(capsys.readouterr().out)["message"]


def test_the_setup_says_what_came_from_origin(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """The line of worktree-setup.sh is under ``Branch:``; a commit subject that holds the same words is not one."""
    github.add(42, labels=_TASK)
    line = "From origin: SMP_42 moved forward by 2 commits, from 1234567 to abc1234"
    _worktree_setup(monkeypatch, tmp_path, stdout=f"HEAD is now at abc1234 From origin: x\n{line}\n")
    _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    lines = json.loads(capsys.readouterr().out)["message"].splitlines()
    branch_line = next(i for i, text in enumerate(lines) if text.startswith("  Branch:"))
    assert lines[branch_line + 1] == f"  {line}"
    assert len([text for text in lines if "From origin: " in text]) == 1


@_either_read
@pytest.mark.parametrize("state", ["OPEN", "CLOSED"])
def test_a_setup_on_a_closed_issue_says_so(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    state: str,
    refuse: set[str],
) -> None:
    """The user named it: the setup goes on, and warns."""
    github.refuse = refuse
    github.add(42, labels=_TASK, state=state)
    _worktree_setup(monkeypatch, tmp_path)
    _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    message = json.loads(capsys.readouterr().out)["message"]
    warned = [line for line in message.splitlines() if line.startswith("  Warning:") and "#42 is closed" in line]
    assert len(warned) == (state == "CLOSED")


def test_the_warnings_are_said_when_the_render_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """The remedy does not run the setup again: nobody would say it."""
    import sys

    github.add(42, labels=_TASK, state="CLOSED")
    _worktree_setup(monkeypatch, tmp_path)

    import render_agents

    def no_render(*_a: Any, **_k: Any) -> None:
        raise render_agents.RenderError("no template")

    monkeypatch.setattr(render_agents, "build_render_context", no_render)
    assert sys.modules["render_agents"] is render_agents
    with pytest.raises(SystemExit):
        _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    assert "#42 is closed" in json.loads(capsys.readouterr().out)["detail"]


def test_a_rebuilt_worktree_forgets_the_sessions_of_an_earlier_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The directory existed, but worktree-setup.sh rebuilt it (exit 0, no early-return
    line): a fresh worktree, so the recorded sessions are forgotten and named. A commit subject
    holding "already set up" in git's output does not count as the early-return line."""
    from launchers import sessions

    old = sessions.empty()
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan old")
    sessions.add_run(old, phase="create-plan", session_id="run-1", pid=None, started=None, model=None,
                     permission_mode="auto")  # fmt: skip
    sessions.save(_records / "SMP_42.json", old)
    github.add(42, labels=_TASK)
    rebuilt = (
        f"Worktree {tmp_path}/SMP_42 exists but is in a partial state\n"
        "HEAD is now at abc1234 a worktree already set up keeps its sessions\n"
    )
    # The directory exists before the run: the condition the pre-fix exists() check misread.
    _worktree_setup(monkeypatch, tmp_path, stdout=rebuilt).mkdir()
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "a b"])
    saved = json.loads((_records / "SMP_42.json").read_text())
    assert saved["sessions"] == []
    # The earlier setup's runs are no runs of this one, and are kept.
    assert "runs" not in saved and [run["session_id"] for run in saved["earlier_runs"]] == ["run-1"]
    message = json.loads(capsys.readouterr().out)["message"]
    assert (
        "  Warning:   an earlier setup of #42 left a session that may still run: SMP_42 sph-plan old (claude rm aaaa1111)"
    ) in message


def test_a_rebuilt_worktree_names_each_run_it_sets_aside(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """One line per run, with its session id, and whether its process still works, read before it is set aside: a run
    that works is never moved aside without a word."""
    import os

    from launchers import sessions

    old = sessions.empty()
    sessions.add_run(old, phase="create-plan", session_id="run-1", pid=None, started=None, model=None,
                     permission_mode="auto")  # fmt: skip
    sessions.add_run(old, phase="implement-task", session_id="run-2", pid=os.getpid(), started="then", model=None,
                     permission_mode="auto")  # fmt: skip
    sessions.save(_records / "SMP_42.json", old)
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path)
    # The process of this test works, and started "then"; ``ps`` is faked with every other command.
    monkeypatch.setattr(sessions, "process_started", lambda pid: "then" if pid == os.getpid() else None)
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "a b"])
    message = json.loads(capsys.readouterr().out)["message"]
    assert "  Warning:   an earlier setup of #42 left a create-plan run, set aside: session run-1\n" in message
    assert (
        "  Warning:   an earlier setup of #42 left a implement-task run, set aside: session run-2, which still works\n"
    ) in message
    saved = json.loads((_records / "SMP_42.json").read_text())
    assert [run["session_id"] for run in saved["earlier_runs"]] == ["run-1", "run-2"]


def _stopped_plan(records: Path) -> None:
    """The task's plan session is recorded, stopped, its conversation kept, its last turn ended."""
    from launchers import sessions

    record = sessions.empty()
    record["short_name"] = "a b"
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id="a-full", title="SMP_42 sph-plan a b")
    sessions.save(records / "SMP_42.json", record)
    kept = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "-w" / "a-full.jsonl"
    kept.parent.mkdir(parents=True)
    kept.write_text(json.dumps({"type": "assistant", "message": {"stop_reason": "end_turn", "content": []}}) + "\n")


class _Launches:
    """``claude`` lists nothing and launches; ``refuses`` fails the launch. The launch commands are in ``seen``."""

    def __init__(self) -> None:
        self.seen: list[list[str]] = []
        self.refuses = False

    def __call__(self, cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1] != "--bg":
            return subprocess.CompletedProcess(cmd, 0, "[]", "")
        self.seen.append(cmd)
        if self.refuses:
            return subprocess.CompletedProcess(cmd, 1, "", "no")
        return subprocess.CompletedProcess(cmd, 0, "backgrounded · bbbb2222 · SMP_42 sph-plan a b\n", "")


def _kept_output(tmp_path: Path, *moves: tuple[str, str]) -> str:
    """What worktree-setup.sh prints for a worktree that it kept, after it moved it forward by ``moves``."""
    return "".join(
        [
            *(f"From origin: SMP_42 moved forward by 1 commit, from {before} to {after}\n" for before, after in moves),
            f"Worktree {tmp_path}/SMP_42 already set up on SMP_42 tracking origin/SMP_42.\n",
        ]
    )


def test_a_setup_on_a_kept_worktree_resumes_the_stopped_session(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    _records: Path,
) -> None:
    """The real launcher: the worktree was there, its plan session stopped with its conversation kept; the setup's
    launch resumes it rather than start the phase again. The worktree did not move: it is told nothing more."""
    from launchers import phase_launch

    _stopped_plan(_records)
    claude = _Launches()
    _launch_for_real(monkeypatch, tmp_path, github, claude, stdout=_kept_output(tmp_path))
    assert claude.seen == [["claude", "--bg", "--resume", "a-full", *claude.seen[0][4:]]]
    assert claude.seen[0][-1] == phase_launch.RESUMED_LINE
    assert 'Resumed "SMP_42 sph-plan a b" (session bbbb2222)' in json.loads(capsys.readouterr().out)["message"]


def test_a_resumed_session_is_told_that_its_worktree_was_moved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, _records: Path
) -> None:
    """The first commit left and the last one reached, when the setup also finished an earlier move."""
    _stopped_plan(_records)
    claude = _Launches()
    stdout = _kept_output(tmp_path, ("1111111", "2222222"), ("2222222", "3333333"))
    _launch_for_real(monkeypatch, tmp_path, github, claude, stdout=stdout)
    (launched,) = claude.seen
    assert "1111111" in launched[-1] and "3333333" in launched[-1] and "2222222" not in launched[-1]


@pytest.mark.parametrize("failed", ["launch", "setup"])
def test_the_move_is_told_by_the_launch_that_resumes_the_session(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, _records: Path, failed: str
) -> None:
    """The setup moved the worktree, then its launch was refused, or it stopped on something else: the next launch tells
    it, and the one after does not."""
    from launchers import phase_launch

    _stopped_plan(_records)
    claude = _Launches()
    claude.refuses = True
    moved = _kept_output(tmp_path, ("1111111", "2222222"))
    if failed == "launch":
        _launch_for_real(monkeypatch, tmp_path, github, claude, stdout=moved)
    else:
        (tmp_path / "SMP_42").mkdir()
        (tmp_path / "SMP_42" / ".git").write_text("gitdir: elsewhere\n")
        with pytest.raises(SystemExit):
            _launch_for_real(monkeypatch, tmp_path, github, claude, stderr=moved.splitlines()[0], returncode=1)
    claude.refuses = False
    claude.seen.clear()
    for _launch in range(2):
        phase_launch.build_payload(str(tmp_path / "SMP_42"), 42, "T", next_cmd="create-plan", launch=True)
    first, second = (cmd[-1] for cmd in claude.seen)
    assert "1111111" in first and "2222222" in first
    assert second == phase_launch.RESUMED_LINE


@pytest.mark.parametrize("state", ["absent", "worktree", "no-git", "unreadable"])
def test_a_failed_worktree_setup_forgets_the_sessions_only_when_the_worktree_was_absent(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    _records: Path,
    state: str,
) -> None:
    """``worktree-setup.sh`` exits 1 after it built a fresh worktree (a failed push): a worktree
    that was absent before the run makes the recorded sessions an earlier setup's, forgotten and named in
    the error, so a re-run after a fix by hand does not keep them. A worktree that existed is left alone.
    A directory without `.git` held no worktree, so it counts as absent; an
    unreadable one cannot be told, so it counts as a worktree."""
    if state == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads any directory")
    from launchers import sessions

    old = sessions.empty()
    old["short_name"] = "old name"
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan old")
    sessions.save(_records / "SMP_42.json", old)
    with_runs = sessions.load(_records / "SMP_42.json")
    sessions.add_run(with_runs, phase="create-plan", session_id="run-1", pid=None, started=None, model=None,
                     permission_mode="auto")  # fmt: skip
    sessions.add_run(with_runs, phase="implement-task", session_id="run-2", pid=os.getpid(), started="then",
                     model=None, permission_mode="auto")  # fmt: skip
    sessions.save(_records / "SMP_42.json", with_runs)
    github.add(42, labels=_TASK)
    work_dir = _worktree_setup(monkeypatch, tmp_path, stderr="Error: git push failed\n", returncode=1)
    # The process of this test works, and started "then"; ``ps`` is faked with every other command.
    monkeypatch.setattr(sessions, "process_started", lambda pid: "then" if pid == os.getpid() else None)
    if state != "absent":
        work_dir.mkdir()
    if state in ("worktree", "unreadable"):
        (work_dir / ".git").write_text("gitdir: elsewhere\n")
    if state == "unreadable":
        work_dir.chmod(0)
    try:
        with pytest.raises(SystemExit) as exc:
            _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "new name"])
    finally:
        if state == "unreadable":
            work_dir.chmod(0o755)
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "Worktree setup failed"
    record = json.loads((_records / "SMP_42.json").read_text())
    warning = "an earlier setup of #42 left a session that may still run: SMP_42 sph-plan old (claude rm aaaa1111)"
    if state in ("worktree", "unreadable"):
        assert record == with_runs
        assert "earlier setup" not in out["detail"]
    else:
        assert record == {
            "short_name": "old name",
            "sessions": [],
            "earlier_sessions": old["sessions"],
            "earlier_runs": with_runs["runs"],
        }
        assert out["detail"] == (
            f"Error: git push failed. Warning: {warning}"
            ". Warning: an earlier setup of #42 left a create-plan run, set aside: session run-1"
            ". Warning: an earlier setup of #42 left a implement-task run, set aside: session run-2, which still works"
        )


@pytest.mark.parametrize(
    ("stdout", "forgotten"),
    [
        ("Worktree /w/SMP_42 exists but is in a partial state\nRemoving tracked worktree to recover...\n", True),
        ("HEAD is now at abc1234 Removing stale directory to recover...\n", False),
    ],
)
def test_a_failed_setup_that_rebuilt_an_existing_worktree_forgets_the_sessions(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    _records: Path,
    stdout: str,
    forgotten: bool,
) -> None:
    """The worktree existed, the script removed it to rebuild it, then failed (a push): the
    sessions are an earlier setup's. A commit subject in git's output is no recovery line."""
    from launchers import sessions

    old = sessions.empty()
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan old")
    sessions.save(_records / "SMP_42.json", old)
    github.add(42, labels=_TASK)
    work_dir = _worktree_setup(monkeypatch, tmp_path, stdout=stdout, stderr="Error: git push failed\n", returncode=1)
    work_dir.mkdir()
    (work_dir / ".git").write_text("gitdir: elsewhere\n")  # a worktree
    with pytest.raises(SystemExit):
        _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    detail = json.loads(capsys.readouterr().out)["detail"]
    sessions_left = json.loads((_records / "SMP_42.json").read_text())["sessions"]
    assert (sessions_left == []) is forgotten
    assert ("(claude rm aaaa1111)" in detail) is forgotten


@pytest.mark.parametrize("case", ["set up", "failed, a new worktree", "failed, a kept worktree that moved"])
def test_a_record_that_cannot_be_used_is_said_and_kept(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    _records: Path,
    case: str,
) -> None:
    """The sessions of the task that it names would be lost with it: the setup writes nothing over it, and says so."""
    path = _records / "SMP_42.json"
    path.write_text("{truncated", encoding="utf-8")
    github.add(42, labels=_TASK)
    if case == "set up":
        _worktree_setup(monkeypatch, tmp_path)
        _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "a b"])
        said = json.loads(capsys.readouterr().out)["message"]
        assert f"  Warning:   the session record {path} cannot be used" in said
    else:
        moved = "From origin: SMP_42 moved forward by 1 commit, from 1111111 to 2222222\nError: git push failed\n"
        work_dir = _worktree_setup(monkeypatch, tmp_path, stderr=moved, returncode=1)
        if "kept" in case:
            work_dir.mkdir()
            (work_dir / ".git").write_text("gitdir: elsewhere\n")
        with pytest.raises(SystemExit):
            _main(monkeypatch, tmp_path, github, _TASK, ["42"])
        said = json.loads(capsys.readouterr().out)["detail"]
        assert f". Warning: the session record {path} cannot be used" in said
    assert path.read_text(encoding="utf-8") == "{truncated"


def test_a_failed_worktree_setup_with_no_record_writes_none(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """With nothing to forget, the failure path creates no record."""
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path, stderr="Error: git push failed\n", returncode=1)
    with pytest.raises(SystemExit):
        _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    assert json.loads(capsys.readouterr().out)["detail"] == "Error: git push failed"
    assert not (_records / "SMP_42.json").exists()


@pytest.mark.parametrize(
    ("stdout", "kept"),
    [
        ("Worktree /w/SMP_42 already set up on SMP_42 tracking origin/SMP_42.\r\n", True),
        ("HEAD is now at abc1234 x\u2028Worktree y already set up on SMP_42 tracking origin/SMP_42.\n", False),
        ("Worktree /w/SMP_42 already set up on SMP_43 tracking origin/SMP_43.\n", False),
    ],
)
def test_worktree_kept_reads_whole_newline_separated_lines(stdout: str, kept: bool) -> None:
    """Only ``\\n`` (with an optional ``\\r``) ends a line; a commit subject holding another
    line separator cannot forge the early-return line."""
    import setup_task

    assert setup_task._worktree_kept(stdout, "SMP_42") is kept


def test_the_stale_sessions_are_named_when_the_render_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The forgotten sessions' ids reach the user on the failure path too."""
    import sys

    import setup_task
    from launchers import sessions

    import utils

    old = sessions.empty()
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan old")
    sessions.save(_records / "SMP_42.json", old)
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(utils, "run", _fake_world(github))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "render_agents", None)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42"])
    with pytest.raises(SystemExit):
        setup_task.main()
    detail = json.loads(capsys.readouterr().out)["detail"]
    assert (
        "an earlier setup of #42 left a session that may still run: SMP_42 sph-plan old (claude rm aaaa1111)" in detail
    )


# ---------------------------------------------------------------------------
# The setup sweeps the sessions whose worktree is gone
# ---------------------------------------------------------------------------


def _old_session(tmp_path: Any) -> dict:
    """A session of an earlier setup of issue 42, whose worktree (under the main checkout ``tmp_path``) was removed."""
    worktree = tmp_path.parent / f"{tmp_path.name}-worktrees" / "SMP_42"
    return {"id": "aaaa1111", "kind": "background", "name": "SMP_42 sph-plan old name", "cwd": str(worktree)}


def _claude_listing(entries: Any, seen: list[list[str]]):
    def claude(cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
        seen.append(list(cmd))
        if cmd[1:2] == ["agents"]:
            return subprocess.CompletedProcess(cmd, 0, entries if isinstance(entries, str) else json.dumps(entries), "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    return claude


def test_setup_sweeps_before_the_worktree_is_created(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """After the fetch, before ``worktree-setup.sh``; the lines are ``Sessions:`` header lines."""
    import setup_task

    github.add(42, labels=_TASK)
    order: list[str] = []
    listing = _claude_listing([_old_session(tmp_path)], [])

    def claude(cmd: list[str], **_k: Any) -> Any:
        order.append(" ".join(cmd[:2]))
        return listing(cmd)

    _worktree_setup(monkeypatch, tmp_path, claude=claude)
    real_fake = setup_task.subprocess.run

    def tracking(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:1] == ["bash"]:
            order.append("worktree-setup.sh")
        return real_fake(cmd, **kwargs)

    monkeypatch.setattr(setup_task.subprocess, "run", tracking)
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "a b"])
    assert order[:3] == ["claude agents", "claude rm", "worktree-setup.sh"]
    message = json.loads(capsys.readouterr().out)["message"]
    assert "\n  Sessions:  Removed a session whose worktree is gone: SMP_42 sph-plan old name (aaaa1111).\n" in message


def test_an_earlier_session_is_removed_and_not_warned_about(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, _records: Path
) -> None:
    """The session of an earlier setup is removed and set aside in the record: no "may still run" warning."""
    from launchers import sessions

    old = sessions.empty()
    old["short_name"] = "old name"
    sessions.add_session(old, phase="create-plan", id="aaaa1111", session_id=None, title="SMP_42 sph-plan old name")
    sessions.save(_records / "SMP_42.json", old)
    github.add(42, labels=_TASK)
    seen: list[list[str]] = []
    _worktree_setup(monkeypatch, tmp_path, claude=_claude_listing([_old_session(tmp_path)], seen))
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "new name"])
    assert ["claude", "rm", "aaaa1111"] in seen
    assert json.loads((_records / "SMP_42.json").read_text()) == {
        "short_name": "new name",
        "sessions": [],
        "earlier_sessions": old["sessions"],
    }
    message = json.loads(capsys.readouterr().out)["message"]
    assert "may still run" not in message
    assert "Sessions:  Removed a session whose worktree is gone: SMP_42 sph-plan old name (aaaa1111)." in message


def test_a_failed_render_still_shows_the_sweep_lines(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """The render fails after the sweep: its lines are in the error's ``detail``."""
    import sys

    import setup_task

    import utils

    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path, claude=_claude_listing([_old_session(tmp_path)], []))
    monkeypatch.setattr(utils, "run", _fake_world(github))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setitem(sys.modules, "render_agents", None)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42"])
    with pytest.raises(SystemExit):
        setup_task.main()
    detail = json.loads(capsys.readouterr().out)["detail"]
    assert detail.endswith("\nSessions: Removed a session whose worktree is gone: SMP_42 sph-plan old name (aaaa1111).")


@pytest.mark.parametrize("failure", ["branch", "worktree"])
def test_the_other_failures_show_the_sweep_lines(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any, failure: str
) -> None:
    """The errors "Failed to create branch" and "Worktree setup failed" carry the lines too."""
    import render_agents
    import setup_task

    import utils

    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path, claude=_claude_listing([_old_session(tmp_path)], []))
    world = _fake_world(github)

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:4] == ["git", "-C", str(tmp_path), "branch"]:
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: not a valid object name")
        return world(cmd, **kwargs)

    def worktree_setup(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:1] == ["bash"]:
            return subprocess.CompletedProcess(cmd, 1, "", "worktree-setup.sh: no origin/trunk")
        return claude_run(cmd, **kwargs)

    claude_run = setup_task.subprocess.run
    monkeypatch.setattr(setup_task.subprocess, "run", worktree_setup)
    monkeypatch.setattr(utils, "run", run)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", *(["--no-worktree"] if failure == "branch" else [])])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == ("Failed to create branch" if failure == "branch" else "Worktree setup failed")
    assert out["detail"].endswith(
        "\nSessions: Removed a session whose worktree is gone: SMP_42 sph-plan old name (aaaa1111)."
    )


def test_a_sweep_that_cannot_list_does_not_fail_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Any, github: Any
) -> None:
    """Exit 0, the same keys, no ``Sessions:`` line; the listing is a ``warning:`` on stderr."""
    github.add(42, labels=_TASK)
    _worktree_setup(monkeypatch, tmp_path, claude=_claude_listing("{not json", []))
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--short-name", "a b"])  # no SystemExit: exit 0
    captured = capsys.readouterr()
    out = json.loads(captured.out)
    assert "Sessions:" not in out["message"]
    assert out["message"].endswith("\n\nHANDOFF")
    assert "warning: the running sessions could not be read (its output is not JSON)" in captured.err


# ---------------------------------------------------------------------------
# The worktrees directory comes from the project settings
# ---------------------------------------------------------------------------


def _nothing_runs(monkeypatch: pytest.MonkeyPatch, main: Path, listing: str | None = None) -> list[list[str]]:
    """Only ``get_main_worktree`` answers (``main``) and ``git … check-ignore`` (the settings check) runs for real;
    with ``listing``, ``git … worktree list --porcelain`` answers it too (the "can be created" check comes
    after it), and ``claude`` is logged in. Any other command, gh or git, fails the test. Returns the listing calls made."""
    import setup_task

    import utils

    real_run = subprocess.run
    listed: list[list[str]] = []

    def no_call(cmd: list[str], **kwargs: Any) -> Any:
        if cmd[:1] == ["git"] and "check-ignore" in cmd:
            return real_run(cmd, **kwargs)
        if listing is not None and cmd[:1] == ["git"] and cmd[-3:] == ["worktree", "list", "--porcelain"]:
            listed.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, listing, "")
        if cmd == AUTH:
            return _logged_in(cmd)
        raise AssertionError(f"a command ran before the settings check: {cmd}")

    monkeypatch.setattr(utils, "run", no_call)
    monkeypatch.setattr(setup_task.subprocess, "run", no_call)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: main)
    return listed


def test_bad_settings_stop_before_anything_is_created(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Exit 2 naming the file, before any issue, branch or worktree — a re-run on an existing task included."""
    import setup_task

    path = write_settings(tmp_path, {"worktrees_dir": None})
    _nothing_runs(monkeypatch, tmp_path)
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "bad project settings"
    assert str(path) in out["detail"]


def test_unusable_directory_stops_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], git_main: Path
) -> None:
    """A directory inside the main checkout that git does not ignore stops the setup, with the line to add —
    a re-run that would keep a worktree git lists too, before the listing is asked for."""
    import setup_task

    write_settings(git_main, {"worktrees_dir": "tasks/{project}"})
    kept = git_main.parent / "old" / "SMP_42"
    kept.mkdir(parents=True)
    asked = _nothing_runs(monkeypatch, git_main, _listing(git_main, kept))
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42"])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "worktrees directory not usable"
    assert "/tasks/repo/" in out["detail"]
    assert asked == []


def test_the_ignore_check_asks_about_a_task_worktree(git_main: Path) -> None:
    """git is asked about the worktree of a task (the branch of issue 0), so a rule for the task
    directories alone is enough; a rule for another prefix is not."""
    import setup_task

    write_settings(git_main, {"worktrees_dir": "wt"})
    (git_main / ".gitignore").write_text("/wt/SMP_*\n")
    assert setup_task.check_worktrees_dir(git_main) == git_main / "wt"
    (git_main / ".gitignore").write_text("/wt/ZZ_*\n")
    with pytest.raises(SystemExit) as exc:
        setup_task.check_worktrees_dir(git_main)
    assert exc.value.code == 2


def test_a_directory_that_cannot_be_created_stops_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A worktrees directory under a file stops the setup before any issue is filed."""
    import setup_task

    main = tmp_path / "repo"
    main.mkdir()
    (tmp_path / "file").write_text("x")
    write_settings(main, {"worktrees_dir": str(tmp_path / "file" / "wt")})
    _nothing_runs(monkeypatch, main)
    monkeypatch.setattr(
        "sys.argv", ["setup_task.py", "--new", "--title", "T", "--body-file", "b.md", "--labels", ",".join(_TASK)]
    )
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "worktrees directory not usable"
    assert str(tmp_path / "file") in out["detail"]


def _listing(main: Path, worktree: Path | None) -> str:
    """``git worktree list --porcelain`` with the main checkout, then ``worktree`` on branch SMP_42 when given."""
    text = f"worktree {main}\nHEAD abc\nbranch refs/heads/{SAMPLE_BASE}\n"
    if worktree is not None:
        text += f"\nworktree {worktree}\nHEAD abc\nbranch refs/heads/SMP_42\n"
    return text


def test_a_kept_worktree_is_checked_in_its_own_directory(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, github: Any
) -> None:
    """A re-run that keeps the worktree git lists as SMP_42 is not refused because the settings
    directory cannot be created: only the listed worktree's parent is checked, and the script gets it."""
    github.add(42, labels=_TASK)
    main = tmp_path / "repo"
    main.mkdir()
    blocker = tmp_path / "file"
    blocker.write_text("x")
    write_settings(main, {"worktrees_dir": str(blocker / "wt")})
    kept = tmp_path / "old" / "SMP_42"
    kept.mkdir(parents=True)
    (kept / ".git").write_text("gitdir: elsewhere\n")  # a worktree
    calls: list[list[str]] = []
    _worktree_setup(monkeypatch, main, calls=calls, settings=True, listing=_listing(main, kept))
    _main(monkeypatch, main, github, _TASK, ["42"])
    assert calls[-1][3:5] == [str(tmp_path / "old"), SAMPLE_BASE]
    assert json.loads(capsys.readouterr().out)["worktree_path"] == str(kept)


_UNUSABLE_CASES = [
    pytest.param("file", "other", id="file-listed-under-another-name"),
    pytest.param("file", None, id="file-not-listed"),
    pytest.param(
        "read-only",
        None,
        id="read-only-with-an-unlisted-folder",
        marks=pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anywhere"),
    ),
]


@pytest.mark.parametrize(("case", "listed_name"), _UNUSABLE_CASES)
def test_a_settings_directory_that_would_be_used_is_checked(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    case: str,
    listed_name: str | None,
) -> None:
    """When the settings directory would hold the worktree, it must be creatable; only the
    ``worktree list`` call runs before the stop."""
    import setup_task

    main = tmp_path / "repo"
    main.mkdir()
    if case == "file":
        (tmp_path / "file").write_text("x")
        directory = tmp_path / "file" / "wt"
    else:
        directory = tmp_path / "wt"
        (directory / "SMP_42").mkdir(parents=True)
        directory.chmod(0o500)
    write_settings(main, {"worktrees_dir": str(directory)})
    listed = None if listed_name is None else tmp_path / "old" / listed_name
    asked = _nothing_runs(monkeypatch, main, _listing(main, listed))
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42"])
    try:
        with pytest.raises(SystemExit) as exc:
            setup_task.main()
    finally:
        if case == "read-only":
            directory.chmod(0o700)
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "worktrees directory not usable"
    assert str(directory) in out["detail"]
    assert len(asked) == 1


@pytest.mark.parametrize(
    "folder",
    [
        pytest.param("gone", id="folder-gone-under-a-file"),
        pytest.param(
            "kept",
            id="kept-folder-under-a-read-only-parent",
            marks=pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anywhere"),
        ),
    ],
)
def test_a_listed_worktree_whose_parent_cannot_be_created_is_checked(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, folder: str
) -> None:
    """A kept worktree (it holds its `.git`) under a read-only parent stops the
    setup, worktree-setup.sh may have to rebuild it there; the detail names that parent. A worktree git
    lists as SMP_42 whose folder is gone follows the settings, so the settings directory is the one checked and
    named."""
    import setup_task

    main = tmp_path / "repo"
    main.mkdir()
    settings_dir = tmp_path / "wt"
    if folder == "gone":
        (tmp_path / "file").write_text("x")
        settings_dir = tmp_path / "file" / "wt"
        parent = tmp_path / "old"
        checked = settings_dir
    else:
        parent = tmp_path / "old"
        (parent / "SMP_42").mkdir(parents=True)
        (parent / "SMP_42" / ".git").write_text("gitdir: elsewhere\n")
        parent.chmod(0o500)
        checked = parent
    write_settings(main, {"worktrees_dir": str(settings_dir)})
    asked = _nothing_runs(monkeypatch, main, _listing(main, parent / "SMP_42"))
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42"])
    try:
        with pytest.raises(SystemExit) as exc:
            setup_task.main()
    finally:
        if folder == "kept":
            parent.chmod(0o700)
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "worktrees directory not usable"
    assert f"the worktrees directory {checked} cannot be created" in out["detail"]
    assert len(asked) == 1


def test_setup_uses_the_configured_worktrees_dir(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, github: Any
) -> None:
    """The script gets the directory the settings give; the worktree reported is in it."""
    github.add(42, labels=_TASK)
    write_settings(tmp_path, {"worktrees_dir": "../wt/{project}"})
    write_settings(tmp_path, {"worktrees_dir": str(tmp_path.parent / "local" / "{project}")}, "settings.local.json")
    calls: list[list[str]] = []
    _worktree_setup(monkeypatch, tmp_path, calls=calls, settings=True)
    _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    expected = tmp_path.parent / "local" / tmp_path.name
    assert calls == [
        [
            "bash",
            str(tmp_path / "SPHarness" / "scripts" / "worktree-setup.sh"),
            "SMP_42",
            str(expected),
            SAMPLE_BASE,
            str(tmp_path),
            sys.executable,
        ]
    ]
    out = json.loads(capsys.readouterr().out)
    assert out["worktree_path"] == str(expected / "SMP_42")
    assert f"  Worktree:  {expected / 'SMP_42'}" in out["message"]


def test_bad_settings_never_stop_a_branch_only_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, github: Any
) -> None:
    """A branch-only setup does not check the settings, and its sweep, which reads them,
    falls back on the default directory instead of stopping."""
    import setup_task

    github.add(42, labels=_TASK)
    write_settings(tmp_path, "not json", "settings.local.json")
    monkeypatch.setattr(
        setup_task, "check_worktrees_dir", lambda _main: (_ for _ in ()).throw(AssertionError("checked"))
    )
    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--no-worktree"])
    out = json.loads(capsys.readouterr().out)
    assert out["worktree_path"] == str(tmp_path)
    assert "sweep of the ghost sessions stopped" not in out["message"]


def _listed_elsewhere(main: Path, old: Path, listed_name: str) -> str:
    """The porcelain listing of ``main``, ``SMP_41`` and a worktree on ``SMP_42`` at ``old/listed_name``."""
    return (
        f"worktree {main}\nHEAD abc\nbranch refs/heads/{SAMPLE_BASE}\n\n"
        f"worktree {old / 'SMP_41'}\nHEAD abc\nbranch refs/heads/SMP_41\n\n"
        f"worktree {old / listed_name}\nHEAD abc\nbranch refs/heads/SMP_42\n"
    )


@pytest.mark.parametrize(
    ("listed_name", "state", "kept"),
    [
        ("SMP_42", "worktree", True),
        ("other-name", "worktree", False),
        ("SMP_42", "no-git", False),
        ("SMP_42", "unreadable", True),
    ],
)
def test_existing_worktree_wins_over_the_settings(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    listed_name: str,
    state: str,
    kept: bool,
) -> None:
    """A worktree git lists for <prefix>_<N>, in a directory named <prefix>_<N>, stays the task's whatever the settings
    say — while it holds its `.git`: one recreated without it follows the settings.
    An unreadable one cannot be told and is kept: the script stops on its permissions."""
    if state == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads any directory")
    github.add(42, labels=_TASK)
    main, old, new = tmp_path / "main", tmp_path / "old-place", tmp_path / "new-place"
    (old / listed_name).mkdir(parents=True)
    if state in ("worktree", "unreadable"):
        (old / listed_name / ".git").write_text("gitdir: elsewhere\n")
    if state == "unreadable":
        (old / listed_name).chmod(0)
    write_settings(main, {"worktrees_dir": str(new)})
    calls: list[list[str]] = []
    listing = _listed_elsewhere(main, old, listed_name)
    _worktree_setup(monkeypatch, main, calls=calls, settings=True, listing=listing)
    try:
        _main(monkeypatch, main, github, _TASK, ["42"])
    finally:
        if state == "unreadable":
            (old / listed_name).chmod(0o755)
    expected = old if kept else new
    assert calls[-1][3:5] == [str(expected), SAMPLE_BASE]
    assert json.loads(capsys.readouterr().out)["worktree_path"] == str(expected / "SMP_42")


# ---------------------------------------------------------------------------
# The project's prefix
# ---------------------------------------------------------------------------


@pytest.mark.real_task_names
def test_another_prefix_names_every_part_of_the_setup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], git_main: Path, github: Any, _records: Path
) -> None:
    """With ``ZZ`` settings and the real read, the branch, the worktree, the session and its record say ZZ."""
    import render_agents
    import setup_task
    import task_names
    from launchers import sessions

    import utils
    from SPHarness.tests.test_task_names import leaked_prefixes

    write_settings(git_main, {"project_prefix": "ZZ"})
    monkeypatch.setattr(sessions, "record_path", lambda _w, issue: _records / task_names.names().sessions_record(issue))
    launched: list[list[str]] = []

    def claude(cmd: list[str], **_k: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1] == "--bg":
            launched.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, "backgrounded · abcd1234 · ZZ_42 sph-plan a b\n", "")
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    github.add(42, labels=_TASK)
    calls: list[list[str]] = []
    _worktree_setup(monkeypatch, git_main, claude=claude, calls=calls, settings=True)
    worktrees = git_main.parent / "repo-worktrees"
    (worktrees / "ZZ_42").mkdir(parents=True)
    monkeypatch.setattr(utils, "run", _fake_world(github))
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: git_main)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--short-name", "a b"])
    setup_task.main()
    raw = capsys.readouterr().out
    out = json.loads(raw)
    assert calls == [
        [
            "bash",
            str(git_main / "SPHarness" / "scripts" / "worktree-setup.sh"),
            "ZZ_42",
            str(worktrees),
            SAMPLE_BASE,
            str(git_main),
            sys.executable,
        ]
    ]
    assert out["branch"] == "ZZ_42"
    assert out["worktree_path"].endswith("ZZ_42")
    assert any("ZZ_42 sph-plan a b" in arg for arg in launched[0])
    assert json.loads((_records / "ZZ_42.json").read_text())["sessions"][0]["title"] == "ZZ_42 sph-plan a b"
    assert leaked_prefixes(raw) == []


_NEW = ["--new", "--title", "T", "--body-file", "b.md", "--labels", "kind:feature,target:factory"]
# One command line for each way `main` comes to read the settings: at once for a worktree, after the lane and the
# blockers for a branch-only setup, at once again for a branch-only `--new`.
_SETTINGS_READS = {
    "issue": ["42"],
    "issue-branch-only": ["42", "--no-worktree"],
    "new-branch-only": [*_NEW, "--no-worktree"],
}


@pytest.mark.real_task_names
@pytest.mark.parametrize(
    ("argv", "name", "content"),
    [
        *(
            pytest.param(argv, "settings.json", "not json", id=f"{how}-tracked-not-json")
            for how, argv in _SETTINGS_READS.items()
        ),
        pytest.param(["42"], "settings.local.json", {"project_prefix": "ZZ"}, id="issue-local-key"),
    ],
)
def test_a_prefix_the_settings_cannot_give_stops_every_setup(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    argv: list[str],
    name: str,
    content: Any,
) -> None:
    """Exit 2, the stop naming the file, no issue filed and no git command — a branch-only setup included."""
    import setup_task

    import utils

    main = tmp_path / "repo"
    main.mkdir()
    path = write_settings(main, content, name)
    github.add(42, labels=_TASK)
    fake_run, git_seen = _composite_run(github, git_ok=False)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: main)
    monkeypatch.setattr(
        setup_task.subprocess, "run", lambda cmd, **_k: (_ for _ in ()).throw(AssertionError(f"ran {cmd}"))
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["setup_task.py", *argv])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["error"] == "bad project settings"
    assert data["detail"].startswith(str(path))
    assert err.startswith("error: bad project settings: ")
    assert git_seen == []
    assert github.select("create") == []


@pytest.mark.real_paths
@pytest.mark.parametrize("argv", _SETTINGS_READS.values(), ids=_SETTINGS_READS)
def test_paths_that_cannot_be_used_stop_every_setup(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    argv: list[str],
) -> None:
    """Every setup renders the agents, a branch-only one the main checkout's: exit 2 naming the main
    checkout's file, no issue filed and no git command."""
    import setup_task

    import utils

    main = tmp_path / "repo"
    main.mkdir()
    github.add(42, labels=_TASK)
    fake_run, git_seen = _composite_run(github, git_ok=False)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: main)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["setup_task.py", *argv])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error"] == "bad project settings"
    assert data["detail"].startswith(f"{main / '.sph' / 'settings.json'}: paths")
    assert git_seen == []
    assert github.select("create") == []


# ---------------------------------------------------------------------------
# The task's base
# ---------------------------------------------------------------------------


def _recording_world(gh: FakeGitHub, seen: list[list[str]]):
    world = _fake_world(gh)

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(list(cmd))
        return world(cmd, **kwargs)

    return fake_run


def _base_main(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, labels: list[str], argv: list[str]
) -> tuple[dict, list[list[str]], dict]:
    """``_main`` with ``labels`` on issue 42; returns the payload kwargs, the commands run and the render kwargs."""
    import render_agents

    github.add(42, labels=labels)
    seen: list[list[str]] = []
    rendered: dict = {}
    real = render_agents.build_render_context

    def build(*args: Any, **kwargs: Any) -> dict:
        rendered.update(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(render_agents, "build_render_context", build)
    payload = _main(monkeypatch, tmp_path, github, labels, argv, run=_recording_world(github, seen))
    return payload, seen, rendered


def _refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    labels: list[str],
    argv: list[str],
    world: BaseWorld,
    code: int = 2,
) -> dict:
    """The setup stops with ``code``: no issue filed or labelled, no git fetch, no branch."""
    seen: list[list[str]] = []
    github.add(42, labels=labels)
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, labels, argv, run=_recording_world(github, seen))
    assert exc.value.code == code
    assert not any(cmd[:1] == ["git"] and {"fetch", "branch"} & set(cmd) for cmd in seen)
    assert github.select("create") == []
    assert world.label_calls() == []
    return json.loads(capsys.readouterr().out)


def test_the_default_base_labels_the_issue_and_cuts_from_origin_main(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    """The base checked on origin, the label made and put on the issue, the branch cut from the base on origin."""
    _payload, seen, rendered = _base_main(monkeypatch, tmp_path, github, _TASK, ["42", "--no-worktree"])
    assert ("remote_heads", ("SMP_42", SAMPLE_BASE)) in base_world.calls
    assert base_world.label_calls() == [("set", 42, SAMPLE_BASE, _TASK)]
    assert ["git", "-C", str(tmp_path), "branch", "SMP_42", f"origin/{SAMPLE_BASE}"] in seen
    assert rendered["labels"] == [*_TASK, f"base:{SAMPLE_BASE}"]
    assert rendered["setting"] == SAMPLE_BASE
    out = json.loads(capsys.readouterr().out)
    assert out["base"] == SAMPLE_BASE
    assert "Base:" not in out["message"]


def test_the_checks_come_before_the_fetch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, base_world: BaseWorld
) -> None:
    """The branch, the base on origin (one round trip) and the label, before ``git fetch``."""
    order: list[str] = []

    def recorded(name: str) -> Any:
        method = getattr(base_world, name)

        def call(*args: Any) -> Any:
            order.append(name)
            return method(*args)

        return call

    for name in ("local_branch", "remote_heads", "set_label"):
        monkeypatch.setattr("task_base." + name, recorded(name))
    github.add(42, labels=_TASK)

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:2] == ["git", "fetch"]:
            order.append("fetch")
        return _fake_world(github)(cmd, **kwargs)

    _main(monkeypatch, tmp_path, github, _TASK, ["42", "--no-worktree"], run=run)
    assert order == ["local_branch", "remote_heads", "set_label", "fetch"]


def test_the_base_option(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    """``--base integration`` replaces the setting's base label, cuts from ``origin/integration``, and says so."""
    labels = [*_TASK, f"base:{SAMPLE_BASE}"]
    _payload, seen, rendered = _base_main(
        monkeypatch, tmp_path, github, labels, ["42", "--no-worktree", "--base", "integration"]
    )
    assert base_world.label_calls() == [("set", 42, "integration", labels)]
    assert ["git", "-C", str(tmp_path), "branch", "SMP_42", "origin/integration"] in seen
    assert rendered["labels"] == [*_TASK, "base:integration"]
    out = json.loads(capsys.readouterr().out)
    assert out["base"] == "integration"
    lines = out["message"].splitlines()
    branch_line = next(i for i, line in enumerate(lines) if line.startswith("  Branch:"))
    assert lines[branch_line + 1] == "  Base:      integration"


def test_the_base_option_replaces_two_labels_without_a_branch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, base_world: BaseWorld
) -> None:
    labels = [*_TASK, "base:x", "base:y"]
    _base_main(monkeypatch, tmp_path, github, labels, ["42", "--no-worktree", "--base", "integration"])
    assert ("set", 42, "integration", labels) in base_world.calls


def test_a_label_without_a_branch_gives_the_base(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    labels = [*_TASK, "base:integration"]
    _payload, seen, _rendered = _base_main(monkeypatch, tmp_path, github, labels, ["42", "--no-worktree"])
    assert ["git", "-C", str(tmp_path), "branch", "SMP_42", "origin/integration"] in seen
    assert json.loads(capsys.readouterr().out)["base"] == "integration"


def test_the_worktree_script_gets_the_base(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, base_world: BaseWorld
) -> None:
    calls: list[list[str]] = []
    _worktree_setup(monkeypatch, tmp_path, calls=calls)
    _base_main(monkeypatch, tmp_path, github, _TASK, ["42", "--base", "integration"])
    assert calls == [
        [
            "bash",
            str(tmp_path / "SPHarness" / "scripts" / "worktree-setup.sh"),
            "SMP_42",
            str(tmp_path),
            "integration",
            str(tmp_path),
            sys.executable,
        ]
    ]


def test_new_labels_the_issue_at_creation(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    """The label is made before ``gh issue create``, and joins the labels of the new issue."""
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    base_world.on_ensure = lambda: assert_no_create(github)
    seen = _main(
        monkeypatch,
        tmp_path,
        github,
        [*_TASK, "base:integration"],
        [
            "--new",
            "--title",
            "T",
            "--body-file",
            str(body),
            "--labels",
            ",".join(_TASK),
            "--no-worktree",
            "--base",
            "integration",
        ],
    )
    assert github.issue(seen["issue"]).labels == [*_TASK, "base:integration"]
    assert ("remote_heads", ("integration",)) in base_world.calls
    assert base_world.calls[:2] == [("remote_heads", ("integration",)), ("ensure", "integration")]
    assert [call for call in base_world.calls if call[0] == "local_branch"] == []
    assert json.loads(capsys.readouterr().out)["base"] == "integration"


def assert_no_create(github: Any) -> None:
    assert github.select("create") == []


@pytest.mark.parametrize(
    ("new", "base"),
    # An empty one, a variable that is not set, is no default base.
    [(False, "beta-x"), (False, "a..b"), (True, "beta-x"), (True, "a..b"), (True, "")],
)
def test_a_bad_base_option_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
    base: str,
    new: bool,
) -> None:
    """Exit 2 ``bad base branch``, with nothing filed, labelled, fetched or cut."""
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    argv = (["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(_TASK)] if new else ["42"]) + [
        "--no-worktree",
        f"--base={base}",
    ]
    out = _refused(monkeypatch, capsys, tmp_path, github, _TASK, argv, base_world)
    assert out["error"] == "bad base branch"


def test_an_existing_branch_keeps_its_base(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    """A ``--base`` that differs from the base of an existing branch, its label's."""
    base_world.branches.add("SMP_42")
    labels = [*_TASK, "base:beta-test"]
    out = _refused(
        monkeypatch, capsys, tmp_path, github, labels, ["42", "--no-worktree", "--base", "integration"], base_world
    )
    assert out["error"] == "bad base branch"
    assert "beta-test" in out["detail"]


def test_an_existing_branch_with_its_base_goes_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, base_world: BaseWorld
) -> None:
    base_world.branches.add("SMP_42")
    labels = [*_TASK, "base:integration"]
    _base_main(monkeypatch, tmp_path, github, labels, ["42", "--no-worktree", "--base", "integration"])
    assert base_world.label_calls() == []


def test_an_existing_branch_with_no_label_gets_the_setting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, base_world: BaseWorld
) -> None:
    base_world.branches.add("SMP_42")
    _base_main(monkeypatch, tmp_path, github, _TASK, ["42", "--no-worktree"])
    assert base_world.label_calls() == [("set", 42, SAMPLE_BASE, _TASK)]


@pytest.mark.parametrize("branch", [True, False])
def test_bad_labels_are_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
    branch: bool,
) -> None:
    """Two ``base:`` labels, with a branch, or without a branch and without ``--base``."""
    labels = [*_TASK, "base:x", "base:y"]
    if branch:
        base_world.branches.add("SMP_42")
    out = _refused(monkeypatch, capsys, tmp_path, github, labels, ["42", "--no-worktree"], base_world)
    assert out["error"] == "bad base branch"
    assert "base:" in out["detail"]


def test_a_base_label_missing_on_origin_names_the_remedy(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    base_world.branches.add("SMP_42")
    labels = [*_TASK, "base:gone"]
    out = _refused(monkeypatch, capsys, tmp_path, github, labels, ["42", "--no-worktree"], base_world)
    assert out["error"] == "bad base branch"
    assert "gone does not exist on origin" in out["detail"]
    assert "base:" in out["detail"] and "label" in out["detail"]


@pytest.mark.parametrize("which", ["origin", "branch"])
def test_origin_that_cannot_be_read_stops(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
    which: str,
) -> None:
    setattr(base_world, f"{which}_error", "fatal: could not read from remote")
    out = _refused(monkeypatch, capsys, tmp_path, github, _TASK, ["42", "--no-worktree"], base_world, code=1)
    assert out["error"] == "could not read origin"
    assert "could not read from remote" in out["detail"]


def test_new_with_a_base_origin_cannot_read(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    base_world.origin_error = "fatal: no network"
    argv = ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(_TASK), "--no-worktree"]
    out = _refused(monkeypatch, capsys, tmp_path, github, _TASK, argv, base_world, code=1)
    assert out["error"] == "could not read origin"


@pytest.mark.parametrize("new", [False, True])
def test_a_label_that_cannot_be_made_stops(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
    new: bool,
) -> None:
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    base_world.label_error = "gh label create failed: HTTP 403"
    argv = (["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join(_TASK)] if new else ["42"]) + [
        "--no-worktree"
    ]
    seen: list[list[str]] = []
    github.add(42, labels=_TASK)
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, _TASK, argv, run=_recording_world(github, seen))
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "Failed to label the task's base"
    assert "HTTP 403" in out["detail"]
    assert github.select("create") == []
    assert not any(cmd[:2] == ["git", "fetch"] for cmd in seen)


def test_new_checks_the_lane_and_the_body_before_the_base(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    argv = [
        "--new",
        "--title",
        "T",
        "--body-file",
        str(tmp_path / "missing.md"),
        "--labels",
        ",".join(_TASK),
        "--no-worktree",
        "--base",
        "nowhere",
    ]
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, _TASK, argv)
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out)["error"] == "the body file could not be read"
    assert base_world.calls == []


@pytest.mark.real_task_base
@pytest.mark.parametrize("argv", _SETTINGS_READS.values(), ids=_SETTINGS_READS)
def test_a_bad_base_setting_stops_every_setup(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    base_world: BaseWorld,
    argv: list[str],
) -> None:
    """Exit 2 naming the file, before anything is created, with and without ``--no-worktree``."""
    import setup_task

    import utils

    main = tmp_path / "repo"
    main.mkdir()
    path = write_settings(main, {"base_branch": None})
    github.add(42, labels=_TASK)
    fake_run, git_seen = _composite_run(github, git_ok=False)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: main)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["setup_task.py", *argv])
    with pytest.raises(SystemExit) as exc:
        setup_task.main()
    assert exc.value.code == 2
    data = json.loads(capsys.readouterr().out)
    assert data["error"] == "bad project settings"
    assert data["detail"].startswith(str(path))
    assert git_seen == []
    assert github.select("create") == []
    assert base_world.calls == []


def test_a_branch_on_origin_only_keeps_its_base(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Any,
    github: Any,
    base_world: BaseWorld,
) -> None:
    """The task branch exists on origin only — it keeps its base all the same."""
    base_world.origin.add("SMP_42")
    out = _refused(
        monkeypatch, capsys, tmp_path, github, _TASK, ["42", "--no-worktree", "--base", "integration"], base_world
    )
    assert out["error"] == "bad base branch"
    assert SAMPLE_BASE in out["detail"]
    assert ("local_branch", "SMP_42") in base_world.calls


@pytest.mark.parametrize("given", ["Base:integration", "base:y"])
def test_new_drops_a_base_label_of_any_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any, github: Any, given: str
) -> None:
    """One base label at creation, whatever the case of the one given in --labels."""
    body = tmp_path / "body.md"
    body.write_text("text", encoding="utf-8")
    seen = _main(
        monkeypatch,
        tmp_path,
        github,
        _TASK,
        ["--new", "--title", "T", "--body-file", str(body), "--labels", ",".join([*_TASK, given]), "--no-worktree"],
    )
    assert github.issue(seen["issue"]).labels == [*_TASK, f"base:{SAMPLE_BASE}"]


# ---------------------------------------------------------------------------
# Where a branch-only setup starts the branch
# ---------------------------------------------------------------------------


def _branch_only(
    monkeypatch: pytest.MonkeyPatch, sample: Sample, github: Any, world: BaseWorld, *, local: bool, on_origin: bool
) -> str:
    """The branch-only setup of issue 42 in the real repository of ``sample``; the branch's tip after it."""
    import utils

    branch = "SMP_42"
    world.branches |= {branch} if local else set()
    world.origin |= {branch} if on_origin else set()
    github.add(42, labels=_TASK)
    real, answers = utils.run, _fake_world(github)

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return real(cmd, **kwargs) if cmd[0] == "git" else answers(cmd, **kwargs)

    _main(monkeypatch, sample.main, github, _TASK, ["42", "--no-worktree"], run=run)
    return sample.git("rev-parse", f"refs/heads/{branch}").stdout.strip()


@pytest.mark.parametrize("local", ["none", "behind", "with-a-commit"])
def test_a_branch_only_setup_takes_the_branch_of_origin(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    base_world: BaseWorld,
    local: str,
) -> None:
    """Its work is there. A local branch with nothing of its own goes to the same place; a commit of its own keeps it as
    it is, and the message says it."""
    sample = make_sample(tmp_path, monkeypatch)
    tip = sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, "SMP_42")
    if local != "none":
        sample.git("branch", "SMP_42", sample.base)
    mine = ""
    if local == "with-a-commit":
        mine = commit_on(sample.main / ".git", "SMP_42", {"mine.txt": "mine\n"})
    reached = _branch_only(monkeypatch, sample, github, base_world, local=local != "none", on_origin=True)
    message = json.loads(capsys.readouterr().out)["message"]
    assert reached == (mine or tip)
    assert ("From origin: SMP_42" in message) is not bool(mine)
    assert ("Warning:" in message and "left as it is" in message) is bool(mine)


def test_a_branch_only_setup_takes_a_branch_that_the_clone_does_not_follow(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github: Any, base_world: BaseWorld
) -> None:
    """A clone made for one branch: ``git fetch origin`` brings no other."""
    sample = make_sample(tmp_path, monkeypatch)
    sample.git("config", "remote.origin.fetch", f"+refs/heads/{sample.base}:refs/remotes/origin/{sample.base}")
    tip = sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, "SMP_42")
    assert _branch_only(monkeypatch, sample, github, base_world, local=False, on_origin=True) == tip


def test_a_branch_only_setup_never_moves_a_branch_back(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    base_world: BaseWorld,
) -> None:
    """Ahead of origin's by commits of the base alone: there is nothing to take from there."""
    sample = make_sample(tmp_path, monkeypatch)
    sample.git("branch", "SMP_42", cwd=sample.origin)
    base = sample.push_from_elsewhere({"base.txt": "base\n"})
    sample.git("fetch", "-q", "origin")
    sample.git("branch", "--no-track", "SMP_42", f"origin/{sample.base}")
    assert _branch_only(monkeypatch, sample, github, base_world, local=True, on_origin=True) == base
    message = json.loads(capsys.readouterr().out)["message"]
    assert "From origin:" not in message and "left as it is" not in message


def test_a_branch_only_setup_ignores_a_branch_deleted_on_origin(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github: Any, base_world: BaseWorld
) -> None:
    """The clone still holds the ref of the deleted branch: the task starts from the base."""
    sample = make_sample(tmp_path, monkeypatch)
    sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, "SMP_42")
    sample.git("fetch", "-q", "origin")
    sample.git("update-ref", "-d", "refs/heads/SMP_42", cwd=sample.origin)
    base = sample.push_from_elsewhere({"base.txt": "base\n"})
    assert _branch_only(monkeypatch, sample, github, base_world, local=False, on_origin=False) == base


def test_a_setup_fetches_origin_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, github: Any) -> None:
    """The worktree script relies on the fetch of the setup: the worktree starts from the base as origin has it now."""
    import render_agents
    import setup_task

    import utils

    repo = make_repo(tmp_path, monkeypatch)
    base = repo.push_from_elsewhere({"base.txt": "base\n"})
    assert repo.git("rev-parse", f"origin/{repo.base}").stdout.strip() != base
    trace = tmp_path / "git.trace"
    monkeypatch.setenv("GIT_TRACE", str(trace))
    github.add(42, labels=_TASK)
    real, answers = utils.run, _fake_world(github)

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return real(cmd, **kwargs) if cmd[0] == "git" else answers(cmd, **kwargs)

    monkeypatch.setattr(utils, "run", run)
    monkeypatch.setattr(setup_task, "get_main_worktree", lambda: repo.main)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr("sys.argv", ["setup_task.py", "42", "--no-launch"])
    setup_task.main()
    assert repo.git("rev-parse", "HEAD", cwd=repo.worktrees / "SMP_42").stdout.strip() == base
    ran = [line.rstrip() for line in trace.read_text(encoding="utf-8").splitlines()]
    assert len([line for line in ran if line.endswith("built-in: git fetch origin")]) == 1


@pytest.mark.parametrize("held", [False, True], ids=["free", "in-a-worktree"])
def test_a_branch_only_setup_restarts_a_leftover_branch(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    github: Any,
    base_world: BaseWorld,
    held: bool,
) -> None:
    """The branch of a finished task, all its commits in the base. Git moves none that a worktree holds: it stays, and
    the message says it."""
    sample = make_sample(tmp_path, monkeypatch)
    sample.git("branch", "SMP_42", sample.base)
    old = sample.git("rev-parse", "SMP_42").stdout.strip()
    if held:
        sample.git("worktree", "add", "-q", str(tmp_path / "wt"), "SMP_42")
    base = sample.push_from_elsewhere({"base.txt": "base\n"})
    reached = _branch_only(monkeypatch, sample, github, base_world, local=True, on_origin=False)
    assert reached == (old if held else base)
    message = json.loads(capsys.readouterr().out)["message"]
    assert ("From origin: SMP_42" in message) is not held
    assert ("left as it is" in message) is held


# ---------------------------------------------------------------------------
# The project's worktree brick, which worktree-setup.sh runs
# ---------------------------------------------------------------------------


def test_the_script_runs_without_the_harness_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, github: Any
) -> None:
    """The brick inherits the script's environment; the script gets no argument about the brick."""
    import setup_task

    github.add(42, labels=_TASK)
    venv = write_harness_python(tmp_path).parent.parent
    monkeypatch.setenv("PATH", os.pathsep.join([str(venv / "bin"), os.environ["PATH"]]))
    monkeypatch.setenv("VIRTUAL_ENV", str(venv))
    _worktree_setup(monkeypatch, tmp_path)
    fake = setup_task.subprocess.run
    seen: list[tuple[list[str], dict[str, str]]] = []

    def run(cmd: list[str], **kwargs: Any) -> Any:
        if cmd[:1] == ["bash"]:
            seen.append((cmd, kwargs["env"]))
        return fake(cmd, **kwargs)

    monkeypatch.setattr(setup_task.subprocess, "run", run)
    _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    [(cmd, env)] = seen
    script = tmp_path / "SPHarness" / "scripts" / "worktree-setup.sh"
    assert cmd == [
        "bash",
        str(script),
        "SMP_42",
        str(tmp_path),
        SAMPLE_BASE,
        str(tmp_path),
        str(venv / "bin" / "python"),
    ]
    assert "VIRTUAL_ENV" not in env
    assert str(venv / "bin") not in env["PATH"].split(os.pathsep)


def test_the_script_gets_a_python_that_its_recovery_does_not_remove(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, github: Any
) -> None:
    """A setup run again from the task's own worktree runs on the main checkout's environment, through the link of that
    worktree, which the script may remove to rebuild it."""
    github.add(42, labels=_TASK)
    python = write_harness_python(tmp_path)
    link = tmp_path / "SMP_42" / ".sph" / "venv"
    link.parent.mkdir(parents=True)
    link.symlink_to(python.parents[1])
    monkeypatch.setattr(sys, "prefix", str(link))
    monkeypatch.setattr(sys, "executable", str(link / "bin" / "python"))
    calls: list[list[str]] = []
    _worktree_setup(monkeypatch, tmp_path, calls=calls)
    _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    assert calls[-1][-1] == str(python)


def test_a_failed_step_is_in_the_detail(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, github: Any
) -> None:
    """The script writes git's lines and the step-failure line on stderr; the detail holds both."""
    github.add(42, labels=_TASK)
    failure = "Error: the project's worktree step failed (exit 3): /m/scripts/project/worktree.sh"
    _worktree_setup(
        monkeypatch,
        tmp_path,
        stdout="Creating worktree...\nRunning the project's worktree step: /m/scripts/project/worktree.sh\n",
        stderr=f"Preparing worktree (new branch 'SMP_42')\nthe step says why\n{failure}\n",
        returncode=1,
    )
    with pytest.raises(SystemExit) as exc:
        _main(monkeypatch, tmp_path, github, _TASK, ["42"])
    assert exc.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "Worktree setup failed"
    assert failure in out["detail"]
    assert "the step says why" in out["detail"]
