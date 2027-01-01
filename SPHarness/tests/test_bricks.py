"""``bricks.py``: where the project's bricks are, and how the harness starts one."""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample
from SPHarness.tests.conftest import write_brick, write_harness_python, write_step


@pytest.fixture
def bricks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The module, as if it were in the checkout ``<tmp>/main``."""
    import bricks  # type: ignore[import-not-found]

    main = tmp_path / "main"
    main.mkdir()
    write_harness_python(main)
    monkeypatch.setattr(bricks.harness_env, "TREE", main)
    for name in ("VIRTUAL_ENV", "PYTHONPATH", bricks.BASE, bricks.CHANGED_FILES):
        monkeypatch.delenv(name, raising=False)
    return bricks


@pytest.fixture
def main(bricks: Any) -> Path:
    return bricks.harness_env.TREE


# --------------------------------------------------------------------------- #
# Where they are
# --------------------------------------------------------------------------- #


def test_a_brick_is_found_at_its_fixed_place(bricks: Any, main: Path) -> None:
    assert bricks.find(main, bricks.RELEASE) is None
    write_brick(main, "release.sh", "exit 0")
    assert bricks.find(main, bricks.RELEASE) == main / "scripts" / "project" / "release.sh"


def test_a_dangling_link_is_found_and_fails(bricks: Any, main: Path) -> None:
    """It is no "nothing to do": the project meant to have one."""
    brick = bricks.path(main, bricks.AFTER_MERGE)
    brick.parent.mkdir(parents=True)
    brick.symlink_to(main / "nowhere")
    assert bricks.find(main, bricks.AFTER_MERGE) == brick
    assert bricks.run(brick, tree=main, capture=True).returncode not in (0, 2)


_BRICKS = "scripts/project"
_BRICKS_RE = re.compile(rf"{_BRICKS}(?!\w)")


def _brick_paths(path: Path) -> list[str]:
    """The code of a harness's script that writes the bricks' directory: its strings, the docstrings apart; a shell
    script's lines, the comments apart."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".sh":
        return [line for line in text.splitlines() if _BRICKS_RE.search(line) and not line.lstrip().startswith("#")]
    tree = ast.parse(text)
    prose = {
        id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and _BRICKS_RE.search(node.value)
        and id(node) not in prose
    ]


def test_the_bricks_place_has_two_homes() -> None:
    """``bricks.py``, which the Python scripts ask, and the shell script, which cannot."""
    homes = {
        path.relative_to(HARNESS_SCRIPTS).as_posix(): _brick_paths(path)
        for path in sorted(HARNESS_SCRIPTS.rglob("*"))
        if path.suffix in (".py", ".sh") and _brick_paths(path)
    }
    assert homes == {
        "bricks.py": [_BRICKS],
        "worktree-setup.sh": ['BRICK="${MAIN_DIR}/scripts/project/worktree.sh"'],
    }


# --------------------------------------------------------------------------- #
# How one starts
# --------------------------------------------------------------------------- #


def test_a_brick_runs_with_bash_from_the_root_of_its_tree(bricks: Any, main: Path) -> None:
    """No executable bit, no first line; the arguments as they are."""
    brick = write_brick(main, "verify.sh", 'echo "$PWD|$#|$1|$2"; echo "why" >&2; exit 7')
    assert not os.access(brick, os.X_OK)
    result = bricks.run(brick, "test", "a b", tree=main, capture=True)
    assert (result.returncode, result.stderr) == (7, "why\n")
    assert result.stdout == f"{main.resolve()}|2|test|a b\n"


def test_its_output_is_shown_as_it_is(bricks: Any, main: Path, capfd: pytest.CaptureFixture[str]) -> None:
    brick = write_brick(main, "verify.sh", "echo out; echo err >&2")
    print("before")
    assert bricks.run(brick, tree=main).returncode == 0
    assert capfd.readouterr() == ("before\nout\n", "err\n")


