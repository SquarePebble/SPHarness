#!/usr/bin/env python3
"""Finish a task: merge its PR once the local gate passed what will land and CI is green, then clean up.

Usage::

    SPHarness/sph SPHarness/scripts/finish_task.py [--work-dir PATH]
        [--merge-anyway] [--discard-local-work] [--delete-pushed COMMIT] [--keep-worktree]
        [--merged-pr task|earlier]

It only merges: ``abandon_task.py``, which imports the steps of the clean-up
from here, abandons a task. Run it from the task's worktree, and run it again until it says ``done``.
Each run reads the branch, its PR and the worktree, does every step it can,
and stops at the first point that needs a wait, the user's decision or a
fix. Nothing is removed on a doubt: an unreadable GitHub, local work not in
the PR, commits that only the branch on GitHub holds, a path that is not
provably this repository's worktree all stop the run with everything in place.

What a run does, by the state it finds:

- **an open PR** — reads its task's base, the issue's ``base:`` label, else
  the setting. A PR that goes to another base, whose green checks may be those
  of the base before, is ``blocked`` at once, and so is an issue whose labels
  give no base. Else it makes sure that the local gate passed what will land
  (below), then waits for CI up to :data:`WAIT_S` seconds (``pr_ready.py``
  is the wait and the verdict). ``ready``: merges exactly the validated
  head (``gh pr merge --merge --match-head-commit``), reads the PR until
  GitHub says that it is merged, then cleans up. On a base with a merge
  queue, GitHub first queues it: ``waiting``, and the next runs follow the
  queue, without asking for the merge again; out of the queue and still
  open is ``blocked``, and the run after it starts over.
  ``pending``: ``waiting``; after :data:`ASK_AFTER_S` of waiting on the
  same head, and again at each multiple of it, a ``question`` instead.
  A failed check, a draft, a conflict, local work: ``blocked``. When
  GitHub refuses the merge, the PR is read once more: merged meanwhile is
  the clean-up, a new commit is a new wait, anything else ``blocked``.
- **a merged PR** — the clean-up: the issue's base label set to the PR's
  base (``baseRefName``) and, when that base is not the repository's
  default branch, the issue closed (GitHub's ``Fixes #N``
  closes it only on a merge into the default branch); what the merge
  unblocked (``what_next.py``); the main checkout fast-forwarded to
  ``origin/<base>`` when it is on the PR's base, its ``SPHarness/`` brought
  to the recorded commit when it is a submodule (``harness_submodule.py``;
  a warning when it holds work or git fails, which also says what did not
  run when it holds no script), its agents rendered, the project's
  after-merge step run there; the remote branch deleted, the worktree
  removed, then the local branch deleted when the PR's head holds all of
  it; else it is kept, and a line says why. A failed label or close is a
  warning that names the command to run by hand. A ``question`` comes before
  all of it when the worktree holds local work, or the branch on GitHub
  commits that are not in the PR.
- **no PR, or a PR closed unmerged** — ``blocked``, nothing changed: there is
  nothing to merge, and ``message`` names ``/sph-abandon-task``.

**The local gate, on what will land.** An open PR that nothing blocks, and whose
checks have not failed, is merged only once the pre-commit run
(``verify.py --commit``) passed its content with its base in it:

1. the base is fetched, and a worktree behind the PR's head is brought to it;
2. when something not neutral (``targets.Classes``) arrived on the base since the
   branch last held it, the base is merged into the branch, by a merge commit. A
   conflict is ``blocked``, with nothing changed; so is a base that changed one of
   the project's own submodules, in any way: the finish touches none of them, and gives
   the commands that merge it by hand, or the facts when one moves, goes or is replaced,
   or when a version cannot be had (``other_submodules.py``);
3. when the record of the worktree (``gate_record.py``) is not of this content and
   this base, the worktree's own ``verify.py --commit`` runs. Red is ``blocked``;
   a gate that could not run, or that passed and left no record, is ``error``;
4. the merge is pushed, and GitHub waited for until it shows it: only then is CI
   read. A merge that is not pushed is undone, by this run or, when it was
   killed, by the next one (:func:`_undo_merge`), but never with a commit of the
   user's on top of it: that is local work;
5. once CI is green, the base and the head are read again. Anything new, there or
   when the merge is pushed, is ``waiting``: the next run starts over, as often as
   it happens.

After the merge, the content of GitHub's merge commit is compared with the one
that the gate passed. When they differ, a commit slipped in between the last reading and the
merge: the report names it, and the main checkout, once updated, runs its own
``verify.py --commit`` with the commit before the merge as its base. A red run, or
one that could not be made, as in a checkout on another branch, with files that
are not committed, or with a submodule of the project left at another version, is a
``Warning:`` line with the commands; the clean-up goes on. A PR that this finish did
not merge gets no such check.

What a run leaves for the next one is in a file of the worktree's git directory
(:func:`_state`). A second finish started in the same worktree meanwhile ends
``error`` at once, with nothing touched (:func:`_alone`).

What a branch holds is counted against what GitHub keeps without it: the
other branches of ``origin`` as they are now, not the local refs, which keep
those deleted there; and the PR, its head and its merge commit, once merged
or closed. The branch on GitHub is deleted at the commit that was counted: one
pushed meanwhile stops the run, and the next one asks.

A PR of a fork is the task's only when the fork's owner is the one of
``origin``: anyone may give a branch the task's name. A branch may go on from
the merge of its own PR: the setup of a reopened issue starts it again there,
and the user may bring it there by hand. The issue tells them apart, and the
message says it: closed, the PR is the task's; open, or closed as not planned,
which no merge does, it is the earlier work's, and the task has no PR until a
new one. After a merge into a branch
that is not the repository's default one, GitHub leaves the issue open: a
``question`` asks.

The protected branches — ``main``, ``master``, the project's setting
``base_branch`` and, once a PR exists, its base — are never taken for a
task branch nor deleted on origin.

The project's after-merge step: the main checkout's own
``verify.py --after-merge <worktree>``, run there with its harness
interpreter, runs the project's brick ``after_merge.sh`` (a baseline
refresh, for one; ``bricks.py``); its last non-empty line is reported,
nothing when it prints nothing, and a failure is a warning.

The flags are the user's decisions, passed back on the next run:

- ``--merge-anyway``: merge without waiting for green checks (with
  ``--admin`` when they are not green), without the local gate, before the merge
  or after it, and without a merge of the base; the report says so. Never without
  the user's explicit words. A changed base, a draft, a conflict or local work still block.
- ``--discard-local-work``: remove the worktree although it holds
  uncommitted files or commits that are not on GitHub.
- ``--delete-pushed``: delete the branch on GitHub although it holds commits
  that the question named; the commit is its tip then, and another tip asks
  again. Neither this flag nor the one before covers the other.
- ``--keep-worktree``: after a merge, do everything but remove the worktree;
  the branch on GitHub is kept too when it holds commits that are not in the
  PR.
- ``--merged-pr``: whose the merged PR is that the branch goes on from, this
  task's (``task``) or the earlier work's (``earlier``).

Output: one JSON object, every key always present. ``status`` is ``done``,
``waiting`` (run ``run`` again: CI, the merge queue, or a base or a head that
moved since it was checked), ``question`` (ask ``message``; each of
``answers`` carries the command to ``run`` for it, or ``null`` to stop),
``blocked`` (something to fix first) or ``error`` (GitHub or git could not
be read, bad arguments, the local gate gave no answer, a clean-up step failed:
nothing more was touched; ``message`` says when a merge of the base was pushed before).
``message`` is the text for the user, and holds what this run changed, one line for each step: the report,
``Worktree removed: <path>`` included, or the question, after the steps already made if any;
``failed`` the failed checks (``name``, ``link``, and ``log``: ``false`` for
a CI run that has none); ``pr`` and ``pr_url`` the PR.

The clean-up runs in this order: the remote branch is
deleted; the sessions the pipeline started for the task (``claude rm``,
the record of ``launchers/sessions.py``) are removed, except the one this
run is in (``launchers.claude_cli.is_current_session``, which holds across
``/clear``); every conversation started in the worktree or beneath it is
marked archived (``launchers.transcripts.archive_worktree``): it leaves the
desktop app's list and can still be resumed, and one that cannot be marked
is a warning of the report; the worktree is removed (or kept), and after a merge
the local branch deleted; the record is deleted, at
the path computed before the removal; then the run sweeps the
repository: every background session whose worktree is gone is
removed — this task's sessions started by hand included — and each is a
line of the report. After the removal nothing runs in the worktree or
reads the prefix again. ``close_session`` is the command that removes
the session this run is in (``close_session.py``), for that session to run
without asking: the run is ``done``, the worktree is removed
and the report holds nothing to act on (:func:`_to_act_on`); else
``null``, and the session stays open. When the worktree is kept,
``message`` ends with the command that removes the session. A removal
that fails is a warning of the report. The guard states of the record's
sessions are deleted, that one's included. When the worktree cannot be
removed, the run ends ``error`` with the record kept, holding only the
sessions not removed: the rerun removes no session twice and still finds
its own.

Project settings that cannot give the prefix or the base,
read from the main checkout before the issue is read from the branch, end
the run ``error``
before anything: the object then also carries ``error`` (``bad project
settings``, or ``directory not found``) and ``detail``, and nothing is
printed on stderr.

Exit codes: 0 done · 1 blocked · 2 error · 3 question · 4 waiting.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple

import change_set  # type: ignore[import-not-found]
import cleanup_worktree  # type: ignore[import-not-found]
import epic_docs  # type: ignore[import-not-found]
import gate_record  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import other_submodules  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import processes  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
import what_next  # type: ignore[import-not-found]

# Imported here, never inside a function: a merge of the base may replace the scripts under this run, and by the time of
# ``_remove_sessions`` the worktree this script was loaded from may be removed.
from launchers import claude_cli, sessions, sweep, transcripts  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    PrReadError,
    atomic_write,
    git_in,
    output_json,
    prs_of,
    read_issue,
    render_agents,
    run,
    run_gh,
)
from utils import last_line as _last_line  # type: ignore[import-not-found]

_SCRIPT = Path(__file__).resolve()
WAIT_S = 180
ASK_AFTER_S = 1800
# Whose a merged PR is that the task's branch goes on from: the values of --merged-pr.
OURS, EARLIER = "task", "earlier"
MERGE_S = 30  # how long a merge that GitHub accepted is followed at least, whatever is left of WAIT_S
_QUEUE_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) "
    "{ pullRequest(number: $number) { state headRefOid isInMergeQueue } } }"
)
# What the gate that the finish starts says, in the tree that it checks; it names there the file of its parts' output.
GATE_SAID = ".sph/verify/finish.log"
_WHOLE_OUTPUT = "[verify] whole output: "
EXIT_CODES = {"done": 0, "blocked": 1, "error": 2, "question": 3, "waiting": 4}

_BLOCKER_ADVICE = {
    "base-changed": "",  # _base_advice
    "uncommitted": "commit and push the local files, or drop them",
    "unpushed": "push the local commits, or drop them",
    "harness-unpushed": (
        f"commits inside {harness_submodule.NAME}/ are on no branch of its origin: push them to a branch of its "
        f"origin, or move {harness_submodule.NAME}/ to a commit that is on one"
    ),
    "draft": "mark the PR ready (gh pr ready {pr})",
    "conflict": "merge origin/{base} into the branch in the implement session, {then}and push",
}


def _now() -> float:
    return time.time()


@dataclass
class Task:
    work_dir: Path
    main_dir: Path
    branch: str
    issue: int
    # The project's default base, the setting base_branch.
    setting: str


class Stop(Exception):
    """The run ends here with this status and message."""

    def __init__(self, status: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class SettingsStop(Stop):
    """The project settings cannot give the task's names: the run ends ``error`` with ``error`` and
    ``detail``, the two keys of the stop the other scripts print (``task_names.stop_fields``)."""

    def __init__(self, exc: Exception) -> None:
        self.fields = task_names.stop_fields(exc)
        super().__init__("error", f"{self.fields['error']}: {self.fields['detail']}. Nothing was touched.")


class _BadArguments(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise _BadArguments(message)


def _result(
    status: str,
    message: str,
    *,
    pr: dict[str, Any] | None = None,
    run_again: str | None = None,
    answers: Sequence[dict[str, Any]] = (),
    failed: Sequence[dict[str, Any]] = (),
    close_session: str | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "message": message,
        "run": run_again,
        "answers": list(answers),
        "failed": list(failed),
        "pr": pr["number"] if pr else None,
        "pr_url": pr["url"] if pr else None,
        "close_session": close_session,
    }


def typed(name: str, where: Path) -> str:
    """How a command typed in ``where`` names the script ``name`` of this harness: by its whole path when that is not the
    one of ``where``, which may be of another version and not know a flag."""
    script, own = f"SPHarness/scripts/{name}", _SCRIPT.with_name(name)
    return script if (where / script).resolve() == own else str(own)


def _command(
    task: Task,
    args: argparse.Namespace,
    *extra: str,
    merged_pr: str | None = None,
    delete_pushed: str | None = None,
) -> str:
    """The command of this run, plus ``extra`` flags and the user's word on ``merged_pr`` and on ``delete_pushed``, for
    the next one."""
    flags = [
        flag
        for flag, given in (
            ("--merge-anyway", args.merge_anyway),
            ("--discard-local-work", args.discard_local_work),
            ("--keep-worktree", args.keep_worktree),
        )
        if given or flag in extra
    ]
    whose = merged_pr or args.merged_pr
    flags += [] if whose is None else ["--merged-pr", whose]
    pushed = delete_pushed or args.delete_pushed
    flags += [] if pushed is None else ["--delete-pushed", pushed]
    return shlex.join(harness_env.launched(args.script, "--work-dir", str(task.work_dir), *flags))


# --------------------------------------------------------------------------- #
# What the run works on
# --------------------------------------------------------------------------- #


def trees_of(work_dir: str | None) -> tuple[Path, Path]:
    """The work tree that ``work_dir``, else the current directory, is in, and the main checkout of its repository."""
    try:
        start = Path(work_dir or os.getcwd())
    except FileNotFoundError:
        raise SettingsStop(project_settings.DirectoryNotFound("the current directory no longer exists")) from None
    try:
        worktree = project_settings.toplevel_of(start)
    except subprocess.CalledProcessError:
        raise Stop("error", f"{start} is not a git work tree") from None
    try:
        return worktree, project_settings.listed_worktrees(worktree)[0].path
    except subprocess.CalledProcessError as exc:
        raise Stop("error", f"the main checkout of {worktree} could not be found: {_last_line(exc)}") from None


def project_of(main_dir: Path) -> tuple[task_names.TaskNames, str]:
    """The names of the run and the project's default base, read once from the main checkout; the first call sets the
    process's project."""
    try:
        names = task_names.names(main=main_dir)
        return names, task_base.setting(main_dir, names)
    except project_settings.SettingsError as exc:
        raise SettingsStop(exc) from None


