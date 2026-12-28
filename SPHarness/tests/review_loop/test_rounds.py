"""``start-round``: the mode of a round, its roster, the sync with origin, the diff of the whole pull request, a round
started again, the rounds that the user asks for.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_NAMES
from SPHarness.tests.review_loop._ledger import (
    _ACCEPT,
    _CORRECT,
    _EDGE,
    _FIT,
    ACCEPTED_1,
    BASED,
    BRANCH,
    CLEAN_1,
    CLEAN_2,
    COMMITTED_UNFINISHED,
    FIX_PENDING,
    ISSUE,
    LEDGER_REL,
    OLD,
    SYNCED,
    UNCHECKED,
    Ledger,
    _check,
    _commit,
    _f_must_fix_round_1,
    _finding,
    _git,
    _head,
    _input,
    _obj,
)

from review_loop import rounds, store, vcs  # type: ignore[import-not-found]  # isort: skip


# ---------------------------------------------------------------------------
# start-round branches
# ---------------------------------------------------------------------------


def test_start_round_first_round_is_full(led: Ledger) -> None:
    out = led.start()
    assert out == {
        "status": "new",
        "discarded": False,
        "round": 1,
        "mode": "full",
        "base": None,
        "head": _head(led.repo),
        "reason": None,
        "roster": [
            "sph-review-edge-case-hunter",
            "sph-review-correctness-hunter",
            "sph-review-fit-auditor",
            "sph-review-acceptance-auditor",
        ],
        "brief": out["brief"],
    }
    kept = {"n": 1, "head": _head(led.repo), "added": False, "mode": "full", "flags": [], "roster": out["roster"]}
    assert led.data()["rounds"] == [{**kept, "base_branch": SAMPLE_BASE}]


def test_start_round_discards_dirty_tracked_ledger(led: Ledger) -> None:
    """A round started and never recorded is redone as it was opened: a plain round with no flag."""
    led.load(ACCEPTED_1)
    committed = led.path.read_text(encoding="utf-8")
    led.start()  # round 2 started, never recorded
    _git(led.repo, "add", "--", LEDGER_REL)  # staged counts as dirty too
    out = led.start()
    assert (out["discarded"], out["round"], out["reason"]) == (True, 2, None)
    assert json.loads(committed)["findings"] == led.data()["findings"]
    assert led.data()["rounds"][-1]["flags"] == []


def test_start_round_no_change_same_head(led: Ledger) -> None:
    led.load(CLEAN_1)
    out = led.start()
    assert out == {
        "status": "no-change",
        "discarded": False,
        "round": 1,
        "mode": None,
        "base": None,
        "head": _head(led.repo),
        "reason": None,
        "roster": [],
        "brief": None,
        "hint": out["hint"],
    }
    assert len(led.data()["rounds"]) == 1


def test_start_round_base_not_ancestor_is_full(led: Ledger) -> None:
    led.load(CLEAN_2)
    first = _git(led.repo, "rev-list", "--max-parents=0", "HEAD")
    _git(led.repo, "checkout", "-q", "-b", "side", first)
    side = _commit(led.repo, "b.py", "side\n")
    _git(led.repo, "checkout", "-q", BRANCH)
    data = led.data()
    data["rounds"][-1]["head"] = side
    led.write(data)
    led.commit_ledger()
    _commit(led.repo, "a.py", "three\n")
    out = led.start()
    assert (out["mode"], out["reason"]) == ("full", "base not an ancestor")


def test_start_round_base_unknown_is_full(led: Ledger) -> None:
    led.load(CLEAN_2)
    data = led.data()
    data["rounds"][-1]["head"] = "0" * 40
    led.write(data)
    led.commit_ledger()
    out = led.start()
    assert (out["status"], out["mode"], out["reason"]) == ("new", "full", "base unknown")


# ---------------------------------------------------------------------------
# What start-round says of a round committed unfinished
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("new_code", [False, True])
@pytest.mark.parametrize("recovering", [False, True])
def test_committed_unfinished_reports_changed_since_round(led: Ledger, recovering: bool, new_code: bool) -> None:
    """The refusal names the round, its open findings and whether code came after it; a recovery decision on the
    way changes none of it."""
    led.load(COMMITTED_UNFINISHED)
    if new_code:
        _commit(led.repo, "a.py", "new code\n")
    if recovering:
        led.set("F-001", "accepted")  # an uncommitted recovery decision
    err = led.fail("start-round")
    assert set(err) == {"error", "round", "open", "changed_since_round", "hint", "discarded"}
    assert err["error"].startswith("round 1 committed unfinished") and err["round"] == 1
    assert err["open"] == (["F-002"] if recovering else ["F-001", "F-002"])
    assert err["changed_since_round"] is new_code
    assert "start-round again" not in err["hint"]


# ---------------------------------------------------------------------------
# The hint of a recovery
# ---------------------------------------------------------------------------


def test_recovery_hint_points_to_next_round_without_restating_routing() -> None:
    hint = rounds._RECOVERY_HINT
    assert "next-round" in hint
    for rule in ("finish-task", "restart", "start-round again", "fix plan", "triage"):  # routing lives in next-round
        assert rule not in hint, rule


# ---------------------------------------------------------------------------
# start-round: the roster
# ---------------------------------------------------------------------------

_REGRESSION = "sph-review-regression-proof"


def test_start_round_roster_follows_the_lane(led: Ledger) -> None:
    """The reviewers of a full and of a delta round come from the issue's lane — no flag."""
    led.monkeypatch.setattr(
        vcs, "_task_axes", lambda issue: {"kind": "bug", "target": "product", "lane": "bug-product"}
    )
    first = [_EDGE, _CORRECT, _FIT, _REGRESSION]
    second = [_EDGE, _CORRECT, _REGRESSION]  # the fit auditor runs in round 1 only
    delta = [_EDGE, _CORRECT]
    asked = ("--force-full",)
    for text, flags, mode, roster in (
        ("one", (), "full", first),
        ("two", asked, "full", second),
        ("3", (), "delta", delta),
    ):
        _commit(led.repo, "a.py", f"{text}, again\n")
        out = led.start(*flags)
        assert (out["mode"], out["roster"]) == (mode, roster)
        led.add(_obj())
        led.commit_ledger()


