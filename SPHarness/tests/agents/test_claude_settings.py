"""What the harness puts in a project's ``.claude/settings.json``: the agents run their scripts without a prompt.

The original is read, ``SPHarness/install/claude-settings.json``, as ``sync_project.py`` gives it;
``check_project.py`` says whether a project holds it.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests.agents._rendered import agents_dir
from SPHarness.tests.agents.test_prompts_match_code import agent_prompts, commands
from SPHarness.tests.conftest import write_harness_python, write_step

# The check of the project's traces: the one script whose rules name each form it may run in.
TRACES = "SPHarness/scripts/project_traces.py"

SCRIPTS = (
    "abandon_task.py",
    "adoption.py",
    "api_mode.py",
    "before_merge.py",
    "check_doc_drift.py",
    "close_session.py",
    "epic_docs.py",
    "epic_ledger.py",
    "epic_session.py",
    "epic_state.py",
    "epic_watch.py",
    "finish_task.py",
    "issue_links.py",
    "led_phase.py",
    "plan_review.py",
    "review_ledger.py",
    "run_phase.py",
    "run_reviewers.py",
    "sweep_sessions.py",
    "verify.py",
    "what_next.py",
)


def _settings() -> dict:
    """As a project receives them."""
    import sync_project  # type: ignore[import-not-found]

    return sync_project.settings_original(HARNESS_INSTALL)


def _allow() -> list[str]:
    return _settings()["permissions"]["allow"]


def _allows(rule: str, command: str) -> bool:
    """Whether the allow rule ``rule`` lets ``command`` run, as Claude Code does: ``Bash(`` and ``)`` stripped, a trailing
    ``:*`` as ``*`` when the rule holds no other ``*``, else as plain text; then a shell-style match of the whole
    command."""
    if not (rule.startswith("Bash(") and rule.endswith(")")):
        return False
    pattern = rule[len("Bash(") : -1]
    start = pattern.removesuffix(":*")
    if start != pattern and "*" not in start:
        pattern = start + "*"
    return fnmatch.fnmatchcase(command, pattern)


def test_the_matcher_matches_a_prefix_rule() -> None:
    rule = "Bash(SPHarness/sph SPHarness/scripts/what_next.py:*)"
    assert _allows(rule, "SPHarness/sph SPHarness/scripts/what_next.py --text")
    assert not _allows(rule, f"SPHarness/sph {TRACES} --json")
    anywhere = "Bash(SPHarness/sph **/SPHarness/scripts/what_next.py{})"
    command = "SPHarness/sph /x/SPHarness/scripts/what_next.py --text"
    assert not _allows(anywhere.format(":*"), command)
    assert _allows(anywhere.format(" *"), command)


@pytest.mark.parametrize("script", ["adopt.py", "sync_project.py", "check_project.py"])
def test_no_rule_allows_the_installation_by_itself(script: str) -> None:
    """With one for the sync, an agent could change the original, run it, and widen its own rights unasked."""
    commands = [
        f"{start} {place}SPHarness/scripts/{script}{option}"
        for start in ("SPHarness/sph", "/x/SPHarness/sph", "python", "python3")
        for place, option in (("", ""), ("/x/", " --check"))
    ]
    assert [rule for rule in _allow() for command in commands if _allows(rule, command)] == []


@pytest.mark.parametrize("script", SCRIPTS)
def test_settings_allow_the_script_from_the_root(script: str) -> None:
    assert (HARNESS_SCRIPTS / script).is_file()
    assert f"Bash(SPHarness/sph SPHarness/scripts/{script}:*)" in _allow()


def test_settings_allow_every_script_a_rendered_agent_runs() -> None:
    """From the root, and the slash commands too. A command that names a script by its whole path has no right."""
    called = {
        script
        for text in {**agent_prompts(), **commands()}.values()
        for script in re.findall(r"(?<!/)\bSPHarness/sph SPHarness/scripts/(\w+\.py)", text)
    }
    assert {"review_ledger.py", "setup_task.py", "update_harness.py", "what_next.py"} <= called
    allow = _allow()
    typed = [f"SPHarness/sph SPHarness/scripts/{script} --flag" for script in sorted(called)]
    assert [command for command in typed if not any(_allows(rule, command) for rule in allow)] == []


def test_a_right_allows_its_script_alone() -> None:
    """A ``*`` before the end of a right would let any script run that is given before an allowed one, those that have no
    right on purpose included."""
    rules = [rule for rule in _allow() if "SPHarness" in rule]
    assert len(rules) > len(SCRIPTS)
    assert [rule for rule in rules if "*" in rule.removesuffix(":*)")] == []
    allowed = {script for rule in rules for script in re.findall(r"\w+\.py", rule)}
    others = [
        f"SPHarness/sph{before} {place}SPHarness/scripts/{script}"
        for script in sorted(allowed)
        for place in ("", "/", "/x/")
        for before in (" evil.py", " SPHarness/scripts/sync_project.py")
    ]
    for command in ("SPHarness/sph", "SPHarness/sph evil.py", *others):
        assert [rule for rule in _allow() if _allows(rule, command)] == [], command


@pytest.mark.parametrize(
    "command",
    [
        "python -m SPHarness.scripts.setup_task 42",
        "python -c 'import SPHarness.scripts.review_ledger'",
        "python -c 'import sys; sys.path.insert(0, \"SPHarness/scripts\"); import review_ledger'",
    ],
)
def test_no_rule_allows_a_module_of_the_harness(command: str) -> None:
    """An agent runs the harness by its scripts only."""
    assert [rule for rule in _allow() if _allows(rule, command)] == []
    assert [
        rule
        for rule in _allow()
        if "SPHarness.scripts" in rule
        or rule.startswith(("Bash(python -", "Bash(python:", "Bash(SPHarness/sph -", "Bash(SPHarness/sph:"))
    ] == []


def test_no_rule_allows_the_command_that_closes_a_finished_session(tmp_path: Path) -> None:
    """It names the script by its whole path, which no right may: auto mode judges it, another mode asks. Nor ``claude
    rm``, which closes any session, and takes an option that drops work. The sessions can be listed, and nothing else of ``claude`` runs without asking."""
    for command in ("claude agents", "claude agents --json", "claude agents --json --all"):
        assert [rule for rule in _allow() if _allows(rule, command)], command
    for command in (
        "claude rm abcd1234",
        "claude --bg x",
        "claude -p x",
        "claude agents --dangerously-skip-permissions",
    ):
        assert [rule for rule in _allow() if _allows(rule, command)] == [], command
    from types import SimpleNamespace

    import finish_task  # type: ignore[import-not-found]

    script = tmp_path / "SPHarness" / "scripts" / "close_session.py"
    script.parent.mkdir(parents=True)
    script.touch()
    (tmp_path / "SPHarness" / "sph").touch()
    worktree = tmp_path.with_name(f"{tmp_path.name}-worktrees") / "SMP_42"
    task = SimpleNamespace(main_dir=tmp_path, work_dir=worktree, issue=42)
    close = finish_task._close_command(task, "abcd1234")
    assert close is not None and "close_session.py" in close
    assert [rule for rule in _allow() if _allows(rule, close)] == [], close


def test_settings_allow_git_show() -> None:
    """A planner reads its parent task's story from ``main`` with ``git show``."""
    assert "Bash(git show:*)" in _allow()


