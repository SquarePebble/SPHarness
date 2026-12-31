"""The driver of the tests of ``SPHarness/scripts/review_ledger.py``, whose code is in ``review_loop/``.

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
from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_IDENTITY, SAMPLE_NAMES, _built

import review_ledger  # type: ignore[import-not-found]  # isort: skip  # noqa: F401 - stays loaded, for every test alike
from review_loop import store, vcs  # type: ignore[import-not-found]  # isort: skip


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
    _git(repo, "config", "core.logAllRefUpdates", "false")
    _commit(repo, "a.py", "one\n")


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
        self.real = real or {name: getattr(vcs, name) for name in ("_sync", "_task_axes", "_merge_base")}
        self.first = _git(repo, "rev-list", "--max-parents=0", "HEAD")
        first = self.first
        monkeypatch.setattr(vcs, "_merge_base", lambda ctx, head, branch: first)
        monkeypatch.setattr(vcs, "_sync", lambda ctx: _head(ctx.root))
        monkeypatch.setattr(vcs, "_task_axes", lambda issue: dict(AXES))
        monkeypatch.setattr(vcs, "_gh", self.gh)

    def gh(self, ctx: Any, *args: str, stdin: str | None = None) -> str:
        """Stands in for ``vcs._gh``, on the fake GitHub."""
        done = self.github.gh(list(args), cwd=str(ctx.root), input=stdin, check=False)
        if done.returncode != 0:
            raise store.LedgerError(1, f"gh {args[0]} {args[1]} failed", detail=done.stderr)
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
            saved = {name: getattr(vcs, name) for name in _STAND_INS}
            builder = Ledger(self.mod, work / "repo", self.capsys, self.monkeypatch, self.states, self.real)
            try:
                state.steps(builder)
            finally:
                for name, value in saved.items():
                    self.monkeypatch.setattr(vcs, name, value)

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


def _stop(led: Ledger) -> dict[str, Any]:
    """The second option of the question that ``next-round`` asks, the one that stops the loop."""
    question = led.next()["question"]
    assert "cap --issue" in question["options"][1]["then"]
    return question["options"][1]


INPUT_REL = SAMPLE_NAMES.review_dir(ISSUE)


_EDGE, _ACCEPT = "sph-review-edge-case-hunter", "sph-review-acceptance-auditor"


_CORRECT, _FIT = "sph-review-correctness-hunter", "sph-review-fit-auditor"


def _input(led: Ledger, name: str) -> Path:
    return led.repo / INPUT_REL / name


def _empty_rounds(led: Ledger, count: int) -> None:
    """``count`` finished rounds without findings, each followed by a code push; ``led`` fresh."""
    if count:
        led.load({1: EMPTY_1, 2: EMPTY_2, 3: EMPTY_3}[count])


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


def _loaded(state: State) -> Callable[[Ledger], None]:
    def load(led: Ledger) -> None:
        led.load(state)

    return load


def _n_decided_uncommitted(led: Ledger) -> None:
    led.start()
    led.add(_obj([_finding()]))
    led.set("F-001", "accepted")


STORY_REL = SAMPLE_NAMES.story_path(ISSUE)
_D1 = "- D-1 — Retry on timeout — the poller in a.py:10 never retries. Free."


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


def _drop(led: Ledger, keys: str, reason: str = "not yet") -> dict[str, Any]:
    return led.ok("followup", "--keys", keys, "--drop", reason)


def _file(led: Ledger, keys: str, title: str = "Fix the lock", *extra: str, kind: str = "bug") -> dict[str, Any]:
    return led.ok("followup", "--keys", keys, "--title", title, "--kind", kind, *extra, stdin=_BODY)


def _pushes(led: Ledger) -> list[str]:
    """Stand in for ``git push`` and return the list its calls are recorded in."""
    pushed: list[str] = []
    led.monkeypatch.setattr(vcs, "_push", lambda ctx: pushed.append(_head(led.repo)))
    return pushed


_DOC = "docs/x.md"


def _before_round(led: Ledger, n: int) -> str:
    """Finished rounds 1 … ``n - 1``; the last one accepts a ``must-fix``. Its head."""
    led.load({2: FIX_PENDING, 3: BEFORE_3}[n])
    return str(led.data()["rounds"][-1]["head"])


PROTECTED = frozenset({"main", "master", SAMPLE_BASE})


_FACTORY = {"kind": "feature", "target": "factory", "lane": "feature-factory"}


def _factory(led: Ledger) -> None:
    """The task is a factory one: round 1 reads it from the labels and records it."""
    led.monkeypatch.setattr(vcs, "_task_axes", lambda issue: dict(_FACTORY))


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


_CHOICE = "(a) narrow the code, rather than (b) reword the contract"


def _settled(key: str = "C-1", severity: str = "should-fix", **kw: Any) -> dict[str, Any]:
    return _finding(key, severity=severity, settled=True, note=kw.pop("note", _CHOICE), **kw)


def _unfixed(led: Ledger) -> list[str]:
    """The keys of the candidates, each one accepted and not fixed when the loop was stopped."""
    candidates = _fu(led)["candidates"]
    assert {c["why"] for c in candidates} <= {"unfixed-at-stop"}
    return [c["key"] for c in candidates]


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


def _grave(**kw: Any) -> dict[str, Any]:
    """A should-fix that cannot be proven by reading, and that would be a must-fix if it were true."""
    return {**_finding(**{"severity": "should-fix", "verdict": "PLAUSIBLE", **kw}), "grave_if_true": True}


def _change(led: Ledger, note: str) -> None:
    """The user changes their answer on the finding."""
    led.set("F-001", "accepted", note=note)
    led.ok("close-round")
