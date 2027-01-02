"""Shared fixtures for the top-level ``SPHarness/tests/`` subtree.

Inserts ``SPHarness/scripts/`` onto ``sys.path`` so ``next_step``,
``launchers.phase_launch`` (etc.) can be imported as top-level modules — matching how
``next_step.py`` and ``setup_task.py`` import them at runtime — and cuts the
tests off from the machine they run on: its sessions, its ``gh``, its settings
of git.

Robustness: module purge uses
``Path.is_relative_to`` rather than naive substring matching so an
unrelated module whose ``__file__`` happens to contain the
``SPHarness/scripts/`` substring is not accidentally evicted. The
``sys.path`` removal is also guarded so a sibling fixture that
already popped the entry can't raise ``ValueError`` here.
"""

from __future__ import annotations

import copy
import itertools
import json
import os
import re
import select
import shutil
import site
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import venv
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests import _fake_claude, _reads, _time_limit
from SPHarness.tests._in_process import Machine
from SPHarness.tests._paths import (
    HARNESS_DIR,
    HARNESS_PYTEST_INI,
    HARNESS_SCRIPTS,
    HARNESS_TESTS,
    harness_relative,
    no_project,
)
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_PATHS,
    SAMPLE_PREFIX,
    SAMPLE_SETTINGS,
    SMALL,
    Sample,
    built_state,
    clear_git_variables,
    copy_state,
    let_them_go,
    make_sample,
    read_only_state,
    run_directory,
    use_states,
)

# Each test has a limit of time.
pytest_runtest_protocol = _time_limit.pytest_runtest_protocol

# One record of reads per test of this process: a child that outlives its test never writes in the next one's.
_RECORDS = itertools.count()


