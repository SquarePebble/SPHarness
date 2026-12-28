"""``consolidate`` and ``add``: the reviewers' findings, then the verifier's answer, recorded."""

from __future__ import annotations

import argparse
import copy
import json
from typing import Any

import task_names  # type: ignore[import-not-found]

from utils import atomic_write  # type: ignore[import-not-found]

from . import vcs
from .changes import _own_changes
from .decisions import _triaged
from .findings import SEVERITIES, _choice_to_fix
from .reconcile import _effects, _reconcile
from .store import LedgerError, _Ctx, _fail, load, save
from .verdicts import _CONSOLIDATED_KEYS, _enum, _keys, _pairs, _text, _validate


def _stdin_json(ctx: _Ctx) -> Any:
    try:
        obj = json.loads(ctx.read(), object_pairs_hook=_pairs)
    except ValueError as exc:
        raise LedgerError(1, f"not JSON: {exc}") from exc
    try:
        json.dumps(obj, ensure_ascii=False).encode("utf-8")
    except UnicodeEncodeError as exc:  # JSON can escape half of a surrogate pair, which no file can hold
        raise LedgerError(1, f"a text of the JSON cannot be written in UTF-8: {exc}") from exc
    return obj


def _round_diff(ctx: _Ctx, data: dict[str, Any], rnd: dict[str, Any]) -> tuple[str, str]:
    """The diff the round reviews, and in a full round the one of its deleted files, with their old content."""
    head = rnd["head"]
    if rnd.get("mode", "full") != "full":
        before = data["rounds"][-2]
        return vcs._diff_text(ctx, _own_changes(ctx, before["head"], head, before.get("base_branch")).args), ""
    merge_base = vcs._merge_base(ctx, head, rnd.get("base_branch") or vcs._pr_base(ctx))
    return (
        vcs._diff_text(ctx, vcs._pr_diff_args(ctx, merge_base, head)),
        vcs._diff_text(ctx, vcs._diff_args(ctx, merge_base, head, "--diff-filter=D")),
    )


