"""Tests for ``SPHarness/scripts/review_ledger.py``.

The ledger is the review loop's durable record of findings, decisions
and state history, and the place every loop rule lives. These tests
prove what the agents rely on: each command's arguments, output, files
and refusals; the rules the loop applies (the transitions of a finding,
the triage buckets, the actions of ``next-round``, the round modes); and
the failures that once happened.

Every test drives ``main()`` in-process against a real git repository,
the env-isolation pattern of ``SPHarness/tests/_gitrepo.py``. Nothing
reaches the network: the ``led`` fixture stands in for the sync with
origin and the issue's labels, and hands ``gh`` to the fake GitHub
(``SPHarness/tests/_fake_github.py``); the tests of the sync itself use
a bare repository as origin.

The repository is built once per run (the template: the task branch, the
sample identity, one commit) and copied for each test. The starting
states that several tests share — rounds already played, a loop at its
cap, a candidate follow-up — are built once per run too, by the script's
own commands in a copy of the template, inside the first test that needs
each (so under that test's patches), then copied for each test. The
pytest-xdist workers share them: a file lock lets one worker build a
state while the others wait, and a state is renamed into place only once
complete. A state holds only what is on disk; the fake GitHub's memory
(the comments, the issues) is not part of it.
"""

from __future__ import annotations

import importlib
import io
import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._paths import HARNESS_TESTS
from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_IDENTITY, SAMPLE_NAMES, _built, run_directory

ISSUE = 7
BRANCH = SAMPLE_NAMES.branch(ISSUE)
LEDGER_REL = SAMPLE_NAMES.ledger_path(ISSUE)
AXES = {"kind": "feature", "target": "product", "lane": "feature-product"}
# What ``Ledger`` stands in for; a state's build puts the test's own stand-ins back when it is done.
_STAND_INS = ("_sync", "_task_axes", "_merge_base", "_gh", "_push")


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _commit(repo: Path, path: str, text: str) -> str:
    """Write ``path`` (relative to ``repo``), commit it, return the new HEAD sha."""
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _git(repo, "add", "--", path)
    _git(repo, "commit", "-q", "-m", f"edit {path}")
    return _head(repo)


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD")


def _place(state: Path, dst: Path) -> None:
    """Copy a built state under ``dst``: its repository, its origin and its fork when it has them.

    A copy keeps the commits' SHAs; its ``origin`` is the copied one, so a test never writes into a shared state.
    """
    shutil.copytree(state / "repo", dst / "repo", symlinks=True)
    if (state / "origin.git").is_dir():
        shutil.copytree(state / "origin.git", dst / "origin.git", symlinks=True)
        _git(dst / "repo", "remote", "set-url", "origin", str(dst / "origin.git"))
    if (state / "fork").is_file():
        shutil.copy2(state / "fork", dst / "fork")


def _build_template(work: Path) -> None:
    """``git init`` on the task branch, the sample identity, one commit of ``a.py``."""
    repo = work / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "--template=", "-b", BRANCH)
    _git(repo, "config", "user.name", SAMPLE_IDENTITY[0])
    _git(repo, "config", "user.email", SAMPLE_IDENTITY[1])
    _commit(repo, "a.py", "one\n")


@pytest.fixture
def _states(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Where the template and the shared states live: one directory for the run, shared by the xdist workers."""
    return run_directory(tmp_path_factory) / "review-ledger"


@pytest.fixture
def _repo(tmp_path: Path, _states: Path) -> Path:
    """A copy of the template."""
    _place(_built(_states / "template", _build_template), tmp_path)
    return (tmp_path / "repo").resolve()


@pytest.fixture
def mod() -> ModuleType:
    return importlib.import_module("review_ledger")


def _finding(
    key: str = "C-1",
    *,
    source: str = "sph-review-edge-case-hunter",
    severity: str = "must-fix",
    where: str = "a.py:1",
    title: str = "a title",
    verdict: str | None = "CONFIRMED",
    evidence: str | None = "a.py:1",
    reproduces_when: str | None = "an input",
    graded: str | None = None,
    kind: str = "NEW",
    ref: str | None = None,
    note: str | None = None,
    needs_user: bool | None = None,
    settled: bool | None = None,
) -> dict[str, Any]:
    """A verified-mode finding; ``graded`` (the verifier's final severity) defaults to the reported one."""
    out: dict[str, Any] = {
        "key": key,
        "source": source,
        "severity": severity,
        "where": where,
        "title": title,
        "verdict": verdict,
        "evidence": evidence,
        "reproduces_when": reproduces_when,
        "graded": graded or severity,
        "relation": {"kind": kind, "ref": ref},
        "note": note,
    }
    if needs_user is not None:
        out["needs_user"] = needs_user
    if settled is not None:
        out["settled"] = settled
    return out


def _asked(key: str = "C-1", **fields: Any) -> dict[str, Any]:
    """A finding that waits for the user: ``add`` leaves it open, and so its round too."""
    return _finding(key, needs_user=True, **fields)


def _check(ref: str, status: str = "RESOLVED", evidence: str = "a.py:2") -> dict[str, Any]:
    return {"ref": ref, "status": status, "evidence": evidence}


def _obj(
    findings: list[dict[str, Any]] | None = None, checks: list[dict[str, Any]] | None = None, mode: str = "verified"
) -> dict[str, Any]:
    return {"mode": mode, "checks": checks or [], "findings": findings or []}


def _merged(count: int) -> list[dict[str, str]]:
    """``count`` reviewer findings as the agent pipes them to ``consolidate``, keyed ``C-<n>`` by the script."""
    one = {
        "source": "sph-review-edge-case-hunter",
        "severity": "must-fix",
        "where": "a.py:1",
        "title": "t",
        "body": "b",
    }
    return [dict(one) for _ in range(count)]


def _count_of(stdin: Any) -> int:
    """How many consolidated findings an ``add`` object stands for: its distinct keys."""
    findings = stdin.get("findings") if isinstance(stdin, dict) else None
    if not isinstance(findings, list):
        return 0
    return len({f["key"] for f in findings if isinstance(f, dict) and isinstance(f.get("key"), str)})


def _merged_for(stdin: Any) -> list[dict[str, str]]:
    """The reviewer findings an ``add`` object answers: as many, each with the author, the severity, the place and the
    title that its key carries there."""
    merged = _merged(_count_of(stdin))
    findings = stdin.get("findings") if isinstance(stdin, dict) else None
    by_key = {f["key"]: f for f in findings or [] if isinstance(f, dict) and isinstance(f.get("key"), str)}
    for i, item in enumerate(merged):
        answered = by_key.get(f"C-{i + 1}", {})
        for field in item:
            value = answered.get(field)
            if isinstance(value, str) and value.strip():
                item[field] = value
    return merged


@dataclass(frozen=True)
class State:
    """A starting state that several tests share: ``steps`` played once per run on a copy of ``parent`` (of the
    template when there is none), through the script's commands; each test gets a copy (``Ledger.load``)."""

    name: str
    steps: Callable[[Ledger], None]
    parent: State | None = None


class Ledger:
    """In-process driver for ``review_ledger.main`` against one repo."""

    def __init__(
        self,
        mod: ModuleType,
        repo: Path,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
        states: Path | None = None,
        real: dict[str, Any] | None = None,
    ) -> None:
        self.mod = mod
        self.repo = repo
        self.capsys = capsys
        self.monkeypatch = monkeypatch
        self.states = states
        self.path = repo / LEDGER_REL
        self.consolidates = True
        self.recorded: dict[str, Any] = {}  # what the last ``add`` answered
        # What the review asks GitHub: never the pull request's body, nor its diff, which GitHub refuses when it is large.
        only = {"pr view:baseRefName", "pr view:comments", "pr comment", "comment"}
        self.github = FakeGitHub(branch=BRANCH, next_number=101, only=only)
        self.github.add_pr(BRANCH, 9)
        self.fork = ""  # the commit where the branch left the PR's base (``based`` sets it)
        # No network in these tests: the branch is "in sync" and left its base at the template's commit, the lane is
        # feature × product.
        self.real = real or {name: getattr(mod, name) for name in ("_sync", "_task_axes", "_merge_base")}
        self.first = _git(repo, "rev-list", "--max-parents=0", "HEAD")
        first = self.first
        monkeypatch.setattr(mod, "_merge_base", lambda ctx, head, branch: first)
        monkeypatch.setattr(mod, "_sync", lambda ctx: _head(ctx.root))
        monkeypatch.setattr(mod, "_task_axes", lambda issue: dict(AXES))
        monkeypatch.setattr(mod, "_gh", self.gh)

    def gh(self, ctx: Any, *args: str, stdin: str | None = None) -> str:
        """Stands in for ``review_ledger._gh``, on the fake GitHub."""
        done = self.github.gh(list(args), cwd=str(ctx.root), input=stdin, check=False)
        if done.returncode != 0:
            raise self.mod.LedgerError(1, f"gh {args[0]} {args[1]} failed", detail=done.stderr)
        return done.stdout

    @property
    def comments(self) -> list[dict[str, str]]:
        """Those of the pull request."""
        return self.github.pr(9).get("comments", [])

    def __call__(self, cmd: str, *args: str, stdin: Any = None) -> tuple[int, Any]:
        if cmd == "add" and "--fallback" not in args and self.consolidates:
            # The round is consolidated first, as the agent does; a failure is left to ``add`` to report.
            self("consolidate", stdin=_merged_for(stdin))
        if stdin is not None:
            text = stdin if isinstance(stdin, str) else json.dumps(stdin)
            self.monkeypatch.setattr(sys, "stdin", io.StringIO(text))
        self.capsys.readouterr()
        code = self.mod.main([cmd, "--issue", str(ISSUE), "--root", str(self.repo), *args])
        out = self.capsys.readouterr().out
        try:
            return code, json.loads(out)
        except ValueError:
            return code, out

    def ok(self, cmd: str, *args: str, stdin: Any = None) -> Any:
        code, out = self(cmd, *args, stdin=stdin)
        assert code == 0, out
        if cmd == "add":
            self.recorded = out
        return out

    def fail(self, cmd: str, *args: str, stdin: Any = None, code: int = 1) -> dict[str, Any]:
        got, out = self(cmd, *args, stdin=stdin)
        assert got == code, out
        assert isinstance(out, dict) and "error" in out, out
        return out

    # -- shared states -------------------------------------------------------

    def load(self, state: State) -> None:
        """Make this repository a copy of ``state``, built first when no test of the run has built it yet."""
        assert self.states is not None, "a state is loaded through the led fixture"
        assert not self.path.exists() and _head(self.repo) == self.first, "a state is loaded into a fresh copy"
        done = self._build(state)
        shutil.rmtree(self.repo)
        _place(done, self.repo.parent)
        if (done / "fork").is_file():
            self.fork = (done / "fork").read_text(encoding="utf-8")

    def _build(self, state: State) -> Path:
        assert self.states is not None

        def build(work: Path) -> None:
            _place(self._build(state.parent) if state.parent else self.states / "template", work)
            saved = {name: getattr(self.mod, name) for name in _STAND_INS}
            builder = Ledger(self.mod, work / "repo", self.capsys, self.monkeypatch, self.states, self.real)
            try:
                state.steps(builder)
            finally:
                for name, value in saved.items():
                    self.monkeypatch.setattr(self.mod, name, value)

        return _built(self.states / state.name, build)

    # -- round plumbing ------------------------------------------------------

    def start(self, *extra: str) -> dict[str, Any]:
        return self.ok("start-round", *extra)

    def next(self) -> dict[str, Any]:
        return self.ok("next-round")

    def add(self, obj: dict[str, Any]) -> dict[str, Any]:
        return self.ok("add", stdin=obj)

    def consolidate(self, count: int) -> dict[str, Any]:
        """Consolidate ``count`` findings by hand; ``add`` then stops doing it for this ledger."""
        self.consolidates = False
        return self.ok("consolidate", stdin=_merged(count))

    def unverified(self, *entries: dict[str, str]) -> dict[str, Any]:
        """The round the verifier did not answer, as the agent records it: ``consolidate``, then ``add --fallback``."""
        self.ok("consolidate", stdin=list(entries))
        return self.ok("add", "--fallback")

    def set(self, fid: str, to: str, by: str | None = None, note: str | None = None) -> dict[str, Any]:
        args = ["--id", fid, "--to", to]
        if by is not None:
            args += ["--by", by]
        if note is not None:
            args += ["--note", note]
        return self.ok("set", *args)

    def commit_ledger(self) -> None:
        """Commit the ledger by hand, when it is not committed yet (``close-round`` does it itself)."""
        if _git(self.repo, "status", "--porcelain", "--untracked-files=all", "--", LEDGER_REL):
            _git(self.repo, "add", "--", LEDGER_REL)
            _git(self.repo, "commit", "-q", "-m", "ledger", "--", LEDGER_REL)

    def round(
        self, obj: dict[str, Any], decisions: dict[str, tuple[str, str | None]] | None = None, *extra: str
    ) -> dict[str, Any]:
        """start-round → add → set each decision → close-round (it commits the ledger). The findings of ``decisions``
        are asked to the user."""
        self.start(*extra)
        if decisions:
            asks = [f["severity"] != "nice-to-have" and f["verdict"] != "REFUTED" for f in obj["findings"]]
            obj = {**obj, "findings": [{**f, "needs_user": a} for f, a in zip(obj["findings"], asks, strict=True)]}
        result = self.add(obj)
        for fid, (to, by) in (decisions or {}).items():
            self.set(fid, to, by)
        self.ok("close-round")
        return result

    def triaged(self, obj: dict[str, Any]) -> dict[str, Any]:
        """start-round → add: the defaults decide and the round is closed, the user asked nothing."""
        self.start()
        out = self.add(obj)
        assert out["user"] == [], out
        return out

    def data(self) -> dict[str, Any]:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def finding(self, fid: str) -> dict[str, Any]:
        return next(f for f in self.data()["findings"] if f["id"] == fid)

    def write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data), encoding="utf-8")


@pytest.fixture
def led(
    mod: ModuleType, _repo: Path, _states: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Ledger:
    return Ledger(mod, _repo, capsys, monkeypatch, _states)


def _entry(title: str, where: str = "a.py:1", severity: str = "should-fix") -> dict[str, str]:
    """One reviewer finding, as the agent pipes it to ``consolidate``."""
    return {
        "source": "sph-review-edge-case-hunter",
        "severity": severity,
        "where": where,
        "title": title,
        "body": "why",
    }


# -- the shared starting states, in the order they build on one another ---------


def _clean_round(led: Ledger) -> None:
    led.round(_obj())


def _accepting_round(led: Ledger) -> None:
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})


def _pushed(text: str) -> Callable[[Ledger], None]:
    """A code push: ``a.py`` changed and committed."""

    def push(led: Ledger) -> None:
        _commit(led.repo, "a.py", text)

    return push


def _then(*steps: Callable[[Ledger], None]) -> Callable[[Ledger], None]:
    def run(led: Ledger) -> None:
        for step in steps:
            step(led)

    return run


def _next_accepting_round(n: int) -> Callable[[Ledger], None]:
    """Round ``n`` accepts one new finding and resolves the one of round ``n - 1``."""

    def play(led: Ledger) -> None:
        led.round(_obj([_finding()], [_check(f"F-{n - 1:03d}")]), {f"F-{n:03d}": ("accepted", None)})

    return play


def _checking_round(led: Ledger) -> None:
    led.round(_obj([], [_check("F-001")]))


def _user_rejected_round(led: Ledger) -> None:
    led.round(_obj([_finding()]), {"F-001": ("rejected", "user")})


def _rejected_by_default_round(led: Ledger) -> None:
    """A nice-to-have, which ``triage`` skips by default; committed."""
    led.triaged(_obj([_finding(severity="nice-to-have", verdict=None, evidence=None)]))


def _superseding_round(led: Ledger) -> None:
    """The FLIP-FLOP of round 1's fix, accepted: it supersedes that finding; then a push."""
    led.round(
        _obj([_finding(kind="FLIP-FLOP", ref="F-001", where="a.py:3")], [_check("F-001")]),
        {"F-002": ("accepted", None)},
    )
    _commit(led.repo, "a.py", "three\n")


def _unchecked_round(led: Ledger) -> None:
    """The verifier gave no answer: the fix of the round before is not checked."""
    led.start()
    led.unverified()
    led.ok("close-round")


def _extend(led: Ledger) -> None:
    led.ok("cap", "--decision", "extend")
    led.commit_ledger()


def _finish(led: Ledger) -> None:
    led.ok("cap", "--decision", "finish", "--note", "good enough")
    led.commit_ledger()


def _candidate_round(led: Ledger) -> None:
    """Round 1: a should-fix with a question, which the user leaves for a follow-up; committed."""
    led.start()
    led.add(_obj([_finding(severity="should-fix", needs_user=True)]))
    led.ok("set", "--id", "F-001", "--to", "rejected", "--by", "user", "--followup")
    led.ok("close-round")


