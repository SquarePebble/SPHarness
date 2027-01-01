#!/usr/bin/env python3
"""The harness's one entry point to verify a tree: the project's checks and tests, then the harness's own.

The agents, the harness's scripts and CI call this script, never the
project's own gate. The project's part is one brick, ``verify.sh`` of
``scripts/project/`` (``bricks.py``; its interface:
``SPHarness/docs/project-scripts.md``), read from the tree this script checks —
the repository of its own checkout, a worktree or the main checkout — so
that a change of the brick is checked with the brick itself, locally as in
CI. What is common to every project is here: the order of the checks, the
stop before the tests, the harness's own tests and the verdict.

Usage::

    SPHarness/sph SPHarness/scripts/verify.py --quick PATH [PATH ...] [--tests-in docker|machine]
    SPHarness/sph SPHarness/scripts/verify.py --commit [--branch B] [--tests-in docker|machine]
    SPHarness/sph SPHarness/scripts/verify.py --full
    SPHarness/sph SPHarness/scripts/verify.py --after-merge WORKTREE
    SPHarness/sph SPHarness/scripts/verify.py --lane-check [--branch B]
    SPHarness/sph SPHarness/scripts/verify.py --doc-drift [--branch B]
    SPHarness/sph SPHarness/scripts/verify.py --harness-tests
    SPHarness/sph SPHarness/scripts/verify.py --harness-checks

Modes, exactly one per call:

- ``--quick PATH…`` — the named tests, while iterating on them: ``verify.sh
  test`` on the project's paths, then the harness's tests on its own; a side
  with no path starts nothing. A path inside ``SPHarness/tests`` is the
  harness's; a directory that holds it goes to the harness, and also to the
  project unless it is inside ``SPHarness/``.
- ``--commit`` — the pre-commit run, on the change set with the untracked
  files, computed once after a fetch of the base
  (``change_set.fetched_changes``): the lane check (``lane_check.py``), doc
  drift (``check_doc_drift.py``; its warnings are shown when it passes too;
  skipped, with a ``SKIP`` line, when the
  change set is unknown; failed when the harness's environment is missing),
  ``verify.sh check``, ``verify.sh test-impacted``, then the harness's tests
  the change set calls for (``harness_select``), whose first line says how
  many modules run and why. The two verbs get the base and the changed paths
  (``bricks.handed``). ``--branch`` names the task whose story may hold the
  ``Doc-OK`` lines, on a branch that is not the task's, such as its base once
  it is merged; the lane check does not read it, and passes there.
- ``--full`` — every check and every test of the tree: ``verify.sh check``,
  ``verify.sh test-all``, then all the harness's tests, in two runs, as
  ``--harness-tests`` makes them. Not the lane check nor doc drift, which judge
  a change set.
- ``--after-merge WORKTREE`` — the brick ``after_merge.sh`` with the
  worktree's path, run by the finish in the main checkout after a merge; its
  output and nothing else, and its exit code. No brick: nothing, exit 0.
- ``--lane-check`` and ``--doc-drift`` — one harness check alone, on the
  committed change set, for CI; ``--branch`` names the task branch on CI's
  detached checkout.
- ``--harness-tests`` — all of ``SPHarness/tests``, for CI, in two runs; the
  second runs whatever the first gave, and the exit code is the first one
  that is not 0:

  1. all of them, measured, in a fresh temporary directory that holds a copy
     of the tree's ``SPHarness/`` and nothing else: the harness's tests need
     no project, and the project checks are skipped there. It measures
     ``SPHarness/scripts``, child processes included, with the settings of
     ``SPHarness/scripts/coverage.ini``; when it is green, the total, rounded
     down to two decimals, is held to the floor ``[harness] floor`` of that
     file, a tripwire well below the figure: below it, exit 1; above it, by
     however much, the run passes. The directory is removed when the run
     passed, floor included; else it is kept, and the last line says how to
     rerun a test there;
  2. the project checks alone (``-m project_check``, on the modules that hold
     them), in the tree, not measured.

  A floor that cannot be read, or no harness environment: exit 2, before
  any run. Else its exit code is pytest's.
- ``--harness-checks`` — all that checks the harness's own code, what its
  own CI runs: ruff (lint), ruff (format) and mypy on ``SPHarness/``, with the
  harness's settings (``SPHarness/ruff.toml``, ``SPHarness/mypy.ini``), the
  three whatever the first gives; then, when they all pass,
  ``--harness-tests``. The two tools are in the harness's environment only
  when it was built with ``harness_env.py --setup --lint``: without one of
  them, nothing runs, and the message gives that command. When ``SPHarness/``
  is a submodule, the last line says that the harness's own tests were not
  run, and the command that runs them there.

**What a run says.** ``--quick``, ``--commit``, ``--full``, ``--harness-tests``
and ``--harness-checks`` answer in a few lines, on stderr. The whole output of
their parts, the commands of the project and the runs of the harness's tests
and tools, is in ``.sph/verify/<mode>.log`` of the checked tree, each under the
line ``$ <its command>``; the next run of the mode puts a new file in its
place. A part that passed is one line, ``[verify] <part>: passed — <its last
line>``, after its lines that hold "warning", or the word "warn", 10 at most; a part that
did not shows its last 40 lines. The last lines of the run: ``[verify] whole
output: <the file>`` once a part has run, the warning of a run without the
lock, the rerun line, the verdict. A file that cannot be made: exit 2, before
anything starts. In CI (``change_set.is_ci``), whose log is the only place
where the output is read, all of it is shown as it comes, and there is no file.

**The record of what passed.** A green ``--commit`` replaces
``.sph/verify/passed.json`` of the checked tree (``gate_record.py``): the content
that it checked, and the base that it was compared with. The finish merges no
other content. It is not written, and the former one stays, in CI, when no base
resolves, when the content changed during the run, and when a submodule holds
files that are not committed.

**The times.** A green ``--commit`` that ran all of the harness's tests adds one
JSON line to ``.sph/verify/times.jsonl`` of the main checkout: ``at``, its end, in
UTC; ``branch``; ``where``, ``docker`` or ``machine``, where the tests really ran;
``alone``, whether no other heavy run had a turn when they started nor when they
ended; ``seconds``, what they took, their part on this machine included and the wait
for a turn left out. Not in CI, nor where ``SPHarness/`` is a submodule, nor
with no main checkout. A line that cannot be written changes nothing else.

**Where the tests run** (``tests_place.py``). The tests of ``--quick`` and
``--commit`` run on this machine or in a Docker container: ``--tests-in``, else
the setting ``tests_in``; the three other runs of the tests, on this machine
always. The place is settled once, before the first test, and said:
``[verify] tests in Docker`` or ``[verify] tests on this machine``. When Docker
cannot serve, they run on this machine, and a warning says why, repeated just
before the verdict. The project's ``verify.sh`` gets the place as
``SPH_TESTS_IN``. In Docker, the harness's tests are two parts: ``harness
tests``, there, then ``tests of this machine``, here: of the same modules, the
tests marked ``on_machine`` and the project checks; no such part when there is
none.

On this machine, each run of the harness's tests has a temporary directory of
its own, removed when it is green; a red run keeps it and names it.

**A run that is stopped** (``SIGINT``, ``SIGTERM``, ``SIGHUP``) passes the
signal on to the part that runs, with all that it started, and waits for its
end, 8 seconds at most before it kills it: a container never stays behind. Its
temporary files, the copy of the harness included, are deleted, which may go on
for a few seconds after it.
Its last line is then ``[verify] stopped by <the signal>``, and its exit code 128 and the
signal's number. A ``SIGKILL`` cannot be passed on: a part that runs on this
machine goes on to its end.

**The turns of the heavy runs.** ``--commit``, ``--full``, ``--harness-tests`` and
``--harness-checks`` take the machine's lock (``verify_lock.py``) once, just
before their first test, and hold it to their verdict: ``--commit`` once its
lane check, doc drift and ``check`` passed, ``--full`` once ``check`` passed,
``--harness-tests`` once the harness's environment and the floor are read,
``--harness-checks`` once its checks passed and the floor is read. How many
hold it at once is the setting ``gate_runs_at_once``, one by default. A run that
finds no turn free says so in one line and starts when there is one; one that has
waited 45 minutes gives up: no test, exit 2, the verdict ``[verify] FAIL (lock
could not run; no test was run)``. ``--quick``, ``--lane-check``,
``--doc-drift``, ``--after-merge`` and a run that stops before its tests never
wait. A lock that cannot be had is a warning, repeated just before the
verdict (before its rerun line), and the run goes on without it.

When ``SPHarness/`` is a submodule (``harness_submodule.py``), its own tests run
in its repository: ``--commit``, ``--full`` and ``--harness-tests`` start the
project checks alone, with no copy and no floor, and say so. ``--quick`` runs
the tests it is given.

The harness's tests run in their own pytest run
(``--confcutdir=SPHarness/tests``: the project's conftest never loads; ``-c
SPHarness/pytest.ini``: the harness's own settings, not the project's), with
``-n auto``, in the environment this script received; a failed run ends on
the line that says how to rerun the failing tests. ``--quick`` and
``--commit`` run them in the tree, or in the container.

**The verdict** of ``--quick``, ``--commit``, ``--full`` and
``--harness-checks``. A lane check, doc drift, ``check`` or check of the
harness's code that fails, or could not run, stops the run before any test;
from the tests on, nothing stops the rest. The last line, on stderr, is
``[verify] PASS`` or ``[verify] FAIL (<what failed>)``; after a failed
project's test run, the line before says how to rerun. Exit code: 0 all
passed, 1 something failed, 2 something could not run and nothing failed. A
project with no ``verify.sh`` could not run: the message names the file. Settings that
cannot be used stop the five runs before anything starts: one ``error:`` line, exit 2.

The doc-drift checker and the harness tests run on the tree's harness
interpreter, ``<tree>/.sph/venv/bin/python`` (``harness_env.py``): with none,
``--doc-drift`` and ``--harness-tests`` print the missing-environment message
and exit 2. ``--lane-check`` needs no package and runs on the
running interpreter.

Standard library only, with its siblings: CI's lane-check job runs it on a
bare interpreter.
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import fcntl
import json
import os
import re
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import termios
import threading
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from pathlib import Path
from time import monotonic
from typing import IO, NamedTuple

import bricks  # type: ignore[import-not-found]
import change_set  # type: ignore[import-not-found]
import gate_helpers  # type: ignore[import-not-found]
import gate_record  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_select  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import lane_check  # type: ignore[import-not-found]
import processes  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import tests_place  # type: ignore[import-not-found]
import verify_lock  # type: ignore[import-not-found]

HARNESS_DIR = Path(__file__).resolve().parent
REPO_ROOT = HARNESS_DIR.parents[1]
CHECKER = HARNESS_DIR / "check_doc_drift.py"


# The harness's tests run without the project's conftest: pytest loads one only from `--confcutdir` down.
HARNESS_TESTS = gate_helpers.HARNESS_TESTS
HARNESS_CONFCUTDIR = gate_helpers.HARNESS_CONFCUTDIR
HARNESS_SETTINGS = gate_helpers.HARNESS_SETTINGS
HARNESS_RERUN = f"[harness] {gate_helpers.HARNESS_RERUN_HINT}"
# The flags of a run of the project checks alone, and what is said when nothing else of the harness is run.
PROJECT_CHECKS = ("-m", "project_check")
# The names of the two runs of the harness's tests, in what a run says of its parts; the verdict has the first alone.
HARNESS_PART, CHECKS_PART = "harness tests", "project checks"
# The part that follows the harness's tests when they ran in Docker, and the tests that it takes of the same modules.
MACHINE_PART = "tests of this machine"
MACHINE_TESTS = ("-m", f"{gate_helpers.ON_MACHINE} or {gate_helpers.PROJECT_CHECK}")
CHECKS_ONLY = (
    f"running the project checks only ({harness_submodule.NAME}/ is a submodule: its own tests run in its repository)"
)
# What the measured run measures, its settings and its floor, relative to the checked tree.
HARNESS_CODE = gate_helpers.HARNESS_CODE
COVERAGE_SETTINGS = f"{HARNESS_CODE}/coverage.ini"
# The checks of the harness's code, by name: the arguments of the interpreter, from the directory that holds it.
HARNESS_LINT = {
    "lint": ("-m", "ruff", "check", harness_submodule.NAME),
    "format": ("-m", "ruff", "format", "--check", harness_submodule.NAME),
    "types": ("-m", "mypy", "--config-file", f"{harness_submodule.NAME}/mypy.ini", harness_submodule.NAME),
}
HARNESS_TOOLS = ("ruff", "mypy")
TESTS_NOT_RUN = (
    f"the harness's own tests were not run ({harness_submodule.NAME}/ is a submodule); run them here: "
    f"SPHarness/sph SPHarness/scripts/verify.py --quick {HARNESS_TESTS}"
)
_CENTS = Decimal("0.01")
_FLOOR_SHAPE = re.compile(r"\d{1,3}\.\d{2}")

# The verbs of ``verify.sh`` that run tests.
PROJECT_TESTS = ("test", "test-impacted", "test-all")
# How to rerun a project's failing tests: through this script, which an agent may run without a prompt.
PROJECT_RERUN = "rerun the failing tests: SPHarness/sph SPHarness/scripts/verify.py --quick <paths>"

# The files that hold the whole output of the last run of each mode, in the checked tree.
LOGS = ".sph/verify"
# What the harness's tests took at each pre-commit run that ran them all, in the main checkout.
TIMES = f"{LOGS}/times.jsonl"
# What is shown of a part: the last lines of one that did not pass, the lines of one that passed that hold a warning.
SHOWN_LINES = 40
SHOWN_WARNINGS = 10
# `UserWarning` counts, and so does the `warn` of npm; not `warned`.
_WARNING = re.compile(r"warning|\bwarn\b", re.IGNORECASE)
# The codes of a terminal, which touch the words of a line: colours, links, and the character sets that a reset selects.
_CODES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[ -/]+[0-~])|[\x0e\x0f]")
# How long the copy of a part's output goes on after its command, in seconds: a script may send what it prints through
# another program (`exec > >(tee log)`), which ends after it.
LAST_WORDS = 1.0
_CHUNK = 65536

# How one part of a run ended; the values are the exit codes of a brick and of this script.
PASSED, FAILED, NOT_RUN = 0, 1, 2


class _Stop(Exception):
    """The harness's tests cannot run; the message is the line to print."""


