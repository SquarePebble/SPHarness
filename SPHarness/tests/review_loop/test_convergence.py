"""The convergence brakes: check rounds, the cap, a late round without a must-fix, the replay of a long loop. And the
protected branches.
"""

from __future__ import annotations

import json
from types import ModuleType
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_TESTS
from SPHarness.tests.review_loop._ledger import (
    _DOC,
    BRANCH,
    EMPTY_1,
    ISSUE,
    LEDGER_REL,
    PROTECTED,
    Ledger,
    _before_round,
    _check,
    _commit,
    _empty_rounds,
    _entry,
    _finding,
    _fu,
    _git,
    _head,
    _keys,
    _obj,
)

from review_loop import changes, store, vcs  # type: ignore[import-not-found]  # isort: skip


# A long loop of an invented project: 8 rounds, 35 findings, no must-fix. It holds what the replay reads, no more.
LONG_LOOP_LEDGER = HARNESS_TESTS / "data" / "long-loop.review_ledger.json"


_TEMPLATE = "SPHarness/scripts/agent_templates/x.md.j2"
_PINNING_TEST = "SPHarness/tests/agents/test_x.py"


# case → (round, paths changed since its head, flags, mode, reason)
_CHECK_CASES: dict[str, tuple[int, tuple[str, ...], tuple[str, ...], str, str | None]] = {
    "text-only": (3, (_DOC, _TEMPLATE), (), "check", "text-only change"),
    # The tests that pin text are code — a reviewer reads them.
    "pinning-test-is-code": (3, (_DOC, _PINNING_TEST), (), "delta", None),
    "text-and-code": (3, (_DOC, _TEMPLATE, "a.py"), (), "delta", None),
    "prefix-is-a-directory": (3, ("docs.py",), (), "delta", None),
    "round-2": (2, (_DOC,), (), "full", None),
    "force-full": (3, (_DOC,), ("--force-full",), "full", "forced"),
    "fixed-no-commit": (3, (), ("--fixed-no-commit",), "check", "fixed without a commit"),
    "fixed-no-commit-text": (3, (_DOC,), ("--fixed-no-commit",), "check", "fixed without a commit"),
    "fixed-no-commit-code": (3, ("a.py",), ("--fixed-no-commit",), "delta", "fixed without a commit"),
    "fixed-no-commit-force-full": (
        3,
        (),
        ("--fixed-no-commit", "--force-full"),
        "full",
        "fixed without a commit",
    ),
}


@pytest.mark.parametrize("case", sorted(_CHECK_CASES))
def test_start_round_check_mode(led: Ledger, case: str) -> None:
    """The fix of a must-fix, in round >= 3: ``check`` when it touched no code, one declared with no commit included."""
    n, paths, flags, mode, reason = _CHECK_CASES[case]
    last_head = _before_round(led, n)
    for path in paths:
        _commit(led.repo, path, "changed\n")
    out = led.start(*flags)
    assert (out["status"], out["round"], out["mode"], out["reason"]) == ("new", n, mode, reason)
    assert out["base"] == (None if mode == "full" else last_head)
    assert led.data()["rounds"][-1]["mode"] == mode  # a new value of the existing key
    if mode == "check":
        assert out["roster"] == []


def test_start_round_check_mode_redoes_an_interrupted_round(led: Ledger) -> None:
    """A ``--fixed-no-commit`` round 3 interrupted before ``add`` is redone as a check round."""
    last_head = _before_round(led, 3)
    assert led.start("--fixed-no-commit")["mode"] == "check"
    redo = led.start()  # the resumed session passes no flag
    assert (redo["discarded"], redo["round"], redo["mode"]) == (True, 3, "check")
    assert (redo["base"], redo["reason"], redo["roster"]) == (last_head, "fixed without a commit", [])


@pytest.mark.parametrize("flags", [(), ("--fixed-no-commit",)])
def test_start_round_check_mode_needs_a_linear_history(led: Ledger, flags: tuple[str, ...]) -> None:
    """A merge of another branch than the base since the last head is a full round, text-only or not."""
    _before_round(led, 3)
    _git(led.repo, "checkout", "-q", "-b", "side")
    _commit(led.repo, _DOC, "side\n")
    _git(led.repo, "checkout", "-q", BRANCH)
    _commit(led.repo, "docs/y.md", "main\n")
    _git(led.repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    out = led.start(*flags)
    assert out["mode"] == "full"
    assert out["reason"] == (
        "fixed without a commit" if flags else "a merge since the last round that is not one of the base"
    )


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("docs/x.md", True),
        ("SPHarness/docs/rules.md", True),
        (_TEMPLATE, True),
        ("SPHarness/docs/method.md", False),  # the method page, which AGENTS.md imports
        ("SPHarness/docs/method.md.bak", True),  # the exact path alone
        (_PINNING_TEST, False),
        ("docs.py", False),
    ],
)
def test_a_changed_path_is_text_or_code(path: str, text: bool) -> None:
    assert changes._is_text(path) is text


