"""``finish`` and ``show``: the comment on the pull request, and the ledger printed."""

from __future__ import annotations

import argparse
import json
import re
from typing import Any

import issue_links  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

from . import vcs
from .changes import _is_text, _own_changes, _since_last_round
from .findings import _followups, _is_closed, _is_fixed, _last_round, _settled_list, _who_and_why
from .followups import _candidates, _left_behind
from .next_action import _next
from .store import _Ctx, _fail, load


def _fixed_late(data: dict[str, Any]) -> str:
    """The sentence that names each finding fixed after the last round of a factory loop, that no review had checked. One
    that the user changed since is left out until its new fix is named."""
    late = [f for f in data["findings"] if f.get("fixed_late") and f["state"] == "accepted" and _is_fixed(f)]
    names = ", ".join(f"{f['id']} ({f['title']})" for f in late)
    return f" Fixed at the end and not reviewed: {names}." if late else ""


def _not_reviewed(ctx: _Ctx, data: dict[str, Any]) -> str | None:
    """The line of the PR comment that says what no round read after the last one; ``None`` when there is nothing.

    Code of the task is there after a stop, or when the short loop of a factory task ended by itself. The comment has its
    own line on the last fixes of a factory task: only what was committed after them is named here.
    """
    if not data["rounds"]:
        return "Not reviewed: the whole pull request."
    own = _since_last_round(ctx, data, "HEAD")
    if own.unread:
        left = ["changes that git could not tell apart"] if own.changed else []
    else:
        code = own.code
        if code and _is_closed(data) and "head" in data["closed"]:
            code = _own_changes(ctx, data["closed"]["head"], "HEAD", data["rounds"][-1].get("base_branch")).code
        told = (
            (own.merged, "the merge of the base"),
            (any(_is_text(path) for path in own.paths), "texts"),
            (code, "code of the task"),
        )
        left = [what for applies, what in told if applies]
    return f"Not reviewed after round {_last_round(data)}: {', '.join(left)}." if left else None


def _summary(data: dict[str, Any], records: list[dict[str, Any]], not_reviewed: str | None = None) -> str:
    """The PR comment that ends the loop: a summary line, the follow-ups, how it ended, what no round read, the ledger
    table."""
    states = [f["state"] for f in data["findings"]]
    n = _last_round(data)
    first = (
        f"Review loop: {n} round(s), {len(states)} finding(s) — "
        f"{states.count('resolved')} fixed, {states.count('rejected')} skipped"
    )
    if states.count("accepted"):
        first += f", {states.count('accepted')} accepted and not confirmed fixed"
    filed = [f"{'+'.join(r['keys'])} → #{r['issue']}" for r in records if r["outcome"] == "filed"]
    dropped = [f"{'+'.join(r['keys'])} ({r['reason']})" for r in records if r["outcome"] == "dropped"]
    lines = [f"{first}.", f"Follow-ups: {', '.join(filed) or 'none'}; not filed: {', '.join(dropped) or 'none'}."]
    for extension in data.get("extensions", []):
        who, why = _who_and_why(extension["note"])
        lines.append(f"One more round after round {extension['round']}, granted by the {who}: {why}.")
    closed = data.get("closed")
    if isinstance(closed, dict) and closed.get("round") == n and closed.get("decision") == "fixed":
        line = f"The last fixes, after round {n}, were not reviewed: CI checks them.{_fixed_late(data)}"
        who, why = _who_and_why(closed.get("note"))
        lines.append(line + (f" Decided by the {who}: {why}." if why else ""))
    elif isinstance(closed, dict) and closed.get("round") == n:
        who, why = _who_and_why(closed.get("note"))
        lines.append(f"Stopped by the {who} at round {n}" + (f": {why}" if why else "") + f".{_fixed_late(data)}")
    if not_reviewed:
        lines.append(not_reviewed)
    return "\n".join([*lines, "", _md(data)]) + "\n"


_COMMENT_RE = re.compile(r"Review loop: \d+ round\(s\)")


def _post_summary(ctx: _Ctx, body: str) -> str:
    """The one comment of the review on the pull request: posted, or updated in place when it no longer says what the
    ledger holds, after a new round or a decision that the user changed."""
    comments = json.loads(vcs._gh(ctx, "pr", "view", "--json", "comments"))["comments"]
    ours = [c for c in comments if _COMMENT_RE.match(str(c.get("body", "")))]
    if not ours:
        vcs._gh(ctx, "pr", "comment", "--body-file", "-", stdin=body)
        return "posted"
    if ours[-1]["body"].replace("\r\n", "\n").strip() == body.strip():
        return "already there"
    path = f"{issue_links.ISSUES}comments/{ours[-1]['url'].rpartition('-')[2]}"
    vcs._gh(ctx, "api", path, "-X", "PATCH", "-F", "body=@-", "--silent", stdin=body)
    return "updated"


def cmd_finish(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """End the loop: commit the ledger, push, and post the PR comment, or bring it up to date.

    Refused while the loop is not done, or while a follow-up candidate has
    no outcome — the offer cannot be skipped.
    """
    data = load(ctx.path)
    records = _followups(data)
    action = _next(ctx, data, dirty=False)["action"]
    if action != "done":
        _fail("the review loop is not done", action=action, hint="run next-round")
    vcs._require_clean_tree(ctx)
    items, malformed = _left_behind(ctx, data)
    pending = [c["key"] for c in _candidates(items, records)]
    if pending:
        _fail("follow-up candidates have no outcome yet", keys=pending, hint="file or drop each one with followup")
    committed = vcs._commit_ledger(ctx, task_names.names().subject(ctx.issue, "review ledger"))
    vcs._push(ctx)
    comment = _post_summary(ctx, _summary(data, records, _not_reviewed(ctx, data)))
    return {
        "committed": committed,
        "pushed": True,
        "comment": comment,
        "malformed": malformed,
        "settled": _settled_list(data["findings"]),
    }


def _md(data: dict[str, Any]) -> str:
    rows = [
        "| ID | Round | Source | Sev | Where | Title | State | By | Relation |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for f in data["findings"]:
        rel = f.get("relation")
        cells = [
            f["id"],
            str(f["round"]),
            f["source"],
            f["severity"],
            f["where"],
            f["title"],
            f["state"],
            f.get("rejected_by") or "",
            f"{rel['kind']} {rel['ref']}" if rel else "",
        ]
        rows.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    return "\n".join(rows)


def cmd_show(ctx: _Ctx, args: argparse.Namespace) -> Any:
    data = load(ctx.path)
    if args.format == "md":
        return _md(data)
    if args.head:
        return vcs._with_file_changes(ctx, data, vcs._commit_sha(ctx, args.head))
    return data
