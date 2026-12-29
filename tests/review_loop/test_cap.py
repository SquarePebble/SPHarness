"""``cap``: the end of the loop, one more round, and the user's stop at any moment."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests.review_loop._ledger import (
    _ACCEPT,
    _BREACH_TITLES,
    _CORRECT,
    _D1,
    _EDGE,
    ACCEPTED_1,
    CLOSED,
    EMPTY_1,
    F_MUST_FIX,
    F_SHOULD_FIX,
    FIX_PENDING,
    ROUNDS_4,
    STORY_REL,
    UNCHECKED,
    Ledger,
    State,
    _asked,
    _breach,
    _check,
    _commit,
    _drop,
    _empty_rounds,
    _factory,
    _finding,
    _fu,
    _git,
    _head,
    _keys,
    _loaded,
    _n_decided_uncommitted,
    _obj,
    _pushes,
    _story,
    _unchecked_round,
)

from review_loop import finish  # type: ignore[import-not-found]  # isort: skip


# ---------------------------------------------------------------------------
# Cap
# ---------------------------------------------------------------------------


def test_cap_finish_records_closed(led: Ledger) -> None:
    led.load(ROUNDS_4)
    out = led.ok("cap", "--decision", "finish", "--note", "good enough")
    assert (out["decision"], out["closed"]) == ("finish", {"round": 4, "note": "good enough"})
    assert led.data()["closed"] == {"round": 4, "note": "good enough"}
    nxt = led.next()  # the answer not committed yet
    assert out["next"] == nxt
    assert (nxt["action"], nxt["round"], nxt["fix"]) == ("done", 4, ["F-004"])
    assert led.finding("F-004")["state"] == "accepted"  # left as it was: the PR comment lists it


def test_a_loop_that_the_orchestrator_stops_says_so(led: Ledger) -> None:
    """In a led phase, the stop is not the user's: neither the PR comment nor the next action says that it is."""
    led.load(ROUNDS_4)
    led.ok("cap", "--decision", "finish", "--note", "orchestrator's answer: finish — the epic leaves it out")
    summary = finish._summary(led.data(), [])
    assert "Stopped by the orchestrator at round 4: finish — the epic leaves it out." in summary
    assert "by the user" not in summary
    assert "user" not in led.next()["reason"]


def test_a_round_that_the_orchestrator_grants_says_so(led: Ledger) -> None:
    """Its answer is kept with its reason, in the ledger and in the PR comment."""
    led.load(ROUNDS_4)
    note = "orchestrator's answer: one more round — the epic asks for it"
    assert led.ok("cap", "--decision", "extend", "--note", note)["max_review_rounds"] == 5
    assert led.data()["extensions"] == [{"round": 4, "note": note}]
    summary = finish._summary(led.data(), [])
    assert (
        "One more round after round 4, granted by the orchestrator: one more round — the epic asks for it." in summary
    )


def test_a_last_fix_that_the_orchestrator_leaves_unreviewed_says_so(led: Ledger) -> None:
    """The end of a factory task's loop, answered by the orchestrator."""
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    _unchecked_round(led)
    note = "orchestrator's answer: fix, no further review — only a wording"
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001", "--note", note)
    summary = finish._summary(led.data(), [])
    assert "Fixed at the end and not reviewed: F-001 (a title)." in summary
    assert "Decided by the orchestrator: fix, no further review — only a wording." in summary


def test_the_orchestrator_never_keeps_a_breach(led: Ledger) -> None:
    """A principle knowingly broken is the user's decision alone: the stop that would keep one is refused."""
    _empty_rounds(led, 3)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    err = led.fail("cap", "--decision", "finish", "--note", "orchestrator's answer: finish — it is small")
    assert err["keys"] == ["F-001"] and "user" in err["error"]
    assert "closed" not in led.data()


@pytest.mark.parametrize("followup", [[], ["--followup"]], ids=["skip", "follow-up"])
def test_the_orchestrator_never_rejects_a_breach(led: Ledger, followup: list[str]) -> None:
    """Nor does its answer to the question keep one, or leave it for later; the user's own answer does."""
    led.start()
    led.add(_obj([_breach()]))
    led.ok("triage")
    before = led.path.read_bytes()
    reject = ("set", "--id", "F-001", "--to", "rejected", "--by", "user", *followup)
    err = led.fail(*reject, "--note", "orchestrator's answer: keep it — the epic asks for it")
    assert err["keys"] == ["F-001"] and "user" in err["error"]
    assert led.path.read_bytes() == before
    led.ok(*reject)
    assert led.finding("F-001")["state"] == "rejected"


