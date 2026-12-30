#!/usr/bin/env python3
"""The harness's environment: its interpreter, found by one rule, and the command that builds it.

Usage::

    python3 SPHarness/scripts/harness_env.py --setup [--lint]
    python3 SPHarness/scripts/harness_env.py --link <tree>

The rule: the harness's interpreter of a tree — a worktree or the main
checkout — is ``<tree>/.sph/venv/bin/python`` (:func:`interpreter`). One
environment per repository: the main checkout's ``.sph/venv`` is a directory,
and a worktree's is a link to it. Callers get the interpreter, or the
missing-environment message, from here (:func:`python`,
:func:`missing_message`); no other file builds the path, but the hooks of
``.claude/settings.json``, which cannot import this module.

``--setup`` builds the main checkout's ``.sph/venv`` with the running
interpreter when it has no interpreter yet (``<python> -m venv``, with
``--clear`` over a ``.sph/venv`` whose interpreter is gone or cannot be
started, or that has no ``pip``: its build was cut), then
installs the requirements file of the tree it runs in
(``SPHarness/scripts/requirements.txt``) into it; run in a worktree, it then links
the worktree's ``.sph/venv`` to it. Rerun, it updates. ``--lint`` also
installs ``SPHarness/scripts/requirements-lint.txt``, the tools of
``verify.py --harness-checks``; without it, nothing is removed.

``--link <tree>``, which ``worktree-setup.sh`` runs for a new worktree, makes that
link in ``tree`` when the main checkout has an environment and ``tree`` holds no
``.sph/venv``, and nothing else: it builds nothing, and needs no package. Exit 0
then, whether there was a link to make or not; exit 1, with one ``error:`` line on stderr, when the
main checkout cannot be found or the link cannot be made.

The harness may be alone: its repository checked out as ``SPHarness`` in a
directory that no repository holds, as its own CI does. The environment is
then that directory's.

``--setup`` exits 0 when the environment is ready; 1, with one ``error:`` line on
stderr, when the running interpreter is older than
``SPHarness/scripts/.python-version``, when the main checkout cannot be found,
when the worktree holds a ``.sph/venv`` that is not that link, or when
``venv`` or ``pip`` fails.

:func:`reach` is the re-run of the scripts that need a third-party package:
it puts them on their tree's harness interpreter before they do anything
else, once: a script that still lacks its package there gets the
missing-environment message. :func:`reach_minimum` is it for a script that an
older interpreter may start; :func:`require` is it for a script that says the
missing environment and exits 2, and :func:`explain` names the missing
environment in a caller's own warning. :func:`ensure` builds a missing
environment for a caller (``setup_task.py``) whose stdout is its JSON.

Standard library only, and written so that any ``python3`` parses it: an
older interpreter reaches the version check and prints its refusal.
"""

from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import sys
from pathlib import Path

HARNESS_DIR = Path(__file__).resolve().parent
TREE = HARNESS_DIR.parents[1]
VERSION_FILE = HARNESS_DIR / ".python-version"
VENV = Path(".sph") / "venv"
REQUIREMENTS = Path("SPHarness") / "scripts" / "requirements.txt"
LINT_REQUIREMENTS = REQUIREMENTS.with_name("requirements-lint.txt")
SETUP = "python3 SPHarness/scripts/harness_env.py --setup"
SETUP_LINT = f"{SETUP} --lint"
# The packages that the harness's scripts import, by the name of the import.
PACKAGES = ("jinja2", "yaml")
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


def python(tree: str | Path) -> str:
    """The harness's interpreter of ``tree``; raises :class:`Missing` when it is not an executable file."""
    path = interpreter(tree)
    if not os.access(str(path), os.X_OK):
        raise Missing(missing_message(tree))
    return str(path)


def _running_on(tree: str | Path) -> bool:
    """True when this process runs on the environment of ``tree`` (through a worktree's link too)."""
    return Path(sys.prefix).resolve() == (Path(tree) / VENV).resolve()