class _Choices(NamedTuple):
    """What the options and the settings of the main checkout say of a run: where its tests go (``tests_place``), and
    how many heavy runs go at once."""

    where: str
    at_once: int


class _Output:
    """What the parts of one run print: in ``file``, summed up on stderr once each part has ended; with no file, in CI,
    shown as it comes, and nothing more is said."""

    def __init__(self, name: str, file: IO[bytes] | None) -> None:
        self.name = name
        self.file = file
        self.ran = False
        # What a part has to say after its own output: said once it has ended.
        self.after: list[str] = []
        self._said = bytearray()
        self._broken: OSError | None = None

    @contextlib.contextmanager
    def part(self, cmd: list[str]) -> Iterator[int | None]:
        """While its command ``cmd`` runs: the descriptor for its stdout and stderr, ``None`` in CI.

        It is a pipe, that a thread copies to the file as it comes: given the
        file itself, a brick that writes to ``/dev/stderr`` would empty it on
        Linux. The copy ends once the pipe is closed, at most :data:`LAST_WORDS`
        after the block: a program that the brick left running may hold it.
        """
        if self.file is None:
            yield None
            return
        self._said.clear()
        self._write(f"$ {shlex.join(cmd)}\n".encode("utf-8", errors="surrogateescape"))
        source, sink = os.pipe()
        ended, end = os.pipe()
        copy = threading.Thread(target=self._copy, args=(source, ended))
        copy.start()
        try:
            yield sink
        finally:
            os.close(sink)
            os.close(end)
            copy.join()
            os.close(source)
            os.close(ended)

    def _copy(self, source: int, ended: int) -> None:
        """Take what comes from ``source`` until it is closed; once ``ended`` is, for :data:`LAST_WORDS` more, then what
        it still holds."""
        while ended not in select.select([source, ended], [], [])[0]:
            if not self._take(source, _CHUNK):
                return
        limit = monotonic() + LAST_WORDS
        while select.select([source], [], [], max(0.0, limit - monotonic()))[0] and monotonic() < limit:
            if not self._take(source, _CHUNK):
                return
        left = int.from_bytes(fcntl.ioctl(source, termios.FIONREAD, bytes(4)), sys.byteorder)
        while left > 0 and (taken := self._take(source, min(left, _CHUNK))):
            left -= taken

    def _take(self, source: int, size: int) -> int:
        chunk = os.read(source, size)
        self._said += chunk
        self._write(chunk)
        return len(chunk)

    def _write(self, data: bytes) -> None:
        """Write in the file; once it refuses, as on a full disk, no more: the part goes on without it."""
        assert self.file is not None
        try:
            while data and self._broken is None:
                data = data[self.file.write(data) :]
        except OSError as exc:
            self._broken = exc

    def harness(self, cmd: list[str], directory: Path, env: Mapping[str, str] | None = None) -> int:
        """Run a part of the harness's own, ``cmd`` from ``directory``, in ``env``, by default this process's: its exit
        code."""
        if self.file is None:
            print(f"[harness] $ {shlex.join(cmd)}", flush=True)
        with self.part(cmd) as sink:
            merged = None if sink is None else subprocess.STDOUT
            code: int = processes.run_group(cmd, cwd=str(directory), env=env, stdout=sink, stderr=merged).returncode
            return code

    def end(self, part: str, outcome: int) -> None:
        """The part run last ended so: what is shown of it, then what it has to say."""
        self.ran = True
        if self.file is not None:
            self._show(part, outcome)
        for line in self.after:
            print(f"[harness] {line}", flush=True)
        self.after.clear()

    def _show(self, part: str, outcome: int) -> None:
        lines = self._said.decode("utf-8", errors="replace").splitlines()
        if outcome == PASSED:
            _sum_up(part, lines)
            return
        shown = lines[-SHOWN_LINES:]
        what = "its output" if len(shown) == len(lines) else f"the last {len(shown)} of its {len(lines)} lines"
        change_set.emit("verify", f"{part}: {'FAILED' if outcome == FAILED else 'could not run'}, {what}:")
        for line in shown:
            print(line, file=sys.stderr)

    def close(self) -> None:
        if self.file is not None:
            self.file.close()

    def where(self) -> None:
        """Say where the whole output is, once a part has run."""
        if self.file is None or not self.ran:
            return
        if self._broken is not None:
            change_set.emit("verify", f"warning: {self.name} is not whole: {self._broken}")
        change_set.emit("verify", f"whole output: {self.name}")


