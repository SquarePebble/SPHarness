"""Every command that the harness writes, shows or allows starts with its launcher, ``SPHarness/sph``.

A bare command, ``python`` then a script of ``SPHarness/scripts/``, runs on whatever Python the terminal has, or on
none, and no right allows it. The exceptions, and why each is one, are in ``SPHarness/docs/harness-files.md``, "A command
of the harness". The harness's own tests are left out: they hold the former form to prove what refuses it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_TESTS

ADOPTION = "python3 SPHarness/scripts/adopt.py"
BUILD = "python3 SPHarness/scripts/harness_env.py"
SETUP = f"{BUILD} --setup"
# What keeps a bare Python, by file below the harness: what builds the environment, the lane check of the CI, which
# installs nothing on purpose, and the sync of a removal, run by a version that may have no launcher.
EXCEPTIONS = {
    "README.md": {ADOPTION, SETUP},
    "docs/harness-tests.md": {SETUP},
    "docs/install.md": {ADOPTION, SETUP, ".sph/venv/bin/python SPHarness/scripts/sync_project.py --files-only"},
    "docs/overview.md": {ADOPTION},
    "docs/quality-gate.md": {SETUP},
    "install/claude-settings.json": {BUILD},
    "install/workflows/sph-harness.yml": {
        "python SPHarness/scripts/harness_env.py --setup",
        "python SPHarness/scripts/verify.py --lane-check",
    },
    "scripts/adopt.py": {ADOPTION, "python SPHarness/scripts/adopt.py"},  # the second one: a newer Python, to choose
    "scripts/harness_env.py": {SETUP, f"{BUILD} --link"},
    "scripts/requirements-lint.txt": {SETUP},
    "scripts/requirements.txt": {SETUP},
    "sph": {SETUP, "python3 ${tree}/SPHarness/scripts/harness_env.py --setup"},
}
# The upgrade notes that hold a former command: two are for an older version; the two others have it replaced, and build
# the environment.
NOTES = "docs/upgrade-notes.md"
NOTES_LEFT_OUT = {
    "Every `covers:` entry names a file that exists",
    "The principles page is a numbered list of titles in bold",
    "The move to the launcher is made by hand",
    "A command of the harness starts with SPHarness/sph",
}

# `python`, `python3`, or a path to one.
_PYTHON = r"(?<![\w.$-])(?:[\w.~$*{}/-]*/)?python3?(?:\.\d+)?(?![\w.-])"
# What may stand before the script: nothing, a directory, a placeholder, a glob, a variable or an expression of a template.
_PLACE = r"(?:\[\[.*?\]\]|<[^<>]*>|[^\s\"'`<>\[\]])*"
# What is between the two: options; quotes, a line break with what opens the next line, and the signs of a string cut in two.
_BETWEEN = r"[\"']?(?:\s+-[A-Za-z]\b)*(?:[\s\"'`,#>\\()]|(?<=[\s(])f(?=[\"']))+"
_BARE = re.compile(
    rf"({_PYTHON})(?:{_BETWEEN}({_PLACE}SPHarness/scripts/(?:[\w/-]|<\w+>)+\.py)[\"'`]?(?:\s+(--[\w-]+))?"
    # The script is in a variable of a template.
    r"|[ ]+[\"']?(\[\[.*?\]\]))"
)
_LIST = re.compile(rf"[\[(]\s*([\"']{_PYTHON}[\"']),")


def bare_commands(text: str) -> Iterator[str]:
    """Each bare command of ``text``, on one line: what starts Python, the script, and its first option."""
    for found in _BARE.finditer(text):
        yield " ".join(part for part in found.groups() if part)
    for found in _LIST.finditer(text):
        yield found[1]


def _files() -> Iterator[Path]:
    for directory, names, files in os.walk(HARNESS_DIR):
        here = Path(directory)
        names[:] = [name for name in names if name not in ("__pycache__", ".git") and here / name != HARNESS_TESTS]
        yield from (here / name for name in files if not name.endswith(".pyc"))


def test_no_bare_command_is_left() -> None:
    """The exceptions are all used: one that is gone leaves the list."""
    found = {}
    for path in _files():
        place, text = path.relative_to(HARNESS_DIR).as_posix(), path.read_text(encoding="utf-8")
        if place == NOTES:
            sections = re.split(r"^## ", text, flags=re.MULTILINE)
            holding = {section.partition("\n")[0] for section in sections if set(bare_commands(section))}
            assert holding == NOTES_LEFT_OUT
        elif commands := set(bare_commands(text)):
            found[place] = commands
    assert found == EXCEPTIONS


X = "SPHarness/scripts/x.py"


@pytest.mark.parametrize(
    ("text", "seen"),
    [
        (f"Run `python {X} --all <N>`.", [f"python {X} --all"]),
        (f"python3 {X}", [f"python3 {X}"]),
        (f"`.sph/venv/bin/python {X}`", [f".sph/venv/bin/python {X}"]),
        (f'"$HOME/.venv/bin/python3.14" -E -s "$tree/{X}"', [f"$HOME/.venv/bin/python3.14 $tree/{X}"]),
        (f"run `python\n  {X}` first", [f"python {X}"]),
        (f"# run: python \\\n#   {X}", [f"python {X}"]),
        (f'    "then run python "\n    f"{X} --issue {{n}}"', [f"python {X} --issue"]),
        ("python SPHarness/scripts/<name>.py", ["python SPHarness/scripts/<name>.py"]),
        (f'"Bash(python **/{X}:*)"', [f"python **/{X}"]),
        (f"python <main checkout>/{X} steps", [f"python <main checkout>/{X}"]),
        (f"python [[ main_checkout ]]/{X} steps", [f"python [[ main_checkout ]]/{X}"]),
        ("python [[ script ]] move", ["python [[ script ]]"]),
        (f'shlex.join(["python", "{X}", "--all"])', [f"python {X}", '"python"']),
        ('shlex.join([\n    "python",\n    script,\n])', ['"python"']),
        (f"SPHarness/sph {X} --all", []),
        (f"<path>/SPHarness/sph <path>/{X}", []),
        (".sph/venv/bin/python -m pytest SPHarness/tests/test_x.py", []),
        ("the minimum is in `SPHarness/scripts/.python-version`; `x.py` reads it", []),
        (f"the `python` of the project never starts `{X}`", []),
        ('names = ["a", "python"]', []),
    ],
)
def test_each_form_of_a_bare_command_is_seen(text: str, seen: list[str]) -> None:
    assert list(bare_commands(text)) == seen