@pytest.mark.parametrize("fixed", [False, True])
def test_cap_extend_raises_the_cap_by_one_round(led: Ledger, fixed: bool) -> None:
    """The answer is committed, alone and under no round's name; what follows is the fix, or the round when the fix is
    committed already."""
    led.load(ROUNDS_4)
    before = _head(led.repo)
    if fixed:
        before = _commit(led.repo, "a.py", "fix 4\n")
    out = led.ok("cap", "--decision", "extend")
    assert (out["decision"], out["max_review_rounds"]) == ("extend", 5)
    assert (out["next"]["action"], out["next"]["max"]) == ("review" if fixed else "fix-then-review", 5)
    assert out["next"] == led.next()
    [subject] = _git(led.repo, "log", "--format=%s", f"{before}..HEAD").splitlines()
    assert "review round 4" not in subject
    assert led.data()["max_review_rounds"] == 5
    assert "closed" not in led.data()


@pytest.mark.parametrize(
    ("state", "decision"), [(None, "extend"), (FIX_PENDING, "extend")], ids=["no-ledger", "fix-pending"]
)
def test_cap_extend_requires_its_question(led: Ledger, state: State | None, decision: str) -> None:
    if state is not None:
        led.load(state)
    before = led.path.read_bytes() if led.path.exists() else None
    err = led.fail("cap", "--decision", decision)
    assert err["action"] == led.next()["action"] != "ask-user"
    assert (led.path.read_bytes() if led.path.exists() else None) == before


def test_cap_extend_only_answers_the_cap(led: Ledger) -> None:
    led.load(UNCHECKED)
    before = led.path.read_bytes()
    assert led.fail("cap", "--decision", "extend")["reason"] == "unverified"
    assert led.path.read_bytes() == before


# ---------------------------------------------------------------------------
# The user stops the review, or asks for one, at any moment
# ---------------------------------------------------------------------------


def _s_no_round(led: Ledger) -> None:
    _story(led, _D1)
    _git(led.repo, "add", STORY_REL)
    _git(led.repo, "commit", "-q", "-m", "story")


def _s_first_round_running(led: Ledger) -> None:
    led.start()


def _s_round_running(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.consolidate(1)


def _s_triage(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(), _asked("C-2", severity="should-fix")]))


def _s_factory_last_fix(led: Ledger) -> None:
    led.load(F_SHOULD_FIX)


# case → (builder, the action when the user stops, --fixed, the round of the stop, the follow-ups that it leaves)
_STOPS: dict[str, tuple[Callable[[Ledger], None], str, str | None, int, list[str]]] = {
    "code-changed": (_loaded(EMPTY_1), "review", None, 1, []),
    "fix-committed": (_loaded(ACCEPTED_1), "review", "F-001", 1, []),
    "fix-committed-not-named": (_loaded(ACCEPTED_1), "review", None, 1, ["F-001"]),
    "round-running": (_s_round_running, "review", "F-001", 1, []),
    "first-round-running": (_s_first_round_running, "review", None, 0, []),
    "no-round": (_s_no_round, "review", None, 0, ["D-1"]),
    "fix-pending": (_loaded(FIX_PENDING), "fix-then-review", None, 1, ["F-001"]),
    "factory-last-fix": (_s_factory_last_fix, "fix-then-finish", None, 1, ["F-001"]),
    "open-findings": (_s_triage, "triage", None, 1, ["F-001", "F-002"]),
    "not-committed": (_n_decided_uncommitted, "triage", None, 1, ["F-001"]),
    "question": (_loaded(ROUNDS_4), "ask-user", None, 4, ["F-004"]),
}


@pytest.mark.parametrize("case", sorted(_STOPS))
def test_the_user_s_stop_is_recorded_at_every_action(led: Ledger, issues: FakeGitHub, case: str) -> None:
    """Whatever the ledger asks for next: the stop closes the loop, what it leaves is offered, the comment is posted."""
    build, action, fixed, n, left = _STOPS[case]
    build(led)
    assert led.next()["action"] == action
    named = ("--fixed", fixed) if fixed else ()
    out = led.ok("cap", "--decision", "finish", "--note", "enough", *named)
    assert (out["decision"], out["closed"]) == ("finish", {"round": n, "note": "enough"})
    assert out["next"]["action"] == led.next()["action"] == "done"
    assert _keys(_fu(led)) == left
    for key in left:
        _drop(led, key)
    _pushes(led)
    assert led.ok("finish")["comment"] == "posted"
    assert f"Stopped by the user at round {n}: enough." in led.comments[0]["body"]
    assert led.fail("cap", "--decision", "finish")["action"] == "done"  # nothing is left to stop


def test_a_stop_leaves_what_was_not_answered_as_the_user_s_follow_up(led: Ledger) -> None:
    _s_triage(led)
    note = "orchestrator's answer: finish — the epic leaves it out"
    led.ok("cap", "--decision", "finish", "--note", note)
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [
        ("F-001", "user-follow-up"),
        ("F-002", "user-follow-up"),
    ]
    assert led.finding("F-001")["rejected_by"] == "orchestrator"


