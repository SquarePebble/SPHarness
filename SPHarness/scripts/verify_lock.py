"""The turns of the heavy test runs of a machine: the lock that the heavy modes of ``verify.py`` take before their
tests.

The lock is the operating system's file lock (``flock``) on one file
per user account: ``$SPH_VERIFY_LOCK`` when set and not empty, else
``~/.cache/sph/verify.lock``, its directory made when missing. The kernel
frees it when its holder ends, killed included: no stale lock, nothing to
clean up.

**How many at once** is a number that each run gives, ``at_once``, 1 by
default. A run of 1 holds the file alone, as every harness did before there was
a number. A run of a higher one shares it, and holds one place among its
number, ``<file>.1`` to ``<file>.<n>``: so a run of 1 is never beside another,
and where two numbers above 1 meet, the higher holds. A run waits at a
door, ``<file>.next``, which it holds until its turn has come. The door keeps no
order among those that wait for it, so a run that waits to be alone also
holds a mark, ``<file>.alone``: those that share leave the door to it, and do
not pass it.

:func:`turn` takes its turn at once when it can. Else it prints one line that
names a holder and the file, then tries again at short intervals, or gives up
(:class:`GaveUp`) once it has waited ``limit`` seconds in all,
:data:`WAIT_LIMIT` by default; once taken, no limit applies. The holder writes
who it is, and sets ``SPH_VERIFY_LOCK_HELD`` to the file's path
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
    """The run waited for the lock as long as it may; the give-up line is printed."""


@dataclass(frozen=True)
class Turn:
    """A run's turn: ``warning``, the line printed when it goes on without the lock, else ``None``; ``files``, the lock
    that it holds, if it does."""

    warning: str | None = None
    files: _Files | None = None

    def alone(self) -> bool:
        """Whether no other run has a turn now. Without a lock of its own, a run cannot tell: False."""
        return self.files is not None and next(self.files.others(), None) is None


def lock_path() -> Path:
    """The machine's lock file: ``$SPH_VERIFY_LOCK`` when set and not empty, a leading ``~`` its user's home, else
    ``~/.cache/sph/verify.lock``."""
    raw = os.environ.get(LOCK_VARIABLE)
    return Path(raw).expanduser() if raw else Path.home() / ".cache" / "sph" / "verify.lock"


def _say(line: str) -> None:
    print(f"[verify] {line}", file=sys.stderr, flush=True)


def _lock(fd: int, how: int = fcntl.LOCK_EX) -> bool:
    """Take the lock of ``fd`` if it can be had now: True when taken, False when another holds it. OSError when it
    cannot be had at all."""
    try:
        fcntl.flock(fd, how | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _written(fd: int) -> str:
    """The line that a holder wrote in its file; :data:`UNKNOWN` when it cannot be read."""
    try:
        text = os.pread(fd, 4096, 0).decode("utf-8", errors="replace").strip()
    except OSError:
        return UNKNOWN
    return text.splitlines()[0] if text else UNKNOWN


def _write(fd: int, line: str) -> None:
    with contextlib.suppress(OSError):
        os.ftruncate(fd, 0)
        os.pwrite(fd, line.encode(), 0)


def _duration(seconds: float) -> str:
    return f"{seconds / 60:.0f} min" if seconds >= 60 else f"{seconds:.0f} s"


class _Files:
    """The files of the lock ``path``, opened for one run of ``at_once``, and what this run holds of them."""

    def __init__(self, path: Path, at_once: int) -> None:
        self.path = path
        self.shared = at_once > 1
        self.fds: list[int] = []
        try:
            self.main = self._open(path)
            self.door = self._open(path.with_name(f"{path.name}.next"))
            self.mark = self._open(path.with_name(f"{path.name}.alone"))
            places = range(1, at_once + 1) if self.shared else ()
            self.places = {place: self._open(place) for place in (path.with_name(f"{path.name}.{n}") for n in places)}
        except OSError:
            self.close()
            raise
        self.at_door = False
        # The files in which this run says who it is, and its place among those that share.
        self.mine: list[int] = []
        self.place: Path | None = None

    def _open(self, path: Path) -> int:
        self.fds.append(os.open(path, os.O_RDWR | os.O_CREAT, 0o644))
        return self.fds[-1]

    def close(self) -> None:
        """Free all that the run holds."""
        for fd in self.fds:
            os.close(fd)

    def take(self) -> bool:
        """Take the turn if it has come: the door first, then the lock, alone or with a place."""
        if not self.shared:
            _lock(self.mark, fcntl.LOCK_SH)  # several may wait to be alone; it is had at the next try at the latest
        self.at_door = self.at_door or self._reach_door()
        if not self.at_door or not self._enter():
            return False
        fcntl.flock(self.mark, fcntl.LOCK_UN)
        fcntl.flock(self.door, fcntl.LOCK_UN)
        return True

    def _reach_door(self) -> bool:
        """Take the door, which a run that shares leaves to one that waits to be alone."""
        if not _lock(self.door):
            return False
        if not self.shared:
            return True
        # Read once at the door: a run that marks itself later finds the door held, and comes next.
        free = _lock(self.mark)
        fcntl.flock(self.mark if free else self.door, fcntl.LOCK_UN)
        return free

    def _enter(self) -> bool:
        if not self.shared:
            if _lock(self.main):
                self.mine = [self.main]
                return True
            return False
        if _lock(self.main, fcntl.LOCK_SH):
            for place, fd in self.places.items():
                if _lock(fd):
                    # In the main file too, for an older harness, which reads that one alone.
                    self.mine, self.place = [fd, self.main], place
                    return True
            fcntl.flock(self.main, fcntl.LOCK_UN)
        return False

    def holder(self) -> str:
        """A run that is at work: the one that is alone, or one of those that share, whatever their number."""
        if _lock(self.main, fcntl.LOCK_SH):
            fcntl.flock(self.main, fcntl.LOCK_UN)
            return self._sharer() or _written(self.main)
        return _written(self.main)

    def others(self) -> Iterator[str]:
        """What each of the other runs that share the lock wrote in its place."""
        for place in sorted(self.path.parent.glob(f"{self.path.name}.[0-9]*")):
            if place == self.place:
                continue
            with contextlib.suppress(OSError), open(place, "rb") as file:
                if not _lock(file.fileno()):
                    yield _written(file.fileno())

    def _sharer(self) -> str | None:
        """What one of the other runs that share the lock wrote in its place; ``None`` when none is there."""
        return next((line for line in self.others() if line != UNKNOWN), None)

    def sign(self, line: str) -> None:
        for fd in self.mine:
            _write(fd, line)

    def erase(self, line: str) -> None:
        """This run, which signed ``line``, is no longer to be named: the main file, when it still names it, names
        another run that shares the lock, if there is one."""
        _write(self.mine[0], "")
        if self.shared and _written(self.main) == line.strip():
            other = self._sharer()
            _write(self.main, f"{other}\n" if other else "")


def _wait(files: _Files, path: Path, at_once: int, limit: float) -> None:
    """Wait for the turn, and take it; :class:`GaveUp` after ``limit`` seconds."""
    how_many = "one heavy run at a time" if at_once == 1 else f"{at_once} heavy runs at a time"
    _say(f"waiting for {files.holder()} to free the lock {path}: {how_many} on this machine")
    start = monotonic()
    while True:
        waited = monotonic() - start
        if waited >= limit:
            # The lock may have changed hands during the wait: the line blames no holder for all of it.
            _say(f"gave up waiting for the lock {path}: busy for {_duration(waited)}, now held by {files.holder()}")
            raise GaveUp
        sleep(min(INTERVAL, limit - waited))
        if files.take():
            return


def _unlocked(path: Path, why: str) -> Turn:
    warning = (
        f"[verify] warning: no lock {path} ({why}): this run does not take turns with the other "
        "heavy runs of the machine"
    )
    print(warning, file=sys.stderr, flush=True)
    return Turn(warning)


@contextlib.contextmanager
def turn(mode: str, tree: Path, at_once: int = 1, limit: float | None = None) -> Iterator[Turn]:
    """Hold one of the machine's turns while the block runs, among ``at_once``; ``mode`` and ``tree`` name this run to
    the others. ``limit``: how long it may wait, in seconds, :data:`WAIT_LIMIT` when ``None``."""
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
        files = _Files(path, at_once)
    except OSError as exc:
        yield _unlocked(path, exc.strerror or str(exc))
        return
    try:
        try:
            if not files.take():
                _wait(files, path, at_once, WAIT_LIMIT if limit is None else limit)
        except OSError as exc:
            yield _unlocked(path, exc.strerror or str(exc))
            return
        signature = f"pid {os.getpid()} (verify.py {mode} in {tree})\n"
        files.sign(signature)
        previous = os.environ.get(HELD_VARIABLE)
        os.environ[HELD_VARIABLE] = str(path)
        try:
            yield Turn(files=files)
        finally:
            if previous is None:
                os.environ.pop(HELD_VARIABLE, None)
            else:
                os.environ[HELD_VARIABLE] = previous
            files.erase(signature)
    finally:
        files.close()
