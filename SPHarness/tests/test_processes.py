"""``SPHarness/scripts/processes.py``: the one function that starts a command, and the guard that git is started by it."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from collections.abc import Iterator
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
STARTERS = {"run", "Popen", "call", "check_call", "check_output"}


def _words(node: ast.AST) -> list[Any]:
    """The words of a command written as a list, a sum of lists or a line of shell; ``None`` for what is not a literal."""
    if isinstance(node, ast.List | ast.Tuple):
        return [item.value if isinstance(item, ast.Constant) else None for item in node.elts]
    if isinstance(node, ast.BinOp):
        return [*_words(node.left), *_words(node.right)]
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [*node.value.split()]
    return []


def _starts_a_process(node: ast.AST) -> bool:
    """``subprocess.run`` and the like, or one of them imported by its name: ``run`` alone is the shared one."""
    if not isinstance(node, ast.Call) or not (node.args or node.keywords):
        return False
    func = node.func
    if isinstance(func, ast.Attribute):
        return isinstance(func.value, ast.Name) and func.value.id == "subprocess" and func.attr in STARTERS
    return isinstance(func, ast.Name) and func.id in STARTERS - {"run"}


def _offences(text: str, *, lists_worktrees: bool = False) -> Iterator[str]:
    """What the script ``text`` does by itself, the shared function named; ``lists_worktrees``: it may read the list."""
    nodes = list(ast.walk(ast.parse(text)))
    commands: dict[str, list[list[Any]]] = {}
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    commands.setdefault(target.id, []).append(_words(node.value))
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess" and STARTERS & {a.name for a in node.names}:
            yield f"{node.lineno}: a function of subprocess imported by its name — {LAUNCHER}"
    for node in nodes:
        if isinstance(node, ast.Call) and _starts_a_process(node):
            given = node.args[0] if node.args else next((k.value for k in node.keywords if k.arg == "args"), None)
            if isinstance(given, ast.Name):
                started = commands.get(given.id, [])
            else:
                started = [] if given is None else [_words(given)]
            if any(words[:1] == ["git"] for words in started):
                yield f"{node.lineno}: {LAUNCHER}"
        if lists_worktrees:
            continue
        if isinstance(node, ast.Call):
            words = [item.value if isinstance(item, ast.Constant) else None for item in node.args]
        else:
            words = _words(node) if isinstance(node, ast.List | ast.Tuple) else []
        if ("worktree", "list") in zip(words, words[1:], strict=False):
            yield f"{node.lineno}: {LISTING}"


def test_git_is_started_by_the_shared_launcher() -> None:
    found = [
        f"{harness_relative(path)}:{offence}"
        for path in sorted(HARNESS_SCRIPTS.rglob("*.py"))
        for offence in _offences(
            path.read_text(encoding="utf-8"), lists_worktrees=path == HARNESS_SCRIPTS / "project_settings.py"
        )
    ]
    assert found == []


@pytest.mark.parametrize(
    ("code", "said"),
    [
        ('subprocess.run(["git", "status"], check=False)', [LAUNCHER]),
        ('subprocess.Popen(args=["git", *more])', [LAUNCHER]),
        ('command = ["git"] + more\nsubprocess.run(command)', [LAUNCHER]),
        ('subprocess.check_output("git status", shell=True)', [LAUNCHER]),
        ('from subprocess import run\nrun(["git"])', [LAUNCHER]),
        ('git_in(where, "worktree", "list")', [LISTING]),
        ('run_git(["-C", where, "worktree", "list", "--porcelain"])', [LISTING]),
        ('subprocess.run(["gh", "git"])\nrun(["git", "worktree", "add"])', []),
    ],
)
def test_what_the_guard_sees(code: str, said: list[str]) -> None:
    found = list(_offences(code))
    assert len(found) == len(said) and all(text in line for text, line in zip(said, found, strict=True))
