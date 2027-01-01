"""Tests for the command line of ``SPHarness/scripts/next_step.py``.

It runs as a process twice, once for each kind of start: a phase of the main
checkout, which is never pinned, and a phase of a task's worktree. Both runs
start outside any repository, as the script must work from any directory; the
names it builds are those of the sample, the project of ``--work-dir``. The
other tests call ``main()`` in-process; those that make the real payload run it
from the worktree, where git finds the repository once and not at each question.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_NAMES, Sample
from SPHarness.tests.conftest import FakeClaude, write_conversation, write_settings

NEXT_STEP_PY = HARNESS_SCRIPTS / "next_step.py"


@pytest.fixture
def work_dir(sample_worktree: Path) -> str:
    """A worktree of the sample on a branch that is not a task branch; the runs start in ``tmp_path``, its parent's
    parent, outside the repository."""
    return str(sample_worktree)


def _title_in(message: str, phase: str, issue: int, short_name: str) -> bool:
    """The manual command of ``message`` names the session of the sample's prefix (``-n <title>``)."""
    from launchers import phase_launch  # type: ignore[import-not-found]

    session = SAMPLE_NAMES.session_name(issue, phase_launch.phase_word(phase), short_name)
    return f"-n {shlex.quote(session)}" in message


def _run(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run ``next_step.py`` as a process, in ``cwd`` (a temporary directory: never the repository)."""
    return subprocess.run(
        [sys.executable, str(NEXT_STEP_PY), *args],
        capture_output=True,
        text=True,
        cwd=str(cwd),
    )


def _answers(github: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    """``github`` answers the ``gh`` of this process; every other command is run."""
    import utils  # type: ignore[import-not-found]

    real = utils.run
    monkeypatch.setattr(utils, "run", lambda cmd, **kwargs: (github if cmd[0] == "gh" else real)(cmd, **kwargs))


def test_valid_phase_emits_payload_and_exits_zero(tmp_path: Path, sample: Sample) -> None:
    """A phase of the main checkout: exit 0, the payload on stdout, and no pin there though its agent is rendered."""
    result = _run(
        ["--next-cmd", "release", "--work-dir", str(sample.main), "--issue", "42", "--title", "Fix bug"], cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["agent"] == "sph-release"
    assert payload["launch_error"] is None
    assert payload["message"].startswith("Not started.")
    assert "Start the release phase." in payload["message"]
    assert _title_in(payload["message"], "release", 42, "fix bug")
    assert (sample.main / ".claude" / "agents" / "sph-release.md").is_file()
    assert payload["phase_agent_pinned"] is False
    assert not (sample.main / ".claude" / "settings.local.json").exists()


def test_a_failed_launch_exits_zero(tmp_path: Path, work_dir: str, fake_claude: FakeClaude) -> None:
    """``--launch`` whose ``claude --bg`` starts no session is exit 0, a ``launch_error`` and the manual command."""
    result = _run(
        ["--next-cmd", "implement-task", "--work-dir", work_dir, "--issue", "42", "--title", "Fix bug", "--launch"],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["agent"] == "sph-implement-task"
    assert payload["launch_error"]
    assert payload["message"].startswith(f"The session did not start: {payload['launch_error']}\n")
    assert f"cd {work_dir} && claude --bg --agent sph-implement-task" in payload["message"]
    assert _title_in(payload["message"], "implement-task", 42, "fix bug")
    assert [call[:3] for call in fake_claude.calls() if call[0] == "--bg"] == [
        ["--bg", "--agent", "sph-implement-task"]
    ]


@pytest.mark.parametrize(
    ("stored", "readable", "expected"),
    [("two words", True, "two words"), (None, True, "print the menu"), (None, False, "issue #42")],
    ids=["stored", "issue-title", "unreadable"],
)
def test_the_name_of_the_session_without_a_title(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    _record_under_tmp: Path, stored: str | None, readable: bool, expected: str,
) -> None:  # fmt: skip
    """The stored short name, else the issue's title read on GitHub; a GitHub that does not answer stops nothing."""
    import next_step
    from launchers import sessions  # type: ignore[import-not-found]

    work = sample.worktrees / "SMP_42"
    sample.git("worktree", "add", "-q", "-b", "SMP_42", str(work))
    monkeypatch.chdir(work)
    github = FakeGitHub(refuse=set() if readable else {"read", "issue view"})
    github.add(42, title="Print the menu of the day", labels=["kind:feature", "target:product"])
    _answers(github, monkeypatch)
    if stored is not None:
        sessions.save(_record_under_tmp / "SMP_42.json", {**sessions.empty(), "short_name": stored})
    monkeypatch.setattr(
        sys, "argv", ["next_step.py", "--next-cmd", "create-plan", "--work-dir", str(work), "--issue", "42"]
    )
    with pytest.raises(SystemExit) as done:
        next_step.main()
    assert done.value.code == 0
    assert _title_in(json.loads(capsys.readouterr().out)["message"], "create-plan", 42, expected)


@pytest.mark.parametrize("known", [True, False], ids=["read", "unreadable"])
def test_a_worktree_of_another_task_does_not_name_the_session(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], known: bool
) -> None:
    """The worktree is on the branch of issue 41, whose title the render read: the name comes from that of 42."""
    import next_step

    work = sample.worktrees / "SMP_41"
    sample.git("worktree", "add", "-q", "-b", "SMP_41", str(work))
    monkeypatch.chdir(work)
    github = FakeGitHub()
    github.add(41, title="Print the menu", labels=["kind:feature", "target:product"])
    if known:
        github.add(42, title="Order the wine online")
    _answers(github, monkeypatch)
    monkeypatch.setattr(
        sys, "argv", ["next_step.py", "--next-cmd", "create-plan", "--work-dir", str(work), "--issue", "42"]
    )
    with pytest.raises(SystemExit):
        next_step.main()
    assert _title_in(
        json.loads(capsys.readouterr().out)["message"], "create-plan", 42, "order the wine" if known else "issue #42"
    )


