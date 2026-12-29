"""The command itself: its exit codes, the root of the repository, another prefix."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_BASE
from SPHarness.tests.review_loop._ledger import AXES, ISSUE, LEDGER_REL, Ledger, _commit, _git, _head, _obj

from review_loop import vcs  # type: ignore[import-not-found]  # isort: skip


# ---------------------------------------------------------------------------
# Exit codes, root resolution, __main__
# ---------------------------------------------------------------------------


def test_corrupt_ledger_invalid_json_exits_2(led: Ledger) -> None:
    led.path.parent.mkdir(parents=True)
    led.path.write_text("{not json", encoding="utf-8")
    assert "corrupt" in led.fail("next-round", code=2)["error"]


@pytest.mark.parametrize(
    "data", [{"version": 2, "rounds": [], "findings": []}, {"version": 1, "rounds": {}, "findings": []}]
)
def test_corrupt_ledger_bad_version_or_shape_exits_2(led: Ledger, data: Any) -> None:
    led.path.parent.mkdir(parents=True)
    led.path.write_text(json.dumps(data), encoding="utf-8")
    led.fail("close-round", code=2)


@pytest.mark.parametrize("argv", [[], ["next-round", "--issue", "x"]])
def test_argparse_errors_exit_1_with_json(mod: ModuleType, argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert mod.main(argv) == 1
    assert json.loads(capsys.readouterr().out)["error"].startswith("usage:")


def test_not_a_repo_exits_1(mod: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert mod.main(["next-round", "--issue", "1", "--root", str(plain)]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "not a git repo"


def test_root_defaults_to_cwd_repo_and_is_normalised(
    mod: ModuleType, _repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sub = _repo / "docs"
    sub.mkdir()
    monkeypatch.chdir(sub)
    monkeypatch.setattr(vcs, "_sync", lambda ctx: _head(_repo))
    monkeypatch.setattr(vcs, "_task_axes", lambda issue: dict(AXES))
    monkeypatch.setattr(vcs, "_pr_base", lambda ctx: SAMPLE_BASE)
    monkeypatch.setattr(vcs, "_merge_base", lambda ctx, head, branch: head)
    assert mod.main(["start-round", "--issue", str(ISSUE)]) == 0
    assert (_repo / LEDGER_REL).exists()
    capsys.readouterr()
    assert mod.main(["next-round", "--issue", str(ISSUE), "--root", str(sub)]) == 0
    assert json.loads(capsys.readouterr().out)["round"] == 1


# ---------------------------------------------------------------------------
# Another prefix names the ledger and its commits
# ---------------------------------------------------------------------------


@pytest.mark.real_task_names
def test_another_prefix_names_the_ledger_and_its_commits(
    mod: ModuleType, _repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from SPHarness.tests.test_task_names import leaked_prefixes

    _git(_repo, "checkout", "-q", "-b", "ZZ_7")
    _commit(_repo, ".sph/settings.json", json.dumps({"project_prefix": "ZZ"}))
    monkeypatch.chdir(_repo.parent)  # --root names the repository, not the current directory
    led = Ledger(mod, _repo, capsys, monkeypatch)
    started = led.start()
    led.add(_obj([]))
    led.ok("close-round")
    assert (_repo / "docs" / "stories" / "ZZ-7.review_ledger.json").is_file()
    assert not (_repo / LEDGER_REL).exists()
    assert _git(_repo, "log", "-1", "--format=%s").startswith("ZZ-7:")
    assert leaked_prefixes(json.dumps(started)) == []
