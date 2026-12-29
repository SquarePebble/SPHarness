"""``cap``: the user's stop, one more round, the end of a factory loop's last fix."""

from __future__ import annotations

import argparse
from typing import Any

import task_names  # type: ignore[import-not-found]

from . import vcs
from .decisions import _decide, _go_on, _record_answer, _record_fixes
from .findings import (
    _KEEP_BREACH,
    _LEFT,
    FACTORY_ROUNDS,
    _by_the_orchestrator,
    _factory,
    _followup_note,
    _is_breach,
    _is_closed,
    _last_round,
    _left_at_stop,
)
from .next_action import _breaches_at_stop, _next
from .rounds import _refuse_a_round_committed_early
from .store import _Ctx, _fail, _note, load, save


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
        if vcs._dirty(ctx):
            if args.fixed is not None:
                _record_fixes(ctx, data, _last_round(data), args.fixed)  # for its refusals: this copy is dropped
            vcs._discard_the_round(ctx)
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
    vcs._require_clean_tree(ctx)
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
    data["closed"] = {"round": n, "note": args.note, "decision": "fixed", "head": vcs._commit_sha(ctx, "HEAD")}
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
