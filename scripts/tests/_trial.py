"""What the tests of ``scripts/try_harness.py`` and of the release step share: a task tree of this repository, the
projects it tries, a fake ``gh``.

No test reaches the network or a real project. Everything is built in the
test's temporary directory:

- :func:`make_tree`: a task tree, a git checkout that holds the command, the
  release step and a copy of this repository's ``SPHarness/``, the harness
  that is tried; a test changes that copy to try another harness. Its
  ``.sph/venv`` runs the interpreter of the tests, which has the harness's
  packages.
- :func:`make_project`: a complete sample project (``SPHarness/tests/_sample.py``)
  with a local origin, the harness as a plain directory or as a submodule.
  Both are built once per run and copied for each test; :func:`change_base`
  gives a project's base other files.
- ``gh`` is a fake first on ``PATH``: it answers the labels of the lanes.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

import pytest

from SPHarness.tests._paths import HARNESS_DIR
from SPHarness.tests._sample import (
    SAMPLE_BRICKS,
    SAMPLE_ENTRY_FILES,
    SAMPLE_SETTINGS,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
    write_files,
)

# isort: split
# After _sample.py, which puts SPHarness/scripts on sys.path: project_settings imports a sibling from there.
from SPHarness.scripts import gate_helpers, project_settings

COMMAND = Path(__file__).resolve().parents[1] / "try_harness.py"
# The release step and its dry run: their bricks, and the script that does their work.
RELEASE_FILES = ("release_trial.py", "project/release.sh", "project/release_dry_run.sh")
LABELS = ["kind:bug", "kind:feature", "target:product", "target:factory"]
# The sample's own prefix is in the harness's tests, whose project checks would find it there: a tried project has one
# that the harness never writes.
SETTINGS = {"project_prefix": "QZT"}
IDENTITY = ("-c", "user.name=Tree Author", "-c", "user.email=tree@example.invalid")

# A verify.sh whose test-all waits, the first time only, until it is stopped: the path of $SAMPLE_WAIT then holds the
# process id of the child it waits for.
WAITING_VERIFY = """\
case "$1" in
    check | test | test-impacted) ;;
    test-all)
        if [ ! -e "$SAMPLE_WAIT" ]; then
            sleep 300 &
            echo "$!" >"$SAMPLE_WAIT.tmp" && mv "$SAMPLE_WAIT.tmp" "$SAMPLE_WAIT"
            wait
        fi
        ;;
    *) exit 2 ;;
esac
"""

# A worktree.sh that waits until it is stopped, unless $SAMPLE_WAIT is there: that path then holds the process id of the
# child it waits for. It is the last step that sets a copy up: the copy is there, and no check has run.
# It says so a little late: a signal that reaches the trial while it starts a step, before it waits for it, leaves that
# step running, and the tests that use this brick are about a step at work.
WAITING_BRICK = {
    "scripts/project/worktree.sh": """\
if [ ! -e "$SAMPLE_WAIT" ]; then
    sleep 300 &
    sleep 0.3
    echo "$!" >"$SAMPLE_WAIT.tmp" && mv "$SAMPLE_WAIT.tmp" "$SAMPLE_WAIT"
    wait
