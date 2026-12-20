"""Tests for ``SPHarness/scripts/fetch_issue.py`` — axes wiring.

The declaration truth table itself is pinned in ``test_targets.py``;
these cover only the wiring: axes + ``declaration_complete`` in the
JSON.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest


def _completed(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


def _run_main(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    issue_payload: dict[str, Any],
) -> dict[str, Any]:
    import fetch_issue

    import utils

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd[:3] == ["gh", "issue", "view"]
        return _completed(stdout=json.dumps(issue_payload))

    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["fetch_issue.py", "--issue", str(issue_payload["number"])])
    fetch_issue.main()
    return json.loads(capsys.readouterr().out)


def test_unlabelled_issue_reports_empty_axes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = _run_main(
        monkeypatch,
        capsys,
        {
            "number": 7,
            "title": "legacy",
            "body": "no declarations here",
            "labels": [{"name": "bug"}],
            "state": "OPEN",
        },
    )
    assert out["kind"] == ""
    assert out["target"] == ""
    assert out["lane"] == ""
    assert out["declaration_complete"] is False


def test_output_keys(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The keys, in order; a two-label declaration is
    complete, and a ``Refs #N`` body adds no key."""
    out = _run_main(
        monkeypatch,
        capsys,
        {
            "number": 5,
            "title": "t",
            "body": "Refs #321\n",
            "labels": [{"name": "kind:bug"}, {"name": "target:product"}],
            "state": "OPEN",
        },
    )
    assert list(out) == [
        "issue_number",
        "title",
        "body",
        "labels",
        "state",
        "kind",
        "target",
        "lane",
        "declaration_complete",
        "branch",
    ]
    assert (out["kind"], out["target"], out["lane"]) == ("bug", "product", "bug-product")
    assert out["declaration_complete"] is True
    assert out["branch"] == "SMP_5"


def test_gh_failure_exits_nonzero(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import fetch_issue

    import utils

    monkeypatch.setattr(utils, "run", lambda cmd, **kw: _completed(returncode=1))
    monkeypatch.setattr("sys.argv", ["fetch_issue.py", "--issue", "1"])
    with pytest.raises(SystemExit) as exc:
        fetch_issue.main()
    assert exc.value.code == 2
    assert "error" in json.loads(capsys.readouterr().out)
