"""``set``, ``triage`` and ``close-round``: what is decided on each finding, and the end of a round."""

from __future__ import annotations

import argparse
from typing import Any

import task_names  # type: ignore[import-not-found]

from . import vcs
from .findings import (
    _AGREED,
    _LIVE,
    _ORCHESTRATORS,
    AUTO,
    LATE_ROUND,
    _asks,
    _by_the_orchestrator,
    _can_be_asked,
    _decision,
    _decisions,
    _factory,
    _followup_note,
    _followups,
    _is_breach,
    _is_closed,
    _last_round,
    _left_for_a_follow_up,
    _left_since,
    _newer_question,
    _settled_list,
)
from .next_action import cmd_next_round
from .store import LedgerError, _Ctx, _fail, _note, load, save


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


_REOPENED = "reopened by the user"
# The same on a closed loop: no round follows the change.
_REOPENED_CLOSED = f"{_REOPENED} after the loop was closed"


def _decided_by_the_user(f: dict[str, Any]) -> bool:
    """Whether one of the finding's decisions, the latest or an earlier one, is the user's."""
    return any(entry["note"].partition(": ")[0] == "user" for entry in _decisions(f))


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
    vcs._require_started(ctx, data, added=True, recover=True, reopen=reopen)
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
            vcs._commit_ledger(ctx, message)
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
    vcs._require_clean_tree(ctx, hint="commit the fix, then run the same command again")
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
    dirty = vcs._dirty(ctx)
    following = _go_on(ctx, _round_subject(ctx, n))
    return {"round": n, "committed": dirty and not vcs._dirty(ctx), "next": following}
