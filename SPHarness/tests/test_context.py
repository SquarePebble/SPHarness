"""Tests for ``SPHarness/scripts/context.py``: the JSON the agents read, and how it is gathered.

They prove every key of that JSON and what each becomes when ``gh`` cannot
answer, that the two ``gh`` calls overlap without sharing the caller's
stdin, and that no failure of one is lost behind the other's.

Everything patches **``utils.run`` and only ``utils.run``**: ``run_gh``
and ``run_git`` resolve ``run`` from ``utils.__dict__`` at call time, so
a single patch catches every subprocess. Patching ``utils.run_gh`` would
miss ``context._issue_title`` (it holds its own reference); patching
``context.run_gh`` would miss ``utils.open_pr``.

``context`` / ``utils`` are imported *inside* each test because
``SPHarness/tests/conftest.py``'s autouse ``_add_harness_scripts_to_syspath`` fixture
inserts ``SPHarness/scripts/`` at fixture time and purges those modules on
teardown.
"""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal, NamedTuple

import pytest

from SPHarness.tests._sample import SAMPLE_BASE

PR_URL = "https://github.com/acme/sample/pull/7"
PR_JSON = f'[{{"number": 7, "url": "{PR_URL}", "state": "OPEN"}}]'

GIT_BRANCH = ["git", "branch", "--show-current"]
GIT_ROOT = ["git", "rev-parse", "--show-toplevel"]
# The issue is read with ONE GraphQL call (title, labels, body and the
# native links); `gh issue view` is the fallback's.
GH_ISSUE = ["gh", "api", "graphql"]
GH_ISSUE_FALLBACK = ["gh", "issue", "view"]
GH_PR = ["gh", "pr", "list"]

GH_ISSUE_BOOM = "boom: gh api graphql"
GH_FALLBACK_BOOM = "boom: gh issue view"
GH_PR_BOOM = "boom: gh pr list"

RaiseTarget = Literal["issue", "pr", "fallback"]

REPO = "acme/sample"


class _Interrupt(BaseException):
    """A ``BaseException`` that is *not* an ``Exception``.

    Stands in for a ``KeyboardInterrupt``, without its side effects on the
    test runner.
    """


class _Call(NamedTuple):
    """One recorded ``utils.run`` invocation."""

    cmd: list[str]
    stdin: int | None


def _completed(cmd: list[str], stdout: str, returncode: int = 0) -> subprocess.CompletedProcess[str]:
    """Build a ``CompletedProcess`` the way ``utils.run`` would."""
    return subprocess.CompletedProcess(args=cmd, returncode=returncode, stdout=stdout, stderr="")


