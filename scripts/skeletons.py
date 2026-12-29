"""The skeletons: a first text for each file that the project must write, and the mark that says it is not written.

``adopt.py`` puts each one at its place when nothing is there. ``check_project.py`` calls a file missing while it holds
the mark, :data:`MARK`: a line that says what to write, and that goes once it is written. The mark says it, never a
comparison with the original: a page half written is still not finished, and a later version may change the original.

One exception: ``check_project.py`` also refuses a principles page that has the title of the skeleton's principle, for the
page would pass with its mark deleted and nothing written. It reads that title from the original of its own version: a
title changed here lets through a page that still has the former one.

The originals are in ``SPHarness/install/skeletons/``. Each name ends in ``.skeleton``, so that Claude Code never takes
one for an entry file, and that the check of the links skips a link that is right only in the project.

Standard library only, with its siblings.
"""

from __future__ import annotations

from pathlib import Path

import bricks  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]

DIRECTORY = Path(__file__).resolve().parents[1] / "install" / "skeletons"
SUFFIX = ".skeleton"
MARK = "SPHarness skeleton:"
AGENTS = "AGENTS.md"
VERIFY = f"{bricks.DIRECTORY}/{bricks.VERIFY}"
# Where each goes in the project; its original has the same name, with SUFFIX.
PLACES = (*targets.REQUIRED_PAGES, project_settings.SETTINGS_FILES[0], AGENTS, VERIFY)


def is_skeleton(text: str) -> bool:
    """Whether ``text``, the text of a file of the project, is still to write."""
    return MARK in text


def original(place: str) -> str:
    """The text of the skeleton that goes to ``place``, one of :data:`PLACES`."""
    return (DIRECTORY / f"{Path(place).name}{SUFFIX}").read_text(encoding="utf-8")
