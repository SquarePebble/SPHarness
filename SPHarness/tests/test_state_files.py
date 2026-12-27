"""One way to write a state file: ``utils.atomic_write``.

A script that writes a file in place leaves it cut when it is killed in the middle, and the next one reads it so
(``SPHarness/docs/harness-files.md``, "Writing a file").
"""

from __future__ import annotations

import ast
from pathlib import Path

from SPHarness.tests._paths import HARNESS_SCRIPTS

IN_PLACE = frozenset({"write_text", "write_bytes"})
# Its list of changed files lives in a temporary directory, for the command that it starts: nothing reads it later.
ALLOWED = {"bricks.py"}


def in_place(scripts: Path) -> dict[str, list[int]]:
    """The Python files of ``scripts`` that write in place, each with its lines."""
    found: dict[str, list[int]] = {}
    for path in sorted(scripts.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        lines = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Attribute) and node.attr in IN_PLACE]
        if lines:
            found[path.relative_to(scripts).as_posix()] = sorted(lines)
    return found


def test_a_script_writes_its_files_with_atomic_write() -> None:
    wrong = {name: lines for name, lines in in_place(HARNESS_SCRIPTS).items() if name not in ALLOWED}
    assert wrong == {}, f"write these files with utils.atomic_write, never write_text nor write_bytes: {wrong}"


def test_a_write_in_place_is_found(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "wrong.py").write_text("X = 1\npath.write_text('x')\nother().write_bytes(b'x')\n")
    (tmp_path / "right.py").write_text("# path.write_text\nWORD = 'write_text'\natomic_write(path, 'x')\n")
    assert in_place(tmp_path) == {"sub/wrong.py": [2, 3]}
