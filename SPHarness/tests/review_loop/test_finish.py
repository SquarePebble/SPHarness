"""``finish`` ends the loop, and its comment holds the ledger's table; what the verifier is told of each decision."""

from __future__ import annotations

from typing import Any

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import SAMPLE_NAMES
from SPHarness.tests.review_loop._ledger import (
    _D1,
    ACCEPTED_1,
    CANDIDATE,
    CLEAN_1,
    FIX_PENDING,
    ISSUE,
    STORY_REL,
    Ledger,
    _asked,
    _check,
    _commit,
    _drop,
    _file,
    _finding,
    _git,
    _head,
    _obj,
    _pushes,
    _story,
)

from review_loop import store, vcs  # type: ignore[import-not-found]  # isort: skip
from review_loop.finish import _md  # type: ignore[import-not-found]  # isort: skip


def _with_file_changes(led: Ledger, head: str) -> dict[str, Any]:
    """The ledger as the verifier gets it in a round on ``head``."""
    return vcs._with_file_changes(store._Ctx(led.repo, ISSUE, protected=frozenset()), led.data(), head)


# ---------------------------------------------------------------------------
# The table of the comment, and what changed since each decision
# ---------------------------------------------------------------------------


def test_the_table_of_the_comment(led: Ledger) -> None:
    led.round(_obj([_finding(title="pipe | inside")]), {"F-001": ("rejected", "user")})
    lines = _md(led.data()).splitlines()
    assert lines[0] == "| ID | Round | Source | Sev | Where | Title | State | By | Relation |"
    assert lines[2] == (
        "| F-001 | 1 | sph-review-edge-case-hunter | must-fix | a.py:1 | pipe \\| inside | rejected | user |  |"
    )


def test_file_changed_true_false_null(led: Ledger) -> None:
    _commit(led.repo, "b.py", "b\n")
    led.round(
        _obj(
            [
                _finding("C-1", where="a.py:1"),
                _finding("C-2", where="b.py:4-9"),
                _finding("C-3", where="a.py and b.py"),
                _finding("C-4", where="missing.py:3"),
            ]
        ),
        {
            "F-001": ("rejected", "user"),
            "F-002": ("rejected", "user"),
            "F-003": ("rejected", "user"),
            "F-004": ("rejected", "user"),
        },
    )
    head = _commit(led.repo, "a.py", "changed\n")
    out = _with_file_changes(led, head)
    by_id = {f["id"]: f for f in out["findings"]}
    assert by_id["F-001"]["file_changed"] is True
    assert "+changed" in out["diffs"][by_id["F-001"]["diff_since_decision"]]
    assert (by_id["F-002"]["file_changed"], by_id["F-002"]["diff_since_decision"]) == (False, None)
    assert (by_id["F-003"]["file_changed"], by_id["F-003"]["diff_since_decision"]) == (None, None)
    assert (by_id["F-004"]["file_changed"], by_id["F-004"]["diff_since_decision"]) == (None, None)


def test_git_error_is_null(led: Ledger) -> None:
    led.load(FIX_PENDING)
    data = led.data()
    data["rounds"][0]["head"] = "0" * 40
    led.write(data)
    out = _with_file_changes(led, _head(led.repo))
    assert out["findings"][0]["file_changed"] is None


def test_the_diffs_since_a_decision_are_given_once_and_to_the_rejected_alone(led: Ledger) -> None:
    """Two rejected findings of one file and one round share one diff; an accepted or a resolved one has none, only
    whether its file changed."""
    led.load(ACCEPTED_1)
    rejected = [_finding(), _finding("C-2", where="a.py:2", title="another")]
    kept = [_finding("C-3", where="a.py:3", title="to fix")]
    decisions = {"F-002": ("rejected", "user"), "F-003": ("rejected", "user"), "F-004": ("accepted", None)}
    led.round(_obj([*rejected, *kept], [_check("F-001")]), decisions)
    out = _with_file_changes(led, _commit(led.repo, "a.py", "changed\n"))
    resolved, first, second, accepted = out["findings"]
    assert first["diff_since_decision"] == second["diff_since_decision"] == "a.py@2"
    assert list(out["diffs"]) == ["a.py@2"] and "+changed" in out["diffs"]["a.py@2"]
    for f, state in ((resolved, "resolved"), (accepted, "accepted")):
        assert (f["state"], f["file_changed"]) == (state, True) and "diff_since_decision" not in f


def test_skips_undecided(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))
    out = _with_file_changes(led, _head(led.repo))
    assert "file_changed" not in out["findings"][0]


def test_diff_since_decision_is_capped(led: Ledger) -> None:
    led.round(_obj([_finding()]), {"F-001": ("rejected", "user")})
    head = _commit(led.repo, "a.py", "".join(f"line {i}\n" for i in range(500)))
    lines = _with_file_changes(led, head)["diffs"]["a.py@1"].splitlines()
    assert len(lines) == vcs.DIFF_CAP
    assert lines[-1].startswith("... [truncated: ")


# -- finish -------------------------------------------------------------------------


def test_finish_commits_pushes_and_posts_the_comment_once(led: Ledger, issues: FakeGitHub) -> None:
    led.load(CANDIDATE)
    _story(led, _D1)
    _git(led.repo, "add", "--", STORY_REL)
    _git(led.repo, "commit", "-q", "-m", "story")
    pushed = _pushes(led)
    _file(led, "F-001")
    _drop(led, "D-1", "cosmetic")
    out = led.ok("finish")
    assert out == {"committed": True, "pushed": True, "comment": "posted", "malformed": [], "settled": []}
    assert _git(led.repo, "log", "-1", "--format=%s") == SAMPLE_NAMES.subject(ISSUE, "review ledger")
    assert pushed == [_head(led.repo)]  # pushed after the ledger commit
    (comment,) = led.comments
    lines = comment["body"].splitlines()
    assert lines[0] == "Review loop: 1 round(s), 1 finding(s) — 0 fixed, 1 skipped."
    assert lines[1] == "Follow-ups: F-001 → #101; not filed: D-1 (cosmetic)."
    assert lines[4].startswith("| ID | Round |") and "| F-001 |" in lines[6]
    again = led.ok("finish")  # a resumed session
    assert (again["committed"], again["comment"]) == (False, "already there")
    assert len(led.comments) == 1


def test_finish_refuses_while_a_candidate_has_no_outcome(led: Ledger) -> None:
    """The follow-up offer cannot be skipped."""
    led.load(CANDIDATE)
    pushed = _pushes(led)
    err = led.fail("finish")
    assert err["keys"] == ["F-001"] and "followup" in err["hint"]
    assert pushed == [] and led.comments == []


def test_finish_refuses_while_the_loop_is_not_done(led: Ledger) -> None:
    led.load(FIX_PENDING)
    pushed = _pushes(led)
    assert led.fail("finish")["action"] == "fix-then-review"
    assert pushed == [] and led.comments == []


def test_finish_refuses_uncommitted_work(led: Ledger) -> None:
    led.load(CLEAN_1)
    _pushes(led)
    (led.repo / "new.py").write_text("x\n", encoding="utf-8")
    assert led.fail("finish")["files"] == ["new.py"]
