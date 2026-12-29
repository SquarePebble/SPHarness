"""A round reads what the task itself changed, and only where reviewers find something."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_BASE
from SPHarness.tests.review_loop._ledger import (
    _CORRECT,
    _DOC,
    _EDGE,
    _STILL,
    BEFORE_3,
    BRANCH,
    CLEAN_1,
    EMPTY_1,
    F_SHOULD_FIX,
    ISSUE,
    PROTECTED,
    STORY_REL,
    Ledger,
    _check,
    _commit,
    _empty_rounds,
    _factory,
    _finding,
    _git,
    _grave,
    _head,
    _input,
    _obj,
    _pushes,
    _reopens,
)

from review_loop import changes, store, vcs  # type: ignore[import-not-found]  # isort: skip


def _base_moves(led: Ledger, path: str = "elsewhere.py", content: str | None = "of the base\n") -> None:
    """A commit on the PR's base, as a fetch would bring it: ``path`` changed, or deleted with no ``content``."""
    ref = f"refs/remotes/origin/{SAMPLE_BASE}"
    known = subprocess.run(["git", "rev-parse", "-q", "--verify", ref], cwd=led.repo, capture_output=True, text=True)
    _git(led.repo, "checkout", "-q", "--detach", known.stdout.strip() or led.first)
    if content is None:
        _git(led.repo, "rm", "-q", path)
        _git(led.repo, "commit", "-q", "-m", f"delete {path}")
    else:
        _commit(led.repo, path, content)
    _git(led.repo, "update-ref", ref, "HEAD")
    _git(led.repo, "checkout", "-q", BRANCH)


def _merge_the_base(led: Ledger, *options: str, solved: str | None = None) -> None:
    """Merge the base into the branch; ``solved``: what ``a.py`` holds once its conflict is solved by hand."""
    merge = ["git", "merge", "-q", "--no-ff", "-m", "merge the base", *options, f"origin/{SAMPLE_BASE}"]
    proc = subprocess.run(merge, cwd=led.repo, capture_output=True, text=True, check=False)
    assert (proc.returncode != 0) is (solved is not None), proc.stdout + proc.stderr
    if solved is not None:
        (led.repo / "a.py").write_text(solved, encoding="utf-8")
        _git(led.repo, "add", "a.py")
        _git(led.repo, "commit", "-q", "-m", "merge the base")


def _lines(count: int) -> str:
    return "".join(f"line {i}\n" for i in range(count))


_ORDINARY = _finding(severity="should-fix")


@pytest.mark.parametrize(
    ("path", "test"),
    [
        ("src/test/java/Menu.java", True),
        ("Tests/menu.py", True),
        ("web/__tests__/menu.js", True),
        ("spec/menu.rb", True),
        ("SPECS/menu.rb", True),
        ("MenuTests/Menu.swift", True),
        ("src/conftest.py", True),
        ("test_menu.py", True),
        ("src/menu_test.go", True),
        ("src/menu.test.ts", True),
        ("src/menu.spec.ts", True),
        ("src/MenuTest.java", True),
        ("src/MenuTests.cs", True),
        ("tests", False),
        ("src/contests/menu.py", False),
        ("src/latest.py", False),
        ("src/latest/menu.py", False),
        ("src/testing.py", False),
        ("src/specification/menu.py", False),
        ("src/menu.py", False),
    ],
)
def test_a_changed_path_is_a_test_by_its_name(path: str, test: bool) -> None:
    assert changes._is_test(path) is test


def test_a_line_of_the_story_that_quotes_the_marker_declares_no_rework(led: Ledger) -> None:
    ctx = store._Ctx(led.repo, ISSUE, PROTECTED)
    for text, declared in (
        ("Test-rework: why\n", True),
        ("text\nTest-rework: why\n", True),
        ("- the line `Test-rework: <why>`\n", False),
        ("Test-rework:\nwhy\n", False),
    ):
        _commit(led.repo, STORY_REL, text)
        assert changes._reworks_tests(ctx, _head(led.repo), SAMPLE_BASE) is declared, text