def _late_round(led: Ledger) -> None:
    """A should-fix, which ``triage`` skips in round 3 as a ``Late should-fix``; committed."""
    led.start()
    led.add(_obj([_finding(severity="should-fix", title="late one", where="a.py:3")]))


def _settled_round(led: Ledger) -> None:
    """Round 1: the verifier settled a choice, which ``triage`` accepts; committed."""
    led.triaged(_obj([_settled()]))


def _committed_unfinished_round(led: Ledger) -> None:
    """Round 1 recorded, its two findings still waiting for the user, then committed by hand."""
    led.start()
    led.add(_obj([_asked(), _asked("C-2")]))
    led.commit_ledger()


def _pushed_to_origin(led: Ledger) -> None:
    """The branch pushed to a bare ``origin``."""
    origin = led.repo.parent / "origin.git"
    _git(led.repo.parent, "init", "-q", "--bare", "--template=", str(origin))
    _git(led.repo, "remote", "add", "origin", str(origin))
    _git(led.repo, "push", "-q", "origin", BRANCH)


OLD = "the old content\n"


def _based_on_origin(led: Ledger) -> None:
    """The PR's base on origin, which moved on after the branch left it; the branch deletes a file. The fork kept."""
    _commit(led.repo, "old.py", OLD)
    fork = _head(led.repo)
    _git(led.repo, "checkout", "-q", "-b", SAMPLE_BASE)
    _commit(led.repo, "elsewhere.py", "not of this PR\n")
    _git(led.repo, "push", "-q", "origin", SAMPLE_BASE)
    _git(led.repo, "checkout", "-q", BRANCH)
    _git(led.repo, "branch", "-q", "-D", SAMPLE_BASE)
    _git(led.repo, "update-ref", "-d", f"refs/remotes/origin/{SAMPLE_BASE}")
    _git(led.repo, "rm", "-q", "old.py")
    _git(led.repo, "commit", "-q", "-m", "delete old.py")
    _commit(led.repo, "b.py", "two\n")
    (led.repo.parent / "fork").write_text(fork, encoding="utf-8")


# Finished rounds without findings, each followed by a code push (``_empty_rounds``).
CLEAN_1 = State("clean-1", _clean_round)
EMPTY_1 = State("empty-1", _pushed("round 1\n"), CLEAN_1)
CLEAN_2 = State("clean-2", _clean_round, EMPTY_1)
EMPTY_2 = State("empty-2", _pushed("round 2\n"), CLEAN_2)
EMPTY_3 = State("empty-3", _then(_clean_round, _pushed("round 3\n")), EMPTY_2)
# Round 1 accepted a must-fix; then its fix is committed; then round 2 checks it, or the verifier does not answer.
FIX_PENDING = State("fix-pending", _accepting_round)
ACCEPTED_1 = State("accepted-1", _pushed("two\n"), FIX_PENDING)
RESOLVED_2 = State("resolved-2", _checking_round, ACCEPTED_1)
UNCHECKED = State("unchecked", _unchecked_round, ACCEPTED_1)
SUPERSEDED = State("superseded", _superseding_round, ACCEPTED_1)
# Round 2 accepted a must-fix (round 3 comes next); the user rejected the finding of round 1, then code was pushed.
BEFORE_3 = State("before-3", _accepting_round, EMPTY_1)
USER_REJECTED_1 = State("user-rejected-1", _then(_user_rejected_round, _pushed("two\n")))
# Rounds that each accept one new finding and resolve the one before; the fixes pushed between. Then the cap answered.
ROUNDS_2 = State("rounds-2", _then(_pushed("fix 1\n"), _next_accepting_round(2)), FIX_PENDING)
ROUNDS_3 = State("rounds-3", _then(_pushed("fix 2\n"), _next_accepting_round(3)), ROUNDS_2)
ROUNDS_4 = State("rounds-4", _then(_pushed("fix 3\n"), _next_accepting_round(4)), ROUNDS_3)
EXTENDED = State("extended", _extend, ROUNDS_4)
CLOSED = State("closed", _finish, ROUNDS_4)
# A follow-up candidate; a skip by default; a settled choice; a round committed unfinished.
CANDIDATE = State("candidate", _candidate_round)
LATE = State("late", _late_round, EMPTY_2)
REJECTED_BY_DEFAULT = State("rejected-by-default", _rejected_by_default_round)
SETTLED_1 = State("settled-1", _settled_round)
COMMITTED_UNFINISHED = State("committed-unfinished", _committed_unfinished_round)
# The factory loop: round 1 accepted a must-fix and its fix is committed, or it accepted a should-fix only.
F_MUST_FIX = State("factory-must-fix", lambda led: _f_must_fix_round_1(led))
F_SHOULD_FIX = State("factory-should-fix", lambda led: _f_should_fix_round_1(led))
# The branch on a bare origin; then the PR's base there.
SYNCED = State("synced", _pushed_to_origin)
BASED = State("based", _based_on_origin, SYNCED)


# ---------------------------------------------------------------------------
# Transition table — one test per row
# ---------------------------------------------------------------------------


def test_transition_new_creates_open(led: Ledger) -> None:
    led.start()
    out = led.add(_obj([_asked()]))
    assert out["findings"] == {"C-1": {"id": "F-001", "effect": "new"}}
    f = led.finding("F-001")
    assert f["state"] == "open"
    assert f["relation"] is None
    assert f["history"] == [{"round": 1, "from": None, "to": "open", "note": "added"}]


