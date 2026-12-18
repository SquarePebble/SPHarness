"""``change_set``: the gate's base, the base ladder, the change set, the task's issue and its labels.

Moved with their code from the project's gate tests, run on
the sample's names and base.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_NAMES, SAMPLE_SETTINGS
from SPHarness.tests.conftest import git_commit_all, write_settings

FACTORY_TASK = ["kind:feature", "target:factory"]
PRODUCT_TASK = ["kind:bug", "target:product"]
ISSUE = 332
BRANCH = SAMPLE_NAMES.branch(ISSUE)


def _cp(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


@pytest.fixture
def cs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The module, its repository a directory that is no git repository, its label cache in ``tmp_path``."""
    import change_set  # type: ignore[import-not-found]

    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setattr(change_set, "REPO_ROOT", root)
    monkeypatch.setattr(change_set, "LABEL_CACHE_FILE", tmp_path / ".lane_check_cache")
    monkeypatch.delenv("GITHUB_BASE_REF", raising=False)
    return change_set


# --------------------------------------------------------------------------- #
# is_ci
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("true", True),
        ("1", True),
        ("TRUE", True),
        ("  true ", True),
        ("false", False),
        ("", False),
    ],
)
def test_ci_env(cs: Any, value: str, expected: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("CI", value)
    assert cs.is_ci() is expected


def test_github_actions_provider_var_honored(cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cs.is_ci() is True


# --------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------- #


def test_a_missing_executable_is_exit_127(cs: Any) -> None:
    assert cs.run(["no-such-executable-anywhere"]).returncode == 127


def test_run_keeps_a_timeouts_partial_stderr(cs: Any) -> None:
    def expire(cmd: list[str], **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired(cmd, 1.0, output=b"out", stderr="err")

    with patch.object(cs.subprocess, "run", side_effect=expire):
        result = cs.run(["x"], timeout=1.0)
    assert (result.returncode, result.stdout, result.stderr) == (124, "out", "err\ntimed out after 1.0s")
    assert cs._decode(None) == ""


# --------------------------------------------------------------------------- #
# The change set, against real git
# --------------------------------------------------------------------------- #


def _git(repo: Path, *args: str) -> str:
    """``git <args>`` in ``repo``, as the fixed author of ``git_commit_all``."""
    identity = ["-c", "user.name=t", "-c", "user.email=t@t"]
    return subprocess.run(["git", *identity, *args], cwd=str(repo), check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(cs: Any, git_main: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository on branch ``feature``, forked from the sample's base, with one doc edit (``git_main``: no git
    configuration of the developer is read)."""
    repo = git_main
    _git(repo, "checkout", "-q", "-b", SAMPLE_BASE)
    (repo / "docs").mkdir()
    (repo / "docs" / "a.md").write_text("base\n")
    (repo / "mod.py").write_text("A = 1\n")
    git_commit_all(repo, "base")
    _git(repo, "checkout", "-qb", "feature")
    (repo / "docs" / "a.md").write_text("edited\n")
    monkeypatch.setattr(cs, "REPO_ROOT", repo)
    monkeypatch.setattr(cs, "gate_base", lambda: SAMPLE_BASE)
    return repo


def _changed(cs: Any) -> list[str] | None:
    """The paths of the pre-commit run's change set."""
    changes = cs.fetched_changes()
    return None if changes is None else changes.paths


NON_ASCII_PY = "tests/test_données.py"


def test_a_non_ascii_tracked_py_is_listed_unquoted(cs: Any, repo: Path) -> None:
    """``core.quotePath`` would C-quote it: a quoted path does not end in ``.py``."""
    (repo / "tests").mkdir()
    (repo / NON_ASCII_PY).write_text("def f():\n    return 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "non-ascii py")
    assert "\\303\\251" in _git(repo, "ls-files"), "plain git quotes the path"
    changed = _changed(cs)
    assert changed is not None
    assert NON_ASCII_PY in changed, changed
    assert not any(p.startswith('"') for p in changed)


def test_a_staged_py_restored_in_the_working_tree_is_listed(cs: Any, repo: Path) -> None:
    """Only the index holds it, and the next commit lands it."""
    mb = _git(repo, "merge-base", SAMPLE_BASE, "HEAD").strip()
    (repo / "mod.py").write_text("A = 2\n")
    _git(repo, "add", "mod.py")
    _git(repo, "restore", "--source", mb, "--worktree", "mod.py")
    assert "mod.py" not in _git(repo, "diff", "--name-only", mb)
    assert "mod.py" not in _git(repo, "diff", "--name-only", mb, "HEAD")
    assert "mod.py" in _git(repo, "diff", "--cached", "--name-only", mb)
    changed = _changed(cs)
    assert changed is not None and "mod.py" in changed


def test_untracked_files_are_the_pre_commit_runs_only(cs: Any, repo: Path) -> None:
    (repo / "scratch.py").write_text("X = 1\n")
    (repo / "mod.py").write_text("A = 2\n")
    assert cs.paths() == ["docs/a.md", "mod.py"]
    assert _changed(cs) == ["docs/a.md", "mod.py", "scratch.py"]


@pytest.mark.parametrize(
    "failing",
    [
        ["git", "diff", "--name-only", "-z", "--no-renames", "deadbeef"],
        ["git", "diff", "--name-only", "-z", "--no-renames", "deadbeef", "HEAD"],
        ["git", "diff", "--name-only", "-z", "--no-renames", "--cached", "deadbeef"],
        ["git", "ls-files", "--others", "--exclude-standard", "-z"],
    ],
    ids=["diff", "committed", "index", "ls-files"],
)
def test_any_git_failure_fails_closed(cs: Any, failing: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """Each listing on its own: never a shorter list."""
    monkeypatch.setattr(cs, "gate_base", lambda: SAMPLE_BASE)
    failed: list[list[str]] = []

    def fake(cmd: list[str], *_a: Any, **_k: Any) -> subprocess.CompletedProcess[str]:
        if cmd == failing:
            failed.append(cmd)
            return _cp(128, stderr="fatal: git said no")
        if cmd[:2] == ["git", "merge-base"]:
            return _cp(0, stdout="deadbeef\n")
        return _cp(0, stdout="")

    with patch.object(cs, "run", side_effect=fake):
        assert _changed(cs) is None
    assert failed == [failing]


def test_every_listing_is_nul_delimited_and_without_renames(cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cs, "gate_base", lambda: SAMPLE_BASE)
    seen: list[list[str]] = []

    def fake(cmd: list[str], *_a: Any, **_k: Any) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        if cmd[:2] == ["git", "merge-base"]:
            return _cp(0, stdout="deadbeef\n")
        return _cp(0, stdout="")

    with patch.object(cs, "run", side_effect=fake):
        _changed(cs)
    listing = [c for c in seen if c[:2] in (["git", "diff"], ["git", "ls-files"])]
    assert len(listing) == 4 and all("-z" in cmd for cmd in listing)
    diffs = [c for c in seen if c[:2] == ["git", "diff"]]
    assert len(diffs) == 3
    for cmd in diffs:
        assert cmd[:5] == ["git", "diff", "--name-only", "-z", "--no-renames"], cmd


def test_the_change_set_is_scoped_to_the_base(cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cs, "gate_base", lambda: "integration")
    seen: list[list[str]] = []

    def fake(cmd: list[str], *_a: Any, **_k: Any) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        if cmd[:3] == ["git", "rev-parse", "--verify"]:
            return _cp(0 if cmd[3] == "origin/integration" else 1)
        if cmd[:2] == ["git", "merge-base"]:
            return _cp(0, stdout="abc123\n")
        return _cp(0, stdout="a.py\0")

    with patch.object(cs, "run", side_effect=fake):
        assert cs.paths() == ["a.py"]
    assert ["git", "merge-base", "origin/integration", "HEAD"] in seen


# --------------------------------------------------------------------------- #
# The base ladder
# --------------------------------------------------------------------------- #


def _ladder(
    rev_parse: dict[str, int],
    *,
    upstream: tuple[int, str] = (1, ""),
    merge_base: tuple[int, str] = (1, ""),
    reachable: dict[str, int] | None = None,
) -> Any:
    reachable = reachable or {}

    def fake(cmd: list[str], *_a: Any, **_k: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["git", "rev-parse", "--verify"]:
            return _cp(rev_parse.get(cmd[3], 1))
        if cmd[:2] == ["git", "rev-parse"]:
            return _cp(upstream[0], stdout=upstream[1])
        if cmd[:2] == ["git", "merge-base"]:
            if cmd[3] == "HEAD":
                return _cp(reachable.get(cmd[2], 0))
            return _cp(merge_base[0], stdout=merge_base[1])
        raise AssertionError(f"unexpected cmd {cmd!r}")

    return fake


@pytest.mark.parametrize(
    ("refs", "kwargs", "expected"),
    [
        ({"origin/integration": 0, "integration": 0}, {}, "origin/integration"),
        ({"origin/integration": 1, "integration": 0}, {}, "integration"),
        ({}, {"upstream": (0, "origin/feature"), "merge_base": (0, "deadbeefcafe")}, "deadbeefcafe"),
        ({}, {}, None),
        ({}, {"upstream": (0, "origin/feature"), "merge_base": (1, "")}, None),
        ({"origin/integration": 0, "integration": 0}, {"reachable": {"origin/integration": 1}}, "integration"),
        ({"origin/integration": 0, "integration": 0}, {"reachable": {"origin/integration": 1, "integration": 1}}, None),
    ],
    ids=["origin", "local", "upstream", "none", "no-merge-base", "unreachable-origin", "nothing-reachable"],
)
def test_the_ladder_walks_the_base(
    cs: Any, monkeypatch: pytest.MonkeyPatch, refs: dict[str, int], kwargs: dict[str, Any], expected: str | None
) -> None:
    monkeypatch.setattr(cs, "gate_base", lambda: "integration")
    with patch.object(cs, "run", side_effect=_ladder(refs, **kwargs)):
        assert cs.base_ladder() == expected


def test_an_unreachable_ref_warns_unless_silenced(
    cs: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cs, "gate_base", lambda: "integration")
    router = _ladder({"origin/integration": 0, "integration": 0}, reachable={"origin/integration": 1})
    with patch.object(cs, "run", side_effect=router):
        cs.base_ladder()
        assert "no merge-base with HEAD" in capsys.readouterr().err
        cs.base_ladder(warn=False)
        assert capsys.readouterr().err == ""


# --------------------------------------------------------------------------- #
# The gate's base
# --------------------------------------------------------------------------- #


@pytest.fixture
def setting(cs: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The project's setting is ``beta-test``; a case may make it raise."""
    import project_settings  # type: ignore[import-not-found]
    import task_base  # type: ignore[import-not-found]

    state: dict[str, Any] = {"value": "beta-test", "error": None}

    def read(main: Any, names: Any) -> str:
        if state["error"] is not None:
            raise project_settings.SettingsError(state["error"])
        return state["value"]

    monkeypatch.setattr(task_base, "setting", read)
    monkeypatch.setattr(project_settings, "base_branch", lambda main: read(main, None))
    return state


def _task(cs: Any, labels: list[str] | None) -> Any:
    return (
        patch.object(cs, "task_issue", return_value=(7, SAMPLE_NAMES.branch(7))),
        patch.object(cs, "issue_labels", return_value=labels),
    )


@pytest.mark.usefixtures("setting")
class TestGateBase:
    def test_the_pr_base_in_ci_wins(self, cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_BASE_REF", "integration")
        with patch.object(cs, "task_issue", side_effect=AssertionError("no label read in CI")):
            assert cs.gate_base() == "integration"

    def test_an_empty_pr_base_is_ignored(self, cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_BASE_REF", "")
        assert cs.gate_base() == "beta-test"

    def test_the_label_of_a_task_branch(self, cs: Any) -> None:
        resolve, fetch = _task(cs, ["kind:feature", "target:factory", "base:integration"])
        with resolve, fetch:
            assert cs.gate_base() == "integration"

    def test_no_label_gives_the_setting(self, cs: Any, capsys: pytest.CaptureFixture[str]) -> None:
        resolve, fetch = _task(cs, ["kind:feature", "target:factory"])
        with resolve, fetch:
            assert cs.gate_base() == "beta-test"
        assert "warning" not in capsys.readouterr().err

    def test_a_branch_that_is_no_task_gives_the_setting(self, cs: Any) -> None:
        with patch.object(cs, "issue_labels", side_effect=AssertionError("no label read")):
            assert cs.gate_base() == "beta-test"

    @pytest.mark.parametrize(
        ("labels", "why"),
        [(None, "could not be read"), (["base:a", "base:b"], "base:a")],
    )
    def test_unusable_labels_give_the_setting_with_a_warning(
        self, cs: Any, labels: list[str] | None, why: str, capsys: pytest.CaptureFixture[str]
    ) -> None:
        resolve, fetch = _task(cs, labels)
        with resolve, fetch:
            assert cs.gate_base() == "beta-test"
        err = capsys.readouterr().err
        assert "warning" in err and why in err and "origin/beta-test" in err

    def test_names_that_cannot_be_read_give_the_setting_with_a_warning(
        self, cs: Any, capsys: pytest.CaptureFixture[str]
    ) -> None:
        import project_settings  # type: ignore[import-not-found]

        main = patch.object(project_settings, "main_checkout_of", return_value=Path("/x"))
        with main, patch.object(cs, "task_issue", side_effect=project_settings.SettingsError("bad")):
            assert cs.gate_base() == "beta-test"
        assert "warning" in capsys.readouterr().err

    def test_an_unreadable_setting_gives_the_default_with_a_warning(
        self, cs: Any, setting: dict[str, Any], capsys: pytest.CaptureFixture[str]
    ) -> None:
        import project_settings  # type: ignore[import-not-found]

        default = project_settings.DEFAULT_BASE_BRANCH
        setting["error"] = "/x/.sph/settings.json: not valid JSON"
        assert cs.gate_base() == default
        err = capsys.readouterr().err
        assert "warning" in err and "not valid JSON" in err and f"origin/{default}" in err

    def test_a_label_wins_over_an_unreadable_setting(self, cs: Any, setting: dict[str, Any]) -> None:
        setting["error"] = "broken"
        resolve, fetch = _task(cs, ["base:integration"])
        with resolve, fetch:
            assert cs.gate_base() == "integration"

    def test_the_base_is_resolved_once(self, cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[int] = []

        def resolve() -> str:
            calls.append(1)
            return "integration"

        monkeypatch.setattr(cs, "resolve_gate_base", resolve)
        assert (cs.gate_base(), cs.gate_base()) == ("integration", "integration")
        assert calls == [1]


# --------------------------------------------------------------------------- #
# The task's issue
# --------------------------------------------------------------------------- #


def _branch(cs: Any, branch: str) -> Any:
    def fake(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd == ["git", "branch", "--show-current"]
        return subprocess.CompletedProcess(cmd, 0, stdout=f"{branch}\n", stderr="")

    return patch.object(cs, "run", side_effect=fake)


def test_a_task_branch_resolves(cs: Any) -> None:
    with _branch(cs, SAMPLE_NAMES.branch(45)):
        assert cs.task_issue(None) == (45, SAMPLE_NAMES.branch(45))


def test_a_branch_that_is_no_task_resolves_to_none(cs: Any) -> None:
    with _branch(cs, SAMPLE_BASE):
        assert cs.task_issue(None) is None


@pytest.mark.parametrize(("ci", "override", "expected"), [(True, 45, 45), (False, 45, None), (True, None, None)])
def test_a_detached_head_takes_the_override_in_ci_only(cs: Any, ci: bool, override: int | None, expected: int) -> None:
    branch = None if override is None else SAMPLE_NAMES.branch(override)
    with _branch(cs, ""), patch.object(cs, "is_ci", return_value=ci):
        found = cs.task_issue(branch)
    assert found == (None if expected is None else (expected, SAMPLE_NAMES.branch(expected)))


def test_a_suffix_that_is_not_plain_digits_names_no_issue(cs: Any) -> None:
    """``int()`` reads ``332_2`` as 3322: the issue is ASCII digits matched in full."""
    with _branch(cs, f"{SAMPLE_NAMES.prefix}_332_2"):
        assert cs.task_issue(None) is None
    with _branch(cs, ""), patch.object(cs, "is_ci", return_value=True):
        assert cs.task_issue(f"{SAMPLE_NAMES.prefix}_332_2") is None


def _ci_branch(cs: Any) -> Any:
    """A detached CI checkout: ``git branch --show-current`` is empty and the override names the branch."""
    return _branch(cs, ""), patch.object(cs, "is_ci", return_value=True)


@pytest.mark.real_task_names
def test_the_prefix_is_the_settings_one(cs: Any) -> None:
    subprocess.run(["git", "init", "-q", str(cs.REPO_ROOT)], check=True)
    write_settings(cs.REPO_ROOT, SAMPLE_SETTINGS)
    run, ci = _ci_branch(cs)
    with run, ci:
        assert cs.task_issue(SAMPLE_NAMES.branch(7)) == (7, SAMPLE_NAMES.branch(7))
    write_settings(cs.REPO_ROOT, json.dumps({"project_prefix": "ZZ"}))
    run, ci = _ci_branch(cs)
    with run, ci:
        assert cs.task_issue("ZZ_7") == (7, "ZZ_7")
        assert cs.task_issue(SAMPLE_NAMES.branch(7)) is None


@pytest.mark.real_task_names
@pytest.mark.real_task_base
def test_the_base_in_no_repository_is_the_default_one(cs: Any, capsys: pytest.CaptureFixture[str]) -> None:
    """There is no prefix to read there, and the gate's base goes on without names."""
    import project_settings  # type: ignore[import-not-found]

    assert cs.resolve_gate_base() == project_settings.DEFAULT_BASE_BRANCH
    err = capsys.readouterr().err
    assert f"{cs.REPO_ROOT}: in no git repository" in err
    assert f"diffing against origin/{project_settings.DEFAULT_BASE_BRANCH}" in err


# --------------------------------------------------------------------------- #
# The labels and their cache
# --------------------------------------------------------------------------- #


def _gh(cs: Any, labels: list[str], calls: list[list[str]]) -> Any:
    def fake(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(cmd))
        payload = json.dumps({"labels": [{"name": n} for n in labels]})
        return subprocess.CompletedProcess(cmd, 0, stdout=payload, stderr="")

    return patch.object(cs, "run", side_effect=fake)


def test_a_complete_declaration_is_cached_and_reused(cs: Any) -> None:
    calls: list[list[str]] = []
    with patch.object(cs, "is_ci", return_value=False), _gh(cs, FACTORY_TASK, calls):
        assert cs._read_labels(ISSUE, BRANCH) == FACTORY_TASK
        assert cs._read_labels(ISSUE, BRANCH) == FACTORY_TASK
    assert len(calls) == 1
    assert cs.LABEL_CACHE_FILE.exists()


def test_an_incomplete_declaration_is_never_cached(cs: Any) -> None:
    calls: list[list[str]] = []
    with patch.object(cs, "is_ci", return_value=False), _gh(cs, ["bug"], calls):
        assert cs._read_labels(ISSUE, BRANCH) == ["bug"]
        assert cs._read_labels(ISSUE, BRANCH) == ["bug"]
    assert len(calls) == 2
    assert not cs.LABEL_CACHE_FILE.exists()


@pytest.mark.parametrize(
    "entry",
    [
        {"time": -1.0},
        {"time": 3600.0},
        {"time": "now"},
        {"labels": "kind:feature"},
        {"labels": [1, 2]},
        {"issue": 45},
    ],
    ids=["expired", "future", "no-time", "no-list", "no-strings", "another-issue"],
)
def test_an_unusable_cache_entry_is_read_again(cs: Any, entry: dict[str, Any]) -> None:
    now = time.time()
    record = {"issue": ISSUE, "branch": BRANCH, "labels": FACTORY_TASK, "time": now}
    record.update(entry)
    if isinstance(record["time"], float):
        record["time"] = now - cs.LABEL_CACHE_TTL_S - 1 if record["time"] < 0 else now + record["time"]
    cs.LABEL_CACHE_FILE.write_text(json.dumps(record))
    calls: list[list[str]] = []
    with patch.object(cs, "is_ci", return_value=False), _gh(cs, FACTORY_TASK, calls):
        cs._read_labels(ISSUE, BRANCH)
    assert len(calls) == 1


@pytest.mark.parametrize("content", ["not json", "[1]"])
def test_an_unreadable_cache_is_read_again(cs: Any, content: str) -> None:
    cs.LABEL_CACHE_FILE.write_text(content)
    calls: list[list[str]] = []
    with patch.object(cs, "is_ci", return_value=False), _gh(cs, FACTORY_TASK, calls):
        cs._read_labels(ISSUE, BRANCH)
    assert len(calls) == 1


def test_ci_bypasses_the_cache(cs: Any) -> None:
    cs.LABEL_CACHE_FILE.write_text(
        json.dumps({"issue": ISSUE, "branch": BRANCH, "labels": PRODUCT_TASK, "time": time.time()})
    )
    calls: list[list[str]] = []
    with patch.object(cs, "is_ci", return_value=True), _gh(cs, FACTORY_TASK, calls):
        assert cs._read_labels(ISSUE, BRANCH) == FACTORY_TASK
    assert len(calls) == 1


def test_a_cache_that_cannot_be_written_is_no_failure(cs: Any, tmp_path: Path) -> None:
    calls: list[list[str]] = []
    with (
        patch.object(cs, "LABEL_CACHE_FILE", tmp_path / "missing" / "cache"),
        patch.object(cs, "is_ci", return_value=False),
        _gh(cs, FACTORY_TASK, calls),
    ):
        assert cs._read_labels(ISSUE, BRANCH) == FACTORY_TASK


@pytest.mark.parametrize(
    ("rc", "stdout", "expected"),
    [
        (1, "", None),
        (0, json.dumps({"labels": None}), []),
        (0, json.dumps({"labels": [{"id": 1}]}), None),
        (0, "[]", None),
        (0, "not json", None),
    ],
    ids=["gh-failure", "null-labels", "entry-without-name", "list", "not-json"],
)
def test_what_gh_answers(cs: Any, rc: int, stdout: str, expected: list[str] | None) -> None:
    """``"labels": null`` is no labels, which the declaration check fails; anything unreadable is ``None``."""
    with (
        patch.object(cs, "is_ci", return_value=False),
        patch.object(cs, "run", return_value=subprocess.CompletedProcess([], rc, stdout=stdout, stderr="")),
    ):
        assert cs._read_labels(ISSUE, BRANCH) == expected


def test_gh_that_cannot_run_reads_no_labels(cs: Any) -> None:
    with patch.object(cs, "is_ci", return_value=False), patch.object(cs, "run", side_effect=OSError("no gh")):
        assert cs._read_labels(ISSUE, BRANCH) is None


def test_the_gh_call_is_bounded(cs: Any) -> None:
    seen: list[float | None] = []

    def fake(cmd: list[str], timeout: float | None = None, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(timeout)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"labels": []}), stderr="")

    with patch.object(cs, "is_ci", return_value=False), patch.object(cs, "run", side_effect=fake):
        cs._read_labels(ISSUE, BRANCH)
    assert seen == [cs.GH_TIMEOUT_S] and cs.GH_TIMEOUT_S > 0


def test_the_labels_are_read_once_per_process(cs: Any) -> None:
    """The base and the lane check share one ``gh issue view``, even uncached."""
    answer = _cp(0, stdout=json.dumps({"labels": [{"name": "base:integration"}]}))
    with patch.object(cs, "run", return_value=answer) as run:
        first = cs.issue_labels(7, SAMPLE_NAMES.branch(7))
        second = cs.issue_labels(7, SAMPLE_NAMES.branch(7))
    assert first == second == ["base:integration"]
    assert run.call_count == 1


# --------------------------------------------------------------------------- #
# The fetch of the base and its ten-minute memory (once the project's gate's)
# --------------------------------------------------------------------------- #


@pytest.fixture
def on_trunk(cs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The base is the sample's, read from no label and no setting."""
    monkeypatch.setattr(cs, "gate_base", lambda: SAMPLE_BASE)


@pytest.mark.usefixtures("on_trunk")
class TestFetchedBase:
    """`fetched_base` fetches, then walks the ladder (`test_the_ladder_walks_the_base`); every git call goes through
    `run`, which the tests patch."""

    @staticmethod
    def _router(
        rev_parse: dict[str, int],
        *,
        reachable: dict[str, int] | None = None,
        git_path: tuple[int, str] = (1, ""),
        remote_url: tuple[int, str] = (0, "github"),
    ):
        """Build a `run` side_effect keyed on the git subcommand.

        `reachable` maps a candidate ref → returncode for the
        `git merge-base <ref> HEAD` reachability probe; default 0
        (reachable) for the tests that do not care.

        `remote_url` answers `git remote get-url origin`; the default matches the
        `_marker` helper's FETCH_HEAD content so the TTL can arm.

        `git_path` answers `git rev-parse --git-path FETCH_HEAD`.
        The default `(1, "")` means "no marker resolvable" → fetch exactly as
        before the TTL existed. Without this EXPLICIT arm an unmatched
        `--git-path` fell into the `@{u}` arm and passed only by luck.
        """
        reachable = reachable or {}

        def _side_effect(cmd: list[str], *_a, **_k) -> subprocess.CompletedProcess[str]:
            if cmd[:2] == ["git", "fetch"]:
                return _cp(0)
            if cmd[:3] == ["git", "rev-parse", "--git-path"]:
                return _cp(git_path[0], stdout=git_path[1])
            if cmd[:2] == ["git", "remote"]:
                return _cp(remote_url[0], stdout=remote_url[1])
            if cmd[:3] == ["git", "rev-parse", "--verify"]:
                return _cp(rev_parse.get(cmd[3], 1))
            if cmd[:2] == ["git", "rev-parse"]:  # @{u} upstream lookup: none
                return _cp(1)
            if cmd[:2] == ["git", "merge-base"]:  # the reachability probe
                return _cp(reachable.get(cmd[2], 0))
            raise AssertionError(f"unexpected cmd {cmd!r}")

        return _side_effect

    def test_origin_main_wins(self, cs: Any, capsys: pytest.CaptureFixture[str]) -> None:
        with patch.object(cs, "run", side_effect=self._router({"origin/trunk": 0, "trunk": 0})):
            assert cs.fetched_base() == "origin/trunk"
        # The chosen base is announced for debuggability.
        assert "diff base: origin/trunk" in capsys.readouterr().err

    @staticmethod
    def _fetch_calls(mock_run) -> list:  # type: ignore[no-untyped-def]
        """Select the `git fetch` invocations by PREDICATE, not by index.

        The `rev-parse --git-path FETCH_HEAD` TTL probe comes before the fetch,
        so index 0 is not the fetch.
        """
        return [c for c in mock_run.call_args_list if c.args[0][:2] == ["git", "fetch"]]

    def test_fetches_origin_main_before_resolving_refs(self, cs: Any) -> None:
        with patch.object(cs, "run", side_effect=self._router({"origin/trunk": 0})) as mock_run:
            cs.fetched_base()
        argvs = [c.args[0] for c in mock_run.call_args_list]
        fetch_idx = argvs.index(["git", "fetch", "origin", "trunk"])
        verify_idx = next(i for i, a in enumerate(argvs) if a[:3] == ["git", "rev-parse", "--verify"])
        assert fetch_idx < verify_idx, argvs

    def test_fetch_is_bounded_by_timeout(self, cs: Any) -> None:
        """The hot-path fetch must pass a subprocess timeout."""
        with patch.object(cs, "run", side_effect=self._router({"origin/trunk": 0})) as mock_run:
            cs.fetched_base()
        fetch_calls = self._fetch_calls(mock_run)
        assert len(fetch_calls) == 1, [c.args[0] for c in mock_run.call_args_list]
        assert fetch_calls[0].kwargs.get("timeout") == cs.FETCH_TIMEOUT_S

    def test_fetch_failure_emits_warning(self, cs: Any, capsys: pytest.CaptureFixture[str]) -> None:
        """A non-zero/timed-out fetch warns so a stale base is observable."""

        def _side_effect(cmd: list[str], *_a, **_k) -> subprocess.CompletedProcess[str]:
            if cmd[:2] == ["git", "fetch"]:
                return _cp(124, stderr="timed out after 15.0s")  # simulate a hung remote
            if cmd[:3] == ["git", "rev-parse", "--verify"] and cmd[3] == "origin/trunk":
                return _cp(0)
            if cmd[:2] == ["git", "merge-base"]:  # the reachability probe: reachable
                return _cp(0)
            return _cp(1)

        with patch.object(cs, "run", side_effect=_side_effect):
            base = cs.fetched_base()
        assert base == "origin/trunk"  # stale local origin/trunk still resolves
        assert "git fetch origin trunk` failed/timed out" in capsys.readouterr().err


@pytest.mark.usefixtures("on_trunk")
class TestFetchTtl:
    """The pre-commit run TTL-caches its `git fetch origin trunk`.

    Repeat `.py` runs inside a 10-minute window skip the ~0.5 s (15 s-capped)
    fetch. Staleness direction is safe by construction: an older base yields a
    SUPERSET of changed lines, so a TTL hit can turn a PASS into a FAIL, never
    a FAIL into a PASS.
    """

    def _router(self, marker: Path, **kw):  # type: ignore[no-untyped-def]
        return TestFetchedBase._router(
            kw.pop("rev_parse", {"origin/trunk": 0}),
            git_path=(0, str(marker)),
            **kw,
        )

    # --- the TTL must be armed only by a fetch of ORIGIN's base ---

    def test_marker_recording_another_remotes_main_still_fetches(self, cs: Any, tmp_path: Path) -> None:
        """`branch 'trunk' of <url>` carries the URL, and matching only the prefix
        accepted ANY remote's base. Verified in a two-remote clone: after
        `git fetch upstream trunk` the marker reads `branch 'trunk' of …/upstream`
        while `origin/trunk` — the ref the base ladder actually resolves — was
        never fetched and may be arbitrarily stale. That is the standard fork
        workflow (`origin` = fork, `upstream` = canonical), and the skip line
        claims `origin/trunk`, so the marker must support that claim.
        """
        marker = self._marker(tmp_path, age_seconds=1, content="beef\t\tbranch 'trunk' of https://host/upstream\n")
        router = self._router(marker, remote_url=(0, "https://host/fork"))
        with patch.object(cs, "run", side_effect=router) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1

    @pytest.mark.parametrize(
        ("url", "recorded"),
        [
            ("git@host:o/repo.git", "host:o/repo"),
            ("https://user:secret@host/o/repo.git", "https://host/o/repo"),
            ("/srv/a@b/repo.git", "/srv/a@b/repo"),
        ],
    )
    def test_the_user_of_the_url_does_not_break_the_match(
        self, cs: Any, tmp_path: Path, url: str, recorded: str
    ) -> None:
        """Git drops it when it writes FETCH_HEAD, and the trailing `.git`, which `git remote get-url origin`
        keeps, seen with a real fetch of the three forms: a naive equality would never match, and would silently
        disable the TTL everywhere."""
        marker = self._marker(tmp_path, age_seconds=30, content=f"beef\t\tbranch 'trunk' of {recorded}\n")
        with patch.object(cs, "run", side_effect=self._router(marker, remote_url=(0, f"{url}\n"))) as mock_run:
            cs.fetched_base()
        assert TestFetchedBase._fetch_calls(mock_run) == []

    def test_unresolvable_origin_url_still_fetches(self, cs: Any, tmp_path: Path) -> None:
        """No `origin` remote at all (or any probe failure) → unknown → fetch."""
        marker = self._marker(tmp_path, age_seconds=30)
        router = self._router(marker, remote_url=(128, ""))
        with patch.object(cs, "run", side_effect=router) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1

    @staticmethod
    def _marker(
        tmp_path: Path,
        age_seconds: float,
        content: str = "deadbeef\t\tbranch 'trunk' of github\n",
    ) -> Path:
        marker = tmp_path / "FETCH_HEAD"
        marker.write_text(content)
        stamp = time.time() - age_seconds
        os.utime(marker, (stamp, stamp))
        return marker

    def test_inside_ttl_skips_fetch_and_emits_skip_line(
        self, cs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        marker = self._marker(tmp_path, age_seconds=180)
        with patch.object(cs, "run", side_effect=self._router(marker)) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert TestFetchedBase._fetch_calls(mock_run) == []
        err = capsys.readouterr().err
        assert "fetch skipped (origin/trunk fetched 3m ago)" in err, err
        # Git names the marker: in a linked worktree `.git` is a file, and a literal `.git/FETCH_HEAD` would never hit.
        assert ["git", "rev-parse", "--git-path", "FETCH_HEAD"] in [c.args[0] for c in mock_run.call_args_list]

    def test_outside_ttl_fetches(self, cs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        marker = self._marker(tmp_path, age_seconds=cs.FETCH_TTL_S + 5)
        with patch.object(cs, "run", side_effect=self._router(marker)) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1
        assert "fetch skipped" not in capsys.readouterr().err

    def test_missing_marker_fetches(self, cs: Any, tmp_path: Path) -> None:
        absent = tmp_path / "FETCH_HEAD"  # never created
        with patch.object(cs, "run", side_effect=self._router(absent)) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1

    def test_unresolvable_base_after_a_skip_retries_with_the_fetch(
        self, cs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """If the base fails to resolve after a TTL-skipped fetch, retry
        ONCE with the fetch — the skip must never be the reason we give up."""
        marker = self._marker(tmp_path, age_seconds=60)
        state = {"fetched": False}

        def _side_effect(cmd: list[str], *_a, **_k) -> subprocess.CompletedProcess[str]:
            if cmd[:3] == ["git", "rev-parse", "--git-path"]:
                return _cp(0, stdout=str(marker))
            if cmd[:2] == ["git", "remote"]:
                return _cp(0, stdout="github")
            if cmd[:2] == ["git", "fetch"]:
                state["fetched"] = True
                return _cp(0)
            if cmd[:3] == ["git", "rev-parse", "--verify"]:
                # origin/trunk only becomes resolvable once the fetch has run.
                return _cp(0 if state["fetched"] and cmd[3] == "origin/trunk" else 1)
            if cmd[:2] == ["git", "rev-parse"]:
                return _cp(1)
            if cmd[:2] == ["git", "merge-base"]:
                return _cp(0)
            raise AssertionError(f"unexpected cmd {cmd!r}")

        with patch.object(cs, "run", side_effect=_side_effect) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1, "exactly one retry fetch"
        err = capsys.readouterr().err
        assert "fetch skipped" in err, err

    # --- A FAILED fetch must not read as freshness ---

    def test_failed_fetch_warning_is_not_suppressed_on_the_next_run(
        self, cs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A failed fetch bumps `FETCH_HEAD`'s mtime and truncates it to 0 bytes (seen with real git). Taken for
        freshness, it would silence the stale-base warning for the whole window: the warning must keep firing run
        after run while the remote is unreachable."""
        marker = self._marker(tmp_path, age_seconds=5, content="")

        def _side_effect(cmd: list[str], *_a, **_k) -> subprocess.CompletedProcess[str]:
            if cmd[:3] == ["git", "rev-parse", "--git-path"]:
                return _cp(0, stdout=str(marker))
            if cmd[:2] == ["git", "remote"]:
                return _cp(0, stdout="github")
            if cmd[:2] == ["git", "fetch"]:
                return _cp(128, stderr="Could not read from remote repository.")
            if cmd[:3] == ["git", "rev-parse", "--verify"] and cmd[3] == "origin/trunk":
                return _cp(0)
            if cmd[:2] == ["git", "merge-base"]:
                return _cp(0)
            return _cp(1)

        with patch.object(cs, "run", side_effect=_side_effect):
            cs.fetched_base()
        assert "git fetch origin trunk` failed/timed out" in capsys.readouterr().err

    # --- The marker must record a fetch of the base ---

    def test_marker_recording_another_branch_still_fetches(self, cs: Any, tmp_path: Path) -> None:
        """`FETCH_HEAD` records the last fetch of *anything*. `gh pr checkout
        <n>`, `git fetch origin <other-branch>`, a tag fetch from an editor
        plugin — each rewrites the marker without advancing `origin/trunk`. So a
        fresh mtime alone cannot support the claim that origin/trunk is fresh.
        Verified against real git: `git fetch origin other` writes
        `branch 'other' of …`.
        """
        marker = self._marker(tmp_path, age_seconds=1, content="cafe1234\t\tbranch 'other' of /tmp/up\n")
        with patch.object(cs, "run", side_effect=self._router(marker)) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1

    def test_main_only_as_not_for_merge_still_counts(self, cs: Any, tmp_path: Path) -> None:
        """trunk can appear flagged `not-for-merge` (e.g. fetched while on another
        branch), among the other refs of a bare `git fetch origin`. The ref still came down, so the skip is
        legitimate."""
        marker = self._marker(
            tmp_path,
            age_seconds=30,
            content="bbbb2222\t\tbranch 'other' of github\naaaa1111\tnot-for-merge\tbranch 'trunk' of github\n",
        )
        with patch.object(cs, "run", side_effect=self._router(marker)) as mock_run:
            cs.fetched_base()
        assert TestFetchedBase._fetch_calls(mock_run) == []

    def test_unreadable_marker_still_fetches(self, cs: Any, tmp_path: Path) -> None:
        """A directory where the marker should be (or any read error) is unknown."""
        weird = tmp_path / "FETCH_HEAD"
        weird.mkdir()
        with patch.object(cs, "run", side_effect=self._router(weird)) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1

    # --- A future mtime is unknown, not fresh ---

    def test_future_mtime_still_fetches(self, cs: Any, tmp_path: Path) -> None:
        """`max(0.0, now - mtime)` turned an impossible timestamp into age 0.0,
        so the fetch was skipped for the ENTIRE duration of the skew, not for 10
        minutes. Reproduces on an NTP step, VM suspend/resume, dual boot, or a
        network share whose server clock runs ahead. `None` — the module's
        established "unknown, do not skip" convention — is the right answer."""
        marker = self._marker(tmp_path, age_seconds=-3600)  # one hour in the FUTURE
        with patch.object(cs, "run", side_effect=self._router(marker)) as mock_run:
            assert cs.fetched_base() == "origin/trunk"
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1

    # --- No duplicate shallow-clone warning on the retry ---

    def test_shallow_clone_warning_is_not_duplicated_by_the_retry(
        self, cs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Skip → ladder warns and returns None → fetch → ladder walks again.

        The "no merge-base with HEAD (shallow clone?)" line must be emitted
        ONCE PER CANDIDATE REF (two here: `origin/trunk` and `trunk`) — i.e. only
        on the first walk. Before the fix the retry walked the ladder again and
        printed all of them a second time, for four lines total. The retry is bounded: one fetch, then None.
        """
        marker = self._marker(tmp_path, age_seconds=60)
        router = self._router(
            marker,
            rev_parse={"origin/trunk": 0, "trunk": 0},
            reachable={"origin/trunk": 1, "trunk": 1},
        )
        with patch.object(cs, "run", side_effect=router) as mock_run:
            assert cs.fetched_base() is None
        assert len(TestFetchedBase._fetch_calls(mock_run)) == 1
        err = capsys.readouterr().err
        assert err.count("no merge-base with HEAD") == 2, (
            f"expected one warning per candidate ref on the FIRST walk only; got:\n{err}"
        )


# --------------------------------------------------------------------------- #
# The base and the paths together, against real git
# --------------------------------------------------------------------------- #


def test_the_changes_are_the_merge_base_and_every_path(cs: Any, repo: Path) -> None:
    """The base's later commits stay out; committed, staged, unstaged, untracked and deleted files, both sides of a
    move."""
    fork = _git(repo, "rev-parse", "HEAD").strip()
    _git(repo, "stash", "-q")
    _git(repo, "checkout", "-q", SAMPLE_BASE)
    (repo / "theirs.md").write_text("x\n")
    (repo / "gone.md").write_text("g\n")
    git_commit_all(repo, "the base moves on")
    _git(repo, "checkout", "-q", "feature")
    _git(repo, "stash", "pop", "-q")
    _git(repo, "mv", "mod.py", "moved.py")
    (repo / "committed.md").write_text("c\n")
    _git(repo, "add", "committed.md")
    _git(repo, "commit", "-qm", "one")
    (repo / "staged.md").write_text("s\n")
    _git(repo, "add", "staged.md")
    (repo / "committed.md").unlink()
    (repo / "new.md").write_text("n\n")
    changes = cs.fetched_changes()
    assert changes is not None
    assert changes.base == fork
    assert changes.paths == ["committed.md", "docs/a.md", "mod.py", "moved.py", "new.md", "staged.md"]


def test_no_base_gives_no_changes(cs: Any, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cs, "gate_base", lambda: "nowhere")
    assert cs.fetched_changes() is None
