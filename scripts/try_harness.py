#!/usr/bin/env python3
"""Try the harness of this tree on the maintainer's real projects.

For each project, a throwaway copy of its base is made, its ``SPHarness/``
replaced by this tree's, and what a project's own pipeline and CI would run
there is run: the upgrade (``sync_project.py``), ``check_project.py``, the
harness's project checks, the project's ``verify.sh check`` and its tests.
The copies are made in the system's temporary space, outside this
repository: a project's checks may refuse a path that holds the harness's
name, which this repository's main checkout may carry. The copy is removed
after the run, whatever happens; the project is left as it was, but for a
fetch of its base. This repository's tool: it is never
published with the harness. When to run it, and what to do with a failure:
``docs/project/trial-and-release.md``.

Usage::

    SPHarness/sph scripts/try_harness.py [--project PATH] [--patch FILE]

The projects are listed in the key ``trial_projects`` of
``.sph/settings.local.json``, the machine's own settings, in this
repository's main checkout: a JSON list of absolute paths, each to a
project's main checkout. ``--project`` tries one project, listed or not,
and reads no list. ``--patch`` applies a patch of the project
(``git apply``) in its copy: the project's adaptation to what the harness
newly asks of it. It needs exactly one project.

The steps, in order: ``worktree``, ``harness``, ``patch`` (only with
``--patch``), ``worktree.sh`` set the copy up, and the first that fails
skips the rest of that project; ``sync``, ``check_project``, ``harness
checks``, ``check`` and ``tests`` all run. Each says ``ok``, ``FAIL`` with
the last lines of its output, or ``skipped``; ``last.log``, in the tree's
directory of ``.trial/work/``, holds the whole output of the tree's last run.

A run that reaches its projects takes the machine's lock of heavy runs,
the one of ``verify.py`` (``SPHarness/scripts/verify_lock.py``), once its
arguments, its list and the lock of its tree are checked, and holds it to
its last line: it waits while another heavy run holds it, and gives up
after the lock's limit, trying nothing. A lock that cannot be had is a
warning, repeated on stderr just before the last ``trial:`` line.

Exit code: 0 every project passed, 1 a step failed, 2 nothing could be
tried, the wait for the machine's lock given up included; 128 plus the
signal's number after SIGINT, SIGTERM or SIGHUP.

Standard library only, with the harness's scripts of this tree.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import IO

TREE = Path(__file__).resolve().parents[1]
HARNESS = TREE / "SPHarness"
sys.path.insert(0, str(HARNESS / "scripts"))

import bricks  # type: ignore[import-not-found]  # noqa: E402
import gate_helpers  # type: ignore[import-not-found]  # noqa: E402
import harness_env  # type: ignore[import-not-found]  # noqa: E402
import harness_submodule  # type: ignore[import-not-found]  # noqa: E402
import processes  # type: ignore[import-not-found]  # noqa: E402
import project_settings  # type: ignore[import-not-found]  # noqa: E402
import tests_place  # type: ignore[import-not-found]  # noqa: E402
import verify  # type: ignore[import-not-found]  # noqa: E402
import verify_lock  # type: ignore[import-not-found]  # noqa: E402

# The list: a key of the machine's own settings, in the main checkout.
LOCAL_SETTINGS = project_settings.SETTINGS_FILES[1]
LIST_KEY = "trial_projects"
# The local folder, in the main checkout, and what the tool makes there: each tree's lock and log, the patches.
TRIAL = ".trial"
WORK = "work"
LOCK = "lock"
LOG = "last.log"
# The throwaway copies' directory, in the system's temporary space: a name that holds no harness's name.
COPIES = "sph-trial"

WORKTREE, HARNESS_STEP, PATCH, WORKTREE_BRICK = "worktree", "harness", "patch", "worktree.sh"
SYNC, CHECK_PROJECT, HARNESS_CHECKS, CHECK, TESTS = "sync", "check_project", "harness checks", "check", "tests"
# What a step reads in the project, by path or directory: a patch that changes one of them may be why the step fails.
# The steps not named here read the whole tree.
READS = {
    WORKTREE_BRICK: (f"{bricks.DIRECTORY}/{bricks.WORKTREE}",),
    SYNC: (".claude/", ".github/", ".gitignore"),
    CHECK_PROJECT: (
        ".sph/",
        "docs/",
        "AGENTS.md",
        "CLAUDE.md",
        f"{bricks.DIRECTORY}/",
        ".claude/",
        ".github/",
        ".gitignore",
        ".gitmodules",
    ),
}
TAIL = 15
INDENT = " " * 6
# The lines that the release step's report reads (scripts/release_trial.py): a failed step, a project's result, the
# run's last lines, an error.
FAIL = "  FAIL "
RESULT = re.compile(r"(?P<name>.+): (?:ok|\d+ failed)")  # what result_line writes
TRIAL_LINE = "trial: "
ERROR = "error: "
# The scratch commit of a harness that the project holds as a submodule, and what keeps the user's hooks out of git.
# A worktree is registered by absolute paths, whatever the user's git says: no extension enters the project's config.
QUIET_GIT = (
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "worktree.useRelativePaths=false",
    "-c",
    "commit.gpgsign=false",
    "-c",
    "user.name=try_harness",
    "-c",
    "user.email=try_harness@example.invalid",
)
# How long a stopped step has to end before its group is killed, in seconds.
GRACE = processes.CALLER_GRACE


# What a step that passed says: a word for its line, or that word and its notes.
Said = str | tuple[str, list[str]]


class Refused(Exception):
    """Nothing can be tried; the message says why."""


class StepFailed(Exception):
    """A step failed: ``reason`` goes on its line, ``output`` gives its tail."""

    def __init__(self, reason: str, output: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.output = output


# --------------------------------------------------------------------------- #
# Running a step
# --------------------------------------------------------------------------- #


class Runner:
    """Starts every command of the run, each in a session of its own, and writes what it says to the log."""

    def __init__(self, log: IO[str]) -> None:
        self.log = log

    def say(self, line: str) -> None:
        print(line, flush=True)
        self.log.write(f"{line}\n")
        self.log.flush()

    def run(
        self, cmd: Sequence[str], cwd: Path, env: Mapping[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """``cmd`` in ``cwd``, its output and errors captured together and logged; stopped with its whole group when
        the run is interrupted. It is over when ``cmd`` ends: what it left running in its group is stopped then, and
        its output is read from a file, which such a process cannot hold open."""
        self.log.write(f"$ {shlex.join(cmd)}\n")
        self.log.flush()
        with tempfile.TemporaryFile() as captured:
            process: subprocess.Popen[bytes] | None = None
            try:
                # A signal that comes while the step starts is held until the step can be stopped.
                with no_signal():
                    process = subprocess.Popen(
                        list(cmd),
                        cwd=str(cwd),
                        env=dict(env) if env is not None else None,
                        stdin=subprocess.DEVNULL,
                        stdout=captured,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                        preexec_fn=take_signals,
                    )
                process.wait()
            except BaseException:
                if process is not None:
                    stop(process)
                raise
            # The children of a step, which it may leave running.
            processes.signal_group(process.pid, signal.SIGKILL)
            captured.seek(0)
            output = captured.read().decode("utf-8", errors="replace")
        self.log.write(output)
        if output and not output.endswith("\n"):
            self.log.write("\n")
        self.log.write(f"(exit {process.returncode})\n")
        self.log.flush()
        return subprocess.CompletedProcess(process.args, process.returncode, output, "")

    def git(self, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run(["git", *QUIET_GIT, *args], cwd, {**os.environ, "GIT_TERMINAL_PROMPT": "0"})

    def checked(self, cmd: Sequence[str], cwd: Path, env: Mapping[str, str] | None = None) -> str:
        """:meth:`run`; its output, or :class:`StepFailed` with its exit code."""
        result = self.run(cmd, cwd, env)
        if result.returncode:
            raise StepFailed(f"exit {result.returncode}", result.stdout)
        return result.stdout


def stop(process: subprocess.Popen[bytes]) -> None:
    """Stop ``process`` and every process of its group: asked first, then killed."""
    processes.signal_group(process.pid, signal.SIGTERM)
    try:
        process.wait(GRACE)
    except subprocess.TimeoutExpired:
        pass
    processes.signal_group(process.pid, signal.SIGKILL)
    process.wait()


def result_line(name: str, failed: int) -> str:
    """A project's result: ``<name>: ok`` or ``<name>: <failed> failed``, which :data:`RESULT` matches."""
    return f"{name}: {f'{failed} failed' if failed else 'ok'}"


