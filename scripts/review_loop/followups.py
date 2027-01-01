"""``followups`` and ``followup``: what the loop leaves behind. Where the review stands, for a merge."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import create_issue  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

from . import vcs
from .changes import _since_last_round
from .decisions import _BUCKET_DEFAULTS
from .findings import _decision, _followups, _is_closed, _is_fixed, _left_at_stop, _left_for_a_follow_up
from .next_action import _next
from .store import LedgerError, _Ctx, _fail, _parsed, load, save
from .story import _discoveries, _story


def _late_note() -> str:
    """The history note ``triage`` writes for a ``Late should-fix`` default (the format of ``_decide``)."""
    default = _BUCKET_DEFAULTS["Late should-fix"]
    assert default is not None
    _to, by, note = default
    return f"{by}: {note}"


def _key_order(key: str) -> tuple[int, int]:
    kind, _, num = key.partition("-")
    return (0 if kind == "F" else 1, int(num) if num.isdigit() else 0)


def _finding_item(f: dict[str, Any], why: str) -> dict[str, Any]:
    return {
        "key": f["id"],
        "kind": "finding",
        "why": why,
        "title": f["title"],
        "blocked": True,
        "round": f["round"],
        "source": f["source"],
        "verdict": f["verdict"],
        "severity": f["severity"],
        "where": f["where"],
        "note": f["note"],
        "evidence": f["evidence"],
        "reproduces_when": f["reproduces_when"],
    }


def _left_behind(
    ctx: _Ctx, data: dict[str, Any], story: str | None = None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """What the loop and the session leave behind, by key, and the discovery lines that do not parse; ``story`` is the
    text of the story, the worktree's by default.

    Four sources: a should-fix found too late to be fixed
    (``late-should-fix``), a finding accepted then left unfixed when the
    user stopped the loop (``unfixed-at-stop``), a finding the user
    rejected for a follow-up (``user-follow-up``, ``set --followup``; a
    later triage default that rejects a re-raise of it keeps it), and the
    story's discovery entries (``discovery``). An accepted finding is not
    ``unfixed-at-stop`` when its fix was named, before the stop or after it
    (``_is_fixed``), and only then.
    """
    unfixed = {f["id"] for f in _left_at_stop(data)} if _is_closed(data) else set()
    late = _late_note()
    items: dict[str, dict[str, Any]] = {}
    for f in data["findings"]:
        decision = _decision(f)
        if (
            f["state"] == "rejected"
            and f["rejected_by"] == "default-skip"
            and decision is not None
            and decision["to"] == "rejected"
            and decision["note"] == late
        ):
            items[f["id"]] = _finding_item(f, "late-should-fix")
        elif f["state"] == "rejected" and _left_for_a_follow_up(f):
            items[f["id"]] = _finding_item(f, "user-follow-up")
        elif f["id"] in unfixed:
            items[f["id"]] = _finding_item(f, "unfixed-at-stop")
    entries, malformed = _discoveries(_story(ctx) if story is None else story, ctx.issue)
    for n, entry in entries.items():
        items[f"D-{n}"] = {"key": f"D-{n}", "kind": "discovery", "why": "discovery", **entry}
    return items, malformed


def _candidates(items: dict[str, dict[str, Any]], records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The items no record covers yet, findings first."""
    recorded = {key for record in records for key in record["keys"]}
    return [items[key] for key in sorted(items, key=_key_order) if key not in recorded]