def test_settings_allow_the_harness_setup_in_its_python3_form() -> None:
    """The missing-environment message names ``python3 SPHarness/scripts/harness_env.py --setup``."""
    rules = [rule for rule in _allow() if "harness_env.py" in rule]
    assert rules == ["Bash(python3 SPHarness/scripts/harness_env.py:*)"]


MISSING = (
    "the harness's environment is missing: $CLAUDE_PROJECT_DIR/.sph/venv/bin/python"
    " — run: python3 SPHarness/scripts/harness_env.py --setup"
)
EMPTY = (
    "SPHarness/ is empty or incomplete: $CLAUDE_PROJECT_DIR/SPHarness/scripts/session_guard.py is missing"
    " — run: git submodule update --init SPHarness; when git says that the directory is not empty, move out what you want"
    " to keep, then run: rm -rf SPHarness && git submodule update --init SPHarness"  # wording: a message of the hooks
)
OLDER = (
    "$CLAUDE_PROJECT_DIR/SPHarness/sph is missing: the settings are newer than the files of SPHarness/"
    " — run: git submodule update --init SPHarness"  # wording: a message of the hooks
)
GUARD = (
    '[ -d "$CLAUDE_PROJECT_DIR" ] || exit 0; '
    '[ -f "$CLAUDE_PROJECT_DIR/SPHarness/scripts/session_guard.py" ] || { '
    f'echo "{EMPTY}" >&2; exit 1; }}; '
    f'[ -f "$CLAUDE_PROJECT_DIR/SPHarness/sph" ] || {{ echo "{OLDER}" >&2; exit 1; }}; '
    'exec sh "$CLAUDE_PROJECT_DIR/SPHarness/sph" '
    '"$CLAUDE_PROJECT_DIR/SPHarness/scripts/session_guard.py"'  # wording: the command of the hooks, which the agents hold too
)


