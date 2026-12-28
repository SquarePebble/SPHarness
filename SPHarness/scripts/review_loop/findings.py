"""What the record says of a finding or of the loop, read from its data alone."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from .store import LedgerError

SEVERITIES = ("must-fix", "should-fix", "nice-to-have")
_SEV_RANK = {"nice-to-have": 0, "should-fix": 1, "must-fix": 2}
AUTO = "auto"
MAX_REVIEW_ROUNDS = 4
# The last round of a factory task: round 1, then the check of its must-fix fixes.
FACTORY_ROUNDS = 2
# A breach of a principle of the project (``docs/product/principles.md``), told by the start of its title as a
# pre-existing bug and an altitude finding are. The case and the spacing are free: a guard is not lost to a typo.
_BREACH_RE = re.compile(r"\s*(\[discuss\]\s*)?principle\s*:", re.IGNORECASE)
_KEEP_BREACH = "keep it: the principle is knowingly broken here"
_LIVE = ("accepted", "resolved")


def _factory(data: dict[str, Any]) -> bool:
    """The ledger's recorded lane is a factory one; a ledger without a lane follows the product rules."""
    lane = data.get("lane")
    return isinstance(lane, str) and lane.endswith("-factory")


def _accepted_must_fix(data: dict[str, Any], n: int) -> bool:
    """Round ``n`` accepted a must-fix that is still waiting for its fix (or its check)."""
    return any(
        f["state"] == "accepted" and f["decided_round"] == n and f["severity"] == "must-fix" for f in data["findings"]
    )


def _is_breach(title: str) -> bool:
    """Whether a finding with this title reports a breach of a principle."""
    return _BREACH_RE.match(title) is not None


def _effective(el: dict[str, Any]) -> str:
    """The final severity: the verifier's ``graded``; the reported one in a fallback round."""
    return el.get("graded") or el["severity"]


def _asks(el: dict[str, Any]) -> bool:
    """Whether the verified finding ``el`` carries a question for the user."""
    return bool(el.get("needs_user") or el.get("grave_if_true"))


def _question_of(f: dict[str, Any]) -> dict[str, Any]:
    """The question that ``f`` carries, to be set aside: its text, its two flags, and the verdict that ``grave_if_true``
    goes with. The choice that a settled finding states is one too: the user answers it by changing it."""
    return {
        "needs_user": bool(f.get("needs_user") or f.get("settled")),
        "grave_if_true": bool(f.get("grave_if_true")),
        "note": f["note"],
        "verdict": f["verdict"],
    }