@contextlib.contextmanager
def no_signal() -> Iterator[None]:
    """Hold the signals while the block runs: a cleanup is never cut in the middle."""
    signal.pthread_sigmask(signal.SIG_BLOCK, processes.SIGNALS)
    try:
        yield
    finally:
        take_signals()


def take_signals() -> None:
    """The signals that :func:`no_signal` holds come again: called too in a step that starts, which would inherit the
    hold and never hear that it is asked to stop."""
    signal.pthread_sigmask(signal.SIG_UNBLOCK, processes.SIGNALS)


# --------------------------------------------------------------------------- #
# The throwaway copies
# --------------------------------------------------------------------------- #


def remove_copy(copy: Path) -> None:
    """Remove the throwaway copy ``copy`` and its own registration in its project, which its ``.git`` file names; no
    other worktree of the project is touched."""
    admin = _admin_directory(copy)
    shutil.rmtree(copy, ignore_errors=True)
    if admin is not None:
        shutil.rmtree(admin, ignore_errors=True)


def _admin_directory(copy: Path) -> Path | None:
    """The directory of the project's git that registers ``copy``, when it does register ``copy``, else ``None``."""
    try:
        line = (copy / ".git").read_text(encoding="utf-8").strip()
    except OSError, UnicodeDecodeError:
        return None
    if not line.startswith("gitdir: "):
        return None
    # Each path may be relative to its file's directory, as git writes them for a repository with relative worktrees;
    # resolved now, since such a path may go through the copy, which is removed first.
    admin = Path(os.path.realpath(os.path.join(copy, line.removeprefix("gitdir: "))))
    try:
        back = os.path.join(admin, (admin / "gitdir").read_text(encoding="utf-8").strip())
    except OSError, UnicodeDecodeError:
        return None
    if admin.parent.name != "worktrees" or os.path.realpath(back) != os.path.realpath(copy / ".git"):
        return None
    return admin


