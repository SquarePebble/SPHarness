#!/usr/bin/env python3
"""The harness's environment: its interpreter, found by one rule, and the command that builds it, on a Python of its own.

Usage::

    python3 SPHarness/scripts/harness_env.py --setup [--lint]
    python3 SPHarness/scripts/harness_env.py --link <tree>

The rule: the harness's interpreter of a tree — a worktree or the main
checkout — is ``<tree>/.sph/venv/bin/python`` (:func:`interpreter`). One
environment per repository: the main checkout's ``.sph/venv`` is a directory,
and a worktree's is a link to it. No other file builds the path, but one: the
launcher ``SPHarness/sph``, by which a shell starts a script of the harness —
the hooks first of all — and which cannot import this module.

**How a process of the harness starts on Python** is said here alone. A script
starts another one by :func:`command`: the interpreter of the tree, with
:data:`OPTIONS`, which keep the project's ``PYTHON*`` variables and the packages
of the home directory out. The environment itself stays whole: what belongs to
the project, its bricks first of all, receives it as it was. A script of another
version, or of a tree that may have no environment, starts on :func:`running`,
with the same options. The missing environment is said by :class:`Missing` and
:func:`missing_message`. **The command that a message shows**, for a person or an
agent to type, goes through the launcher: :func:`launched`. A script that is
started outside the environment says it, with that command, and goes on
(:func:`warn_outside`).

**The harness's own Python** is in the main checkout's ``.sph/python`` (:data:`PYTHONS`): the oldest one there that is not
older than ``SPHarness/scripts/.python-version`` and starts. With none, ``uv`` downloads it there, at once, with a line that
says it: ``uv`` itself is fetched for the time of the command, by the ``pip`` of the running Python, which may be macOS's
own, 3.9. Nothing else of the machine is used nor changed. That file holds two numbers, and the newest version of them is
downloaded, or three, and that version is. On the CI of GitHub (``GITHUB_ACTIONS=true``), which has just installed the right
Python, the environment is built on the running one, and nothing is downloaded.

``--setup`` gets that Python, then looks at the main checkout's ``.sph/venv``. It keeps an environment that is whole, on a
Python that suffices and that is the harness's own. It builds any other again, with a line that says why: one on a Python of
the machine, on one that is too old or gone, one that cannot be started, or whose build was cut. The former one is set aside meanwhile
(:data:`FORMER`), and put back when the build fails or is interrupted. Then it installs the requirements file of the tree it
runs in (``SPHarness/scripts/requirements.txt``) into it; run in a worktree, it then links
the worktree's ``.sph/venv`` to it. Rerun, it updates. ``--lint`` also
installs ``SPHarness/scripts/requirements-lint.txt``, the tools of
``verify.py --harness-checks``; without it, nothing is removed, and an environment built again has them when the former one had.

``--link <tree>``, which ``worktree-setup.sh`` runs for a new worktree, makes that
link in ``tree`` when the main checkout has an environment and ``tree`` holds no
``.sph/venv``, and nothing else: it builds nothing, and needs no package. Exit 0
then, whether there was a link to make or not; exit 1, with one ``error:`` line on stderr, when the
main checkout cannot be found or the link cannot be made.

The harness may be alone: its repository checked out as ``SPHarness`` in a
directory that no repository holds, as its own CI does. The environment is
then that directory's.

``--setup`` exits 0 when the environment is ready; 1, with one ``error:`` line on
stderr, when the running interpreter is older than :data:`OLDEST`, or, on the CI, than
``SPHarness/scripts/.python-version``, when the main checkout cannot be found,
when the worktree holds a ``.sph/venv`` that is not that link, when the
download, ``venv`` or ``pip`` fails, or when it is interrupted.

:func:`go_on_own` puts a script that an older Python may start, ``adopt.py``, on the harness's own.
:func:`reach` is the re-run of the scripts that need a third-party package:
it puts them on their tree's harness interpreter before they do anything
else, once: a script that still lacks its package there gets the
missing-environment message. :func:`reach_minimum` is it for a script that an
older interpreter may start; :func:`require` is it for a script that says the
missing environment and exits 2, and :func:`explain` names the missing
environment in a caller's own warning. :func:`ensure` builds a missing
environment for a caller (``setup_task.py``) whose stdout is its JSON.

Standard library only, and written so that any ``python3`` parses it: one that is
older than :data:`OLDEST` reaches the check of its version, and prints its refusal.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import NamedTuple, NoReturn

HARNESS_DIR = Path(__file__).resolve().parent
TREE = HARNESS_DIR.parents[1]
VERSION_FILE = HARNESS_DIR / ".python-version"
VENV = Path(".sph") / "venv"
# The harness's own Pythons, in the main checkout, as ``uv`` lays them out.
PYTHONS = Path(".sph") / "python"
# The environment that is built again, set aside: there as long as the build has not succeeded. Then the same, to delete.
FORMER = VENV.with_name("venv.former")
_GONE = VENV.with_name("venv.gone")
# One setup at a time in a repository: its lock, in the folder that an adoption given up removes.
_LOCK = PYTHONS / ".setup.lock"
# All that a setup makes in the main checkout.
MADE = (VENV, FORMER, _GONE, PYTHONS)
# The oldest Python that may start the commands that get the harness's own: macOS's.
OLDEST = (3, 9)
# The launcher, beside the directory of the scripts.
LAUNCHER = "sph"
SETUP = "python3 SPHarness/scripts/harness_env.py --setup"
SETUP_LINT = f"{SETUP} --lint"
# The packages that the harness's scripts import, by the name of the import.
PACKAGES = ("jinja2", "yaml")
# The options of every start of Python: the project's PYTHON* variables and the packages of the home directory stay out.
OPTIONS = ("-E", "-s")
# The option of a start by module: `python -m` looks for it in the current directory first, often the project's root.
_MODULE = "-P"
# An interpreter or a file that says nothing. Named here, for the formatter writes a list of exceptions as an older Python
# cannot read it.
_UNREAD = (OSError, ValueError)
# The process's stderr, by its descriptor: a caller's sys.stderr may be no file (a capture).
_STDERR_FD = 2
# Set for the re-run alone, and taken out as soon as it is read: what a re-run script starts has its own re-run.
_RERUN = "SPH_HANDED_OVER"
_rerun = os.environ.pop(_RERUN, None) is not None


class Missing(Exception):
    """The harness's interpreter of a tree is missing; the message is the missing-environment message."""


