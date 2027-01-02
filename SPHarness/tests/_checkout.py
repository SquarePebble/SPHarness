"""A project that holds the harness as a submodule, to be made ready by ``SPHarness/sph setup``: the real launcher and the
real scripts of the setup, with a renderer and a project check of a few lines, which say when they run. For the tests of
``setup_checkout.py`` and of the launcher. Import it only as ``from SPHarness.tests._checkout import <names>``.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_SCRIPTS
from SPHarness.tests._sample import HarnessOrigin, Sample, make_submodule, write_files
from SPHarness.tests.conftest import NO_PIP, shared_sample, write_harness_python, write_own_python, write_step

AGENT = ".claude/agents/sph-x.md"
# What the setup starts, and what these scripts import.
_REAL = (
    ".python-version",
    "harness_env.py",
    "harness_submodule.py",
    "processes.py",
    "project_settings.py",
    "setup_checkout.py",
    "task_names.py",
    "utils.py",
)


def renderer(text: str) -> str:
    """A renderer that takes its tree as the real one does, and writes one agent there, with ``text``."""
    return f"""\
import os, pathlib, sys
tree = sys.argv[sys.argv.index("--work-dir") + 1] if "--work-dir" in sys.argv else os.getcwd()
agent = pathlib.Path(tree) / {AGENT!r}
agent.parent.mkdir(parents=True, exist_ok=True)
agent.write_text({text!r})
print(agent)
"""


def checker(*said: str, code: int = 0) -> str:
    """A project check that says these lines, then exits with ``code``."""
    return f"import sys\nprint({chr(10).join(said)!r})\nsys.exit({code})\n"


class Checkout:
    """The main checkout of the project, and what its environment was asked to install."""

    def __init__(self, sample: Sample) -> None:
        self.sample = sample
        self.root = sample.main
        self.harness = HarnessOrigin.at(sample.root)
        self._installed = sample.root / "installed"

    def installed(self) -> list[str]:
        """The requirements of each install since the last call."""
        said = self._installed.read_text(encoding="utf-8").splitlines() if self._installed.exists() else []
        self._installed.unlink(missing_ok=True)
        return said

    def environment(self) -> None:
        """The environment is there, whole, on the harness's own Python."""
        write_own_python(self.root)
        log = shlex.quote(str(self._installed))
        installs = f'*" -m pip install "*) for last; do :; done; cat "$last" >>{log}; exit 0 ;;'
        write_harness_python(self.root, first=f'case " $* " in {installs} esac\n{NO_PIP}')

    def no_environment(self) -> None:
        """It is to be built, on the harness's own Python, which is there: nothing is downloaded."""
        self.environment()
        ready = self.sample.root / "ready"
        (self.root / ".sph" / "venv").rename(ready)
        give_an_environment(self.root, ready)

    def run(
        self, *arguments: str, cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        command = [str(self.root / "SPHarness" / "sph"), "setup", *arguments]
        return subprocess.run(
            command,
            cwd=cwd or self.root,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )


def give_an_environment(tree: Path, ready: Path) -> None:
    """The harness's own Python of ``tree``, whose ``venv`` gives a copy of ``ready`` and builds nothing."""
    copies = f'*" -m venv "*) for last; do :; done; cp -R {shlex.quote(str(ready))} "$last"; exit 0 ;;'
    write_own_python(tree, first=f'case " $* " in {copies} esac')


def python3_first(directory: Path, body: str) -> dict[str, str]:
    """The environment of a person's machine, whose ``python3`` does ``body``: on the CI of GitHub, a setup builds on the
    Python that runs it, and would leave aside the one of :func:`give_an_environment`."""
    write_step(directory, "bin/python3", f"#!/bin/sh\n{body}\n")
    given = {name: value for name, value in os.environ.items() if name != "GITHUB_ACTIONS"}
    return {**given, "PATH": f"{directory / 'bin'}{os.pathsep}{given['PATH']}"}


def make_checkout(root: Path, monkeypatch: pytest.MonkeyPatch) -> Checkout:
    """The project under ``root``, its harness filled at the recorded commit."""

    def build(sample: Sample) -> None:
        scripts = sample.main / "SPHarness" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy(HARNESS_DIR / "sph", scripts.parent)
        for name in _REAL:
            shutil.copy(HARNESS_SCRIPTS / name, scripts)
        write_files(
            scripts.parent,
            {
                ".gitignore": "__pycache__/\n",
                "scripts/requirements.txt": "first\n",
                "scripts/render_agents.py": renderer("first"),
                "scripts/check_project.py": checker("ok: first", "nothing is missing"),
            },
        )
        sample.git("add", "-A")
        sample.git("commit", "-q", "-m", "the harness")
        make_submodule(sample.root, sample.main)

    return Checkout(shared_sample("setup-checkout", build, root, monkeypatch))