def _sum_up(part: str, lines: list[str]) -> None:
    """The lines of a part that passed: its warnings, then its last line that is not blank."""
    said = [(line, plain) for line in lines if (plain := _CODES.sub("", line)).strip()]
    if not said:
        change_set.emit("verify", f"{part}: passed")
        return
    warnings = [line for line, plain in said[:-1] if _WARNING.search(plain)]
    for line in warnings[:SHOWN_WARNINGS]:
        print(line, file=sys.stderr)
    if len(warnings) > SHOWN_WARNINGS:
        change_set.emit("verify", f"{part}: and {len(warnings) - SHOWN_WARNINGS} more warnings")
    change_set.emit("verify", f"{part}: passed — {said[-1][0].strip()}")


def _output(mode: str) -> _Output:
    """The :class:`_Output` of a run of ``mode``, its file made anew and never the one of the run before, which may
    still be written. ``OSError`` when it cannot be made."""
    name = f"{LOGS}/{mode}.log"
    if change_set.is_ci():
        return _Output(name, None)
    path = REPO_ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    made = path.with_name(f"{path.name}.{os.getpid()}")
    file = os.fdopen(os.open(made, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644), "wb", buffering=0)
    try:
        os.replace(made, path)
    except OSError:
        file.close()
        made.unlink()
        raise
    return _Output(name, file)


