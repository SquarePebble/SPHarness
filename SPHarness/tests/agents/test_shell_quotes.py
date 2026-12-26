"""No command that a prompt or a page shows holds a free text between double quotes.

There, a backtick or ``$(…)`` runs, and the text may be someone else's: the title of an issue. It goes between single
quotes, or in a quoted heredoc.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest

from SPHarness.tests._paths import AGENT_TEMPLATES, HARNESS_DIR, HARNESS_DOCS, HARNESS_INSTALL

# What holds no free text: a number, a path, a label, a state.
_SAFE = {"N", "worktree", "kind", "target", "labels", "old", "new", "state"}
_FENCE = re.compile(r"^( *)(`{3,})(\w*)[^\n`]*\n(.*?)^ *\2 *$", re.MULTILINE | re.DOTALL)
_INLINE = re.compile(r"(?<!`)`([^`]+)`(?!`)")
_COMMAND = re.compile(r"(?:python|gh|git|claude|bash|\[\[ script \]\]|(?:SPHarness/scripts/)?\w+\.py)\s")
_HEREDOC = re.compile(r"(<<'(\w+)').*?^ *\2$", re.MULTILINE | re.DOTALL)
_PLACEHOLDER = re.compile(r"<([^<>]+)>|\{\{([^{}]+)\}\}")


def commands(text: str) -> Iterator[str]:
    """The commands of a page: its shell blocks, and the code within a line that opens as a command."""
    for block in _FENCE.finditer(text):
        if block[3] in ("bash", "sh") or _COMMAND.match(block[4].lstrip()):
            yield block[4]
    for code in _INLINE.findall(_FENCE.sub("", text)):
        if _COMMAND.match(code):
            yield code


def in_double_quotes(command: str) -> list[str]:
    """What stands between the double quotes of ``command``, the text of its quoted heredocs and its comments aside."""
    command = re.sub(r"^\s*#.*$", "", _HEREDOC.sub(r"\1", command), flags=re.MULTILINE)
    # In the order of the shell: an escaped character, a text between single quotes, one between double quotes.
    return [found[1] for found in re.finditer(r"\\.|'[^']*'|\"((?:\\.|[^\"\\])*)\"", command, re.DOTALL) if found[1]]


def free_texts(text: str) -> list[str]:
    """Each placeholder of a free text that a command of ``text`` shows between double quotes."""
    names = [
        " ".join((found[1] or found[2]).split())
        for command in commands(text)
        for quoted in in_double_quotes(command)
        for found in _PLACEHOLDER.finditer(quoted)
    ]
    return [name for name in names if name not in _SAFE]


def test_no_command_holds_a_free_text_between_double_quotes() -> None:
    files = [*AGENT_TEMPLATES.rglob("*.j2"), *HARNESS_DOCS.rglob("*.md"), *(HARNESS_INSTALL / "commands").rglob("*.md")]
    assert files
    shown = {
        str(path.relative_to(HARNESS_DIR)): found
        for path in sorted(files)
        if (found := free_texts(path.read_text(encoding="utf-8")))
    }
    assert not shown, "the shell expands it there: use single quotes, or a heredoc whose delimiter is quoted"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ('```bash\ngh x --title "{{title}}"\n```', ["title"]),
        ("  ```bash\n  gh x --title '<title>' --body \"$(cat <<'X'\n  <a \"body\">\n  X\n  )\"\n  ```", []),
        ('Run `python a.py --note "<the user\'s\n words>"`.', ["the user's words"]),
        ('Run `gh x --search "\\"<title>\\" in:title"`.', ["title"]),
        ('`gh x --search \'"<title>"\' --label "<old>"`, and "<title>" in a sentence', []),
        ('```text\nThe user takes over: "<their words>"\n```', []),
    ],
)
def test_what_a_command_shows_between_double_quotes(text: str, found: list[str]) -> None:
    assert free_texts(text) == found
