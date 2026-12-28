"""The settled list: what the verifier settled without asking, and the user's change of one until the merge."""

from __future__ import annotations

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests.review_loop._ledger import (
    _CHOICE,
    SETTLED_1,
    SUPERSEDED,
    Ledger,
    _breach,
    _check,
    _commit,
    _drop,
    _empty_rounds,
    _factory,
    _file,
    _finding,
    _fu,
    _git,
    _head,
    _keys,
    _obj,
    _pushes,
    _settled,
    _stop,
    _unfixed,
)

# ---------------------------------------------------------------------------
# The settled list: what the verifier settled without asking, and
# the user's change of one until the merge
# ---------------------------------------------------------------------------


def _listed(fid: str, note: str = _CHOICE) -> dict[str, str]:
    return {"id": fid, "title": "a title", "where": "a.py:1", "note": note}


def _closed_factory_loop(led: Ledger) -> None:
    """A factory loop over: round 1 settled a choice, its fix is committed, ``cap --decision fixed --fixed``, ``finish``."""
    _factory(led)
    led.triaged(_obj([_settled()]))
    _commit(led.repo, "a.py", "the fix\n")
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    led.ok("finish")


def test_triage_lists_the_settled_findings_it_accepts(led: Ledger) -> None:
    """With the note, again on a second run; never a nice-to-have, nor a finding that settles nothing."""
    led.start()
    led.add(_obj([_settled("C-1"), _finding("C-2"), _settled("C-3", "nice-to-have"), _settled("C-4", "must-fix")]))
    assert led.ok("triage")["settled"] == [_listed("F-001"), _listed("F-004")]
    assert led.ok("triage")["settled"] == [_listed("F-001"), _listed("F-004")]
    led.ok("close-round")
    assert led.ok("triage")["settled"] == [_listed("F-001"), _listed("F-004")]


def test_triage_does_not_list_a_settled_should_fix_of_round_3(led: Ledger) -> None:
    """Nothing is fixed, so nothing was chosen for the user."""
    _empty_rounds(led, 2)
    assert led.triaged(_obj([_settled()]))["settled"] == []


def test_triage_lists_only_its_round_and_finish_every_round(led: Ledger, issues: FakeGitHub) -> None:
    """``finish`` lists the findings of the whole ledger, the resolved ones included."""
    led.triaged(_obj([_settled(note="first")]))
    _commit(led.repo, "a.py", "two\n")
    second = _obj([_settled(note="second"), _settled("C-2", note="third")], [_check("F-001")])
    assert led.triaged(second)["settled"] == [_listed("F-002", "second"), _listed("F-003", "third")]
    _commit(led.repo, "a.py", "three\n")
    led.triaged(_obj([], [_check("F-002"), _check("F-003")]))
    _pushes(led)
    everything = [_listed("F-001", "first"), _listed("F-002", "second"), _listed("F-003", "third")]
    assert led.ok("finish")["settled"] == everything
    assert led.ok("finish")["settled"] == everything
    led.set("F-002", "rejected", "user")
    led.ok("close-round")
    assert led.ok("finish")["settled"] == [everything[0], everything[2]]


@pytest.mark.parametrize(
    ("answer", "moment"),
    [
        ("another option", "before close-round"),
        ("skip", "after close-round"),
        ("follow-up", "resolved"),
        ("another option", "closed loop"),
    ],
    ids=[
        "another option-before close-round",
        "skip-after close-round",
        "follow-up-resolved",
        "another option-closed loop",
    ],
)
def test_set_changes_a_settled_finding(led: Ledger, answer: str, moment: str) -> None:
    """The user changes what was settled for them, at any moment until the merge, with any answer."""
    _pushes(led)
    n, before = 1, "accepted"
    if moment == "before close-round":
        led.start()
        led.add(_obj([_settled()]))
        led.ok("triage")
    elif moment == "closed loop":
        _closed_factory_loop(led)
    else:
        led.load(SETTLED_1)
    if moment == "resolved":
        _commit(led.repo, "a.py", "two\n")
        led.triaged(_obj([], [_check("F-001")]))
        n, before = 2, "resolved"
    closed = led.data().get("closed")
    args = {
        "another option": ["--to", "accepted", "--note", "(b) reword the contract"],
        "skip": ["--to", "rejected", "--by", "user", "--note", "(c) leave it"],
        "follow-up": ["--to", "rejected", "--by", "user", "--followup"],
    }[answer]
    out = led.ok("set", "--id", "F-001", *args)
    to = args[1]
    assert out == {"id": "F-001", "state": to, "superseded": None}
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"], f["decided_round"]) == (to, "user" if to == "rejected" else None, n)
    reopened, decided = f["history"][-2:]
    assert (reopened["round"], reopened["from"], reopened["to"]) == (n, before, "open")
    assert reopened["note"].startswith("reopened by the user")
    assert (decided["from"], decided["to"]) == ("open", to)
    if answer == "follow-up":
        assert (f["note"], decided["note"]) == (_CHOICE, "user: left for a follow-up")
    else:
        assert (f["note"], decided["note"]) == (args[-1], f"user: {args[-1]}")
        assert _CHOICE in reopened["note"]
    assert led.data().get("closed") == closed
    assert led.ok("triage")["settled"] == []