def _make_fake_run(
    *,
    branch: str,
    repo_root: Path,
    title: str = "Fake title",
    labels: Sequence[str] = (),
    body: str = "",
    parent: int | None = None,
    parent_labels: Sequence[str] = (),
    documents_pr: str = "[]",
    blockers: Sequence[tuple[int, str] | tuple[int, str, str]] = (),
    graphql_answer: str | None = None,
    gh_rc: dict[str, int] | None = None,
    barrier: threading.Barrier | None = None,
    raise_on: Sequence[RaiseTarget] = (),
    git_root_fails: bool = False,
) -> tuple[Callable[..., subprocess.CompletedProcess[str]], list[_Call]]:
    """Return ``(fake_run, recorder)`` matching ``utils.run``'s signature.

    Dispatch is on ``cmd[:3]``: the first three tokens discriminate the
    git commands, the GraphQL issue read (``GH_ISSUE``), the PR lookup and
    the fallback's ``gh issue view --json title,labels,body``. The GraphQL
    read answers with ``title``, ``labels``, ``body``, ``parent`` and
    ``blockers`` (``(number, state)``, then the repository of one of another), or with ``graphql_answer``
    verbatim. ``gh_rc`` maps ``"issue"`` (the GraphQL read),
    ``"fallback"``, ``"pr"`` and ``"documents"`` (the lookup of an epic's
    documents, answered by ``documents_pr``) to a return code
    (non-zero only ever for ``gh`` — the fake ignores ``check``, so a
    non-zero ``git`` response would silently return fake stdout instead of
    raising). ``barrier`` gates **only** ``gh`` commands: the pool block
    issues ``git`` concurrently too, so an ungated barrier would be
    satisfied by git+gh and stop discriminating serial from parallel.

    ``raise_on`` is a *sequence* of targets rather than a single value:
    both targets are honoured — a silent no-op for ``"pr"`` is what
    blocked the "both raise" case — and a sequence is what lets one
    case raise from both. Unsupported values assert rather than no-op.
    ``git_root_fails`` makes ``git rev-parse
    --show-toplevel`` raise ``CalledProcessError`` the way
    ``check=True`` would, which is how the local git work is failed
    while both ``gh`` futures are in flight.

    The recorder is written from both pool workers and the main thread, so
    it is guarded by an internal lock; all assertions on it must be
    order-independent.
    """
    assert not isinstance(raise_on, str), "raise_on takes a sequence, e.g. ('issue',)"
    unsupported = set(raise_on) - {"issue", "pr", "fallback"}
    assert not unsupported, f"unsupported raise_on target(s): {sorted(unsupported)}"
    codes = gh_rc or {}
    recorder: list[_Call] = []
    lock = threading.Lock()

    def fake_run(
        cmd: list[str],
        *,
        check: bool = True,
        capture: bool = True,
        cwd: str | None = None,
        stdin: int | None = None,
    ) -> subprocess.CompletedProcess[str]:
        with lock:
            recorder.append(_Call(list(cmd), stdin))
        head = cmd[:3]
        if head == GIT_BRANCH:
            return _completed(cmd, f"{branch}\n" if branch else "")
        if head == GIT_ROOT:
            if git_root_fails:
                raise subprocess.CalledProcessError(128, cmd)
            return _completed(cmd, f"{repo_root}\n")
        if barrier is not None and cmd[0] == "gh":
            barrier.wait()
        if head == GH_ISSUE:
            if "issue" in raise_on:
                raise RuntimeError(GH_ISSUE_BOOM)
            # One GraphQL call returns the issue with its links.
            node = {
                "number": int(next(a for a in cmd if a.startswith("number=")).removeprefix("number=")),
                "title": title,
                "body": body,
                "repository": {"nameWithOwner": REPO},
                "labels": {"nodes": [{"name": name} for name in labels]},
                "parent": None
                if parent is None
                else {
                    "number": parent,
                    "state": "OPEN",
                    "labels": {"nodes": [{"name": name} for name in parent_labels]},
                    "repository": {"nameWithOwner": REPO},
                },
                "blockedBy": {
                    "nodes": [
                        {
                            "number": b[0],
                            "title": f"Blocker {b[0]}",
                            "state": b[1],
                            "stateReason": None,
                            "closedAt": None,
                            "repository": {"nameWithOwner": b[2] if len(b) == 3 else REPO},
                        }
                        for b in blockers
                    ]
                },
            }
            answer = graphql_answer
            if answer is None:
                answer = json.dumps({"data": {"repository": {"issue": node}}})
            return _completed(cmd, f"{answer}\n", returncode=codes.get("issue", 0))
        if head == GH_ISSUE_FALLBACK:
            assert _json_field(cmd) == "title,labels,body", cmd
            if "fallback" in raise_on:
                raise RuntimeError(GH_FALLBACK_BOOM)
            issue_json = json.dumps(
                {
                    "title": title,
                    "labels": [{"name": name} for name in labels],
                    "body": body,
                }
            )
            return _completed(cmd, f"{issue_json}\n", returncode=codes.get("fallback", 0))
        if head == GH_PR and cmd[cmd.index("--head") + 1].endswith("-docs"):
            return _completed(cmd, documents_pr, returncode=codes.get("documents", 0))
        if head == GH_PR:
            if "pr" in raise_on:
                raise RuntimeError(GH_PR_BOOM)
            return _completed(cmd, PR_JSON, returncode=codes.get("pr", 0))
        raise AssertionError(f"unexpected command: {cmd}")

    return fake_run, recorder