def _newer_question(f: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """The question that ``f`` carries, to be set aside in the place of the ``old`` one, on the same defect. One that was
    grave if true leaves its mark, with the verdict that goes with it: the fix is still a serious one."""
    question = _question_of(f)
    if old and old["grave_if_true"] and not question["grave_if_true"]:
        question.update(grave_if_true=True, verdict=old["verdict"])
    return question


def _can_be_asked(severity: str, n: int, lifted: bool) -> bool:
    """Whether a question on a finding of this ``severity`` is asked in round ``n``: from ``LATE_ROUND`` on, on a
    ``must-fix`` only, unless that limit is ``lifted``."""
    return severity == "must-fix" or (severity == "should-fix" and n < LATE_ROUND) or lifted


def _settled_without_asking(f: dict[str, Any]) -> bool:
    """Whether ``f`` is in the settled list: the verifier settled a choice, and the triage default fixed it.

    The user's own decision takes it out: ``set`` clears the flag, which only a new choice of the verifier sets again.
    """
    if not f.get("settled") or f["state"] not in _LIVE:
        return False
    decision = _decision(f)
    return decision is not None and decision["note"].partition(": ")[0] == AUTO


def _settled_list(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What was settled without asking among ``findings``, as ``triage`` and ``finish`` print it."""
    return [{key: f[key] for key in ("id", "title", "where", "note")} for f in findings if _settled_without_asking(f)]


def _is_closed(data: dict[str, Any]) -> bool:
    """Whether a decision closed the loop on its last round, or before any round (``0``)."""
    closed = data.get("closed")
    return isinstance(closed, dict) and bool(closed.get("round") == _last_round(data))


def _last_round(data: dict[str, Any]) -> int:
    """The number of the last round, ``0`` with none."""
    return int(data["rounds"][-1]["n"]) if data["rounds"] else 0


# The note of the default that makes again a fix that the user chose: ``_choice_to_fix`` reads the choice through it.
_AGREED = "the fix already chosen"
LATE_ROUND = 3


def _is_fixed(f: dict[str, Any]) -> bool:
    """Whether the agent named the accepted finding ``f`` as fixed (``--fixed``, of ``close-round`` or of ``cap``). The
    name holds until the finding is decided again: a check found it still there, or the user changed it (``set``)."""
    return bool(f.get("fixed_round", -1) >= f["decided_round"])


def _left_at_stop(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The findings that a stop of the loop leaves unfixed: every one still accepted that nobody named as fixed, of the
    last round or of an earlier one that no review checked."""
    return [f for f in data["findings"] if f["state"] == "accepted" and not _is_fixed(f)]


FOLLOWUP_OUTCOMES = ("filed", "dropped")


def _followups(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The ledger's ``followups`` records; ``[]`` when absent, exit 2 when malformed.

    A record is ``{"keys", "outcome": "filed", "issue", "title"}``, final,
    or ``{"keys", "outcome": "dropped", "reason"}``, which holds for a
    finding until the user decides it again (``set``).
    """
    records = data.get("followups", [])
    ok = isinstance(records, list) and all(
        isinstance(r, dict)
        and isinstance(r.get("keys"), list)
        and all(isinstance(k, str) for k in r["keys"])
        and r.get("outcome") in FOLLOWUP_OUTCOMES
        for r in records
    )
    if not ok:
        raise LedgerError(2, "corrupt ledger: followups must be a list of records with keys and an outcome")
    return records


# The note of a user rejection kept for a follow-up (``set --followup``).
_FOLLOWUP_NOTE = "left for a follow-up"
# How a note says that the answer is not the user's, but the one of the session that leads the phase
# (``SPHarness/docs/led-phase.md``).
_ORCHESTRATORS = "orchestrator's answer:"


def _by_the_orchestrator(note: str | None) -> bool:
    return note is not None and note.startswith(_ORCHESTRATORS)


def _who_and_why(note: str | None) -> tuple[str, str]:
    """Who gave the answer that ``cap`` recorded with ``note``, and their reason, ``""`` without one."""
    who = "orchestrator" if _by_the_orchestrator(note) else "user"
    return who, (note or "").removeprefix(_ORCHESTRATORS).strip()


def _followup_note(note: str | None) -> str:
    """The note that ``set --followup`` writes: its own, after the orchestrator's ``note`` when there is one."""
    return _FOLLOWUP_NOTE if note is None else f"{note} — {_FOLLOWUP_NOTE}"


def _is_decision(entry: dict[str, Any]) -> bool:
    return entry.get("from") == "open" and entry.get("to") in ("accepted", "rejected")


def _decisions(f: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """The finding's decision entries (``open`` → ``accepted`` / ``rejected``), newest first."""
    for entry in reversed(f["history"]):
        if _is_decision(entry):
            yield entry


def _decision(f: dict[str, Any]) -> dict[str, Any] | None:
    """The finding's latest decision entry (``open`` → ``accepted`` / ``rejected``)."""
    return next(_decisions(f), None)


# The entry, in the history of a finding, of the stop that left it unfixed.
_LEFT = "left unfixed: the loop stopped"


def _left_since(f: dict[str, Any]) -> bool:
    """Whether a stop of the loop left ``f`` unfixed after its latest decision."""
    last = next((e for e in reversed(f["history"]) if _is_decision(e) or e["note"] == _LEFT), None)
    return last is not None and last["note"] == _LEFT


def _choice_to_fix(f: dict[str, Any]) -> str | None:
    """The note of the user's choice to fix ``f``; ``None`` when its latest decision is not that choice, or when the loop
    was stopped since, with the finding unfixed.

    Read through the defaults that made the same fix again (``_AGREED``), and through no other: the fix of another
    defect, accepted by default since, is not the one that the user chose.
    """
    entry = next((e for e in _decisions(f) if e["note"] != f"{AUTO}: {_AGREED}"), None)
    if entry is None or entry["to"] != "accepted" or _left_since(f):
        return None
    by, _, note = entry["note"].partition(": ")
    return str(note) if by == "user" else None


def _option(f: dict[str, Any]) -> str | None:
    """The option that the user chose for the fix of ``f``, with the orchestrator's reason when the choice is its;
    ``None`` when there is none, a "fix" that names no option included."""
    note = _choice_to_fix(f)
    if note is None:
        return None
    text = _who_and_why(note)[1]
    named = text.partition(" — ")[0] if _by_the_orchestrator(note) else text  # its form: the option — the reason
    return None if named.lower() in ("fix", "fix here") else text


def _decision_by_someone(f: dict[str, Any]) -> dict[str, Any] | None:
    """The finding's latest decision that is not a ``default-skip``.

    The walk skips the ``default-skip`` decisions, and only them: a triage
    default that rejects a re-raise of the finding confirms the decision
    taken before it, while a later decision by the user or the verifier
    replaces it.
    """
    return next((e for e in _decisions(f) if e["note"].partition(": ")[0] != "default-skip"), None)


def _rejected_by_the_user(f: dict[str, Any]) -> bool:
    """Whether the finding's last decision by someone is the user's rejection — a re-raise of it is a flip-flop."""
    entry = _decision_by_someone(f)
    return entry is not None and entry["to"] == "rejected" and entry["note"].partition(": ")[0] == "user"


def _left_for_a_follow_up(f: dict[str, Any]) -> bool:
    """Whether the finding's last decision by someone is a user rejection kept for a follow-up.

    A later "skip" or "fix" by the user ends it. The ``late-should-fix``
    source of ``_left_behind`` still reads the latest decision.
    """
    entry = _decision_by_someone(f)
    if entry is None:
        return False
    by, _, note = entry["note"].partition(": ")
    if by != "user":
        return False
    return note == _FOLLOWUP_NOTE or (_by_the_orchestrator(note) and note.endswith(f" — {_FOLLOWUP_NOTE}"))
