"""Tests of ``scripts/trial_greet.py``: the greeting of a name, the final ``!``, the empty-name rule."""

from __future__ import annotations

from pathlib import Path

import pytest
from _trial import load_script

hello = load_script(Path(__file__).resolve().parents[1] / "trial_greet.py").hello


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
