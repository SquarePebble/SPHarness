"""``followups`` lists what the loop leaves behind, ``followup`` files a group as one linked issue or drops it."""

from __future__ import annotations

from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import SAMPLE_NAMES
from SPHarness.tests.review_loop._ledger import (
    _BODY,
    _D1,
    CANDIDATE,
    CLOSED,
    COMMITTED_UNFINISHED,
    ISSUE,
    LATE,
    LEDGER_REL,
    ROUNDS_4,
    STORY_REL,
    UNCHECKED,
    Ledger,
    _check,
    _commit,
    _drop,
    _file,
    _finding,
    _fu,
    _git,
    _keys,
    _obj,
    _story,
    _t_challenged_follow_up,
)

# ---------------------------------------------------------------------------
# Follow-ups: `followups` lists what the loop leaves behind, `followup` files
# a group as one linked issue or drops it, `finish` ends the loop
# ---------------------------------------------------------------------------

_D2 = f"- D-2 — Fix the lock — b.py:3 races. Blocked by #{ISSUE}."


def _cand(out: dict[str, Any], key: str) -> dict[str, Any]:
    return next(c for c in out["candidates"] if c["key"] == key)


def _filed(issues: FakeGitHub) -> list[dict[str, Any]]:
    """The issues that the test's command filed."""
    return [
        {
            "title": issue.title,
            "body": issue.body,
            "labels": issue.labels,
            "parent": issues.parent_of(number),
            "blocked_by": issues.blockers_of(number),
        }
        for number, issue in issues.issues.items()
        if number > 100
    ]


# -- followups: the candidates ---------------------------------------------------


def test_followups_lists_late_should_fix(led: Ledger) -> None:
    led.load(LATE)
    out = _fu(led)
    assert out["closed"] is None and out["malformed"] == [] and out["recorded"] == []
    assert out["candidates"] == [
        {
            "key": "F-001",
            "kind": "finding",
            "why": "late-should-fix",
            "title": "late one",
            "blocked": True,
            "round": 3,
            "source": "sph-review-edge-case-hunter",
            "verdict": "CONFIRMED",
            "severity": "should-fix",
            "where": "a.py:3",
            "note": None,
            "evidence": "a.py:1",
            "reproduces_when": "an input",
        }
    ]


def test_followups_late_survives_a_duplicate(led: Ledger) -> None:
    """A later ``duplicate`` note only appends — the decision entry still says late."""
    led.load(LATE)
    _commit(led.repo, "a.py", "round 4\n")
    led.round(_obj([_finding(severity="should-fix", kind="DUPLICATE", ref="F-001")]))
    assert led.finding("F-001")["history"][-1]["note"].startswith("duplicate: ")
    assert _keys(_fu(led)) == ["F-001"]


def test_followups_unfixed_at_stop(led: Ledger) -> None:
    led.load(CLOSED)
    out = _fu(led)
    assert out["closed"] == {"round": 4, "note": "good enough"}
    assert [(c["key"], c["why"], c["blocked"]) for c in out["candidates"]] == [("F-004", "unfixed-at-stop", True)]


def _left_for_a_followup(led: Ledger) -> None:
    """Round 1: a pre-existing bug the user leaves for a follow-up, then a plain skip; committed."""
    led.start()
    pre = _finding("C-1", severity="should-fix", title="[discuss] Pre-existing: stale lock", needs_user=True)
    led.add(_obj([pre, _finding("C-2", severity="should-fix", title="other", needs_user=True)]))
    led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", "--followup")
    led.set("F-002", "rejected", "user")
    led.ok("close-round")


def test_set_followup_makes_a_user_rejection_a_candidate(led: Ledger) -> None:
    _left_for_a_followup(led)
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"]) == ("rejected", "user")
    assert f["history"][-1]["note"] == "user: left for a follow-up"
    out = _fu(led)
    assert [(c["key"], c["why"]) for c in out["candidates"]] == [("F-001", "user-follow-up")]
    _commit(led.repo, "a.py", "after the fix\n")
    led.round(_obj())  # a clean delta round: the loop is done
    err = led.fail("finish")
    assert err["keys"] == ["F-001"]
    _drop(led, "F-001", "tracked elsewhere")
    assert _fu(led)["candidates"] == []


