#!/usr/bin/env python3
"""Finish a task: merge its PR once CI is green, then clean up.

Usage::

    python SPHarness/scripts/finish_task.py [--work-dir PATH] [--wait SECONDS]
        [--merge-anyway] [--discard-local-work] [--delete-pushed COMMIT] [--keep-worktree]
        [--cleanup-closed-pr] [--merged-pr task|earlier]

Run it from the task's worktree, and run it again until it says ``done``.
Each run reads the branch, its PR and the worktree, does every step it can,
and stops at the first point that needs a wait, the user's decision or a
fix. Nothing is removed on a doubt: an unreadable GitHub, local work not in
the PR, commits that only the branch on GitHub holds, a path that is not
provably this repository's worktree all stop the run with everything in place.

What a run does, by the state it finds:

- **an open PR** — reads its task's base, the issue's ``base:`` label, else
  the setting. A PR that goes to another base, whose green checks may be those
  of the base before, is ``blocked`` at once, and so is an issue whose labels
  give no base. Else it waits for CI up to ``--wait`` seconds (``pr_ready.py``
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
- **no PR, or a PR closed unmerged** — the task is abandoned: the remote
  branch is deleted and the worktree removed, after a ``question`` when the
  PR was closed, the worktree holds local work, or the branch on GitHub holds
  commits that the worktree does not have. The local branch is kept.

What a branch holds is counted against what GitHub keeps without it: the
other branches of ``origin`` as they are now, not the local refs, which keep
those deleted there; and the PR, its head and its merge commit, once merged
or closed. The branch on GitHub is deleted at the commit that was counted: one
pushed meanwhile stops the run, and the next one asks.

A PR of a fork is the task's only when the fork's owner is the one of
``origin``: anyone may give a branch the task's name. A branch may go on from
the merge of its own PR: the setup of a reopened issue starts it again there,
and the user may bring it there by hand. The issue tells them apart, and the
message says it: closed, the PR is the task's; open, it is the earlier
work's, and the task has no PR until a new one. After a merge into a branch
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
  ``--admin`` when they are not green). Never without the user's explicit
  words. A changed base, a draft, a conflict or local work still block.
- ``--discard-local-work``: remove the worktree although it holds
  uncommitted files or commits that are not on GitHub.
- ``--delete-pushed``: delete the branch on GitHub although it holds commits
  that the question named; the commit is its tip then, and another tip asks
  again. Neither this flag nor the one before covers the other.
- ``--keep-worktree``: after a merge, do everything but remove the worktree;
  the branch on GitHub is kept too when it holds commits that are not in the
  PR.
- ``--cleanup-closed-pr``: clean up although the PR was closed unmerged.
- ``--merged-pr``: whose the merged PR is that the branch goes on from, this
  task's (``task``) or the earlier work's (``earlier``).

Output: one JSON object, every key always present. ``status`` is ``done``,
``waiting`` (run ``run`` again), ``question`` (ask ``message``; each of
``answers`` carries the command to ``run`` for it, or ``null`` to stop),
``blocked`` (something to fix first) or ``error`` (GitHub or git could not
be read, bad arguments, a clean-up step failed: nothing more was touched).
``message`` is the text for the user, and holds what this run changed, one line for each step: the report,
``Worktree removed: <path>`` included, or the question, after the steps already made if any;
``failed`` the failed checks (``name``, ``link``, and ``log``: ``false`` for
a CI run that has none); ``pr`` and ``pr_url`` the PR.

The clean-up runs in this order: the remote branch is
deleted; the sessions the pipeline started for the task (``claude rm``,
the record of ``launchers/sessions.py``) are removed, except the one this
run is in (``launchers.claude.is_current_session``, which holds across
``/clear``); every conversation started in the worktree or beneath it is
marked archived (``launchers.claude.archive_worktree``): it leaves the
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
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cleanup_worktree  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
import what_next  # type: ignore[import-not-found]

# Imported here, never inside ``_remove_sessions`` or ``_delete_record``: by
# then the worktree this script was loaded from may be removed.
from launchers import claude as claude_launcher  # type: ignore[import-not-found]
from launchers import sessions  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    PrReadError,
    atomic_write,
    git_in,
    output_json,
    prs_of,
    read_issue,
    run,
    run_gh,
)
from utils import last_line as _last_line  # type: ignore[import-not-found]

_SCRIPT = Path(__file__).resolve()
WAIT_S = 180
ASK_AFTER_S = 1800
# Whose a merged PR is that the task's branch goes on from: the values of --merged-pr.
OURS, EARLIER = "task", "earlier"
MERGE_S = 30  # how long a merge that GitHub accepted is followed at least, whatever --wait is
_QUEUE_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) { repository(owner: $owner, name: $name) "
    "{ pullRequest(number: $number) { state headRefOid isInMergeQueue } } }"
)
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


def _non_negative(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError(f"must be ≥ 0, got {value}")
    return number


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
            ("--cleanup-closed-pr", args.cleanup_closed_pr),
        )
        if given or flag in extra
    ]
    whose = merged_pr or args.merged_pr
    flags += [] if whose is None else ["--merged-pr", whose]
    pushed = delete_pushed or args.delete_pushed
    flags += [] if pushed is None else ["--delete-pushed", pushed]
    wait = [] if args.wait == WAIT_S else ["--wait", str(args.wait)]
    # By its whole path when it is not the worktree's own: that one may be of another version, which does not know a flag.
    script = "SPHarness/scripts/finish_task.py"
    script = script if (task.work_dir / script).resolve() == _SCRIPT else str(_SCRIPT)
    return shlex.join(["python", script, "--work-dir", str(task.work_dir), *wait, *flags])


# --------------------------------------------------------------------------- #
# What the run works on
# --------------------------------------------------------------------------- #


def resolve_task(work_dir: str | None) -> Task:
    """The worktree, its branch and the main checkout; refuse what is not a task's worktree."""
    try:
        start = Path(work_dir or os.getcwd())
    except FileNotFoundError:
        raise SettingsStop(project_settings.DirectoryNotFound("the current directory no longer exists")) from None
    try:
        worktree = project_settings.toplevel_of(start)
    except subprocess.CalledProcessError:
        raise Stop("error", f"{start} is not a git work tree") from None
    try:
        main_dir = project_settings.listed_worktrees(worktree)[0].path
    except subprocess.CalledProcessError as exc:
        raise Stop("error", f"the main checkout of {worktree} could not be found: {_last_line(exc)}") from None
    if worktree.resolve() == main_dir.resolve():
        raise Stop("error", f"{worktree} is the main checkout: run finish-task in the task's worktree")
    # The names of the run, read once from the main checkout; the first call sets the process's project.
    try:
        names = task_names.names(main=main_dir)
        setting = task_base.setting(main_dir, names)
    except project_settings.SettingsError as exc:
        raise SettingsStop(exc) from None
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


