"""``consolidate`` and ``add``: a round recorded whole, and what it must not lose."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_NAMES
from SPHarness.tests.review_loop._ledger import (
    _DOC,
    _STILL,
    _VALIDATION_CASES,
    ACCEPTED_1,
    CLEAN_1,
    COMMITTED_UNFINISHED,
    INPUT_REL,
    ISSUE,
    LEDGER_REL,
    ROUNDS_2,
    Ledger,
    _asked,
    _before_round,
    _breach,
    _change,
    _check,
    _commit,
    _entry,
    _finding,
    _finish,
    _fu,
    _git,
    _grave,
    _head,
    _input,
    _keys,
    _merged,
    _obj,
    _option_b_missing_in,
    _plausible_breach,
    _reopens,
    _unfixed,
)

from review_loop import recording, store, vcs  # type: ignore[import-not-found]  # isort: skip


# ---------------------------------------------------------------------------
# consolidate, and the round the verifier did not answer (add --fallback)
# ---------------------------------------------------------------------------


def test_consolidate_keys_the_findings_and_writes_the_verifier_input(led: Ledger) -> None:
    """The script keys the merged findings and prepares what the verifier reads — it has no shell."""
    _commit(led.repo, "b.py", "two\n")
    led.start()
    out = led.ok(
        "consolidate", stdin=[_entry("first"), _entry("about the ledger", f"{LEDGER_REL}:3"), _entry("second", "b.py")]
    )
    assert out == {
        "round": 1,
        "keys": ["C-1", "C-2"],
        "invalid": ["about the ledger"],
        "verifier_input": INPUT_REL,
        "missing": out["missing"],
    }
    folder = led.repo / INPUT_REL
    assert json.loads((folder / "findings.json").read_text()) == [
        {"key": "C-1", **_entry("first")},
        {"key": "C-2", **_entry("second", "b.py")},
    ]
    about = json.loads((folder / "round.json").read_text())
    assert (about["round"], about["mode"], about["head"]) == (1, "full", _head(led.repo))
    assert about["story"] == SAMPLE_NAMES.story_path(ISSUE)
    assert "+two" in (folder / "diff.patch").read_text()
    assert json.loads((folder / "ledger.json").read_text())["rounds"][0]["n"] == 1
    # The folder ignores itself: only the ledger shows in the worktree.
    assert _git(led.repo, "status", "--porcelain", "--untracked-files=all") == f"?? {LEDGER_REL}"
    assert [c["key"] for c in led.data()["rounds"][-1]["consolidated"]] == ["C-1", "C-2"]


def test_consolidate_again_replaces_the_list(led: Ledger) -> None:
    led.start()
    led.ok("consolidate", stdin=[_entry("first")])
    assert led.ok("consolidate", stdin=[_entry("first"), _entry("the dropped one")])["keys"] == ["C-1", "C-2"]
    led.consolidates = False
    out = led.add(_obj([_finding("C-1"), _finding("C-2")]))
    assert set(out["findings"]) == {"C-1", "C-2"}
    assert "consolidated" not in led.data()["rounds"][-1]  # the list lives until the round is recorded


def test_consolidate_delta_round_diff_is_the_change_since_the_last_head(led: Ledger) -> None:
    led.load(ROUNDS_2)
    _commit(led.repo, "a.py", "three\n")
    assert led.start()["mode"] == "delta"
    led.monkeypatch.setattr(vcs, "_merge_base", None)  # a delta round's diff does not read the PR's base
    led.consolidate(0)
    patch = (led.repo / INPUT_REL / "diff.patch").read_text()
    assert "+three" in patch and "-fix 1" in patch and "review_ledger" not in patch
    ledger = json.loads((led.repo / INPUT_REL / "ledger.json").read_text())
    assert ledger["findings"][1]["file_changed"] is True  # the view the verifier judges relations from


@pytest.mark.parametrize(
    "stdin",
    [{"findings": []}, [{**_entry("x"), "severity": "blocker"}], [{**_entry("x"), "key": "C-9"}]],
    ids=["not-a-list", "bad-severity", "unknown-key"],
)
def test_consolidate_rejects_a_bad_list_and_writes_nothing(led: Ledger, stdin: Any) -> None:
    led.start()
    before = led.path.read_bytes()
    led.fail("consolidate", stdin=stdin)
    assert led.path.read_bytes() == before and not (led.repo / INPUT_REL / "findings.json").exists()


def test_consolidate_writes_nothing_when_the_pr_cannot_be_read(led: Ledger) -> None:
    def refuse(ctx: Any, *args: str, stdin: str | None = None) -> str:
        raise store.LedgerError(1, "gh pr view failed", detail="no PR")

    led.start()
    data = led.data()
    del data["rounds"][-1]["base_branch"]  # a round that an older script opened: the base is read on the PR
    led.write(data)
    before = led.path.read_bytes()
    led.monkeypatch.setattr(vcs, "_gh", refuse)
    assert led.fail("consolidate", stdin=[_entry("x")])["detail"] == "no PR"
    assert led.path.read_bytes() == before


def test_consolidate_needs_a_started_round(led: Ledger) -> None:
    assert "start-round" in led.fail("consolidate", stdin=[])["error"]
    led.load(CLEAN_1)
    assert "start-round" in led.fail("consolidate", stdin=[])["error"]


HUNTER, CORRECTNESS = "sph-review-edge-case-hunter", "sph-review-correctness-hunter"
VERIFIER = "sph-review-finding-verifier"


def _put_report(led: Ledger, agent: str, text: str = "No findings.") -> Path:
    path = led.repo / INPUT_REL / "reports" / f"{agent}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_start_round_writes_the_prompts_and_removes_the_old_reports(led: Ledger) -> None:
    """One prompt per reviewer of the roster, the round's brief; a report of an earlier round, whoever gave it, is
    never taken for one of this round. The roster is in the ledger. A check round has no reviewer, and removes too."""
    old = [_put_report(led, agent) for agent in (HUNTER, "sph-review-regression-proof", VERIFIER)]
    out = led.start()
    prompts = led.repo / INPUT_REL / "prompts"
    assert {path.stem: path.read_text(encoding="utf-8").strip() for path in prompts.iterdir()} == dict.fromkeys(
        out["roster"], out["brief"]
    )
    assert not any(path.exists() for path in old)
    assert led.data()["rounds"][-1]["roster"] == out["roster"]
    assert _git(led.repo, "status", "--porcelain", "--untracked-files=all") == f"?? {LEDGER_REL}"


def test_a_check_round_keeps_an_empty_roster_and_removes_the_reports(led: Ledger) -> None:
    _before_round(led, 3)
    _commit(led.repo, _DOC, "the fix\n")
    old = _put_report(led, HUNTER)
    assert led.start()["mode"] == "check"
    assert led.data()["rounds"][-1]["roster"] == [] and not old.exists()
    assert led.ok("consolidate", stdin=[])["missing"] == []
    assert "reports/" not in (led.repo / INPUT_REL / "prompts" / f"{VERIFIER}.md").read_text(encoding="utf-8")


def test_consolidate_writes_the_verifiers_prompt(led: Ledger) -> None:
    """It names the input folder, the report file of each reviewer of the round and the ones that gave none; the
    verifier's earlier report is gone. A reviewer that is not of the round is not named."""
    roster = led.start()["roster"]
    for agent in (HUNTER, CORRECTNESS, "sph-review-regression-proof"):
        _put_report(led, agent)
    old = _put_report(led, VERIFIER)
    out = led.ok("consolidate", stdin=_merged(1))
    assert out["missing"] == [agent for agent in roster if agent not in (HUNTER, CORRECTNESS)]
    prompt = (led.repo / INPUT_REL / "prompts" / f"{VERIFIER}.md").read_text(encoding="utf-8")
    assert f"`{INPUT_REL}`" in prompt
    for agent in (HUNTER, CORRECTNESS):
        assert f"`{INPUT_REL}/reports/{agent}.md`" in prompt
    for agent in out["missing"]:
        assert agent in prompt and f"reports/{agent}.md" not in prompt
    assert "sph-review-regression-proof" not in prompt
    assert not old.exists()