def _json_field(cmd: list[str]) -> str:
    return cmd[cmd.index("--json") + 1] if "--json" in cmd else ""


def _select(recorder: list[_Call], prefix: list[str]) -> list[_Call]:
    """Return every recorded call whose first three tokens match ``prefix``."""
    return [call for call in recorder if call.cmd[:3] == prefix]


def _select_fallback(recorder: list[_Call]) -> list[_Call]:
    """The fallback's ``gh issue view <N> --json title,labels,body`` calls."""
    return [c for c in _select(recorder, GH_ISSUE_FALLBACK) if _json_field(c.cmd) == "title,labels,body"]


def _notes(exc: BaseException) -> list[str]:
    """Return an exception's ``__notes__`` (absent until one is added)."""
    return list(getattr(exc, "__notes__", []))


def _run_main(monkeypatch: pytest.MonkeyPatch, argv: list[str]) -> None:
    """Drive ``context.main()`` under ``argv``; the caller reads stdout via capsys.

    ``sys.argv`` must be set explicitly — otherwise ``parse_args()``
    consumes pytest's own argv and exits 2. ``main()`` always ends in
    ``sys.exit(0)`` on success, so the caller asserts on the exit code.
    """
    import context  # type: ignore[import-not-found]

    monkeypatch.setattr("sys.argv", ["context.py", *argv])
    with pytest.raises(SystemExit) as exc:
        context.main()
    assert exc.value.code == 0


# ---------------------------------------------------------------------------
# Stdout is byte-identical
# ---------------------------------------------------------------------------


def test_stdout_is_byte_identical(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """stdout equals ``json.dumps(expected, indent=2) + "\\n"``, key order included."""
    import utils  # type: ignore[import-not-found]

    story = tmp_path / "docs" / "stories" / "SMP-42.story.md"
    story.parent.mkdir(parents=True)
    story.write_text("# story\n")

    fake_run, _recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path)
    monkeypatch.setattr(utils, "run", fake_run)

    _run_main(monkeypatch, [])

    expected = {
        "branch": "SMP_42",
        "issue": 42,
        "title": "Fake title",
        "story_file": str(story),
        "story_exists": True,
        "pr_number": 7,
        "pr_url": PR_URL,
        "worktree": str(tmp_path),
        "labels": [],
        "kind": "",
        "target": "",
        "lane": "",
        "parent": None,
        "parent_story": "",
        "open_blockers": [],
        "links_state": "github",
        "epic": None,
        "pr_lookup": "github",
    }
    assert capsys.readouterr().out == json.dumps(expected, indent=2) + "\n"