class _Run:
    """The parts of one ``--quick``, ``--commit``, ``--full`` or ``--harness-checks`` run, and its verdict."""

    def __init__(self, output: _Output, choices: _Choices) -> None:
        self.output = output
        self.choices = choices
        self.ended: list[tuple[str, int]] = []
        # Those of a run that goes on without the machine's lock, or without Docker: repeated just before the verdict.
        self.warnings: list[str] = []

    def part(self, name: str, outcome: int) -> bool:
        """Record how the part ``name`` ended; True when it passed."""
        self.ended.append((name, outcome))
        return outcome == PASSED

    def verdict(self, *, stopped: bool = False) -> int:
        """Print the last lines; the exit code. ``stopped``: no test was run."""
        self.output.where()
        for warning in self.warnings:
            print(warning, file=sys.stderr, flush=True)
        bad = [(name, outcome) for name, outcome in self.ended if outcome != PASSED]
        if not bad:
            change_set.emit("verify", "PASS")
            return PASSED
        if any(name in PROJECT_TESTS and outcome == FAILED for name, outcome in bad):
            change_set.emit("verify", PROJECT_RERUN)
        what = ", ".join(name if outcome == FAILED else f"{name} could not run" for name, outcome in bad)
        change_set.emit("verify", f"FAIL ({what}{'; no test was run' if stopped else ''})")
        return FAILED if any(outcome == FAILED for _, outcome in bad) else NOT_RUN


@contextlib.contextmanager
def _turn(run: _Run, mode: str) -> Iterator[verify_lock.Turn | None]:
    """The machine's lock for the tests of ``run`` (``verify_lock``): its turn once taken, or when the run goes on
    without it; ``None`` when the wait gave up, recorded as the part ``lock`` that could not run."""
    try:
        with verify_lock.turn(mode, REPO_ROOT, run.choices.at_once) as turn:
            if turn.warning:
                run.warnings.append(turn.warning)
            yield turn
            return
    except verify_lock.GaveUp:
        pass
    run.part("lock", NOT_RUN)
    yield None


def _settle(run: _Run) -> str:
    """Where the tests of ``run`` go, said once, before the first of them: on this machine, with a warning, when Docker
    was chosen and cannot serve."""
    where = run.choices.where
    if where == tests_place.DOCKER:
        problem = tests_place.prepare(lambda line: change_set.emit("verify", line))
        if problem is not None:
            where = tests_place.MACHINE
            run.warnings.append(f"[verify] warning: the tests run on this machine, not in Docker: {problem}")
            print(run.warnings[-1], file=sys.stderr, flush=True)
    change_set.emit("verify", "tests in Docker" if where == tests_place.DOCKER else "tests on this machine")
    return where


def _project(output: _Output, verb: str, *args: str, variables: Mapping[str, str] | None = None) -> int:
    """Run ``verify.sh <verb> <args>`` of the checked tree, the part ``verb``: how it ended. Any code but
    0 and 2 is a failure."""
    brick = bricks.find(REPO_ROOT, bricks.VERIFY)
    if brick is None:
        where = bricks.path(REPO_ROOT, bricks.VERIFY)
        print(
            f"error: {where} does not exist: the project's checks and tests (SPHarness/docs/project-scripts.md)",
            file=sys.stderr,
        )
        return NOT_RUN
    try:
        with output.part(["bash", str(brick), verb, *args]) as sink:
            code = bricks.run(
                brick, verb, *args, tree=REPO_ROOT, variables=variables, output=sink, group=True
            ).returncode
    except OSError as exc:
        print(f"error: {brick} could not be started: {exc}", file=sys.stderr)
        return NOT_RUN
    outcome = code if code in (PASSED, NOT_RUN) else FAILED
    output.end(verb, outcome)
    return outcome


def _no_environment() -> bool:
    """Whether the checked tree lacks the harness's environment, which is then said."""
    missing = harness_env.missing(REPO_ROOT)
    if missing is not None:
        print(missing, file=sys.stderr)
    return missing is not None


def _harness(run: Callable[[], int]) -> int:
    """How ``run``, a run of the harness's tests, ended: not run without the harness's environment or with a floor that
    cannot be read, else passed or failed whatever pytest's code."""
    if _no_environment():
        return NOT_RUN
    try:
        return FAILED if run() else PASSED
    except _Stop as exc:
        print(exc, file=sys.stderr)
        return NOT_RUN