def _accepted_in_round_2(led: Ledger, finding: dict[str, Any]) -> None:
    """Round 2 accepts ``finding``, whatever it asks."""
    _empty_rounds(led, 1)
    led.start()
    if led.add(_obj([finding]))["user"]:
        led.set("F-001", "accepted")
        led.ok("close-round")


@pytest.mark.parametrize(
    ("finding", "code", "tests", "rework", "mode", "reason"),
    [
        (_ORDINARY, 100, 500, None, "check", "ordinary fixes"),
        (_ORDINARY, 101, 0, None, "delta", "large fixes"),
        (_ORDINARY, 50, 50, "the story says so", "check", "ordinary fixes"),
        (_ORDINARY, 50, 51, "the story says so", "delta", "large fixes"),
        (_ORDINARY, 0, 101, "the pull request holds nothing else", "delta", "large fixes"),
        (_ORDINARY, 0, 101, None, "check", "ordinary fixes"),
        (_ORDINARY, 0, 101, "git cannot say", "delta", "large fixes"),
        (_finding(), 0, 1, None, "delta", None),
        (_grave(), 0, 1, None, "delta", None),
        (_finding(), 0, 1, "the story says so", "delta", None),
        (_finding(), 0, 1, "the pull request holds nothing else", "delta", None),
    ],
)
def test_a_late_round_has_reviewers_after_a_serious_or_a_large_fix(
    led: Ledger, finding: dict[str, Any], code: int, tests: int, rework: str | None, mode: str, reason: str | None
) -> None:
    """The size of a fix is the code it adds and removes, texts left out, and tests too but in a rework of tests. The
    pull request changes ``a.py`` before the fix, but where it holds nothing else than tests and texts."""
    _accepted_in_round_2(led, finding)
    if rework == "the story says so":
        _commit(led.repo, STORY_REL, "# A story\n\nTest-rework: the tests of the menu go in one file\n")
    elif rework == "the pull request holds nothing else":
        fork = _head(led.repo)
        led.monkeypatch.setattr(vcs, "_merge_base", lambda ctx, head, branch: fork)
    elif rework == "git cannot say":
        led.monkeypatch.setattr(vcs, "_merge_base", lambda ctx, head, branch: "0" * 40)
    if tests:
        _commit(led.repo, "src/tests/test_new.py", _lines(tests))
    if code:
        _commit(led.repo, "b.py", _lines(code))
    _commit(led.repo, _DOC, _lines(300))
    assert led.next()["action"] == "review"
    out = led.start()
    assert (out["round"], out["mode"], out["reason"]) == (3, mode, reason)
    assert out["roster"] == ([] if mode == "check" else [_EDGE, _CORRECT])
    after = led.add(_obj([], [_check("F-001")]))
    assert after["next"]["action"] == "done"


def test_the_lines_that_a_fix_removes_count_too(led: Ledger) -> None:
    led.load(EMPTY_1)
    _commit(led.repo, "b.py", _lines(60))
    led.triaged(_obj([_finding(severity="should-fix")]))
    _commit(led.repo, "b.py", "".join(f"other {i}\n" for i in range(60)))
    assert led.start()["reason"] == "large fixes"


def test_a_late_round_has_reviewers_after_a_grave_fix_made_again(led: Ledger) -> None:
    """A reviewer reported in round 3 that it is missing, as an ordinary finding: its fix is still a serious one."""
    _accepted_in_round_2(led, _grave(note="A or B"))
    _commit(led.repo, "a.py", "half of it\n")
    assert led.start()["mode"] == "delta"
    assert led.add(_obj([_reopens(note="half of it is there")], _STILL))["next"]["action"] == "fix-then-review"
    _commit(led.repo, "a.py", "all of it\n")
    out = led.start()
    assert (out["round"], out["mode"]) == (4, "delta")


