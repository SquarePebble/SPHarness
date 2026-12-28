"""What a stop of the loop records as done: the fixes that were named."""

from __future__ import annotations

from typing import Any

import pytest

from SPHarness.tests.review_loop._ledger import (
    Ledger,
    _breach,
    _check,
    _commit,
    _empty_rounds,
    _entry,
    _f_must_fix_round_1,
    _factory,
    _finding,
    _head,
    _obj,
    _pushes,
    _stop,
    _unchecked_round,
    _unfixed,
)

from review_loop import finish  # type: ignore[import-not-found]  # isort: skip


def _still_to_fix(led: Ledger) -> str:
    """What the question of ``next-round`` calls still to fix: its text up to these words, or nothing."""
    before, found, _ = led.next()["question"]["text"].partition(" still to fix")
    return str(before) if found else ""


def test_a_stop_records_as_done_what_the_agent_said_it_fixed(led: Ledger) -> None:
    """One commit fixes the finding that the user changed and a breach accepted before it: neither is left behind, nor
    kept as a principle broken. The third finding, never named, is still offered, whatever was committed."""
    _empty_rounds(led, 3)
    findings = [_finding(), _finding("C-2", title="other"), _breach(key="C-3")]
    led.round(_obj(findings), {"F-001": ("rejected", "user"), "F-002": ("accepted", None), "F-003": ("accepted", None)})
    led.set("F-001", "accepted")
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-003")
    to_fix = _still_to_fix(led)
    assert "F-002" in to_fix and "F-001" not in to_fix and "F-003" not in to_fix
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-002"]


def test_a_fix_committed_during_the_triage_is_done_at_the_stop(led: Ledger) -> None:
    """The user turns two skips into fixes before the round is closed, and the fixes are committed before it too."""
    _empty_rounds(led, 3)
    led.start()
    led.add(_obj([_finding(), _breach(key="C-2")]))
    for fid in ("F-001", "F-002"):
        led.set(fid, "rejected", "user")
        led.set(fid, "accepted")
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-002")
    assert _still_to_fix(led) == ""
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == []


def test_a_change_that_nobody_fixed_is_left_behind_by_the_stop(led: Ledger) -> None:
    """Something else was committed before the user's change: it is no fix of it."""
    _empty_rounds(led, 3)
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted", note="(a) narrow the code")
    led.ok("close-round")
    _commit(led.repo, "b.py", "something else\n")
    led.set("F-001", "accepted", note="(b) reword the contract")
    led.ok("close-round")
    assert "F-001" in _still_to_fix(led)
    led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_a_change_on_a_closed_loop_is_done_only_when_named(led: Ledger) -> None:
    """The user's change alone fixes nothing; the fix, once named, holds for the others that the stop left too."""
    _empty_rounds(led, 3)
    both = [_finding(), _finding("C-2", title="other")]
    led.round(_obj(both), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    led.ok("cap", "--decision", "finish")
    led.set("F-001", "accepted", note="(b) reword the contract")
    led.ok("close-round")
    assert _unfixed(led) == ["F-001", "F-002"]
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-002")
    assert _unfixed(led) == []


def test_a_factory_stop_leaves_only_what_was_not_fixed(led: Ledger) -> None:
    """The same rule after the last review of a factory task."""
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "half of it\n")
    second = _obj([_breach()], [_check("F-001", "STILL-PRESENT")])
    led.round(second, {"F-001": ("accepted", None), "F-002": ("rejected", "user")})
    led.set("F-002", "accepted")
    _commit(led.repo, "a.py", "the breach is gone\n")
    led.ok("close-round", "--fixed", "F-002")
    to_fix = _still_to_fix(led)
    assert "F-001" in to_fix and "F-002" not in to_fix
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_a_factory_loop_with_nothing_left_to_fix_ends_without_a_question(led: Ledger) -> None:
    """The user's change of the must-fix still there is fixed and named: there is nothing to choose. The loop ends as
    after any last fix, and the pull request's comment says that it was not reviewed."""
    _pushes(led)
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "half of it\n")
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    step = led.next()
    assert (step["action"], step["findings"]) == ("fix-then-finish", []) and "question" not in step
    led.ok("cap", "--decision", "fixed")
    assert led.ok("finish")["comment"] == "posted"
    assert "were not reviewed" in led.comments[0]["body"]


