"""Is this PR ready to merge? :func:`evaluate`, for the finish, ``before_merge.py``, the documents of an epic and an
adoption.

It takes the PR number, the task's worktree, for the local check, and ``wait``:
how many seconds to keep reading while the verdict is ``pending``. ``0`` = one
reading. Readings start at ``t = 0``, then every :data:`POLL_S` seconds; the
sleep before a reading is cut so that a last reading starts at ``t = wait``; no
reading starts after it. Any verdict other than ``pending`` is returned at once.

**A reading** — ``gh pr view <N> --json
state,isDraft,mergeable,mergeStateStatus,headRefOid,headRefName,baseRefName,mergeCommit``,
then the local check, then (only when rules 1–3 below did not decide) ``gh run
list --commit <head>`` and ``gh pr checks
<N> --json name,state,bucket,link``, in that order: the checks of a run that
was completed are all listed, but for one that GitHub failed to start.
Verdict order:

1. ``state`` ``MERGED`` → ``blocked`` (``merged``); ``CLOSED`` → ``blocked``
   (``closed``); an open PR whose ``baseRefName`` is not the base that the
   caller gives, its task's → ``blocked`` (``base-changed``): GitHub keeps on
   the head the green checks of the base before. A caller that gives none
   compares nothing;
2. local work (``uncommitted``, ``unpushed``, ``harness-unpushed``) →
   ``blocked``;
3. ``isDraft`` → ``blocked`` (``draft``);
4. any check whose ``bucket`` is not ``pass``, ``skipping`` or ``pending``
   → ``failed``, even while other checks are pending. So is the latest run
   of a workflow on the head when it is completed and its ``conclusion`` is
   not ``success``, ``skipped`` or ``neutral`` (an allow-list: GitHub may add
   one): one that never started, or was cancelled early, has no job, so no
   check says it, and it will not move by itself. A run whose failed check
   is listed is said by that check. A run with no name, as GitHub leaves one
   that it could not start, is filed under a workflow of its own: no newer
   run replaces it, only a new commit;
5. ``mergeable`` ``CONFLICTING`` or ``mergeStateStatus`` ``DIRTY`` →
   ``blocked`` (``conflict``);
6. no check reported yet, a check in bucket ``pending``, a workflow run of
   the head whose ``status`` is not ``completed``, ``mergeable`` not
   ``MERGEABLE``, or ``mergeStateStatus`` not ``CLEAN`` / ``HAS_HOOKS`` →
   ``pending`` (an allow-list: an unknown state never merges). A run that
   waits for the one it replaces to end lists no check, not even a pending
   one: the checks alone would read as all green;
7. otherwise → ``ready``.

``blockers`` lists every code that applies at the reading (rules 1, 2, 3
and 5 are all evaluated), whatever the ``status``.

**The local check** (every reading, whatever the PR state) compares the
worktree with the PR head, not with ``@{u}``: every ``git status
--porcelain`` line (untracked files included, gitignored ones excepted) is
``uncommitted``; a PR head missing locally is fetched (``git fetch origin
<sha>``); ``git merge-base --is-ancestor HEAD <head>`` exit 1 is
``unpushed``, counted by ``git rev-list --count <head>..HEAD``. A ``HEAD``
behind the PR head is fine.

When ``SPHarness/`` is a submodule, ``harness_unpushed`` is the number of its
commits that are on no branch of its origin: the ones made inside, stashes
included, and the one that the PR head records
(``harness_submodule.unpublished``). The commit that the PR's base already
recorded, where the branch left it, never counts; the base is fetched before
such a commit blocks, since the PR may hold a newer base than the one known
here. The project's status does not show a commit that the project recorded, nor
a stash; the files changed inside, and a commit not recorded, are the line
``M SPHarness`` of ``uncommitted``. An empty ``SPHarness/`` cannot tell where a
commit is: the one that the PR brings counts. It is 0 when ``SPHarness/`` is a
directory.

**Failed reads** — a ``gh`` or ``git`` call that exits non-zero (other than
the documented exits above), or a ``gh pr view`` that prints no JSON
object. ``gh pr checks`` stdout is parsed whatever the exit code (it exits
8 on pending checks); when it is not JSON, an output holding ``no checks
reported`` means zero checks. A failed read is retried at the next poll
while ``wait`` lasts; with no successful reading at all the verdict is
``error``; after a successful ``pending`` reading, the end of the wait
returns that verdict.

The verdict is one object, every key always present: ``status``, ``pr``,
``head_sha``, ``base`` (the ``baseRefName`` of the reading, ``null`` when there
was none), ``checks`` (``total``, ``passed``, ``skipped``, ``pending``,
``failed``), ``failed`` (``[{"name", "link", "log"}]``), ``pending`` (names),
``running`` (the names of the CI runs of the head that are not finished, whose
checks may not be listed yet; empty when the runs were not read),
``blockers``, ``local`` (``uncommitted`` lines, ``unpushed`` and
``harness_unpushed`` counts),
``detail`` (one line). ``failed`` also holds the runs of rule 4, with their
conclusion in ``name``, which ``checks`` does not count: their ``log`` is
``false``, for there is none to read.
"""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