@pytest.mark.parametrize("bug", [False, True])
def test_roster_table(bug: bool) -> None:
    """The roster of every (lane column, mode, round)."""
    last = _REGRESSION if bug else _ACCEPT
    for n in (1, 2, 3, 6):
        assert rounds._roster(bug, "full", n) == ([_EDGE, _CORRECT, _FIT, last] if n == 1 else [_EDGE, _CORRECT, last])
        assert rounds._roster(bug, "delta", n) == [_EDGE, _CORRECT]
        assert rounds._roster(bug, "check", n) == []  # a check round has no reviewer
    rosters = [rounds._roster(bug, mode, n) for mode in ("full", "delta", "check") for n in (1, 2, 3)]
    assert {name for roster in rosters for name in roster} == {_EDGE, _CORRECT, _FIT, last}


@pytest.mark.parametrize(
    ("flag", "full"),
    [
        ("--bug-product", [_EDGE, _CORRECT, _FIT, _REGRESSION]),
        ("--no-bug-product", [_EDGE, _CORRECT, _FIT, _ACCEPT]),
    ],
)
def test_start_round_roster_flag_overrides_the_lane(led: Ledger, flag: str, full: list[str]) -> None:
    def unread(issue: int) -> dict[str, str]:
        raise AssertionError("the labels are not read when the roster is chosen by hand")

    led.monkeypatch.setattr(vcs, "_task_axes", unread)
    assert led.start(flag)["roster"] == full
    assert "lane" not in led.data()  # no lane recorded, the product rules apply


@pytest.mark.parametrize("labels", [None, ["kind:bug"]])
def test_start_round_fails_when_the_lane_cannot_be_read(led: Ledger, labels: list[str] | None) -> None:
    """Unreadable labels, or labels that declare no lane, never fall back to a default roster."""

    _labels_on_github(led, labels or [], refuse=set() if labels else {"issue view"})
    err = led.fail("start-round")
    assert "label" in err["error"] and err["detail" if labels is None else "labels"]
    assert not led.path.exists()  # no round was opened