def test_followups_keeps_a_challenged_follow_up_skipped_by_default(led: Ledger) -> None:
    """Round 2 re-raises as a nice-to-have a finding the user left for a follow-up: still a follow-up."""
    _t_challenged_follow_up(False, severity="nice-to-have")(led)
    led.ok("triage")
    f = led.finding("F-001")
    assert f["state"] == "rejected" and f["rejected_by"] == "default-skip"
    assert f["history"][-1]["note"] == "default-skip: skip"
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "user-follow-up")]
    led.ok("close-round")
    _commit(led.repo, "a.py", "after the fix\n")
    led.round(_obj())  # a clean round: the loop is done
    err = led.fail("finish")
    assert err["keys"] == ["F-001"]
    _drop(led, "F-001", "not yet")
    assert _fu(led)["candidates"] == []


def test_a_default_skip_keeps_the_users_rejection(led: Ledger) -> None:
    """A re-raise rejected by default does not erase the user's own rejection.

    The user rejects a finding in round 1; round 2 re-raises it as a ``nice-to-have``, which triage skips by
    default; a round 3 ``must-fix`` re-raise still reaches the user as a flip-flop instead of a new finding that
    triage would accept on its own.
    """
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "a.py", "two\n")
    led.start()
    out = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", severity="nice-to-have")]))
    assert out["applied"] == [{"id": "F-001", "bucket": "Nice-to-have", "to": "rejected", "by": "default-skip"}]
    _commit(led.repo, "b.py", "elsewhere\n")  # the default skip leaves a.py untouched
    led.start()
    added = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")]))
    assert added["findings"]["C-1"]["id"] == "F-001"
    out = led.ok("triage")
    assert out["applied"] == []
    assert [(u["id"], u["bucket"], u["recommended"]) for u in out["user"]] == [("F-001", "FLIP-FLOP", "skip")]


def test_followups_drops_a_challenged_follow_up_the_user_skips(led: Ledger) -> None:
    """The user's own later "skip" ends the follow-up."""
    _t_challenged_follow_up(False, severity="should-fix")(led)
    assert led.ok("triage")["user"][0]["bucket"] == "FLIP-FLOP"
    led.set("F-001", "rejected", "user")
    assert _fu(led)["candidates"] == []


def test_followups_lists_a_late_challenged_follow_up_once(led: Ledger) -> None:
    """A round 3 should-fix re-raise keeps its ``late-should-fix`` why."""
    _t_challenged_follow_up(False, empty=1, severity="should-fix")(led)
    led.ok("triage")
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "late-should-fix")]


@pytest.mark.parametrize(
    "args",
    [["--to", "accepted", "--followup"], ["--to", "rejected", "--by", "user", "--followup", "--note", "later"]],
    ids=["accepted", "with-note"],
)
def test_set_followup_needs_a_user_rejection(led: Ledger, args: list[str]) -> None:
    led.start()
    led.add(_obj([_finding(severity="should-fix", needs_user=True)]))
    err = led.fail("set", "--id", "F-001", *args)
    assert "--followup" in err["error"]
    assert led.finding("F-001")["state"] == "open"


def test_a_follow_up_settled_by_the_orchestrator_says_so_and_stays_one(led: Ledger) -> None:
    """In a led phase, the answer of the session that leads it is never recorded as the user's: ``--followup`` takes a
    note that says whose it is, and the finding is still offered as a follow-up."""
    led.start()
    led.add(_obj([_finding(severity="should-fix", needs_user=True)]))
    note = "orchestrator's answer: the issue leaves it out"
    led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", "--followup", "--note", note)
    assert led.finding("F-001")["history"][-1]["note"].startswith(f"user: {note}")
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "user-follow-up")]


