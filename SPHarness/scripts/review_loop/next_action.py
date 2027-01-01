"""``next-round``: what to do next, and the question to ask."""

from __future__ import annotations

import argparse
from typing import Any

from . import vcs
from .changes import _since_last_round
from .findings import (
    _KEEP_BREACH,
    FACTORY_ROUNDS,
    MAX_REVIEW_ROUNDS,
    _accepted_must_fix,
    _factory,
    _is_breach,
    _is_closed,
    _last_round,
    _left_at_stop,
    _option,
)
from .store import _Ctx, load

_SCRIPT = "SPHarness/sph SPHarness/scripts/review_ledger.py"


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
    dirty = vcs._dirty(ctx) if dirty is None else dirty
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
        vcs._require_clean_tree(ctx)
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