def interpreter(tree: str | Path) -> Path:
    """The rule: the harness's interpreter of ``tree``, whether it exists or not."""
    return Path(tree) / VENV / "bin" / "python"


def missing_message(tree: str | Path) -> str:
    """The one line every caller says when the harness's interpreter of ``tree`` is missing."""
    return f"the harness's environment is missing: {interpreter(tree)} — run: {SETUP}"


def missing(tree: str | Path) -> str | None:
    """The missing-environment message when the harness's interpreter of ``tree`` is not an executable file, for a caller
    that says it before it starts anything; else ``None``."""
    return None if os.access(str(interpreter(tree)), os.X_OK) else missing_message(tree)


def python(tree: str | Path) -> str:
    """The harness's interpreter of ``tree``; raises :class:`Missing` when it is not an executable file. To start it:
    :func:`command`."""
    problem = missing(tree)
    if problem is not None:
        raise Missing(problem)
    return str(interpreter(tree))


def command(tree: str | Path, *arguments: str) -> list[str]:
    """The command that starts the harness's Python of ``tree`` with ``arguments``: a script and its own, or ``-m`` and a
    module. Raises :class:`Missing` as :func:`python` does."""
    return _isolated(python(tree), *arguments)


def _isolated(path: str, *arguments: str) -> list[str]:
    """The interpreter ``path`` started with ``arguments``, isolated from the project. pytest alone keeps the current directory
    among the places where Python looks: the tests that it runs are imported from there."""
    module = arguments[:1] == ("-m",) and arguments[1:2] != ("pytest",)
    return [path, *OPTIONS, *([_MODULE] if module else []), *arguments]