def copies(directory: Path) -> Path:
    """Where the trial of the tree whose directory is ``directory``, under ``.trial/work/``, makes its copies: in the
    system's temporary space, named by a digest of ``directory``, since a tree's name may be the harness's."""
    digest = hashlib.sha256(os.fsencode(directory)).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / COPIES / digest


def sweep(work: Path, mine: Path) -> None:
    """Remove the copies that killed runs left: those of ``mine``, whose lock this run holds, and those of every other
    tree's directory under ``work`` whose lock is free; and, in a tree's directory, the copies of an older trial, which
    made them there. A tree's directory, its lock and its log stay."""
    if not work.is_dir():
        return
    for directory in sorted(work.iterdir()):
        if not directory.is_dir() or directory.is_symlink():
            continue
        if directory == mine:
            _remove_copies(directory)
            continue
        with contextlib.suppress(OSError), _held(directory / LOCK) as held:
            if held:
                _remove_copies(directory)


def _remove_copies(directory: Path) -> None:
    for where in (directory, copies(directory)):
        _remove_in(where)


def _remove_in(directory: Path) -> None:
    if not directory.is_dir():
        return
    for copy in sorted(directory.iterdir()):
        if copy.is_dir() and not copy.is_symlink():
            with no_signal():
                remove_copy(copy)


