#!/usr/bin/env python3
"""Where the tests run before a commit, on this machine or in a Docker container, and the pytest run made there.

Usage::

    SPHarness/sph SPHarness/scripts/tests_place.py [--tree] -- <arguments of pytest>

runs pytest from the root of its tree, where the tests run, and gives its exit
code. ``verify.py`` starts it for the harness's tests; a project's
``verify.sh`` may start it for its own. A path of the tree given in full, or
through a link, becomes relative to the root. ``SPHarness/docs/harness-tests.md``,
"Where the tests run", is the user's doc.

**The place** (:func:`place`): the variable ``SPH_TESTS_IN``, by which
``verify.py`` hands on what it decided, else the setting ``tests_in``. Always
the machine in CI, in a tree with no main checkout, and when ``SPHarness/`` is
a submodule, whose own tests run in its repository. A value that is none of
the two, or settings that cannot be used: exit 2, before anything runs.

**On the machine**, pytest runs on the harness's interpreter of the tree, with
a temporary directory of its own (:func:`temporary_directory`), and, on macOS,
half the cores as workers (:func:`environment`).

**In Docker**, it runs in a container of an image that
``tests.Dockerfile`` describes, built by the first run that needs it
(:func:`prepare`). The container gets the files of ``SPHarness/`` that git
holds or would take, by its input: an ignored file, such as the settings of
the machine, never enters it. With ``--tree``, it gets those of the whole
tree, made a repository of one commit there, with a ``.sph/venv`` of its own.
Nothing of the machine is mounted, and there is no network.

The container never outlives its run: it is removed when this command ends in
any way, a signal included; for the one way that lets nothing be done, a
``SIGKILL``, what it runs stops by itself after :data:`LIMIT` seconds.

When Docker cannot serve, the tests run on the machine, and a warning says why.
Once ``verify.py`` has handed ``docker``, which it does only after
:func:`prepare`, a container that cannot start is a failure.

Standard library only, with its siblings.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from collections.abc import Callable, Iterator
from io import BytesIO
from pathlib import Path
from typing import IO

import change_set  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import processes  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]

TREE = harness_env.TREE
MACHINE, DOCKER = project_settings.TESTS_PLACES
# The place that `verify.py` decided, for the processes it starts.
VARIABLE = "SPH_TESTS_IN"
WORKERS = "PYTEST_XDIST_AUTO_NUM_WORKERS"
# How long pytest has to end by itself once it was asked to, in seconds: less than its caller gives.
PYTEST_GRACE = processes.GRACE - 2
NO_TESTS = 5  # the exit code of pytest when it is given no test, or deselects them all

_SCRIPTS = Path(__file__).resolve().parent
DOCKERFILE = "tests.Dockerfile"
# What the image is made of, all in the directory of this script.
INGREDIENTS = (DOCKERFILE, "requirements.txt", ".python-version")
IMAGE = "sph-tests"
# How long Docker has to answer, to start a container and to build the image, in seconds.
ANSWER, START, BUILD = 10, 60, 1200
# How long the command of a container may run, in seconds: the limit of a container whose run was killed.
LIMIT = 600
_TIMED_OUT = 124  # what `timeout` exits with

_UNPACK = "mkdir /tmp/tree && cd /tmp/tree && tar -xf -"
_ALONE = f'{_UNPACK} && exec python -m pytest "$@"'
_WHOLE = (
    f"{_UNPACK} && git init -q && git add -A -f"
    " && git -c user.name=tests -c user.email=tests@example.invalid commit -q -m 'the tree'"
    ' && python -m venv --system-site-packages --without-pip .sph/venv && exec .sph/venv/bin/python -m pytest "$@"'
)


# --------------------------------------------------------------------------- #
# The place
# --------------------------------------------------------------------------- #


def main_checkout(tree: Path) -> Path | None:
    """The main checkout of ``tree``; ``None`` when there is none, or no git to say it."""
    try:
        found: Path | None = project_settings.main_checkout_of(tree)
    except OSError:
        return None
    return found


def place(main: Path | None, tree: Path = TREE, asked: str | None = None) -> str:
    """Where the tests of ``tree`` run, :data:`MACHINE` or :data:`DOCKER`: ``asked``, else :data:`VARIABLE`, else the
    setting of the main checkout ``main``. Raises ``project_settings.SettingsError`` on a value that is neither, even
    where the tests always run on the machine."""
    value = asked or os.environ.get(VARIABLE)
    if value and value not in project_settings.TESTS_PLACES:
        raise project_settings.SettingsError(
            f"{VARIABLE}: must be {' or '.join(project_settings.TESTS_PLACES)}, not {value}"
        )
    setting = project_settings.tests_in(main) if main is not None else MACHINE
    if main is None or change_set.is_ci() or (value or setting) == MACHINE:
        return MACHINE
    return MACHINE if harness_submodule.is_submodule(tree) else DOCKER


# --------------------------------------------------------------------------- #
# On the machine
# --------------------------------------------------------------------------- #


def environment() -> dict[str, str]:
    """The environment of a pytest run on this machine: this process's, with half the cores as the workers of ``-n auto``
    on macOS, which starts programs too slowly to feed more, unless someone chose their number. The project's
    ``PYTHONPATH`` and ``PYTHONHOME`` stay out: pytest starts its workers, and the tests their scripts, without the
    options that ignore them."""
    env = {name: value for name, value in os.environ.items() if name not in ("PYTHONPATH", "PYTHONHOME")}
    if sys.platform == "darwin":
        env.setdefault(WORKERS, str(max(1, (os.cpu_count() or 1) // 2)))
    return env


def with_temporary_directory(run: Callable[[str], int], say: Callable[[str], None]) -> int:
    """The exit code of ``run``, a pytest run given the option that names a temporary directory of its own.

    pytest's own place is shared by the runs of the user, and each deletes what the ones before left before it answers.
    This directory is removed when the run is green, or had no test to run; else it stays, to be read, and ``say`` gets
    the line that names it. That of a run that is stopped, which has no result to read, is deleted too.
    """
    directory = Path(tempfile.mkdtemp(prefix="sph-tests-")).resolve()
    with deleted_when_stopped(directory):
        code = run(f"--basetemp={directory}")
        kept = code not in (0, NO_TESTS)
        if not kept:
            _delete(directory)
    if kept:
        say(f"the temporary files of this run are in {directory}")
    return code


@contextlib.contextmanager
def deleted_when_stopped(directory: Path) -> Iterator[None]:
    """Delete ``directory`` when the block does not go to its end. The deletion goes on by itself after this process: it
    may take longer than a run that is stopped has left to live (``processes.GRACE``)."""
    try:
        yield
    except BaseException:
        # Again when something is left: a directory that a test closed, or a file that its process was still writing.
        script = 'rm -rf "$1" || { sleep 1; chmod -R u+rwx "$1"; rm -rf "$1"; }'
        nowhere = subprocess.DEVNULL
        with contextlib.suppress(OSError):
            cmd = ["sh", "-c", script, "sh", str(directory)]
            subprocess.Popen(cmd, stdin=nowhere, stdout=nowhere, stderr=nowhere, start_new_session=True)
        raise


def _delete(directory: Path) -> None:
    """Delete ``directory``, the directories that a test left with no right to write in them included."""
    shutil.rmtree(directory, ignore_errors=True)
    for root, _, _ in os.walk(directory):  # what is left; from the top, so that each is opened before it is read
        for below in os.scandir(root):
            if below.is_dir(follow_symlinks=False):
                os.chmod(below, 0o700)
    shutil.rmtree(directory, ignore_errors=True)


def _on_the_machine(arguments: list[str]) -> int:
    cmd = harness_env.command(TREE, "-m", "pytest", *arguments)
    env = environment()

    def run(option: str) -> int:
        # In the group of this process: the signal that stops it, and the kill that may follow, reach pytest by it.
        process = subprocess.Popen([*cmd, option], cwd=str(TREE), env=env)
        try:
            return process.wait()
        except processes.Stopped:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(PYTEST_GRACE)
            process.kill()
            process.wait()
            raise

    return with_temporary_directory(run, _say)


# --------------------------------------------------------------------------- #
# In Docker
# --------------------------------------------------------------------------- #


def image() -> str:
    """The name of the image: another one as soon as something it is made of changes."""
    digest = hashlib.sha256()
    for name in INGREDIENTS:
        content = (_SCRIPTS / name).read_bytes()
        digest.update(f"{name} {len(content)}\n".encode())
        digest.update(content)
    return f"{IMAGE}:{digest.hexdigest()[:16]}"


def prepare(say: Callable[[str], None]) -> str | None:
    """Make sure that Docker can serve: it answers, the image is there, built if it must be, which ``say`` tells, and a
    container starts. ``None`` then, else why it cannot."""
    if shutil.which("docker") is None:
        return "there is no docker command"
    if (
        problem := _asked(["version", "--format", "{{.Server.Version}}"], "Docker does not answer", ANSWER)
    ) is not None:
        return problem
    name = image()
    if _asked(["image", "inspect", name], "no image", ANSWER) is not None:
        say(f"building the image {name}, once for these requirements: it needs the network")
        version = (_SCRIPTS / ".python-version").read_text(encoding="utf-8").strip()
        build = ["build", "--quiet", "--tag", name, "--build-arg", f"PYTHON={version}", "-"]
        problem = _asked(build, f"the image {name} cannot be built", BUILD, _context())
        if problem is not None:
            return problem
    with _container(name, "true", []) as (cmd, over):
        problem = _asked(cmd[1:], "a container cannot start", START)
        if problem is None:
            over()
        return problem


def _asked(args: list[str], what: str, limit: float, given: bytes = b"") -> str | None:
    """Run ``docker <args>``, ``given`` as its input: ``None`` when it passed within ``limit`` seconds, else ``what``
    and why."""
    try:
        result = subprocess.run(["docker", *args], input=given, capture_output=True, check=False, timeout=limit)
    except subprocess.TimeoutExpired:
        return f"{what} (nothing after {limit} s)"
    except OSError as exc:
        return f"{what} ({exc})"
    if result.returncode == 0:
        return None
    # A failed build ends on a link to its details, after the line that says why.
    lines = [line.strip() for line in result.stderr.decode(errors="replace").splitlines() if line.strip()]
    why = [line for line in lines if "error" in line.lower()] or lines
    return f"{what} ({why[-1] if why else f'exit {result.returncode}'})"


def _context() -> bytes:
    """What Docker builds the image from, as an archive: its ingredients, and nothing else of the tree."""
    archive = BytesIO()
    # Not the default format of tarfile, whose first bytes Docker takes for a description of an image.
    with tarfile.open(fileobj=archive, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name in INGREDIENTS:
            # An archive has its description under the name that Docker looks for.
            tar.add(_SCRIPTS / name, arcname="Dockerfile" if name == DOCKERFILE else name)
    return archive.getvalue()


@contextlib.contextmanager
def _container(name: str, script: str, arguments: list[str]) -> Iterator[tuple[list[str], Callable[[], None]]]:
    """The command that runs the shell ``script``, given ``arguments``, in a container of the image ``name``, and the
    function to call once it has ended by itself. Without that call, the container is removed at the end of the block,
    whatever its state."""
    container = f"{IMAGE}-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    # `exec`: the tests run programs that they write in /tmp, which Docker forbids there by default.
    options = ["--interactive", "--rm", "--init", "--pull", "never", "--network", "none"]
    options += ["--tmpfs", "/tmp:exec,size=8g"]
    limited = ["timeout", "--kill-after=10", str(LIMIT), "sh", "-c", script, "sh", *arguments]
    over: list[bool] = []
    try:
        yield ["docker", "run", *options, "--name", container, name, *limited], lambda: over.append(True)
    finally:
        if not over:
            _remove(container)


def _remove(container: str) -> None:
    """Remove ``container``, running or not. Asked again once when it is not there: the start that was stopped may still
    make it. Docker names what it removed; its exit code is the same when there was nothing."""
    for wait in (0.0, 0.5):
        time.sleep(wait)
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            cmd = ["docker", "rm", "--force", container]
            if container in subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=ANSWER).stdout:
                return


def files(tree: Path, whole: bool) -> list[str]:
    """The files of ``tree``, or of its ``SPHarness/`` alone, that git holds or would take, and that are on the disk."""
    where = [] if whole else ["--", harness_submodule.NAME]
    listed = harness_submodule.answer(tree, "ls-files", "-z", "--cached", "--others", "--exclude-standard", *where)
    there = dict.fromkeys(path for path in listed.split("\0") if path)
    return [path for path in there if (tree / path).is_symlink() or (tree / path).is_file()]


def _archive(tree: Path, whole: bool, to: IO[bytes]) -> None:
    with tarfile.open(fileobj=to, mode="w") as tar:
        for path in files(tree, whole):
            tar.add(tree / path, arcname=path, recursive=False)
    to.seek(0)


def _in_docker(arguments: list[str], whole: bool) -> int:
    with tempfile.TemporaryFile() as archive:
        _archive(TREE, whole, archive)
        with _container(image(), _WHOLE if whole else _ALONE, arguments) as (cmd, over):
            # In a session of its own: a signal sent to the group of this run is for this process alone, which removes
            # the container.
            process = subprocess.Popen(cmd, stdin=archive, start_new_session=True)
            try:
                code = process.wait()
            except BaseException:
                process.kill()
                process.wait()
                raise
            # Else the container may still be there: the codes of Docker itself, or a client that a signal ended.
            if 0 <= code < 125:
                over()
    if code == _TIMED_OUT:
        _say(f"stopped after {LIMIT / 60:.0f} minutes, the limit of a container")
    return code


# --------------------------------------------------------------------------- #
# The command
# --------------------------------------------------------------------------- #


def _say(line: str) -> None:
    change_set.emit("tests", line)


def relative(argument: str, tree: Path) -> str:
    """``argument`` of pytest, relative to the root of ``tree`` when it is a path there, a node id included."""
    file, separator, node = argument.partition("::")
    if not file or file.startswith("-"):
        return argument
    path = tree / file
    if not path.exists() or not path.resolve().is_relative_to(tree.resolve()):
        return argument
    return f"{path.resolve().relative_to(tree.resolve()).as_posix()}{separator}{node}"


def _where() -> str:
    """The place of this run: what ``verify.py`` handed is ready, a setting is tried first."""
    where = place(main_checkout(TREE))
    if where == DOCKER and os.environ.get(VARIABLE) != DOCKER and (problem := prepare(_say)) is not None:
        _say(f"warning: the tests run on this machine, not in Docker: {problem}")
        return MACHINE
    return where


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tests_place.py", description="Run pytest where the tests run: on this machine, or in a Docker container."
    )
    parser.add_argument(
        "--tree", action="store_true", help="give the container the whole tree, not SPHarness/ alone (Docker only)"
    )
    parser.add_argument("arguments", nargs="*", metavar="ARGUMENT", help="the arguments of pytest, after --")
    args = parser.parse_args(argv)
    arguments = [relative(each, TREE) for each in args.arguments]
    try:
        with processes.stoppable():
            return _in_docker(arguments, args.tree) if _where() == DOCKER else _on_the_machine(arguments)
    except (project_settings.SettingsError, harness_env.Missing, harness_submodule.GitError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except processes.Stopped as stopped:
        _say(f"stopped by {stopped}")
        return int(stopped.code)


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