def _handoff_argv(work_dir: str, next_cmd: str = "create-plan") -> list[str]:
    return [
        "next_step.py",
        "--next-cmd",
        next_cmd,
        "--work-dir",
        work_dir,
        "--issue",
        "42",
        "--title",
        "T",
    ]


def test_next_step_rejects_empty_work_dir(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Empty / whitespace ``--work-dir`` exits 2 via parser.error: the usage banner, and no JSON."""
    import next_step

    monkeypatch.setattr(sys, "argv", _handoff_argv("   "))
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 2
    cap = capsys.readouterr()
    assert cap.out == ""
    assert "usage:" in cap.err and "--work-dir" in cap.err


@pytest.mark.parametrize("bad_next_cmd", ["", "   ", "bogus"])
def test_an_unknown_or_empty_phase_is_a_bad_argument(
    bad_next_cmd: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Exit 2; the ``detail`` names the value and the known phases."""
    import next_step

    monkeypatch.setattr(sys, "argv", _handoff_argv(str(tmp_path), bad_next_cmd))
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 2
    payload = json.loads(capsys.readouterr().out)
    assert list(payload) == ["error", "detail"] and payload["error"] == "unknown phase"
    assert repr(bad_next_cmd) in payload["detail"] and "create-plan" in payload["detail"]


# ---------------------------------------------------------------------------
# The render hook warns and continues (never breaks a handoff)
# ---------------------------------------------------------------------------


def test_render_import_error_warns_and_still_emits_payload(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A missing ``jinja2`` (ImportError) → stderr warning + normal payload; its command can be pasted, whatever the path
    holds."""
    import next_step

    monkeypatch.setitem(sys.modules, "render_agents", None)  # import → ImportError
    work = tmp_path / "a b"
    work.mkdir()
    monkeypatch.setattr(sys, "argv", _handoff_argv(str(work)))
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 0
    cap = capsys.readouterr()
    assert "agent render failed" in cap.err
    assert f"SPHarness/sph SPHarness/scripts/render_agents.py --work-dir '{work}'" in cap.err
    assert json.loads(cap.out)["agent"] == "sph-create-plan"


def test_render_render_error_warns_and_still_emits_payload(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """A ``RenderError`` → stderr warning + normal payload, built with no lane: the render had not given one."""
    import next_step
    import render_agents

    def _boom(*_a: object, **_k: object) -> None:
        raise render_agents.RenderError("boom")

    real_build_payload = next_step.phase_launch.build_payload
    seen: dict = {}

    def _recording(*args: object, **kwargs: object) -> dict:
        seen.update(kwargs)
        return real_build_payload(*args, **kwargs)

    monkeypatch.setattr(render_agents, "build_render_context", _boom)
    monkeypatch.setattr(next_step.phase_launch, "build_payload", _recording)
    monkeypatch.setattr(sys, "argv", _handoff_argv(str(tmp_path)))
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 0
    cap = capsys.readouterr()
    assert "agent render failed" in cap.err
    assert json.loads(cap.out)["agent"] == "sph-create-plan"
    assert "lane" in seen and seen["lane"] is None


def test_render_warns_on_unbound_facts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Warn when the handoff render is task-agnostic
    (branch does not resolve to a <prefix>_<N> issue) despite a known --issue."""
    import next_step
    import render_agents

    ctx = {"facts_state": "unbound"}
    monkeypatch.setattr(render_agents, "build_render_context", lambda *a, **k: ctx)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr(sys, "argv", _handoff_argv(str(tmp_path)))

    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 0
    cap = capsys.readouterr()
    assert "task-agnostic" in cap.err
    assert json.loads(cap.out)["agent"] == "sph-create-plan"


# --------------------------------------------------------------------------- #
# The handoff forwards the render context's lane to the launcher
# --------------------------------------------------------------------------- #


def _capturing_build_payload(seen: dict):
    def build_payload(*_args: object, **kwargs: object) -> dict:
        seen.update(kwargs)
        return {"launch_error": None, "message": "y"}

    return build_payload


def test_handoff_passes_render_context_lane(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import next_step
    import render_agents

    ctx = {"facts_state": "bound", "lane": "bug-factory"}
    monkeypatch.setattr(render_agents, "build_render_context", lambda *a, **k: ctx)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    seen: dict = {}
    monkeypatch.setattr(next_step.phase_launch, "build_payload", _capturing_build_payload(seen))
    monkeypatch.setattr(sys, "argv", _handoff_argv(str(tmp_path)))

    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 0
    assert seen["lane"] == "bug-factory"


_OF_LANE = {
    "feature-product": {"create-plan", "implement-task"},
    "feature-factory": {"create-plan", "implement-setup-task"},
    "bug-product": {"diagnose-task", "implement-task"},
    "bug-factory": {"create-plan", "implement-setup-task"},
}
_LANE_PHASES = ("create-plan", "diagnose-task", "implement-task", "implement-setup-task")


@pytest.mark.parametrize("phase", [*_LANE_PHASES, "/implement-setup-task", "update-harness", "finish-task"])
@pytest.mark.parametrize("lane", [*_OF_LANE, None])
def test_a_phase_of_another_lane_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path, lane: str | None, phase: str
) -> None:
    """Exit 1, with nothing rendered, pinned or started; a phase of no lane never is, nor any when no lane is known."""
    import next_step
    import render_agents

    done: list[str] = []

    def build_payload(*_args: object, **_kwargs: object) -> dict:
        done.append("pinned")
        return {"message": "y"}

    context = {"facts_state": "bound", "issue": 42, "lane": lane}
    monkeypatch.setattr(render_agents, "build_render_context", lambda *a, **k: context)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: done.append("rendered"))
    monkeypatch.setattr(next_step.phase_launch, "build_payload", build_payload)
    monkeypatch.setattr(sys, "argv", [*_handoff_argv(str(tmp_path), phase), "--launch"])
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    out = json.loads(capsys.readouterr().out)
    bare = phase.removeprefix("/")
    if lane is None or bare not in _LANE_PHASES or bare in _OF_LANE[lane]:
        assert (exc.value.code, done) == (0, ["rendered", "pinned"])
        return
    assert (exc.value.code, done) == (1, [])
    assert (list(out), out["error"]) == (["error", "detail"], "not a phase of the lane")
    assert all(named in out["detail"] for named in (lane, *_OF_LANE[lane]))


def test_the_lane_of_another_task_refuses_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The worktree is on the branch of issue 41, whose labels say nothing of issue 42."""
    import next_step
    import render_agents

    context = {"facts_state": "bound", "issue": 41, "lane": "bug-product"}
    monkeypatch.setattr(render_agents, "build_render_context", lambda *a, **k: context)
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    monkeypatch.setattr(next_step.phase_launch, "build_payload", _capturing_build_payload({}))
    monkeypatch.setattr(sys, "argv", _handoff_argv(str(tmp_path)))
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 0


def test_a_led_launch_is_passed_to_the_launcher(work_dir: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """``--led`` and ``--model`` reach ``build_payload``; without ``--launch`` they mean nothing, and are refused."""
    import next_step

    seen: dict = {}
    monkeypatch.setattr(next_step.phase_launch, "build_payload", _capturing_build_payload(seen))
    given = ["next_step.py", "--next-cmd", "create-plan", "--work-dir", work_dir, "--issue", "42"]
    monkeypatch.setattr(sys, "argv", [*given, "--launch", "--led", "--model", "claude-x"])
    with pytest.raises(SystemExit) as done:
        next_step.main()
    assert (done.value.code, seen["led"], seen["model"]) == (0, True, "claude-x")
    for flags in (["--led"], ["--model", "claude-x"]):
        monkeypatch.setattr(sys, "argv", [*given, *flags])
        with pytest.raises(SystemExit) as refused:
            next_step.main()
        assert refused.value.code == 2


@pytest.mark.parametrize(("flag", "expected"), [([], False), (["--launch"], True)])
def test_launch_flag_is_passed_to_the_launcher(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flag: list[str], expected: bool
) -> None:
    """``--launch`` reaches ``build_payload``; without it nothing is started."""
    import next_step
    import render_agents

    monkeypatch.setattr(render_agents, "build_render_context", lambda *a, **k: {"facts_state": "bound", "lane": None})
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: [])
    seen: dict = {}
    monkeypatch.setattr(next_step.phase_launch, "build_payload", _capturing_build_payload(seen))
    monkeypatch.setattr(sys, "argv", [*_handoff_argv(str(tmp_path)), *flag])
    with pytest.raises(SystemExit) as exc:
        next_step.main()
    assert exc.value.code == 0
    assert seen["launch"] is expected


def test_fresh_and_resume_are_passed_to_the_launcher(
    work_dir: str, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path
) -> None:
    """Each needs ``--launch``, and they exclude each other: argparse refuses the other combinations."""
    import next_step
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id="a-full", title="SMP_42 sph-plan t")
    sessions.save(_record_under_tmp / "SMP_42.json", record)
    seen: dict = {}
    monkeypatch.setattr(next_step.phase_launch, "build_payload", _capturing_build_payload(seen))
    given = ["next_step.py", "--next-cmd", "create-plan", "--work-dir", work_dir, "--issue", "42"]
    for flags, expected in ((["--fresh"], (True, None)), (["--resume", "aaaa1111"], (False, "aaaa1111"))):
        monkeypatch.setattr(sys, "argv", [*given, "--launch", *flags])
        with pytest.raises(SystemExit) as done:
            next_step.main()
        assert (done.value.code, seen["fresh"], seen["resume"]) == (0, *expected)
    for flags in (["--fresh"], ["--resume", "aaaa1111"], ["--launch", "--fresh", "--resume", "aaaa1111"]):
        monkeypatch.setattr(sys, "argv", [*given, *flags])
        with pytest.raises(SystemExit) as refused:
            next_step.main()
        assert refused.value.code == 2


def test_a_resume_from_a_record_that_cannot_be_used_says_so(
    work_dir: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], _record_under_tmp: Path
) -> None:
    """Never "no such session": the record may well hold it."""
    import next_step

    path = _record_under_tmp / "SMP_42.json"
    path.write_text("{truncated", encoding="utf-8")
    given = ["next_step.py", "--next-cmd", "create-plan", "--work-dir", work_dir, "--issue", "42"]
    monkeypatch.setattr(sys, "argv", [*given, "--launch", "--resume", "aaaa1111"])
    with pytest.raises(SystemExit) as refused:
        next_step.main()
    out = json.loads(capsys.readouterr().out)
    assert (refused.value.code, out["error"]) == (1, "the session record cannot be used")
    assert "value" not in out and str(path) in out["detail"]


@pytest.mark.parametrize(("named", "error"), [("nothing0", "no such session"), ("i-full", "another phase")])
def test_a_resume_that_the_record_cannot_give_stops_before_anything(
    work_dir: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    _record_under_tmp: Path,
    named: str,
    error: str,
) -> None:
    """Exit 1, with nothing rendered, pinned or started: the session named is not the record's, or not of the phase."""
    import next_step
    import render_agents
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    sessions.add_session(record, phase="implement-task", id="iiii0000", session_id="i-full", title="SMP_42 sph-implem")
    sessions.save(_record_under_tmp / "SMP_42.json", record)
    touched: list[str] = []
    monkeypatch.setattr(render_agents, "render_all", lambda *a, **k: touched.append("render"))
    monkeypatch.setattr(next_step.phase_launch, "build_payload", lambda *a, **k: touched.append("payload"))
    given = ["next_step.py", "--next-cmd", "create-plan", "--work-dir", work_dir, "--issue", "42"]
    monkeypatch.setattr(sys, "argv", [*given, "--launch", "--resume", named])
    with pytest.raises(SystemExit) as refused:
        next_step.main()
    assert refused.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert (list(out), out["error"]) == (["error", "detail"], error) and named in out["detail"]
    assert touched == []
    assert not (Path(work_dir) / ".claude" / "settings.local.json").exists()


# --------------------------------------------------------------------------- #
# On the person's API credits
# --------------------------------------------------------------------------- #


def _handoff(work_dir: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *flags: str) -> dict:
    """A led launch of the plan of the task from this session, "the epic": its JSON, the exit code in ``"code"``."""
    import next_step

    monkeypatch.chdir(work_dir)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "own-full")
    monkeypatch.setattr(sys, "argv", [*_handoff_argv(work_dir), "--launch", *flags])
    with pytest.raises(SystemExit) as done:
        next_step.main()
    return {**json.loads(capsys.readouterr().out), "code": done.value.code}


