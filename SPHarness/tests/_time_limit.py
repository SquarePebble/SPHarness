"""The limit of time of each test, its setup and its end included: a test that reaches it fails with its name, what it
started is stopped, and the run goes on with the others. The conftest of a directory of tests takes the hook from here."""

from __future__ import annotations

import os
import signal
import subprocess
from collections.abc import Iterator
from types import FrameType

import pytest

# In seconds.
LIMIT = 300
# The timer fires again until the test is over: its end may hang too, once its body was stopped.
AGAIN = 30

# The real ones: a test may have replaced them when the limit is reached.
_Popen, _kill, _getpid, _getpgrp = subprocess.Popen, os.kill, os.getpid, os.getpgrp
# Where pytest turns what a phase of a test raises into its result.
_PHASE = pytest.CallInfo.from_call.__func__.__code__


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol() -> Iterator[None]:
    former = signal.signal(signal.SIGALRM, _stop)
    signal.setitimer(signal.ITIMER_REAL, LIMIT, AGAIN)
    try:
        return (yield)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, former)


def _stop(_signum: int, frame: FrameType | None) -> None:
    """Between two phases, pytest itself is at work, and a failure raised there would end the run: the next signal does
    it."""
    while frame is not None and frame.f_code is not _PHASE:
        frame = frame.f_back
    if frame is None:
        return
    try:
        for pid in _started():
            try:
                _kill(pid, signal.SIGKILL)
            except ProcessLookupError, PermissionError:  # it has ended
                pass
    finally:
        pytest.fail(f"stopped after {LIMIT} s, the limit of a test")


def _started() -> list[int]:
    """The processes that descend from this one, each after its parent, then the others of their groups. This process's own
    group also holds pytest and its other workers: only the descendants are taken there."""
    with _Popen(["/bin/ps", "-A", "-o", "pid=,ppid=,pgid="], stdout=subprocess.PIPE) as ps:
        listed = [tuple(map(int, line.split())) for line in ps.stdout.read().splitlines()]
    found = [_getpid()]
    for parent in found:  # it grows on the way
        found += [pid for pid, ppid, _ in listed if ppid == parent and pid != ps.pid]
    groups = {pgid for pid, _, pgid in listed if pid in found} - {_getpgrp()}
    return found[1:] + [pid for pid, _, pgid in listed if pgid in groups and pid not in found]
