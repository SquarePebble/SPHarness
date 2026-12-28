#!/usr/bin/env python3
"""Deterministic review-finding ledger.

The implement agents (``sph-implement-task``, ``sph-implement-setup-task``)
run the review loop on their own PR and record every finding, decision
and state change of its rounds in
``docs/stories/<prefix>-<N>.review_ledger.json`` through this script — the
single writer. Every subcommand takes ``--issue N [--root PATH]`` and
prints JSON.

The loop, one command per step:

- ``next-round`` says what to do next (``action``), with the findings to
  fix or the question to ask;
- ``start-round`` syncs the branch with origin, opens a round, names
  its reviewers (``roster``, kept in the round) and writes the prompt of
  each, the round's ``brief``;
- ``consolidate`` keys the merged reviewer findings and writes the
  finding verifier's prompt and input files; ``missing``: the reviewers
  of the round that gave no report;
- ``add`` records the verifier's answer (``--fallback``: no answer), then
  does what ``triage`` does;
- ``triage`` applies the default decisions, and closes the round when none
  is left to the user; ``set`` records the user's —
  on an open finding, or a change of an accepted one or of one that the
  user decided;
- ``close-round`` commits the round; ``--fixed`` names the accepted
  findings whose fix is committed, the only ones that a stop of the loop
  counts as done (``--fixed-late``: a fix made after the last round of a
  factory loop, that no review read);
- ``cap`` records the user's stop, at any moment (``--decision finish``),
  one more round at the cap (``extend``), or the end of a factory loop's
  unreviewed fix (``fixed``); its own ``--fixed`` names the fixes that no
  ``close-round`` named;
- ``followups`` lists what the loop leaves behind, ``followup`` files one
  as a linked issue or drops it;
- ``finish`` commits, pushes and posts the PR comment, or updates it;
- ``show`` prints the ledger.

``run_reviewers.py --round`` runs the first four of a round
(:func:`answer`). ``add``, ``triage``, ``close-round`` and ``cap`` give, in
``next``, the answer of ``next-round`` once they are done: ``null`` while a
finding of the round waits for the user. What fails once the round or the
decision is recorded, a commit or ``next-round`` itself, is in ``next``,
whole, and the command exits 0.

Convergence: from round 3 on only a ``must-fix`` is fixed or asked
about, and a fix that the user chose and that a check finds missing,
whatever its severity: it is made again without asking, but for a new
question on it. From round 3 on too, reviewers read a fix only when it is
a serious one (a ``must-fix``, or a finding that is grave if true and that
the user has fixed) or a large one (``LARGE_FIX_LINES``; the lines of tests
count in a rework of tests alone, :func:`_reworks_tests`); any other fix, one
that touches no code included, opens a ``check`` round — the verifier alone,
no reviewer. The round cap is extended only while a fix is waiting.

What a round reads after round 1, and what opens one, is what the task
itself changed since the last round (:func:`_own_changes`): a merge of the
base counts only for what was solved by hand in it. Once a round leaves
nothing to fix, only new code of the task opens another; the comment on the
pull request says what no round read. When git cannot tell the task's
changes apart, the round is full.

A breach of a principle of the project, told by its title (``Principle:``,
after an optional ``[discuss] ``), is always the user's: ``add`` refuses a
verified answer that would fix, skip or settle it without asking them, or
hide it behind another finding. The fix that they chose is made again like
any other when a check finds it missing. A breach has no follow-up: a stop of the loop is
refused until the user decided about one still to fix, and the answer to a question that
names it (``ask-user``) records it as kept.

The lane: ``start-round`` records the task's lane in the ledger
(``"lane"``) when it opens round 1 from the issue's labels. A factory
lane (``*-factory``) has a shorter loop: round 1, then at most a
``check`` round 2 of round 1's must-fix fixes; the fixes left at the end
of the reviews are made with no further review (``fix-then-finish``,
then ``cap --decision fixed``, refused until each one is named as
fixed), and code committed after the last round is not reviewed — CI
judges it. A review that the user asks for (``--force-full``) is served all
the same. A ledger without a lane follows the product rules.

Round lifecycle = git: a *finished* round has the ledger clean vs
``HEAD``; a *started* round has it dirty (or untracked) with >= 1 round
— or, after the last round was recorded, holds decisions or follow-up
records not yet committed.

Exit codes: 0 ok; 1 invalid input / transition / unknown ID / not a repo
/ wrong lifecycle state / a git or GitHub call failed (argparse errors
too); 2 corrupt ledger, project settings that cannot give the prefix
or the base (``bad project settings``, or ``directory not found`` for a
``--root`` that does not exist, its line on stderr), or an unexpected
error of a command, a write that failed included (``unexpected error``,
its ``detail``, the traceback on stderr). On exit 1/2 stdout
carries ``{"error": "...", ...}``, with a ``hint`` when the next step is
known.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import shlex
import subprocess
import sys
import traceback
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, NoReturn

import change_set  # type: ignore[import-not-found]
import create_issue  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

from utils import IssueReadError, atomic_write, read_issue  # type: ignore[import-not-found]

VERSION = 1
DIFF_CAP = 200
SEVERITIES = ("must-fix", "should-fix", "nice-to-have")
_SEV_RANK = {"nice-to-have": 0, "should-fix": 1, "must-fix": 2}
VERDICTS = ("CONFIRMED", "PLAUSIBLE", "REFUTED")
RELATION_KINDS = ("NEW", "DUPLICATE", "REOPENS", "FLIP-FLOP")
CHECK_STATUSES = ("RESOLVED", "STILL-PRESENT")
AUTO = "auto"
MAX_REVIEW_ROUNDS = 4
# From round 3 on, a fix of ordinary findings that changes more lines of code than this, tests left out, has reviewers.
LARGE_FIX_LINES = 100
# The last round of a factory task: round 1, then the check of its must-fix fixes.
FACTORY_ROUNDS = 2
# Reviewers whose findings are about the story or the PR, or about a written
# rule or the existing code, not a runtime input.
SCENARIO_EXEMPT = frozenset({"sph-review-acceptance-auditor", "sph-review-regression-proof", "sph-review-fit-auditor"})
# A breach of a principle of the project (``docs/product/principles.md``), told by the start of its title as a
# pre-existing bug and an altitude finding are. The case and the spacing are free: a guard is not lost to a typo.
_BREACH_RE = re.compile(r"\s*(\[discuss\]\s*)?principle\s*:", re.IGNORECASE)
_KEEP_BREACH = "keep it: the principle is knowingly broken here"
_TOP_KEYS = frozenset({"mode", "checks", "findings"})
_TOP_OPTIONAL = frozenset({"dropped"})
_CHECK_KEYS = frozenset({"ref", "status", "evidence"})
_CONSOLIDATED_KEYS = ("key", "source", "severity", "where", "title")
_FINDING_KEYS = frozenset({*_CONSOLIDATED_KEYS, "verdict", "graded", "evidence", "reproduces_when", "relation", "note"})
_FINDING_OPTIONAL = frozenset({"needs_user", "grave_if_true", "settled"})
_RELATION_KEYS = frozenset({"kind", "ref"})
_RETARGET = (
    "reported_severity",
    "severity_action",
    "severity",
    "where",
    "verdict",
    "evidence",
    "reproduces_when",
    "note",
    "needs_user",
    "grave_if_true",
    "settled",
)
# The flags a round can be opened with; stored on the round so an interrupted
# round is redone as it was asked for.
ROUND_FLAGS = ("force-full", "fixed-no-commit")
_WHERE_RE = re.compile(r"^(?P<path>[^\s:]+)(:\d+(-\d+)?)?$")
_LIVE = ("accepted", "resolved")
_GH_ERRORS = (issue_links.LinkError, OSError, subprocess.SubprocessError)
_SCRIPT = "python SPHarness/scripts/review_ledger.py"


class LedgerError(Exception):
    """An exit-1/2 condition; ``payload`` is printed as JSON."""

    def __init__(self, code: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.payload = {"error": message, **extra}


def _fail(message: str, **extra: Any) -> NoReturn:
    raise LedgerError(1, message, **extra)


@dataclass
class _Ctx:
    root: Path
    issue: int
    # The branches the loop never runs on — main, master and the project's setting base_branch.
    protected: frozenset[str]
    # The command's input.
    read: Callable[[], str] = lambda: sys.stdin.read()

    @property
    def rel(self) -> str:
        return task_names.names().ledger_path(self.issue)

    @property
    def path(self) -> Path:
        return self.root / self.rel

    @property
    def excludes(self) -> list[str]:
        return [f":(exclude){self.rel}"]

    @property
    def folder(self) -> Path:
        return review_folder(self.root, self.issue)

    def prompt(self, agent: str) -> Path:
        return prompt_file(self.folder, agent)

    def report(self, agent: str) -> Path:
        return report_file(self.folder, agent)


def review_folder(root: Path, issue: int) -> Path:
    """The folder of the task's review, created. It ignores itself, so the worktree stays clean."""
    folder = root / task_names.names().review_dir(issue)
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder.parent / ".gitignore", "*\n")
    return folder


def prompt_file(folder: Path, agent: str) -> Path:
    """The file of ``agent``'s prompt in the review ``folder``."""
    return _in(folder / "prompts", agent)


def report_file(folder: Path, agent: str) -> Path:
    """The file of ``agent``'s report in the review ``folder``."""
    return _in(folder / "reports", agent)


def _in(folder: Path, agent: str) -> Path:
    folder.mkdir(exist_ok=True)
    return folder / f"{agent}.md"


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """``git <args>``: a byte that is not UTF-8 is replaced, for git gives those of a file as they are."""
    return change_set.run(["git", *args], cwd=str(root))


def _gh(ctx: _Ctx, *args: str, stdin: str | None = None) -> str:
    """The stdout of ``gh <args>`` run in the worktree; exit 1 when it fails."""
    try:
        proc = subprocess.run(
            ["gh", *args], cwd=str(ctx.root), capture_output=True, text=True, check=False, input=stdin
        )
    except OSError as exc:
        raise LedgerError(1, f"gh {args[0]} {args[1]} could not run", detail=str(exc)) from exc
    if proc.returncode != 0:
        _fail(f"gh {args[0]} {args[1]} failed", detail=proc.stderr.strip())
    return proc.stdout


def resolve_root(arg: str | None) -> Path:
    try:
        return project_settings.toplevel_of(Path(arg or "."))
    except (subprocess.CalledProcessError, OSError) as exc:
        raise LedgerError(1, "not a git repo") from exc


# --- storage seam -----------------------------------------------------------


