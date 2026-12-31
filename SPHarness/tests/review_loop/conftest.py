"""The fixtures of the ledger's tests: the repository, the driver, GitHub's issues."""

from __future__ import annotations

import importlib
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import _built, run_directory
from SPHarness.tests.review_loop._ledger import ISSUE, Ledger, _build_template, _place

_PARSER: list[Any] = []


@pytest.fixture
def _states(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Where the template and the shared states live: one directory for the run, shared by the xdist workers."""
    return run_directory(tmp_path_factory) / "review-ledger"


@pytest.fixture
def _repo(tmp_path: Path, _states: Path) -> Path:
    """A copy of the template."""
    _place(_built(_states / "template", _build_template), tmp_path)
    return (tmp_path / "repo").resolve()


@pytest.fixture
def mod(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """The script. Its parser, which it makes twice for each command, is made once for all the tests: making it took more
    than a third of their time."""
    module = importlib.import_module("review_ledger")
    if not _PARSER:
        _PARSER.append(module.build_parser())
    monkeypatch.setattr(module, "build_parser", lambda: _PARSER[0])
    return module


@pytest.fixture
def led(
    mod: ModuleType, _repo: Path, _states: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Ledger:
    return Ledger(mod, _repo, capsys, monkeypatch, _states)


@pytest.fixture
def issues(led: Ledger) -> FakeGitHub:
    """GitHub with the task's issue, for ``followup``: the next issue filed is 101."""
    utils = importlib.import_module("utils")
    real = utils.run

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return led.github(cmd, **kwargs) if cmd[0] == "gh" else real(cmd, **kwargs)

    led.monkeypatch.setattr(utils, "run", run)
    led.github.add(ISSUE)
    led.github.only |= {"bulk", "read", "id", "post", "create"}
    return led.github