def launched(script: str | Path, *arguments: str) -> list[str]:
    """The words of the command that a person or an agent types to start ``script`` with ``arguments``: the launcher of the
    same tree first. A path that ends in ``SPHarness/scripts/<name>`` is kept as it is given; any other one, such as
    ``x.py`` typed in its directory, is first made whole. It starts nothing: :func:`command` does."""
    path = str(script)
    if Path(path).parts[-3:-1] != HARNESS_DIR.parts[-2:]:
        path = os.path.abspath(path)
    return [os.path.join(os.path.dirname(os.path.dirname(path)), LAUNCHER), path, *arguments]


def warn_outside() -> None:
    """One line on stderr when this script runs outside the harness's environment, with the command to use; it then goes
    on. What a script calls first when it is started. The environment of any tree is inside: a move runs a version that
    was extracted elsewhere on the main checkout's."""
    if Path(sys.prefix).parts[-len(VENV.parts) :] == VENV.parts:
        return
    script = sys.argv[0]
    print(
        f"warning: {script} runs on {sys.executable}, outside the harness's environment"
        f" — use: {shlex.join(launched(script))} …",
        file=sys.stderr,
    )


def _running_on(tree: str | Path) -> bool:
    """True when this process runs on the environment of ``tree`` (through a worktree's link too)."""
    return Path(sys.prefix).resolve() == (Path(tree) / VENV).resolve()


def running(main: str | Path) -> str:
    """The interpreter of the main checkout ``main``, else the running one when there is none: for a script of another
    version, or of a tree that may have no environment of its own, started with :data:`OPTIONS`. Never by a worktree's
    link, which goes with the worktree."""
    path = str(interpreter(main))
    return path if os.access(path, os.X_OK) else sys.executable


def reach(package: str, tree: str | Path = TREE) -> str | None:
    """``None`` when ``package`` imports; else re-run this script on the harness's interpreter of ``tree``, with
    the same arguments (``os.execv``, no return). When that interpreter is missing, or is the running one, or when this
    script was already re-run, the missing-environment message: the caller says it its own way."""
    try:
        importlib.import_module(package)
        return None
    except ImportError:
        return _hand_over(tree)


def reach_minimum(tree: str | Path = TREE) -> str | None:
    """``None`` when the running interpreter is not older than :func:`minimum`; else as :func:`reach`: for a script that
    may run in any directory, whose ``python`` is not the project's. Its caller parses on any ``python3``, as this module
    does, and imports no other one of the harness before."""
    return None if _running() >= minimum() else _hand_over(tree)


def _hand_over(tree: str | Path) -> str:
    """Re-run this script on the harness's interpreter of ``tree`` (no return), or the missing-environment message."""
    path = interpreter(tree)
    if os.access(str(path), os.X_OK) and not _rerun and not _running_on(tree):
        _start_again(str(path))
    return missing_message(tree)


def _start_again(path: str) -> NoReturn:
    """Run this script again on the interpreter ``path``, with the same arguments, in the place of this process."""
    sys.stdout.flush()
    sys.stderr.flush()
    os.environ[_RERUN] = "1"
    os.execv(path, _isolated(path, *sys.argv))


def go_on_own() -> str | None:
    """``None`` when this script runs on the harness's own Python; else get that one, and start this script again on it, with
    the same arguments (no return). What to say when it cannot be had: one line. The caller refuses first what
    :func:`older_than_all` says."""
    try:
        with _one_line():
            wanted, main = minimum(), _main_checkout(TREE)
            if _rerun or (_running() >= wanted and _is_own(sys.base_prefix, main)):
                return None
            with _one_at_a_time(main):
                python = _own_python(main, wanted)
    except _Refused as refused:
        return str(refused)
    _start_again(str(python))