def test_consolidate_says_nothing_missing_in_a_round_with_no_roster_kept(led: Ledger) -> None:
    """A round opened by a harness that did not keep it."""
    led.start()
    data = led.data()
    del data["rounds"][-1]["roster"]
    led.write(data)
    assert "missing" not in led.ok("consolidate", stdin=[])


def test_add_closes_a_round_that_asks_nothing(led: Ledger) -> None:
    """One command: the ledger is committed, and ``next`` is what ``next-round`` says."""
    led.start()
    out = led.add(_obj([_finding(), _finding("C-2", severity="nice-to-have")]))
    assert [(a["id"], a["to"]) for a in out["applied"]] == [("F-001", "accepted"), ("F-002", "rejected")]
    assert (out["user"], out["verify_mode"]) == ([], "verified")
    assert _git(led.repo, "status", "--porcelain") == ""
    assert _git(led.repo, "log", "-1", "--format=%s") == SAMPLE_NAMES.subject(ISSUE, "review round 1")
    assert out["next"] == led.next()
    assert (out["next"]["action"], out["next"]["fix"]) == ("fix-then-review", ["F-001"])


def test_add_leaves_open_a_round_that_asks_the_user(led: Ledger) -> None:
    """The finding is given and nothing is committed; the last ``close-round`` gives the next action."""
    led.start()
    head = _head(led.repo)
    out = led.add(_obj([_finding(), _asked("C-2")]))
    assert ([u["id"] for u in out["user"]], out["next"], _head(led.repo)) == (["F-002"], None, head)
    led.set("F-002", "accepted")
    out = led.ok("close-round")
    assert out["next"] == led.next()
    assert (out["next"]["action"], out["next"]["fix"]) == ("fix-then-review", ["F-001", "F-002"])