def test_a_settled_choice_left_by_a_stop_keeps_its_options(led: Ledger) -> None:
    """The stop records what the user's own "follow-up" does."""
    led.start()
    led.add(_obj([_asked()]))
    data = led.data()
    data["findings"][0].update({"settled": True, "note": "A, not B"})
    led.write(data)
    led.ok("cap", "--decision", "finish")
    f = led.finding("F-001")
    assert (f["settled"], f["question"]["note"]) == (False, "A, not B")


def test_a_review_asked_for_after_a_stop_with_no_round_starts_at_round_1(led: Ledger) -> None:
    """Never over a stop that is not committed: the outcome of its follow-ups would be lost."""
    _s_no_round(led)
    led.ok("cap", "--decision", "finish")
    _drop(led, "D-1")
    assert led.fail("start-round", "--force-full")["hint"]
    assert led.data()["followups"]
    led.commit_ledger()
    out = led.start("--force-full")
    assert (out["round"], out["mode"]) == (1, "full")
    led.add(_obj())
    assert led.next()["action"] == "done"


def test_a_stop_over_a_review_asked_for_again_keeps_the_first_end(led: Ledger) -> None:
    led.load(CLOSED)
    led.start("--force-full")
    out = led.ok("cap", "--decision", "finish", "--note", "never mind")
    assert out["closed"] == {"round": 4, "note": "good enough"}
    assert out["next"]["action"] == "done"


def test_a_stop_refused_over_a_running_round_goes_through_once_repeated(led: Ledger) -> None:
    """The refusal asks for the same command again: the round is still there, though the loop had ended before it."""
    led.load(CLOSED)
    (left, *_) = [f["id"] for f in led.data()["findings"] if f["state"] == "accepted"]
    _commit(led.repo, "a.py", "the fix\n")
    led.start("--force-full")
    (led.repo / "b.py").write_text("something else\n", encoding="utf-8")
    stop = ("cap", "--decision", "finish", "--fixed")
    assert led.fail(*stop, "F-099")["wrong"] == ["F-099"]
    assert led.fail(*stop, left)["files"] == ["b.py"]
    _commit(led.repo, "b.py", "something else\n")
    assert led.ok(*stop, left)["next"]["action"] == "done"
    assert left not in [c["key"] for c in led.ok("followups")["candidates"]]


def test_a_stop_with_a_fix_it_cannot_record_writes_nothing(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    before = led.path.read_bytes()
    assert led.fail("cap", "--decision", "finish", "--fixed", "F-009")["wrong"] == ["F-009"]
    (led.repo / "a.py").write_text("half a fix\n", encoding="utf-8")
    assert led.fail("cap", "--decision", "finish", "--fixed", "F-001")["files"] == ["a.py"]
    assert led.path.read_bytes() == before


@pytest.mark.parametrize("answer", ["keep", "fix"])
@pytest.mark.parametrize("moment", ["open", "accepted", "round-running"])
def test_a_stop_asks_about_a_breach_first(led: Ledger, moment: str, answer: str) -> None:
    """A principle still broken is the user's decision: the stop waits for it, then goes through."""
    led.start()
    led.add(_obj([_breach()]))
    if moment != "open":
        led.set("F-001", "accepted")
        led.ok("close-round")
    if moment == "round-running":
        _commit(led.repo, "a.py", "half of the fix\n")
        led.start()
    recorded = {**led.data(), "rounds": led.data()["rounds"][:1]}
    err = led.fail("cap", "--decision", "finish", "--note", "enough")
    assert [(b["id"], b["title"], b["where"]) for b in err["breaches"]] == [("F-001", _BREACH_TITLES[1], "a.py:1")]
    assert err["hint"]
    assert led.data() == recorded  # but the round that was running, nothing changed
    if answer == "keep":
        led.set("F-001", "rejected", "user")
        led.ok("cap", "--decision", "finish")
    else:
        if moment == "open":
            led.set("F-001", "accepted")
        _commit(led.repo, "a.py", "the fix\n")
        led.ok("cap", "--decision", "finish", "--fixed", "F-001")
    assert led.next()["action"] == "done"
    assert _keys(_fu(led)) == []
    assert led.finding("F-001")["state"] == ("rejected" if answer == "keep" else "accepted")


@pytest.mark.parametrize("n", [2, 3])
def test_a_review_asked_for_runs_in_a_factory_task(led: Ledger, n: int) -> None:
    """The short loop limits what the agents start, not what the user asks for."""
    led.load(F_MUST_FIX)
    if n == 3:
        led.round(_obj([], [_check("F-001")]))
        assert "round 3" in led.fail("start-round")["error"]
    out = led.start("--force-full")
    assert (out["round"], out["mode"], out["reason"]) == (n, "full", "forced")
    assert out["roster"] == [_EDGE, _CORRECT, _ACCEPT]
    assert led.start()["mode"] == "full"  # interrupted, it is redone as it was asked for
    checks = [_check("F-001")] if n == 2 else []
    after = led.add(_obj([_finding(severity="should-fix")], checks))["next"]
    assert after["action"] == ("fix-then-finish" if n == 2 else "done")