def test_the_changed_paths_are_read_as_git_names_them(led: Ledger) -> None:
    """A path that git would quote, the ledger left out, a file moved out of the code."""
    ctx = store._Ctx(led.repo, ISSUE, PROTECTED)

    def paths(base: str) -> tuple[str, ...]:
        return tuple(changes._own_changes(ctx, base, _head(led.repo), None).paths)

    base = _head(led.repo)
    doc = _commit(led.repo, "docs/é x.md", "text\n")
    assert paths(base) == ("docs/é x.md",)
    _commit(led.repo, LEDGER_REL, "{}\n")
    assert paths(doc) == ()
    _git(led.repo, "mv", "a.py", "docs/a.md")
    _git(led.repo, "commit", "-q", "-m", "rename")
    assert paths(doc) == ("a.py", "docs/a.md")


def test_check_round_reopens_a_fix_that_did_not_land(led: Ledger) -> None:
    """A check round is a round like any other — ``STILL-PRESENT`` reopens the finding."""
    led.load(EMPTY_1)
    led.triaged(_obj([_finding()]))
    _commit(led.repo, _DOC, "the fix\n")
    assert led.start()["mode"] == "check"
    out = led.add(_obj([], [_check("F-001", "STILL-PRESENT")]))
    assert (out["findings"], out["checks"]) == ({}, {"F-001": "reopened"})
    assert out["applied"] == [{"id": "F-001", "bucket": "Blocking", "to": "accepted", "by": "auto"}]
    assert led.finding("F-001")["decided_round"] == 3
    assert out["next"] == led.next() and out["next"]["action"] == "fix-then-review"
    _commit(led.repo, _DOC, "the fix, again\n")
    again = led.start()  # accepted again in round 3: a check round can follow a check round
    assert (again["round"], again["mode"]) == (4, "check")
    led.add(_obj([], [_check("F-001")]))
    led.commit_ledger()
    assert led.next()["action"] == "done"


@pytest.mark.parametrize("verified", [True, False])
def test_late_round_without_must_fix_ends_the_loop(led: Ledger, verified: bool) -> None:
    """In round >= 3, a round with no ``must-fix`` asks nothing, whatever its findings carry.

    Round 2 accepts the first finding and the user rejects the second. Round 3 then reports a
    question, a flip-flop, a challenge — or, unverified, a ``should-fix``: none reaches the
    user.
    """
    _empty_rounds(led, 1)
    led.round(_obj([_finding("C-1"), _finding("C-2")]), {"F-001": ("accepted", None), "F-002": ("rejected", "user")})
    _commit(led.repo, "a.py", "the fix\n")
    assert led.start()["round"] == 3
    if verified:
        led.add(
            _obj(
                [
                    _finding("C-1", severity="should-fix", needs_user=True, note="A or B"),
                    _finding("C-2", severity="nice-to-have", needs_user=True, note="A or B"),
                    _finding("C-3", severity="should-fix", kind="FLIP-FLOP", ref="F-001"),
                    _finding("C-4", severity="should-fix", kind="FLIP-FLOP", ref="F-002"),
                ],
                [_check("F-001")],
            )
        )
    else:
        led.unverified(_entry("a title"))
    out = led.ok("triage")
    assert out["user"] == []
    assert {a["bucket"] for a in out["applied"]} <= {"Late should-fix", "Nice-to-have"}
    assert all(a["to"] == "rejected" for a in out["applied"])
    led.ok("close-round")
    led.commit_ledger()
    nxt = led.next()
    if verified:
        assert (nxt["action"], nxt["round"], nxt["fix"], nxt["unchecked"]) == ("done", 3, [], [])
        assert _keys(_fu(led)) == ["F-002", "F-003", "F-005"]  # the should-fix ones are follow-ups
    else:
        # A fix never checked does not pass in silence.
        assert (nxt["action"], nxt["reason"], nxt["unchecked"]) == ("ask-user", "unverified", ["F-001"])
        assert _keys(_fu(led)) == ["F-003"]  # a follow-up, like any late should-fix


