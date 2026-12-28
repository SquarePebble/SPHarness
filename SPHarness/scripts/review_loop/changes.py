"""What the task itself changed since a round, its text, its tests and its code told apart."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import Any

from . import vcs
from .store import LedgerError, _Ctx
from .story import _story

# A changed path under one of these is *text*; any other path is code — the
# tests that pin that text (``SPHarness/tests/agents/``, ``SPHarness/tests/docs/``) included, so that a
# reviewer reads every change to an assertion. ``CODE_UNDER_TEXT`` names the exact
# paths under them that are code all the same: ``SPHarness/docs/method.md``, which the
# root ``AGENTS.md`` imports, is reviewed as ``AGENTS.md`` is.
TEXT_PREFIXES = ("docs/", "SPHarness/docs/", "SPHarness/scripts/agent_templates/")
CODE_UNDER_TEXT = ("SPHarness/docs/method.md",)


def _is_text(path: str) -> bool:
    """Whether a change of ``path`` is text: agent templates and docs (``TEXT_PREFIXES``) but the exact paths of
    ``CODE_UNDER_TEXT``. The tests that pin their wording are code. This is its own axis: not ``targets.Classes``
    (product / factory) and not the quality gate's dev-only list."""
    return path not in CODE_UNDER_TEXT and path.startswith(TEXT_PREFIXES)


# A test is known by its path, by the names that are usual in any language: one of its directories, or its file.
_TEST_DIRECTORIES = frozenset({"test", "tests", "__tests__", "spec", "specs"})
_TEST_FILES = ("conftest.py", "test_*", "*_test.*", "*.test.*", "*.spec.*", "*Test.*", "*Tests.*")
# The line of a story whose task reworks tests, which its planner writes.
_REWORK_RE = re.compile(r"^Test-rework:[ \t]*\S", re.MULTILINE)


def _is_test(path: str) -> bool:
    *directories, name = path.split("/")
    return any(each.lower() in _TEST_DIRECTORIES or each.endswith("Tests") for each in directories) or any(
        fnmatchcase(name, pattern) for pattern in _TEST_FILES
    )


@dataclass(frozen=True)
class _Own:
    """What the task itself changed since the last reviewed head (:func:`_own_changes`)."""

    # The ``git`` arguments that print it: the plain diff when ``unread``.
    args: list[str]
    # Whether something changed; ``None`` when git cannot even compare the two commits.
    differs: bool | None
    paths: tuple[str, ...] = ()
    # The lines added and removed in the files that are code, those of the tests apart.
    code_lines: int = 0
    test_lines: int = 0
    # The base was merged.
    merged: bool = False
    # Code was solved by hand in such a merge.
    solved: bool = False
    # Why git cannot tell the task's changes from those of others.
    unread: str | None = None

    @property
    def changed(self) -> bool:
        """The task changed something, or git could not tell."""
        return self.differs is not False

    @property
    def code(self) -> bool:
        """The task changed code, or git could not tell."""
        return self.changed if self.unread else any(not _is_text(path) for path in self.paths)