def test_a_failure_after_the_recording_is_in_next(led: Ledger) -> None:
    """The round is recorded: exit 0, the failure whole in ``next``. ``next-round`` goes on from there, with no second
    ``add``."""
    led.start()
    lock = led.repo / ".git" / "index.lock"
    led.ok("consolidate", stdin=_merged(1))
    led.consolidates = False
    lock.touch()
    out = led.add(_obj([_finding()]))
    assert out["next"]["error"] == "the ledger could not be committed" and out["next"]["detail"]
    lock.unlink()
    assert led.next()["action"] == "triage"
    assert led.ok("triage")["next"]["action"] == "fix-then-review"


def test_a_commit_that_fails_at_the_close_of_a_round_is_in_next(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(needs_user=True)]))
    led.ok("set", "--id", "F-001", "--to", "accepted")
    lock = led.repo / ".git" / "index.lock"
    lock.touch()
    out = led.ok("close-round")
    assert out["committed"] is False and out["next"]["error"] == "the ledger could not be committed"
    lock.unlink()
    out = led.ok("close-round")
    assert out["committed"] is True and out["next"]["action"] == "fix-then-review"


def test_a_refusal_of_next_round_is_in_next(led: Ledger) -> None:
    """The round leaves nothing to fix, and work is not committed: the loop does not end over it."""
    led.start()
    (led.repo / "a.py").write_text("not committed\n", encoding="utf-8")
    out = led.add(_obj())
    assert out["next"]["files"] == ["a.py"] and out["next"]["hint"]
    assert led.data()["rounds"][-1]["added"] is True
    _git(led.repo, "checkout", "-q", "a.py")
    assert led.next()["action"] == "done"


def test_add_fallback_records_every_consolidated_finding_unverified(led: Ledger) -> None:
    """The verifier gave no answer: the script builds the round — nothing verified, nothing checked."""
    led.load(ACCEPTED_1)
    led.start()
    led.ok("consolidate", stdin=[_entry("first", severity="must-fix"), _entry("second")])
    out = led.ok("add", "--fallback")
    assert out["findings"] == {"C-1": {"id": "F-002", "effect": "new"}, "C-2": {"id": "F-003", "effect": "new"}}
    assert (out["checks"], out["verify_mode"]) == ({}, "fallback")
    f = led.finding("F-002")
    assert (f["state"], f["verdict"], f["severity"], f["title"], f["note"]) == (
        "open",
        None,
        "must-fix",
        "first",
        "unverified",
    )
    assert (f["reported_severity"], f["severity_action"]) == ("must-fix", "keep")  # nothing was graded
    assert led.finding("F-001")["state"] == "accepted"  # not checked this round
    rnd = led.data()["rounds"][-1]
    assert (rnd["verify_mode"], rnd["effects"]) == ("fallback", {"F-002": "new", "F-003": "new"})
    assert [u["bucket"] for u in led.ok("triage")["user"]] == ["Unverified", "Unverified"]


