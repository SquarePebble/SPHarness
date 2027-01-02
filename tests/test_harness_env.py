"""``harness_env.py``: the harness's environment, its one rule and its setup.

The rule: the harness's interpreter of a tree is ``<tree>/.sph/venv/bin/python``.
``--setup`` builds the main checkout's ``.sph/venv`` and, in a worktree, links
the worktree's to it; here ``venv``, ``pip`` and ``uv`` are fakes, but for one real
build. The re-run helper puts a script that needs a package on that
interpreter.
"""

from __future__ import annotations

import ast
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_SCRIPTS
from SPHarness.tests._sample import Sample
from SPHarness.tests.conftest import harness_missing, harness_python, write_harness_python

REQUIREMENTS = HARNESS_SCRIPTS / "requirements.txt"
LINT_REQUIREMENTS = HARNESS_SCRIPTS / "requirements-lint.txt"
VERSION_FILE = HARNESS_SCRIPTS / ".python-version"
SETUP = "python3 SPHarness/scripts/harness_env.py --setup"


@pytest.fixture
def he() -> Any:
    import harness_env  # type: ignore[import-not-found]

    return harness_env


# --------------------------------------------------------------------------- #
# The harness's dependencies and its minimum Python
# --------------------------------------------------------------------------- #


def _requirements(path: Path = REQUIREMENTS) -> dict[str, str]:
    pins: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            name, sep, version = line.partition("==")
            assert sep and version and name == name.strip(), f"not pinned with ==: {raw!r}"
            pins[name.lower()] = version
    return pins


def test_the_requirements_pin_the_harness_packages() -> None:
    """Coverage, for its ``patch = subprocess`` (7.10 or later); no testmon. Lint and types are a file of their own: a
    project that only uses the harness downloads neither."""
    requirements = _requirements()
    assert set(requirements) == {"jinja2", "pyyaml", "pytest", "pytest-xdist", "pytest-cov", "coverage"}
    assert tuple(int(part) for part in requirements["coverage"].split(".")[:2]) >= (7, 10)
    assert set(_requirements(LINT_REQUIREMENTS)) == {"ruff", "mypy"}


