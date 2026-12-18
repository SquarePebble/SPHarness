"""What the tests of this repository's scripts share: its root, and git run apart from the machine's settings."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# No global or system git settings (a signing key, hooks, another default branch), an identity of its own, and none of
# the gate's variables: a test that starts a brick must not hand it the change set of the run that started the test.
ENV = {
    **{key: value for key, value in os.environ.items() if not key.startswith(("GIT_", "SPH_"))},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def run(cwd: Path, *command: str) -> subprocess.CompletedProcess[str]:
    """``command`` in ``cwd``, its output captured; never raises on its exit code."""
    return subprocess.run(command, cwd=cwd, env=ENV, capture_output=True, text=True, check=False)


def git(cwd: Path, *args: str) -> str:
    """``git args`` in ``cwd``, its output stripped; a failure fails the test with git's message."""
    result = run(cwd, "git", *args)
    assert result.returncode == 0, f"git {' '.join(args)}: {result.stderr}"
    return result.stdout.strip()