def test_set_changes_a_settled_finding_as_often_as_the_user_wants(led: Ledger) -> None:
    """Until the merge, on a closed loop too: skip, then the fix back, then the other option."""
    _pushes(led)
    _closed_factory_loop(led)
    led.set("F-001", "rejected", "user")
    led.ok("close-round")
    led.set("F-001", "accepted", note="(a) after all")
    led.ok("close-round")
    led.set("F-001", "accepted", note="(b) in the end")
    f = led.finding("F-001")
    assert (f["state"], f["note"]) == ("accepted", "(b) in the end")
    steps = [h["note"].partition(";")[0] for h in f["history"][2:]]
    reopened = "reopened by the user after the loop was closed"
    assert steps == [reopened, "user: skip", reopened, "user: (a) after all", reopened, "user: (b) in the end"]
    led.ok("close-round", "--fixed", "F-001")
    assert led.next()["action"] == "done"
    assert led.ok("finish")["settled"] == []


def test_a_finding_the_user_changed_never_comes_back_in_the_list(led: Ledger) -> None:
    """Its new fix did not land: accepted again by default, it is still the user's choice."""
    led.load(SETTLED_1)
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "half of it\n")
    led.ok("close-round")
    out = led.triaged(_obj([], [_check("F-001", "STILL-PRESENT")]))
    assert (out["applied"][0]["by"], out["settled"]) == ("auto", [])
    led.set("F-001", "rejected", "user")  # still the user's to change
    assert led.finding("F-001")["state"] == "rejected"


def test_a_user_decision_on_an_open_settled_finding_keeps_it_out_of_the_list(led: Ledger) -> None:
    """The same when the user decided it before any default did."""
    led.start()
    led.add(_obj([_settled(needs_user=True)]))
    led.set("F-001", "accepted")
    led.ok("close-round")
    _commit(led.repo, "a.py", "half of it\n")
    led.start()
    led.add(_obj([], [_check("F-001", "STILL-PRESENT")]))
    data = led.data()
    data["findings"][0]["needs_user"] = False
    led.write(data)
    assert led.ok("triage")["settled"] == []


def test_a_change_after_the_user_stopped_the_loop_is_no_follow_up(led: Ledger) -> None:
    """The change is committed and named, so only what the stop left unfixed is a candidate; the comment says what holds now."""
    _pushes(led)
    _factory(led)
    led.triaged(_obj([_settled(), _finding("C-2")]))
    _commit(led.repo, "a.py", "two\n")
    led.triaged(_obj([], [_check("F-001"), _check("F-002", "STILL-PRESENT")]))
    led.ok("cap", "--decision", "finish")
    _drop(led, "F-002")
    led.ok("finish")
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    assert led.next()["action"] == "done"
    assert _fu(led)["candidates"] == []
    assert led.ok("finish")["comment"] == "updated"
    assert led.ok("finish")["comment"] == "already there"


def test_a_change_whose_fix_did_not_land_is_left_behind_by_a_stop(led: Ledger) -> None:
    """The check reopened it after the user's change: at the stop it is unfixed like any other."""
    _factory(led)
    led.triaged(_obj([_settled(severity="must-fix")]))
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "half of it\n")
    led.ok("close-round")
    led.triaged(_obj([], [_check("F-001", "STILL-PRESENT")]))
    led.ok("cap", "--decision", "finish")
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "unfixed-at-stop")]