def running(main: str | Path) -> str:
    """The running interpreter, by its path in the main checkout ``main`` when it is on the environment there: the path
    by which it was started may be a worktree's link, which goes with the worktree."""
    return str(interpreter(main)) if _running_on(main) else sys.executable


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
        sys.stdout.flush()
        sys.stderr.flush()
        os.environ[_RERUN] = "1"
        os.execv(str(path), [str(path), *sys.argv])
    return missing_message(tree)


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


def minimum(version_file: Path = VERSION_FILE) -> tuple[int, ...]:
    """A harness's minimum Python, ``(major, minor)``, from its ``scripts/.python-version``: this one's by default."""
    return tuple(int(part) for part in version_file.read_text(encoding="utf-8").strip().split("."))


def _running() -> tuple[int, ...]:
    return tuple(sys.version_info[:2])


def _dotted(version: tuple[int, ...]) -> str:
    return ".".join(str(part) for part in version)


def too_old(version_file: Path = VERSION_FILE) -> str | None:
    """Why the running interpreter cannot run the harness of ``version_file``; ``None`` when it can."""
    wanted, running = minimum(version_file), _running()
    if running >= wanted:
        return None
    return f"the harness needs Python {_dotted(wanted)} or newer: {sys.executable} is Python {_dotted(running)}"


def built_too_old(tree: str | Path, version_file: Path) -> str | None:
    """Why the harness's interpreter of ``tree`` cannot run the harness of ``version_file``, and how to build it again;
    ``None`` when it can, or when there is none. ``--setup`` keeps an interpreter that is there, whatever its version.
    Raises ``OSError`` or ``ValueError`` when it does not tell its version."""
    path = interpreter(tree)
    if not os.access(str(path), os.X_OK):
        return None
    shown = subprocess.run(
        [str(path), "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
    ).stdout.strip()
    wanted, there = minimum(version_file), tuple(int(part) for part in shown.split("."))
    if there >= wanted:
        return None
    return (
        f"the harness needs Python {_dotted(wanted)} or newer, and its environment was built with Python "
        f"{_dotted(there)}: remove {Path(tree) / VENV}, then run there: {SETUP}"
    )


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


def _step(name: str, cmd: list[str]) -> None:
    """Run ``cmd``, its output on stderr (stdout stays the caller's); refused when it fails."""
    try:
        rc = subprocess.run(cmd, stdout=_STDERR_FD, check=False).returncode
    except OSError as exc:
        raise _Refused(f"{name} could not start: {exc}") from None
    if rc != 0:
        raise _Refused(f"{name} failed (exit {rc}): {' '.join(cmd)}")


def _whole(python: Path) -> bool:
    """Whether the environment of ``python`` was built to its end: it has its interpreter first, then its ``pip``. One
    that cannot be started, made for another machine say, is to be built again too."""
    if not os.access(str(python), os.X_OK):
        return False
    command = [str(python), "-m", "pip", "--version"]
    try:
        shown = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except OSError:
        return False
    return shown.returncode == 0


def build(tree: Path, *, lint: bool = False) -> str | None:
    """The setup run in ``tree``, its steps said on stderr: ``None`` when the environment is ready, else the
    cause. ``lint``: with the tools of the harness's own checks."""
    try:
        refusal = too_old()
        if refusal is not None:
            raise _Refused(refusal)
        main = _main_checkout(tree)
        main_venv = main / VENV
        in_worktree = tree.resolve() != main.resolve()
        link = in_worktree and _check_link(tree, main_venv)
        if not _whole(interpreter(main)):
            main_venv.parent.mkdir(parents=True, exist_ok=True)
            # A .sph/venv whose base Python is gone keeps its dangling links unless cleared; one that was cut in the
            # middle has no pip.
            clear = ["--clear"] if os.path.lexists(str(main_venv)) else []
            _step("venv", [sys.executable, "-m", "venv", *clear, str(main_venv)])
        _step(
            "pip",
            [
                str(interpreter(main)),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                str(tree / REQUIREMENTS),
                *(["-r", str(tree / LINT_REQUIREMENTS)] if lint else []),
            ],
        )
        if link:
            _link(tree, main_venv)
    except _Refused as refused:
        return str(refused)
    return None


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
        help="Build or update the main checkout's .sph/venv from this tree's requirements; link a worktree's to it.",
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
