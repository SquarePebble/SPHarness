"""How a script of the pipeline starts a command: one function, for git first of all.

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
import subprocess
from collections.abc import Iterator

_limit_s: float | None = None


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