def test_no_harness_script_writes_the_version_again() -> None:
    """The version file is the one place: no harness script holds a ``3.<minor>`` version literal of its own."""
    version = VERSION_FILE.read_text(encoding="utf-8").strip()
    pattern = re.compile(rf"(?<![\d.]){re.escape(version)}(?![\d])")
    hits = [
        f"{path.name}:{number}"
        for path in sorted(HARNESS_SCRIPTS.rglob("*.py"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if pattern.search(line)
    ]
    assert hits == []


def test_any_python3_parses_the_module() -> None:
    """An older interpreter must reach the version check, not a ``SyntaxError``."""
    ast.parse((HARNESS_SCRIPTS / "harness_env.py").read_text(encoding="utf-8"), feature_version=(3, 8))


# --------------------------------------------------------------------------- #
# The rule and the missing-environment message
# --------------------------------------------------------------------------- #


def test_a_missing_interpreter_raises_the_message(he: Any, tmp_path: Path) -> None:
    with pytest.raises(he.Missing) as caught:
        he.python(tmp_path)
    assert str(caught.value) == harness_missing(tmp_path)
    assert he.missing_message(tmp_path) == str(caught.value)


def test_a_present_interpreter_is_returned(he: Any, tmp_path: Path) -> None:
    python = write_harness_python(tmp_path, "#!/bin/sh\nexit 0\n")
    assert he.python(tmp_path) == str(python)
    assert he.command(tmp_path, "a.py", "-m") == [str(python), *ISOLATED, "a.py", "-m"]
    assert he.command(tmp_path, "-m", "ruff", "check") == [str(python), *MODULE, "-m", "ruff", "check"]
    # The tests that pytest runs are imported from the current directory.
    assert he.command(tmp_path, "-m", "pytest", "x") == [str(python), *ISOLATED, "-m", "pytest", "x"]


def test_the_interpreter_of_another_version_is_the_main_checkouts(he: Any, tmp_path: Path) -> None:
    """Whatever runs this process; that one where there is no environment yet."""
    assert he.running(tmp_path) == sys.executable
    assert he.running(tmp_path) != str(write_harness_python(tmp_path)) == he.running(tmp_path)


def test_a_dangling_link_is_missing(he: Any, tmp_path: Path) -> None:
    venv = tmp_path / ".sph" / "venv"
    venv.parent.mkdir(parents=True)
    venv.symlink_to(tmp_path / "gone")
    with pytest.raises(he.Missing):
        he.python(tmp_path)


# --------------------------------------------------------------------------- #
# The setup
# --------------------------------------------------------------------------- #


# What comes first in each start of Python, and in a start by module, but pytest's.
ISOLATED = ["-E", "-s"]
MODULE = [*ISOLATED, "-P"]


def _fake_python(path: Path, version: str, base: Path | None = None, *, pip: bool = True) -> Path:
    """An interpreter that tells ``version`` and ``base``, where it was built, by default there, and that has its ``pip``,
    or not."""
    path.parent.mkdir(parents=True, exist_ok=True)
    answer = f'case "$*" in *pip*) exit {0 if pip else 1} ;; esac\necho {version}\necho "{base or path.parent}"'
    path.write_text(f"#!/bin/sh\n{answer}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _own(main: Path, version: str) -> Path:
    """The harness's own Python ``version``, as ``uv`` leaves it: the link of its two first numbers goes to it."""
    pythons = main / ".sph" / "python"
    _fake_python(pythons / f"cpython-{version}-sample" / "bin" / "python3", version)
    link = pythons / f"cpython-{version.rpartition('.')[0]}-sample"
    link.unlink(missing_ok=True)
    link.symlink_to(f"cpython-{version}-sample")
    return link / "bin" / "python3"


def _environment(main: Path, version: str, base: Path, *, pip: bool = True, lint: bool = False) -> Path:
    """The environment of ``main``, built on the interpreter ``base``."""
    venv = main / ".sph" / "venv"
    _fake_python(venv / "bin" / "python", version, base.parent, pip=pip)
    if lint:
        (venv / "bin" / "ruff").touch()
    return venv


class Fakes:
    """``venv``, ``pip`` and ``uv``, which download nothing: each step records its kind, its interpreter and its last
    argument, in order. ``fail`` names the step that fails, ``stop`` the one in which the run is asked to end."""

    def __init__(self, he: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.commands: list[list[str]] = []
        self.fail: str | None = None
        self.stop: str | None = None
        self.newest = "3.14.9"  # what uv knows
        self.running = (3, 14, 1)
        import processes  # type: ignore[import-not-found]

        self._stopped = processes.Stopped
        monkeypatch.setattr(processes, "run_group", self._run)
        monkeypatch.setattr(he, "_running", lambda: self.running)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)

    def _run(self, cmd: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        assert os.access(cmd[0], os.X_OK), f"{cmd[0]} is not there any more"
        kind = self._kind(cmd)
        self.calls.append((kind, cmd[0], cmd[-1]))
        self.commands.append(cmd)
        if kind == self.stop:
            raise self._stopped(signal.SIGTERM)
        if kind == self.fail:
            return subprocess.CompletedProcess(cmd, 1)
        if kind == "uv-venv":
            for tool in ("python", "uv"):
                _fake_python(Path(cmd[-1]) / "bin" / tool, "3.14.0")
        elif kind == "uv":
            main = Path(cmd[cmd.index("--install-dir") + 1]).parents[1]
            _own(main, cmd[-1] if cmd[-1].count(".") == 2 else self.newest)
        elif kind == "venv":
            told = subprocess.run([cmd[0]], capture_output=True, text=True, check=True).stdout
            _environment(Path(cmd[-1]).parents[1], told.splitlines()[0], Path(cmd[0]))
        return subprocess.CompletedProcess(cmd, 0)

    @staticmethod
    def _kind(cmd: list[str]) -> str:
        if Path(cmd[0]).name == "uv":
            return "uv"
        # An older Python has no -P: -I says the same.
        for options, prefix in ((["-I"], "uv-"), (MODULE, "")):
            if cmd[1 : 1 + len(options)] == options:
                [module, name] = cmd[1 + len(options) :][:2]
                assert module == "-m" and name in ("venv", "pip"), cmd
                return prefix + name
        raise AssertionError(cmd)

    def steps(self) -> list[str]:
        """The kinds of the steps since the last call."""
        kinds = [kind for kind, _, _ in self.calls]
        self.calls.clear()
        self.commands.clear()
        return kinds


DOWNLOAD = ["uv-venv", "uv-pip", "uv"]


@pytest.fixture
def fakes(he: Any, monkeypatch: pytest.MonkeyPatch) -> Fakes:
    return Fakes(he, monkeypatch)


def _requirements_file(tree: Path, minimum: str = "3.14") -> Path:
    """What a setup reads of the harness of ``tree``; its requirements."""
    path = tree / "SPHarness" / "scripts" / "requirements.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("jinja2==3.1.6\n", encoding="utf-8")
    path.with_name(".python-version").write_text(f"{minimum}\n", encoding="utf-8")
    return path


def _errors(capsys: pytest.CaptureFixture[str]) -> list[str]:
    return [line for line in capsys.readouterr().err.splitlines() if line.startswith("error: ")]


def _in_sph(main: Path) -> set[str]:
    return {path.name for path in (main / ".sph").iterdir()} - {"settings.json"}


@pytest.mark.parametrize("running", [(3, 9, 6), (3, 15, 0)], ids=["old", "recent"])
def test_the_environment_is_built_on_the_harness_own_python(
    he: Any, fakes: Fakes, sample: Sample, running: tuple[int, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    """Whatever Python runs the setup. Run again, it downloads and builds nothing."""
    requirements = _requirements_file(sample.main)
    fakes.running = running
    assert he.setup(sample.main) == 0
    venv = sample.main / ".sph" / "venv"
    own = sample.main / ".sph" / "python" / "cpython-3.14-sample" / "bin" / "python3"
    assert fakes.calls[-2:] == [("venv", str(own), str(venv)), ("pip", str(venv / "bin" / "python"), str(requirements))]
    assert not venv.is_symlink()
    assert f"the harness's environment is ready: {venv / 'bin' / 'python'}" in capsys.readouterr().out
    assert fakes.steps() == [*DOWNLOAD, "venv", "pip"]
    assert he.setup(sample.main) == 0
    assert fakes.steps() == ["pip"]
    assert _in_sph(sample.main) == {"python", "venv"}


def test_the_harness_own_python_is_downloaded_once(
    he: Any, fakes: Fakes, sample: Sample, sample_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Into the main checkout, from a worktree too, by the running Python, and said before; the oldest that suffices is
    taken, and one that does not start is no Python."""
    _requirements_file(sample_worktree)
    pythons = sample.main / ".sph" / "python"
    _own(sample.main, "3.13.2")
    broken = pythons / "cpython-3.14.3-sample" / "bin" / "python3"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"\0")
    broken.chmod(0o755)

    assert he.setup(sample_worktree) == 0
    assert fakes.calls[0][:2] == ("uv-venv", sys.executable)
    command = fakes.commands[2]
    assert command[command.index("--install-dir") + 1 :] == [str(pythons), "3.14"]
    assert "--reinstall" in command, "without it, uv takes a copy that is broken for one that is there"
    said = [line for line in capsys.readouterr().err.splitlines() if "downloading" in line]
    assert len(said) == 1 and all(part in said[0] for part in ("3.14", "uv", str(pythons)))
    assert fakes.steps() == [*DOWNLOAD, "venv", "pip"]

    _own(sample.main, "3.15.0")
    shutil.rmtree(sample.main / ".sph" / "venv")
    assert he.setup(sample_worktree) == 0
    [(_, base, _), _] = fakes.calls
    # By the link of uv, which follows the patches.
    assert base == str(pythons / "cpython-3.14-sample" / "bin" / "python3")


@pytest.mark.parametrize(
    ("step", "named"), zip(DOWNLOAD, ["venv", "the download of uv", "the download of Python"], strict=True)
)
@pytest.mark.parametrize("stopped", [False, True], ids=["fails", "interrupted"])
def test_a_failed_download_is_said(
    he: Any, fakes: Fakes, sample: Sample, step: str, named: str, stopped: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    """The line says which step."""
    _requirements_file(sample.main)
    setattr(fakes, "stop" if stopped else "fail", step)
    assert he.setup(sample.main) == 1
    [line] = _errors(capsys)
    assert f"{named} {'was interrupted' if stopped else 'failed'}" in line and "can be run again" in line
    assert fakes.steps() == DOWNLOAD[: DOWNLOAD.index(step) + 1]
    assert not (sample.main / ".sph" / "venv").exists()
    assert ".sph/python" not in sample.git("status", "--porcelain", "--untracked-files=all").stdout


def test_a_copied_project_uses_its_own_python(he: Any, fakes: Fakes, sample: Sample) -> None:
    """The link of ``uv``, an absolute one, still goes to the Python of the first project."""
    _requirements_file(sample.main)
    link = _own(sample.main, "3.14.3").parents[1]
    first = _own(sample.root / "first", "3.14.3").parents[1].resolve()
    link.unlink()
    link.symlink_to(first)
    _environment(sample.main, "3.14.3", first / "bin" / "python3")
    assert he.setup(sample.main) == 0
    assert fakes.calls[0][:2] == ("venv", str(link.with_name(first.name) / "bin" / "python3"))
    assert fakes.steps() == ["venv", "pip"]
    assert he.setup(sample.main) == 0
    assert fakes.steps() == ["pip"]


def _gone(main: Path, elsewhere: Path) -> None:
    (main / ".sph" / "venv" / "bin" / "python").unlink()
    (main / ".sph" / "venv" / "bin" / "python").symlink_to(elsewhere / "gone")


def _not_started(main: Path, elsewhere: Path) -> None:
    (main / ".sph" / "venv" / "bin" / "python").write_bytes(b"\0")


def _killed(main: Path, elsewhere: Path) -> None:
    """A build was killed: the former environment is aside, and the new one has its pip, and no package."""
    (main / ".sph" / "venv").rename(main / ".sph" / "venv.former")
    _environment(main, "3.14.9", _own(main, "3.14.9"))


@pytest.mark.parametrize(
    ("version", "own", "pip", "change"),
    [
        ("3.14.3", False, True, None),
        ("3.13.2", True, True, None),
        ("3.14.3", True, False, None),
        ("3.14.3", False, True, _gone),
        ("3.14.3", True, True, _not_started),
        ("3.14.3", False, True, _killed),
    ],
    ids=["the-machines", "too-old", "cut-before-its-pip", "gone", "does-not-start", "killed-build"],
)
def test_an_environment_on_another_python_is_built_again(
    he: Any,
    fakes: Fakes,
    sample: Sample,
    monkeypatch: pytest.MonkeyPatch,
    version: str,
    own: bool,
    pip: bool,
    change: Callable[[Path, Path], None] | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """On the harness's own, with a line that says why and the tools that it had; also when it is the environment that
    runs the setup, which needs its Python no more once it is set aside."""
    _requirements_file(sample.main)
    base = _own(sample.main, version) if own else _fake_python(sample.root / "machine" / "python3", version)
    venv = _environment(sample.main, version, base, pip=pip, lint=True)
    if change is None:
        monkeypatch.setattr(sys, "executable", str(venv / "bin" / "python"))
    else:
        change(sample.main, sample.root)
    assert he.setup(sample.main) == 0
    assert [line for line in capsys.readouterr().err.splitlines() if line.startswith("building")]
    assert any(part.endswith("requirements-lint.txt") for part in fakes.commands[-1])
    assert fakes.steps()[-2:] == ["venv", "pip"]
    assert he.setup(sample.main) == 0
    assert fakes.steps() == ["pip"]
    assert _in_sph(sample.main) == {"python", "venv"}


@pytest.mark.parametrize("step", ["uv", "venv", "pip"])
@pytest.mark.parametrize("stopped", [False, True], ids=["fails", "interrupted"])
@pytest.mark.parametrize("killed", [False, True], ids=["in-place", "set-aside-by-a-killed-run"])
def test_a_failed_build_puts_the_former_one_back(
    he: Any,
    fakes: Fakes,
    sample: Sample,
    step: str,
    stopped: bool,
    killed: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Also when a second signal comes while it is put back."""
    _requirements_file(sample.main)
    venv = _environment(sample.main, "3.13.2", _fake_python(sample.root / "machine" / "python3", "3.13.2"))
    (venv / "mine").touch()
    if killed:
        venv.rename(venv.with_name("venv.former"))
        _fake_python(venv / "bin" / "python", "3.14.9")
    setattr(fakes, "stop" if stopped else "fail", step)
    remove = he._remove

    def signalled(path: Path) -> None:
        if stopped and path.exists() and fakes.stop is not None and fakes.calls:
            os.kill(os.getpid(), signal.SIGINT)
        remove(path)

    monkeypatch.setattr(he, "_remove", signalled)
    assert he.setup(sample.main) == 1
    assert len(_errors(capsys)) == 1
    assert (venv / "mine").exists() and he._told_by(Path(he.python(sample.main))).version == (3, 13, 2)
    assert _in_sph(sample.main) <= {"python", "venv"}
    fakes.fail = fakes.stop = None
    assert he.setup(sample.main) == 0
    assert not (venv / "mine").exists() and _in_sph(sample.main) == {"python", "venv"}


def test_the_ci_builds_on_the_running_python(
    he: Any, fakes: Fakes, sample: Sample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its workflow has just installed the right one. The environment is kept by the next run."""
    _requirements_file(sample.main)
    running = _fake_python(sample.root / "ci" / "python3", "3.14.3")
    monkeypatch.setattr(sys, "executable", str(running))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert he.setup(sample.main) == 0
    assert fakes.calls[0] == ("venv", str(running), str(sample.main / ".sph" / "venv"))
    assert fakes.steps() == ["venv", "pip"]
    assert he.setup(sample.main) == 0
    assert fakes.steps() == ["pip"]


def test_a_second_setup_waits_for_the_first(
    he: Any, fakes: Fakes, sample: Sample, capsys: pytest.CaptureFixture[str]
) -> None:
    """What the first one set aside is not taken for what a killed one left."""
    _requirements_file(sample.main)
    venv = _environment(sample.main, "3.13.2", _fake_python(sample.root / "machine" / "python3", "3.13.2"))
    path = sample.main / ".sph" / "python" / ".setup.lock"
    path.parent.mkdir()
    with open(path, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        venv.rename(venv.with_name("venv.former"))

        def end() -> None:
            venv.with_name("venv.former").rename(venv)
            fakes.calls.append(("the first ends", "", ""))
            fcntl.flock(lock, fcntl.LOCK_UN)

        first = threading.Timer(0.3, end)
        first.start()
        assert he.setup(sample.main) == 0
        first.join()
    assert fakes.steps() == ["the first ends", *DOWNLOAD, "venv", "pip"]
    assert any("waiting" in line for line in capsys.readouterr().err.splitlines())


def test_an_exact_minimum_is_compared_on_its_three_numbers(he: Any, fakes: Fakes, sample: Sample) -> None:
    """A fix of Python reaches the projects: the version named is downloaded. The environment, on the link that now goes to
    it, is kept."""
    main = sample.main
    _requirements_file(main)
    fakes.newest = "3.14.3"
    assert he.setup(main) == 0
    fakes.steps()
    exact = _requirements_file(main, "3.14.12").with_name(".python-version")
    assert he.running_too_old(main, exact)
    # On the link of uv, as the real one: it answers what the link goes to.
    python = main / ".sph" / "venv" / "bin" / "python"
    python.unlink()
    python.symlink_to(main / ".sph" / "python" / "cpython-3.14-sample" / "bin" / "python3")
    assert he.setup(main) == 0
    assert fakes.commands[2][-1] == "3.14.12"
    assert fakes.steps() == [*DOWNLOAD, "pip"]
    assert not he.running_too_old(main, exact)
    _requirements_file(main, "3.14.10")
    assert he.setup(main) == 0
    assert fakes.steps() == ["pip"]


def test_in_a_worktree_the_setup_links_the_main_checkouts(
    he: Any, fakes: Fakes, sample: Sample, sample_worktree: Path
) -> None:
    """The main checkout's environment, built from the worktree's requirements; the worktree's a link to it."""
    requirements = _requirements_file(sample_worktree)
    assert he.setup(sample_worktree) == 0
    main_venv = sample.main / ".sph" / "venv"
    assert [last for _, _, last in fakes.calls[-2:]] == [str(main_venv), str(requirements)]
    link = sample_worktree / ".sph" / "venv"
    assert link.is_symlink() and link.resolve() == main_venv.resolve()
    assert he.python(sample_worktree) == str(link / "bin" / "python")
    fakes.calls.clear()
    assert he.setup(sample_worktree) == 0, "a link already there is the setup's own"
    assert fakes.steps() == ["pip"]


@pytest.mark.parametrize("foreign", ["directory", "other-link"])
def test_a_foreign_environment_in_the_worktree_is_refused(
    he: Any,
    fakes: Fakes,
    sample: Sample,
    sample_worktree: Path,
    foreign: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _requirements_file(sample_worktree)
    venv = sample_worktree / ".sph" / "venv"
    if foreign == "directory":
        venv.mkdir(parents=True)
    else:
        venv.parent.mkdir(parents=True, exist_ok=True)
        venv.symlink_to(sample.root / "elsewhere")
    assert he.setup(sample_worktree) == 1
    assert fakes.calls == []
    [line] = capsys.readouterr().err.splitlines()
    assert str(venv) in line and str(sample.main / ".sph" / "venv") in line


def test_the_build_says_its_steps_on_stderr_only(
    he: Any, fakes: Fakes, sample: Sample, sample_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``build`` is the setup without its last line: a caller that prints JSON on stdout can run it."""
    _requirements_file(sample_worktree)
    assert he.build(sample_worktree) is None
    out, err = capsys.readouterr()
    assert out == ""
    assert f"linked: {sample_worktree / '.sph' / 'venv'} -> {sample.main / '.sph' / 'venv'}" in err.splitlines()


@pytest.mark.real_harness_build
def test_ensure_builds_only_a_missing_environment(he: Any, fakes: Fakes, sample: Sample, sample_worktree: Path) -> None:
    """The setup builds the environment it needs, once; a failed build leaves none, which would pass for one."""
    _requirements_file(sample_worktree)
    fakes.fail = "pip"
    problem = he.ensure(sample_worktree)
    assert problem is not None and problem.startswith("pip failed (exit 1)")
    fakes.fail = None
    fakes.steps()
    assert he.ensure(sample_worktree) is None
    assert fakes.steps() == ["venv", "pip"]
    assert he.ensure(sample_worktree) is None
    assert fakes.calls == []


@pytest.mark.parametrize(("running", "on_ci", "needed"), [((3, 8, 2), False, "3.9"), ((3, 12, 1), True, "3.14")])
def test_an_older_interpreter_is_refused(
    he: Any,
    fakes: Fakes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    running: tuple[int, ...],
    on_ci: bool,
    needed: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Before the main checkout is asked for, which this directory has not."""
    _requirements_file(tmp_path)
    fakes.running = running
    if on_ci:
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert he.setup(tmp_path) == 1
    assert fakes.calls == []
    [line] = capsys.readouterr().err.splitlines()
    assert line.startswith("error: ") and f"Python {needed} or newer" in line
    assert he._dotted(running) in line


def test_lint_adds_the_second_file(he: Any, fakes: Fakes, sample: Sample) -> None:
    """In the same environment, in one install; the setup alone never installs it."""
    requirements = _requirements_file(sample.main)
    assert he.setup(sample.main, lint=True) == 0
    lint = requirements.with_name("requirements-lint.txt")
    assert fakes.commands[-1][-4:] == ["-r", str(requirements), "-r", str(lint)]
    assert he.setup(sample.main) == 0
    assert str(lint) not in fakes.commands[-1]


def test_the_harness_alone_gets_its_environment_beside_it(
    he: Any, fakes: Fakes, sample: Sample, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Its repository checked out as ``SPHarness`` in a directory that is no repository, as a CI does."""
    alone = tmp_path_factory.mktemp("alone")
    _requirements_file(alone)
    sample.git("init", "-q", str(alone / "SPHarness"))
    assert he.setup(alone) == 0
    assert _in_sph(alone) == {"python", "venv"}
    assert he.python(alone) == str(alone / ".sph" / "venv" / "bin" / "python")
    assert not (alone / ".sph" / "venv").is_symlink()


@pytest.mark.parametrize("where", ["tree", "above"])
def test_a_lost_repository_around_the_submodule_is_refused(
    he: Any, fakes: Fakes, tmp_path: Path, where: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A worktree whose main checkout is gone holds a ``SPHarness/`` with its own repository too: it is not the harness
    alone."""
    tree = tmp_path / "tree"
    (_requirements_file(tree).parents[1] / ".git").write_text("gitdir: ../nowhere\n", encoding="utf-8")
    ((tree if where == "tree" else tmp_path) / ".git").write_text("gitdir: /nowhere/at/all\n", encoding="utf-8")
    assert he.setup(tree) == 1
    assert fakes.calls == []
    [line] = capsys.readouterr().err.splitlines()
    assert "main checkout" in line and str(tree) in line


def test_an_unknown_main_checkout_is_refused(
    he: Any, fakes: Fakes, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _requirements_file(tmp_path)
    assert he.setup(tmp_path) == 1
    assert fakes.calls == []
    [line] = capsys.readouterr().err.splitlines()
    assert "main checkout" in line and str(tmp_path) in line


def test_the_cli_sets_up_the_tree_it_belongs_to(he: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Path, bool]] = []

    def setup(tree: Path, *, lint: bool) -> int:
        seen.append((tree, lint))
        return 0

    monkeypatch.setattr(he, "setup", setup)
    assert he.main(["--setup"]) == 0
    assert he.main(["--setup", "--lint"]) == 0
    assert [lint for _, lint in seen] == [False, True]
    assert {tree / "SPHarness" / "scripts" for tree, _ in seen} == {HARNESS_SCRIPTS}


def test_the_link_of_a_new_worktree(
    he: Any, fakes: Fakes, sample: Sample, sample_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """To the main checkout's environment, once there is one; what the worktree already holds stays, and nothing is
    built."""
    link, main_venv = sample_worktree / ".sph" / "venv", sample.main / ".sph" / "venv"
    assert he.main(["--link", str(sample_worktree)]) == 0
    assert not os.path.lexists(link)
    main_venv.mkdir(parents=True)
    assert he.main(["--link", str(sample_worktree)]) == 0
    assert link.is_symlink() and link.resolve() == main_venv.resolve()
    link.unlink()
    link.symlink_to(sample.root / "elsewhere")
    assert he.main(["--link", str(sample_worktree)]) == he.main(["--link", str(sample.main)]) == 0
    assert os.readlink(link) == str(sample.root / "elsewhere") and not main_venv.is_symlink()
    assert fakes.calls == []


@pytest.mark.parametrize("case", ["no-main-checkout", "in-the-way"])
def test_a_link_that_cannot_be_made_is_said(
    he: Any, sample: Sample, sample_worktree: Path, tmp_path: Path, case: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (sample.main / ".sph" / "venv").mkdir(parents=True)
    tree = tmp_path / "alone" if case == "no-main-checkout" else sample_worktree
    if case == "in-the-way":
        shutil.rmtree(tree / ".sph")
        (tree / ".sph").write_text("a file\n", encoding="utf-8")
    else:
        tree.mkdir()
    assert he.main(["--link", str(tree)]) == 1
    out, err = capsys.readouterr()
    [line] = err.splitlines()
    assert out == "" and line.startswith("error: ") and str(tree) in line


def test_the_cli_needs_a_mode(he: Any) -> None:
    with pytest.raises(SystemExit) as caught:
        he.main(["--lint"])
    assert caught.value.code == 2


@pytest.mark.many_files("a real environment, which venv fills")
def test_a_module_of_the_project_is_not_run(he: Any, sample: Sample, hostile_project: Path) -> None:
    """The real ``venv`` and ``pip``, offline, on the running Python, as the CI does: the main checkout's own copy of the
    module, an empty requirements file. The build is run from the root of a project that has modules of these names, where ``python -m`` looks first."""
    scripts = sample.main / "SPHarness" / "scripts"
    scripts.mkdir(parents=True)
    for name in ("harness_env.py", ".python-version", "project_settings.py", "processes.py"):
        shutil.copy2(HARNESS_SCRIPTS / name, scripts / name)
    (scripts / "requirements.txt").write_text("", encoding="utf-8")
    for trap in (sample.main / "pip.py", sample.main / "venv.py", hostile_project / "pip.py"):
        trap.write_text("raise SystemExit('a module of the project was run')\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(scripts / "harness_env.py"), "--setup"],
        cwd=str(sample.main),
        env={**os.environ, "GITHUB_ACTIONS": "true"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    python = sample.main / ".sph" / "venv" / "bin" / "python"
    assert os.access(python, os.X_OK)
    command = he.command(sample.main, "-m", "pip", "--version")
    shown = subprocess.run(command, cwd=sample.main, capture_output=True, text=True, check=False)
    assert shown.returncode == 0 and shown.stdout.startswith("pip "), shown.stdout + shown.stderr
    # The project's environment is the one that is left as it was: the same start, not isolated.
    assert subprocess.run([str(python), *command[4:]], cwd=sample.main, capture_output=True, check=False).returncode


# --------------------------------------------------------------------------- #
# The re-run on the harness's interpreter
# --------------------------------------------------------------------------- #


class Exec(Exception):
    """``os.execv`` was called: the re-run."""


def test_a_package_that_imports_needs_no_rerun(he: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_harness_python(tmp_path, "#!/bin/sh\nexit 0\n")
    monkeypatch.setattr(he.os, "execv", lambda *_: pytest.fail("no re-run"))
    assert he.reach("json", tmp_path) is None


@pytest.mark.parametrize(("name", "explained"), [("jinja2", True), ("render_agents", False)], ids=["package", "other"])
def test_explain_names_the_environment_for_the_package_only(
    he: Any, tmp_path: Path, name: str, explained: bool
) -> None:
    """An ImportError of the package the re-run could not reach is the missing environment."""
    exc = ImportError("No module named x", name=name)
    assert he.explain(exc, "jinja2", tmp_path) == (harness_missing(tmp_path) if explained else str(exc))


def _script(tree: Path, name: str, code: str) -> Path:
    """The script ``name`` of ``tree``, beside a copy of ``harness_env.py``."""
    scripts = tree / "SPHarness" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    shutil.copy2(HARNESS_SCRIPTS / "harness_env.py", scripts / "harness_env.py")
    script = scripts / name
    script.write_text(code, encoding="utf-8")
    return script


def test_a_real_rerun_lands_on_the_environment_and_stops_there(tmp_path: Path) -> None:
    """A real venv without the package: the script re-runs once on it, through the worktree's link, then says the
    message."""
    tree = tmp_path / "tree"
    tool = _script(
        tree,
        "tool.py",
        "import sys\n"
        "import harness_env\n"
        "print('run on', sys.prefix, sys.argv[1:])\n"
        "missing = harness_env.reach('no_such_package_anywhere')\n"
        "print(missing)\n",
    )
    built = tmp_path / "built"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(built)], check=True)
    (tree / ".sph").mkdir()
    (tree / ".sph" / "venv").symlink_to(built)
    result = subprocess.run([sys.executable, str(tool), "x"], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 3, lines
    assert Path(lines[1].split()[2]).resolve() == built.resolve()
    assert lines[1].endswith("['x']")
    assert lines[2] == harness_missing(tree)


def test_a_rerun_that_still_lacks_the_package_stops(tmp_path: Path) -> None:
    """The interpreter of ``.sph/venv`` is a wrapper of another Python: its prefix never says that the script was re-run.
    The script bounds itself, so that a loop leaves no process."""
    tree = tmp_path / "tree"
    write_harness_python(tree)
    starts = tmp_path / "starts"
    tool = _script(
        tree,
        "tool.py",
        "import sys\n"
        "import harness_env\n"
        "with open(sys.argv[1], 'a+') as starts:\n"
        "    starts.write('start\\n')\n"
        "    starts.seek(0)\n"
        "    if len(starts.readlines()) == 3:\n"
        "        sys.exit('started again without end')\n"
        "print(harness_env.reach('no_such_package_anywhere'))\n",
    )
    result = subprocess.run([sys.executable, str(tool), str(starts)], capture_output=True, text=True, check=False)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == harness_missing(tree) + "\n"
    assert len(starts.read_text().splitlines()) == 2


def test_what_a_rerun_starts_is_put_on_the_environment_too(tmp_path: Path) -> None:
    """What says that a script was re-run stays with it: a script that it starts has its own re-run."""
    tree = tmp_path / "tree"
    log = tmp_path / "log"
    write_harness_python(tree, first=f'echo "$3" >> "{log}"')
    reach = "import harness_env\nharness_env.reach('no_such_package_anywhere')\n"
    second = _script(tree, "second.py", reach)
    first = _script(
        tree,
        "first.py",
        f"{reach}import subprocess, sys\nsubprocess.run([sys.executable, {str(second)!r}], check=True)\n",
    )
    # The timeout ends a script that starts itself again without end: its process id never changes.
    result = subprocess.run([sys.executable, str(first)], capture_output=True, text=True, check=False, timeout=30)
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [str(first), str(second)]


def test_a_rerun_in_a_hostile_project(tmp_path: Path, hostile_project: Path) -> None:
    """Started by another Python, which has the project's variables, the script is started again without them."""
    tree = tmp_path / "tree"
    write_harness_python(tree)
    tool = _script(
        tree,
        "tool.py",
        "import harness_env\nharness_env.reach('no_such_package_anywhere')\nimport yaml\nprint(yaml.__file__)\n",
    )
    result = subprocess.run([sys.executable, str(tool)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert not Path(result.stdout.strip()).is_relative_to(hostile_project)


def test_a_run_of_the_tests_on_a_python_without_the_packages_ends_at_once(tmp_path: Path, harness_alone: Path) -> None:
    """An interpreter that has the packages in the home directory only: pytest starts on it, but the tests move ``HOME``,
    and the scripts that they start would lack the packages."""
    import gate_helpers  # type: ignore[import-not-found]
    import jinja2

    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", "--without-pip", str(venv)], check=True)
    python = str(venv / "bin" / "python")
    env = {**os.environ, "PYTHONUSERBASE": str(tmp_path / "home")}

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([python, *args], cwd=harness_alone, env=env, capture_output=True, text=True, check=False)

    user_site = Path(run("-c", "import site; print(site.getusersitepackages())").stdout.strip())
    user_site.parent.mkdir(parents=True)
    user_site.symlink_to(Path(jinja2.__file__).parents[1])
    packages = ("-c", "import jinja2, yaml")
    assert run(*packages).returncode == 0
    if run("-s", *packages).returncode == 0:
        pytest.skip("the base Python holds the packages itself")
    result = run(
        *("-B", "-m", "pytest", "-p", "no:cacheprovider"),
        *(*gate_helpers.HARNESS_SETTINGS, gate_helpers.HARNESS_CONFCUTDIR),
        f"{gate_helpers.HARNESS_TESTS}/test_harness_env.py::test_any_python3_parses_the_module",
    )
    output = result.stdout + result.stderr
    assert result.returncode == 2, output
    for part in (python, str(harness_alone / ".sph" / "venv" / "bin" / "python"), SETUP):
        assert part in output


# --------------------------------------------------------------------------- #
# The command to type, and a script started outside the environment
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("where", "given", "launcher", "script"),
    [
        (".", "SPHarness/scripts/tool.py", "SPHarness/sph", "SPHarness/scripts/tool.py"),
        ("SPHarness", "{tree}/SPHarness/scripts/tool.py", "{tree}/SPHarness/sph", "{tree}/SPHarness/scripts/tool.py"),
        ("SPHarness/scripts", "tool.py", "{tree}/SPHarness/sph", "{tree}/SPHarness/scripts/tool.py"),
        ("SPHarness", "scripts/tool.py", "{tree}/SPHarness/sph", "{tree}/SPHarness/scripts/tool.py"),
    ],
    ids=["from the root", "a whole path", "in its directory", "in the directory of the harness"],
)
def test_the_command_to_type(
    he: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, where: str, given: str, launcher: str, script: str
) -> None:
    """Its words, which start the script when they are pasted in a shell where the path was given; the tree has a space."""
    tree = tmp_path.resolve() / "a project"
    _script(tree, "tool.py", "import sys\nprint(sys.argv[1:])\n")
    shutil.copy(HARNESS_DIR / "sph", tree / "SPHarness")
    write_harness_python(tree)
    monkeypatch.chdir(tree / where)
    words = he.launched(given.format(tree=tree), "two words", "--an-option")
    assert words == [launcher.format(tree=tree), script.format(tree=tree), "two words", "--an-option"]
    assert he.launched(Path(words[1])) == words[:2]
    typed = subprocess.run(shlex.join(words), shell=True, capture_output=True, text=True, check=False)
    assert (typed.returncode, typed.stdout) == (0, "['two words', '--an-option']\n"), typed.stderr


def _outside(python: Path, script: Path) -> str:
    """The warning of ``script``, started by its whole path on ``python``."""
    command = shlex.join([str(script.parents[1] / "sph"), str(script)])
    return f"warning: {script} runs on {python}, outside the harness's environment — use: {command} …"


@pytest.mark.many_files("a copy of the harness's scripts, outside any repository")
def test_a_script_outside_the_environment_says_it(bare_python: Path, tmp_path: Path) -> None:
    """Once, before its re-run on the environment too, and it goes on: its JSON alone on stdout, its exit code. On the
    environment of any tree, it says nothing, by a worktree's link as well; nor does the lane check of the CI."""
    tree = _harness_copy(tmp_path / "tree")

    def run(python: Path, name: str, *args: str) -> tuple[int, str, list[str]]:
        command = [str(python), "-B", str(tree / "SPHarness" / "scripts" / name), *args]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        return result.returncode, result.stdout, result.stderr.splitlines()

    warning = _outside(bare_python, tree / "SPHarness" / "scripts" / "close_session.py")
    code, out, err = run(bare_python, "close_session.py")
    assert (code, json.loads(out)["closed"], err) == (2, False, [warning])

    other = tmp_path / "other"
    (other / ".sph").mkdir(parents=True)
    (other / ".sph" / "venv").symlink_to(harness_python().parents[1])
    for python in (harness_python(), other / ".sph" / "venv" / "bin" / "python"):
        assert run(python, "close_session.py") == (2, out, [])

    write_harness_python(tree)
    code, out, err = run(bare_python, "render_agents.py", "--help")
    assert code == 0 and out.startswith("usage: ")
    assert err == [_outside(bare_python, tree / "SPHarness" / "scripts" / "render_agents.py")]

    says = "outside the harness's environment"
    assert says in " ".join(run(bare_python, "verify.py", "--help")[2])
    assert says not in " ".join(run(bare_python, "verify.py", "--lane-check")[2])


def test_every_script_says_it() -> None:
    """First, under its ``__main__``: before its re-run and the imports that follow it. Not those that build the
    environment, nor the guard of each shell command, which the launcher alone starts."""
    first = {}
    for path in sorted(HARNESS_SCRIPTS.rglob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.If) and ast.unparse(node.test) == "__name__ == '__main__'":
                first.setdefault(path.name, ast.unparse(node.body[0]))
    call = "harness_env.warn_outside()"
    silent = {name for name, statement in first.items() if statement != call}
    assert silent == {"harness_env.py", "adopt.py", "setup_checkout.py", "session_guard.py", "verify.py"}
    assert first["verify.py"] == f"if '--lane-check' not in sys.argv:\n    {call}"


# --------------------------------------------------------------------------- #
# The scripts that need a package
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="session")
def bare_python(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A real interpreter that imports neither ``jinja2`` nor ``yaml``: a venv without pip."""
    venv = tmp_path_factory.mktemp("bare") / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    return venv / "bin" / "python"


def _harness_copy(root: Path) -> Path:
    """A tree holding a copy of the harness's scripts, and no ``.sph/venv``."""
    shutil.copytree(HARNESS_SCRIPTS, root / "SPHarness" / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    return root


@pytest.mark.parametrize("script", ["render_agents.py", "check_doc_drift.py"])
def test_run_without_the_package_or_the_environment_the_script_says_it(
    bare_python: Path, tmp_path: Path, script: str
) -> None:
    """The message, exit 2, no traceback: the re-run and the message come before the third-party import."""
    tree = _harness_copy(tmp_path / "tree")
    result = subprocess.run(
        [str(bare_python), str(tree / "SPHarness" / "scripts" / script), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode, result.stdout) == (2, "")
    warning = _outside(bare_python, tree / "SPHarness" / "scripts" / script)
    assert result.stderr.splitlines() == [warning, harness_missing(tree)]


def test_run_without_the_packages_or_the_environment_the_check_of_the_project_goes_on(
    bare_python: Path, harness_alone: Path
) -> None:
    """Its list is whole: the environment is missing, what needs it is skipped."""
    script = harness_alone / "SPHarness" / "scripts" / "check_project.py"
    result = subprocess.run([str(bare_python), "-B", str(script)], capture_output=True, text=True, check=False)
    assert (result.returncode, result.stderr) == (1, _outside(bare_python, script) + "\n")
    lines = result.stdout.splitlines()
    assert f"missing: the harness's environment (.sph/venv) — run: {SETUP}" in lines
    assert [line.split(" — ")[0] for line in lines if line.startswith("skipped: ")][-3:-1] == [
        "skipped: the labels of the issue forms",
        "skipped: the agents",
    ]
    assert lines[-1].endswith(" missing")


@pytest.mark.parametrize(
    ("script", "args"),
    [
        ("render_agents.py", ["--a", "b"]),
        ("check_doc_drift.py", ["--a", "b"]),
        ("check_project.py", ["--a", "b"]),
        ("release.py", ["--wait", "v1"]),
    ],
)
def test_run_without_the_package_the_script_reruns_on_the_environment(
    bare_python: Path, tmp_path: Path, script: str, args: list[str]
) -> None:
    tree = _harness_copy(tmp_path / "tree")
    log = tmp_path / "argv"
    write_harness_python(tree, f'#!/bin/sh\nprintf "%s\\n" "$@" > "{log}"\nexit 0\n')
    path = str(tree / "SPHarness" / "scripts" / script)
    result = subprocess.run([str(bare_python), path, *args], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == [*ISOLATED, path, *args]


@pytest.mark.parametrize(("module", "package"), [("render_agents", "jinja2"), ("check_doc_drift", "yaml")])
def test_imported_without_the_package_nothing_changes(
    module: str, package: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Imported as a module, the script neither re-runs nor exits: the ``ImportError`` is its caller's."""
    import harness_env  # type: ignore[import-not-found]

    monkeypatch.setattr(harness_env, "reach", lambda *_a, **_k: pytest.fail("no re-run on an import"))
    monkeypatch.setitem(sys.modules, package, None)
    monkeypatch.delitem(sys.modules, module, raising=False)
    with pytest.raises(ImportError):
        __import__(module)


def _reach(monkeypatch: pytest.MonkeyPatch, answer: str | None | type[Exception]) -> list[str]:
    """``harness_env.reach`` records its package and answers ``answer``, or raises it (the re-run)."""
    import harness_env  # type: ignore[import-not-found]

    asked: list[str] = []

    def reach(package: str, tree: Any = None) -> str | None:
        asked.append(package)
        if isinstance(answer, type):
            raise answer
        return answer

    monkeypatch.setattr(harness_env, "reach", reach)
    return asked


MISSING = "the harness's environment is missing: /x/.sph/venv/bin/python — run: " + SETUP


def _without_jinja2(monkeypatch: pytest.MonkeyPatch) -> None:
    """``import render_agents`` raises jinja2's ImportError, as when the re-run could not reach the environment."""
    monkeypatch.setitem(sys.modules, "jinja2", None)
    monkeypatch.delitem(sys.modules, "render_agents", raising=False)


def _next_step_argv(work_dir: Path) -> list[str]:
    return ["next_step.py", "--next-cmd", "create-plan", "--work-dir", str(work_dir), "--issue", "42", "--title", "T"]


def test_next_step_reruns_before_anything(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import next_step  # type: ignore[import-not-found]

    asked = _reach(monkeypatch, Exec)
    monkeypatch.setattr(next_step.task_names, "require_names", lambda *_a: pytest.fail("the re-run comes first"))
    monkeypatch.setattr(sys, "argv", _next_step_argv(tmp_path))
    with pytest.raises(Exec):
        next_step.main()
    assert asked == ["jinja2"]


def test_next_step_without_the_environment_warns_with_the_message_and_hands_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], sample_worktree: Path
) -> None:
    import json

    import harness_env  # type: ignore[import-not-found]
    import next_step  # type: ignore[import-not-found]

    _reach(monkeypatch, MISSING)
    _without_jinja2(monkeypatch)
    monkeypatch.setattr(sys, "argv", _next_step_argv(sample_worktree))
    with pytest.raises(SystemExit) as caught:
        next_step.main()
    assert caught.value.code == 0
    out, err = capsys.readouterr()
    [warning] = [line for line in err.splitlines() if "agent render failed" in line]
    assert warning.endswith(f"({harness_env.missing_message(harness_env.TREE)})")
    assert json.loads(out)["agent"] == "sph-create-plan"


def test_setup_task_builds_a_missing_environment_before_anything(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The build comes before the re-run and before anything is created; a failed one stops the
    setup with its JSON error, exit 1."""
    import json

    import harness_env  # type: ignore[import-not-found]
    import setup_task  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    order: list[str] = []
    asked = _reach(monkeypatch, Exec)

    def ensure(tree: Any = None) -> str | None:
        order.append("ensure")
        assert asked == [], "the build comes before the re-run"
        return "pip failed (exit 1): pip install"

    monkeypatch.setattr(harness_env, "ensure", ensure)
    monkeypatch.setattr(utils, "run", lambda *_a, **_k: pytest.fail("nothing is created"))
    monkeypatch.setattr(sys, "argv", ["setup_task.py", "42", "--no-worktree", "--title", "T"])
    with pytest.raises(SystemExit) as caught:
        setup_task.main()
    assert caught.value.code == 1
    assert order == ["ensure"] and asked == []
    out = json.loads(capsys.readouterr().out)
    assert out == {
        "error": "the harness's environment could not be built",
        "detail": "pip failed (exit 1): pip install",
    }


def test_setup_task_help_builds_nothing(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import harness_env  # type: ignore[import-not-found]
    import setup_task  # type: ignore[import-not-found]

    monkeypatch.setattr(harness_env, "ensure", lambda tree=None: pytest.fail("no build for --help"))
    monkeypatch.setattr(sys, "argv", ["setup_task.py", "--help"])
    with pytest.raises(SystemExit) as caught:
        setup_task.main()
    assert caught.value.code == 0
    assert capsys.readouterr().out.startswith("usage:")


def test_setup_task_reruns_before_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    import setup_task  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    asked = _reach(monkeypatch, Exec)
    monkeypatch.setattr(utils, "run", lambda *_a, **_k: pytest.fail("the re-run comes first"))
    monkeypatch.setattr(sys, "argv", ["setup_task.py", "42", "--no-worktree", "--title", "T"])
    with pytest.raises(Exec):
        setup_task.main()
    assert asked == ["jinja2"]


def test_setup_task_without_the_environment_stops_before_anything(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json

    import setup_task  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    _reach(monkeypatch, MISSING)
    monkeypatch.setattr(utils, "run", lambda *_a, **_k: pytest.fail("nothing is created"))
    monkeypatch.setattr(sys, "argv", ["setup_task.py", "42", "--no-worktree", "--title", "T"])
    with pytest.raises(SystemExit) as caught:
        setup_task.main()
    assert caught.value.code == 1
    out = json.loads(capsys.readouterr().out)
    assert out == {"error": "the harness's environment is missing", "detail": MISSING}
