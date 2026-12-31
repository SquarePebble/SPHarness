"""``verify_lock.py``: one heavy test run at a time on a machine.

The lock of each test is its own file (the autouse fixture of
``SPHarness/tests/conftest.py``); the other run that holds it is a process of
the test, :class:`~SPHarness.tests.conftest.LockHolder`.
"""

from __future__ import annotations

import errno
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests.conftest import LOCK_INTERVAL, LockHolder

# The lock is the system's own: macOS has another one than Linux.
pytestmark = pytest.mark.on_machine

HELD = "SPH_VERIFY_LOCK_HELD"
# A run that waits for the lock, in a process of its own; it says when it started.
WAITER = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import verify_lock
verify_lock.INTERVAL = float(sys.argv[2])
with verify_lock.turn("--commit", Path("/a/tree")):
    print("started", flush=True)
"""


@pytest.fixture
def vl() -> Any:
    import verify_lock  # type: ignore[import-not-found]

    return verify_lock


def _no_wait(seconds: float) -> None:
    pytest.fail("the run waited for the lock")


def test_the_tests_use_a_lock_of_their_own(vl: Any, tmp_path: Path) -> None:
    assert vl.lock_path().is_relative_to(tmp_path)
    assert HELD not in os.environ


def test_a_test_that_undoes_its_patches_has_the_lock_of_the_run(
    vl: Any, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``undo()`` also removes the patches of the shared fixtures: what is left is never the machine's lock."""
    monkeypatch.undo()
    assert vl.lock_path().is_relative_to(tmp_path_factory.getbasetemp())
    assert HELD not in os.environ


