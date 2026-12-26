"""No test copies the wording of a page, an agent's prompt or a command.

A sentence can be reworded with nothing broken, and a test that holds it word for word then fails. A test holds what
something reads back or names: a marker, a command, a path, a heading, a label. ``SPHarness/docs/harness-tests.md``, "No
copied wording", says what the check reads, what it does not see and how to mark an exception.

The samples of this module are invented: it is checked too.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from collections.abc import Iterator
from pathlib import Path

import pytest

from SPHarness.tests._paths import (
    AGENT_TEMPLATES,
    HARNESS_DIR,
    HARNESS_DOCS,
    HARNESS_INSTALL,
    HARNESS_TESTS,
    harness_relative,
)

# How many words in a row make a copy.
RUN = 6
# What a module that takes the harness's prose names.
TAKES_PROSE = re.compile(
    r"\b(?:HARNESS_DOCS|AGENT_TEMPLATES|HARNESS_INSTALL|prose_files|harness_alone|agents\._rendered|agents import _rendered)\b"
)
# What is no prose, on a page as in a string: a code block, Jinja, a heading, a code span, a bold label, a quoted label.
NO_PROSE = re.compile(
    r"^[ \t]*```.*?^[ \t]*```|\[%.*?%\]|\[\[.*?\]\]|\{#.*?#\}|^[ \t]*#{1,6} [^\n]*|`[^`]*`|\*\*.+?\*\*"
    r'|"[^"\n]*(?:\n[^"\n]*)?"',
    re.DOTALL | re.MULTILINE,
)
# A path or a name of the code is one word.
WORD = re.compile(r"\w+(?:['’./-]\w+)*")
MARK = re.compile(r"#\s*wording:\s*(.*)")
INSTEAD = (
    "test what something looks for (a marker, a command, a path, a heading, a label), or mark an exception with a "
    "comment on the line, `# wording: <why>`"
)

Runs = dict[tuple[str, ...], str]


def words(text: str) -> list[str]:
    """The words of the prose of ``text``, in lower case; what is no prose is left out, and cuts nothing."""
    return WORD.findall(NO_PROSE.sub(" ", text).lower())


def runs(text: str) -> list[tuple[str, ...]]:
    found = words(text)
    return [tuple(found[at : at + RUN]) for at in range(len(found) - RUN + 1)]


def prose_files() -> list[Path]:
    return [
        *sorted(HARNESS_DOCS.rglob("*.md")),
        *sorted(AGENT_TEMPLATES.glob("*.j2")),
        *sorted((HARNESS_INSTALL / "commands").glob("*.md")),
    ]


def index(files: dict[str, str]) -> Runs:
    """Every run of words of ``files``, a text by name, with the first file that holds it."""
    held: Runs = {}
    for name, text in files.items():
        for run in runs(text):
            held.setdefault(run, name)
    return held


def strings(tree: ast.Module) -> Iterator[tuple[int, int, str]]:
    """Every string of ``tree`` but the docstrings, with its first and its last line; an f-string is one string."""
    aside: set[int] = set()
    for node in ast.walk(tree):  # a node comes before the ones that it holds
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr):
                aside.add(id(first.value))
        elif isinstance(node, ast.JoinedStr):
            pieces = [piece for piece in node.values if isinstance(piece, ast.Constant)]
            aside |= {id(piece) for piece in pieces}
            yield node.lineno, node.end_lineno or node.lineno, " ".join(str(piece.value) for piece in pieces)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in aside:
            yield node.lineno, node.end_lineno or node.lineno, node.value


def marks(source: str) -> dict[int, str]:
    """The reason of each mark of an exception, by line; empty when it gives none."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    comments = [(token.start[0], MARK.match(token.string)) for token in tokens if token.type == tokenize.COMMENT]
    return {line: mark.group(1).strip() for line, mark in comments if mark}