def test_followups_after_an_unverified_stop(led: Ledger) -> None:
    """A finding accepted earlier and never checked (a stop on an unverified round) is a candidate until its fix is
    named."""
    led.load(UNCHECKED)
    assert led.ok("cap", "--decision", "finish")["closed"] == {"round": 2, "note": None}  # no note given
    assert led.data()["closed"] == {"round": 2, "note": None}
    out = _fu(led)
    assert out["closed"] == {"round": 2, "note": None}
    assert _keys(out) == ["F-001"]
    led.ok("close-round", "--fixed", "F-001")
    assert _fu(led)["candidates"] == []


def test_followups_excludes_skipped_nice_resolved(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding("C-1"), _finding("C-2", severity="nice-to-have"), _finding("C-3", title="user skip")]))
    led.set("F-003", "rejected", "user")
    led.ok("triage")  # the first accepted (Blocking), the second default-skipped (Nice-to-have)
    led.commit_ledger()
    _commit(led.repo, "a.py", "fix\n")
    led.round(_obj([], [_check("F-001")]))
    assert [led.finding(f)["state"] for f in ("F-001", "F-002", "F-003")] == ["resolved", "rejected", "rejected"]
    assert _fu(led)["candidates"] == []


def test_followups_a_round_after_the_stop_ends_unfixed_at_stop(led: Ledger) -> None:
    """A round recorded after a stop ends the stop's candidates — that loop fixes or re-checks them."""
    led.load(CLOSED)
    led.round(_obj([], [_check("F-004", "STILL-PRESENT")]), {"F-004": ("rejected", "user")}, "--force-full")
    out = _fu(led)
    assert led.data()["closed"]["round"] == 4 and out["closed"] is None
    assert out["candidates"] == []


def test_followups_late_should_fix_reads_the_latest_decision(led: Ledger) -> None:
    """A finding default-skipped late, then re-decided as a plain skip, is no longer a candidate."""
    led.load(LATE)
    assert _keys(_fu(led)) == ["F-001"]
    data = led.data()
    history = data["findings"][0]["history"]
    history += [
        {"round": 4, "from": "rejected", "to": "open", "note": "challenged: x (C-1); previous: {}"},
        {"round": 4, "from": "open", "to": "rejected", "note": "default-skip: skip"},
    ]
    led.write(data)
    assert _fu(led)["candidates"] == []


# -- followups: the story's discoveries ------------------------------------------


def test_followups_lists_story_discoveries(led: Ledger) -> None:
    _story(led, _D1, _D2)
    out = _fu(led)
    assert out["candidates"] == [
        {
            "key": "D-1",
            "kind": "discovery",
            "why": "discovery",
            "title": "Retry on timeout",
            "line": "the poller in a.py:10 never retries",
            "blocked": False,
        },
        {
            "key": "D-2",
            "kind": "discovery",
            "why": "discovery",
            "title": "Fix the lock",
            "line": "b.py:3 races",
            "blocked": True,
        },
    ]


def test_followups_findings_first_then_discoveries_by_number(led: Ledger) -> None:
    led.load(CANDIDATE)
    _story(led, _D2.replace("D-2", "D-10"), _D2)
    assert _keys(_fu(led)) == ["F-001", "D-2", "D-10"]


def test_followups_joins_a_wrapped_discovery(led: Ledger) -> None:
    _story(led, "- D-1 — Wrapped one — the text goes", "  on another line. Free.", _D2)
    out = _fu(led)
    assert _cand(out, "D-1")["line"] == "the text goes on another line"
    assert _keys(out) == ["D-1", "D-2"] and out["malformed"] == []


def test_followups_skips_struck_discovery(led: Ledger) -> None:
    _story(led, f"- ~~D-1 — Absorbed — c.py:1. Blocked by #{ISSUE}.~~ Absorbed: done in this PR.", _D2)
    out = _fu(led)
    assert _keys(out) == ["D-2"] and out["malformed"] == []