@pytest.mark.parametrize("commit", [False, True], ids=["no commit", "a commit of something else"])
def test_a_skip_corrected_before_the_stop_is_left_behind_by_it(led: Ledger, commit: bool) -> None:
    """A "skip" turned into "fix" in the triage of the round where the user then stops the loop: nothing was fixed,
    whatever was committed since."""
    _empty_rounds(led, 3)
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "rejected", "user")
    led.set("F-001", "accepted")
    led.ok("close-round")
    if commit:
        _commit(led.repo, "b.py", "something else\n")
        assert "F-001 (a title) still to fix" in led.next()["question"]["text"]
    led.ok("cap", "--decision", "finish")
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "unfixed-at-stop")]


def test_a_change_committed_after_the_last_round_is_done_at_the_stop(led: Ledger) -> None:
    """The rounds are used up and nothing is left to fix; the user then turns a "skip" and a breach that they kept into
    fixes, which are committed and named. One more round is offered, and a stop there records what is true: a change fixed is
    neither left for a follow-up, nor a principle knowingly broken."""
    _empty_rounds(led, 3)
    kept = {"F-001": ("rejected", "user"), "F-002": ("rejected", "user")}
    led.round(_obj([_finding(), _breach(key="C-2")]), kept)
    assert led.next()["action"] == "done"
    led.set("F-001", "accepted")
    led.set("F-002", "accepted")
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-002")
    question = led.next()["question"]
    assert "still to fix" not in question["text"] and "F-001" in question["text"]
    assert "cap --issue" in question["options"][0]["then"] and "extend" in question["options"][0]["then"]
    assert _stop(led)["label"] == "stop the review"
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _fu(led)["candidates"] == []
    assert [led.finding(fid)["state"] for fid in ("F-001", "F-002")] == ["accepted", "accepted"]
    # A commit made after the stop changes nothing to what the stop recorded.
    _commit(led.repo, "b.py", "later\n")
    assert _fu(led)["candidates"] == []


@pytest.mark.parametrize("between", [False, True], ids=["file it after all", "fix it, then no"])
def test_a_follow_up_asked_for_again_is_offered_again(led: Ledger, issues: FakeGitHub, between: bool) -> None:
    """The user declined the issue, then wants it: their last decision counts. One already filed stays as it is."""
    led.start()
    led.add(_obj([_finding("C-1", needs_user=True), _finding("C-2", title="other", needs_user=True)]))
    again = ["--to", "rejected", "--by", "user", "--followup"]
    for fid in ("F-001", "F-002"):
        led.ok("set", "--id", fid, *again)
    led.ok("close-round")
    _drop(led, "F-001,F-002")
    if between:
        led.set("F-001", "accepted")
    led.ok("set", "--id", "F-001", *again)
    assert _keys(_fu(led)) == ["F-001"]
    assert _fu(led)["recorded"] == [{"keys": ["F-002"], "outcome": "dropped", "reason": "not yet"}]
    _file(led, "F-001")
    led.set("F-001", "accepted")
    led.ok("set", "--id", "F-001", *again)
    assert _keys(_fu(led)) == []
    assert [record["outcome"] for record in _fu(led)["recorded"]] == ["dropped", "filed"]


@pytest.mark.parametrize("reviewed", [False, True], ids=["closed-loop", "new-round"])
def test_a_skip_corrected_after_finish_corrects_the_comment(led: Ledger, reviewed: bool) -> None:
    """The pull request never goes on saying that the user refused a fix that they then asked for: its one comment is
    updated, whether a new round followed or not."""
    _pushes(led)
    if not reviewed:
        _factory(led)
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("rejected", "user")})
    assert led.ok("finish")["comment"] == "posted"
    assert "| rejected | user |" in led.comments[0]["body"]
    led.set("F-001", "accepted")
    _commit(led.repo, "a.py", "the fix\n")
    led.ok("close-round")
    if reviewed:
        led.triaged(_obj([], [_check("F-001")]))
    else:
        led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    assert led.ok("finish")["comment"] == "updated"
    (comment,) = led.comments
    assert "0 skipped" in comment["body"] and "rejected" not in comment["body"]


