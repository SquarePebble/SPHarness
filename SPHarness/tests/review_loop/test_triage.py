"""``triage`` and ``close-round``: the bucket of each finding, its default decision, the end of a round."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_NAMES
from SPHarness.tests.review_loop._ledger import (
    ACCEPTED_1,
    BEFORE_3,
    ISSUE,
    LEDGER_REL,
    USER_REJECTED_1,
    Ledger,
    _asked,
    _check,
    _commit,
    _empty_rounds,
    _entry,
    _finding,
    _git,
    _obj,
    _t_challenged_follow_up,
)

# ---------------------------------------------------------------------------
# close-round
# ---------------------------------------------------------------------------


def test_close_round_open_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(), _asked("C-2")]))
    led.set("F-001", "accepted")
    out = led.fail("close-round")
    assert out["open"] == ["F-002"]


def test_close_round_commits_the_ledger_alone(led: Ledger) -> None:
    assert led.ok("close-round")["committed"] is False  # no ledger yet: nothing to commit
    led.start()
    led.add(_obj([_asked()]))
    led.set("F-001", "accepted")
    (led.repo / "a.py").write_text("a fix in progress\n", encoding="utf-8")
    out = led.ok("close-round")
    assert (out["round"], out["committed"], out["next"]["action"]) == (1, True, "fix-then-review")
    assert _git(led.repo, "log", "-1", "--format=%s") == SAMPLE_NAMES.subject(ISSUE, "review round 1")
    assert _git(led.repo, "show", "--name-only", "--format=", "HEAD") == LEDGER_REL
    assert _git(led.repo, "status", "--porcelain") == "M a.py"  # the fix in progress is left alone
    assert led.ok("close-round")["committed"] is False


# ---------------------------------------------------------------------------
# Triage
# ---------------------------------------------------------------------------


def _t_must_fix(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))


def _t_should_fix_round_2(led: Ledger) -> None:
    _empty_rounds(led, 1)
    led.start()
    led.add(_obj([_finding(severity="should-fix")]))


def _t_nice(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(severity="nice-to-have")]))


def _t_refuted(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(severity="should-fix", verdict="REFUTED")]))


def _t_needs_user(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(needs_user=True, note="two fixes differ: A or B")]))


def _t_reopened_needs_user(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(_obj([_finding(kind="REOPENS", ref="F-001", needs_user=True)], [_check("F-001")]))


def _t_challenged(led: Ledger) -> None:
    led.load(USER_REJECTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")]))


def _t_flip_flop(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")], [_check("F-001")]))


def _t_needs_user_challenged(led: Ledger) -> None:
    led.load(USER_REJECTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", needs_user=True)]))


def _t_needs_user_flip_flop(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", needs_user=True)], [_check("F-001")]))


def _t_fallback(severity: str, round_n: int = 1) -> Callable[[Ledger], None]:
    """The verifier gave no answer in round ``round_n``: one finding recorded unverified."""

    def build(led: Ledger) -> None:
        _empty_rounds(led, round_n - 1)
        led.start()
        led.unverified(_entry("a title", severity=severity))

    return build


def _t_round_3(severity: str) -> Callable[[Ledger], None]:
    def build(led: Ledger) -> None:
        _empty_rounds(led, 2)
        led.start()
        led.add(_obj([_finding(severity=severity)]))

    return build


def _t_round_3_reopened_should_fix(led: Ledger) -> None:
    """A fix accepted by default, which nobody chose, is still missing."""
    _empty_rounds(led, 1)
    led.triaged(_obj([_finding(severity="should-fix")]))
    _commit(led.repo, "a.py", "fix\n")
    led.start()
    led.add(_obj([], [_check("F-001", "STILL-PRESENT")]))


def _t_round_3_refuted_should_fix(led: Ledger) -> None:
    _empty_rounds(led, 2)
    led.start()
    led.add(_obj([_finding(severity="should-fix", verdict="REFUTED")]))


def _t_needs_user_in(round_n: int, severity: str) -> Callable[[Ledger], None]:
    """A finding that carries a question (``needs_user``), reported in round ``round_n``."""

    def build(led: Ledger) -> None:
        _empty_rounds(led, round_n - 1)
        led.start()
        led.add(_obj([_finding(severity=severity, needs_user=True, note="two fixes differ: A or B")]))

    return build


def _t_flip_flop_in(round_n: int, severity: str) -> Callable[[Ledger], None]:
    """Round ``round_n`` undoes a finding accepted and fixed one round earlier: the new finding is the flip-flop."""

    def build(led: Ledger) -> None:
        if round_n == 2:
            led.load(ACCEPTED_1)
        else:
            led.load(BEFORE_3)
            _commit(led.repo, "a.py", "two\n")
        led.start()
        led.add(_obj([_finding(severity=severity, kind="FLIP-FLOP", ref="F-001")], [_check("F-001")]))

    return build


_SKIPPED = ("rejected", "default-skip", "default-skip: skip")
_FOLLOW_UP = ("rejected", "default-skip", "default-skip: follow-up")


def _t_grave_in(round_n: int, severity: str = "should-fix", **kw: Any) -> Callable[[Ledger], None]:
    """A ``PLAUSIBLE`` finding the verifier says would be must-fix if true, reported in round ``round_n``."""

    def build(led: Ledger) -> None:
        _empty_rounds(led, round_n - 1)
        led.start()
        led.add(_obj([{**_finding(severity=severity, verdict="PLAUSIBLE", **kw), "grave_if_true": True}]))

    return build


# case → (builder, finding ID, bucket, decision): decision is ("user", recommended) or (to, by, history note).
_TRIAGE_CASES: dict[str, tuple[Callable[[Ledger], None], str, str, tuple[str, ...]]] = {
    "must-fix": (_t_must_fix, "F-001", "Blocking", ("accepted", "auto", "auto: fix")),
    "should-fix-round-2": (_t_should_fix_round_2, "F-001", "Blocking", ("accepted", "auto", "auto: fix")),
    "nice-to-have": (_t_nice, "F-001", "Nice-to-have", _SKIPPED),
    "refuted": (_t_refuted, "F-001", "Dropped by verifier", ("rejected", "verifier", "verifier: skip")),
    "needs-user": (_t_needs_user, "F-001", "Discuss", ("user", "fix")),
    "reopened-needs-user": (_t_reopened_needs_user, "F-001", "Discuss", ("user", "fix")),
    "challenged": (_t_challenged, "F-001", "FLIP-FLOP", ("user", "skip")),
    "flip-flop": (_t_flip_flop, "F-002", "FLIP-FLOP", ("user", "skip")),
    # Still the user's (Discuss outranks FLIP-FLOP), but the recommended
    # option keeps the earlier decision, as for any flip-flop.
    "needs-user-outranks-flip-flop": (_t_needs_user_flip_flop, "F-002", "Discuss", ("user", "skip")),
    "needs-user-outranks-challenged": (_t_needs_user_challenged, "F-001", "Discuss", ("user", "skip")),
    # Keeping an earlier follow-up decision is "follow-up", not "skip".
    "challenged-follow-up": (_t_challenged_follow_up(False), "F-001", "FLIP-FLOP", ("user", "follow-up")),
    "needs-user-challenged-follow-up": (_t_challenged_follow_up(True), "F-001", "Discuss", ("user", "follow-up")),
    "fallback-must-fix": (_t_fallback("must-fix"), "F-001", "Unverified", ("user", "fix")),
    "fallback-should-fix": (_t_fallback("should-fix"), "F-001", "Unverified", ("user", "skip")),
    "fallback-nice-to-have": (_t_fallback("nice-to-have"), "F-001", "Nice-to-have", _SKIPPED),
    "round-3-should-fix-new": (_t_round_3("should-fix"), "F-001", "Late should-fix", _FOLLOW_UP),
    "round-3-should-fix-reopened": (_t_round_3_reopened_should_fix, "F-001", "Late should-fix", _FOLLOW_UP),
    "round-3-must-fix": (_t_round_3("must-fix"), "F-001", "Blocking", ("accepted", "auto", "auto: fix")),
    "round-3-refuted-should-fix": (
        _t_round_3_refuted_should_fix,
        "F-001",
        "Dropped by verifier",
        ("rejected", "verifier", "verifier: skip"),
    ),
    # A question, a flip-flop, a challenge or an unverified round reaches the user
    # only for a must-fix, or for a should-fix in rounds 1 and 2; a nice-to-have that
    # carries a question is never asked, at any round — it is skipped by default.
    "needs-user-nice-to-have": (_t_needs_user_in(1, "nice-to-have"), "F-001", "Nice-to-have", _SKIPPED),
    "round-2-needs-user-should-fix": (_t_needs_user_in(2, "should-fix"), "F-001", "Discuss", ("user", "fix")),
    "round-3-needs-user-must-fix": (_t_needs_user_in(3, "must-fix"), "F-001", "Discuss", ("user", "fix")),
    "flip-flop-nice-to-have": (_t_flip_flop_in(2, "nice-to-have"), "F-002", "Nice-to-have", _SKIPPED),
    "round-2-flip-flop-should-fix": (_t_flip_flop_in(2, "should-fix"), "F-002", "FLIP-FLOP", ("user", "skip")),
    "round-3-flip-flop-must-fix": (_t_flip_flop_in(3, "must-fix"), "F-002", "FLIP-FLOP", ("user", "skip")),
    "round-3-fallback-must-fix": (_t_fallback("must-fix", 3), "F-001", "Unverified", ("user", "fix")),
    # A grave finding that cannot be proven goes to the user at any round — it is neither fixed by
    # default (rounds 1-2) nor skipped as a late should-fix (round 3 on).
    "grave-if-true-round-1": (_t_grave_in(1), "F-001", "Grave if true", ("user", "fix")),
    "grave-if-true-round-3": (_t_grave_in(3), "F-001", "Grave if true", ("user", "fix")),
    "grave-if-true-round-1-with-a-question": (_t_grave_in(1, needs_user=True), "F-001", "Discuss", ("user", "fix")),
    # A nice-to-have question is no longer asked, but grave if true it still reaches the user.
    "grave-if-true-round-1-nice-to-have-with-a-question": (
        _t_grave_in(1, severity="nice-to-have", needs_user=True),
        "F-001",
        "Grave if true",
        ("user", "fix"),
    ),
}


@pytest.mark.parametrize("case", sorted(_TRIAGE_CASES))
def test_triage_buckets(led: Ledger, case: str) -> None:
    """The first match wins: one case per bucket and per outranking pair."""
    build, fid, bucket, decision = _TRIAGE_CASES[case]
    build(led)
    out = led.recorded  # ``add`` does what ``triage`` does
    assert out["round"] == led.data()["rounds"][-1]["n"]
    f = led.finding(fid)
    if decision[0] == "user":
        assert out["applied"] == []
        assert out["user"] == [
            {
                "id": fid,
                "bucket": bucket,
                "severity": f["severity"],
                "title": "a title",
                "note": f["note"],
                "verdict": f["verdict"],
                "recommended": decision[1],
                "where": f["where"],
            }
        ]
        assert (f["state"], out["next"]) == ("open", None)
        assert led.ok("triage") == {key: out[key] for key in ("round", "applied", "user", "settled", "next")}
        return
    to, by, note = decision
    assert out["applied"] == [{"id": fid, "bucket": bucket, "to": to, "by": by}]
    assert (out["user"], out["settled"]) == ([], [])
    assert (f["state"], f["decided_round"]) == (to, out["round"])
    assert f["rejected_by"] == (by if to == "rejected" else None)
    assert f["history"][-1]["note"] == note


def test_triage_mixed_round_decides_only_the_automatic_buckets(led: Ledger) -> None:
    led.start()
    out = led.add(
        _obj(
            [
                _finding("C-1"),
                _finding("C-2", needs_user=True),
                _finding("C-3", severity="nice-to-have"),
                _finding("C-4", severity="should-fix", verdict="REFUTED"),
            ]
        )
    )
    assert [(a["id"], a["bucket"]) for a in out["applied"]] == [
        ("F-001", "Blocking"),
        ("F-003", "Nice-to-have"),
        ("F-004", "Dropped by verifier"),
    ]
    assert [u["id"] for u in out["user"]] == ["F-002"]
    assert led.fail("close-round")["open"] == ["F-002"]
    led.set("F-002", "rejected", "user")  # the user's "skip"
    led.ok("close-round")


def test_triage_idempotent(led: Ledger) -> None:
    led.start()
    first = led.add(_obj([_finding("C-1"), _finding("C-2", needs_user=True)]))
    saved = led.path.read_text(encoding="utf-8")
    again = led.ok("triage")
    assert led.path.read_text(encoding="utf-8") == saved
    assert again == {"round": 1, "applied": [], "user": first["user"], "settled": [], "next": None}
    led.set("F-002", "accepted")
    led.commit_ledger()
    committed = led.path.read_text(encoding="utf-8")
    out = led.ok("triage")  # a finished round: nothing to do
    assert (out["applied"], out["user"], out["next"]["action"]) == ([], [], "fix-then-review")
    assert led.path.read_text(encoding="utf-8") == committed
    assert _git(led.repo, "status", "--porcelain") == ""


def test_triage_requires_added_round(led: Ledger) -> None:
    assert "triage" in led.fail("triage")["error"]  # no round at all
    assert not led.path.exists()
    led.start()
    before = led.path.read_text(encoding="utf-8")
    led.fail("triage")  # started, not added
    assert led.path.read_text(encoding="utf-8") == before


def test_triage_decides_a_committed_unfinished_round(led: Ledger) -> None:
    """next-round rule 4 routes a committed round with open findings here."""
    led.start()
    led.add(_obj([_asked()]))
    data = led.data()
    data["findings"][0]["needs_user"] = False  # as recorded by a harness whose ``add`` applied no default
    led.write(data)
    led.commit_ledger()
    assert led.next()["action"] == "triage"
    assert led.ok("triage")["applied"][0]["to"] == "accepted"
    assert led.next()["action"] == "fix-then-review"
