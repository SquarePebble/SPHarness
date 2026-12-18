"""One heavy test run at a time on a machine: the lock that the heavy modes of ``verify.py`` take before their tests.

The lock is the operating system's exclusive file lock (``flock``) on one file
per user account: ``$SPH_VERIFY_LOCK`` when set and not empty, else
``~/.cache/sph/verify.lock``, its directory made when missing. The kernel
frees it when its holder ends, killed included: no stale lock, nothing to
clean up.

:func:`turn` takes it at once when it is free. Else it prints one line that
names the holder and the file, then tries again at short intervals until the
lock is free, or gives up (:class:`GaveUp`) once it has waited
:data:`WAIT_LIMIT` seconds; once taken, no limit applies. The holder writes
into the file who it is, and sets ``SPH_VERIFY_LOCK_HELD`` to the file's path
for its children: a run whose variable names its own lock file is the child
of a holder, and takes no lock nor waits — it would wait for its own parent.
A file that cannot be opened or locked, or a relative path, does not stop the
run: a warning line, and the run goes on without the lock.

Standard library only: ``verify.py`` runs on a bare interpreter in CI.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep

LOCK_VARIABLE = "SPH_VERIFY_LOCK"
HELD_VARIABLE = "SPH_VERIFY_LOCK_HELD"
# How long a run waits for the lock before it gives up, and how often it tries again, in seconds. The wait stays
# under the time limit that the agents give their pre-commit run, so that the run says why it stopped.
WAIT_LIMIT = 45 * 60.0
INTERVAL = 1.0
UNKNOWN = "an unknown run"


class GaveUp(Exception):
    """The run waited :data:`WAIT_LIMIT` for the lock; the give-up line is printed."""


@dataclass(frozen=True)
class Turn:
    """A run's turn: ``warning``, the line printed when it goes on without the lock, else ``None``."""

    warning: str | None = None


def lock_path() -> Path:
    """The machine's lock file: ``$SPH_VERIFY_LOCK`` when set and not empty, a leading ``~`` its user's home, else
    ``~/.cache/sph/verify.lock``."""
    raw = os.environ.get(LOCK_VARIABLE)
    return Path(raw).expanduser() if raw else Path.home() / ".cache" / "sph" / "verify.lock"


def _say(line: str) -> None:
    print(f"[verify] {line}", file=sys.stderr, flush=True)


def _holder(fd: int) -> str:
    """Who holds the lock, as its holder wrote it in the file; :data:`UNKNOWN` when it cannot be read."""
    try:
        text = os.pread(fd, 4096, 0).decode("utf-8", errors="replace").strip()
    except OSError:
        return UNKNOWN
    return text.splitlines()[0] if text else UNKNOWN


def _lock(fd: int) -> bool:
    """Take the lock if it is free: True when taken, False when another holds it. OSError when it cannot be had."""
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _duration(seconds: float) -> str:
    return f"{seconds / 60:.0f} min" if seconds >= 60 else f"{seconds:.0f} s"


def _wait(fd: int, path: Path) -> None:
    """Wait until the lock held by another is free, and take it; :class:`GaveUp` after :data:`WAIT_LIMIT`."""
    _say(f"waiting for {_holder(fd)} to free the lock {path}: one heavy run at a time on this machine")
    start = monotonic()
    while True:
        waited = monotonic() - start
        if waited >= WAIT_LIMIT:
            # The lock may have changed hands during the wait: the line blames no holder for all of it.
            _say(f"gave up waiting for the lock {path}: busy for {_duration(waited)}, now held by {_holder(fd)}")
            raise GaveUp
        sleep(min(INTERVAL, WAIT_LIMIT - waited))
        if _lock(fd):
            return


def _unlocked(path: Path, why: str) -> Turn:
    warning = (
        f"[verify] warning: no lock {path} ({why}): this run does not take turns with the other "
        "heavy runs of the machine"
    )
    print(warning, file=sys.stderr, flush=True)
    return Turn(warning)


@contextlib.contextmanager
def turn(mode: str, tree: Path) -> Iterator[Turn]:
    """Hold the machine's lock while the block runs, ``mode`` and ``tree`` naming this run to the others."""
    path = lock_path()
    if os.environ.get(HELD_VARIABLE) == str(path):
        yield Turn()
        return
    if not path.is_absolute():
        # It would count from each run's working directory: the runs of two worktrees would never take turns.
        yield _unlocked(path, "not an absolute path")
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        yield _unlocked(path, exc.strerror or str(exc))
        return
    try:
        try:
            if not _lock(fd):
                _wait(fd, path)
        except OSError as exc:
            yield _unlocked(path, exc.strerror or str(exc))
            return
        with contextlib.suppress(OSError):
            os.ftruncate(fd, 0)
            os.pwrite(fd, f"pid {os.getpid()} (verify.py {mode} in {tree})\n".encode(), 0)
        previous = os.environ.get(HELD_VARIABLE)
        os.environ[HELD_VARIABLE] = str(path)
        try:
            yield Turn()
        finally:
            if previous is None:
                os.environ.pop(HELD_VARIABLE, None)
            else:
                os.environ[HELD_VARIABLE] = previous
            with contextlib.suppress(OSError):
                os.ftruncate(fd, 0)
    finally:
        os.close(fd)