def _own_changes(ctx: _Ctx, base: str, head: str, base_branch: str | None) -> _Own:
    """What the task changed between ``base``, a reviewed head, and ``head``, the ledger left out.

    The commits of the branch's first-parent line, a merge of ``base_branch`` counting only for what was solved by hand in
    it: git merges the two sides again and shows the difference. Without a merge, that is the plain diff. ``--sparse``:
    given a path, ``git log`` leaves out a merge that kept one side whole, and what it dropped would go unseen. A merge
    is one of the base when its other side is in the base as last fetched: nothing is fetched here.
    """
    plain = vcs._diff_args(ctx, base, head)

    def unread(why: str) -> _Own:
        rc = vcs._git(ctx.root, "diff", "--quiet", base, head, "--", ".", *ctx.excludes).returncode
        return _Own(plain, {0: False, 1: True}.get(rc), unread=why)

    ancestor = vcs._git(ctx.root, "merge-base", "--is-ancestor", base, head).returncode
    if ancestor != 0:
        return unread("base not an ancestor" if ancestor == 1 else "base unknown")
    listed = vcs._git(ctx.root, "rev-list", "--first-parent", "--parents", f"{base}..{head}").stdout
    commits = [line.split() for line in listed.splitlines()]
    if commits and commits[-1][1:2] != [base]:
        return unread("the last reviewed head was merged into the branch")
    merges = [commit for commit in commits if len(commit) > 2]
    for _merge, _first, *others in merges:
        if base_branch is None:
            return unread("a merge since the last round, whose base was not recorded")
        in_base = ("merge-base", "--is-ancestor", others[0], f"refs/remotes/origin/{base_branch}")
        if len(others) > 1 or vcs._git(ctx.root, *in_base).returncode != 0:
            return unread("a merge since the last round that is not one of the base")

    def args(*options: str) -> list[str]:
        if not merges:
            return vcs._diff_args(ctx, base, head, *options)
        shown = ("--first-parent", "--sparse", "--remerge-diff", "--reverse", "--no-show-signature", "--format=")
        return ["log", *shown, *options, f"{base}..{head}", "--", ".", *ctx.excludes]

    numbers = ("--numstat", "--no-renames", "-z")
    counted = vcs._git(ctx.root, *args(*numbers))
    by_hand: set[str] = set()  # the files solved by hand in the merges
    if merges:
        solved = vcs._git(ctx.root, *args("--merges", *numbers))
        named = ("--merges", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/")
        patch = vcs._git(ctx.root, "-c", "core.quotePath=true", *args(*named))
        if solved.returncode != 0 or patch.returncode != 0:
            return unread("this git cannot tell what a merge since the last round changed")
        by_hand = {path for path, _lines in _counts(solved.stdout)} | set(_kept_conflicts(patch.stdout))
    if counted.returncode != 0:
        return unread("this git cannot tell what changed since the last round")
    counts = _counts(counted.stdout)
    return _Own(
        args(),
        differs=bool(counts or by_hand),
        paths=tuple(sorted(by_hand.union(path for path, _lines in counts))),
        code_lines=sum(lines for path, lines in counts if not _is_text(path) and not _is_test(path)),
        test_lines=sum(lines for path, lines in counts if not _is_text(path) and _is_test(path)),
        merged=bool(merges),
        solved=any(not _is_text(path) for path in by_hand),
    )


def _counts(numstat: str) -> list[tuple[str, int]]:
    """Each file of git's ``--numstat -z``, with the lines added and removed in it: none are counted in a binary file."""
    entries = (entry.split("\t", 2) for entry in numstat.split("\0") if entry)
    return [(path, sum(int(n) for n in (added, removed) if n.isdigit())) for added, removed, path in entries]


def _kept_conflicts(patch: str) -> Iterator[str]:
    """The files of a merge's ``patch`` that were in conflict. One solved by keeping what git had left in the tree changes
    no line: a file that one side deleted, a binary one, a submodule. The counts of git do not hold it, and the lines
    ``remerge …`` under its header, the only ones of a patch that open so, are its one trace."""
    header = ""
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            header = line.removeprefix("diff --git ")
        elif line.startswith("remerge CONFLICT"):
            yield _path_of(header)


def _path_of(header: str) -> str:
    """The path of a header ``a/<path> b/<path>``, each side between quotes and escaped when git quotes it; the header
    itself, which is no text, when its two sides differ."""
    half = len(header) // 2
    first, second = header[:half], header[half + 1 :]
    if first.startswith('"'):
        first, second = (
            side[1:-1].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")
            for side in (first, second)
        )
    return first[2:] if first[2:] == second[2:] else header


def _since_last_round(ctx: _Ctx, data: dict[str, Any], head: str) -> _Own:
    """What the task changed since the head of the last round."""
    last = data["rounds"][-1]
    return _own_changes(ctx, last["head"], head, last.get("base_branch"))


def _reworks_tests(ctx: _Ctx, head: str, base_branch: str | None) -> bool:
    """Whether the task reworks tests, whose lines then count as code: its story says so, or all the code that its pull
    request changes up to ``head`` is tests. ``base_branch``: the PR's base, as the last round recorded it. True when
    git cannot give the paths of the pull request."""
    if _REWORK_RE.search(_story(ctx)):
        return True
    try:
        merge_base = vcs._merge_base(ctx, head, base_branch or vcs._pr_base(ctx))
    except LedgerError:
        return True
    changed = vcs._git(ctx.root, *vcs._diff_args(ctx, merge_base, head, "--name-only", "--no-renames", "-z"))
    if changed.returncode != 0:
        return True
    code = [path for path in changed.stdout.split("\0") if path and not _is_text(path)]
    return bool(code) and all(_is_test(path) for path in code)