def test_a_round_opens_when_the_token_cannot_see_a_blocker(led: Ledger) -> None:
    """The lane needs the labels alone: a link that GitHub hides, which fails the query of the links, stops nothing."""
    github = _labels_on_github(led, ["kind:bug", "target:product", "x"], hidden={8})
    assert led.start()["roster"] == [_EDGE, _CORRECT, _FIT, _REGRESSION]
    assert led.data()["lane"] == "bug-product"
    assert github.select("read") == []


def _labels_on_github(led: Ledger, labels: list[str], **switches: Any) -> FakeGitHub:
    """The task's labels are read for real, on a GitHub where the task waits for issue 8."""
    import utils

    github = FakeGitHub(**switches)
    github.add(8)
    github.add(ISSUE, labels=labels, blocked_by=[8])
    real = utils.run
    led.monkeypatch.setattr(vcs, "_task_axes", led.real["_task_axes"])
    led.monkeypatch.setattr(utils, "run", lambda cmd, **kw: github(cmd, **kw) if cmd[0] == "gh" else real(cmd, **kw))
    return github


def _whole_pr(merge_base: str, head: str) -> str:
    """The brief's command for the diff of the whole PR."""
    return f"`git diff --irreversible-delete {merge_base}..{head} -- . ':(exclude){LEDGER_REL}'`"


def test_start_round_brief_names_the_diff_and_the_explained_files(led: Ledger) -> None:
    """One brief for every reviewer: the PR diff in a full round, the change since the last head in a delta one."""
    first = _head(led.repo)
    brief = led.start("--bug-product")["brief"]
    assert f"Diff to review: {_whole_pr(first, first)}" in brief and SAMPLE_NAMES.story_path(ISSUE) in brief
    assert f"`git show {first}:<path>`" in brief
    led.add(_obj())
    led.commit_ledger()
    _commit(led.repo, "b.py", "a review fix\n")
    led.round(_obj(), None, "--bug-product")
    base = led.data()["rounds"][-1]["head"]
    head = _commit(led.repo, "c.py", "another\n")
    out = led.start("--no-bug-product")
    assert out["mode"] == "delta" and f"`git diff {base}..{head} -- . ':(exclude){LEDGER_REL}'`" in out["brief"]
    assert f"Diff of the whole PR: {_whole_pr(first, head)}" in out["brief"]
    assert "Explained files" not in out["brief"]  # only the regression-proof reviewer uses them
    led.add(_obj())
    led.commit_ledger()
    full = led.start("--bug-product", "--force-full")
    assert f"Explained files (changed by review fixes): b.py, c.py, {LEDGER_REL}" in full["brief"]
    assert first != head


# ---------------------------------------------------------------------------
# start-round: the sync with origin
# ---------------------------------------------------------------------------


@pytest.fixture
def synced(led: Ledger) -> Ledger:
    """``led`` with the real ``_sync``, on a branch pushed to a bare ``origin``."""
    led.load(SYNCED)
    led.monkeypatch.setattr(vcs, "_sync", led.real["_sync"])
    return led


def _origin_head(led: Ledger) -> str:
    return _git(led.repo, "ls-remote", "origin", f"refs/heads/{BRANCH}").split()[0]


def test_start_round_pushes_a_local_branch_that_is_ahead(synced: Ledger) -> None:
    head = _commit(synced.repo, "a.py", "a fix\n")
    assert _origin_head(synced) != head
    assert synced.ok("start-round")["head"] == head
    assert _origin_head(synced) == head


def test_start_round_refuses_a_local_branch_that_is_behind_or_diverged(synced: Ledger) -> None:
    first = _head(synced.repo)
    _commit(synced.repo, "a.py", "pushed from elsewhere\n")
    _git(synced.repo, "push", "-q", "origin", BRANCH)
    _git(synced.repo, "reset", "-q", "--hard", first)
    assert "behind" in synced.fail("start-round")["error"]
    _commit(synced.repo, "b.py", "local only\n")
    assert "diverged" in synced.fail("start-round")["error"]
    assert not synced.path.exists()