def cmd_followups(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Read-only: the follow-ups still to file or drop, and the records so far."""
    data = load(ctx.path)
    records = _followups(data)
    items, malformed = _left_behind(ctx, data)
    closed = data["closed"] if _is_closed(data) else None
    return {
        "candidates": _candidates(items, records),
        "malformed": malformed,
        "closed": {"round": closed["round"], "note": closed.get("note")} if closed else None,
        "recorded": records,
    }


def review_state(root: Path, issue: int, head: str) -> dict[str, Any]:
    """Where the review of ``issue`` stands in its worktree ``root``, for the check before its merge (``before_merge.py``).
    ``head`` is the pull request's, a commit that ``root`` has: the worktree may be behind it, so the ledger, the story
    and the code are read there. Read-only; raises :class:`LedgerError`.

    ``rounds``, ``findings``, ``fixed`` (resolved, or accepted with the fix named) and ``skipped`` (rejected) are
    counts. ``left``: the open findings, the accepted ones that nobody fixed and the follow-ups to offer, none that a
    record of ``followups`` covers. ``clean``: ``next-round`` says ``done``, nothing is left, and every discovery line of
    the story can be read: one that cannot is never offered. ``unreviewed``: code
    was committed after the last round, which a loop closed by a decision, or a factory one, ends with by rule. ``why``:
    the reason that ``next-round`` gives, what is left, and the lines that cannot be read.
    """
    ctx = _Ctx(root, issue, frozenset())
    data = _parsed(vcs._text_at(ctx, head, ctx.rel), ctx.path)
    findings = data["findings"]
    nxt = _next(ctx, data, head=head)
    records = _followups(data)
    items, malformed = _left_behind(ctx, data, vcs._text_at(ctx, head, task_names.names().story_path(issue)) or "")
    recorded = {key for record in records for key in record["keys"]}
    unfixed = [f["id"] for f in [*(f for f in findings if f["state"] == "open"), *_left_at_stop(data)]]
    left = sorted({*unfixed, *items} - recorded, key=_key_order)
    done = nxt["action"] == "done"
    why = [nxt["reason"] if done else f"{nxt['reason']} (next: {nxt['action']})"]
    if left:
        why.append(f"left: {', '.join(left)}")
    if malformed:
        lines = " | ".join(" ".join(raw.split()) for raw in malformed)
        why.append(f"discovery lines of the story that cannot be read, to correct: {lines}")
    return {
        "clean": done and not left and not malformed,
        "rounds": len(data["rounds"]),
        "findings": len(findings),
        "fixed": sum(f["state"] == "resolved" or (f["state"] == "accepted" and _is_fixed(f)) for f in findings),
        "skipped": sum(f["state"] == "rejected" for f in findings),
        "left": left,
        "unreviewed": not data["rounds"] or _since_last_round(ctx, data, head).code,
        "why": "; ".join(why),
    }


def _file(issue: int, title: str, body: str, labels: list[str], blocked: bool) -> dict[str, Any]:
    """File the follow-up as a sub-issue of the task — or adopt the one already filed; exit 1 when nothing is filed."""
    blockers = [issue] if blocked else []
    try:
        opening = body.split("\n", 1)[0].strip()
        existing, failed = issue_links.filed_already(issue_links.read_open_issues(), title, opening, issue)
        if failed:
            raise failed[0][1]
        if existing:
            links = issue_links.add_links(existing[0], parent=issue, blocked_by=blockers)
            return {"issue": existing[0], "status": "adopted", "duplicates": existing[1:], "links": links}
        created = create_issue.create_linked(title, body, labels, issue, blockers)
    except vcs._GH_ERRORS as exc:
        raise LedgerError(1, "the issue could not be filed", detail=str(exc) or repr(exc)) from exc
    except ValueError as exc:  # `gh issue create` answered something that is not an issue URL
        raise LedgerError(1, "the issue may be created: its number could not be read", detail=str(exc)) from exc
    if "error" in created:
        _fail(created["error"], detail=created.get("detail"))
    return {"issue": created["issue_number"], "status": "created", "duplicates": [], "links": created.get("links", [])}


def cmd_followup(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Give one outcome to a group of candidates: file them as one linked issue, or drop them.

    Nothing is recorded unless an issue number is known or the group is
    dropped, so a failed filing is simply offered again.
    """
    data = load(ctx.path)
    records = _followups(data)
    if not _is_closed(data) and not (data["rounds"] and data["rounds"][-1].get("added")):
        _fail("follow-ups are recorded at the end of the review loop: the last round is not recorded")
    keys = [k.strip() for k in args.keys.split(",") if k.strip()]
    if not keys or len(set(keys)) != len(keys):
        _fail("--keys names no key, or one twice", key="keys")
    items, _malformed = _left_behind(ctx, data)
    open_keys = {c["key"] for c in _candidates(items, records)}
    for key in keys:
        if key not in items:
            _fail(f"{key} is not a follow-up candidate", key=key)
        if key not in open_keys:
            _fail(f"{key} already has an outcome", key=key)
    group = [items[key] for key in keys]
    if args.drop is not None:
        if not args.drop.strip() or args.title is not None:
            _fail("--drop needs a reason, and goes without --title", key="drop")
        record: dict[str, Any] = {"keys": keys, "outcome": "dropped", "reason": args.drop}
        out = record
    else:
        if not args.title or not args.title.strip() or args.kind is None:
            _fail("filing needs --title and --kind (or --drop '<reason>' to drop)", key="title")
        axes = vcs._task_axes(ctx.issue)
        # The wider work of a bug is one issue of its own, a feature in the bug's own area.
        iceberg = any(item["kind"] == "discovery" and item["title"].startswith("Iceberg:") for item in group)
        if iceberg and len(group) > 1:
            _fail("an `Iceberg:` discovery is filed on its own", keys=keys)
        target = args.target or axes["target"]
        if target != axes["target"] and (iceberg or any(item["kind"] == "finding" for item in group)):
            _fail(f"a finding or an `Iceberg:` discovery lands in the task's own area ({axes['target']})", keys=keys)
        labels = [f"kind:{'feature' if iceberg else args.kind}", f"target:{target}"]
        opening = task_names.names().followup_opening(ctx.issue)
        body = ctx.read().strip()
        if not body:
            _fail("the issue body is read from stdin: it is empty")
        if body.split("\n", 1)[0].strip() != opening:
            body = f"{opening}\n\n{body}"
        blocked = any(item["blocked"] for item in group)
        filed = _file(ctx.issue, args.title, body, labels, blocked)
        record = {"keys": keys, "outcome": "filed", "issue": filed["issue"], "title": args.title}
        out = {**record, "status": filed["status"], "labels": labels, "blocked": blocked}
        out["duplicates"], out["links"] = filed["duplicates"], filed["links"]
        if any(link["status"] == "failed" for link in filed["links"]):
            retry = f"SPHarness/sph SPHarness/scripts/issue_links.py add --issue {filed['issue']} --parent {ctx.issue}"
            out["hint"] = f"a link failed: run `{retry}{f' --blocked-by {ctx.issue}' if blocked else ''}` once"
    records.append(record)
    data["followups"] = records
    save(ctx.path, data)
    return out
