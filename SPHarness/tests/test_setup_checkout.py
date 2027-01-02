"""``SPHarness/sph setup``: one command makes a checkout ready for the harness.

Each test runs the launcher and the scripts for real, in a project that holds the harness as a submodule
(``SPHarness/tests/_checkout.py``); only what the environment would download is replaced. Which Python starts it is
tested with the launcher (``test_sph.py``).
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._adoption import adoption_state
from SPHarness.tests._checkout import (
    AGENT,
    Checkout,
    checker,
    give_an_environment,
    make_checkout,
    python3_first,
    renderer,
)
from SPHarness.tests._fake_github import FakeGitHub, Program
from SPHarness.tests._paths import HARNESS_DIR, HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_PAGES, SAMPLE_SETTINGS, write_files
from SPHarness.tests.conftest import NO_PIP, harness_python, write_harness_python


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Checkout:
    return make_checkout(tmp_path / "sample", monkeypatch)


@pytest.mark.many_files("it runs the scripts of the whole harness")
def test_the_line_makes_a_clone_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """The line of the README, in a plain clone of a project that has the harness, and that lacks some of what it must
    write: ``SPHarness/`` is empty there."""
    adoption = adoption_state("whole", tmp_path / "sample", monkeypatch, capfd)
    adoption.add()
    adoption.run()
    write_files(adoption.root, {**SAMPLE_PAGES, ".sph/settings.json": json.dumps(SAMPLE_SETTINGS)})
    adoption.commit("all of it")
    adoption.git("push", "-q", "--no-recurse-submodules", "origin", "HEAD")
    clone = tmp_path / "clone"
    branch = adoption.git("branch", "--show-current")
    adoption.sample.git("clone", "-q", "-b", branch, str(adoption.sample.origin), str(clone), cwd=tmp_path)
    assert list((clone / "SPHarness").iterdir()) == []
    write_harness_python(tmp_path / "ready", first=NO_PIP)
    give_an_environment(clone, tmp_path / "ready" / ".sph" / "venv")

    section = (HARNESS_DIR / "README.md").read_text(encoding="utf-8").partition("\n## Set up a new machine\n")[2]
    found = re.search(r"```bash\n(.+)\n```", section)
    assert found is not None
    program = Program(tmp_path, FakeGitHub())
    env = {**python3_first(tmp_path, f'exec "{harness_python()}" "$@"'), "PYTHONDONTWRITEBYTECODE": "1"}
    result = program.run(["sh", "-c", found[1]], cwd=clone, stdin=subprocess.DEVNULL, env=env)

    said = result.stdout.splitlines()
    missing = [line for line in said if line.startswith("missing: ")]
    assert missing and said[-1] == f"{len(missing)} missing", result.stderr
    assert result.returncode == 1
    # The environment, then the agents, then the check, which finds the one and tries the other.
    steps = ("the harness's environment is ready: ", "the agents are ready", "ok: ", "ok: the agents")
    at = [next(i for i, line in enumerate(said) if line.startswith(step)) for step in steps]
    assert at == sorted(at)
    assert (clone / ".claude" / "agents" / "sph-setup-task.md").is_file()


def test_after_a_pull_the_new_files_do_the_rest(checkout: Checkout) -> None:
    """A plain pull moves the recorded commit, not the files. Each step that follows is the new version's, its environment
    included; run again, nothing moves."""
    checkout.environment()
    real = (HARNESS_SCRIPTS / "harness_env.py").read_text(encoding="utf-8")
    version = {
        "scripts/requirements.txt": "second\n",
        "scripts/harness_env.py": real.replace("environment is ready", "new environment is ready"),
        "scripts/render_agents.py": renderer("second"),
        "scripts/check_project.py": checker("missing: second — do it", "1 missing", code=1),
    }
    new = checkout.harness.version(version)
    checkout.harness.recorded_elsewhere(new)
    checkout.sample.git("pull", "-q", "--ff-only")
    inside = checkout.root / "SPHarness"
    assert checkout.harness.git("rev-parse", "HEAD", cwd=inside) != new

    result = checkout.run()
    said = result.stdout.splitlines()
    assert result.returncode == 1 and said[-2:] == ["missing: second — do it", "1 missing"], result.stderr
    assert checkout.harness.git("rev-parse", "HEAD", cwd=inside) == new
    [moved] = [line for line in said if new[:10] in line]
    assert said.index(moved) < next(i for i, line in enumerate(said) if "new environment is ready" in line)
    assert checkout.installed() == ["first", "second"]
    assert (checkout.root / AGENT).read_text(encoding="utf-8") == "second"

    again = checkout.run()
    assert again.returncode == 1 and new[:10] not in again.stdout
    assert checkout.installed() == ["second"]
    assert checkout.sample.git("status", "--porcelain", "--untracked-files=no").stdout == ""


def _no_install(checkout: Checkout) -> None:
    refuses = 'case " $* " in *" -m pip install "*) echo "pip: no network" >&2; exit 1 ;; esac'
    # The same Python, whose pip answers, and installs nothing.
    write_harness_python(checkout.root, first=f"{refuses}\n{NO_PIP}")


def _holds_work(checkout: Checkout) -> None:
    """A commit that nobody pushed, and another version recorded."""
    checkout.harness.recorded_elsewhere(checkout.harness.version({"new.py": "new\n"}))
    checkout.sample.git("pull", "-q", "--ff-only")
    checkout.harness.commit_inside(checkout.root)


def _script(name: str, text: str) -> Callable[[Checkout], None]:
    def change(checkout: Checkout) -> None:
        (checkout.root / "SPHarness" / "scripts" / name).write_text(text, encoding="utf-8")

    return change


CRASH = 'print("ok: one")\nraise RuntimeError("broken")\n'
SETUP = "SPHarness/sph setup"


@pytest.mark.parametrize(
    ("change", "step", "why", "rendered"),
    [
        (_no_install, "the harness's environment", "pip: no network", False),
        (_holds_work, "the files of SPHarness/", "1 commit(s)", False),
        (_script("render_agents.py", "raise SystemExit('no page')"), "the agents", "no page", False),
        (_script("check_project.py", CRASH), "the project check", "RuntimeError: broken", True),
        # Nothing is said of what is missing: no verdict, whatever the code.
        (_script("check_project.py", "print('ok: one')"), "the project check", "no verdict", True),
    ],
    ids=["environment", "files", "agents", "crash", "no-verdict"],
)
def test_a_failed_step_stops_there(
    checkout: Checkout, change: Callable[[Checkout], None], step: str, why: str, rendered: bool
) -> None:
    """What the step said, then its line, the last one; no later step runs, and nothing made in ``SPHarness/`` is lost."""
    checkout.environment()
    change(checkout)
    inside = checkout.root / "SPHarness"

    def work() -> tuple[Any, ...]:
        return tuple(checkout.harness.git(*asked, cwd=inside) for asked in (["rev-parse", "HEAD"], ["diff"]))

    before = work()
    result = checkout.run()
    *said, last = result.stderr.splitlines()
    assert result.returncode == 2, result.stdout
    assert last.startswith(f"failed: {step} — ") and SETUP in last
    assert any(why in line for line in said), said
    assert work() == before
    assert (checkout.root / AGENT).exists() is rendered
    assert "nothing is missing" not in result.stdout


WAITS = """\
import pathlib, sys, time
try:
    pathlib.Path("started").touch()
    time.sleep(60)
