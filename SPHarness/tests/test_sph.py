"""``SPHarness/sph``, the launcher: a script of the harness runs on the harness's own Python, whatever the project or the
machine has.

Each test runs the real shell file, in a tree of its own.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._checkout import AGENT, make_checkout, python3_first
from SPHarness.tests._paths import HARNESS_DIR, HARNESS_SCRIPTS
from SPHarness.tests.conftest import harness_missing, harness_python, write_harness_python, write_step

pytestmark = pytest.mark.on_machine

ECHOES = """\
import json, os, sys
print(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd(), "theirs": os.environ["PYTHONPATH"],
                  "flags": [sys.flags.ignore_environment, sys.flags.no_user_site]}))
sys.exit(7)
"""


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A tree that holds the launcher, and no environment."""
    harness = tmp_path / "a project" / "SPHarness"
    (harness / "scripts").mkdir(parents=True)
    shutil.copy(HARNESS_DIR / "sph", harness)
    return harness.parent.resolve()


def _run(tree: Path, *arguments: str, **given: Any) -> subprocess.CompletedProcess[str]:
    command = [str(tree / "SPHarness" / "sph"), *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=False, **given)


def _with_the_scripts(tree: Path) -> None:
    write_harness_python(tree)
    shutil.rmtree(tree / "SPHarness" / "scripts")
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(HARNESS_SCRIPTS, tree / "SPHarness" / "scripts", ignore=ignore)


@pytest.mark.parametrize("script", ["check_doc_drift.py", "render_agents.py"])
def test_a_hostile_project_does_not_reach_the_harness(tree: Path, hostile_project: Path, script: str) -> None:
    """From another directory than the root. The same script on the same interpreter, not isolated, stops."""
    _with_the_scripts(tree)
    path = str(tree / "SPHarness" / "scripts" / script)
    result = _run(tree, path, "--help", cwd=hostile_project)
    assert result.returncode == 0 and result.stdout.startswith("usage:"), result.stderr
    python = str(tree / ".sph" / "venv" / "bin" / "python")
    stopped = subprocess.run([python, path, "--help"], capture_output=True, text=True, check=False)
    assert "of the project was read" in stopped.stderr


def test_it_starts_with_no_python_on_the_machine(tree: Path, tmp_path: Path) -> None:
    """It uses no other program either."""
    _with_the_scripts(tree)
    (tmp_path / "nothing").mkdir()
    path = str(tree / "SPHarness" / "scripts" / "check_doc_drift.py")
    result = _run(tree, path, "--help", env={**os.environ, "PATH": str(tmp_path / "nothing")})
    assert result.returncode == 0 and result.stdout.startswith("usage:"), result.stderr