import harness_submodule  # type: ignore[import-not-found]

from utils import git_in, last_line, run_gh  # type: ignore[import-not-found]

POLL_S = 15

_VIEW_FIELDS = "state,isDraft,mergeable,mergeStateStatus,headRefOid,headRefName,baseRefName,mergeCommit"
_CHECK_FIELDS = "name,state,bucket,link"
_RUN_FIELDS = "name,workflowName,status,conclusion,databaseId,workflowDatabaseId,event,url,headBranch,headSha"
_RUNS_LIMIT = "100"  # the most recent first; gh's default is 20
_GREEN_BUCKETS = ("pass", "skipping")
_GOOD_CONCLUSIONS = ("success", "skipped", "neutral")
_CLEAN_STATES = ("CLEAN", "HAS_HOOKS")
_NO_CHECKS = "no checks reported"
_NO_LOCAL_WORK = {"uncommitted": [], "unpushed": 0, "harness_unpushed": 0}
_MERGE_STATE_WHY = {
    "BLOCKED": "a required check has not reported yet",
    "UNSTABLE": "a non-required check is not passing yet",
    "UNKNOWN": "GitHub is still computing it",
    "BEHIND": "the branch is behind its base",
}


def _now() -> float:
    return time.monotonic()


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


class ReadError(Exception):
    """A ``gh`` or ``git`` call failed: the reading is retried at the next poll."""


