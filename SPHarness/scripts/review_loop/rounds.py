"""``start-round``: the mode of a round, its roster, its brief."""

from __future__ import annotations

import argparse
import json
import shlex
from collections.abc import Callable
from pathlib import Path
from typing import Any

import task_names  # type: ignore[import-not-found]

from utils import atomic_write  # type: ignore[import-not-found]

from . import vcs
from .changes import _Own, _reworks_tests, _since_last_round
from .findings import FACTORY_ROUNDS, _accepted_must_fix, _factory, _is_closed
from .store import LedgerError, _Ctx, _fail, load, save

# From round 3 on, a fix of ordinary findings that changes more lines of code than this, tests left out, has reviewers.
LARGE_FIX_LINES = 100
# The flags a round can be opened with; stored on the round so an interrupted
# round is redone as it was asked for.
ROUND_FLAGS = ("force-full", "fixed-no-commit")


def open_round(root: Path, issue: int) -> dict[str, Any] | None:
    """The round that was started and never recorded, when the worktree still is the commit that it reviews: another
    script may go on with it. ``None`` when a round is to be started, or when ``start-round`` has something to refuse,
    a round whose roster was not kept included."""
    ctx = _Ctx(root, issue, frozenset())
    data = _working_copy(ctx)
    last = data["rounds"][-1] if data is not None and data["rounds"] else None
    if last is None or last.get("added") or "roster" not in last or not vcs._dirty(ctx) or vcs._other_changes(ctx):
        return None
    return last if last["head"] == vcs._commit_sha(ctx, "HEAD") else None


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


def _committed_copy(ctx: _Ctx) -> dict[str, Any] | None:
    """The ledger at ``HEAD``, or ``None`` when there is none or it does not read as one."""
    proc = vcs._git(ctx.root, "show", f"HEAD:{ctx.rel}")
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
    if committed.get("rounds") != working["rounds"] or not vcs._committed_unfinished(committed):
        return None
    return working


def _working_copy(ctx: _Ctx) -> dict[str, Any] | None:
    """The ledger as it is on disk, or ``None`` when it does not load."""
    try:
        return load(ctx.path)
    except LedgerError:
        return None


def _brief(
    ctx: _Ctx, rnd: dict[str, Any], own: _Own | None, merge_base: str, roster: list[str], first_head: str
) -> str:
    """What every reviewer of the round is told — the same text for all of them. ``own``: what a delta round reads."""
    whole = shlex.join(["git", *vcs._pr_diff_args(ctx, merge_base, rnd["head"])])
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
        names = vcs._git(ctx.root, "diff", "--name-only", f"{first_head}..{rnd['head']}").stdout.split()
        lines.append("Explained files (changed by review fixes): " + ", ".join(sorted({ctx.rel, *names})))
    return "\n".join(lines)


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
    head = vcs._sync(ctx)
    discarded = False
    interrupted: bytes | None = None  # the ledger of the unfinished round this call discards
    flags = {name for name, given in zip(ROUND_FLAGS, (args.force_full, args.fixed_no_commit), strict=True) if given}
    working = _recovery_copy(ctx) if vcs._dirty(ctx) else None
    if working is not None:
        _fail(
            f"round {working['rounds'][-1]['n']} committed unfinished; recovery decisions are not committed yet",
            round=working["rounds"][-1]["n"],
            open=[f["id"] for f in working["findings"] if f["state"] == "open"],
            changed_since_round=_since_last_round(ctx, working, head).changed,
            hint=_RECOVERY_HINT,
            discarded=False,
        )
    if vcs._dirty(ctx):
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
        vcs._discard_the_round(ctx)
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
            lane = vcs._task_axes(ctx.issue)["lane"]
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
            base_branch = vcs._pr_base(ctx) if roster else rounds[-1].get("base_branch")
            if base_branch:
                rnd["base_branch"] = base_branch
            merge_base = vcs._merge_base(ctx, head, base_branch) if roster else None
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


def _refuse_a_factory_round(data: dict[str, Any]) -> None:
    """By itself, a factory task has a round 2 only to check round 1's must-fix fixes, and never a round 3. A review that
    the user asks for (``--force-full``) is served."""
    hint = "run next-round: a factory task's review ends without another round"
    n = data["rounds"][-1]["n"] + 1
    if n > FACTORY_ROUNDS:
        _fail(f"a factory task has no round {n}: round {FACTORY_ROUNDS} is its last review", hint=hint)
    if not _accepted_must_fix(data, 1):
        _fail("a factory task's round 2 checks round 1's must-fix fixes: round 1 accepted no must-fix", hint=hint)
