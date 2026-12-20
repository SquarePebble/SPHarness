"""Tests of ``scripts/trial_shout.py``, run as a person runs it: what it prints, its exit code, what it refuses."""

from __future__ import annotations

import subprocess
import sys

import pytest
from conftest import ROOT, run

SCRIPT = str(ROOT / "scripts" / "trial_shout.py")


def _shout(*args: str) -> subprocess.CompletedProcess[str]:
    return run(ROOT, sys.executable, SCRIPT, *args)


@pytest.mark.parametrize(("name", "greeting"), [("Ada", "HELLO, ADA!\n"), ("", "HELLO!\n"), ("   ", "HELLO!\n")])
def test_prints_the_greeting_in_capitals(name: str, greeting: str) -> None:
    result = _shout(name)
    assert (result.returncode, result.stdout) == (0, greeting)


@pytest.mark.parametrize("args", [(), ("Ada", "Lovelace")], ids=["no name", "two arguments"])
def test_refuses_any_other_number_of_arguments(args: tuple[str, ...]) -> None:
    result = _shout(*args)
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("usage: trial_shout.py")
