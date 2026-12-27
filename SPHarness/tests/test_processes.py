"""``SPHarness/scripts/processes.py``: the one function that starts a command, and the guard that git is started by it."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from collections.abc import Iterable, Iterator
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS, harness_relative


@pytest.fixture
def processes() -> Any:
    import processes  # type: ignore[import-not-found]

    return processes


def _python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


SLEEP = _python("import time; time.sleep(30)")


def test_a_byte_that_is_not_utf_8_is_replaced(processes: Any) -> None:
    code = r"import sys; sys.stdout.buffer.write(b'caf\xe9'); sys.stderr.buffer.write(b'\xff!')"
    result = processes.run(_python(code))
    assert (result.stdout, result.stderr) == ("caf\ufffd", "\ufffd!")


def test_a_failure_is_raised_unless_the_caller_reads_the_code(processes: Any) -> None:
    command = _python("import sys; sys.exit('no')")
    assert processes.run(command, check=False).returncode == 1
    with pytest.raises(subprocess.CalledProcessError) as raised:
        processes.run(command)
    assert (raised.value.returncode, raised.value.stderr) == (1, "no\n")


def test_the_input_is_given_and_the_environment_is_added_to(processes: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SAMPLE_KEPT", "kept")
    code = "import os, sys; print(sys.stdin.read(), os.environ['SAMPLE_KEPT'], os.environ['SAMPLE_GIVEN'])"
    result = processes.run(_python(code), input="é", env={"SAMPLE_GIVEN": "given", "PYTHONUTF8": "1"})
    assert result.stdout == "é kept given\n"
    assert "SAMPLE_GIVEN" not in os.environ


@pytest.mark.parametrize(
    ("given", "around", "holds"), [(0.2, None, 0.2), (None, 0.2, 0.2), (0.2, 20, 0.2), (20, 0.2, 0.2)]
)
def test_the_smaller_time_limit_holds(processes: Any, given: float | None, around: float | None, holds: float) -> None:
    with pytest.raises(subprocess.TimeoutExpired) as raised:
        if around is None:
            processes.run(SLEEP, timeout=given)
        else:
            with processes.time_limit(around):
                processes.run(SLEEP, timeout=given)
    assert raised.value.timeout == holds


# --------------------------------------------------------------------------- #
# Git is started by the shared launcher
# --------------------------------------------------------------------------- #

LAUNCHER = "git is started through processes.run: call utils.run_git, utils.git_in or change_set.run"
LISTING = "git worktree list is read by project_settings.py alone: call project_settings.listed_worktrees"
# What a command that starts with "git" may be given to: the shared functions, and what makes a text of it.
SHARED = {"processes", "utils", "change_set"}
TAKERS = {*(f"{module}.run" for module in SHARED), "shlex.join"}
SHELLS = {*(f"subprocess.{name}" for name in ("run", "Popen", "call", "check_call", "check_output", "getoutput"))}
SHELLS |= {"os.system", "os.popen"}


def _literals(nodes: list[ast.expr]) -> list[Any]:
    """The literal words of ``nodes``; ``None`` for each that is not one."""
    return [node.value if isinstance(node, ast.Constant) else None for node in nodes]


def _offences(text: str, *, takers: Iterable[str] = (), lists_worktrees: bool = False) -> Iterator[str]:
    """What the script ``text`` does by itself, the shared function named: a command that starts with "git" given to
    anything else than a shared function, whatever carries it from there; and the list of the worktrees, but for the
    script that reads it (``lists_worktrees``). ``takers``: the script's own names of a shared function."""
    nodes = list(ast.walk(ast.parse(text)))
    allowed = {*TAKERS, *takers}
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and node.module in SHARED:
            allowed |= {alias.asname or alias.name for alias in node.names if alias.name == "run"}
    given = set()
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        arguments = [*node.args, *(keyword.value for keyword in node.keywords)]
        called = ast.unparse(node.func)
        if called in allowed:
            given |= {id(argument) for argument in arguments}
        shell = [word for word in _literals(arguments) if isinstance(word, str)]
        if called in SHELLS and any(word.split()[:1] == ["git"] for word in shell):
            yield f"{node.lineno}: {LAUNCHER}"
    for node in nodes:
        if isinstance(node, ast.List | ast.Tuple):
            words = _literals(node.elts)
            if words[:1] == ["git"] and id(node) not in given:
                yield f"{node.lineno}: {LAUNCHER}"
        else:
            words = _literals(node.args) if isinstance(node, ast.Call) else []
        if not lists_worktrees and ("worktree", "list") in zip(words, words[1:], strict=False):
            yield f"{node.lineno}: {LISTING}"


def test_git_is_started_by_the_shared_launcher() -> None:
    found = [
        f"{harness_relative(path)}:{offence}"
        for path in sorted(HARNESS_SCRIPTS.rglob("*.py"))
        for offence in _offences(
            path.read_text(encoding="utf-8"),
            # Its own run is the shared one that gives an exit code.
            takers=["run"] if path.name == "change_set.py" else [],
            lists_worktrees=path.name == "project_settings.py",
        )
    ]
    assert found == []


@pytest.mark.parametrize(
    ("code", "said"),
    [
        ('subprocess.run(["git", "status"], check=False)', [LAUNCHER]),
        ('subprocess.Popen(args=["git", *more])', [LAUNCHER]),
        ('subprocess.check_output("git status", shell=True)', [LAUNCHER]),
        ('command = ["git"] + more\nsubprocess.run(command)', [LAUNCHER]),
        ('command: list[str] = ["git", "status"]\nsubprocess.run(command)', [LAUNCHER]),
        ('subprocess.run(["git", "status"] if there else ["true"])', [LAUNCHER]),
        ('subprocess.run([*["git", "status"], *more])', [LAUNCHER]),
        ('def run(cmd):\n    return subprocess.run(cmd)\nrun(["git", "status"])', [LAUNCHER]),
        ('from subprocess import run\nrun(["git"])', [LAUNCHER]),
        ('git_in(where, "worktree", "list")', [LISTING]),
        ('run_git(["-C", where, "worktree", "list", "--porcelain"])', [LISTING]),
        ('from utils import run\nrun(["git", "status"])\nchange_set.run(["git", *args], cwd=where)', []),
        ('subprocess.run(["gh", "git"])\nshlex.join(["git", "diff"])', []),
    ],
)
def test_what_the_guard_sees(code: str, said: list[str]) -> None:
    found = list(_offences(code))
    assert len(found) == len(said) and all(text in line for text, line in zip(said, found, strict=True))