def test_the_archive_guard_is_declared() -> None:
    """One group with one command, the same for the three events; ``PreToolUse`` on
    ``Bash`` only."""
    assert (HARNESS_SCRIPTS / "session_guard.py").is_file()
    hooks = _settings()["hooks"]
    assert set(hooks) == {"SessionStart", "PreToolUse", "Stop"}
    for event, groups in hooks.items():
        [group] = groups
        assert group.get("matcher") == ("Bash" if event == "PreToolUse" else None), event
        assert group["hooks"] == [{"type": "command", "command": GUARD, "timeout": 10}], event


# The check of the project's traces runs without a prompt, in these forms only.
TRACES_RULES = [f"Bash(SPHarness/sph {TRACES})", f"Bash(SPHarness/sph {TRACES} --json)"]


def test_the_traces_check_is_allowed_exactly() -> None:
    assert (HARNESS_SCRIPTS / Path(TRACES).name).is_file()
    assert [rule for rule in _allow() if TRACES in rule] == TRACES_RULES


def _hook_commands() -> list[str]:
    return [hook["command"] for groups in _settings()["hooks"].values() for group in groups for hook in group["hooks"]]


def with_launcher(project: Path) -> Path:
    """``project``, which holds the launcher of the harness."""
    (project / "SPHarness").mkdir(parents=True, exist_ok=True)
    shutil.copy(HARNESS_DIR / "sph", project / "SPHarness")
    return project


# What a guard does, its refusal included: it needs a package of the harness, and reads what Claude Code says to a hook.
REFUSES = "import sys, yaml\nsys.stderr.write(' '.join([sys.stdin.read(), *sys.argv[1:]]))\nsys.exit(2)\n"


def run_hook(project: Path, command: str, **given: str) -> tuple[int, str, str]:
    """A hook as Claude Code runs it, in the environment of the test: its exit code, its output and its errors."""
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project), **given}
    result = subprocess.run(["sh", "-c", command], env=env, input="said", capture_output=True, text=True, check=False)
    return result.returncode, result.stdout, result.stderr


def test_a_hook_runs_the_guard_in_a_hostile_project(tmp_path: Path, hostile_project: Path) -> None:
    """Its exit 2, which blocks the command, is the hook's."""
    project = with_launcher(tmp_path / "a project")
    write_step(project, "SPHarness/scripts/session_guard.py", REFUSES)
    write_harness_python(project)
    for command in _hook_commands():
        assert run_hook(project, command) == (2, "", "said")


def test_a_hook_without_the_launcher_says_it_and_blocks_nothing(tmp_path: Path) -> None:
    """After a ``git pull`` that did not update the submodule, the settings are ahead of the files."""
    write_step(tmp_path, "SPHarness/scripts/session_guard.py", "")
    write_harness_python(tmp_path)
    for command in _hook_commands():
        said = OLDER.replace("$CLAUDE_PROJECT_DIR", str(tmp_path))
        assert run_hook(tmp_path, command) == (1, "", said + "\n")