def _doc_drift_cmd(paths: list[str], branch: str | None) -> list[str]:
    """The doc-drift checker over ``paths``, on the checked tree and its harness interpreter (the checker needs PyYAML);
    ``branch`` names the task branch whose story may hold ``Doc-OK`` lines (default:
    the current branch)."""
    of = ["--branch", branch] if branch else []
    cmd: list[str] = harness_env.command(REPO_ROOT, str(CHECKER), "--repo-root", str(REPO_ROOT), *of, "--paths", *paths)
    return cmd


def _commit_doc_drift(changes: change_set.Changes | None, branch: str | None) -> bool:
    """The pre-commit run's doc drift, on its change set, with the story of ``branch`` (:func:`_doc_drift_cmd`); True
    when it passes or skips."""
    missing = harness_env.missing(REPO_ROOT)
    if missing is not None:
        change_set.emit("doc-drift", missing)
        change_set.emit("doc-drift", "FAIL")
        return False
    if changes is None:
        change_set.emit("doc-drift", "SKIP (the change set could not be computed)")
        return True
    result = subprocess.run(
        _doc_drift_cmd(changes.paths, branch),
        cwd=str(REPO_ROOT),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    passed = result.returncode == 0
    for text in (result.stderr,) if passed else (result.stdout, result.stderr):
        for line in text.splitlines():
            change_set.emit("doc-drift", line)
    change_set.emit("doc-drift", "PASS" if passed else "FAIL")
    return passed


def commit(output: _Output, choices: _Choices, branch: str | None) -> int:
    """``--commit``: the lane check, doc drift, ``check``, ``test-impacted``, then the harness's tests for the
    change set. One base and one change set for all of them, computed first, after the fetch. ``branch`` is the task's,
    for doc drift, when the tree is not on it."""
    content = _content()
    changes = change_set.fetched_changes()
    paths = None if changes is None else changes.paths
    run = _Run(output, choices)
    with bricks.handed(changes) as variables:
        checked = (
            run.part("lane check", PASSED if lane_check.run(None, lambda: paths) == 0 else FAILED)
            and run.part("doc drift", PASSED if _commit_doc_drift(changes, branch) else FAILED)
            and run.part("check", _project(output, "check", variables=variables))
        )
        if not checked:
            return run.verdict(stopped=True)
        with _turn(run, "--commit") as turn:
            if turn is None:
                return run.verdict(stopped=True)
            where = _settle(run)
            handed = {**variables, tests_place.VARIABLE: where}
            run.part("test-impacted", _project(output, "test-impacted", variables=handed))
            selected = _selected(paths)
            alone, start = turn.alone(), monotonic()
            if selected:
                _harness_parts(run, where, selected)
            seconds, alone = monotonic() - start, alone and turn.alone()
            code = run.verdict()
            if code == PASSED and selected == [HARNESS_TESTS]:
                _remember(where, alone, seconds)
            if code == PASSED and changes is not None and content is not None and content == _content():
                with contextlib.suppress(OSError):  # without it, the finish runs the gate once more
                    gate_record.write(REPO_ROOT, content, change_set.gate_base())
            return code


def _content() -> str | None:
    """The content of the checked tree, for the record of a green run; ``None`` where it leaves none."""
    if change_set.is_ci():
        return None
    try:
        return str(gate_record.of_tree(REPO_ROOT))
    except harness_submodule.GitError, project_settings.SettingsError, OSError:
        return None


def _remember(where: str, alone: bool, seconds: float) -> None:
    """Add to :data:`TIMES` what all of the harness's tests took."""
    main = tests_place.main_checkout(REPO_ROOT)
    if main is None or change_set.is_ci():
        return
    time = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "branch": change_set.run(["git", "branch", "--show-current"]).stdout.strip(),
        "where": where,
        "alone": alone,
        "seconds": round(seconds),
    }
    with contextlib.suppress(OSError):
        path = main / TIMES
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as file:  # one write: two runs may end together
            file.write(json.dumps(time) + "\n")


def full(output: _Output, choices: _Choices) -> int:
    """``--full``: ``check``, ``test-all``, then all the harness's tests, in their two runs; no change set, and all of
    it on this machine."""
    run = _Run(output, choices)
    if not run.part("check", _project(output, "check")):
        return run.verdict(stopped=True)
    with _turn(run, "--full") as turn:
        if turn is None:
            return run.verdict(stopped=True)
        here = {tests_place.VARIABLE: tests_place.MACHINE}
        run.part("test-all", _project(output, "test-all", variables=here))
        run.part(HARNESS_PART, _harness(lambda: _all_harness_tests(output, _harness_floor())))
        return run.verdict()


def quick(output: _Output, choices: _Choices, paths: list[str]) -> int:
    """``--quick``: the project's paths, then the harness's (:func:`_split`)."""
    project, harness = _split(paths)
    run = _Run(output, choices)
    where = _settle(run)
    if project:
        run.part("test", _project(output, "test", *project, variables={tests_place.VARIABLE: where}))
    if harness:
        _harness_parts(run, where, harness)
    return run.verdict()


def after_merge(worktree: str) -> int:
    """``--after-merge``: the brick, its output and its exit code as they are; nothing when there is none."""
    brick = bricks.find(REPO_ROOT, bricks.AFTER_MERGE)
    if brick is None:
        return 0
    try:
        return bricks.run(brick, worktree, tree=REPO_ROOT).returncode
    except OSError as exc:
        print(f"error: {brick} could not be started: {exc}", file=sys.stderr)
        return NOT_RUN