def require(package: str, tree: str | Path = TREE) -> None:
    """:func:`reach`, for a script run as such: when the package stays out of reach, the missing-environment
    message on stderr and exit 2."""
    missing = reach(package, tree)
    if missing is not None:
        print(missing, file=sys.stderr)
        sys.exit(2)


def explain(exc: ImportError, package: str, tree: str | Path = TREE) -> str:
    """What to say for ``exc``, raised after :func:`reach` for ``package``: the missing-environment message when
    it is that package's ImportError (the re-run could not reach it), else the error itself."""
    return missing_message(tree) if exc.name == package else str(exc)


# --------------------------------------------------------------------------- #
# --setup
# --------------------------------------------------------------------------- #


class _Refused(Exception):
    """The setup cannot go on: its one line."""


@contextlib.contextmanager
def _one_line() -> Iterator[None]:
    """What stops the block is a :class:`_Refused`: a signal that asks it to end, and an error of the disk too."""
    import processes  # type: ignore[import-not-found]  # noqa: PLC0415 - for these commands alone

    try:
        with processes.stoppable():
            yield
    except processes.Stopped as stopped:
        raise _Refused(f"it was interrupted ({stopped}): the same command can be run again") from None
    except OSError as exc:
        raise _Refused(str(exc)) from None