def test_add_refusal_says_what_to_do_next(led: Ledger) -> None:
    led.start()
    assert "--fallback" in led.fail("add", stdin=_VALIDATION_CASES["must_fix_plausible"])["hint"]


# ---------------------------------------------------------------------------
# A round is recorded whole: every consolidated finding, and before it is closed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("consolidated", "missing", "extra"), [(2, ["C-2"], []), (0, [], ["C-1"])])
def test_add_rejects_an_object_that_drops_or_invents_a_finding(
    led: Ledger, consolidated: int, missing: list[str], extra: list[str]
) -> None:
    led.start()
    led.consolidate(consolidated)
    err = led.fail("add", stdin=_obj([_finding("C-1")]))
    assert (err["missing"], err["extra"]) == (missing, extra)
    assert led.data()["rounds"][-1]["added"] is False


def test_add_needs_a_consolidated_round(led: Ledger) -> None:
    led.start()
    led.consolidates = False
    assert "consolidate" in led.fail("add", stdin=_obj())["error"]


def test_add_accepts_the_consolidated_keys_in_any_order(led: Ledger) -> None:
    led.start()
    out = led.add(_obj([_finding("C-2"), _finding("C-1")]))
    assert set(out["findings"]) == {"C-1", "C-2"}


def test_start_round_keeps_uncommitted_recovery_decisions(led: Ledger) -> None:
    led.load(COMMITTED_UNFINISHED)  # both findings open
    led.set("F-001", "accepted")  # recovery decision, not committed yet
    err = led.fail("start-round")
    assert err["open"] == ["F-002"]
    assert err["discarded"] is False
    assert led.finding("F-001")["state"] == "accepted"  # kept


def test_check_round_fails_before_add(led: Ledger) -> None:
    led.start()
    err = led.fail("close-round")
    assert "add" in err["error"]


# ---------------------------------------------------------------------------
# What a round must not lose: its answer, the ledger, what was decided, and by whom
# ---------------------------------------------------------------------------


def test_a_round_whose_diff_is_not_utf8_is_recorded(led: Ledger) -> None:
    """A Latin-1 file of the pull request: the byte that UTF-8 cannot read is replaced, in the verifier's diff alone."""
    (led.repo / "latin.py").write_bytes(b"caf\xe9\n")
    _git(led.repo, "add", "latin.py")
    _git(led.repo, "commit", "-q", "-m", "latin")
    led.start()
    led.ok("consolidate", stdin=[_entry("first")])
    assert "+caf\ufffd" in (led.repo / INPUT_REL / "diff.patch").read_text(encoding="utf-8")
    led.ok("add", "--fallback")
    assert led.data()["rounds"][-1]["added"] is True


def test_an_unexpected_error_is_an_answer(led: Ledger) -> None:
    """Exit 2, not 1: ``run_reviewers.py`` takes a 1 for a bad answer of an agent, which it asks again."""

    def boom(*args: Any) -> str:
        raise RuntimeError("boom")

    led.start()
    led.monkeypatch.setattr(recording, "_write_verifier_input", boom)
    assert led.fail("consolidate", stdin=[], code=2) == {"error": "unexpected error", "detail": "RuntimeError: boom"}


def test_a_text_that_cannot_be_written_leaves_the_ledger(led: Ledger) -> None:
    """Half of a surrogate pair, which JSON can escape and UTF-8 cannot hold. In the verifier's answer, it is refused as
    any bad answer; elsewhere, the write fails."""
    led.start()
    led.consolidate(1)
    before = led.path.read_bytes()
    led.fail("add", stdin=_obj([_asked(note="\ud83d")]))
    assert led.path.read_bytes() == before
    led.add(_obj([_asked()]))
    before = led.path.read_bytes()
    led.fail("set", "--id", "F-001", "--to", "accepted", "--note", "\ud83d", code=2)
    assert led.path.read_bytes() == before