@pytest.fixture
def keyed(sample: Sample, fake_claude: FakeClaude, _record_under_tmp: Path) -> FakeClaude:
    """A key command, API mode on, and this session listed."""
    write_settings(sample.main, {"reviewer_api_key_helper": "print-the-key"}, "settings.local.json")
    mode = {"mode": "credits", "sparing": None, "offer_until": None, "no_until": None}
    (sample.main / ".git" / "sph-api-mode.json").write_text(json.dumps(mode), encoding="utf-8")
    fake_claude.agents([{"id": "own00000", "sessionId": "own-full", "name": "the epic", "pid": 4242, "cwd": "/x"}])
    fake_claude.background("abcd1234")
    return fake_claude


def test_a_led_launch_in_api_mode_starts_no_session(
    work_dir: str, keyed: FakeClaude, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The mode's account by default, the option first; a launch that is not led knows no mode."""

    def started() -> list:
        return [call for call in keyed.calls() if call[0] == "--bg"]

    out = _handoff(work_dir, monkeypatch, capsys, "--led", "--model", "claude-x")
    assert out["run"] == (
        f"SPHarness/sph SPHarness/scripts/run_phase.py --work-dir {work_dir} --issue 42 --start create-plan "
        "--account credits --model claude-x"
    )
    assert out["run"] in out["message"] and started() == []
    out = _handoff(work_dir, monkeypatch, capsys, "--led", "--account", "subscription")
    assert (out["run"], out["launch_error"], len(started())) == (None, None, 1)


def test_a_led_launch_starts_no_session_when_the_phases_are_processes(
    work_dir: str, sample: Sample, fake_claude: FakeClaude, _record_under_tmp: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """The setting alone, on the subscription. A launch that is not led knows it no more than the mode."""
    from launchers import sessions  # type: ignore[import-not-found]

    fake_claude.agents([{"id": "own00000", "sessionId": "own-full", "name": "the epic", "pid": 4242, "cwd": "/x"}])
    fake_claude.background("abcd1234")

    def started() -> list:
        return [call for call in fake_claude.calls() if call[0] == "--bg"]

    write_settings(sample.main, {"epic_phases": "processes"}, "settings.local.json")
    out = _handoff(work_dir, monkeypatch, capsys, "--led")
    assert out["run"] == (
        f"SPHarness/sph SPHarness/scripts/run_phase.py --work-dir {work_dir} --issue 42 --start create-plan "
        "--account subscription"
    )
    assert out["launch_error"] is None and started() == []
    assert out["run"] in out["message"] and "epic_phases" in out["message"]
    # A stopped session is resumed as one, as in API mode.
    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id="a-full", title="SMP_42 sph-plan t")
    sessions.save(_record_under_tmp / "SMP_42.json", record)
    write_conversation(work_dir, "a-full")
    assert (_handoff(work_dir, monkeypatch, capsys, "--led")["run"], len(started())) == (None, 1)
    assert (_handoff(work_dir, monkeypatch, capsys, "--fresh")["run"], len(started())) == (None, 2)
    write_settings(sample.main, {"epic_phases": "threads"}, "settings.local.json")
    out = _handoff(work_dir, monkeypatch, capsys, "--led")
    assert (out["code"], out["error"], len(started())) == (2, "bad project settings", 2)


def test_a_launch_that_is_not_led_starts_a_session_whatever_the_mode(
    work_dir: str, keyed: FakeClaude, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _handoff(work_dir, monkeypatch, capsys)
    assert out["run"] is None and [call[0] for call in keyed.calls() if call[0] == "--bg"] == ["--bg"]


def test_a_stopped_session_is_resumed_on_the_subscription_in_api_mode(
    work_dir: str, keyed: FakeClaude, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    _record_under_tmp: Path,
) -> None:  # fmt: skip
    """Only a process can change account; ``--fresh`` starts the phase again, on the credits."""
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="aaaa1111", session_id="a-full", title="SMP_42 sph-plan t")
    sessions.save(_record_under_tmp / "SMP_42.json", record)
    write_conversation(work_dir, "a-full")
    assert _handoff(work_dir, monkeypatch, capsys, "--led", "--fresh")["run"] is not None
    out = _handoff(work_dir, monkeypatch, capsys, "--led")
    assert (out["run"], out["launch_error"]) == (None, None)
    [resumed] = [call for call in keyed.calls() if call[0] == "--bg"]
    assert resumed[resumed.index("--resume") + 1] == "a-full" and "--settings" not in resumed


def test_the_account_of_a_launch_is_checked_first(
    work_dir: str, sample: Sample, keyed: FakeClaude, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """Without ``--led``, exit 2; the credits with no key command, exit 1; a mode that cannot be read, a warning."""
    import next_step

    monkeypatch.setattr(sys, "argv", [*_handoff_argv(work_dir), "--launch", "--account", "credits"])
    with pytest.raises(SystemExit) as refused:
        next_step.main()
    assert refused.value.code == 2
    capsys.readouterr()
    (sample.main / ".git" / "sph-api-mode.json").write_text("not json", encoding="utf-8")
    out = _handoff(work_dir, monkeypatch, capsys, "--led")
    assert out["run"] is None and "sph-api-mode.json" in out["message"]
    (sample.main / ".sph" / "settings.local.json").unlink()
    out = _handoff(work_dir, monkeypatch, capsys, "--led", "--account", "credits")
    assert (out["code"], out["error"]) == (1, "no key")