def test_followups_lists_malformed_discoveries(led: Ledger) -> None:
    no_tail = "- D-3 — No tail — c.py:1."
    other = "- D-4 — Other issue — c.py:2. Blocked by #99."
    dup = "- D-5 — Twice — c.py:3. Free."
    struck_dup = "- ~~D-1 — Reused number — c.py:4. Free.~~ Absorbed: x."
    wrapped = ["- D-6 — Wrapped", "  without a tail."]
    _story(led, _D2, no_tail, other, dup, dup.replace("Twice", "Again"), _D1, struck_dup, *wrapped)
    out = _fu(led)
    assert _keys(out) == ["D-2"]
    assert out["malformed"] == [no_tail, other, dup, dup.replace("Twice", "Again"), _D1, struck_dup, "\n".join(wrapped)]


def test_followups_fenced_heading_and_second_section(led: Ledger) -> None:
    """A heading quoted in a code fence is not the section; every real section is read."""
    text = (
        "# SMP-7\n\n```markdown\n### Found during implementation\n\n- D-7 — Example — in a fence. Free.\n```\n\n"
        "## Follow-ups\n\n### Found during implementation\n\n" + _D1 + "\n\n## Other\n\n"
        "### Found during implementation\n\n" + _D2 + "\n"
    )
    path = led.repo / STORY_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    out = _fu(led)
    assert (_keys(out), out["malformed"]) == (["D-1", "D-2"], [])


def test_followups_a_story_that_is_not_utf8_is_an_error_object(led: Ledger) -> None:
    led.load(CANDIDATE)
    path = led.repo / STORY_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"### Found during implementation\n\n- D-1 \xff\n")
    assert "not valid UTF-8" in led.fail("followups")["error"]
    assert "not valid UTF-8" in led.fail("followup", "--keys", "F-001", "--drop", "x")["error"]


def test_followups_no_ledger_no_story(led: Ledger) -> None:
    assert _fu(led) == {"candidates": [], "malformed": [], "closed": None, "recorded": []}
    assert not led.path.exists()


@pytest.mark.parametrize(
    "followups",
    ["x", [1], [{"keys": ["F-001"]}], [{"keys": "F-001", "outcome": "filed"}], [{"keys": [1], "outcome": "dropped"}]],
)
def test_followups_malformed_record_list_exits_2(led: Ledger, followups: Any) -> None:
    led.write({"version": 1, "rounds": [], "findings": [], "followups": followups})
    assert led.fail("followups", code=2)["error"].startswith("corrupt ledger: followups")
    assert led.fail("followup", "--keys", "F-001", "--drop", "x", code=2)["error"].startswith(
        "corrupt ledger: followups"
    )


def test_followups_is_read_only(led: Ledger) -> None:
    led.load(CANDIDATE)
    _story(led, _D1)
    _drop(led, "D-1")
    before = (led.path.read_bytes(), (led.repo / STORY_REL).read_bytes(), _git(led.repo, "status", "--porcelain"))
    _fu(led)
    after = (led.path.read_bytes(), (led.repo / STORY_REL).read_bytes(), _git(led.repo, "status", "--porcelain"))
    assert after == before


# -- followup: file a group as one linked issue ---------------------------------


def test_followup_files_a_group_as_one_linked_issue(led: Ledger, issues: FakeGitHub) -> None:
    """One command: the issue is created as a sub-issue of the task, blocked by it, and recorded ``filed``."""
    led.load(CANDIDATE)
    _story(led, _D1, _D2)
    out = _file(led, "F-001,D-1")
    assert _filed(issues) == [
        {
            "title": "Fix the lock",
            "body": f"Follow-up of {SAMPLE_NAMES.ref(ISSUE)}\n\n{_BODY}",
            "labels": ["kind:bug", "target:product"],
            "parent": ISSUE,
            "blocked_by": [ISSUE],  # a finding builds on the task's unmerged change
        }
    ]
    record = {"keys": ["F-001", "D-1"], "outcome": "filed", "issue": 101, "title": "Fix the lock"}
    assert {k: out[k] for k in record} == record
    assert (out["status"], out["blocked"], out["duplicates"]) == ("created", True, [])
    assert led.data()["followups"] == [record]
    listed = _fu(led)
    assert _keys(listed) == ["D-2"] and listed["recorded"] == [record]


