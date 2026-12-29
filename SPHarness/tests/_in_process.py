"""The programs that the code under test starts, played in the process of the tests: starting one costs more than all
that most tests do.

:class:`Machine`, the fixture ``machine`` of the conftest, takes the place of ``subprocess.Popen``, by which
``subprocess.run`` starts what it runs, of ``os.kill`` and of ``os.killpg`` for the test:

- ``claude`` is the fake of ``PATH``, its own steps (``SPHarness/tests/_fake_claude.py``) done here, on
  :class:`Clock`, which no test waits for. A ``claude`` of the test's own, or none, is started for real; so is the fake
  once :attr:`Machine.real` is set, for a test whose subject is a process: its group, its signals, its output as it
  comes;
- ``ps`` answers for a process so played;
- any other program is started, git first of all: nothing here answers in its place.
"""

from __future__ import annotations

import itertools
import os
import shutil
import signal
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from SPHarness.tests import _fake_claude

_Popen, _kill, _killpg = subprocess.Popen, os.kill, os.killpg


class Clock:
    """What stands for ``time`` in the code under test: a pause takes no time, and what was planned meanwhile is done at
    its moment."""

    def __init__(self) -> None:
        self._now = 0.0
        self._began = datetime.now(UTC).replace(microsecond=0)
        self._plan: list[tuple[float, int, Callable[[], object]]] = []
        self._order = itertools.count()

    def monotonic(self) -> float:
        return self._now

    def date(self) -> datetime:
        """The date and the hour, which pass as :meth:`monotonic` does."""
        return self._began + timedelta(seconds=self._now)

    def sleep(self, seconds: float) -> None:
        end = self._now + seconds
        while self._plan and self._plan[0][0] <= end:
            at, _, act = self._plan.pop(0)
            self._now = max(self._now, at)
            act()
        self._now = max(self._now, end)
        assert self._now < 24 * 3600, "what the test waits for never comes"

    def after(self, seconds: float, act: Callable[[], object]) -> None:
        """``act`` is done ``seconds`` from now, by the pause that reaches that moment."""
        self._plan.append((self._now + seconds, next(self._order), act))
        self._plan.sort(key=lambda planned: planned[:2])