def test_its_output_goes_to_the_descriptor_it_is_given(
    bricks: Any, main: Path, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """Stdout and stderr in the order they come."""
    brick = write_brick(main, "verify.sh", "echo one; echo two >&2; echo three; exit 1")
    with open(tmp_path / "log", "wb") as output:
        assert bricks.run(brick, tree=main, group=True, output=output.fileno()).returncode == 1
    assert (tmp_path / "log").read_text(encoding="utf-8") == "one\ntwo\nthree\n"
    assert capfd.readouterr() == ("", "")


# --------------------------------------------------------------------------- #
# Its environment
# --------------------------------------------------------------------------- #


def test_the_harness_environment_leaves(bricks: Any, main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    venv = main / ".sph" / "venv"
    monkeypatch.setenv("PATH", os.pathsep.join([str(venv / "bin"), "/usr/bin", "/bin"]))
    monkeypatch.setenv("VIRTUAL_ENV", str(venv))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(main / "SPHarness" / "scripts"), str(venv / "lib")]))
    monkeypatch.setenv(bricks.BASE, "inherited")
    monkeypatch.setenv(bricks.CHANGED_FILES, "/inherited")
    monkeypatch.setenv("OTHER", "kept")
    env = bricks.environment(main)
    assert env["PATH"] == os.pathsep.join(["/usr/bin", "/bin"])
    assert env["OTHER"] == "kept"
    assert {"VIRTUAL_ENV", "PYTHONPATH", bricks.BASE, bricks.CHANGED_FILES}.isdisjoint(env)


def test_a_worktrees_link_is_the_harness_environment(
    bricks: Any, main: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Through the worktree's link or the main checkout's directory, from either tree."""
    worktree = tmp_path / "wt"
    (worktree / ".sph").mkdir(parents=True)
    (worktree / ".sph" / "venv").symlink_to(main / ".sph" / "venv")
    for held in (worktree, main):
        monkeypatch.setenv("PATH", os.pathsep.join([str(held / ".sph" / "venv" / "bin"), "/bin"]))
        monkeypatch.setenv("VIRTUAL_ENV", str(held / ".sph" / "venv"))
        for tree in (worktree, main):
            env = bricks.environment(tree)
            assert env["PATH"] == "/bin" and "VIRTUAL_ENV" not in env


def test_the_projects_own_environment_stays(bricks: Any, main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    venv = main / "venv"
    monkeypatch.setenv("PATH", os.pathsep.join([str(venv / "bin"), "", "/bin"]))
    monkeypatch.setenv("VIRTUAL_ENV", str(venv))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(["src", "SPHarness/scripts", "SPHarnessed"]))
    env = bricks.environment(main)
    assert env["PATH"] == os.pathsep.join([str(venv / "bin"), "", "/bin"])
    assert env["VIRTUAL_ENV"] == str(venv)
    assert env["PYTHONPATH"] == os.pathsep.join(["src", "SPHarnessed"])


def test_the_variables_reach_the_brick_over_the_inherited_ones(
    bricks: Any, main: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(bricks.BASE, "inherited")
    brick = write_brick(main, "verify.sh", 'echo "${SPH_BASE-unset}"')
    assert bricks.run(brick, tree=main, capture=True).stdout == "unset\n"
    given = bricks.run(brick, tree=main, variables={bricks.BASE: "abc"}, capture=True)
    assert given.stdout == "abc\n"


# --------------------------------------------------------------------------- #
# What changed
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("paths", [[], ["a b.py", "docs/é.md", "gone.txt"]])
def test_the_changes_are_handed_for_the_time_of_the_run(bricks: Any, paths: list[str]) -> None:
    with bricks.handed(bricks.change_set.Changes("abc123", paths)) as variables:
        assert set(variables) == {"SPH_BASE", "SPH_CHANGED_FILES"}
        assert variables["SPH_BASE"] == "abc123"
        listing = Path(variables["SPH_CHANGED_FILES"])
        assert listing.read_bytes() == "".join(f"{path}\n" for path in paths).encode("utf-8")
    assert not listing.exists() and not listing.parent.exists()


def test_unknown_changes_hand_nothing(bricks: Any) -> None:
    """No base, or a path that cannot be written on one line: the brick treats everything as changed."""
    for changes in (None, bricks.change_set.Changes("abc", ["a.py", "two\nlines.py"])):
        with bricks.handed(changes) as variables:
            assert variables == {}


# --------------------------------------------------------------------------- #
# A brick runs on the project's environment, whatever started the harness
# --------------------------------------------------------------------------- #

PACKAGE = "sample_only_package"


@pytest.fixture
def project(sample: Sample, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    """The sample with this harness and bricks that import a package of the project's ``python``, which the harness's
    environment does not have; the harness's environment is activated."""
    main = sample.main
    skip = shutil.ignore_patterns("__pycache__")
    shutil.copytree(HARNESS_SCRIPTS, main / "SPHarness" / "scripts", ignore=skip)
    harness = write_harness_python(main)
    site = tmp_path / "site"
    site.mkdir()
    (site / f"{PACKAGE}.py").write_text("", encoding="utf-8")
    python = write_step(tmp_path, "bin/python", f'#!/bin/sh\nPYTHONPATH="{site}" exec "{sys.executable}" "$@"\n')
    write_brick(main, "verify.sh", f'python -c "import {PACKAGE}" && echo "ran $1"')
    (main / ".gitignore").write_text(".sph/venv\n__pycache__/\n", encoding="utf-8")
    sample.git("add", "-A")
    sample.git("commit", "-qm", "the harness and the bricks")
    sample.git("push", "-q")
    monkeypatch.setenv("PATH", os.pathsep.join([str(harness.parent), str(python.parent), os.environ["PATH"]]))
    monkeypatch.setenv("VIRTUAL_ENV", str(harness.parent.parent))
    monkeypatch.setenv("PYTHONPATH", str(main / "SPHarness" / "scripts"))
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)
    return sample