@pytest.mark.parametrize(
    ("n", "chosen", "again"),
    [
        (2, None, []),
        (3, None, []),
        (3, None, [_reopens()]),
        (3, None, [_reopens("nice-to-have")]),
        (2, _breach(), []),
        (2, _breach(), [_breach(kind="REOPENS", ref="F-001", needs_user=False)]),
        (3, _breach(), [{**_plausible_breach(kind="REOPENS", ref="F-001", needs_user=False), "grave_if_true": False}]),
    ],
    ids=[
        "round-2",
        "round-3",
        "round-3-reported-again",
        "round-3-reported-again-as-minor",
        "breach",
        "breach-reported-again",
        "breach-reported-again-plausible",
    ],
)
def test_a_chosen_fix_that_did_not_land_is_made_again(
    led: Ledger, n: int, chosen: dict[str, Any] | None, again: list[dict[str, Any]]
) -> None:
    """The user answered already: neither asked again, nor dropped because the round is late."""
    _option_b_missing_in(led, n, chosen)
    out = led.add(_obj(again, _STILL))
    (given,) = json.loads(_input(led, "ledger.json").read_text(encoding="utf-8"))["findings"]
    assert given["fix_chosen"] is True  # what the verifier reads, not to ask again
    assert out["user"] == []
    assert out["applied"] == [{"id": "F-001", "bucket": "Agreed", "to": "accepted", "by": "auto"}]
    assert led.finding("F-001")["state"] == "accepted"
    assert out["next"]["action"] == "fix-then-review"


def test_a_chosen_fix_is_given_with_its_option_up_to_the_cap(led: Ledger) -> None:
    """The option is in what is to be fixed, after each failed fix too; at the cap, the user is asked."""
    led.start()
    led.add(_obj([_asked(severity="should-fix", note="A or B")]))
    led.set("F-001", "accepted", note="B")
    steps = [led.ok("close-round")["next"]]
    for n in (2, 3, 4):
        _commit(led.repo, "a.py", f"half of B, {n}\n")
        steps.append(led.triaged(_obj([], _STILL))["next"])
    assert [step["action"] for step in steps] == ["fix-then-review"] * 3 + ["ask-user"]
    assert steps[-1]["reason"] == "cap"
    assert [[f["decision"] for f in step["findings"]] for step in steps] == [["B"]] * 4


@pytest.mark.parametrize(
    ("n", "severity"), [(2, "should-fix"), (3, "should-fix"), (3, "nice-to-have")], ids=["2", "3", "3-minor"]
)
def test_a_new_question_on_a_chosen_fix_still_missing_is_asked(led: Ledger, n: int, severity: str) -> None:
    _option_b_missing_in(led, n)
    out = led.add(_obj([_reopens(severity, needs_user=True, note="C or D")], _STILL))
    assert out["applied"] == []
    assert [(f["id"], f["bucket"], f["recommended"], f["note"]) for f in out["user"]] == [
        ("F-001", "Discuss", "fix", "C or D")
    ]


def test_a_breach_reported_again_is_asked_when_its_fix_was_not_what_is_missing(led: Ledger) -> None:
    """The fix that the user chose landed: the breach found next has its own question, which ``add`` still requires."""
    _option_b_missing_in(led, 2, _breach())
    again = _breach(kind="REOPENS", ref="F-001", needs_user=False)
    assert led.fail("add", stdin=_obj([again], [_check("F-001")]))["key"] == "needs_user"


def test_a_stop_of_the_loop_ends_the_choice(led: Ledger) -> None:
    """The user chose B, then left the finding for a follow-up: a review that they ask for later does not make B again,
    and the finding is still offered as a follow-up."""
    _option_b_missing_in(led, 2)
    led.unverified()
    _finish(led)
    assert _unfixed(led) == ["F-001"]
    led.start("--force-full")
    assert [f["bucket"] for f in led.add(_obj([], _STILL))["applied"]] == ["Late should-fix"]
    assert _keys(_fu(led)) == ["F-001"]


