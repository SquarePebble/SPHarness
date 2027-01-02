"""The limit of time of each test, its setup and its end included: a test that reaches it fails with its name, what it
started is stopped, and the run goes on with the others. The conftest of a directory of tests takes the hook from here."""

from __future__ import annotations

import functools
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
_Popen, _kill, _getpid, _getpgrp, _write = subprocess.Popen, os.kill, os.getpid, os.getpgrp, os.write
# Where pytest turns what a phase of a test raises into its result.
_PHASE = pytest.CallInfo.from_call.__func__.__code__
_NAMED = pytest.StashKey[bool]()


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_protocol(item: pytest.Item) -> Iterator[None]:
    former = signal.signal(signal.SIGALRM, functools.partial(_stop, item))
    signal.setitimer(signal.ITIMER_REAL, LIMIT, AGAIN)
    try:
        return (yield)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, former)


def _stop(item: pytest.Item, _signum: int, frame: FrameType | None) -> None:
    """Between two phases, pytest itself is at work, and a failure raised there would end the run: the next signal does
    it."""
    while frame is not None and frame.f_code is not _PHASE:
        frame = frame.f_back
    if frame is None:
        return
    message = f"stopped after {LIMIT} s, the limit of a test"
    try:
        _name(item, message)
        for pid in _started():
            try:
                _kill(pid, signal.SIGKILL)
            except ProcessLookupError, PermissionError:  # it has ended
                pass
    finally:
        pytest.fail(message)


def _name(item: pytest.Item, message: str) -> None:
    """Write the name of the test at once, and once, on the error output of the run, which a worker shares: several hangs
    may last longer than the run may, in Docker, and pytest then never comes to its summary."""
    if item.stash.get(_NAMED, False):
        return
    item.stash[_NAMED] = True
    with item.config.pluginmanager.getplugin("capturemanager").global_and_fixture_disabled():
        _write(2, f"\n{item.nodeid}: {message}\n".encode())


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
