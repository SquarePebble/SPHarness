#!/usr/bin/env python3
"""Make a checkout ready for the harness: what ``SPHarness/sph setup`` does, on a new machine, after a ``git pull``, or to
repair.

It acts on the tree that holds it, a main checkout or a worktree, from any directory, and takes no option. In order:

1. the harness's environment, as ``harness_env.py --setup`` does it;
2. the files of ``SPHarness/``, when it is a submodule that is not at the commit that the index records
   (``harness_submodule.py``, which moves no work that is held there); then step 1 again, by the files just fetched;
3. the agents, by ``render_agents.py``, whose list of files is not shown;
4. the project check, ``check_project.py``, whose output is shown as it is: its verdict is the last line of stdout.

Exit 0 when nothing is missing, 1 when something is. Exit 2 when a step failed, a crash of the project check included:
what the step said, then the last line of stderr, ``failed: <step> — <what to do>``, and no later step runs.

The environment first, for the harness's Python is what moves the files without losing any work. From step 2 on, each
step is a process of its own, started by its path: the files change under this script, which imports nothing more then.

The launcher starts it on any ``python3`` from 3.9 on when there is no environment that starts: nothing but ``harness_env``
and ``processes`` is imported here, and no syntax is newer than theirs. It builds the environment, so it says
nothing of the Python that runs it. No right names it: it starts the project check, which has none
(``SPHarness/docs/install.md``, "Why no right for these three commands").

:func:`project_check` is also the last step of ``adopt.py``.
"""

from __future__ import annotations

import argparse
import contextlib
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

import harness_env  # type: ignore[import-not-found]
import processes  # type: ignore[import-not-found]

COMMAND = "SPHarness/sph setup"
ENVIRONMENT = "the harness's environment"
FILES = f"the files of {harness_env.HARNESS_DIR.parent.name}/"
AGENTS = "the agents"
CHECK = "the project check"
# What to do when each step fails.
TO_DO = {
    ENVIRONMENT: f"correct what is said above, then run: {COMMAND}",
    FILES: f"do what is said above, then run: {COMMAND}",
    AGENTS: f"correct what is said above, then run: {COMMAND}. All that the project lacks: "
    "SPHarness/sph SPHarness/scripts/check_project.py",
    CHECK: f"it crashed: what the project lacks is not known. Run again: {COMMAND}",
}
# What stops a step from outside: an interpreter or a file that is not there; Ctrl-C, or another signal. Named here, for
# the formatter writes a list of exceptions as an older Python cannot read it.
_ABSENT = (harness_env.Missing, OSError)
_INTERRUPTED = (KeyboardInterrupt, processes.Stopped)


class _Stopped(Exception):
    """A step failed: what it said, which is not shown yet."""


class _Failed(Exception):
    """The run stops at the step that the message names."""


class Checked(NamedTuple):
    """How the project check ended: its exit code, and whether it gave its verdict, without which it crashed."""

    code: int
    ended: bool


def _start(tree: Path, script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run a script of the harness of ``tree``, there, on its environment. What it says on stderr, a traceback included,
    goes straight to the terminal."""
    sys.stdout.flush()
    path = tree / "SPHarness" / "scripts" / script
    return subprocess.run(
        harness_env.command(tree, str(path), *arguments),
        cwd=str(tree),
        stdout=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _done(tree: Path, script: str, *arguments: str) -> str:
    """What the script says on stdout; :class:`_Stopped` when it fails."""
    result = _start(tree, script, *arguments)
    if result.returncode != 0:
        raise _Stopped(f"{result.stdout}error: {script} failed (exit {result.returncode})")
    return result.stdout


def _setup_again(tree: Path) -> None:
    """The setup of the environment, by the files just fetched. Interrupted, it has the time to put the former environment
    back, which every worktree uses."""
    sys.stdout.flush()
    script = tree / "SPHarness" / "scripts" / "harness_env.py"
    command = harness_env.command(tree, str(script), "--setup")
    code = processes.run_group(command, cwd=tree, grace=processes.CALLER_GRACE).returncode
    if code != 0:
        raise _Stopped(f"error: {script.name} failed (exit {code})")


def project_check(tree: Path) -> Checked:
    """Run the project check of ``tree`` and show what it says. Python exits 1 on a crash, as the check does when something
    is missing: only the verdict, its last line, tells them apart."""
    result = _start(tree, "check_project.py")
    print(result.stdout, end="", flush=True)
    verdict = {0: r"nothing is missing", 1: r"\d+ missing"}.get(result.returncode)
    ended = verdict is not None and re.search(rf"^{verdict}\n\Z", result.stdout, re.MULTILINE) is not None
    return Checked(result.returncode, ended)


@contextlib.contextmanager
def _step(name: str) -> Iterator[None]:
    """What stops the block is said, and is the failure of the step ``name``."""
    try:
        yield
    except _Stopped as stopped:
        said = str(stopped)
    except _ABSENT as absent:
        said = f"error: {absent}"
    except _INTERRUPTED:
        said = "error: it was interrupted"
    else:
        return
    sys.stdout.flush()
    if said:
        print(said, file=sys.stderr)
    raise _Failed(name)


def _set_up(tree: Path) -> int:
    with _step(ENVIRONMENT):
        if harness_env.setup(tree) != 0:
            raise _Stopped  # it said why
    with _step(FILES):
        answer, _, said = _done(tree, "harness_submodule.py", "update", str(tree)).partition("\n")
        if answer not in ("unchanged", "updated"):
            raise _Stopped(said.rstrip("\n"))
        print(said, end="")
    if answer == "updated":
        with _step(ENVIRONMENT):
            _setup_again(tree)
    with _step(AGENTS):
        _done(tree, "render_agents.py", "--work-dir", str(tree))
        print("the agents are ready")
    with _step(CHECK):
        checked = project_check(tree)
        if not checked.ended:
            raise _Stopped(f"error: check_project.py gave no verdict (exit {checked.code})")
    return checked.code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=COMMAND,
        description="Make this checkout ready for the harness: its environment, its files, its agents, then what the "
        "project and the machine still lack. Run it again after a git pull, or to repair.",
    )
    parser.parse_args(argv)
    try:
        return _set_up(harness_env.TREE)
    except _Failed as failed:
        step = str(failed)
        print(f"failed: {step} — {TO_DO[step]}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
