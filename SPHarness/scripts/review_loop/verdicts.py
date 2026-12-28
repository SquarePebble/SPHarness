"""The validation of the verifier's answer."""

from __future__ import annotations

from typing import Any

from .findings import SEVERITIES, _choice_to_fix, _is_breach, _rejected_by_the_user
from .store import _fail

VERDICTS = ("CONFIRMED", "PLAUSIBLE", "REFUTED")
RELATION_KINDS = ("NEW", "DUPLICATE", "REOPENS", "FLIP-FLOP")
CHECK_STATUSES = ("RESOLVED", "STILL-PRESENT")
# Reviewers whose findings are about the story or the PR, or about a written
# rule or the existing code, not a runtime input.
SCENARIO_EXEMPT = frozenset({"sph-review-acceptance-auditor", "sph-review-regression-proof", "sph-review-fit-auditor"})
_TOP_KEYS = frozenset({"mode", "checks", "findings"})
_TOP_OPTIONAL = frozenset({"dropped"})
_CHECK_KEYS = frozenset({"ref", "status", "evidence"})
_CONSOLIDATED_KEYS = ("key", "source", "severity", "where", "title")
_FINDING_KEYS = frozenset({*_CONSOLIDATED_KEYS, "verdict", "graded", "evidence", "reproduces_when", "relation", "note"})
_FINDING_OPTIONAL = frozenset({"needs_user", "grave_if_true", "settled"})
_RELATION_KEYS = frozenset({"kind", "ref"})


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            _fail("duplicate key", key=key)
        out[key] = value
    return out


def _keys(obj: Any, allowed: frozenset[str], where: str, optional: frozenset[str] = frozenset()) -> None:
    if not isinstance(obj, dict):
        _fail(f"{where}: expected an object")
    missing = sorted(allowed - obj.keys())
    if missing:
        _fail(f"{where}: missing key", key=missing[0])
    unknown = sorted(obj.keys() - allowed - optional)
    if unknown:
        _fail(f"{where}: unknown key", key=unknown[0])