def _write_verifier_input(ctx: _Ctx, data: dict[str, Any], rnd: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    """Write what the finding verifier reads — it has no shell — and return the folder, relative to the root."""
    folder = ctx.folder
    ledger = vcs._with_file_changes(ctx, copy.deepcopy(data), rnd["head"])
    for f in ledger["findings"]:
        f["fix_chosen"] = f["state"] == "accepted" and _choice_to_fix(f) is not None
    about = {
        "issue": ctx.issue,
        "round": rnd["n"],
        "mode": rnd.get("mode", "full"),
        "head": rnd["head"],
        "story": task_names.names().story_path(ctx.issue),
    }
    diff, deleted = _round_diff(ctx, data, rnd)
    files = {
        "round.json": json.dumps(about, indent=2) + "\n",
        "findings.json": json.dumps(findings, indent=2, ensure_ascii=False) + "\n",
        "ledger.json": json.dumps(ledger, indent=2, ensure_ascii=False) + "\n",
        "diff.patch": diff,
    }
    if deleted:
        files["deleted.patch"] = deleted
    else:
        (folder / "deleted.patch").unlink(missing_ok=True)  # an earlier round's
    for name, text in files.items():
        atomic_write(folder / name, text)
    return folder.relative_to(ctx.root).as_posix()


VERIFIER = "sph-review-finding-verifier"


def _write_verifier_prompt(ctx: _Ctx, rnd: dict[str, Any], folder: str) -> list[str] | None:
    """Write the finding verifier's prompt, remove its old report, and return the reviewers of the round that gave no
    report: ``None`` for a round whose roster was not kept."""
    roster = rnd.get("roster")
    lines = [f"Verify the findings of review round {rnd['n']}. Your input folder: `{folder}`.", ""]
    missing = None if roster is None else [agent for agent in roster if not ctx.report(agent).is_file()]
    given = [agent for agent in roster or [] if agent not in (missing or [])]
    if given:
        lines += ["The report of each reviewer of the round, in its file:", ""]
        lines += [f"- `{agent}`: `{ctx.report(agent).relative_to(ctx.root).as_posix()}`" for agent in given]
    elif not missing:
        lines.append("No reviewer ran in this round: it only checks the last fixes.")
    if missing:
        lines += [""] if given else []
        lines.append(f"No report was given by: {', '.join(f'`{agent}`' for agent in missing)}.")
    atomic_write(ctx.prompt(VERIFIER), "\n".join(lines) + "\n")
    ctx.report(VERIFIER).unlink(missing_ok=True)
    return missing


def cmd_consolidate(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Key the reviewer findings the agent merged, and prepare the verifier's input.

    A finding located in the ledger itself is review bookkeeping, not
    code: it is left out and listed in ``invalid``. A failure of git or of
    GitHub once the list was accepted holds ``valid``, true: the list is not
    to be made again.
    """
    data = load(ctx.path)
    rnd = vcs._require_started(ctx, data, added=False)
    items = _stdin_json(ctx)
    if not isinstance(items, list):
        _fail("expected a JSON list of findings")
    kept: list[dict[str, Any]] = []
    invalid: list[str] = []
    wanted = frozenset({*_CONSOLIDATED_KEYS, "body"} - {"key"})
    for i, item in enumerate(items):
        where = f"findings[{i}]"
        _keys(item, wanted, where)
        for key in ("source", "where", "title", "body"):
            _text(item[key], where, key)
        _enum(item["severity"], SEVERITIES, where, "severity")
        if item["where"].partition(":")[0] == ctx.rel:
            invalid.append(item["title"])
        else:
            kept.append({"key": f"C-{len(kept) + 1}", **item})
    rnd["consolidated"] = [{key: f[key] for key in _CONSOLIDATED_KEYS} for f in kept]
    try:
        folder = _write_verifier_input(ctx, data, rnd, kept)
        missing = _write_verifier_prompt(ctx, rnd, folder)
    except LedgerError as exc:
        exc.payload["valid"] = True
        raise
    save(ctx.path, data)
    out = {"round": rnd["n"], "keys": [f["key"] for f in kept], "invalid": invalid, "verifier_input": folder}
    return out if missing is None else {**out, "missing": missing}


def _fallback_object(consolidated: list[dict[str, Any]]) -> dict[str, Any]:
    """The object of a round the verifier did not answer: every finding recorded, none verified."""
    unverified = {
        "verdict": None,
        "evidence": None,
        "reproduces_when": None,
        "relation": {"kind": "NEW", "ref": None},
        "note": "unverified",
    }
    return {"mode": "fallback", "checks": [], "findings": [{**f, **unverified} for f in consolidated]}


def _restore_consolidated(obj: Any, consolidated: list[dict[str, Any]]) -> None:
    """Give each finding of the verifier's answer its consolidated source, severity, place and title back.

    The title tells a breach of a principle, and the source a reviewer whose
    findings need no scenario: a bad copy must not turn a guard off, nor
    reach the ledger. A missing or empty value is left for ``_validate``.
    """
    originals = {f["key"]: f for f in consolidated}
    findings = obj.get("findings") if isinstance(obj, dict) else None
    for f in findings if isinstance(findings, list) else []:
        original = originals.get(f["key"]) if isinstance(f, dict) and isinstance(f.get("key"), str) else None
        for field in _CONSOLIDATED_KEYS if original else ():
            if isinstance(f.get(field), str) and f[field].strip():
                f[field] = original[field]


def _verified_object(
    ctx: _Ctx, consolidated: list[dict[str, Any]], snapshot: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """The verifier's answer, read on stdin and validated; a refusal says what to do next."""
    obj = _stdin_json(ctx)
    _restore_consolidated(obj, consolidated)
    try:
        _validate(obj, snapshot, [f["key"] for f in consolidated])
    except LedgerError as exc:
        if "dropped" in exc.payload:
            hint = "consolidate again with the dropped findings in the list, then run the verifier again"
        else:
            hint = (
                "show this error to the verifier and ask it again, once; "
                "if its answer is refused again, or it gave none, run add --fallback"
            )
        exc.payload.setdefault("hint", hint)
        raise
    return obj


def cmd_add(ctx: _Ctx, args: argparse.Namespace) -> dict[str, Any]:
    """Record the round, then do what ``triage`` does: its answer, with the ``findings`` and the ``checks`` as
    recorded, and the round's ``verify_mode`` (``verified``, or ``fallback``)."""
    data = load(ctx.path)
    rnd = vcs._require_started(ctx, data, added=False)
    consolidated = rnd.get("consolidated")
    if consolidated is None:
        _fail(f"round {rnd['n']} is not consolidated yet (run consolidate first)")
    snapshot = copy.deepcopy({f["id"]: f for f in data["findings"]})
    obj = _fallback_object(consolidated) if args.fallback else _verified_object(ctx, consolidated, snapshot)
    result = _reconcile(data, obj, snapshot, rnd["n"])
    del rnd["consolidated"]
    rnd.update({"added": True, "verify_mode": obj["mode"], "effects": _effects(result)})
    save(ctx.path, data)
    return {**result, "verify_mode": obj["mode"], **_triaged(ctx, data)}