def test_stdout_is_byte_identical_labelled_task(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The labelled-task twin of the byte pin.

    Pins the appended-key emission contract — ``labels``, ``kind``,
    ``target``, ``lane``, then the native links, in that order after the
    pre-existing keys — with both axes populated. A ``scale:*`` label is
    listed in ``labels`` and read for nothing; the body's ``Refs`` line
    sets nothing.
    """
    import utils  # type: ignore[import-not-found]

    fake_run, _recorder = _make_fake_run(
        branch="SMP_42",
        repo_root=tmp_path,
        labels=["enhancement", "kind:feature", "target:factory", "scale:task"],
        body="intro\n\nRefs #321\n",
    )
    monkeypatch.setattr(utils, "run", fake_run)

    _run_main(monkeypatch, [])

    expected = {
        "branch": "SMP_42",
        "issue": 42,
        "title": "Fake title",
        "story_file": "",
        "story_exists": False,
        "pr_number": 7,
        "pr_url": PR_URL,
        "worktree": str(tmp_path),
        "labels": ["enhancement", "kind:feature", "target:factory", "scale:task"],
        "kind": "feature",
        "target": "factory",
        "lane": "feature-factory",
        "parent": None,
        "parent_story": "",
        "open_blockers": [],
        "links_state": "github",
        "epic": None,
        "pr_lookup": "github",
    }
    assert capsys.readouterr().out == json.dumps(expected, indent=2) + "\n"


# ---------------------------------------------------------------------------
# The two gh calls overlap
# ---------------------------------------------------------------------------


def test_gh_calls_run_concurrently(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Both ``gh`` calls must be in flight at once.

    Timing-bounded, not deterministic: against serial code the first
    ``gh`` call's ``barrier.wait()`` raises ``BrokenBarrierError`` after
    the 5s timeout (uncaught by ``_issue_title`` or ``build_context``), so
    a RED run costs >=5s wall — that is the timeout, not a hang.

    *If the two calls are ever merged into one request, delete this test —
    do not "fix" it.*
    """
    import utils  # type: ignore[import-not-found]

    barrier = threading.Barrier(2, timeout=5)
    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path, barrier=barrier)
    monkeypatch.setattr(utils, "run", fake_run)

    _run_main(monkeypatch, [])

    assert not barrier.broken
    assert len(_select(recorder, GH_ISSUE)) == 1
    assert len(_select(recorder, GH_PR)) == 1
    # On the normal path the fallback is never called.
    assert _select(recorder, GH_ISSUE_FALLBACK) == []