def _unverified_factory_round_2(led: Ledger, *named: str) -> None:
    """Round 1 of a factory loop accepted a must-fix and a breach, both fixed in one commit, those ``named`` recorded;
    the verifier then gave no answer in round 2, the last one."""
    _factory(led)
    led.round(_obj([_finding(), _breach(key="C-2")]), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    _commit(led.repo, "a.py", "the fixes\n")
    if named:
        led.ok("close-round", "--fixed", ",".join(named))
    led.start()
    led.unverified()
    led.ok("close-round")


def _unverified_product_round_4(led: Ledger, *named: str) -> None:
    """The same in a product loop, at its last round."""
    _empty_rounds(led, 2)
    led.round(_obj([_finding(), _breach(key="C-2")]), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    _commit(led.repo, "a.py", "the fixes\n")
    if named:
        led.ok("close-round", "--fixed", ",".join(named))
    led.start()
    led.unverified()
    led.ok("close-round")


@pytest.mark.parametrize("when", ["before the round", "after the round"])
@pytest.mark.parametrize("factory", [True, False], ids=["factory", "product"])
def test_a_fix_named_holds_until_a_check_finds_it_missing(led: Ledger, factory: bool, when: str) -> None:
    """A round that checked nothing does not undo the name given before it, and a fix of the round before can still be
    named after it: nothing is left behind, and no breach is kept."""
    both = ("F-001", "F-002")
    play = _unverified_factory_round_2 if factory else _unverified_product_round_4
    play(led, *(both if when == "before the round" else ()))
    if when == "after the round":
        led.ok("close-round", "--fixed", ",".join(both))
    if factory:
        assert led.next()["action"] == "fix-then-finish"
        led.ok("cap", "--decision", "fixed")
    else:
        assert "hint" not in led.next()
        assert _stop(led)["label"] == "stop the review"
        assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == []


def test_a_product_stop_leaves_the_unchecked_findings_that_nobody_named(led: Ledger) -> None:
    """The last round checked nothing: a finding of the round before counts as fixed only when it was named. The answer
    first asks for the names, then its question and its stop say what is left."""
    _unverified_product_round_4(led)
    assert "--fixed" in led.next()["hint"]
    assert (
        _stop(led)["label"] == "stop the review: keep F-002, a principle knowingly broken; leave F-001 as a follow-up"
    )
    led.ok("close-round", "--fixed", "F-002")
    assert _stop(led)["label"] == "stop the review: leave F-001 as a follow-up"
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_the_cap_question_of_a_product_loop_names_the_unchecked_findings(led: Ledger) -> None:
    """The last round checked nothing and left a new finding to fix: a breach of the round before is not hidden."""
    _empty_rounds(led, 2)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "something else\n")
    led.start()
    led.unverified(_entry("new", severity="must-fix"))
    led.set("F-002", "accepted")
    led.ok("close-round")
    step = led.next()
    assert (step["reason"], [f["id"] for f in step["findings"]]) == ("cap", ["F-002", "F-001"])
    assert "F-002" in _still_to_fix(led) and "F-001" not in _still_to_fix(led)
    assert "F-001" in step["question"]["text"]
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-001"]
    assert _unfixed(led) == ["F-002"]


def test_a_fix_named_that_did_not_land_is_to_fix_again(led: Ledger) -> None:
    _empty_rounds(led, 2)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "half of it\n")
    led.ok("close-round", "--fixed", "F-001")
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    assert "F-001" in _still_to_fix(led)
    led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_a_factory_stop_names_the_unchecked_findings_that_it_leaves(led: Ledger) -> None:
    """The last round checked nothing, then one finding was changed and its fix named: the question also names the
    other, a breach, before the user keeps it."""
    _unverified_factory_round_2(led)
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    step = led.next()
    assert [f["id"] for f in step["findings"]] == ["F-001", "F-002"]
    assert "F-002" in _still_to_fix(led) and "F-001" not in _still_to_fix(led)
    assert "verifier did not run in round 2" in step["question"]["text"]
    assert step["question"]["options"][0]["label"] == "fix, no further review"
    assert "keep" in _stop(led)["label"]
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-002"]