@pytest.mark.parametrize("reported", [False, True], ids=["check-alone", "reported-again"])
@pytest.mark.parametrize("failed_once", [None, "check", "report"], ids=["never-checked", "failed", "failed-reported"])
@pytest.mark.parametrize("kind", ["must-fix", "grave-if-true"])
def test_a_question_whose_answer_ended_with_a_stop_is_asked_again(
    led: Ledger, kind: str, failed_once: str | None, reported: bool
) -> None:
    """A must-fix with two fixes, or a finding that is grave if true: the agent never settles it alone, whoever reports
    it again, before the stop or after it. The question keeps its text. One that a report proves is no longer an "if"."""
    grave = {**_finding(severity="should-fix", verdict="PLAUSIBLE", note="A or B"), "grave_if_true": True}
    again = _reopens("must-fix" if kind == "must-fix" else "should-fix", note="half of it is there")
    _option_b_missing_in(led, 2, _asked(note="A or B") if kind == "must-fix" else grave)
    if failed_once:
        led.add(_obj([again] if failed_once == "report" else [], _STILL))  # made again, with no question
        _commit(led.repo, "a.py", "still half of B\n")
        led.start()
    led.unverified()
    _finish(led)
    led.start("--force-full")
    out = led.add(_obj([again] if reported else [], _STILL))
    assert out["applied"] == []
    (asked,) = out["user"]
    proven = kind == "must-fix" or reported or failed_once == "report"
    assert (asked["id"], asked["bucket"]) == ("F-001", "Discuss" if proven else "Grave if true")
    assert "A or B" in asked["note"]
    assert ("half of it is there" in asked["note"]) is (reported or failed_once == "report")


def test_a_grave_question_reopened_by_a_stop_is_asked_beside_a_new_one(led: Ledger) -> None:
    """The new one alone would not be asked that late: the finding, proven since, is asked with both."""
    _option_b_missing_in(led, 2, _grave(note="A or B"))
    led.add(_obj([], _STILL))
    led.ok("cap", "--decision", "finish")
    led.commit_ledger()
    led.start("--force-full")
    out = led.add(_obj([_reopens(needs_user=True, note="C or D")], _STILL))
    assert out["applied"] == []
    (asked,) = out["user"]
    assert (asked["bucket"], asked["verdict"]) == ("Discuss", "CONFIRMED")
    assert "A or B" in asked["note"] and "C or D" in asked["note"]
    _change(led, "A")
    _change(led, "D")
    (given,) = led.next()["findings"]
    assert "A or B" in given["question"] and "C or D" in given["question"]


@pytest.mark.parametrize("later", ["settled", "asked"])
def test_a_grave_finding_keeps_its_mark_under_a_newer_question(led: Ledger, later: str) -> None:
    """Another choice came on the fix that is still missing: that fix, made again, still has reviewers."""
    led.start()
    led.add(_obj([_grave(note="A or B")]))
    led.set("F-001", "accepted", note="B")
    led.ok("close-round")
    _commit(led.repo, "a.py", "half of B\n")
    led.start()
    led.add(_obj([_reopens(note="C, not D", **{"settled" if later == "settled" else "needs_user": True})], _STILL))
    _change(led, "D")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["question"] or given["note"]) == ("D", "C, not D")
    _commit(led.repo, "a.py", "D\n")
    out = led.start()
    assert (out["round"], out["mode"]) == (3, "delta")


def test_the_same_choice_after_a_stop_is_recorded(led: Ledger) -> None:
    """The user left the finding, then wants B after all: it is no repeat of their first answer."""
    _option_b_missing_in(led, 2)
    led.unverified()
    _finish(led)
    led.set("F-001", "accepted", note="B")
    led.ok("close-round")
    assert _unfixed(led) == ["F-001"]  # until its fix is named
    led.start("--force-full")
    assert [f["bucket"] for f in led.add(_obj([], _STILL))["applied"]] == ["Agreed"]