def test_parallel_gh_calls_get_devnull_stdin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Concurrent ``gh`` children must not share the caller's stdin.

    Serialized, at most one ``gh`` could ever prompt for auth; overlapped,
    two children inheriting the same TTY can prompt at once and garble
    input. Both submissions pass ``subprocess.DEVNULL`` — scoped to this
    call site, so ``utils.run``'s default (inherit) is unchanged for every
    other caller.
    """
    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path)
    monkeypatch.setattr(utils, "run", fake_run)

    _run_main(monkeypatch, [])

    gh_calls = _select(recorder, GH_ISSUE) + _select(recorder, GH_PR)
    assert len(gh_calls) == 2
    assert [call.stdin for call in gh_calls] == [subprocess.DEVNULL] * 2
    # The local git work is not concurrent with itself; leave it alone.
    assert all(call.stdin is None for call in _select(recorder, GIT_BRANCH))


# ---------------------------------------------------------------------------
# Guard combinations
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "branch", "want_issue", "want_issue_cmd", "want_pr_head", "want_branch_calls"),
    [
        pytest.param([], "SMP_42", 42, "42", "SMP_42", 1, id="issue-and-branch"),
        pytest.param([], "trunk", None, None, "trunk", 1, id="branch-only"),
        pytest.param([], "", None, None, None, 2, id="detached-head"),
        pytest.param([], "SMP_0", 0, None, "SMP_0", 1, id="issue-zero-branch"),
    ],
)
def test_guard_combinations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    branch: str,
    want_issue: int | None,
    want_issue_cmd: str | None,
    want_pr_head: str | None,
    want_branch_calls: int,
) -> None:
    """Each guard combination issues exactly the ``gh`` calls it should.

    The detached-HEAD row records **two** ``git branch --show-current``:
    ``get_issue_from_branch("")`` re-invokes ``get_current_branch()``.

    The last row pins the ``issue == 0`` semantics: ``SMP_0`` reports
    ``"issue": 0`` faithfully but is **not** a usable issue number, so no
    ``gh issue view`` and no story lookup happen.
    """
    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch=branch, repo_root=tmp_path)
    monkeypatch.setattr(utils, "run", fake_run)

    _run_main(monkeypatch, argv)
    ctx = json.loads(capsys.readouterr().out)

    assert ctx["issue"] == want_issue

    issue_calls = _select(recorder, GH_ISSUE)
    if want_issue_cmd is None:
        assert issue_calls == []
        assert ctx["title"] == ""
        # With no issue, nothing is blocked and nothing is unknown.
        assert ctx["open_blockers"] == []
        assert ctx["links_state"] == ""
        assert ctx["parent"] is None
    else:
        assert len(issue_calls) == 1
        assert f"number={want_issue_cmd}" in issue_calls[0].cmd
        assert ctx["title"] == "Fake title"

    pr_calls = _select(recorder, GH_PR)
    if want_pr_head is None:
        assert pr_calls == []
        assert ctx["pr_number"] is None
        assert ctx["pr_lookup"] == ""
        assert ctx["pr_url"] == ""
    else:
        assert len(pr_calls) == 1
        pr_cmd = pr_calls[0].cmd
        assert pr_cmd[pr_cmd.index("--head") + 1] == want_pr_head
        assert ctx["pr_number"] == 7

    assert len(_select(recorder, GIT_BRANCH)) == want_branch_calls


# ---------------------------------------------------------------------------
# Failure paths
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("gh_rc", "raise_on"),
    [
        # A failing GraphQL read falls back to `gh issue view`, so
        # "the title degrades" now needs both calls to fail.
        pytest.param({"issue": 1, "fallback": 1}, (), id="title-fails"),
        pytest.param({"pr": 1}, (), id="pr-fails"),
        pytest.param(None, ("issue",), id="title-raises"),
        pytest.param({"issue": 1}, ("fallback",), id="fallback-raises"),
    ],
)
def test_gh_failure_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    gh_rc: dict[str, int] | None,
    raise_on: Sequence[RaiseTarget],
) -> None:
    """A failing ``gh`` degrades its own field; a raising one still issues both calls.

    ``run_gh`` passes ``check=False`` and ``_issue_title`` only inspects
    ``returncode``, so a non-zero exit never raises — exit stays 0 and the
    affected field degrades. The raising case is the only construction
    that pins behavioural delta 1 (both calls always execute): the
    ``returncode=1`` cases cannot, because serial code records both
    commands too.
    """
    import context  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path, gh_rc=gh_rc, raise_on=raise_on)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["context.py"])

    if raise_on:
        boom = GH_FALLBACK_BOOM if "fallback" in raise_on else GH_ISSUE_BOOM
        with pytest.raises(RuntimeError, match=boom):
            context.main()
        assert len(_select(recorder, GH_PR)) == 1
        return

    _run_main(monkeypatch, [])
    ctx = json.loads(capsys.readouterr().out)

    codes = gh_rc or {}
    assert ctx["title"] == ("" if codes.get("issue") else "Fake title")
    if codes.get("issue"):
        # Both reads failed — the links are unknown, never "not blocked".
        assert ctx["open_blockers"] is None
        assert ctx["parent"] is None
        assert ctx["parent_story"] == ""
        assert ctx["links_state"] == "unknown"
    # A lookup that failed is never read as "no pull request".
    assert ctx["pr_lookup"] == ("unknown" if codes.get("pr") else "github")
    if codes.get("pr"):
        assert ctx["pr_number"] is None
        assert ctx["pr_url"] == ""
    else:
        assert ctx["pr_number"] == 7
        assert ctx["pr_url"] == PR_URL


def test_both_gh_calls_raising_surfaces_both(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """When both ``gh`` calls raise, neither exception is silently discarded.

    ``concurrent.futures`` never logs an unretrieved future exception, so
    without draining both futures the PR failure would vanish without a
    trace. The title error propagates (deterministic ordering) carrying
    the sibling failure as a note.
    """
    import context  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path, raise_on=("issue", "pr"))
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["context.py"])

    with pytest.raises(RuntimeError, match=GH_ISSUE_BOOM) as exc:
        context.main()

    assert len(_select(recorder, GH_ISSUE)) == 1
    assert len(_select(recorder, GH_PR)) == 1
    assert any(GH_PR_BOOM in note for note in _notes(exc.value))


def test_local_git_failure_surfaces_sibling_gh_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A failing local git lookup propagates without swallowing the ``gh`` error.

    Reproduces the real shape: ``git branch --show-current`` succeeds while
    ``git rev-parse --show-toplevel`` fails (rc=128 from inside a ``.git/``
    directory, or the ``git worktree remove`` window), so ``get_repo_root()``
    raises inside the pool block *after* both futures were submitted. The
    git error is what surfaces; the concurrent ``gh`` failure rides along
    as a note instead of disappearing.
    """
    import context  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path, raise_on=("pr",), git_root_fails=True)
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["context.py"])

    with pytest.raises(subprocess.CalledProcessError) as exc:
        context.main()

    assert exc.value.returncode == 128
    assert any(GH_PR_BOOM in note for note in _notes(exc.value))
    # Both futures were in flight when the local work blew up.
    assert len(_select(recorder, GH_ISSUE)) == 1
    assert len(_select(recorder, GH_PR)) == 1