def _on_the_merge(task: Task, pr: dict[str, Any]) -> bool:
    """Whether the task's branch goes on from the merge of ``pr`` itself: a setup started it again from the base, once
    the issue was reopened, or the user brought it there by hand. A branch that merged the base holds that merge too, but
    not in its own line."""
    merge = (pr["mergeCommit"] or {}).get("oid")
    line = git_in(task.work_dir, "rev-list", "--first-parent", "HEAD")
    if line.returncode != 0:
        raise Stop("error", f"the history of {task.branch} could not be read: {_last_line(line)}")
    return merge in line.stdout.split()


def _whose(task: Task, args: argparse.Namespace, pr: dict[str, Any]) -> tuple[str | None, str]:
    """Whose is the merged ``pr`` that the task's branch goes on from, which git does not tell: :data:`OURS`,
    :data:`EARLIER`, or ``None`` when only the user can say; and why. GitHub closes the issue at a merge into the default
    branch: one that is open there was reopened, for new work."""
    if args.merged_pr is not None:
        return args.merged_pr, "as you said"
    try:
        closed = read_issue(task.issue, "state")["state"].upper() == "CLOSED"
    except IssueReadError as exc:
        raise Stop("error", f"issue #{task.issue} could not be read ({exc}). Nothing was touched") from None
    if closed:
        return OURS, f"issue #{task.issue} is closed"
    default, problem = _default_branch(task)
    if default is None:
        raise Stop("error", f"the repository's default branch could not be read ({problem}). Nothing was touched")
    if pr["baseRefName"] == default:
        return EARLIER, f"issue #{task.issue} is open"
    return None, f"issue #{task.issue} is open, as GitHub leaves it after a merge into {pr['baseRefName']}"