def _enum(value: Any, allowed: tuple[str, ...], where: str, key: str, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or value not in allowed:
        _fail(f"{where}: bad value for {key}", key=key, value=value)


def _text(value: Any, where: str, key: str, nullable: bool = False) -> None:
    if value is None and nullable:
        return
    if not isinstance(value, str) or not value.strip():
        _fail(f"{where}: {key} must be a non-empty string", key=key)


def _validate(obj: Any, snapshot: dict[str, dict[str, Any]], keys: list[str]) -> None:
    """Refuse the verifier's answer ``obj`` when anything in it is wrong; the fallback object is never read here."""
    _keys(obj, _TOP_KEYS, "object", _TOP_OPTIONAL)
    _enum(obj["mode"], ("verified",), "object", "mode")
    for key in ("checks", "findings"):
        if not isinstance(obj[key], list):
            _fail(f"object: {key} must be a list", key=key)
    dropped = obj.get("dropped", [])
    if not isinstance(dropped, list) or not all(isinstance(d, str) and d.strip() for d in dropped):
        _fail("object: dropped must be a list of non-empty strings", key="dropped")
    if dropped:
        _fail("consolidation dropped findings", dropped=dropped)
    accepted = {fid for fid, f in snapshot.items() if f["state"] == "accepted"}
    seen_refs: set[str] = set()
    for i, check in enumerate(obj["checks"]):
        where = f"checks[{i}]"
        _keys(check, _CHECK_KEYS, where)
        _text(check["ref"], where, "ref")
        if check["ref"] not in accepted:
            _fail(f"{where}: ref is not an accepted finding", key="ref", id=check["ref"])
        if check["ref"] in seen_refs:
            _fail(f"{where}: duplicate check ref", key="ref", id=check["ref"])
        seen_refs.add(check["ref"])
        _enum(check["status"], CHECK_STATUSES, where, "status")
        _text(check["evidence"], where, "evidence")
    if seen_refs != accepted:
        _fail("checks must cover every accepted finding", key="checks", missing=sorted(accepted - seen_refs))
    seen_keys: set[str] = set()
    for i, f in enumerate(obj["findings"]):
        where = f"findings[{i}]"
        _keys(f, _FINDING_KEYS, where, _FINDING_OPTIONAL)
        for key in ("key", "source", "where", "title"):
            _text(f[key], where, key)
        if f["key"] in seen_keys:
            _fail(f"{where}: duplicate finding key", key="key", value=f["key"])
        seen_keys.add(f["key"])
        _enum(f["severity"], SEVERITIES, where, "severity")
        _enum(f["verdict"], VERDICTS, where, "verdict", nullable=True)
        for key in ("evidence", "reproduces_when", "note"):
            _text(f[key], where, key, nullable=True)
        _enum(f["graded"], SEVERITIES, where, "graded")
        needs_user = f.get("needs_user", False)
        for key in _FINDING_OPTIONAL:
            if not isinstance(f.get(key, False), bool):
                _fail(f"{where}: {key} must be a boolean", key=key)
        if f.get("grave_if_true") and f["verdict"] != "PLAUSIBLE":
            _fail(f"{where}: grave_if_true is for a PLAUSIBLE finding only", key="grave_if_true")
        if f.get("settled") and f["note"] is None:
            _fail(f"{where}: a settled finding needs a note: the choice and its alternative", key="settled")
        rel = f["relation"]
        _keys(rel, _RELATION_KEYS, f"{where}.relation")
        _enum(rel["kind"], RELATION_KINDS, f"{where}.relation", "kind")
        if rel["kind"] != "NEW":
            _text(rel["ref"], f"{where}.relation", "ref")
        verified = f["verdict"] is not None
        if verified != (f["evidence"] is not None):
            _fail(f"{where}: evidence must be non-null iff verdict is non-null", key="evidence")
        if f["verdict"] == "REFUTED" and rel["kind"] in ("REOPENS", "FLIP-FLOP"):
            _fail(f"{where}: a REFUTED finding can only relate NEW or DUPLICATE", key="relation")
        if f["verdict"] == "REFUTED" and needs_user:
            _fail(f"{where}: a REFUTED finding cannot need the user", key="needs_user")
        _validate_graded(f, where, verified, snapshot, _still_present(obj))
    if seen_keys != set(keys):
        _fail(
            "findings must cover every consolidated key exactly once",
            key="keys",
            missing=sorted(set(keys) - seen_keys),
            extra=sorted(seen_keys - set(keys)),
        )


def _still_present(obj: dict[str, Any]) -> list[str]:
    """The findings whose fix the checks of the verifier's answer ``obj`` find missing."""
    return [check["ref"] for check in obj["checks"] if check["status"] == "STILL-PRESENT"]


def _answered_already(f: dict[str, Any], snapshot: dict[str, dict[str, Any]], still_present: list[str]) -> bool:
    """Whether ``f`` reports again a fix that the user chose and that the check of this round finds missing."""
    target = snapshot.get(f["relation"]["ref"])
    return (
        f["relation"]["kind"] == "REOPENS"
        and target is not None
        and target["id"] in still_present
        and _choice_to_fix(target) is not None
    )


def _validate_breach(
    f: dict[str, Any], where: str, snapshot: dict[str, dict[str, Any]], still_present: list[str]
) -> None:
    """A breach of a principle is the user's decision: refuse an answer that would settle it without asking them.

    It relates only to a finding about the same breach: behind another one
    it would be suppressed, or asked without the principle. Nor is it the
    repeat of a breach that was rejected with no answer of the user. A
    breach that the user chose to fix, reported again because that fix is
    missing, needs no question: they answered it.
    """
    if f.get("settled"):
        _fail(f"{where}: a breach of a principle is never settled without the user", key="settled")
    if f["verdict"] is None:
        _fail(f"{where}: a breach of a principle needs a verdict", key="verdict")
    if f["verdict"] == "CONFIRMED" and f["graded"] != "must-fix":
        _fail(f"{where}: a confirmed breach of a principle must be graded must-fix", key="graded")
    answered = _answered_already(f, snapshot, still_present)
    if f["verdict"] == "CONFIRMED" and not f.get("needs_user") and not answered:
        _fail(f"{where}: a confirmed breach of a principle needs needs_user: true", key="needs_user")
    if f["verdict"] == "PLAUSIBLE" and not f.get("grave_if_true") and not answered:
        _fail(f"{where}: a plausible breach of a principle needs grave_if_true: true", key="grave_if_true")
    kind, target = f["relation"]["kind"], snapshot.get(f["relation"]["ref"])
    if f["verdict"] == "REFUTED" or kind == "NEW" or target is None:
        return
    if not _is_breach(target["title"]):
        _fail(f"{where}: a breach of a principle is NEW: {target['id']} is not about a principle", key="relation")
    if kind == "DUPLICATE" and target["state"] == "rejected" and not _rejected_by_the_user(target):
        _fail(f"{where}: a breach of a principle is NEW: the user never answered {target['id']}", key="relation")


def _validate_graded(
    f: dict[str, Any], where: str, verified: bool, snapshot: dict[str, dict[str, Any]], still_present: list[str]
) -> None:
    """The severity-grid rules of a verified finding (the grid itself is the verifier's)."""
    breach = _is_breach(f["title"])
    if breach:
        _validate_breach(f, where, snapshot, still_present)
    sev, graded = f["severity"], f["graded"]
    if not verified and (sev != "nice-to-have" or graded != "nice-to-have"):
        _fail(f"{where}: a must/should finding needs a verdict", key="verdict")
    if graded == "must-fix" and f["verdict"] != "CONFIRMED":
        _fail(f"{where}: must-fix requires the verdict CONFIRMED", key="graded")
    exempt = breach or f["source"] in SCENARIO_EXEMPT
    if f["reproduces_when"] is None and graded != "nice-to-have" and not exempt:
        _fail(f"{where}: a finding without reproduces_when must be graded nice-to-have", key="graded")