def test_transition_flipflop_a_creates_new_open_finding(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")], [_check("F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-002", "effect": "flip-flop"}
    assert led.finding("F-002")["relation"] == {"kind": "FLIP-FLOP", "ref": "F-001"}
    assert led.finding("F-002")["state"] == "open"


def test_transition_open_to_accepted(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    out = led.set("F-001", "accepted")
    assert out == {"id": "F-001", "state": "accepted", "superseded": None}
    f = led.finding("F-001")
    assert f["state"] == "accepted"
    assert f["decided_round"] == 1
    assert f["history"][-1] == {"round": 1, "from": "open", "to": "accepted", "note": "user: fix"}


def test_transition_open_to_rejected(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "rejected", "user", note="not worth it")
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"], f["decided_round"]) == ("rejected", "user", 1)
    assert f["history"][-1]["note"] == "user: not worth it"


def test_transition_accepted_to_resolved_on_check(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([], [_check("F-001")]))
    assert (out["findings"], out["checks"]) == ({}, {"F-001": "resolved"})  # a round of checks alone
    assert led.finding("F-001")["state"] == "resolved"
    assert led.data()["rounds"][-1]["effects"] == {"F-001": "resolved"}


def test_transition_accepted_to_open_on_still_present(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([], [_check("F-001", "STILL-PRESENT")]))
    assert out["checks"] == {"F-001": "reopened"}
    reopened, decided = led.finding("F-001")["history"][-2:]
    assert (reopened["from"], reopened["to"]) == ("accepted", "open")
    assert (decided["from"], decided["to"]) == ("open", "accepted")  # the fix that the user chose, to be made again


def test_transition_accepted_to_open_on_reopens(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([_asked(kind="REOPENS", ref="F-001", where="a.py:9")], [_check("F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "reopened"}
    f = led.finding("F-001")
    assert f["state"] == "open"
    assert f["where"] == "a.py:9"  # re-targeted to the new report
    reopen = next(h for h in f["history"] if h["round"] == 2 and h["to"] == "open")
    assert reopen["from"] == "accepted"
    assert '"where": "a.py:1"' in reopen["note"]  # previous values kept in history


def test_transition_resolved_to_open_on_reopens(led: Ledger) -> None:
    led.load(RESOLVED_2)
    _commit(led.repo, "a.py", "three\n")
    led.start()
    out = led.add(_obj([_asked(kind="REOPENS", ref="F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "reopened"}
    assert led.finding("F-001")["state"] == "open"
    assert led.finding("F-001")["history"][-1]["from"] == "resolved"


def test_transition_rejected_by_user_to_open_on_challenge(led: Ledger) -> None:
    led.load(USER_REJECTED_1)
    led.start()
    out = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", severity="should-fix")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "challenged"}
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"]) == ("open", None)
    assert f["severity"] == "should-fix"


@pytest.mark.parametrize("prior", ["accepted", "resolved"])
def test_transition_to_superseded_when_flipflop_accepted(led: Ledger, prior: str) -> None:
    led.load(ACCEPTED_1)
    checks = [_check("F-001", "RESOLVED")] if prior == "resolved" else [_check("F-001", "STILL-PRESENT")]
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")], checks))
    if prior == "accepted":
        led.set("F-001", "accepted")
    out = led.set("F-002", "accepted")
    assert out["superseded"] == "F-001"
    f = led.finding("F-001")
    assert f["state"] == "superseded"
    assert f["history"][-1] == {"round": 2, "from": prior, "to": "superseded", "note": "superseded by F-002"}


def test_auto_supersede_is_noop_when_already_superseded(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(
        _obj(
            [_finding("C-1", kind="FLIP-FLOP", ref="F-001"), _finding("C-2", kind="FLIP-FLOP", ref="F-001")],
            [_check("F-001")],
        )
    )
    assert led.set("F-002", "accepted")["superseded"] == "F-001"
    history_len = len(led.finding("F-001")["history"])
    assert led.set("F-003", "accepted")["superseded"] is None
    assert led.finding("F-001")["state"] == "superseded"
    assert len(led.finding("F-001")["history"]) == history_len


# ---------------------------------------------------------------------------
# Forbidden classes
# ---------------------------------------------------------------------------


def test_set_to_state_outside_table_is_rejected(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))
    out = led.fail("set", "--id", "F-001", "--to", "resolved")
    assert out["error"].startswith("usage:")
    assert led.finding("F-001")["state"] == "open"


def test_set_rejected_without_by_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    assert "--by" in led.fail("set", "--id", "F-001", "--to", "rejected")["error"]


def test_set_records_no_default_decision(led: Ledger) -> None:
    """``default-skip`` and ``verifier`` are the triage's: by hand, only the user's decision is recorded."""
    led.start()
    led.add(_obj([_asked()]))
    led.fail("set", "--id", "F-001", "--to", "rejected", "--by", "default-skip")
    assert led.finding("F-001")["state"] == "open"


def test_set_accepted_with_by_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    assert "--by" in led.fail("set", "--id", "F-001", "--to", "accepted", "--by", "user")["error"]


def test_set_before_add_fails(led: Ledger) -> None:
    led.start()
    led.fail("set", "--id", "F-001", "--to", "accepted")


def test_set_outside_started_round_fails(led: Ledger) -> None:
    """On a finding that ``set`` cannot reopen: a decision of the user is theirs to change until the merge."""
    led.load(REJECTED_BY_DEFAULT)
    assert led.fail("set", "--id", "F-001", "--to", "accepted")["id"] == "F-001"


def test_set_without_any_round_fails(led: Ledger) -> None:
    """No ledger at all: ``set`` is outside a started round too."""
    assert "start-round" in led.fail("set", "--id", "F-001", "--to", "accepted")["error"]
    assert not led.path.exists()


def test_add_outside_started_round_fails(led: Ledger) -> None:
    out = led.fail("add", stdin=_obj())
    assert "start-round" in out["error"]
    assert not led.path.exists()


def test_second_add_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    led.fail("add", stdin=_obj([_finding()]))
    assert len(led.data()["findings"]) == 1


def test_set_unknown_id_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))
    assert led.fail("set", "--id", "F-099", "--to", "accepted")["id"] == "F-099"


# ---------------------------------------------------------------------------
# Validation — any failure writes nothing
# ---------------------------------------------------------------------------


def _bad(**overrides: Any) -> dict[str, Any]:
    f = _finding()
    f.update(overrides)
    return f


# case → (the object piped to ``add``, the key its refusal names: ``None`` when the whole object is refused).
_VALIDATION_CASES: dict[str, tuple[Any, str | None]] = {
    "not_json": ("{nope", None),
    "top_level_not_object": ("[]", None),
    "missing_top_key": ({"mode": "verified", "findings": []}, "checks"),
    "unknown_top_key": ({**_obj(), "extra": 1}, "extra"),
    "duplicate_json_key": ('{"mode": "verified", "mode": "fallback", "checks": [], "findings": []}', "mode"),
    "bad_mode": (_obj(mode="fallback"), "mode"),
    "checks_not_list": ({"mode": "verified", "checks": {}, "findings": []}, "checks"),
    "finding_not_object": (_obj(["C-1"]), None),  # type: ignore[list-item]
    "duplicate_finding_key": (_obj([_finding("C-1"), _finding("C-1")]), "key"),
    "empty_title": (_obj([_bad(title=" ")]), "title"),
    "empty_severity": (_obj([_bad(severity="")]), "severity"),
    "bad_verdict": (_obj([_bad(verdict="MAYBE")]), "verdict"),
    "bad_graded": (_obj([_bad(graded="blocker")]), "graded"),
    "missing_graded": (_obj([{k: v for k, v in _finding().items() if k != "graded"}]), "graded"),
    "severity_action_is_no_longer_an_input": (_obj([{**_finding(), "severity_action": "keep"}]), "severity_action"),
    "bad_relation_kind": (_obj([_bad(relation={"kind": "SAME", "ref": None})]), "kind"),
    "relation_unknown_key": (_obj([_bad(relation={"kind": "NEW", "ref": None, "x": 1})]), "x"),
    "ref_missing_for_duplicate": (_obj([_bad(relation={"kind": "DUPLICATE", "ref": None})]), "ref"),
    "evidence_without_verdict": (_obj([_bad(verdict=None)]), "evidence"),
    "note_not_string": (_obj([_bad(note=3)]), "note"),
    "promote_unverified": (
        _obj([_bad(severity="nice-to-have", graded="should-fix", verdict=None, evidence=None)]),
        "verdict",
    ),
    "demoted_blocking_without_verdict": (_obj([_bad(graded="nice-to-have", verdict=None, evidence=None)]), "verdict"),
    "verified_without_scenario_not_demoted": (_obj([_bad(reproduces_when=None)]), "graded"),
    "must_fix_plausible": (_obj([_bad(verdict="PLAUSIBLE")]), "graded"),
    "grave_if_true_confirmed": (_obj([{**_finding(), "grave_if_true": True}]), "grave_if_true"),
    "needs_user_refuted": (
        _obj([_bad(verdict="REFUTED", reproduces_when=None, graded="nice-to-have", needs_user=True)]),
        "needs_user",
    ),
    "settled_not_bool": (_obj([{**_finding(note="(a) rather than (b)"), "settled": "yes"}]), "settled"),
    "settled_without_note": (_obj([_finding(settled=True)]), "settled"),
    "dropped_not_a_list": ({**_obj(), "dropped": "none"}, "dropped"),
    "check_ref_not_accepted": (_obj([], [_check("F-001")]), "ref"),
    "check_ref_not_string": (_obj([], [{"ref": ["F-001"], "status": "RESOLVED", "evidence": "a.py:1"}]), "ref"),
    "check_not_object": (_obj([], ["F-001"]), None),  # type: ignore[list-item]
    # A refuted finding cannot reopen or flip anything.
    "refuted_reopens": (
        _obj(
            [
                _bad(
                    verdict="REFUTED",
                    reproduces_when=None,
                    graded="nice-to-have",
                    relation={"kind": "REOPENS", "ref": "F-001"},
                )
            ]
        ),
        "relation",
    ),
}


@pytest.mark.parametrize("case", sorted(_VALIDATION_CASES))
def test_add_validation_rejects(led: Ledger, case: str) -> None:
    """One case per refusal; the refusal names the key at fault."""
    stdin, key = _VALIDATION_CASES[case]
    led.start()
    led.consolidate(_count_of(stdin))
    before = led.path.read_text(encoding="utf-8")
    assert led.fail("add", stdin=stdin).get("key") == key
    assert led.path.read_text(encoding="utf-8") == before  # nothing written, added still false
    assert led.data()["rounds"][-1]["added"] is False


def test_add_validation_check_errors(led: Ledger) -> None:
    """Check-element rules need an accepted finding to exist first."""
    led.load(ACCEPTED_1)
    led.start()
    cases = [
        _obj([], [{"ref": "F-001", "status": "RESOLVED"}]),  # missing key
        _obj([], [_check("F-001", "GONE")]),  # bad enum
        _obj([], [_check("F-001"), _check("F-001")]),  # duplicate ref
        _obj([], [_check("F-001", evidence="")]),  # empty evidence
        _obj([], []),  # verified: checks != accepted set
    ]
    for case in cases:
        led.fail("add", stdin=case)
    assert led.data()["rounds"][-1]["added"] is False
    assert led.fail("add", stdin=_obj([], []))["missing"] == ["F-001"]


@pytest.mark.parametrize(
    "finding",
    [
        {**_finding(severity="should-fix", verdict="PLAUSIBLE"), "grave_if_true": True},
        _finding(severity="should-fix", reproduces_when=None, source="sph-review-fit-auditor"),
        _finding(reproduces_when=None, graded="nice-to-have"),
        _finding(severity="nice-to-have", verdict=None, evidence=None, reproduces_when=None),
        _finding(verdict="REFUTED", reproduces_when=None, graded="nice-to-have"),
    ],
    ids=["grave-if-true", "fit-exempt", "demoted", "nice-unverified", "refuted-demoted"],
)
def test_add_validation_accepts_verified(led: Ledger, finding: dict[str, Any]) -> None:
    led.start()
    led.add(_obj([finding]))
    assert led.data()["rounds"][-1]["added"] is True


def test_scenario_exempt_reviewers(mod: ModuleType) -> None:
    """Only the reviewers whose findings are about the story, the PR or a written rule skip the scenario."""
    assert {
        "sph-review-acceptance-auditor",
        "sph-review-regression-proof",
        "sph-review-fit-auditor",
    } == mod.SCENARIO_EXEMPT


@pytest.mark.parametrize(
    ("reported", "graded", "action"),
    [
        ("must-fix", "should-fix", "demote"),
        ("should-fix", "must-fix", "promote"),
        ("should-fix", "should-fix", "keep"),
    ],
)
def test_add_graded_is_the_stored_severity(led: Ledger, reported: str, graded: str, action: str) -> None:
    """The verifier's ``graded`` is final, in both directions; ``severity_action`` is derived."""
    led.start()
    led.add(_obj([_finding(severity=reported, graded=graded)]))
    f = led.finding("F-001")
    assert (f["reported_severity"], f["severity"], f["severity_action"]) == (reported, graded, action)


@pytest.mark.parametrize("needs_user", [True, None])
def test_add_needs_user_is_stored_with_a_false_default(led: Ledger, needs_user: bool | None) -> None:
    led.start()
    led.add(_obj([_finding(needs_user=needs_user)]))
    assert led.finding("F-001")["needs_user"] is bool(needs_user)


@pytest.mark.parametrize("settled", [True, None])
def test_add_settled_is_stored_with_a_false_default(led: Ledger, settled: bool | None) -> None:
    """The flag of a choice the verifier settled for the user."""
    led.start()
    led.add(_obj([_finding(settled=settled, note="(a) rather than (b)")]))
    assert led.finding("F-001")["settled"] is bool(settled)


@pytest.mark.parametrize("extra", [{"needs_user": True}, {"verdict": "REFUTED", "graded": "nice-to-have"}])
def test_add_accepts_settled_where_it_has_no_effect(led: Ledger, extra: dict[str, Any]) -> None:
    """A stray flag never costs the round: such a finding is not in the settled list."""
    led.start()
    led.add(_obj([{**_finding(settled=True, note="n"), **extra}]))
    assert led.ok("triage")["settled"] == []


# --- A breach of a principle -------------------------------------------------


_BREACH_TITLES = ("Principle: it writes outside its directory", "[discuss] Principle: it writes outside its directory")
_BREACH_SOURCES = ("sph-review-fit-auditor", "sph-review-correctness-hunter")


def _breach(**kw: Any) -> dict[str, Any]:
    """A breach as the verifier answers it when it is confirmed, with no runtime scenario."""
    return _finding(
        **{"title": _BREACH_TITLES[1], "source": _BREACH_SOURCES[0], "reproduces_when": None, "needs_user": True, **kw}
    )


def _plausible_breach(**kw: Any) -> dict[str, Any]:
    """The same, when reading cannot settle it."""
    return {**_breach(**{"verdict": "PLAUSIBLE", "graded": "should-fix", **kw}), "grave_if_true": True}


@pytest.mark.parametrize(
    "answer",
    [
        _breach(),
        _plausible_breach(),
        _plausible_breach(needs_user=False),
        _breach(verdict="REFUTED", graded="nice-to-have", needs_user=False),
    ],
    ids=["confirmed", "plausible", "plausible-no-question", "refuted"],
)
def test_add_accepts_a_breach_that_reaches_the_user(led: Ledger, answer: dict[str, Any]) -> None:
    """With no scenario, from a reviewer that is not exempt from one."""
    led.start()
    led.add(_obj([{**answer, "source": _BREACH_SOURCES[1]}]))
    assert led.data()["rounds"][-1]["added"] is True


@pytest.mark.parametrize(
    ("answer", "key"),
    [
        (_breach(graded="should-fix"), "graded"),
        (_breach(needs_user=False), "needs_user"),
        ({**_plausible_breach(), "grave_if_true": False}, "grave_if_true"),
        (_breach(severity="nice-to-have", verdict=None, evidence=None, needs_user=False), "verdict"),
        (_breach(settled=True, note="kept as it is"), "settled"),
        (_breach(verdict="REFUTED", graded="nice-to-have", needs_user=False, settled=True, note="n"), "settled"),
    ],
    ids=[
        "confirmed-should-fix",
        "confirmed-not-asked",
        "plausible-not-grave",
        "no-verdict",
        "settled",
        "refuted-settled",
    ],
)
def test_add_refuses_a_breach_that_would_not_reach_the_user(led: Ledger, answer: dict[str, Any], key: str) -> None:
    """The refusal names the key, and nothing is recorded."""
    led.start()
    assert led.fail("add", stdin=_obj([{**answer, "source": _BREACH_SOURCES[1]}]))["key"] == key
    assert led.data()["rounds"][-1]["added"] is False


@pytest.mark.parametrize("title", ["[discuss] Altitude: Principle: x", "Principles: x"])
def test_add_reads_a_breach_at_the_start_of_the_title_only(led: Ledger, title: str) -> None:
    """Any other finding keeps its rules: no scenario is ``nice-to-have``, and no question is forced."""
    led.start()
    finding = _finding(title=title, reproduces_when=None, source=_BREACH_SOURCES[1])
    assert led.fail("add", stdin=_obj([finding]))["key"] == "graded"
    led.add(_obj([_finding(title=title)]))
    assert led.finding("F-001")["needs_user"] is False


def test_add_records_a_breach_of_an_unverified_round(led: Ledger) -> None:
    """The table is for a verified round; an unverified one asks about every must-fix."""
    led.start()
    led.unverified(_entry(_BREACH_TITLES[0], severity="must-fix"))
    (asked,) = led.ok("triage")["user"]
    assert (asked["bucket"], asked["recommended"]) == ("Unverified", "fix")


@pytest.mark.parametrize(
    ("answer", "round_n"),
    [(_breach(), 1), (_plausible_breach(), 1), (_plausible_breach(), 3)],
    ids=["round-1-confirmed", "round-1-plausible", "round-3-plausible"],
)
def test_a_breach_is_asked_at_every_round(led: Ledger, answer: dict[str, Any], round_n: int) -> None:
    """Neither fixed nor skipped by default, a late round too; "fix" comes first."""
    _empty_rounds(led, round_n - 1)
    led.start()
    led.add(_obj([answer]))
    out = led.ok("triage")
    assert out["applied"] == []
    assert [(f["id"], f["title"], f["recommended"]) for f in out["user"]] == [("F-001", _BREACH_TITLES[1], "fix")]


@pytest.mark.parametrize(
    ("answer", "round_n"), [(_breach, 2), (_plausible_breach, 3)], ids=["round-2-confirmed", "round-3-plausible"]
)
def test_a_breach_the_user_kept_is_asked_with_their_decision_first(
    led: Ledger, answer: Callable[..., dict[str, Any]], round_n: int
) -> None:
    """Raised again in changed code, "keep it" is listed first."""
    _empty_rounds(led, round_n - 2)
    led.round(_obj([_breach()]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "a.py", "two\n")
    led.start()
    led.add(_obj([answer(kind="FLIP-FLOP", ref="F-001")]))
    (asked,) = led.ok("triage")["user"]
    assert (asked["id"], asked["recommended"]) == ("F-001", "skip")


def test_a_kept_breach_that_turns_out_worse_is_asked_as_the_same_one(led: Ledger) -> None:
    """Kept when plausible, confirmed later in the same lines: "keep it" comes first."""
    led.round(_obj([_plausible_breach()]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "b.py", "two\n")
    led.start()
    assert led.add(_obj([_breach(kind="DUPLICATE", ref="F-001")]))["findings"]["C-1"] == {
        "id": "F-001",
        "effect": "challenged",
    }
    (asked,) = led.ok("triage")["user"]
    assert (asked["id"], asked["severity"], asked["recommended"]) == ("F-001", "must-fix", "skip")


def test_a_breach_the_user_kept_is_not_asked_twice_in_the_same_lines(led: Ledger) -> None:
    """A repeat of a breach that the user answered stays a duplicate."""
    led.round(_obj([_breach()]), {"F-001": ("rejected", "user")})
    _commit(led.repo, "b.py", "two\n")
    led.start()
    led.add(_obj([_breach(kind="DUPLICATE", ref="F-001")]))
    assert led.ok("triage")["user"] == []


@pytest.mark.parametrize(
    ("answer", "fixed", "kind"),
    [(_breach, False, "DUPLICATE"), (_plausible_breach, True, "REOPENS")],
    ids=["confirmed-skipped-DUPLICATE", "plausible-fixed-REOPENS"],
)
def test_add_refuses_a_breach_related_to_another_finding(
    led: Ledger, answer: Callable[..., dict[str, Any]], fixed: bool, kind: str
) -> None:
    """The user never answered about the principle, so the breach is ``NEW``: one the fix brought in is asked with
    "fix" first."""
    led.load(ACCEPTED_1 if fixed else USER_REJECTED_1)
    led.start()
    checks = [_check("F-001")] if fixed else []
    assert led.fail("add", stdin=_obj([answer(kind=kind, ref="F-001")], checks))["key"] == "relation"
    led.add(_obj([answer()], checks))
    assert [(f["id"], f["recommended"]) for f in led.ok("triage")["user"]] == [("F-002", "fix")]


def test_add_refuses_a_repeat_of_a_breach_the_verifier_had_refuted(led: Ledger) -> None:
    """The user never saw that one either. A refuted breach may still repeat anything."""
    refuted = _breach(verdict="REFUTED", graded="should-fix", needs_user=False)
    led.start()
    led.add(_obj([refuted]))
    led.ok("triage")
    led.ok("close-round")
    _commit(led.repo, "b.py", "two\n")
    led.start()
    repeat = {"kind": "DUPLICATE", "ref": "F-001"}
    assert led.fail("add", stdin=_obj([_plausible_breach(**repeat)]))["key"] == "relation"
    led.add(_obj([{**refuted, "relation": repeat}]))


def test_add_reads_the_title_that_was_consolidated(led: Ledger) -> None:
    """A title that the verifier retypes neither turns the guard off nor reaches the ledger."""
    led.start()
    led.consolidates = False
    led.ok("consolidate", stdin=[{**_merged(1)[0], "title": _BREACH_TITLES[1]}])
    retyped = _breach(title="x, retyped", graded="should-fix", needs_user=False)
    assert led.fail("add", stdin=_obj([retyped]))["key"] == "graded"
    led.add(_obj([_breach(title="x, retyped")]))
    assert led.finding("F-001")["title"] == _BREACH_TITLES[1]


@pytest.mark.parametrize("title", ["[discuss]Principle: x", " Principle: x", "principle: x"])
def test_add_knows_a_breach_whatever_the_case_and_spacing(led: Ledger, title: str) -> None:
    """The tag may be retyped by the consolidation too."""
    led.start()
    assert led.fail("add", stdin=_obj([_breach(title=title, needs_user=False)]))["key"] == "needs_user"


_KEEP = "keep it: the principle is knowingly broken here"


def _stop(led: Ledger) -> dict[str, Any]:
    """The second option of the question that ``next-round`` asks, the one that stops the loop."""
    question = led.next()["question"]
    assert "cap --issue" in question["options"][1]["then"]
    return question["options"][1]


def test_a_breach_still_there_at_the_end_is_kept_not_left_for_later(led: Ledger) -> None:
    """The last review of a factory task; the user's "keep it" is their rejection."""
    _factory(led)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    assert _stop(led)["label"] == _KEEP
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-001"]
    f = led.finding("F-001")
    assert (f["state"], f["rejected_by"]) == ("rejected", "user")
    assert f["history"][-1]["note"] == f"user: {_KEEP}"
    assert led.ok("followups")["candidates"] == []
    assert led.next()["action"] == "done"


def test_the_end_of_a_product_loop_keeps_the_breach_and_leaves_the_others(led: Ledger) -> None:
    """Each finding still to fix gets its own end, named in the option."""
    _empty_rounds(led, 3)
    led.round(_obj([_breach(), _finding("C-2")]), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    assert (
        _stop(led)["label"] == "stop the review: keep F-001, a principle knowingly broken; leave F-002 as a follow-up"
    )
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-001"]
    assert [c["key"] for c in led.ok("followups")["candidates"]] == ["F-002"]


def test_an_unchecked_fix_of_a_breach_at_the_end_of_a_factory_loop(led: Ledger) -> None:
    """With no verifier in round 2, the option that stops the loop files no issue either."""
    _factory(led)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    _unchecked_round(led)
    assert _stop(led)["label"] == _KEEP
    led.ok("cap", "--decision", "finish")
    assert led.ok("followups")["candidates"] == []


def test_add_settled_follows_a_reopening(led: Ledger) -> None:
    """The new values are taken, the previous ones kept in the history note; a ledger written before the key
    ``settled`` reads it as ``false``."""
    led.load(ACCEPTED_1)
    data = led.data()
    del data["findings"][0]["settled"]
    data["findings"][0]["needs_user"] = False
    led.write(data)
    led.commit_ledger()
    led.start()
    reopens = _finding(kind="REOPENS", ref="F-001", settled=True, needs_user=True, note="n")
    led.add(_obj([reopens], [_check("F-001")]))
    f = led.finding("F-001")
    assert (f["settled"], f["needs_user"]) == (True, True)
    reopen = next(h for h in f["history"] if h["note"].startswith("reopened:"))
    assert '"settled": false' in reopen["note"] and '"needs_user": false' in reopen["note"]


def test_add_rejects_dropped(led: Ledger) -> None:
    """A consolidation that left a reviewer finding without a key is refused."""
    led.start()
    err = led.fail("add", stdin={**_obj([_finding()]), "dropped": ["edge-case-hunter: the second finding"]})
    assert (err["error"], err["dropped"]) == (
        "consolidation dropped findings",
        ["edge-case-hunter: the second finding"],
    )
    assert "consolidate again" in err["hint"]
    assert led.data()["rounds"][-1]["added"] is False
    led.add({**_obj([_finding()]), "dropped": []})  # an empty list is the normal case


def test_add_stores_mode_and_effects(led: Ledger) -> None:
    """The round keeps the verify mode and one effect per finding it touched."""
    led.start()
    led.add(_obj([_finding("C-1"), _finding("C-2"), _finding("C-3"), _finding("C-4", severity="nice-to-have")]))
    led.set("F-001", "accepted")
    led.set("F-002", "accepted")
    led.set("F-003", "rejected", "user")
    led.ok("triage")  # the nice-to-have, skipped by default
    led.ok("close-round")
    rnd1 = led.data()["rounds"][0]
    assert rnd1["verify_mode"] == "verified"
    assert rnd1["effects"] == {"F-001": "new", "F-002": "new", "F-003": "new", "F-004": "new"}
    _commit(led.repo, "a.py", "two\n")
    led.start()
    led.add(
        _obj(
            [
                _finding("C-1", kind="REOPENS", ref="F-001"),
                _finding("C-2", kind="REOPENS", ref="F-001"),  # merged into the first
                _finding("C-3", kind="FLIP-FLOP", ref="F-003"),
                _finding("C-4", severity="nice-to-have", kind="DUPLICATE", ref="F-004"),
                _finding("C-5", kind="FLIP-FLOP", ref="F-002"),
                _finding("C-6"),
            ],
            [_check("F-001"), _check("F-002", "STILL-PRESENT")],
        )
    )
    assert led.data()["rounds"][1]["effects"] == {
        "F-001": "reopened",
        "F-002": "reopened",  # its check; the FLIP-FLOP against it is the new finding, the fifth
        "F-003": "challenged",
        "F-004": "duplicate",
        "F-005": "flip-flop",
        "F-006": "new",
    }


# ---------------------------------------------------------------------------
# consolidate, and the round the verifier did not answer (add --fallback)
# ---------------------------------------------------------------------------

INPUT_REL = SAMPLE_NAMES.review_dir(ISSUE)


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
    led.monkeypatch.setattr(led.mod, "_merge_base", None)  # a delta round's diff does not read the PR's base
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


def test_consolidate_writes_nothing_when_the_pr_cannot_be_read(led: Ledger, mod: ModuleType) -> None:
    def refuse(ctx: Any, *args: str, stdin: str | None = None) -> str:
        raise mod.LedgerError(1, "gh pr view failed", detail="no PR")

    led.start()
    data = led.data()
    del data["rounds"][-1]["base_branch"]  # a round that an older script opened: the base is read on the PR
    led.write(data)
    before = led.path.read_bytes()
    led.monkeypatch.setattr(mod, "_gh", refuse)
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
# Reconciliation: what ``add`` does with a finding's relation
# ---------------------------------------------------------------------------


def test_reconcile_double_reopens_one_transition_one_merged(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(
        _obj(
            [_finding("C-1", kind="REOPENS", ref="F-001"), _finding("C-2", kind="REOPENS", ref="F-001")],
            [_check("F-001", "RESOLVED")],
        )
    )
    assert out["findings"]["C-1"]["effect"] == "reopened"
    assert out["findings"]["C-2"]["effect"] == "merged"
    assert out["checks"]["F-001"] == "merged"


def test_reconcile_duplicate_escalation_downgrades_to_new(led: Ledger) -> None:
    led.load(REJECTED_BY_DEFAULT)
    led.start("--force-full")
    out = led.add(_obj([_asked(kind="DUPLICATE", ref="F-001", severity="should-fix")]))
    assert out["findings"]["C-1"] == {"id": "F-002", "effect": "new-downgraded"}
    f = led.finding("F-002")
    assert f["relation"] is None
    assert f["history"][-1]["note"] == "relation-invalid: DUPLICATE F-001: severity escalated"


def _scenario_superseded(led: Ledger) -> None:
    """A finding accepted (round 1) → its FLIP-FLOP accepted, the first one superseded (round 2) → push."""
    led.load(SUPERSEDED)
    assert led.finding("F-001")["state"] == "superseded"


def test_reconcile_superseded_ref_redirects_to_flipflop(led: Ledger) -> None:
    """A re-raise of a superseded finding targets its superseder; a ``DUPLICATE`` of it is checked first and stays."""
    _scenario_superseded(led)
    led.start()
    out = led.add(
        _obj(
            [_finding(kind="FLIP-FLOP", ref="F-001"), _finding("C-2", kind="DUPLICATE", ref="F-001")],
            [_check("F-002")],
        )
    )
    assert out["findings"] == {
        "C-1": {"id": "F-003", "effect": "flip-flop"},
        "C-2": {"id": "F-001", "effect": "duplicate"},
    }
    f = led.finding("F-003")
    assert f["relation"] == {"kind": "FLIP-FLOP", "ref": "F-002"}
    assert "superseded" in f["history"][-1]["note"]


def test_reconcile_superseded_without_live_superseder_downgrades(led: Ledger) -> None:
    data = {
        "version": 1,
        "rounds": [{"n": 1, "head": _head(led.repo), "added": False}],
        "findings": [
            {
                "id": "F-001",
                "round": 1,
                "source": "s",
                "reported_severity": "must-fix",
                "severity_action": "keep",
                "severity": "must-fix",
                "where": "a.py:1",
                "title": "t",
                "note": None,
                "verdict": None,
                "evidence": None,
                "reproduces_when": None,
                "relation": None,
                "state": "superseded",
                "rejected_by": None,
                "decided_round": 1,
                "history": [],
            }
        ],
    }
    led.write(data)  # untracked ledger with a round → a started round
    out = led.add(_obj([_finding(kind="REOPENS", ref="F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-002", "effect": "new-downgraded"}


@pytest.mark.parametrize(
    ("setup", "kind"),
    [
        ("unknown", "REOPENS"),
        ("rejected-default-skip", "FLIP-FLOP"),
        ("rejected-verifier", "FLIP-FLOP"),
        ("open", "DUPLICATE"),
        ("open", "REOPENS"),
    ],
)
def test_reconcile_downgrades_invalid_relation(led: Ledger, setup: str, kind: str) -> None:
    if setup == "open":
        data = {
            "version": 1,
            "rounds": [{"n": 1, "head": _head(led.repo), "added": False}],
            "findings": [
                {
                    "id": "F-001",
                    "round": 1,
                    "source": "s",
                    "reported_severity": "must-fix",
                    "severity_action": "keep",
                    "severity": "must-fix",
                    "where": "a.py:1",
                    "title": "t",
                    "note": None,
                    "verdict": None,
                    "evidence": None,
                    "reproduces_when": None,
                    "needs_user": False,
                    "relation": None,
                    "state": "open",
                    "rejected_by": None,
                    "decided_round": None,
                    "history": [],
                }
            ],
        }
        led.write(data)
    else:
        if setup == "rejected-default-skip":
            led.load(REJECTED_BY_DEFAULT)
        elif setup == "rejected-verifier":
            led.triaged(_obj([_finding(severity="should-fix", verdict="REFUTED")]))  # dropped by the verifier
        led.start("--force-full")
    ref = "F-099" if setup == "unknown" else "F-001"
    out = led.add(_obj([_asked(kind=kind, ref=ref)]))
    assert out["findings"]["C-1"]["effect"] == "new-downgraded"
    new = led.finding(out["findings"]["C-1"]["id"])
    assert new["relation"] is None
    assert new["history"][-1]["note"].startswith(f"relation-invalid: {kind} {ref}: ")


def test_reconcile_new_ignores_ref(led: Ledger) -> None:
    led.start()
    out = led.add(_obj([_finding(ref="F-123")]))
    assert out["findings"]["C-1"]["effect"] == "new"
    assert led.finding("F-001")["relation"] is None


def test_ids_are_sequential_and_widen_past_999(led: Ledger) -> None:
    data = {
        "version": 1,
        "rounds": [{"n": 1, "head": _head(led.repo), "added": False}],
        "findings": [
            {
                "id": "F-999",
                "round": 1,
                "source": "s",
                "reported_severity": "must-fix",
                "severity_action": "keep",
                "severity": "must-fix",
                "where": "a.py:1",
                "title": "t",
                "note": None,
                "verdict": None,
                "evidence": None,
                "reproduces_when": None,
                "relation": None,
                "state": "rejected",
                "rejected_by": "user",
                "decided_round": 1,
                "history": [],
            }
        ],
    }
    led.write(data)
    out = led.add(_obj([_finding()]))
    assert out["findings"]["C-1"]["id"] == "F-1000"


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
# close-round
# ---------------------------------------------------------------------------


def test_close_round_open_fails(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(), _asked("C-2")]))
    led.set("F-001", "accepted")
    out = led.fail("close-round")
    assert out["open"] == ["F-002"]


def test_close_round_commits_the_ledger_alone(led: Ledger) -> None:
    assert led.ok("close-round")["committed"] is False  # no ledger yet: nothing to commit
    led.start()
    led.add(_obj([_asked()]))
    led.set("F-001", "accepted")
    (led.repo / "a.py").write_text("a fix in progress\n", encoding="utf-8")
    out = led.ok("close-round")
    assert (out["round"], out["committed"], out["next"]["action"]) == (1, True, "fix-then-review")
    assert _git(led.repo, "log", "-1", "--format=%s") == SAMPLE_NAMES.subject(ISSUE, "review round 1")
    assert _git(led.repo, "show", "--name-only", "--format=", "HEAD") == LEDGER_REL
    assert _git(led.repo, "status", "--porcelain") == "M a.py"  # the fix in progress is left alone
    assert led.ok("close-round")["committed"] is False


# ---------------------------------------------------------------------------
# show
# ---------------------------------------------------------------------------


def test_show_json_whole_ledger(led: Ledger) -> None:
    assert led.ok("show") == {"version": 1, "rounds": [], "findings": []}
    led.load(FIX_PENDING)
    out = led.ok("show", "--format", "json")
    assert out == led.data()
    assert "file_changed" not in out["findings"][0]


def test_show_md_table(led: Ledger) -> None:
    led.round(_obj([_finding(title="pipe | inside")]), {"F-001": ("rejected", "user")})
    out = led.ok("show", "--format", "md")
    lines = out.strip().splitlines()
    assert lines[0] == "| ID | Round | Source | Sev | Where | Title | State | By | Relation |"
    assert lines[2] == (
        "| F-001 | 1 | sph-review-edge-case-hunter | must-fix | a.py:1 | pipe \\| inside | rejected | user |  |"
    )


def test_show_head_file_changed_true_false_null(led: Ledger) -> None:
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
    out = led.ok("show", "--head", head)
    by_id = {f["id"]: f for f in out["findings"]}
    assert by_id["F-001"]["file_changed"] is True
    assert "+changed" in out["diffs"][by_id["F-001"]["diff_since_decision"]]
    assert (by_id["F-002"]["file_changed"], by_id["F-002"]["diff_since_decision"]) == (False, None)
    assert (by_id["F-003"]["file_changed"], by_id["F-003"]["diff_since_decision"]) == (None, None)
    assert (by_id["F-004"]["file_changed"], by_id["F-004"]["diff_since_decision"]) == (None, None)


def test_show_head_git_error_is_null(led: Ledger) -> None:
    led.load(FIX_PENDING)
    data = led.data()
    data["rounds"][0]["head"] = "0" * 40
    led.write(data)
    out = led.ok("show", "--head", _head(led.repo))
    assert out["findings"][0]["file_changed"] is None


def test_the_diffs_since_a_decision_are_given_once_and_to_the_rejected_alone(led: Ledger) -> None:
    """Two rejected findings of one file and one round share one diff; an accepted or a resolved one has none, only
    whether its file changed."""
    led.load(ACCEPTED_1)
    rejected = [_finding(), _finding("C-2", where="a.py:2", title="another")]
    kept = [_finding("C-3", where="a.py:3", title="to fix")]
    decisions = {"F-002": ("rejected", "user"), "F-003": ("rejected", "user"), "F-004": ("accepted", None)}
    led.round(_obj([*rejected, *kept], [_check("F-001")]), decisions)
    out = led.ok("show", "--head", _commit(led.repo, "a.py", "changed\n"))
    resolved, first, second, accepted = out["findings"]
    assert first["diff_since_decision"] == second["diff_since_decision"] == "a.py@2"
    assert list(out["diffs"]) == ["a.py@2"] and "+changed" in out["diffs"]["a.py@2"]
    for f, state in ((resolved, "resolved"), (accepted, "accepted")):
        assert (f["state"], f["file_changed"]) == (state, True) and "diff_since_decision" not in f


def test_show_head_skips_undecided(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))
    out = led.ok("show", "--head", _head(led.repo))
    assert "file_changed" not in out["findings"][0]


def test_show_diff_since_decision_is_capped(led: Ledger, mod: ModuleType) -> None:
    led.round(_obj([_finding()]), {"F-001": ("rejected", "user")})
    head = _commit(led.repo, "a.py", "".join(f"line {i}\n" for i in range(500)))
    lines = led.ok("show", "--head", head)["diffs"]["a.py@1"].splitlines()
    assert len(lines) == mod.DIFF_CAP
    assert lines[-1].startswith("... [truncated: ")


# ---------------------------------------------------------------------------
# Exit codes, root resolution, __main__
# ---------------------------------------------------------------------------


def test_corrupt_ledger_invalid_json_exits_2(led: Ledger) -> None:
    led.path.parent.mkdir(parents=True)
    led.path.write_text("{not json", encoding="utf-8")
    assert "corrupt" in led.fail("show", code=2)["error"]


@pytest.mark.parametrize(
    "data", [{"version": 2, "rounds": [], "findings": []}, {"version": 1, "rounds": {}, "findings": []}]
)
def test_corrupt_ledger_bad_version_or_shape_exits_2(led: Ledger, data: Any) -> None:
    led.path.parent.mkdir(parents=True)
    led.path.write_text(json.dumps(data), encoding="utf-8")
    led.fail("close-round", code=2)


@pytest.mark.parametrize("argv", [[], ["show", "--issue", "x"]])
def test_argparse_errors_exit_1_with_json(mod: ModuleType, argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert mod.main(argv) == 1
    assert json.loads(capsys.readouterr().out)["error"].startswith("usage:")


def test_not_a_repo_exits_1(mod: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert mod.main(["show", "--issue", "1", "--root", str(plain)]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "not a git repo"


def test_root_defaults_to_cwd_repo_and_is_normalised(
    mod: ModuleType, _repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sub = _repo / "docs"
    sub.mkdir()
    monkeypatch.chdir(sub)
    monkeypatch.setattr(mod, "_sync", lambda ctx: _head(_repo))
    monkeypatch.setattr(mod, "_pr_base", lambda ctx: SAMPLE_BASE)
    monkeypatch.setattr(mod, "_merge_base", lambda ctx, head, branch: head)
    assert mod.main(["start-round", "--issue", str(ISSUE), "--no-bug-product"]) == 0
    assert (_repo / LEDGER_REL).exists()
    capsys.readouterr()
    assert mod.main(["show", "--issue", str(ISSUE), "--root", str(sub)]) == 0
    assert json.loads(capsys.readouterr().out)["rounds"][0]["n"] == 1


# ---------------------------------------------------------------------------
# End-to-end scenarios
# ---------------------------------------------------------------------------


def test_scenario_1_accept_then_resolved_plus_a_repeat(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    out = led.round(
        _obj(
            [_finding(source="sph-review-correctness-hunter", kind="DUPLICATE", ref="F-001")],
            [_check("F-001", "RESOLVED")],
        )
    )
    assert out["findings"] == {"C-1": {"id": "F-001", "effect": "duplicate"}}
    assert out["checks"] == {"F-001": "resolved"}
    assert led.finding("F-001")["state"] == "resolved"
    assert len(led.data()["findings"]) == 1


def test_scenario_2_still_present_and_reopens_repeat_one_transition(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    out = led.add(_obj([_asked(kind="REOPENS", ref="F-001")], [_check("F-001", "STILL-PRESENT")]))
    assert out["findings"] == {"C-1": {"id": "F-001", "effect": "reopened"}}
    assert out["checks"] == {"F-001": "merged"}
    round2 = [h for h in led.finding("F-001")["history"] if h["round"] == 2]
    assert [h for h in round2 if h["from"] != h["to"]] == [round2[0]]
    assert round2[0]["to"] == "open"
    assert sum(h["note"].startswith("merged:") for h in round2) == 1
    led.set("F-001", "accepted")
    led.ok("close-round")


# ---------------------------------------------------------------------------
# Superseded findings, and a round committed unfinished
# ---------------------------------------------------------------------------


def test_accepting_flipflop_supersedes_open_ref_in_either_order(led: Ledger) -> None:
    """A fix and its undoing can never both end up accepted: the undoing accepted first supersedes the open fix."""
    led.load(ACCEPTED_1)
    led.start()
    both = [_finding(kind="FLIP-FLOP", ref="F-001"), _asked("C-2", kind="REOPENS", ref="F-001")]
    led.add(_obj(both, [_check("F-001", "STILL-PRESENT")]))
    assert led.finding("F-001")["state"] == "open"
    assert led.set("F-002", "accepted")["superseded"] == "F-001"
    assert led.finding("F-001")["history"][-1]["from"] == "open"
    led.fail("set", "--id", "F-001", "--to", "accepted")  # no longer decidable
    assert led.finding("F-001")["state"] == "superseded"
    led.ok("close-round")


def test_redirect_follows_supersede_chain(led: Ledger) -> None:
    """Fix A → undo A → redo A; a re-raise of A targets the live head of the chain."""
    _scenario_superseded(led)  # the second finding supersedes the first
    led.round(
        _obj([_finding(kind="FLIP-FLOP", ref="F-002", where="a.py:4")], [_check("F-002")]),
        {"F-003": ("accepted", None)},
    )
    assert led.finding("F-002")["state"] == "superseded"
    _commit(led.repo, "a.py", "four\n")
    led.start()
    out = led.add(_obj([_finding(kind="REOPENS", ref="F-001")], [_check("F-003")]))
    assert out["findings"]["C-1"] == {"id": "F-004", "effect": "flip-flop"}
    assert led.finding("F-004")["relation"] == {"kind": "FLIP-FLOP", "ref": "F-003"}


def test_chain_cycle_without_live_head_downgrades(led: Ledger) -> None:
    head = _head(led.repo)
    base = {
        "round": 1,
        "source": "s",
        "reported_severity": "must-fix",
        "severity_action": "keep",
        "severity": "must-fix",
        "where": "a.py:1",
        "title": "t",
        "note": None,
        "verdict": None,
        "evidence": None,
        "reproduces_when": None,
        "state": "superseded",
        "rejected_by": None,
        "decided_round": 1,
        "history": [],
    }
    led.write(
        {
            "version": 1,
            "rounds": [{"n": 1, "head": head, "added": False}],
            "findings": [
                {**base, "id": "F-001", "relation": {"kind": "FLIP-FLOP", "ref": "F-002"}},
                {**base, "id": "F-002", "relation": {"kind": "FLIP-FLOP", "ref": "F-001"}},
            ],
        }
    )
    out = led.add(_obj([_finding(kind="REOPENS", ref="F-001")]))
    assert out["findings"]["C-1"]["effect"] == "new-downgraded"


def test_set_recovers_committed_unfinished_round(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(), _asked("C-2")]))
    led.set("F-001", "accepted")
    led.commit_ledger()  # committed outside the protocol: the second finding still open
    _commit(led.repo, "a.py", "two\n")
    err = led.fail("start-round")
    assert err["open"] == ["F-002"]
    assert "next-round" in err["hint"]
    led.fail("add", stdin=_obj())  # still no second add
    led.set("F-002", "rejected", "user")
    led.ok("close-round")
    led.commit_ledger()
    assert led.start()["round"] == 2


@pytest.mark.parametrize("tracked", [True, False])
def test_discard_failure_exits_1(led: Ledger, tracked: bool) -> None:
    if tracked:
        led.load(EMPTY_1)
    led.start()
    lock = led.repo / ".git" / "index.lock"
    lock.write_text("")
    try:
        err = led.fail("start-round")
    finally:
        lock.unlink()
    assert err["error"] == "could not discard the unfinished round"
    assert led.data()["rounds"][-1]["added"] is False  # untouched


def test_demoted_repeat_of_demoted_finding_stays_duplicate(led: Ledger) -> None:
    led.triaged(_obj([_finding(reproduces_when=None, graded="nice-to-have")]))  # demoted, then skipped by default
    led.start("--force-full")
    out = led.add(_obj([_finding(reproduces_when=None, graded="nice-to-have", kind="DUPLICATE", ref="F-001")]))
    assert out["findings"]["C-1"] == {"id": "F-001", "effect": "duplicate"}


def test_show_unknown_head_exits_1(led: Ledger, tmp_path: Path) -> None:
    led.load(FIX_PENDING)
    target = tmp_path / "injected"
    head = f"--output={target}"
    assert led.fail("show", f"--head={head}")["head"] == head
    assert not target.exists()  # never reaches git diff as an option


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
# Duplicate keys, a checks-only round, an unusable working copy
# ---------------------------------------------------------------------------


def test_duplicate_finding_key_reaches_validate(led: Ledger) -> None:
    led.start()
    err = led.fail("add", stdin=_VALIDATION_CASES["duplicate_finding_key"][0])
    assert err["error"] == "findings[1]: duplicate finding key"


@pytest.mark.parametrize("working", ["deleted", "corrupt"])
def test_unusable_working_copy_is_restored_not_kept(led: Ledger, working: str) -> None:
    led.load(COMMITTED_UNFINISHED)
    if working == "deleted":
        led.path.unlink()
    else:
        led.path.write_text("{truncated", encoding="utf-8")
    err = led.fail("start-round")
    assert err["error"] == "round 1 committed unfinished"  # the committed state, restored
    assert err["discarded"] is True
    assert err["open"] == ["F-001", "F-002"]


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


def test_recovery_hint_points_to_next_round_without_restating_routing(mod: ModuleType) -> None:
    hint = mod._RECOVERY_HINT
    assert "next-round" in hint
    for rule in ("finish-task", "restart", "start-round again", "fix plan", "triage"):  # routing lives in next-round
        assert rule not in hint, rule


# ---------------------------------------------------------------------------
# start-round: the roster
# ---------------------------------------------------------------------------

_EDGE, _ACCEPT = "sph-review-edge-case-hunter", "sph-review-acceptance-auditor"
_REGRESSION = "sph-review-regression-proof"
_CORRECT, _FIT = "sph-review-correctness-hunter", "sph-review-fit-auditor"


def test_start_round_roster_follows_the_lane(led: Ledger, mod: ModuleType) -> None:
    """The reviewers of a full and of a delta round come from the issue's lane — no flag."""
    led.monkeypatch.setattr(
        mod, "_task_axes", lambda issue: {"kind": "bug", "target": "product", "lane": "bug-product"}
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
def test_roster_table(mod: ModuleType, bug: bool) -> None:
    """The roster of every (lane column, mode, round)."""
    last = _REGRESSION if bug else _ACCEPT
    for n in (1, 2, 3, 6):
        assert mod._roster(bug, "full", n) == ([_EDGE, _CORRECT, _FIT, last] if n == 1 else [_EDGE, _CORRECT, last])
        assert mod._roster(bug, "delta", n) == [_EDGE, _CORRECT]
        assert mod._roster(bug, "check", n) == []  # a check round has no reviewer
    rosters = [mod._roster(bug, mode, n) for mode in ("full", "delta", "check") for n in (1, 2, 3)]
    assert {name for roster in rosters for name in roster} == {_EDGE, _CORRECT, _FIT, last}


@pytest.mark.parametrize(
    ("flag", "full"),
    [
        ("--bug-product", [_EDGE, _CORRECT, _FIT, _REGRESSION]),
        ("--no-bug-product", [_EDGE, _CORRECT, _FIT, _ACCEPT]),
    ],
)
def test_start_round_roster_flag_overrides_the_lane(led: Ledger, mod: ModuleType, flag: str, full: list[str]) -> None:
    def unread(issue: int) -> dict[str, str]:
        raise AssertionError("the labels are not read when the roster is chosen by hand")

    led.monkeypatch.setattr(mod, "_task_axes", unread)
    assert led.start(flag)["roster"] == full
    assert "lane" not in led.data()  # no lane recorded, the product rules apply


@pytest.mark.parametrize("labels", [None, ["kind:bug"]])
def test_start_round_fails_when_the_lane_cannot_be_read(led: Ledger, mod: ModuleType, labels: list[str] | None) -> None:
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
    led.monkeypatch.setattr(led.mod, "_task_axes", led.real["_task_axes"])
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
def synced(led: Ledger, mod: ModuleType) -> Ledger:
    """``led`` with the real ``_sync``, on a branch pushed to a bare ``origin``."""
    led.load(SYNCED)
    led.monkeypatch.setattr(mod, "_sync", led.real["_sync"])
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
def based(led: Ledger, mod: ModuleType) -> Ledger:
    """``synced``, with the PR's base on origin, which moved on after the branch left it; the branch deletes a file."""
    led.load(BASED)
    led.monkeypatch.setattr(mod, "_sync", led.real["_sync"])
    led.monkeypatch.setattr(mod, "_merge_base", led.real["_merge_base"])
    return led


def _input(led: Ledger, name: str) -> Path:
    return led.repo / INPUT_REL / name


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


def test_start_round_writes_no_round_when_the_pr_cannot_be_read(based: Ledger, mod: ModuleType) -> None:
    def refuse(ctx: Any, *args: str, stdin: str | None = None) -> str:
        raise mod.LedgerError(1, "gh pr view failed", detail="no PR")

    based.monkeypatch.setattr(mod, "_gh", refuse)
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
    led.monkeypatch.setattr(led.mod, "_merge_base", lambda ctx, head, branch: "0" * 40)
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
# Triage
# ---------------------------------------------------------------------------


def _empty_rounds(led: Ledger, count: int) -> None:
    """``count`` finished rounds without findings, each followed by a code push; ``led`` fresh."""
    if count:
        led.load({1: EMPTY_1, 2: EMPTY_2, 3: EMPTY_3}[count])


def _t_must_fix(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))


def _t_should_fix_round_2(led: Ledger) -> None:
    _empty_rounds(led, 1)
    led.start()
    led.add(_obj([_finding(severity="should-fix")]))


def _t_nice(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(severity="nice-to-have")]))


def _t_refuted(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(severity="should-fix", verdict="REFUTED")]))


def _t_needs_user(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding(needs_user=True, note="two fixes differ: A or B")]))


def _t_reopened_needs_user(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(_obj([_finding(kind="REOPENS", ref="F-001", needs_user=True)], [_check("F-001")]))


def _t_challenged(led: Ledger) -> None:
    led.load(USER_REJECTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")]))


def _t_challenged_follow_up(
    needs_user: bool, *, empty: int = 0, severity: str = "must-fix"
) -> Callable[[Ledger], None]:
    """A re-raise of a finding the user left for a follow-up (``set --followup``) after ``empty`` clean rounds."""

    def build(led: Ledger) -> None:
        if empty:
            _empty_rounds(led, empty)
            _candidate_round(led)
        else:
            led.load(CANDIDATE)
        _commit(led.repo, "a.py", "two\n")
        led.start()
        led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", severity=severity, needs_user=needs_user or None)]))

    return build


def _t_flip_flop(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001")], [_check("F-001")]))


def _t_needs_user_challenged(led: Ledger) -> None:
    led.load(USER_REJECTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", needs_user=True)]))


def _t_needs_user_flip_flop(led: Ledger) -> None:
    led.load(ACCEPTED_1)
    led.start()
    led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", needs_user=True)], [_check("F-001")]))


def _t_fallback(severity: str, round_n: int = 1) -> Callable[[Ledger], None]:
    """The verifier gave no answer in round ``round_n``: one finding recorded unverified."""

    def build(led: Ledger) -> None:
        _empty_rounds(led, round_n - 1)
        led.start()
        led.unverified(_entry("a title", severity=severity))

    return build


def _t_round_3(severity: str) -> Callable[[Ledger], None]:
    def build(led: Ledger) -> None:
        _empty_rounds(led, 2)
        led.start()
        led.add(_obj([_finding(severity=severity)]))

    return build


def _t_round_3_reopened_should_fix(led: Ledger) -> None:
    """A fix accepted by default, which nobody chose, is still missing."""
    _empty_rounds(led, 1)
    led.triaged(_obj([_finding(severity="should-fix")]))
    _commit(led.repo, "a.py", "fix\n")
    led.start()
    led.add(_obj([], [_check("F-001", "STILL-PRESENT")]))


def _t_round_3_refuted_should_fix(led: Ledger) -> None:
    _empty_rounds(led, 2)
    led.start()
    led.add(_obj([_finding(severity="should-fix", verdict="REFUTED")]))


def _t_needs_user_in(round_n: int, severity: str) -> Callable[[Ledger], None]:
    """A finding that carries a question (``needs_user``), reported in round ``round_n``."""

    def build(led: Ledger) -> None:
        _empty_rounds(led, round_n - 1)
        led.start()
        led.add(_obj([_finding(severity=severity, needs_user=True, note="two fixes differ: A or B")]))

    return build


def _t_flip_flop_in(round_n: int, severity: str) -> Callable[[Ledger], None]:
    """Round ``round_n`` undoes a finding accepted and fixed one round earlier: the new finding is the flip-flop."""

    def build(led: Ledger) -> None:
        if round_n == 2:
            led.load(ACCEPTED_1)
        else:
            led.load(BEFORE_3)
            _commit(led.repo, "a.py", "two\n")
        led.start()
        led.add(_obj([_finding(severity=severity, kind="FLIP-FLOP", ref="F-001")], [_check("F-001")]))

    return build


_SKIPPED = ("rejected", "default-skip", "default-skip: skip")
_FOLLOW_UP = ("rejected", "default-skip", "default-skip: follow-up")


def _t_grave_in(round_n: int, severity: str = "should-fix", **kw: Any) -> Callable[[Ledger], None]:
    """A ``PLAUSIBLE`` finding the verifier says would be must-fix if true, reported in round ``round_n``."""

    def build(led: Ledger) -> None:
        _empty_rounds(led, round_n - 1)
        led.start()
        led.add(_obj([{**_finding(severity=severity, verdict="PLAUSIBLE", **kw), "grave_if_true": True}]))

    return build


# case → (builder, finding ID, bucket, decision): decision is ("user", recommended) or (to, by, history note).
_TRIAGE_CASES: dict[str, tuple[Callable[[Ledger], None], str, str, tuple[str, ...]]] = {
    "must-fix": (_t_must_fix, "F-001", "Blocking", ("accepted", "auto", "auto: fix")),
    "should-fix-round-2": (_t_should_fix_round_2, "F-001", "Blocking", ("accepted", "auto", "auto: fix")),
    "nice-to-have": (_t_nice, "F-001", "Nice-to-have", _SKIPPED),
    "refuted": (_t_refuted, "F-001", "Dropped by verifier", ("rejected", "verifier", "verifier: skip")),
    "needs-user": (_t_needs_user, "F-001", "Discuss", ("user", "fix")),
    "reopened-needs-user": (_t_reopened_needs_user, "F-001", "Discuss", ("user", "fix")),
    "challenged": (_t_challenged, "F-001", "FLIP-FLOP", ("user", "skip")),
    "flip-flop": (_t_flip_flop, "F-002", "FLIP-FLOP", ("user", "skip")),
    # Still the user's (Discuss outranks FLIP-FLOP), but the recommended
    # option keeps the earlier decision, as for any flip-flop.
    "needs-user-outranks-flip-flop": (_t_needs_user_flip_flop, "F-002", "Discuss", ("user", "skip")),
    "needs-user-outranks-challenged": (_t_needs_user_challenged, "F-001", "Discuss", ("user", "skip")),
    # Keeping an earlier follow-up decision is "follow-up", not "skip".
    "challenged-follow-up": (_t_challenged_follow_up(False), "F-001", "FLIP-FLOP", ("user", "follow-up")),
    "needs-user-challenged-follow-up": (_t_challenged_follow_up(True), "F-001", "Discuss", ("user", "follow-up")),
    "fallback-must-fix": (_t_fallback("must-fix"), "F-001", "Unverified", ("user", "fix")),
    "fallback-should-fix": (_t_fallback("should-fix"), "F-001", "Unverified", ("user", "skip")),
    "fallback-nice-to-have": (_t_fallback("nice-to-have"), "F-001", "Nice-to-have", _SKIPPED),
    "round-3-should-fix-new": (_t_round_3("should-fix"), "F-001", "Late should-fix", _FOLLOW_UP),
    "round-3-should-fix-reopened": (_t_round_3_reopened_should_fix, "F-001", "Late should-fix", _FOLLOW_UP),
    "round-3-must-fix": (_t_round_3("must-fix"), "F-001", "Blocking", ("accepted", "auto", "auto: fix")),
    "round-3-refuted-should-fix": (
        _t_round_3_refuted_should_fix,
        "F-001",
        "Dropped by verifier",
        ("rejected", "verifier", "verifier: skip"),
    ),
    # A question, a flip-flop, a challenge or an unverified round reaches the user
    # only for a must-fix, or for a should-fix in rounds 1 and 2; a nice-to-have that
    # carries a question is never asked, at any round — it is skipped by default.
    "needs-user-nice-to-have": (_t_needs_user_in(1, "nice-to-have"), "F-001", "Nice-to-have", _SKIPPED),
    "round-2-needs-user-should-fix": (_t_needs_user_in(2, "should-fix"), "F-001", "Discuss", ("user", "fix")),
    "round-3-needs-user-must-fix": (_t_needs_user_in(3, "must-fix"), "F-001", "Discuss", ("user", "fix")),
    "flip-flop-nice-to-have": (_t_flip_flop_in(2, "nice-to-have"), "F-002", "Nice-to-have", _SKIPPED),
    "round-2-flip-flop-should-fix": (_t_flip_flop_in(2, "should-fix"), "F-002", "FLIP-FLOP", ("user", "skip")),
    "round-3-flip-flop-must-fix": (_t_flip_flop_in(3, "must-fix"), "F-002", "FLIP-FLOP", ("user", "skip")),
    "round-3-fallback-must-fix": (_t_fallback("must-fix", 3), "F-001", "Unverified", ("user", "fix")),
    # A grave finding that cannot be proven goes to the user at any round — it is neither fixed by
    # default (rounds 1-2) nor skipped as a late should-fix (round 3 on).
    "grave-if-true-round-1": (_t_grave_in(1), "F-001", "Grave if true", ("user", "fix")),
    "grave-if-true-round-3": (_t_grave_in(3), "F-001", "Grave if true", ("user", "fix")),
    "grave-if-true-round-1-with-a-question": (_t_grave_in(1, needs_user=True), "F-001", "Discuss", ("user", "fix")),
    # A nice-to-have question is no longer asked, but grave if true it still reaches the user.
    "grave-if-true-round-1-nice-to-have-with-a-question": (
        _t_grave_in(1, severity="nice-to-have", needs_user=True),
        "F-001",
        "Grave if true",
        ("user", "fix"),
    ),
}


@pytest.mark.parametrize("case", sorted(_TRIAGE_CASES))
def test_triage_buckets(led: Ledger, case: str) -> None:
    """The first match wins: one case per bucket and per outranking pair."""
    build, fid, bucket, decision = _TRIAGE_CASES[case]
    build(led)
    out = led.recorded  # ``add`` does what ``triage`` does
    assert out["round"] == led.data()["rounds"][-1]["n"]
    f = led.finding(fid)
    if decision[0] == "user":
        assert out["applied"] == []
        assert out["user"] == [
            {
                "id": fid,
                "bucket": bucket,
                "severity": f["severity"],
                "title": "a title",
                "note": f["note"],
                "verdict": f["verdict"],
                "recommended": decision[1],
                "where": f["where"],
            }
        ]
        assert (f["state"], out["next"]) == ("open", None)
        assert led.ok("triage") == {key: out[key] for key in ("round", "applied", "user", "settled", "next")}
        return
    to, by, note = decision
    assert out["applied"] == [{"id": fid, "bucket": bucket, "to": to, "by": by}]
    assert (out["user"], out["settled"]) == ([], [])
    assert (f["state"], f["decided_round"]) == (to, out["round"])
    assert f["rejected_by"] == (by if to == "rejected" else None)
    assert f["history"][-1]["note"] == note


def test_triage_mixed_round_decides_only_the_automatic_buckets(led: Ledger) -> None:
    led.start()
    out = led.add(
        _obj(
            [
                _finding("C-1"),
                _finding("C-2", needs_user=True),
                _finding("C-3", severity="nice-to-have"),
                _finding("C-4", severity="should-fix", verdict="REFUTED"),
            ]
        )
    )
    assert [(a["id"], a["bucket"]) for a in out["applied"]] == [
        ("F-001", "Blocking"),
        ("F-003", "Nice-to-have"),
        ("F-004", "Dropped by verifier"),
    ]
    assert [u["id"] for u in out["user"]] == ["F-002"]
    assert led.fail("close-round")["open"] == ["F-002"]
    led.set("F-002", "rejected", "user")  # the user's "skip"
    led.ok("close-round")


def test_triage_idempotent(led: Ledger) -> None:
    led.start()
    first = led.add(_obj([_finding("C-1"), _finding("C-2", needs_user=True)]))
    saved = led.path.read_text(encoding="utf-8")
    again = led.ok("triage")
    assert led.path.read_text(encoding="utf-8") == saved
    assert again == {"round": 1, "applied": [], "user": first["user"], "settled": [], "next": None}
    led.set("F-002", "accepted")
    led.commit_ledger()
    committed = led.path.read_text(encoding="utf-8")
    out = led.ok("triage")  # a finished round: nothing to do
    assert (out["applied"], out["user"], out["next"]["action"]) == ([], [], "fix-then-review")
    assert led.path.read_text(encoding="utf-8") == committed
    assert _git(led.repo, "status", "--porcelain") == ""


def test_triage_requires_added_round(led: Ledger) -> None:
    assert "triage" in led.fail("triage")["error"]  # no round at all
    assert not led.path.exists()
    led.start()
    before = led.path.read_text(encoding="utf-8")
    led.fail("triage")  # started, not added
    assert led.path.read_text(encoding="utf-8") == before


def test_triage_decides_a_committed_unfinished_round(led: Ledger) -> None:
    """next-round rule 4 routes a committed round with open findings here."""
    led.start()
    led.add(_obj([_asked()]))
    data = led.data()
    data["findings"][0]["needs_user"] = False  # as recorded by a harness whose ``add`` applied no default
    led.write(data)
    led.commit_ledger()
    assert led.next()["action"] == "triage"
    assert led.ok("triage")["applied"][0]["to"] == "accepted"
    assert led.next()["action"] == "fix-then-review"


# ---------------------------------------------------------------------------
# next-round
# ---------------------------------------------------------------------------


def _loaded(state: State) -> Callable[[Ledger], None]:
    def load(led: Ledger) -> None:
        led.load(state)

    return load


def _n_no_ledger(led: Ledger) -> None:
    pass


def _n_started_not_added(led: Ledger) -> None:
    led.start()


def _n_open(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked()]))


def _n_decided_uncommitted(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted")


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
    import review_ledger  # type: ignore[import-not-found]

    led.load(ROUNDS_4)
    led.ok("cap", "--decision", "finish", "--note", "orchestrator's answer: finish — the epic leaves it out")
    summary = review_ledger._summary(led.data(), [])
    assert "Stopped by the orchestrator at round 4: finish — the epic leaves it out." in summary
    assert "by the user" not in summary
    assert "user" not in led.next()["reason"]


def test_a_round_that_the_orchestrator_grants_says_so(led: Ledger) -> None:
    """Its answer is kept with its reason, in the ledger and in the PR comment."""
    import review_ledger  # type: ignore[import-not-found]

    led.load(ROUNDS_4)
    note = "orchestrator's answer: one more round — the epic asks for it"
    assert led.ok("cap", "--decision", "extend", "--note", note)["max_review_rounds"] == 5
    assert led.data()["extensions"] == [{"round": 4, "note": note}]
    summary = review_ledger._summary(led.data(), [])
    assert (
        "One more round after round 4, granted by the orchestrator: one more round — the epic asks for it." in summary
    )


def test_a_last_fix_that_the_orchestrator_leaves_unreviewed_says_so(led: Ledger) -> None:
    """The end of a factory task's loop, answered by the orchestrator."""
    import review_ledger  # type: ignore[import-not-found]

    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    _unchecked_round(led)
    note = "orchestrator's answer: fix, no further review — only a wording"
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001", "--note", note)
    summary = review_ledger._summary(led.data(), [])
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


# ---------------------------------------------------------------------------
# Follow-ups: `followups` lists what the loop leaves behind, `followup` files
# a group as one linked issue or drops it, `finish` ends the loop
# ---------------------------------------------------------------------------

STORY_REL = SAMPLE_NAMES.story_path(ISSUE)
_D1 = "- D-1 — Retry on timeout — the poller in a.py:10 never retries. Free."
_D2 = f"- D-2 — Fix the lock — b.py:3 races. Blocked by #{ISSUE}."
_BODY = "## Why this exists\n\nIt races.\n\n## Scope\n\nThe lock.\n\n## Done when\n\nIt does not."


def _story(led: Ledger, *entries: str) -> None:
    """The story with ``entries`` under ``### Found during implementation``; untracked."""
    text = (
        "# SMP-7\n\n## Follow-ups\n\n- a planner's follow-up, not the implement agent's\n\n"
        "### Found during implementation\n\n" + "\n".join(entries) + "\n\n## Adversarial Review Notes\n\n"
        "- D-9 — Outside — not in the section. Free.\n"
    )
    path = led.repo / STORY_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _fu(led: Ledger) -> dict[str, Any]:
    return led.ok("followups")


def _keys(out: dict[str, Any]) -> list[str]:
    return [c["key"] for c in out["candidates"]]


def _cand(out: dict[str, Any], key: str) -> dict[str, Any]:
    return next(c for c in out["candidates"] if c["key"] == key)


def _drop(led: Ledger, keys: str, reason: str = "not yet") -> dict[str, Any]:
    return led.ok("followup", "--keys", keys, "--drop", reason)


@pytest.fixture
def issues(led: Ledger) -> FakeGitHub:
    """GitHub with the task's issue, for ``followup``: the next issue filed is 101."""
    utils = importlib.import_module("utils")
    real = utils.run

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return led.github(cmd, **kwargs) if cmd[0] == "gh" else real(cmd, **kwargs)

    led.monkeypatch.setattr(utils, "run", run)
    led.github.add(ISSUE)
    led.github.only |= {"bulk", "read", "id", "post", "create"}
    return led.github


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


def _file(led: Ledger, keys: str, title: str = "Fix the lock", *extra: str, kind: str = "bug") -> dict[str, Any]:
    return led.ok("followup", "--keys", keys, "--title", title, "--kind", kind, *extra, stdin=_BODY)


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


# -- finish -------------------------------------------------------------------------


def _pushes(led: Ledger) -> list[str]:
    """Stand in for ``git push`` and return the list its calls are recorded in."""
    pushed: list[str] = []
    led.monkeypatch.setattr(led.mod, "_push", lambda ctx: pushed.append(_head(led.repo)))
    return pushed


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


# ---------------------------------------------------------------------------
# The convergence brakes: check rounds, the cap, a late round without a
# must-fix, and the replay of a long loop
# ---------------------------------------------------------------------------

# A long loop of an invented project: 8 rounds, 35 findings, no must-fix. It holds what the replay reads, no more.
LONG_LOOP_LEDGER = HARNESS_TESTS / "data" / "long-loop.review_ledger.json"
_DOC = "docs/x.md"
_TEMPLATE = "SPHarness/scripts/agent_templates/x.md.j2"
_PINNING_TEST = "SPHarness/tests/agents/test_x.py"


def _before_round(led: Ledger, n: int) -> str:
    """Finished rounds 1 … ``n - 1``; the last one accepts a ``must-fix``. Its head."""
    led.load({2: FIX_PENDING, 3: BEFORE_3}[n])
    return str(led.data()["rounds"][-1]["head"])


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
def test_a_changed_path_is_text_or_code(mod: ModuleType, path: str, text: bool) -> None:
    assert mod._is_text(path) is text


def test_the_changed_paths_are_read_as_git_names_them(led: Ledger, mod: ModuleType) -> None:
    """A path that git would quote, the ledger left out, a file moved out of the code."""
    ctx = mod._Ctx(led.repo, ISSUE, PROTECTED)

    def paths(base: str) -> tuple[str, ...]:
        return tuple(mod._own_changes(ctx, base, _head(led.repo), None).paths)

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


PROTECTED = frozenset({"main", "master", SAMPLE_BASE})


def test_the_loop_refuses_the_default_branch(led: Ledger, mod: ModuleType) -> None:
    """The loop commits and pushes its branch: it never runs on `main`."""
    _git(led.repo, "checkout", "-q", "-b", "main")
    with pytest.raises(mod.LedgerError) as exc:
        mod._branch(mod._Ctx(led.repo, ISSUE, PROTECTED))
    assert exc.value.code == 1
    assert "main" in exc.value.payload["error"]


@pytest.mark.parametrize("branch", ["master", "beta-test"])
def test_the_loop_refuses_every_protected_branch(led: Ledger, mod: ModuleType, branch: str) -> None:
    """``main``, ``master`` and the setting's base (``beta-test`` here)."""
    _git(led.repo, "checkout", "-q", "-b", branch)
    with pytest.raises(mod.LedgerError) as exc:
        mod._branch(mod._Ctx(led.repo, ISSUE, protected=frozenset({"main", "master", "beta-test"})))
    assert branch in exc.value.payload["error"]


@pytest.mark.real_task_base
def test_the_main_reads_the_setting(
    led: Ledger, mod: ModuleType, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ledger's main protects the setting of the main checkout."""
    from SPHarness.tests.conftest import write_settings

    write_settings(led.repo, {"base_branch": "beta-test"})
    monkeypatch.setitem(mod._COMMANDS, "show", lambda ctx, args: {"protected": sorted(ctx.protected)})
    assert mod.main(["show", "--issue", str(ISSUE), "--root", str(led.repo)]) == 0
    assert json.loads(capsys.readouterr().out) == {"protected": ["beta-test", "main", "master"]}


# ---------------------------------------------------------------------------
# Another prefix names the ledger and its commits
# ---------------------------------------------------------------------------


@pytest.mark.real_task_names
def test_another_prefix_names_the_ledger_and_its_commits(
    mod: ModuleType, _repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from SPHarness.tests.test_task_names import leaked_prefixes

    _git(_repo, "checkout", "-q", "-b", "ZZ_7")
    _commit(_repo, ".sph/settings.json", json.dumps({"project_prefix": "ZZ"}))
    monkeypatch.chdir(_repo.parent)  # --root names the repository, not the current directory
    led = Ledger(mod, _repo, capsys, monkeypatch)
    started = led.start()
    led.add(_obj([]))
    led.ok("close-round")
    assert (_repo / "docs" / "stories" / "ZZ-7.review_ledger.json").is_file()
    assert not (_repo / LEDGER_REL).exists()
    assert _git(_repo, "log", "-1", "--format=%s").startswith("ZZ-7:")
    assert leaked_prefixes(json.dumps(started)) == []


# ---------------------------------------------------------------------------
# The lane in the ledger, and the factory code-review loop
# ---------------------------------------------------------------------------

_FACTORY = {"kind": "feature", "target": "factory", "lane": "feature-factory"}


def _factory(led: Ledger) -> None:
    """The task is a factory one: round 1 reads it from the labels and records it."""
    led.monkeypatch.setattr(led.mod, "_task_axes", lambda issue: dict(_FACTORY))


def _labels_unread(led: Ledger) -> None:
    def unread(issue: int) -> dict[str, str]:
        raise AssertionError("the labels are read once, at round 1")

    led.monkeypatch.setattr(led.mod, "_task_axes", unread)


def _f_should_fix_round_1(led: Ledger) -> None:
    """Factory round 1 accepted a should-fix only."""
    _factory(led)
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("accepted", None)})


def _f_must_fix_round_1(led: Ledger, *should: str) -> None:
    """Factory round 1 accepted a must-fix (and the should-fix ``should`` keys), then the fix is committed."""
    _factory(led)
    findings = [_finding()] + [_finding(key, severity="should-fix") for key in should]
    decisions = {f"F-{i:03d}": ("accepted", None) for i in range(1, len(findings) + 1)}
    led.round(_obj(findings), decisions)
    _commit(led.repo, "a.py", "the fix\n")


def test_start_round_records_the_lane_at_round_1(led: Ledger) -> None:
    """The lane is read from the labels once, and recorded."""
    _factory(led)
    led.start()
    assert led.data()["lane"] == "feature-factory"
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted")
    led.ok("close-round")
    _commit(led.repo, "a.py", "fix\n")
    _labels_unread(led)
    assert led.start()["roster"] == []  # round 2 reads the recorded lane: a factory check round


def test_a_ledger_without_a_lane_runs_the_product_loop(led: Ledger) -> None:
    """An in-flight ledger (no ``lane``) keeps today's loop, its roster read from the labels."""
    _factory(led)
    led.round(_obj([_finding(severity="should-fix")]), {"F-001": ("accepted", None)})
    data = led.data()
    del data["lane"]
    led.write(data)
    led.commit_ledger()
    assert led.next()["action"] == "fix-then-review"
    _commit(led.repo, "a.py", "fix\n")
    out = led.start()
    assert (out["mode"], out["roster"]) == ("full", [_EDGE, _CORRECT, _ACCEPT])
    assert "lane" not in led.data()


def test_factory_round_1_with_should_fix_only_ends_with_an_unreviewed_fix(led: Ledger, issues: FakeGitHub) -> None:
    """``fix-then-finish``, then ``cap --decision fixed``, then done; no follow-up candidate."""
    led.load(F_SHOULD_FIX)
    out = led.next()
    assert (out["action"], out["fix"], out["max"]) == ("fix-then-finish", ["F-001"], 2)
    assert [f["id"] for f in out["findings"]] == ["F-001"]
    _commit(led.repo, "a.py", "the fix\n")
    assert led.next()["action"] == "fix-then-finish"  # a committed fix opens no round
    out = led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    head = _git(led.repo, "log", "-1", "--format=%H", "--", "a.py").strip()
    assert out["closed"] == {"round": 1, "note": None, "decision": "fixed", "head": head}
    assert out["next"]["action"] == led.next()["action"] == "done"
    assert _fu(led)["candidates"] == []
    pushed = _pushes(led)
    led.ok("finish")
    assert pushed and "not reviewed" in led.comments[0]["body"].splitlines()[2]


def test_factory_round_1_must_fix_leads_to_a_check_round(led: Ledger) -> None:
    """Round 2 is a check round (no reviewer), whatever the fix touched."""
    led.load(F_MUST_FIX)
    assert led.next()["action"] == "review"
    out = led.start()
    assert (out["round"], out["mode"], out["roster"], out["brief"]) == (2, "check", [], None)
    assert out["reason"]


def test_factory_fix_without_a_commit_is_a_check_round(led: Ledger) -> None:
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    assert led.next()["action"] == "fix-then-review"
    out = led.start("--fixed-no-commit")
    assert (out["round"], out["mode"], out["roster"]) == (2, "check", [])


def test_factory_round_2_resolved_is_done(led: Ledger) -> None:
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001")]))
    assert led.next()["action"] == "done"


def test_factory_round_2_still_present_must_fix_asks_the_cap(led: Ledger) -> None:
    """The choice is "fix, no further review" or "leave as a follow-up"; never a round 3."""
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    out = led.next()
    assert (out["action"], out["reason"], out["max"], out["fix"]) == ("ask-user", "cap", 2, ["F-001"])
    question = out["question"]
    assert question["text"] == "Round 2 is the last review of a factory task: F-001 (a title) still to fix."
    assert [o["label"] for o in question["options"]] == ["fix, no further review", "leave as a follow-up"]
    assert "cap --issue 7 --decision fixed --fixed F-001" in question["options"][0]["then"]
    assert "cap --issue 7 --decision finish" in question["options"][1]["then"]
    assert "factory" in led.fail("cap", "--decision", "extend")["error"]
    _commit(led.repo, "a.py", "fixed again\n")
    assert led.next()["action"] == "ask-user"  # no review of the late fix
    led.ok("cap", "--decision", "fixed", "--fixed", "F-001")
    assert led.next()["action"] == "done"
    assert _fu(led)["candidates"] == []


def test_factory_cap_left_as_a_follow_up(led: Ledger) -> None:
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    led.ok("cap", "--decision", "finish")
    assert led.next()["action"] == "done"
    assert [(c["key"], c["why"]) for c in _fu(led)["candidates"]] == [("F-001", "unfixed-at-stop")]


def test_factory_round_2_still_present_should_fix_is_fixed_then_finished(led: Ledger) -> None:
    """A should-fix left after the check is fixed with no further review."""
    _f_must_fix_round_1(led, "C-2")
    led.round(
        _obj([], [_check("F-001"), _check("F-002", "STILL-PRESENT")]),
        {"F-002": ("accepted", None)},
    )
    out = led.next()
    assert (out["action"], out["fix"]) == ("fix-then-finish", ["F-002"])


@pytest.mark.parametrize(("answer", "candidates"), [("fixed --fixed F-001", []), ("finish", ["F-001"])])
def test_factory_unverified_check_asks_without_a_rerun(led: Ledger, answer: str, candidates: list[str]) -> None:
    led.load(F_MUST_FIX)
    _unchecked_round(led)
    out = led.next()
    assert (out["action"], out["reason"], out["unchecked"]) == ("ask-user", "unverified", ["F-001"])
    labels = [o["label"] for o in out["question"]["options"]]
    assert labels == ["fix, no further review", "leave as a follow-up"]
    assert "cap --issue 7 --decision fixed" in out["question"]["options"][0]["then"]
    led.ok("cap", "--decision", *answer.split())
    assert led.next()["action"] == "done"
    assert [c["key"] for c in _fu(led)["candidates"]] == candidates


def test_factory_code_after_a_clean_round_is_done(led: Ledger) -> None:
    """CI judges code committed after the last review."""
    _factory(led)
    led.round(_obj())
    _commit(led.repo, "a.py", "landed after the review\n")
    assert led.next()["action"] == "done"


def test_factory_refuses_a_round_2_without_a_must_fix(led: Ledger) -> None:
    led.load(F_SHOULD_FIX)
    _commit(led.repo, "a.py", "the fix\n")
    before = led.path.read_bytes()
    err = led.fail("start-round")
    assert "must-fix" in err["error"] and err["hint"]
    assert led.path.read_bytes() == before


def test_factory_refuses_a_round_3(led: Ledger) -> None:
    led.load(F_MUST_FIX)
    led.round(_obj([], [_check("F-001")]))
    _commit(led.repo, "a.py", "more\n")
    err = led.fail("start-round")
    assert "round 3" in err["error"] and err["hint"]


def test_cap_fixed_is_refused_in_a_product_lane(led: Ledger) -> None:
    led.load(FIX_PENDING)
    before = led.path.read_bytes()
    assert "factory" in led.fail("cap", "--decision", "fixed")["error"]
    assert led.path.read_bytes() == before


def test_cap_fixed_is_refused_on_a_dirty_worktree(led: Ledger) -> None:
    led.load(F_SHOULD_FIX)
    (led.repo / "a.py").write_text("half a fix\n", encoding="utf-8")
    before = led.path.read_bytes()
    assert led.fail("cap", "--decision", "fixed")["files"] == ["a.py"]
    assert led.path.read_bytes() == before


def test_factory_cap_requires_its_question(led: Ledger) -> None:
    """``fixed`` answers fix-then-finish or a question."""
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})  # fix-then-review: round 2 is due
    assert led.fail("cap", "--decision", "fixed")["action"] == "fix-then-review"


# ---------------------------------------------------------------------------
# The settled list: what the verifier settled without asking, and
# the user's change of one until the merge
# ---------------------------------------------------------------------------

_CHOICE = "(a) narrow the code, rather than (b) reword the contract"


def _settled(key: str = "C-1", severity: str = "should-fix", **kw: Any) -> dict[str, Any]:
    return _finding(key, severity=severity, settled=True, note=kw.pop("note", _CHOICE), **kw)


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


def _unfixed(led: Ledger) -> list[str]:
    """The keys of the candidates, each one accepted and not fixed when the loop was stopped."""
    candidates = _fu(led)["candidates"]
    assert {c["why"] for c in candidates} <= {"unfixed-at-stop"}
    return [c["key"] for c in candidates]


def _still_to_fix(led: Ledger) -> str:
    """What the question of ``next-round`` calls still to fix: its text up to these words, or nothing."""
    before, found, _ = led.next()["question"]["text"].partition(" still to fix")
    return str(before) if found else ""


def test_a_stop_records_as_done_what_the_agent_said_it_fixed(led: Ledger) -> None:
    """One commit fixes the finding that the user changed and a breach accepted before it: neither is left behind, nor
    kept as a principle broken. The third finding, never named, is still offered, whatever was committed."""
    _empty_rounds(led, 3)
    findings = [_finding(), _finding("C-2", title="other"), _breach(key="C-3")]
    led.round(_obj(findings), {"F-001": ("rejected", "user"), "F-002": ("accepted", None), "F-003": ("accepted", None)})
    led.set("F-001", "accepted")
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-003")
    to_fix = _still_to_fix(led)
    assert "F-002" in to_fix and "F-001" not in to_fix and "F-003" not in to_fix
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-002"]


def test_a_fix_committed_during_the_triage_is_done_at_the_stop(led: Ledger) -> None:
    """The user turns two skips into fixes before the round is closed, and the fixes are committed before it too."""
    _empty_rounds(led, 3)
    led.start()
    led.add(_obj([_finding(), _breach(key="C-2")]))
    for fid in ("F-001", "F-002"):
        led.set(fid, "rejected", "user")
        led.set(fid, "accepted")
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-002")
    assert _still_to_fix(led) == ""
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == []


def test_a_change_that_nobody_fixed_is_left_behind_by_the_stop(led: Ledger) -> None:
    """Something else was committed before the user's change: it is no fix of it."""
    _empty_rounds(led, 3)
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted", note="(a) narrow the code")
    led.ok("close-round")
    _commit(led.repo, "b.py", "something else\n")
    led.set("F-001", "accepted", note="(b) reword the contract")
    led.ok("close-round")
    assert "F-001" in _still_to_fix(led)
    led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_a_change_on_a_closed_loop_is_done_only_when_named(led: Ledger) -> None:
    """The user's change alone fixes nothing; the fix, once named, holds for the others that the stop left too."""
    _empty_rounds(led, 3)
    both = [_finding(), _finding("C-2", title="other")]
    led.round(_obj(both), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    led.ok("cap", "--decision", "finish")
    led.set("F-001", "accepted", note="(b) reword the contract")
    led.ok("close-round")
    assert _unfixed(led) == ["F-001", "F-002"]
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001,F-002")
    assert _unfixed(led) == []


def test_a_factory_stop_leaves_only_what_was_not_fixed(led: Ledger) -> None:
    """The same rule after the last review of a factory task."""
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "half of it\n")
    second = _obj([_breach()], [_check("F-001", "STILL-PRESENT")])
    led.round(second, {"F-001": ("accepted", None), "F-002": ("rejected", "user")})
    led.set("F-002", "accepted")
    _commit(led.repo, "a.py", "the breach is gone\n")
    led.ok("close-round", "--fixed", "F-002")
    to_fix = _still_to_fix(led)
    assert "F-001" in to_fix and "F-002" not in to_fix
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_a_factory_loop_with_nothing_left_to_fix_ends_without_a_question(led: Ledger) -> None:
    """The user's change of the must-fix still there is fixed and named: there is nothing to choose. The loop ends as
    after any last fix, and the pull request's comment says that it was not reviewed."""
    _pushes(led)
    _factory(led)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "half of it\n")
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    step = led.next()
    assert (step["action"], step["findings"]) == ("fix-then-finish", []) and "question" not in step
    led.ok("cap", "--decision", "fixed")
    assert led.ok("finish")["comment"] == "posted"
    assert "were not reviewed" in led.comments[0]["body"]


def _unverified_factory_round_2(led: Ledger, *named: str) -> None:
    """Round 1 of a factory loop accepted a must-fix and a breach, both fixed in one commit, those ``named`` recorded;
    the verifier then gave no answer in round 2, the last one."""
    _factory(led)
    led.round(_obj([_finding(), _breach(key="C-2")]), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    _commit(led.repo, "a.py", "the fixes\n")
    if named:
        led.ok("close-round", "--fixed", ",".join(named))
    led.start()
    led.unverified()
    led.ok("close-round")


def _unverified_product_round_4(led: Ledger, *named: str) -> None:
    """The same in a product loop, at its last round."""
    _empty_rounds(led, 2)
    led.round(_obj([_finding(), _breach(key="C-2")]), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    _commit(led.repo, "a.py", "the fixes\n")
    if named:
        led.ok("close-round", "--fixed", ",".join(named))
    led.start()
    led.unverified()
    led.ok("close-round")


@pytest.mark.parametrize("when", ["before the round", "after the round"])
@pytest.mark.parametrize("factory", [True, False], ids=["factory", "product"])
def test_a_fix_named_holds_until_a_check_finds_it_missing(led: Ledger, factory: bool, when: str) -> None:
    """A round that checked nothing does not undo the name given before it, and a fix of the round before can still be
    named after it: nothing is left behind, and no breach is kept."""
    both = ("F-001", "F-002")
    play = _unverified_factory_round_2 if factory else _unverified_product_round_4
    play(led, *(both if when == "before the round" else ()))
    if when == "after the round":
        led.ok("close-round", "--fixed", ",".join(both))
    if factory:
        assert led.next()["action"] == "fix-then-finish"
        led.ok("cap", "--decision", "fixed")
    else:
        assert "hint" not in led.next()
        assert _stop(led)["label"] == "stop the review"
        assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == []


def test_a_product_stop_leaves_the_unchecked_findings_that_nobody_named(led: Ledger) -> None:
    """The last round checked nothing: a finding of the round before counts as fixed only when it was named. The answer
    first asks for the names, then its question and its stop say what is left."""
    _unverified_product_round_4(led)
    assert "--fixed" in led.next()["hint"]
    assert (
        _stop(led)["label"] == "stop the review: keep F-002, a principle knowingly broken; leave F-001 as a follow-up"
    )
    led.ok("close-round", "--fixed", "F-002")
    assert _stop(led)["label"] == "stop the review: leave F-001 as a follow-up"
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_the_cap_question_of_a_product_loop_names_the_unchecked_findings(led: Ledger) -> None:
    """The last round checked nothing and left a new finding to fix: a breach of the round before is not hidden."""
    _empty_rounds(led, 2)
    led.round(_obj([_breach()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "something else\n")
    led.start()
    led.unverified(_entry("new", severity="must-fix"))
    led.set("F-002", "accepted")
    led.ok("close-round")
    step = led.next()
    assert (step["reason"], [f["id"] for f in step["findings"]]) == ("cap", ["F-002", "F-001"])
    assert "F-002" in _still_to_fix(led) and "F-001" not in _still_to_fix(led)
    assert "F-001" in step["question"]["text"]
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-001"]
    assert _unfixed(led) == ["F-002"]


def test_a_fix_named_that_did_not_land_is_to_fix_again(led: Ledger) -> None:
    _empty_rounds(led, 2)
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "half of it\n")
    led.ok("close-round", "--fixed", "F-001")
    led.round(_obj([], [_check("F-001", "STILL-PRESENT")]), {"F-001": ("accepted", None)})
    assert "F-001" in _still_to_fix(led)
    led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]


def test_a_factory_stop_names_the_unchecked_findings_that_it_leaves(led: Ledger) -> None:
    """The last round checked nothing, then one finding was changed and its fix named: the question also names the
    other, a breach, before the user keeps it."""
    _unverified_factory_round_2(led)
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    step = led.next()
    assert [f["id"] for f in step["findings"]] == ["F-001", "F-002"]
    assert "F-002" in _still_to_fix(led) and "F-001" not in _still_to_fix(led)
    assert "verifier did not run in round 2" in step["question"]["text"]
    assert step["question"]["options"][0]["label"] == "fix, no further review"
    assert "keep" in _stop(led)["label"]
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-002"]


def _aside_then_fixed(led: Ledger, second: dict[str, Any], *, changed: bool) -> None:
    """Round 1 of a factory loop accepts a must-fix and ``second``, and the user skips a third finding. The must-fix
    alone is fixed; the verifier gives no answer in round 2. The user may then turn the skipped one into a fix
    (``changed``), which is made. What is fixed is named."""
    _factory(led)
    skipped = _finding("C-3", severity="should-fix", title="skipped")
    decisions = {"F-001": ("accepted", None), "F-002": ("accepted", None), "F-003": ("rejected", "user")}
    led.round(_obj([_finding(), second, skipped]), decisions)
    _commit(led.repo, "a.py", "the must-fix\n")
    _unchecked_round(led)
    if changed:
        led.set("F-003", "accepted")
        _commit(led.repo, "b.py", "the skipped one\n")
    led.ok("close-round", "--fixed", "F-001,F-003" if changed else "F-001")


def test_a_factory_loop_never_closes_an_unchecked_breach_unasked(led: Ledger) -> None:
    """A breach that nobody fixed nor checked is asked about, whatever the last round accepted."""
    _aside_then_fixed(led, _breach(key="C-2"), changed=True)
    assert led.next()["action"] == "ask-user"
    to_fix = _still_to_fix(led)
    assert "F-002" in to_fix and "F-001" not in to_fix and "F-003" not in to_fix
    assert led.ok("cap", "--decision", "finish")["kept"] == ["F-002"]
    assert _unfixed(led) == []


@pytest.mark.parametrize("changed", [True, False], ids=["another one changed", "nothing changed"])
def test_a_should_fix_left_aside_is_fixed_and_named_before_the_end(led: Ledger, changed: bool) -> None:
    """A should-fix that nobody fixed nor checked asks nothing: the agent fixes it, the loop does not end before it is
    named, and the pull request's comment says that no review read it."""
    _pushes(led)
    _aside_then_fixed(led, _finding("C-2", severity="should-fix", title="aside"), changed=changed)
    step = led.next()
    assert (step["action"], [f["id"] for f in step["findings"]]) == ("fix-then-finish", ["F-002"])
    assert "close-round --issue 7 --fixed" in step["hint"]
    before = led.path.read_bytes()
    out = led.fail("cap", "--decision", "fixed")
    assert out["left"] == [{"id": "F-002", "title": "aside"}] and "--fixed" in out["hint"]
    assert led.path.read_bytes() == before
    _commit(led.repo, "a.py", "the one left aside\n")
    # A session that resumes here names it as a late fix, which the last round's head tells from an earlier one.
    hint = led.next()["hint"]
    assert led.data()["rounds"][-1]["head"][:12] in hint and "--fixed-late" in hint
    led.ok("cap", "--decision", "fixed", "--fixed", "F-002")
    assert _unfixed(led) == []
    led.ok("finish")
    (line,) = [line for line in led.comments[0]["body"].splitlines() if "were not reviewed" in line]
    assert "F-002 (aside)" in line and "F-001" not in line and "F-003" not in line
    led.set("F-002", "accepted", note="(b) the other way")  # to be fixed again: it is no longer called fixed
    assert "F-002 (aside)" not in led.mod._summary(led.data(), [])


@pytest.mark.parametrize(
    ("answer", "refusal"),
    [
        ("fixed --fixed F-001", {"left": [{"id": "F-002", "title": "other"}]}),
        ("fixed --fixed F-001,F-002,F-003", {"wrong": ["F-003"]}),
        ("fixed --fixed F-001,F-002,F-009", {"wrong": ["F-009"]}),
        ("extend --fixed F-001,F-002", {}),
    ],
    ids=["one forgotten", "one skipped", "one unknown", "another decision"],
)
def test_a_factory_loop_refuses_an_end_that_it_cannot_record(led: Ledger, answer: str, refusal: dict[str, Any]) -> None:
    """Every accepted finding is named, and nothing else is: a refusal leaves the ledger as it was."""
    _factory(led)
    findings = [
        _finding(f"C-{i}", severity="should-fix", title=t) for i, t in enumerate(("one", "other", "skipped"), 1)
    ]
    decisions = {"F-001": ("accepted", None), "F-002": ("accepted", None), "F-003": ("rejected", "user")}
    led.round(_obj(findings), decisions)
    _commit(led.repo, "a.py", "the fixes\n")
    before = led.path.read_bytes()
    out = led.fail("cap", "--decision", *answer.split())
    assert {key: out[key] for key in refusal} == refusal
    assert ("--fixed" in out["error"]) is ("left" not in refusal)
    assert led.path.read_bytes() == before


def test_a_factory_loop_asks_for_the_names_of_its_fixes(led: Ledger) -> None:
    """Both fixes are committed and no review checked them: the answer first asks for their names, and once they are
    given, the loop ends with no question, and no name given twice."""
    _unverified_factory_round_2(led)
    assert "--fixed" in led.next()["hint"]
    led.ok("close-round", "--fixed", "F-001,F-002")
    step = led.next()
    assert (step["action"], step["findings"]) == ("fix-then-finish", [])
    assert "hint" not in step and "question" not in step
    led.ok("cap", "--decision", "fixed")
    assert led.next()["action"] == "done"


def test_a_late_fix_is_recorded_while_another_finding_is_left(led: Ledger) -> None:
    """After a last round that checked nothing, the breach alone is fixed, then the user stops the loop: the breach is
    not kept as one knowingly broken, and the comment says that no review read its fix."""
    _unverified_factory_round_2(led)
    _commit(led.repo, "a.py", "the breach is gone\n")
    led.ok("close-round", "--fixed-late", "F-002")
    to_fix = _still_to_fix(led)
    assert "F-001" in to_fix and "F-002" not in to_fix
    assert "kept" not in led.ok("cap", "--decision", "finish")
    assert _unfixed(led) == ["F-001"]
    summary = led.mod._summary(led.data(), [])
    (line,) = [line for line in summary.splitlines() if "not reviewed" in line]
    assert "Stopped by the user" in line and "F-002" in line and "F-001" not in line


def test_only_a_finding_that_the_last_round_left_unchecked_is_fixed_late(led: Ledger) -> None:
    """The user decided the other one again since: its fix is named as any other."""
    _unverified_factory_round_2(led)
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    before = led.path.read_bytes()
    out = led.fail("close-round", "--fixed", "F-001", "--fixed-late", "F-001,F-002")
    assert (out["wrong"], out["can_be_named"]) == (["F-001"], ["F-002"])
    assert led.path.read_bytes() == before


def test_a_factory_loop_asks_nothing_for_a_should_fix_left(led: Ledger) -> None:
    """Round 2 found both findings still there; the must-fix is then fixed and named: the other one asks nothing."""
    _f_must_fix_round_1(led, "C-2")
    checks = [_check("F-001", "STILL-PRESENT"), _check("F-002", "STILL-PRESENT")]
    led.round(_obj([], checks), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    led.set("F-001", "accepted", note="(b) reword the contract")
    _commit(led.repo, "a.py", "the other way\n")
    led.ok("close-round", "--fixed", "F-001")
    step = led.next()
    assert (step["action"], [f["id"] for f in step["findings"]]) == ("fix-then-finish", ["F-002"])


def test_a_change_after_a_recorded_fix_is_still_to_fix(led: Ledger) -> None:
    """The new decision has its own fix; the same decision recorded twice is no change. A fix that was forgotten is
    named by running the command again on the ledger already committed."""
    _empty_rounds(led, 3)
    both = [_finding(), _finding("C-2", title="other")]
    led.round(_obj(both), {"F-001": ("accepted", None), "F-002": ("accepted", None)})
    _commit(led.repo, "a.py", "the fixes\n")
    led.ok("close-round", "--fixed", "F-001")
    assert led.ok("close-round", "--fixed", "F-002")["committed"] is True
    assert _still_to_fix(led) == ""
    led.set("F-001", "accepted", note="(b) reword the contract")
    led.ok("set", "--id", "F-002", "--to", "accepted")
    led.ok("close-round")
    to_fix = _still_to_fix(led)
    assert "F-001" in to_fix and "F-002" not in to_fix


@pytest.mark.parametrize("named", ["F-002,F-003", "F-002,F-009", ","])
def test_close_round_refuses_a_fix_it_cannot_record(led: Ledger, named: str) -> None:
    """Only an accepted finding, of the last round or an earlier one, its fix committed: a finding skipped, one unknown
    and none at all are refused, and so is a fix not committed. The ledger, which holds a decision not committed yet,
    stays as it was."""
    led.round(_obj([_finding()]), {"F-001": ("accepted", None)})
    _commit(led.repo, "a.py", "two\n")
    led.start()
    led.unverified(_entry("two", severity="must-fix"), _entry("three", severity="must-fix"))
    led.set("F-002", "accepted")
    led.set("F-003", "rejected", "user")
    before, head = led.path.read_text(encoding="utf-8"), _head(led.repo)
    out = led.fail("close-round", "--fixed", named)
    assert out["wrong"] == [fid for fid in named.split(",") if fid not in ("F-002", "")]
    assert out["can_be_named"] == ["F-001", "F-002"]
    (led.repo / "a.py").write_text("not committed\n", encoding="utf-8")
    out = led.fail("close-round", "--fixed", "F-002")
    assert out["files"] and "run the same command again" in out["hint"]
    assert (led.path.read_text(encoding="utf-8"), _head(led.repo)) == (before, head)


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
    led.monkeypatch.setattr(led.mod, "_write_verifier_input", boom)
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


def _option_b_missing_in(led: Ledger, n: int, finding: dict[str, Any] | None = None) -> None:
    """Round ``n - 1`` asks about a should-fix (or ``finding``) with two fixes, and the user chooses B; round ``n`` is
    started on a fix that did not land."""
    _empty_rounds(led, n - 2)
    led.start()
    led.add(_obj([finding or _asked(severity="should-fix", note="A or B")]))
    led.set("F-001", "accepted", note="B")
    led.ok("close-round")
    _commit(led.repo, "a.py", "half of B\n")
    led.start()


_STILL = [_check("F-001", "STILL-PRESENT")]


def _reopens(severity: str = "should-fix", **kw: Any) -> dict[str, Any]:
    return _finding(severity=severity, kind="REOPENS", ref="F-001", **kw)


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


# ---------------------------------------------------------------------------
# No report, question or verdict is lost
# ---------------------------------------------------------------------------


def _grave(**kw: Any) -> dict[str, Any]:
    """A should-fix that cannot be proven by reading, and that would be a must-fix if it were true."""
    return {**_finding(**{"severity": "should-fix", "verdict": "PLAUSIBLE", **kw}), "grave_if_true": True}


def _swapped(findings: list[dict[str, Any]], swap: bool) -> list[dict[str, Any]]:
    """``findings`` in the order given or reversed, keyed in the order that results."""
    ordered = findings[::-1] if swap else findings
    return [{**f, "key": f"C-{i}"} for i, f in enumerate(ordered, start=1)]


@pytest.mark.parametrize("swap", [False, True], ids=["in-order", "reversed"])
@pytest.mark.parametrize("n", [2, 4])
def test_the_gravest_report_wins_in_any_order(led: Ledger, n: int, swap: bool) -> None:
    """Two reports reopen one finding in the same round. The graver one is kept, and the question of the other, that
    would have been asked alone, is asked with it."""
    _empty_rounds(led, n - 2)
    led.start()
    led.add(_obj([_finding()]))
    _commit(led.repo, "a.py", "the fix\n")
    led.start("--force-full")
    reports = [
        _reopens("must-fix", where="a.py:5", note="it crashes"),
        {**_reopens(verdict="PLAUSIBLE", where="a.py:9", note="C or D"), "grave_if_true": True},
    ]
    out = led.add(_obj(_swapped(reports, swap), [_check("F-001")]))
    (asked,) = out["user"]
    assert (asked["id"], asked["bucket"], asked["severity"], asked["where"]) == (
        "F-001",
        "Discuss",
        "must-fix",
        "a.py:5",
    )
    assert "it crashes" in asked["note"] and "C or D" in asked["note"]


@pytest.mark.parametrize("swap", [False, True], ids=["in-order", "reversed"])
def test_two_equal_reports_give_the_same_finding_in_any_order(led: Ledger, swap: bool) -> None:
    led.load(ACCEPTED_1)
    led.start()
    reports = [_reopens("must-fix", where="a.py:5", note="x"), _reopens("must-fix", where="a.py:9", note="y")]
    led.add(_obj(_swapped(reports, swap), [_check("F-001")]))
    assert (led.finding("F-001")["where"], led.finding("F-001")["note"]) == ("a.py:5", "x")


@pytest.mark.parametrize("n", [2, 4])
def test_a_proven_verdict_is_kept_when_a_question_comes_back(led: Ledger, n: int) -> None:
    """The user answered a grave question, then stopped. The finding is proven since: its question is asked again, at
    every round, with the proven verdict."""
    _option_b_missing_in(led, 2, _grave(note="A or B"))
    led.ok("cap", "--decision", "finish")
    led.commit_ledger()
    for _ in range(n - 2):  # reviews that the user asks for, which the verifier does not answer
        led.start("--force-full")
        led.unverified()
        led.ok("cap", "--decision", "finish")
        led.commit_ledger()
    assert led.start("--force-full")["round"] == n
    out = led.add(_obj([_reopens(note="traced")], _STILL))
    (asked,) = out["user"]
    assert (asked["bucket"], asked["verdict"], asked["recommended"]) == ("Discuss", "CONFIRMED", "fix")
    assert "A or B" in asked["note"] and "traced" in asked["note"]


@pytest.mark.parametrize("sorts_first", ["needs_user", "grave"])
def test_two_questions_on_one_finding_keep_the_mark_of_the_grave_one(led: Ledger, sorts_first: str) -> None:
    """Whatever the words of the reports: the fix of a grave finding has reviewers."""
    led.load(EMPTY_1)
    led.triaged(_obj([_finding(severity="should-fix")]))
    _commit(led.repo, "a.py", "the fix\n")
    led.start("--force-full")
    words = ("a.py:1", "b.py:1") if sorts_first == "needs_user" else ("b.py:1", "a.py:1")
    reports = [
        _finding(
            "C-1",
            severity="must-fix",
            graded="should-fix",
            kind="REOPENS",
            ref="F-001",
            evidence=words[0],
            needs_user=True,
        ),
        {**_grave(key="C-2", kind="REOPENS", ref="F-001", evidence=words[1], note="A or B")},
    ]
    (asked,) = led.add(_obj(reports, _STILL))["user"]
    assert asked["verdict"] == "PLAUSIBLE"
    led.set("F-001", "accepted", note="B")
    led.ok("close-round")
    _commit(led.repo, "a.py", "B\n")
    assert led.start()["mode"] == "delta"


def test_a_question_stays_on_a_finding_that_the_user_had_skipped(led: Ledger) -> None:
    """A reviewer reports it again, with no new question: the user's new answer still has its options."""
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    led.set("F-001", "rejected", "user")
    led.ok("close-round")
    _commit(led.repo, "a.py", "two\n")
    led.start()
    (asked,) = led.add(_obj([_finding(kind="FLIP-FLOP", ref="F-001", note="still broken")]))["user"]
    assert asked["bucket"] == "FLIP-FLOP"
    led.set("F-001", "accepted", note="B")
    (given,) = led.ok("close-round")["next"]["findings"]
    assert (given["decision"], given["note"], given["question"]) == ("B", "still broken", "A or B")


def _change(led: Ledger, note: str) -> None:
    """The user changes their answer on the finding."""
    led.set("F-001", "accepted", note=note)
    led.ok("close-round")


def test_a_question_keeps_its_options_after_a_changed_answer(led: Ledger) -> None:
    """An answer changed twice, a fix that failed, a stop: what is asked again is the question, not an old answer."""
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    for note in ("B", "A", "B, but smaller"):
        _change(led, note)
    _commit(led.repo, "a.py", "half of it\n")
    led.triaged(_obj([], _STILL))
    led.ok("cap", "--decision", "finish")
    led.commit_ledger()
    led.start("--force-full")
    (asked,) = led.add(_obj([], _STILL))["user"]
    assert "A or B" in asked["note"]


def test_a_question_keeps_its_options_after_its_fix_landed(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    _change(led, "B")
    _change(led, "A")
    _commit(led.repo, "a.py", "A\n")
    led.triaged(_obj([], [_check("F-001")]))
    _change(led, "B")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["note"], given["question"]) == ("B", "B", "A or B")


def test_a_question_goes_with_the_defect_that_it_was_about(led: Ledger) -> None:
    """Its fix landed; the defect found next on the same finding is another one, and so is a new question."""
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    _change(led, "B")
    _change(led, "A")
    _commit(led.repo, "a.py", "A\n")
    led.start()
    out = led.add(_obj([_reopens("must-fix", note="another defect")], [_check("F-001")]))
    (given,) = out["next"]["findings"]
    assert (given["note"], given["decision"], given["question"]) == ("another defect", None, None)


def test_a_new_question_replaces_the_old_one_even_when_a_default_skips_it(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(severity="should-fix", note="A or B")]))
    led.set("F-001", "rejected", "user")
    led.ok("close-round")
    _commit(led.repo, "a.py", "two\n")
    led.round(_obj())
    _commit(led.repo, "a.py", "three\n")
    again = _asked(severity="should-fix", kind="FLIP-FLOP", ref="F-001", note="C or D")
    led.triaged(_obj([again]))
    assert led.finding("F-001")["rejected_by"] == "default-skip"
    _change(led, "D")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["question"]) == ("D", "C or D")


def test_a_choice_settled_since_replaces_the_old_question_once_changed(led: Ledger) -> None:
    led.start()
    led.add(_obj([_asked(note="A or B")]))
    _change(led, "B")
    _change(led, "A")
    data = led.data()
    data["findings"][0].update({"settled": True, "note": "C, not D"})
    led.write(data)
    led.commit_ledger()
    _change(led, "D")
    (given,) = led.next()["findings"]
    assert (given["decision"], given["question"]) == ("D", "C, not D")


def test_a_chosen_option_comes_with_its_question(led: Ledger) -> None:
    """What "B" means, and what the last check says of the finding: in the first fix, then in one made again."""
    led.start()
    led.add(_obj([_asked(severity="should-fix", verdict="PLAUSIBLE", note="A or B")]))
    led.set("F-001", "accepted", note="B")
    (given,) = led.ok("close-round")["next"]["findings"]
    assert (given["decision"], given["note"], given["question"], given["verdict"]) == ("B", "A or B", None, "PLAUSIBLE")
    _commit(led.repo, "a.py", "half of B\n")
    (given,) = led.triaged(_obj([_reopens(note="half of it is there")], _STILL))["next"]["findings"]
    assert (given["decision"], given["note"]) == ("B", "half of it is there")
    assert (given["question"], given["verdict"]) == ("A or B", "CONFIRMED")


@pytest.mark.parametrize("confirmed_first", [False, True])
def test_a_settled_choice_that_the_user_changed_comes_with_its_options(led: Ledger, confirmed_first: bool) -> None:
    led.load(SETTLED_1)
    options = led.finding("F-001")["note"]
    if confirmed_first:
        led.set("F-001", "accepted")
    led.set("F-001", "accepted", note="the other one")
    (given,) = led.ok("close-round")["next"]["findings"]
    assert (given["decision"], given["question"]) == ("the other one", options)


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


# ---------------------------------------------------------------------------
# A round reads what the task itself changed, and only where reviewers find something
# ---------------------------------------------------------------------------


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
def test_a_changed_path_is_a_test_by_its_name(mod: ModuleType, path: str, test: bool) -> None:
    assert mod._is_test(path) is test


def test_a_line_of_the_story_that_quotes_the_marker_declares_no_rework(led: Ledger, mod: ModuleType) -> None:
    ctx = mod._Ctx(led.repo, ISSUE, PROTECTED)
    for text, declared in (
        ("Test-rework: why\n", True),
        ("text\nTest-rework: why\n", True),
        ("- the line `Test-rework: <why>`\n", False),
        ("Test-rework:\nwhy\n", False),
    ):
        _commit(led.repo, STORY_REL, text)
        assert mod._reworks_tests(ctx, _head(led.repo), SAMPLE_BASE) is declared, text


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
        led.monkeypatch.setattr(led.mod, "_merge_base", lambda ctx, head, branch: fork)
    elif rework == "git cannot say":
        led.monkeypatch.setattr(led.mod, "_merge_base", lambda ctx, head, branch: "0" * 40)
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
def test_a_kept_file_is_known_whatever_its_name(led: Ledger, mod: ModuleType, name: str) -> None:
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
    ctx = mod._Ctx(led.repo, ISSUE, PROTECTED)
    assert name in mod._since_last_round(ctx, led.data(), "HEAD").paths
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
    real = led.mod._git

    def refuse(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        if "--remerge-diff" in args:
            return subprocess.CompletedProcess(args, 128, "", "fatal: unrecognized argument: --remerge-diff")
        return real(root, *args)

    led.monkeypatch.setattr(led.mod, "_git", refuse)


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
