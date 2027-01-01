"""``verify.py``: the harness's one entry point to verify a tree.

The project's part is the brick ``scripts/project/verify.sh`` of the tree
``verify.py`` checks. Here that tree is a directory of the test whose brick is
a recorder: each call records its verb, its arguments, its directory and what
it was handed, and exits with the code the test chose for the verb. The
harness's tests are never started: their pytest is a fake, recorded in the
same list, so that the list is the order of the run. The runs are those of a
developer's machine, whose output is short, even when CI runs these tests.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_SETTINGS,
    SAMPLE_TESTS,
    Sample,
    make_submodule,
    write_files,
)
from SPHarness.tests.conftest import (
    FakeDocker,
    LockHolder,
    harness_missing,
    not_isolated,
    write_brick,
    write_harness_python,
    write_settings,
    write_step,
)

# One JSON line per call; the changed paths are copied, since their file goes with the run.
RECORDER = """\
{
    printf '{"verb": "%s", "cwd": "%s", "base": "%s", "args": "' "$1" "$PWD" "${SPH_BASE-unset}"
    shift
    printf '%s|' "$@"
    printf '", "listed": "%s"}\\n' "${SPH_CHANGED_FILES:+$(tr '\\n' '|' <"$SPH_CHANGED_FILES")}${SPH_CHANGED_FILES-unset}"
} >>calls.jsonl
"""


class Tree:
    """The tree ``verify.py`` checks, its recording brick, and what ran."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def brick(self, **codes: int) -> None:
        """The brick ``verify.sh``; the verb ``<name>`` (``_`` for ``-``) exits with its code, 0 by default."""
        cases = "".join(f"    {name.replace('_', '-')}) exit {code} ;;\n" for name, code in codes.items())
        write_brick(self.root, "verify.sh", f'verb="$1"\n{RECORDER}case "$verb" in\n{cases}    *) exit 0 ;;\nesac')

    def record(self, **call: Any) -> None:
        with open(self.root / "calls.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(call) + "\n")

    def calls(self) -> list[dict[str, Any]]:
        calls = self.root / "calls.jsonl"
        if not calls.exists():
            return []
        return [json.loads(line) for line in calls.read_text(encoding="utf-8").splitlines()]

    def order(self) -> list[str]:
        """The verbs, ``harness`` for each run of the harness's tests, and ``project checks`` for their second run."""
        return [call["verb"] for call in self.calls()]


@pytest.fixture
def vf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """``verify``, checking the tree ``<tmp>/tree``, whose label cache is there, on no task branch, with no base."""
    import change_set  # type: ignore[import-not-found]
    import verify  # type: ignore[import-not-found]

    root = tmp_path.resolve() / "tree"
    root.mkdir()
    monkeypatch.setattr(verify, "REPO_ROOT", root)
    monkeypatch.setattr(change_set, "REPO_ROOT", root)
    monkeypatch.setattr(change_set, "LABEL_CACHE_FILE", root / ".lane_check_cache")
    monkeypatch.setattr(change_set, "task_issue", lambda branch_override=None: None)
    monkeypatch.setattr(change_set, "fetched_changes", lambda: None)
    for name in ("GITHUB_STEP_SUMMARY", "CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)
    return verify


@pytest.fixture
def tree(vf: Any) -> Tree:
    write_harness_python(vf.REPO_ROOT)  # the tree's harness interpreter
    write_settings(vf.REPO_ROOT, SAMPLE_SETTINGS)  # doc drift, a script of its own, reads its paths
    tree = Tree(vf.REPO_ROOT)
    tree.brick()
    return tree


class _Pytest:
    """``subprocess.run`` with no real run of the harness's tests: their pytest is recorded and exits with ``code``,
    the one of the project checks alone with ``checks``; the coverage report prints ``total`` and exits with
    ``total_code``; ``ruff`` and ``mypy`` pass but the ones of ``red``, and the ones of ``missing`` are not there; any
    other command runs. ``held`` is what the directory of each run held when it started; ``says`` is what each of them
    prints."""

    def __init__(
        self, tree: Tree, code: int = 0, total: str = "98.6000", total_code: int = 0, *, checks: int = 0
    ) -> None:
        self.tree = tree
        self.code = code
        self.checks = checks
        self.held: list[list[str]] = []
        self.temporary: list[Path] = []
        self.total = total
        self.total_code = total_code
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.red: set[str] = set()
        self.missing: set[str] = set()
        self.says = ""
        self.real = subprocess.run

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] != _python(self.tree):
            return self.real(cmd, **kwargs)
        # The temporary directory of a run has another name each time.
        self.temporary += [Path(word.partition("=")[2]) for word in cmd if word.startswith("--basetemp=")]
        given, cmd = cmd, not_isolated([word for word in cmd if not word.startswith("--basetemp=")])
        if cmd[1:3] == ["-m", "coverage"]:
            self.calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, self.total_code, stdout=self.total, stderr="no data")
        if cmd[1:3] == ["-m", "pytest"]:
            self.calls.append((cmd, kwargs))
            directory = Path(kwargs["cwd"])
            self.held.append(sorted(path.relative_to(directory).as_posix() for path in directory.rglob("*")))
            checks = "project_check" in cmd
            self.tree.record(verb="project checks" if checks else "harness")
            os.write(kwargs.get("stdout") or 1, self.says.encode())
            return subprocess.CompletedProcess(cmd, self.checks if checks else self.code)
        if cmd[1].endswith("tests_place.py"):
            self.calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0)
        if cmd[1] == "-m" and cmd[2] in ("ruff", "mypy"):
            if cmd[2] in self.missing:
                return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=f"No module named {cmd[2]}")
            if cmd[3:] == ["--version"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="1.0", stderr="")
            self.calls.append((cmd, kwargs))
            name = cmd[3] if cmd[2] == "ruff" else "mypy"
            self.tree.record(verb=name)
            os.write(kwargs.get("stdout") or 1, self.says.encode())
            return subprocess.CompletedProcess(cmd, 2 if name in self.red else 0)
        return self.real(given, **kwargs)

    def cmds(self) -> list[list[str]]:
        return [cmd for cmd, _ in self.calls]


def _fake(vf: Any, monkeypatch: pytest.MonkeyPatch, run: Callable[..., Any]) -> None:
    """``run`` in place of ``subprocess.run``, and of the function that starts a part, but for the project's brick."""
    real = vf.processes.run_group

    def part(cmd: list[str], **kwargs: Any) -> Any:
        return (real if cmd[0] == "bash" else run)(cmd, **kwargs)

    monkeypatch.setattr(vf.subprocess, "run", run)
    monkeypatch.setattr(vf.processes, "run_group", part)


@pytest.fixture
def fake_pytest(vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch) -> _Pytest:
    """The harness's tests pass, with a figure at or above the floor."""
    _floor(tree)
    run = _Pytest(tree)
    _fake(vf, monkeypatch, run)
    return run


def _changes(vf: Any, monkeypatch: pytest.MonkeyPatch, *paths: str, base: str = "abc123") -> None:
    """The change set of the pre-commit run."""
    changes = vf.change_set.Changes(base, sorted(paths))
    monkeypatch.setattr(vf.change_set, "fetched_changes", lambda: changes)


def _last(capfd: pytest.CaptureFixture[str], count: int = 1) -> list[str]:
    """The last ``count`` lines of stderr."""
    return capfd.readouterr().err.splitlines()[-count:]


def _whole(mode: str) -> str:
    """The line that says where the whole output of a run of ``mode`` is."""
    return f"[verify] whole output: .sph/verify/{mode}.log"


HERE = "[verify] tests on this machine"
# The variable by which pytest-xdist is given the number of its workers.
WORKERS = "PYTEST_XDIST_AUTO_NUM_WORKERS"
LOCK = "SPH_VERIFY_LOCK_HELD"
RERUN = "[verify] rerun the failing tests: SPHarness/sph SPHarness/scripts/verify.py --quick <paths>"
# A change set that selects all of the harness's tests: they read a factory file that is not Python as text.
ALL_HARNESS = "SPHarness/docs/x.md"

# --------------------------------------------------------------------------- #
# --quick
# --------------------------------------------------------------------------- #