def test_start_round_refuses_uncommitted_work_but_not_the_ledger(synced: Ledger) -> None:
    """Reviewers read the worktree: it must be the commit under review. A dirty ledger is a round to redo."""
    (synced.repo / "a.py").write_text("not committed\n", encoding="utf-8")
    err = synced.fail("start-round")
    assert err["files"] == ["a.py"] and err["hint"]
    _git(synced.repo, "checkout", "--", "a.py")
    synced.ok("start-round")
    assert synced.ok("start-round")["discarded"] is True


# ---------------------------------------------------------------------------
# The diff of the whole PR: read from git, so GitHub's limit of lines does not stop the review
# ---------------------------------------------------------------------------


@pytest.fixture
def based(led: Ledger) -> Ledger:
    """``synced``, with the PR's base on origin, which moved on after the branch left it; the branch deletes a file."""
    led.load(BASED)
    led.monkeypatch.setattr(vcs, "_sync", led.real["_sync"])
    led.monkeypatch.setattr(vcs, "_merge_base", led.real["_merge_base"])
    return led


def test_a_full_round_reads_the_diff_of_the_whole_pr_from_git(based: Ledger) -> None:
    """The fake refuses ``gh pr diff``. A deleted file shows by its name alone; the base's own commits do not show."""
    out = based.start()
    assert (out["mode"], out["base"]) == ("full", None)
    assert f"Diff to review: {_whole_pr(based.fork, out['head'])}" in out["brief"]
    assert f"`git show {based.fork}:<path>`" in out["brief"]
    based.consolidate(0)
    patch = _input(based, "diff.patch").read_text()
    command = out["brief"].partition("Diff to review: `")[2].partition("`")[0]
    printed = subprocess.run(command, shell=True, cwd=based.repo, capture_output=True, text=True, check=True).stdout
    assert patch == printed
    assert "+two" in patch and "deleted file mode" in patch and "old.py" in patch
    assert OLD not in patch and "elsewhere.py" not in patch
    deleted = _input(based, "deleted.patch").read_text()  # the verifier gets the old content of the deleted files
    assert f"-{OLD}" in deleted and "b.py" not in deleted


def test_the_whole_pr_diff_leaves_the_ledger_out(based: Ledger) -> None:
    based.round(_obj())
    _commit(based.repo, "b.py", "three\n")
    based.start()
    based.consolidate(0)
    patch = _input(based, "diff.patch").read_text()
    assert "+three" in patch and LEDGER_REL not in patch


def test_a_base_that_moves_during_the_round_changes_nothing(based: Ledger) -> None:
    based.start()
    based.consolidate(0)
    before = _input(based, "diff.patch").read_text()
    tree = _git(based.repo, "rev-parse", "HEAD^{tree}")
    tip = _git(based.repo, "ls-remote", "origin", f"refs/heads/{SAMPLE_BASE}").split()[0]
    moved = _git(based.repo, "commit-tree", tree, "-p", tip, "-m", "the base moves")
    _git(based.repo, "push", "-q", "origin", f"{moved}:refs/heads/{SAMPLE_BASE}")
    based.consolidate(0)
    assert _input(based, "diff.patch").read_text() == before


def test_no_deleted_patch_is_left_when_the_round_deletes_nothing(based: Ledger) -> None:
    """The one of an earlier round goes: in a full round that deletes nothing, and in a delta round."""
    based.start()
    based.consolidate(0)
    based.add(_obj())
    based.commit_ledger()
    _commit(based.repo, "old.py", OLD)
    assert based.start("--force-full")["mode"] == "full"
    assert _input(based, "deleted.patch").exists()
    based.consolidate(0)
    assert not _input(based, "deleted.patch").exists()
    based.add(_obj())
    based.commit_ledger()
    _input(based, "deleted.patch").write_text("an earlier round's\n")
    _git(based.repo, "rm", "-q", "b.py")
    _git(based.repo, "commit", "-q", "-m", "delete b.py")
    assert based.start()["mode"] == "delta"
    based.consolidate(0)
    assert not _input(based, "deleted.patch").exists()
    assert "-two" in _input(based, "diff.patch").read_text()  # a delta keeps the content of what it deletes


def _no_base(led: Ledger) -> None:
    _git(led.repo, "push", "-q", "origin", "--delete", SAMPLE_BASE)


def test_start_round_writes_no_round_when_the_base_cannot_be_fetched(based: Ledger) -> None:
    _no_base(based)
    err = based.fail("start-round")
    assert SAMPLE_BASE in err["error"] and err["detail"]
    assert not based.path.exists()


