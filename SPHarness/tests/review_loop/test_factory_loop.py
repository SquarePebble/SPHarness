"""The lane in the ledger, and the factory loop."""

from __future__ import annotations

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests.review_loop._ledger import (
    _ACCEPT,
    _CORRECT,
    _EDGE,
    F_MUST_FIX,
    F_SHOULD_FIX,
    FIX_PENDING,
    Ledger,
    _check,
    _commit,
    _f_must_fix_round_1,
    _factory,
    _finding,
    _fu,
    _git,
    _obj,
    _pushes,
    _unchecked_round,
)

from review_loop import vcs  # type: ignore[import-not-found]  # isort: skip


def _labels_unread(led: Ledger) -> None:
    def unread(issue: int) -> dict[str, str]:
        raise AssertionError("the labels are read once, at round 1")

    led.monkeypatch.setattr(vcs, "_task_axes", unread)


def test_start_round_records_the_lane_at_round_1(led: Ledger) -> None:
    """The lane is read from the labels once, and recorded."""
    _factory(led)
    led.start()
    assert led.data()["lane"] == "feature-factory"
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted")
    led.ok("close-round")
    _commit(led.repo, "a.py", "fix\n")
    _labels_unread(led)
    assert led.start()["roster"] == []  # round 2 reads the recorded lane: a factory check round


def test_a_ledger_without_a_lane_runs_the_product_loop(led: Ledger) -> None:
    """An in-flight ledger (no ``lane``) keeps today's loop, its roster read from the labels."""
    _factory(led)
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("accepted", None)})
    data = led.data()
    del data["lane"]
    led.write(data)
    led.commit_ledger()
    assert led.next()["action"] == "fix-then-review"
    _commit(led.repo, "a.py", "fix\n")
    out = led.start()
    assert (out["mode"], out["roster"]) == ("full", [_EDGE, _CORRECT, _ACCEPT])
    assert "lane" not in led.data()


def test_factory_round_1_with_should_fix_only_ends_with_an_unreviewed_fix(led: Ledger, issues: FakeGitHub) -> None:
    """``fix-then-finish``, then ``cap --decision fixed``, then done; no follow-up candidate."""
    led.load(F_SHOULD_FIX)
    out = led.next()
    assert (out["action"], out["fix"], out["max"]) == ("fix-then-finish", ["F-001"], 2)
    assert [f["id"] for f in out["findings"]] == ["F-001"]
    _commit(led.repo, "a.py", "the fix\n")
    assert led.next()["action"] == "fix-then-finish"  # a committed fix opens no round
    out = led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    head = _git(led.repo, "log", "-1", "--format=%H", "--", "a.py").strip()
    assert out["closed"] == {"round": 1, "note": None, "decision": "fixed", "head": head}
    assert out["next"]["action"] == led.next()["action"] == "done"
    assert _fu(led)["candidates"] == []
    pushed = _pushes(led)
    led.ok("finish")
    assert pushed and "not reviewed" in led.comments[0]["body"].splitlines()[2]


def test_factory_round_1_must_fix_leads_to_a_check_round(led: Ledger) -> None:
    """Round 2 is a check round (no reviewer), whatever the fix touched."""
    led.load(F_MUST_FIX)
    assert led.next()["action"] == "review"
    out = led.start()
    assert (out["round"], out["mode"], out["roster"], out["brief"]) == (2, "check", [], None)
    assert out["reason"]


def test_factory_fix_without_a_commit_is_a_check_round(led: Ledger) -> None:
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    assert led.next()["action"] == "fix-then-review"
    out = led.start("--fixed-no-commit")
    assert (out["round"], out["mode"], out["roster"]) == (2, "check", [])


def test_factory_round_2_resolved_is_done(led: Ledger) -> None:
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001")]))
    assert led.next()["action"] == "done"