def resolve_task(work_dir: str | None, on_main: str = "run finish-task in the task's worktree") -> Task:
    """The worktree, its branch and the main checkout; refuse what is not a task's worktree. ``on_main``: what to do
    from the main checkout instead."""
    worktree, main_dir = trees_of(work_dir)
    if worktree.resolve() == main_dir.resolve():
        raise Stop("error", f"{worktree} is the main checkout: {on_main}")
    names, setting = project_of(main_dir)
    branch = git_in(worktree, "branch", "--show-current").stdout.strip()
    issue = names.issue_from_branch(branch) if branch else None
    # No protected branch has a task's shape, so ``issue is None`` refuses each of them today. The first half stays
    # as a second guard: this script merges and deletes, and must never take a protected branch for a task's.
    if branch in task_base.protected(setting) or issue is None:
        raise Stop(
            "error",
            f"the worktree is on '{branch or 'a detached HEAD'}', not on a task branch {names.branch('<N>')}",
        )
    return Task(work_dir=worktree, main_dir=main_dir, branch=branch, issue=issue, setting=setting)


def _on_the_merge(task: Task, pr: dict[str, Any], tip: str) -> bool:
    """Whether the task's branch, whose commit is ``tip``, goes on from the merge of ``pr`` itself: a setup started it again from the base, once
    the issue was reopened, or the user brought it there by hand. A branch that merged the base holds that merge too, but
    not in its own line."""
    merge = (pr["mergeCommit"] or {}).get("oid")
    line = git_in(task.main_dir, "rev-list", "--first-parent", tip)
    if line.returncode != 0:
        raise Stop("error", f"the history of {task.branch} could not be read: {_last_line(line)}")
    return merge in line.stdout.split()


def _whose(task: Task, said: str | None, pr: dict[str, Any]) -> tuple[str | None, str]:
    """Whose is the merged ``pr`` that the task's branch goes on from, which git does not tell: :data:`OURS`,
    :data:`EARLIER`, or ``None`` when only the user can say; and why. ``said`` is the user's word. GitHub closes the issue
    at a merge into the default branch: one that is open there was reopened, for new work, and one closed as not planned
    was closed by hand, or by an abandon that did not end."""
    if said is not None:
        return said, "as you said"
    try:
        issue = read_issue(task.issue, "state,stateReason")
    except IssueReadError as exc:
        raise Stop("error", f"issue #{task.issue} could not be read ({exc}). Nothing was touched") from None
    if issue["state"].upper() == "CLOSED":
        if issue["stateReason"].upper() == "NOT_PLANNED":
            return EARLIER, f"issue #{task.issue} is closed as not planned"
        return OURS, f"issue #{task.issue} is closed"
    default, problem = _default_branch(task)
    if default is None:
        raise Stop("error", f"the repository's default branch could not be read ({problem}). Nothing was touched")
    if pr["baseRefName"] == default:
        return EARLIER, f"issue #{task.issue} is open"
    return None, f"issue #{task.issue} is open, as GitHub leaves it after a merge into {pr['baseRefName']}"


def read_prs(task: Task) -> list[dict[str, Any]]:
    """Every PR of the branch, the newest first. A failed read stops the run: it must never be taken for "no PR"."""
    fields = ("number", "url", "state", "baseRefName", "headRefOid", "mergeCommit")
    try:
        # From the main checkout: an abandoned task may have no worktree any more.
        found: list[dict[str, Any]] = prs_of(task.branch, fields, "--state", "all", forks=True, cwd=str(task.main_dir))
    except PrReadError as exc:
        raise Stop("error", f"the PR of {task.branch} could not be read from GitHub: {exc}") from None
    return found


def find_pr(
    task: Task, prs: list[dict[str, Any]], tip: str | None, said: str | None = None
) -> tuple[dict[str, Any] | None, str]:
    """Of ``prs``, the branch's PR (``number``, ``url``, ``base``, ``state``, and ``merge``, its merge commit): the open one, else the
    last merged, else the last closed; and what the report says of a merged one that the branch goes on from
    (:func:`_whose`), else ``""``. The earlier work's is not the task's. Its key ``asked`` is true when only the user can
    say whose it is. ``tip`` is the commit of the branch, ``None`` when it is gone; ``said`` the user's word on a merged
    one."""
    opened = [pr for pr in prs if pr["state"] == "OPEN"]
    merged = next((pr for pr in prs if pr["state"] == "MERGED"), None)
    whose, note = OURS, ""
    if merged is not None and not opened and tip is not None and _on_the_merge(task, merged, tip):
        whose, why = _whose(task, said, merged)
        if whose == EARLIER:
            note = f"#{merged['number']}, merged before, is taken for the earlier work's: {why}."
            prs = [pr for pr in prs if pr["number"] > merged["number"]]
            merged = None
        else:
            note = f"#{merged['number']}, which this branch goes on from, is taken for this task's: {why}."
            note = note if whose == OURS else why
    closed = next((pr for pr in prs if pr["state"] == "CLOSED"), None)
    pr = opened[0] if opened else merged or closed
    if pr is None:
        return None, note
    found: dict[str, Any] = {
        "number": pr["number"],
        "url": pr["url"],
        "base": pr["baseRefName"] or "",
        "state": pr["state"],
    }
    return {**found, "merge": (pr["mergeCommit"] or {}).get("oid"), "asked": whose is None}, note


def ask_whose(task: Task, args: argparse.Namespace, pr: dict[str, Any], why: str) -> dict[str, Any]:
    """The question of a merged PR that nothing tells whose it is."""
    question = (
        f"PR #{pr['number']} of {task.branch} is merged into {pr['base']}, and the branch goes on from that merge "
        f"({why}). Is it this task's PR, or the one of earlier work, the task having started again since?"
    )
    answers = [
        {"answer": "this task's: do what follows a merge", "run": _command(task, args, merged_pr=OURS)},
        {"answer": "the earlier work's: the task has no PR", "run": _command(task, args, merged_pr=EARLIER)},
    ]
    return _result("question", question, pr=pr, answers=answers)


def _origin(task: Task) -> dict[str, str]:
    """The branches that origin has now, each with its commit. That of the task's branch is here afterwards: git skips
    in silence a commit that it does not have, and the branch would seem to hold nothing."""
    heads = task_base.remote_heads(task.main_dir)
    if isinstance(heads, str):
        raise Stop("error", f"origin could not be read, so nothing was removed: {heads}")
    tip = heads.get(task.branch)
    # Fetched only when it is missing: GitHub may delete the branch by itself right after a merge.
    if tip is not None and git_in(task.main_dir, "cat-file", "-e", f"{tip}^{{commit}}").returncode != 0:
        fetch = git_in(task.main_dir, "fetch", "--no-recurse-submodules", "origin", tip)
        if git_in(task.main_dir, "cat-file", "-e", f"{tip}^{{commit}}").returncode != 0:
            raise Stop(
                "error",
                f"the commits of {task.branch} on GitHub could not be fetched, so nothing was removed: "
                f"{_last_line(fetch)}",
            )
    return heads


def _beyond(task: Task, origin: dict[str, str], tip: str | None, *known: str | None) -> dict[str, str]:
    """The commits that ``tip`` holds and that neither ``known`` nor another branch of ``origin`` holds: the subject of
    each by its hash, the newest first."""
    if tip is None:
        return {}
    others = [commit for branch, commit in origin.items() if branch != task.branch]
    kept = [commit for commit in (*known, *others) if commit is not None]

    def read() -> dict[str, str]:
        result = git_in(task.main_dir, "rev-list", "--pretty=oneline", "--ignore-missing", tip, "--not", *kept)
        if result.returncode != 0:
            raise Stop("error", f"the commits of {task.branch} could not be counted: {_last_line(result)}")
        lines = (line.partition(" ") for line in result.stdout.splitlines())
        return {commit: subject for commit, _, subject in lines}

    found = read()
    # Another branch may hold them at a commit that is not here yet: a newer base merged from another computer.
    if found and git_in(task.main_dir, "fetch", "--no-recurse-submodules", "origin").returncode == 0:
        found = read()
    return found


def _local_work(task: Task, base: str, unpushed: int) -> dict[str, Any]:
    """What only this worktree holds: uncommitted lines, ``unpushed`` commits, and commits of the submodule
    ``SPHarness/`` that are on no branch of its own, but for what ``base`` already records."""
    status = git_in(task.work_dir, "status", "--porcelain")
    if status.returncode != 0:
        raise Stop("error", f"the worktree's state could not be read: {_last_line(status)}")
    try:
        inside = pr_ready.harness_unpushed(str(task.work_dir), "HEAD", f"origin/{base}", branch=base)
    except harness_submodule.GitError as exc:
        raise Stop("error", f"the worktree's state could not be read: {exc}") from None
    return {
        "uncommitted": [line.strip() for line in status.stdout.splitlines() if line.strip()],
        "unpushed": unpushed,
        "harness_unpushed": inside,
    }


def _shown(lines: list[str]) -> str:
    return ", ".join(lines[:10]) + (", …" if len(lines) > 10 else "")


def _named(commits: dict[str, str]) -> str:
    return _shown([f"{commit[:10]} {subject}" for commit, subject in commits.items()])


def _every(commits: dict[str, str]) -> str:
    """:func:`_named`, uncut: what the report owes whole."""
    return ", ".join(f"{commit[:10]} {subject}" for commit, subject in commits.items())


def _lost_with_worktree(task: Task, local: dict[str, Any]) -> list[str]:
    """What the removal of the worktree loses: the project's own commits stay on the local branch, the submodule's go
    with the worktree."""
    lost = ["the uncommitted files"] if local["uncommitted"] else []
    if local["harness_unpushed"] and not harness_submodule.is_empty(task.work_dir):
        lost.append(f"the commits inside {harness_submodule.NAME}/")
    return lost


def _describe_local(task: Task, local: dict[str, Any]) -> str:
    parts = []
    if local["uncommitted"]:
        parts.append(f"{len(local['uncommitted'])} uncommitted or untracked file(s) ({_shown(local['uncommitted'])})")
    if local["unpushed"]:
        parts.append(f"{local['unpushed']} commit(s) that are not on GitHub")
    if local["harness_unpushed"]:
        parts.append(harness_submodule.describe(task.work_dir, local["harness_unpushed"]))
    return " and ".join(parts)


