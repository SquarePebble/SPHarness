"""Tests of ``scripts/trial_greet.py``: the greeting of a name, the final ``!``, the empty-name rule.

``scripts/`` is not a package and its tests have no ``scripts`` on the import path, so the module is loaded by its path.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "trial_greet.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("trial_greet", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hello = _load().hello


def test_hello_greets_a_name() -> None:
    assert hello("Ada") == "Hello, Ada!"


def test_hello_uses_the_name_as_given() -> None:
    assert hello("Ada Lovelace") == "Hello, Ada Lovelace!"


@pytest.mark.parametrize("name", ["Ada", "Ada Lovelace", "Ada.", "x", "Ada!"])
def test_hello_ends_with_an_exclamation_mark_never_a_full_stop(name: str) -> None:
    greeting = hello(name)
    assert greeting.endswith("!")
    assert not greeting.endswith(".")


@pytest.mark.parametrize("name", ["", "   ", "\t\n "])
def test_hello_of_an_empty_name_is_a_bare_hello(name: str) -> None:
    assert hello(name) == "Hello!"