def test_factory_round_2_still_present_must_fix_asks_the_cap(led: Ledger) -> None:
    """The choice is "fix, no further review" or "leave as a follow-up"; never a round 3."""
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    out = led.next()
    assert (out["action"], out["reason"], out["max"], out["fix"]) == ("ask-user", "cap", 2, ["F-001"])
    question = out["question"]
    assert question["text"] == "Round 2 is the last review of a factory task: F-001 (a title) still to fix."
    assert [o["label"] for o in question["options"]] == ["fix, no further review", "leave as a follow-up"]
    assert "cap --issue 7 --decision fixed --fixed F-001" in question["options"][0]["then"]
    assert "cap --issue 7 --decision finish" in question["options"][1]["then"]
    assert "factory" in led.fail("cap", "--decision", "extend")["error"]
    _commit(led.repo, "a.py", "fixed again\n")
    assert led.next()["action"] == "ask-user"  # no review of the late fix
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    assert led.next()["action"] == "done"
    assert _fu(led)["candidates"] == []


def test_factory_cap_left_as_a_follow_up(led: Ledger) -> None:
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    led.ok("cap", "--decision", "finish")
    assert led.next()["action"] == "done"
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "unfixed-at-stop")]


def test_factory_round_2_still_present_should_fix_is_fixed_then_finished(led: Ledger) -> None:
    """A should-fix left after the check is fixed with no further review."""
    _f_must_fix_round_1(led, "C-2")
    led.round(
        _obj([], [_check("F-001"), _check("F-002", "STILL-PRESENT")]),
        {"F-002": ("accepted", None)},
    )
    out = led.next()
    assert (out["action"], out["fix"]) == ("fix-then-finish", ["F-002"])


@pytest.mark.parametrize(("answer", "candidates"), [("fixed --fixed F-001", []), ("finish", ["F-001"])])
def test_factory_unverified_check_asks_without_a_rerun(led: Ledger, answer: str, candidates: list[str]) -> None:
    led.load(F_MUST_FIX)
    _unchecked_round(led)
    out = led.next()
    assert (out["action"], out["reason"], out["unchecked"]) == ("ask-user", "unverified", ["F-001"])
    labels = [o["label"] for o in out["question"]["options"]]
    assert labels == ["fix, no further review", "leave as a follow-up"]
    assert "cap --issue 7 --decision fixed" in out["question"]["options"][0]["then"]
    led.ok("cap", "--decision", *answer.split())
    assert led.next()["action"] == "done"
    assert [c["key"] for c in _fu(led)["candidates"]] == candidates


def test_factory_code_after_a_clean_round_is_done(led: Ledger) -> None:
    """CI judges code committed after the last review."""
    _factory(led)
    led.round(_obj())
    _commit(led.repo, "a.py", "landed after the review\n")
    assert led.next()["action"] == "done"


def test_factory_refuses_a_round_2_without_a_must_fix(led: Ledger) -> None:
    led.load(F_SHOULD_FIX)
    _commit(led.repo, "a.py", "the fix\n")
    before = led.path.read_bytes()
    err = led.fail("start-round")
    assert "must-fix" in err["error"] and err["hint"]
    assert led.path.read_bytes() == before


def test_factory_refuses_a_round_3(led: Ledger) -> None:
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001")]))
    _commit(led.repo, "a.py", "more\n")
    err = led.fail("start-round")
    assert "round 3" in err["error"] and err["hint"]


def test_cap_fixed_is_refused_in_a_product_lane(led: Ledger) -> None:
    led.load(FIX_PENDING)
    before = led.path.read_bytes()
    assert "factory" in led.fail("cap", "--decision", "fixed")["error"]
    assert led.path.read_bytes() == before


def test_cap_fixed_is_refused_on_a_dirty_worktree(led: Ledger) -> None:
    led.load(F_SHOULD_FIX)
    (led.repo / "a.py").write_text("half a fix\n", encoding="utf-8")
    before = led.path.read_bytes()
    assert led.fail("cap", "--decision", "fixed")["files"] == ["a.py"]
    assert led.path.read_bytes() == before


def test_factory_cap_requires_its_question(led: Ledger) -> None:
    """``fixed`` answers fix-then-finish or a question."""
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})  # fix-then-review: round 2 is due
    assert led.fail("cap", "--decision", "fixed")["action"] == "fix-then-review"
