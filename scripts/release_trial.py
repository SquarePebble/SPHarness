#!/usr/bin/env python3
"""The work of this repository's release step and of its dry run: all the tests on this machine, then the harness tried
on every listed project.

Usage::

    SPHarness/sph scripts/release_trial.py dry-run
    SPHarness/sph scripts/release_trial.py run <version>

Started by ``scripts/project/release_dry_run.sh`` and ``scripts/project/release.sh``
from the main checkout, on the harness's environment. The projects are those of
the trial's list (``scripts/try_harness.py``), read as the trial reads it: a list
that the trial would refuse refuses the release too.

``dry-run`` says in one line that the release step will run all the tests on this
machine, then try the harness on the projects of the list, and how many; it
changes nothing, and runs no test and no project.

``run`` first takes the machine's lock of heavy runs, alone, for all that
follows; it waits 15 minutes for it at most, so that a busy machine refuses the
release at once. Then it runs ``verify.py --full``, whose output is shown: the
tests before a commit may run in a container, and a defect of this system alone is
found here at the latest. Unless it passes, nothing more is done.

It then writes ``<version>`` into ``SPHarness/VERSION``, runs the trial on
every listed project with the harness of this tree, and prints its report: each
project's result line followed, for a failed one, by its ``FAIL`` lines; the
trial's ``trial:`` lines, which name its log; its lines that start with
``error:`` or ``[verify] ``. The rest stays in the trial's log. Unless the trial
passed, ``SPHarness/VERSION`` is put back as it was, its bytes or no file. SIGINT,
SIGTERM and SIGHUP are passed to the one of the two that runs, which ends what it
started; the version is put back after it. A closed output stops neither the wait
for it nor the put-back.

Exit code: 0 the tests and the trial passed (``run``), the release step will run
(``dry-run``); 1 the release is refused: no project in the list, a list refused,
the lock not free in time, the tests or the trial failed, could not run or were
stopped.

This repository's tool, never published with the harness; when the trial runs:
``docs/project/trial-and-release.md``.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import signal
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import try_harness
from try_harness import harness_env, processes, verify_lock

TREE = Path(__file__).resolve().parents[1]
VERSION = TREE / "SPHarness" / "VERSION"
TRIAL = TREE / "scripts" / "try_harness.py"
TESTS = TREE / "SPHarness" / "scripts" / "verify.py"
# How long the step waits for the machine's lock, in seconds: the session that releases gives the whole step an hour.
WAIT = 15 * 60.0
# The lines of the trial that its report keeps, beside each project's result line and its failed steps; the last is
# the prefix of the lines of the machine's lock (SPHarness/scripts/verify_lock.py).
KEPT = (try_harness.TRIAL_LINE, try_harness.ERROR, "[verify] ")


def _listed() -> tuple[Path, list[Path]]:
    """The local settings that hold the list, and the projects; :class:`try_harness.Refused` with the trial's message
    when the list holds no project or is refused."""
    main = try_harness.main_checkout()
    projects = try_harness.listed(main)
    if not projects:
        raise try_harness.Refused(try_harness.nothing_to_try(main))
    return main / try_harness.LOCAL_SETTINGS, projects


class Report:
    """The trial's lines that the release step shows, each project's failed steps after its result line."""

    def __init__(self, names: set[str]) -> None:
        self.names = names
        self.failed: list[str] = []
        self.closed = False

    def say(self, line: str) -> None:
        if self.closed:
            return
        try:
            print(line, flush=True)
        except BrokenPipeError:
            # The reader is gone: the rest is not shown, and nothing is written there again, at exit included.
            self.closed = True
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            os.close(devnull)

    def line(self, line: str) -> None:
        if line.startswith(try_harness.FAIL):
            self.failed.append(line)
            return
        result = try_harness.RESULT.fullmatch(line)
        if result is not None and result["name"] in self.names:
            self.say(line)
            self.flush()
        elif line.startswith(KEPT):
            self.flush()
            self.say(line)

    def flush(self) -> None:
        """Say the failed steps not said yet: those of a project whose result line never came."""
        for each in self.failed:
            self.say(each)
        self.failed = []


class Stop:
    """The signals the step receives: each is passed to the command that runs, or to the next one, once it is
    started."""

    def __init__(self) -> None:
        self.signals: list[int] = []
        self.child: subprocess.Popen[str] | None = None

    def __call__(self, signum: int, frame: object) -> None:
        self.signals.append(signum)
        self.forward(signum)

    def forward(self, signum: int) -> None:
        if self.child is not None:
            with contextlib.suppress(ProcessLookupError):
                self.child.send_signal(signum)


def _start(command: list[str], stop: Stop, report: Report, line: Callable[[str], None]) -> int:
    """Run the script ``command`` on the harness's Python, isolated from the terminal's, each line of its output and
    errors given to ``line`` in order: its exit code, 2 when it cannot start."""
    try:
        child = subprocess.Popen(
            harness_env.command(TREE, *command),
            cwd=str(TREE),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, harness_env.Missing) as exc:
        report.say(f"error: {command[0]} could not start: {exc}")
        return 2
    stop.child = child
    for signum in stop.signals:
        stop.forward(signum)
    assert child.stdout is not None
    with child.stdout:
        for each in child.stdout:
            line(each.rstrip("\n"))
    report.flush()
    return child.wait()


def run(version: str) -> int:
    """The release step, under one turn of the machine's lock: the tests, then the trial."""
    try:
        _, projects = _listed()
    except try_harness.Refused as exc:
        print(exc, flush=True)
        return 1
    try:
        with processes.stoppable(), verify_lock.turn("release", TREE, limit=WAIT):
            stop = Stop()
            for each in processes.SIGNALS:
                signal.signal(each, stop)
            report = Report({project.name for project in projects})
            if _start([str(TESTS), "--full"], stop, report, report.say) or stop.signals:
                report.say("the release is refused: all the tests must first pass on this machine")
                return 1
            return _publishable(version, stop, report)
    except verify_lock.GaveUp, processes.Stopped:
        return 1


