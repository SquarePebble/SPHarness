"""How a script of the pipeline starts a command: one function, for git first of all.

A command that starts others, a part of the gate, is started by
:func:`run_group`, which stops them all together.

Every Python script starts git through :func:`run`, or through a function
built on it: ``utils.run_git`` and ``utils.git_in``, or ``change_set.run``,
which gives an exit code where this one raises
(``SPHarness/docs/harness-files.md``, "Running git").

Standard library only, and no sibling import: ``project_settings.py``, which
``utils.py`` imports, starts git too. Written so that any ``python3`` parses
it: ``adopt.py`` asks git, for its refusal, on an interpreter that is too old
for the rest.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import threading
import time
from collections.abc import Iterator, Mapping
from pathlib import Path

_limit_s: float | None = None

# The signals that ask a run to stop.
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
# How long a group that was asked to stop has before it is killed, in seconds: more than ``docker rm --force`` takes.
# What a part gives its own processes is made from it, shorter (``tests_place.py``).
GRACE = 8.0
# The same for a run of ``verify.py``, which gives its own part :data:`GRACE`: longer, for it must not be killed first.
CALLER_GRACE = GRACE + 2
# What a group that is gone answers; macOS refuses one whose last processes are zombies. Named here, for the formatter
# writes a list of exceptions as an older Python cannot read it.
_GONE = (ProcessLookupError, PermissionError)


class Stopped(BaseException):
    """One of :data:`SIGNALS` asked the run to stop; ``code`` is the exit code that it calls for."""

    def __init__(self, signum: int) -> None:
        super().__init__(signal.Signals(signum).name)
        self.code = 128 + signum


@contextlib.contextmanager
def _handling(handler: signal._HANDLER) -> Iterator[None]:
    """``handler`` for :data:`SIGNALS` while the block runs; one that the caller ignores, as under ``nohup``, stays
    ignored."""
    before = {each: signal.getsignal(each) for each in SIGNALS}
    taken = [each for each in SIGNALS if before[each] is not signal.SIG_IGN]
    try:
        for each in taken:
            signal.signal(each, handler)
        yield
    finally:
        for each in taken:
            signal.signal(each, before[each])


@contextlib.contextmanager
def stoppable() -> Iterator[None]:
    """While the block runs, a signal raises :class:`Stopped` in it: what it holds is given back before the end, which
    the signals that follow do not cut."""

    def stop(signum: int, _frame: object) -> None:
        for each in SIGNALS:
            signal.signal(each, signal.SIG_IGN)
        raise Stopped(signum)

    with _handling(stop):
        yield


@contextlib.contextmanager
def unstoppable() -> Iterator[None]:
    """While the block runs, the signals are ignored: for what must be given back whole, once :class:`Stopped` was raised."""
    with _handling(signal.SIG_IGN):
        yield


def _group_ended(pid: int, within: float) -> bool:
    """Wait for the end of the group that ``pid`` led, for ``within`` seconds at most: whether it has ended."""
    end = time.monotonic() + within
    while True:
        try:
            os.killpg(pid, 0)
        except _GONE:
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.02)


def signal_group(pid: int, signum: int) -> None:
    """Send ``signum`` to the group that ``pid`` leads, if there is one left."""
    with contextlib.suppress(*_GONE):
        os.killpg(pid, signum)


def run_group(
    cmd: list[str],
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    stdin: int | None = None,
    stdout: int | None = None,
    stderr: int | None = None,
    grace: float | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run ``cmd`` as the leader of a group of its own, and return once it has ended, whatever its exit code.

    ``stdin`` is the caller's by default, its terminal included, as in :func:`run`.

    A signal of :data:`SIGNALS` that this process receives meanwhile is passed on to the whole group: a shell alone
    would leave what it started running. The group has ``grace`` seconds to end, by default :data:`GRACE`, then it is
    killed, and :class:`Stopped` is raised. A ``SIGKILL`` of this process cannot be passed on: the group then goes on
    to its end. To be called from the main thread, as every handler of signals is set. Raises ``OSError`` when ``cmd``
    cannot be started.
    """
    limit = GRACE if grace is None else grace
    received: list[int] = []
    process: subprocess.Popen[bytes] | None = None
    timer: threading.Timer | None = None

    def pass_on(signum: int, _frame: object) -> None:
        nonlocal timer
        received.append(signum)
        if process is None:
            return
        signal_group(process.pid, signum)
        if timer is None:
            timer = threading.Timer(limit, signal_group, (process.pid, signal.SIGKILL))
            timer.daemon = True
            timer.start()

    with _handling(pass_on):
        process = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdin=stdin, stdout=stdout, stderr=stderr, start_new_session=True
        )
        for signum in received[:1]:  # it came while the process started
            received.clear()
            pass_on(signum, None)
        code = process.wait()
        if received:
            # The leader may end before what it started.
            if not _group_ended(process.pid, limit):
                signal_group(process.pid, signal.SIGKILL)
            if timer is not None:
                timer.cancel()
            raise Stopped(received[0])
    return subprocess.CompletedProcess(cmd, code)


@contextlib.contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    """Each command that :func:`run` starts in the block, from any thread, is killed after ``seconds``, and raises
    ``subprocess.TimeoutExpired``: for a caller that nobody watches, which a network call that hangs would stop."""
    global _limit_s
    before, _limit_s = _limit_s, seconds
    try:
        yield
    finally:
        _limit_s = before


def run(
    cmd: list[str],
    *,
    check: bool = True,
    capture: bool = True,
    cwd: str | None = None,
    stdin: int | None = None,
    env: dict[str, str] | None = None,
    input: str | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command, returning the completed process, its output read as UTF-8, a byte that is not replaced.

    ``stdin`` is an **opt-in** passthrough to :func:`subprocess.run`.
    ``capture_output=True`` does not redirect stdin, so by default a child
    inherits the caller's TTY — which every existing caller relies on, and
    which ``stdin=None`` preserves exactly. Callers that launch children
    *concurrently* pass ``subprocess.DEVNULL`` so two of them cannot race
    for the same terminal on an auth prompt. ``input`` is the text that the
    child reads there instead.

    ``env`` is merged **over** ``os.environ`` — the given keys
    are added or overridden, everything else is inherited. ``None`` (the
    default) inherits the environment unchanged.

    After ``timeout`` seconds, the child is killed and
    ``subprocess.TimeoutExpired`` raised; in a :func:`time_limit`, the
    smaller of the two holds.
    """
    limits = [limit for limit in (timeout, _limit_s) if limit is not None]
    return subprocess.run(
        cmd,
        capture_output=capture,
        encoding="utf-8",
        errors="replace",
        check=check,
        cwd=cwd,
        stdin=stdin,
        env={**os.environ, **env} if env is not None else None,
        input=input,
        timeout=min(limits, default=None),
    )