def _split(paths: list[str]) -> tuple[list[str], list[str]]:
    """The test paths of ``--quick``, by side: ``(project, harness)``.

    A path inside the harness's tests (a node id by its file, an absolute
    path alike) is the harness's. A directory that holds them goes to the
    harness, as its whole tests directory, and also to the project unless it
    is inside ``SPHarness/``: ``.`` to both, ``SPHarness`` to the harness. Every
    other path is the project's. Each side keeps its order, without repeats.
    """
    tests = REPO_ROOT / HARNESS_TESTS
    project: list[str] = []
    harness: list[str] = []

    def add(side: list[str], path: str) -> None:
        if path not in side:
            side.append(path)

    for raw in paths:
        file_part, sep, node = raw.partition("::")
        absolute = Path(os.path.normpath(REPO_ROOT / file_part))
        canonical = _harness_path_on_disk(absolute)
        # A spelling matched on disk is passed as its canonical path: pytest matches `--ignore` and its conftest
        # cut-off by spelling.
        spelled = raw if canonical is None else f"{canonical}{sep}{node}"
        path = canonical or absolute
        if path.is_relative_to(tests):
            add(harness, spelled)
            continue
        covers = tests.is_relative_to(path)
        if covers:
            add(harness, str(tests) if canonical or Path(file_part).is_absolute() else HARNESS_TESTS)
        if not covers or not path.is_relative_to(tests.parent):
            add(project, spelled)
    return project, harness


def _harness_path_on_disk(absolute: Path) -> Path | None:
    """The canonical path under ``REPO_ROOT`` of another spelling of the harness's tests or of a directory that holds
    them; ``None`` when the spelling already says it, or when ``absolute`` is neither.

    A link, or another letter case on a case-insensitive volume, goes to
    the side of the file it names.
    """
    tests = REPO_ROOT / HARNESS_TESTS
    if absolute.is_relative_to(tests) or tests.is_relative_to(absolute):
        return None
    for directory in tests.parents:
        if directory.is_relative_to(REPO_ROOT) and project_settings.same_file(absolute, directory):
            return directory
    for candidate in (absolute, *absolute.parents):
        if project_settings.same_file(candidate, tests):
            return tests / absolute.relative_to(candidate)
    return None


def doc_drift(branch: str | None) -> int:
    """``--doc-drift``: the checker on the committed change set; it fails when git cannot give the change set."""
    if _no_environment():
        return 2
    paths = change_set.paths()
    if paths is None:
        print("[doc-drift] FAIL (the change set could not be computed: git failure)", flush=True)
        return 1
    cmd = _doc_drift_cmd(paths, branch)
    print(f"[doc-drift] $ {shlex.join(cmd)}", flush=True)
    rc = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False).returncode
    print(f"[doc-drift] {'PASS' if rc == 0 else f'FAIL (exit {rc})'}", flush=True)
    return rc


def _arguments(paths: list[str]) -> list[str]:
    """What a run of the harness's tests on ``paths`` gives pytest, here and in Docker."""
    return [*paths, *HARNESS_SETTINGS, HARNESS_CONFCUTDIR, "-n", "auto"]


def _harness_pytest(output: _Output, directory: Path, paths: list[str], *extra: str) -> int:
    """One pytest run of the harness's tests on ``paths``, on this machine, from the root ``directory``, with a
    temporary directory of its own: pytest's exit code."""
    cmd = harness_env.command(REPO_ROOT, "-m", "pytest", *_arguments(paths), *extra)
    env = tests_place.environment()
    code: int = tests_place.with_temporary_directory(
        lambda option: output.harness([*cmd, option], directory, env), output.after.append
    )
    return code


def _harness_parts(run: _Run, where: str, paths: list[str]) -> None:
    """The harness's tests on ``paths``, where they run: one part on this machine; in Docker, a second one follows, here,
    when the same modules hold tests of the machine."""
    output = run.output
    if where == tests_place.MACHINE:
        run.part(HARNESS_PART, _harness(lambda: _harness_run(output, HARNESS_PART, paths)))
        return
    outcome = _harness(lambda: _harness_in_docker(output, paths))
    run.part(HARNESS_PART, outcome)
    here = _of_this_machine(paths)
    if outcome == NOT_RUN or not here:
        return
    rc = _harness_pytest(output, REPO_ROOT, [*here, *MACHINE_TESTS])
    # A node id given to --quick may name another test of its module: none is left, and this is no part.
    if rc != tests_place.NO_TESTS:
        run.part(MACHINE_PART, FAILED if _ended(output, MACHINE_PART, rc) else PASSED)


def _of_this_machine(paths: list[str]) -> list[str]:
    """What of ``paths``, arguments of a run of the harness's tests, may hold a test of the machine: a file or a node id
    as it is, a directory by its modules."""
    found: list[str] = []
    for path in paths:
        where = Path(os.path.normpath(REPO_ROOT / path.partition("::")[0]))
        modules = harness_select.machine_modules(where)
        found += (
            [module.relative_to(REPO_ROOT).as_posix() for module in modules]
            if where.is_dir()
            else [path] * len(modules)
        )
    return list(dict.fromkeys(found))


def _harness_in_docker(output: _Output, paths: list[str]) -> int:
    """The harness's tests on ``paths`` in a container (``tests_place.py``); the rerun line on a failure."""
    cmd = harness_env.command(REPO_ROOT, str(HARNESS_DIR / "tests_place.py"), "--", *_arguments(paths))
    env = {**os.environ, tests_place.VARIABLE: tests_place.DOCKER}
    return _ended(output, HARNESS_PART, output.harness(cmd, REPO_ROOT, env))


def _harness_run(output: _Output, part: str, paths: list[str]) -> int:
    """One pytest run of the harness's tests on ``paths``, in the tree, the part ``part``; the rerun line on a
    failure."""
    return _ended(output, part, _harness_pytest(output, REPO_ROOT, paths))


def _ended(output: _Output, part: str, rc: int) -> int:
    """The part ``part``, a run of the harness's tests, ended with ``rc``, given back: what is said of it."""
    output.end(part, FAILED if rc else PASSED)
    if rc:
        print(HARNESS_RERUN, flush=True)
    return rc


def _floor() -> Decimal:
    """The floor ``[harness] floor`` of the checked tree's coverage settings; :class:`_Stop` when it is not usable."""
    path = REPO_ROOT / COVERAGE_SETTINGS
    settings = configparser.ConfigParser()
    try:
        settings.read_string(path.read_text(encoding="utf-8"))
    except (OSError, configparser.Error) as exc:
        raise _Stop(f"error: {path}: the harness's coverage settings cannot be read ({exc})") from None
    raw = settings.get("harness", "floor", fallback=None)
    if raw is None:
        raise _Stop(f"error: {path}: [harness] floor is not set: the coverage of {HARNESS_CODE} the full run holds")
    if not _FLOOR_SHAPE.fullmatch(raw) or Decimal(raw) > 100:
        raise _Stop(f"error: {path}: [harness] floor is not a percentage with two decimals: {raw!r}")
    return Decimal(raw)