@pytest.mark.parametrize("n", [1, 2, 3, 4])
@pytest.mark.parametrize("change", ["merge", "text"])
def test_a_clean_loop_ends_over_a_merge_or_a_text(led: Ledger, n: int, change: str) -> None:
    _empty_rounds(led, n - 1)
    led.round(_obj())
    if change == "merge":
        _base_moves(led)
        _merge_the_base(led)
    else:
        _commit(led.repo, _DOC, "text\n")
    out = led.next()
    assert (out["action"], out["round"]) == ("done", n)
    assert led.start()["status"] == led.start("--fixed-no-commit")["status"] == "no-change"


def _o_conflict(led: Ledger) -> tuple[str, str]:
    _base_moves(led, "a.py", "of the base\n")
    _merge_the_base(led, solved="both of them\n")
    return "a.py", "+both of them"


def _o_base_side_dropped(led: Ledger) -> tuple[str, str]:
    _merge_the_base(led)
    _base_moves(led, "b.py", "of the base\n")
    _merge_the_base(led, "-s", "ours")
    return "b.py", "-of the base"


def _o_new_code(led: Ledger) -> tuple[str, str]:
    _base_moves(led)
    _merge_the_base(led)
    _commit(led.repo, "b.py", "new code\n")
    return "b.py", "+new code"


def _solved_with_ours(led: Ledger, path: str) -> tuple[str, str]:
    """The conflict on ``path`` solved by keeping the task's side, which is what git left: no line changed."""
    merge = ["git", "merge", "-q", "--no-ff", "-m", "merge the base", f"origin/{SAMPLE_BASE}"]
    assert subprocess.run(merge, cwd=led.repo, capture_output=True, check=False).returncode != 0
    _git(led.repo, "add", "--", path)
    _git(led.repo, "commit", "-q", "-m", "merge the base")
    return path, "remerge CONFLICT"


def _o_kept_file(led: Ledger) -> tuple[str, str]:
    _base_moves(led, "a.py", None)
    return _solved_with_ours(led, "a.py")


def _o_binary(led: Ledger) -> tuple[str, str]:
    _base_moves(led, "a.py", "of the base\0")
    return _solved_with_ours(led, "a.py")


@pytest.mark.parametrize(
    "change",
    [_o_conflict, _o_base_side_dropped, _o_new_code, _o_kept_file, _o_binary],
    ids=lambda change: change.__name__[3:],
)
def test_a_round_reads_the_task_s_own_changes(led: Ledger, change: Callable[[Ledger], tuple[str, str]]) -> None:
    """A conflict solved by hand, the base's side dropped, code beside a merge: that is read, and nothing of the base."""
    led.load(EMPTY_1)
    led.round(_obj())
    _base_moves(led, "brought.py", "brought by the base\n")
    path, line = change(led)
    assert led.next()["action"] == "review"
    out = led.start()
    assert (out["round"], out["mode"], out["roster"]) == (3, "delta", [_EDGE, _CORRECT])
    command = out["brief"].partition("Diff to review: `")[2].partition("`")[0]
    printed = subprocess.run(command, shell=True, cwd=led.repo, capture_output=True, text=True, check=True).stdout
    led.consolidate(0)
    assert _input(led, "diff.patch").read_text(encoding="utf-8") == printed
    assert f"a/{path}" in printed and line in printed
    assert "brought" not in printed
    assert "conflict markers" in out["brief"]


@pytest.mark.parametrize("name", ["é.py", 'a "quoted" name.py'])
def test_a_kept_file_is_known_whatever_its_name(led: Ledger, name: str) -> None:
    """A header of git escapes such a name."""
    led.load(EMPTY_1)
    _commit(led.repo, name, "of the task\n")
    led.round(_obj())
    _base_moves(led, name, "of the base\n")
    _merge_the_base(led, "-s", "ours")
    _commit(led.repo, name, "of the task, again\n")
    led.round(_obj())
    _base_moves(led, name, None)
    _solved_with_ours(led, name)
    ctx = store._Ctx(led.repo, ISSUE, PROTECTED)
    assert name in changes._since_last_round(ctx, led.data(), "HEAD").paths
    assert led.next()["action"] == "review"