# --------------------------------------------------------------------------- #
# The clean-up steps
# --------------------------------------------------------------------------- #


def _delete_remote_branch(task: Task, tip: str | None, done: list[str], pr_base: str | None = None) -> None:
    """Delete the task's branch on origin at ``tip``, the commit it was read at, and at no other; ``None``: it was not
    there."""
    if task.branch in task_base.protected(task.setting, pr_base):
        raise Stop("error", f"refusing to delete the protected branch {task.branch}")
    deleted = task_base.delete_remote_branch(task.main_dir, task.branch, tip)
    if isinstance(deleted, str):
        raise Stop("error", f"the remote branch {task.branch} could not be deleted: {deleted}")
    if deleted:
        done.append(f"Remote branch {task.branch} deleted.")


def _remove_worktree(task: Task, done: list[str]) -> None:
    # The process leaves the directory it is about to delete.
    os.chdir(task.main_dir)
    error = cleanup_worktree.remove_worktree(task.work_dir)
    if task.work_dir.exists():
        raise Stop("error", f"the worktree could not be removed: {error}")
    if error:
        git_in(task.main_dir, "worktree", "prune")
    done.append(f"Worktree removed: {task.work_dir}")


def _delete_local_branch(task: Task, head: str, own: int, done: list[str]) -> None:
    """Once the worktree is gone: delete the local branch when ``head``, the merged PR's, holds its tip, which a
    ``git branch -d`` does not tell after a squash; else keep it, and say how many commits are its ``own``. Never stops
    the run."""
    ref = f"refs/heads/{task.branch}"
    held = git_in(task.main_dir, "merge-base", "--is-ancestor", ref, head)
    if held.returncode == 1:
        why = (
            f"it holds {own} commit(s) that neither the merged PR nor another branch on GitHub has"
            if own
            else "it goes past the merged PR, and GitHub still has every commit of it"
        )
        done.append(f"The local branch {task.branch} is kept: {why}.")
        return
    deleted = git_in(task.main_dir, "branch", "-D", task.branch) if held.returncode == 0 else held
    if deleted.returncode != 0:
        done.append(
            f"Warning: the local branch {task.branch} could not be deleted ({_last_line(deleted)}): "
            f"git branch -D {task.branch}, in the main checkout."
        )
        return
    done.append(f"Local branch {task.branch} deleted: the merged PR holds all of it.")


def _unblocked(task: Task) -> str:
    """What the merge of this task unblocked, as text; never stops the clean-up."""
    try:
        result = what_next.ready(task.issue)
    except Exception as exc:  # noqa: BLE001 — a report line, never worth stopping the clean-up
        return f"What this merge unblocked could not be read: {str(exc) or repr(exc)}"
    text = f"What this merge unblocked:\n\n{result['table']}"
    if result["unblocked"]:
        text += "\n\nTo start one, from the main checkout: /sph-setup-task --issue <N>"
    return text


def _update_main(task: Task, base: str, done: list[str]) -> bool:
    """Fast-forward the main checkout to ``origin/<base>``, the merged PR's base, when it is on that branch, then bring
    its submodule ``SPHarness/`` to the recorded commit; False when it is not there afterwards."""
    # Without the submodules: one that cannot be fetched, as when its address changed, would stop the update of the rest.
    fetch = git_in(task.main_dir, "fetch", "--no-recurse-submodules", "origin")
    if fetch.returncode != 0:
        done.append(f"Warning: origin could not be fetched in the main checkout ({_last_line(fetch)}).")
        return False
    branch = git_in(task.main_dir, "branch", "--show-current").stdout.strip()
    if not base or branch != base:
        done.append(f"Warning: the main checkout is on '{branch}', not on {base}: it was left as it is.")
        return False
    merge = git_in(task.main_dir, "merge", "--ff-only", f"origin/{base}")
    if merge.returncode != 0:
        done.append(f"Warning: the main checkout could not be fast-forwarded to origin/{base} ({_last_line(merge)}).")
        return False
    done.append(f"Main checkout fast-forwarded to origin/{base}.")
    harness = harness_submodule.update(task.main_dir)
    if harness is not None and harness.done:
        done.append(harness.text)
    elif harness is not None:
        skipped = (
            " — the agents were not rendered and the project's after-merge step did not run: once "
            f"{harness_submodule.NAME}/ is filled, run SPHarness/sph SPHarness/scripts/render_agents.py there."
        )
        done.append(f"Warning: {harness.text}{'' if _main_script(task, 'render_agents.py') else skipped}")
    return True


def _default_branch(task: Task) -> tuple[str | None, str]:
    """The repository's default branch on GitHub, or ``None`` and why it could not be read."""
    result = run_gh(["repo", "view", "--json", "defaultBranchRef"], check=False, cwd=str(task.main_dir))
    try:
        name = json.loads(result.stdout)["defaultBranchRef"]["name"] if result.returncode == 0 else None
    except ValueError, TypeError, KeyError:
        name = None
    return (name, "") if isinstance(name, str) and name else (None, _last_line(result))


def _record_base(task: Task, pr: dict[str, Any], done: list[str]) -> None:
    """After a merge: the issue's base label is the PR's base, and the issue is closed when that base is not
    the repository's default branch, where ``Fixes #N`` does not close it. Never stops the clean-up: each failure
    is a ``Warning:`` line that names the command to run by hand."""
    base, issue = pr["base"], task.issue
    problem = task_base.problem(base, task_names.names())
    if problem is not None:
        done.append(
            f"Warning: the PR's base {base!r} is not a base this pipeline uses ({problem}): the issue's base label "
            f"was not set and #{issue} was not closed."
        )
        return
    wanted = task_base.label(base)
    edit = f"gh issue edit {issue} --add-label {wanted}"
    close_args = ["issue", "close", str(issue), "--comment", f"Merged into {base} by #{pr['number']}."]
    close = shlex.join(["gh", *close_args])
    try:
        data = read_issue(issue, "state,labels")
    except IssueReadError as exc:
        done.append(
            f"Warning: issue #{issue} could not be read ({exc}): label it by hand ({edit}, removing any other base: "
            f"label) and, when {base} is not the repository's default branch and the issue is still open, close it "
            f"({close})."
        )
        return
    error = task_base.set_label(task.main_dir, issue, base, data["labels"])
    if error is not None:
        done.append(f"Warning: {error}.")
    elif not task_base.unchanged(data["labels"], base):
        done.append(f"Issue #{issue} labelled {wanted}.")
    # An issue already closed — by Fixes #N on the default branch — needs no default branch read.
    if data["state"].upper() != "OPEN":
        return
    name, problem = _default_branch(task)
    if name is None:
        done.append(
            f"Warning: the repository's default branch could not be read ({problem}): when it is not "
            f"{base} and #{issue} is still open, run {close}."
        )
        return
    if name == base:
        return
    closed = run_gh(close_args, check=False, cwd=str(task.main_dir))
    if closed.returncode != 0:
        done.append(f"Warning: issue #{issue} could not be closed ({_last_line(closed)}): run {close}.")
        return
    done.append(f"Issue #{issue} closed: merged into {base}.")


def _main_script(task: Task, name: str) -> Path | None:
    """The script ``name`` of the main checkout's harness; ``None`` when it is not there, and its step does not run."""
    script = task.main_dir / "SPHarness" / "scripts" / name
    return script if script.is_file() else None


def _main_is_built(task: Task, step: str, done: list[str]) -> bool:
    """Whether the main checkout has its harness environment; a ``Warning:`` line that skips ``step`` when it is
    missing."""
    missing = harness_env.missing(task.main_dir)
    if missing is not None:
        done.append(f"Warning: {step} was skipped: {missing}.")
    return missing is None


def _render_main(task: Task, done: list[str]) -> None:
    """Render main's agents with main's own renderer: the merge may have brought newer templates."""
    if _main_script(task, "render_agents.py") is None:
        return
    if not _main_is_built(task, "the render of main's agents", done):
        return
    why = render_agents(task.main_dir)
    if why is None:
        done.append("Agents rendered on main.")
    else:
        done.append(
            f"Warning: the agents could not be rendered on main ({why}); "
            "run SPHarness/sph SPHarness/scripts/render_agents.py there."
        )


def _after_merge(task: Task, done: list[str]) -> None:
    """Run the project's after-merge step in the main checkout, with the worktree's path."""
    script = _main_script(task, "verify.py")
    if script is None:
        return
    if not _main_is_built(task, "the after-merge step", done):
        return
    step = harness_env.command(task.main_dir, str(script), "--after-merge", str(task.work_dir))
    result = run(step, check=False, cwd=str(task.main_dir))
    if result.returncode != 0:
        command = shlex.join(harness_env.launched("SPHarness/scripts/verify.py", "--after-merge", str(task.work_dir)))
        done.append(f"Warning: the after-merge step failed ({_last_line(result)}): {command}, in the main checkout.")
        return
    lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    if lines:
        done.append(lines[-1])


def _touches_shipped(task: Task, pr: dict[str, Any], done: list[str]) -> bool:
    """The PR changes a path ``targets.Classes`` calls shipped with the main checkout's setting ``paths``, the
    worktree being about to go; ``False`` when the files are unreadable, and with a ``Warning:`` line when the setting
    is.

    GitHub's list of the PR's files, every page: it has no limit of lines, and a merged PR keeps it.
    """
    files = f"repos/{{owner}}/{{repo}}/pulls/{pr['number']}/files?per_page=100"
    result = run_gh(
        ["api", "--paginate", files, "--jq", ".[].filename"],
        check=False,
        cwd=str(task.main_dir),
    )
    if result.returncode != 0:
        return False
    try:
        classes = targets.Classes(task.main_dir)
        return any(classes.is_shipped(line.strip()) for line in result.stdout.splitlines())
    except project_settings.SettingsError as exc:
        done.append(f"Warning: whether a release ships this change could not be told: bad project settings ({exc}).")
        return False


def _remove_sessions(task: Task, done: list[str]) -> tuple[Path | None, str | None]:
    """Remove the sessions the pipeline started for the task, but the one this run is in; return the record's
    path and that session's id.

    Called before the worktree is removed. The session this
    run is in (``launchers.claude_cli.is_current_session``: its job directory,
    or ``CLAUDE_CODE_SESSION_ID``) is kept: it prints the report, and
    ``close_session`` removes it. Each removal, or why it failed, is a line of ``done``, the report's. The
    guard state of every session of the record is deleted, the own one's
    included. The record then keeps only the sessions not
    removed, so that a rerun after a failed worktree removal removes no
    session twice and still finds its own. The path is ``None`` when there
    is no record, or one that cannot be used: it is kept, being the only
    list of the task's sessions. Never stops the run.
    """
    path = sessions.record_path(task.main_dir, task.issue)
    if path is None or not path.exists():
        return None, None
    record, problem = sessions.read(path)
    if problem is not None:
        # Kept, not deleted: it is the only list of the task's sessions.
        done.append(
            f"Warning: the session record {path} could not be used ({problem}), so no session was removed: "
            "list the task's sessions with claude agents and remove each with claude rm <id>."
        )
        return None, None
    own = None
    others = []
    for entry in record["sessions"]:
        if claude_cli.is_current_session(entry["id"]):
            own = entry["id"]
        else:
            others.append(entry)
    # In parallel: each ``claude rm`` may take its whole timeout, and the
    # finish runs under the caller's command timeout.
    errors = claude_cli.remove_sessions([entry["id"] for entry in others])
    for entry in record["sessions"]:
        # The guard's files sit beside the record (``sessions.sessions_dir``).
        sessions.forget_guard_state(path.parent, entry["id"])
    removed = set()
    for entry, error in zip(others, errors, strict=True):
        if error is None:
            removed.add(entry["id"])
            done.append(f"Session removed: {entry['title']}.")
        else:
            done.append(
                f"Warning: the session {entry['title']} could not be removed ({error}); "
                f"remove it with claude rm {entry['id']}."
            )
    # Under the record's lock, from its current content: a hand-off may have added a session meanwhile.
    sessions.drop_sessions(path, removed)
    return path, own


def _archive_conversations(task: Task, done: list[str]) -> None:
    """Mark archived the conversations of the worktree, those of the sessions just removed and any other: the desktop
    app lists each of them until then. Never stops the run."""
    count, failed = transcripts.archive_worktree(task.work_dir)
    if count:
        done.append(
            f"{count} conversation{'s' if count > 1 else ''} of the worktree archived, out of the desktop app's list: "
            "claude --resume <session id> still opens each."
        )
    done.extend(f"Warning: {reason}: it may stay listed in the desktop app." for reason in failed)


