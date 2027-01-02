"""The tests of this repository's scripts run under the limit of time of the harness's (``conftest.py``)."""

from __future__ import annotations

import signal

from SPHarness.tests._time_limit import AGAIN, LIMIT


def test_the_limit_is_armed() -> None:
    left, again = signal.getitimer(signal.ITIMER_REAL)
    assert 0 < left <= LIMIT and again == AGAIN