def test_finish_does_not_list_a_settled_finding_skipped_by_default(led: Ledger) -> None:
    """A nice-to-have, and a should-fix of round 3: nothing was fixed."""
    _empty_rounds(led, 2)
    led.triaged(_obj([_settled(), _settled("C-2", "nice-to-have")]))
    _drop(led, "F-001")
    _pushes(led)
    assert led.ok("finish")["settled"] == []


@pytest.mark.parametrize("committed", [True, False])
@pytest.mark.parametrize("accepted_by", ["default", "user"])
def test_set_takes_the_users_no_to_an_accepted_fix(led: Ledger, committed: bool, accepted_by: str) -> None:
    """A fix that settled nothing — accepted by default, or by the user — may still be refused: its fix would change
    the user's surface, which only the user decides. It goes back to ``open``, then takes the user's decision."""
    led.start()
    led.add(_obj([_finding()]))
    if accepted_by == "user":
        led.set("F-001", "accepted", note="fix")
    led.ok("triage")
    if committed:
        led.ok("close-round")
    out = led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", "--note", "it would change the release")
    assert out == {"id": "F-001", "state": "rejected", "superseded": None}
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"]) == ("rejected", "user")
    reopened, decided = f["history"][-2:]
    assert (reopened["from"], reopened["to"]) == ("accepted", "open")
    assert reopened["note"].startswith("reopened by the user")
    assert (decided["from"], decided["to"], decided["note"]) == (
        "open",
        "rejected",
        "user: it would change the release",
    )
    led.ok("close-round")
    assert led.next()["action"] != "fix-then-review"


def test_a_repeated_set_reopens_nothing(led: Ledger) -> None:
    """The same answer recorded twice — a batch of ``set`` run again — is no change by the user: the finding keeps its
    one decision, and stays a candidate when the loop stops with it unfixed."""
    _empty_rounds(led, 3)
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted", note="(a) the fix")
    history = led.finding("F-001")["history"]
    assert led.set("F-001", "accepted", note="(a) the fix") == {"id": "F-001", "state": "accepted", "superseded": None}
    assert led.finding("F-001")["history"] == history
    led.ok("close-round")
    led.ok("cap", "--decision", "finish")
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "unfixed-at-stop")]


def test_refusing_an_accepted_flip_flop_restores_the_fix_it_undid(led: Ledger) -> None:
    """The undo is refused, so the fix it undid stands again: back in its state, checked like any other."""
    led.load(SUPERSEDED)
    undone = led.finding("F-001")
    (entry,) = [h for h in undone["history"] if h["to"] == "superseded"]
    led.start()
    led.add(_obj([], [_check("F-002")]))
    led.ok("triage")
    led.set("F-002", "rejected", "user")
    f = led.finding("F-001")
    assert f["state"] == entry["from"]
    assert (f["history"][-1]["from"], f["history"][-1]["to"]) == ("superseded", entry["from"])
    assert "F-002" in f["history"][-1]["note"]


@pytest.mark.parametrize("answer", ["skip", "follow-up", "re-raised"])
def test_set_takes_back_the_users_own_rejection(led: Ledger, answer: str) -> None:
    """A "skip" or a follow-up clicked by mistake becomes "fix", on a committed ledger too: the finding is then to fix
    and to check as any other, and no longer a candidate. A re-raise that triage rejected by default changes nothing
    to whose rejection it is."""
    followup = ["--followup"] if answer == "follow-up" else []
    led.start()
    led.add(_obj([_finding(needs_user=True)]))
    led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", *followup)
    led.ok("close-round")
    n = 1
    if answer == "re-raised":
        _commit(led.repo, "a.py", "two\n")
        led.triaged(_obj([_finding(kind="FLIP-FLOP", ref="F-001", severity="nice-to-have")]))
        assert led.finding("F-001")["rejected_by"] == "default-skip"
        n = 2
    assert led.set("F-001", "accepted", note="fix it") == {"id": "F-001", "state": "accepted", "superseded": None}
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"], f["decided_round"]) == ("accepted", None, n)
    reopened, decided = f["history"][-2:]
    assert (reopened["from"], reopened["to"]) == ("rejected", "open")
    assert reopened["note"].startswith("reopened by the user")
    assert (decided["from"], decided["to"], decided["note"]) == ("open", "accepted", "user: fix it")
    assert _fu(led)["candidates"] == []
    led.ok("close-round")
    step = led.next()
    assert (step["action"], [item["id"] for item in step["findings"]]) == ("fix-then-review", ["F-001"])
    _commit(led.repo, "a.py", "the fix\n")
    led.triaged(_obj([], [_check("F-001")]))
    assert led.finding("F-001")["state"] == "resolved"


