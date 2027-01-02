"""The limit of time of a test (``SPHarness/tests/_time_limit.py``), on the run of a small harness where it is lowered.
What its tests wait for ends by itself after a minute: a limit that no longer works gives a red test here, not a hang."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from SPHarness.tests._sample import write_files
from SPHarness.tests.conftest import run_small_harness

MODULE = "SPHarness/tests/test_small.py"
# The first test takes the setup of the run, so that the limit of the next one is its own.
FIRST = "import subprocess, time\nimport pytest\n\ndef test_first():\n    pass\n"
# A shell in a session of its own writes, in the file `$0`, its number and those of two processes that it started; the
# parent of the second one has ended.
STARTS = 'sleep 60 & a=$!; b=$(sleep 60 >&- 2>&- & echo $!); echo $$ $a $b >"$0.new"; mv "$0.new" "$0"; wait'


def _run(root: Path, text: str, limit: int, again: int) -> subprocess.CompletedProcess[str]:
    """The tests ``text`` after the first one, under a limit of ``limit`` seconds that comes again every ``again``."""
    helper = root / "SPHarness" / "tests" / "_time_limit.py"
    lowered = helper.read_text(encoding="utf-8")
    for name, value in (("LIMIT", limit), ("AGAIN", again)):
        lowered, found = re.subn(rf"^{name} = \d+$", f"{name} = {value}", lowered, flags=re.MULTILINE)
        assert found == 1, name
    helper.write_text(lowered, encoding="utf-8")
    write_files(root, {MODULE: FIRST + text})
    return run_small_harness(root)


@pytest.mark.on_machine
def test_a_test_that_hangs_is_named_and_stopped(small_harness: Path, tmp_path: Path) -> None:
    there = tmp_path / "there"
    hangs = (
        f"\ndef test_hangs():\n    subprocess.run(['sh', '-c', {STARTS!r}, {str(there)!r}], start_new_session=True)\n"
        "\ndef test_after():\n    pass\n"
    )
    result = _run(small_harness, hangs, limit=5, again=5)
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"FAILED {MODULE}::test_hangs - Failed: stopped after 5 s, the limit of a test" in result.stdout
    assert "1 failed, 2 passed" in result.stdout
    # Written at the limit itself: pytest's summary never comes when the run is ended first.
    assert result.stderr.splitlines() == ["", f"{MODULE}::test_hangs: stopped after 5 s, the limit of a test"]
    started = there.read_text(encoding="utf-8").split()
    assert len(started) == 3
    left = subprocess.run(["ps", "-o", "stat=", "-p", ",".join(started)], capture_output=True, text=True, check=False)
    assert [state for state in left.stdout.split() if not state.startswith("Z")] == []


def test_the_end_of_a_test_is_stopped_too(small_harness: Path) -> None:
    hangs = (
        "\n@pytest.fixture\ndef held():\n    yield\n    time.sleep(60)\n"
        "\ndef test_hangs(held):\n    time.sleep(60)\n"
        "\ndef test_after():\n    pass\n"
    )
    result = _run(small_harness, hangs, limit=3, again=1)
    assert result.returncode == 1, result.stdout + result.stderr
    for ended in ("FAILED", "ERROR"):
        assert re.search(rf"^{ended} {MODULE}::test_hangs - .*stopped after 3 s", result.stdout, re.MULTILINE), ended
    assert "1 failed, 2 passed, 1 error" in result.stdout
    assert result.stderr.count("stopped after") == 1