def test_a_merge_is_not_the_fix(led: Ledger) -> None:
    """While a fix is waiting, what the base brings is not it; beside the fix, it opens no full round."""
    _accepted_in_round_2(led, _finding(severity="should-fix"))
    _base_moves(led)
    _merge_the_base(led)
    assert led.next()["action"] == "fix-then-review"
    assert led.start()["status"] == "no-change"
    assert led.fail("start-round", "--force-full")["fix"] == ["F-001"]
    _commit(led.repo, "b.py", "the fix\n")
    assert led.next()["action"] == "review"
    assert (led.start()["mode"], led.data()["rounds"][-1]["base_branch"]) == ("check", SAMPLE_BASE)
    led.consolidate(0)
    assert "elsewhere.py" not in _input(led, "diff.patch").read_text(encoding="utf-8")


def test_a_merge_beside_a_serious_fix_opens_a_delta_round(led: Ledger) -> None:
    led.load(BEFORE_3)
    _base_moves(led)
    _merge_the_base(led)
    _commit(led.repo, "b.py", "the fix\n")
    assert led.start()["mode"] == "delta"


@pytest.mark.parametrize(
    "change", [_o_conflict, _o_base_side_dropped, _o_kept_file, _o_binary], ids=lambda change: change.__name__[3:]
)
def test_a_conflict_solved_beside_a_small_fix_has_reviewers(
    led: Ledger, change: Callable[[Ledger], tuple[str, str]]
) -> None:
    """It is new code of the task, that nobody else reads."""
    _accepted_in_round_2(led, _finding(severity="should-fix"))
    _base_moves(led)
    change(led)
    _commit(led.repo, "c.py", "the fix\n")
    out = led.start()
    assert (out["round"], out["mode"], out["reason"]) == (3, "delta", "a conflict solved by hand")
    assert out["roster"] == [_EDGE, _CORRECT]


def test_a_conflict_solved_in_a_text_beside_a_small_fix_has_none(led: Ledger) -> None:
    _accepted_in_round_2(led, _finding(severity="should-fix"))
    _commit(led.repo, _DOC, "of the task\n")
    _base_moves(led, _DOC, "of the base\n")
    _solved_with_ours(led, _DOC)
    _commit(led.repo, "c.py", "the fix\n")
    out = led.start()
    assert (out["mode"], out["reason"]) == ("check", "ordinary fixes")


