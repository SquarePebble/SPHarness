"""No command that a prompt or a page shows holds a free text between double quotes.

There, a backtick or ``$(…)`` runs, and the text may be someone else's: the title of an issue. It goes between single
quotes, in a file, or on the standard input, by a quoted heredoc. A heredoc within ``"$(…)"`` is no way out: the bash of
macOS, 3.2, ends it at the first closing parenthesis of the text, and runs the rest.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import groupby
from operator import itemgetter

import pytest

from SPHarness.tests._paths import HARNESS_DIR
from SPHarness.tests.test_no_copied_wording import prose_files

import issue_links  # type: ignore[import-not-found]  # isort: skip

# What holds no free text: a number, a path, a label, a state.
_SAFE = {"N", "worktree", "kind", "target", "labels", "old", "new", "state"}
_INLINE = re.compile(r"(?<!`)`([^`]+)`(?!`)")
_COMMAND = re.compile(
    r"(?:SPHarness/sph|python3?|gh|git|claude|bash|\[\[ (?:script|command) \]\]|(?:SPHarness/scripts/)?\w+\.py)\s"
)
_HEREDOC = re.compile(r"(<<'(\w+)').*?^ *\2$", re.MULTILINE | re.DOTALL)
_PLACEHOLDER = re.compile(r"<([^<>]+)>|\{\{([^{}]+)\}\}|(?<![\w./])(…|\.\.\.)|\$\((cat <<)")


def commands(text: str) -> Iterator[str]:
    """The commands of a page: its shell blocks, and the code within a line that opens as a command."""
    lines = text.split("\n")
    for fenced, found in groupby(zip(issue_links.fenced_lines(lines), lines, strict=True), key=itemgetter(0)):
        opening, *block = [line for _flag, line in found]
        if fenced and (re.search(r"(?:`{3,}|~{3,})(?:bash|sh)\b", opening) or _COMMAND.match(block[0].lstrip())):
            yield "\n".join(block[:-1])
    for code in _INLINE.findall(issue_links.without_fences(text)):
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
        " ".join(next(filter(None, found.groups())).split())
        for command in commands(text)
        for quoted in in_double_quotes(command)
        for found in _PLACEHOLDER.finditer(quoted)
    ]
    return [name for name in names if name not in _SAFE]


def test_no_command_holds_a_free_text_between_double_quotes() -> None:
    shown = {
        str(path.relative_to(HARNESS_DIR)): found
        for path in prose_files()
        if (found := free_texts(path.read_text(encoding="utf-8")))
    }
    assert not shown, "the shell expands it there: use single quotes, a file or the standard input"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ('```bash\ngh x --title "{{title}}"\n```', ["title"]),
        ("  ```bash\n  gh x --title '<title>' --body \"$(cat <<'X'\n  <a \"body\">\n  X\n  )\"\n  ```", ["cat <<"]),
        ("```bash\nSPHarness/sph a.py --text - <<'X'\n\"<a text>\"\nX\n```", []),
        ('Run `SPHarness/sph a.py --note "<the user\'s\n words>"`.', ["the user's words"]),
        ('Run `gh x --search "\\"<title>\\" in:title"`.', ["title"]),
        ('`gh x --search \'"<title>"\' --label "<old>"`, and "<title>" in a sentence', []),
        ('Close it (`gh issue close <N> --comment "…"`).', ["…"]),
        ('```sh\necho "go test ./..."\n```', []),
        ('```text\nThe user takes over: "<their words>"\n```', []),
    ],
)
def test_what_a_command_shows_between_double_quotes(text: str, found: list[str]) -> None:
    assert free_texts(text) == found