except KeyboardInterrupt:
    time.sleep(1)
    pathlib.Path("put back").touch()
    sys.exit(1)
"""


@pytest.mark.parametrize(
    ("script", "step"), [("harness_env.py", "the harness's environment"), ("render_agents.py", "the agents")]
)
def test_an_interrupted_step_is_said(checkout: Checkout, script: str, step: str) -> None:
    """By Ctrl-C, which a terminal sends to all that the command started. The second setup of the environment has the time to
    put the former one back: every worktree uses it."""
    checkout.environment()
    checkout.harness.recorded_elsewhere(checkout.harness.version({f"scripts/{script}": WAITS}))
    checkout.sample.git("pull", "-q", "--ff-only")
    process = subprocess.Popen(
        [str(checkout.root / "SPHarness" / "sph"), "setup"],
        cwd=checkout.root,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    while not (checkout.root / "started").exists():
        assert process.poll() is None
        time.sleep(0.02)
    os.killpg(process.pid, signal.SIGINT)
    *said, last = process.communicate()[1].splitlines()
    assert process.returncode == 2
    assert last.startswith(f"failed: {step} — ") and said[-1] == "error: it was interrupted"
    assert (checkout.root / "put back").exists() or script != "harness_env.py"


def test_it_takes_no_option(checkout: Checkout) -> None:
    checkout.environment()
    result = checkout.run("--lint")
    assert result.returncode == 2 and result.stderr.startswith(f"usage: {SETUP}")
    assert checkout.installed() == [] and not (checkout.root / AGENT).exists()