@contextlib.contextmanager
def _held(lock: Path) -> Iterator[bool]:
    """Whether this process could take ``lock``, which it holds while the block runs."""
    with open(lock, "a", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


# --------------------------------------------------------------------------- #
# One project
# --------------------------------------------------------------------------- #


class Project:
    """The trial of one project: its steps, what they said, and its copy."""

    def __init__(self, runner: Runner, path: Path, copy: Path, patch: Path | None) -> None:
        self.runner = runner
        self.path = path
        self.copy = copy
        self.patch = patch
        self.patched: list[str] = []
        self.failed = 0

    def python(self, *arguments: str, env: Mapping[str, str] | None = None) -> str:
        """What the harness's Python of the copy says, started with ``arguments`` as the harness starts it."""
        return self.runner.checked(harness_env.command(self.copy, *arguments), self.copy, env)

    def run(self) -> int:
        """Every step; the number of steps that failed. The copy is removed whatever happens."""
        self.runner.say(self.path.name)
        setup = [(WORKTREE, self.worktree), (HARNESS_STEP, self.harness)]
        if self.patch is not None:
            setup.append((PATCH, self.apply))
        setup.append((WORKTREE_BRICK, self.worktree_brick))
        checks = [
            (SYNC, self.sync),
            (CHECK_PROJECT, self.check_project),
            (HARNESS_CHECKS, self.harness_checks),
            (CHECK, lambda: self.brick(bricks.VERIFY, "check")),
            (TESTS, lambda: self.brick(bricks.VERIFY, "test-all")),
        ]
        try:
            for index, (name, step) in enumerate(setup):
                if not self.step(name, step):
                    for skipped, _ in [*setup[index + 1 :], *checks]:
                        self.runner.say(f"  skipped {skipped}")
                    break
            else:
                for name, step in checks:
                    self.step(name, step)
        finally:
            with no_signal():
                remove_copy(self.copy)
        self.runner.say(result_line(self.path.name, self.failed))
        return self.failed

    def step(self, name: str, step: Callable[[], Said]) -> bool:
        """Run ``step`` and say how it ended; True when it passed."""
        self.runner.log.write(f"== {self.path.name}: {name} ==\n")
        notes: list[str] = []
        try:
            said = step()
        except StepFailed as failure:
            self.failed += 1
            self.runner.say(f"{FAIL}{name} — {failure.reason}")
            for line in failure.output.splitlines()[-TAIL:]:
                self.runner.say(f"{INDENT}{line}")
            touched = self.touched(name)
            if touched:
                self.runner.say(f"{INDENT}the patch changes what this step reads: {', '.join(touched)}")
            return False
        if isinstance(said, tuple):
            label, notes = said
        else:
            label = said
        self.runner.say(f"  ok   {name}{f' ({label})' if label else ''}")
        for note in notes:
            self.runner.say(f"  note: {note}")
        return True

    def touched(self, name: str) -> list[str]:
        """The paths of the patch that the step ``name`` reads."""
        reads = READS.get(name)
        if reads is None:
            return list(self.patched)
        return [
            path
            for path in self.patched
            if any(path.startswith(read) if read.endswith("/") else path == read for read in reads)
        ]

    # -- the setup ------------------------------------------------------------

    def worktree(self) -> tuple[str, list[str]]:
        """A detached worktree of the project at its published base, in this tree's directory of copies."""
        if not _is_checkout(self.path):
            raise StepFailed(f"{self.path} is not the root of a git checkout")
        try:
            base = project_settings.base_branch(self.path)
        except (project_settings.SettingsError, OSError) as exc:
            raise StepFailed(str(exc)) from None
        notes = []
        fetched = self.runner.git(self.path, "fetch", "--quiet", "--no-recurse-submodules", "origin", base)
        if fetched.returncode:
            notes.append(f"git fetch origin {base} failed (exit {fetched.returncode}): the last fetched one is tried")
        ref = f"origin/{base}"
        if self.runner.git(self.path, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode:
            raise StepFailed(f"the project has no {ref}")
        # --force: a copy that the temporary space lost while a killed run had it stays registered in the project;
        # its registration, the one of this path only, is replaced.
        added = self.runner.git(self.path, "worktree", "add", "--quiet", "--force", "--detach", str(self.copy), ref)
        if added.returncode:
            raise StepFailed(f"git worktree add exited {added.returncode}", added.stdout)
        return "", notes

    def harness(self) -> str:
        """This tree's ``SPHarness/`` in place of the project's, and this tree's environment."""
        environment = TREE / harness_env.VENV
        if not (environment / "bin" / "python").exists():
            raise StepFailed(f"{environment} is missing — run: {harness_env.SETUP}")
        submodule = harness_submodule.is_submodule(self.copy)
        target = self.copy / HARNESS.name
        try:
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif os.path.lexists(target):
                target.unlink()
            gate_helpers.copy_harness(HARNESS, self.copy)
            venv = self.copy / harness_env.VENV
            venv.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(venv):
                venv.unlink()
            venv.symlink_to(environment.resolve(), target_is_directory=True)
        except OSError as exc:
            raise StepFailed(f"the copy failed: {exc}") from None
        if submodule:
            # As a task that moves the harness: the submodule at a commit of its own, which the index records.
            for args in (
                ("init", "--quiet"),
                ("add", "--all"),
                ("commit", "--quiet", "--message", "the tried harness"),
            ):
                self.runner.checked(["git", *QUIET_GIT, *args], target)
            self.runner.checked(["git", *QUIET_GIT, "add", HARNESS.name], self.copy)
        return ""

    def apply(self) -> str:
        """The patch, in the files and the index, as the project would commit it; the paths it changes, both sides of
        a move, are kept for :meth:`touched`."""
        assert self.patch is not None
        before = self.runner.checked(["git", "write-tree"], self.copy).strip()
        self.runner.checked(["git", *QUIET_GIT, "apply", "--index", str(self.patch)], self.copy)
        after = self.runner.checked(["git", "write-tree"], self.copy).strip()
        changed = self.runner.checked(
            ["git", "diff-tree", "-r", "-z", "--no-renames", "--name-only", before, after], self.copy
        )
        self.patched = [path for path in changed.split("\0") if path]
        return ""

    def worktree_brick(self) -> str:
        brick = bricks.find(self.copy, bricks.WORKTREE)
        if brick is None:
            return "none"
        self.runner.checked(
            ["bash", str(brick), str(self.path), str(self.copy)], self.copy, bricks.environment(self.copy)
        )
        return ""

    # -- the checks -----------------------------------------------------------

    def sync(self) -> tuple[str, list[str]]:
        """The upgrade: the sync writes, then finds nothing more to write. What it wrote is a note.

        The files only: the copy's origin is the project's real one, whose GitHub a trial never changes.
        """
        script = "SPHarness/scripts/sync_project.py"
        written = self.python(script, "--files-only")
        self.python(script, "--check")
        notes = []
        for line in written.splitlines():
            done, sep, path = line.partition(": ")
            if sep and " " not in done:
                notes.append(f"sync_project.py {done} {path}")
        return "", notes

    def check_project(self) -> str:
        self.python("SPHarness/scripts/check_project.py")
        return ""

    def harness_checks(self) -> str:
        """The harness's tests that read the project, as the second run of ``verify.py --harness-tests`` starts them."""
        args = [*verify.checks_only(self.copy), *verify.HARNESS_SETTINGS, verify.HARNESS_CONFCUTDIR, "-n", "auto"]
        self.python("-m", "pytest", *args, env=tests_place.environment())
        return ""

    def brick(self, name: str, *args: str) -> str:
        brick = bricks.find(self.copy, name)
        if brick is None:
            raise StepFailed(f"{bricks.path(self.copy, name).relative_to(self.copy)} does not exist")
        self.runner.checked(["bash", str(brick), *args], self.copy, bricks.environment(self.copy))
        return ""


def _is_checkout(path: Path) -> bool:
    """Whether ``path`` is the root of a git checkout."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(path),
            capture_output=True,
            text=True,
            check=False,
            stdin=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0 and os.path.realpath(result.stdout.strip()) == os.path.realpath(path)


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def main_checkout() -> Path:
    """This repository's main checkout, as the harness finds it from this tree."""
    main = project_settings.main_checkout_of(TREE)
    if main is None:
        raise Refused(f"the main checkout of {TREE} cannot be found (git worktree list failed)")
    return main


def listed(main: Path) -> list[Path]:
    """The projects of the list, the key :data:`LIST_KEY` of the local settings of the main checkout ``main``;
    ``[]`` without the key. Refused, the message starting with the file's path, when the file cannot be read or is no
    JSON object, the value is no list, an entry is no absolute path, or two projects share a name."""
    settings = main / LOCAL_SETTINGS
    try:
        data = project_settings._read_object(settings)
    except project_settings.SettingsError as exc:
        raise Refused(str(exc)) from None
    if LIST_KEY not in data:
        return []
    value = data[LIST_KEY]
    if not isinstance(value, list):
        raise Refused(f"{settings}: {LIST_KEY} must be a JSON list of absolute paths, not {json.dumps(value)}")
    projects = []
    for index, entry in enumerate(value):
        if not project_settings._is_path(entry) or not Path(entry).is_absolute():
            raise Refused(f"{settings}: {LIST_KEY}[{index}]: not an absolute path: {json.dumps(entry)}")
        projects.append(Path(entry))
    names = [project.name for project in projects]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise Refused(f"{settings}: two projects share the name {', '.join(twice)}: the copies would collide")
    return projects


def nothing_to_try(main: Path) -> str:
    """What a run says when the list of the main checkout ``main`` holds no project."""
    return (
        f'no project to try: list them in {main / LOCAL_SETTINGS}, under the key "{LIST_KEY}": a JSON list of '
        "absolute paths, each to a project's main checkout"
    )


def _parser(settings: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="try_harness.py",
        description="Try this tree's harness on real projects: the upgrade, the project's checks and its tests.",
        epilog=(
            f'The projects are listed in {settings}, under the key "{LIST_KEY}": a JSON list of absolute paths, each '
            "to a project's main checkout. A project's name is the last component of its path. A run that reaches "
            "its projects takes the machine's lock of heavy runs, the one of verify.py, and waits for it while "
            "another heavy run holds it. Exit code: 0 passed, 1 a step failed, 2 nothing could be tried."
        ),
    )
    parser.add_argument("--project", type=Path, help="try only this project, whatever the list says")
    parser.add_argument(
        "--patch", type=Path, help="apply this patch (git apply) in the project's copy; one project only"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        main_tree = main_checkout()
    except Refused as exc:
        print(f"{ERROR}{exc}", file=sys.stderr)
        return 2
    trial = main_tree / TRIAL
    args = _parser(str(main_tree / LOCAL_SETTINGS)).parse_args(argv)
    try:
        if args.project is not None:
            project = args.project.resolve()
            if not _is_checkout(project):
                raise Refused(f"{project} is not the root of a git checkout")
            projects = [project]
        else:
            projects = listed(main_tree)
            if not projects:
                print(nothing_to_try(main_tree))
                return 2
        if args.patch is not None:
            if len(projects) != 1:
                raise Refused(f"--patch needs exactly one project: give --project, {len(projects)} are listed")
            if not args.patch.is_file():
                raise Refused(f"--patch: {args.patch} does not exist")
        patch = args.patch.resolve() if args.patch is not None else None
        mine = trial / WORK / TREE.name
        mine.mkdir(parents=True, exist_ok=True)
        with _held(mine / LOCK) as held:
            if not held:
                raise Refused(f"another run of {TREE} holds {mine / LOCK}")
            try:
                with verify_lock.turn("trial", TREE) as turn:
                    return run(projects, patch, trial / WORK, mine, turn.warning)
            except verify_lock.GaveUp:
                return 2
    except Refused as exc:
        print(f"{ERROR}{exc}", file=sys.stderr)
        return 2


def run(projects: list[Path], patch: Path | None, work: Path, mine: Path, warning: str | None) -> int:
    """Try every project, its locks held: sweep the leftovers first. ``warning``, the line of a machine's lock that
    could not be had, is said again on stderr just before the last line."""
    log_path = mine / LOG
    passed = 0
    with processes.stoppable(), open(log_path, "w", encoding="utf-8") as log:
        runner = Runner(log)
        try:
            sweep(work, mine)
            made = copies(mine)
            made.mkdir(parents=True, exist_ok=True)
            for path in projects:
                passed += Project(runner, path, made / path.name, patch).run() == 0
            code = 0 if passed == len(projects) else 1
        except processes.Stopped as interruption:
            runner.say(f"{TRIAL_LINE}interrupted by {interruption} — log: {log_path}")
            code = interruption.code
        except Exception as exc:
            # Unforeseen: one line says it where the release step's report shows it, the log keeps the traceback.
            log.write(traceback.format_exc())
            print(f"{ERROR}{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            code = 1
        if warning:
            print(warning, file=sys.stderr, flush=True)
        runner.say(f"{TRIAL_LINE}{passed} of {len(projects)} projects passed — log: {log_path}")
    return code


if __name__ == "__main__":
    sys.exit(main())