def find_pr(task: Task, args: argparse.Namespace) -> tuple[dict[str, Any] | None, str]:
    """The branch's PR (``number``, ``url``, ``base``, ``state``, and ``merge``, its merge commit): the open one, else the
    last merged, else the last closed; and what the report says of a merged one that the branch goes on from
    (:func:`_whose`), else ``""``. The earlier work's is not the task's. Its key ``asked`` is true when only the user can
    say whose it is.

    A failed read stops the run: it must never be taken for "no PR", which
    would abandon the task.
    """
    fields = ("number", "url", "state", "baseRefName", "mergeCommit")
    try:
        prs = prs_of(task.branch, fields, "--state", "all", forks=True, cwd=str(task.work_dir))
    except PrReadError as exc:
        raise Stop("error", f"the PR of {task.branch} could not be read from GitHub: {exc}") from None
    opened = [pr for pr in prs if pr["state"] == "OPEN"]
    merged = next((pr for pr in prs if pr["state"] == "MERGED"), None)
    whose, note = OURS, ""
    if merged is not None and not opened and _on_the_merge(task, merged):
        whose, why = _whose(task, args, merged)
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
    found = {"number": pr["number"], "url": pr["url"], "base": pr["baseRefName"] or "", "state": pr["state"]}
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
        issues = issue_links.read_open_issues()
        in_progress, warning = what_next.in_progress_branches()
        result = what_next.rank(issues, in_progress, task.issue, what_next._now())
        if warning:
            result["warnings"].append(warning)
        table = what_next.render_table(result, task.issue)
    except Exception as exc:  # noqa: BLE001 — a report line, never worth stopping the clean-up
        return f"What this merge unblocked could not be read: {str(exc) or repr(exc)}"
    text = f"What this merge unblocked:\n\n{table}"
    if result["unblocked"]:
        text += "\n\nTo start one, from the main checkout: /sph-setup-task --issue <N>"
    return text


def _update_main(task: Task, base: str, done: list[str]) -> bool:
    """Fast-forward the main checkout to ``origin/<base>``, the merged PR's base, when it is on that branch, then bring
    its submodule ``SPHarness/`` to the recorded commit; False when it is not there afterwards."""
    fetch = git_in(task.main_dir, "fetch", "origin")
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
            f"{harness_submodule.NAME}/ is filled, run python SPHarness/scripts/render_agents.py there."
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


def _main_python(task: Task, step: str, done: list[str]) -> str | None:
    """The main checkout's harness interpreter; ``None`` and a ``Warning:`` line that skips ``step``
    when it is missing."""
    try:
        return harness_env.python(task.main_dir)
    except harness_env.Missing as exc:
        done.append(f"Warning: {step} was skipped: {exc}.")
        return None


def _render_main(task: Task, done: list[str]) -> None:
    """Render main's agents with main's own renderer: the merge may have brought newer templates."""
    script = _main_script(task, "render_agents.py")
    if script is None:
        return
    python = _main_python(task, "the render of main's agents", done)
    if python is None:
        return
    result = run([python, str(script), "--work-dir", str(task.main_dir)], check=False, cwd=str(task.main_dir))
    if result.returncode == 0:
        done.append("Agents rendered on main.")
    else:
        done.append(
            f"Warning: the agents could not be rendered on main ({_last_line(result)}); "
            "run python SPHarness/scripts/render_agents.py there."
        )