def test_pr_only_failure_propagates_without_a_note(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A PR-only hard failure raises — the other half of the ordering.

    No case reached the ``raise pr_exc`` leg: the parametrized rows never
    raise from the PR side alone, the one ``raise_on=("pr",)`` case also
    fails the local git work, and the both-raise case surfaces the title
    error first. Deleting that leg would silently swallow a PR-side
    exception and print a context with ``pr_number: null`` at exit 0 — on a
    normal, non-interrupt path. `--cov` never measures `SPHarness/scripts`, so the
    gate cannot catch it; only this case can.
    """
    import context  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path, raise_on=("pr",))
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.setattr("sys.argv", ["context.py"])

    with pytest.raises(RuntimeError, match=GH_PR_BOOM) as exc:
        context.main()

    # The title call succeeded, so there is no sibling failure to note.
    assert _notes(exc.value) == []
    assert len(_select(recorder, GH_ISSUE)) == 1


@pytest.mark.parametrize("worker_failed", [False, True], ids=["worker-ok", "worker-failed"])
def test_caller_side_interrupt_is_not_settled_as_a_worker_outcome(worker_failed: bool) -> None:
    """An interrupt hitting *our* ``result()`` wait is not the worker's outcome.

    ``except BaseException`` alone cannot tell "the worker failed" from "the
    wait we are sitting in was interrupted". Conflating them swallowed the
    interrupt, discarded the worker's real failure, and mislabelled the
    interrupt as ``concurrent gh call also failed: ...``. ``_settle`` must
    re-raise instead of settling, which also makes the bogus note
    unreachable — ``_note_sibling`` is only ever called on a *settled*
    outcome.

    This drives ``_settle`` directly rather than ``main()``, against the
    module's convention, on purpose: the end-to-end alternative is patching
    ``Future.result`` process-wide, which reaches far beyond the code under
    test — the unsoundness that once let tests pass against
    broken code. A ``Future`` subclass touches nothing global.
    """
    import context  # type: ignore[import-not-found]

    class _InterruptedWait(context.Future):  # type: ignore[misc, name-defined]
        """A future whose ``result()`` wait is interrupted at the caller."""

        def result(self, timeout: float | None = None) -> object:
            raise _Interrupt("interrupted while waiting")

    future = _InterruptedWait()
    worker_error = RuntimeError("worker's real failure")
    if worker_failed:
        future.set_exception(worker_error)
    else:
        future.set_result("worker value")

    # The interrupt propagates rather than being recorded as an outcome.
    with pytest.raises(_Interrupt, match="interrupted while waiting"):
        context._settle(future, "default")

    # And the worker's own exception was never substituted for it.
    assert future.exception(timeout=0) is (worker_error if worker_failed else None)


# ---------------------------------------------------------------------------
# The native links, and what is left when they cannot be read
# ---------------------------------------------------------------------------

LINK_KEYS = ["parent", "parent_story", "open_blockers", "links_state", "epic"]
LAST_KEY = "pr_lookup"


def _context(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **fake_kwargs: object) -> tuple[dict, list[_Call]]:
    import context  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(branch="SMP_42", repo_root=tmp_path, **fake_kwargs)  # type: ignore[arg-type]
    monkeypatch.setattr(utils, "run", fake_run)
    return context.build_context(SAMPLE_BASE), recorder


def test_native_links_are_emitted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    stories = tmp_path / "docs" / "stories"
    stories.mkdir(parents=True)
    (stories / "SMP-467.story.md").write_text("# parent\n")

    ctx, recorder = _context(monkeypatch, tmp_path, parent=467, blockers=[(471, "OPEN")], body="brief")

    keys = list(ctx)
    assert keys[keys.index("lane") + 1 :] == [*LINK_KEYS, LAST_KEY]
    assert ctx["parent"] == 467
    assert ctx["parent_story"] == str(stories / "SMP-467.story.md")
    assert ctx["open_blockers"] == [471]
    assert ctx["links_state"] == "github"
    assert len(_select(recorder, GH_ISSUE)) == 1
    # context.py never writes.
    assert [c for c in recorder if c.cmd[:2] == ["gh", "api"] and c.cmd[2] != "graphql"] == []


def test_parent_without_story_gives_empty_parent_story(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    ctx, _recorder = _context(monkeypatch, tmp_path, parent=467)

    assert ctx["parent"] == 467
    assert ctx["parent_story"] == ""
    assert ctx["open_blockers"] == []
    # A parent that is a task is no epic.
    assert ctx["epic"] is None


DOCUMENTS_PR = "https://github.com/acme/sample/pull/9"
LEDGER_FILE = "docs/epics/SMP-467/ledger.json"


def _documents_pr(*paths: str) -> str:
    """What GitHub answers on an open pull request of the documents that changes ``paths``."""
    return json.dumps([{"url": DOCUMENTS_PR, "headRefOid": "a" * 40, "files": [{"path": path} for path in paths]}])


def test_the_parent_is_an_epic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The epic, its documents and the ref to read them on: the remote's base, never the worktree's copy."""
    ctx, recorder = _context(monkeypatch, tmp_path, parent=467, parent_labels=["scale:epic", "kind:feature"])

    assert ctx["epic"] == {
        "issue": 467,
        "documents": "docs/epics/SMP-467",
        "ref": f"origin/{SAMPLE_BASE}",
        "waiting": None,
    }
    assert (ctx["parent"], ctx["parent_story"]) == (467, "")
    heads = [call.cmd[call.cmd.index("--head") + 1] for call in _select(recorder, GH_PR)]
    assert sorted(heads) == ["SMP-467-docs", "SMP_42"]


@pytest.mark.parametrize(
    ("answer", "code", "waiting"),
    [
        pytest.param(
            _documents_pr(LEDGER_FILE), 0, {"url": DOCUMENTS_PR, "head": "a" * 40, "ledger_only": True}, id="ledger"
        ),
        pytest.param(
            _documents_pr("docs/epics/SMP-467/README.md", LEDGER_FILE),
            0,
            {"url": DOCUMENTS_PR, "head": "a" * 40, "ledger_only": False},
            id="another-document-too",
        ),
        pytest.param("[]", 0, None, id="none"),
        pytest.param("", 1, "unknown", id="gh-fails"),
        pytest.param("not json", 0, "unknown", id="unreadable"),
        # Anyone may open one from a fork, on a branch of the same name: it is no document of the epic.
        pytest.param(json.dumps([{"number": 9, "url": DOCUMENTS_PR, "isCrossRepository": True}]), 0, None, id="fork"),
    ],
)
def test_a_waiting_document_is_said(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, answer: str, code: int, waiting: dict[str, Any] | str | None
) -> None:
    ctx, _recorder = _context(
        monkeypatch,
        tmp_path,
        parent=467,
        parent_labels=["scale:epic"],
        documents_pr=answer,
        gh_rc={"documents": code},
    )
    assert ctx["epic"]["waiting"] == waiting


def test_open_blockers_are_sorted_and_closed_ones_dropped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    ctx, _recorder = _context(monkeypatch, tmp_path, blockers=[(9, "OPEN"), (5, "CLOSED"), (3, "OPEN")])

    assert ctx["open_blockers"] == [3, 9]
    assert ctx["links_state"] == "github"


def test_an_open_blocker_of_another_repository_is_listed_with_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ctx, _recorder = _context(
        monkeypatch, tmp_path, blockers=[(901, "OPEN", "acme/library"), (900, "CLOSED", "acme/library"), (3, "OPEN")]
    )
    assert ctx["open_blockers"] == [3, "acme/library#901"]


def test_issue_without_links(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    ctx, _recorder = _context(monkeypatch, tmp_path)

    assert [ctx[key] for key in LINK_KEYS] == [None, "", [], "github", None]


def test_unreadable_links_fall_back_to_issue_view(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One recent GitHub field changing must not empty every session's lane:
    the title and the labels still come, and the links are unknown — the
    issues that the body names are not followed."""
    import utils  # type: ignore[import-not-found]

    fake_run, recorder = _make_fake_run(
        branch="SMP_42",
        repo_root=tmp_path,
        title="Real title",
        body="Real body\n\n- Born from: #467\n- Blocked by: #471",
        labels=["kind:feature", "target:factory"],
        gh_rc={"issue": 1},
    )
    monkeypatch.setattr(utils, "run", fake_run)

    _run_main(monkeypatch, [])
    ctx = json.loads(capsys.readouterr().out)

    assert ctx["title"] == "Real title"
    assert ctx["labels"] == ["kind:feature", "target:factory"]
    assert ctx["lane"] == "feature-factory"
    assert len(_select_fallback(recorder)) == 1
    assert [c.stdin for c in _select_fallback(recorder)] == [subprocess.DEVNULL]
    assert [ctx[key] for key in LINK_KEYS] == [None, "", None, "unknown", None]


def test_a_link_github_does_not_show_makes_the_links_unknown(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A blocker answered as null is a doubt: never reported as "not blocked"."""
    repo = {"nameWithOwner": REPO}
    node = {
        "number": 42,
        "title": "Fake title",
        "body": "",
        "repository": repo,
        "labels": {"nodes": []},
        "parent": None,
        "blockedBy": {"nodes": [None]},
    }
    answer = json.dumps(
        {
            "data": {"repository": {"issue": node}},
            "errors": [{"type": "INTERNAL", "path": ["repository", "issue", "blockedBy", "nodes", 0], "message": "x"}],
        }
    )

    ctx, _recorder = _context(monkeypatch, tmp_path, graphql_answer=answer)

    assert ctx["open_blockers"] is None
    assert ctx["links_state"] == "unknown"
    assert ctx["title"] == "Fake title"


# ---------------------------------------------------------------------------
# Another prefix finds its story
# ---------------------------------------------------------------------------


@pytest.mark.real_task_names
def test_another_prefix_finds_its_story(
    monkeypatch: pytest.MonkeyPatch, git_main: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import utils  # type: ignore[import-not-found]
    from SPHarness.tests.conftest import write_settings
    from SPHarness.tests.test_task_names import leaked_prefixes

    write_settings(git_main, {"project_prefix": "ZZ"})
    story = git_main / "docs" / "stories" / "ZZ-7.story.md"
    story.parent.mkdir(parents=True)
    story.write_text("story\n", encoding="utf-8")
    fake_run, _recorder = _make_fake_run(branch="ZZ_7", repo_root=git_main, title="T")
    monkeypatch.setattr(utils, "run", fake_run)
    monkeypatch.chdir(git_main)
    _run_main(monkeypatch, [])
    raw = capsys.readouterr().out
    out = json.loads(raw)
    assert out["issue"] == 7
    assert out["story_file"].endswith("docs/stories/ZZ-7.story.md")
    assert leaked_prefixes(raw) == []
