"""What a finding of the verifier's answer becomes: the transitions, the relations, the superseded findings, and that no
report, question or verdict is lost.
"""

from __future__ import annotations

from typing import Any

import pytest

from SPHarness.tests.review_loop._ledger import (
    _STILL,
    ACCEPTED_1,
    EMPTY_1,
    REJECTED_BY_DEFAULT,
    RESOLVED_2,
    SETTLED_1,
    SUPERSEDED,
    USER_REJECTED_1,
    Ledger,
    _asked,
    _change,
    _check,
    _commit,
    _empty_rounds,
    _finding,
    _grave,
    _head,
    _obj,
    _option_b_missing_in,
    _reopens,
)

# ---------------------------------------------------------------------------
# Transition table — one test per row
# ---------------------------------------------------------------------------


def test_transition_new_creates_open(led: Ledger) -> None:
    led.start()
    out = led.add(_obj([_asked()]))
    assert out["findings"] == {"C-1": {"id": "F-001", "effect": "new"}}
    f = led.finding("F-001")
    assert f["state"] == "open"
    assert f["relation"] is None
    assert f["history"] == [{"round": 1, "from": None, "to": "open", "note": "added"}]


def test_transition_flipflop_a_creates_new_open_finding(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")], [_check("F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-002", "effect": "flip-flop"}
    assert led.finding("F-002")["relation"] == {"kind": "FLIP-FLOP", "ref": "F-001"}
    assert led.finding("F-002")["state"] == "open"


def test_transition_open_to_accepted(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    out = led.set("F-001", "accepted")
    assert out == {"id": "F-001", "state": "accepted", "superseded": None}
    f = led.finding("F-001")
    assert f["state"] == "accepted"
    assert f["decided_round"] == 1
    assert f["history"][-1] == {"round": 1, "from": "open", "to": "accepted", "note": "user: fix"}


def test_transition_open_to_rejected(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "rejected", "user", note="not worth it")
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"], f["decided_round"]) == ("rejected", "user", 1)
    assert f["history"][-1]["note"] == "user: not worth it"


def test_transition_accepted_to_resolved_on_check(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([], [_check("F-001")]))
    assert (out["findings"], out["checks"]) == ({}, {"F-001": "resolved"})  # a round of checks alone
    assert led.finding("F-001")["state"] == "resolved"
    assert led.data()["rounds"][-1]["effects"] == {"F-001": "resolved"}


def test_transition_accepted_to_open_on_still_present(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([], [_check("F-001", "STILL-PRESENT")]))
    assert out["checks"] == {"F-001": "reopened"}
    reopened, decided = led.finding("F-001")["history"][-2:]
    assert (reopened["from"], reopened["to"]) == ("accepted", "open")
    assert (decided["from"], decided["to"]) == ("open", "accepted")  # the fix that the user chose, to be made again


def test_transition_accepted_to_open_on_reopens(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([_asked(kind="REOPENS", ref="F-001", where="a.py:9")], [_check("F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "reopened"}
    f = led.finding("F-001")
    assert f["state"] == "open"
    assert f["where"] == "a.py:9"  # re-targeted to the new report
    reopen = next(h for h in f["history"] if h["round"] == 2 and h["to"] == "open")
    assert reopen["from"] == "accepted"
    assert '"where": "a.py:1"' in reopen["note"]  # previous values kept in history


def test_transition_resolved_to_open_on_reopens(led: Ledger) -> None:
    led.load(RESOLVED_2)
    _commit(led.repo, "a.py", "three\n")
    led.start()
    out = led.add(_obj([_asked(kind="REOPENS", ref="F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "reopened"}
    assert led.finding("F-001")["state"] == "open"
    assert led.finding("F-001")["history"][-1]["from"] == "resolved"


def test_transition_rejected_by_user_to_open_on_challenge(led: Ledger) -> None:
    led.load(USER_REJECTED_1)
    led.start()
    out = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", severity="should-fix")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "challenged"}
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"]) == ("open", None)
    assert f["severity"] == "should-fix"


@pytest.mark.parametrize("prior", ["accepted", "resolved"])
def test_transition_to_superseded_when_flipflop_accepted(led: Ledger, prior: str) -> None:
    led.load(ACCEPTED_1)
    checks = [_check("F-001", "RESOLVED")] if prior == "resolved" else [_check("F-001", "STILL-PRESENT")]
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")], checks))
    if prior == "accepted":
        led.set("F-001", "accepted")
    out = led.set("F-002", "accepted")
    assert out["superseded"] == "F-001"
    f = led.finding("F-001")
    assert f["state"] == "superseded"
    assert f["history"][-1] == {"round": 2, "from": prior, "to": "superseded", "note": "superseded by F-002"}


def test_auto_supersede_is_noop_when_already_superseded(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(
        _obj(
            [_finding("C-1", kind="FLIP-FLOP", ref="F-001"), _finding("C-2", kind="FLIP-FLOP", ref="F-001")],
            [_check("F-001")],
        )
    )
    assert led.set("F-002", "accepted")["superseded"] == "F-001"
    history_len = len(led.finding("F-001")["history"])
    assert led.set("F-003", "accepted")["superseded"] is None
    assert led.finding("F-001")["state"] == "superseded"
    assert len(led.finding("F-001")["history"]) == history_len


# ---------------------------------------------------------------------------
# Forbidden classes
# ---------------------------------------------------------------------------


def test_set_to_state_outside_table_is_rejected(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))
    out = led.fail("set", "--id", "F-001", "--to", "resolved")
    assert out["error"].startswith("usage:")
    assert led.finding("F-001")["state"] == "open"


def test_set_rejected_without_by_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    assert "--by" in led.fail("set", "--id", "F-001", "--to", "rejected")["error"]


def test_set_records_no_default_decision(led: Ledger) -> None:
    """``default-skip`` and ``verifier`` are the triage's: by hand, only the user's decision is recorded."""
    led.start()
    led.add(_obj([_asked()]))
    led.fail("set", "--id", "F-001", "--to", "rejected", "--by", "default-skip")
    assert led.finding("F-001")["state"] == "open"


def test_set_accepted_with_by_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    assert "--by" in led.fail("set", "--id", "F-001", "--to", "accepted", "--by", "user")["error"]


def test_set_before_add_fails(led: Ledger) -> None:
    led.start()
    led.fail("set", "--id", "F-001", "--to", "accepted")


def test_set_outside_started_round_fails(led: Ledger) -> None:
    """On a finding that ``set`` cannot reopen: a decision of the user is theirs to change until the merge."""
    led.load(REJECTED_BY_DEFAULT)
    assert led.fail("set", "--id", "F-001", "--to", "accepted")["id"] == "F-001"


def test_set_without_any_round_fails(led: Ledger) -> None:
    """No ledger at all: ``set`` is outside a started round too."""
    assert "start-round" in led.fail("set", "--id", "F-001", "--to", "accepted")["error"]
    assert not led.path.exists()


def test_add_outside_started_round_fails(led: Ledger) -> None:
    out = led.fail("add", stdin=_obj())
    assert "start-round" in out["error"]
    assert not led.path.exists()


def test_second_add_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    led.fail("add", stdin=_obj([_finding()]))
    assert len(led.data()["findings"]) == 1


def test_set_unknown_id_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))
    assert led.fail("set", "--id", "F-099", "--to", "accepted")["id"] == "F-099"


# ---------------------------------------------------------------------------
# Reconciliation: what ``add`` does with a finding's relation
# ---------------------------------------------------------------------------


def test_reconcile_double_reopens_one_transition_one_merged(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(
        _obj(
            [_finding("C-1", kind="REOPENS", ref="F-001"), _finding("C-2", kind="REOPENS", ref="F-001")],
            [_check("F-001", "RESOLVED")],
        )
    )
    assert out["findings"]["C-1"]["effect"] == "reopened"
    assert out["findings"]["C-2"]["effect"] == "merged"
    assert out["checks"]["F-001"] == "merged"


def test_reconcile_duplicate_escalation_downgrades_to_new(led: Ledger) -> None:
    led.load(REJECTED_BY_DEFAULT)
    led.start("--force-full")
    out = led.add(_obj([_asked(kind="DUPLICATE", ref="F-001", severity="should-fix")]))
    assert out["findings"]["C-1"] == {"id": "F-002", "effect": "new-downgraded"}
    f = led.finding("F-002")
    assert f["relation"] is None
    assert f["history"][-1]["note"] == "relation-invalid: DUPLICATE F-001: severity escalated"


def _scenario_superseded(led: Ledger) -> None:
    """A finding accepted (round 1) → its FLIP-FLOP accepted, the first one superseded (round 2) → push."""
    led.load(SUPERSEDED)
    assert led.finding("F-001")["state"] == "superseded"


def test_reconcile_superseded_ref_redirects_to_flipflop(led: Ledger) -> None:
    """A re-raise of a superseded finding targets its superseder; a ``DUPLICATE`` of it is checked first and stays."""
    _scenario_superseded(led)
    led.start()
    out = led.add(
        _obj(
            [_finding(kind="FLIP-FLOP", ref="F-001"), _finding("C-2", kind="DUPLICATE", ref="F-001")],
            [_check("F-002")],
        )
    )
    assert out["findings"] == {
        "C-1": {"id": "F-003", "effect": "flip-flop"},
        "C-2": {"id": "F-001", "effect": "duplicate"},
    }
    f = led.finding("F-003")
    assert f["relation"] == {"kind": "FLIP-FLOP", "ref": "F-002"}
    assert "superseded" in f["history"][-1]["note"]


def test_reconcile_superseded_without_live_superseder_downgrades(led: Ledger) -> None:
    data = {
        "version": 1,
        "rounds": [{"n": 1, "head": _head(led.repo), "added": False}],
        "findings": [
            {
                "id": "F-001",
                "round": 1,
                "source": "s",
                "reported_severity": "must-fix",
                "severity_action": "keep",
                "severity": "must-fix",
                "where": "a.py:1",
                "title": "t",
                "note": None,
                "verdict": None,
                "evidence": None,
                "reproduces_when": None,
                "relation": None,
                "state": "superseded",
                "rejected_by": None,
                "decided_round": 1,
                "history": [],
            }
        ],
    }
    led.write(data)  # untracked ledger with a round → a started round
    out = led.add(_obj([_finding(kind="REOPENS", ref="F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-002", "effect": "new-downgraded"}


@pytest.mark.parametrize(
    ("setup", "kind"),
    [
        ("unknown", "REOPENS"),
        ("rejected-default-skip", "FLIP-FLOP"),
        ("rejected-verifier", "FLIP-FLOP"),
        ("open", "DUPLICATE"),
        ("open", "REOPENS"),
    ],
)
def test_reconcile_downgrades_invalid_relation(led: Ledger, setup: str, kind: str) -> None:
    if setup == "open":
        data = {
            "version": 1,
            "rounds": [{"n": 1, "head": _head(led.repo), "added": False}],
            "findings": [
                {
                    "id": "F-001",
                    "round": 1,
                    "source": "s",
                    "reported_severity": "must-fix",
                    "severity_action": "keep",
                    "severity": "must-fix",
                    "where": "a.py:1",
                    "title": "t",
                    "note": None,
                    "verdict": None,
                    "evidence": None,
                    "reproduces_when": None,
                    "needs_user": False,
                    "relation": None,
                    "state": "open",
                    "rejected_by": None,
                    "decided_round": None,
                    "history": [],
                }
            ],
        }
        led.write(data)
    else:
        if setup == "rejected-default-skip":
            led.load(REJECTED_BY_DEFAULT)
        elif setup == "rejected-verifier":
            led.triaged(_obj([_finding(severity="should-fix", verdict="REFUTED")]))  # dropped by the verifier
        led.start("--force-full")
    ref = "F-099" if setup == "unknown" else "F-001"
    out = led.add(_obj([_asked(kind=kind, ref=ref)]))
    assert out["findings"]["C-1"]["effect"] == "new-downgraded"
    new = led.finding(out["findings"]["C-1"]["id"])
    assert new["relation"] is None
    assert new["history"][-1]["note"].startswith(f"relation-invalid: {kind} {ref}: ")


def test_reconcile_new_ignores_ref(led: Ledger) -> None:
    led.start()
    out = led.add(_obj([_finding(ref="F-123")]))
    assert out["findings"]["C-1"]["effect"] == "new"
    assert led.finding("F-001")["relation"] is None


def test_ids_are_sequential_and_widen_past_999(led: Ledger) -> None:
    data = {
        "version": 1,
        "rounds": [{"n": 1, "head": _head(led.repo), "added": False}],
        "findings": [
            {
                "id": "F-999",
                "round": 1,
                "source": "s",
                "reported_severity": "must-fix",
                "severity_action": "keep",
                "severity": "must-fix",
                "where": "a.py:1",
                "title": "t",
                "note": None,
                "verdict": None,
                "evidence": None,
                "reproduces_when": None,
                "relation": None,
                "state": "rejected",
                "rejected_by": "user",
                "decided_round": 1,
                "history": [],
            }
        ],
    }
    led.write(data)
    out = led.add(_obj([_finding()]))
    assert out["findings"]["C-1"]["id"] == "F-1000"


def test_a_ledger_that_holds_a_field_no_longer_written_goes_on(led: Ledger) -> None:
    """``severity_action``, of the ledgers written before: its finding is reported again, then fixed, and the field stays
    as it was. A finding written now has none."""
    led.load(ACCEPTED_1)
    data = led.data()
    data["findings"][0]["severity_action"] = "demote"
    led.write(data)
    led.commit_ledger()
    again = _asked(kind="REOPENS", ref="F-001", graded="should-fix", severity="must-fix")
    led.round(
        _obj([again, _finding("C-2")], [_check("F-001", "STILL-PRESENT")]),
        {"F-001": ("accepted", None), "F-002": ("accepted", None)},
    )
    assert led.finding("F-001")["severity"] == "should-fix"
    _commit(led.repo, "a.py", "fixed\n")
    led.round(_obj([], [_check("F-001"), _check("F-002")]))
    old, new = led.data()["findings"]
    assert (old["state"], old["severity_action"]) == ("resolved", "demote")
    assert new["state"] == "resolved" and "severity_action" not in new


# ---------------------------------------------------------------------------
# End-to-end scenarios
# ---------------------------------------------------------------------------


def test_scenario_1_accept_then_resolved_plus_a_repeat(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    out = led.round(
        _obj(
            [_finding(source="sph-review-correctness-hunter", kind="DUPLICATE", ref="F-001")],
            [_check("F-001", "RESOLVED")],
        )
    )
    assert out["findings"] == {"C-1": {"id": "F-001", "effect": "duplicate"}}
    assert out["checks"] == {"F-001": "resolved"}
    assert led.finding("F-001")["state"] == "resolved"
    assert len(led.data()["findings"]) == 1


def test_scenario_2_still_present_and_reopens_repeat_one_transition(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([_asked(kind="REOPENS", ref="F-001")], [_check("F-001", "STILL-PRESENT")]))
    assert out["findings"] == {"C-1": {"id": "F-001", "effect": "reopened"}}
    assert out["checks"] == {"F-001": "merged"}
    round2 = [h for h in led.finding("F-001")["history"] if h["round"] == 2]
    assert [h for h in round2 if h["from"] != h["to"]] == [round2[0]]
    assert round2[0]["to"] == "open"
    assert sum(h["note"].startswith("merged:") for h in round2) == 1
    led.set("F-001", "accepted")
    led.ok("close-round")


# ---------------------------------------------------------------------------
# Superseded findings, and a round committed unfinished
# ---------------------------------------------------------------------------


def test_accepting_flipflop_supersedes_open_ref_in_either_order(led: Ledger) -> None:
    """A fix and its undoing can never both end up accepted: the undoing accepted first supersedes the open fix."""
    led.load(ACCEPTED_1)
    led.start()
    both = [_finding(kind="FLIP-FLOP", ref="F-001"), _asked("C-2", kind="REOPENS", ref="F-001")]
    led.add(_obj(both, [_check("F-001", "STILL-PRESENT")]))
    assert led.finding("F-001")["state"] == "open"
    assert led.set("F-002", "accepted")["superseded"] == "F-001"
    assert led.finding("F-001")["history"][-1]["from"] == "open"
    led.fail("set", "--id", "F-001", "--to", "accepted")  # no longer decidable
    assert led.finding("F-001")["state"] == "superseded"
    led.ok("close-round")


def test_redirect_follows_supersede_chain(led: Ledger) -> None:
    """Fix A → undo A → redo A; a re-raise of A targets the live head of the chain."""
    _scenario_superseded(led)  # the second finding supersedes the first
    led.round(
        _obj([_finding(kind="FLIP-FLOP", ref="F-002", where="a.py:4")], [_check("F-002")]),
        {"F-003": ("accepted", None)},
    )
    assert led.finding("F-002")["state"] == "superseded"
    _commit(led.repo, "a.py", "four\n")
    led.start()
    out = led.add(_obj([_finding(kind="REOPENS", ref="F-001")], [_check("F-003")]))
    assert out["findings"]["C-1"] == {"id": "F-004", "effect": "flip-flop"}
    assert led.finding("F-004")["relation"] == {"kind": "FLIP-FLOP", "ref": "F-003"}


def test_chain_cycle_without_live_head_downgrades(led: Ledger) -> None:
    head = _head(led.repo)
    base = {
        "round": 1,
        "source": "s",
        "reported_severity": "must-fix",
        "severity_action": "keep",
        "severity": "must-fix",
        "where": "a.py:1",
        "title": "t",
        "note": None,
        "verdict": None,
        "evidence": None,
        "reproduces_when": None,
        "state": "superseded",
        "rejected_by": None,
        "decided_round": 1,
        "history": [],
    }
    led.write(
        {
            "version": 1,
            "rounds": [{"n": 1, "head": head, "added": False}],
            "findings": [
                {**base, "id": "F-001", "relation": {"kind": "FLIP-FLOP", "ref": "F-002"}},
                {**base, "id": "F-002", "relation": {"kind": "FLIP-FLOP", "ref": "F-001"}},
            ],
        }
    )
    out = led.add(_obj([_finding(kind="REOPENS", ref="F-001")]))
    assert out["findings"]["C-1"]["effect"] == "new-downgraded"


def test_set_recovers_committed_unfinished_round(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(), _asked("C-2")]))
    led.set("F-001", "accepted")
    led.commit_ledger()  # committed outside the protocol: the second finding still open
    _commit(led.repo, "a.py", "two\n")
    err = led.fail("start-round")
    assert err["open"] == ["F-002"]
    assert "next-round" in err["hint"]
    led.fail("add", stdin=_obj())  # still no second add
    led.set("F-002", "rejected", "user")
    led.ok("close-round")
    led.commit_ledger()
    assert led.start()["round"] == 2


@pytest.mark.parametrize("tracked", [True, False])
def test_discard_failure_exits_1(led: Ledger, tracked: bool) -> None:
    if tracked:
        led.load(EMPTY_1)
    led.start()
    lock = led.repo / ".git" / "index.lock"
    lock.write_text("")
    try:
        err = led.fail("start-round")
    finally:
        lock.unlink()
    assert err["error"] == "could not discard the unfinished round"
    assert led.data()["rounds"][-1]["added"] is False  # untouched


def test_demoted_repeat_of_demoted_finding_stays_duplicate(led: Ledger) -> None:
    led.triaged(_obj([_finding(reproduces_when=None, graded="nice-to-have")]))  # demoted, then skipped by default
    led.start("--force-full")
    out = led.add(_obj([_finding(reproduces_when=None, graded="nice-to-have", kind="DUPLICATE", ref="F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "duplicate"}


# ---------------------------------------------------------------------------
# No report, question or verdict is lost
# ---------------------------------------------------------------------------


def _swapped(findings: list[dict[str, Any]], swap: bool) -> list[dict[str, Any]]:
    """``findings`` in the order given or reversed, keyed in the order that results."""
    ordered = findings[::-1] if swap else findings
    return [{**f, "key": f"C-{i}"} for i, f in enumerate(ordered, start=1)]


@pytest.mark.parametrize("swap", [False, True], ids=["in-order", "reversed"])
@pytest.mark.parametrize("n", [2, 4])
def test_the_gravest_report_wins_in_any_order(led: Ledger, n: int, swap: bool) -> None:
    """Two reports reopen one finding in the same round. The graver one is kept, and the question of the other, that
    would have been asked alone, is asked with it."""
    _empty_rounds(led, n - 2)
    led.start()
    led.add(_obj([_finding()]))
    _commit(led.repo, "a.py", "the fix\n")
    led.start("--force-full")
    reports = [
        _reopens("must-fix", where="a.py:5", note="it crashes"),
        {**_reopens(verdict="PLAUSIBLE", where="a.py:9", note="C or D"), "grave_if_true": True},
    ]
    out = led.add(_obj(_swapped(reports, swap), [_check("F-001")]))
    (asked,) = out["user"]
    assert (asked["id"], asked["bucket"], asked["severity"], asked["where"]) == (
        "F-001",
        "Discuss",
        "must-fix",
        "a.py:5",
    )
    assert "it crashes" in asked["note"] and "C or D" in asked["note"]


@pytest.mark.parametrize("swap", [False, True], ids=["in-order", "reversed"])
def test_two_equal_reports_give_the_same_finding_in_any_order(led: Ledger, swap: bool) -> None:
    led.load(ACCEPTED_1)
    led.start()
    reports = [_reopens("must-fix", where="a.py:5", note="x"), _reopens("must-fix", where="a.py:9", note="y")]
    led.add(_obj(_swapped(reports, swap), [_check("F-001")]))
    assert (led.finding("F-001")["where"], led.finding("F-001")["note"]) == ("a.py:5", "x")


@pytest.mark.parametrize("n", [2, 4])
def test_a_proven_verdict_is_kept_when_a_question_comes_back(led: Ledger, n: int) -> None:
    """The user answered a grave question, then stopped. The finding is proven since: its question is asked again, at
    every round, with the proven verdict."""
    _option_b_missing_in(led, 2, _grave(note="A or B"))
    led.ok("cap", "--decision", "finish")
    led.commit_ledger()
    for _ in range(n - 2):  # reviews that the user asks for, which the verifier does not answer
        led.start("--force-full")
        led.unverified()
        led.ok("cap", "--decision", "finish")
        led.commit_ledger()
    assert led.start("--force-full")["round"] == n
    out = led.add(_obj([_reopens(note="traced")], _STILL))
    (asked,) = out["user"]
    assert (asked["bucket"], asked["verdict"], asked["recommended"]) == ("Discuss", "CONFIRMED", "fix")
    assert "A or B" in asked["note"] and "traced" in asked["note"]


@pytest.mark.parametrize("sorts_first", ["needs_user", "grave"])
def test_two_questions_on_one_finding_keep_the_mark_of_the_grave_one(led: Ledger, sorts_first: str) -> None:
    """Whatever the words of the reports: the fix of a grave finding has reviewers."""
    led.load(EMPTY_1)
    led.triaged(_obj([_finding(severity="should-fix")]))
    _commit(led.repo, "a.py", "the fix\n")
    led.start("--force-full")
    words = ("a.py:1", "b.py:1") if sorts_first == "needs_user" else ("b.py:1", "a.py:1")
    reports = [
        _finding(
            "C-1",
            severity="must-fix",
            graded="should-fix",
            kind="REOPENS",
            ref="F-001",
            evidence=words[0],
            needs_user=True,
        ),
        {**_grave(key="C-2", kind="REOPENS", ref="F-001", evidence=words[1], note="A or B")},
    ]
    (asked,) = led.add(_obj(reports, _STILL))["user"]
    assert asked["verdict"] == "PLAUSIBLE"
    led.set("F-001", "accepted", note="B")
    led.ok("close-round")
    _commit(led.repo, "a.py", "B\n")
    assert led.start()["mode"] == "delta"


def test_a_question_stays_on_a_finding_that_the_user_had_skipped(led: Ledger) -> None:
    """A reviewer reports it again, with no new question: the user's new answer still has its options."""
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    led.set("F-001", "rejected", "user")
    led.ok("close-round")
    _commit(led.repo, "a.py", "two\n")
    led.start()
    (asked,) = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", note="still broken")]))["user"]
    assert asked["bucket"] == "FLIP-FLOP"
    led.set("F-001", "accepted", note="B")
    (given,) = led.ok("close-round")["next"]["findings"]
    assert (given["decision"], given["note"], given["question"]) == ("B", "still broken", "A or B")


def test_a_question_keeps_its_options_after_a_changed_answer(led: Ledger) -> None:
    """An answer changed twice, a fix that failed, a stop: what is asked again is the question, not an old answer."""
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    for note in ("B", "A", "B, but smaller"):
        _change(led, note)
    _commit(led.repo, "a.py", "half of it\n")
    led.triaged(_obj([], _STILL))
    led.ok("cap", "--decision", "finish")
    led.commit_ledger()
    led.start("--force-full")
    (asked,) = led.add(_obj([], _STILL))["user"]
    assert "A or B" in asked["note"]


def test_a_question_keeps_its_options_after_its_fix_landed(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    _change(led, "B")
    _change(led, "A")
    _commit(led.repo, "a.py", "A\n")
    led.triaged(_obj([], [_check("F-001")]))
    _change(led, "B")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["note"], given["question"]) == ("B", "B", "A or B")


def test_a_question_goes_with_the_defect_that_it_was_about(led: Ledger) -> None:
    """Its fix landed; the defect found next on the same finding is another one, and so is a new question."""
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    _change(led, "B")
    _change(led, "A")
    _commit(led.repo, "a.py", "A\n")
    led.start()
    out = led.add(_obj([_reopens("must-fix", note="another defect")], [_check("F-001")]))
    (given,) = out["next"]["findings"]
    assert (given["note"], given["decision"], given["question"]) == ("another defect", None, None)


def test_a_new_question_replaces_the_old_one_even_when_a_default_skips_it(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(severity="should-fix", note="A or B")]))
    led.set("F-001", "rejected", "user")
    led.ok("close-round")
    _commit(led.repo, "a.py", "two\n")
    led.round(_obj())
    _commit(led.repo, "a.py", "three\n")
    again = _asked(severity="should-fix", kind="FLIP-FLOP", ref="F-001", note="C or D")
    led.triaged(_obj([again]))
    assert led.finding("F-001")["rejected_by"] == "default-skip"
    _change(led, "D")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["question"]) == ("D", "C or D")


def test_a_choice_settled_since_replaces_the_old_question_once_changed(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    _change(led, "B")
    _change(led, "A")
    data = led.data()
    data["findings"][0].update({"settled": True, "note": "C, not D"})
    led.write(data)
    led.commit_ledger()
    _change(led, "D")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["question"]) == ("D", "C, not D")


def test_a_chosen_option_comes_with_its_question(led: Ledger) -> None:
    """What "B" means, and what the last check says of the finding: in the first fix, then in one made again."""
    led.start()
    led.add(_obj([_asked(severity="should-fix", verdict="PLAUSIBLE", note="A or B")]))
    led.set("F-001", "accepted", note="B")
    (given,) = led.ok("close-round")["next"]["findings"]
    assert (given["decision"], given["note"], given["question"], given["verdict"]) == ("B", "A or B", None, "PLAUSIBLE")
    _commit(led.repo, "a.py", "half of B\n")
    (given,) = led.triaged(_obj([_reopens(note="half of it is there")], _STILL))["next"]["findings"]
    assert (given["decision"], given["note"]) == ("B", "half of it is there")
    assert (given["question"], given["verdict"]) == ("A or B", "CONFIRMED")


@pytest.mark.parametrize("confirmed_first", [False, True])
def test_a_settled_choice_that_the_user_changed_comes_with_its_options(led: Ledger, confirmed_first: bool) -> None:
    led.load(SETTLED_1)
    options = led.finding("F-001")["note"]
    if confirmed_first:
        led.set("F-001", "accepted")
    led.set("F-001", "accepted", note="the other one")
    (given,) = led.ok("close-round")["next"]["findings"]
    assert (given["decision"], given["question"]) == ("the other one", options)