def _aside_then_fixed(led: Ledger, second: dict[str, Any], *, changed: bool) -> None:
    """Round 1 of a factory loop accepts a must-fix and ``second``, and the user skips a third finding. The must-fix
    alone is fixed; the verifier gives no answer in round 2. The user may then turn the skipped one into a fix
    (``changed``), which is made. What is fixed is named."""
    _factory(led)
    skipped = _finding("C-3", severity="should-fix", title="skipped")
    decisions = {"F-001": ("accepted", None), "F-002": ("accepted", None), "F-003": ("rejected", "user")}
    led.round(_obj([_finding(), second, skipped]), decisions)
    _commit(led.repo, "a.py", "the must-fix\n")
    _unchecked_round(led)
    if changed:
        led.set("F-003", "accepted")
        _commit(led.repo, "b.py", "the skipped one\n")
    led.ok("close-round", "--fixed", "F-001,F-003" if changed else "F-001")


def test_a_factory_loop_never_closes_an_unchecked_breach_unasked(led: Ledger) -> None:
    """A breach that nobody fixed nor checked is asked about, whatever the last round accepted."""
    _aside_then_fixed(led, _breach(key="C-2"), changed=True)
    assert led.next()["action"] == "ask-user"
    to_fix = _still_to_fix(led)
    assert "F-002" in to_fix and "F-001" not in to_fix and "F-003" not in to_fix
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-002"]
    assert _unfixed(led) == []


@pytest.mark.parametrize("changed", [True, False], ids=["another one changed", "nothing changed"])
def test_a_should_fix_left_aside_is_fixed_and_named_before_the_end(led: Ledger, changed: bool) -> None:
    """A should-fix that nobody fixed nor checked asks nothing: the agent fixes it, the loop does not end before it is
    named, and the pull request's comment says that no review read it."""
    _pushes(led)
    _aside_then_fixed(led, _finding("C-2", severity="should-fix", title="aside"), changed=changed)
    step = led.next()
    assert (step["action"], [f["id"] for f in step["findings"]]) == ("fix-then-finish", ["F-002"])
    assert "close-round --issue 7 --fixed" in step["hint"]
    before = led.path.read_bytes()
    out = led.fail("cap", "--decision", "fixed")
    assert out["left"] == [{"id": "F-002", "title": "aside"}] and "--fixed" in out["hint"]
    assert led.path.read_bytes() == before
    _commit(led.repo, "a.py", "the one left aside\n")
    # A session that resumes here names it as a late fix, which the last round's head tells from an earlier one.
    hint = led.next()["hint"]
    assert led.data()["rounds"][-1]["head"][:12] in hint and "--fixed-late" in hint
    led.ok("cap", "--decision", "fixed", "--fixed", "F-002")
    assert _unfixed(led) == []
    led.ok("finish")
    (line,) = [line for line in led.comments[0]["body"].splitlines() if "were not reviewed" in line]
    assert "F-002 (aside)" in line and "F-001" not in line and "F-003" not in line
    led.set("F-002", "accepted", note="(b) the other way")  # to be fixed again: it is no longer called fixed
    assert "F-002 (aside)" not in finish._summary(led.data(), [])


@pytest.mark.parametrize(
    ("answer", "refusal"),
    [
        ("fixed --fixed F-001", {"left": [{"id": "F-002", "title": "other"}]}),
        ("fixed --fixed F-001,F-002,F-003", {"wrong": ["F-003"]}),
        ("fixed --fixed F-001,F-002,F-009", {"wrong": ["F-009"]}),
        ("extend --fixed F-001,F-002", {}),
    ],
    ids=["one forgotten", "one skipped", "one unknown", "another decision"],
)
def test_a_factory_loop_refuses_an_end_that_it_cannot_record(led: Ledger, answer: str, refusal: dict[str, Any]) -> None:
    """Every accepted finding is named, and nothing else is: a refusal leaves the ledger as it was."""
    _factory(led)
    findings = [
        _finding(f"C-{i}", severity="should-fix", title=t) for i, t in enumerate(("one", "other", "skipped"), 1)
    ]
    decisions = {"F-001": ("accepted", None), "F-002": ("accepted", None), "F-003": ("rejected", "user")}
    led.round(_obj(findings), decisions)
    _commit(led.repo, "a.py", "the fixes\n")
    before = led.path.read_bytes()
    out = led.fail("cap", "--decision", *answer.split())
    assert {key: out[key] for key in refusal} == refusal
    assert ("--fixed" in out["error"]) is ("left" not in refusal)
    assert led.path.read_bytes() == before


