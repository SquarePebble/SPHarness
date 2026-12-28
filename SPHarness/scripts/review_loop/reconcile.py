"""What a finding of the verifier's answer becomes, beside those already recorded."""

from __future__ import annotations

import json
from typing import Any

from .findings import (
    _LIVE,
    _SEV_RANK,
    _asks,
    _can_be_asked,
    _choice_to_fix,
    _effective,
    _is_breach,
    _left_since,
    _newer_question,
    _question_of,
    _rejected_by_the_user,
)
from .store import _note

_RETARGET = (
    "reported_severity",
    "severity_action",
    "severity",
    "where",
    "verdict",
    "evidence",
    "reproduces_when",
    "note",
    "needs_user",
    "grave_if_true",
    "settled",
)


def _severity_action(el: dict[str, Any]) -> str:
    """``keep`` / ``demote`` / ``promote`` — derived by comparing ``graded`` to the reported severity."""
    delta = _SEV_RANK[_effective(el)] - _SEV_RANK[el["severity"]]
    return "keep" if delta == 0 else ("promote" if delta > 0 else "demote")


def _id_num(fid: str) -> int:
    return int(fid[2:])


def _superseder(fid: str, snapshot: dict[str, dict[str, Any]]) -> str | None:
    """The live head of ``fid``'s supersede chain, or ``None``.

    Each hop is the newest FLIP-FLOP finding that refs the current one and
    was accepted (live or itself superseded since); the walk stops at the
    first live one. A cycle or a dead end yields ``None``.
    """
    seen = {fid}
    current = fid
    while True:
        cands = [
            f["id"]
            for f in snapshot.values()
            if f.get("relation")
            and f["relation"]["kind"] == "FLIP-FLOP"
            and f["relation"]["ref"] == current
            and f["state"] in (*_LIVE, "superseded")
        ]
        if not cands:
            return None
        current = max(cands, key=_id_num)
        if current in seen:
            return None
        if snapshot[current]["state"] in _LIVE:
            return current
        seen.add(current)


def _resolve(el: dict[str, Any], snapshot: dict[str, dict[str, Any]]) -> tuple[Any, ...]:
    """Plan for one element: ``(create, effect, relation, note)``, ``(duplicate, ref)`` or ``(target, ref, kind)``."""
    kind, ref = el["relation"]["kind"], el["relation"]["ref"]
    if kind == "NEW":
        return ("create", "new", None, None)

    def down(why: str) -> tuple[Any, ...]:
        return ("create", "new-downgraded", None, f"relation-invalid: {kind} {ref}: {why}")

    target = snapshot.get(ref)
    if target is None:
        return down("unknown ref")
    state = target["state"]
    if kind == "DUPLICATE":
        if state == "open":
            return down("ref is open")
        if _SEV_RANK[_effective(el)] > _SEV_RANK[target["severity"]]:
            if _is_breach(el["title"]) and _rejected_by_the_user(target):
                # The breach the user kept, now proven: asked again as the same finding, their decision first.
                return ("target", ref, "FLIP-FLOP")
            return down("severity escalated")
        return ("duplicate", ref)
    if state == "superseded":
        sup = _superseder(ref, snapshot)
        if sup is None:
            return down("superseded ref has no live superseder")
        return (
            "create",
            "flip-flop",
            {"kind": "FLIP-FLOP", "ref": sup},
            f"redirected: {kind} {ref} is superseded by {sup}",
        )
    if kind == "REOPENS":
        return ("target", ref, "REOPENS") if state in _LIVE else down(f"ref is {state}")
    if state in _LIVE:
        return ("create", "flip-flop", {"kind": "FLIP-FLOP", "ref": ref}, None)
    if state == "rejected" and _rejected_by_the_user(target):
        return ("target", ref, "FLIP-FLOP")
    return down(f"ref is {state} (rejected_by {target['rejected_by']})")


def _retarget(live: dict[str, Any], el: dict[str, Any]) -> str:
    previous = {k: live.get(k, False) for k in _RETARGET}
    live.update(
        {
            "reported_severity": el["severity"],
            "severity_action": _severity_action(el),
            "severity": _effective(el),
            "where": el["where"],
            "verdict": el["verdict"],
            "evidence": el["evidence"],
            "reproduces_when": el["reproduces_when"],
            "note": el["note"],
            "needs_user": el.get("needs_user", False),
            "grave_if_true": el.get("grave_if_true", False),
            "settled": el.get("settled", False),
        }
    )
    return json.dumps(previous, ensure_ascii=False)