def test_followup_free_discovery_is_not_blocked_and_may_land_elsewhere(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    _story(led, _D1)
    out = _file(led, "D-1", "Retry", "--target", "factory", kind="feature")
    assert (_filed(issues)[0]["blocked_by"], _filed(issues)[0]["labels"]) == ([], ["kind:feature", "target:factory"])
    assert out["blocked"] is False


def test_followup_keeps_a_body_that_already_opens_with_the_marker(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    body = f"Follow-up of {SAMPLE_NAMES.ref(ISSUE)}\n\n## Why this exists\n\nx"
    led.ok("followup", "--keys", "F-001", "--title", "T", "--kind", "bug", stdin=body)
    assert _filed(issues)[0]["body"] == body


def test_followup_adopts_the_issue_an_earlier_run_filed(led: Ledger, issues: FakeGitHub) -> None:
    """A run that died after filing: the open issue with that title and opening line is adopted, not duplicated."""
    led.load(CANDIDATE)
    opening = f"Follow-up of {SAMPLE_NAMES.ref(ISSUE)}\n\nbody"
    issues.add(31, title="Fix the lock", body="Something else entirely")  # same title, not this task's follow-up
    issues.add(32, title="Fix the lock", body=opening, parent=99)  # another task's sub-issue
    issues.add(40, title="Fix the lock", body=opening, parent=ISSUE)
    issues.add(35, title="Fix the lock", body=opening)  # filed, not linked yet
    issues.add(36, title="Another title", body=opening)
    out = _file(led, "F-001")
    assert _filed(issues) == []
    assert (out["issue"], out["status"], out["duplicates"]) == (35, "adopted", [40])
    assert (issues.parent_of(35), issues.blockers_of(35)) == (ISSUE, [ISSUE])
    assert len(issues.select("post")) == 2
    assert led.data()["followups"][0]["issue"] == 35


@pytest.mark.parametrize("failure", ["refused", "raises"])
def test_followup_records_nothing_when_nothing_is_filed(led: Ledger, issues: FakeGitHub, failure: str) -> None:
    """A failure leaves no record: the candidate is offered again."""
    led.load(CANDIDATE)
    if failure == "refused":
        issues.answers = {"issue create": [(1, "", "gh: nope")]}
    else:
        issues.answers = {"bulk": [OSError("no gh")]}
    before = led.path.read_bytes()
    err = led.fail("followup", "--keys", "F-001", "--title", "T", "--kind", "bug", stdin=_BODY)
    assert err["detail"] in ("gh: nope", "no gh")
    assert led.path.read_bytes() == before
    assert _keys(_fu(led)) == ["F-001"]


def test_followup_records_the_issue_when_only_a_link_failed(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    issues.refuse = {"post-parent", f"post-blocker:{ISSUE}"}
    out = _file(led, "F-001")
    assert led.data()["followups"][0]["issue"] == 101
    assert f"issue_links.py add --issue 101 --parent {ISSUE} --blocked-by {ISSUE}" in out["hint"]


def test_followup_iceberg_is_filed_alone_as_a_feature_of_the_task_area(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    _story(led, "- D-1 — Iceberg: rework the poller — a.py. Free.", _D2)
    assert (
        "on its own" in led.fail("followup", "--keys", "D-1,D-2", "--title", "T", "--kind", "bug", stdin=_BODY)["error"]
    )
    assert (
        "own area"
        in led.fail("followup", "--keys", "D-1", "--title", "T", "--kind", "bug", "--target", "factory", stdin=_BODY)[
            "error"
        ]
    )
    _file(led, "D-1", "Iceberg: rework the poller")
    assert _filed(issues)[0]["labels"] == ["kind:feature", "target:product"]


def test_followup_a_finding_lands_in_the_task_area(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    err = led.fail("followup", "--keys", "F-001", "--title", "T", "--kind", "bug", "--target", "factory", stdin=_BODY)
    assert "own area" in err["error"] and _filed(issues) == []


def test_followup_needs_a_title_and_a_kind_or_a_drop(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    assert "--drop" in led.fail("followup", "--keys", "F-001", "--title", "T", stdin=_BODY)["error"]


def test_followup_needs_a_body(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    assert "stdin" in led.fail("followup", "--keys", "F-001", "--title", "T", "--kind", "bug", stdin=" \n")["error"]


# -- followup: drop a group -------------------------------------------------------


def test_followup_drop_is_remembered(led: Ledger) -> None:
    """A dropped candidate — "not yet" is one — is not offered again."""
    led.load(CANDIDATE)
    _story(led, _D1, _D2)
    record = {"keys": ["F-001", "D-2"], "outcome": "dropped", "reason": "not yet"}
    assert _drop(led, "F-001, D-2") == record
    out = _fu(led)
    assert _keys(out) == ["D-1"] and out["recorded"] == [record]
    assert "--drop" in led.fail("followup", "--keys", "D-1", "--drop", " ")["error"]


@pytest.mark.parametrize("keys", ["F-999", "F-001,F-001"])
def test_followup_unknown_or_repeated_key_exits_1(led: Ledger, keys: str) -> None:
    led.load(CANDIDATE)
    before = led.path.read_bytes()
    led.fail("followup", "--keys", keys, "--drop", "x")
    assert led.path.read_bytes() == before


def test_followup_a_recorded_key_is_final(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    _story(led, _D1)
    _drop(led, "F-001")
    assert "already has an outcome" in led.fail("followup", "--keys", "F-001,D-1", "--drop", "x")["error"]
    assert (
        "already has an outcome"
        in led.fail("followup", "--keys", "F-001", "--title", "T", "--kind", "bug", stdin=_BODY)["error"]
    )
    assert _filed(issues) == []


def test_followup_needs_a_recorded_round(led: Ledger) -> None:
    assert "end of the review loop" in led.fail("followup", "--keys", "F-001", "--drop", "x")["error"]
    led.load(CANDIDATE)
    _commit(led.repo, "a.py", "more\n")
    led.start()  # a later round, started and not recorded
    assert "end of the review loop" in led.fail("followup", "--keys", "F-001", "--drop", "x")["error"]


def test_followup_writes_only_the_ledger(led: Ledger) -> None:
    led.load(CANDIDATE)
    _story(led, _D1)
    _git(led.repo, "add", "--", STORY_REL)
    _git(led.repo, "commit", "-q", "-m", "story")
    story = (led.repo / STORY_REL).read_bytes()
    _drop(led, "F-001,D-1")
    assert (led.repo / STORY_REL).read_bytes() == story
    assert _git(led.repo, "status", "--porcelain") == f"M {LEDGER_REL}"


# -- the loop with follow-up records ---------------------------------------------


def test_followup_records_keep_the_loop_done(led: Ledger) -> None:
    """Uncommitted records send ``next-round`` through ``triage`` once; they survive it."""
    led.load(CANDIDATE)
    assert led.next()["action"] == "done"
    _drop(led, "F-001")
    assert led.next()["action"] == "triage"
    assert led.ok("triage")["next"]["action"] == "done"
    assert led.next()["action"] == "done"
    assert led.data()["followups"][0]["outcome"] == "dropped"


def test_followup_records_are_not_discarded_by_start_round(led: Ledger) -> None:
    led.load(CANDIDATE)
    _drop(led, "F-001")
    err = led.fail("start-round", "--force-full")
    assert err["error"] == "round 1 is recorded but not committed"
    assert led.data()["followups"][0]["keys"] == ["F-001"]


@pytest.mark.parametrize("writer", ["triage", "cap"])
def test_followups_survive_triage_and_cap(led: Ledger, writer: str) -> None:
    """Every writer edits the loaded dict in place — the list survives."""
    records = [{"keys": ["F-009"], "outcome": "dropped", "reason": "not yet"}]
    if writer == "triage":
        led.load(COMMITTED_UNFINISHED)
        data = led.data()
        for finding in data["findings"]:
            finding["needs_user"] = False
        led.write({**data, "followups": records})
        assert led.ok("triage")["applied"]
    else:
        led.load(ROUNDS_4)
        led.write({**led.data(), "followups": records})
        led.commit_ledger()
        led.ok("cap", "--decision", "extend")
    assert led.data()["followups"] == records