def test_a_factory_loop_asks_for_the_names_of_its_fixes(led: Ledger) -> None:
    """Both fixes are committed and no review checked them: the answer first asks for their names, and once they are
    given, the loop ends with no question, and no name given twice."""
    _unverified_factory_round_2(led)
    assert "--fixed" in led.next()["hint"]
    led.ok("close-round", "--fixed", "F-001,F-002")
    step = led.next()
    assert (step["action"], step["findings"]) == ("fix-then-finish", [])
    assert "hint" not in step and "question" not in step
    led.ok("cap", "--decision", "fixed")
    assert led.next()["action"] == "done"


def test_a_late_fix_is_recorded_while_another_finding_is_left(led: Ledger) -> None:
    """After a last round that checked nothing, the breach alone is fixed, then the user stops the loop: the breach is
    not kept as one knowingly broken, and the comment says that no review read its fix."""
    _unverified_factory_round_2(led)
    _commit(led.repo, "a.py", "the breach is gone\n")
    led.ok("close-round", "--fixed-late", "F-002")
    to_fix = _still_to_fix(led)
    assert "F-001" in to_fix and "F-002" not in to_fix
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]
    summary = finish._summary(led.data(), [])
    (line,) = [line for line in summary.splitlines() if "not reviewed" in line]
    assert "Stopped by the user" in line and "F-002" in line and "F-001" not in line


def test_only_a_finding_that_the_last_round_left_unchecked_is_fixed_late(led: Ledger) -> None:
    """The user decided the other one again since: its fix is named as any other."""
    _unverified_factory_round_2(led)
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    before = led.path.read_bytes()
    out = led.fail("close-round", "--fixed", "F-001", "--fixed-late", "F-001,F-002")
    assert (out["wrong"], out["can_be_named"]) == (["F-001"], ["F-002"])
    assert led.path.read_bytes() == before


def test_a_factory_loop_asks_nothing_for_a_should_fix_left(led: Ledger) -> None:
    """Round 2 found both findings still there; the must-fix is then fixed and named: the other one asks nothing."""
    _f_must_fix_round_1(led, "C-2")
    checks = [_check("F-001", "STILL-PRESENT"), _check("F-002", "STILL-PRESENT")]
    led.round(_obj([], checks), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    step = led.next()
    assert (step["action"], [f["id"] for f in step["findings"]]) == ("fix-then-finish", ["F-002"])


def test_a_change_after_a_recorded_fix_is_still_to_fix(led: Ledger) -> None:
    """The new decision has its own fix; the same decision recorded twice is no change. A fix that was forgotten is
    named by running the command again on the ledger already committed."""
    _empty_rounds(led, 3)
    both = [_finding(), _finding("C-2", title="other")]
    led.round(_obj(both), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001")
    assert led.ok("close-round", "--fixed", "F-002")["committed"] is True
    assert _still_to_fix(led) == ""
    led.set("F-001", "accepted", note="(b) reword the contract")
    led.ok("set", "--id", "F-002", "--to", "accepted")
    led.ok("close-round")
    to_fix = _still_to_fix(led)
    assert "F-001" in to_fix and "F-002" not in to_fix


@pytest.mark.parametrize("named", ["F-002,F-003", "F-002,F-009", ","])
def test_close_round_refuses_a_fix_it_cannot_record(led: Ledger, named: str) -> None:
    """Only an accepted finding, of the last round or an earlier one, its fix committed: a finding skipped, one unknown
    and none at all are refused, and so is a fix not committed. The ledger, which holds a decision not committed yet,
    stays as it was."""
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    led.start()
    led.unverified(_entry("two", severity="must-fix"), _entry("three", severity="must-fix"))
    led.set("F-002", "accepted")
    led.set("F-003", "rejected", "user")
    before, head = led.path.read_text(encoding="utf-8"), _head(led.repo)
    out = led.fail("close-round", "--fixed", named)
    assert out["wrong"] == [fid for fid in named.split(",") if fid not in ("F-002", "")]
    assert out["can_be_named"] == ["F-001", "F-002"]
    (led.repo / "a.py").write_text("not committed\n", encoding="utf-8")
    out = led.fail("close-round", "--fixed", "F-002")
    assert out["files"] and "run the same command again" in out["hint"]
    assert (led.path.read_text(encoding="utf-8"), _head(led.repo)) == (before, head)