def _ask_again(f: dict[str, Any], question: dict[str, Any]) -> bool:
    """Put back on ``f`` the ``question`` that the user had answered, its text before what the last report says.

    A finding proven since keeps its verdict: what was grave if true is then asked as an ordinary question, at every
    round. Whether that is the case.
    """
    text, latest = question["note"], f["note"]
    if text and text not in (latest or ""):
        f["note"] = f"{text} — reported again: {latest}" if latest else text
    proven = bool(question["grave_if_true"] and f["verdict"] == "CONFIRMED")
    f["needs_user"] = bool(question["needs_user"] or f["needs_user"] or proven)
    f["grave_if_true"] = question["grave_if_true"] and not proven
    if f["grave_if_true"]:
        f["verdict"] = question["verdict"]
    return proven


def _asked_alone(el: dict[str, Any], n: int, lifted: bool) -> bool:
    """Whether the report ``el``, were it the only one on its finding, would be asked to the user in round ``n``."""
    grave = bool(el.get("grave_if_true")) and el["verdict"] == "PLAUSIBLE"
    return grave or (bool(el.get("needs_user")) and _can_be_asked(_effective(el), n, lifted))


def _report_order(el: dict[str, Any] | None) -> tuple[Any, ...]:
    """Which of several reports on one finding is kept: the gravest, then one that carries a question, first the one that
    is grave if true, whose mark says that its fix is a serious one. The rest of the order is their text, so that the
    order in which they came changes nothing."""
    if el is None:
        return ()
    text = json.dumps({key: value for key, value in el.items() if key != "key"}, sort_keys=True)
    return (-_SEV_RANK[_effective(el)], not el.get("grave_if_true"), not _asks(el), text)