@pytest.mark.parametrize("first", ["question", "no question"])
def test_a_new_question_wins_whatever_the_order(led: Ledger, first: str) -> None:
    """Two reviewers report the missing fix again, and one report alone brings a question."""
    _option_b_missing_in(led, 3)
    flags = [first == "question", first != "question"]
    again = [
        _finding(
            key, severity="should-fix", kind="REOPENS", ref="F-001", needs_user=flag, note="C or D" if flag else "x"
        )
        for key, flag in zip(("C-1", "C-2"), flags, strict=True)
    ]
    out = led.add(_obj(again, _STILL))
    assert [(f["id"], f["bucket"], f["note"]) for f in out["user"]] == [("F-001", "Discuss", "C or D")]


@pytest.mark.parametrize("question", [False, True])
def test_another_defect_once_the_chosen_fix_landed_follows_its_severity(led: Ledger, question: bool) -> None:
    """The old answer was given to another question."""
    _option_b_missing_in(led, 3)
    out = led.add(_obj([_reopens(needs_user=question)], [_check("F-001")]))
    assert (out["user"], [f["bucket"] for f in out["applied"]]) == ([], ["Late should-fix"])


def test_the_fix_of_another_defect_does_not_inherit_the_choice(led: Ledger) -> None:
    """The fix that the user chose landed; the one of the defect found next, accepted by default, did not."""
    _option_b_missing_in(led, 2)
    out = led.add(_obj([_reopens()], [_check("F-001")]))
    assert [f["decision"] for f in out["next"]["findings"]] == [None]
    _commit(led.repo, "a.py", "half of the other one\n")
    assert [f["bucket"] for f in led.triaged(_obj([], _STILL))["applied"]] == ["Late should-fix"]


def test_a_fix_with_no_option_has_no_decision(led: Ledger) -> None:
    """Accepted by default, or by a "fix" that names no option, the orchestrator's included: its note also holds its
    reason, which stays with an option."""
    led.start()
    led.add(_obj([_finding(), *(_asked(f"C-{i}") for i in range(2, 8))]))
    led.set("F-002", "accepted")
    led.set("F-003", "accepted", note="fix here")
    led.set("F-004", "accepted", note="orchestrator's answer: fix — the epic asks for it")
    led.set("F-005", "accepted", note="orchestrator's answer: Fix — decision 9 — a review remembers")
    led.set("F-006", "accepted", note="orchestrator's answer: fix")
    led.set("F-007", "accepted", note="orchestrator's answer: B — the epic asks for it")
    given = [f["decision"] for f in led.ok("close-round")["next"]["findings"]]
    assert given == [None] * 6 + ["B — the epic asks for it"]


def test_the_ledger_keeps_what_was_consolidated(led: Ledger) -> None:
    """A verifier that copies a finding badly changes neither its author, which could lift the need for a scenario, nor
    its severity, nor its place."""
    led.start()
    led.consolidates = False
    led.ok("consolidate", stdin=[_entry("a title", "b.py:3")])
    copied = {"source": "sph-review-fit-auditor", "severity": "must-fix", "where": "a.py:9"}
    assert led.fail("add", stdin=_obj([_finding(**copied, reproduces_when=None)]))["key"] == "graded"
    led.add(_obj([_finding(**copied, graded="should-fix")]))
    f = led.finding("F-001")
    assert (f["source"], f["reported_severity"], f["severity"], f["severity_action"], f["where"]) == (
        "sph-review-edge-case-hunter",
        "should-fix",
        "should-fix",
        "keep",
        "b.py:3",
    )


@pytest.mark.parametrize("followup", [[], ["--followup"]], ids=["skip", "follow-up"])
def test_a_rejection_of_the_orchestrator_says_so(led: Ledger, followup: list[str]) -> None:
    """In the ledger and in the table of the pull request's comment. It stays protected as the user's is."""
    led.start()
    led.add(_obj([_asked()]))
    note = "orchestrator's answer: skip — the epic leaves it out"
    led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", *followup, "--note", note)
    led.ok("close-round")
    assert led.finding("F-001")["rejected_by"] == "orchestrator"
    assert "| rejected | orchestrator |" in led.ok("show", "--format", "md")
    _commit(led.repo, "a.py", "two\n")
    led.start()
    out = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")]))
    assert out["findings"]["C-1"]["effect"] == "challenged"
    assert [(f["id"], f["bucket"]) for f in out["user"]] == [("F-001", "FLIP-FLOP")]