def _failed(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [check for check in checks if check.get("bucket") not in (*_GREEN_BUCKETS, "pending")]


def _result(
    status: str,
    pr: int | None,
    detail: str,
    *,
    head_sha: str | None = None,
    base: str | None = None,
    checks: list[dict[str, Any]] | None = None,
    blockers: list[str] | None = None,
    local: dict[str, Any] | None = None,
    dead: list[dict[str, Any]] | None = None,
    running: list[str] | None = None,
) -> dict[str, Any]:
    checks = checks or []
    failed = _failed(checks)
    pending = [str(c.get("name", "")) for c in checks if c.get("bucket") == "pending"]
    return {
        "status": status,
        "pr": pr,
        "head_sha": head_sha,
        "base": base,
        "checks": {
            "total": len(checks),
            "passed": sum(1 for c in checks if c.get("bucket") == "pass"),
            "skipped": sum(1 for c in checks if c.get("bucket") == "skipping"),
            "pending": len(pending),
            "failed": len(failed),
        },
        "failed": [{"name": c.get("name"), "link": c.get("link"), "log": True} for c in failed]
        + [{"name": _run_ended(run), "link": run.get("url"), "log": False} for run in dead or []],
        "pending": pending,
        "running": running or [],
        "blockers": blockers or [],
        "local": local or dict(_NO_LOCAL_WORK),
        "detail": detail,
    }


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #


def _first_line(text: str | None) -> str:
    lines = (text or "").strip().splitlines()
    return lines[0] if lines else "no output"


def _read_pr(pr: int, work_dir: str) -> dict[str, Any]:
    result = run_gh(["pr", "view", str(pr), "--json", _VIEW_FIELDS], check=False, cwd=work_dir)
    if result.returncode != 0:
        raise ReadError(f"gh pr view failed: {_first_line(result.stderr)}")
    try:
        data = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ReadError("gh pr view printed no JSON") from exc
    if not isinstance(data, dict):
        raise ReadError("gh pr view printed no JSON object")
    if not isinstance(data.get("headRefOid"), str) or not data["headRefOid"]:
        raise ReadError("gh pr view printed no headRefOid")
    return data


def read_runs(work_dir: str, *selection: str) -> list[dict[str, Any]]:
    """The GitHub Actions runs that ``selection``, options of ``gh run list``, gives, the most recent first:
    ``--commit <sha>``, ``--branch`` with a branch or a tag, ``--workflow``, ``--status``. None for a project whose checks come from elsewhere."""
    command = ["run", "list", *selection, "--limit", _RUNS_LIMIT, "--json", _RUN_FIELDS]
    result = run_gh(command, check=False, cwd=work_dir)
    if result.returncode != 0:
        raise ReadError(f"gh run list failed: {_first_line(result.stderr)}")
    try:
        data = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ReadError("gh run list printed no JSON") from exc
    if not isinstance(data, list) or not all(isinstance(run, dict) for run in data):
        raise ReadError("gh run list printed no list of runs")
    return data


def run_name(run: dict[str, Any]) -> str:
    """GitHub often gives no name to a run that it failed to start."""
    return str(run.get("name") or f"run {run.get('databaseId')}")


def _run_ended(run: dict[str, Any]) -> str:
    return f"{run_name(run)} ({run.get('conclusion') or 'no conclusion'})"


def _ended_badly(runs: list[dict[str, Any]], failed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The completed runs whose conclusion is not a good one, less those that a check of ``failed`` already says. Each is
    the latest of its workflow: a newer run of it on the same commit, as after a PR closed and reopened, replaces an
    older one."""
    latest: dict[Any, dict[str, Any]] = {}
    for run in runs:  # the most recent first
        latest.setdefault(run.get("workflowDatabaseId"), run)
    # The link of a check: <the link of its run>/job/<id>.
    links = [f"{check.get('link')}/" for check in failed]
    return [
        run
        for run in latest.values()
        if run.get("status") == "completed"
        and run.get("conclusion") not in _GOOD_CONCLUSIONS
        and not any(f"/runs/{run.get('databaseId')}/" in link for link in links)
    ]


def _runs_detail(dead: list[dict[str, Any]]) -> str:
    """What is said of the runs of :func:`_ended_badly`, with the way out of each kind."""
    named, nameless = [run for run in dead if run.get("name")], [run for run in dead if not run.get("name")]
    parts = []
    if named:
        parts.append(
            f"{len(named)} CI run(s) that did not end well: {', '.join(map(_run_ended, named))} — run it again from its "
            "link, or push a commit"
        )
    if nameless:
        parts.append(
            f"{len(nameless)} CI run(s) that GitHub did not start and gave no name: "
            f"{', '.join(map(_run_ended, nameless))} — nothing replaces it but a new commit: push a commit"
        )
    return "; ".join(parts)


def _read_checks(pr: int, work_dir: str) -> list[dict[str, Any]]:
    result = run_gh(["pr", "checks", str(pr), "--json", _CHECK_FIELDS], check=False, cwd=work_dir)
    try:
        data = json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError) as exc:
        if _NO_CHECKS in f"{result.stdout or ''}\n{result.stderr or ''}":
            return []
        raise ReadError(f"gh pr checks failed: {_first_line(result.stderr or result.stdout)}") from exc
    if not isinstance(data, list) or not all(isinstance(c, dict) for c in data):
        raise ReadError("gh pr checks printed no list of checks")
    return data


def harness_unpushed(work_dir: str, head: str, base: str | None, *, branch: str | None = None) -> int:
    """How many :func:`harness_commits` there are."""
    return len(harness_commits(work_dir, head, base, branch=branch))


def harness_commits(work_dir: str, head: str, base: str | None, *, branch: str | None = None) -> dict[str, str | None]:
    """The commits of the submodule ``SPHarness/`` of ``work_dir`` that are on no branch of its origin, less what the
    commit where ``head`` left ``base`` records, as ``harness_submodule.unpublished`` gives them; empty for a
    directory. Raises ``harness_submodule.GitError``.

    ``branch`` names the branch of origin that ``base`` is: it is fetched, and the commits counted again, when some
    count. With no ``base``, or none that shares history, every one counts: a doubt blocks.
    """
    tree = Path(work_dir)
    if harness_submodule.recorded(tree) is None:
        return {}

    def read() -> dict[str, str | None]:
        fork = git_in(work_dir, "merge-base", head, base) if base is not None else None
        left = fork.stdout.strip() if fork is not None and fork.returncode == 0 else None
        return harness_submodule.unpublished(tree, head=head, base=left)

    found = read()
    if found and branch and git_in(work_dir, "fetch", "--quiet", "origin", branch).returncode == 0:
        found = read()
    return found


def _pr_harness_unpushed(view: dict[str, Any], work_dir: str) -> int:
    """:func:`harness_unpushed` of the PR. Once merged, its base holds what it brought: the base is then the merge's
    first parent, or unknown."""
    head, branch = view["headRefOid"], view.get("baseRefName")
    if view.get("state") != "MERGED":
        return harness_unpushed(work_dir, head, f"origin/{branch}", branch=branch)
    commit = view.get("mergeCommit")
    merge = commit.get("oid") if isinstance(commit, dict) else None
    return harness_unpushed(work_dir, head, f"{merge}^1" if merge else None)


def _read_local(work_dir: str, view: dict[str, Any]) -> dict[str, Any]:
    head = view["headRefOid"]
    status = git_in(work_dir, "status", "--porcelain")
    if status.returncode != 0:
        raise ReadError(f"git status failed: {_first_line(status.stderr)}")
    uncommitted = [line.strip() for line in status.stdout.splitlines() if line.strip()]

    if git_in(work_dir, "cat-file", "-e", f"{head}^{{commit}}").returncode != 0:
        git_in(work_dir, "fetch", "origin", head)
        if git_in(work_dir, "cat-file", "-e", f"{head}^{{commit}}").returncode != 0:
            raise ReadError(f"the PR head {head} is not in the local repository, even after a fetch")

    ancestry = git_in(work_dir, "merge-base", "--is-ancestor", "HEAD", head)
    if ancestry.returncode == 0:
        unpushed = 0
    elif ancestry.returncode == 1:
        count = git_in(work_dir, "rev-list", "--count", f"{head}..HEAD")
        if count.returncode != 0:
            raise ReadError(f"git rev-list failed: {_first_line(count.stderr)}")
        unpushed = int(count.stdout.strip())
    else:
        raise ReadError(f"git merge-base failed: {_first_line(ancestry.stderr)}")
    try:
        inside = _pr_harness_unpushed(view, work_dir)
    except harness_submodule.GitError as exc:
        raise ReadError(str(exc)) from exc
    return {"uncommitted": uncommitted, "unpushed": unpushed, "harness_unpushed": inside}


# --------------------------------------------------------------------------- #
# The verdict
# --------------------------------------------------------------------------- #


def _blockers(view: dict[str, Any], local: dict[str, Any], base: str | None) -> list[str]:
    codes: list[str] = []
    if view.get("state") == "MERGED":
        codes.append("merged")
    elif view.get("state") == "CLOSED":
        codes.append("closed")
    elif base not in (None, view.get("baseRefName")):
        codes.append("base-changed")
    if view.get("isDraft"):
        codes.append("draft")
    if view.get("mergeable") == "CONFLICTING" or view.get("mergeStateStatus") == "DIRTY":
        codes.append("conflict")
    if local["uncommitted"]:
        codes.append("uncommitted")
    if local["unpushed"]:
        codes.append("unpushed")
    if local["harness_unpushed"]:
        codes.append("harness-unpushed")
    return codes


def _local_detail(local: dict[str, Any], work_dir: str) -> str:
    parts = []
    if local["uncommitted"]:
        parts.append(f"{len(local['uncommitted'])} uncommitted or untracked file(s)")
    if local["unpushed"]:
        parts.append(f"{local['unpushed']} commit(s) not in the PR head")
    if local["harness_unpushed"]:
        parts.append(harness_submodule.describe(Path(work_dir), local["harness_unpushed"]))
    return "the worktree holds local work not in the PR: " + ", ".join(parts)


def _pending_detail(view: dict[str, Any], unfinished: list[str], checks: list[dict[str, Any]]) -> str | None:
    """Rule 6: why the PR is not ready yet, or ``None`` when it is."""
    if not checks:
        return "no check reported yet"
    waiting = [str(c.get("name", "")) for c in checks if c.get("bucket") == "pending"]
    if waiting:
        return f"{len(waiting)} of {len(checks)} check(s) pending: " + ", ".join(waiting)
    if unfinished:
        return f"{len(unfinished)} CI run(s) not finished, whose checks may not be listed yet: " + ", ".join(unfinished)
    mergeable = view.get("mergeable")
    if mergeable != "MERGEABLE":
        return f"mergeable {mergeable}: GitHub has not computed mergeability yet"
    state = view.get("mergeStateStatus")
    if state not in _CLEAN_STATES:
        why = _MERGE_STATE_WHY.get(str(state), "not a state this script merges on")
        return f"mergeStateStatus {state}: {why}"
    return None


def _reading(pr: int, work_dir: str, *, local_check: bool, base: str | None) -> dict[str, Any]:
    """One reading: the verdict of the PR, whose task's base is ``base``, and, with ``local_check``, of the worktree right
    now."""
    view = _read_pr(pr, work_dir)
    head = view["headRefOid"]
    local = _read_local(work_dir, view) if local_check else dict(_NO_LOCAL_WORK)
    blockers = _blockers(view, local, base)

    unfinished: list[str] = []

    def verdict(
        status: str,
        detail: str,
        checks: list[dict[str, Any]] | None = None,
        dead: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return _result(
            status,
            pr,
            detail,
            head_sha=head,
            base=view.get("baseRefName"),
            checks=checks,
            blockers=blockers,
            local=local,
            dead=dead,
            running=unfinished,
        )

    if view.get("state") in ("MERGED", "CLOSED"):
        return verdict("blocked", f"the PR is {str(view['state']).lower()}")
    if "base-changed" in blockers:
        return verdict("blocked", f"the PR goes to {view.get('baseRefName')}, and its task's base is {base}")
    if any(local.values()):
        return verdict("blocked", _local_detail(local, work_dir))
    if view.get("isDraft"):
        return verdict("blocked", "the PR is a draft")

    runs = read_runs(work_dir, "--commit", head)
    unfinished += [run_name(run) for run in runs if run.get("status") != "completed"]
    checks = _read_checks(pr, work_dir)
    failed = _failed(checks)
    dead = _ended_badly(runs, failed)
    if failed or dead:
        names = ", ".join(str(check.get("name", "")) for check in failed)
        why_failed = [f"{len(failed)} check(s) failed: {names}"] if failed else []
        why_failed += [_runs_detail(dead)] if dead else []
        return verdict("failed", "; ".join(why_failed), checks, dead)
    if "conflict" in blockers:
        return verdict("blocked", "the PR has a merge conflict with its base", checks)
    why = _pending_detail(view, unfinished, checks)
    if why is not None:
        return verdict("pending", why, checks)
    return verdict("ready", f"all {len(checks)} check(s) passed or skipped; the PR can be merged", checks)


def evaluate(
    pr: int,
    work_dir: str,
    wait: int,
    *,
    local_check: bool = True,
    expected: str | None = None,
    base: str | None = None,
) -> dict[str, Any]:
    """Read until the verdict is not ``pending`` or ``wait`` seconds have elapsed.

    Without ``local_check``, rule 2 is left out: for a PR that no worktree holds, read from any checkout ``work_dir``.
    With ``expected``, a reading whose head is another commit is returned at once, ``pending`` or not: a caller that
    asks about that commit alone has its answer. ``base`` is the base of the PR's task, compared at each reading;
    ``None`` compares nothing.
    """
    start = _now()
    due = 0.0  # the time the current reading was scheduled at
    last_pending: dict[str, Any] | None = None
    last_error = "no reading"
    while True:
        try:
            verdict = _reading(pr, work_dir, local_check=local_check, base=base)
        except ReadError as exc:
            last_error = str(exc)
        else:
            if verdict["status"] != "pending" or expected not in (None, verdict["head_sha"]):
                return verdict
            last_pending = verdict
        elapsed = _now() - start
        if due >= wait or elapsed >= wait:
            break
        due = min(due + POLL_S, float(wait))
        if due > elapsed:
            _sleep(due - elapsed)
    if last_pending is not None:
        return last_pending
    return _result("error", pr, last_error)


def still(verdict: dict[str, Any]) -> tuple[str, bool]:
    """Why a pull request is ``pending``, and whether the same command can go on by itself."""
    checks, detail = verdict["checks"], verdict["detail"]
    if checks["total"] == 0:
        return "No check has reported on the pull request. If the project runs none, only its link merges it.", False
    if not checks["pending"] and "mergeStateStatus BEHIND" in detail:
        why = "Its branch is behind the base: update it from its link. That makes a new last commit, which the yes"
        return f"{why} does not cover: ask the user again, with the new head.", False
    if not checks["pending"] and "mergeStateStatus BLOCKED" in detail:
        why = "Its checks passed and GitHub still holds it: it waits for an approval, or for a required check"
        return f"{why} that has not reported. Its link says which.", False
    return f"Not merged yet: {detail}. Run the same command again.", True


def merge(
    pr: int, head: str, work_dir: str, *options: str, method: str = "merge", local_check: bool = True
) -> tuple[subprocess.CompletedProcess[str], dict[str, Any] | None]:
    """Merge the PR at exactly ``head``, the commit whose verdict was read, by a merge commit or by the ``method``
    ``squash`` or ``rebase``: ``gh``'s answer and, when it refused, the verdict read again. What a refusal means is read
    from the PR, never from ``gh``'s error text."""
    command = ["pr", "merge", str(pr), f"--{method}", "--match-head-commit", head, *options]
    result = run_gh(command, check=False, cwd=work_dir)
    if result.returncode == 0:
        return result, None
    return result, evaluate(pr, work_dir, 0, local_check=local_check)


def merge_once_green(
    pr: int,
    head: str,
    work_dir: str,
    wait: int,
    *,
    method: str = "merge",
    base: str | None = None,
    local_check: bool = True,
) -> tuple[str, dict[str, Any], str]:
    """Merge the PR at ``head``, the commit that the user said yes to, once its checks are green, or say why it is not
    merged; its arguments are those of :func:`evaluate` and of :func:`merge`. The outcome, the last verdict read, and what
    ``gh`` said when it refused:

    - ``merged``, by this call or before it;
    - ``queued``: GitHub took the merge and has not made it, as a merge queue does;
    - ``changed``: the PR holds another commit than ``head``;
    - ``pending`` (:func:`still` says why) or ``blocked``;
    - ``error``: the PR could not be read; ``unchecked``: nor could it once GitHub had taken the merge.
    """
    verdict, refused = evaluate(pr, work_dir, wait, local_check=local_check, expected=head, base=base), ""
    if verdict["status"] == "ready" and verdict["head_sha"] == head:
        result, after = merge(pr, head, work_dir, method=method, local_check=local_check)
        if after is None:
            # What gh accepted may be a place in a merge queue: the pull request says whether it is merged.
            verdict = evaluate(pr, work_dir, 2 * POLL_S, local_check=False)
            if verdict["status"] == "error":
                return "unchecked", verdict, ""
            return "merged" if "merged" in verdict["blockers"] else "queued", verdict, ""
        verdict, refused = after, last_line(result)
    if verdict["status"] == "error":
        return "error", verdict, refused
    if "merged" in verdict["blockers"]:
        return "merged", verdict, refused
    if verdict["head_sha"] != head:
        return "changed", verdict, refused
    return "pending" if verdict["status"] == "pending" else "blocked", verdict, refused
