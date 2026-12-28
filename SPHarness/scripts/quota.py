"""The use of the Claude subscription, and the one rule that says when it needs sparing.

Two callers: ``run_reviewers.py``, which chooses the account of the
reviewers, and ``api_mode.py``, which proposes to run the phases on the
person's API credits, or comes back from them. One rule for both, so that
they never disagree.

**The rule** (:attr:`Measure.spares`): the subscription needs sparing when
the week's use is ahead of :data:`DAILY_PACE` percent a day, or spent, or
when the 5-hour window is at :data:`FIVE_HOUR_LIMIT` percent; and when it
refuses, its limit reached.

**The measure** (:func:`read`): Claude Code's own ``/usage``, which calls no
model; when it gives nothing, a tiny run on the subscription, whose events
hold the same figures.

Here too, for the credits: the one rule that says that they are refused
(:func:`refusal`), which a phase (``run_phase.py``) and a reviewer share, and
the marker of the credits that refused a reviewer (:class:`Marker`).
"""

from __future__ import annotations

import json
import sys
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from launchers import claude_cli  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

# The pace rule: the share of the week's quota that a day may use, and the use of the 5-hour window that leaves the
# rest to the sessions that talk to the user.
DAILY_PACE = 15
FIVE_HOUR_LIMIT = 80

USAGE_TIMEOUT_S = 30
PROBE_TIMEOUT_S = 60

REST = timedelta(hours=1)
WEEK = timedelta(days=7)
FIVE_HOURS = timedelta(hours=5)

# The errors of refused credits: the CLI retries them up to ten times; none passes by itself.
REFUSED_STATUS = frozenset({401, 402, 403})
LIMIT_STATUS = 429
# The words of the refusals that come as an ordinary bad request: the balance used up; the spend limit that the user
# set on their account or on a workspace ("your specified API usage limits", "specified workspace API usage limits").
REFUSED_WORDS = ("credit balance", "api usage limits")
# A run on the credits with no answer by then, in seconds from its start, is stopped as refused: a refused key can look
# so, or a secret store that waits for an approval.
FIRST_ANSWER_S = 120
NO_ANSWER = "no answer in 2 minutes"
# The week's quota, in percent, once it is spent: the subscription refuses, whatever the day.
SPENT = 100


def now() -> datetime:
    return datetime.now(UTC)


def refusal(status: int | None, text: str = "", *, ended: bool) -> str | None:
    """Why an error of the API, of ``status`` and ``text``, means that the credits are refused, or ``None``: any other
    error is a failure like the others. ``ended``: the run or the sub-agent is over; else the CLI is about to retry,
    and a retry gets past all but :data:`REFUSED_STATUS`. The text is given when it alone says it."""
    if status in REFUSED_STATUS:
        return str(status)
    if not ended:
        return None
    if any(words in text.lower() for words in REFUSED_WORDS):
        return text.strip() if status is None else f"{status}: {text.strip()}"
    return str(status) if status == LIMIT_STATUS else None


# --------------------------------------------------------------------------- #
# The marker of refused credits
# --------------------------------------------------------------------------- #


class Marker:
    """``sph-reviewer-credits.json``, in the git common directory, which the checkouts share; never committed."""

    def __init__(self, common: Path) -> None:
        self._path = common / "sph-reviewer-credits.json"
        self._lock = threading.Lock()
        self.retry_after: datetime | None = None  # what this call wrote last

    def resting_until(self) -> datetime | None:
        """When the credits may be tried again; ``None`` when they may now, or the marker cannot be read."""
        try:
            until = datetime.fromisoformat(json.loads(self._path.read_text(encoding="utf-8"))["retry_after"])
            return until if now() < until else None
        except OSError, ValueError, TypeError, KeyError, RecursionError:
            return None

    def refuse(self, reason: str) -> None:
        """Rest the credits; a write that fails is a warning, never the end of a run."""
        with self._lock:
            at = now()
            self.retry_after = at + REST
            marker = {"refused_at": at.isoformat(), "retry_after": self.retry_after.isoformat(), "reason": reason}
            try:
                utils.atomic_write(self._path, json.dumps(marker, indent=2) + "\n")
            except OSError as exc:
                print(f"warning: could not write {self._path} ({exc})", file=sys.stderr)


# --------------------------------------------------------------------------- #
# The measure and the pace rule
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Measure:
    """The use of the subscription: both windows in percent, the day of the quota's week, 1 to 7, and when the 5-hour
    window starts again, ``None`` when the source did not say."""

    five_hour: float
    week: float
    day: int
    five_hour_ends: datetime | None = None

    @classmethod
    def of(cls, reading: claude_cli.Reading) -> Measure:
        at = now()
        day = (at - (reading.seven_day.resets_at - WEEK)) // timedelta(days=1) + 1
        ends = reading.five_hour.resets_at
        five_hour = 0.0 if at >= ends else reading.five_hour.used
        return cls(five_hour, reading.seven_day.used, min(max(day, 1), 7), ends)

    @property
    def pace(self) -> int:
        return min(SPENT, DAILY_PACE * self.day)

    @property
    def week_spares(self) -> bool:
        """The week alone asks to spare the subscription."""
        return self.week >= SPENT or self.week > self.pace

    @property
    def spares(self) -> bool:
        """The subscription needs sparing."""
        return self.week_spares or self.five_hour >= FIVE_HOUR_LIMIT

    def __str__(self) -> str:
        side = f"{'above' if self.week > self.pace else 'within'} the pace line of {self.pace} %"
        return (
            f"this week's use is {self.week:g} % on day {self.day} of 7, "
            f"{f'all of its quota, {side}' if self.week >= SPENT else side}, and "
            f"the 5-hour window is at {self.five_hour:g} % (limit {FIVE_HOUR_LIMIT} %)"
        )


@dataclass(frozen=True)
class Use:
    """What a reading of the subscription gave: its ``measure``, ``None`` when it could not be read; ``refused``, its
    limit reached."""

    measure: Measure | None = None
    refused: bool = False

    @property
    def spares(self) -> bool | None:
        """Whether the subscription needs sparing; ``None`` when nothing says it."""
        if self.refused:
            return True
        return None if self.measure is None else self.measure.spares


def read() -> Use:
    """The use of the subscription, by ``/usage``, else by the probe run."""
    text = claude_cli.quota_output(claude_cli.usage_argv(), USAGE_TIMEOUT_S)
    found = claude_cli.read_usage(text)
    if found is not None:
        five_hour, week, day = found
        elapsed = claude_cli.session_elapsed(text)
        return Use(Measure(five_hour, week, day, None if elapsed is None else now() + FIVE_HOURS - elapsed))
    measure: Measure | None = None
    for line in claude_cli.quota_output(claude_cli.probe_argv(), PROBE_TIMEOUT_S).splitlines():
        event = claude_cli.read_event(line)
        if event.reading is not None:
            measure = Measure.of(event.reading)
        if event.limit_reached or (event.result is not None and event.result.api_error_status == LIMIT_STATUS):
            return Use(measure, refused=True)
    return Use(measure)