def _reconcile(
    data: dict[str, Any], obj: dict[str, Any], snapshot: dict[str, dict[str, Any]], n: int
) -> dict[str, Any]:
    """Apply the verified round ``obj`` to the findings; the effect of each element, by key and by check.

    Of several reports on one finding, the gravest is kept, with the question
    of each other one that would have been asked alone.

    A fix that the user chose and that its check finds missing is written in
    the round: in ``agreed``, to be made again, or in ``asked_again`` when a
    REOPENS brings a new question on it. ``asked_again`` holds every finding
    whose question is asked whatever its severity and the round. The question
    that the user answered is set aside on the finding (``question``): it is
    open again when a stop of the loop ended their answer. A new question on
    the same defect, asked or skipped by default, takes its place and keeps
    its mark ``grave_if_true``. It goes when the finding is reported for
    another defect, once the fix landed.
    """
    rnd = data["rounds"][-1]
    rnd["agreed"], rnd["asked_again"] = [], []
    findings = data["findings"]
    live = {f["id"]: f for f in findings}
    results: dict[str, Any] = {el["key"]: None for el in obj["findings"]}
    creates: list[tuple[dict[str, Any], str, Any, str | None]] = []
    targets: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for el in obj["findings"]:
        plan = _resolve(el, snapshot)
        if plan[0] == "create":
            creates.append((el, plan[1], plan[2], plan[3]))
        elif plan[0] == "duplicate":
            fx = live[plan[1]]
            fx["history"].append(_note(n, fx["state"], fx["state"], f"duplicate: {el['source']} ({el['key']})"))
            results[el["key"]] = {"id": plan[1], "effect": "duplicate"}
        else:
            targets.setdefault(plan[1], []).append((plan[2], el))
    for el, effect, relation, note in creates:
        nxt = max((_id_num(f["id"]) for f in findings), default=0) + 1
        fid = f"F-{nxt:03d}"
        history = [_note(n, None, "open", "added")]
        if note:
            history.append(_note(n, "open", "open", note))
        findings.append(
            {
                "id": fid,
                "round": n,
                "source": el["source"],
                "reported_severity": el["severity"],
                "severity_action": _severity_action(el),
                "severity": _effective(el),
                "where": el["where"],
                "title": el["title"],
                "note": el["note"],
                "verdict": el["verdict"],
                "evidence": el["evidence"],
                "reproduces_when": el["reproduces_when"],
                "needs_user": el.get("needs_user", False),
                "grave_if_true": el.get("grave_if_true", False),
                "settled": el.get("settled", False),
                "relation": relation,
                "state": "open",
                "rejected_by": None,
                "decided_round": None,
                "history": history,
            }
        )
        results[el["key"]] = {"id": fid, "effect": effect}
    checks = {c["ref"]: c for c in obj["checks"]}
    check_results: dict[str, str] = {}
    rank = {"REOPENS": 0, "FLIP-FLOP": 1, "STILL-PRESENT": 2, "RESOLVED": 3}
    for fid in [f for f in snapshot if f in targets or f in checks]:
        fx = live[fid]
        effects: list[tuple[str, dict[str, Any] | None, dict[str, Any] | None]] = [
            (kind, el, None) for kind, el in targets.get(fid, [])
        ]
        if fid in checks:
            effects.append((checks[fid]["status"], None, checks[fid]))
        still = fid in checks and checks[fid]["status"] == "STILL-PRESENT"
        missing, answer_ended = still and _choice_to_fix(fx) is not None, still and _left_since(fx)
        effects.sort(key=lambda e: (rank[e[0]], _report_order(e[1])))
        (kind, el, chk), losers = effects[0], effects[1:]
        before = fx["state"]
        questions = [e[1] for e in effects if e[1] is not None and _asked_alone(e[1], n, missing)]
        others = [str(asked["note"] or asked["title"]) for asked in questions if asked is not el]
        agreed = missing and not questions
        if agreed:
            rnd["agreed"].append(fid)
        elif missing or others:
            rnd["asked_again"].append(fid)
        question = fx.get("question") or (_question_of(fx) if _asks(fx) else None)
        if el is not None:
            previous = _retarget(fx, el)
            fx["state"], fx["rejected_by"] = "open", None
            label = "reopened" if kind == "REOPENS" else "challenged"
            fx["history"].append(
                _note(n, before, "open", f"{label}: {el['source']} ({el['key']}); previous: {previous}")
            )
            results[el["key"]] = {"id": fid, "effect": label}
            if others:
                fx["needs_user"] = True
                fx["note"] = " — also asked: ".join(dict.fromkeys(filter(None, [fx["note"], *others])))
        else:
            assert chk is not None
            fx["state"] = "open" if kind == "STILL-PRESENT" else "resolved"
            fx["history"].append(_note(n, before, fx["state"], f"check {kind}: {chk['evidence']}"))
            check_results[fid] = "reopened" if kind == "STILL-PRESENT" else "resolved"
        if kind == "REOPENS" and not still:
            fx.pop("question", None)  # its fix landed: the finding is about something else now
        elif question and (el is not None or still):
            if answer_ended and not questions and _ask_again(fx, question):
                rnd["asked_again"].append(fid)
            newer = el is not None and (questions or _asks(el))
            fx["question"] = _newer_question(fx, question) if newer else question
        for lkind, lel, _lchk in losers:
            who = f"{lel['source']} ({lel['key']})" if lel is not None else "check"
            fx["history"].append(_note(n, fx["state"], fx["state"], f"merged: {lkind} from {who}, {kind} applied"))
            if lel is not None:
                results[lel["key"]] = {"id": fid, "effect": "merged"}
            else:
                check_results[fid] = "merged"
    return {"findings": results, "checks": check_results}


def _effects(result: dict[str, Any]) -> dict[str, str]:
    """Finding ID → the effect or check result ``add`` computed for it.

    One entry per finding the round touched: the effect that won (a new
    finding, a reopening, a challenge, a check), else ``duplicate``.
    """
    effects: dict[str, str] = {}
    for res in result["findings"].values():
        if res["effect"] not in ("merged", "duplicate"):
            effects[res["id"]] = res["effect"]
    for fid, status in result["checks"].items():
        if status != "merged":
            effects[fid] = status
    for res in result["findings"].values():
        if res["effect"] == "duplicate":
            effects.setdefault(res["id"], "duplicate")
    return effects