def _figure(directory: Path) -> Decimal | str:
    """The total of the run measured in ``directory``, read at four decimals and rounded down to two; why not, when it
    cannot be read."""
    options = ("report", f"--rcfile={COVERAGE_SETTINGS}", "--format=total", "--precision=4")
    cmd = harness_env.command(REPO_ROOT, "-m", "coverage", *options)
    result = subprocess.run(
        cmd, cwd=str(directory), capture_output=True, encoding="utf-8", errors="replace", check=False
    )
    text = result.stdout.strip()
    if result.returncode:
        return f"{shlex.join(cmd)} exited {result.returncode}: {result.stderr.strip() or text}"
    try:
        return Decimal(text).quantize(_CENTS, rounding=ROUND_DOWN)
    except InvalidOperation:
        return f"{shlex.join(cmd)} printed {text!r}"


def _harness_floor() -> Decimal | None:
    """The floor of the measured run (:func:`_floor`); ``None`` when ``SPHarness/`` is a submodule: no measured run."""
    return None if harness_submodule.is_submodule(REPO_ROOT) else _floor()


def checks_only(root: Path) -> list[str]:
    """The arguments of pytest for the project checks alone of the tree ``root``: the modules that hold them, since each
    worker collects all that it is given; the whole directory when none does, or pytest would collect the tree."""
    return [*(harness_select.project_checks(root) or [HARNESS_TESTS]), *PROJECT_CHECKS]


def _all_harness_tests(output: _Output, floor: Decimal | None) -> int:
    """The two runs of all of ``SPHarness/tests``: the harness alone, held to ``floor``, then the project checks in the
    tree, whatever the first gave. The first exit code that is not 0. Only the second when ``floor`` is ``None``: a
    submodule."""
    if floor is None:
        print(f"[harness] {CHECKS_ONLY}", flush=True)
        return _harness_run(output, CHECKS_PART, checks_only(REPO_ROOT))
    alone = _alone(output, floor)
    checks = _harness_run(output, CHECKS_PART, checks_only(REPO_ROOT))
    return alone or checks


def _alone(output: _Output, floor: Decimal) -> int:
    """:func:`_measured` in a temporary directory that holds a copy of the tree's ``SPHarness/`` and nothing else. It
    is removed when the run passed or was stopped; else it is kept, and the last line says how to rerun a test there."""
    directory = Path(tempfile.mkdtemp(prefix="sph-harness-alone-")).resolve()
    harness = (REPO_ROOT / HARNESS_TESTS).parent
    with tests_place.deleted_when_stopped(directory):
        gate_helpers.copy_harness(harness, directory)
        print(f"[harness] in {directory}, a copy of {harness.name}/ alone:", flush=True)
        rc = _measured(output, directory, floor)
        output.end(HARNESS_PART, FAILED if rc else PASSED)
        if not rc:
            shutil.rmtree(directory, ignore_errors=True)
    if rc:
        python = str(harness_env.interpreter(REPO_ROOT))
        print(f"[harness] {gate_helpers.copy_rerun_hint(str(directory), python)}", flush=True)
    return rc


def _measured(output: _Output, directory: Path, floor: Decimal) -> int:
    """All of ``SPHarness/tests``, measured, in ``directory``; after a green run, the figure held to ``floor``. The
    table of a red run would fill the lines that are shown of it: it is printed in CI only."""
    measure = [f"--cov={HARNESS_CODE}", f"--cov-config={COVERAGE_SETTINGS}"]
    if output.file is not None:
        measure.append("--no-cov-on-fail")
    rc = _harness_pytest(output, directory, [HARNESS_TESTS], *measure)
    if rc:
        return rc
    figure = _figure(directory)
    if isinstance(figure, str):
        print(f"[harness] FAIL (the coverage total of {HARNESS_CODE} could not be read: {figure})", flush=True)
        return 1
    if figure < floor:
        print(f"[harness] FAIL (coverage of {HARNESS_CODE} {figure} % is below the floor {floor} %)", flush=True)
        return 1
    print(f"[harness] coverage of {HARNESS_CODE}: {figure} % (floor {floor} %)", flush=True)
    return 0


def _selected(paths: list[str] | None) -> list[str]:
    """The harness's tests the change set ``paths`` (``None``: unknown) calls for, as arguments of pytest; it prints
    why."""
    selection = harness_select.select(paths, REPO_ROOT)
    if selection.kind == harness_select.NONE:
        print(f"[harness] SKIP ({selection.reason})", flush=True)
        return []
    if harness_submodule.is_submodule(REPO_ROOT):
        # All of them: the selected modules may hold none, and a run with no test fails.
        print(f"[harness] {CHECKS_ONLY}", flush=True)
        return checks_only(REPO_ROOT)
    if selection.kind == harness_select.ALL:
        print(f"[harness] running all of {HARNESS_TESTS} ({selection.reason})", flush=True)
        return [HARNESS_TESTS]
    of = f"{len(selection.modules)} of {harness_select.count(REPO_ROOT)}"
    print(f"[harness] running {of} test modules ({selection.reason})", flush=True)
    return selection.modules


def harness_tests(output: _Output, choices: _Choices) -> int:
    """``--harness-tests``: their two runs; pytest's exit code, 1 for the floor, 2 when they cannot run or the wait for
    the machine's lock gave up."""
    if _no_environment():
        return NOT_RUN
    try:
        floor = _harness_floor()
    except _Stop as exc:
        print(exc, file=sys.stderr)
        return NOT_RUN
    try:
        with verify_lock.turn("--harness-tests", REPO_ROOT, choices.at_once) as turn:
            code = _all_harness_tests(output, floor)
            output.where()
            if turn.warning:
                print(turn.warning, file=sys.stderr, flush=True)
            return code
    except verify_lock.GaveUp:
        return NOT_RUN