def pytest_configure(config: pytest.Config) -> None:
    """The run ends at once on an interpreter that does not give the harness's packages to the scripts that the tests
    start: they move ``HOME``, so packages of the home directory (which ``-s`` leaves out) do not reach those scripts."""
    if hasattr(config, "workerinput"):  # an xdist worker: the main process has checked
        return
    import harness_env  # type: ignore[import-not-found]  # _sample.py put SPHarness/scripts on sys.path

    command = [sys.executable, "-s", "-c", f"import {', '.join(harness_env.PACKAGES)}"]
    if subprocess.run(command, capture_output=True, check=False).returncode == 0:
        return
    pytest.exit(
        f"{sys.executable} does not give {' and '.join(harness_env.PACKAGES)} to the scripts started by the harness's tests. "
        f"Run the tests on {harness_env.interpreter(harness_env.TREE)}; to build or update it: {harness_env.SETUP}",
        returncode=2,
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """A test marked ``project_check`` is skipped when no project is around the harness."""
    reason = no_project()
    if reason is None:
        return
    for item in items:
        if item.get_closest_marker("project_check") is not None:
            item.add_marker(pytest.mark.skip(reason=reason))


@pytest.fixture(scope="session", autouse=True)
def _shared_states(tmp_path_factory: pytest.TempPathFactory) -> None:
    """The shared states of the run (``SPHarness/tests/_sample.py``) live in its directory: each is built inside the
    first test that needs it, never here."""
    use_states(run_directory(tmp_path_factory))


@pytest.hookimpl(tryfirst=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    """Before the main process of pytest, once its workers have no more test, deletes the directory of the run. That one is
    in pytest's own object, with no other way to it here: a fixture would run in the workers alone."""
    if hasattr(session.config, "workerinput"):  # an xdist worker: the others may still read the states
        return
    run = getattr(getattr(session.config, "_tmp_path_factory", None), "_basetemp", None)
    if run is not None:
        let_them_go(run)


@pytest.fixture(scope="session")
def _recorder(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """This process and every Python that a test starts record the files of the harness that they read
    (``SPHarness/tests/_reads.py``); the directory of the records. By ``PYTHONPATH``, but for a process that ignores it,
    started on :func:`harness_python`."""
    directory = tmp_path_factory.mktemp("recorder")
    _reads.for_children(directory)
    _reads.install()
    # Not the tests' own `monkeypatch`, which some undo midway.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTHONPATH", str(directory), prepend=os.pathsep)
        yield directory


@pytest.fixture(autouse=True)
def _reads_are_listed(request: pytest.FixtureRequest, _recorder: Path) -> Iterator[None]:
    """A test that read a file of the harness for which neither ``harness_select.READERS`` nor ``LEFT_TO_CI`` lists its
    module fails: a change of that file would not select it, and nobody would know."""
    record = _recorder / f"reads-{next(_RECORDS)}"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv(_reads.VARIABLE, str(record))
        yield
    read = _reads.read(record)
    if not read:
        return
    import harness_select  # type: ignore[import-not-found]  # _sample.py put SPHarness/scripts on sys.path

    # Its file, not its name: pytest starts the name above the project when the project's root is a package too.
    module = harness_relative(Path(request.module.__file__).resolve())
    places = {path: harness_select.readers(path) for path in read}
    unlisted = [
        path
        for path, readers in places.items()
        if readers is not None and module not in readers | harness_select.left_to_ci(path)
    ]
    if unlisted:
        pytest.fail(
            f"{module} reads {', '.join(unlisted)}, and the list of who reads what does not say so: add it in READERS, "
            "in SPHarness/scripts/harness_select.py, to a place that covers the file",
            pytrace=False,
        )


# How many files and directories a test may leave in its ``tmp_path``. A count, for a time depends on the machine.
FILES = 300
_PASSED = pytest.StashKey[bool]()


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    report = yield
    if report.when == "call":
        item.stash[_PASSED] = report.passed
    return report


@pytest.fixture(autouse=True)
def _few_files(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[None]:
    """A test that passed and leaves more than :data:`FILES` files and directories in its ``tmp_path`` ends in an error,
    unless it carries the marker ``many_files``, which says why it needs them."""
    marker = request.node.get_closest_marker("many_files")
    if marker is not None and not (
        len(marker.args) == 1 and isinstance(marker.args[0], str) and marker.args[0].strip()
    ):
        pytest.fail('the marker many_files says why the test needs them: many_files("<why>")', pytrace=False)
    yield
    if marker is not None or not request.node.stash.get(_PASSED, False):
        return
    held: Counter[str] = Counter()
    for directory, dirs, files in os.walk(tmp_path):
        inside = Path(directory).relative_to(tmp_path).parts
        for depth in range(min(len(inside), 3) + 1):
            held["/".join(inside[:depth]) or "."] += len(dirs) + len(files)
    if held["."] > FILES:
        most = ", ".join(f"{name} ({count})" for name, count in held.most_common(8) if name != ".")
        pytest.fail(
            f"the test leaves {held['.']} files and directories in its tmp_path, and the limit is {FILES}. Most of them "
            f'are in: {most}. Make it lighter (SPHarness/docs/harness-tests.md, "A light test"), or say why it needs '
            'them: @pytest.mark.many_files("<why>")',
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _temp_dir_is_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What a script writes to the temp dir (the launcher's helper script) lands in ``tmp_path``.

    ``TMPDIR`` covers the scripts run as subprocesses; clearing the cached
    ``tempfile.tempdir`` makes the in-process ``gettempdir()`` read it too.
    """
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr(tempfile, "tempdir", None)


@pytest.fixture(autouse=True)
def _working_directory_is_temporary(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test runs in a fresh empty directory, outside any repository.

    Code that finds its repository from the process's working directory reads
    no checkout: a test that needs one builds a sample and moves into it. The
    directory is not ``tmp_path``, so what a script writes to its working
    directory stays out of the test's own tree. Function scope: module code,
    collection, and fixtures of a wider scope keep the invocation's working
    directory.
    """
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))


@pytest.fixture(autouse=True)
def _add_harness_scripts_to_syspath() -> Iterator[None]:
    """Make the ``SPHarness/scripts`` modules importable as top-level."""
    added = False
    path_str = str(HARNESS_SCRIPTS)
    # ``HARNESS_SCRIPTS`` is already resolved (``SPHarness/tests/_paths.py``), so
    # the per-module path comparison is symmetric with the fixture's setup.
    scripts_resolved = HARNESS_SCRIPTS
    if path_str not in sys.path:
        sys.path.insert(0, path_str)
        added = True

    # Snapshot modules originating from SPHarness/scripts/ so we can purge them
    # after the test and avoid cross-test pollution from module-level
    # state. A module imported before this fixture, when the tests are
    # collected, stays loaded.
    before = set(sys.modules)
    try:
        yield
    finally:
        new = set(sys.modules) - before
        for name in new:
            mod = sys.modules.get(name)
            mod_file = getattr(mod, "__file__", None)
            if not mod_file:
                continue
            # Resolve the module path and use ``is_relative_to`` so a
            # naive substring match can't evict unrelated modules
            # whose path happens to contain the harness's scripts path
            # string.
            try:
                mod_path = Path(mod_file).resolve()
            except OSError, RuntimeError:
                continue
            if mod_path.is_relative_to(scripts_resolved):
                sys.modules.pop(name, None)
        # Guard the removal in case a parallel fixture already popped
        # the entry — without the guard, ``list.remove`` raises
        # ``ValueError`` and aborts teardown.
        if added and path_str in sys.path:
            sys.path.remove(path_str)


@pytest.fixture(autouse=True)
def _task_names_without_reads(
    request: pytest.FixtureRequest, _add_harness_scripts_to_syspath: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The process's project is forgotten, and the in-process ``task_names.names`` answers the
    sample project's names (``SPHarness/tests/_sample.py``) with no git command and no file read — unless the test
    carries the marker ``real_task_names``.

    The many tests that replace ``subprocess.run`` with a fake that refuses an unexpected git command stay
    as they are. A script a test runs as a subprocess reads the settings of the repository it runs in, a
    sample.
    """
    import task_names  # type: ignore[import-not-found]

    monkeypatch.setattr(task_names, "_project", None)
    if request.node.get_closest_marker("real_task_names") is None:
        monkeypatch.setattr(task_names, "names", lambda where=None, *, main=None: task_names.TaskNames(SAMPLE_PREFIX))


@pytest.fixture(autouse=True)
def _task_base_without_reads(
    request: pytest.FixtureRequest, _add_harness_scripts_to_syspath: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The in-process ``task_base.setting`` answers the sample project's base with no file read
    and no git command — unless the test carries the marker ``real_task_base``. A script run as a subprocess
    reads the settings of the repository it runs in, a sample."""
    if request.node.get_closest_marker("real_task_base") is None:
        import task_base  # type: ignore[import-not-found]

        monkeypatch.setattr(task_base, "setting", lambda main, names: SAMPLE_BASE)


@pytest.fixture(autouse=True)
def _change_set_forgotten(_add_harness_scripts_to_syspath: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """What ``change_set`` remembers for its process, the base and the labels of a task, is forgotten: a test module that
    imports a script when it is collected keeps ``change_set`` loaded from one test to the next."""
    import change_set  # type: ignore[import-not-found]

    monkeypatch.setattr(change_set, "_GATE_BASE", None)
    monkeypatch.setattr(change_set, "_LABELS", {})


@pytest.fixture(autouse=True)
def _places_forgotten(_add_harness_scripts_to_syspath: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """What ``project_settings`` remembers for its process, where the directories are in git, is forgotten, as
    :func:`_change_set_forgotten` does."""
    import project_settings  # type: ignore[import-not-found]

    monkeypatch.setattr(project_settings, "_PLACES", {})


@pytest.fixture(autouse=True)
def _paths_without_reads(
    request: pytest.FixtureRequest, _add_harness_scripts_to_syspath: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The in-process ``project_settings.paths`` answers the sample project's paths for every tree, with no
    file read — unless the test carries the marker ``real_paths``. A script run as a subprocess reads the settings of
    the tree it runs on, a sample."""
    if request.node.get_closest_marker("real_paths") is None:
        import project_settings  # type: ignore[import-not-found]

        monkeypatch.setattr(
            project_settings, "paths", lambda tree, reserved=(), shippable=(): copy.deepcopy(SAMPLE_PATHS)
        )


@pytest.fixture(autouse=True)
def _no_harness_build(
    request: pytest.FixtureRequest, _add_harness_scripts_to_syspath: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The in-process ``harness_env.ensure`` builds nothing and answers ready — unless the test
    carries the marker ``real_harness_build``. ``setup_task.main`` calls it: no test installs packages."""
    if request.node.get_closest_marker("real_harness_build") is None:
        import harness_env  # type: ignore[import-not-found]

        monkeypatch.setattr(harness_env, "ensure", lambda tree=None: None)


@pytest.fixture(autouse=True)
def _no_download(monkeypatch: pytest.MonkeyPatch) -> None:
    """No process of a test downloads a package, nor a Python, whose tool comes from ``pip``: a setup that would do it
    fails."""
    monkeypatch.setenv("PIP_NO_INDEX", "1")


@pytest.fixture(scope="session")
def harness_alone(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A temporary directory that holds a copy of ``SPHarness/`` and nothing else: the root for a test of the harness's
    own files that needs one. Shared by the tests of a run: read it, never write to it."""
    import gate_helpers  # type: ignore[import-not-found]  # _sample.py put SPHarness/scripts on sys.path

    root = tmp_path_factory.mktemp("harness-alone")
    gate_helpers.copy_harness(HARNESS_DIR, root)
    return root


@pytest.fixture
def small_harness(tmp_path: Path) -> Path:
    """The root of a harness of its own, to run by :func:`run_small_harness`: the scripts, the pytest settings and the
    conftest with its helpers. It has no test module: the test writes them."""
    root = tmp_path / "small"
    tests = root / "SPHarness" / "tests"
    shutil.copytree(HARNESS_SCRIPTS, root / "SPHarness" / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    tests.mkdir()
    (root / "SPHarness" / "__init__.py").touch()
    shutil.copy(HARNESS_PYTEST_INI, root / "SPHarness")
    for name in (
        "__init__.py",
        "_fake_claude.py",
        "_in_process.py",
        "_paths.py",
        "_reads.py",
        "_sample.py",
        "_time_limit.py",
        "conftest.py",
    ):
        shutil.copy(HARNESS_TESTS / name, tests)
    return root


def run_small_harness(root: Path) -> subprocess.CompletedProcess[str]:
    """Run the tests of the small harness ``root`` as ``verify.py`` does, in one process and by their order."""
    import gate_helpers  # type: ignore[import-not-found]
    import harness_env  # type: ignore[import-not-found]

    command = [sys.executable, *harness_env.OPTIONS, "-m", "pytest"]
    command += [*gate_helpers.HARNESS_SETTINGS, gate_helpers.HARNESS_CONFCUTDIR, "-v"]
    return subprocess.run(
        [*command, "-p", "no:cacheprovider", gate_helpers.HARNESS_TESTS],
        cwd=root,
        env={**os.environ, "COLUMNS": "500"},
        capture_output=True,
        text=True,
        check=False,
    )


def shared_sample(
    name: str, build: Callable[[Sample], None], root: Path, monkeypatch: pytest.MonkeyPatch, **given: Any
) -> Sample:
    """The sample made with ``given``, then changed by ``build``, once per run under ``name``, and copied under
    ``root``."""
    state = built_state(name, lambda work: build(make_sample(work, monkeypatch, **given)))
    env = copy_state(state, root, monkeypatch)
    return Sample.at(root.resolve(), env, {**SAMPLE_SETTINGS, **given.get("settings", {})})


@pytest.fixture
def sample(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    """The sample project, built under ``<tmp>/sample`` (``SPHarness/tests/_sample.py``), with its worktree when the test
    takes it too (:func:`sample_worktree`)."""
    if "sample_worktree" not in request.fixturenames:
        return make_sample(tmp_path / "sample", monkeypatch)

    def build(sample: Sample) -> None:
        sample.git("worktree", "add", "-q", "-b", "feature", str(sample.root / "wt"))

    return shared_sample("sample-worktree", build, tmp_path / "sample", monkeypatch)


@pytest.fixture
def writes() -> None:
    """The test writes in its repository, and has a copy of its own, where the others of its module share one that nothing
    can write in: a fixture that gives either looks for this one in the names of the test's."""


@pytest.fixture
def still_sample(monkeypatch: pytest.MonkeyPatch) -> Sample:
    """The sample project, one for all the tests that only read it: nothing can be written there."""

    def build(work: Path) -> None:
        make_sample(work, monkeypatch)

    return Sample.at(*read_only_state(built_state("still-sample", build), monkeypatch), dict(SAMPLE_SETTINGS))


@pytest.fixture
def sample_worktree(sample: Sample) -> Path:
    """A worktree of the sample, ``<sample root>/wt``, on ``feature``: a branch that is not a task branch, so a
    script run there looks up no issue."""
    return sample.root / "wt"


# --------------------------------------------------------------------------- #
# No test reaches a real session, the real sessions directory, GitHub or the developer's settings of git
# --------------------------------------------------------------------------- #

SESSION_VARIABLES = (
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_BRIDGE_SESSION_ID",
    "CLAUDE_PROJECT_DIR",
    "CLAUDE_JOB_DIR",
    "CLAUDE_PID",
    "SPH_PHASE_ACCOUNT",
)
_FAKE_GH = """#!/bin/sh
echo "the harness's tests reach no GitHub: this test needs a gh of its own (gh $*)" >&2
exit 1
"""


# The first line of a fake that is a Python program. `-S`: no package is read, coverage's start in each process included,
# which would cost ten times what the fake does.
_FAKE = f"#!{sys.executable} -S"
_FAKE_DOCKER = f'''{_FAKE}
"""The docker of the harness's tests: it answers nothing until a test gives it a directory, where it logs its calls and
keeps a file for each container, from its start until it ends by itself or is removed."""
import json, os, pathlib, sys, time

where = os.environ.get("SPH_FAKE_DOCKER")
if not where:
    sys.exit("the harness's tests reach no Docker: this test needs the fixture fake_docker")
where, args = pathlib.Path(where), sys.argv[1:]
with open(where / "calls.jsonl", "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")
says = json.loads((where / "says.json").read_text(encoding="utf-8"))
if args[0] == "rm":
    container = where / "containers" / args[-1]
    if container.exists():
        container.unlink()
        print(args[-1])
    sys.exit(0)
given = sys.stdin.buffer.read() if args[0] in ("run", "build") else b""
probe = args[0] == "run" and args[-2:] == ["true", "sh"]
container = where / "containers" / args[args.index("--name") + 1] if args[0] == "run" else None
if container:
    container.touch()
step = says.get("start" if probe else args[0], {{}})
if not probe and args[0] in ("run", "build"):
    (where / (args[0] + ".tar")).write_bytes(given)
    (where / (args[0] + ".started")).touch()
time.sleep(step.get("sleep", 0))
if step.get("killed"):
    os.kill(os.getpid(), 9)
if container:
    container.unlink(missing_ok=True)
if "error" in step:
    print(step["error"], file=sys.stderr)
sys.exit(step.get("exit", 0))
'''


@pytest.fixture(scope="session")
def _fake_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The directory of the fake ``claude``, ``gh`` and ``docker``, which a test's own comes before on ``PATH``."""
    bin_dir = tmp_path_factory.mktemp("fake-bin")
    write_step(bin_dir, "docker", _FAKE_DOCKER)
    program = Path(_fake_claude.__file__).read_text(encoding="utf-8")
    write_step(bin_dir, "claude", f"{_FAKE}\n{program}")
    write_step(bin_dir, "gh", _FAKE_GH)
    return bin_dir


@pytest.fixture
def unmeasured(monkeypatch: pytest.MonkeyPatch) -> None:
    """The scripts that the test starts are not measured, which costs more than most of them do: for a test that proves a
    shell script, or that scripts follow one another, when their lines are measured in tests of their own."""
    monkeypatch.delenv("COVERAGE_PROCESS_CONFIG", raising=False)


@pytest.fixture(scope="session", autouse=True)
def _no_git_settings(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Git reads none of the developer's settings, their ignored files and attributes included; a test that needs
    settings gives its own."""
    config = tmp_path_factory.mktemp("git") / "gitconfig"
    # Without the first two, git reads `ignore` and `attributes` of `~/.config/git`. The project checks run git on the
    # checkout itself, which may be another user's, in a container: the developer's own setting would say it is safe.
    ignored = "[core]\n\texcludesFile = /dev/null\n\tattributesFile = /dev/null\n[safe]\n\tdirectory = *\n"
    config.write_text(ignored + SMALL, encoding="utf-8")
    # Not the tests' own `monkeypatch`, which some undo midway.
    with pytest.MonkeyPatch.context() as patch:
        clear_git_variables(patch)
        patch.setenv("GIT_CONFIG_GLOBAL", str(config))
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        yield


@pytest.fixture(autouse=True)
def _no_real_sessions(
    _fake_bin: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``claude`` and ``gh`` are fakes first on ``PATH``, the sessions directory and Claude Code's configuration
    directory are temporary, the session variables are unset.

    All through the environment, so that a script a test starts inherits it.
    """
    monkeypatch.setenv("PATH", f"{_fake_bin}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("SPH_FAKE_CLAUDE_OWNER", str(os.getpid()))
    monkeypatch.setenv("SPH_SESSIONS_DIR", str(tmp_path_factory.mktemp("sph-sessions-dir")))
    # The conversations that Claude Code keeps: none of the developer's is read.
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path_factory.mktemp("claude-config-dir")))
    for name in (*SESSION_VARIABLES, "SPH_FAKE_DOCKER", "SPH_TESTS_IN"):
        monkeypatch.delenv(name, raising=False)
    for name in ("SPH_FAKE_CLAUDE_LOG", "SPH_FAKE_CLAUDE_AGENTS", "SPH_FAKE_CLAUDE_RM_FAIL", "SPH_FAKE_CLAUDE_BG",
                 "SPH_FAKE_CLAUDE_RUNS", "SPH_FAKE_CLAUDE_AUTH"):  # fmt: skip
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(scope="session", autouse=True)
def _run_verify_lock(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Under the lock of each test (``_own_verify_lock``), one of the run: a test that undoes its patches finds it,
    never the machine's."""
    # Not the tests' own `monkeypatch`, which some undo midway.
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SPH_VERIFY_LOCK", str(tmp_path_factory.mktemp("verify_lock") / "verify.lock"))
        patch.delenv("SPH_VERIFY_LOCK_HELD", raising=False)
        yield


@pytest.fixture(autouse=True)
def _own_verify_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The machine's lock of the heavy runs of ``verify.py`` is a file of the test, and no ancestor holds it.

    Through the environment, so that a ``verify.py`` a test starts inherits it; a file per test, so that the tests
    of a parallel run never wait for each other, nor for the run that started them.
    """
    monkeypatch.setenv("SPH_VERIFY_LOCK", str(tmp_path / "verify.lock"))
    monkeypatch.delenv("SPH_VERIFY_LOCK_HELD", raising=False)


# How often a run that a test starts tries again to have the lock, in seconds.
LOCK_INTERVAL = 0.05
_LOCK_HOLDER = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import verify_lock
verify_lock.INTERVAL = float(sys.argv[5])
with verify_lock.turn(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4])):
    print("held", flush=True)
    sys.stdin.read()
"""


class LockHolder:
    """Another run that holds the test's lock of the heavy runs, among ``at_once``, from its own process, until released
    or killed. One that ``waits`` is given back before it has its turn, once it has said that it waits."""

    def __init__(self, mode: str, tree: str, at_once: int, waits: bool) -> None:
        self.process = subprocess.Popen(
            [sys.executable, "-c", _LOCK_HOLDER, str(HARNESS_SCRIPTS), mode, tree, str(at_once), str(LOCK_INTERVAL)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.pid = self.process.pid
        self.waiting = ""
        if waits:
            assert self.process.stderr is not None
            self.waiting = self.process.stderr.readline()
            assert self.waiting, "the holder did not wait"
        else:
            self.has_its_turn()

    def has_its_turn(self) -> None:
        """Wait until the holder has the lock."""
        assert self.process.stdout is not None
        assert self.process.stdout.readline() == "held\n", "the holder could not take the lock"

    def still_waits(self) -> bool:
        """Whether the holder has not had its turn during several of its tries."""
        assert self.process.stdout is not None
        return not select.select([self.process.stdout], [], [], 10 * LOCK_INTERVAL)[0]

    def release(self) -> None:
        """End the holder's turn: it frees the lock and exits."""
        if self.process.returncode is None:
            assert self.process.stdin is not None
            self.process.stdin.close()
            self.process.wait()

    def kill(self) -> None:
        """Kill the holder (``SIGKILL``): it frees nothing itself."""
        self.process.kill()
        self.process.wait()


@pytest.fixture
def lock_holder() -> Iterator[Callable[..., LockHolder]]:
    """Start a :class:`LockHolder` of the test's lock, named by its mode and tree; each is killed at the end."""
    holders: list[LockHolder] = []

    def start(
        mode: str = "--full", tree: str = "/another/tree", at_once: int = 1, *, waits: bool = False
    ) -> LockHolder:
        holders.append(LockHolder(mode, tree, at_once, waits))
        return holders[-1]

    yield start
    for holder in holders:
        if holder.process.poll() is None:
            holder.kill()
        for stream in (holder.process.stdin, holder.process.stdout, holder.process.stderr):
            if stream is not None:
                stream.close()


class FakeDocker:
    """The fake ``docker`` of a test: a Docker that serves, with no image yet."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        (directory / "containers").mkdir()
        self.says(image={"exit": 1})

    def says(self, **steps: dict[str, Any]) -> None:
        """How it answers, by command, ``start`` being the container that is started for nothing: a time to ``sleep``,
        then an ``error`` on stderr and an ``exit`` code, or ``killed``, the client alone; without them, it passes."""
        (self.directory / "says.json").write_text(json.dumps(steps), encoding="utf-8")

    def calls(self) -> list[list[str]]:
        log = self.directory / "calls.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    def runs(self) -> list[list[str]]:
        """The calls that ran tests."""
        return [call for call in self.calls() if call[0] == "run" and call[-2:] != ["true", "sh"]]

    def started(self) -> bool:
        """Whether a container that runs tests was started."""
        return (self.directory / "run.started").exists()

    def containers(self) -> list[str]:
        return sorted(path.name for path in (self.directory / "containers").iterdir())

    def given(self, command: str) -> list[str]:
        """The names of the files that ``run`` or ``build`` last received, in the archive on its input."""
        with tarfile.open(self.directory / f"{command}.tar") as archive:
            return archive.getnames()


@pytest.fixture
def fake_docker(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> FakeDocker:
    directory = tmp_path_factory.mktemp("fake-docker")
    monkeypatch.setenv("SPH_FAKE_DOCKER", str(directory))
    return FakeDocker(directory)


class FakeClaude:
    """What the fake ``claude`` on ``PATH`` answers, and the calls it received."""

    def __init__(self, directory: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self._log = directory / "claude-calls.jsonl"
        self._agents = directory / "claude-agents.json"
        self._monkeypatch = monkeypatch
        self._runs = directory
        monkeypatch.setenv("SPH_FAKE_CLAUDE_LOG", str(self._log))

    def script(self, **steps: list[dict]) -> None:
        """What the ``claude -p`` runs do, by name: ``usage``, ``probe``, ``keyed`` and ``subscription`` — the runs
        of an agent, one agent's alone under ``"keyed:<agent>"``, its second one under ``"keyed:<agent>@2"`` —, and a
        phase's turns, ``phase`` and ``resume``, one mode's alone under ``"phase:<mode>"``. A step is an event to print as JSON, or ``{"text": …}``,
        ``{"sleep": <s>}``, ``{"until": <path>}`` (until that file is there), ``{"exit": <code>}``, ``{"together": <runs to wait for>}``, ``{"init": <mode or
        null>}`` (a phase's first event, ``null`` for the mode asked; its ``"pays"``, when given, is the
        ``apiKeySource``) or ``{"say": <text>}`` (an answer)."""
        (self._runs / "script.json").write_text(json.dumps(steps), encoding="utf-8")
        self._monkeypatch.setenv("SPH_FAKE_CLAUDE_RUNS", str(self._runs))

    def runs(self) -> list[dict]:
        """The ``claude -p`` runs started: ``name``, ``args``, ``cwd``, ``pid``, ``stdin``, ``group`` (its process
        session), ``wait`` (its ceiling of the background waits), ``account`` (the one its environment names),
        ``background`` (what its environment says of the background tasks), and ``settings`` (its ``path``, ``mode`` and
        ``data`` at the start of the run)."""
        log = self._runs / "runs.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []

    def agents(self, answer: object) -> None:
        """``claude agents`` prints ``answer``: JSON for anything but a string, printed as it is."""
        self._agents.write_text(answer if isinstance(answer, str) else json.dumps(answer), encoding="utf-8")
        self._monkeypatch.setenv("SPH_FAKE_CLAUDE_AGENTS", str(self._agents))

    def background(self, session: str) -> None:
        """``claude --bg`` answers that it started the session ``session``; without it, it prints nothing."""
        self._monkeypatch.setenv("SPH_FAKE_CLAUDE_BG", session)

    def auth(self, answer: object) -> None:
        """``claude auth status`` prints ``answer``, JSON for anything but a string, and exits 1, as a ``claude`` that is
        logged out does; without it, it is logged in."""
        said = answer if isinstance(answer, str) else json.dumps(answer)
        self._monkeypatch.setenv("SPH_FAKE_CLAUDE_AUTH", said)

    def absent(self) -> None:
        """No ``claude`` is found. Out of ``PATH``, the fake would uncover a real one."""
        real = subprocess.run

        def run(cmd: Any, *args: Any, **kwargs: Any) -> Any:
            if cmd[0] == "claude":
                raise FileNotFoundError(2, "No such file or directory", "claude")
            return real(cmd, *args, **kwargs)

        self._monkeypatch.setattr(subprocess, "run", run)

    def fail_rm(self, *ids: str) -> None:
        self._monkeypatch.setenv("SPH_FAKE_CLAUDE_RM_FAIL", ",".join(ids))

    def calls(self) -> list[list[str]]:
        if not self._log.exists():
            return []
        return [json.loads(line) for line in self._log.read_text(encoding="utf-8").splitlines()]

    def cwds(self) -> list[str]:
        """The directory each call of :meth:`calls` ran in, in the same order."""
        log = self._log.with_name(self._log.name + ".cwd")
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


@pytest.fixture
def fake_claude(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> FakeClaude:
    return FakeClaude(tmp_path_factory.mktemp("fake-claude"), monkeypatch)


@pytest.fixture
def machine(_fake_bin: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Machine]:
    """The fake ``claude`` that the code of this process starts is played in it, on the clock of the test
    (``SPHarness/tests/_in_process.py``)."""
    machine = Machine(_fake_bin / "claude")
    monkeypatch.setattr(subprocess, "Popen", machine.popen)
    monkeypatch.setattr(os, "kill", machine.kill)
    monkeypatch.setattr(os, "killpg", machine.killpg)
    yield machine
    machine.close()


# ---------------------------------------------------------------------------
# The project settings and a real main checkout
# ---------------------------------------------------------------------------


def write_settings(main: Path, content: str | bytes | dict, name: str = "settings.json") -> Path:
    """Write ``<main>/.sph/<name>``: a dict as JSON, a str as UTF-8 text, bytes as they are."""
    path = main / ".sph" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, dict):
        content = json.dumps(content)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def write_notice(main: Path, issue: int = 42, **changes: object) -> dict:
    """Leave the notice of an archived session of the sample's task ``issue`` for the next sweep of ``main``."""
    from launchers import sessions  # type: ignore[import-not-found]

    notice: dict = {
        "at": "2026-12-08T21:02:03+00:00",
        "issue": issue,
        "id": "bbbb2222",
        "phase": "implement-task",
        "title": f"SMP_{issue} sph-implem a b",
        "short_name": "a b",
        "worktree": str(main.parent / f"{main.name}-worktrees" / SAMPLE_NAMES.branch(issue)),
    }
    notice.update(changes)
    assert sessions.append_notice(sessions.sessions_dir(main), notice)
    assert sessions.write_guard_state(sessions.sessions_dir(main), notice["id"], "archived")  # as the guard does
    return notice


def write_conversation(started_in: Path | str, session: str, mark: object = None) -> Path:
    """The file of the conversation ``session``, as Claude Code keeps it for one started in the directory
    ``started_in``; ``mark``, when given, is what its archive mark holds (a string as it is)."""
    folder = re.sub("[^A-Za-z0-9]", "-", str(started_in))
    path = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / folder / f"{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    events = [{"type": "custom-title", "customTitle": "a b"}, {"type": "user", "cwd": str(started_in)}]
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    if mark is not None:
        mark_file(path).parent.mkdir()
        mark_file(path).write_text(mark if isinstance(mark, str) else json.dumps(mark), encoding="utf-8")
    return path


def mark_file(conversation: Path) -> Path:
    """Where Claude Code keeps the archive mark of ``conversation``."""
    return conversation.with_suffix("") / "archived.json"


def is_archived(conversation: Path) -> bool:
    mark = mark_file(conversation)
    return mark.exists() and json.loads(mark.read_text(encoding="utf-8"))["archived"] is True


def write_step(directory: Path, relative: str, body: str = "#!/bin/sh\nexit 0\n", mode: int = 0o755) -> Path:
    """Write the sample step ``<directory>/<relative>``, its parents created, with ``body`` and ``mode``
    (executable by default); return its path."""
    path = directory / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(mode)
    return path


def write_brick(tree: Path, name: str, body: str) -> Path:
    """Write the project's brick ``<tree>/scripts/project/<name>``: ``body``, with no first line and no
    executable bit, since the harness runs it with ``bash``; return its path."""
    return write_step(tree, f"scripts/project/{name}", f"{body}\n", mode=0o644)


# ---------------------------------------------------------------------------
# The harness's environment, .sph/venv
# ---------------------------------------------------------------------------


def harness_python() -> Path:
    """The interpreter that stands for the harness's own, made once for the run: this one, in an environment of its own
    that has the harness's packages, where every process records what it reads (``SPHarness/tests/_reads.py``), one
    started with ``-E`` included."""
    return built_state("harness-python", _build_harness_python) / ".sph" / "venv" / "bin" / "python"


def _build_harness_python(work: Path) -> None:
    # The place of an environment of the harness: a script that runs there is inside (`harness_env.warn_outside`).
    environment = work / ".sph" / "venv"
    venv.EnvBuilder(symlinks=True).create(environment)
    own = Path(sysconfig.get_path("purelib", "venv", {"base": str(environment), "platbase": str(environment)}))
    _reads.for_children(own)
    # Not the plain paths: the `.pth` files there would not be read, by one of which coverage starts in each process.
    there = f"import site; [site.addsitedir(each) for each in {site.getsitepackages()!r}]\n"
    (own / "packages.pth").write_text(there, encoding="utf-8")


def write_harness_python(tree: Path, body: str | None = None, *, first: str = "") -> Path:
    """Write ``<tree>/.sph/venv/bin/python``, executable: ``body``, by default a wrapper of :func:`harness_python`, which
    does ``first`` before it, in ``sh``, and says that it is built on the harness's own Python of ``tree``, so that a setup
    keeps it; return its path. A shared state holds no link, hence a wrapper."""
    python = tree / ".sph" / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    if body is None:
        version = ".".join(str(part) for part in sys.version_info[:3])
        own = (
            f"""case "$*" in *sys.base_prefix*) echo {version}; echo "${{0%/venv/bin/python}}/python"; exit 0 ;; esac"""
        )
        body = f'#!/bin/sh\n{first}\n{own}\nexec "{harness_python()}" "$@"\n'
    python.write_text(body, encoding="utf-8")
    python.chmod(0o755)
    return python


def write_own_python(tree: Path, *, first: str = "") -> Path:
    """Write the harness's own Python of the main checkout ``tree``, a wrapper as :func:`write_harness_python` makes: a real
    setup downloads none; return its path."""
    python = tree / ".sph" / "python" / "cpython-sample" / "bin" / "python3"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text(f'#!/bin/sh\n{first}\nexec "{harness_python()}" "$@"\n', encoding="utf-8")
    python.chmod(0o755)
    return python


# For ``first`` of :func:`write_harness_python`: its pip installs nothing; it writes no cache, which would hold the path
# where a shared state was built.
NO_PIP = """case " $* " in *" -m pip "*) echo "pip: nothing to install"; exit 0 ;; esac"""
NO_CACHE = 'set -- -B "$@"'


@pytest.fixture
def hostile_project(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The environment is one of a project that breaks a harness which is not isolated from it: the ``python`` and the
    ``python3`` of ``PATH`` fail as an old one does, and the packages of its ``PYTHONPATH``, this directory, which have the
    names of the harness's, stop the process."""
    where = tmp_path_factory.mktemp("hostile")
    for name in ("python", "python3"):
        write_step(
            where, f"bin/{name}", "#!/bin/sh\necho 'SyntaxError: invalid syntax, says an old Python' >&2\nexit 1\n"
        )
    for name in ("yaml", "jinja2"):
        (where / f"{name}.py").write_text(f"raise SystemExit('the {name} of the project was read')\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(where / "bin"), prepend=os.pathsep)
    monkeypatch.setenv("PYTHONPATH", str(where), prepend=os.pathsep)
    return where


def not_isolated(command: list[str]) -> list[str]:
    """``command``, a start of the harness's Python, without the options that isolate it, which it must have."""
    # Written here, not read from the code: what the contract says.
    options = ["-E", "-s", *(["-P"] if command[3:5] == ["-P", "-m"] else [])]
    assert command[1 : 1 + len(options)] == options, command
    rest = command[1 + len(options) :]
    assert (len(options) == 3) is (rest[:1] == ["-m"] and rest[1] != "pytest"), command
    return [command[0], *rest]


def harness_missing(tree: Path) -> str:
    """The missing-environment message for ``tree``'s harness interpreter."""
    python = tree / ".sph" / "venv" / "bin" / "python"
    return f"the harness's environment is missing: {python} — run: python3 SPHarness/scripts/harness_env.py --setup"


@pytest.fixture
def git_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A real git main checkout ``<tmp>/real/repo``, under an isolated git configuration.

    ``HOME`` and ``XDG_CONFIG_HOME`` point at a temporary directory, so the
    developer's global excludes and config are never read; the system
    config is skipped and the ``GIT_*`` overrides are cleared.
    """
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ("GIT_CONFIG_GLOBAL", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(key, raising=False)
    repo = tmp_path / "real" / "repo"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "--template=", str(repo)], check=True)
    return repo


def git_commit_all(repo: Path, message: str = "init") -> None:
    """Commit everything in ``repo``, as a fixed author."""
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "commit",
            "-q",
            "--allow-empty",
            "-m",
            message,
        ],
        check=True,
    )