def _publishable(version: str, stop: Stop, report: Report) -> int:
    """The version written, the trial run, the version put back unless the trial passed."""
    before = VERSION.read_bytes() if VERSION.exists() else None
    passed = False
    try:
        VERSION.write_text(f"{version}\n", encoding="utf-8")
        passed = not stop.signals and _start([str(TRIAL)], stop, report, report.line) == 0
    finally:
        if not passed or stop.signals:
            if before is None:
                VERSION.unlink(missing_ok=True)
            else:
                VERSION.write_bytes(before)
    return 0 if passed and not stop.signals else 1


def dry_run() -> int:
    """What the release step will do, in one line; 1 when it would refuse."""
    try:
        settings, projects = _listed()
    except try_harness.Refused as exc:
        print(exc)
        return 1
    count = f"{len(projects)} project{'' if len(projects) == 1 else 's'}"
    print(
        "The release step will first run all the tests on this machine (verify.py --full), then try the harness on the "
        f'{count} of {settings} ("{try_harness.LIST_KEY}"): it may run long, and a failure refuses the release. It '
        f"waits {WAIT / 60:.0f} minutes at most for the other heavy runs of this machine."
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="release_trial.py",
        description="The release step: all the tests here, then the trial on every listed project.",
    )
    verbs = parser.add_subparsers(dest="verb", required=True)
    verbs.add_parser("dry-run", help="say what the release step will do")
    step = verbs.add_parser(
        "run", help="run the tests, write the version, try the harness, put the version back on a failure"
    )
    step.add_argument("version")
    args = parser.parse_args(argv)
    return dry_run() if args.verb == "dry-run" else run(args.version)


if __name__ == "__main__":
    sys.exit(main())