def copies(name: str, source: str, held: Runs) -> list[str]:
    """One message for each string of the module ``name`` that holds a run of ``held`` and has no reason to."""
    marked = marks(source)
    found = []
    for first, last, text in strings(ast.parse(source)):
        copied = next((run for run in runs(text) if run in held), None)
        reasons = [marked[line] for line in range(first, last + 1) if line in marked]
        if copied is None or any(reasons):
            continue
        without = "the mark gives no reason; " if reasons else ""
        found.append(f'{name}:{first}: "{" ".join(copied)}" is copied from {held[copied]}: {without}{INSTEAD}')
    return sorted(found)


def test_no_test_copies_the_wording_of_the_harness() -> None:
    held = index(
        {f"SPHarness/{p.relative_to(HARNESS_DIR).as_posix()}": p.read_text(encoding="utf-8") for p in prose_files()}
    )
    modules = {path: path.read_text(encoding="utf-8") for path in sorted(HARNESS_TESTS.rglob("*.py"))}
    takers = {path: source for path, source in modules.items() if TAKES_PROSE.search(source)}
    assert takers, "no module takes the prose: the scan is broken"
    found = [line for path, source in takers.items() for line in copies(harness_relative(path), source, held)]
    assert not found, "\n" + "\n".join(found)


# --- the check on samples ---------------------------------------------------

PAGE = """# Seven yellow boats sail past the old harbour

A tired gardener waters `the roses` every single evening before supper.
**Nine clever foxes jump over one wall.** He then says "good night to you all, my roses".

```bash
python boats.py --sail north then south then east then west
```
"""
HELD = index({"docs/garden.md": PAGE})


def _found(source: str) -> list[str]:
    return copies("tests/test_garden.py", source, HELD)


def test_a_copied_sentence_is_named_with_its_place_and_what_to_do() -> None:
    [message] = _found('x = 1\ny = "waters `the roses` every single evening before supper"\n')
    assert message.startswith(
        'tests/test_garden.py:2: "waters every single evening before supper" is copied from docs/garden.md: '
    )
    assert "`# wording: <why>`" in message


@pytest.mark.parametrize(
    "source",
    [
        'x = "A TIRED Gardener waters every single evening"\n',
        'x = f"a tired gardener waters `{y}` every single evening"\n',
        'x = (\n    "a tired gardener "\n    "waters every single evening"\n)\n',
        'x = "a tired\\ngardener waters\\nevery single evening"\n',
        'def f(y="a tired gardener waters every single evening"): ...\n',
    ],
)
def test_a_copy_is_seen_however_it_is_written(source: str) -> None:
    assert len(_found(source)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "a tired gardener waters every",
        "a tired gardener waters each single evening before",
        "## Seven yellow boats sail past the old harbour",
        "**Nine clever foxes jump over one wall.**",
        "good night to you all, my roses",
        "python boats.py --sail north then south then east then west",
    ],
    ids=["five-words", "other-words", "a-heading", "a-label", "a-quoted-label", "a-command"],
)
def test_what_a_test_may_hold_passes(text: str) -> None:
    assert _found(f"x = {text!r}\n") == []


def test_a_docstring_and_a_comment_may_quote() -> None:
    quoted = "a tired gardener waters every single evening"
    assert _found(f'"""{quoted}"""\n\n\ndef f():\n    """{quoted}"""  # {quoted}\n') == []


def test_an_exception_is_marked_with_its_reason() -> None:
    copied = '"a tired gardener "{}\n    "waters every single evening",{}\n'
    assert _found("x = (\n    " + copied.format("", "  # wording: a message of the garden's script") + ")\n") == []
    assert _found("x = (\n    " + copied.format("  # wording: a message of the garden's script", "") + ")\n") == []
    [message] = _found("x = (\n    " + copied.format("", "  # wording:") + ")\n")
    assert "gives no reason" in message
    [message] = _found("# wording: a message, on another line\nx = (\n    " + copied.format("", "") + ")\n")
    assert "gives no reason" not in message
