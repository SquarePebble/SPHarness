"""``tests_place.py``: where the tests run before a commit, and what a container receives.

``docker`` is the fake of the conftest, which keeps the arguments and the input of each call. What the container
does with them, with a real Docker, is seen at each pre-commit run of the machine whose setting says so.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_SETTINGS, Sample, write_files
from SPHarness.tests.conftest import FakeDocker, write_harness_python, write_settings


@pytest.fixture
def place(monkeypatch: pytest.MonkeyPatch) -> Any:
    import tests_place  # type: ignore[import-not-found]

    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)
    return tests_place


@pytest.fixture
def tree(place: Any, sample: Sample, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The sample's main checkout, the tree of the script."""
    monkeypatch.setattr(place, "TREE", sample.main)
    return sample.main


@pytest.mark.parametrize(
    ("setting", "variable", "asked", "expected"),
    [
        (None, None, None, "machine"),
        ("docker", None, None, "docker"),
        ("docker", "machine", None, "machine"),
        ("machine", "docker", None, "docker"),
        ("docker", "docker", "machine", "machine"),
        ("machine", None, "docker", "docker"),
    ],
)
def test_where_the_tests_run(
    place: Any,
    tree: Path,
    monkeypatch: pytest.MonkeyPatch,
    setting: str | None,
    variable: str | None,
    asked: str | None,
    expected: str,
) -> None:
    """The option, else what ``verify.py`` handed, else the setting; whatever they say, the machine in CI, with no main
    checkout, and for a harness that is a submodule."""
    write_settings(tree, SAMPLE_SETTINGS if setting is None else {**SAMPLE_SETTINGS, "tests_in": setting})
    if variable is not None:
        monkeypatch.setenv("SPH_TESTS_IN", variable)
    assert place.place(tree, tree, asked) == expected
    assert place.place(None, tree, asked) == "machine"
    with monkeypatch.context() as patch:
        patch.setenv("CI", "true")
        assert place.place(tree, tree, asked) == "machine"
    entry = f"160000,{'a' * 40},SPHarness"
    subprocess.run(["git", "-C", str(tree), "update-index", "--add", "--cacheinfo", entry], check=True)
    assert place.place(tree, tree, asked) == "machine"