def test_set_gives_again_a_fix_that_a_late_default_skipped(led: Ledger) -> None:
    """The user said "fix"; the fix landed, and round 3 left aside by default another defect found there: the user may
    still have it fixed now."""
    _empty_rounds(led, 1)
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "the fix\n")
    led.triaged(_obj([_finding(severity="should-fix", kind="REOPENS", ref="F-001")], [_check("F-001")]))
    assert led.finding("F-001")["rejected_by"] == "default-skip"
    assert led.set("F-001", "accepted")["state"] == "accepted"
    assert _fu(led)["candidates"] == []


def test_set_still_refuses_a_rejection_the_user_did_not_make(led: Ledger) -> None:
    """A finding rejected by a default, or by the verifier, stays as it is."""
    led.start()
    led.add(_obj([_finding(severity="nice-to-have"), _finding("C-2", severity="nice-to-have", verdict="REFUTED")]))
    assert [led.finding(fid)["rejected_by"] for fid in ("F-001", "F-002")] == ["default-skip", "verifier"]
    before = led.path.read_text(encoding="utf-8")
    for fid in ("F-001", "F-002"):
        assert led.fail("set", "--id", fid, "--to", "accepted")["id"] == fid
    assert led.path.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("args", [["--to", "rejected"], ["--to", "accepted", "--followup"]])
def test_set_refusals_leave_a_settled_finding_as_it_is(led: Ledger, args: list[str]) -> None:
    led.load(SETTLED_1)
    led.fail("set", "--id", "F-001", *args)
    assert led.finding("F-001")["state"] == "accepted"
    assert _git(led.repo, "status", "--porcelain") == ""


def test_set_on_a_settled_finding_waits_for_the_started_round(led: Ledger) -> None:
    """A started round with no findings recorded: the decision would be lost if the round were redone."""
    led.load(SETTLED_1)
    _commit(led.repo, "a.py", "two\n")
    led.start()
    assert "not added yet" in led.fail("set", "--id", "F-001", "--to", "rejected", "--by", "user")["error"]


@pytest.mark.parametrize("answer", ["another option", "follow-up"])
def test_a_change_on_a_closed_factory_loop_ends_with_the_same_finish(
    led: Ledger, issues: FakeGitHub, answer: str
) -> None:
    """``set``, the new commit, ``close-round --fixed``, ``next-round`` (``done``), ``finish``: still one PR comment, which says
    what holds now."""
    pushed = _pushes(led)
    _closed_factory_loop(led)
    if answer == "another option":
        led.set("F-001", "accepted", note="(b) reword the contract")
    else:
        led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", "--followup")
    _commit(led.repo, "a.py", "the other way\n")
    assert led.ok("close-round")["committed"] is True
    assert led.next()["action"] == "done"
    if answer == "another option":
        # The last fixes were named by ``cap --decision fixed --fixed``: not this one, which came after.
        assert _unfixed(led) == ["F-001"]
        led.ok("close-round", "--fixed", "F-001")
    if answer == "follow-up":
        assert led.fail("finish")["keys"] == ["F-001"]
        _file(led, "F-001")
    out = led.ok("finish")
    assert (out["comment"], out["settled"]) == ("updated", [])
    assert pushed[-1] == _head(led.repo)
    (comment,) = led.comments
    # It was committed after the last fixes.
    assert "Not reviewed after round 1: code of the task." in comment["body"]
    assert ("| rejected | user |" in comment["body"]) is (answer == "follow-up")


def test_a_change_in_a_product_loop_is_reviewed(led: Ledger) -> None:
    """The existing rules apply: the code committed after the change is reviewed."""
    led.load(SETTLED_1)
    _commit(led.repo, "a.py", "two\n")
    led.triaged(_obj([], [_check("F-001")]))
    assert led.next()["action"] == "done"
    led.set("F-001", "accepted")
    _commit(led.repo, "a.py", "three\n")
    led.ok("close-round")
    assert led.next()["action"] == "review"
