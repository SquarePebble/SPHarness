#!/usr/bin/env python3
"""Can the pull request of a task be merged as it stands? Read before "Finish the task?" is asked.

Usage::

    python SPHarness/scripts/before_merge.py --issue <T>

Run it from any checkout, for a task of an epic or alone. It fetches the pull
request's base, and changes nothing else. The merge stays the user's: this says
what to tell them. What no script reads, the manual checks of the task's story,
is left to who asks (``SPHarness/docs/lead-epic.md``, "Before a merge").

JSON:

- ``issue``, ``pr`` (its number), ``url``;
- ``clear``: whether ``why`` is empty;
- ``why``: one line for each reason not to merge as it stands: ``ready`` is not
  ``ready``, as when the pull request no longer goes to its task's base, or the
  issue's labels give none, which the finish refuses (``finish_task.py``); the review is not ``clean``; the base changed files that the pull
  request changes too;
- ``ready``: ``{"status", "detail"}``, the verdict of ``pr_ready.py``: ``ready``,
  ``failed``, ``blocked`` or ``pending``. It does not wait for checks that run. A
  ``pending`` with no check running, as while GitHub computes whether it can
  merge, is read again for up to :data:`SETTLE_S` seconds;
- ``base``: ``{"branch", "files", "shared"}``: the pull request's base; how many
  files it changed since the branch left it; those of them, outside
  ``docs/epics/``, that the pull request changes too;
- ``review``: where its review stands, ``review_ledger.review_state``:
  ``{"clean", "rounds", "findings", "fixed", "skipped", "left", "unreviewed",
  "why"}``. ``unreviewed``, code that no round read, is told to the user, and is
  no reason in ``why``: a loop closed by a decision and a factory task end that
  way by rule.

Exit codes: 0 = it answered, clear or not; 1 = the task has no worktree here, or
no open pull request; 2 = bad arguments, or git, ``gh`` (the issue included, whose
label gives the task's base), the review ledger or the project's settings
failed. 1 and 2 print ``{"error", "detail"}``.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import epic_docs  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import review_ledger  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from epic_docs import Failure  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    PrReadError,
    get_main_worktree,
    output_json,
    prs_of,
    worktrees,
)

SETTLE_S = 30


def _worktree(branch: str, issue: int, main: Path) -> Path:
    made = worktrees(main)
    if made is None:
        raise Failure("the worktrees could not be read", "git worktree list failed")
    work = made.get(branch)
    if work is None or not work.is_dir():
        raise Failure("no worktree", f"#{issue} has no worktree here: its branch would be {branch}", code=1)
    return work


def _pull_request(branch: str, issue: int, main: Path) -> dict[str, Any]:
    try:
        found = prs_of(branch, ("number", "url", "baseRefName", "headRefOid"), cwd=str(main))
    except PrReadError as exc:
        raise Failure("the pull request could not be read", str(exc)) from None
    if not found:
        raise Failure("no open pull request", f"#{issue} has none, from the branch {branch}", code=1)
    return dict(found[0])


def _ready(pr: int, work: Path, issue: int, setting: str, names: task_names.TaskNames) -> dict[str, str]:
    try:
        base, _labels = task_base.of_issue(issue, setting, names)
    except IssueReadError as exc:
        raise Failure("the issue could not be read", str(exc)) from None
    except task_base.TaskBaseError as exc:
        return {"status": "blocked", "detail": f"its task's base cannot be told: {exc}"}
    verdict = pr_ready.evaluate(pr, str(work), 0, base=base)
    # A check at work, one that a CI run has not listed yet included, is not waited for.
    if verdict["status"] == "pending" and not verdict["pending"] and not verdict["running"]:
        verdict = pr_ready.evaluate(pr, str(work), SETTLE_S, base=base)
    if verdict["status"] == "error":
        raise Failure("the pull request could not be read", verdict["detail"])
    return {"status": verdict["status"], "detail": verdict["detail"]}


def _base(branch: str, head: str, work: Path) -> dict[str, Any]:
    """What the base ``branch``, fetched now, changed since ``head`` left it."""
    tip = epic_docs.fetched(work, branch)
    fork = epic_docs.git(work, "merge-base", tip, head).strip()
    theirs, own = (
        epic_docs.git_paths(work, "diff", "--name-only", "--no-renames", "-z", fork, commit) for commit in (tip, head)
    )
    shared = [path for path in theirs if path in own and not path.startswith(epic_docs.PLACE)]
    return {"branch": branch, "files": len(theirs), "shared": shared}


def check(issue: int, names: task_names.TaskNames, main: Path, setting: str) -> dict[str, Any]:
    """The JSON of :func:`main`, ``setting`` being the project's default base; raises :class:`Failure`."""
    branch = names.branch(issue)
    work = _worktree(branch, issue, main)
    pr = _pull_request(branch, issue, main)
    ready = _ready(pr["number"], work, issue, setting, names)
    base = _base(pr["baseRefName"], pr["headRefOid"], work)
    try:
        review = review_ledger.review_state(work, issue, pr["headRefOid"])
    except review_ledger.LedgerError as exc:
        detail = str(exc.payload.get("detail") or exc.payload.get("path") or exc)
        raise Failure(f"the review ledger could not be read: {exc}", detail) from None
    why = []
    if ready["status"] != "ready":
        why.append(f"the pull request is {ready['status']}: {ready['detail']}")
    if not review["clean"]:
        why.append(f"the review is not clean: {review['why']}")
    if base["shared"]:
        listed = ", ".join(base["shared"])
        why.append(f"{base['branch']} changed files that the pull request changes too: {listed}")
    return {
        "issue": issue,
        "pr": pr["number"],
        "url": pr["url"],
        "clear": not why,
        "why": why,
        "ready": ready,
        "base": base,
        "review": review,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise Failure("bad arguments", message)


def main(argv: Sequence[str] | None = None) -> int:
    parser = _Parser(description="Whether the pull request of a task can be merged as it stands, and why not.")
    parser.add_argument("--issue", type=issue_links.positive, required=True, help="The task's issue")
    try:
        args = parser.parse_args(argv)
        names, main_dir = task_names.require_names(), get_main_worktree()
        result = check(args.issue, names, main_dir, task_base.require_setting(main_dir, names))
    except Failure as failure:
        output_json({"error": failure.error, "detail": failure.detail})
        return int(failure.code)
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        output_json({"error": "git or gh could not be run", "detail": str(exc) or repr(exc)})
        return 2
    output_json(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