def test_an_interrupted_round_is_kept_when_the_base_cannot_be_fetched(based: Ledger) -> None:
    """The round the user asked for is still there, with its flags, for the next try."""
    n = based.start("--force-full")["round"]
    before = based.path.read_bytes()
    _git(based.repo, "fetch", "-q", "origin", SAMPLE_BASE)
    tip = _git(based.repo, "rev-parse", "FETCH_HEAD")
    _no_base(based)
    assert SAMPLE_BASE in based.fail("start-round")["error"]
    assert based.path.read_bytes() == before
    assert based.next()["action"] == "review"
    _git(based.repo, "push", "-q", "origin", f"{tip}:refs/heads/{SAMPLE_BASE}")
    redo = based.start()  # the resumed session passes no flag
    assert (redo["status"], redo["discarded"], redo["round"], redo["mode"]) == ("new", True, n, "full")
    assert based.data()["rounds"][-1]["flags"] == ["force-full"]


def test_start_round_writes_no_round_when_the_pr_cannot_be_read(based: Ledger) -> None:
    def refuse(ctx: Any, *args: str, stdin: str | None = None) -> str:
        raise store.LedgerError(1, "gh pr view failed", detail="no PR")

    based.monkeypatch.setattr(vcs, "_gh", refuse)
    assert based.fail("start-round")["detail"] == "no PR"
    assert not based.path.exists()


def test_start_round_refuses_a_base_with_no_common_commit(based: Ledger) -> None:
    tree = _git(based.repo, "rev-parse", "HEAD^{tree}")
    orphan = _git(based.repo, "commit-tree", tree, "-m", "another history")
    _git(based.repo, "push", "-q", "--force", "origin", f"{orphan}:refs/heads/{SAMPLE_BASE}")
    assert "no common commit" in based.fail("start-round")["error"]
    assert not based.path.exists()


def test_consolidate_of_a_full_round_fails_when_the_base_cannot_be_fetched(based: Ledger) -> None:
    based.start()
    _no_base(based)
    before = based.path.read_bytes()
    assert SAMPLE_BASE in based.fail("consolidate", stdin=[])["error"]
    assert based.path.read_bytes() == before


def test_consolidate_fails_when_the_diff_cannot_be_read(led: Ledger) -> None:
    """A failed ``git diff`` is never an empty diff."""
    led.start()
    led.monkeypatch.setattr(vcs, "_merge_base", lambda ctx, head, branch: "0" * 40)
    assert led.fail("consolidate", stdin=[])["error"] == "git diff failed"


def test_a_check_round_does_not_read_the_base(based: Ledger) -> None:
    _f_must_fix_round_1(based)
    _no_base(based)
    out = based.start()
    assert (out["mode"], out["brief"]) == ("check", None)
    based.consolidate(0)
    assert "+the fix" in _input(based, "diff.patch").read_text()


@pytest.mark.parametrize("new_code", [False, True])
def test_start_round_committed_unadded_round_fails(led: Ledger, new_code: bool) -> None:
    """A round committed before its findings were recorded is a hand-made
    state. start-round stops with an error instead of answering no-change (an endless
    next-round / start-round loop) or stacking a new round on top of it."""
    led.start()
    led.commit_ledger()  # committed between start-round and add
    if new_code:
        _commit(led.repo, "a.py", "two\n")
    before = led.path.read_bytes()
    assert led.next()["action"] == "review"
    err = led.fail("start-round")
    assert err["error"] == "round 1 was committed before its findings were recorded"
    assert err["round"] == 1 and "hint" in err
    assert led.path.read_bytes() == before
    assert len(led.data()["rounds"]) == 1


# ---------------------------------------------------------------------------
# The rounds the user asked for
# ---------------------------------------------------------------------------