def test_it_hands_everything_on(tree: Path, tmp_path: Path, hostile_project: Path) -> None:
    """The arguments, the standard input, the directory, the environment and the exit code, for a script of any place;
    its tree is found through a link, and by a path that a ``CDPATH`` would lead elsewhere."""
    import json

    write_harness_python(tree)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "echoes.py").write_text(ECHOES, encoding="utf-8")
    (elsewhere / "SPHarness").symlink_to(tree / "SPHarness", target_is_directory=True)
    (hostile_project / "SPHarness").mkdir()
    for start in (["SPHarness/sph"], ["sh", "SPHarness/sph"]):
        result = subprocess.run(
            [*start, "echoes.py", "two words", "--an-option", ""],
            cwd=elsewhere,
            input="a line\n",
            env={**os.environ, "CDPATH": str(hostile_project)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert (result.returncode, result.stderr) == (7, "")
        assert json.loads(result.stdout) == {
            "argv": ["two words", "--an-option", ""],
            "stdin": "a line\n",
            "cwd": str(elsewhere.resolve()),
            "theirs": os.environ["PYTHONPATH"],
            "flags": [1, 1],
        }


def test_it_needs_a_script(tree: Path) -> None:
    result = _run(tree)
    assert (result.returncode, result.stdout) == (2, "") and result.stderr.startswith("usage: ")


def test_a_link_to_the_file_itself_is_refused(tree: Path, tmp_path: Path) -> None:
    """The environment is there: the line says what is wrong, not that it is missing."""
    write_harness_python(tree)
    link = tmp_path / "sph"
    link.symlink_to(tree / "SPHarness" / "sph")
    result = subprocess.run([str(link), "x.py"], capture_output=True, text=True, check=False)
    assert (result.returncode, result.stdout) == (127, "")
    [line] = result.stderr.splitlines()
    assert line.startswith(f"{link} is a link") and "SPHarness/sph" in line


@pytest.mark.parametrize("gone", [False, True], ids=["never built", "its base Python is gone"])
def test_a_missing_environment_is_said(tree: Path, hostile_project: Path, gone: bool) -> None:
    """By the line of the harness, and a code of its own: a hook that exited with 2 would block the user's command."""
    if gone:
        (tree / ".sph" / "venv" / "bin").mkdir(parents=True)
        (tree / ".sph" / "venv" / "bin" / "python").symlink_to(tree / "gone")
    result = _run(tree, str(tree / "SPHarness" / "scripts" / "context.py"))
    assert (result.returncode, result.stdout, result.stderr) == (127, "", harness_missing(tree) + "\n")


def _setup(tree: Path, tmp_path: Path, build: str) -> dict[str, str]:
    """A ``setup_task.py`` in ``tree``, and the environment where the only ``python3`` does ``build``."""
    script = "import sys\nprint('set up', sys.argv[1:], sys.stdin.read())\n"
    (tree / "SPHarness" / "scripts" / "setup_task.py").write_text(script, encoding="utf-8")
    write_step(tmp_path, "bin/python3", f'#!/bin/sh\necho "build: $*"\ncat\n{build}\n')
    return {**os.environ, "PATH": f"{tmp_path / 'bin'}{os.pathsep}/bin{os.pathsep}/usr/bin"}


def test_the_setup_builds_it_first(tree: Path, tmp_path: Path) -> None:
    """What the build says is on stderr: the script prints its JSON. The standard input stays the script's."""
    python = tree / ".sph" / "venv" / "bin" / "python"
    env = _setup(tree, tmp_path, f"mkdir -p '{python.parent}' && ln -s '{harness_python()}' '{python}'")
    path = str(tree / "SPHarness" / "scripts" / "setup_task.py")
    builder = tree / "SPHarness" / "scripts" / "harness_env.py"
    for said in (f"build: -E -s {builder} --setup\n", ""):  # once
        result = _run(tree, path, "--new", env=env, input="a body")
        assert (result.returncode, result.stdout) == (0, "set up ['--new'] a body\n"), result.stderr
        assert result.stderr == said


@pytest.mark.parametrize("why", ["it fails", "it builds nothing", "no python3"])
def test_a_failed_build_starts_nothing(tree: Path, tmp_path: Path, why: str) -> None:
    env = _setup(tree, tmp_path, "echo 'error: pip failed' >&2; exit 9" if why == "it fails" else "")
    if why == "no python3":
        env["PATH"] = str(tree)
    result = _run(tree, str(tree / "SPHarness" / "scripts" / "setup_task.py"), env=env)
    assert (result.returncode, result.stdout) == (1, "")
    last = "error: pip failed" if why == "it fails" else harness_missing(tree)
    assert result.stderr.splitlines()[-1] == last


REFUSES = "python3: this version is not installed"


@pytest.mark.parametrize("python3", [True, False], ids=["a python3", "no python3 that starts"])
@pytest.mark.parametrize("environment", ["whole", "missing", "its base Python is gone"])
def test_setup_finds_a_python(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, environment: str, python3: bool) -> None:
    """The one of the environment when it starts, else the machine's, which then builds the environment; with neither, the
    line that says what to install. From another directory, which receives nothing."""
    checkout = make_checkout(tmp_path / "sample", monkeypatch)
    if environment == "whole":
        checkout.environment()
    else:
        checkout.no_environment()
    if environment == "its base Python is gone":
        write_step(checkout.root, ".sph/venv/bin/python", "#!/nowhere/python3\n")
    log, elsewhere = tmp_path / "started", tmp_path / "elsewhere"
    elsewhere.mkdir()
    # One that only says why it does not start: that of macOS without its tools, or the shim of a version that is not there.
    body = f'echo "$*" >>"{log}"; exec "{harness_python()}" "$@"' if python3 else f"echo '{REFUSES}' >&2; exit 127"
    result = checkout.run(cwd=elsewhere, env=python3_first(tmp_path, body))

    assert list(elsewhere.iterdir()) == []
    if environment != "whole" and not python3:
        assert (result.returncode, result.stdout) == (2, "")
        [why, line] = result.stderr.splitlines()
        assert why == REFUSES
        assert line.startswith("failed: the harness's environment — ")
        assert "python3, 3.9 or newer" in line and "SPHarness/sph setup" in line
        return
    assert result.returncode == 0 and result.stdout.splitlines()[-1] == "nothing is missing", result.stderr
    assert (checkout.root / AGENT).read_text(encoding="utf-8") == "first"
    script = checkout.root / "SPHarness" / "scripts" / "setup_checkout.py"
    started = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    assert (f"-E -s {script}" in started) is (environment != "whole")