@pytest.mark.parametrize("built", [True, False], ids=["built", "missing"])
def test_each_hook_runs_the_guard_on_the_harness_environment_or_says_it_is_missing(tmp_path: Path, built: bool) -> None:
    """The guard on ``.sph/venv``'s interpreter, no ``venv`` needed; without it, the message of the launcher on
    stderr and its exit 127, a non-blocking hook error."""
    project = tmp_path / "project"
    (project / "venv" / "bin").mkdir(parents=True)  # the project's venv is never run
    (project / "venv" / "bin" / "python").write_text("#!/bin/sh\necho venv >&2\nexit 7\n")
    (project / "venv" / "bin" / "python").chmod(0o755)
    write_step(with_launcher(project), "SPHarness/scripts/session_guard.py", "")
    log = tmp_path / "calls"
    if built:
        write_harness_python(project, f'#!/bin/sh\necho "$@" >> "{log}"\nexit 0\n')
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}
    commands = _hook_commands()
    assert len(commands) == 3
    for command in commands:
        result = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, check=False)
        if built:
            assert (result.returncode, result.stderr) == (0, "")
        else:
            assert result.returncode == 127
            assert result.stderr == MISSING.replace("$CLAUDE_PROJECT_DIR", str(project)) + "\n"
    calls = log.read_text().splitlines() if built else []
    assert calls == ([f"-E -s {project / 'SPHarness' / 'scripts' / 'session_guard.py'}"] * 3 if built else [])


@pytest.mark.parametrize("built", [True, False], ids=["built", "missing"])
def test_a_hook_without_the_harness_says_it_and_blocks_nothing(tmp_path: Path, built: bool) -> None:
    """``SPHarness/`` is empty, as a clone or a worktree leaves a submodule. Python, given a file that is not there,
    exits 2, which blocks the command, the one that fills the directory included. After a merge that made it a
    submodule, what git does not track is still there: the message says that case too."""
    project = tmp_path / "project"
    (project / "SPHarness").mkdir(parents=True)
    if built:
        write_harness_python(project)
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(project)}
    for command in _hook_commands():
        result = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, check=False)
        assert (result.returncode, result.stdout) == (1, "")
        assert result.stderr == EMPTY.replace("$CLAUDE_PROJECT_DIR", str(project)) + "\n"


def test_a_hook_in_a_removed_project_says_nothing(tmp_path: Path) -> None:
    """After the finish removed the worktree, its session's hooks have nothing to guard and
    no environment to ask for."""
    env = {"PATH": os.environ["PATH"], "CLAUDE_PROJECT_DIR": str(tmp_path / "removed")}
    for command in _hook_commands():
        result = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, check=False)
        assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_a_command_may_run_as_long_as_the_release_agent_waits_for_its_real_run() -> None:
    """Claude Code stops a command at its ceiling, whatever limit the agent gives it: the original raises it to at
    least the limit the release agent gives its real run, whose release step may run long."""
    release = (agents_dir() / "sph-release.md").read_text(encoding="utf-8")
    [limit] = re.findall(r"\b(\d+) ms\b", release)
    assert int(_settings()["env"]["BASH_MAX_TIMEOUT_MS"]) >= int(limit)


@pytest.mark.parametrize("stem", ["sph-implement-task", "sph-implement-setup-task"])
def test_a_command_may_run_as_long_as_the_pre_commit_run_may_wait(stem: str) -> None:
    """The pre-commit run may first wait for another heavy run of the machine: the implement agents give it a time
    limit; Claude Code's ceiling for a command is at least that limit, and the run gives up waiting before it, so that
    it says why it stopped."""
    import verify_lock  # type: ignore[import-not-found]

    prompt = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    # The paragraph right under the block of the pre-commit run.
    [_, after] = prompt.split("SPHarness/sph SPHarness/scripts/verify.py --commit\n```\n")
    [limit] = re.findall(r"\b(\d+) ms\b", after.strip().split("\n\n")[0])
    assert int(_settings()["env"]["BASH_MAX_TIMEOUT_MS"]) >= int(limit)
    assert int(limit) > verify_lock.WAIT_LIMIT * 1000
