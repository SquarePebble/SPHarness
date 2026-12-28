"""What ``add`` accepts and refuses of the verifier's answer, a breach of a principle included."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from SPHarness.tests.review_loop._ledger import (
    _BREACH_SOURCES,
    _BREACH_TITLES,
    _VALIDATION_CASES,
    ACCEPTED_1,
    COMMITTED_UNFINISHED,
    USER_REJECTED_1,
    Ledger,
    _breach,
    _check,
    _commit,
    _count_of,
    _empty_rounds,
    _entry,
    _factory,
    _finding,
    _merged,
    _obj,
    _plausible_breach,
    _stop,
    _unchecked_round,
)

from review_loop import verdicts  # type: ignore[import-not-found]  # isort: skip


# ---------------------------------------------------------------------------
# Validation — any failure writes nothing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", sorted(_VALIDATION_CASES))
def test_add_validation_rejects(led: Ledger, case: str) -> None:
    """One case per refusal; the refusal names the key at fault."""
    stdin, key = _VALIDATION_CASES[case]
    led.start()
    led.consolidate(_count_of(stdin))
    before = led.path.read_text(encoding="utf-8")
    assert led.fail("add", stdin=stdin).get("key") == key
    assert led.path.read_text(encoding="utf-8") == before  # nothing written, added still false
    assert led.data()["rounds"][-1]["added"] is False


def test_add_validation_check_errors(led: Ledger) -> None:
    """Check-element rules need an accepted finding to exist first."""
    led.load(ACCEPTED_1)
    led.start()
    cases = [
        _obj([], [{"ref": "F-001", "status": "RESOLVED"}]),  # missing key
        _obj([], [_check("F-001", "GONE")]),  # bad enum
        _obj([], [_check("F-001"), _check("F-001")]),  # duplicate ref
        _obj([], [_check("F-001", evidence="")]),  # empty evidence
        _obj([], []),  # verified: checks != accepted set
    ]
    for case in cases:
        led.fail("add", stdin=case)
    assert led.data()["rounds"][-1]["added"] is False
    assert led.fail("add", stdin=_obj([], []))["missing"] == ["F-001"]


@pytest.mark.parametrize(
    "finding",
    [
        {**_finding(severity="should-fix", verdict="PLAUSIBLE"), "grave_if_true": True},
        _finding(severity="should-fix", reproduces_when=None, source="sph-review-fit-auditor"),
        _finding(reproduces_when=None, graded="nice-to-have"),
        _finding(severity="nice-to-have", verdict=None, evidence=None, reproduces_when=None),
        _finding(verdict="REFUTED", reproduces_when=None, graded="nice-to-have"),
    ],
    ids=["grave-if-true", "fit-exempt", "demoted", "nice-unverified", "refuted-demoted"],
)
def test_add_validation_accepts_verified(led: Ledger, finding: dict[str, Any]) -> None:
    led.start()
    led.add(_obj([finding]))
    assert led.data()["rounds"][-1]["added"] is True


def test_scenario_exempt_reviewers() -> None:
    """Only the reviewers whose findings are about the story, the PR or a written rule skip the scenario."""
    assert {
        "sph-review-acceptance-auditor",
        "sph-review-regression-proof",
        "sph-review-fit-auditor",
    } == verdicts.SCENARIO_EXEMPT


@pytest.mark.parametrize(
    ("reported", "graded", "action"),
    [
        ("must-fix", "should-fix", "demote"),
        ("should-fix", "must-fix", "promote"),
        ("should-fix", "should-fix", "keep"),
    ],
)
def test_add_graded_is_the_stored_severity(led: Ledger, reported: str, graded: str, action: str) -> None:
    """The verifier's ``graded`` is final, in both directions; ``severity_action`` is derived."""
    led.start()
    led.add(_obj([_finding(severity=reported, graded=graded)]))
    f = led.finding("F-001")
    assert (f["reported_severity"], f["severity"], f["severity_action"]) == (reported, graded, action)


@pytest.mark.parametrize("needs_user", [True, None])
def test_add_needs_user_is_stored_with_a_false_default(led: Ledger, needs_user: bool | None) -> None:
    led.start()
    led.add(_obj([_finding(needs_user=needs_user)]))
    assert led.finding("F-001")["needs_user"] is bool(needs_user)


@pytest.mark.parametrize("settled", [True, None])
def test_add_settled_is_stored_with_a_false_default(led: Ledger, settled: bool | None) -> None:
    """The flag of a choice the verifier settled for the user."""
    led.start()
    led.add(_obj([_finding(settled=settled, note="(a) rather than (b)")]))
    assert led.finding("F-001")["settled"] is bool(settled)