fi
"""
}


@functools.cache
def load_command() -> ModuleType:
    """``scripts/try_harness.py`` imported, for a test of one of its functions."""
    spec = importlib.util.spec_from_file_location("try_harness", COMMAND)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(where: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    """``git <args>`` in ``where``, as a fixed author, in the isolated environment of the process."""
    return subprocess.run(["git", *IDENTITY, *args], cwd=str(where), capture_output=True, text=True, check=check)


def write_python(tree: Path, *, tools: bool = False) -> None:
    """``<tree>/.sph/venv/bin/python``: a wrapper of the tests' interpreter, which has the harness's packages. ``tools``:
    it has ruff and mypy too, which pass; those of the tests may lack them, as in a container."""
    python = tree / ".sph" / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    passing = 'case "$2" in ruff | mypy) exit 0 ;; esac\n' if tools else ""
    python.write_text(f'#!/bin/sh\n{passing}exec "{sys.executable}" "$@"\n', encoding="utf-8")
    python.chmod(0o755)


@dataclass
class Tree:
    """A task tree of this repository: the command, the harness it tries, and how to run it."""

    root: Path

    @property
    def harness(self) -> Path:
        return self.root / "SPHarness"

    @property
    def trial(self) -> Path:
        """The local folder, in the main checkout of the repository."""
        main = project_settings.main_checkout_of(self.root)
        assert main is not None, f"{self.root} is in no repository"
        return main / ".trial"

    @property
    def work(self) -> Path:
        """This tree's directory under ``.trial/work/``."""
        return self.trial / "work" / self.root.name

    @property
    def copies(self) -> Path:
        """Where the trial of this tree makes its throwaway copies, outside the repository."""
        return load_command().copies(self.work)

    @property
    def settings(self) -> Path:
        """The machine's own settings, in the main checkout of the repository: where the list goes."""
        return self.trial.parent / ".sph" / "settings.local.json"

    def list_projects(self, *projects: str | Path) -> None:
        """Write the list: the key ``trial_projects`` of the main checkout's ``.sph/settings.local.json``."""
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        listing = {"trial_projects": [str(each) for each in projects]}
        self.settings.write_text(json.dumps(listing), encoding="utf-8")

    def change(self, relative: str, old: str, new: str) -> None:
        """Change the tried harness: ``old`` becomes ``new`` in ``SPHarness/<relative>``."""
        path = self.harness / relative
        text = path.read_text(encoding="utf-8")
        assert old in text, f"{old!r} is not in {path}"
        path.write_text(text.replace(old, new), encoding="utf-8")

    def start(self, *args: str) -> subprocess.Popen[str]:
        """The trial with ``args``, started."""
        return self.start_command(sys.executable, str(self.root / "scripts" / "try_harness.py"), *args)

    def run(self, *args: str) -> Trial:
        """The trial with ``args``, run to its end."""
        return self.run_command(sys.executable, str(self.root / "scripts" / "try_harness.py"), *args)

    def start_command(self, *command: str) -> subprocess.Popen[str]:
        """``command`` started from the tree, in the test's isolated environment."""
        return subprocess.Popen(
            list(command), cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )

    def run_command(self, *command: str) -> Trial:
        process = self.start_command(*command)
        out, err = process.communicate(timeout=600)
        return Trial(process.returncode, out, err)

    def worktree(self, name: str) -> Tree:
        """Another task tree of the same repository, a worktree beside this one."""
        other = self.root.parent / name
        git(self.root, "worktree", "add", "-q", "--detach", str(other))
        write_python(other)
        return Tree(other)


@dataclass
class Trial:
    """A finished run of the command."""

    code: int
    out: str
    err: str

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()

    def steps(self) -> dict[str, str]:
        """The verdict of each step, by its name, for a run of one project."""
        verdicts: dict[str, str] = {}
        for line in self.lines:
            for verdict in ("ok", "FAIL", "skipped"):
                if line.startswith(f"  {verdict} "):
                    name = line[len(verdict) + 3 :].strip().split(" — ")[0].removesuffix(" (none)")
                    verdicts[name] = verdict
        return verdicts


def wait_for(path: Path, process: subprocess.Popen[str], timeout: float = 300) -> int:
    """The number written in ``path``, once it is there; fails when ``process`` ends first."""
    end = time.monotonic() + timeout
    while not path.exists():
        assert process.poll() is None, process.communicate()
        assert time.monotonic() < end, "the brick never started"
        time.sleep(0.02)
    return int(path.read_text(encoding="utf-8"))


def gone(pid: int, timeout: float = 20) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.02)
    return False


def kill_group(pid: int) -> None:
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except ProcessLookupError:
        pass


# The two tests of a harness made light: its own, and its check of the project.
LIGHT_TEST = "test_light.py"
LIGHT_CHECK = "test_light_project.py"


