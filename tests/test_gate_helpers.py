"""``gate_helpers``: the import resolver."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture
def helpers() -> Any:
    import gate_helpers  # type: ignore[import-not-found]

    return gate_helpers


def _from(source: str) -> ast.ImportFrom:
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.ImportFrom)
    return node


def test_import_base_of_an_absolute_import(helpers: Any, tmp_path: Path) -> None:
    module = tmp_path / "SPHarness" / "tests" / "test_x.py"
    assert helpers.import_base(_from("from SPHarness.tests.a import b"), module, tmp_path, "SPHarness.tests") == (
        tmp_path,
        ["a"],
    )
    assert helpers.import_base(_from("from other import b"), module, tmp_path, "SPHarness.tests") is None
    assert helpers.import_base(_from("from a import b"), module, tmp_path, "") == (tmp_path, ["a"])


def test_import_base_of_a_relative_import(helpers: Any, tmp_path: Path) -> None:
    module = tmp_path / "pkg" / "sub" / "mod.py"
    assert helpers.import_base(_from("from . import x"), module, tmp_path, "") == (module.parent, [])
    assert helpers.import_base(_from("from ..a.b import x"), module, tmp_path, "") == (tmp_path / "pkg", ["a", "b"])
