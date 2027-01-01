#!/usr/bin/env python3
"""Abandon a task: close its pull request unmerged, and remove its worktree and its branches.

Usage::

    SPHarness/sph SPHarness/scripts/abandon_task.py [--work-dir PATH | --issue N]
        [--keep-issue | --close-issue] [--agreed | --yes SEEN]

It merges nothing, whatever it is given: ``finish_task.py`` merges, and lends it the steps of the clean-up. The task is
the one of the worktree ``--work-dir``, else of the current directory; or ``--issue``, from any checkout of the
repository, whether the task has a worktree on this machine or not.

**The question.** Without ``--yes`` nor ``--agreed``, nothing is changed. The answer is a ``question`` that says what an
abandon does and destroys: the PR that it closes; the uncommitted files; the commits that nothing else keeps, those made
inside the submodule ``SPHarness/`` included; the phases that it stops, and which work now. What GitHub keeps without the
task's branch is no loss: the other branches of ``origin``, and the head of each PR of the branch, even closed. Its
answers abandon and leave the issue open, abandon and close it as not planned, or stop; ``--keep-issue``,
``--close-issue`` or an issue already closed leaves one yes and a stop.

**The yes.** Each answer carries its command, with ``--yes SEEN``: ``SEEN`` stands for the PRs, the files, the commits
and the state of the issue that the question showed. The run first stops the phases of the task, sessions and processes,
but the one that it runs in, so that nothing writes any more, and reads everything again. When something differs, it asks
again, and has touched nothing else. Else, in this order: the open PRs of the branch closed unmerged; the issue closed
when asked; the remote branch deleted, at the commit that was read; the conversations archived; the worktree removed; the
local branch deleted.

- ``--agreed``: for a caller whose own card has said that the task is abandoned, its phases stopped and its uncommitted
  files lost, such as ``update_harness.py``. The run goes on at once, and asks only when commits would be lost. It needs
  ``--keep-issue`` or ``--close-issue``.

A phase stopped keeps its conversation, and its session is set aside in the task's record: after a "stop" at a second
question, ``next_step.py --launch --resume <id>`` goes on with it.

**Failures.** An issue that could not be closed, or a local branch that could not be deleted, is a ``Warning:`` line with
the command to run by hand. Any other step that fails ends the run ``error``, with what was done before it: a new run
reads what is left, asks, and ends the abandon, with a worktree or without. What is left of a worktree that could not be deleted, once git
knows it no more, is named, and ends on a ``Warning:`` too: it is deleted by hand. A PR of the task that is merged is
``blocked``: the finish cleans up after it. When nothing tells whose a merged PR is, the task's or earlier work's
(``finish_task.py``), the question names it. ``error`` too, nothing changed: a number with no worktree, branch nor PR; the
main checkout with no number; what the finish refuses to take for a task's worktree; a session record that cannot be
used, since it may name phases at work.

Output: one JSON object, with the keys and the ``status`` values of ``finish_task.py`` but ``waiting``, and its exit
codes: 0 done · 1 blocked · 2 error · 3 question.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shlex
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cleanup_worktree  # type: ignore[import-not-found]
import finish_task  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import run_phase  # type: ignore[import-not-found]
from finish_task import Stop, Task  # type: ignore[import-not-found]

# Imported here, never once the worktree is gone: this script may have been loaded from it.
from launchers import claude_cli, phase_launch, sessions, sweep, transcripts  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    GhFailed,
    IssueReadError,
    close_prs,
    git_in,
    last_line,
    read_issue,
    run_gh,
)

COMMENT = "The task was abandoned."


# --------------------------------------------------------------------------- #
# What the run works on
# --------------------------------------------------------------------------- #


def resolve(args: argparse.Namespace) -> Task:
    """The task to abandon. The ``work_dir`` of one with no worktree is where it would be."""
    if args.issue is None:
        return finish_task.resolve_task(
            args.work_dir, "say which task to abandon, by its number: /sph-abandon-task <N>, or --issue <N>"
        )
    _tree, main_dir = finish_task.trees_of(None)
    names, setting = finish_task.project_of(main_dir)
    branch = names.branch(args.issue)
    try:
        work_dir = project_settings.worktrees_dir(main_dir) / branch
    except project_settings.SettingsError as exc:
        raise finish_task.SettingsStop(exc) from None
    for worktree in project_settings.listed_worktrees(main_dir)[1:]:
        if worktree.branch == branch:
            work_dir = worktree.path
        elif names.issue_from_dir(worktree.path.name) == args.issue and worktree.path.is_dir():
            on = worktree.branch or "a detached HEAD"
            raise Stop("error", f"{worktree.path} is on '{on}', not on the task branch {branch}. Nothing was changed")
    return Task(work_dir=work_dir, main_dir=main_dir, branch=branch, issue=args.issue, setting=setting)


# --------------------------------------------------------------------------- #
# The phases of the task
# --------------------------------------------------------------------------- #


@dataclass
class Phases:
    """The sessions and the processes that the abandon stops, and the session that it runs in."""

    record: Path | None = None  # the task's record, when there is one
    own: str | None = None  # the short id of the recorded session that this runs in
    sessions: list[tuple[str, str, bool]] = field(default_factory=list)  # short id, title, whether it works now
    runs: list[dict[str, Any]] = field(default_factory=list)  # those whose process works
    by_hand: list[str] = field(default_factory=list)  # open there, and not the pipeline's to stop
    unread: bool = False  # the listing could not be read


def _works(entry: dict[str, Any] | None) -> bool:
    """Whether the listed session ``entry``, one that has a process, is in the middle of a turn."""
    return entry is not None and not transcripts.turn_ended(entry.get("sessionId"))


def read_phases(task: Task) -> Phases:
    path = sessions.record_path(task.main_dir, task.issue)
    try:
        record = sessions.load(path)
    except sessions.UnusableRecord as exc:
        raise Stop("error", str(exc)) from None
    found = Phases(record=path if path is not None and path.exists() else None)
    listed = claude_cli.listing()
    found.unread = listed is None
    opened = claude_cli.with_process(listed or [])
    directory = None if path is None else path.parent
    recorded = [*record["sessions"], *sessions.earlier_sessions(record)]
    known = set()
    for entry in recorded:
        known.add(entry["id"])
        if claude_cli.is_current_session(entry["id"]):
            found.own = entry["id"]
            continue
        there = phase_launch.open_as(opened, entry, sessions.conversation(directory, entry))
        if there is not None and there.get("id") != entry["id"]:
            continue  # its conversation is open under another id: found below, in the worktree
        if there is not None or entry in record["sessions"]:
            found.sessions.append((entry["id"], entry["title"], _works(there)))
    found.runs = [
        run
        for run in [*sessions.runs(record), *sessions.earlier_runs(record)]
        if sessions.run_works(run) and not claude_cli.is_current_session(run["session_id"])
    ]
    # A process that works is listed too. A run that has ended may have been opened again: that one is a session.
    of_runs = {run["session_id"] for run in found.runs}
    for entry, _word in phase_launch.sessions_beside(opened, str(task.work_dir), {"sessions": []}):
        short, name = entry.get("id"), entry.get("name")
        if short in known or entry.get("sessionId") in of_runs:
            continue
        if entry.get("kind") == "background" and isinstance(short, str) and short:
            found.sessions.append((short, str(name or short), _works(entry)))
        else:
            found.by_hand.append(str(name or entry.get("sessionId")))
    return found


def stop_phases(task: Task, phases: Phases, done: list[str]) -> None:
    """Stop every phase of ``phases``, each a line of ``done``; raise :class:`Stop` when one still works."""
    for run in phases.runs:
        run_phase._stop(run["pid"], run["started"])
        if sessions.run_works(run):
            raise Stop("error", f"the process of the phase {run['phase']} (process {run['pid']}) could not be stopped")
        done.append(f"Process stopped: the phase {run['phase']}, its conversation kept.")
    ids = [short for short, _title, _works_now in phases.sessions]
    errors = claude_cli.remove_sessions(ids)
    removed = [short for short, error in zip(ids, errors, strict=True) if error is None]
    done.extend(f"Session removed: {title}." for short, title, _works_now in phases.sessions if short in removed)
    directory = sessions.sessions_dir(task.main_dir)
    # Set aside, its conversation read before the guard's files go: a "stop" at a second question may resume it.
    sessions.set_aside_recorded(phases.record, directory, removed)
    for short in removed if directory is not None else []:
        sessions.forget_guard_state(directory, short)
    failed = [
        f"the session {title} could not be removed ({error}): remove it with claude rm {short}"
        for (short, title, _works_now), error in zip(phases.sessions, errors, strict=True)
        if error is not None
    ]
    if failed:
        raise Stop("error", "; ".join(failed))


# --------------------------------------------------------------------------- #
# What the task holds
# --------------------------------------------------------------------------- #


@dataclass
class State:
    """What an abandon would close, delete and lose, as it is now."""

    title: str
    closed: bool  # the issue
    prs: list[dict[str, Any]]
    pr: dict[str, Any] | None  # the task's, as the finish tells it
    note: str
    worktree: bool
    leftover: bool  # git forgot the worktree, and its directory is still there
    missing: bool  # git records the worktree, and its directory is not there
    stray: bool  # a directory is at its place, and nothing proves it the task's worktree
    local: str | None  # the commit of the local branch
    remote: str | None  # the commit of the branch on GitHub
    files: list[str]
    commits: dict[str, str]
    inside: dict[str, str]  # commits made inside SPHarness/

    @property
    def merged(self) -> bool:
        """The task's PR is merged, for sure."""
        return self.pr is not None and self.pr["state"] == "MERGED" and not self.pr["asked"]

    @property
    def opened(self) -> list[dict[str, Any]]:
        return [pr for pr in self.prs if pr["state"] == "OPEN"]

    @property
    def merged_prs(self) -> list[dict[str, Any]]:
        """Those of the branch, whosever they are: the abandon undoes none."""
        return [pr for pr in self.prs if pr["state"] == "MERGED"]

    @property
    def seen(self) -> str:
        """What ``--yes`` stands for."""
        shown = [
            sorted((pr["number"], pr["state"]) for pr in self.prs),
            [self.closed, self.worktree, self.leftover, self.missing, self.stray, self.local, self.remote],
            self.files,
            sorted(self.commits),
            sorted(self.inside),
        ]
        return hashlib.sha256(json.dumps(shown).encode()).hexdigest()[:16]


