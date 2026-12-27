"""The fake GitHub of the tests: what the scripts ask it, and it does not know, fails the test.

Several scripts catch every ``Exception`` of a call and go on, and one run as a program may tolerate that ``gh`` fails:
a fake that only failed there would hide a script that asks GitHub for something wrong. What the fake answers is proven
by the tests that use it.
"""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

import pytest

from SPHarness.tests._fake_github import FakeGitHub, Program, Unanswered

UNKNOWN = [
    pytest.param(["issue", "transfer", "7"], id="a-command"),
    pytest.param(["pr", "merge", "9", "--squash"], id="an-option"),
    pytest.param(["issue", "view", "7", "--json", "labels,milestone"], id="a-field"),
    pytest.param(["api", "graphql", "-f", "query=query{viewer{login}}"], id="a-query"),
    pytest.param(["api", "repos/{owner}/{repo}/releases"], id="a-path"),
    pytest.param(["issue", "close", "7", "--reason", "duplicate"], id="a-value"),
    pytest.param(["issue", "view", "--json", "labels"], id="no-number"),
]


def _github() -> FakeGitHub:
    github = FakeGitHub()
    github.add(7)
    return github


@pytest.mark.parametrize("args", UNKNOWN)
def test_what_the_fake_does_not_know_goes_through_a_caller_that_catches_every_exception(args: list[str]) -> None:
    with pytest.raises(Unanswered), contextlib.suppress(Exception):
        _github().gh(args)


@pytest.mark.parametrize("args", UNKNOWN)
def test_what_the_program_does_not_know_fails_the_run_of_a_script_that_tolerates_it(
    tmp_path: Path, args: list[str]
) -> None:
    program = Program(tmp_path, _github())
    script = f"import subprocess; subprocess.run({['gh', *args]!r}, capture_output=True, check=False)"
    with pytest.raises(Unanswered, match=args[-1].split(",")[-1].split("{")[0]):
        program.run([sys.executable, "-c", script], env={**os.environ, "PATH": program.path})