def test_the_lock_file_names_its_holder(vl: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """In the user's cache unless the variable names another file; its directory made; the holder's line while held,
    and the variable for its children, gone with the turn."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SPH_VERIFY_LOCK", "")
    path = tmp_path / "home" / ".cache" / "sph" / "verify.lock"
    assert vl.lock_path() == path
    with vl.turn("--full", Path("/the tree")) as turn:
        assert path.read_text(encoding="utf-8") == f"pid {os.getpid()} (verify.py --full in /the tree)\n"
        assert os.environ[HELD] == str(path)
    assert turn.warning is None
    assert HELD not in os.environ


def test_a_tilde_is_the_home_and_a_relative_lock_file_is_refused(
    vl: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """A relative path would count from each run's working directory: every worktree would lock its own file, and the
    runs would never take turns. So it is no lock, with the warning."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("SPH_VERIFY_LOCK", "~/locks/verify.lock")
    assert vl.lock_path() == tmp_path / "home" / "locks" / "verify.lock"

    monkeypatch.setenv("SPH_VERIFY_LOCK", "verify.lock")
    with vl.turn("--full", Path("/t")) as turn:
        assert HELD not in os.environ
    assert turn.warning.startswith("[verify] warning: no lock verify.lock (not an absolute path)")
    assert capfd.readouterr().err == f"{turn.warning}\n"
    assert not Path("verify.lock").exists()


def test_a_killed_holder_frees_the_lock(lock_holder: Callable[..., LockHolder]) -> None:
    holder = lock_holder("--harness-tests", "/the holder's tree")
    waiter = subprocess.Popen(
        [sys.executable, "-c", WAITER, str(HARNESS_SCRIPTS), str(LOCK_INTERVAL)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert waiter.stderr is not None
    line = waiter.stderr.readline()
    assert line.startswith(f"[verify] waiting for pid {holder.pid} (verify.py --harness-tests in /the holder's tree) ")
    holder.kill()
    out, _ = waiter.communicate(timeout=60)
    assert (waiter.returncode, out) == (0, "started\n")


def test_as_many_at_once_as_the_number(lock_holder: Callable[..., LockHolder]) -> None:
    """With 2, two runs are at work and the third waits for one of them, which its line names."""
    first, second = lock_holder("--commit", "/one", 2), lock_holder("--commit", "/two", 2)
    third = lock_holder("--commit", "/three", 2, waits=True)
    assert third.waiting.startswith(f"[verify] waiting for pid {first.pid} (verify.py --commit in /one) ")
    assert third.waiting.endswith(": 2 heavy runs at a time on this machine\n")
    assert third.still_waits()
    second.release()
    third.has_its_turn()


def test_a_run_alone_that_finds_the_door_held_comes_next(lock_holder: Callable[..., LockHolder]) -> None:
    """One that shares, and came before, holds the door: once it has its turn, those that come later do not pass."""
    first, second = lock_holder("--commit", "/one", 2), lock_holder("--commit", "/two", 2)
    before = lock_holder("--commit", "/three", 2, waits=True)
    alone = lock_holder("--full", "/alone", waits=True)
    after = [lock_holder("--commit", f"/after-{number}", 2, waits=True) for number in range(3)]
    first.release()
    before.has_its_turn()
    second.release()  # there is a place for one of those that came later
    for each in after:
        assert each.still_waits()
    before.release()
    alone.has_its_turn()
    alone.release()
    after[0].kill()
    after[1].kill()
    after[2].has_its_turn()


def test_the_main_file_names_a_run_that_still_works(vl: Any, lock_holder: Callable[..., LockHolder]) -> None:
    """An older harness reads this file alone: the run that ends first gives it the name of the one that goes on."""
    first, second = lock_holder("--commit", "/one", 2), lock_holder("--commit", "/two", 2)
    assert vl.lock_path().read_text(encoding="utf-8").startswith(f"pid {second.pid} ")
    second.release()
    assert vl.lock_path().read_text(encoding="utf-8") == f"pid {first.pid} (verify.py --commit in /one)\n"
    third = lock_holder("--commit", "/three", 2)
    first.release()
    assert vl.lock_path().read_text(encoding="utf-8").startswith(f"pid {third.pid} ")
    third.release()
    assert vl.lock_path().read_text(encoding="utf-8") == ""


@pytest.mark.parametrize("older", [False, True], ids=["this harness", "an older one"])
def test_a_run_alone_has_its_turn(vl: Any, lock_holder: Callable[..., LockHolder], older: bool) -> None:
    """A run of 1 is beside no other one, and those that share do not pass it while it waits. An older harness holds
    ``verify.lock`` alone and knows no other file: it is alone too."""
    if older:
        with open(vl.lock_path(), "w", encoding="utf-8") as file:
            vl.fcntl.flock(file, vl.fcntl.LOCK_EX)
            later = lock_holder("--commit", "/two", 2, waits=True)
            assert later.still_waits()
        later.has_its_turn()
        with open(vl.lock_path(), "a", encoding="utf-8") as file, pytest.raises(BlockingIOError):
            vl.fcntl.flock(file, vl.fcntl.LOCK_EX | vl.fcntl.LOCK_NB)
        return
    first = lock_holder("--commit", "/one", 2)
    alone = lock_holder("--full", "/alone", waits=True)
    assert alone.waiting.startswith(f"[verify] waiting for pid {first.pid} ")
    later = lock_holder("--commit", "/two", 2, waits=True)  # there is a place for it
    first.release()
    alone.has_its_turn()
    assert later.still_waits()
    alone.release()
    later.has_its_turn()


def test_a_child_of_the_holder_does_not_wait(
    vl: Any,
    lock_holder: Callable[..., LockHolder],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Its variable names its own lock file: no lock, no line. When it names another, the run waits as any other."""
    holder = lock_holder()
    monkeypatch.setenv(HELD, str(vl.lock_path()))
    monkeypatch.setattr(vl, "sleep", _no_wait)
    with vl.turn("--commit", Path("/t")) as turn:
        assert os.environ[HELD] == str(vl.lock_path())
    assert turn.warning is None
    assert capfd.readouterr().err == ""

    monkeypatch.setenv(HELD, str(tmp_path / "another.lock"))
    monkeypatch.setattr(vl, "sleep", lambda seconds: holder.release())
    with vl.turn("--commit", Path("/t")):
        assert holder.process.returncode is not None
    assert capfd.readouterr().err.startswith(f"[verify] waiting for pid {holder.pid} ")


@pytest.mark.parametrize("cause", ["open", "lock"])
def test_a_lock_that_cannot_be_had_warns_and_goes_on(
    vl: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], cause: str
) -> None:
    """A file under a file cannot be opened; a filesystem may refuse ``flock``."""
    path = Path(vl.lock_path())
    if cause == "open":
        (tmp_path / "a file").write_text("", encoding="utf-8")
        path = tmp_path / "a file" / "verify.lock"
        monkeypatch.setenv("SPH_VERIFY_LOCK", str(path))
    else:

        def refuse(fd: int, operation: int) -> None:
            raise OSError(errno.ENOLCK, os.strerror(errno.ENOLCK))

        monkeypatch.setattr(vl.fcntl, "flock", refuse)
    ran = False
    with vl.turn("--full", Path("/t")) as turn:
        ran = True
        assert HELD not in os.environ
    assert ran
    assert turn.warning.startswith(f"[verify] warning: no lock {path} (")
    assert capfd.readouterr().err == f"{turn.warning}\n"