@pytest.mark.parametrize("extra", [{"needs_user": True}, {"verdict": "REFUTED", "graded": "nice-to-have"}])
def test_add_accepts_settled_where_it_has_no_effect(led: Ledger, extra: dict[str, Any]) -> None:
    """A stray flag never costs the round: such a finding is not in the settled list."""
    led.start()
    led.add(_obj([{**_finding(settled=True, note="n"), **extra}]))
    assert led.ok("triage")["settled"] == []


# --- A breach of a principle -------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        _breach(),
        _plausible_breach(),
        _plausible_breach(needs_user=False),
        _breach(verdict="REFUTED", graded="nice-to-have", needs_user=False),
    ],
    ids=["confirmed", "plausible", "plausible-no-question", "refuted"],
)
def test_add_accepts_a_breach_that_reaches_the_user(led: Ledger, answer: dict[str, Any]) -> None:
    """With no scenario, from a reviewer that is not exempt from one."""
    led.start()
    led.add(_obj([{**answer, "source": _BREACH_SOURCES[1]}]))
    assert led.data()["rounds"][-1]["added"] is True


@pytest.mark.parametrize(
    ("answer", "key"),
    [
        (_breach(graded="should-fix"), "graded"),
        (_breach(needs_user=False), "needs_user"),
        ({**_plausible_breach(), "grave_if_true": False}, "grave_if_true"),
        (_breach(severity="nice-to-have", verdict=None, evidence=None, needs_user=False), "verdict"),
        (_breach(settled=True, note="kept as it is"), "settled"),
        (_breach(verdict="REFUTED", graded="nice-to-have", needs_user=False, settled=True, note="n"), "settled"),
    ],
    ids=[
        "confirmed-should-fix",
        "confirmed-not-asked",
        "plausible-not-grave",
        "no-verdict",
        "settled",
        "refuted-settled",
    ],
)
def test_add_refuses_a_breach_that_would_not_reach_the_user(led: Ledger, answer: dict[str, Any], key: str) -> None:
    """The refusal names the key, and nothing is recorded."""
    led.start()
    assert led.fail("add", stdin=_obj([{**answer, "source": _BREACH_SOURCES[1]}]))["key"] == key
    assert led.data()["rounds"][-1]["added"] is False


@pytest.mark.parametrize("title", ["[discuss] Altitude: Principle: x", "Principles: x"])
def test_add_reads_a_breach_at_the_start_of_the_title_only(led: Ledger, title: str) -> None:
    """Any other finding keeps its rules: no scenario is ``nice-to-have``, and no question is forced."""
    led.start()
    finding = _finding(title=title, reproduces_when=None, source=_BREACH_SOURCES[1])
    assert led.fail("add", stdin=_obj([finding]))["key"] == "graded"
    led.add(_obj([_finding(title=title)]))
    assert led.finding("F-001")["needs_user"] is False


def test_add_records_a_breach_of_an_unverified_round(led: Ledger) -> None:
    """The table is for a verified round; an unverified one asks about every must-fix."""
    led.start()
    led.unverified(_entry(_BREACH_TITLES[0], severity="must-fix"))
    (asked,) = led.ok("triage")["user"]
    assert (asked["bucket"], asked["recommended"]) == ("Unverified", "fix")


@pytest.mark.parametrize(
    ("answer", "round_n"),
    [(_breach(), 1), (_plausible_breach(), 1), (_plausible_breach(), 3)],
    ids=["round-1-confirmed", "round-1-plausible", "round-3-plausible"],
)
def test_a_breach_is_asked_at_every_round(led: Ledger, answer: dict[str, Any], round_n: int) -> None:
    """Neither fixed nor skipped by default, a late round too; "fix" comes first."""
    _empty_rounds(led, round_n - 1)
    led.start()
    led.add(_obj([answer]))
    out = led.ok("triage")
    assert out["applied"] == []
    assert [(f["id"], f["title"], f["recommended"]) for f in out["user"]] == [("F-001", _BREACH_TITLES[1], "fix")]