def test_the_replay_of_a_long_loop_ends_at_round_3(led: Ledger) -> None:
    """A loop that once took 8 rounds, for 35 findings with no ``must-fix``, stops at round 3.

    Each recorded round is given back as it was reported — its findings as ``NEW``, with their
    stored grading — and every question is answered with its ``recommended`` option.
    """
    recorded = json.loads(LONG_LOOP_LEDGER.read_text(encoding="utf-8"))
    assert (len(recorded["rounds"]), len(recorded["findings"])) == (8, 35)
    nxt: dict[str, Any] = {}
    for rnd in recorded["rounds"]:
        started = led.start()
        assert started["round"] == rnd["n"]
        # With no reviewer in the round, nothing new is reported.
        of_round = [f for f in recorded["findings"] if f["round"] == rnd["n"] and started["roster"]]
        reported = sorted(of_round, key=lambda f: f["id"])
        findings = [
            _finding(
                f"C-{i}",
                source=f["source"],
                severity=f["reported_severity"],
                graded=f["severity"],
                where=f["where"],
                title=f["title"],
                verdict=f["verdict"],
                evidence=f["evidence"],
                reproduces_when=f["reproduces_when"],
                note=f["note"],
                needs_user=f["needs_user"],
            )
            for i, f in enumerate(reported, start=1)
        ]
        held = [f["id"] for f in led.data()["findings"] if f["state"] == "accepted"]
        checks = [_check(fid, "STILL-PRESENT" if rnd["effects"].get(fid) == "reopened" else "RESOLVED") for fid in held]
        added = led.add(_obj(findings, checks))
        assert [res["id"] for res in added["findings"].values()] == [f["id"] for f in reported]
        for ask in led.ok("triage")["user"]:
            if ask["recommended"] == "fix":
                led.set(ask["id"], "accepted")
            else:
                led.set(ask["id"], "rejected", "user")
        led.ok("close-round")
        led.commit_ledger()
        nxt = led.next()
        if nxt["action"] == "done":
            break
        assert nxt["action"] == "fix-then-review", nxt
        _commit(led.repo, "a.py", f"fix of round {rnd['n']}\n")
    assert (nxt["action"], nxt["round"], nxt["max"]) == ("done", 3, 4)
    assert nxt["tally"] == [
        {"round": 1, "findings": 13, "must_fix": 0},
        {"round": 2, "findings": 6, "must_fix": 0},
        {"round": 3, "findings": 0, "must_fix": 0},
    ]
    assert [r["mode"] for r in led.data()["rounds"]] == ["full", "full", "check"]  # small fixes, none of them serious
    late = [c["key"] for c in _fu(led)["candidates"] if c["why"] == "late-should-fix"]
    assert late == ["F-014", "F-015"]
    assert led.finding("F-018")["rejected_by"] == "default-skip"  # a nice-to-have question is not asked


def test_the_loop_refuses_the_default_branch(led: Ledger) -> None:
    """The loop commits and pushes its branch: it never runs on `main`."""
    _git(led.repo, "checkout", "-q", "-b", "main")
    with pytest.raises(store.LedgerError) as exc:
        vcs._branch(store._Ctx(led.repo, ISSUE, PROTECTED))
    assert exc.value.code == 1
    assert "main" in exc.value.payload["error"]


@pytest.mark.parametrize("branch", ["master", "beta-test"])
def test_the_loop_refuses_every_protected_branch(led: Ledger, branch: str) -> None:
    """``main``, ``master`` and the setting's base (``beta-test`` here)."""
    _git(led.repo, "checkout", "-q", "-b", branch)
    with pytest.raises(store.LedgerError) as exc:
        vcs._branch(store._Ctx(led.repo, ISSUE, protected=frozenset({"main", "master", "beta-test"})))
    assert branch in exc.value.payload["error"]


@pytest.mark.real_task_base
def test_the_main_reads_the_setting(
    led: Ledger, mod: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger's main protects the setting of the main checkout."""
    from SPHarness.tests.conftest import write_settings

    write_settings(led.repo, {"base_branch": "beta-test"})
    monkeypatch.setitem(mod._COMMANDS, "next-round", lambda ctx, args: {"protected": sorted(ctx.protected)})
    assert mod.main(["next-round", "--issue", str(ISSUE), "--root", str(led.repo)]) == 0
    assert json.loads(capsys.readouterr().out) == {"protected": ["beta-test", "main", "master"]}