def _u_old_git(led: Ledger) -> None:
    _base_moves(led)
    _merge_the_base(led)
    real = vcs._git

    def refuse(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        if "--remerge-diff" in args:
            return subprocess.CompletedProcess(args, 128, "", "fatal: unrecognized argument: --remerge-diff")
        return real(root, *args)

    led.monkeypatch.setattr(vcs, "_git", refuse)


def _u_rebase(led: Ledger) -> None:
    _git(led.repo, "reset", "-q", "--hard", "HEAD~1")
    _git(led.repo, "commit", "-q", "--amend", "-m", "written again")
    _git(led.repo, "cherry-pick", "ORIG_HEAD")
    _commit(led.repo, "b.py", "new code\n")


def _u_another_branch(led: Ledger) -> None:
    _git(led.repo, "checkout", "-q", "-b", "side")
    _commit(led.repo, "b.py", "of another branch\n")
    _git(led.repo, "checkout", "-q", BRANCH)
    _git(led.repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")


def _u_no_base_recorded(led: Ledger) -> None:
    data = led.data()
    for rnd in data["rounds"]:
        del rnd["base_branch"]
    led.write(data)
    led.commit_ledger()
    _base_moves(led)
    _merge_the_base(led)


_UNREAD = [_u_old_git, _u_rebase, _u_another_branch, _u_no_base_recorded]


@pytest.mark.parametrize("change", _UNREAD, ids=lambda change: change.__name__[3:])
def test_own_changes_that_cannot_be_read_are_reviewed_in_full(led: Ledger, change: Callable[[Ledger], None]) -> None:
    led.load(EMPTY_1)
    led.round(_obj())
    change(led)
    assert led.next()["action"] == "review"
    out = led.start()
    assert (out["round"], out["mode"]) == (3, "full")
    assert out["reason"]


def test_a_ledger_without_its_base_reads_a_range_without_a_merge(led: Ledger) -> None:
    led.load(EMPTY_1)
    data = led.data()
    del data["rounds"][0]["base_branch"]
    led.write(data)
    led.commit_ledger()
    assert led.start()["mode"] == "delta"


def _left_unread(led: Ledger, stopped: bool = False) -> list[str]:
    """What the comment on the pull request says that no round read."""
    if stopped:
        led.ok("cap", "--decision", "finish")
    _pushes(led)
    led.ok("finish")
    for update in led.github.select("comment"):
        assert update[3:] == ["-X", "PATCH", "-F", "body=@-", "--silent"], update
    return [line for line in led.comments[-1]["body"].splitlines() if line.startswith("Not reviewed")]


def test_the_comment_says_what_no_round_read(led: Ledger) -> None:
    led.load(CLEAN_1)
    assert _left_unread(led) == []
    _commit(led.repo, _DOC, "text\n")
    assert _left_unread(led) == ["Not reviewed after round 1: texts."]
    _base_moves(led)
    _merge_the_base(led)
    assert _left_unread(led) == ["Not reviewed after round 1: the merge of the base, texts."]
    _commit(led.repo, "b.py", "new code\n")
    assert _left_unread(led, stopped=True) == [
        "Not reviewed after round 1: the merge of the base, texts, code of the task."
    ]
    assert len(led.comments) == 1


@pytest.mark.parametrize("change", _UNREAD, ids=lambda change: change.__name__[3:])
def test_the_comment_says_what_git_could_not_tell_apart(led: Ledger, change: Callable[[Ledger], None]) -> None:
    led.load(EMPTY_1)
    led.round(_obj())
    change(led)
    assert _left_unread(led, stopped=True) == ["Not reviewed after round 2: changes that git could not tell apart."]


def test_the_comment_names_the_code_that_a_factory_loop_ended_over(led: Ledger) -> None:
    """Its loop is short and ends by itself: nothing is merged unread without the user knowing."""
    _factory(led)
    led.round(_obj())
    _commit(led.repo, "b.py", "new code\n")
    assert led.next()["action"] == "done"
    assert _left_unread(led) == ["Not reviewed after round 1: code of the task."]


def test_the_comment_says_when_no_round_read_anything(led: Ledger) -> None:
    assert _left_unread(led, stopped=True) == ["Not reviewed: the whole pull request."]


def test_the_comment_of_a_factory_task_keeps_its_line(led: Ledger) -> None:
    led.load(F_SHOULD_FIX)
    _commit(led.repo, "a.py", "the fix\n")
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    assert _left_unread(led) == []
    assert "The last fixes, after round 1, were not reviewed" in led.comments[-1]["body"]


@pytest.mark.parametrize("change", [_o_conflict, _o_new_code], ids=lambda change: change.__name__[3:])
def test_the_comment_names_the_code_that_came_after_the_last_fixes(
    led: Ledger, change: Callable[[Ledger], tuple[str, str]]
) -> None:
    """Such as a conflict solved at the finish: the line on the last fixes does not speak of it."""
    led.load(F_SHOULD_FIX)
    _commit(led.repo, "a.py", "the fix\n")
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    led.commit_ledger()
    change(led)
    assert led.next()["action"] == "done"
    assert _left_unread(led) == ["Not reviewed after round 1: the merge of the base, code of the task."]


def test_the_verifier_does_not_get_the_pr_body(led: Ledger) -> None:
    """The body is no evidence: it is neither read nor written."""
    led.load(CLEAN_1)
    led.start("--force-full")
    led.consolidate(1)
    assert not _input(led, "pr_body.md").exists()
    assert all("body" not in cmd for cmd in led.github.calls)