@pytest.mark.parametrize(
    ("answer", "round_n"), [(_breach, 2), (_plausible_breach, 3)], ids=["round-2-confirmed", "round-3-plausible"]
)
def test_a_breach_the_user_kept_is_asked_with_their_decision_first(
    led: Ledger, answer: Callable[..., dict[str, Any]], round_n: int
) -> None:
    """Raised again in changed code, "keep it" is listed first."""
    _empty_rounds(led, round_n - 2)
    led.round(_obj([_breach()]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "a.py", "two\n")
    led.start()
    led.add(_obj([answer(kind="FLIP-FLOP", ref="F-001")]))
    (asked,) = led.ok("triage")["user"]
    assert (asked["id"], asked["recommended"]) == ("F-001", "skip")


def test_a_kept_breach_that_turns_out_worse_is_asked_as_the_same_one(led: Ledger) -> None:
    """Kept when plausible, confirmed later in the same lines: "keep it" comes first."""
    led.round(_obj([_plausible_breach()]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "b.py", "two\n")
    led.start()
    assert led.add(_obj([_breach(kind="DUPLICATE", ref="F-001")]))["findings"]["C-1"] == {
        "id": "F-001",
        "effect": "challenged",
    }
    (asked,) = led.ok("triage")["user"]
    assert (asked["id"], asked["severity"], asked["recommended"]) == ("F-001", "must-fix", "skip")


def test_a_breach_the_user_kept_is_not_asked_twice_in_the_same_lines(led: Ledger) -> None:
    """A repeat of a breach that the user answered stays a duplicate."""
    led.round(_obj([_breach()]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "b.py", "two\n")
    led.start()
    led.add(_obj([_breach(kind="DUPLICATE", ref="F-001")]))
    assert led.ok("triage")["user"] == []


@pytest.mark.parametrize(
    ("answer", "fixed", "kind"),
    [(_breach, False, "DUPLICATE"), (_plausible_breach, True, "REOPENS")],
    ids=["confirmed-skipped-DUPLICATE", "plausible-fixed-REOPENS"],
)
def test_add_refuses_a_breach_related_to_another_finding(
    led: Ledger, answer: Callable[..., dict[str, Any]], fixed: bool, kind: str
) -> None:
    """The user never answered about the principle, so the breach is ``NEW``: one the fix brought in is asked with
    "fix" first."""
    led.load(ACCEPTED_1 if fixed else USER_REJECTED_1)
    led.start()
    checks = [_check("F-001")] if fixed else []
    assert led.fail("add", stdin=_obj([answer(kind=kind, ref="F-001")], checks))["key"] == "relation"
    led.add(_obj([answer()], checks))
    assert [(f["id"], f["recommended"]) for f in led.ok("triage")["user"]] == [("F-002", "fix")]


def test_add_refuses_a_repeat_of_a_breach_the_verifier_had_refuted(led: Ledger) -> None:
    """The user never saw that one either. A refuted breach may still repeat anything."""
    refuted = _breach(verdict="REFUTED", graded="should-fix", needs_user=False)
    led.start()
    led.add(_obj([refuted]))
    led.ok("triage")
    led.ok("close-round")
    _commit(led.repo, "b.py", "two\n")
    led.start()
    repeat = {"kind": "DUPLICATE", "ref": "F-001"}
    assert led.fail("add", stdin=_obj([_plausible_breach(**repeat)]))["key"] == "relation"
    led.add(_obj([{**refuted, "relation": repeat}]))


def test_add_reads_the_title_that_was_consolidated(led: Ledger) -> None:
    """A title that the verifier retypes neither turns the guard off nor reaches the ledger."""
    led.start()
    led.consolidates = False
    led.ok("consolidate", stdin=[{**_merged(1)[0], "title": _BREACH_TITLES[1]}])
    retyped = _breach(title="x, retyped", graded="should-fix", needs_user=False)
    assert led.fail("add", stdin=_obj([retyped]))["key"] == "graded"
    led.add(_obj([_breach(title="x, retyped")]))
    assert led.finding("F-001")["title"] == _BREACH_TITLES[1]


@pytest.mark.parametrize("title", ["[discuss]Principle: x", " Principle: x", "principle: x"])
def test_add_knows_a_breach_whatever_the_case_and_spacing(led: Ledger, title: str) -> None:
    """The tag may be retyped by the consolidation too."""
    led.start()
    assert led.fail("add", stdin=_obj([_breach(title=title, needs_user=False)]))["key"] == "needs_user"


_KEEP = "keep it: the principle is knowingly broken here"


def test_a_breach_still_there_at_the_end_is_kept_not_left_for_later(led: Ledger) -> None:
    """The last review of a factory task; the user's "keep it" is their rejection."""
    _factory(led)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    assert _stop(led)["label"] == _KEEP
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-001"]
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"]) == ("rejected", "user")
    assert f["history"][-1]["note"] == f"user: {_KEEP}"
    assert led.ok("followups")["candidates"] == []
    assert led.next()["action"] == "done"


def test_the_end_of_a_product_loop_keeps_the_breach_and_leaves_the_others(led: Ledger) -> None:
    """Each finding still to fix gets its own end, named in the option."""
    _empty_rounds(led, 3)
    led.round(_obj([_breach(), _finding("C-2")]), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    assert (
        _stop(led)["label"] == "stop the review: keep F-001, a principle knowingly broken; leave F-002 as a follow-up"
    )
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-001"]
    assert [c["key"] for c in led.ok("followups")["candidates"]] == ["F-002"]


def test_an_unchecked_fix_of_a_breach_at_the_end_of_a_factory_loop(led: Ledger) -> None:
    """With no verifier in round 2, the option that stops the loop files no issue either."""
    _factory(led)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    _unchecked_round(led)
    assert _stop(led)["label"] == _KEEP
    led.ok("cap", "--decision", "finish")
    assert led.ok("followups")["candidates"] == []


def test_add_settled_follows_a_reopening(led: Ledger) -> None:
    """The new values are taken, the previous ones kept in the history note; a ledger written before the key
    ``settled`` reads it as ``false``."""
    led.load(ACCEPTED_1)
    data = led.data()
    del data["findings"][0]["settled"]
    data["findings"][0]["needs_user"] = False
    led.write(data)
    led.commit_ledger()
    led.start()
    reopens = _finding(kind="REOPENS", ref="F-001", settled=True, needs_user=True, note="n")
    led.add(_obj([reopens], [_check("F-001")]))
    f = led.finding("F-001")
    assert (f["settled"], f["needs_user"]) == (True, True)
    reopen = next(h for h in f["history"] if h["note"].startswith("reopened:"))
    assert '"settled": false' in reopen["note"] and '"needs_user": false' in reopen["note"]


def test_add_rejects_dropped(led: Ledger) -> None:
    """A consolidation that left a reviewer finding without a key is refused."""
    led.start()
    err = led.fail("add", stdin={**_obj([_finding()]), "dropped": ["edge-case-hunter: the second finding"]})
    assert (err["error"], err["dropped"]) == (
        "consolidation dropped findings",
        ["edge-case-hunter: the second finding"],
    )
    assert "consolidate again" in err["hint"]
    assert led.data()["rounds"][-1]["added"] is False
    led.add({**_obj([_finding()]), "dropped": []})  # an empty list is the normal case


def test_add_stores_mode_and_effects(led: Ledger) -> None:
    """The round keeps the verify mode and one effect per finding it touched."""
    led.start()
    led.add(_obj([_finding("C-1"), _finding("C-2"), _finding("C-3"), _finding("C-4", severity="nice-to-have")]))
    led.set("F-001", "accepted")
    led.set("F-002", "accepted")
    led.set("F-003", "rejected", "user")
    led.ok("triage")  # the nice-to-have, skipped by default
    led.ok("close-round")
    rnd1 = led.data()["rounds"][0]
    assert rnd1["verify_mode"] == "verified"
    assert rnd1["effects"] == {"F-001": "new", "F-002": "new", "F-003": "new", "F-004": "new"}
    _commit(led.repo, "a.py", "two\n")
    led.start()
    led.add(
        _obj(
            [
                _finding("C-1", kind="REOPENS", ref="F-001"),
                _finding("C-2", kind="REOPENS", ref="F-001"),  # merged into the first
                _finding("C-3", kind="FLIP-FLOP", ref="F-003"),
                _finding("C-4", severity="nice-to-have", kind="DUPLICATE", ref="F-004"),
                _finding("C-5", kind="FLIP-FLOP", ref="F-002"),
                _finding("C-6"),
            ],
            [_check("F-001"), _check("F-002", "STILL-PRESENT")],
        )
    )
    assert led.data()["rounds"][1]["effects"] == {
        "F-001": "reopened",
        "F-002": "reopened",  # its check; the FLIP-FLOP against it is the new finding, the fifth
        "F-003": "challenged",
        "F-004": "duplicate",
        "F-005": "flip-flop",
        "F-006": "new",
    }


# ---------------------------------------------------------------------------
# Duplicate keys, a checks-only round, an unusable working copy
# ---------------------------------------------------------------------------


def test_duplicate_finding_key_reaches_validate(led: Ledger) -> None:
    led.start()
    err = led.fail("add", stdin=_VALIDATION_CASES["duplicate_finding_key"][0])
    assert err["error"] == "findings[1]: duplicate finding key"


@pytest.mark.parametrize("working", ["deleted", "corrupt"])
def test_unusable_working_copy_is_restored_not_kept(led: Ledger, working: str) -> None:
    led.load(COMMITTED_UNFINISHED)
    if working == "deleted":
        led.path.unlink()
    else:
        led.path.write_text("{truncated", encoding="utf-8")
    err = led.fail("start-round")
    assert err["error"] == "round 1 committed unfinished"  # the committed state, restored
    assert err["discarded"] is True
    assert err["open"] == ["F-001", "F-002"]
