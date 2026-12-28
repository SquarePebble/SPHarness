"""``next-round``: the action that each state of the loop calls for."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from SPHarness.tests.review_loop._ledger import (
    ACCEPTED_1,
    CLEAN_1,
    CLOSED,
    EXTENDED,
    FIX_PENDING,
    RESOLVED_2,
    ROUNDS_4,
    UNCHECKED,
    Ledger,
    State,
    _asked,
    _check,
    _commit,
    _entry,
    _finding,
    _git,
    _head,
    _loaded,
    _n_decided_uncommitted,
    _obj,
)


def _n_no_ledger(led: Ledger) -> None:
    pass


def _n_started_not_added(led: Ledger) -> None:
    led.start()


def _n_open(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))


def _n_unchecked_and_fix(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.unverified(_entry("a title", severity="must-fix"))
    led.set("F-002", "accepted")
    led.ok("close-round")


def _n_at_cap_fix_committed(led: Ledger) -> None:
    led.load(ROUNDS_4)
    _commit(led.repo, "a.py", "fix 4\n")


def _n_extended_round_5(led: Ledger) -> None:
    led.load(EXTENDED)
    _commit(led.repo, "a.py", "fix 4\n")
    led.round(_obj([_finding()], [_check("F-004")]), {"F-005": ("accepted", None)})


def _n_reviewed_again_after_close(led: Ledger) -> None:
    led.load(CLOSED)
    led.start("--force-full")


def _n_code_after_clean_round(led: Ledger) -> None:
    led.load(CLEAN_1)
    _commit(led.repo, "a.py", "landed after the review\n")


def _n_unknown_head_after_clean_round(led: Ledger) -> None:
    led.load(CLEAN_1)
    data = led.data()
    data["rounds"][-1]["head"] = "0" * 40  # not a commit of this repo: nothing provable
    led.write(data)
    led.commit_ledger()


def _tally(*must_fix: int) -> list[dict[str, int]]:
    """The ``tally`` of rounds that each reported ``must_fix[i]`` findings, all of them ``must-fix``."""
    return [{"round": i, "findings": k, "must_fix": k} for i, k in enumerate(must_fix, start=1)]


# case → (builder, action, reason or None, fields)
_NEXT_CASES: dict[str, tuple[Callable[[Ledger], None], str, str | None, dict[str, Any]]] = {
    "r1-no-ledger": (_n_no_ledger, "review", None, {"round": 0, "max": 4, "tally": []}),
    "r2-closed-committed": (_loaded(CLOSED), "done", None, {"round": 4}),
    "r3-started-not-added": (_n_started_not_added, "review", None, {"round": 1}),
    "r3-review-again-after-close": (_n_reviewed_again_after_close, "review", None, {"round": 5}),
    "r4-open": (_n_open, "triage", None, {"open": ["F-001"], "fix": []}),
    "r4-decided-uncommitted": (_n_decided_uncommitted, "triage", None, {"open": [], "fix": ["F-001"]}),
    # A clean loop does not hand unreviewed code to finish-task.
    "r5-code-after-clean-round": (_n_code_after_clean_round, "review", None, {"round": 1}),
    "r6-unknown-head-is-not-a-change": (_n_unknown_head_after_clean_round, "done", None, {"round": 1}),
    "r6-clean-round-1": (_loaded(CLEAN_1), "done", None, {"round": 1}),
    "r6-resolved-in-round-2": (
        _loaded(RESOLVED_2),
        "done",
        None,
        {"round": 2, "fix": [], "unchecked": [], "tally": _tally(1, 0)},
    ),
    "r7-fallback-unchecked": (_loaded(UNCHECKED), "ask-user", "unverified", {"fix": [], "unchecked": ["F-001"]}),
    "r8-at-cap": (
        _loaded(ROUNDS_4),
        "ask-user",
        "cap",
        {"round": 4, "max": 4, "fix": ["F-004"], "tally": _tally(1, 1, 1, 1)},
    ),
    "r8-at-cap-fix-committed": (
        _n_at_cap_fix_committed,
        "ask-user",
        "cap",
        {"round": 4, "tally": _tally(1, 1, 1, 1)},
    ),
    "r8-extended-round-5": (
        _n_extended_round_5,
        "ask-user",
        "cap",
        {"round": 5, "max": 5, "tally": _tally(1, 1, 1, 1, 1)},
    ),
    "r9-fix-committed": (_loaded(ACCEPTED_1), "review", None, {"fix": ["F-001"]}),
    "r10-fix-pending": (_loaded(FIX_PENDING), "fix-then-review", None, {"round": 1, "fix": ["F-001"], "unchecked": []}),
    "r10-extended": (_loaded(EXTENDED), "fix-then-review", None, {"round": 4, "max": 5, "fix": ["F-004"]}),
    "r10-fallback-unchecked-and-fix": (
        _n_unchecked_and_fix,
        "fix-then-review",
        None,
        {"fix": ["F-002"], "unchecked": ["F-001"]},
    ),
}


@pytest.mark.parametrize("case", sorted(_NEXT_CASES))
def test_next_round_rule_table(led: Ledger, case: str) -> None:
    """First match: every row of the rule table, and its boundaries. ``next-round`` writes nothing."""
    build, action, reason, fields = _NEXT_CASES[case]
    build(led)
    before = led.path.read_bytes() if led.path.exists() else None
    status = _git(led.repo, "status", "--porcelain", "--untracked-files=all")
    head = _head(led.repo)
    out = led.next()
    assert led.next() == out
    assert (led.path.read_bytes() if led.path.exists() else None) == before
    assert _git(led.repo, "status", "--porcelain", "--untracked-files=all") == status
    assert _head(led.repo) == head
    extra = {"fix-then-review": {"findings"}, "ask-user": {"question", "findings"}}.get(action, set())
    extra |= {"hint"} if reason == "unverified" else set()
    assert set(out) == {"action", "round", "max", "fix", "unchecked", "open", "reason", "tally"} | extra
    assert out["action"] == action, out
    assert [row["round"] for row in out["tally"]] == [
        r["n"] for r in (led.data()["rounds"] if led.path.exists() else [])
    ]
    assert all(set(row) == {"round", "findings", "must_fix"} for row in out["tally"])
    assert isinstance(out["reason"], str) and out["reason"]
    if reason is not None:
        assert out["reason"] == reason
    else:
        assert out["reason"] not in ("cap", "unverified")
    assert {k: out[k] for k in fields} == fields


def test_next_round_gives_the_findings_to_fix(led: Ledger) -> None:
    led.load(FIX_PENDING)
    out = led.next()
    assert [f["id"] for f in out["findings"]] == out["fix"] == ["F-001"]
    assert set(out["findings"][0]) == {
        "id",
        "severity",
        "where",
        "title",
        "note",
        "evidence",
        "reproduces_when",
        "verdict",
        "decision",
        "question",
    }


@pytest.mark.parametrize(
    ("state", "first", "then", "named"),
    [
        (ROUNDS_4, "fix and run one more round", "cap --issue 7 --decision extend", "fix"),
        (UNCHECKED, "re-run the round", "--force-full", "unchecked"),
    ],
    ids=["cap", "unverified"],
)
def test_next_round_ask_user_carries_the_question(led: Ledger, state: State, first: str, then: str, named: str) -> None:
    """The question and its options are the script's; the recommended option is the first one. Each finding the
    question names comes with its title and its ``where``."""
    led.load(state)
    out = led.next()
    question = out["question"]
    assert question["text"]
    left = ", ".join(out[named])
    assert [option["label"] for option in question["options"]] == [
        first,
        f"stop the review: leave {left} as a follow-up",
    ]
    assert then in question["options"][0]["then"]
    assert "cap --issue 7 --decision finish" in question["options"][1]["then"]
    assert [f["id"] for f in out["findings"]] == out[named] != []
    for entry in out["findings"]:
        f = led.finding(entry["id"])
        kept = {key: f[key] for key in ("id", "title", "where", "verdict")}
        assert entry == {**kept, "decision": None, "question": None}
        assert f"{f['id']} ({f['title']})" in question["text"]


def test_next_round_done_refuses_uncommitted_work(led: Ledger) -> None:
    """The loop does not end over work that is not committed; a fix in progress is no obstacle."""
    led.load(CLEAN_1)
    (led.repo / "new.py").write_text("x\n", encoding="utf-8")
    err = led.fail("next-round")
    assert err["files"] == ["new.py"] and err["hint"]
    _git(led.repo, "add", "new.py")
    _git(led.repo, "commit", "-q", "-m", "more code")
    assert led.next()["action"] == "review"  # once committed, it is reviewed