def _missing_tools() -> list[str]:
    """The tools of the harness's checks that its interpreter cannot run."""

    def runs(tool: str) -> bool:
        cmd = harness_env.command(REPO_ROOT, "-m", tool, "--version")
        return subprocess.run(cmd, capture_output=True, check=False).returncode == 0

    return [tool for tool in HARNESS_TOOLS if not runs(tool)]


def harness_checks(output: _Output, choices: _Choices) -> int:
    """``--harness-checks``: lint, format and types of the harness's code, then its tests when they all pass."""
    if _no_environment():
        return NOT_RUN
    missing = _missing_tools()
    if missing:
        print(
            f"error: {' and '.join(missing)} missing from the harness's environment — run: {harness_env.SETUP_LINT}",
            file=sys.stderr,
        )
        return NOT_RUN
    run = _Run(output, choices)
    for name, args in HARNESS_LINT.items():
        outcome = FAILED if output.harness(harness_env.command(REPO_ROOT, *args), REPO_ROOT) else PASSED
        output.end(name, outcome)
        run.part(name, outcome)
    checked = all(outcome == PASSED for _, outcome in run.ended)
    code = _harness_checks_tests(run) if checked else run.verdict(stopped=True)
    if code != NOT_RUN and harness_submodule.is_submodule(REPO_ROOT):
        change_set.emit("verify", TESTS_NOT_RUN)
    return code


def _harness_checks_tests(run: _Run) -> int:
    """The tests of ``--harness-checks``, once its checks passed: the floor read, then the machine's lock; the
    verdict."""
    try:
        floor = _harness_floor()
    except _Stop as exc:
        print(exc, file=sys.stderr)
        run.part(HARNESS_PART, NOT_RUN)
        return run.verdict()
    with _turn(run, "--harness-checks") as turn:
        if turn is None:
            return run.verdict(stopped=True)
        run.part(HARNESS_PART, FAILED if _all_harness_tests(run.output, floor) else PASSED)
        return run.verdict()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="verify.py",
        description=f"Verify this tree: the project's checks and tests ({bricks.DIRECTORY}/{bricks.VERIFY}), and the "
        "harness's.",
        epilog="The heavy runs of a machine take turns, one at a time unless the setting gate_runs_at_once says more: "
        "--commit, --full, --harness-tests and --harness-checks take the machine's lock just before their first test "
        "and hold it to their verdict; a run that finds no turn free waits, "
        f"and gives up after {verify_lock.WAIT_LIMIT / 60:.0f} minutes (exit 2). --quick never waits.",
    )
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--quick", nargs="+", metavar="PATH", help="The named test files, directories or node ids.")
    modes.add_argument(
        "--commit",
        action="store_true",
        help="The pre-commit run: the lane check, doc drift, the project's checks, then the tests of the change set.",
    )
    modes.add_argument(
        "--full",
        action="store_true",
        help="Every check and every test of the whole tree; not the lane check nor doc drift, which judge a change set.",
    )
    modes.add_argument(
        "--after-merge", metavar="WORKTREE", help="The project's after_merge.sh, in the main checkout after a merge."
    )
    modes.add_argument("--lane-check", action="store_true", help="The lane check alone (CI).")
    modes.add_argument("--doc-drift", action="store_true", help="The doc-drift check on the committed change set (CI).")
    modes.add_argument(
        "--harness-tests",
        action="store_true",
        help="All of SPHarness/tests (CI): in a copy of SPHarness/ alone, measured and held to their floor (below "
        "fails, above passes), then the project checks in the tree.",
    )
    modes.add_argument(
        "--harness-checks",
        action="store_true",
        help="Ruff and mypy on SPHarness/ with the harness's settings, then --harness-tests when they pass.",
    )
    parser.add_argument(
        "--branch",
        metavar="BRANCH",
        help='The task branch, with --lane-check or --doc-drift on CI\'s detached checkout ("${{ github.head_ref }}"); '
        "with --commit on another branch, the task whose story may hold Doc-OK lines.",
    )
    parser.add_argument(
        "--tests-in",
        choices=project_settings.TESTS_PLACES,
        help="Where the tests of --quick or --commit run, for this run: in a Docker container, or on this machine; "
        "without it, the setting tests_in says it.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.branch is not None and not (args.lane_check or args.doc_drift or args.commit):
        parser.error("--branch is only valid with --lane-check, --doc-drift or --commit")
    if args.tests_in is not None and not (args.commit or args.quick):
        parser.error("--tests-in is only valid with --quick or --commit")
    for raw in args.quick or []:
        # An empty path, an absolute one or one with `..` would make a runner test outside the tree.
        if not raw or not (REPO_ROOT / raw).resolve().is_relative_to(REPO_ROOT.resolve()):
            parser.error(f"--quick paths must be inside the tree: {raw!r}")
    if args.lane_check:
        return lane_check.run(args.branch)
    if args.doc_drift:
        return doc_drift(args.branch)
    if args.after_merge is not None:
        return after_merge(args.after_merge)
    try:
        main_checkout = tests_place.main_checkout(REPO_ROOT)
        choices = _Choices(
            tests_place.place(main_checkout, REPO_ROOT, args.tests_in),
            1 if main_checkout is None else project_settings.gate_runs_at_once(main_checkout),
        )
    except project_settings.SettingsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return NOT_RUN
    modes: dict[str, Callable[[_Output, _Choices], int]] = {
        "commit": lambda output, choices: commit(output, choices, args.branch),
        "full": full,
        "harness-tests": harness_tests,
        "harness-checks": harness_checks,
    }
    mode = next((name for name in modes if getattr(args, name.replace("-", "_"))), "quick")
    try:
        output = _output(mode)
    except OSError as exc:
        print(f"error: {REPO_ROOT / LOGS}/{mode}.log cannot be made: {exc}", file=sys.stderr)
        return NOT_RUN
    try:
        with contextlib.closing(output), processes.stoppable():
            return modes[mode](output, choices) if mode in modes else quick(output, choices, args.quick)
    except processes.Stopped as stopped:
        change_set.emit("verify", f"stopped by {stopped}")
        return int(stopped.code)


if __name__ == "__main__":
    # The lane check runs in the CI before anything is installed, on purpose: no better command to give.
    if "--lane-check" not in sys.argv:
        harness_env.warn_outside()
    sys.exit(main())