class Played:
    """A process that is none: what the code under test uses of ``subprocess.Popen``. It is as far as the clock is each
    time it is looked at."""

    returncode: int | None

    def __init__(self, machine: Machine, argv: list[str], steps: Any, **given: Any) -> None:
        self.args, self.pid, self.returncode = argv, next(machine.pids), None
        self.stdout: tuple[str, ...] = ()  # for a thread that reads it: :meth:`line` gives what is printed
        self._clock, self._due = machine.clock, machine.clock.monotonic()
        self.started = machine.clock.date().strftime("%a %b %d %H:%M:%S %Y")
        self._text = bool(given.get("text") or given.get("encoding") or given.get("universal_newlines"))
        self._given, self._cwd = given.get("stdin"), str(given.get("cwd") or os.getcwd())
        self._env = dict(os.environ if given.get("env") is None else given["env"])
        self._to = {name: given.get(name) for name in ("stdout", "stderr")}
        if self._to["stderr"] == subprocess.STDOUT:
            self._to["stderr"] = self._to["stdout"]
        self._files = {name: os.dup(to.fileno()) for name, to in self._to.items() if hasattr(to, "fileno")}
        self._printed: dict[str, list[str]] = {"stdout": [], "stderr": []}
        self._read = 0
        # Read now: the one who starts it closes the file.
        given_text = self._given.read() if hasattr(self._given, "read") else ""
        text = given_text.decode("utf-8") if isinstance(given_text, bytes) else given_text
        group = self.pid if given.get("start_new_session") else os.getsid(0)
        self._steps = steps(_fake_claude.Process(argv[1:], self._cwd, self._env, self.pid, group, lambda: text))
        self._go_on()

    def __enter__(self) -> Played:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.wait()

    def _go_on(self) -> None:
        """Do the steps whose moment has come."""
        while self.returncode is None and self._due <= self._clock.monotonic():
            try:
                kind, what = next(self._steps)
            except StopIteration as end:
                self._over(int(end.value))
                return
            if kind == "sleep":
                self._due += float(what)
                continue
            name = "stdout" if kind == "out" else "stderr"
            if name in self._files:
                os.write(self._files[name], f"{what}\n".encode())
            elif self._to[name] == subprocess.PIPE:
                self._printed[name].append(f"{what}\n")

    def _over(self, code: int) -> None:
        self.returncode = code
        for file in self._files.values():
            os.close(file)
        self._files.clear()

    def poll(self) -> int | None:
        self._go_on()
        return self.returncode

    def _pause(self, deadline: float | None) -> bool:
        """Until its next step, or the ``deadline``: whether that one came first."""
        now = self._clock.monotonic()
        if deadline is not None and self._due > deadline:
            self._clock.sleep(deadline - now)
            return True
        self._clock.sleep(self._due - now)
        return False

    def wait(self, timeout: float | None = None) -> int:
        deadline = None if timeout is None else self._clock.monotonic() + timeout
        while self.poll() is None:
            if self._pause(deadline):
                raise subprocess.TimeoutExpired(
                    self.args, timeout or 0, output="".join(self._printed["stdout"]).encode()
                )
        assert self.returncode is not None
        return self.returncode

    def line(self, timeout: float) -> str | None:
        """The next line of its output, ``None`` at the end, ``""`` when none comes in ``timeout`` seconds."""
        deadline = self._clock.monotonic() + timeout
        while True:
            self._go_on()
            lines = self._printed["stdout"]
            if self._read < len(lines):
                self._read += 1
                return lines[self._read - 1]
            if self.returncode is not None:
                return None
            if self._pause(deadline):
                return ""

    def communicate(self, input: object = None, timeout: float | None = None) -> tuple[Any, Any]:
        assert input is None, "a program that is played reads a file"
        self.wait(timeout)
        said = ("".join(self._printed[name]) if self._to[name] == subprocess.PIPE else None for name in self._to)
        out, err = (text if text is None or self._text else text.encode() for text in said)
        return out, err

    def kill(self) -> None:
        self.end(signal.SIGKILL)

    def end(self, number: int) -> None:
        """A signal ends it."""
        self._go_on()
        if self.returncode is None:
            self._over(-number)


class Machine:
    """The programs of a test, and its :attr:`clock`."""

    # More than any system gives: no real process has it.
    pids = itertools.count(2**30)

    def __init__(self, fake: Path) -> None:
        self._fake = str(fake)
        self.clock, self.real = Clock(), False
        self._played: dict[int, Played] = {}

    def popen(self, argv: Any, *args: Any, **given: Any) -> Any:
        """``subprocess.Popen``."""
        steps = self._steps(argv, given) if isinstance(argv, list) and not args else None
        if steps is None:
            return _Popen(argv, *args, **given)
        return self._add(Played(self, argv, steps, **given))

    def idle(self) -> Played:
        """A process that works until it is stopped."""
        return self._add(Played(self, ["idle"], lambda _me: iter([("sleep", 10**9)])))

    def _add(self, process: Played) -> Played:
        self._played[process.pid] = process
        return process

    def close(self) -> None:
        """Nothing played outlives the test."""
        for process in self._played.values():
            process.kill()

    def _steps(self, argv: list[str], given: dict[str, Any]) -> Any:
        if argv[:1] == ["claude"] and not self.real:
            path = (given.get("env") or os.environ).get("PATH")
            return _fake_claude.steps if shutil.which("claude", path=path) == self._fake else None
        if argv[:1] == ["ps"] and (process := self._played.get(int(argv[-1]))) is not None:
            return lambda _me: _ps(process)
        return None

    def kill(self, pid: int, number: int) -> None:
        """``os.kill``."""
        process = self._played.get(pid)
        if process is None:
            _kill(pid, number)
        elif process.poll() is not None:
            raise ProcessLookupError(pid)
        elif number:
            process.end(number)

    def killpg(self, pid: int, number: int) -> None:
        """``os.killpg``: a process that is played starts no other."""
        if pid in self._played:
            self.kill(pid, number)
        else:
            _killpg(pid, number)


def _ps(process: Played) -> _fake_claude.Steps:
    if process.poll() is not None:
        return 1
    yield "out", f"S {process.started}"
    return 0
