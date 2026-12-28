"""A bad argument is said in one way by the scripts of a task's life cycle (``SPHarness/docs/harness-files.md``, "The
errors of a script"): exit 2, and on stdout either nothing, the usage of ``argparse`` being on stderr, or the form of the
script's kind."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

BAD = {
    "setup_task": ["42", "--next-cmd", "no-such-phase"],
    "next_step": ["--next-cmd", "no-such-phase", "--work-dir", "{work}", "--issue", "42"],
    "run_phase": ["--start", "no-such-phase", "--work-dir", "{work}", "--issue", "42"],
    "led_phase": ["lead", "--to", "nobody"],
    "fetch_issue": ["--issue", "x"],
    "create_pr": ["--title", "T", "--summary", "S", "--issue", "x"],
    # These give every outcome in one form of their own.
    "finish_task": ["--work-dir", "{work}", "--wait", "-1"],
    "abandon_task": ["--issue", "x"],
    "pr_ready": ["--work-dir", "{work}", "--pr", "0"],
    "close_session": ["--issue", "42", "--all"],
}
OWN_FORM = {
    "finish_task": {"status": "error"},
    "abandon_task": {"status": "error"},
    "pr_ready": {"status": "error"},
    "close_session": {"closed": False},
}


@pytest.mark.parametrize("script", BAD)
def test_a_bad_argument(
    script: str, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    given = [word.format(work=sample_worktree) for word in BAD[script]]
    monkeypatch.setattr(sys, "argv", [f"{script}.py", *given])
    with pytest.raises(SystemExit) as stopped:
        sys.exit(importlib.import_module(script).main())
    assert stopped.value.code == 2
    printed = capsys.readouterr()
    if script in OWN_FORM:
        out = json.loads(printed.out)
        assert OWN_FORM[script].items() <= out.items() and (out.get("message") or out["detail"])
    elif printed.out:
        out = json.loads(printed.out)
        assert out["error"] and out["detail"]
    else:
        assert "usage:" in printed.err
