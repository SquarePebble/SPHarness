"""Git and GitHub: the state of the worktree, the commits, the sync, the base, the labels, the diffs of a file.

The tests replace its functions, so every caller reaches them as ``vcs.<name>``.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import change_set  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]

from utils import IssueReadError, read_issue  # type: ignore[import-not-found]

from .store import LedgerError, _Ctx, _fail

DIFF_CAP = 200
_WHERE_RE = re.compile(r"^(?P<path>[^\s:]+)(:\d+(-\d+)?)?$")
_GH_ERRORS = (issue_links.LinkError, OSError, subprocess.SubprocessError)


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


def _commit_sha(ctx: _Ctx, rev: str) -> str:
    """Full SHA of ``rev`` — exit 1 on an unknown commit (never passed raw to git diff)."""
    proc = _git(ctx.root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}")
    if proc.returncode != 0:
        _fail("unknown commit", head=rev)
    return proc.stdout.strip()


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


def _text_at(ctx: _Ctx, head: str, rel: str) -> str | None:
    """The file ``rel`` as the commit ``head`` holds it; ``None`` when it is not there."""
    listed = _git(ctx.root, "ls-tree", "--name-only", head, "--", rel)
    there = bool(listed.stdout.strip())
    shown = _git(ctx.root, "show", f"{head}:{rel}") if there else listed
    if shown.returncode != 0:
        _fail(f"{rel} could not be read at {head}", detail=shown.stderr.strip())
    return shown.stdout if there else None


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