@pytest.mark.many_files("the scripts of the harness, which run the brick")
def test_a_brick_receives_the_projects_environment_as_it_was(
    project: Sample, monkeypatch: pytest.MonkeyPatch, hostile_project: Path
) -> None:
    """The harness stays out of it by the options of its own processes, and takes nothing away from the project's."""
    names = ("PATH", "VIRTUAL_ENV", "PYTHONPATH")
    monkeypatch.setenv("PATH", os.pathsep.join([str(hostile_project / "bin"), "/usr/bin", "/bin"]))
    monkeypatch.setenv("VIRTUAL_ENV", str(hostile_project))
    monkeypatch.setenv("PYTHONPATH", str(hostile_project))
    write_brick(project.main, "verify.sh", "".join(f'echo "{name}=${name}"\n' for name in names))
    shutil.copy(HARNESS_DIR / "sph", project.main / "SPHarness")
    command = ["SPHarness/sph", "SPHarness/scripts/verify.py", "--quick", "tests/a.py"]
    result = subprocess.run(command, cwd=project.main, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    said = (project.main / ".sph" / "verify" / "quick.log").read_text(encoding="utf-8").splitlines()
    assert said[1:] == [f"{name}={os.environ[name]}" for name in names]


@pytest.mark.many_files("the scripts of the harness, which run the brick")
def test_a_brick_uses_a_package_the_harness_does_not_have(project: Sample) -> None:
    harness = [str(project.main / ".sph" / "venv" / "bin" / "python")]
    without = subprocess.run([*harness, "-c", f"import {PACKAGE}"], capture_output=True, check=False)
    assert without.returncode == 1
    result = subprocess.run(
        [*harness, "SPHarness/scripts/verify.py", "--commit"],
        cwd=project.main,
        capture_output=True,
        text=True,
        check=False,
    )
    assert [line for line in result.stderr.splitlines() if "ran " in line] == [
        "[verify] check: passed — ran check",
        "[verify] test-impacted: passed — ran test-impacted",
    ]
    assert result.returncode == 0, result.stdout + result.stderr