def _delete_record(path: Path | None, done: list[str]) -> None:
    """Delete the task's session record, at the path :func:`_remove_sessions` computed before the worktree went, and
    the files of its runs: their conversations stay with Claude Code."""
    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError as exc:
        done.append(f"Warning: the session record {path} could not be deleted ({exc}).")
    shutil.rmtree(sessions.runs_dir(path), ignore_errors=True)


def _remove_command(session: str) -> str:
    return f"claude rm {session}"


def _to_act_on(done: Sequence[str]) -> bool:
    """Whether the report holds something to act on, a warning: the session that shows it then stays open."""
    return any(line.startswith("Warning:") for line in done)


def _close_command(task: Task, own: str | None) -> str | None:
    """The command that closes ``own``, the session of this run, once the run has removed the worktree; ``None`` when
    there is none. Made before that removal, after which nothing of the project is read. The script and
    its launcher are the main checkout's, by their whole paths: the session's shell is in no directory of the project any
    more. A main checkout that could not be updated may lack one of them; and once the record is deleted, the script knows the session by
    the worktree, which the settings, as this task or another left them, may no longer give: then ``claude rm``.
    """
    if own is None:
        return None
    script = task.main_dir / "SPHarness" / "scripts" / "close_session.py"
    try:
        known = sweep.in_worktree_of(task.main_dir, task.issue, {"cwd": str(task.work_dir)})
    except project_settings.SettingsError:
        known = False
    command = harness_env.launched(script, "--issue", str(task.issue), own)
    if not (known and script.is_file() and Path(command[0]).is_file()):
        return _remove_command(own)
    return shlex.join(command)


# --------------------------------------------------------------------------- #
# The paths
# --------------------------------------------------------------------------- #


def _stopped(
    stop: Stop, so_far: list[str], pr: dict[str, Any] | None, again: str = "Run finish-task again once this is fixed."
) -> dict[str, Any]:
    """A step of the clean-up failed: say what was done before it, and ``again``, that a rerun picks up from there."""
    lines = [*so_far, f"Then it stopped: {stop.message}.", again]
    return _result(stop.status, "\n".join(lines), pr=pr)


def nothing_to_merge(task: Task, pr: dict[str, Any] | None, note: str = "") -> dict[str, Any]:
    """No PR, or a PR closed unmerged: the finish only merges, so it changes nothing and names what abandons a task.
    ``note`` is what the report says of the merged PR of earlier work."""
    what = f"{task.branch} has no PR." if pr is None else f"PR #{pr['number']} was closed without being merged."
    opened = "open its PR" if pr is None else f"open a PR again (gh pr reopen {pr['number']}, or a new one)"
    script = typed("abandon_task.py", task.work_dir)
    command = shlex.join(harness_env.launched(script, "--work-dir", str(task.work_dir)))
    lines = [
        f"{what}{f' {note}' if note else ''} There is nothing to merge, and nothing was changed.",
        f"- To merge its work: {opened} from the implement session, then run finish-task again.",
        f"- To abandon the task: /sph-abandon-task, which asks before it removes anything. A project that does not have "
        f"that command yet: {command}",
    ]
    return _result("blocked", "\n".join(lines), pr=pr)


def _ask_after_merge(
    task: Task,
    pr: dict[str, Any],
    local: dict[str, Any],
    mine: dict[str, str],
    tip: str | None,
    pushed: dict[str, str],
) -> str:
    """The question before the clean-up of a merged PR: what is not in it, what a yes loses, which is only what nothing
    else keeps, and what becomes of the branch on GitHub. ``mine`` are the commits of the worktree that are not in the
    PR, ``pushed`` those of the branch on GitHub, whose tip is ``tip``."""
    facts, lost = [f"PR #{pr['number']} is merged."], []
    if any(local.values()):
        facts.append(f"The worktree holds {_describe_local(task, local)}.")
        lost = _lost_with_worktree(task, local)
    if pushed:
        facts.append(
            f"The branch {task.branch} on GitHub holds {len(pushed)} commit(s) that are not in the PR: "
            f"{_named(pushed)}."
        )
        gone = {commit: subject for commit, subject in pushed.items() if commit not in mine}
        if gone:
            which = "them" if len(gone) == len(pushed) else f"{len(gone)} of them ({_named(gone)})"
            facts.append(f"This worktree does not have {which}.")
            lost.append(f"the {len(gone)} commit(s) that only GitHub has")
    if lost:
        facts.append(f"A yes loses {' and '.join(lost)}.")
    if mine:
        facts.append("The commits of the worktree stay on the local branch.")
    if tip is not None and not pushed:
        facts.append("The branch on GitHub is deleted either way: nothing there is lost.")
    facts.append(f"Remove the worktree{' and the branch on GitHub' if pushed else ''}?")
    return " ".join(facts)


def after_merge(
    task: Task, args: argparse.Namespace, pr: dict[str, Any], verdict: dict[str, Any], note: str = ""
) -> dict[str, Any]:
    """The PR is merged: everything that follows, in the order that keeps a rerun possible. ``verdict`` gives its head
    and what only the worktree holds; ``note`` is there when the branch goes on from that merge."""
    base, head = pr["base"], verdict["head_sha"]
    merged = f"PR #{pr['number']} is merged into {base}." + (f" {note}" if note else "")
    state = _state(task)
    # A merge that this finish asked for, in this run or in one before; "" or how the user's word had it made.
    how = state.get("asked_how") if state.get("merge_asked") == head else None
    done = [] if how is None else [f"Merged{how}: head {head[:10]}."]
    try:
        origin = _origin(task)
        tip = origin.get(task.branch)
        # Of the worktree, and of the branch on GitHub: what neither the PR nor another branch there holds.
        mine = _beyond(task, origin, f"refs/heads/{task.branch}", head, pr["merge"])
        pushed = _beyond(task, origin, tip, head, pr["merge"])
        unpushed = len(mine.keys() - pushed.keys())
        # Past the merge, the base's own commits are not in the PR, and are no work.
        local = _local_work(task, base, unpushed) if note else {**verdict["local"], "unpushed": unpushed}
    except Stop as stop:
        # The merge may have just been made.
        return _stopped(stop, [merged, *done], pr)
    needed = ["--discard-local-work"] if any(local.values()) and not args.discard_local_work else []
    ask_pushed = bool(pushed) and args.delete_pushed != tip
    if (needed or ask_pushed) and not args.keep_worktree:
        question = _ask_after_merge(task, pr, local, mine, tip, pushed)
        yes = _command(task, args, *needed, delete_pushed=tip if ask_pushed else None)
        no = "no, keep the worktree" + (" and the branch on GitHub" if pushed else "")
        answers = [
            {"answer": "yes", "run": yes},
            {"answer": no, "run": _command(task, args, "--keep-worktree")},
        ]
        return _result("question", "\n".join([*done, question]), pr=pr, answers=answers)

    # Before the report: it sees the close.
    _record_base(task, pr, done)
    unblocked = _unblocked(task)
    updated = _update_main(task, base, done)
    if updated:
        _render_main(task, done)
        _after_merge(task, done)
    try:
        checked = [*_told(state, base), *(_landed(task, pr, head, updated) if how == "" else [])]
    except Stop as stop:
        return _stopped(stop, [merged, *done], pr)
    done = [*checked, *done]
    # release.py ships the project's base, the setting base_branch.
    release = base == task.setting and _touches_shipped(task, pr, done)
    try:
        if args.keep_worktree and pushed:
            done.append(
                f"The branch {task.branch} on GitHub is kept: it holds {len(pushed)} commit(s) that are not in the "
                f"merged PR ({_named(pushed)})."
            )
        else:
            _delete_remote_branch(task, tip, done, base)
        record, own = _remove_sessions(task, done)
        close = None if args.keep_worktree else _close_command(task, own)
        _archive_conversations(task, done)
        if args.keep_worktree:
            done.append(f"Worktree kept, with its local work: {task.work_dir}")
            done.append(f"The local branch {task.branch} is kept: that worktree is on it.")
        else:
            _remove_worktree(task, done)
            _delete_local_branch(task, head, len(mine), done)
    except Stop as stop:
        return _stopped(stop, [merged, *done], pr)

    _delete_record(record, done)
    done.extend(sweep.sweep_and_warn(task.main_dir))
    parts = ["\n".join([merged, *done]), unblocked]
    if release:
        parts.append(
            "Production code was merged: run /sph-release from the main checkout "
            "(or claude --agent sph-release there) when you want to ship it."
        )
    if args.keep_worktree and own is not None:
        parts.append(
            f"This session stays listed until you remove it: {_remove_command(own)}. A message written in it before "
            'that brings its conversation back in the desktop app\'s list, as "Untitled": archive it there from its menu.'
        )
    return _result("done", "\n\n".join(parts), pr=pr, close_session=None if _to_act_on(done) else close)


def _own_file(task: Task, name: str) -> Path | None:
    """The file ``name`` of the worktree's own git directory, which goes with the worktree."""
    result = git_in(task.work_dir, "rev-parse", "--absolute-git-dir")
    return Path(result.stdout.strip()) / name if result.returncode == 0 else None


def _state_file(task: Task) -> Path | None:
    """What one run leaves for the next."""
    return _own_file(task, "sph-finish-wait.json")


def _other_pushed(task: Task) -> str:
    """What the finish that runs in this worktree has done so far, for the one that it stops: whether the PR is merged
    is its own to say."""
    state = _state(task)
    pushed = state.get("pushed") or []
    if pushed:
        did = f"It pushed a merge of the base to the branch, {pushed[-1]['commit'][:10]}."
    elif "line" in (state.get("merging") or {}):
        did = "It is pushing a merge of the base to the branch."
    else:
        did = "No merge of the base was pushed so far."
    return f"this one touched nothing. {did}"


@contextlib.contextmanager
def _alone(task: Task) -> Iterator[None]:
    """While the block runs, no other finish runs in this worktree: it would undo the merge that this one is checking.
    Where the lock cannot be had for another reason, the run goes on without it."""
    path = _own_file(task, "sph-finish.lock")
    with contextlib.ExitStack() as held:
        try:
            if path is not None:
                handle = held.enter_context(open(path, "a", encoding="utf-8"))
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("error", f"another finish is running in this worktree: {_other_pushed(task)}") from None
        except OSError:
            pass
        yield


def _state(task: Task) -> dict[str, Any]:
    """What the last runs left in :func:`_state_file`; empty when there is nothing to read.

    - ``pr`` — the PR that the rest is about, but for ``merging`` (:func:`_of_this_pr`);
    - ``head_sha``, ``since``, ``seen``, ``asked`` — the wait on a head (:func:`waiting`);
    - ``merge_asked`` — the head whose merge GitHub accepted; ``asked_how``, what the report says of the user's "merge
      anyway", ``""`` without these words;
    - ``merging`` — the merge of the base under way (:func:`_take_merge`): ``from``, ``commit``, and ``commits``, what
      it brings; ``line``, what the report will say of it, from the moment its push starts;
    - ``pushed`` — the merges of the base that were pushed, ``from`` and ``commit`` of each;
    - ``told`` — the lines of the report on the local gate, before the merge; ``landed``, those of after it.
    """
    path = _state_file(task)
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path is not None else None
    except OSError, ValueError:
        state = None
    return state if isinstance(state, dict) else {}


def _keep(task: Task, **entries: Any) -> bool:
    """Write ``entries`` in the state, the others kept, and drop those that are ``None``; whether it is written."""
    path = _state_file(task)
    if path is None:
        return False
    state = {name: value for name, value in {**_state(task), **entries}.items() if value is not None}
    try:
        atomic_write(path, json.dumps(state))
    except OSError:
        return False
    return True


def _of_this_pr(task: Task, pr: dict[str, Any]) -> None:
    """Drop what the state holds of an earlier PR of this worktree, which its user kept after the merge."""
    state = _state(task)
    if state.get("pr") != pr["number"]:
        _keep(task, **{**dict.fromkeys(state), "pr": pr["number"]})