def load(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else None
    except UnicodeDecodeError as exc:
        raise LedgerError(2, "corrupt ledger: not valid UTF-8", path=str(path)) from exc
    return _parsed(text, path)


def _parsed(text: str | None, path: Path) -> dict[str, Any]:
    """The ledger that ``text`` holds, an empty one for ``None``; ``path`` names it in an error."""
    if text is None:
        return {"version": VERSION, "rounds": [], "findings": []}
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LedgerError(2, "corrupt ledger: invalid JSON", path=str(path)) from exc
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise LedgerError(2, "corrupt ledger: missing or unsupported version", path=str(path))
    if not isinstance(data.get("rounds"), list) or not isinstance(data.get("findings"), list):
        raise LedgerError(2, "corrupt ledger: rounds/findings must be lists", path=str(path))
    return data


def save(path: Path, data: dict[str, Any]) -> None:
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# --- lifecycle ----------------------------------------------------------------


def _dirty(ctx: _Ctx) -> bool:
    return bool(_git(ctx.root, "status", "--porcelain", "--untracked-files=all", "--", ctx.rel).stdout.strip())


def _other_changes(ctx: _Ctx) -> list[str]:
    """The paths the worktree changes besides the ledger (untracked files included)."""
    status = _git(ctx.root, "status", "--porcelain", "--untracked-files=all", "--", ".", *ctx.excludes).stdout
    return [line[3:] for line in status.splitlines() if line.strip()]


def _commit_ledger(ctx: _Ctx, message: str) -> bool:
    """Commit the ledger alone when it differs from ``HEAD``; ``False`` when there was nothing to commit."""
    if not _dirty(ctx):
        return False
    for args in (("add", "--", ctx.rel), ("commit", "-q", "-m", message, "--", ctx.rel)):
        proc = _git(ctx.root, *args)
        if proc.returncode != 0:
            _fail("the ledger could not be committed", detail=proc.stderr.strip())
    return True


def _branch(ctx: _Ctx) -> str:
    """The branch under review. The loop commits and pushes it, so it is never the default branch."""
    branch = _git(ctx.root, "branch", "--show-current").stdout.strip()
    if not branch:
        _fail("no current branch (detached HEAD)")
    if branch in ctx.protected:
        _fail(f"the review loop runs on a task branch, not on `{branch}`")
    return branch


def _push(ctx: _Ctx) -> None:
    push = _git(ctx.root, "push", "--quiet", "origin", _branch(ctx))
    if push.returncode != 0:
        _fail("git push failed", detail=push.stderr.strip())


def _sync(ctx: _Ctx) -> str:
    """Make origin and the local branch one commit, and return it.

    The reviewers and the verifier read the worktree, and the PR shows
    origin: a round is opened only when both are the commit under review.
    A local branch that is ahead (the ledger commit of a round, a fix) is
    pushed; one that is behind or has diverged is the user's to settle.
    """
    other = _other_changes(ctx)
    if other:
        _fail(
            "the worktree has uncommitted changes besides the ledger",
            files=other,
            hint="ask the user to commit or stash them, then run next-round again",
        )
    branch = _branch(ctx)
    fetch = _git(ctx.root, "fetch", "--quiet", "origin", branch)
    if fetch.returncode != 0:
        _fail("git fetch failed", detail=fetch.stderr.strip())
    local, remote = _commit_sha(ctx, "HEAD"), _commit_sha(ctx, "FETCH_HEAD")
    if local == remote:
        return local
    if _git(ctx.root, "merge-base", "--is-ancestor", remote, local).returncode == 0:
        _push(ctx)
        return local
    if _git(ctx.root, "merge-base", "--is-ancestor", local, remote).returncode == 0:
        _fail("the local branch is behind origin", hint="run `git pull --ff-only`, then next-round again")
    _fail("the local branch and origin have diverged", hint="ask the user how to reconcile them")


def _task_axes(issue: int) -> dict[str, str]:
    """The task's ``kind``, ``target`` and ``lane``, from its issue's labels; exit 1 when they cannot be read."""
    try:
        labels = read_issue(issue)["labels"]
    except IssueReadError as exc:
        raise LedgerError(1, f"the labels of issue #{issue} could not be read", detail=str(exc)) from exc
    axes = targets.parse_axes(labels)
    if not axes["lane"]:
        _fail(f"issue #{issue} does not declare its lane: one kind:* and one target:* label", labels=labels)
    return axes


def _committed_unfinished(data: dict[str, Any]) -> list[str]:
    """IDs still ``open`` in a ledger whose last round was added."""
    if not data["rounds"] or not data["rounds"][-1].get("added"):
        return []
    return [f["id"] for f in data["findings"] if f["state"] == "open"]


def _require_started(
    ctx: _Ctx, data: dict[str, Any], *, added: bool, recover: bool = False, reopen: bool = False
) -> dict[str, Any]:
    """The started round. ``recover`` (``set`` only) also accepts a *committed
    unfinished* round — a clean ledger whose last round still has ``open``
    findings — so the CLI itself can decide them. ``reopen`` (``set`` on a
    decided finding) accepts any recorded round, a committed one included."""
    if not data["rounds"] or not (reopen or _dirty(ctx) or (recover and _committed_unfinished(data))):
        _fail("no started round (run start-round first)")
    last = data["rounds"][-1]
    if bool(last.get("added")) is not added:
        state = "already added" if last.get("added") else "not added yet"
        _fail(f"findings {state} for round {last['n']}")
    return last


def _note(fid_round: int, state: str | None, to: str, note: str) -> dict[str, Any]:
    return {"round": fid_round, "from": state, "to": to, "note": note}


# --- start-round --------------------------------------------------------------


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
    plain = _diff_args(ctx, base, head)

    def unread(why: str) -> _Own:
        rc = _git(ctx.root, "diff", "--quiet", base, head, "--", ".", *ctx.excludes).returncode
        return _Own(plain, {0: False, 1: True}.get(rc), unread=why)

    ancestor = _git(ctx.root, "merge-base", "--is-ancestor", base, head).returncode
    if ancestor != 0:
        return unread("base not an ancestor" if ancestor == 1 else "base unknown")
    listed = _git(ctx.root, "rev-list", "--first-parent", "--parents", f"{base}..{head}").stdout
    commits = [line.split() for line in listed.splitlines()]
    if commits and commits[-1][1:2] != [base]:
        return unread("the last reviewed head was merged into the branch")
    merges = [commit for commit in commits if len(commit) > 2]
    for _merge, _first, *others in merges:
        if base_branch is None:
            return unread("a merge since the last round, whose base was not recorded")
        in_base = ("merge-base", "--is-ancestor", others[0], f"refs/remotes/origin/{base_branch}")
        if len(others) > 1 or _git(ctx.root, *in_base).returncode != 0:
            return unread("a merge since the last round that is not one of the base")

    def args(*options: str) -> list[str]:
        if not merges:
            return _diff_args(ctx, base, head, *options)
        shown = ("--first-parent", "--sparse", "--remerge-diff", "--reverse", "--no-show-signature", "--format=")
        return ["log", *shown, *options, f"{base}..{head}", "--", ".", *ctx.excludes]

    numbers = ("--numstat", "--no-renames", "-z")
    counted = _git(ctx.root, *args(*numbers))
    by_hand: set[str] = set()  # the files solved by hand in the merges
    if merges:
        solved = _git(ctx.root, *args("--merges", *numbers))
        named = ("--merges", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/")
        patch = _git(ctx.root, "-c", "core.quotePath=true", *args(*named))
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
        merge_base = _merge_base(ctx, head, base_branch or _pr_base(ctx))
    except LedgerError:
        return True
    changed = _git(ctx.root, *_diff_args(ctx, merge_base, head, "--name-only", "--no-renames", "-z"))
    if changed.returncode != 0:
        return True
    code = [path for path in changed.stdout.split("\0") if path and not _is_text(path)]
    return bool(code) and all(_is_test(path) for path in code)


def open_round(root: Path, issue: int) -> dict[str, Any] | None:
    """The round that was started and never recorded, when the worktree still is the commit that it reviews: another
    script may go on with it. ``None`` when a round is to be started, or when ``start-round`` has something to refuse,
    a round whose roster was not kept included."""
    ctx = _Ctx(root, issue, frozenset())
    data = _working_copy(ctx)
    last = data["rounds"][-1] if data is not None and data["rounds"] else None
    if last is None or last.get("added") or "roster" not in last or not _dirty(ctx) or _other_changes(ctx):
        return None
    return last if last["head"] == _commit_sha(ctx, "HEAD") else None


# The routing lives in one place — ``next-round`` (it sends an open finding
# to ``triage``); the hint only points there.
_RECOVERY_HINT = "run `review_ledger.py next-round` and do the action it returns"


def _roster(bug_product: bool, mode: str, n: int) -> list[str]:
    """The reviewers of round ``n``; the bug × product lane has its own.

    The fit auditor runs in round 1 only: its findings are should-fix by
    design, fixed in round 1.
    """
    hunters = ["sph-review-edge-case-hunter", "sph-review-correctness-hunter"]
    if mode == "check":
        return []
    if mode == "delta":
        return hunters
    fit = ["sph-review-fit-auditor"] if n == 1 else []
    return [*hunters, *fit, "sph-review-regression-proof" if bug_product else "sph-review-acceptance-auditor"]


def _factory(data: dict[str, Any]) -> bool:
    """The ledger's recorded lane is a factory one; a ledger without a lane follows the product rules."""
    lane = data.get("lane")
    return isinstance(lane, str) and lane.endswith("-factory")


def _committed_copy(ctx: _Ctx) -> dict[str, Any] | None:
    """The ledger at ``HEAD``, or ``None`` when there is none or it does not read as one."""
    proc = _git(ctx.root, "show", f"HEAD:{ctx.rel}")
    if proc.returncode != 0:
        return None
    try:
        committed = json.loads(proc.stdout)
    except ValueError:
        return None
    if not isinstance(committed, dict) or not isinstance(committed.get("findings"), list):
        return None
    return committed


def _recovery_copy(ctx: _Ctx) -> dict[str, Any] | None:
    """The dirty working ledger when it holds uncommitted recovery decisions, else ``None``.

    Recovery: the ledger at ``HEAD`` is a committed-unfinished
    round and the working copy is that same round with ``set`` decisions on
    top — it loads and its ``rounds`` equal the committed ones (``set``
    changes findings only). Anything else — deleted, corrupt, or another
    shape — is an ordinary unfinished copy and is discarded.
    """
    committed, working = _committed_copy(ctx), _working_copy(ctx)
    if committed is None or working is None:
        return None
    if committed.get("rounds") != working["rounds"] or not _committed_unfinished(committed):
        return None
    return working


def _commit_sha(ctx: _Ctx, rev: str) -> str:
    """Full SHA of ``rev`` — exit 1 on an unknown commit (never passed raw to git diff)."""
    proc = _git(ctx.root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
    if proc.returncode != 0:
        _fail("unknown commit", head=rev)
    return proc.stdout.strip()


def _working_copy(ctx: _Ctx) -> dict[str, Any] | None:
    """The ledger as it is on disk, or ``None`` when it does not load."""
    try:
        return load(ctx.path)
    except LedgerError:
        return None


def _pr_base(ctx: _Ctx) -> str:
    """The pull request's base branch; exit 1 when it cannot be read."""
    return _gh(ctx, "pr", "view", "--json", "baseRefName", "--jq", ".baseRefName").strip()


def _merge_base(ctx: _Ctx, head: str, branch: str) -> str:
    """The commit where ``head`` left ``branch``, the PR's base, fetched first; exit 1 when the base cannot be read.

    The same ``head`` gives the same commit even when the base moved on, so a
    round's brief and the verifier's diff are one text with nothing stored.
    """
    fetch = _git(ctx.root, "fetch", "--quiet", "origin", f"refs/heads/{branch}")
    if fetch.returncode != 0:
        _fail(f"git fetch of the PR's base {branch} failed", detail=fetch.stderr.strip())
    proc = _git(ctx.root, "merge-base", _commit_sha(ctx, "FETCH_HEAD"), head)
    if proc.returncode != 0:
        _fail(f"the PR's base {branch} and {head} have no common commit", detail=proc.stderr.strip())
    return proc.stdout.strip()


def _diff_args(ctx: _Ctx, base: str, head: str, *options: str) -> list[str]:
    """``git`` arguments of the diff ``base..head``, the ledger left out."""
    return ["diff", *options, f"{base}..{head}", "--", ".", *ctx.excludes]


def _pr_diff_args(ctx: _Ctx, merge_base: str, head: str) -> list[str]:
    """``git`` arguments of the whole PR's diff. No limit of size, unlike GitHub's; a deleted file is one header."""
    return _diff_args(ctx, merge_base, head, "--irreversible-delete")


def _brief(
    ctx: _Ctx, rnd: dict[str, Any], own: _Own | None, merge_base: str, roster: list[str], first_head: str
) -> str:
    """What every reviewer of the round is told — the same text for all of them. ``own``: what a delta round reads."""
    whole = shlex.join(["git", *_pr_diff_args(ctx, merge_base, rnd["head"])])
    deleted = f"a deleted file shows by its name alone, read it with `git show {merge_base}:<path>`"
    if own is None:
        diff = [f"Diff to review: `{whole}`", f"In that diff, {deleted}."]
    else:
        diff = [f"Diff to review: `{shlex.join(['git', *own.args])}`", f"Diff of the whole PR: `{whole}` ({deleted})."]
        if own.merged:
            diff.append(
                "The base was merged since the last round: the diff to review holds the task's own commits and the "
                "conflicts solved by hand. The conflict markers that it shows as removed are git's, not the code's."
            )
    lines = [
        f"Review round {rnd['n']} ({rnd['mode']}) of {task_names.names().ref(ctx.issue)}, head {rnd['head']}.",
        *diff,
        f"Story: {task_names.names().story_path(ctx.issue)}",
        f"Ignore {ctx.rel}: it is review bookkeeping, not code.",
    ]
    if "sph-review-regression-proof" in roster:
        # Everything changed after round 1 is a review fix: the regression-proof
        # reviewer does not hold it against the diagnosis's file list.
        names = _git(ctx.root, "diff", "--name-only", f"{first_head}..{rnd['head']}").stdout.split()
        lines.append("Explained files (changed by review fixes): " + ", ".join(sorted({ctx.rel, *names})))
    return "\n".join(lines)


def _discard_the_round(ctx: _Ctx) -> None:
    """Put the ledger back as it is at ``HEAD``, without the round that was started and never recorded."""
    if _git(ctx.root, "cat-file", "-e", f"HEAD:{ctx.rel}").returncode == 0:
        restore = _git(ctx.root, "checkout", "HEAD", "--", ctx.rel)
    else:
        restore = _git(ctx.root, "rm", "-q", "--cached", "--ignore-unmatch", "--", ctx.rel)
        if restore.returncode == 0:
            ctx.path.unlink(missing_ok=True)
    if restore.returncode != 0 or _dirty(ctx):
        _fail("could not discard the unfinished round", stderr=restore.stderr.strip())


def _refuse_a_round_committed_early(data: dict[str, Any], **common: Any) -> None:
    """A round committed by hand between ``start-round`` and ``add``: stop, never loop on it (``no-change``) nor stack a
    new round on top of it. The caller discarded a round that is started and not committed."""
    rounds = data["rounds"]
    if rounds and not rounds[-1].get("added"):
        _fail(
            f"round {rounds[-1]['n']} was committed before its findings were recorded",
            round=rounds[-1]["n"],
            hint="hand-made state: remove that round from the ledger's history (revert its commit), then run next-round",
            **common,
        )


def _is_serious(f: dict[str, Any]) -> bool:
    """Whether the fix of the accepted finding ``f`` is a serious one: a ``must-fix``, or a finding that would be one if
    it were true, which only the user has fixed. The question set aside holds that mark when the fix is made again."""
    return f["severity"] == "must-fix" or any(
        bool(asked.get("grave_if_true")) for asked in (f, f.get("question") or {})
    )


def _round_mode(
    data: dict[str, Any], own: _Own, flags: set[str], reworks_tests: Callable[[], bool]
) -> tuple[str, str | None] | None:
    """The mode of the round after the last one, and why; ``None`` when there is nothing to review.

    From round 3 on, reviewers read a fix only where they find something: after a serious fix, or a large one, or beside a
    conflict with the base solved by hand in code. The verifier alone checks the others, in a ``check`` round. Once a
    round is clean, a round reads the task's own code. ``reworks_tests`` (:func:`_reworks_tests`) is asked only when the
    lines of the tests decide.
    """
    accepted = [f for f in data["findings"] if f["state"] == "accepted"]
    declared = "fixed without a commit" if "fixed-no-commit" in flags else None
    if "force-full" in flags:
        return "full", declared or "forced"
    to_review = (own.changed or declared) if accepted else own.code
    if not to_review:
        return None
    if _factory(data):
        # Round 2 of a factory task (the only one ``_refuse_a_factory_round`` lets through) checks round 1's fixes.
        return "check", "factory task: the verifier checks round 1's fixes"
    if accepted and data["rounds"][-1]["n"] == 1:
        return "full", declared
    if own.unread:
        return "full", declared or own.unread
    if not accepted:
        return "delta", declared
    if not own.code:
        return "check", declared or "text-only change"
    if any(_is_serious(f) for f in accepted):
        return "delta", declared
    if own.solved:
        return "delta", declared or "a conflict solved by hand"
    with_tests = own.code_lines + own.test_lines
    if own.code_lines > LARGE_FIX_LINES or (with_tests > LARGE_FIX_LINES and reworks_tests()):
        return "delta", declared or "large fixes"
    return "check", declared or "ordinary fixes"


def cmd_start_round(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    head = _sync(ctx)
    discarded = False
    interrupted: bytes | None = None  # the ledger of the unfinished round this call discards
    flags = {name for name, given in zip(ROUND_FLAGS, (args.force_full, args.fixed_no_commit), strict=True) if given}
    working = _recovery_copy(ctx) if _dirty(ctx) else None
    if working is not None:
        _fail(
            f"round {working['rounds'][-1]['n']} committed unfinished; recovery decisions are not committed yet",
            round=working["rounds"][-1]["n"],
            open=[f["id"] for f in working["findings"] if f["state"] == "open"],
            changed_since_round=_since_last_round(ctx, working, head).changed,
            hint=_RECOVERY_HINT,
            discarded=False,
        )
    if _dirty(ctx):
        pending = _working_copy(ctx)
        if pending is not None and not pending["rounds"] and _is_closed(pending):
            _fail("the end of the loop is recorded but not committed", hint=_RECOVERY_HINT, discarded=False)
        if pending is not None and pending["rounds"]:
            unfinished = pending["rounds"][-1]
            if unfinished.get("added"):
                # Recorded (and maybe decided, or capped) but not committed: never reset it —
                # ``triage`` finishes that round. Only a round that was started and never
                # recorded is redone.
                _fail(
                    f"round {unfinished['n']} is recorded but not committed",
                    round=unfinished["n"],
                    hint=_RECOVERY_HINT,
                    discarded=False,
                )
            # Redo the interrupted round as it was asked for.
            flags |= {name for name in unfinished.get("flags") or [] if name in ROUND_FLAGS}
            interrupted = ctx.path.read_bytes()
        _discard_the_round(ctx)
        discarded = True
    data = load(ctx.path)
    rounds = data["rounds"]
    common = {"discarded": discarded}
    _refuse_a_round_committed_early(data, **common)
    own = _since_last_round(ctx, data, head) if rounds else None
    if own is not None:
        open_ids = [f["id"] for f in data["findings"] if f["state"] == "open"]
        if open_ids:
            _fail(
                f"round {rounds[-1]['n']} committed unfinished",
                round=rounds[-1]["n"],
                open=open_ids,
                changed_since_round=own.changed,
                hint=_RECOVERY_HINT,
                **common,
            )
    if own is not None and flags == {"force-full"} and not _is_closed(data):
        # A round asked for while the last round's accepted findings are not fixed would only
        # reopen them one round later. A fix that left no commit is declared with
        # --fixed-no-commit, which lifts the refusal. After a ``cap --decision finish`` the
        # user chose to leave them: a later "Review again" is served.
        unfixed = [
            f["id"] for f in data["findings"] if f["state"] == "accepted" and f["decided_round"] == rounds[-1]["n"]
        ]
        if unfixed and not own.changed:
            _fail(
                f"round {rounds[-1]['n']} has accepted findings that are not fixed yet",
                round=rounds[-1]["n"],
                fix=unfixed,
                hint="fix them first (next-round answers fix-then-review); "
                "a fix that left no commit is declared with --fixed-no-commit",
                **common,
            )

    if rounds and _factory(data) and "force-full" not in flags:
        _refuse_a_factory_round(data)

    def new_round(n: int, mode: str, base: str | None, reason: str | None) -> dict[str, Any]:
        # Without a flag the roster follows the task's lane: the one the ledger recorded,
        # else the issue's labels — recorded when they open round 1.
        bug_product = args.bug_product
        if bug_product is None and isinstance(data.get("lane"), str):
            bug_product = data["lane"] == "bug-product"
        elif bug_product is None and mode != "check":
            lane = _task_axes(ctx.issue)["lane"]
            bug_product = lane == "bug-product"
            if n == 1:
                data["lane"] = lane
        roster = _roster(bool(bug_product), mode, n)
        rnd = {
            "n": n,
            "head": head,
            "added": False,
            "mode": mode,
            "flags": [name for name in ROUND_FLAGS if name in flags],
            "roster": roster,
        }
        try:
            # A round with no reviewer does not read the base: it is the one of the round before.
            base_branch = _pr_base(ctx) if roster else rounds[-1].get("base_branch")
            if base_branch:
                rnd["base_branch"] = base_branch
            merge_base = _merge_base(ctx, head, base_branch) if roster else None
            first_head = rounds[0]["head"] if rounds else head
            brief = _brief(ctx, rnd, own if base else None, merge_base, roster, first_head) if merge_base else None
            for report in (ctx.folder / "reports").glob("*.md"):
                report.unlink()  # an earlier round's, never taken for one of this round
            for agent in roster:
                atomic_write(ctx.prompt(agent), f"{brief}\n")
        except LedgerError, OSError:
            # No round is written; the one being redone is put back, or what it was asked for would be lost.
            if interrupted is not None:
                atomic_write(ctx.path, interrupted.decode("utf-8"))
            raise
        rounds.append(rnd)
        save(ctx.path, data)
        return {
            "status": "new",
            **common,
            "round": n,
            "mode": mode,
            "base": base,
            "head": head,
            "reason": reason,
            "roster": roster,
            "brief": brief,
        }

    if own is None:
        return new_round(1, "full", None, None)
    last = rounds[-1]
    chosen = _round_mode(data, own, flags, lambda: _reworks_tests(ctx, head, last.get("base_branch")))
    if chosen is None:
        return {
            "status": "no-change",
            **common,
            "round": last["n"],
            "mode": None,
            "base": None,
            "head": head,
            "reason": None,
            "roster": [],
            "brief": None,
            "hint": "nothing to review on this head: run next-round again",
        }
    mode, reason = chosen
    return new_round(last["n"] + 1, mode, None if mode == "full" else last["head"], reason)


def _accepted_must_fix(data: dict[str, Any], n: int) -> bool:
    """Round ``n`` accepted a must-fix that is still waiting for its fix (or its check)."""
    return any(
        f["state"] == "accepted" and f["decided_round"] == n and f["severity"] == "must-fix" for f in data["findings"]
    )


def _refuse_a_factory_round(data: dict[str, Any]) -> None:
    """By itself, a factory task has a round 2 only to check round 1's must-fix fixes, and never a round 3. A review that
    the user asks for (``--force-full``) is served."""
    hint = "run next-round: a factory task's review ends without another round"
    n = data["rounds"][-1]["n"] + 1
    if n > FACTORY_ROUNDS:
        _fail(f"a factory task has no round {n}: round {FACTORY_ROUNDS} is its last review", hint=hint)
    if not _accepted_must_fix(data, 1):
        _fail("a factory task's round 2 checks round 1's must-fix fixes: round 1 accepted no must-fix", hint=hint)


# --- add: parsing and validation ---------------------------------------------


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            _fail("duplicate key", key=key)
        out[key] = value
    return out


def _keys(obj: Any, allowed: frozenset[str], where: str, optional: frozenset[str] = frozenset()) -> None:
    if not isinstance(obj, dict):
        _fail(f"{where}: expected an object")
    missing = sorted(allowed - obj.keys())
    if missing:
        _fail(f"{where}: missing key", key=missing[0])
    unknown = sorted(obj.keys() - allowed - optional)
    if unknown:
        _fail(f"{where}: unknown key", key=unknown[0])


def _enum(value: Any, allowed: tuple[str, ...], where: str, key: str, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or value not in allowed:
        _fail(f"{where}: bad value for {key}", key=key, value=value)


def _text(value: Any, where: str, key: str, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or not value.strip():
        _fail(f"{where}: {key} must be a non-empty string", key=key)


def _validate(obj: Any, snapshot: dict[str, dict[str, Any]], keys: list[str]) -> None:
    """Refuse the verifier's answer ``obj`` when anything in it is wrong; the fallback object is never read here."""
    _keys(obj, _TOP_KEYS, "object", _TOP_OPTIONAL)
    _enum(obj["mode"], ("verified",), "object", "mode")
    for key in ("checks", "findings"):
        if not isinstance(obj[key], list):
            _fail(f"object: {key} must be a list", key=key)
    dropped = obj.get("dropped", [])
    if not isinstance(dropped, list) or not all(isinstance(d, str) and d.strip() for d in dropped):
        _fail("object: dropped must be a list of non-empty strings", key="dropped")
    if dropped:
        _fail("consolidation dropped findings", dropped=dropped)
    accepted = {fid for fid, f in snapshot.items() if f["state"] == "accepted"}
    seen_refs: set[str] = set()
    for i, check in enumerate(obj["checks"]):
        where = f"checks[{i}]"
        _keys(check, _CHECK_KEYS, where)
        _text(check["ref"], where, "ref")
        if check["ref"] not in accepted:
            _fail(f"{where}: ref is not an accepted finding", key="ref", id=check["ref"])
        if check["ref"] in seen_refs:
            _fail(f"{where}: duplicate check ref", key="ref", id=check["ref"])
        seen_refs.add(check["ref"])
        _enum(check["status"], CHECK_STATUSES, where, "status")
        _text(check["evidence"], where, "evidence")
    if seen_refs != accepted:
        _fail("checks must cover every accepted finding", key="checks", missing=sorted(accepted - seen_refs))
    seen_keys: set[str] = set()
    for i, f in enumerate(obj["findings"]):
        where = f"findings[{i}]"
        _keys(f, _FINDING_KEYS, where, _FINDING_OPTIONAL)
        for key in ("key", "source", "where", "title"):
            _text(f[key], where, key)
        if f["key"] in seen_keys:
            _fail(f"{where}: duplicate finding key", key="key", value=f["key"])
        seen_keys.add(f["key"])
        _enum(f["severity"], SEVERITIES, where, "severity")
        _enum(f["verdict"], VERDICTS, where, "verdict", nullable=True)
        for key in ("evidence", "reproduces_when", "note"):
            _text(f[key], where, key, nullable=True)
        _enum(f["graded"], SEVERITIES, where, "graded")
        needs_user = f.get("needs_user", False)
        for key in _FINDING_OPTIONAL:
            if not isinstance(f.get(key, False), bool):
                _fail(f"{where}: {key} must be a boolean", key=key)
        if f.get("grave_if_true") and f["verdict"] != "PLAUSIBLE":
            _fail(f"{where}: grave_if_true is for a PLAUSIBLE finding only", key="grave_if_true")
        if f.get("settled") and f["note"] is None:
            _fail(f"{where}: a settled finding needs a note: the choice and its alternative", key="settled")
        rel = f["relation"]
        _keys(rel, _RELATION_KEYS, f"{where}.relation")
        _enum(rel["kind"], RELATION_KINDS, f"{where}.relation", "kind")
        if rel["kind"] != "NEW":
            _text(rel["ref"], f"{where}.relation", "ref")
        verified = f["verdict"] is not None
        if verified != (f["evidence"] is not None):
            _fail(f"{where}: evidence must be non-null iff verdict is non-null", key="evidence")
        if f["verdict"] == "REFUTED" and rel["kind"] in ("REOPENS", "FLIP-FLOP"):
            _fail(f"{where}: a REFUTED finding can only relate NEW or DUPLICATE", key="relation")
        if f["verdict"] == "REFUTED" and needs_user:
            _fail(f"{where}: a REFUTED finding cannot need the user", key="needs_user")
        _validate_graded(f, where, verified, snapshot, _still_present(obj))
    if seen_keys != set(keys):
        _fail(
            "findings must cover every consolidated key exactly once",
            key="keys",
            missing=sorted(set(keys) - seen_keys),
            extra=sorted(seen_keys - set(keys)),
        )


def _still_present(obj: dict[str, Any]) -> list[str]:
    """The findings whose fix the checks of the verifier's answer ``obj`` find missing."""
    return [check["ref"] for check in obj["checks"] if check["status"] == "STILL-PRESENT"]


def _is_breach(title: str) -> bool:
    """Whether a finding with this title reports a breach of a principle."""
    return _BREACH_RE.match(title) is not None


def _answered_already(f: dict[str, Any], snapshot: dict[str, dict[str, Any]], still_present: list[str]) -> bool:
    """Whether ``f`` reports again a fix that the user chose and that the check of this round finds missing."""
    target = snapshot.get(f["relation"]["ref"])
    return (
        f["relation"]["kind"] == "REOPENS"
        and target is not None
        and target["id"] in still_present
        and _choice_to_fix(target) is not None
    )


def _validate_breach(
    f: dict[str, Any], where: str, snapshot: dict[str, dict[str, Any]], still_present: list[str]
) -> None:
    """A breach of a principle is the user's decision: refuse an answer that would settle it without asking them.

    It relates only to a finding about the same breach: behind another one
    it would be suppressed, or asked without the principle. Nor is it the
    repeat of a breach that was rejected with no answer of the user. A
    breach that the user chose to fix, reported again because that fix is
    missing, needs no question: they answered it.
    """
    if f.get("settled"):
        _fail(f"{where}: a breach of a principle is never settled without the user", key="settled")
    if f["verdict"] is None:
        _fail(f"{where}: a breach of a principle needs a verdict", key="verdict")
    if f["verdict"] == "CONFIRMED" and f["graded"] != "must-fix":
        _fail(f"{where}: a confirmed breach of a principle must be graded must-fix", key="graded")
    answered = _answered_already(f, snapshot, still_present)
    if f["verdict"] == "CONFIRMED" and not f.get("needs_user") and not answered:
        _fail(f"{where}: a confirmed breach of a principle needs needs_user: true", key="needs_user")
    if f["verdict"] == "PLAUSIBLE" and not f.get("grave_if_true") and not answered:
        _fail(f"{where}: a plausible breach of a principle needs grave_if_true: true", key="grave_if_true")
    kind, target = f["relation"]["kind"], snapshot.get(f["relation"]["ref"])
    if f["verdict"] == "REFUTED" or kind == "NEW" or target is None:
        return
    if not _is_breach(target["title"]):
        _fail(f"{where}: a breach of a principle is NEW: {target['id']} is not about a principle", key="relation")
    if kind == "DUPLICATE" and target["state"] == "rejected" and not _rejected_by_the_user(target):
        _fail(f"{where}: a breach of a principle is NEW: the user never answered {target['id']}", key="relation")


def _validate_graded(
    f: dict[str, Any], where: str, verified: bool, snapshot: dict[str, dict[str, Any]], still_present: list[str]
) -> None:
    """The severity-grid rules of a verified finding (the grid itself is the verifier's)."""
    breach = _is_breach(f["title"])
    if breach:
        _validate_breach(f, where, snapshot, still_present)
    sev, graded = f["severity"], f["graded"]
    if not verified and (sev != "nice-to-have" or graded != "nice-to-have"):
        _fail(f"{where}: a must/should finding needs a verdict", key="verdict")
    if graded == "must-fix" and f["verdict"] != "CONFIRMED":
        _fail(f"{where}: must-fix requires the verdict CONFIRMED", key="graded")
    exempt = breach or f["source"] in SCENARIO_EXEMPT
    if f["reproduces_when"] is None and graded != "nice-to-have" and not exempt:
        _fail(f"{where}: a finding without reproduces_when must be graded nice-to-have", key="graded")


# --- add: reconciliation ------------------------------------------------------


def _effective(el: dict[str, Any]) -> str:
    """The final severity: the verifier's ``graded``; the reported one in a fallback round."""
    return el.get("graded") or el["severity"]


def _severity_action(el: dict[str, Any]) -> str:
    """``keep`` / ``demote`` / ``promote`` — derived by comparing ``graded`` to the reported severity."""
    delta = _SEV_RANK[_effective(el)] - _SEV_RANK[el["severity"]]
    return "keep" if delta == 0 else ("promote" if delta > 0 else "demote")


def _id_num(fid: str) -> int:
    return int(fid[2:])


def _superseder(fid: str, snapshot: dict[str, dict[str, Any]]) -> str | None:
    """The live head of ``fid``'s supersede chain, or ``None``.

    Each hop is the newest FLIP-FLOP finding that refs the current one and
    was accepted (live or itself superseded since); the walk stops at the
    first live one. A cycle or a dead end yields ``None``.
    """
    seen = {fid}
    current = fid
    while True:
        cands = [
            f["id"]
            for f in snapshot.values()
            if f.get("relation")
            and f["relation"]["kind"] == "FLIP-FLOP"
            and f["relation"]["ref"] == current
            and f["state"] in (*_LIVE, "superseded")
        ]
        if not cands:
            return None
        current = max(cands, key=_id_num)
        if current in seen:
            return None
        if snapshot[current]["state"] in _LIVE:
            return current
        seen.add(current)


def _resolve(el: dict[str, Any], snapshot: dict[str, dict[str, Any]]) -> tuple[Any, ...]:
    """Plan for one element: ``(create, effect, relation, note)``, ``(duplicate, ref)`` or ``(target, ref, kind)``."""
    kind, ref = el["relation"]["kind"], el["relation"]["ref"]
    if kind == "NEW":
        return ("create", "new", None, None)

    def down(why: str) -> tuple[Any, ...]:
        return ("create", "new-downgraded", None, f"relation-invalid: {kind} {ref}: {why}")

    target = snapshot.get(ref)
    if target is None:
        return down("unknown ref")
    state = target["state"]
    if kind == "DUPLICATE":
        if state == "open":
            return down("ref is open")
        if _SEV_RANK[_effective(el)] > _SEV_RANK[target["severity"]]:
            if _is_breach(el["title"]) and _rejected_by_the_user(target):
                # The breach the user kept, now proven: asked again as the same finding, their decision first.
                return ("target", ref, "FLIP-FLOP")
            return down("severity escalated")
        return ("duplicate", ref)
    if state == "superseded":
        sup = _superseder(ref, snapshot)
        if sup is None:
            return down("superseded ref has no live superseder")
        return (
            "create",
            "flip-flop",
            {"kind": "FLIP-FLOP", "ref": sup},
            f"redirected: {kind} {ref} is superseded by {sup}",
        )
    if kind == "REOPENS":
        return ("target", ref, "REOPENS") if state in _LIVE else down(f"ref is {state}")
    if state in _LIVE:
        return ("create", "flip-flop", {"kind": "FLIP-FLOP", "ref": ref}, None)
    if state == "rejected" and _rejected_by_the_user(target):
        return ("target", ref, "FLIP-FLOP")
    return down(f"ref is {state} (rejected_by {target['rejected_by']})")


def _retarget(live: dict[str, Any], el: dict[str, Any]) -> str:
    previous = {k: live.get(k, False) for k in _RETARGET}
    live.update(
        {
            "reported_severity": el["severity"],
            "severity_action": _severity_action(el),
            "severity": _effective(el),
            "where": el["where"],
            "verdict": el["verdict"],
            "evidence": el["evidence"],
            "reproduces_when": el["reproduces_when"],
            "note": el["note"],
            "needs_user": el.get("needs_user", False),
            "grave_if_true": el.get("grave_if_true", False),
            "settled": el.get("settled", False),
        }
    )
    return json.dumps(previous, ensure_ascii=False)


def _asks(el: dict[str, Any]) -> bool:
    """Whether the verified finding ``el`` carries a question for the user."""
    return bool(el.get("needs_user") or el.get("grave_if_true"))


def _question_of(f: dict[str, Any]) -> dict[str, Any]:
    """The question that ``f`` carries, to be set aside: its text, its two flags, and the verdict that ``grave_if_true``
    goes with. The choice that a settled finding states is one too: the user answers it by changing it."""
    return {
        "needs_user": bool(f.get("needs_user") or f.get("settled")),
        "grave_if_true": bool(f.get("grave_if_true")),
        "note": f["note"],
        "verdict": f["verdict"],
    }


def _newer_question(f: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """The question that ``f`` carries, to be set aside in the place of the ``old`` one, on the same defect. One that was
    grave if true leaves its mark, with the verdict that goes with it: the fix is still a serious one."""
    question = _question_of(f)
    if old and old["grave_if_true"] and not question["grave_if_true"]:
        question.update(grave_if_true=True, verdict=old["verdict"])
    return question


def _ask_again(f: dict[str, Any], question: dict[str, Any]) -> bool:
    """Put back on ``f`` the ``question`` that the user had answered, its text before what the last report says.

    A finding proven since keeps its verdict: what was grave if true is then asked as an ordinary question, at every
    round. Whether that is the case.
    """
    text, latest = question["note"], f["note"]
    if text and text not in (latest or ""):
        f["note"] = f"{text} — reported again: {latest}" if latest else text
    proven = bool(question["grave_if_true"] and f["verdict"] == "CONFIRMED")
    f["needs_user"] = bool(question["needs_user"] or f["needs_user"] or proven)
    f["grave_if_true"] = question["grave_if_true"] and not proven
    if f["grave_if_true"]:
        f["verdict"] = question["verdict"]
    return proven


def _can_be_asked(severity: str, n: int, lifted: bool) -> bool:
    """Whether a question on a finding of this ``severity`` is asked in round ``n``: from ``LATE_ROUND`` on, on a
    ``must-fix`` only, unless that limit is ``lifted``."""
    return severity == "must-fix" or (severity == "should-fix" and n < LATE_ROUND) or lifted


def _asked_alone(el: dict[str, Any], n: int, lifted: bool) -> bool:
    """Whether the report ``el``, were it the only one on its finding, would be asked to the user in round ``n``."""
    grave = bool(el.get("grave_if_true")) and el["verdict"] == "PLAUSIBLE"
    return grave or (bool(el.get("needs_user")) and _can_be_asked(_effective(el), n, lifted))


def _report_order(el: dict[str, Any] | None) -> tuple[Any, ...]:
    """Which of several reports on one finding is kept: the gravest, then one that carries a question, first the one that
    is grave if true, whose mark says that its fix is a serious one. The rest of the order is their text, so that the
    order in which they came changes nothing."""
    if el is None:
        return ()
    text = json.dumps({key: value for key, value in el.items() if key != "key"}, sort_keys=True)
    return (-_SEV_RANK[_effective(el)], not el.get("grave_if_true"), not _asks(el), text)


def _reconcile(
    data: dict[str, Any], obj: dict[str, Any], snapshot: dict[str, dict[str, Any]], n: int
) -> dict[str, Any]:
    """Apply the verified round ``obj`` to the findings; the effect of each element, by key and by check.

    Of several reports on one finding, the gravest is kept, with the question
    of each other one that would have been asked alone.

    A fix that the user chose and that its check finds missing is written in
    the round: in ``agreed``, to be made again, or in ``asked_again`` when a
    REOPENS brings a new question on it. ``asked_again`` holds every finding
    whose question is asked whatever its severity and the round. The question
    that the user answered is set aside on the finding (``question``): it is
    open again when a stop of the loop ended their answer. A new question on
    the same defect, asked or skipped by default, takes its place and keeps
    its mark ``grave_if_true``. It goes when the finding is reported for
    another defect, once the fix landed.
    """
    rnd = data["rounds"][-1]
    rnd["agreed"], rnd["asked_again"] = [], []
    findings = data["findings"]
    live = {f["id"]: f for f in findings}
    results: dict[str, Any] = {el["key"]: None for el in obj["findings"]}
    creates: list[tuple[dict[str, Any], str, Any, str | None]] = []
    targets: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for el in obj["findings"]:
        plan = _resolve(el, snapshot)
        if plan[0] == "create":
            creates.append((el, plan[1], plan[2], plan[3]))
        elif plan[0] == "duplicate":
            fx = live[plan[1]]
            fx["history"].append(_note(n, fx["state"], fx["state"], f"duplicate: {el['source']} ({el['key']})"))
            results[el["key"]] = {"id": plan[1], "effect": "duplicate"}
        else:
            targets.setdefault(plan[1], []).append((plan[2], el))
    for el, effect, relation, note in creates:
        nxt = max((_id_num(f["id"]) for f in findings), default=0) + 1
        fid = f"F-{nxt:03d}"
        history = [_note(n, None, "open", "added")]
        if note:
            history.append(_note(n, "open", "open", note))
        findings.append(
            {
                "id": fid,
                "round": n,
                "source": el["source"],
                "reported_severity": el["severity"],
                "severity_action": _severity_action(el),
                "severity": _effective(el),
                "where": el["where"],
                "title": el["title"],
                "note": el["note"],
                "verdict": el["verdict"],
                "evidence": el["evidence"],
                "reproduces_when": el["reproduces_when"],
                "needs_user": el.get("needs_user", False),
                "grave_if_true": el.get("grave_if_true", False),
                "settled": el.get("settled", False),
                "relation": relation,
                "state": "open",
                "rejected_by": None,
                "decided_round": None,
                "history": history,
            }
        )
        results[el["key"]] = {"id": fid, "effect": effect}
    checks = {c["ref"]: c for c in obj["checks"]}
    check_results: dict[str, str] = {}
    rank = {"REOPENS": 0, "FLIP-FLOP": 1, "STILL-PRESENT": 2, "RESOLVED": 3}
    for fid in [f for f in snapshot if f in targets or f in checks]:
        fx = live[fid]
        effects: list[tuple[str, dict[str, Any] | None, dict[str, Any] | None]] = [
            (kind, el, None) for kind, el in targets.get(fid, [])
        ]
        if fid in checks:
            effects.append((checks[fid]["status"], None, checks[fid]))
        still = fid in checks and checks[fid]["status"] == "STILL-PRESENT"
        missing, answer_ended = still and _choice_to_fix(fx) is not None, still and _left_since(fx)
        effects.sort(key=lambda e: (rank[e[0]], _report_order(e[1])))
        (kind, el, chk), losers = effects[0], effects[1:]
        before = fx["state"]
        questions = [e[1] for e in effects if e[1] is not None and _asked_alone(e[1], n, missing)]
        others = [str(asked["note"] or asked["title"]) for asked in questions if asked is not el]
        agreed = missing and not questions
        if agreed:
            rnd["agreed"].append(fid)
        elif missing or others:
            rnd["asked_again"].append(fid)
        question = fx.get("question") or (_question_of(fx) if _asks(fx) else None)
        if el is not None:
            previous = _retarget(fx, el)
            fx["state"], fx["rejected_by"] = "open", None
            label = "reopened" if kind == "REOPENS" else "challenged"
            fx["history"].append(
                _note(n, before, "open", f"{label}: {el['source']} ({el['key']}); previous: {previous}")
            )
            results[el["key"]] = {"id": fid, "effect": label}
            if others:
                fx["needs_user"] = True
                fx["note"] = " — also asked: ".join(dict.fromkeys(filter(None, [fx["note"], *others])))
        else:
            assert chk is not None
            fx["state"] = "open" if kind == "STILL-PRESENT" else "resolved"
            fx["history"].append(_note(n, before, fx["state"], f"check {kind}: {chk['evidence']}"))
            check_results[fid] = "reopened" if kind == "STILL-PRESENT" else "resolved"
        if kind == "REOPENS" and not still:
            fx.pop("question", None)  # its fix landed: the finding is about something else now
        elif question and (el is not None or still):
            if answer_ended and not questions and _ask_again(fx, question):
                rnd["asked_again"].append(fid)
            newer = el is not None and (questions or _asks(el))
            fx["question"] = _newer_question(fx, question) if newer else question
        for lkind, lel, _lchk in losers:
            who = f"{lel['source']} ({lel['key']})" if lel is not None else "check"
            fx["history"].append(_note(n, fx["state"], fx["state"], f"merged: {lkind} from {who}, {kind} applied"))
            if lel is not None:
                results[lel["key"]] = {"id": fid, "effect": "merged"}
            else:
                check_results[fid] = "merged"
    return {"findings": results, "checks": check_results}


def _effects(result: dict[str, Any]) -> dict[str, str]:
    """Finding ID → the effect or check result ``add`` computed for it.

    One entry per finding the round touched: the effect that won (a new
    finding, a reopening, a challenge, a check), else ``duplicate``.
    """
    effects: dict[str, str] = {}
    for res in result["findings"].values():
        if res["effect"] not in ("merged", "duplicate"):
            effects[res["id"]] = res["effect"]
    for fid, status in result["checks"].items():
        if status != "merged":
            effects[fid] = status
    for res in result["findings"].values():
        if res["effect"] == "duplicate":
            effects.setdefault(res["id"], "duplicate")
    return effects


def _stdin_json(ctx: _Ctx) -> Any:
    try:
        obj = json.loads(ctx.read(), object_pairs_hook=_pairs)
    except ValueError as exc:
        raise LedgerError(1, f"not JSON: {exc}") from exc
    try:
        json.dumps(obj, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:  # JSON can escape half of a surrogate pair, which no file can hold
        raise LedgerError(1, f"a text of the JSON cannot be written in UTF-8: {exc}") from exc
    return obj


def _with_file_changes(ctx: _Ctx, data: dict[str, Any], head: str) -> dict[str, Any]:
    """``data`` with, on each decided finding, whether its file changed since the decision (``file_changed``).

    A rejected one also says how, in ``diff_since_decision``: the key, in the
    top-level ``diffs``, of the one diff of its file since that round. Whether
    an accepted or resolved one is fixed is read in the code.
    """
    heads = {r["n"]: r["head"] for r in data["rounds"]}
    diffs: dict[str, str] = {}
    for f in data["findings"]:
        since = f.get("decided_round")
        if since is None:
            continue
        m = _WHERE_RE.match(f["where"])
        path = m.group("path") if m else None
        f["file_changed"] = _file_changed(ctx.root, path, heads.get(since), head)
        if f["state"] != "rejected":
            continue
        f["diff_since_decision"] = None
        if f["file_changed"]:
            key = f"{path}@{since}"
            if key not in diffs:
                diffs[key] = _capped_diff(ctx.root, str(path), heads[since], head)
            f["diff_since_decision"] = key
    data["diffs"] = diffs
    return data


def _diff_text(ctx: _Ctx, args: list[str]) -> str:
    """The output of ``git <args>``; exit 1 when it fails — an empty diff would read as "nothing changed"."""
    proc = _git(ctx.root, *args)
    if proc.returncode != 0:
        _fail("git diff failed", detail=proc.stderr.strip())
    return proc.stdout


def _round_diff(ctx: _Ctx, data: dict[str, Any], rnd: dict[str, Any]) -> tuple[str, str]:
    """The diff the round reviews, and in a full round the one of its deleted files, with their old content."""
    head = rnd["head"]
    if rnd.get("mode", "full") != "full":
        before = data["rounds"][-2]
        return _diff_text(ctx, _own_changes(ctx, before["head"], head, before.get("base_branch")).args), ""
    merge_base = _merge_base(ctx, head, rnd.get("base_branch") or _pr_base(ctx))
    return (
        _diff_text(ctx, _pr_diff_args(ctx, merge_base, head)),
        _diff_text(ctx, _diff_args(ctx, merge_base, head, "--diff-filter=D")),
    )


def _write_verifier_input(ctx: _Ctx, data: dict[str, Any], rnd: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    """Write what the finding verifier reads — it has no shell — and return the folder, relative to the root."""
    folder = ctx.folder
    ledger = _with_file_changes(ctx, copy.deepcopy(data), rnd["head"])
    for f in ledger["findings"]:
        f["fix_chosen"] = f["state"] == "accepted" and _choice_to_fix(f) is not None
    about = {
        "issue": ctx.issue,
        "round": rnd["n"],
        "mode": rnd.get("mode", "full"),
        "head": rnd["head"],
        "story": task_names.names().story_path(ctx.issue),
    }
    diff, deleted = _round_diff(ctx, data, rnd)
    files = {
        "round.json": json.dumps(about, indent=2) + "\n",
        "findings.json": json.dumps(findings, indent=2, ensure_ascii=False) + "\n",
        "ledger.json": json.dumps(ledger, indent=2, ensure_ascii=False) + "\n",
        "diff.patch": diff,
    }
    if deleted:
        files["deleted.patch"] = deleted
    else:
        (folder / "deleted.patch").unlink(missing_ok=True)  # an earlier round's
    for name, text in files.items():
        atomic_write(folder / name, text)
    return folder.relative_to(ctx.root).as_posix()


VERIFIER = "sph-review-finding-verifier"


def _write_verifier_prompt(ctx: _Ctx, rnd: dict[str, Any], folder: str) -> list[str] | None:
    """Write the finding verifier's prompt, remove its old report, and return the reviewers of the round that gave no
    report: ``None`` for a round whose roster was not kept."""
    roster = rnd.get("roster")
    lines = [f"Verify the findings of review round {rnd['n']}. Your input folder: `{folder}`.", ""]
    missing = None if roster is None else [agent for agent in roster if not ctx.report(agent).is_file()]
    given = [agent for agent in roster or [] if agent not in (missing or [])]
    if given:
        lines += ["The report of each reviewer of the round, in its file:", ""]
        lines += [f"- `{agent}`: `{ctx.report(agent).relative_to(ctx.root).as_posix()}`" for agent in given]
    elif not missing:
        lines.append("No reviewer ran in this round: it only checks the last fixes.")
    if missing:
        lines += [""] if given else []
        lines.append(f"No report was given by: {', '.join(f'`{agent}`' for agent in missing)}.")
    atomic_write(ctx.prompt(VERIFIER), "\n".join(lines) + "\n")
    ctx.report(VERIFIER).unlink(missing_ok=True)
    return missing


def cmd_consolidate(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Key the reviewer findings the agent merged, and prepare the verifier's input.

    A finding located in the ledger itself is review bookkeeping, not
    code: it is left out and listed in ``invalid``. A failure of git or of
    GitHub once the list was accepted holds ``valid``, true: the list is not
    to be made again.
    """
    data = load(ctx.path)
    rnd = _require_started(ctx, data, added=False)
    items = _stdin_json(ctx)
    if not isinstance(items, list):
        _fail("expected a JSON list of findings")
    kept: list[dict[str, Any]] = []
    invalid: list[str] = []
    wanted = frozenset({*_CONSOLIDATED_KEYS, "body"} - {"key"})
    for i, item in enumerate(items):
        where = f"findings[{i}]"
        _keys(item, wanted, where)
        for key in ("source", "where", "title", "body"):
            _text(item[key], where, key)
        _enum(item["severity"], SEVERITIES, where, "severity")
        if item["where"].partition(":")[0] == ctx.rel:
            invalid.append(item["title"])
        else:
            kept.append({"key": f"C-{len(kept) + 1}", **item})
    rnd["consolidated"] = [{key: f[key] for key in _CONSOLIDATED_KEYS} for f in kept]
    try:
        folder = _write_verifier_input(ctx, data, rnd, kept)
        missing = _write_verifier_prompt(ctx, rnd, folder)
    except LedgerError as exc:
        exc.payload["valid"] = True
        raise
    save(ctx.path, data)
    out = {"round": rnd["n"], "keys": [f["key"] for f in kept], "invalid": invalid, "verifier_input": folder}
    return out if missing is None else {**out, "missing": missing}


def _fallback_object(consolidated: list[dict[str, Any]]) -> dict[str, Any]:
    """The object of a round the verifier did not answer: every finding recorded, none verified."""
    unverified = {
        "verdict": None,
        "evidence": None,
        "reproduces_when": None,
        "relation": {"kind": "NEW", "ref": None},
        "note": "unverified",
    }
    return {"mode": "fallback", "checks": [], "findings": [{**f, **unverified} for f in consolidated]}


def _restore_consolidated(obj: Any, consolidated: list[dict[str, Any]]) -> None:
    """Give each finding of the verifier's answer its consolidated source, severity, place and title back.

    The title tells a breach of a principle, and the source a reviewer whose
    findings need no scenario: a bad copy must not turn a guard off, nor
    reach the ledger. A missing or empty value is left for ``_validate``.
    """
    originals = {f["key"]: f for f in consolidated}
    findings = obj.get("findings") if isinstance(obj, dict) else None
    for f in findings if isinstance(findings, list) else []:
        original = originals.get(f["key"]) if isinstance(f, dict) and isinstance(f.get("key"), str) else None
        for field in _CONSOLIDATED_KEYS if original else ():
            if isinstance(f.get(field), str) and f[field].strip():
                f[field] = original[field]


def _verified_object(
    ctx: _Ctx, consolidated: list[dict[str, Any]], snapshot: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """The verifier's answer, read on stdin and validated; a refusal says what to do next."""
    obj = _stdin_json(ctx)
    _restore_consolidated(obj, consolidated)
    try:
        _validate(obj, snapshot, [f["key"] for f in consolidated])
    except LedgerError as exc:
        if "dropped" in exc.payload:
            hint = "consolidate again with the dropped findings in the list, then run the verifier again"
        else:
            hint = (
                "show this error to the verifier and ask it again, once; "
                "if its answer is refused again, or it gave none, run add --fallback"
            )
        exc.payload.setdefault("hint", hint)
        raise
    return obj


def cmd_add(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Record the round, then do what ``triage`` does: its answer, with the ``findings`` and the ``checks`` as
    recorded, and the round's ``verify_mode`` (``verified``, or ``fallback``)."""
    data = load(ctx.path)
    rnd = _require_started(ctx, data, added=False)
    consolidated = rnd.get("consolidated")
    if consolidated is None:
        _fail(f"round {rnd['n']} is not consolidated yet (run consolidate first)")
    snapshot = copy.deepcopy({f["id"]: f for f in data["findings"]})
    obj = _fallback_object(consolidated) if args.fallback else _verified_object(ctx, consolidated, snapshot)
    result = _reconcile(data, obj, snapshot, rnd["n"])
    del rnd["consolidated"]
    rnd.update({"added": True, "verify_mode": obj["mode"], "effects": _effects(result)})
    save(ctx.path, data)
    return {**result, "verify_mode": obj["mode"], **_triaged(ctx, data)}


# --- set / triage / close-round -----------------------------------------------


def _decide(
    live: dict[str, dict[str, Any]], f: dict[str, Any], to: str, by: str | None, note: str | None, n: int
) -> str | None:
    """Decide the open finding ``f``; returns the ID it superseded, if any.

    ``by`` is the history label: ``None`` (the user accepts), ``auto`` (the
    triage default accepts), or who rejects: ``user``, or the triage default's
    ``default-skip`` or ``verifier``. ``rejected_by`` is one of these three,
    or ``orchestrator`` when the ``note`` of a ``user`` rejection says that the
    answer is the orchestrator's: the label stays ``user``, which the rules on
    a user's decision read. It is ``None`` on an accepted finding.
    """
    label = by or "user"
    text = note or ("fix" if to == "accepted" else "skip")
    rejected_by = "orchestrator" if by == "user" and _by_the_orchestrator(note) else by
    f["state"], f["rejected_by"], f["decided_round"] = to, (rejected_by if to == "rejected" else None), n
    f["history"].append(_note(n, "open", to, f"{label}: {text}"))
    rel = f.get("relation")
    if to == "accepted" and rel and rel["kind"] == "FLIP-FLOP":
        fx = live.get(rel["ref"])
        # ``open`` too: a finding reopened this round must not stay decidable
        # once its undo is accepted — order-independent.
        if fx is not None and fx["state"] in (*_LIVE, "open"):
            fx["history"].append(_note(n, fx["state"], "superseded", f"superseded by {f['id']}"))
            fx["state"] = "superseded"
            return str(fx["id"])
    return None


def _settled_without_asking(f: dict[str, Any]) -> bool:
    """Whether ``f`` is in the settled list: the verifier settled a choice, and the triage default fixed it.

    The user's own decision takes it out: ``set`` clears the flag, which only a new choice of the verifier sets again.
    """
    if not f.get("settled") or f["state"] not in _LIVE:
        return False
    decision = _decision(f)
    return decision is not None and decision["note"].partition(": ")[0] == AUTO


def _settled_list(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What was settled without asking among ``findings``, as ``triage`` and ``finish`` print it."""
    return [{key: f[key] for key in ("id", "title", "where", "note")} for f in findings if _settled_without_asking(f)]


_REOPENED = "reopened by the user"
# The same on a closed loop: no round follows the change.
_REOPENED_CLOSED = f"{_REOPENED} after the loop was closed"


def _decided_by_the_user(f: dict[str, Any]) -> bool:
    """Whether one of the finding's decisions, the latest or an earlier one, is the user's."""
    return any(entry["note"].partition(": ")[0] == "user" for entry in _decisions(f))


def _is_closed(data: dict[str, Any]) -> bool:
    """Whether a decision closed the loop on its last round, or before any round (``0``)."""
    closed = data.get("closed")
    return isinstance(closed, dict) and bool(closed.get("round") == _last_round(data))


def _last_round(data: dict[str, Any]) -> int:
    """The number of the last round, ``0`` with none."""
    return int(data["rounds"][-1]["n"]) if data["rounds"] else 0


def _repeats_its_decision(f: dict[str, Any], args: argparse.Namespace) -> bool:
    """Whether ``set`` would write the finding's latest decision again, word for word, on a finding in that state. After a
    stop that left it unfixed, the same answer is a new one."""
    decision = _decision(f)
    if decision is None or _left_since(f) or (f["state"] == "rejected") is not (args.to == "rejected"):
        return False
    text = _followup_note(args.note) if args.followup else args.note or ("fix" if args.to == "accepted" else "skip")
    return bool(decision["note"] == f"user: {text}")


def _restore_what_it_undid(live: dict[str, dict[str, Any]], f: dict[str, Any], n: int) -> None:
    """``f``, an accepted FLIP-FLOP the user now refuses, superseded a finding: its fix stands again, so that finding
    goes back to the state it had before."""
    rel = f.get("relation")
    fx = live.get(rel["ref"]) if rel and rel["kind"] == "FLIP-FLOP" else None
    if fx is None or fx["state"] != "superseded":
        return
    entry = fx["history"][-1]
    if entry["to"] != "superseded" or entry["note"] != f"superseded by {f['id']}":
        return
    fx["history"].append(_note(n, "superseded", entry["from"], f"restored: the user refused {f['id']}"))
    fx["state"] = entry["from"]


def _void_its_drop(data: dict[str, Any], fid: str) -> None:
    """The user decided ``fid`` again: a follow-up that they had declined for it no longer holds. One filed stays."""
    records = _followups(data)
    for record in records:
        if record["outcome"] == "dropped" and fid in record["keys"]:
            record["keys"].remove(fid)
    if records:
        data["followups"] = [record for record in records if record["keys"]]


def _record_answer(
    data: dict[str, Any],
    f: dict[str, Any],
    to: str,
    by: str | None,
    note: str | None,
    *,
    reopened: str | None = None,
    text: str | None = None,
) -> str | None:
    """Record the user's answer on ``f``; the ID it superseded, if any.

    ``reopened``: the history note that first takes a decided finding back to ``open``, ``text`` then replacing its note.
    The question that the finding carries is set aside before that note, or the ``settled`` flag, is lost.
    """
    n, live = _last_round(data), {each["id"]: each for each in data["findings"]}
    if f.get("settled") or ("question" not in f and text and _asks(f)):  # a settled choice is the latest one
        f["question"] = _newer_question(f, f.get("question"))
    if reopened:
        f["history"].append(_note(n, f["state"], "open", reopened))
    if text:
        f["note"] = text
    f["settled"] = False  # the user decided it: a later default never lists it as settled without asking
    f.pop("fixed_round", None)  # the new decision has its own fix, to be named in its turn
    if reopened and to == "rejected":
        _restore_what_it_undid(live, f, n)
    superseded = _decide(live, f, to, by, note, n)
    _void_its_drop(data, f["id"])
    return superseded


def cmd_set(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Record the user's decision on an open finding, or their change of one already decided.

    An accepted fix — settled without asking, accepted by default or by the
    user — can be changed until the merge, as often as the user wants: its
    fix may turn out to change the user's surface, which only the user
    decides. So can a rejected finding that the user decided, their "skip"
    or follow-up as their "fix" that a default skipped since. On a committed
    ledger and a closed loop too, it goes back to ``open`` in its history,
    then takes the decision, and a fix named for the old one no longer
    counts. A rejected finding that the user never decided stays as it is.
    """
    data = load(ctx.path)
    live = {f["id"]: f for f in data["findings"]}
    f = live.get(args.id)
    if f is not None and args.to == "rejected" and _is_breach(f["title"]) and _by_the_orchestrator(args.note):
        _fail(
            f"{args.id} is a breach of a principle: to keep it, or to leave it for later, is the user's decision "
            "alone: ask the user",
            keys=[args.id],
        )
    reopen = f is not None and (f["state"] in _LIVE or (f["state"] == "rejected" and _decided_by_the_user(f)))
    if f is not None and f["state"] != "open" and not reopen:
        _fail(
            f"{args.id} is {f['state']}; only an open finding, an accepted one, or one the user decided can be decided",
            id=args.id,
        )
    _require_started(ctx, data, added=True, recover=True, reopen=reopen)
    if f is not None and reopen and _repeats_its_decision(f, args):
        # The same answer again (a batch of ``set`` run twice) is no change: no second decision, which would hide
        # an unfixed finding from the follow-ups of a stopped loop. A follow-up asked for again is offered again.
        f["settled"] = False
        if args.followup:
            _void_its_drop(data, args.id)
        save(ctx.path, data)
        return {"id": args.id, "state": f["state"], "superseded": None}
    if f is None:
        _fail("unknown ID", id=args.id)
    if args.to == "rejected" and args.by is None:
        _fail("--by is required for --to rejected", id=args.id)
    if args.to == "accepted" and args.by is not None:
        _fail("--by is not allowed for --to accepted", id=args.id)
    note = args.note
    if args.followup:
        if args.to != "rejected":
            _fail("--followup needs --to rejected --by user", id=args.id)
        if note is not None and not _by_the_orchestrator(note):
            _fail(
                f'--followup writes its own note: drop --note, but for one that starts with "{_ORCHESTRATORS}"',
                id=args.id,
            )
        note = _followup_note(note)
    reopened = None
    if reopen:
        reopened = _REOPENED_CLOSED if _is_closed(data) else _REOPENED
        if args.note:
            reopened += f"; previous note: {f['note']}"
    superseded = _record_answer(data, f, args.to, args.by, note, reopened=reopened, text=args.note if reopen else None)
    save(ctx.path, data)
    return {"id": args.id, "state": args.to, "superseded": superseded}


# The note of the default that makes again a fix that the user chose: ``_choice_to_fix`` reads the choice through it.
_AGREED = "the fix already chosen"
# Triage buckets, first match. ``None`` = the user decides.
_BUCKET_DEFAULTS: dict[str, tuple[str, str, str | None] | None] = {
    "Agreed": ("accepted", AUTO, _AGREED),
    "Discuss": None,
    "FLIP-FLOP": None,
    "Unverified": None,
    "Grave if true": None,
    "Dropped by verifier": ("rejected", "verifier", None),
    "Late should-fix": ("rejected", "default-skip", "follow-up"),
    "Blocking": ("accepted", AUTO, None),
    "Nice-to-have": ("rejected", "default-skip", None),
}
LATE_ROUND = 3


def _bucket(finding: dict[str, Any], rnd: dict[str, Any]) -> str:
    """The triage bucket of an open ``finding`` in its round ``rnd`` (first match).

    A reopened finding follows its severity, but for one case, ``Agreed``:
    the user chose its fix, and the check of this round finds that very fix
    missing. It is made again, whatever the severity and the round, and the
    question that the finding still carries is the one they answered. Another
    defect, found once the fix landed, is not covered by the old answer.

    ``Discuss``, ``FLIP-FLOP`` and ``Unverified`` are for the findings that can
    still be fixed in this round — ``asks``: a ``must-fix``, a ``should-fix``
    before ``LATE_ROUND``, or one of the round's ``asked_again``. A question
    (``needs_user``) is asked only then: any other ``nice-to-have`` that
    carries one is never asked. Anything else falls through to the default
    of its severity: from ``LATE_ROUND`` on, only a ``must-fix`` is fixed
    or asked about. ``rnd`` is the round being triaged, not the round that
    first reported the finding.

    One exception, at any round: a ``PLAUSIBLE`` finding the verifier says
    would be ``must-fix`` if it were true (``grave_if_true``). Its verdict
    caps it below ``must-fix`` because it cannot be proven by reading, not
    because it is minor — so the user decides instead of the default.
    """
    severity = finding["severity"]
    # A round recorded before the two keys existed has neither.
    if finding["id"] in rnd.get("agreed", []):
        return "Agreed"
    asks = _can_be_asked(severity, rnd["n"], finding["id"] in rnd.get("asked_again", []))
    if finding["needs_user"] and asks:
        return "Discuss"
    if asks and rnd["effects"].get(finding["id"]) in _FLIP_EFFECTS:
        return "FLIP-FLOP"
    if asks and rnd["verify_mode"] == "fallback":
        return "Unverified"
    if finding.get("grave_if_true") and finding["verdict"] == "PLAUSIBLE":
        return "Grave if true"
    if finding["verdict"] == "REFUTED":
        return "Dropped by verifier"
    if severity == "should-fix" and rnd["n"] >= LATE_ROUND:
        return "Late should-fix"
    if severity in ("must-fix", "should-fix"):
        return "Blocking"
    return "Nice-to-have"


_FLIP_EFFECTS = ("flip-flop", "challenged")


def _recommended(
    bucket: str, severity: str, effect: str | None, followed_up: bool = False, breach: bool = False
) -> str:
    """The option listed first for a finding the user decides.

    A breach of a principle (``breach``) recommends "fix", or "skip" when the
    user already kept this very breach.

    A flip-flop or a challenge — in its own bucket, or in ``Discuss`` because
    it also needs the user — recommends keeping the earlier decision:
    "follow-up" when the user left the finding for a follow-up
    (``followed_up``), "skip" otherwise.
    """
    if breach:
        return "skip" if effect == "challenged" else "fix"
    if bucket == "FLIP-FLOP" or (bucket == "Discuss" and effect in _FLIP_EFFECTS):
        return "follow-up" if followed_up else "skip"
    if bucket in ("Grave if true", "Discuss"):
        return "fix"
    return "fix" if severity == "must-fix" else "skip"


def cmd_triage(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Bucket every open finding of the last round and apply the automatic defaults."""
    data = load(ctx.path)
    if not data["rounds"] or not data["rounds"][-1].get("added"):
        _fail("no recorded round to triage (run start-round and add first)")
    return _triaged(ctx, data)


def _triaged(ctx: _Ctx, data: dict[str, Any]) -> dict[str, Any]:
    """Apply the defaults to the last round. With no finding left to the ``user``, the round is closed.

    ``settled``: what those defaults settled in this round without asking the user.
    """
    rnd = data["rounds"][-1]
    live = {f["id"]: f for f in data["findings"]}
    applied: list[dict[str, Any]] = []
    user: list[dict[str, Any]] = []
    for f in data["findings"]:
        if f["state"] != "open":  # also skips a finding superseded earlier in this pass
            continue
        bucket = _bucket(f, rnd)
        default = _BUCKET_DEFAULTS[bucket]
        if default is None:
            user.append(
                {
                    "id": f["id"],
                    "bucket": bucket,
                    "severity": f["severity"],
                    "title": f["title"],
                    "note": f["note"],
                    "verdict": f["verdict"],
                    "recommended": _recommended(
                        bucket,
                        f["severity"],
                        rnd["effects"].get(f["id"]),
                        _left_for_a_follow_up(f),
                        _is_breach(f["title"]),
                    ),
                    "where": f["where"],
                }
            )
            continue
        to, by, note = default
        _decide(live, f, to, by, note, rnd["n"])
        applied.append({"id": f["id"], "bucket": bucket, "to": to, "by": by})
    if applied:
        save(ctx.path, data)
    settled = _settled_list([f for f in data["findings"] if f["decided_round"] == rnd["n"]])
    out = {"round": rnd["n"], "applied": applied, "user": user, "settled": settled}
    return {**out, "next": None if user else _go_on(ctx, _round_subject(ctx, rnd["n"]))}


def _round_subject(ctx: _Ctx, n: int) -> str:
    """The subject of the commit that closes round ``n``."""
    return task_names.names().subject(ctx.issue, f"review round {n}")


def _go_on(ctx: _Ctx, message: str | None = None) -> dict[str, Any]:
    """The ``next`` of a command whose work is recorded: commit the ledger under ``message``, when there is one, then
    the answer of ``next-round``. A failure is the answer, whole: the command did its work, and is not run again."""
    try:
        if message is not None:
            _commit_ledger(ctx, message)
        return cmd_next_round(ctx)
    except LedgerError as exc:
        return exc.payload


def _record_fixes(ctx: _Ctx, data: dict[str, Any], n: int, named: str, *, late: bool = False) -> None:
    """Write on each finding ``named`` that its fix is committed (``fixed_round``), which only the agent knows: a
    commit says that code changed, not which finding it fixes. A fix may need no change, so no commit is asked for.

    ``late`` (``--fixed-late``): made after the last round of a factory loop, for a finding that no review checked. The
    mark (``fixed_late``) stays on the finding, for the pull request's comment. The caller saves ``data``.
    """
    ids = [fid.strip() for fid in named.split(",") if fid.strip()]
    can = [f["id"] for f in data["findings"] if f["state"] == "accepted" and not (late and f["decided_round"] == n)]
    what = "--fixed takes accepted findings, and no other"
    if late:
        can = can if _factory(data) else []
        what = "--fixed-late takes the accepted findings that the last round of a factory task did not check"
    wrong = [fid for fid in ids if fid not in can]
    if wrong or not ids:
        _fail(what, wrong=wrong, can_be_named=can)
    _require_clean_tree(ctx, hint="commit the fix, then run the same command again")
    for f in data["findings"]:
        if f["id"] in ids:
            f["fixed_round"] = n
            if late:
                f["fixed_late"] = True


def cmd_close_round(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Finish the round: every finding decided, the fixes named by ``--fixed`` and ``--fixed-late`` recorded, then the
    ledger committed alone. Run again on a round already closed, it adds a fix that was not named."""
    data = load(ctx.path)
    if data["rounds"] and not data["rounds"][-1].get("added"):
        _fail(f"round {data['rounds'][-1]['n']} has no findings recorded (run add first)")
    open_ids = [f["id"] for f in data["findings"] if f["state"] == "open"]
    if open_ids:
        _fail(
            "open findings remain", open=open_ids, hint="ask the user about them (triage lists them), then close-round"
        )
    n = data["rounds"][-1]["n"] if data["rounds"] else 0
    if args.fixed is not None:
        _record_fixes(ctx, data, n, args.fixed)
    if args.fixed_late is not None:
        _record_fixes(ctx, data, n, args.fixed_late, late=True)
    if args.fixed is not None or args.fixed_late is not None:
        save(ctx.path, data)
    dirty = _dirty(ctx)
    following = _go_on(ctx, _round_subject(ctx, n))
    return {"round": n, "committed": dirty and not _dirty(ctx), "next": following}


# --- next-round / cap ---------------------------------------------------------


def _next_action(data: dict[str, Any], dirty: bool, changed: bool, *, code: bool = False) -> dict[str, Any]:
    """What the review loop does next — a rule table, first match.

    ``dirty``: the ledger file differs from ``HEAD``. ``changed``: the task
    itself changed something since the last round's head, or git could not
    tell; what a merge of the base brought is no change of the task.
    ``code``: it provably changed code, or what changed cannot be told
    apart (rule 5 never starts a round on a head git cannot diff).

    A factory lane (``_factory``) has its own rules: code committed after
    a round that left nothing to fix is not reviewed; once round 1
    accepted no must-fix, or round 2 is recorded, the fixes left are made
    without a review (``fix-then-finish``). After round 2, it asks first
    when what is left (``_left_at_stop``) holds a must-fix, or a breach
    of a principle that no review checked.
    """
    rounds = data["rounds"]
    factory = _factory(data)
    limit = FACTORY_ROUNDS if factory else data.get("max_review_rounds", MAX_REVIEW_ROUNDS)
    last = rounds[-1] if rounds else None
    n = _last_round(data)
    accepted = [f for f in data["findings"] if f["state"] == "accepted"]
    fix = [f["id"] for f in accepted if f["decided_round"] == n]
    unchecked = [f["id"] for f in accepted if f["decided_round"] != n]
    open_ids = [f["id"] for f in data["findings"] if f["state"] == "open"]
    tally = []
    for rnd in rounds:
        reported = [f["severity"] for f in data["findings"] if f["round"] == rnd["n"]]
        tally.append({"round": rnd["n"], "findings": len(reported), "must_fix": reported.count("must-fix")})

    def out(action: str, reason: str) -> dict[str, Any]:
        return {
            "action": action,
            "round": n,
            "max": limit,
            "fix": fix,
            "unchecked": unchecked,
            "open": open_ids,
            "reason": reason,
            "tally": tally,
        }

    if _is_closed(data):
        return out("done", "the loop was closed by a decision")  # rule 1
    if last is None:
        return out("review", "no review round yet")  # rule 2
    if not last.get("added"):
        return out("review", f"round {n} was started but never recorded")  # rule 3
    if open_ids or dirty:
        return out("triage", "open findings" if open_ids else "the ledger has uncommitted changes")  # rule 4
    if not fix and not unchecked:
        if code and not factory:
            return out("review", "code changed since the last reviewed head")  # rule 5
        return out("done", "nothing left to fix")  # rule 6 (factory: code committed since is not reviewed)
    if factory:
        asks = any(
            f["severity"] == "must-fix" or (f["id"] in unchecked and _is_breach(f["title"]))
            for f in _left_at_stop(data)
        )
        if n >= limit and asks:
            return out("ask-user", "cap" if fix else "unverified")  # rules 7 and 8, factory
        if n >= limit or not _accepted_must_fix(data, n):
            return out("fix-then-finish", "the reviews are over: fix, with no further review")  # rule 9, factory
    elif not fix:
        return out("ask-user", "unverified")  # rule 7
    elif n >= limit:
        return out("ask-user", "cap")  # rule 8
    if changed:
        return out("review", "the fix is committed")  # rule 9
    return out("fix-then-review", "accepted findings to fix")  # rule 10


def _next(ctx: _Ctx, data: dict[str, Any], *, dirty: bool | None = None, head: str = "HEAD") -> dict[str, Any]:
    dirty = _dirty(ctx) if dirty is None else dirty
    if not data["rounds"]:
        return _next_action(data, dirty, False)
    own = _since_last_round(ctx, data, head)
    return _next_action(data, dirty, own.changed, code=own.code and own.differs is not None)


_FIX_FIELDS = ("id", "severity", "where", "title", "note", "verdict", "evidence", "reproduces_when")
_ASK_FIELDS = ("id", "title", "where", "verdict")


def _entries(data: dict[str, Any], ids: list[str], fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """The findings ``ids``, in that order, each cut down to ``fields``, with its ``decision``, the option that the user
    chose for its fix (:func:`_option`), and its ``question``, which names the options (:func:`_options`)."""
    found = {f["id"]: f for f in data["findings"]}
    return [
        {**{key: f[key] for key in fields}, "decision": _option(f), "question": _options(f)}
        for f in (found[fid] for fid in ids)
    ]


def _options(f: dict[str, Any]) -> str | None:
    """The text that named the options of ``f``, set aside, when its ``note`` no longer holds it."""
    text = (f.get("question") or {}).get("note")
    return None if not text or text in (f["note"] or "") else str(text)


def _is_fixed(f: dict[str, Any]) -> bool:
    """Whether the agent named the accepted finding ``f`` as fixed (``--fixed``, of ``close-round`` or of ``cap``). The
    name holds until the finding is decided again: a check found it still there, or the user changed it (``set``)."""
    return bool(f.get("fixed_round", -1) >= f["decided_round"])


def _left_at_stop(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The findings that a stop of the loop leaves unfixed: every one still accepted that nobody named as fixed, of the
    last round or of an earlier one that no review checked."""
    return [f for f in data["findings"] if f["state"] == "accepted" and not _is_fixed(f)]


def _breaches_at_stop(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The breaches of a principle among ``_left_at_stop``: a breach has no follow-up, the user fixes it or knowingly
    keeps it."""
    return [f for f in _left_at_stop(data) if _is_breach(f["title"])]


def _stop_label(data: dict[str, Any]) -> str:
    """The option that stops the loop: what happens to the findings that it leaves, the breaches apart."""
    kept = [f["id"] for f in _breaches_at_stop(data)]
    others = [f["id"] for f in _left_at_stop(data) if f["id"] not in kept]
    if not others:
        return _KEEP_BREACH if kept else "stop the review"
    if not kept and _factory(data):
        return "leave as a follow-up"
    leave = f"leave {', '.join(others)} as a follow-up"
    keep = f"keep {', '.join(kept)}, a principle knowingly broken; " if kept else ""
    return f"stop the review: {keep}{leave}"


def _question(ctx: _Ctx, data: dict[str, Any], nxt: dict[str, Any]) -> dict[str, Any]:
    """The closed question of an ``ask-user``: its text and its options, the recommended one first.

    The text names each finding of ``nxt["findings"]`` with its title, ``F-<NNN> (<title>)``.
    A factory task is never offered another round, nor to keep its fixes unchecked: the agent named what it
    fixed, so what the question is about is not fixed.
    """

    def names(findings: list[dict[str, Any]]) -> str:
        return ", ".join(f"{f['id']} ({f['title']})" for f in findings)

    cap = f"{_SCRIPT} cap --issue {ctx.issue} --decision"
    stop = {
        "label": _stop_label(data),
        "then": f"run `{cap} finish --note '<the user's reason>'`",
    }
    left_ids = [f["id"] for f in _left_at_stop(data)]
    if _factory(data):
        to_fix = [f for f in nxt["findings"] if f["id"] in left_ids]
        fixed = [f for f in nxt["findings"] if f["id"] not in left_ids]
        opening = f"Round {nxt['round']} is the last review of a factory task"
        if data["rounds"][-1].get("verify_mode") == "fallback":
            opening = f"The verifier did not run in round {nxt['round']}, the last review of a factory task"
        text = f"{opening}: {names(to_fix)} still to fix"
        text += f"; {names(fixed)} fixed and not checked." if fixed else "."
        then = f"fix what is still to fix, commit, then run `{cap} fixed --fixed {','.join(f['id'] for f in to_fix)}`"
        return {"text": text, "options": [{"label": "fix, no further review", "then": then}, stop]}
    if nxt["reason"] == "cap":
        to_fix = [f for f in nxt["findings"] if f["id"] in left_ids and f["id"] in nxt["fix"]]
        never = [f for f in nxt["findings"] if f["id"] in left_ids and f["id"] not in nxt["fix"]]
        fixed = [f for f in nxt["findings"] if f["id"] not in left_ids]
        groups = ((to_fix, "still to fix"), (never, "never checked"), (fixed, "fixed and not checked"))
        left = "; ".join(f"{names(group)} {what}" for group, what in groups if group)
        text = f"Round {nxt['round']} reached the cap of {nxt['max']} rounds with {left}."
        label = "fix and run one more round" if to_fix else "run one more round to check it"
        first = {"label": label, "then": f"run `{cap} extend`"}
        return {"text": text, "options": [first, stop]}
    text = f"The verifier did not run in round {nxt['round']}: {names(nxt['findings'])} were never checked."
    first = {"label": "re-run the round", "then": "do the action review, opening the round with --force-full"}
    return {"text": text, "options": [first, stop]}


def cmd_next_round(ctx: _Ctx, args: argparse.Namespace | None = None) -> dict[str, Any]:
    """Read-only: the next action of the review loop, with what that action needs."""
    data = load(ctx.path)
    nxt = _next(ctx, data)
    left = [f["id"] for f in _left_at_stop(data)]
    if nxt["action"] == "fix-then-review":
        nxt["findings"] = _entries(data, nxt["fix"], _FIX_FIELDS)
    elif nxt["action"] == "fix-then-finish":
        # A last fix already named is not to be made again; one of round 1 that nobody named is, for no review follows.
        nxt["findings"] = _entries(data, left, _FIX_FIELDS)
    elif nxt["action"] == "ask-user":
        # A stop leaves the unchecked findings too, so the question names them beside those to fix.
        nxt["findings"] = _entries(data, [*nxt["fix"], *nxt["unchecked"]], _ASK_FIELDS)
        nxt["question"] = _question(ctx, data, nxt)
    elif nxt["action"] == "done":
        _require_clean_tree(ctx)
    if nxt["action"] in ("ask-user", "fix-then-finish") and any(fid in left for fid in nxt["unchecked"]):
        # The fixes of a round are checked by the next one, so nobody named them; this one checked nothing.
        nxt["hint"] = _names_hint(ctx, data, nxt["action"])
    return nxt


def _names_hint(ctx: _Ctx, data: dict[str, Any], action: str) -> str:
    """How to name the fixes that no review checked, before anything is asked or fixed. In a factory loop, the head of
    the last round tells a fix made after it, whenever the agent reads this."""
    then = "ask the question" if action == "ask-user" else "do the action"
    close = f"`{_SCRIPT} close-round --issue {ctx.issue} --fixed <F-x,F-y>`, then run next-round again"
    late = ""
    if _factory(data):
        head = data["rounds"][-1]["head"][:12]
        late = (
            f"; name with `--fixed-late <F-x,F-y>`, in place of `--fixed` or beside it, each one whose fix was made "
            f"after the last round (`git log {head}..HEAD`)"
        )
    return f"name the `unchecked` findings whose fix is committed: {close}{late}; when there is none to name, {then}"


def _require_clean_tree(
    ctx: _Ctx, hint: str = "ask the user to commit or discard them, then run next-round again"
) -> None:
    """The loop does not end over work that is not committed: once committed, it is reviewed. Nor is a fix recorded
    before its commit."""
    other = _other_changes(ctx)
    if other:
        _fail(
            "the worktree has uncommitted changes besides the ledger",
            files=other,
            hint=hint,
        )


def _stop(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """``cap --decision finish``: end the loop on the user's word, whatever it does next.

    A round started and never recorded is discarded first, for it would refuse the user's answers; but not when the names of
    the fixes are refused: the same command, run again, finds what it found.
    The fixes that ``--fixed`` names are recorded, then each finding still ``open`` is left for a follow-up, and what is
    accepted and not fixed too. A breach of a principle has no follow-up: before anything is recorded, the user is asked
    about one that is not fixed — but at ``ask-user``, where the option that they chose names the breach that it keeps.
    """
    data = load(ctx.path)
    action = _next(ctx, data)["action"]
    if action == "done":
        _fail("the review loop is over: there is nothing to stop", action=action)
    if data["rounds"] and not data["rounds"][-1].get("added"):
        if _dirty(ctx):
            if args.fixed is not None:
                _record_fixes(ctx, data, _last_round(data), args.fixed)  # for its refusals: this copy is dropped
            _discard_the_round(ctx)
            data = load(ctx.path)
        _refuse_a_round_committed_early(data)
    n = _last_round(data)
    if args.fixed is not None:
        _record_fixes(ctx, data, n, args.fixed)
    unanswered = [f for f in data["findings"] if f["state"] == "open"]
    kept = _breaches_at_stop(data)
    breaches = [*(f for f in unanswered if _is_breach(f["title"])), *kept]
    if breaches and action != "ask-user":
        _fail(
            "a breach of a principle is not fixed: the loop does not stop before the user decided about it",
            breaches=[{key: f[key] for key in ("id", "title", "where")} for f in breaches],
            hint="ask the user about each one, in a question that names its principle. Fix it: `set --to accepted` when "
            "it is open, the fix, its commit, its ID in `--fixed`. Keep it knowingly: `set --to rejected --by user`. "
            "Then run the same command again",
        )
    if kept and _by_the_orchestrator(args.note):
        _fail(
            "this stop keeps a breach of a principle, which is the user's decision alone: ask the user",
            keys=[f["id"] for f in kept],
        )
    if not _is_closed(data):  # a review asked for after the end, and discarded: that end stands
        data["closed"] = {"round": n, "note": args.note}
    live = {f["id"]: f for f in data["findings"]}
    for f in unanswered:
        note = _followup_note(args.note if _by_the_orchestrator(args.note) else None)
        _record_answer(data, f, "rejected", "user", note)
    for f in kept:
        f["history"].append(_note(n, f["state"], "open", "the loop stopped on the user's decision"))
        _decide(live, f, "rejected", "user", _KEEP_BREACH, n)
    for f in _left_at_stop(data):  # the breaches kept are out of it: a decision has just rejected them
        f["history"].append(_note(n, f["state"], f["state"], _LEFT))
    save(ctx.path, data)
    out = {"decision": "finish", "closed": data["closed"], "next": _go_on(ctx)}
    return {**out, "kept": [f["id"] for f in kept]} if kept else out


def _end_unreviewed(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """``cap --decision fixed``: the end of a factory loop's last fix.

    Refused while a finding left is not named as fixed, by ``--fixed`` here or by ``close-round`` before. One that no
    review checked and that only this command names is marked as fixed late.
    """
    data = load(ctx.path)
    if not _factory(data):
        _fail("--decision fixed ends a factory task's review: this ledger follows the product rules")
    nxt = _next(ctx, data)
    if nxt["action"] not in ("ask-user", "fix-then-finish"):
        _fail("next-round is not ask-user or fix-then-finish: there is nothing to answer", action=nxt["action"])
    n = nxt["round"]
    # The fix is not reviewed: it is all committed, so CI checks what the PR merges.
    _require_clean_tree(ctx)
    late = [f for f in _left_at_stop(data) if f["id"] in nxt["unchecked"]]
    if args.fixed is not None:
        _record_fixes(ctx, data, n, args.fixed)
    left = _left_at_stop(data)
    if left:
        _fail(
            "accepted findings are not named as fixed: the loop does not end before they are",
            left=[{"id": f["id"], "title": f["title"]} for f in left],
            hint="fix those that are not fixed, commit, then run the same command again, its "
            "`--fixed <F-x,F-y>` naming each finding of `left` too",
        )
    data["closed"] = {"round": n, "note": args.note, "decision": "fixed", "head": _commit_sha(ctx, "HEAD")}
    for f in late:
        f["fixed_late"] = True
    save(ctx.path, data)
    return {"decision": "fixed", "closed": data["closed"], "next": _go_on(ctx)}


def cmd_cap(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Record the user's stop (``finish``), the end of a factory loop's last fix (``fixed``), or one more round at the cap
    (``extend``), which commits the ledger, so that ``next`` is the fix or the round, not the decision's own commit."""
    if args.decision == "finish":
        return _stop(ctx, args)
    if args.decision == "fixed":
        return _end_unreviewed(ctx, args)
    if args.fixed is not None:
        _fail("--fixed names the fixes made before the loop ends: it goes with --decision finish or fixed, not extend")
    data = load(ctx.path)
    nxt = _next(ctx, data)
    if nxt["action"] != "ask-user":
        _fail("next-round is not ask-user: there is nothing to answer", action=nxt["action"])
    n = nxt["round"]
    if _factory(data):
        _fail(f"a factory task is never extended: round {FACTORY_ROUNDS} is its last review", reason=nxt["reason"])
    if nxt["reason"] != "cap":
        _fail("extend only answers the round cap", reason=nxt["reason"])
    data["max_review_rounds"] = n + 1
    if args.note:
        data.setdefault("extensions", []).append({"round": n, "note": args.note})
    save(ctx.path, data)
    subject = task_names.names().subject(ctx.issue, "one more review round")
    return {"decision": "extend", "max_review_rounds": n + 1, "next": _go_on(ctx, subject)}


# --- follow-ups -----------------------------------------------------------------

FOLLOWUP_OUTCOMES = ("filed", "dropped")
_FOUND_HEADING = "### Found during implementation"
_SECTION_END_RE = re.compile(r"^#{1,3}\s")
_TAIL = r"(?P<tail>Blocked by #(?P<blocker>\d+)|Free)\.?"
_ENTRY_RE = re.compile(rf"^- D-(?P<n>\d+) — (?P<title>.+?) — (?P<line>.+)\. {_TAIL}$")
_STRUCK_RE = re.compile(rf"^- ~~D-(?P<n>\d+) — (?P<title>.+?) — (?P<line>.+)\. {_TAIL}~~(?:\s.*)?$")


def _followups(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The ledger's ``followups`` records; ``[]`` when absent, exit 2 when malformed.

    A record is ``{"keys", "outcome": "filed", "issue", "title"}``, final,
    or ``{"keys", "outcome": "dropped", "reason"}``, which holds for a
    finding until the user decides it again (``set``).
    """
    records = data.get("followups", [])
    ok = isinstance(records, list) and all(
        isinstance(r, dict)
        and isinstance(r.get("keys"), list)
        and all(isinstance(k, str) for k in r["keys"])
        and r.get("outcome") in FOLLOWUP_OUTCOMES
        for r in records
    )
    if not ok:
        raise LedgerError(2, "corrupt ledger: followups must be a list of records with keys and an outcome")
    return records


def _story_entries(text: str) -> list[list[str]]:
    """The raw lines of each ``- `` entry of the ``### Found during implementation`` sections.

    Lines inside a code fence are never a heading nor an entry (a story may
    quote the format); every section of that name is read.
    """
    entries: list[list[str]] = []
    inside = False
    fence: str | None = None
    current: list[str] | None = None
    for line in text.splitlines():
        stripped = line.lstrip()
        if fence is not None:
            if stripped.startswith(fence):
                fence = None
            continue
        if stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
            current = None
            continue
        if not inside or _SECTION_END_RE.match(line):
            inside = line.rstrip() == _FOUND_HEADING
            current = None
            continue
        if line.startswith("- "):
            current = [line.rstrip()]
            entries.append(current)
        elif current is not None and line.strip() and line[0].isspace():
            current.append(line.rstrip())
        else:
            current = None
    return entries


def _story(ctx: _Ctx) -> str:
    """The story in the worktree, empty when there is none."""
    path = ctx.root / task_names.names().story_path(ctx.issue)
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""
    except UnicodeDecodeError as exc:
        raise LedgerError(1, "the story is not valid UTF-8", path=str(path)) from exc


def _discoveries(text: str, issue: int) -> tuple[dict[int, dict[str, Any]], list[str]]:
    """``(entries, malformed)`` of the discovery section of the story ``text``; no section → nothing.

    A struck entry (absorbed into the story's scope) is read, so that its
    number stays taken, and left out.
    """
    parsed: list[tuple[str, int, dict[str, Any], bool]] = []
    malformed: list[str] = []
    for lines in _story_entries(text):
        if not lines[0].startswith(("- D-", "- ~~D-")):
            continue
        raw = "\n".join(lines)
        joined = " ".join(part.strip() for part in lines)
        struck = joined.startswith("- ~~")
        m = (_STRUCK_RE if struck else _ENTRY_RE).match(joined)
        if m is None or (m.group("blocker") is not None and int(m.group("blocker")) != issue):
            malformed.append(raw)
            continue
        item = {"title": m.group("title"), "line": m.group("line"), "blocked": m.group("blocker") is not None}
        parsed.append((raw, int(m.group("n")), item, struck))
    counts: dict[int, int] = {}
    for _raw, n, _item, _struck in parsed:
        counts[n] = counts.get(n, 0) + 1
    entries: dict[int, dict[str, Any]] = {}
    for raw, n, item, struck in parsed:
        if counts[n] > 1:
            malformed.append(raw)
        elif not struck:
            entries[n] = item
    order = {raw: i for i, raw in enumerate("\n".join(lines) for lines in _story_entries(text))}
    malformed.sort(key=order.__getitem__)
    return entries, malformed


def _late_note() -> str:
    """The history note ``triage`` writes for a ``Late should-fix`` default (the format of ``_decide``)."""
    default = _BUCKET_DEFAULTS["Late should-fix"]
    assert default is not None
    _to, by, note = default
    return f"{by}: {note}"


# The note of a user rejection kept for a follow-up (``set --followup``).
_FOLLOWUP_NOTE = "left for a follow-up"
# How a note says that the answer is not the user's, but the one of the session that leads the phase
# (``SPHarness/docs/led-phase.md``).
_ORCHESTRATORS = "orchestrator's answer:"


def _by_the_orchestrator(note: str | None) -> bool:
    return note is not None and note.startswith(_ORCHESTRATORS)


def _who_and_why(note: str | None) -> tuple[str, str]:
    """Who gave the answer that ``cap`` recorded with ``note``, and their reason, ``""`` without one."""
    who = "orchestrator" if _by_the_orchestrator(note) else "user"
    return who, (note or "").removeprefix(_ORCHESTRATORS).strip()


def _followup_note(note: str | None) -> str:
    """The note that ``set --followup`` writes: its own, after the orchestrator's ``note`` when there is one."""
    return _FOLLOWUP_NOTE if note is None else f"{note} — {_FOLLOWUP_NOTE}"


def _is_decision(entry: dict[str, Any]) -> bool:
    return entry.get("from") == "open" and entry.get("to") in ("accepted", "rejected")


def _decisions(f: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """The finding's decision entries (``open`` → ``accepted`` / ``rejected``), newest first."""
    for entry in reversed(f["history"]):
        if _is_decision(entry):
            yield entry


def _decision(f: dict[str, Any]) -> dict[str, Any] | None:
    """The finding's latest decision entry (``open`` → ``accepted`` / ``rejected``)."""
    return next(_decisions(f), None)


# The entry, in the history of a finding, of the stop that left it unfixed.
_LEFT = "left unfixed: the loop stopped"


def _left_since(f: dict[str, Any]) -> bool:
    """Whether a stop of the loop left ``f`` unfixed after its latest decision."""
    last = next((e for e in reversed(f["history"]) if _is_decision(e) or e["note"] == _LEFT), None)
    return last is not None and last["note"] == _LEFT


def _choice_to_fix(f: dict[str, Any]) -> str | None:
    """The note of the user's choice to fix ``f``; ``None`` when its latest decision is not that choice, or when the loop
    was stopped since, with the finding unfixed.

    Read through the defaults that made the same fix again (``_AGREED``), and through no other: the fix of another
    defect, accepted by default since, is not the one that the user chose.
    """
    entry = next((e for e in _decisions(f) if e["note"] != f"{AUTO}: {_AGREED}"), None)
    if entry is None or entry["to"] != "accepted" or _left_since(f):
        return None
    by, _, note = entry["note"].partition(": ")
    return str(note) if by == "user" else None


def _option(f: dict[str, Any]) -> str | None:
    """The option that the user chose for the fix of ``f``, with the orchestrator's reason when the choice is its;
    ``None`` when there is none, a "fix" that names no option included."""
    note = _choice_to_fix(f)
    if note is None:
        return None
    text = _who_and_why(note)[1]
    named = text.partition(" — ")[0] if _by_the_orchestrator(note) else text  # its form: the option — the reason
    return None if named.lower() in ("fix", "fix here") else text


def _decision_by_someone(f: dict[str, Any]) -> dict[str, Any] | None:
    """The finding's latest decision that is not a ``default-skip``.

    The walk skips the ``default-skip`` decisions, and only them: a triage
    default that rejects a re-raise of the finding confirms the decision
    taken before it, while a later decision by the user or the verifier
    replaces it.
    """
    return next((e for e in _decisions(f) if e["note"].partition(": ")[0] != "default-skip"), None)


def _rejected_by_the_user(f: dict[str, Any]) -> bool:
    """Whether the finding's last decision by someone is the user's rejection — a re-raise of it is a flip-flop."""
    entry = _decision_by_someone(f)
    return entry is not None and entry["to"] == "rejected" and entry["note"].partition(": ")[0] == "user"


def _left_for_a_follow_up(f: dict[str, Any]) -> bool:
    """Whether the finding's last decision by someone is a user rejection kept for a follow-up.

    A later "skip" or "fix" by the user ends it. The ``late-should-fix``
    source of ``_left_behind`` still reads the latest decision.
    """
    entry = _decision_by_someone(f)
    if entry is None:
        return False
    by, _, note = entry["note"].partition(": ")
    if by != "user":
        return False
    return note == _FOLLOWUP_NOTE or (_by_the_orchestrator(note) and note.endswith(f" — {_FOLLOWUP_NOTE}"))


def _key_order(key: str) -> tuple[int, int]:
    kind, _, num = key.partition("-")
    return (0 if kind == "F" else 1, int(num) if num.isdigit() else 0)


def _finding_item(f: dict[str, Any], why: str) -> dict[str, Any]:
    return {
        "key": f["id"],
        "kind": "finding",
        "why": why,
        "title": f["title"],
        "blocked": True,
        "round": f["round"],
        "source": f["source"],
        "verdict": f["verdict"],
        "severity": f["severity"],
        "where": f["where"],
        "note": f["note"],
        "evidence": f["evidence"],
        "reproduces_when": f["reproduces_when"],
    }


def _left_behind(
    ctx: _Ctx, data: dict[str, Any], story: str | None = None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """What the loop and the session leave behind, by key, and the discovery lines that do not parse; ``story`` is the
    text of the story, the worktree's by default.

    Four sources: a should-fix found too late to be fixed
    (``late-should-fix``), a finding accepted then left unfixed when the
    user stopped the loop (``unfixed-at-stop``), a finding the user
    rejected for a follow-up (``user-follow-up``, ``set --followup``; a
    later triage default that rejects a re-raise of it keeps it), and the
    story's discovery entries (``discovery``). An accepted finding is not
    ``unfixed-at-stop`` when its fix was named, before the stop or after it
    (``_is_fixed``), and only then.
    """
    unfixed = {f["id"] for f in _left_at_stop(data)} if _is_closed(data) else set()
    late = _late_note()
    items: dict[str, dict[str, Any]] = {}
    for f in data["findings"]:
        decision = _decision(f)
        if (
            f["state"] == "rejected"
            and f["rejected_by"] == "default-skip"
            and decision is not None
            and decision["to"] == "rejected"
            and decision["note"] == late
        ):
            items[f["id"]] = _finding_item(f, "late-should-fix")
        elif f["state"] == "rejected" and _left_for_a_follow_up(f):
            items[f["id"]] = _finding_item(f, "user-follow-up")
        elif f["id"] in unfixed:
            items[f["id"]] = _finding_item(f, "unfixed-at-stop")
    entries, malformed = _discoveries(_story(ctx) if story is None else story, ctx.issue)
    for n, entry in entries.items():
        items[f"D-{n}"] = {"key": f"D-{n}", "kind": "discovery", "why": "discovery", **entry}
    return items, malformed


def _candidates(items: dict[str, dict[str, Any]], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The items no record covers yet, findings first."""
    recorded = {key for record in records for key in record["keys"]}
    return [items[key] for key in sorted(items, key=_key_order) if key not in recorded]


def cmd_followups(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Read-only: the follow-ups still to file or drop, and the records so far."""
    data = load(ctx.path)
    records = _followups(data)
    items, malformed = _left_behind(ctx, data)
    closed = data["closed"] if _is_closed(data) else None
    return {
        "candidates": _candidates(items, records),
        "malformed": malformed,
        "closed": {"round": closed["round"], "note": closed.get("note")} if closed else None,
        "recorded": records,
    }


def _text_at(ctx: _Ctx, head: str, rel: str) -> str | None:
    """The file ``rel`` as the commit ``head`` holds it; ``None`` when it is not there."""
    listed = _git(ctx.root, "ls-tree", "--name-only", head, "--", rel)
    there = bool(listed.stdout.strip())
    shown = _git(ctx.root, "show", f"{head}:{rel}") if there else listed
    if shown.returncode != 0:
        _fail(f"{rel} could not be read at {head}", detail=shown.stderr.strip())
    return shown.stdout if there else None


def review_state(root: Path, issue: int, head: str) -> dict[str, Any]:
    """Where the review of ``issue`` stands in its worktree ``root``, for the check before its merge (``before_merge.py``).
    ``head`` is the pull request's, a commit that ``root`` has: the worktree may be behind it, so the ledger, the story
    and the code are read there. Read-only; raises :class:`LedgerError`.

    ``rounds``, ``findings``, ``fixed`` (resolved, or accepted with the fix named) and ``skipped`` (rejected) are
    counts. ``left``: the open findings, the accepted ones that nobody fixed and the follow-ups to offer, none that a
    record of ``followups`` covers. ``clean``: ``next-round`` says ``done``, nothing is left, and every discovery line of
    the story can be read: one that cannot is never offered. ``unreviewed``: code
    was committed after the last round, which a loop closed by a decision, or a factory one, ends with by rule. ``why``:
    the reason that ``next-round`` gives, what is left, and the lines that cannot be read.
    """
    ctx = _Ctx(root, issue, frozenset())
    data = _parsed(_text_at(ctx, head, ctx.rel), ctx.path)
    findings = data["findings"]
    nxt = _next(ctx, data, head=head)
    records = _followups(data)
    items, malformed = _left_behind(ctx, data, _text_at(ctx, head, task_names.names().story_path(issue)) or "")
    recorded = {key for record in records for key in record["keys"]}
    unfixed = [f["id"] for f in [*(f for f in findings if f["state"] == "open"), *_left_at_stop(data)]]
    left = sorted({*unfixed, *items} - recorded, key=_key_order)
    done = nxt["action"] == "done"
    why = [nxt["reason"] if done else f"{nxt['reason']} (next: {nxt['action']})"]
    if left:
        why.append(f"left: {', '.join(left)}")
    if malformed:
        lines = " | ".join(" ".join(raw.split()) for raw in malformed)
        why.append(f"discovery lines of the story that cannot be read, to correct: {lines}")
    return {
        "clean": done and not left and not malformed,
        "rounds": len(data["rounds"]),
        "findings": len(findings),
        "fixed": sum(f["state"] == "resolved" or (f["state"] == "accepted" and _is_fixed(f)) for f in findings),
        "skipped": sum(f["state"] == "rejected" for f in findings),
        "left": left,
        "unreviewed": not data["rounds"] or _since_last_round(ctx, data, head).code,
        "why": "; ".join(why),
    }


def _file(issue: int, title: str, body: str, labels: list[str], blocked: bool) -> dict[str, Any]:
    """File the follow-up as a sub-issue of the task — or adopt the one already filed; exit 1 when nothing is filed."""
    blockers = [issue] if blocked else []
    try:
        opening = body.split("\n", 1)[0].strip()
        existing, failed = issue_links.filed_already(issue_links.read_open_issues(), title, opening, issue)
        if failed:
            raise failed[0][1]
        if existing:
            links = issue_links.add_links(existing[0], parent=issue, blocked_by=blockers)
            return {"issue": existing[0], "status": "adopted", "duplicates": existing[1:], "links": links}
        created = create_issue.create_linked(title, body, labels, issue, blockers)
    except _GH_ERRORS as exc:
        raise LedgerError(1, "the issue could not be filed", detail=str(exc) or repr(exc)) from exc
    except ValueError as exc:  # `gh issue create` answered something that is not an issue URL
        raise LedgerError(1, "the issue may be created: its number could not be read", detail=str(exc)) from exc
    if "error" in created:
        _fail(created["error"], detail=created.get("detail"))
    return {"issue": created["issue_number"], "status": "created", "duplicates": [], "links": created.get("links", [])}


def cmd_followup(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Give one outcome to a group of candidates: file them as one linked issue, or drop them.

    Nothing is recorded unless an issue number is known or the group is
    dropped, so a failed filing is simply offered again.
    """
    data = load(ctx.path)
    records = _followups(data)
    if not _is_closed(data) and not (data["rounds"] and data["rounds"][-1].get("added")):
        _fail("follow-ups are recorded at the end of the review loop: the last round is not recorded")
    keys = [k.strip() for k in args.keys.split(",") if k.strip()]
    if not keys or len(set(keys)) != len(keys):
        _fail("--keys names no key, or one twice", key="keys")
    items, _malformed = _left_behind(ctx, data)
    open_keys = {c["key"] for c in _candidates(items, records)}
    for key in keys:
        if key not in items:
            _fail(f"{key} is not a follow-up candidate", key=key)
        if key not in open_keys:
            _fail(f"{key} already has an outcome", key=key)
    group = [items[key] for key in keys]
    if args.drop is not None:
        if not args.drop.strip() or args.title is not None:
            _fail("--drop needs a reason, and goes without --title", key="drop")
        record: dict[str, Any] = {"keys": keys, "outcome": "dropped", "reason": args.drop}
        out = record
    else:
        if not args.title or not args.title.strip() or args.kind is None:
            _fail("filing needs --title and --kind (or --drop '<reason>' to drop)", key="title")
        axes = _task_axes(ctx.issue)
        # The wider work of a bug is one issue of its own, a feature in the bug's own area.
        iceberg = any(item["kind"] == "discovery" and item["title"].startswith("Iceberg:") for item in group)
        if iceberg and len(group) > 1:
            _fail("an `Iceberg:` discovery is filed on its own", keys=keys)
        target = args.target or axes["target"]
        if target != axes["target"] and (iceberg or any(item["kind"] == "finding" for item in group)):
            _fail(f"a finding or an `Iceberg:` discovery lands in the task's own area ({axes['target']})", keys=keys)
        labels = [f"kind:{'feature' if iceberg else args.kind}", f"target:{target}"]
        opening = task_names.names().followup_opening(ctx.issue)
        body = ctx.read().strip()
        if not body:
            _fail("the issue body is read from stdin: it is empty")
        if body.split("\n", 1)[0].strip() != opening:
            body = f"{opening}\n\n{body}"
        blocked = any(item["blocked"] for item in group)
        filed = _file(ctx.issue, args.title, body, labels, blocked)
        record = {"keys": keys, "outcome": "filed", "issue": filed["issue"], "title": args.title}
        out = {**record, "status": filed["status"], "labels": labels, "blocked": blocked}
        out["duplicates"], out["links"] = filed["duplicates"], filed["links"]
        if any(link["status"] == "failed" for link in filed["links"]):
            retry = f"python SPHarness/scripts/issue_links.py add --issue {filed['issue']} --parent {ctx.issue}"
            out["hint"] = f"a link failed: run `{retry}{f' --blocked-by {ctx.issue}' if blocked else ''}` once"
    records.append(record)
    data["followups"] = records
    save(ctx.path, data)
    return out


# --- finish ---------------------------------------------------------------------


def _fixed_late(data: dict[str, Any]) -> str:
    """The sentence that names each finding fixed after the last round of a factory loop, that no review had checked. One
    that the user changed since is left out until its new fix is named."""
    late = [f for f in data["findings"] if f.get("fixed_late") and f["state"] == "accepted" and _is_fixed(f)]
    names = ", ".join(f"{f['id']} ({f['title']})" for f in late)
    return f" Fixed at the end and not reviewed: {names}." if late else ""


def _not_reviewed(ctx: _Ctx, data: dict[str, Any]) -> str | None:
    """The line of the PR comment that says what no round read after the last one; ``None`` when there is nothing.

    Code of the task is there after a stop, or when the short loop of a factory task ended by itself. The comment has its
    own line on the last fixes of a factory task: only what was committed after them is named here.
    """
    if not data["rounds"]:
        return "Not reviewed: the whole pull request."
    own = _since_last_round(ctx, data, "HEAD")
    if own.unread:
        left = ["changes that git could not tell apart"] if own.changed else []
    else:
        code = own.code
        if code and _is_closed(data) and "head" in data["closed"]:
            code = _own_changes(ctx, data["closed"]["head"], "HEAD", data["rounds"][-1].get("base_branch")).code
        told = (
            (own.merged, "the merge of the base"),
            (any(_is_text(path) for path in own.paths), "texts"),
            (code, "code of the task"),
        )
        left = [what for applies, what in told if applies]
    return f"Not reviewed after round {_last_round(data)}: {', '.join(left)}." if left else None


def _summary(data: dict[str, Any], records: list[dict[str, Any]], not_reviewed: str | None = None) -> str:
    """The PR comment that ends the loop: a summary line, the follow-ups, how it ended, what no round read, the ledger
    table."""
    states = [f["state"] for f in data["findings"]]
    n = _last_round(data)
    first = (
        f"Review loop: {n} round(s), {len(states)} finding(s) — "
        f"{states.count('resolved')} fixed, {states.count('rejected')} skipped"
    )
    if states.count("accepted"):
        first += f", {states.count('accepted')} accepted and not confirmed fixed"
    filed = [f"{'+'.join(r['keys'])} → #{r['issue']}" for r in records if r["outcome"] == "filed"]
    dropped = [f"{'+'.join(r['keys'])} ({r['reason']})" for r in records if r["outcome"] == "dropped"]
    lines = [f"{first}.", f"Follow-ups: {', '.join(filed) or 'none'}; not filed: {', '.join(dropped) or 'none'}."]
    for extension in data.get("extensions", []):
        who, why = _who_and_why(extension["note"])
        lines.append(f"One more round after round {extension['round']}, granted by the {who}: {why}.")
    closed = data.get("closed")
    if isinstance(closed, dict) and closed.get("round") == n and closed.get("decision") == "fixed":
        line = f"The last fixes, after round {n}, were not reviewed: CI checks them.{_fixed_late(data)}"
        who, why = _who_and_why(closed.get("note"))
        lines.append(line + (f" Decided by the {who}: {why}." if why else ""))
    elif isinstance(closed, dict) and closed.get("round") == n:
        who, why = _who_and_why(closed.get("note"))
        lines.append(f"Stopped by the {who} at round {n}" + (f": {why}" if why else "") + f".{_fixed_late(data)}")
    if not_reviewed:
        lines.append(not_reviewed)
    return "\n".join([*lines, "", _md(data)]) + "\n"


_COMMENT_RE = re.compile(r"Review loop: \d+ round\(s\)")


def _post_summary(ctx: _Ctx, body: str) -> str:
    """The one comment of the review on the pull request: posted, or updated in place when it no longer says what the
    ledger holds, after a new round or a decision that the user changed."""
    comments = json.loads(_gh(ctx, "pr", "view", "--json", "comments"))["comments"]
    ours = [c for c in comments if _COMMENT_RE.match(str(c.get("body", "")))]
    if not ours:
        _gh(ctx, "pr", "comment", "--body-file", "-", stdin=body)
        return "posted"
    if ours[-1]["body"].replace("\r\n", "\n").strip() == body.strip():
        return "already there"
    path = f"{issue_links.ISSUES}comments/{ours[-1]['url'].rpartition('-')[2]}"
    _gh(ctx, "api", path, "-X", "PATCH", "-F", "body=@-", "--silent", stdin=body)
    return "updated"


def cmd_finish(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """End the loop: commit the ledger, push, and post the PR comment, or bring it up to date.

    Refused while the loop is not done, or while a follow-up candidate has
    no outcome — the offer cannot be skipped.
    """
    data = load(ctx.path)
    records = _followups(data)
    action = _next(ctx, data, dirty=False)["action"]
    if action != "done":
        _fail("the review loop is not done", action=action, hint="run next-round")
    _require_clean_tree(ctx)
    items, malformed = _left_behind(ctx, data)
    pending = [c["key"] for c in _candidates(items, records)]
    if pending:
        _fail("follow-up candidates have no outcome yet", keys=pending, hint="file or drop each one with followup")
    committed = _commit_ledger(ctx, task_names.names().subject(ctx.issue, "review ledger"))
    _push(ctx)
    comment = _post_summary(ctx, _summary(data, records, _not_reviewed(ctx, data)))
    return {
        "committed": committed,
        "pushed": True,
        "comment": comment,
        "malformed": malformed,
        "settled": _settled_list(data["findings"]),
    }


# --- show ---------------------------------------------------------------------


def _file_changed(root: Path, path: str | None, sha: str | None, head: str) -> bool | None:
    """Whether ``path`` differs between ``sha`` and ``head``; ``None`` when nothing says it."""
    if path is None or sha is None:
        return None
    if all(_git(root, "cat-file", "-e", f"{rev}:{path}").returncode != 0 for rev in (sha, head)):
        return None
    return {0: False, 1: True}.get(_git(root, "diff", "--quiet", sha, head, "--", path).returncode)


def _capped_diff(root: Path, path: str, sha: str, head: str) -> str:
    lines = _git(root, "diff", sha, head, "--", path).stdout.splitlines()
    if len(lines) > DIFF_CAP:
        lines = lines[: DIFF_CAP - 1] + [f"... [truncated: {len(lines) - DIFF_CAP + 1} more lines]"]
    return "\n".join(lines)


def _md(data: dict[str, Any]) -> str:
    rows = [
        "| ID | Round | Source | Sev | Where | Title | State | By | Relation |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for f in data["findings"]:
        rel = f.get("relation")
        cells = [
            f["id"],
            str(f["round"]),
            f["source"],
            f["severity"],
            f["where"],
            f["title"],
            f["state"],
            f.get("rejected_by") or "",
            f"{rel['kind']} {rel['ref']}" if rel else "",
        ]
        rows.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    return "\n".join(rows)


def cmd_show(ctx: _Ctx, args: argparse.Namespace) -> Any:
    data = load(ctx.path)
    if args.format == "md":
        return _md(data)
    if args.head:
        return _with_file_changes(ctx, data, _commit_sha(ctx, args.head))
    return data


# --- CLI ----------------------------------------------------------------------


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise LedgerError(1, f"usage: {message}")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="review_ledger.py", description="Review-finding ledger")
    sub = parser.add_subparsers(dest="cmd", required=True, parser_class=_Parser)

    def common(name: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name)
        sp.add_argument("--issue", type=int, required=True)
        sp.add_argument("--root")
        return sp

    sr = common("start-round")
    sr.add_argument(
        "--force-full",
        action="store_true",
        help="the review that the user asks for: a full round, in a factory task too, whatever changed",
    )
    sr.add_argument(
        "--bug-product",
        action=argparse.BooleanOptionalAction,
        help="override the roster: the bug × product lane's reviewers, or not (default: read from the issue's labels)",
    )
    sr.add_argument(
        "--fixed-no-commit",
        action="store_true",
        help="the accepted findings are fixed although no commit shows it "
        "(a full round 2; from round 3 on, what the changes since the last round call for)",
    )
    common("next-round")
    common("consolidate")
    ad = common("add")
    ad.add_argument("--fallback", action="store_true", help="the verifier gave no usable answer: record unverified")
    common("triage")
    st = common("set")
    st.add_argument("--id", required=True)
    st.add_argument("--to", required=True, choices=("accepted", "rejected"))
    st.add_argument("--by", choices=("user",), help="required with --to rejected: whose decision is recorded")
    st.add_argument("--note")
    st.add_argument(
        "--followup",
        action="store_true",
        help="with --to rejected --by user: keep the finding for a follow-up issue "
        '(with --note, only one that starts with "orchestrator\'s answer:")',
    )
    cr = common("close-round")
    cr.add_argument(
        "--fixed",
        metavar="F-x,F-y",
        help="the accepted findings whose fix is committed: one that is not named is not fixed; "
        "run it again to add one",
    )
    cr.add_argument(
        "--fixed-late",
        metavar="F-x,F-y",
        help="the same, for a fix made after the last round of a factory task, of a finding that this round did not "
        "check: the pull request's comment names it as not reviewed",
    )
    cp = common("cap")
    cp.add_argument(
        "--decision",
        required=True,
        choices=("finish", "extend", "fixed"),
        help="finish: stop the loop, at any moment; extend: one more round, at the cap (product); "
        "fixed: a factory task's last fixes are committed, unreviewed, and each one is named",
    )
    cp.add_argument(
        "--fixed",
        metavar="F-x,F-y",
        help="with --decision finish or fixed: the accepted findings whose fix is committed and that close-round --fixed "
        "did not name; finish leaves the others as follow-ups, fixed is refused while one is missing",
    )
    cp.add_argument("--note")
    sh = common("show")
    sh.add_argument("--format", choices=("json", "md"), default="json")
    sh.add_argument("--head")
    common("followups")
    fu = common("followup")
    fu.add_argument(
        "--keys", required=True, help="comma-separated candidate keys of `followups`: one issue, or one drop"
    )
    fu.add_argument("--drop", metavar="REASON", help='drop the group, with the reason ("not yet" is one)')
    fu.add_argument("--title", help="file the group: the issue title (its body is read from stdin)")
    fu.add_argument("--kind", choices=targets.KINDS, help="file the group: bug when any item is a defect")
    fu.add_argument("--target", choices=targets.TARGETS, help="where the work lands (default: the task's own area)")
    common("finish")
    return parser


_COMMANDS = {
    "next-round": cmd_next_round,
    "start-round": cmd_start_round,
    "consolidate": cmd_consolidate,
    "add": cmd_add,
    "triage": cmd_triage,
    "set": cmd_set,
    "close-round": cmd_close_round,
    "cap": cmd_cap,
    "show": cmd_show,
    "followups": cmd_followups,
    "followup": cmd_followup,
    "finish": cmd_finish,
}


def answer(
    argv: list[str] | None, protected: frozenset[str], read: Callable[[], str] = lambda: sys.stdin.read()
) -> tuple[int, Any]:
    """The exit code and the answer of one command, its input given by ``read``, for another script too: its ``main``
    checked the settings, and gives the ``protected`` branches. An unexpected error is exit 2: a 1 may be the fault of the
    input, which the caller then asks for again."""
    try:
        args = build_parser().parse_args(argv)
        return 0, _COMMANDS[args.cmd](_Ctx(resolve_root(args.root), args.issue, protected, read), args)
    except LedgerError as exc:
        return exc.code, exc.payload
    except Exception as exc:
        traceback.print_exc()
        return 2, {"error": "unexpected error", "detail": f"{type(exc).__name__}: {exc}"}


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        names = task_names.require_names(args.root)  # --root, else the current directory: the same repository
        setting = task_base.require_setting(project_settings.main_checkout_of(resolve_root(args.root)), names)
    except LedgerError as exc:
        code, out = exc.code, exc.payload
    else:
        code, out = answer(argv, task_base.protected(setting))
    print(out if isinstance(out, str) else json.dumps(out, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