def _files(task: Task) -> list[str]:
    """The uncommitted files of the worktree, each untracked one by its name, and those of the submodule."""
    trees = [(task.work_dir, "")]
    if harness_submodule.is_submodule(task.work_dir) and not harness_submodule.is_empty(task.work_dir):
        trees.append((task.work_dir / harness_submodule.NAME, f"in {harness_submodule.NAME}/: "))
    found = []
    for tree, where in trees:
        status = git_in(tree, "status", "--porcelain", "--untracked-files=all")
        if status.returncode != 0:
            raise Stop("error", f"the state of {tree} could not be read: {last_line(status)}")
        found += [f"{where}{line.strip()}" for line in status.stdout.splitlines() if line.strip()]
    return found


def _inside(task: Task, base: str) -> dict[str, str]:
    """The commits that the submodule of the worktree alone holds: they go with it."""
    try:
        found = pr_ready.harness_commits(str(task.work_dir), "HEAD", f"origin/{base}", branch=base)
    except harness_submodule.GitError as exc:
        raise Stop("error", f"the worktree's state could not be read: {exc}") from None
    # A recorded commit that is not here is not lost here.
    return {commit: subject for commit, subject in found.items() if subject is not None}


def _here(task: Task, commit: str) -> bool:
    return git_in(task.main_dir, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def _kept_by_prs(task: Task, prs: list[dict[str, Any]]) -> list[str]:
    """The commits that GitHub keeps with ``prs``, brought here when they are not: the head of each, and its merge."""
    heads = [pr["headRefOid"] for pr in prs if pr["headRefOid"]]
    kept = [*heads, *(pr["mergeCommit"]["oid"] for pr in prs if pr["mergeCommit"])]
    for commit in kept:
        if not _here(task, commit):
            git_in(task.main_dir, "fetch", "--no-recurse-submodules", "origin", commit)
    return kept


def _adds_nothing(task: Task, pr: dict[str, Any], merged: dict[str, Any]) -> bool:
    """Whether the head of ``pr`` holds no commit that ``merged``, its head and its merge, does not; false when it
    cannot be told: the question then names both."""
    head = pr["headRefOid"]
    if not head or not _here(task, head):
        return False
    known = [commit for commit in (merged["headRefOid"], (merged["mergeCommit"] or {}).get("oid")) if commit]
    more = git_in(task.main_dir, "rev-list", "--ignore-missing", head, "--not", *known)
    return more.returncode == 0 and not more.stdout.strip()


def _pr_of(task: Task, prs: list[dict[str, Any]], tip: str | None) -> tuple[dict[str, Any] | None, str]:
    """``finish_task.find_pr``, but that a PR closed unmerged after the merged one is the task's when it holds more work:
    this run, or one before that did not end, closed it, and the merged one was no reason to refuse while it was open."""
    pr, note = finish_task.find_pr(task, prs, tip)
    if pr is None or pr["state"] != "MERGED" or pr["asked"]:
        return pr, note
    [merged] = [each for each in prs if each["number"] == pr["number"]]
    newer = [each for each in prs if each["number"] > pr["number"] and not _adds_nothing(task, each, merged)]
    later, _ = finish_task.find_pr(task, newer, None)
    return (pr, note) if later is None else (later, "")


def read(task: Task) -> State:
    """Everything that the abandon bears on; raises :class:`Stop` when any of it cannot be read."""
    try:
        issue = read_issue(task.issue, "title,state")
    except IssueReadError as exc:
        raise Stop("error", f"issue #{task.issue} could not be read ({exc})") from None
    prs = finish_task.read_prs(task)
    origin = finish_task._origin(task)
    remote = origin.get(task.branch)
    here = git_in(task.main_dir, "rev-parse", "--verify", "--quiet", f"refs/heads/{task.branch}^{{commit}}")
    local = here.stdout.strip() if here.returncode == 0 else None
    leftover = cleanup_worktree._abandoned_worktree_gitdir(task.main_dir, task.work_dir)
    listed = any(
        each.path.resolve() == task.work_dir.resolve() for each in project_settings.listed_worktrees(task.main_dir)[1:]
    )
    there = task.work_dir.is_dir()
    worktree = listed and there and not leftover
    if not (worktree or leftover or local or remote or prs):
        raise Stop(
            "error", f"task #{task.issue} has no worktree, no branch {task.branch} and no PR: nothing to abandon"
        )
    kept = _kept_by_prs(task, prs)
    pr, note = _pr_of(task, prs, local or remote)
    commits = {
        **finish_task._beyond(task, origin, local, *kept),
        **finish_task._beyond(task, origin, remote, local, *kept),
    }
    base = (pr["base"] if pr else "") or task.setting
    return State(
        title=issue["title"],
        closed=issue["state"].upper() == "CLOSED",
        prs=prs,
        pr=pr,
        note=note,
        worktree=worktree,
        leftover=leftover,
        missing=listed and not there,
        stray=there and not listed and not leftover,
        local=local,
        remote=remote,
        files=_files(task) if worktree else [],
        commits=commits,
        inside=_inside(task, base) if worktree else {},
    )


# --------------------------------------------------------------------------- #
# The question
# --------------------------------------------------------------------------- #


def _command(task: Task, args: argparse.Namespace, seen: str, *issue: str) -> str:
    which = ["--issue", str(task.issue)] if args.issue is not None else ["--work-dir", str(task.work_dir)]
    return shlex.join(harness_env.launched(args.script, *which, *issue, "--yes", seen))


def _every(commits: dict[str, str]) -> str:
    """All of ``commits``, never a part: nothing else keeps them."""
    return ", ".join(f"{commit[:10]} {subject}" for commit, subject in commits.items())


def _named_phases(phases: Phases) -> list[str]:
    now = " (works now)"
    named = [f"{title}{now if works else ''}" for _short, title, works in phases.sessions]
    return [*named, *(f"the phase {run['phase']}, run as a process{now}" for run in phases.runs)]


def _facts(task: Task, state: State, phases: Phases) -> list[str]:
    """What the abandon does and destroys, one line each."""
    facts = [f"PR #{pr['number']} is closed without being merged ({pr['url']})." for pr in state.opened]
    if state.pr is None or state.pr["state"] == "CLOSED":
        what = "It has no PR." if state.pr is None else f"PR #{state.pr['number']} was already closed, not merged."
        facts.append(f"{what}{f' {state.note}' if state.note else ''}")
    for pr in state.merged_prs:
        asked = state.pr is not None and state.pr["asked"] and state.pr["number"] == pr["number"]
        whose = f", for this task or for earlier work, which nothing tells ({state.note})" if asked else ""
        facts.append(
            f"PR #{pr['number']} of this branch is merged into {pr['baseRefName']}{whose}: what it merged stays merged."
        )
    if state.worktree or state.leftover:
        facts.append(f"The worktree is removed: {task.work_dir}")
    if state.leftover:
        facts.append(
            "Git no longer knows that worktree, and cannot say whether it holds uncommitted files: they are lost."
        )
    if state.missing:
        facts.append(
            f"Git records its worktree at {task.work_dir}, which is not there (deleted by hand, or on a disk that is not "
            "mounted): the uncommitted files that it may hold could not be read, and git forgets it."
        )
    if state.stray:
        facts.append(f"The directory {task.work_dir}, which is no worktree that git knows, is left for you to delete.")
    if state.files:
        facts.append(
            f"{len(state.files)} uncommitted or untracked file(s) are lost: {finish_task._shown(state.files)}."
        )
    if state.inside:
        facts.append(
            f"{len(state.inside)} commit(s) made inside {harness_submodule.NAME}/, on no branch of its origin, are lost: "
            f"{_every(state.inside)}."
        )
    places = [*(["on this machine"] if state.local else []), *(["on GitHub"] if state.remote else [])]
    if places:
        facts.append(f"The branch {task.branch} is deleted {' and '.join(places)}.")
    if state.commits:
        facts.append(f"{len(state.commits)} commit(s) that nothing else keeps are lost: {_every(state.commits)}.")
    elif places:
        facts.append("No commit of the branch is lost: GitHub keeps them all without it.")
    named = _named_phases(phases)
    if named:
        facts.append(f"Its phases are stopped, their conversations kept: {', '.join(named)}.")
    if phases.unread:
        facts.append("The open sessions could not be read (claude agents --json): one may be at work there.")
    if phases.by_hand:
        facts.append(f"Not closed, for it was opened by hand in the worktree: {', '.join(phases.by_hand)}.")
    return facts


def ask(
    task: Task, args: argparse.Namespace, state: State, phases: Phases, stopped: list[str] | None
) -> dict[str, Any]:
    """The question. ``stopped``: a yes was given, and what it stopped, before this second question."""
    lines = []
    if stopped is not None:
        why = "commits would be lost" if args.agreed else "something changed since the question"
        lines = [
            f"Nothing is abandoned yet: {why}. The phases of the task are stopped; nothing else was touched.",
            *stopped,
        ]
    merges = "It merges nothing more." if state.merged_prs else "Nothing of it is merged."
    lines.append(f"Abandon task #{task.issue} ({state.title})? {merges}")
    lines += [f"- {fact}" for fact in _facts(task, state, phases)]
    if state.closed:
        lines.append(f"- Issue #{task.issue} is already closed, and stays so.")
        yes = [("abandon the task", [])]
    else:
        keep, close = ("--keep-issue", args.keep_issue), ("--close-issue", args.close_issue)
        texts = {
            "--keep-issue": "abandon, and leave the issue open",
            "--close-issue": "abandon, and close the issue as not planned",
        }
        decided = [flag for flag, given in (keep, close) if given] or [keep[0], close[0]]
        yes = [(texts[flag], [flag]) for flag in decided]
    answers: list[dict[str, Any]] = [
        {"answer": text, "run": _command(task, args, state.seen, *flags)} for text, flags in yes
    ]
    rest = "stop: nothing changes" if stopped is None else "stop: the phases stay stopped, nothing else changes"
    answers.append({"answer": rest, "run": None})
    return finish_task._result("question", "\n".join(lines), pr=state.pr, answers=answers)


# --------------------------------------------------------------------------- #
# The abandon
# --------------------------------------------------------------------------- #


def _close_issue(task: Task, done: list[str]) -> None:
    """Never stops the run: a failure is a warning with the command."""
    close = ["issue", "close", str(task.issue), "--reason", "not planned", "--comment", COMMENT]
    closed = run_gh(close, check=False, cwd=str(task.main_dir))
    if closed.returncode != 0:
        by_hand = shlex.join(["gh", *close])
        done.append(f"Warning: issue #{task.issue} could not be closed ({last_line(closed)}): run {by_hand}.")
        return
    done.append(f"Issue #{task.issue} closed as not planned.")


def _delete_local_branch(task: Task, tip: str | None, done: list[str]) -> None:
    """Delete the local branch at ``tip``, the commit that was read. Never stops the run: the worktree is gone."""
    if tip is None:
        return
    now = git_in(task.main_dir, "rev-parse", f"refs/heads/{task.branch}").stdout.strip()
    by_hand = f"git branch -D {task.branch}, in the main checkout"
    if now != tip:
        done.append(f"Warning: the local branch {task.branch} received commits meanwhile, and is kept: {by_hand}.")
        return
    for each in project_settings.listed_worktrees(task.main_dir)[1:]:
        if each.branch == task.branch and not each.path.exists():
            # Its directory is gone, and it still holds its branch. Twice: one that is locked asks for it.
            git_in(task.main_dir, "worktree", "remove", "--force", "--force", str(each.path))
    deleted = git_in(task.main_dir, "branch", "-D", task.branch)
    if deleted.returncode != 0:
        why = last_line(deleted)
        done.append(f"Warning: the local branch {task.branch} could not be deleted ({why}): {by_hand}.")
        return
    done.append(f"Local branch {task.branch} deleted; it was at {tip[:10]}.")


def _merged(task: Task, state: State, so_far: Sequence[str] = ()) -> dict[str, Any]:
    assert state.pr is not None
    lines = [
        *so_far,
        f"PR #{state.pr['number']} of task #{task.issue} is merged into {state.pr['base']}: there is nothing to abandon, "
        "and nothing was removed. To clean up after the merge, run /sph-finish-task in the task's worktree.",
        *([state.note] if state.note else []),
    ]
    return finish_task._result("blocked", "\n".join(lines), pr=state.pr)


def _remove(task: Task, state: State, phases: Phases, close_issue: bool, done: list[str]) -> str | None:
    """Every step after the yes; the command that closes the session of this run."""
    if state.opened:
        try:
            close_prs(task.branch, COMMENT, cwd=str(task.main_dir))
        except GhFailed as exc:
            raise Stop("error", str(exc)) from None
        done.extend(f"PR #{pr['number']} closed without being merged." for pr in state.opened)
    if close_issue and not state.closed:
        _close_issue(task, done)
    finish_task._delete_remote_branch(task, state.remote, done, state.pr["base"] if state.pr else None)
    close: str | None = finish_task._close_command(task, phases.own)
    finish_task._archive_conversations(task, done)
    if state.worktree or state.leftover:
        finish_task._remove_worktree(task, done)
    _delete_local_branch(task, state.local, done)
    if state.stray:
        by_hand = shlex.join(["rm", "-rf", str(task.work_dir)])
        done.append(
            f"Warning: {task.work_dir} is still there, and git does not know it: delete it by hand ({by_hand})."
        )
    return close


def abandon(args: argparse.Namespace) -> dict[str, Any]:
    task = resolve(args)
    # As the session types it, where it is now.
    args.script = finish_task.typed("abandon_task.py", Path.cwd())
    # The scripts used below read git and gh from the process's directory, which the worktree would take with it.
    os.chdir(task.main_dir)
    try:
        state, phases = read(task), read_phases(task)
    except Stop as stop:
        raise Stop(stop.status, f"{stop.message}. Nothing was changed.") from None
    if state.merged:
        return _merged(task, state)
    told = state.closed or args.keep_issue or args.close_issue
    if not told or not (args.agreed or args.yes is not None):
        return ask(task, args, state, phases, None)
    done: list[str] = []
    again = f"Run it again once this is fixed: /sph-abandon-task {task.issue}, on the main checkout. It asks again."
    try:
        stop_phases(task, phases, done)
        state, left = read(task), Phases(by_hand=phases.by_hand)
        if state.merged:
            return _merged(task, state, done)
        changed = bool(state.commits or state.inside) if args.agreed else state.seen != args.yes
        if changed:
            return ask(task, args, state, left, done)
        close = _remove(task, state, phases, args.close_issue, done)
    except Stop as stop:
        return finish_task._stopped(stop, done, state.pr, again)
    if phases.own is not None and phases.record is not None:
        sessions.forget_guard_state(phases.record.parent, phases.own)
    finish_task._delete_record(phases.record, done)
    done.extend(sweep.sweep_and_warn(task.main_dir))
    if not state.closed and not args.close_issue:
        done.append(f"Issue #{task.issue} stays open.")
    earlier = ", ".join(f"#{pr['number']}" for pr in state.merged_prs)
    what = f"what {earlier} merged stays merged" if earlier else "nothing of it was merged"
    return finish_task._result(
        "done",
        "\n".join([f"Task #{task.issue} is abandoned: {what}.", *done]),
        pr=state.pr,
        close_session=None if finish_task._to_act_on(done) else close,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = finish_task._Parser(description="Abandon a task: nothing is merged, its worktree and branches go.")
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--work-dir", default=None, help="The task's worktree (default: the current directory).")
    which.add_argument("--issue", type=int, default=None, help="The task's number, from any checkout.")
    issue = parser.add_mutually_exclusive_group()
    issue.add_argument("--keep-issue", action="store_true", help="Leave the issue open.")
    issue.add_argument("--close-issue", action="store_true", help="Close the issue as not planned.")
    word = parser.add_mutually_exclusive_group()
    word.add_argument("--agreed", action="store_true", help="Ask only when commits would be lost.")
    word.add_argument("--yes", metavar="SEEN", default=None, help="The user's yes to the question that gave this.")

    def act(args: argparse.Namespace) -> dict[str, Any]:
        if args.agreed and not (args.keep_issue or args.close_issue):
            raise Stop("error", "bad arguments: --agreed needs --keep-issue or --close-issue")
        return abandon(args)

    code: int = finish_task.answer(parser, argv, act)
    return code


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