def _after_merge(task: Task, done: list[str]) -> None:
    """Run the project's after-merge step in the main checkout, with the worktree's path."""
    script = _main_script(task, "verify.py")
    if script is None:
        return
    python = _main_python(task, "the after-merge step", done)
    if python is None:
        return
    result = run([python, str(script), "--after-merge", str(task.work_dir)], check=False, cwd=str(task.main_dir))
    if result.returncode != 0:
        command = f"python SPHarness/scripts/verify.py --after-merge {task.work_dir}"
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
    run is in (``launchers.claude.is_current_session``: its job directory,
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
        if claude_launcher.is_current_session(entry["id"]):
            own = entry["id"]
        else:
            others.append(entry)
    # In parallel: each ``claude rm`` may take its whole timeout, and the
    # finish runs under the caller's command timeout.
    errors = claude_launcher.remove_sessions([entry["id"] for entry in others])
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
    count, failed = claude_launcher.archive_worktree(task.work_dir)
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
    there is none. Made before that removal, after which nothing of the project is read. The script is
    the main checkout's, by its whole path: the session's shell is in no directory of the project any more. A main
    checkout that could not be updated may not have it; and once the record is deleted, the script knows the session by
    the worktree, which the settings, as this task or another left them, may no longer give: then ``claude rm``.
    """
    if own is None:
        return None
    script = task.main_dir / "SPHarness" / "scripts" / "close_session.py"
    try:
        known = claude_launcher.in_worktree_of(task.main_dir, task.issue, {"cwd": str(task.work_dir)})
    except project_settings.SettingsError:
        known = False
    if not (known and script.is_file()):
        return _remove_command(own)
    return shlex.join(["python", str(script), "--issue", str(task.issue), own])


# --------------------------------------------------------------------------- #
# The paths
# --------------------------------------------------------------------------- #


def _stopped(stop: Stop, so_far: list[str], pr: dict[str, Any] | None) -> dict[str, Any]:
    """A clean-up step failed: say what was done before it, and that a rerun picks up from there."""
    lines = [*so_far, f"Then it stopped: {stop.message}.", "Run finish-task again once this is fixed."]
    return _result(stop.status, "\n".join(lines), pr=pr)


def abandon(
    task: Task, args: argparse.Namespace, pr: dict[str, Any] | None, head: str | None, note: str = ""
) -> dict[str, Any]:
    """No PR, or a PR closed unmerged: delete the remote branch and remove the worktree. ``head`` is the closed PR's,
    which GitHub keeps with it; ``note`` is what the report says of the merged PR of earlier work."""
    origin = _origin(task)
    tip, here = origin.get(task.branch), f"refs/heads/{task.branch}"
    unpushed = _beyond(task, origin, here, tip, head)
    lost = _beyond(task, origin, tip, here, head)
    local = _local_work(task, (pr["base"] if pr else "") or task.setting, len(unpushed))
    facts: list[str] = []
    needed: list[str] = []
    if pr is not None:
        facts.append(f"PR #{pr['number']} was closed without being merged.")
        if not args.cleanup_closed_pr:
            needed.append("--cleanup-closed-pr")
    else:
        facts.append(f"{task.branch} has no PR.")
    facts[0] += f" {note}" if note else ""
    if any(local.values()):
        with_it = _lost_with_worktree(task, local)
        loss = f": removing it loses {' and '.join(with_it)}" if with_it else ""
        facts.append(f"The worktree holds {_describe_local(task, local)}{loss}.")
        if not args.discard_local_work:
            needed.append("--discard-local-work")
    if lost:
        without = "this worktree does not have" if pr is None else "neither this worktree nor the PR has"
        facts.append(
            f"The branch {task.branch} on GitHub holds {len(lost)} commit(s) that {without}: {_named(lost)}. "
            "Deleting it loses them."
        )
    ask_pushed = bool(lost) and args.delete_pushed != tip
    if needed or ask_pushed:
        question = " ".join(facts) + " Remove the worktree and the remote branch?"
        yes = _command(task, args, *needed, delete_pushed=tip if ask_pushed else None)
        answers = [{"answer": "yes", "run": yes}, {"answer": "no", "run": None}]
        return _result("question", question, pr=pr, answers=answers)
    done: list[str] = []
    try:
        _delete_remote_branch(task, tip, done, pr["base"] if pr else None)
        record, own = _remove_sessions(task, done)
        close = _close_command(task, own)
        _archive_conversations(task, done)
        _remove_worktree(task, done)
    except Stop as stop:
        return _stopped(stop, [facts[0], *done], pr)
    _delete_record(record, done)
    done.extend(claude_launcher.sweep_and_warn(task.main_dir))
    return _result(
        "done",
        "\n".join([facts[0], *done, f"The local branch {task.branch} is kept."]),
        pr=pr,
        close_session=None if _to_act_on(done) else close,
    )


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
    task: Task, args: argparse.Namespace, pr: dict[str, Any], verdict: dict[str, Any], done: list[str], note: str = ""
) -> dict[str, Any]:
    """The PR is merged: everything that follows, in the order that keeps a rerun possible. ``verdict`` gives its head
    and what only the worktree holds; ``note`` is there when the branch goes on from that merge."""
    base, head = pr["base"], verdict["head_sha"]
    merged = f"PR #{pr['number']} is merged into {base}." + (f" {note}" if note else "")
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
    if _update_main(task, base, done):
        _render_main(task, done)
        _after_merge(task, done)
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
    done.extend(claude_launcher.sweep_and_warn(task.main_dir))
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


def _wait_state_file(task: Task) -> Path | None:
    """Where the waiting time is kept: the worktree's own git directory, which goes with the worktree."""
    result = git_in(task.work_dir, "rev-parse", "--absolute-git-dir")
    return Path(result.stdout.strip()) / "sph-finish-wait.json" if result.returncode == 0 else None


def _wait_state(task: Task) -> dict[str, Any]:
    """What the last runs left in :func:`_wait_state_file`; empty when there is nothing to read."""
    path = _wait_state_file(task)
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path is not None else None
    except OSError, ValueError:
        state = None
    return state if isinstance(state, dict) else {}


def _save_wait_state(task: Task, state: dict[str, Any]) -> None:
    path = _wait_state_file(task)
    if path is not None:
        with contextlib.suppress(OSError):
            atomic_write(path, json.dumps(state))


def waiting(
    task: Task, args: argparse.Namespace, pr: dict[str, Any], verdict: dict[str, Any], *, merging: bool = False
) -> dict[str, Any]:
    """CI is not finished, or, ``merging``, GitHub accepted the merge and has not made it: say so, or ask once the wait
    on this head has lasted :data:`ASK_AFTER_S`.

    The wait is counted across runs, from the first one that saw this head
    pending; it starts again when nobody has run finish-task for
    :data:`ASK_AFTER_S` (a session that was closed and reopened later).
    """
    state = _wait_state(task)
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
    state = {"head_sha": head, "since": since, "seen": now, "asked": asked, "merge_asked": head if merging else None}
    _save_wait_state(task, state)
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
    return "\n".join([f"{known}. What to do, {choice}:", *(f"  {n}. {way}." for n, way in enumerate(ways, 1))])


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


def blocked(
    task: Task, pr: dict[str, Any], verdict: dict[str, Any], base: str | None, labels: list[str]
) -> dict[str, Any]:
    """An open PR that cannot be merged as it is: what blocks, and what to do. ``base`` is its task's, by the ``labels``
    of the issue."""
    pr = {**pr, "base": verdict["base"] or pr["base"]}  # it may have changed since the PR was listed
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
    if verdict["local"]["uncommitted"]:
        off_record = _off_record(task, verdict["local"])
        lines += [off_record] if off_record else []
        lines.append("Uncommitted or untracked: " + _shown(verdict["local"]["uncommitted"]))
    lines.append("Nothing was merged or removed. Run finish-task again once this is fixed.")
    if hard:
        lines.append('"merge anyway" does not get past a changed base, a draft, a conflict or local work.')
    else:
        lines.append('Merging despite a failed check takes the user\'s explicit "merge anyway".')
    return _result("blocked", "\n".join(lines), pr=pr, failed=verdict["failed"])


def _read_merged_base(task: Task, pr: dict[str, Any]) -> str | None:
    """The base that ``pr`` was merged into, which may not be the one listed: it may have been retargeted on GitHub
    while the run waited for CI. ``None`` while it is not merged, or when GitHub cannot say."""
    command = ["pr", "view", str(pr["number"]), "--json", "state,baseRefName"]
    result = run_gh(command, check=False, cwd=str(task.work_dir))
    try:
        view = json.loads(result.stdout) if result.returncode == 0 else {}
        return view["baseRefName"] or None if view.get("state") == "MERGED" else None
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
    asked = _wait_state(task).get("merge_asked")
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
    _save_wait_state(task, {})
    message = (
        f"PR #{pr['number']} left the merge queue without being merged: {pr['url']} says why (a check of the queue that "
        "failed, a conflict, or someone took it out).\nNothing was removed. Run finish-task again to ask for the merge "
        "again."
    )
    return _result("blocked", message, pr=pr)


def merge(
    task: Task, args: argparse.Namespace, pr: dict[str, Any], verdict: dict[str, Any], deadline: float
) -> dict[str, Any]:
    """Merge exactly the head ``verdict`` validated, then clean up once GitHub says that it is merged: it accepts a
    merge that it only puts in a queue. It is followed until ``deadline``, and for :data:`MERGE_S` at least."""
    head = verdict["head_sha"]
    admin = verdict["status"] != "ready"
    result, after = pr_ready.merge(pr["number"], head, str(task.work_dir), *(["--admin"] if admin else []))
    if after is None or "merged" in after["blockers"]:
        if after is None and _wait_state(task).get("merge_asked") != head:
            # At once: whatever stops this run, the next one follows the merge. Its wait is counted from here.
            _save_wait_state(task, {"merge_asked": head})
        base = _until(lambda: _read_merged_base(task, pr), max(deadline, pr_ready._now() + MERGE_S))
        if base is None:
            detail = "it was asked for, and GitHub has not said yet that it is made (a merge queue, or a slow answer)"
            return waiting(task, args, pr, {"head_sha": head, "detail": detail}, merging=True)
        how = " without green checks, on the user's word" if admin else ""
        done = [f"Merged{how}: head {head[:10]}."] if after is None else []
        return after_merge(task, args, {**pr, "base": base}, verdict if after is None else after, done)
    moved = after["status"] == "pending" or (after["status"] == "ready" and after["head_sha"] != head)
    if moved and not admin:
        return waiting(task, args, pr, after)
    message = f"GitHub refused to merge PR #{pr['number']}: {_last_line(result)}\nNothing was merged or removed."
    return _result("blocked", message, pr=pr)


def finish(args: argparse.Namespace) -> dict[str, Any]:
    task = resolve_task(args.work_dir)
    # The scripts used below read git and gh from the process's directory.
    os.chdir(task.work_dir)
    deadline = pr_ready._now() + args.wait
    pr, note = find_pr(task, args)
    if pr is None:
        return abandon(task, args, None, None, note)
    if pr["asked"]:
        return ask_whose(task, args, pr, note)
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
            "one base label, the right one.\nNothing was merged or removed. Run finish-task again once this is fixed."
            '\n"merge anyway" does not get past it.'
        )
        return _result("blocked", message, pr=pr)
    wait = 0 if args.merge_anyway else max(0, round(deadline - pr_ready._now()))
    verdict = pr_ready.evaluate(pr["number"], str(task.work_dir), wait, base=base)
    status, blockers = verdict["status"], verdict["blockers"]
    if status == "error":
        raise Stop("error", f"PR #{pr['number']} could not be read: {verdict['detail']}. Nothing was touched.")
    if "merged" in blockers:
        return after_merge(task, args, pr, verdict, [], note)
    if "closed" in blockers:
        return abandon(task, args, pr, verdict["head_sha"], note)
    if any(code in _BLOCKER_ADVICE for code in blockers):
        return blocked(task, pr, verdict, base, labels)
    if status == "ready" or args.merge_anyway:
        return merge(task, args, pr, verdict, deadline)
    if status == "pending":
        return waiting(task, args, pr, verdict)
    return blocked(task, pr, verdict, base, labels)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description="Finish a task: merge its PR once CI is green, then clean up.")
    parser.add_argument("--work-dir", default=None, help="The task's worktree (default: the current directory).")
    parser.add_argument("--wait", type=_non_negative, default=WAIT_S, help="Seconds to wait for CI in this run.")
    parser.add_argument("--merge-anyway", action="store_true", help="Merge without green checks.")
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
    parser.add_argument(
        "--cleanup-closed-pr", action="store_true", help="Clean up although the PR was closed unmerged."
    )
    try:
        args = parser.parse_args(argv)
    except _BadArguments as exc:
        output_json(_result("error", f"bad arguments: {exc}"))
        return EXIT_CODES["error"]
    try:
        result = finish(args)
    except SettingsStop as stop:
        result = {**_result(stop.status, stop.message), **stop.fields}
    except Stop as stop:
        result = _result(stop.status, stop.message)
    except Exception as exc:  # noqa: BLE001 — every outcome is a JSON object
        result = _result("error", f"unexpected error: {exc!r}. Run it again: every step can be repeated.")
    output_json(result)
    return EXIT_CODES[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