def waiting(
    task: Task, args: argparse.Namespace, pr: dict[str, Any], verdict: dict[str, Any], *, merging: bool = False
) -> dict[str, Any]:
    """CI is not finished, or, ``merging``, GitHub accepted the merge and has not made it: say so, or ask once the wait
    on this head has lasted :data:`ASK_AFTER_S`.

    The wait is counted across runs, from the first one that saw this head
    pending; it starts again when nobody has run finish-task for
    :data:`ASK_AFTER_S` (a session that was closed and reopened later).
    """
    state = _state(task)
    now = _now()
    try:
        same_wait = state["head_sha"] == verdict["head_sha"] and now - float(state["seen"]) < ASK_AFTER_S
        since, asked = float(state["since"]), int(state["asked"])
    except TypeError, KeyError, ValueError:
        same_wait = False
    if not same_wait:
        since, asked = now, 0
    if merging:
        # Their "merge anyway" was for the checks that they saw: the next runs follow the merge that it asked for.
        args = argparse.Namespace(**{**vars(args), "merge_anyway": False})
    elapsed = now - since
    ask = elapsed >= (asked + 1) * ASK_AFTER_S
    if ask:
        asked = int(elapsed // ASK_AFTER_S)
    head = verdict["head_sha"]
    _keep(task, head_sha=head, since=since, seen=now, asked=asked)
    if not merging:
        _keep(task, merge_asked=None, asked_how=None)
    where = f"{'Merge' if merging else 'CI'} of PR #{pr['number']}: {verdict['detail']}"
    if not ask:
        message = f"{where} (waiting for {int(elapsed // 60)} min)."
        return _result("waiting", message, pr=pr, run_again=_command(task, args))
    choice = "Keep waiting, or stop?" if merging else "Keep waiting, stop, or merge anyway?"
    question = f"{where}, after {int(elapsed // 60)} minutes of waiting. {choice}"
    answers = [
        {"answer": "keep waiting", "run": _command(task, args)},
        {"answer": "stop and leave everything as it is", "run": None},
    ]
    if not merging:
        answers.append({"answer": "merge anyway", "run": _command(task, args, "--merge-anyway")})
    return _result("question", question, pr=pr, answers=answers)


def _task_base(task: Task, pr: dict[str, Any]) -> tuple[str | None, list[str]]:
    """The base that the task of an open ``pr`` has now, and the labels of its issue. ``None`` for a merged or closed PR,
    which has gone where it goes."""
    if pr["state"] != "OPEN":
        return None, []
    try:
        return task_base.of_issue(task.issue, task.setting, task_names.names())
    except IssueReadError as exc:
        raise Stop("error", f"issue #{task.issue} could not be read ({exc}). Nothing was touched") from None


def _after_a_merge_of_the_base(task: Task) -> str:
    """What a merge of the base asks for in this worktree, in the advice that sends to one: nothing for a directory."""
    return f"then run {harness_submodule.COMMAND}, " if harness_submodule.is_submodule(task.work_dir) else ""


def _checked_with(task: Task, base: str) -> str:
    """How the PR gets a new commit, the only one that CI checks with ``base``."""
    merge = f"git merge {shlex.quote(f'origin/{base}')}"
    return (
        f"in the implement session, git fetch origin, {merge} ({_after_a_merge_of_the_base(task)}or, with nothing to "
        "merge, git commit --allow-empty), and push"
    )


def _base_advice(task: Task, pr: dict[str, Any], base: str, labels: list[str]) -> str:
    """What to do with a PR that goes to ``pr["base"]`` and not to ``base``, its task's: the ways out that exist, the
    user's choice when there are two."""
    new, number = pr["base"], str(pr["number"])
    ways, gone = [], []
    problem = task_base.problem(new, task_names.names())
    if problem is None:
        edit = task_base.edit_command(task.issue, new, labels)
        ways.append(
            f"{new} is right: {_checked_with(task, new)}. Last, for it lets the merge through: {edit} (if GitHub says "
            f"that the label does not exist, {task_base.make_command(new)} first)"
        )
    else:
        gone.append(f"{new} cannot be a task's base ({problem})")
    heads = task_base.remote_heads(task.main_dir, [base])
    if isinstance(heads, str) or base in heads:
        back = shlex.join(["gh", "pr", "edit", number, "--base", base])
        ways.append(f"{base} is right: {back}, then push a commit if one was pushed since the change")
    else:
        gone.append(f"{base} is no longer on GitHub")
    if not ways:
        ways.append(f"give the PR a base that a task may have: gh pr edit {number} --base <branch>")
    choice = "; ".join(gone) if gone else "the user says which base is right"
    known = f"the checks of {base} say nothing of {new}, and running them again from their link keeps {base}"
    listed = [f"  {n}. {way}." for n, way in enumerate(ways, 1)]
    return "\n".join([f"{known}. What to do, {choice}:", *listed, *_submodules_if_right(task, new)])


def _submodules_if_right(task: Task, base: str) -> list[str]:
    """What goes with :func:`_checked_with` for the PR's ``base``, which the user has not said to be the right one yet:
    what it did to the project's own submodules. Nothing for a branch that cannot be a task's base."""
    if task_base.problem(base, task_names.names()) is not None:
        return []
    return _submodules_changed(task, base, _head(task), lead=f"If {base} is right: ")


def _off_record(task: Task, local: dict[str, Any]) -> str | None:
    """What to do when the submodule of the worktree is not at the recorded commit, as after a merge of the base, which
    moves that commit and not the files; its own commits, if any, are saved first."""
    try:
        what = harness_submodule.off_record(task.work_dir)
    except harness_submodule.GitError:
        return None
    if what is None:
        return None
    when = ", once its commits are pushed" if local["harness_unpushed"] else ""
    return f"- {harness_submodule.NAME}/ is not at the commit that the project records{when}: {what}"


# What is said of a submodule whose folder is not what is recorded, by the ``why`` of ``other_submodules.Behind``.
_WHY_BEHIND = {
    "version": (
        "is not at the version that the project records, and is no local file to commit: a merge leaves its folder as it "
        "was. Only when this task moves it: git add -f -- {quoted}, which records the version that is there in its place"
    ),
    "below": "holds a submodule that is not at its recorded version",
    "moved": "was moved to {path}, and its folder is no local file to commit: a merge leaves it where it was",
    "replaced": "was replaced by another submodule, and is no local file to commit: a merge leaves its folder as it was",
    "misled": (
        "is no longer the folder that its repository serves, as after a merge that was filled in, then undone: git reads "
        "another folder in its place, and fails once that one is deleted, unless a git submodule update of this one came "
        "before"
    ),
    "gone": (
        "is the folder of a submodule that the project no longer has there: what it left is no local file to commit, "
        "beside what the project tracks there, if anything"
    ),
}


def _others_off_record(task: Task) -> list[str]:
    """:func:`_off_record` for the project's own submodules: a commit would record again the former version of one that a
    merge by hand left behind. Whether the task moves it is not guessed."""
    tree = task.work_dir
    lines = [
        f"- {path} is in conflict: decide which version to keep, as for any conflict, then bring its folder in line with it"
        for path in other_submodules.in_conflict(tree)
    ]
    left = other_submodules.behind(tree, gone=True)
    if not left:
        return lines
    lines += [
        f"- {each.folder} {_WHY_BEHIND[each.why].format(path=each.path, quoted=shlex.quote(each.folder))}"
        for each in left
    ]
    notes, commands = _to_recorded(tree, left)
    run_it = (
        [f"To bring it to what the project records, run in the worktree: {' && '.join(commands)}"] if commands else []
    )
    return [*lines, *notes, *run_it]


def blocked(
    task: Task, pr: dict[str, Any], verdict: dict[str, Any], base: str | None, labels: list[str]
) -> dict[str, Any]:
    """An open PR that cannot be merged as it is: what blocks, and what to do. ``base`` is its task's, by the ``labels``
    of the issue."""
    lines = [f"PR #{pr['number']} cannot be merged: {verdict['detail']}."]
    lines += [
        f"- failed check {check['name']}: {check['link']}"
        if check["log"]
        else f"- CI run {check['name']}, which has no log to read: {check['link']}"
        for check in verdict["failed"]
    ]
    hard = [code for code in verdict["blockers"] if code in _BLOCKER_ADVICE]
    then = _after_a_merge_of_the_base(task)
    advice = dict(_BLOCKER_ADVICE)
    if harness_submodule.is_empty(task.work_dir):
        # It cannot tell where the commit that the PR records is: nothing was made there to push.
        advice["harness-unpushed"] = f"{harness_submodule.NAME}/ is empty, run: {harness_submodule.COMMAND}"
    # Which base is right is not known yet: no other advice sends commits of the new one into the branch.
    said = {code: advice[code].format(pr=pr["number"], base=pr["base"], then=then) for code in hard}
    if base is not None and "base-changed" in hard:
        said.pop("conflict", None)
        said["base-changed"] = _base_advice(task, pr, base, labels)
    lines += [f"- {code}: {text}" for code, text in said.items()]
    if "conflict" in said:
        lines += _submodules_changed(task, pr["base"], verdict["head_sha"])
    if verdict["local"]["uncommitted"]:
        off_record = _off_record(task, verdict["local"])
        lines += [off_record] if off_record else []
        try:
            lines += _others_off_record(task)
        except harness_submodule.GitError as exc:
            lines.append(
                f"Whether a submodule of the project is as recorded could not be read ({exc}): look before a commit."
            )
        lines.append("Uncommitted or untracked: " + _shown(verdict["local"]["uncommitted"]))
    # A merge of the base that this finish pushed is on the branch, though the PR is not merged.
    lines += _told(_state(task), pr["base"])
    lines.append("The PR was not merged, and nothing was removed. Run finish-task again once this is fixed.")
    if hard:
        lines.append('"merge anyway" does not get past a changed base, a draft, a conflict or local work.')
    else:
        lines.append('Merging despite a failed check takes the user\'s explicit "merge anyway".')
    return _result("blocked", "\n".join(lines), pr=pr, failed=verdict["failed"])


def _read_merge(task: Task, pr: dict[str, Any]) -> dict[str, Any] | None:
    """The ``base`` that ``pr`` was merged into, which may not be the one listed: it may have been retargeted on GitHub
    while the run waited for CI; and ``merge``, its merge commit. ``None`` while it is not merged, or when GitHub cannot
    say."""
    command = ["pr", "view", str(pr["number"]), "--json", "state,baseRefName,mergeCommit"]
    result = run_gh(command, check=False, cwd=str(task.work_dir))
    try:
        view = json.loads(result.stdout) if result.returncode == 0 else {}
        if view.get("state") != "MERGED" or not view["baseRefName"]:
            return None
        return {"base": view["baseRefName"], "merge": (view["mergeCommit"] or {}).get("oid")}
    except ValueError, TypeError, KeyError, AttributeError:
        return None


def _until[T](read: Callable[[], T | None], deadline: float) -> T | None:
    """What ``read`` gives, asked again at the pace of the readings of CI until it gives something or ``deadline`` is
    past."""
    while True:
        found = read()
        left = deadline - pr_ready._now()
        if found is not None or left <= 0:
            return found
        pr_ready._sleep(min(pr_ready.POLL_S, left))


def _queued(pr: dict[str, Any]) -> dict[str, Any]:
    """What GitHub says of ``pr`` and its merge queue: ``state``, ``headRefOid``, ``isInMergeQueue``, which
    ``gh pr view`` does not give. Raises ``issue_links.LinkError`` when it cannot say."""
    fields = ["-F", "owner={owner}", "-F", "name={repo}", "-F", f"number={pr['number']}"]
    data = issue_links.graphql(["-f", f"query={_QUEUE_QUERY}", *fields])
    try:
        found = data["data"]["repository"]["pullRequest"]
        return {key: found[key] for key in ("state", "headRefOid", "isInMergeQueue")}
    except (TypeError, KeyError) as exc:
        raise issue_links.LinkError(f"an answer that cannot be read ({exc!r})") from None


def _follow_queue(task: Task, args: argparse.Namespace, pr: dict[str, Any], deadline: float) -> dict[str, Any] | None:
    """An earlier run asked GitHub for the merge: the end of this run while it is neither made nor given up. ``None``
    when no merge was asked for, or when there is nothing left to follow: merged, closed, or a new commit, whose CI is
    waited for as any other's."""
    asked = _state(task).get("merge_asked")
    if not asked or pr["state"] != "OPEN":
        return None
    seen: dict[str, Any] | None = None
    unread = ""

    def read() -> dict[str, Any] | None:
        nonlocal seen, unread
        try:
            seen = _queued(pr)
        except issue_links.LinkError as exc:
            seen, unread = None, str(exc)
        still = seen is None or (seen["state"] == "OPEN" and seen["headRefOid"] == asked and seen["isInMergeQueue"])
        return None if still else seen

    settled = _until(read, deadline)
    if settled is None:
        detail = (
            f"it was asked for, and GitHub could not say whether the PR is still in the merge queue ({unread})"
            if seen is None
            else "the PR is in the merge queue"
        )
        return waiting(task, args, pr, {"head_sha": asked, "detail": detail}, merging=True)
    if settled["state"] != "OPEN" or settled["headRefOid"] != asked:
        return None
    _keep(task, merge_asked=None, asked_how=None, since=None)
    message = (
        f"PR #{pr['number']} left the merge queue without being merged: {pr['url']} says why (a check of the queue that "
        "failed, a conflict, or someone took it out).\nNothing was removed. Run finish-task again to ask for the merge "
        "again."
    )
    return _result("blocked", message, pr=pr)


# --------------------------------------------------------------------------- #
# The local gate, on what will land
# --------------------------------------------------------------------------- #


class _Checked(NamedTuple):
    """The commit ``head`` of the PR, whose content the local gate passed with the base in it. ``worked``: the gate ran
    or a merge was pushed, and what was read of the PR before is old."""

    head: str
    worked: bool


class _Gate(NamedTuple):
    """How a run of the gate ended: ``outcome``, :data:`_GREEN`, :data:`_RED` or what stopped it; ``verdict``, its last
    line; ``whole``, the file that holds its output."""

    outcome: str
    verdict: str
    whole: Path


_UNWRITTEN = "the state of this finish could not be written."
_GREEN, _RED, _NOT_RUN = "green", "red", "not run"


def _head(task: Task) -> str:
    """The commit that the worktree is at."""
    return str(git_in(task.work_dir, "rev-parse", "HEAD").stdout.strip())


def _pushed_before(task: Task) -> str:
    """What an error says of the branch on GitHub: an earlier run, or this one, may have pushed a merge of the base. To be
    asked once the merge under way is settled (:func:`_undo_merge`): when it cannot be, the push that was cut is not
    known, and what says so is the reason that is given."""
    state = _state(task)
    pushed = state.get("pushed") or []
    if not pushed:
        cut = "line" in (state.get("merging") or {})
        return "The PR is not merged." if cut else "Nothing was merged or pushed."
    return f"The PR is not merged. This finish pushed a merge of its base before that, {pushed[-1]['commit'][:10]}."


def _evaluate(
    task: Task, pr: dict[str, Any], base: str | None, deadline: float, expected: str | None = None
) -> dict[str, Any]:
    """``pr_ready.evaluate`` until ``deadline``. A merge of the base that was pushed, and that GitHub does not show yet,
    would read as local work: it is waited for first."""

    def read() -> dict[str, Any]:
        wait = max(0, round(deadline - pr_ready._now()))
        found: dict[str, Any] = pr_ready.evaluate(pr["number"], str(task.work_dir), wait, base=base, expected=expected)
        return found

    verdict = read()
    if _not_shown(task, verdict):
        shown_by = max(deadline, pr_ready._now() + MERGE_S)
        verdict = _until(lambda: None if _not_shown(task, now := read()) else now, shown_by) or verdict
    return verdict


def _not_shown(task: Task, verdict: dict[str, Any]) -> bool:
    """Whether the worktree is at the last merge of the base that was pushed, and ``verdict`` was read on the head before
    it."""
    last = (_state(task).get("pushed") or [None])[-1]
    return (
        last is not None
        and "unpushed" in verdict["blockers"]
        and not {"merged", "closed"}.intersection(verdict["blockers"])
        and verdict["head_sha"] == last["from"]
        and _head(task) == last["commit"]
    )


def _start_over(task: Task, args: argparse.Namespace, pr: dict[str, Any], why: str) -> dict[str, Any]:
    """``waiting``: what was checked is not what would land, or cannot be merged yet. As often as it happens: each time is
    a new content."""
    times = len(_state(task).get("pushed") or [])
    so_far = f" The branch was brought up to {pr['base']} {times} time(s) so far." if times else ""
    message = f"PR #{pr['number']} is not merged yet: {why}. The next run starts over.{so_far}"
    return _result("waiting", message, pr=pr, run_again=_command(task, args))


def _fetched_base(task: Task, base: str) -> str:
    """The commit of ``base`` on origin, fetched now."""
    try:
        return str(epic_docs.fetched(task.work_dir, base))
    except epic_docs.Failure as exc:
        raise Stop("error", f"{base} could not be fetched: {exc.detail}. {_pushed_before(task)}") from None


def _move(task: Task, commit: str, *how: str, left: str | None = None) -> str | None:
    """Move the worktree to ``commit`` by the git command ``how``, then its submodule ``SPHarness/`` to the commit
    recorded there, which git leaves behind; ``None``, or why it could not. No other submodule is recorded otherwise there
    (:func:`_other_submodules`). ``left`` is a commit that the history will not hold any more: what it records of
    ``SPHarness/`` is no work of the user's."""
    known = harness_submodule.recorded(task.work_dir, left) if left is not None else None
    moved = git_in(task.work_dir, *how, commit)
    if moved.returncode != 0:
        return str(_last_line(moved))
    harness = harness_submodule.update(task.work_dir, [known] if known is not None else [])
    return None if harness is None or harness.done else str(harness.text)


# What the checkout that comes before git's update of a submodule does, and what that update alone does.
_IGNORED_NAMED = (
    "A checkout that stops names files that git ignores in a submodule and that the new version tracks: put them aside, "
    "then run the commands again."
)
_NOTHING_ELSE = "Nothing is to run, and nothing to delete, until it can be had: the next finish then says what to do."
_NO_COMMAND = (
    "A submodule moved, went or was replaced: no command is right in every layout, and none is given. Bring each folder to "
    "what the project records, and delete what is left over, once what you want to keep is saved."
)
_IGNORED_LOST = (
    "Deleting or replacing a folder loses the files that git ignores there, and an update replaces those that the new "
    "version tracks: they are to show to the user first."
)


def _work_to_save(tree: Path, paths: Iterable[str], *, versions: bool = True) -> list[str]:
    """A line for each work that the filled submodules of ``tree`` at ``paths`` hold; ``versions`` as in
    ``other_submodules.work_in``."""
    held = [other_submodules.work_in(tree / path, versions=versions) for path in paths]
    return [f"Work to save first: {line}." for lines in held for line in lines]


def _work_of(task: Task, names: Iterable[str]) -> list[str]:
    """:func:`_work_to_save` for the submodules ``names`` that the worktree has filled."""
    folders = other_submodules.filled(task.work_dir)
    return _work_to_save(task.work_dir, [folders[name] for name in names if name in folders])


def _submodules_changed(task: Task, base: str, head: str, *, lead: str = "") -> list[str]:
    """What the advice that sends to a merge of ``base`` says of the project's own submodules that it changed since
    ``head`` left it: facts, after ``lead``, and no command. A merge by hand leaves their folders at the former version,
    which a ``git add -A`` would record again."""
    try:
        done = other_submodules.done_by(task.work_dir, head, _fetched_base(task, base))
    except (Stop, harness_submodule.GitError) as exc:
        return [
            f"{lead}Whether {base} also changed a submodule of the project could not be read ({exc}): look before a commit."
        ]
    if not done:
        return []
    return [
        f"{lead}{base} also changed submodules of the project, which the finish never touches:",
        *_what_it_did(task, done),
    ]


def _what_it_did(task: Task, done: dict[str, str], below: Iterable[str] = ()) -> list[str]:
    """What a merge does to the submodules, ``done`` as ``other_submodules.done_by`` says it, with the lines on those
    ``below``, and what to look at."""
    try:
        work = _work_of(task, done)
    except harness_submodule.GitError as exc:
        work = [f"The work that their folders hold could not be read ({exc}): look before you delete one."]
    return [
        *(f"  - {each}" for each in done.values()),
        *below,
        "A merge does not change what their folders hold. Once it is made, with any conflict solved, bring each folder in "
        "line with what you decided to keep, before any git add -A or commit, which would record its former version again.",
        _IGNORED_LOST,
        *work,
    ]


def _displaced(tree: Path, folders: list[Path]) -> list[str]:
    """What to say of the submodules below others that do not keep their place."""
    return [f"  - {each.relative_to(tree)}: does not keep its place in the new version" for each in folders]


def _missing(tree: Path, versions: list[other_submodules.Lacking]) -> list[str]:
    """What to say of the versions that the submodules of ``tree`` could not fetch."""
    return [
        f"The version {commit[:10]} of {inside.relative_to(tree)} could not be fetched from {', nor from '.join(asked)}: "
        "it was never pushed there, or there was no answer."
        for inside, commit, asked in versions
    ]


def _to_recorded(tree: Path, left: list[other_submodules.Behind]) -> tuple[list[str], list[str]]:
    """What to know before the submodules ``left`` of ``tree`` are brought to what is recorded, and the commands that do
    it, none when one of them does not keep its place or when a version is missing."""
    work = _work_to_save(tree, [each.folder for each in left], versions=False)
    ways = {each.folder: each.way for each in left if each.way is not None}
    found = other_submodules.to_run(tree, ways, facts=len(ways) < len(left))
    notes = [*_displaced(tree, found.displaced), *work]
    if found.lacking:
        return [*notes, *_missing(tree, found.lacking), _IGNORED_LOST, _NOTHING_ELSE], []
    if found.facts:
        return [*notes, _NO_COMMAND, _IGNORED_LOST], []
    return [*notes, *([_IGNORED_NAMED] if found.guarded else [])], found.commands


def _by_hand(task: Task, merge: str, commit: str) -> list[str]:
    """How to have ``commit``, by the git command ``merge``, with every submodule that is filled: the commands to run in
    the implement session, what is missing, or, when one of them does not keep its place, what that commit does."""
    tree = task.work_dir
    found = other_submodules.by_hand(tree, commit)
    facts = []
    if found.facts:
        done = other_submodules.done_by(tree, "HEAD", commit)
        facts = _what_it_did(task, done, _displaced(tree, found.displaced))
    if found.lacking:
        return [*facts, *_missing(tree, found.lacking), _NOTHING_ELSE]
    harness = [harness_submodule.COMMAND] if harness_submodule.recorded(tree, commit) else []
    commands = " && ".join(["git fetch origin", merge, *harness, *found.commands])
    then = "SPHarness/sph SPHarness/scripts/verify.py --commit; then commit and push."
    if found.facts:
        return [
            *facts,
            _NO_COMMAND,
            f"In the implement session: {commands}, then bring the folders in line, then {then}",
        ]
    return [*([_IGNORED_NAMED] if found.guarded else []), f"In the implement session: {commands}, then {then}"]


def _other_submodules(task: Task, pr: dict[str, Any], commit: str, who: str, merge: str) -> dict[str, Any] | None:
    """``blocked``, with nothing touched, when ``commit``, which ``who`` brings, changes one of the project's own
    submodules: their folders hold files that only this worktree has. ``merge`` is the git command that takes that commit
    by hand."""
    changed = other_submodules.changed(task.work_dir, commit)
    if not changed:
        return None
    paths = ", ".join(dict.fromkeys(path for each in changed.values() for path in each))
    lines = [
        f"PR #{pr['number']} cannot be merged: {who} changed submodules of the project ({paths}). The "
        "finish touches none of them: nothing was done, and they are brought in by hand."
    ]
    how = _by_hand(task, merge, commit)
    lines += [line for line in _work_of(task, changed) if line not in how] + how
    lines += _told(_state(task), pr["base"])
    lines.append("The PR was not merged, and nothing was removed. Run finish-task again once this is done.")
    lines.append('"merge anyway" merges the PR as it is on GitHub.')
    return _result("blocked", "\n".join(lines), pr=pr)


def _merged_aside(task: Task, base: str, head: str, tip: str) -> str | list[str]:
    """The merge of ``tip``, the commit of ``base``, into the branch at ``head``, made aside: the worktree has not
    changed. Or the files in conflict."""
    made = git_in(task.work_dir, "merge-tree", "--write-tree", "--name-only", "--no-messages", head, tip)
    lines = made.stdout.splitlines()
    if made.returncode == 1:
        return list(dict.fromkeys(lines[1:]))
    if made.returncode == 0:
        # What `git merge` reads by itself.
        signs = git_in(task.work_dir, "config", "--type=bool", "--get", "commit.gpgSign").stdout.strip() == "true"
        message = f"Merge remote-tracking branch 'origin/{base}' into {task.branch}"
        options = [*(["-S"] if signs else []), "-p", head, "-p", tip, "-m", message]
        made = git_in(task.work_dir, "commit-tree", *options, lines[0])
    if made.returncode != 0:
        why = f"{base} could not be merged into {task.branch}: {_last_line(made)}."
        raise Stop("error", f"{why} {_pushed_before(task)}")
    return str(made.stdout.strip())


def _take_merge(task: Task, base: str, head: str, commit: str) -> None:
    """Bring the worktree from ``head`` to ``commit``, the merge of ``base`` made aside. The state names it first:
    whatever stops this run, the next one knows that commit from one of the user's (:func:`_undo_merge`). Its errors
    leave what was pushed to its caller, which knows it once that merge is undone."""
    brought = gate_record.commits(task.work_dir, head, f"{commit}^2", neutral=True)
    if not _keep(task, merging={"from": head, "commit": commit, "commits": brought}):
        raise Stop("error", _UNWRITTEN)
    why = _move(task, commit, "merge", "--ff-only")
    if why is not None:
        raise Stop("error", f"the worktree could not take the merge of {base}: {why}.")


def _undo_merge(task: Task) -> str | None:
    """Undo the merge of the base that is not pushed, of this run or of one that was killed; nothing when there is none.
    With a commit on top of it, which is the user's, it is left as it is, and reads as local work. ``None``, or why it
    could not be undone: the next run tries again. One whose push was cut may have reached GitHub: then it stays, and
    counts as pushed."""
    merging = _state(task).get("merging")
    if merging is None:
        return None
    made, back = merging["commit"], merging["from"]
    if "line" in merging:
        reached = _reached(task, made)
        if isinstance(reached, str):
            return (
                f"Whether the merge of the base {made[:10]} reached GitHub could not be read ({reached}): it is left in "
                "the worktree. Run finish-task again."
            )
        if reached:
            _was_pushed(task)
            return None
    # Back already when only the update of the submodule had failed.
    if _head(task) in (made, back):
        try:
            # First: git refuses the whole move for one file, and names it on no line of its own.
            names = ("diff", "--name-only", "--ignore-submodules=all")
            edited = set(harness_submodule.answer(task.work_dir, *names, "HEAD").splitlines())
            moved = harness_submodule.answer(task.work_dir, *names, back, "HEAD").splitlines()
            held = [path for path in moved if path in edited]
            why = _move(task, back, "reset", "--keep", left=made)
        except harness_submodule.GitError as exc:
            held, why = [], str(exc)
        if why is not None:
            files = f"files that the merge brought were changed since, {', '.join(held)}: commit or drop them"
            return (
                f"The merge of the base that this finish made in the worktree, {made[:10]}, could not be undone: "
                + (f"{files}, then run finish-task again." if held else f"{why}.")
            )
    _keep(task, merging=None)
    return None


def _run_gate(tree: Path, base: str, *options: str) -> _Gate:
    """The pre-commit run of ``tree``, by its own ``verify.py``, compared with ``base``, a branch or a commit: given, for
    the gate would take one from labels that it keeps for ten minutes. A signal that stops this process stops it too
    (``processes.run_group``)."""
    said = tree / GATE_SAID
    try:
        script = str(tree / "SPHarness" / "scripts" / "verify.py")
        command = harness_env.command(tree, script, "--commit", *options)
        said.parent.mkdir(parents=True, exist_ok=True)
        with open(said, "wb") as file:  # never on stdout, which is one JSON object
            code = processes.run_group(
                command,
                cwd=str(tree),
                env={**os.environ, "GITHUB_BASE_REF": base},
                stdout=file.fileno(),
                stderr=file.fileno(),
                grace=processes.CALLER_GRACE,
            ).returncode
        lines = [line for line in said.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
    except (harness_env.Missing, OSError) as exc:
        return _Gate(_NOT_RUN, str(exc), said)
    verdict = lines[-1] if lines else f"exit {code}"
    # A check of the harness's own that fails is said there alone.
    named = [line.removeprefix(_WHOLE_OUTPUT) for line in lines if line.startswith(_WHOLE_OUTPUT)]
    whole = tree / named[-1] if named else said
    if code == 0:
        return _Gate(_GREEN, verdict, whole)
    return _Gate(_RED if code == 1 and verdict.startswith("[verify] FAIL") else _NOT_RUN, verdict, whole)


def _red(task: Task, pr: dict[str, Any], gate: _Gate, *, merged: str | None, stuck: str | None) -> dict[str, Any]:
    """``blocked``: the local gate is red, on the branch with its base in it when ``merged``, that merge; ``stuck``, why
    it is still in the worktree."""
    base = pr["base"]
    where = f"{task.branch} brought up to {base}" if merged else task.branch
    lines = [f"PR #{pr['number']} cannot be merged: the local gate is red on {where}.", gate.verdict]
    lines.append(f"Its whole output: {gate.whole}")
    if stuck is not None:
        lines.append(stuck)
    elif merged:
        lines.append("The merge of the base was undone: the worktree is as it was. To see the failure and fix it:")
        lines += _by_hand(task, f"git merge {shlex.quote(f'origin/{base}')}", merged)
    else:
        lines.append("Fix it in the implement session, then commit and push.")
    lines.append("The PR was not merged, and nothing was removed. Run finish-task again once this is fixed.")
    lines.append('Merging despite a red gate takes the user\'s explicit "merge anyway".')
    return _result("blocked", "\n".join(lines), pr=pr)


def _reached(task: Task, commit: str) -> bool | str:
    """Whether the task's branch on GitHub holds ``commit``, or why that could not be read."""
    there = task_base.remote_heads(task.work_dir, [task.branch])
    if isinstance(there, str):
        return there
    tip = there.get(task.branch)
    if tip is None or tip == commit:
        return tip is not None
    if git_in(task.work_dir, "cat-file", "-e", f"{tip}^{{commit}}").returncode != 0:
        fetch = git_in(task.work_dir, "fetch", "--no-recurse-submodules", "origin", tip)
        if fetch.returncode != 0:
            return str(_last_line(fetch))
    return bool(git_in(task.work_dir, "merge-base", "--is-ancestor", commit, tip).returncode == 0)


def _was_pushed(task: Task) -> None:
    """The merge of the base under way is on GitHub: it is no more to undo, and the report will name it."""
    state = _state(task)
    merging = state["merging"]
    pushed = [*(state.get("pushed") or []), {"from": merging["from"], "commit": merging["commit"]}]
    _keep(task, merging=None, pushed=pushed, told=[*(state.get("told") or []), merging["line"]])


def _push(task: Task, merging: dict[str, Any], line: str) -> bool:
    """Push the merge of the base under way to the task's branch, ``line`` being what the report says of it; false when
    the branch has moved there without it. The state says first that the push starts: whatever cuts it, what GitHub
    holds tells afterwards whether it was made (:func:`_undo_merge`)."""
    head, commit = merging["from"], merging["commit"]
    if not _keep(task, merging={**merging, "line": line}):
        raise Stop("error", _UNWRITTEN)
    pushed = git_in(task.work_dir, "push", "origin", f"{commit}:refs/heads/{task.branch}")
    if pushed.returncode == 0 or _reached(task, commit) is True:
        _was_pushed(task)
        return True
    there = task_base.remote_heads(task.work_dir, [task.branch])
    if isinstance(there, dict) and there.get(task.branch) not in (None, head):
        return False
    raise Stop("error", f"the push of the merge of the base to {task.branch} failed: {_last_line(pushed)}.")


def _checked(
    task: Task,
    args: argparse.Namespace,
    pr: dict[str, Any],
    verdict: dict[str, Any],
    base: str | None,
    labels: list[str],
) -> _Checked | dict[str, Any]:
    """Make sure that the local gate passed what will land: the head of the PR, with its base in it. The base is merged
    into the branch when something not neutral arrived there, the gate runs when this content has no record, and the
    merge is pushed. Or the end of the run, with the worktree as it was."""
    onto, head = pr["base"], verdict["head_sha"]
    tip = _fetched_base(task, onto)
    if _head(task) != head:  # behind it: local work was blocked before
        there = shlex.quote(f"origin/{task.branch}")
        stopped = _other_submodules(
            task, pr, head, "the PR's head, pushed from elsewhere,", f"git merge --ff-only {there}"
        )
        if stopped is not None:
            return stopped
        why = _move(task, head, "merge", "--ff-only")
        if why is not None:
            raise Stop("error", f"the worktree could not be brought to the PR's head: {why}. {_pushed_before(task)}")
    behind = bool(gate_record.arrived(task.work_dir, head, tip))
    if not behind and _passed(task, head, onto):
        return _Checked(head, worked=False)
    left = _others_off_record(task)
    if left:
        # Git's status shows none: that would have blocked before.
        lines = [
            f"PR #{pr['number']} cannot be merged: the local gate would check submodules of the project that are not what "
            "it records, which a setting hides from git's status.",
            *left,
            *_told(_state(task), onto),
            "The PR was not merged, and nothing was removed. Run finish-task again once this is fixed.",
            '"merge anyway" merges the PR as it is on GitHub.',
        ]
        return _result("blocked", "\n".join(lines), pr=pr)
    merged = _merged_aside(task, onto, head, tip) if behind else None
    if isinstance(merged, list):
        conflict = {**verdict, "blockers": ["conflict"], "failed": []}
        conflict["detail"] = f"the PR has a merge conflict with its base, in {_shown(merged)}"
        return blocked(task, pr, conflict, base, labels)
    if merged is not None:
        stopped = _other_submodules(task, pr, merged, onto, f"git merge {shlex.quote(f'origin/{onto}')}")
        if stopped is not None:
            return stopped
    stuck: str | None = None
    try:
        with processes.stoppable():
            try:
                if merged is not None:
                    _take_merge(task, onto, head, merged)
                found = _gate_and_push(task, args, pr, head)
            finally:
                stuck = _undo_merge(task)
    except processes.Stopped as signalled:
        said = [f"the finish was stopped by {signalled}.", stuck, _pushed_before(task)]
        raise Stop("error", " ".join(filter(None, said))) from None
    except Stop as stop:
        said = [stop.message, stuck, _pushed_before(task)]
        raise Stop(stop.status, " ".join(filter(None, said))) from None
    if isinstance(found, _Gate):
        return _red(task, pr, found, merged=merged, stuck=stuck)
    if stuck is not None and isinstance(found, dict):
        found = {**found, "message": f"{found['message']}\n{stuck}"}
    return found


def _passed(task: Task, commit: str, base: str) -> bool:
    """Whether the local gate passed the content of ``commit`` last, compared with ``base``."""
    return bool(gate_record.passed(task.work_dir, gate_record.of_commit(task.work_dir, commit), base))


def _gate_and_push(
    task: Task, args: argparse.Namespace, pr: dict[str, Any], head: str
) -> _Checked | _Gate | dict[str, Any]:
    """The gate on the worktree, at ``head`` or at the merge of the base under way, unless it passed that content; then
    the push of that merge. The gate when it is red; the end of the run when the branch moved meanwhile."""
    onto, state = pr["base"], _state(task)
    merging, told = state.get("merging"), state.get("told") or []
    commit = merging["commit"] if merging else head
    said = "the local gate had passed it before"
    if not _passed(task, commit, onto):
        gate = _run_gate(task.work_dir, onto)
        if gate.outcome == _RED:
            return gate
        if gate.outcome != _GREEN or not _passed(task, commit, onto):
            what = "could not run" if gate.outcome != _GREEN else "passed and left no record of this content"
            cause = _why_no_record(task) if gate.outcome == _GREEN else ""
            raise Stop(
                "error",
                f"the local gate {what}: {gate.verdict} (whole output: {gate.whole}).{cause}",
            )
        said = f"the local gate passed: {gate.verdict}"
    if merging is None:
        _keep(task, told=[*told, f"On the head {head[:10]}, {said}."])
        return _Checked(head, worked=True)
    line = f"Brought from {onto} by the merge {commit[:10]}: {_every(merging['commits'])}. On the result, {said}."
    if not _push(task, merging, line):
        return _start_over(task, args, pr, f"{task.branch} received commits meanwhile")
    return _Checked(commit, worked=True)


def _why_no_record(task: Task) -> str:
    """What the user can do about a green gate that left no record, where it is known; else ``""``."""
    if change_set.is_ci():
        return " CI or GITHUB_ACTIONS is set in this shell, and a run of CI leaves none: unset it."
    try:
        gate_record.of_tree(task.work_dir)
    except harness_submodule.GitError as exc:
        return f" No commit would hold what it checked: {exc}."
    return ""


def _told(state: dict[str, Any], base: str) -> list[str]:
    """What opens the report: what the finish brought from ``base`` and what the gate gave each time."""
    told, times = list(state.get("told") or []), len(state.get("pushed") or [])
    if times > 1:
        told.append(f"{base} moved again before the merge: the branch was brought up to it {times} times.")
    return told


def _landed(task: Task, pr: dict[str, Any], head: str, updated: bool) -> list[str]:
    """After the merge that this finish asked for: nothing when what landed is what the gate passed at ``head``; else
    the commits that reached the base since its last reading, and the gate, run on the base in the main checkout, which
    was ``updated``. Said again by a rerun, which does not run it again."""
    kept = _state(task).get("landed")
    if kept is not None:
        return list(kept)
    lines = _slipped(task, pr, head, updated)
    _keep(task, landed=lines)
    return lines


def _slipped(task: Task, pr: dict[str, Any], head: str, updated: bool) -> list[str]:
    """:func:`_landed`, read and run now."""
    base, merge = pr["base"], pr["merge"]
    try:
        if merge is None:
            raise harness_submodule.GitError("GitHub names no merge commit")
        if git_in(task.work_dir, "cat-file", "-e", f"{merge}^{{commit}}").returncode != 0:
            git_in(task.work_dir, "fetch", "--no-recurse-submodules", "origin", merge)
        if gate_record.of_commit(task.work_dir, merge) == gate_record.of_commit(task.work_dir, head):
            return []
        slipped = _every(gate_record.commits(task.work_dir, head, f"{merge}^1", neutral=False)) or "changes"
    except (harness_submodule.GitError, project_settings.SettingsError) as exc:
        return [
            f"Warning: whether a commit reached {base} between its last reading and the merge could not be told: {exc}."
        ]
    before = git_in(task.work_dir, "rev-parse", f"{merge}^1").stdout.strip()
    what = f"Reached {base} between its last reading and the merge, unseen by the local gate with this task: {slipped}."
    options = ("--branch", task.branch)
    command = f"GITHUB_BASE_REF={before} SPHarness/sph SPHarness/scripts/verify.py --commit {shlex.join(options)}"
    again = f"in the main checkout, on {base} and up to date"
    if not updated or git_in(task.main_dir, "merge-base", "--is-ancestor", merge, "HEAD").returncode != 0:
        why = "the main checkout is not there"
        return [f"Warning: {what} The local gate was not run on {base}: {why}. Run it {again}: {command}"]
    kept = _kept_from_the_gate(task, base, again, command)
    if kept is not None:
        return [f"Warning: {what} The local gate was not run on {base}: {kept}"]
    try:
        with processes.stoppable():
            gate = _run_gate(task.main_dir, before, *options)
    except processes.Stopped as stopped:
        raise Stop("error", f"the local gate on {base} was stopped by {stopped}") from None
    if gate.outcome == _GREEN:
        return [f"{what} On {base}, with both, the local gate passed: {gate.verdict}."]
    how = "is red" if gate.outcome == _RED else "could not run"
    return [
        f"Warning: {what} On {base}, with both, the local gate {how}: {gate.verdict} (whole output: {gate.whole}). "
        f"To run it again, {again}: {command}"
    ]


def _kept_from_the_gate(task: Task, base: str, again: str, command: str) -> str | None:
    """Why the main checkout, updated, is not what ``base`` records, and how to run the gate ``command`` there, ``again``
    saying where: files that are not committed, or a submodule of the project that git left as it was, which a setting
    may hide from its status."""
    tree = task.main_dir
    try:
        left = other_submodules.behind(tree)
        files = [line.strip() for line in harness_submodule.changed_files(tree, {each.folder for each in left})]
        notes, commands = _to_recorded(tree, left) if left else ([], [])
    except harness_submodule.GitError as exc:
        return f"whether the main checkout is what {base} records could not be read ({exc}). Run it {again}: {command}"
    why = []
    if left:
        names = [each.folder + (f", moved to {each.path}" if each.why == "moved" else "") for each in left]
        why.append(f"submodules of the main checkout are not what {base} records ({'; '.join(names)})")
    if files:
        why.append(f"the main checkout holds files that are not committed, which it would check too ({_shown(files)})")
        again += ", without those files"
    if not why:
        return None
    run_it = "Run it"
    if left and not commands:
        notes = [each for each in notes if each != _NOTHING_ELSE]
        run_it = f"Once these folders are what {base} records, run it"
    return " ".join([f"{'; '.join(why)}.", *notes, f"{run_it} {again}: {' && '.join([*commands, command])}"])


def _moved_on(task: Task, head: str, base: str) -> bool:
    """Whether something not neutral reached ``base`` that ``head`` does not hold; false when it cannot be read: GitHub's
    own refusal is then what the user is told."""
    try:
        return bool(gate_record.arrived(task.work_dir, head, _fetched_base(task, base)))
    except Stop, harness_submodule.GitError, project_settings.SettingsError:
        return False


def merge(
    task: Task, args: argparse.Namespace, pr: dict[str, Any], verdict: dict[str, Any], deadline: float
) -> dict[str, Any]:
    """Merge exactly the head ``verdict`` validated, then clean up once GitHub says that it is merged: it accepts a
    merge that it only puts in a queue. It is followed until ``deadline``, and for :data:`MERGE_S` at least."""
    head = verdict["head_sha"]
    admin = verdict["status"] != "ready"
    result, after = pr_ready.merge(pr["number"], head, str(task.work_dir), *(["--admin"] if admin else []))
    if after is None or "merged" in after["blockers"]:
        if args.merge_anyway or _state(task).get("merge_asked") != head:
            # At once: whatever stops this run, the next one follows the merge. Its wait is counted from here.
            checks = "green checks, " if admin else ""
            word = f" without {checks}the local gate nor an update from the base, on the user's word"
            _keep(task, merge_asked=head, asked_how=word if args.merge_anyway else "", since=None)
        made = _until(lambda: _read_merge(task, pr), max(deadline, pr_ready._now() + MERGE_S))
        if made is None:
            detail = "it was asked for, and GitHub has not said yet that it is made (a merge queue, or a slow answer)"
            return waiting(task, args, pr, {"head_sha": head, "detail": detail}, merging=True)
        return after_merge(task, args, {**pr, **made}, verdict if after is None else after)
    moved = after["status"] == "pending" or (after["status"] == "ready" and after["head_sha"] != head)
    if moved and not admin:
        return waiting(task, args, pr, after)
    if not args.merge_anyway and _moved_on(task, head, pr["base"]):
        return _start_over(task, args, pr, f"{pr['base']} moved meanwhile, and GitHub refused the merge")
    message = f"GitHub refused to merge PR #{pr['number']}: {_last_line(result)}\nNothing was merged or removed."
    return _result("blocked", message, pr=pr)


def finish(args: argparse.Namespace) -> dict[str, Any]:
    task = resolve_task(args.work_dir)
    # As the session types it, where it is now: the worktree, or the main checkout.
    args.script = typed("finish_task.py", Path.cwd())
    # The scripts used below read git and gh from the process's directory.
    os.chdir(task.work_dir)
    with _alone(task):
        return _finish(task, args)


def _finish(task: Task, args: argparse.Namespace) -> dict[str, Any]:
    """:func:`finish`, once no other one runs in the worktree."""
    stuck = _undo_merge(task)  # one that a killed run left, before anything is read
    if stuck is not None:
        raise Stop("error", f"{stuck} {_pushed_before(task)}")
    deadline = pr_ready._now() + WAIT_S
    pr, note = find_pr(task, read_prs(task), f"refs/heads/{task.branch}", args.merged_pr)
    if pr is None:
        return nothing_to_merge(task, None, note)
    if pr["asked"]:
        return ask_whose(task, args, pr, note)
    _of_this_pr(task, pr)
    # "merge anyway", the user's words, does not wait for the queue.
    followed = None if args.merge_anyway else _follow_queue(task, args, pr, deadline)
    if followed is not None:
        return followed

    try:
        base, labels = _task_base(task, pr)
    except task_base.TaskBaseError as exc:
        message = (
            f"PR #{pr['number']} cannot be merged: {exc}. The base of the task cannot be told, nor compared with the "
            f"PR's, {pr['base']}.\nThe user says which base is right. When it is {pr['base']}, the checks of the PR may "
            f"be those of a base before it: first, {_checked_with(task, pr['base'])}. Then leave issue #{task.issue} "
            "one base label, the right one."
        )
        message = "\n".join(
            [
                message,
                *_submodules_if_right(task, pr["base"]),
                "Nothing was merged or removed. Run finish-task again once this is fixed.",
                '"merge anyway" does not get past it.',
            ]
        )
        return _result("blocked", message, pr=pr)
    try:
        return _open_pr(task, args, pr, base, labels, deadline, note)
    except (harness_submodule.GitError, project_settings.SettingsError) as exc:
        raise Stop(
            "error", f"what the local gate has to check could not be told: {exc}. {_pushed_before(task)}"
        ) from None


def _open_pr(
    task: Task,
    args: argparse.Namespace,
    pr: dict[str, Any],
    base: str | None,
    labels: list[str],
    deadline: float,
    note: str,
) -> dict[str, Any]:
    """The PR, open when it was listed: what blocks it, then the local gate on what will land, then CI, then the
    merge. ``base`` is its task's, by the ``labels`` of the issue."""

    def ended(verdict: dict[str, Any]) -> dict[str, Any] | None:
        """The end of the run when ``verdict`` leaves nothing to wait for nor to merge."""
        status, blockers = verdict["status"], verdict["blockers"]
        if status == "error":
            raise Stop("error", f"PR #{pr['number']} could not be read: {verdict['detail']}. {_pushed_before(task)}")
        if "merged" in blockers:
            # Listed as open, it had no merge commit yet.
            made = pr if pr["merge"] else {**pr, **(_read_merge(task, pr) or {})}
            return after_merge(task, args, made, verdict, note)
        if "closed" in blockers:
            return nothing_to_merge(task, pr, note)
        if _not_shown(task, verdict):
            return _start_over(task, args, pr, "GitHub does not show the pushed merge of the base yet")
        if any(code in _BLOCKER_ADVICE for code in blockers):
            return blocked(task, pr, verdict, base, labels)
        if status not in ("ready", "pending") and not args.merge_anyway:
            return blocked(task, pr, verdict, base, labels)
        return None

    # One reading, pending or not: no head is "". A read that fails is tried again for the whole wait.
    verdict = _evaluate(task, pr, base, pr_ready._now() if args.merge_anyway else deadline, expected="")
    pr = {**pr, "base": verdict["base"] or pr["base"]}  # it may have changed since it was listed
    end = ended(verdict)
    if end is not None:
        return end
    if args.merge_anyway:
        return merge(task, args, pr, verdict, deadline)

    checked = _checked(task, args, pr, verdict, base, labels)
    if isinstance(checked, dict):
        return checked
    if checked.worked:
        deadline = pr_ready._now() + WAIT_S
    if checked.worked or (verdict["status"] == "pending" and pr_ready._now() < deadline):
        verdict = _evaluate(task, pr, base, deadline)
        pr = {**pr, "base": verdict["base"] or pr["base"]}
        end = ended(verdict)
        if end is not None:
            return end
        if verdict["head_sha"] != checked.head:
            return _start_over(task, args, pr, f"{task.branch} received commits meanwhile")
        if verdict["status"] == "ready" and gate_record.arrived(
            task.work_dir, checked.head, _fetched_base(task, pr["base"])
        ):
            return _start_over(task, args, pr, f"{pr['base']} moved meanwhile")
    if verdict["status"] == "pending":
        return waiting(task, args, pr, verdict)
    return merge(task, args, pr, verdict, deadline)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description="Finish a task: merge its PR once CI is green, then clean up.")
    parser.add_argument("--work-dir", default=None, help="The task's worktree (default: the current directory).")
    parser.add_argument("--merge-anyway", action="store_true", help="Merge without green checks nor the local gate.")
    parser.add_argument("--discard-local-work", action="store_true", help="Remove a worktree that holds local work.")
    parser.add_argument(
        "--delete-pushed",
        metavar="COMMIT",
        default=None,
        help="Delete the branch on GitHub, at this commit, although it holds commits that only it has.",
    )
    parser.add_argument("--keep-worktree", action="store_true", help="After a merge, leave the worktree in place.")
    parser.add_argument(
        "--merged-pr",
        choices=(OURS, EARLIER),
        default=None,
        help="Whose the merged PR is that the branch goes on from.",
    )
    return answer(parser, argv, finish)


def answer(
    parser: argparse.ArgumentParser, argv: Sequence[str] | None, act: Callable[[argparse.Namespace], dict[str, Any]]
) -> int:
    """Print what ``act`` answers to the arguments, whatever happens the one JSON object of the script; its exit code."""
    try:
        args = parser.parse_args(argv)
    except _BadArguments as exc:
        output_json(_result("error", f"bad arguments: {exc}"))
        return EXIT_CODES["error"]
    try:
        result = act(args)
    except SettingsStop as stop:
        result = {**_result(stop.status, stop.message), **stop.fields}
    except Stop as stop:
        result = _result(stop.status, stop.message)
    except Exception as exc:  # noqa: BLE001 — every outcome is a JSON object
        result = _result("error", f"unexpected error: {exc!r}. Run it again: every step can be repeated.")
    output_json(result)
    return EXIT_CODES[result["status"]]


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