def _make_light(root: Path) -> None:
    """Leave in the tree ``root`` what a green ``verify.py --full`` asks at the least: one test of the harness and one
    project check, no floor of coverage, and a ``verify.sh`` that passes."""
    tests = root / "SPHarness" / "tests"
    for path in tests.iterdir():
        if path.is_dir():
            shutil.rmtree(path)
        elif path.name.startswith("test_"):
            path.unlink()
    write_files(
        tests,
        {
            LIGHT_TEST: "def test_light():\n    pass\n",
            LIGHT_CHECK: "import pytest\n\npytestmark = pytest.mark.project_check\n\ndef test_check():\n    pass\n",
        },
    )
    settings = root / "SPHarness" / "scripts" / "coverage.ini"
    settings.write_text(re.sub(r"(?m)^floor = .*$", "floor = 0.00", settings.read_text(encoding="utf-8")), "utf-8")
    write_files(root, {"scripts/project/verify.sh": "exit 0\n"})


def make_tree(root: Path, *, light: bool = False) -> Tree:
    """A task tree ``root``: a git repository, one commit, that holds the command, the release step and a copy of this
    repository's ``SPHarness/`` at no published version, whether or not this repository has one; git ignores what a main
    checkout of this repository has of its own. ``light``: its harness is left two tests, for the release step, which
    runs them all, and its environment has the tools of the checks. A copy of the one built once per run, which holds no
    path of its own."""
    name = f"trial-tree-{'light' if light else 'whole'}"
    state = built_state(name, lambda work: _build_tree(work / "tree", light))
    shutil.copytree(state / "tree", root, symlinks=True)
    return Tree(root)


def _build_tree(root: Path, light: bool) -> None:
    root.mkdir()
    gate_helpers.copy_harness(HARNESS_DIR, root)
    (root / "SPHarness" / "VERSION").unlink(missing_ok=True)
    (root / "scripts" / "project").mkdir(parents=True)
    shutil.copy2(COMMAND, root / "scripts" / "try_harness.py")
    for name in RELEASE_FILES:
        shutil.copy2(COMMAND.parent / name, root / "scripts" / name)
    if light:
        _make_light(root)
    ignored = (".trial/", "__pycache__/", ".sph/venv", ".sph/settings.local.json", ".sph/verify/")
    (root / ".gitignore").write_text("".join(f"{line}\n" for line in ignored), encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "the tree")
    write_python(root, tools=light)


def make_project(root: Path, monkeypatch: pytest.MonkeyPatch, *, submodule: bool = False) -> Sample:
    """A complete sample project under ``root``, its main checkout ``<root>/repo``: the harness of this repository in
    ``SPHarness/``, what ``sync_project.py`` writes, the bricks and the entry files; pushed to its origin. The main
    checkout holds ``local.txt``, untracked, which its worktree brick copies."""

    def build(work: Path) -> None:
        if submodule:
            make_submodule(work, make_project(work, monkeypatch).main)
        else:
            _build_project(work, monkeypatch)

    state = built_state(f"trial-project-{'submodule' if submodule else 'directory'}", build)
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    return Sample.at(root, copy_state(state, root, monkeypatch), {**SAMPLE_SETTINGS, **SETTINGS})


def change_base(project: Sample, files: dict[str, str]) -> None:
    """The base of ``project`` takes ``files``, in its origin and in its main checkout."""
    project.push_from_elsewhere(dict(files))
    project.git("pull", "-q", "--ff-only")


def _build_project(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sample = make_sample(root, monkeypatch, settings=SETTINGS, files={**SAMPLE_BRICKS, **SAMPLE_ENTRY_FILES})
    gate_helpers.copy_harness(HARNESS_DIR, sample.main)
    subprocess.run(
        [sys.executable, "SPHarness/scripts/sync_project.py", "--files-only"],
        cwd=str(sample.main),
        check=True,
        capture_output=True,
    )
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the harness")
    sample.git("push", "-q")
    write_files(sample.main, {"local.txt": "only in the main checkout\n"})