@contextlib.contextmanager
def _one_at_a_time(main: Path) -> Iterator[None]:
    """Hold the lock of the setups of ``main``, waiting for it while another one works: what is set aside meanwhile is that
    one's. The system frees it when its holder ends, killed included."""
    path = main / _LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(".gitignore"), "a", encoding="utf-8") as ignored:
        # As uv does: git shows nothing of the folder in a project that lacks the harness's part of .gitignore.
        if ignored.tell() == 0:
            ignored.write("*\n")
    with open(path, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting for another setup of the harness in this project to end", file=sys.stderr)
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def minimum(version_file: Path = VERSION_FILE) -> tuple[int, ...]:
    """A harness's minimum Python, from its ``scripts/.python-version``, this one's by default: ``(major, minor)``, or an
    exact version, ``(major, minor, patch)``."""
    return tuple(int(part) for part in version_file.read_text(encoding="utf-8").strip().split("."))


def _running() -> tuple[int, ...]:
    return tuple(sys.version_info[:3])


def _dotted(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version)


def _refusal(needed: str, wanted: tuple[int, ...]) -> str | None:
    """Why the running interpreter is too old for what ``needed`` names; ``None`` when it is not."""
    if _running() >= wanted:
        return None
    return f"{needed} Python {_dotted(wanted)} or newer: {sys.executable} is Python {_dotted(_running())}"


def too_old(version_file: Path = VERSION_FILE) -> str | None:
    """Why the running interpreter cannot run the harness of ``version_file``; ``None`` when it can."""
    return _refusal("the harness needs", minimum(version_file))


def older_than_all() -> str | None:
    """Why the running interpreter cannot even start the commands that get the harness's own; ``None`` when it can."""
    return _refusal("this command needs", OLDEST)


class _Told(NamedTuple):
    """What an interpreter tells of itself: its version, and where the Python that it was built on is."""

    version: tuple[int, ...]
    base: str


def _told_by(python: Path) -> _Told | None:
    """What ``python`` tells, ``None`` when it does not start or tells nothing: never read from a name, for ``uv`` gives one
    name to all the patches of a version."""
    question = "import sys; print('%d.%d.%d' % sys.version_info[:3]); print(sys.base_prefix)"
    asked = _isolated(str(python), "-c", question)
    try:
        said = subprocess.run(asked, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=False)
        version, base = said.stdout.splitlines()
        return _Told(tuple(int(part) for part in version.split(".")), base)
    except _UNREAD:
        return None


def running_too_old(main: str | Path, version_file: Path) -> bool:
    """Whether the interpreter that :func:`running` gives for ``main`` is too old for the harness of ``version_file``, or
    does not tell its version."""
    told = _told_by(Path(running(main)))
    return told is None or told.version < minimum(version_file)


# --------------------------------------------------------------------------- #
# The harness's own Python
# --------------------------------------------------------------------------- #


def _is_own(path: str, main: Path) -> bool:
    """Whether ``path``, where a Python is, is among the harness's own of ``main``."""
    return Path(os.path.realpath(path)).is_relative_to(os.path.realpath(str(main / PYTHONS)))


def _found(main: Path, wanted: tuple[int, ...]) -> Path | None:
    """The oldest of the harness's own Pythons that suffices and starts. ``uv`` makes a link for the two first numbers, which
    goes to the newest patch: it comes before the patches, so that an environment built on it follows them."""
    found = []
    for python in (main / PYTHONS).glob("*/bin/python3"):
        # In a copy of the project, the links of uv still go to the first one's.
        told = _told_by(python) if _is_own(str(python), main) else None
        if told is not None and told.version >= wanted:
            found.append((told.version[:2], not python.parents[1].is_symlink(), told.version, python))
    return min(found)[-1] if found else None


def _own_python(main: Path, wanted: tuple[int, ...]) -> Path:
    """The harness's own Python for ``wanted``, downloaded when it is not there."""
    python = _found(main, wanted)
    if python is None:
        try:
            _download(main / PYTHONS, _dotted(wanted))
        except _Refused as refused:
            why = f"the harness's own Python could not be downloaded: {refused}"
            raise _Refused(f"{why}. The same command can be run again") from None
        python = _found(main, wanted)
    if python is None:
        raise _Refused(f"no Python {_dotted(wanted)} that starts is in {main / PYTHONS}, after its download")
    return python


def _download(folder: Path, version: str) -> None:
    """Python ``version`` in ``folder``, by a ``uv`` that is fetched for it alone; a copy that is there is replaced, for it
    does not start. ``-I``: an older Python has no ``-P``."""
    print(f"downloading Python {version} for the harness alone, by uv, into {folder}", file=sys.stderr)
    with tempfile.TemporaryDirectory(prefix="sph-uv-") as directory:
        tools = Path(directory) / "uv" / "bin"
        _step("venv", [sys.executable, "-I", "-m", "venv", str(tools.parent)])
        pip = [
            str(tools / "python"),
            "-I",
            "-m",
            "pip",
            "install",
            "--no-cache-dir",
            "--disable-pip-version-check",
            "uv",
        ]
        _step("the download of uv", pip)
        options = ("--reinstall", "--no-bin", "--install-dir", str(folder))
        # A machine may forbid to its own uv to download a Python.
        _step(
            "the download of Python",
            [str(tools / "uv"), "--no-config", "--no-cache", "python", "install", *options, version],
            env={**os.environ, "UV_PYTHON_DOWNLOADS": "manual"},
        )


# --------------------------------------------------------------------------- #
# The environment
# --------------------------------------------------------------------------- #


def _alone(tree: Path) -> bool:
    """True when ``tree`` holds the harness's repository in ``SPHarness/`` and no repository holds ``tree``. A ``.git``
    around it that git cannot read is a repository that is lost, not none."""
    return os.path.exists(str(tree / "SPHarness" / ".git")) and not any(
        os.path.lexists(str(directory / ".git")) for directory in (tree, *tree.parents)
    )


def _main_checkout(tree: Path) -> Path:
    import project_settings  # type: ignore[import-not-found]  # noqa: PLC0415 - after the version check

    main = project_settings.main_checkout_of(tree)
    if main is None and _alone(tree):
        return tree
    if main is None:
        raise _Refused(f"the main checkout of {tree} cannot be found (git worktree list failed)")
    return main


def _check_link(tree: Path, main_venv: Path) -> bool:
    """True when ``tree``'s ``.sph/venv`` must be made; refused when it is there and is not the link to
    ``main_venv``."""
    venv = tree / VENV
    if not os.path.lexists(str(venv)):
        return True
    if venv.is_symlink() and venv.resolve() == main_venv.resolve():
        return False
    raise _Refused(f"{venv} is not a link to {main_venv}: remove it, then run {SETUP} again")


def _link(tree: Path, main_venv: Path) -> None:
    """Make ``tree``'s ``.sph/venv`` the link to ``main_venv``; refused when it cannot be made."""
    venv = tree / VENV
    try:
        venv.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(str(main_venv), str(venv))
    except OSError as exc:
        raise _Refused(f"{venv} could not be made: {exc}") from None
    print(f"linked: {venv} -> {main_venv}", file=sys.stderr)


def _step(name: str, cmd: list[str], env: Mapping[str, str] | None = None) -> None:
    """Run ``cmd``, its input empty, so that it never reads the terminal, and its output on stderr (stdout stays the
    caller's); refused when it fails, or when a signal stops it, with all that it started."""
    import processes  # noqa: PLC0415 - for these commands alone

    try:
        rc = processes.run_group(cmd, stdin=subprocess.DEVNULL, stdout=_STDERR_FD, env=env).returncode
    except processes.Stopped as stopped:
        raise _Refused(f"{name} was interrupted ({stopped})") from None
    except OSError as exc:
        raise _Refused(f"{name} could not start: {exc}") from None
    if rc != 0:
        raise _Refused(f"{name} failed (exit {rc}): {' '.join(cmd)}")


def _whole(python: Path) -> bool:
    """Whether the environment of ``python`` was built to its end: it has its interpreter first, then its ``pip``. One
    that cannot be started, made for another machine say, is to be built again too."""
    if not os.access(str(python), os.X_OK):
        return False
    asked = _isolated(str(python), "-m", "pip", "--version")
    try:
        shown = subprocess.run(asked, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except OSError:
        return False
    return shown.returncode == 0


def _why_again(main: Path, wanted: tuple[int, ...], on_ci: bool) -> str | None:
    """Why the environment of ``main``, which is there, is to be built again; ``None`` when it is kept."""
    told = _told_by(interpreter(main)) if _whole(interpreter(main)) else None
    if told is None:
        return "its Python is gone or does not start, or its build was cut"
    if told.version < wanted:
        return f"it is on Python {_dotted(told.version)}, and the harness needs {_dotted(wanted)} or newer"
    if not on_ci and not _is_own(told.base, main):
        return "it is on a Python that is not the harness's own"
    return None


def _remove(path: Path) -> None:
    """``path`` is no more there, a directory or a link."""
    if path.is_symlink():
        path.unlink()
    elif path.exists():
        shutil.rmtree(str(path))


def _recover(main: Path) -> None:
    """What a killed run left: the former environment takes its place again, for the one that was being built there is not
    whole, and the one that was being deleted goes."""
    venv, former, gone = main / VENV, main / FORMER, main / _GONE
    _remove(gone)
    if os.path.lexists(str(former)):
        if os.path.lexists(str(venv)):
            venv.rename(gone)
        former.rename(venv)
    _remove(gone)


@contextlib.contextmanager
def _set_aside(main: Path) -> Iterator[None]:
    """The place of the environment of ``main`` is free while the block builds another one there. The former one comes back
    when the block fails, and goes when it succeeds."""
    import processes  # noqa: PLC0415 - for these commands alone

    venv, former, gone = main / VENV, main / FORMER, main / _GONE
    there = os.path.lexists(str(venv))
    try:
        if there:
            venv.rename(former)
        yield
        if there:
            # By another name first: a run killed while it deletes it leaves no former environment that is not whole.
            former.rename(gone)
    except BaseException:
        # Ctrl-C is often pressed twice.
        with processes.unstoppable():
            if os.path.lexists(str(former)):
                _recover(main)
            elif not there:
                _remove(venv)
        raise
    _remove(gone)


def build(tree: Path, *, lint: bool = False, harness: Path | None = None) -> str | None:
    """The setup run in ``tree``, its steps said on stderr: ``None`` when the environment is ready, else the
    cause. ``lint``: with the tools of the harness's own checks. ``harness``: the directory of the harness that it is for,
    its minimum Python and its requirements; by default the one of ``tree``."""
    scripts = (tree / "SPHarness" if harness is None else harness) / "scripts"
    try:
        with _one_line():
            on_ci = os.environ.get("GITHUB_ACTIONS") == "true"
            refusal = too_old(scripts / VERSION_FILE.name) if on_ci else older_than_all()
            if refusal is not None:
                raise _Refused(refusal)
            wanted, main = minimum(scripts / VERSION_FILE.name), _main_checkout(tree)
            link = tree.resolve() != main.resolve() and _check_link(tree, main / VENV)
            with _one_at_a_time(main):
                _recover(main)
                # Before the environment is set aside: this process may run on it.
                base = sys.executable if on_ci else str(_own_python(main, wanted))
                there = os.path.lexists(str(main / VENV))
                why = _why_again(main, wanted, on_ci) if there else None
                if there and why is None:
                    _install(main, scripts, lint=lint)
                else:
                    if why is not None:
                        print(f"building the harness's environment again: {why}", file=sys.stderr)
                    # As a file: the Python of the environment may be gone.
                    lint = lint or os.path.lexists(str(main / VENV / "bin" / "ruff"))
                    with _set_aside(main):
                        _step("venv", _isolated(base, "-m", "venv", str(main / VENV)))
                        _install(main, scripts, lint=lint)
            if link:
                _link(tree, main / VENV)
    except _Refused as refused:
        return str(refused)
    return None


def _install(main: Path, scripts: Path, *, lint: bool) -> None:
    """The requirements of the harness whose scripts are in ``scripts``, in the environment of ``main``."""
    files = [scripts / "requirements.txt", *([scripts / "requirements-lint.txt"] if lint else [])]
    asked = [part for file in files for part in ("-r", str(file))]
    pip = ("-m", "pip", "install", "--disable-pip-version-check")
    _step("pip", _isolated(str(interpreter(main)), *pip, *asked))


def setup(tree: Path, *, lint: bool = False) -> int:
    """``--setup`` run in ``tree``: exit 0 when the environment is ready, else 1 and the ``error:`` line."""
    problem = build(tree, lint=lint)
    if problem is not None:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    print(f"the harness's environment is ready: {interpreter(tree)}")
    return 0


def link(tree: Path) -> int:
    """``--link`` run for ``tree``: exit 0 when nothing is left to link, else 1 and the ``error:`` line."""
    try:
        main_venv = _main_checkout(tree) / VENV
        if main_venv.is_dir() and not os.path.lexists(str(tree / VENV)):
            _link(tree, main_venv)
    except _Refused as refused:
        print(f"error: {refused}", file=sys.stderr)
        return 1
    return 0


def ensure(tree: str | Path = TREE) -> str | None:
    """Build the harness's environment of ``tree`` when it is missing (:func:`build`): ``None`` when it is ready,
    else the cause."""
    if os.access(str(interpreter(tree)), os.X_OK):
        return None
    print(f"Building the harness's environment: {SETUP}", file=sys.stderr)
    return build(Path(tree))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="harness_env.py", description="The harness's environment, .sph/venv.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--setup",
        action="store_true",
        help="Build or update the main checkout's .sph/venv from this tree's requirements, on a Python of the harness's own, "
        "downloaded into .sph/python when it is not there; link a worktree's to it.",
    )
    mode.add_argument(
        "--link",
        metavar="TREE",
        type=Path,
        help="Link TREE's .sph/venv to the main checkout's when that one exists and TREE has none; build nothing.",
    )
    parser.add_argument(
        "--lint",
        action="store_true",
        help="Also install ruff and mypy, which check the harness's own code (verify.py --harness-checks).",
    )
    args = parser.parse_args(argv)
    if args.link is None:
        return setup(TREE, lint=args.lint)
    if args.lint:
        parser.error("--lint goes with --setup")
    return link(args.link)


if __name__ == "__main__":
    sys.exit(main())