def test_start_round_redoes_a_discarded_requested_round(led: Ledger) -> None:
    """A round the user asked for ("Review again") and that was interrupted before ``add`` is
    redone as it was opened, not answered ``no-change``."""
    led.load(CLEAN_1)
    first = led.start("--force-full")
    assert (first["round"], first["mode"]) == (2, "full")
    assert led.data()["rounds"][-1]["flags"] == ["force-full"]
    assert led.next()["action"] == "review"  # rule 3: started, never recorded
    redo = led.start()  # the resumed session passes no flag
    assert (redo["status"], redo["discarded"]) == ("new", True)
    assert (redo["round"], redo["mode"]) == (2, "full")
    assert redo["roster"] == first["roster"]
    assert led.data()["rounds"][-1]["flags"] == ["force-full"]


def test_start_round_refuses_a_requested_round_before_the_fix(led: Ledger) -> None:
    """A round requested while the last round's accepted findings are not fixed would
    reopen them as STILL-PRESENT one round later — and skip a should-fix as "late"."""
    flag = "--force-full"
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("accepted", None)})
    before = led.path.read_bytes()
    err = led.fail("start-round", flag)
    assert err["error"] == "round 1 has accepted findings that are not fixed yet"
    assert (err["round"], err["fix"], err["discarded"]) == (1, ["F-001"], False)
    assert "--fixed-no-commit" in err["hint"]
    assert led.path.read_bytes() == before
    _commit(led.repo, "a.py", "the fix\n")
    assert led.start(flag)["round"] == 2  # once the fix is committed the request is served


def test_start_round_fixed_no_commit_declares_a_fix_without_a_commit(led: Ledger) -> None:
    """The one way past that refusal is to say the fix left no commit."""
    led.load(FIX_PENDING)
    assert led.next()["action"] == "fix-then-review"
    assert led.start()["status"] == "no-change"
    out = led.start("--fixed-no-commit")
    assert (out["status"], out["round"], out["mode"], out["reason"]) == ("new", 2, "full", "fixed without a commit")
    assert led.data()["rounds"][-1]["flags"] == ["fixed-no-commit"]
    led.add(_obj([], [_check("F-001")]))
    led.commit_ledger()
    assert led.next()["action"] == "done"


def test_start_round_requested_round_is_served_when_only_unchecked_findings_remain(led: Ledger) -> None:
    """The ``unverified`` question's "re-run the round" is ``--force-full`` on unchecked findings."""
    led.load(UNCHECKED)
    assert led.next()["reason"] == "unverified"
    assert led.start("--force-full")["round"] == 3


@pytest.mark.parametrize("decided", [False, True])
def test_start_round_refuses_to_discard_a_recorded_round(led: Ledger, decided: bool) -> None:
    """A round ``add`` recorded — with the user's decisions — is not reset by a new
    request; it is finished by ``triage`` first."""
    led.start()
    led.add(_obj([_finding(needs_user=True)]))
    if decided:
        led.set("F-001", "accepted", note="option B")
    before = led.path.read_bytes()
    err = led.fail("start-round", "--force-full")
    assert err["error"] == "round 1 is recorded but not committed"
    assert (err["round"], err["discarded"]) == (1, False)
    assert "next-round" in err["hint"]
    assert led.path.read_bytes() == before
    assert led.next()["action"] == "triage"


# ---------------------------------------------------------------------------
# ``--fixed-no-commit`` with ``--force-full``
# ---------------------------------------------------------------------------


def test_start_round_fixed_no_commit_passes_the_refusal_with_force_full(led: Ledger) -> None:
    """A fix declared without a commit is not "not fixed yet", whatever else is asked."""
    led.load(FIX_PENDING)
    out = led.start("--fixed-no-commit", "--force-full")
    assert (out["status"], out["round"], out["mode"], out["reason"]) == ("new", 2, "full", "fixed without a commit")
    assert led.data()["rounds"][-1]["flags"] == ["force-full", "fixed-no-commit"]


def test_start_round_redo_of_a_fixed_no_commit_round_accepts_force_full(led: Ledger) -> None:
    """The flags of an interrupted --fixed-no-commit round are merged, not refused."""
    led.load(FIX_PENDING)
    led.start("--fixed-no-commit")  # interrupted before add
    redo = led.start("--force-full")  # "Review again" in the resumed session
    assert (redo["status"], redo["discarded"], redo["round"]) == ("new", True, 2)
    assert redo["reason"] == "fixed without a commit"
    assert led.data()["rounds"][-1]["flags"] == ["force-full", "fixed-no-commit"]
