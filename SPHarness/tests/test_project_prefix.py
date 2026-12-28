"""Every script stops on project settings that cannot give the prefix, before its first side effect.

Each script runs on a project, a main checkout ``repo`` and its task worktree
``repo-worktrees/ZZ_7``, built once per run, with a fake ``gh`` first on
``PATH`` that logs its calls: once as the command that a user or an agent runs, then
in this process, with the real readers of the settings; the ones that delete or merge
something, as the command each time. The settings that cannot give the prefix are in the main checkout: the
key in the local file. Which settings are bad is decided in one place,
``task_names.require_names`` and ``task_base.require_setting``, which have
their own tests. A directory that does not exist stops the scripts that are
given one. The helps work with a broken file.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_PRODUCT, Sample, built_state, copy_state, make_sample
from SPHarness.tests.conftest import write_settings, write_step

_FAKE_GH = f"""#!{sys.executable}
import json, os, sys
with open(os.environ["SPH_FAKE_GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
sys.exit(1)
"""

# The settings of the project are read as a user's run reads them, not answered by the conftest.
pytestmark = [pytest.mark.real_task_names, pytest.mark.real_task_base, pytest.mark.real_paths]

# What they do cannot be undone: their refusals are tested on the real command.
_AS_COMMANDS = ("finish_task.py", "abandon_task.py")


class Result(NamedTuple):
    returncode: int
    stdout: str
    stderr: str


class Repo:
    def __init__(self, sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        self.main = sample.main
        self.work = sample.worktrees / "ZZ_7"
        self.gh_log = sample.root / "gh-calls.jsonl"
        self._monkeypatch, self._capsys = monkeypatch, capsys

    def run(self, script: str, *args: str, command: bool = False) -> Result:
        """The script with ``args``, in the worktree; as a ``command``, or in this process."""
        if command or script in _AS_COMMANDS:
            argv = [sys.executable, str(HARNESS_SCRIPTS / script), *args]
            done = subprocess.run(argv, cwd=self.work, capture_output=True, text=True, check=False)
            return Result(done.returncode, done.stdout, done.stderr)
        self._monkeypatch.chdir(self.work)
        self._monkeypatch.setattr(sys, "argv", [script, *args])
        try:
            code = importlib.import_module(script.removesuffix(".py")).main()
        except SystemExit as stopped:
            code = stopped.code
        return Result(int(code or 0), *self._capsys.readouterr())

    def state(self) -> dict[str, bytes]:
        """Every file of the repository, of its worktree and of git's own directory, the branches and the registrations
        included: git may refresh its index alone."""
        return {
            str(path): path.read_bytes()
            for tree in (self.main, self.work)
            for path in tree.rglob("*")
            if path.is_file() and path.name != "index"
        }

    def gh_calls(self) -> list[list[str]]:
        if not self.gh_log.exists():
            return []
        return [json.loads(line) for line in self.gh_log.read_text(encoding="utf-8").splitlines()]


def _source() -> str:
    """A source the drift checker tracks: a product path of the sample."""
    return f"{SAMPLE_PRODUCT}/foo.py"


def _build(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _source()
    page = f"---\ncovers:\n  - {source}\n---\n# Foo\n"
    files = {"docs/product/concepts/foo.md": page, source: "# source\n"}
    sample = make_sample(work, monkeypatch, settings={"project_prefix": "ZZ"}, files=files)
    write_step(sample.root / "bin", "gh", _FAKE_GH)
    sample.git("worktree", "add", "-q", "-b", "ZZ_7", str(sample.worktrees / "ZZ_7"))


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Repo:
    """The sample of the prefix ``ZZ``, with a doc of ``docs/product/`` covering :func:`_source`, and its worktree
    ``ZZ_7``."""
    state = built_state("project-prefix", lambda work: _build(work, monkeypatch))
    root = tmp_path.resolve()
    repo = Repo(Sample.at(root, copy_state(state, root, monkeypatch)), monkeypatch, capsys)
    monkeypatch.setenv("PATH", f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("SPH_FAKE_GH_LOG", str(repo.gh_log))
    return repo


def _scripts(repo: Repo) -> dict[str, list[str]]:
    """Each script of the contract, with arguments that would make it work."""
    work = str(repo.work)
    return {
        "create_issue.py": ["--title", "T"],
        "fetch_issue.py": ["--issue", "7"],
        "epic_session.py": ["--issue", "7", "--title", "T"],
        "next_step.py": ["--next-cmd", "/create-plan", "--work-dir", work, "--issue", "7", "--title", "T"],
        "context.py": [],
        "create_pr.py": ["--title", "T", "--summary", "S", "--issue", "7"],
        "review_ledger.py": ["start-round", "--issue", "7"],
        "plan_review.py": ["round", "--issue", "7", "--reviewers", "sph-plan-scope-guardian"],
        "sweep_sessions.py": [],
        "what_next.py": [],
        "render_agents.py": ["--work-dir", work],
        "check_doc_drift.py": ["--repo-root", str(repo.main), "--branch", "ZZ_7", "--paths", _source()],
        "finish_task.py": ["--work-dir", work],
        "abandon_task.py": ["--issue", "7", "--agreed", "--close-issue"],
        "run_reviewers.py": ["--issue", "7", "--run", "sph-review-fit-auditor", _source()],
        "run_phase.py": ["--work-dir", work, "--issue", "7", "--start", "create-plan"],
        "api_mode.py": ["set", "subscription"],
        "epic_docs.py": ["open", "--issue", "7"],
        "epic_state.py": ["--issue", "7"],
        "epic_ledger.py": ["summary", "--issue", "7"],
        "epic_watch.py": ["look", "--issue", "7"],
        "before_merge.py": ["--issue", "7"],
    }


SCRIPT_NAMES = [
    "create_issue.py",
    "fetch_issue.py",
    "epic_session.py",
    "next_step.py",
    "context.py",
    "create_pr.py",
    "review_ledger.py",
    "plan_review.py",
    "sweep_sessions.py",
    "what_next.py",
    "render_agents.py",
    "check_doc_drift.py",
    "finish_task.py",
    "abandon_task.py",
    "run_reviewers.py",
    "run_phase.py",
    "api_mode.py",
    "epic_docs.py",
    "epic_state.py",
    "epic_ledger.py",
    "epic_watch.py",
    "before_merge.py",
]


@pytest.mark.parametrize("script", SCRIPT_NAMES)
def test_every_script_stops_before_its_first_side_effect(repo: Repo, script: str) -> None:
    """Exit 2, the stop naming the file, no ``gh`` call, nothing changed in the repository."""
    path = write_settings(repo.main, {"project_prefix": "ZZ"}, "settings.local.json")
    before = repo.state()
    result = repo.run(script, *_scripts(repo)[script], command=True)
    assert result.returncode == 2, (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    assert out["error"] == "bad project settings"
    assert str(path) in out["detail"]
    if script in ("finish_task.py", "abandon_task.py"):
        assert out["status"] == "error"
        assert str(path) in out["message"]
        assert result.stderr == ""
    else:
        assert f"error: bad project settings: {out['detail']}" in result.stderr
    assert repo.gh_calls() == []
    assert repo.state() == before
    assert repo.work.is_dir()


def test_every_script_of_the_contract_is_run() -> None:
    callers = sorted(
        path.name
        for path in HARNESS_SCRIPTS.glob("*.py")
        if "require_names(" in path.read_text(encoding="utf-8") and path.name != "task_names.py"
    )
    # setup_task.py is checked in-process (SPHarness/tests/test_setup_task.py), and close_session.py, whose project is the
    # one that holds it, in its own tests; finish_task.py reads the names itself, and abandon_task.py by it.
    assert (
        sorted((set(SCRIPT_NAMES) - {"finish_task.py", "abandon_task.py"}) | {"setup_task.py", "close_session.py"})
        == callers
    )
    assert "task_names.names(main=" in (HARNESS_SCRIPTS / "finish_task.py").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("script", "args"),
    [
        ("next_step.py", ["--next-cmd", "/create-plan", "--work-dir", "{gone}", "--issue", "7", "--title", "T"]),
        ("render_agents.py", ["--work-dir", "{gone}"]),
        ("review_ledger.py", ["start-round", "--issue", "7", "--root", "{gone}"]),
    ],
)
def test_a_directory_that_does_not_exist_stops_the_script(
    repo: Repo, tmp_path: Path, script: str, args: list[str]
) -> None:
    """``directory not found``, whose detail names the directory."""
    gone = str(tmp_path / "gone")
    result = repo.run(script, *(arg.replace("{gone}", gone) for arg in args))
    assert result.returncode == 2, (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    assert out["error"] == "directory not found"
    assert gone in out["detail"]
    assert result.stderr.startswith("error: directory not found: ") or "\nerror: directory not found: " in result.stderr


@pytest.mark.parametrize("script", ["check_doc_drift.py", "setup_task.py"])
def test_the_help_works_with_a_broken_settings_file(repo: Repo, script: str) -> None:
    """``--help`` reads no setting."""
    write_settings(repo.main, "not json")
    result = repo.run(script, "--help", command=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("usage:")


def _gone_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = tmp_path / "gone-cwd"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()


def test_a_gone_current_directory_stops_the_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The stop, not a traceback, when the script's directory is the current one and it is gone."""
    import sweep_sessions  # type: ignore[import-not-found]

    monkeypatch.setattr(sys, "argv", ["sweep_sessions.py"])
    _gone_cwd(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as exc:
        sweep_sessions.main()
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "directory not found"
    assert "current directory" in out["detail"]


def test_a_gone_current_directory_stops_the_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import finish_task  # type: ignore[import-not-found]

    _gone_cwd(tmp_path, monkeypatch)
    assert finish_task.main([]) == 2
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "error"
    assert out["error"] == "directory not found"
    assert "current directory" in out["detail"]


# --------------------------------------------------------------------------- #
# A base the settings cannot give stops the scripts that read it
# --------------------------------------------------------------------------- #

BASE_READERS = [
    "context.py",
    "create_pr.py",
    "epic_docs.py",
    "epic_ledger.py",
    "review_ledger.py",
    "render_agents.py",
    "run_reviewers.py",
    "before_merge.py",
    "finish_task.py",
    "abandon_task.py",
]
BAD_VALUE = {"project_prefix": "ZZ", "base_branch": "a..b"}
TASK_BRANCH = {"project_prefix": "ZZ", "base_branch": "ZZ_3"}


@pytest.mark.parametrize(
    ("script", "name", "content"),
    [
        *(
            pytest.param(script, "settings.json", BAD_VALUE, id=f"{script}-tracked-bad-value")
            for script in BASE_READERS
        ),
        # It reads the setting by itself, so it runs on each bad one.
        pytest.param("finish_task.py", "settings.json", TASK_BRANCH, id="finish_task.py-tracked-task-branch"),
        pytest.param("finish_task.py", "settings.local.json", {"base_branch": "main"}, id="finish_task.py-local-key"),
    ],
)
def test_every_base_reader_stops_before_its_first_side_effect(
    repo: Repo, script: str, name: str, content: object
) -> None:
    """Exit 2 ``bad project settings`` naming the file, no ``gh`` call, nothing changed."""
    if name == "settings.local.json":
        write_settings(repo.main, {"project_prefix": "ZZ"})
    path = write_settings(repo.main, content, name)
    before = repo.state()
    result = repo.run(script, *_scripts(repo)[script])
    assert result.returncode == 2, (result.stdout, result.stderr)
    out = json.loads(result.stdout)
    assert out["error"] == "bad project settings"
    assert out["detail"].startswith(str(path))
    assert repo.gh_calls() == []
    assert repo.state() == before


def test_every_base_reader_of_the_contract_is_run() -> None:
    callers = sorted(
        path.name
        for path in HARNESS_SCRIPTS.glob("*.py")
        if "require_setting(" in path.read_text(encoding="utf-8") and path.name != "task_base.py"
    )
    # setup_task.py is checked in-process (SPHarness/tests/test_setup_task.py); finish_task.py reads the setting itself, and
    # abandon_task.py by it.
    assert sorted((set(BASE_READERS) - {"finish_task.py", "abandon_task.py"}) | {"setup_task.py"}) == callers
    assert "task_base.setting(main_dir, names)" in (HARNESS_SCRIPTS / "finish_task.py").read_text(encoding="utf-8")


def test_the_render_of_next_step_warns_on_a_bad_base(repo: Repo) -> None:
    """The render called by ``next_step.py`` fails, with its existing warning."""
    path = write_settings(repo.main, {"project_prefix": "ZZ", "base_branch": "a..b"})
    result = repo.run(
        "next_step.py", "--next-cmd", "/create-plan", "--work-dir", str(repo.work), "--issue", "7", "--title", "T"
    )
    assert "warning: agent render failed" in result.stderr
    assert str(path) in result.stderr