def test_a_value_that_is_no_place_runs_nothing(
    place: Any, tree: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("SPH_TESTS_IN", "container")
    assert place.main(["--", "x"]) == 2
    assert capfd.readouterr().err.startswith("error: SPH_TESTS_IN: must be ")
    monkeypatch.delenv("SPH_TESTS_IN")
    write_settings(tree, {"tests_in": "container"}, "settings.local.json")
    assert place.main(["--", "x"]) == 2
    assert ".sph/settings.local.json: tests_in must be " in capfd.readouterr().err


# --------------------------------------------------------------------------- #
# In Docker
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("whole", [False, True], ids=["the harness", "the tree"])
def test_what_the_container_receives(
    place: Any, sample: Sample, tree: Path, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch, whole: bool
) -> None:
    """What git holds or would take, and that is on the disk; nothing that it ignores. No mount, no network. The exit
    code is pytest's."""
    write_files(tree, {"SPHarness/a.py": "", "SPHarness/gone.py": "", ".gitignore": "*.local.json\n*.pyc\n"})
    (tree / "SPHarness" / "link").symlink_to("nowhere")
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the harness")
    (tree / "SPHarness" / "gone.py").unlink()
    write_files(tree, {"SPHarness/new é.py": "", "SPHarness/a.pyc": "", "SPHarness/x.local.json": "", "top.txt": ""})
    write_settings(tree, {"tests_in": "docker"}, "settings.local.json")
    fake_docker.says(run={"exit": 3})

    given = [f"{tree}/SPHarness/a.py::test_x[a/b]", "-n", "auto", "SPHarness/gone.py"]
    assert place.main([*(["--tree"] if whole else []), "--", *given]) == 3

    harness = ["SPHarness/a.py", "SPHarness/link", "SPHarness/new é.py"]
    received = fake_docker.given("run")
    assert sorted(name for name in received if name.startswith("SPHarness/")) == harness
    assert ("top.txt" in received and ".sph/settings.json" in received) is whole
    assert whole or sorted(received) == harness
    assert not [name for name in received if name.endswith(("local.json", ".pyc"))]
    [call] = fake_docker.runs()
    assert call[call.index("--network") + 1] == "none"
    assert not [word for word in call if word.startswith(("-v", "--volume", "--mount", "-e", "--env"))]
    assert call[-4:] == ["SPHarness/a.py::test_x[a/b]", *given[1:]]
    assert fake_docker.containers() == []


@pytest.mark.parametrize(
    ("steps", "why"),
    [
        (None, "there is no docker command"),
        ({"version": {"exit": 1, "error": "no daemon"}}, "Docker does not answer (no daemon)"),
        ({"version": {"sleep": 30}}, "Docker does not answer (nothing after 0.5 s)"),
        (
            {"image": {"exit": 1}, "build": {"exit": 1, "error": "ERROR: no network\n\nView the details"}},
            "cannot be built (ERROR: no network)",
        ),
        ({"start": {"exit": 125, "error": "no space left"}}, "a container cannot start (no space left)"),
    ],
    ids=["no command", "no daemon", "no answer", "no image", "no container"],
)
def test_a_docker_that_cannot_serve_stops_nothing(
    place: Any,
    tree: Path,
    fake_docker: FakeDocker,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    steps: dict[str, Any] | None,
    why: str,
) -> None:
    """The tests run on the machine, and a warning says why."""
    write_settings(tree, {"tests_in": "docker"}, "settings.local.json")
    write_harness_python(tree, "#!/bin/sh\necho ran here; exit 1\n")
    if steps is None:
        monkeypatch.setattr(place.shutil, "which", lambda name: None)
    else:
        fake_docker.says(**steps)
        monkeypatch.setattr(place, "ANSWER", 0.5 if "sleep" in steps.get("version", {}) else 10)
    assert place.main(["--", "x"]) == 1
    out, err = capfd.readouterr()
    assert out == "ran here\n"
    [warning] = [line for line in err.splitlines() if "warning" in line]
    assert warning.endswith(why)
    assert fake_docker.runs() == fake_docker.containers() == []


def test_a_client_that_was_killed_leaves_no_container(place: Any, tree: Path, fake_docker: FakeDocker) -> None:
    write_settings(tree, {"tests_in": "docker"}, "settings.local.json")
    fake_docker.says(run={"killed": True})
    assert place.main(["--", "x"]) != 0
    assert len(fake_docker.runs()) == 1 and fake_docker.containers() == []


def test_the_image_is_built_once_and_from_three_files(place: Any, fake_docker: FakeDocker) -> None:
    said: list[str] = []
    assert place.prepare(said.append) is None
    assert sorted(fake_docker.given("build")) == [".python-version", "Dockerfile", "requirements.txt"]
    assert len(said) == 1 and place.image() in said[0]
    fake_docker.says()  # the image is there
    assert place.prepare(said.append) is None
    assert len(said) == 1 and [call[0] for call in fake_docker.calls()].count("build") == 1
    assert fake_docker.containers() == []


# --------------------------------------------------------------------------- #
# On the machine
# --------------------------------------------------------------------------- #


def test_half_the_cores_on_macos(place: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Unless someone chose the number of workers; elsewhere, pytest chooses."""
    workers = "PYTEST_XDIST_AUTO_NUM_WORKERS"
    monkeypatch.delenv(workers, raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 10)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert place.environment()[workers] == "5"
    monkeypatch.setenv(workers, "7")
    assert place.environment()[workers] == "7"
    monkeypatch.delenv(workers)
    monkeypatch.setattr(sys, "platform", "linux")
    assert workers not in place.environment()


_STARTS_A_SCRIPT = """\
import os, subprocess, sys

def test_a_script():
    assert subprocess.run([sys.executable, "-c", "import jinja2, yaml"]).returncode == 0
    assert "PYTHONHOME" not in os.environ
"""


def test_the_projects_python_variables_stay_out(
    small_harness: Path, hostile_project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The workers of pytest and the scripts that a test starts have no option that ignores them."""
    import gate_helpers  # type: ignore[import-not-found]

    write_files(small_harness, {"SPHarness/tests/test_a.py": _STARTS_A_SCRIPT})
    python = str(write_harness_python(small_harness))
    monkeypatch.setenv("PYTHONHOME", "/nowhere")
    given = [gate_helpers.HARNESS_TESTS, *gate_helpers.HARNESS_SETTINGS, gate_helpers.HARNESS_CONFCUTDIR, "-n", "1"]
    command = [python, "-E", "-s", "SPHarness/scripts/tests_place.py", "--", *given]
    result = subprocess.run(command, cwd=small_harness, capture_output=True, text=True, check=False)
    assert result.returncode == 0 and "1 passed" in result.stdout, result.stdout + result.stderr


# A stand-in for pytest that a signal cannot miss: it blocks it, so that the system keeps it until it is waited for. It
# ends by itself when nobody stops it.
_STAND_IN = """#!{python}
import pathlib, signal, sys, time
signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGINT])
signal.alarm(60)
pathlib.Path({there!r}).touch()
signal.sigwait([signal.SIGINT])
time.sleep(0.5)
pathlib.Path({over!r}).touch()
sys.exit(2)
"""
# ``tests_place.py`` of the current directory, whose limit is never reached: the test races against no delay.
_WITH_NO_LIMIT = """
import sys
sys.path.insert(0, "SPHarness/scripts")
import tests_place
tests_place.PYTEST_GRACE = 3600
sys.exit(tests_place.main())
"""


def test_a_run_that_is_stopped_lets_pytest_end(small_harness: Path) -> None:
    """The signal reaches both, as from the terminal or ``verify.py``: pytest, here a stand-in, ends its own way. Its
    temporary directory goes."""
    there, over = small_harness / "there", small_harness / "over"
    write_harness_python(small_harness, _STAND_IN.format(python=sys.executable, there=str(there), over=str(over)))
    run = subprocess.Popen(
        [sys.executable, "-c", _WITH_NO_LIMIT, "--", "x"],
        cwd=small_harness,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    while not there.exists():
        assert run.poll() is None, run.communicate()
        time.sleep(0.02)
    os.killpg(run.pid, signal.SIGINT)
    _, err = run.communicate(timeout=30)
    assert (run.returncode, err.splitlines()[-1]) == (130, "[tests] stopped by SIGINT")
    assert over.exists()
    end = time.monotonic() + 20
    while list(small_harness.parent.glob("sph-tests-*")):  # the temporary space of the test
        assert time.monotonic() < end
        time.sleep(0.05)


def test_a_path_given_in_full_or_through_a_link_is_relative(place: Any, tree: Path) -> None:
    write_files(tree, {"tests/test_a.py": ""})
    (tree / "link").symlink_to(tree / "tests")
    assert place.relative(f"{tree}/tests/test_a.py::t[/x]", tree) == "tests/test_a.py::t[/x]"
    assert place.relative("link/test_a.py", tree) == "tests/test_a.py"
    assert place.relative(str(tree), tree) == "."
    for as_it_is in ("--rootdir=.", "auto", "/nowhere/test_a.py", str(tree.parent)):
        assert place.relative(as_it_is, tree) == as_it_is