def test_quick_runs_each_side_then_gives_the_verdict(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    assert vf.main(["--quick", "SPHarness/tests/test_h.py", "tests/a b.py", "tests/b.py::t"]) == 0
    assert tree.order() == ["test", "harness"]
    call = tree.calls()[0]
    assert (call["args"], call["cwd"]) == ("tests/a b.py|tests/b.py::t|", str(tree.root))
    assert (call["base"], call["listed"]) == ("unset", "unset")
    tests = ["SPHarness/tests/test_h.py", *SETTINGS, "--confcutdir=SPHarness/tests", "-n", "auto"]
    assert fake_pytest.cmds() == [[_python(tree), "-m", "pytest", *tests]]  # not measured
    assert _last(capfd) == ["[verify] PASS"]


@pytest.mark.parametrize(("path", "order"), [("tests/a.py", ["test"]), ("SPHarness/tests", ["harness"])])
def test_quick_starts_nothing_for_a_side_with_no_path(
    vf: Any, tree: Tree, fake_pytest: _Pytest, path: str, order: list[str]
) -> None:
    assert vf.main(["--quick", path]) == 0
    assert tree.order() == order


@pytest.mark.parametrize(
    ("project", "harness", "code", "what", "rerun"),
    [
        (3, 0, 1, "test", True),
        (2, 0, 2, "test could not run", False),
        (2, 1, 1, "test could not run, harness tests", False),
    ],
)
def test_quick_says_what_failed(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    capfd: pytest.CaptureFixture[str],
    project: int,
    harness: int,
    code: int,
    what: str,
    rerun: bool,
) -> None:
    """0, 1 and 2 are the brick's; any other code of it, and any red run of the harness's tests, is a failure. One
    side never stops the other."""
    tree.brick(test=project)
    fake_pytest.code = harness
    assert vf.main(["--quick", "tests/a.py", "SPHarness/tests/test_h.py"]) == code
    assert tree.order() == ["test", "harness"]
    assert _last(capfd, 2) == [RERUN if rerun else _whole("quick"), f"[verify] FAIL ({what})"]


def test_quick_without_the_harness_environment_could_not_run(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    Path(_python(tree)).unlink()
    assert vf.main(["--quick", "tests/a.py", "SPHarness/tests/test_h.py"]) == 2
    assert tree.order() == ["test"]
    assert _last(capfd, 3) == [
        harness_missing(tree.root),
        _whole("quick"),
        "[verify] FAIL (harness tests could not run)",
    ]


# --------------------------------------------------------------------------- #
# --full
# --------------------------------------------------------------------------- #


def test_full_runs_everything_in_order(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    assert vf.main(["--full"]) == 0
    assert tree.order() == ["check", "test-all", "harness", "project checks"]
    assert "--cov=SPHarness/scripts" in fake_pytest.cmds()[0]
    assert _last(capfd) == ["[verify] PASS"]


def test_full_fails_when_one_of_the_two_harness_runs_does(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """1, whatever pytest's codes."""
    fake_pytest.code, fake_pytest.checks = 2, 5
    assert vf.main(["--full"]) == 1
    assert tree.order() == ["check", "test-all", "harness", "project checks"]
    assert _last(capfd) == ["[verify] FAIL (harness tests)"]


def test_full_hands_no_change_set(vf: Any, tree: Tree, fake_pytest: _Pytest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing to choose the checks by, even when the caller has the variables."""
    monkeypatch.setenv("SPH_BASE", "theirs")
    monkeypatch.setenv("SPH_CHANGED_FILES", "/theirs")
    monkeypatch.setattr(vf.change_set, "fetched_changes", lambda: pytest.fail("no change set in the full run"))
    assert vf.main(["--full"]) == 0
    assert {(call["base"], call["listed"]) for call in tree.calls() if "base" in call} == {("unset", "unset")}


def test_a_failed_test_run_does_not_stop_the_harness_tests(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    tree.brick(test_all=1)
    _floor(tree, "[run]\n")
    assert vf.main(["--full"]) == 1
    assert tree.order() == ["check", "test-all"]  # the floor is read before the harness's run
    assert _last(capfd, 2) == [RERUN, "[verify] FAIL (test-all, harness tests could not run)"]


@pytest.mark.parametrize(("mode", "code", "what"), [("--commit", 1, "check"), ("--full", 2, "check could not run")])
def test_a_failed_check_stops_before_any_test(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], mode: str, code: int, what: str
) -> None:
    tree.brick(check=code)
    assert vf.main([mode]) == code
    assert tree.order() == ["check"]
    assert _last(capfd) == [f"[verify] FAIL ({what}; no test was run)"]


# --------------------------------------------------------------------------- #
# What a run shows, and the file that holds the rest
# --------------------------------------------------------------------------- #

LINES = 'for i in $(seq 1 100); do echo "line $i"; done'


def _says(tree: Tree, *bodies: tuple[str, str]) -> None:
    """The brick ``verify.sh``: the body of each verb."""
    cases = "".join(f"    {verb}) {body} ;;\n" for verb, body in bodies)
    write_brick(tree.root, "verify.sh", f'case "$1" in\n{cases}    *) exit 0 ;;\nesac')


def _log(tree: Tree, mode: str) -> str:
    return (tree.root / ".sph" / "verify" / f"{mode}.log").read_text(encoding="utf-8")


def _shown(capfd: pytest.CaptureFixture[str]) -> list[str]:
    """The lines of stderr, without those of the lane check, of doc drift and of the base, nor the one that says where the
    tests run."""
    lines = capfd.readouterr().err.splitlines()
    left_out = ("[lane-check]", "[doc-drift]", "[base]", HERE)
    return [line for line in lines if not line.startswith(left_out)]


def test_a_part_that_passed_is_one_line_and_its_warnings(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """The word is a warning, alone or in a longer one, ``warn`` when alone, in any letter case; the last line is quoted once, a warning or not. After ten, the
    count of the others."""
    colour = "printf '\\033[33mWARNING\\033[0m: x\\n'"
    two = f"echo 'src/a.py: Warning: old'; echo 'UserWarning: x'; echo 'npm WARN y'; echo 'warned'; {colour}"
    twelve = 'for i in $(seq 1 12); do echo "warning $i"; done'
    _says(
        tree,
        ("check", f"{LINES}; {two} >&2; echo '0 warnings'; echo"),
        ("test-impacted", f"{LINES}; {twelve}; echo done"),
        ("test", f"{LINES}; {twelve}; echo done"),
    )
    fake_pytest.says = "collected\n== 3 passed ==\n"
    assert vf.main(["--commit"]) == 0
    assert _shown(capfd) == [
        "src/a.py: Warning: old",
        "UserWarning: x",
        "npm WARN y",
        "\x1b[33mWARNING\x1b[0m: x",
        "[verify] check: passed — 0 warnings",
        *(f"warning {i}" for i in range(1, 11)),
        "[verify] test-impacted: and 2 more warnings",
        "[verify] test-impacted: passed — done",
        "[verify] harness tests: passed — == 3 passed ==",
        _whole("commit"),
        "[verify] PASS",
    ]
    assert vf.main(["--quick", "tests/a.py"]) == 0
    assert _shown(capfd) == [
        *(f"warning {i}" for i in range(1, 11)),
        "[verify] test: and 2 more warnings",
        "[verify] test: passed — done",
        _whole("quick"),
        "[verify] PASS",
    ]
    _says(tree)
    assert vf.main(["--quick", "tests/a.py"]) == 0
    assert capfd.readouterr() == ("", f"{HERE}\n[verify] test: passed\n{_whole('quick')}\n[verify] PASS\n")


@pytest.mark.parametrize(
    ("body", "how", "shown"),
    [
        (f"{LINES}; exit 1", "FAILED, the last 40 of its 100 lines:", [f"line {i}" for i in range(61, 101)]),
        (f"{LINES}; exit 2", "could not run, the last 40 of its 100 lines:", [f"line {i}" for i in range(61, 101)]),
        ("echo a; echo >&2; echo b; exit 7", "FAILED, its output:", ["a", "", "b"]),
    ],
)
def test_a_part_that_did_not_pass_shows_its_end(
    vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str], body: str, how: str, shown: list[str]
) -> None:
    _says(tree, ("check", body))
    assert vf.main(["--full"]) != 0
    assert _shown(capfd)[:-2] == [f"[verify] check: {how}", *shown]


def test_a_measured_run_below_its_floor_is_a_failed_part(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """The line comes once the floor is read; the two runs of the harness's tests are two parts."""
    fake_pytest.total = "10.0000"
    fake_pytest.says = "said\n"
    assert vf.main(["--harness-tests"]) == 1
    assert _shown(capfd) == [
        "[verify] harness tests: FAILED, its output:",
        "said",
        "[verify] project checks: passed — said",
        _whole("harness-tests"),
    ]


def test_the_file_holds_the_whole_output_of_the_run_alone(
    vf: Any, tree: Tree, fake_pytest: _Pytest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each part under its command, stdout and stderr in the order they came; nothing of the run before."""
    _changes(vf, monkeypatch, ALL_HARNESS)
    brick = tree.root / "scripts" / "project" / "verify.sh"
    fake_pytest.says = "pytest says\n"
    _says(tree, ("check", "echo before"))
    assert vf.main(["--commit"]) == 0
    _says(tree, ("check", "echo one; echo two >&2; echo three"), ("test-impacted", "echo four; exit 1"))
    assert vf.main(["--commit"]) == 1
    pytest_cmd = (
        f"{_python(tree)} -E -s -m pytest SPHarness/tests {' '.join(SETTINGS)} --confcutdir=SPHarness/tests -n auto"
    )
    assert re.sub(r" --basetemp=\S+", "", _log(tree, "commit")).splitlines() == [
        f"$ bash {brick} check",
        *("one", "two", "three"),
        f"$ bash {brick} test-impacted",
        "four",
        f"$ {pytest_cmd}",
        "pytest says",
    ]
    assert [path.name for path in (tree.root / ".sph" / "verify").iterdir()] == ["commit.log"]


def test_the_codes_of_a_terminal_hide_nothing(vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str]) -> None:
    """What ``tput sgr0`` writes, after a word and alone on the last line."""
    reset = "\\033(B\\033[m"
    _says(tree, ("test", f"printf '{reset}warn: x\\ndone\\n{reset}\\n'"))
    assert vf.main(["--quick", "tests/a.py"]) == 0
    assert _shown(capfd)[:2] == ["\x1b(B\x1b[mwarn: x", "[verify] test: passed — done"]


def test_what_a_brick_sends_through_another_program_is_whole(
    vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str]
) -> None:
    """That program ends after the brick: the copy waits for it, a second at most."""
    _says(tree, ("test", "exec > >(sleep 0.3; sed 's/^/> /') 2>&1; echo why; exit 1"))
    assert vf.main(["--quick", "tests/a.py"]) == 1
    assert _shown(capfd)[:2] == ["[verify] test: FAILED, its output:", "> why"]


def test_a_run_sums_up_its_own_output(vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str]) -> None:
    """Another run of the mode may put its file in the place of this one's."""
    _says(tree, ("test", "rm .sph/verify/quick.log; echo theirs >.sph/verify/quick.log; echo mine; exit 1"))
    assert vf.main(["--quick", "tests/a.py"]) == 1
    assert _shown(capfd)[:2] == ["[verify] test: FAILED, its output:", "mine"]
    assert _log(tree, "quick") == "theirs\n"


def test_a_brick_that_writes_to_dev_stderr_loses_nothing(
    vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str]
) -> None:
    """On Linux, a redirection to ``/dev/stderr`` empties a regular file: a part is given a pipe."""
    _says(tree, ("check", "echo first"), ("test-all", "echo before; echo mine >/dev/stderr; [ -p /dev/fd/2 ]; exit $?"))
    Path(_python(tree)).unlink()  # no run of the harness's tests
    assert vf.main(["--full"]) == 2
    assert "[verify] test-all: passed — mine" in _shown(capfd)
    assert [line for line in _log(tree, "full").splitlines() if not line.startswith("$ ")] == [
        "first",
        "before",
        "mine",
    ]


def test_a_long_output_is_whole_and_a_program_left_behind_holds_nothing(
    vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str]
) -> None:
    """The part ends with its brick, not with what the brick left running, which still holds the pipe."""
    _says(tree, ("test", "sleep 30 & echo $! >left; seq 1 50000; exit 1"))
    start = time.monotonic()
    try:
        assert vf.main(["--quick", "tests/a.py"]) == 1
        assert time.monotonic() - start < 20
    finally:
        os.kill(int((tree.root / "left").read_text(encoding="utf-8")), signal.SIGTERM)
    assert _shown(capfd)[0] == "[verify] test: FAILED, the last 40 of its 50000 lines:"
    assert _log(tree, "quick").splitlines()[1:] == [str(i) for i in range(1, 50001)]


def test_a_file_that_cannot_be_written_any_more_stops_nothing(
    vf: Any, tree: Tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """A full disk, here a file open for reading only: the run goes on, and says that its file lacks something."""
    (tmp_path / "log").write_text("", encoding="utf-8")
    _says(tree, ("test", "seq 1 50000"))
    with open(tmp_path / "log", "rb", buffering=0) as file:
        monkeypatch.setattr(vf, "_output", lambda mode: vf._Output(".sph/verify/quick.log", file))
        assert vf.main(["--quick", "tests/a.py"]) == 0
    passed, warning, *last = _shown(capfd)
    assert passed == "[verify] test: passed — 50000"
    assert warning.startswith("[verify] warning: .sph/verify/quick.log is not whole: ")
    assert last == [_whole("quick"), "[verify] PASS"]


@pytest.mark.parametrize(
    "mode", [["--quick", "tests/a.py"], ["--commit"], ["--full"], ["--harness-tests"], ["--harness-checks"]]
)
@pytest.mark.parametrize("blocked", [".sph/verify", ".sph/verify/{mode}.log/x"], ids=["directory", "file"])
def test_without_its_file_a_run_starts_nothing(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], mode: list[str], blocked: str
) -> None:
    write_step(tree.root, blocked.format(mode=mode[0].removeprefix("--")), "")
    assert vf.main(mode) == 2
    assert tree.calls() == []
    out, err = capfd.readouterr()
    [line] = err.splitlines()
    assert out == "" and line.startswith("error: ") and ".sph/verify" in line
    assert not list(tree.root.glob(".sph/verify/*.log.*"))


def test_in_ci_everything_is_shown_and_no_file_is_written(
    vf: Any, tree: Tree, fake_pytest: _Pytest, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CI", "true")
    _says(tree, ("check", f"{LINES}; echo oops >&2"), ("test-all", "exit 1"))
    fake_pytest.says = "pytest says\n"
    assert vf.main(["--full"]) == 1
    out, err = capfd.readouterr()
    assert out.splitlines()[:100] == [f"line {i}" for i in range(1, 101)]
    assert out.count("pytest says") == 2
    commands = [cmd for cmd in fake_pytest.cmds() if cmd[2] == "pytest"]
    shown = [re.sub(r" --basetemp=\S+", "", line) for line in out.splitlines() if " $ " in line]
    assert shown == [f"[harness] $ {' '.join([cmd[0], '-E', '-s', *cmd[1:]])}" for cmd in commands]
    assert "--no-cov-on-fail" not in commands[0]
    assert err.splitlines() == ["oops", RERUN, "[verify] FAIL (test-all)"]
    assert not (tree.root / ".sph" / "verify").exists()


# --------------------------------------------------------------------------- #
# No verify.sh, --after-merge, the usage
# --------------------------------------------------------------------------- #


def test_without_the_brick_the_error_names_it(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    brick = tree.root / "scripts" / "project" / "verify.sh"
    brick.unlink()
    assert vf.main(["--commit"]) == 2
    error, verdict = _last(capfd, 2)
    assert error.startswith(f"error: {brick} does not exist")
    assert verdict == "[verify] FAIL (check could not run; no test was run)"


def test_a_shell_that_cannot_start_could_not_run(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    write_brick(tree.root, "after_merge.sh", "exit 0")
    monkeypatch.setenv("PATH", str(tree.root))
    assert vf.main(["--quick", "tests/a.py"]) == 2
    assert "verify.sh could not be started" in capfd.readouterr().err
    assert vf.main(["--after-merge", "/wt"]) == 2
    assert "after_merge.sh could not be started" in capfd.readouterr().err


def test_after_merge_runs_the_brick_with_the_worktree(
    vf: Any, tree: Tree, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """The exit code is the brick's, as it is."""
    write_brick(tree.root, "after_merge.sh", 'echo "$PWD $# $1"; exit 7')
    assert vf.main(["--after-merge", str(tmp_path / "w t")]) == 7
    assert capfd.readouterr() == (f"{tree.root} 1 {tmp_path / 'w t'}\n", "")


def test_an_absent_after_merge_prints_nothing(vf: Any, tree: Tree, capfd: pytest.CaptureFixture[str]) -> None:
    assert vf.main(["--after-merge", "/somewhere"]) == 0
    assert capfd.readouterr() == ("", "")


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--full", "--commit"],
        ["--full", "--branch", "x"],
        ["--harness-tests", "SPHarness/tests/test_a.py"],
        ["--full", "--tests-in", "docker"],
        ["--commit", "--tests-in", "container"],
    ],
    ids=lambda argv: " ".join(argv) or "no-mode",
)
def test_usage_errors_exit_2(
    vf: Any, tree: Tree, fake_pytest: _Pytest, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        vf.main(argv)
    assert exc.value.code == 2
    assert tree.calls() == []
    capsys.readouterr()


@pytest.mark.parametrize("path", ["", "../outside"])
def test_quick_refuses_a_path_outside_the_tree(vf: Any, tree: Tree, path: str) -> None:
    with pytest.raises(SystemExit) as exc:
        vf.main(["--quick", path])
    assert exc.value.code == 2
    assert tree.calls() == []


def test_the_brick_is_the_checked_trees_own(
    vf: Any, sample: Sample, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A worktree is checked by its own brick, not by the main checkout's."""
    Tree(sample.main).brick(test=1)
    wt = Tree(sample_worktree)
    wt.brick(test=0)
    monkeypatch.setattr(vf, "REPO_ROOT", sample_worktree)
    assert vf.main(["--quick", "tests/a.py"]) == 0
    assert wt.order() == ["test"]
    assert Tree(sample.main).calls() == []


def test_verify_loads_on_a_bare_interpreter() -> None:
    """CI's lane-check job installs nothing: ``-S`` hides every third-party package."""
    result = subprocess.run(
        [sys.executable, "-S", str(HARNESS_SCRIPTS / "verify.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "--commit" in result.stdout


# --------------------------------------------------------------------------- #
# Which side a path of --quick goes to
# --------------------------------------------------------------------------- #


@pytest.fixture
def sides(vf: Any, tree: Tree) -> Any:
    """``_split``, on a tree that holds both sides' tests."""
    for directory in ("tests", "SPHarness/tests", "SPHarness/scripts"):
        (tree.root / directory).mkdir(parents=True, exist_ok=True)
    return vf._split


@pytest.mark.parametrize(
    ("paths", "project", "harness"),
    [
        (["SPHarness/tests/test_b.py::test_c[a/b]"], [], ["SPHarness/tests/test_b.py::test_c[a/b]"]),
        (["tests/test_a.py::test_x[SPHarness/tests]"], ["tests/test_a.py::test_x[SPHarness/tests]"], []),
        (["SPHarness"], [], ["SPHarness/tests"]),
        (["SPHarness/scripts"], ["SPHarness/scripts"], []),
        (["SPHarness/testsuite.py"], ["SPHarness/testsuite.py"], []),
        (["tests/../SPHarness/tests/test_b.py"], [], ["tests/../SPHarness/tests/test_b.py"]),
        ([".", "SPHarness", "tests", "tests"], [".", "tests"], ["SPHarness/tests"]),
        (
            ["SPHarness/tests/test_b.py", "tests/test_a.py", "SPHarness/tests/test_a.py"],
            ["tests/test_a.py"],
            ["SPHarness/tests/test_b.py", "SPHarness/tests/test_a.py"],
        ),
    ],
)
def test_the_split(sides: Any, paths: list[str], project: list[str], harness: list[str]) -> None:
    assert sides(paths) == (project, harness)


def test_absolute_paths_split_alike(sides: Any, tree: Tree) -> None:
    root, tests = str(tree.root), str(tree.root / "SPHarness" / "tests")
    assert sides([root]) == ([root], [tests])
    assert sides([f"{tests}/test_b.py::t"]) == ([], [f"{tests}/test_b.py::t"])


@pytest.mark.parametrize(
    ("target", "given", "project", "harness"),
    [
        ("SPHarness/tests", "link/test_b.py::t", [], ["SPHarness/tests/test_b.py::t"]),
        ("SPHarness/tests", "link", [], ["SPHarness/tests"]),
        ("SPHarness", "link", [], ["SPHarness/tests"]),
        (".", "link", ["."], ["SPHarness/tests"]),
        ("tests", "link", ["link"], []),
    ],
)
def test_a_link_goes_where_it_leads(
    sides: Any, tree: Tree, target: str, given: str, project: list[str], harness: list[str]
) -> None:
    """pytest matches ``--ignore`` and its conftest cut-off by spelling, so the canonical path is
    handed over, absolute."""
    (tree.root / "link").symlink_to(tree.root / target)

    def absolute(paths: list[str]) -> list[str]:
        return [path if path == "link" else str(tree.root / path) for path in paths]

    assert sides([given]) == (absolute(project), absolute(harness))


@pytest.mark.on_machine
def test_another_letter_case_is_the_same_path(sides: Any, tree: Tree) -> None:
    if not (tree.root / "spharness").exists():
        pytest.skip("a case-sensitive volume")
    tests = str(tree.root / "SPHarness" / "tests")
    assert sides(["spharness/TESTS/test_b.py"]) == ([], [f"{tests}/test_b.py"])
    assert sides(["SPHARNESS"]) == ([], [tests])


# --------------------------------------------------------------------------- #
# --commit: the lane check, doc drift, check, test-impacted, the harness's tests
# --------------------------------------------------------------------------- #

DOC = "docs/product/concepts/foo.md"
SOURCE = f"{SAMPLE_TESTS}/foo.py"


def _docs(tree: Tree) -> None:
    """A code doc covering a product file of the sample, whose paths the tree's settings give."""
    doc = tree.root / DOC
    doc.parent.mkdir(parents=True)
    doc.write_text(f"---\ncovers:\n  - {SOURCE}\n---\n# Foo\n", encoding="utf-8")
    (tree.root / SOURCE).parent.mkdir(parents=True)
    (tree.root / SOURCE).write_text("# source\n", encoding="utf-8")


def test_commit_runs_everything_in_order_on_one_change_set(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The base is fetched and the change set computed once, before the first check."""
    _docs(tree)
    real_lane = vf.lane_check.run

    def lane(*args: Any) -> int:
        tree.record(verb="lane")
        return real_lane(*args)

    def changes() -> Any:
        tree.record(verb="changes")
        return vf.change_set.Changes("abc123", [ALL_HARNESS, DOC, SOURCE])

    monkeypatch.setattr(vf.lane_check, "run", lane)
    monkeypatch.setattr(vf.change_set, "fetched_changes", changes)
    assert vf.main(["--commit"]) == 0
    assert tree.order() == ["changes", "lane", "check", "test-impacted", "harness"]
    listed = f"{ALL_HARNESS}|{DOC}|{SOURCE}|"
    for call in tree.calls()[2:4]:
        assert (call["cwd"], call["args"], call["base"]) == (str(tree.root), "|", "abc123")
        assert call["listed"].startswith(listed)
        assert not Path(call["listed"].removeprefix(listed)).exists()  # gone with the run
    out, err = capfd.readouterr()
    assert f"[harness] running all of SPHarness/tests ({ALL_HARNESS} changed: the harness tests read it as text)" in out
    assert "[doc-drift] PASS" in err
    assert err.splitlines()[-1] == "[verify] PASS"


def test_a_failed_lane_check_stops_before_the_checks(
    vf: Any, tree: Tree, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vf.lane_check, "check", lambda *_args: vf.lane_check.LaneCheckResult("NO-LANE"))
    assert vf.main(["--commit"]) == 1
    assert tree.calls() == []
    err = capsys.readouterr().err
    assert "NO-LANE" in err and "[doc-drift]" not in err
    assert err.splitlines()[-1] == "[verify] FAIL (lane check; no test was run)"


@pytest.mark.parametrize("known", [True, False], ids=["known", "unknown"])
def test_the_lane_check_judges_the_change_set_of_the_pre_commit_run(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    capfd: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    known: bool,
) -> None:
    """A new file that git does not hold yet is in that change set, not in the committed one: its warning comes before
    the commit, not after. When that change set is unknown, the check skips, as doc drift does."""
    monkeypatch.setattr(vf.change_set, "task_issue", lambda branch_override=None: (7, SAMPLE_NAMES.branch(7)))
    monkeypatch.setattr(vf.change_set, "issue_labels", lambda issue, branch: ["kind:bug", "target:product"])
    monkeypatch.setattr(vf.change_set, "paths", lambda: [])
    if known:
        _changes(vf, monkeypatch, "tools/new.py")
    assert vf.main(["--commit"]) == 0
    err = capfd.readouterr().err
    assert ("LANE WARNING" in err and "  - tools/new.py" in err) == known
    assert ("lane check: the change set could not be computed" in err) != known


def test_the_pre_commit_run_shows_the_warnings_of_a_doc_drift_that_passes(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry that ties its page to no source is said before the commit."""
    _docs(tree)
    (tree.root / "README.md").touch()
    (tree.root / DOC).write_text("---\ncovers:\n  - README.md\n---\n# Foo\n", encoding="utf-8")
    _changes(vf, monkeypatch, "README.md")
    assert vf.main(["--commit"]) == 0
    said = [line for line in capfd.readouterr().err.splitlines() if line.startswith("[doc-drift]")]
    assert said[-1] == "[doc-drift] PASS"
    [warning] = said[:-1]
    assert DOC in warning and "'README.md'" in warning and "ignored" in warning


def test_a_stale_doc_stops_before_the_checks(
    vf: Any, tree: Tree, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _docs(tree)
    _changes(vf, monkeypatch, SOURCE)
    assert vf.main(["--commit"]) == 1
    assert tree.calls() == []
    err = capsys.readouterr().err.splitlines()
    assert f"[doc-drift] stale: {DOC} (sources: {SOURCE})" in err
    assert f"[doc-drift]     Doc-OK: {DOC} — <why the doc stays true>" in err
    assert err[-2:] == ["[doc-drift] FAIL", "[verify] FAIL (doc drift; no test was run)"]


def test_an_unknown_change_set_runs_everything(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """No base: doc drift skips, the bricks are handed nothing, all of the harness's tests run."""
    assert vf.main(["--commit"]) == 0
    assert tree.order() == ["check", "test-impacted", "harness"]
    assert {call.get("listed") for call in tree.calls()} == {"unset", None}
    out, err = capfd.readouterr()
    assert "[doc-drift] SKIP (the change set could not be computed)" in err
    assert "[harness] running all of SPHarness/tests (the change set could not be computed)" in out


def test_a_change_set_the_harness_tests_do_not_read_runs_none(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _changes(vf, monkeypatch, "README.md", f"{SAMPLE_TESTS}/test_a.py")
    assert vf.main(["--commit"]) == 0
    assert tree.order() == ["check", "test-impacted"]
    assert "[harness] SKIP (the change set touches nothing the harness tests read)" in capfd.readouterr().out


def test_the_selected_harness_modules_run(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    select = vf.harness_select
    modules = ["SPHarness/tests/test_a.py", "SPHarness/tests/test_b.py"]
    _changes(vf, monkeypatch, "SPHarness/scripts/a.py")
    for module in (*modules, "SPHarness/tests/sub/test_c.py"):
        write_step(tree.root, module, "")
    monkeypatch.setattr(select, "select", lambda paths, root: select.Selection(select.MODULES, modules, str(paths)))
    fake_pytest.code = 1
    tree.brick(test_impacted=1)
    assert vf.main(["--commit"]) == 1
    assert fake_pytest.cmds() == [
        [_python(tree), "-m", "pytest", *modules, *SETTINGS, "--confcutdir=SPHarness/tests", "-n", "auto"]
    ]
    out, err = capfd.readouterr()
    assert "[harness] running 2 of 3 test modules (['SPHarness/scripts/a.py'])" in out.splitlines()
    assert out.splitlines()[-1] == PYTEST_RERUN
    assert err.splitlines()[-2:] == [RERUN, "[verify] FAIL (test-impacted, harness tests)"]


def test_the_bricks_get_the_merge_base_and_the_real_change_set(
    sample: Sample, sample_worktree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On a real repository: the base moved on; a commit, a deleted and an untracked file."""
    import change_set  # type: ignore[import-not-found]
    import verify as vf  # type: ignore[import-not-found]  # not the fixture, which replaces the change set

    fork = sample.git("rev-parse", "HEAD").stdout.strip()
    (sample.main / "theirs.txt").write_text("x\n")
    sample.git("add", "-A")
    sample.git("commit", "-qm", "the base moves on")
    sample.git("push", "-q")
    for module in (vf, change_set):
        monkeypatch.setattr(module, "REPO_ROOT", sample_worktree)
    monkeypatch.setattr(change_set, "gate_base", lambda: SAMPLE_BASE)
    monkeypatch.setattr(change_set, "task_issue", lambda branch_override=None: None)
    tree = Tree(sample_worktree)
    tree.brick(test_impacted=0)
    write_harness_python(sample_worktree)
    _fake(vf, monkeypatch, _Pytest(tree))
    (sample_worktree / ".gitignore").write_text("calls.jsonl\n.sph/venv\n.sph/verify/\n")
    sample.git("add", ".gitignore", "scripts", cwd=sample_worktree)
    sample.git("commit", "-qm", "one", cwd=sample_worktree)
    (sample_worktree / "README.md").unlink()
    (sample_worktree / "new é.txt").write_text("n\n", encoding="utf-8")
    assert vf.verify_lock.lock_path().is_relative_to(tmp_path)  # never the machine's lock
    assert vf.main(["--commit"]) == 0
    for call in tree.calls():
        if call["verb"] != "harness":
            assert call["base"] == fork
            assert call["listed"].startswith(".gitignore|README.md|new é.txt|scripts/project/verify.sh|/")
    # A path that holds a newline: neither variable.
    (tree.root / "calls.jsonl").unlink()
    (sample_worktree / "two\nlines.txt").write_text("n\n")
    assert vf.main(["--commit"]) == 0
    assert {(call.get("base"), call.get("listed")) for call in tree.calls()} <= {("unset", "unset"), (None, None)}


@pytest.fixture
def checked(sample: Sample, monkeypatch: pytest.MonkeyPatch) -> Any:
    """``verify`` on the main checkout of the sample, a real repository on its base, whose brick records and passes."""
    import change_set  # type: ignore[import-not-found]
    import verify  # type: ignore[import-not-found]  # not the fixture, which replaces the change set

    for module in (verify, change_set):
        monkeypatch.setattr(module, "REPO_ROOT", sample.main)
    monkeypatch.setattr(change_set, "_GATE_BASE", None)
    for name in ("GITHUB_STEP_SUMMARY", "CI", "GITHUB_ACTIONS", "GITHUB_BASE_REF"):
        monkeypatch.delenv(name, raising=False)
    tree = Tree(sample.main)
    tree.brick()
    write_harness_python(sample.main)
    _fake(verify, monkeypatch, _Pytest(tree))
    write_files(sample.main, {".gitignore": "calls.jsonl\n.sph/venv\n.sph/verify/\n.lane_check_cache\n"})
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the brick")
    sample.git("push", "-q")
    return verify


NO_RECORD = ("red", "quick", "full", "CI", "no base", "changed meanwhile", "submodule")


@pytest.mark.parametrize("case", ["green", *NO_RECORD])
def test_a_green_commit_run_leaves_a_record(
    checked: Any, sample: Sample, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], case: str
) -> None:
    """Of the content that it checked, compared with the base; a run that leaves none leaves the former one."""
    tree, passed = Tree(sample.main), checked.gate_record.passed
    checked.gate_record.write(sample.main, "the former one", SAMPLE_BASE)
    write_files(sample.main, {f"{SAMPLE_TESTS}/new.py": "new\n"})
    argv, code = ["--commit"], 0
    if case == "red":
        tree.brick(test_impacted=1)
        code = 1
    elif case == "quick":
        argv = ["--quick", SAMPLE_TESTS]
    elif case == "full":
        argv = ["--full"]
        _floor(tree)
    elif case == "CI":
        monkeypatch.setenv("CI", "true")
    elif case == "no base":
        monkeypatch.setattr(checked.change_set, "fetched_changes", lambda: None)
    elif case == "changed meanwhile":
        write_brick(sample.main, "verify.sh", '[ "$1" != check ] || echo more >>README.txt')
    elif case == "submodule":
        write_files(sample.main, {"SPHarness/a.py": ""})
        sample.git("add", "SPHarness")
        sample.git("commit", "-q", "-m", "the harness")
        make_submodule(sample.root, sample.main)
        write_files(sample.main, {"SPHarness/a.py": "not committed\n"})
    assert checked.main(argv) == code, capfd.readouterr().err
    assert passed(sample.main, "the former one", SAMPLE_BASE) is (case != "green")
    if case == "green":
        sample.git("add", "-A")
        sample.git("commit", "-q", "-m", "the change")
        assert passed(sample.main, checked.gate_record.of_commit(sample.main, "HEAD"), SAMPLE_BASE)


def test_a_commit_run_on_the_base_reads_the_story_of_the_task(
    checked: Any, sample: Sample, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """As the finish starts it once the task is merged: the change set is the task's, since the commit before it, and the
    lane check, on a branch that is no task's, passes."""
    before = sample.git("rev-parse", "HEAD").stdout.strip()
    _docs(Tree(sample.main))
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "a doc and its source")
    story = SAMPLE_NAMES.story_path(7)
    write_files(sample.main, {SOURCE: "# changed\n", story: f"- Doc-OK: {DOC} — still true\n"})
    sample.git("commit", "-q", "-a", "-m", "the source alone")
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the story")
    monkeypatch.setenv("GITHUB_BASE_REF", sample.git("rev-parse", "HEAD~2").stdout.strip())
    assert checked.main(["--commit"]) == 1
    assert f"[doc-drift] stale: {DOC} (sources: {SOURCE})" in capfd.readouterr().err
    assert checked.main(["--commit", "--branch", SAMPLE_NAMES.branch(7)]) == 0
    assert capfd.readouterr().err.splitlines()[-1] == "[verify] PASS"
    [call] = [call for call in Tree(sample.main).calls() if call["verb"] == "test-impacted"]
    assert SOURCE in call["listed"] and before != call["base"] == os.environ["GITHUB_BASE_REF"]


def test_the_checker_runs_on_the_trees_harness_interpreter(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The checker needs PyYAML; the tree's harness environment has it, whatever ``venv`` holds."""
    (tree.root / "venv" / "bin").mkdir(parents=True)
    (tree.root / "venv" / "bin" / "python").write_text("")
    cmds: list[list[str]] = []

    def run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    _fake(vf, monkeypatch, run)
    monkeypatch.setattr(vf.change_set, "paths", lambda: ["a.py"])
    assert vf.main(["--doc-drift"]) == 0
    assert [cmd[0] for cmd in cmds] == [str(tree.root / ".sph" / "venv" / "bin" / "python")]


def test_commit_fails_on_doc_drift_without_the_harness_environment(
    vf: Any, tree: Tree, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The doc-drift check fails with the message; the project's checks do not start."""
    Path(_python(tree)).unlink()
    _changes(vf, monkeypatch, SOURCE)
    assert vf.main(["--commit"]) == 1
    assert tree.calls() == []
    err = capsys.readouterr().err.splitlines()
    assert err[-3:] == [
        f"[doc-drift] {harness_missing(tree.root)}",
        "[doc-drift] FAIL",
        "[verify] FAIL (doc drift; no test was run)",
    ]


# --------------------------------------------------------------------------- #
# The two checks alone, for CI
# --------------------------------------------------------------------------- #


def test_lane_check_forwards_the_branch_and_runs_no_command(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    branch = SAMPLE_NAMES.branch(45)
    seen: list[Any] = []

    def lane(branch_override: Any = None) -> int:
        seen.append(branch_override)
        return 1

    monkeypatch.setattr(vf.lane_check, "run", lane)
    assert vf.main(["--lane-check", "--branch", branch]) == 1
    assert vf.main(["--lane-check"]) == 1
    assert seen == [branch, None]
    assert tree.calls() == []


def test_doc_drift_checks_the_tracked_change_set_with_the_branch(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    _docs(tree)
    monkeypatch.setattr(vf.change_set, "paths", lambda: [SOURCE])
    assert vf.main(["--doc-drift", "--branch", "feature"]) == 1
    out = capfd.readouterr().out
    assert f"--branch feature --paths {SOURCE}" in out.splitlines()[0]
    assert f"stale: {DOC}" in out
    assert out.splitlines()[-1] == "[doc-drift] FAIL (exit 1)"


def test_doc_drift_passes_a_clean_change_set(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    _docs(tree)
    monkeypatch.setattr(vf.change_set, "paths", lambda: [SOURCE, DOC])
    assert vf.main(["--doc-drift"]) == 0
    assert capfd.readouterr().out.splitlines()[-1] == "[doc-drift] PASS"


def test_doc_drift_fails_closed_when_git_cannot_give_the_change_set(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(vf.change_set, "paths", lambda: None)
    assert vf.main(["--doc-drift"]) == 1
    assert "[doc-drift] FAIL (the change set could not be computed: git failure)" in capsys.readouterr().out


def test_doc_drift_runs_in_a_hostile_project(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], hostile_project: Path
) -> None:
    monkeypatch.setattr(vf.change_set, "paths", lambda: ["README.md"])
    assert vf.main(["--doc-drift"]) == 0, capfd.readouterr().err
    assert capfd.readouterr().out.splitlines()[-1] == "[doc-drift] PASS"


def test_doc_drift_without_the_harness_environment_exits_2(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The run cannot start: the message, exit 2."""
    (tree.root / ".sph" / "venv" / "bin" / "python").unlink()
    monkeypatch.setattr(vf.change_set, "paths", lambda: [SOURCE])
    assert vf.main(["--doc-drift"]) == 2
    out, err = capsys.readouterr()
    assert err == f"{harness_missing(tree.root)}\n"
    assert out == ""


# --------------------------------------------------------------------------- #
# All of the harness's tests, measured (CI's SPH Harness tests job)
# --------------------------------------------------------------------------- #


FLOOR_FILE = "SPHarness/scripts/coverage.ini"
# The harness's own pytest settings, the tree's root kept as pytest's root directory.
SETTINGS = ["-c", "SPHarness/pytest.ini", "--rootdir=."]
PYTEST_RERUN = (
    "[harness] rerun the failing ones: SPHarness/sph SPHarness/scripts/verify.py --quick <their node ids>; "
    "debug one: .sph/venv/bin/python -m pytest <node id> --confcutdir=SPHarness/tests"
)


def _floor(tree: Tree, text: str = "[harness]\nfloor = 98.50\n") -> None:
    path = tree.root / FLOOR_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _python(tree: Tree) -> str:
    return str(tree.root / ".sph" / "venv" / "bin" / "python")


def _copy_rerun(tree: Tree, directory: str) -> str:
    return (
        f"[harness] run in a copy of SPHarness/ alone; rerun one there: cd {directory} && {_python(tree)} -m pytest "
        "<node id> --confcutdir=SPHarness/tests"
    )


MARKED = ["SPHarness/tests/docs/test_b_project.py", "SPHarness/tests/test_a_project.py"]


def _marked(tree: Tree) -> None:
    """The tree's test modules: the ones of :data:`MARKED`, marked ``project_check``, and one that is not."""
    for module in MARKED:
        write_step(tree.root, module, "import pytest\npytestmark = pytest.mark.project_check\n")
    write_step(tree.root, "SPHarness/tests/test_c.py", "")


def _runs(run: _Pytest) -> tuple[str, str]:
    """The directories of the two runs of the harness's tests."""
    first, second = (kwargs["cwd"] for cmd, kwargs in run.calls if cmd[2] == "pytest")
    return first, second


def test_the_first_run_is_in_a_copy_of_the_harness_alone(
    vf: Any, tree: Tree, fake_pytest: _Pytest, tmp_path: Path
) -> None:
    """The copy of the checked tree's ``SPHarness/``, without what is not the harness's; the directory goes
    once the run passed. The tree is as it was. A link is copied as it is: one that leads nowhere, such as an editor's
    lock file, stops no run."""
    for name in (
        "SPHarness/tests/test_a.py",
        "SPHarness/tests/__pycache__/test_a.pyc",
        "SPHarness/.pytest_cache/x",
        "SPHarness/.git",
        "README.md",
    ):
        path = tree.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding="utf-8")
    (tree.root / "SPHarness" / "tests" / ".#test_a.py").symlink_to("user@host.1234")
    assert vf.main(["--harness-tests"]) == 0
    assert fake_pytest.held[0] == [
        "SPHarness",
        "SPHarness/scripts",
        "SPHarness/scripts/coverage.ini",
        "SPHarness/tests",
        "SPHarness/tests/.#test_a.py",
        "SPHarness/tests/test_a.py",
    ]
    first, second = _runs(fake_pytest)
    assert second == str(tree.root)
    assert Path(first).parent == tmp_path.resolve()  # the temporary directory of the test
    assert not Path(first).exists()
    assert (tree.root / "SPHarness" / "tests" / "__pycache__").is_dir()


@pytest.mark.parametrize(("code", "checks", "expected"), [(0, 0, 0), (2, 1, 2), (0, 5, 5)])
def test_the_second_run_is_the_project_checks_in_the_tree_whatever_the_first_gave(
    vf: Any,
    tree: Tree,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    code: int,
    checks: int,
    expected: int,
) -> None:
    """Not measured, on the modules that hold them; the exit code is the first that is not 0; a red second run says how
    to rerun."""
    _floor(tree)
    _marked(tree)
    run = _Pytest(tree, code, checks=checks)
    _fake(vf, monkeypatch, run)
    assert vf.main(["--harness-tests"]) == expected
    second, kwargs = run.calls[-1]
    assert second == [
        *(_python(tree), "-m", "pytest", *MARKED, "-m", "project_check"),
        *(*SETTINGS, "--confcutdir=SPHarness/tests", "-n", "auto"),
    ]
    assert kwargs["cwd"] == str(tree.root)
    lines = capsys.readouterr().out.splitlines()
    assert (PYTEST_RERUN in lines) is bool(checks)
    assert (_copy_rerun(tree, _runs(run)[0]) in lines) is bool(code)


def test_a_red_measured_run_keeps_its_code_and_checks_no_floor(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _floor(tree)
    run = _Pytest(tree, 2)
    _fake(vf, monkeypatch, run)
    assert vf.main(["--harness-tests"]) == 2
    [(cmd, kwargs), (second, _)] = run.calls
    assert "project_check" in second
    assert cmd == [
        _python(tree),
        "-m",
        "pytest",
        "SPHarness/tests",
        *SETTINGS,
        "--confcutdir=SPHarness/tests",
        "-n",
        "auto",
        "--cov=SPHarness/scripts",
        "--cov-config=SPHarness/scripts/coverage.ini",
        "--no-cov-on-fail",
    ]
    # The environment this process received, nothing of the project's added, and no place of its modules.
    given = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    assert {**kwargs["env"], WORKERS: None, LOCK: None} == {**given, WORKERS: None, LOCK: None}
    out = capsys.readouterr().out
    assert _copy_rerun(tree, kwargs["cwd"]) in out.splitlines()
    assert Path(kwargs["cwd"], FLOOR_FILE).is_file()  # kept, to rerun a test there
    assert "coverage of SPHarness/scripts" not in out


@pytest.mark.parametrize(
    ("total", "floor", "code", "line"),
    [
        ("98.5000", "98.50", 0, "[harness] coverage of SPHarness/scripts: 98.50 % (floor 98.50 %)"),
        ("98.4999", "98.50", 1, "[harness] FAIL (coverage of SPHarness/scripts 98.49 % is below the floor 98.50 %)"),
        ("99.0100", "90.00", 0, "[harness] coverage of SPHarness/scripts: 99.01 % (floor 90.00 %)"),
    ],
)
def test_a_green_measured_run_checks_the_floor(
    vf: Any,
    tree: Tree,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    total: str,
    floor: str,
    code: int,
    line: str,
) -> None:
    """The total read at four decimals, rounded down to two, held to the floor: below fails, above passes however
    far. It is read in the copy, which a figure below the floor keeps."""
    _floor(tree, f"[run]\nsource = SPHarness/scripts\n\n[harness]\nfloor = {floor}\n")
    run = _Pytest(tree, total=f"{total}\n")
    _fake(vf, monkeypatch, run)
    assert vf.main(["--harness-tests"]) == code
    assert run.cmds()[1] == [
        _python(tree),
        "-m",
        "coverage",
        "report",
        "--rcfile=SPHarness/scripts/coverage.ini",
        "--format=total",
        "--precision=4",
    ]
    copy, _ = _runs(run)
    assert run.calls[1][1]["cwd"] == copy
    lines = capsys.readouterr().out.splitlines()
    after = lines[lines.index(line) + 1 :]
    assert after == ([_copy_rerun(tree, copy)] if code else [])
    assert Path(copy).exists() is bool(code)


@pytest.mark.parametrize(("total", "total_code"), [("98.6", 1), ("not a number", 0)])
def test_an_unreadable_total_fails(
    vf: Any,
    tree: Tree,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    total: str,
    total_code: int,
) -> None:
    _floor(tree)
    _fake(vf, monkeypatch, _Pytest(tree, total=total, total_code=total_code))
    assert vf.main(["--harness-tests"]) == 1
    out = capsys.readouterr().out
    assert "\n[harness] FAIL (the coverage total of SPHarness/scripts could not be read: " in out


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (None, "cannot be read"),
        ("[run]\nsource = x\n", "[harness] floor is not set"),
        ("[harness]\nfloor = 98.5\n", "[harness] floor is not a percentage with two decimals: '98.5'"),
        ("[harness]\nfloor = 100.01\n", "[harness] floor is not a percentage with two decimals: '100.01'"),
        ("not an ini", "cannot be read"),
    ],
)
def test_a_bad_floor_exits_2_before_any_run(
    vf: Any,
    tree: Tree,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str | None,
    why: str,
) -> None:
    if text is not None:
        _floor(tree, text)
    run = _Pytest(tree)
    _fake(vf, monkeypatch, run)
    assert vf.main(["--harness-tests"]) == 2
    assert run.calls == []
    err = capsys.readouterr().err
    assert err.startswith(f"error: {tree.root / FLOOR_FILE}: ")
    assert why in err


def test_harness_tests_without_the_harness_environment_exit_2(
    vf: Any, tree: Tree, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No fallback to the running interpreter."""
    (tree.root / ".sph" / "venv" / "bin" / "python").unlink()
    _floor(tree)
    run = _Pytest(tree)
    _fake(vf, monkeypatch, run)
    assert vf.main(["--harness-tests"]) == 2
    assert run.calls == []
    assert capsys.readouterr().err == f"{harness_missing(tree.root)}\n"


# --------------------------------------------------------------------------- #
# --harness-checks
# --------------------------------------------------------------------------- #

LINTED = ["check", "format", "mypy"]


def test_the_harness_checks_run_then_its_tests(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """On the harness's environment, from the directory that holds ``SPHarness/``. Ruff finds the settings closest to a
    file by itself; mypy is given its own."""
    assert vf.main(["--harness-checks"]) == 0
    assert tree.order() == [*LINTED, "harness", "project checks"]
    python = _python(tree)
    assert [(cmd, kwargs["cwd"]) for cmd, kwargs in fake_pytest.calls[:3]] == [
        ([python, "-m", "ruff", "check", "SPHarness"], str(tree.root)),
        ([python, "-m", "ruff", "format", "--check", "SPHarness"], str(tree.root)),
        ([python, "-m", "mypy", "--config-file", "SPHarness/mypy.ini", "SPHarness"], str(tree.root)),
    ]
    assert _last(capfd) == ["[verify] PASS"]


@pytest.mark.parametrize(("red", "what"), [({"format"}, "format"), ({"check", "mypy"}, "lint, types")])
def test_a_red_harness_check_stops_before_its_tests(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], red: set[str], what: str
) -> None:
    """The three run whatever the first gives."""
    fake_pytest.red = red
    assert vf.main(["--harness-checks"]) == 1
    assert tree.order() == LINTED
    assert _last(capfd) == [f"[verify] FAIL ({what}; no test was run)"]


def test_a_red_harness_test_run_fails_the_harness_checks(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """1, whatever pytest's code."""
    fake_pytest.code = 5
    assert vf.main(["--harness-checks"]) == 1
    assert _last(capfd) == ["[verify] FAIL (harness tests)"]


@pytest.mark.parametrize("missing", [{"mypy"}, {"ruff", "mypy"}])
def test_a_missing_tool_stops_the_harness_checks_with_the_command(
    vf: Any, submodule: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], missing: set[str]
) -> None:
    """Before any check: none is skipped. Nothing was checked, so nothing is said of the tests that were not run."""
    fake_pytest.missing = missing
    assert vf.main(["--harness-checks"]) == 2
    assert submodule.calls() == []
    out, err = capfd.readouterr()
    names = " and ".join(tool for tool in ("ruff", "mypy") if tool in missing)
    assert (out, err) == (
        "",
        f"error: {names} missing from the harness's environment — run: "
        "python3 SPHarness/scripts/harness_env.py --setup --lint\n",
    )


def test_the_harness_checks_without_the_environment_exit_2(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    (tree.root / ".sph" / "venv" / "bin" / "python").unlink()
    assert vf.main(["--harness-checks"]) == 2
    assert fake_pytest.calls == []
    assert capfd.readouterr() == ("", f"{harness_missing(tree.root)}\n")


def test_the_harness_checks_with_a_bad_floor_exit_2(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    _floor(tree, "")
    assert vf.main(["--harness-checks"]) == 2
    assert tree.order() == LINTED
    assert "[harness] floor is not set" in capfd.readouterr().err


# --------------------------------------------------------------------------- #
# The turns of the heavy runs: the machine's lock
# --------------------------------------------------------------------------- #

# Each heavy run, all passing, the moment its wait ended marked `released`: after its checks, before its first test.
WAITED = {
    "--commit": ["check", "released", "test-impacted", "harness"],
    "--full": ["check", "released", "test-all", "harness", "project checks"],
    "--harness-tests": ["released", "harness", "project checks"],
    "--harness-checks": [*LINTED, "released", "harness", "project checks"],
}
TESTS = {"test", "test-impacted", "test-all", "harness", "project checks"}
GAVE_UP = "[verify] FAIL (lock could not run; no test was run)"
# The other run that holds the lock, as the holder line names it.
HOLDER = "(verify.py --full in /another/tree)"


@pytest.fixture
def lock(vf: Any) -> Any:
    """``verify_lock``, as ``verify`` uses it."""
    return vf.verify_lock


def _release_when_waiting(lock: Any, tree: Tree, holder: LockHolder, monkeypatch: pytest.MonkeyPatch) -> None:
    """The run's first pause in its wait records ``released`` and ends the holder's turn."""

    def release(seconds: float) -> None:
        tree.record(verb="released")
        holder.release()

    monkeypatch.setattr(lock, "sleep", release)


def _busy(path: Path) -> bool:
    """Whether another holds the lock at ``path`` (``flock`` is per open file: this process's own turn counts)."""
    fd = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


@pytest.mark.parametrize("mode", list(WAITED))
def test_each_heavy_run_waits_for_the_lock_before_its_tests(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    lock: Any,
    lock_holder: Callable[..., LockHolder],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    _changes(vf, monkeypatch, ALL_HARNESS)
    holder = lock_holder()
    _release_when_waiting(lock, tree, holder, monkeypatch)
    assert vf.main([mode]) == 0
    assert tree.order() == WAITED[mode]
    waiting = [line for line in capfd.readouterr().err.splitlines() if line.startswith("[verify] waiting for")]
    assert waiting == [
        f"[verify] waiting for pid {holder.pid} {HOLDER} to free the lock {lock.lock_path()}: one heavy run at a time "
        "on this machine"
    ]


def test_the_pre_commit_run_holds_the_lock_through_both_test_parts(
    vf: Any, tree: Tree, fake_pytest: _Pytest, lock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The project's tests inherit the variable that says it is held; the harness's tests start while it is."""
    _changes(vf, monkeypatch, ALL_HARNESS)
    write_brick(tree.root, "verify.sh", 'echo "$1 ${SPH_VERIFY_LOCK_HELD-unset}" >>held.txt')
    path = lock.lock_path()
    busy: list[bool] = []

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "pytest" in cmd:
            busy.append(_busy(path))
        return fake_pytest(cmd, **kwargs)

    _fake(vf, monkeypatch, run)
    assert vf.main(["--commit"]) == 0
    assert (tree.root / "held.txt").read_text(encoding="utf-8") == f"check unset\ntest-impacted {path}\n"
    assert busy == [True]
    assert not _busy(path)
    assert "SPH_VERIFY_LOCK_HELD" not in os.environ


def test_quick_and_runs_that_stop_before_their_tests_never_wait(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    lock: Any,
    lock_holder: Callable[..., LockHolder],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    lock_holder()
    monkeypatch.setattr(lock, "sleep", lambda seconds: pytest.fail("the run waited for the lock"))
    assert vf.main(["--quick", "tests/a.py", "SPHarness/tests/test_h.py"]) == 0
    tree.brick(check=1)
    assert vf.main(["--commit"]) == 1
    Path(_python(tree)).unlink()
    assert vf.main(["--harness-tests"]) == 2
    assert tree.order() == ["test", "harness", "check"]
    assert "waiting for" not in capfd.readouterr().err


@pytest.mark.parametrize("mode", ["--commit", "--harness-tests"])
def test_a_run_without_the_lock_repeats_the_warning_before_its_last_line(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    """Once where the lock would be taken, once at the end: ``--harness-tests``, with no verdict, ends on it."""
    _changes(vf, monkeypatch, ALL_HARNESS)
    (tmp_path / "a file").write_text("", encoding="utf-8")
    monkeypatch.setenv("SPH_VERIFY_LOCK", str(tmp_path / "a file" / "verify.lock"))
    assert vf.main([mode]) == 0
    assert tree.order() == [verb for verb in WAITED[mode] if verb != "released"]
    lines = capfd.readouterr().err.splitlines()
    warnings = [line for line in lines if line.startswith("[verify] warning: no lock")]
    assert len(warnings) == 2
    assert warnings[0] == warnings[1]
    last = [_whole(mode.removeprefix("--")), warnings[0], *(["[verify] PASS"] if mode != "--harness-tests" else [])]
    assert lines[-len(last) :] == last


def test_without_the_lock_the_warning_comes_before_the_verdict_and_its_rerun_line(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """The line before a failed verdict still says how to rerun."""
    tree.brick(test_all=1)
    (tmp_path / "a file").write_text("", encoding="utf-8")
    monkeypatch.setenv("SPH_VERIFY_LOCK", str(tmp_path / "a file" / "verify.lock"))
    assert vf.main(["--full"]) == 1
    whole, warning, rerun, verdict = _last(capfd, 4)
    assert whole == _whole("full")
    assert warning.startswith("[verify] warning: no lock ")
    assert (rerun, verdict) == (RERUN, "[verify] FAIL (test-all)")


@pytest.mark.parametrize("mode", list(WAITED))
def test_a_run_gives_up_after_waiting_too_long(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    lock: Any,
    lock_holder: Callable[..., LockHolder],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    """A holder that stays: exit 2, and no test."""
    monkeypatch.setattr(lock, "WAIT_LIMIT", 0.3)
    monkeypatch.setattr(lock, "INTERVAL", 0.05)
    _changes(vf, monkeypatch, ALL_HARNESS)
    holder = lock_holder()
    assert vf.main([mode]) == 2
    assert not TESTS & set(tree.order())
    lines = capfd.readouterr().err.splitlines()
    # The time waited is the real one, which a loaded machine stretches: any number of seconds.
    given_up = re.compile(
        re.escape(f"[verify] gave up waiting for the lock {lock.lock_path()}: busy for ")
        + r"\d+ s"
        + re.escape(f", now held by pid {holder.pid} {HOLDER}")
    )
    if mode == "--harness-tests":
        assert given_up.fullmatch(lines[-1])
    else:
        assert given_up.fullmatch(lines[-3])
        assert lines[-2:] == [_whole(mode.removeprefix("--")), GAVE_UP]


def test_the_limit_never_stops_tests_already_started(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    lock: Any,
    lock_holder: Callable[..., LockHolder],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit counts the wait alone: once the holder ended in time, the tests run to the end, longer than it."""
    monkeypatch.setattr(lock, "WAIT_LIMIT", 0.3)
    _changes(vf, monkeypatch, ALL_HARNESS)
    _release_when_waiting(lock, tree, lock_holder(), monkeypatch)

    def slow(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if "pytest" in cmd:
            time.sleep(0.5)
        return fake_pytest(cmd, **kwargs)

    _fake(vf, monkeypatch, slow)
    assert vf.main(["--commit"]) == 0
    assert tree.order() == WAITED["--commit"]


# --------------------------------------------------------------------------- #
# Where the tests run
# --------------------------------------------------------------------------- #

IN_DOCKER = "[verify] tests in Docker"
MACHINE_PART = "[verify] tests of this machine: passed"


@pytest.fixture
def docker_tree(tree: Tree, fake_docker: FakeDocker) -> Tree:
    """``tree``, a main checkout whose own settings say ``docker``, and a brick that writes the place it is handed."""
    subprocess.run(["git", "init", "-q", str(tree.root)], check=True)
    write_settings(tree.root, {"tests_in": "docker"}, "settings.local.json")
    write_brick(tree.root, "verify.sh", 'echo "$1 ${SPH_TESTS_IN-unset}" >>places.txt')
    return tree


def _places(tree: Tree) -> list[str]:
    return (tree.root / "places.txt").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("mode", ["--full", "--harness-tests", "--harness-checks"])
def test_the_full_modes_never_use_docker(
    vf: Any,
    docker_tree: Tree,
    fake_pytest: _Pytest,
    fake_docker: FakeDocker,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    mode: str,
) -> None:
    """Whatever the setting, and what the caller was handed: the project's tests are told so."""
    monkeypatch.setenv("SPH_TESTS_IN", "docker")
    assert vf.main([mode]) == 0
    assert fake_docker.calls() == []
    assert [cmd[2] for cmd in fake_pytest.cmds() if cmd[2] == "pytest"] == ["pytest", "pytest"]
    if mode == "--full":
        assert "test-all machine" in _places(docker_tree)


@pytest.mark.parametrize("mode", [["--commit"], ["--quick", "tests/a.py", "SPHarness/tests/test_h.py"]])
@pytest.mark.parametrize("asked", [True, False])
def test_the_place_is_said_once_and_handed_to_both_sides(
    vf: Any,
    docker_tree: Tree,
    fake_pytest: _Pytest,
    capfd: pytest.CaptureFixture[str],
    mode: list[str],
    asked: bool,
) -> None:
    """The option wins over the setting, for its run."""
    assert vf.main([*mode, *(["--tests-in", "machine"] if asked else [])]) == 0
    where, line = ("machine", HERE) if asked else ("docker", IN_DOCKER)
    assert _places(docker_tree)[-1].split()[1] == where
    [cmd] = fake_pytest.cmds()
    assert (cmd[2:3] == ["pytest"]) is asked
    if not asked:
        assert cmd[1:3] == [str(HARNESS_SCRIPTS / "tests_place.py"), "--"]
        assert fake_pytest.calls[0][1]["env"]["SPH_TESTS_IN"] == "docker"
    lines = capfd.readouterr().err.splitlines()
    assert [each for each in lines if each in (HERE, IN_DOCKER)] == [line]


def test_without_docker_the_tests_run_here_and_the_warning_is_repeated(
    vf: Any, docker_tree: Tree, fake_pytest: _Pytest, fake_docker: FakeDocker, capfd: pytest.CaptureFixture[str]
) -> None:
    fake_docker.says(version={"exit": 1, "error": "no daemon"})
    assert vf.main(["--commit"]) == 0
    assert _places(docker_tree) == ["check unset", "test-impacted machine"]
    assert [cmd[2] for cmd in fake_pytest.cmds()] == ["pytest"]
    lines = capfd.readouterr().err.splitlines()
    warning = "[verify] warning: the tests run on this machine, not in Docker: Docker does not answer (no daemon)"
    assert lines.count(warning) == 2
    assert lines[lines.index(warning) + 1] == HERE
    assert lines[-3:] == [_whole("commit"), warning, "[verify] PASS"]


def test_the_part_of_this_machine(
    vf: Any,
    docker_tree: Tree,
    fake_pytest: _Pytest,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """In Docker, the tests marked ``on_machine`` and the project checks of the same modules run here too; a run whose
    modules hold none, or that names other tests of them, has no such part."""
    _marked(docker_tree)
    module = "SPHarness/tests/sub/test_m.py"
    write_step(docker_tree.root, module, "import pytest\n\n@pytest.mark.on_machine\ndef test_m():\n    pass\n")
    expression = ["-m", "on_machine or project_check"]

    def here() -> list[list[str]]:
        """What each run on this machine was given, up to the settings."""
        given = [cmd[3 : cmd.index("-c")] for cmd in fake_pytest.cmds() if cmd[1:3] == ["-m", "pytest"]]
        fake_pytest.calls.clear()
        return given

    assert vf.main(["--commit"]) == 0
    # The container takes them too: the same modules, with no choice among their tests.
    in_docker = ["--", "SPHarness/tests", *SETTINGS, "--confcutdir=SPHarness/tests", "-n", "auto"]
    assert [cmd[2:] for cmd in fake_pytest.cmds() if cmd[1].endswith("tests_place.py")] == [in_docker]
    assert here() == [[MARKED[0], module, MARKED[1], *expression]]
    assert MACHINE_PART in capfd.readouterr().err.splitlines()

    assert vf.main(["--quick", f"{module}::test_m", "SPHarness/tests/test_c.py"]) == 0
    assert here() == [[f"{module}::test_m", *expression]]

    fake_pytest.code = fake_pytest.checks = 5  # pytest's code when it is left with no test
    capfd.readouterr()
    assert vf.main(["--quick", f"{module}::test_other"]) == 0
    assert vf.main(["--quick", "SPHarness/tests/test_c.py"]) == 0
    assert "tests of this machine" not in capfd.readouterr().err

    fake_pytest.code = fake_pytest.checks = 1
    assert vf.main(["--quick", module]) == 1
    assert _last(capfd) == ["[verify] FAIL (tests of this machine)"]


def test_the_time_of_the_harness_tests_is_kept(
    vf: Any,
    tree: Tree,
    fake_pytest: _Pytest,
    fake_docker: FakeDocker,
    lock: Any,
    lock_holder: Callable[..., LockHolder],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """In the main checkout, by a green pre-commit run of all of them: its two parts, without the wait for its turn."""
    main = tmp_path / "main"
    write_settings(main, {"tests_in": "docker", "gate_runs_at_once": 2}, "settings.local.json")
    monkeypatch.setattr(vf.tests_place, "main_checkout", lambda tree: main)
    subprocess.run(["git", "init", "-q", "-b", SAMPLE_NAMES.branch(7), str(tree.root)], check=True)
    _marked(tree)
    later = [0.0]  # what the runs and the waits of this test last, in seconds
    clock = vf.monotonic
    monkeypatch.setattr(vf, "monotonic", lambda: clock() + later[0])

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        names = [Path(word).name for word in cmd[:5]]
        later[0] += 100 if "tests_place.py" in names else 20 if "pytest" in names else 0
        return fake_pytest(cmd, **kwargs)

    _fake(vf, monkeypatch, run)
    file = main / ".sph" / "verify" / "times.jsonl"

    def kept() -> list[dict[str, Any]]:
        return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []

    def last() -> dict[str, Any]:
        return {name: value for name, value in kept()[-1].items() if name != "at"}

    # The wait for a run that is alone, then the time of both parts.
    holder = lock_holder()

    def release(seconds: float) -> None:
        later[0] += 1000
        holder.release()

    monkeypatch.setattr(lock, "sleep", release)
    assert vf.main(["--commit"]) == 0
    assert last() == {"branch": SAMPLE_NAMES.branch(7), "where": "docker", "alone": True, "seconds": 120}
    assert datetime.fromisoformat(kept()[0]["at"]).utcoffset() == timedelta(0)

    other = lock_holder("--commit", "/another/tree", 2)
    assert vf.main(["--commit"]) == 0
    assert last()["alone"] is False
    other.release()
    fake_docker.says(version={"exit": 1, "error": "no daemon"})
    assert vf.main(["--commit"]) == 0
    assert last() == {"branch": SAMPLE_NAMES.branch(7), "where": "machine", "alone": True, "seconds": 20}
    assert len(kept()) == 3

    # A red run, one of a few modules, one where the harness is a submodule, one in CI.
    fake_pytest.code = 1
    assert vf.main(["--commit"]) == 1
    fake_pytest.code = 0
    select = vf.harness_select
    with monkeypatch.context() as patch:
        patch.setattr(select, "select", lambda paths, root: select.Selection(select.MODULES, [MARKED[0]], "why"))
        assert vf.main(["--commit"]) == 0
    with monkeypatch.context() as patch:
        patch.setattr(vf.harness_submodule, "is_submodule", lambda root: True)
        assert vf.main(["--commit"]) == 0
    with monkeypatch.context() as patch:
        patch.setenv("CI", "true")
        assert vf.main(["--commit"]) == 0
    assert len(kept()) == 3

    file.unlink()
    file.mkdir()
    capfd.readouterr()
    assert vf.main(["--commit"]) == 0
    assert _last(capfd) == ["[verify] PASS"]


@pytest.mark.parametrize("key", ["tests_in", "gate_runs_at_once"])
def test_a_setting_that_cannot_be_used_stops_before_anything(
    vf: Any, docker_tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], key: str
) -> None:
    write_settings(docker_tree.root, {key: "many"}, "settings.local.json")
    assert vf.main(["--commit"]) == 2
    assert not (docker_tree.root / "places.txt").exists()
    assert f".sph/settings.local.json: {key} must be " in capfd.readouterr().err


def test_the_setting_gives_the_number_of_runs_at_once(
    vf: Any,
    docker_tree: Tree,
    fake_pytest: _Pytest,
    lock: Any,
    lock_holder: Callable[..., LockHolder],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_settings(docker_tree.root, {"gate_runs_at_once": 2}, "settings.local.json")
    lock_holder("--commit", "/another/tree", 2)
    monkeypatch.setattr(lock, "sleep", lambda seconds: pytest.fail("the run waited for the lock"))
    assert vf.main(["--commit"]) == 0


def test_the_temporary_directory_of_a_run(
    vf: Any, tree: Tree, fake_pytest: _Pytest, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """Its own: it goes with a green run, what nobody may write in it included, and stays after a red one, which names
    it."""

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        done = fake_pytest(cmd, **kwargs)
        closed = fake_pytest.temporary[-1] / "a" / "b"
        closed.mkdir(parents=True)
        (closed / "file").touch()
        closed.chmod(0o500)
        closed.parent.chmod(0)
        return done

    _fake(vf, monkeypatch, run)
    quick = ["--quick", "SPHarness/tests/test_h.py"]
    fake_pytest.code = 1
    assert vf.main(quick) == 1
    [red] = fake_pytest.temporary
    assert red.is_dir()
    assert f"[harness] the temporary files of this run are in {red}" in capfd.readouterr().out.splitlines()
    fake_pytest.code = 0
    assert vf.main(quick) == 0
    green = fake_pytest.temporary[-1]
    assert red.is_dir() and green != red and not green.exists()
    assert str(green) not in capfd.readouterr().out
    (red / "a").chmod(0o700)  # pytest deletes the directory of this test


def test_a_run_that_is_stopped_leaves_no_temporary_file(
    vf: Any, tree: Tree, fake_pytest: _Pytest, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """Nor the copy of the harness that a full run makes; what a test closed goes too, soon after the run."""
    copies: list[Path] = []

    def run(cmd: list[str], **kwargs: Any) -> Any:
        if "pytest" not in cmd:
            return fake_pytest(cmd, **kwargs)
        fake_pytest(cmd, **kwargs)
        copies.append(Path(kwargs["cwd"]))
        closed = fake_pytest.temporary[-1] / "a"
        closed.mkdir()
        (closed / "file").touch()
        closed.chmod(0o500)
        raise vf.processes.Stopped(signal.SIGTERM)

    _fake(vf, monkeypatch, run)
    assert vf.main(["--harness-tests"]) == 143
    [copy], [temporary] = copies, fake_pytest.temporary
    assert copy != tree.root
    end = time.monotonic() + 20
    while copy.exists() or temporary.exists():
        assert time.monotonic() < end, (copy.exists(), temporary.exists())
        time.sleep(0.05)
    assert _last(capfd) == ["[verify] stopped by SIGTERM"]


@pytest.mark.parametrize("prefix", ["sph-tests-", "sph-harness-alone-"])
def test_a_run_that_is_stopped_while_it_deletes_leaves_nothing(
    vf: Any, tree: Tree, fake_pytest: _Pytest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prefix: str
) -> None:
    """The deletion that follows a green run takes seconds for a large directory."""
    real = shutil.rmtree
    stopped: list[Path] = []

    def rmtree(path: Any, **kwargs: Any) -> None:
        if Path(path).name.startswith(prefix) and not stopped:
            stopped.append(Path(path))
            raise vf.processes.Stopped(signal.SIGINT)
        real(path, **kwargs)

    monkeypatch.setattr(vf.shutil, "rmtree", rmtree)
    assert vf.main(["--harness-tests"]) == 130
    assert stopped[0].name.startswith(prefix)
    end = time.monotonic() + 20
    while left := [*tmp_path.glob("sph-tests-*"), *tmp_path.glob("sph-harness-alone-*")]:
        assert time.monotonic() < end, left
        time.sleep(0.05)


@pytest.mark.parametrize(
    ("side", "how"),
    [
        ("harness", signal.SIGINT),
        ("harness", signal.SIGTERM),
        ("harness", signal.SIGHUP),
        ("brick", signal.SIGINT),
        ("brick", signal.SIGTERM),
        ("harness", 0),
        ("harness", 1),
    ],
)
@pytest.mark.many_files("the scripts of the harness, committed in the repository that is sent to the container")
def test_no_container_is_left(
    small_harness: Path, fake_docker: FakeDocker, monkeypatch: pytest.MonkeyPatch, side: str, how: int
) -> None:
    """After a pre-commit run that was stopped by a signal, which reaches the container through the project's shell
    too, or that ended, green or red."""
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)
    tree = Tree(small_harness)
    subprocess.run(["git", "init", "-q", str(tree.root)], check=True)
    # What the container receives is read, and a test that reads the templates is on a list: they are ignored here.
    (tree.root / ".gitignore").write_text("agent_templates/\n", encoding="utf-8")
    write_harness_python(tree.root)
    write_settings(tree.root, {**SAMPLE_SETTINGS, "tests_in": "docker"})
    own = '.sph/venv/bin/python SPHarness/scripts/tests_place.py --tree -- tests; code=$?; echo "$code"; exit "$code"'
    _says(tree, ("test-impacted", own if side == "brick" else "exit 0"))
    signalled = isinstance(how, signal.Signals)
    fake_docker.says(run={"sleep": 60} if signalled else {"exit": how})
    run = subprocess.Popen(
        [sys.executable, "SPHarness/scripts/verify.py", "--commit"], cwd=tree.root, stderr=subprocess.PIPE, text=True
    )
    if signalled:
        while not fake_docker.started():
            assert run.poll() is None, run.communicate()
            time.sleep(0.05)
        assert len(fake_docker.containers()) == 1
        run.send_signal(how)
    _, err = run.communicate(timeout=60)
    assert run.returncode == (128 + how if signalled else how), err
    assert fake_docker.containers() == []
    if signalled:
        assert err.splitlines()[-1] == f"[verify] stopped by {signal.Signals(how).name}"


# --------------------------------------------------------------------------- #
# The harness's coverage settings
# --------------------------------------------------------------------------- #


def test_the_coverage_settings_measure_the_harness_with_its_children() -> None:
    import configparser

    text = (HARNESS_SCRIPTS / "coverage.ini").read_text(encoding="utf-8")
    settings = configparser.ConfigParser()
    settings.read_string(text)
    assert settings["run"]["source"] == "SPHarness/scripts"
    assert settings["run"]["patch"] == "subprocess"
    assert settings["run"]["data_file"].startswith(".sph/coverage/")
    assert re.fullmatch(r"\d{2,3}\.\d{2}", settings["harness"]["floor"])
    # The floor is verify.py's alone: neither coverage nor pytest-cov fails the run.
    assert [section for section in settings.sections() if "fail_under" in settings[section]] == []


def test_the_coverage_counts_update_harness_run_from_a_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The tests of the move run the script from the sample's own checkout of the harness: under another path."""
    script = "SPHarness/scripts/update_harness.py"
    measured, copy = tmp_path / "measured", tmp_path / "copy"
    write_files(
        measured, {script: "print('moved')\n", FLOOR_FILE: (HARNESS_SCRIPTS / "coverage.ini").read_text("utf-8")}
    )
    write_files(measured, {"driver.py": "import subprocess, sys\nsubprocess.run(sys.argv[1:], check=True)\n"})
    write_files(copy, {script: "print('moved')\n"})
    # The measured run of these tests sets them for its own children.
    for name in [name for name in os.environ if name.startswith("COV")]:
        monkeypatch.delenv(name)

    def coverage(command: str, *args: str) -> str:
        whole = [sys.executable, "-m", "coverage", command, f"--rcfile={FLOOR_FILE}", *args]
        return subprocess.run(whole, cwd=measured, capture_output=True, text=True, check=True).stdout.strip()

    coverage("run", "driver.py", sys.executable, str(copy / script))
    coverage("combine")
    assert coverage("report", "--format=total") == "100"


# --------------------------------------------------------------------------- #
# The harness as a submodule
# --------------------------------------------------------------------------- #

PROJECT_CHECKS = [*MARKED, "-m", "project_check", *SETTINGS, "--confcutdir=SPHarness/tests", "-n", "auto"]
WHY = "SPHarness/ is a submodule: its own tests run in its repository"


@pytest.fixture
def submodule(tree: Tree) -> Tree:
    """``tree``, a repository whose index records its ``SPHarness`` as a submodule."""
    entry = f"160000,{'a' * 40},SPHarness"
    for args in (["init", "-q"], ["update-index", "--add", "--cacheinfo", entry]):
        subprocess.run(["git", "-C", str(tree.root), *args], check=True)
    _marked(tree)
    return tree


def test_with_a_submodule_the_harness_tests_are_the_project_checks(
    vf: Any, submodule: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    """In the tree, with no copy alone and no floor, not even a readable one."""
    _floor(submodule, "")
    fake_pytest.checks = 1
    assert vf.main(["--harness-tests"]) == 1
    assert fake_pytest.cmds() == [[_python(submodule), "-m", "pytest", *PROJECT_CHECKS]]
    assert fake_pytest.calls[0][1]["cwd"] == str(submodule.root)
    assert f"[harness] running the project checks only ({WHY})" in capfd.readouterr().out.splitlines()


NOT_THERE = (
    "[verify] the harness's own tests were not run (SPHarness/ is a submodule); run them here: "
    "SPHarness/sph SPHarness/scripts/verify.py --quick SPHarness/tests"
)


@pytest.mark.parametrize("red", [False, True], ids=["green", "red"])
def test_with_a_submodule_the_harness_checks_say_the_tests_they_do_not_run(
    vf: Any, submodule: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str], red: bool
) -> None:
    """A green answer must not read as "the harness is good"; the last line, after the verdict, red or green."""
    fake_pytest.red = {"check"} if red else set()
    assert vf.main(["--harness-checks"]) == int(red)
    assert submodule.order() == [*LINTED, *([] if red else ["project checks"])]
    verdict, last = _last(capfd, 2)
    assert verdict.startswith("[verify] FAIL" if red else "[verify] PASS")
    assert last == NOT_THERE


def test_without_a_submodule_the_harness_checks_say_nothing_more(
    vf: Any, tree: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    subprocess.run(["git", "init", "-q", str(tree.root)], check=True)
    assert vf.main(["--harness-checks"]) == 0
    assert "were not run" not in capfd.readouterr().err


def test_with_a_submodule_the_full_run_ends_on_the_project_checks(
    vf: Any, submodule: Tree, fake_pytest: _Pytest, capfd: pytest.CaptureFixture[str]
) -> None:
    assert vf.main(["--full"]) == 0
    assert submodule.order() == ["check", "test-all", "project checks"]
    assert WHY in capfd.readouterr().out


@pytest.mark.parametrize(
    ("changed", "runs"),
    [
        (["docs/product/a.md"], True),  # with a directory, the modules that read the code docs
        ([f"{SAMPLE_TESTS}/test_x.py"], False),
    ],
)
def test_with_a_submodule_the_pre_commit_run_starts_the_project_checks_the_change_set_calls_for(
    vf: Any,
    submodule: Tree,
    fake_pytest: _Pytest,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    changed: list[str],
    runs: bool,
) -> None:
    _changes(vf, monkeypatch, *changed)
    for module in vf.harness_select.CODE_DOC_TESTS:
        write_step(submodule.root, module, "")
    assert vf.main(["--commit"]) == 0
    assert submodule.order() == ["check", "test-impacted", *(["project checks"] if runs else [])]
    assert fake_pytest.cmds() == ([[_python(submodule), "-m", "pytest", *PROJECT_CHECKS]] if runs else [])
    assert (WHY in capfd.readouterr().out) is runs


def test_with_a_submodule_the_quick_run_takes_the_tests_it_is_given(
    vf: Any, submodule: Tree, fake_pytest: _Pytest
) -> None:
    assert vf.main(["--quick", "SPHarness/tests/test_h.py"]) == 0
    assert fake_pytest.cmds()[0][3:4] == ["SPHarness/tests/test_h.py"]
    assert "project_check" not in fake_pytest.cmds()[0]
