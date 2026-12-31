"""Behaviour of ``SPHarness/scripts/finish_task.py``.

A real git setup under ``tmp_path``, built from the sample project (a bare
origin, a main checkout on its base, a task worktree on the sample's branch of
issue 42), once per run for each of its variants and copied for each test
(``SPHarness/tests/_sample.py``), and the fake GitHub (``SPHarness/tests/_fake_github.py``): ``utils.run`` is
replaced by a runner that hands ``gh`` to it (a merge is a real merge in the throwaway
origin), passes ``git`` on, and plays the main checkout's stub scripts in this process. It plays the
local gate too, which the finish starts by ``processes.run_group``: a green one unless the test says otherwise. The
worktree starts with the record of a green run, for its first commit. The
runner refuses any command that would work outside ``tmp_path``. ``claude agents`` is played in the process
too (``SPHarness/tests/_in_process.py``).
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import runpy
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._ci_runs import ci_run
from SPHarness.tests._fake_github import FakeGitHub, FakeIssue
from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_PRODUCT,
    SAMPLE_SETTINGS,
    SAMPLE_TESTS,
    HarnessOrigin,
    Recorded,
    Sample,
    built_state,
    commit_on,
    copy_state,
    make_sample,
    make_submodule,
    refs_of,
    state_key,
    write_files,
)
from SPHarness.tests.conftest import (
    FakeClaude,
    harness_missing,
    is_archived,
    write_conversation,
    write_harness_python,
    write_notice,
    write_settings,
)

ISSUE = 42
pytestmark = pytest.mark.usefixtures("machine")

BRANCH = SAMPLE_NAMES.branch(ISSUE)
PR = 7
PR_URL = "https://github.com/acme/sample/pull/7"
KEYS = {"status", "message", "run", "answers", "failed", "pr", "pr_url", "close_session"}

# What the main checkout's own scripts are replaced by: they record their call. The verify stub stands for the
# project's after-merge step: two lines and a blank one, nothing (`.gate-silent`), or a failure
# (`.gate-fails`).
AFTER_MERGE_LINE = "Testmon baseline of main: copied from the worktree (main's tree is the worktree's)."
FAILED_LINE = "Warning: the testmon baseline of main was not refreshed: the seed did not start (no such interpreter)."
GATE_STUB = f"""\
import json, pathlib, sys
root = pathlib.Path(__file__).resolve().parents[2]
with open(root / ".gate-calls", "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
if (root / ".gate-fails").exists():
    print({FAILED_LINE!r})
    sys.exit(1)
if not (root / ".gate-silent").exists():
    print("a first line")
    print({AFTER_MERGE_LINE!r})
    print()
"""
RENDER_STUB = """\
import json, pathlib, sys
root = pathlib.Path(__file__).resolve().parents[2]
(root / ".rendered").write_text(json.dumps(sys.argv[1:]))
"""


def check(name: str, bucket: str) -> dict[str, str]:
    return {"name": name, "state": bucket.upper(), "bucket": bucket, "link": f"https://ci/{name}"}


GREEN = [check("Tests", "pass"), check("Lint", "pass")]
PENDING = [check("Tests", "pending"), check("Lint", "pass")]
RED = [check("Tests", "fail"), check("Lint", "pass")]


# --------------------------------------------------------------------------- #
# The throwaway repository
# --------------------------------------------------------------------------- #


@dataclass
class World:
    root: Path
    origin: Path
    main: Path
    work: Path
    branch: str = BRANCH
    base: str = SAMPLE_BASE
    harness: HarnessOrigin | None = None  # when the world's harness is a submodule

    def git(self, *args: str, cwd: Path | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=str(cwd or self.main), capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def origin_heads(self) -> set[str]:
        return set(refs_of(self.origin))

    def branch_head(self) -> str:
        return refs_of(self.origin)[self.branch]

    def local(self, branch: str) -> str | None:
        """The commit of the local ``branch``, ``None`` when it is not there."""
        return refs_of(self.main / ".git").get(branch)

    def commit(self, name: str) -> str:
        """Commit a new file ``name`` in the worktree."""
        (self.work / name).write_text(f"{name}\n")
        self.git("add", name, cwd=self.work)
        self.git("commit", "-q", "-m", name, cwd=self.work)
        return self.git("rev-parse", "HEAD", cwd=self.work)

    def push_from_elsewhere(self, branch: str, name: str) -> str:
        """Someone else commits ``name`` on ``branch`` and pushes it."""
        sample = Sample(root=self.root, origin=self.origin, main=self.main, env=dict(os.environ))
        return sample.push_from_elsewhere({name: f"{name}\n"}, branch, message=name)

    def gate_calls(self) -> list[list[str]]:
        calls = self.main / ".gate-calls"
        return [json.loads(line) for line in calls.read_text().splitlines()] if calls.exists() else []


def make_world(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    branch: str = BRANCH,
    settings: dict[str, Any] | None = None,
    base: str = SAMPLE_BASE,
    settings_text: str | None = None,
    submodule: bool = False,
) -> World:
    """The sample project, its task worktree on ``branch`` cut from ``origin/<base>``: a copy of the world built once
    per run for these arguments.

    The main checkout and the origin are on the sample's base; another
    ``base`` is pushed from it. ``settings`` updates the sample's tracked
    ``.sph/settings.json``; ``settings_text``, when given, is that file's raw
    text. Either is in the sample's one commit, as a file, so the main
    checkout stays clean and on the sample's base. ``submodule``: its
    ``SPHarness/`` is one, in the main checkout and in the worktree.
    """
    arguments = (branch, settings, base, settings_text, submodule)
    state = built_state(
        f"finish-world-{state_key(*arguments)}", lambda work: _build_world(work, monkeypatch, *arguments)
    )
    sample = Sample.at(tmp_path.resolve(), copy_state(state, tmp_path, monkeypatch))
    return World(
        root=sample.root,
        origin=sample.origin,
        main=sample.main,
        work=sample.worktrees / branch,
        branch=branch,
        base=base,
        harness=HarnessOrigin.at(sample.root) if submodule else None,
    )


def _build_world(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    branch: str,
    settings: dict[str, Any] | None,
    base: str,
    settings_text: str | None,
    submodule: bool,
) -> None:
    """The world of :func:`make_world`, built under ``root``."""
    files = {
        ".gitignore": ".testmondata*\n*.log\n.gate-*\n.rendered\n.sph/venv\n.sph/verify/\n",
        "SPHarness/scripts/verify.py": GATE_STUB,
        "SPHarness/scripts/render_agents.py": RENDER_STUB,
    }
    if settings is not None or settings_text is not None:
        files[".sph/settings.json"] = (
            settings_text if settings_text is not None else json.dumps({**SAMPLE_SETTINGS, **(settings or {})})
        )
    sample = make_sample(root, monkeypatch, files=files)
    world = World(
        root=sample.root,
        origin=sample.origin,
        main=sample.main,
        work=sample.worktrees / branch,
        branch=branch,
        base=base,
    )
    if submodule:
        make_submodule(sample.root, sample.main)
    if base != SAMPLE_BASE:
        world.git("push", "-q", "origin", f"{SAMPLE_BASE}:{base}")
        world.git("fetch", "-q", "origin")
    write_harness_python(world.main)  # the main checkout's harness environment
    world.git("worktree", "add", "-q", "-b", branch, str(world.work), f"origin/{base}")
    write_harness_python(world.work)
    if submodule:
        world.git("submodule", "--quiet", "update", "--init", "SPHarness", cwd=world.work)
    world.commit("feature.txt")
    world.git("push", "-q", "-u", "origin", branch, cwd=world.work)
    (world.work / ".testmondata").write_text("the worktree's baseline")
    import project_settings  # type: ignore[import-not-found]

    with contextlib.suppress(project_settings.SettingsError):  # a world whose settings are bad has no record
        passed(world.work, base)


def passed(tree: Path, base: str = SAMPLE_BASE) -> None:
    """The local gate passed ``tree`` as it is."""
    import gate_record  # type: ignore[import-not-found]

    gate_record.write(tree, gate_record.of_tree(tree), base)


# --------------------------------------------------------------------------- #
# The fake GitHub
# --------------------------------------------------------------------------- #


@dataclass
class Clock:
    t: float = 0.0
    sleeps: list[float] = field(default_factory=list)

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


# What the finish asks GitHub.
ASKED = {
    *("pr list", "pr view", "pr checks", "pr merge", "run list", "queue", "files", "repo view"),
    *("issue view", "issue edit", "issue close", "label list", "label create", "bulk", "read"),
}


@dataclass
class Gates:
    """The local gate, in the place of ``processes.run_group``: it passes, unless ``codes`` gives how the next runs end,
    and leaves its record when it passes and ``records``. ``runs`` holds the tree, the options, the base and the commit
    of each; ``during`` happens while the next one runs."""

    world: World
    codes: list[int] = field(default_factory=list)
    records: bool = True
    runs: list[tuple[Path, list[str], str, str]] = field(default_factory=list)
    during: Callable[[], object] | None = None

    def __call__(
        self, cmd: list[str], *, cwd: str, env: Mapping[str, str], stdout: int, stderr: int, grace: float
    ) -> subprocess.CompletedProcess[bytes]:
        tree = Path(cwd)
        assert tree in (self.world.work, self.world.main) and stdout == stderr != 1
        assert cmd[:3] == [str(tree / ".sph/venv/bin/python"), str(tree / "SPHarness/scripts/verify.py"), "--commit"]
        self.runs.append((tree, cmd[3:], env["GITHUB_BASE_REF"], self.world.git("rev-parse", "HEAD", cwd=tree)))
        during, self.during = self.during, None
        if during is not None:
            during()
        code = self.codes.pop(0) if self.codes else 0
        said = {0: "[verify] PASS", 1: "[verify] FAIL (check; no test was run)"}.get(
            code, "[verify] FAIL (lock could not run)"
        )
        os.write(stdout, f"[verify] whole output: .sph/verify/commit.log\n{said}\n".encode())
        if code == 0 and self.records:
            passed(tree, env["GITHUB_BASE_REF"])
        return subprocess.CompletedProcess(cmd, code)


class Runner:
    """Stands in for ``utils.run``: ``gh`` is the fake GitHub, ``git`` runs for real, and the main checkout's stub scripts
    are played in this process, or run for real too with ``real_scripts``. It refuses any command that would work outside
    the throwaway repository."""

    def __init__(
        self, world: World, real_run: Callable[..., subprocess.CompletedProcess[str]], github: FakeGitHub
    ) -> None:
        self.world = world
        self.real_run = real_run
        self.github = github
        self.fail_git: tuple[str, ...] | None = None  # a git command (its words after -C <dir>) that fails
        # A git command that is done, and what its caller gets in place of its answer.
        self.cut_git: tuple[tuple[str, ...], Callable[[], subprocess.CompletedProcess[str]]] | None = None
        self.real_scripts = False

    def _inside(self, path: str | os.PathLike[str]) -> bool:
        return Path(path).resolve().is_relative_to(self.world.root)

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            where = cmd[2] if cmd[1] == "-C" else (kwargs.get("cwd") or os.getcwd())
            assert self._inside(where), f"git outside the throwaway repository: {cmd}"
            words = tuple(cmd[3:] if cmd[1] == "-C" else cmd[1:])
            while words[:1] == ("-c",):  # a setting given for this command
                words = words[2:]
            if self.fail_git is not None and words[: len(self.fail_git)] == self.fail_git:
                return subprocess.CompletedProcess(cmd, 1, "", "fatal: the remote hung up")
            done = self.real_run(cmd, **kwargs)
            if self.cut_git is not None and words[: len(self.cut_git[0])] == self.cut_git[0]:
                (_words, answer), self.cut_git = self.cut_git, None
                return answer()
            return done
        if cmd[0] == str(self.world.main / ".sph" / "venv" / "bin" / "python"):
            assert self._inside(cmd[1]), f"a script outside the throwaway repository: {cmd}"
            return self.real_run(cmd, **kwargs) if self.real_scripts else _play(cmd)
        assert self._inside(kwargs.get("cwd") or os.getcwd()), f"gh outside the throwaway repository: {cmd}"
        return self.github(cmd, **kwargs)


def _play(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """What ``python <script> <arguments>`` gives, the script played in this process."""
    out, err, code = io.StringIO(), io.StringIO(), 0
    with pytest.MonkeyPatch.context() as patch, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        patch.setattr(sys, "argv", cmd[1:])
        try:
            runpy.run_path(cmd[1], run_name="__main__")
        except SystemExit as exc:
            code = int(exc.code or 0)
    return subprocess.CompletedProcess(cmd, code, out.getvalue(), err.getvalue())


def changed(*paths: str) -> list[dict[str, str]]:
    """The files of a pull request, as GitHub gives them."""
    return [{"path": path} for path in paths]


@dataclass
class Env:
    world: World
    gh: FakeGitHub
    pr: dict[str, Any]  # the pull request of the task, whether GitHub still has it or not
    runner: Runner
    clock: Clock
    wall: dict[str, float]
    module: Any
    gates: Gates
    # ``claude rm`` is faked: the ids it was given, and its answer per id (``None`` = removed).
    removed: list[str] = field(default_factory=list)
    rm_errors: dict[str, str] = field(default_factory=dict)

    @property
    def issue(self) -> FakeIssue:
        """The task's."""
        return self.gh.issue(int(self.world.branch.rpartition("_")[2]))


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return make_env(make_world(tmp_path, monkeypatch), monkeypatch)


def make_env(world: World, monkeypatch: pytest.MonkeyPatch) -> Env:
    import finish_task  # type: ignore[import-not-found]
    import pr_ready  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    # The finish is the worktree's own, as in a task.
    monkeypatch.setattr(finish_task, "_SCRIPT", world.work / "SPHarness" / "scripts" / "finish_task.py")
    # finish_task changes the process's directory: this restores it afterwards.
    monkeypatch.chdir(world.root)
    github = FakeGitHub(origin=str(world.origin), runs=[ci_run("CI")], only=ASKED)
    # Its text names no issue: these tests are about the issue that the merge leaves open.
    files = changed("SPHarness/scripts/tool.py")
    pr = github.add_pr(world.branch, PR, baseRefName=world.base, checks=GREEN, files=files)
    fake = Runner(world, utils.run, github)
    clock = Clock()
    wall = {"t": 1_000_000.0}
    monkeypatch.setattr(utils, "run", fake)
    monkeypatch.setattr(finish_task, "run", fake)
    monkeypatch.setattr(pr_ready, "_now", clock.now)
    monkeypatch.setattr(pr_ready, "_sleep", clock.sleep)
    monkeypatch.setattr(finish_task, "_now", lambda: wall["t"])
    gates = Gates(world)
    monkeypatch.setattr(finish_task.processes, "run_group", gates)
    env = Env(world=world, gh=github, pr=pr, runner=fake, clock=clock, wall=wall, module=finish_task, gates=gates)
    env.issue.labels = ["kind:feature", "target:factory"]
    # A finish runs on a developer's machine, even when CI runs these tests.
    for name in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(name, raising=False)
    # No test removes a real session, and none runs as the session that runs the tests.
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    # The records and the guard's files stay inside the throwaway repository's directory.
    monkeypatch.setenv("SPH_SESSIONS_DIR", str(world.root / "sph-sessions"))

    def remove_session(session: str, timeout: int = 0) -> str | None:
        env.removed.append(session)
        return env.rm_errors.get(session)

    monkeypatch.setattr(finish_task.claude_cli, "remove_session", remove_session)
    return env


def finish(
    env: Env, capsys: pytest.CaptureFixture[str], *flags: str, work_dir: Path | None = None, wait: int | None = None
) -> dict[str, Any]:
    """One run, which waits ``wait`` seconds for CI in place of the script's own ``WAIT_S``."""
    with pytest.MonkeyPatch.context() as patch:
        if wait is not None:
            patch.setattr(env.module, "WAIT_S", wait)
        rc = env.module.main(["--work-dir", str(work_dir or env.world.work), *flags])
    out = json.loads(capsys.readouterr().out)
    assert set(out) == KEYS, out
    assert rc == env.module.EXIT_CODES[out["status"]]
    assert isinstance(out["message"], str) and out["message"]
    for listed in env.gh.asked("pr", "list"):
        assert listed[3:7] == ["--head", env.world.branch, "--state", "all"], listed
    return out


def run_answer(env: Env, capsys: pytest.CaptureFixture[str], out: dict[str, Any], answer: str) -> dict[str, Any]:
    """Run the command that ``out``, a question, gives for its answer that starts with ``answer``."""
    [command] = [each["run"] for each in out["answers"] if each["answer"].startswith(answer)]
    words = shlex.split(command)
    assert words[:4] == ["python", "SPHarness/scripts/finish_task.py", "--work-dir", str(env.world.work)]
    return finish(env, capsys, *words[4:])


def assert_untouched(env: Env) -> None:
    """Nothing was merged and nothing was removed."""
    assert env.gh.asked("pr", "merge") == []
    assert env.pr["state"] != "MERGED"
    assert env.world.work.is_dir()
    assert BRANCH in env.world.origin_heads()
    assert env.world.gate_calls() == []


def local_branch(env: Env) -> bool:
    return env.world.local(BRANCH) is not None


def assert_cleaned(env: Env) -> None:
    """The worktree is gone, and the branch, on origin and here."""
    assert not env.world.work.exists()
    assert BRANCH not in env.world.origin_heads()
    assert not local_branch(env)
    assert str(env.world.work) not in env.world.git("worktree", "list", "--porcelain")


# --------------------------------------------------------------------------- #
# An open PR, green: merged and cleaned up
# --------------------------------------------------------------------------- #


def test_green_pr_is_merged_and_everything_follows(env: Env, capsys) -> None:
    """Its two scripts are run as they are, by the main checkout's interpreter; elsewhere they are played."""
    head = env.world.branch_head()
    env.runner.real_scripts = True
    out = finish(env, capsys)

    assert out["status"] == "done"
    assert (out["pr"], out["pr_url"]) == (PR, PR_URL)
    # Exactly the validated head, and no --admin.
    assert env.gh.asked("pr", "merge") == [["gh", "pr", "merge", str(PR), "--merge", "--match-head-commit", head]]
    # Main is fast-forwarded to the merge, and its agents are rendered by its own script.
    assert env.world.git("rev-parse", "HEAD") == env.world.git(
        "rev-parse", f"refs/heads/{SAMPLE_BASE}", cwd=env.world.origin
    )
    assert (env.world.main / "feature.txt").is_file()
    assert json.loads((env.world.main / ".rendered").read_text()) == ["--work-dir", str(env.world.main)]
    # Main's own after-merge step ran in it, with the worktree; its last line is reported.
    assert env.world.gate_calls() == [["--after-merge", str(env.world.work)]]
    assert AFTER_MERGE_LINE in out["message"].splitlines()
    assert "a first line" not in out["message"]
    assert_cleaned(env)
    assert "What this merge unblocked" in out["message"]
    assert out["answers"] == [] and out["run"] is None
    # An issue with no base label gets the one of the base, which is made; GitHub closes it, the finish does not.
    assert "PR #7 is merged into trunk." in out["message"]
    assert "Main checkout fast-forwarded to origin/trunk." in out["message"]
    assert env.issue.labels == ["kind:feature", "target:factory", "base:trunk"] and "base:trunk" in env.gh.labels
    assert env.issue.state == "OPEN" and env.gh.asked("issue", "close") == []
    # With no record of the task's sessions, none is removed.
    assert env.removed == [] and out["close_session"] is None
    # GitHub is asked each fact once: the files that the release hint reads too, the merge being into the setting base.
    assert [cmd[1:3] for cmd in env.gh.calls] == [
        ["pr", "list"],
        ["issue", "view"],
        ["pr", "view"],
        ["run", "list"],
        ["pr", "checks"],
        ["pr", "merge"],
        ["pr", "view"],
        ["issue", "view"],
        ["label", "list"],
        ["label", "create"],
        ["issue", "edit"],
        ["repo", "view"],
        ["api", "graphql"],
        ["api", "--paginate"],
    ]


def test_ci_that_finishes_during_the_wait_is_merged_in_the_same_run(env: Env, capsys, monkeypatch) -> None:
    """Run from a subdirectory of the worktree, with no ``--work-dir``."""
    env.gh.answers["pr checks"] = [PENDING, PENDING, PENDING, GREEN]  # the first one before the local gate is looked at
    monkeypatch.chdir(env.world.work / "docs")
    rc = env.module.main([])
    out = json.loads(capsys.readouterr().out)
    assert (rc, out["status"]) == (0, "done")
    assert env.clock.sleeps == [15, 15]
    assert_cleaned(env)


# --------------------------------------------------------------------------- #
# The baseline of main after the merge
# --------------------------------------------------------------------------- #


def test_a_step_that_prints_nothing_adds_no_line(env: Env, capsys) -> None:
    """A project with no ``after_merge``: ``verify.py`` prints nothing, and the finish reports nothing."""
    (env.world.main / ".gate-silent").touch()
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert env.world.gate_calls() == [["--after-merge", str(env.world.work)]]
    assert not [line for line in out["message"].splitlines() if "after-merge" in line or "baseline" in line]


def test_a_failed_step_is_a_warning_that_names_the_command(env: Env, capsys) -> None:
    (env.world.main / ".gate-fails").touch()
    out = finish(env, capsys)
    assert out["status"] == "done"
    [warning] = [line for line in out["message"].splitlines() if "after-merge" in line]
    assert warning.startswith("Warning: ")
    assert f"python SPHarness/scripts/verify.py --after-merge {env.world.work}" in warning
    assert FAILED_LINE in warning
    assert_cleaned(env)


def test_without_the_harness_environment_each_step_is_a_warning(env: Env, capsys) -> None:
    """The render and the after-merge step are skipped, each with the message; the finish goes on."""
    (env.world.main / ".sph" / "venv" / "bin" / "python").unlink()
    out = finish(env, capsys)
    assert out["status"] == "done"
    message = harness_missing(env.world.main)
    warnings = [line for line in out["message"].splitlines() if message in line]
    assert len(warnings) == 2 and all(line.startswith("Warning: ") for line in warnings)
    assert not (env.world.main / ".rendered").exists()
    assert env.world.gate_calls() == []
    assert_cleaned(env)


def test_a_failed_render_is_a_warning(env: Env, capsys) -> None:
    script = env.world.main / "SPHarness" / "scripts" / "render_agents.py"
    script.write_text("import sys\nprint('error: no model policy row', file=sys.stderr)\nsys.exit(1)\n")
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert "the agents could not be rendered on main (error: no model policy row)" in out["message"]
    assert_cleaned(env)


# --------------------------------------------------------------------------- #
# What the merge unblocked, and the release hint
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("files", "hint"),
    [
        # The product's tests and docs ship in no release; its code does.
        ([f"{SAMPLE_TESTS}/test_load.py", "docs/product/glossary.md", f"{SAMPLE_PRODUCT}/core/load.py"], True),
        (["SPHarness/scripts/x.py", "SPHarness/docs/rules.md"], False),
    ],
)
def test_release_is_suggested_when_product_code_was_merged(env: Env, capsys, files: list[str], hint: bool) -> None:
    """A merge into the setting base of a path ``targets.Classes`` calls shipped.

    The fake knows no ``gh pr diff``, which GitHub refuses above 20,000 lines.
    """
    env.pr["files"] = changed(*files)
    out = finish(env, capsys)
    assert ("/sph-release" in out["message"]) is hint
    assert len(env.gh.asked("api", "--paginate")) == 1


def test_release_is_suggested_for_a_product_file_on_the_second_page(env: Env, capsys) -> None:
    """GitHub gives the list of files page by page."""
    factory = [f"SPHarness/scripts/{n}.py" for n in range(env.gh.page_size)]
    env.pr["files"] = changed(*factory, f"{SAMPLE_PRODUCT}/core/load.py")
    assert "/sph-release" in finish(env, capsys)["message"]


@pytest.mark.real_paths
def test_the_release_is_told_by_the_paths_of_the_main_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """The worktree, whose own setting differs, is about to go. The main checkout is on another branch,
    so that the merge does not bring it the worktree's setting."""
    world = make_world(tmp_path, monkeypatch, settings={"paths": {"shipped": ["lib/"]}})
    world.git("checkout", "-q", "-b", "elsewhere")
    write_settings(world.work, {**SAMPLE_SETTINGS, "paths": {"factory": ["lib/"]}})
    world.git("commit", "-q", "-am", "paths", cwd=world.work)
    world.git("push", "-q", "origin", world.branch, cwd=world.work)
    env = make_env(world, monkeypatch)
    env.pr["files"] = changed("lib/a.py")
    assert "/sph-release" in finish(env, capsys)["message"]


@pytest.mark.real_paths
def test_a_merge_of_the_harness_is_released_where_the_setting_ships_it(env: Env, capsys) -> None:
    """The harness's own repository ships the harness: a change of it calls for a release there."""
    write_settings(env.world.main, {**SAMPLE_SETTINGS, "paths": {"shipped": ["SPHarness/"]}})
    env.pr["files"] = changed("SPHarness/docs/rules.md")
    assert "/sph-release" in finish(env, capsys)["message"]


@pytest.mark.real_paths
def test_paths_that_cannot_be_used_suggest_no_release(env: Env, capsys) -> None:
    """The merge is done by then: no release is suggested, a warning says why."""
    settings = {key: value for key, value in SAMPLE_SETTINGS.items() if key != "paths"}
    path = write_settings(env.world.main, settings)
    env.pr["files"] = changed(f"{SAMPLE_PRODUCT}/a.py")
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert "/sph-release" not in out["message"]
    [warning] = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
    assert f"{path}: paths is missing" in warning
    assert not env.world.work.exists()


# --------------------------------------------------------------------------- #
# An open PR that is not ready
# --------------------------------------------------------------------------- #


def test_pending_ci_is_a_wait(env: Env, capsys, monkeypatch) -> None:
    monkeypatch.setattr(env.module, "WAIT_S", 30)
    env.pr["checks"] = PENDING
    out = finish(env, capsys)
    assert out["status"] == "waiting"
    assert env.clock.sleeps == [15, 15]
    assert out["run"] == f"python SPHarness/scripts/finish_task.py --work-dir {env.world.work}"
    assert "1 of 2 check(s) pending: Tests" in out["message"]
    assert_untouched(env)


def test_a_long_wait_becomes_a_question(env: Env, capsys) -> None:
    env.pr["checks"] = PENDING
    statuses = []
    for minutes in (0, 10, 20, 31, 34, 50, 61):
        env.wall["t"] = 1_000_000.0 + minutes * 60
        out = finish(env, capsys, wait=0)
        statuses.append(out["status"])
    assert statuses == ["waiting", "waiting", "waiting", "question", "waiting", "waiting", "question"]
    command = f"python SPHarness/scripts/finish_task.py --work-dir {env.world.work}"
    assert out["answers"] == [
        {"answer": "keep waiting", "run": command},
        {"answer": "stop and leave everything as it is", "run": None},
        {"answer": "merge anyway", "run": f"{command} --merge-anyway"},
    ]
    assert out["message"].endswith("Keep waiting, stop, or merge anyway?")
    assert_untouched(env)


def test_the_wait_starts_again_for_a_new_commit_and_after_a_pause(env: Env, capsys) -> None:
    env.pr["checks"] = PENDING
    finish(env, capsys, wait=0)
    env.wall["t"] += 25 * 60
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    # A new commit: its CI has just started.
    env.world.push_from_elsewhere(BRANCH, "fix.txt")
    env.wall["t"] += 10 * 60
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    # Nobody ran finish-task for two hours: that was not a wait.
    env.wall["t"] += 120 * 60
    assert finish(env, capsys, wait=0)["status"] == "waiting"


def test_a_failed_check_blocks(env: Env, capsys) -> None:
    env.pr["checks"] = RED
    out = finish(env, capsys)
    assert out["status"] == "blocked"
    assert out["failed"] == [{"name": "Tests", "link": "https://ci/Tests", "log": True}]
    assert "https://ci/Tests" in out["message"]
    assert "no log" not in out["message"]
    assert env.clock.sleeps == []
    assert_untouched(env)


@pytest.mark.parametrize("conclusion", ["startup_failure", "cancelled"])
def test_a_run_with_no_job_is_said_to_have_no_log(env: Env, capsys, conclusion: str) -> None:
    """Its link is what there is to open: nobody is sent to read its log."""
    env.gh.runs = [ci_run("CI", conclusion=conclusion, number=9)]
    out = finish(env, capsys)
    assert out["status"] == "blocked"
    [line] = [line for line in out["message"].splitlines() if line.startswith("- ")]
    assert "no log" in line and conclusion in line and "https://ci/runs/9" in line
    assert [(each["link"], each["log"]) for each in out["failed"]] == [("https://ci/runs/9", False)]
    assert_untouched(env)


def test_merge_anyway_merges_without_green_checks(env: Env, capsys) -> None:
    env.pr["checks"] = RED
    head = env.world.branch_head()
    out = finish(env, capsys, "--merge-anyway")
    assert out["status"] == "done"
    assert env.gh.asked("pr", "merge") == [
        ["gh", "pr", "merge", str(PR), "--merge", "--match-head-commit", head, "--admin"]
    ]
    assert env.clock.sleeps == []
    assert_cleaned(env)


def test_merge_anyway_on_a_green_pr_is_a_plain_merge(env: Env, capsys) -> None:
    finish(env, capsys, "--merge-anyway")
    assert "--admin" not in env.gh.asked("pr", "merge")[0]


@pytest.mark.parametrize("blocker", ["draft", "conflict", "uncommitted", "unpushed", "base-changed"])
def test_what_merge_anyway_cannot_get_past(env: Env, capsys, blocker: str) -> None:
    """The blockers are checked before the flag: what blocks a plain run blocks this one."""
    if blocker == "draft":
        env.pr["isDraft"] = True
    elif blocker == "conflict":
        env.pr.update(mergeable="CONFLICTING", mergeStateStatus="DIRTY")
    elif blocker == "uncommitted":
        (env.world.work / "notes.txt").write_text("not committed\n")
    elif blocker == "base-changed":
        env.issue.labels.append("base:integration")
    else:
        env.world.commit("local-only.txt")
    out = finish(env, capsys, "--merge-anyway")
    assert out["status"] == "blocked"
    assert f"- {blocker}:" in out["message"]
    assert_untouched(env)


# --------------------------------------------------------------------------- #
# The local gate, on what will land
# --------------------------------------------------------------------------- #

STORY = "docs/stories/SMP-9.story.md"


def _state_of(env: Env) -> tuple[str, str, str]:
    """What a run that merges nothing leaves as it was: the worktree's commit, its files, the branch on GitHub."""
    git, work = env.world.git, env.world.work
    return git("rev-parse", "HEAD", cwd=work), git("status", "--porcelain", cwd=work), env.world.branch_head()


def _brought(out: dict[str, Any]) -> list[str]:
    return [line for line in out["message"].splitlines() if line.startswith("Brought from")]


def test_a_moved_base_is_merged_and_checked_before_the_merge(env: Env, capsys) -> None:
    """The gate runs on the branch that holds the base; the merge of the base is pushed before CI is read on it."""
    world, head = env.world, env.world.branch_head()
    theirs = world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    pushed_first = []
    env.gates.during = lambda: pushed_first.append(world.branch_head() != head)
    out = finish(env, capsys)
    assert out["status"] == "done", out
    [(tree, options, base, commit)] = env.gates.runs
    assert (tree, options, base, pushed_first) == (world.work, [], SAMPLE_BASE, [False])
    assert world.git("rev-parse", f"{commit}^1", f"{commit}^2").split() == [head, theirs]
    [merged] = env.gh.asked("pr", "merge")
    assert merged[merged.index("--match-head-commit") + 1] == commit and "--admin" not in merged
    # The checks were read again once GitHub had that commit.
    assert [cmd[4] for cmd in env.gh.asked("run", "list")] == [head, commit]
    [line] = _brought(out)
    assert "theirs.txt" in line and commit[:10] in line and "[verify] PASS" in line
    assert out["message"].splitlines()[1] == line  # it opens the report
    assert_cleaned(env)


def test_a_content_already_passed_runs_no_gate(env: Env, capsys) -> None:
    write_files(env.world.work, {STORY: "# A story\n"})
    env.world.git("add", "-A", cwd=env.world.work)
    env.world.git("commit", "-q", "-m", "the ledger", cwd=env.world.work)
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)
    head = env.world.branch_head()
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == []
    assert env.gh.asked("pr", "merge")[0][6] == head


def test_a_content_not_passed_yet_runs_the_gate(env: Env, capsys) -> None:
    """Of a commit pushed from elsewhere, which the worktree takes first."""
    head = env.world.push_from_elsewhere(BRANCH, "fix.txt")
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert env.gates.runs == [(env.world.work, [], SAMPLE_BASE, head)]
    assert _brought(out) == [] and "[verify] PASS" in out["message"].splitlines()[1]


def test_a_base_moved_by_neutral_paths_changes_nothing(env: Env, capsys) -> None:
    head = env.world.branch_head()
    env.world.push_from_elsewhere(SAMPLE_BASE, "README.md")
    _elsewhere(env).push_from_elsewhere({STORY: "# A story\n"})
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == []
    assert env.gh.asked("pr", "merge")[0][6] == head
    assert "Warning" not in out["message"]


@pytest.mark.parametrize("submodule", [False, True], ids=["directory", "submodule"])
def test_a_red_gate_pushes_nothing_and_undoes_the_merge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys, submodule: bool
) -> None:
    """Of the submodule too, when the base had moved it. The user's "merge anyway" then goes through."""
    env = make_env(make_world(tmp_path, monkeypatch, submodule=submodule), monkeypatch)
    inside = []
    if submodule:
        new = _harness(env).version({"base.py": "base\n"})
        _harness(env).recorded_elsewhere(new)
        old = _inside(env, env.world.work)
        env.gates.during = lambda: inside.append(_inside(env, env.world.work))
    else:
        env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    before = _state_of(env)
    env.gates.codes = [1]
    out = finish(env, capsys)
    assert (out["status"], out["failed"]) == ("blocked", [])
    assert len(env.gates.runs) == 1 and env.gates.runs[0][3] != before[0]
    assert _state_of(env) == before
    for said in (
        "[verify] FAIL (check; no test was run)",
        str(env.world.work / ".sph/verify/commit.log"),
        f"git merge origin/{SAMPLE_BASE}",
        "python SPHarness/scripts/verify.py --commit",
        '"merge anyway"',
    ):
        assert said in out["message"], said
    if submodule:
        assert inside == [new] and _inside(env, env.world.work) == old
        assert UPDATE in out["message"]
    assert_untouched(env)
    assert finish(env, capsys, "--merge-anyway")["status"] == "done"
    assert len(env.gates.runs) == 1


def test_a_red_gate_without_a_moved_base_blocks_too(env: Env, capsys) -> None:
    env.world.push_from_elsewhere(BRANCH, "fix.txt")
    env.gates.codes = [1]
    out = finish(env, capsys)
    assert out["status"] == "blocked" and "git merge" not in out["message"]
    assert_untouched(env)


@pytest.mark.parametrize("case", ["could not run", "killed", "no record", "no environment", "stopped"])
def test_a_gate_that_gives_no_answer_is_an_error(env: Env, capsys, case: str) -> None:
    import processes  # type: ignore[import-not-found]

    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    before = _state_of(env)
    if case in ("could not run", "killed"):
        env.gates.codes = [2 if case == "could not run" else -9]
    elif case == "no record":
        env.gates.records = False
    elif case == "no environment":
        (env.world.work / ".sph/venv/bin/python").unlink()
    else:

        def stop() -> None:
            raise processes.Stopped(15)

        env.gates.during = stop
    out = finish(env, capsys)
    assert out["status"] == "error"
    assert "Nothing was merged or pushed." in out["message"]
    assert ("SIGTERM" in out["message"]) is (case == "stopped")
    assert _state_of(env) == before
    assert_untouched(env)


# A ``verify.py`` whose part does not end when it is asked to: it ends itself once it has killed it, after the limit of a
# part, here 0.5 second. The signal is blocked, so that the system keeps it until it is waited for.
_SLOW_TO_STOP = """
import pathlib, signal, time
signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTERM])
signal.alarm(60)
pathlib.Path("there").touch()
signal.sigwait([signal.SIGTERM])
time.sleep(1.5)
print("[verify] stopped by SIGTERM")
"""
_STOPPED_GATE = """
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import finish_task, processes
processes.GRACE = 0.5
try:
    finish_task._run_gate(pathlib.Path.cwd(), "main")
except processes.Stopped as stopped:
    print(stopped)
"""


def test_a_finish_that_is_stopped_lets_the_gate_kill_its_part(tmp_path: Path) -> None:
    """Killed first, the gate would leave its part, in a session of its own, at work in the worktree."""
    write_files(tmp_path, {"SPHarness/scripts/verify.py": _SLOW_TO_STOP})
    write_harness_python(tmp_path)
    command = [sys.executable, "-c", _STOPPED_GATE, str(HARNESS_SCRIPTS)]
    run = subprocess.Popen(command, cwd=tmp_path, stdout=subprocess.PIPE, text=True)
    while not (tmp_path / "there").exists():
        assert run.poll() is None
        time.sleep(0.02)
    run.send_signal(signal.SIGTERM)
    assert run.communicate(timeout=30)[0] == "SIGTERM\n"
    assert (tmp_path / ".sph/verify/finish.log").read_text(encoding="utf-8") == "[verify] stopped by SIGTERM\n"


def test_a_base_that_moves_during_ci_starts_over(env: Env, capsys, monkeypatch) -> None:
    """As often as it does; the report names what came each time, and how many times."""
    import pr_ready  # type: ignore[import-not-found]

    names = ["second.txt", "third.txt"]
    env.world.push_from_elsewhere(SAMPLE_BASE, "first.txt")
    env.pr["checks"] = PENDING

    def sleep(seconds: float) -> None:
        env.clock.sleep(seconds)
        if names:
            env.world.push_from_elsewhere(SAMPLE_BASE, names.pop(0))
        env.pr["checks"] = GREEN

    monkeypatch.setattr(pr_ready, "_sleep", sleep)
    for _ in range(2):
        out = finish(env, capsys)
        assert out["status"] == "waiting" and "starts over" in out["message"]
        assert out["run"] == f"python SPHarness/scripts/finish_task.py --work-dir {env.world.work}"
        env.pr["checks"] = PENDING
    out = finish(env, capsys)
    assert out["status"] == "done", out
    assert [name for line in _brought(out) for name in ("first", "second", "third") if name in line] == [
        *("first", "second", "third")
    ]
    assert "3 times" in out["message"]
    assert len(env.gates.runs) == 3 and len(env.gh.asked("pr", "merge")) == 1
    assert "Warning" not in out["message"]


def test_a_red_ci_on_the_pushed_merge_says_what_was_pushed(env: Env, capsys) -> None:
    """The branch holds a commit that nobody here made by hand: the user is told, though nothing is merged."""
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    env.gh.answers["pr checks"] = [GREEN, RED]
    out = finish(env, capsys)
    assert out["status"] == "blocked" and [each["name"] for each in out["failed"]] == ["Tests"]
    [line] = _brought(out)
    assert "theirs.txt" in line and env.world.branch_head()[:10] in line
    assert env.gh.asked("pr", "merge") == [] and env.world.work.is_dir()


def test_a_branch_that_moves_while_the_gate_runs_starts_over(env: Env, capsys) -> None:
    """The push of the merge is refused: it is undone, and the next run takes the new commit."""
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    before = env.world.git("rev-parse", "HEAD", cwd=env.world.work)
    env.gates.during = lambda: env.world.push_from_elsewhere(BRANCH, "fix.txt")
    out = finish(env, capsys)
    assert out["status"] == "waiting" and _state_of(env)[:2] == (before, "")
    assert env.gh.asked("pr", "merge") == []
    out = finish(env, capsys)
    assert out["status"] == "done" and len(_brought(out)) == 1
    assert (env.world.main / "fix.txt").is_file() and (env.world.main / "theirs.txt").is_file()


@pytest.mark.parametrize("failing", ["fetch", "push"])
def test_a_base_that_cannot_be_fetched_nor_the_merge_pushed_is_an_error(env: Env, capsys, failing: str) -> None:
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    before = _state_of(env)
    env.runner.fail_git = (failing,)
    out = finish(env, capsys)
    assert out["status"] == "error" and "the remote hung up" in out["message"]
    assert "Nothing was merged or pushed." in out["message"]
    assert _state_of(env) == before


def test_a_pushed_merge_that_github_does_not_show_yet_is_waited_for(env: Env, capsys) -> None:
    """By the run that pushed it, then by the next one: it is no local work."""
    head = env.world.branch_head()
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    env.pr["headRefOid"] = head
    for _ in range(2):
        out = finish(env, capsys)
        assert out["status"] == "waiting" and "does not show" in out["message"]
        assert env.clock.sleeps
        env.clock.sleeps.clear()
    del env.pr["headRefOid"]
    out = finish(env, capsys)
    assert out["status"] == "done" and len(env.gates.runs) == 1 and len(_brought(out)) == 1


def test_the_report_names_every_commit_that_was_brought(env: Env, capsys) -> None:
    """However many, the neutral ones too: the merge brings them."""
    names = [*(f"theirs-{number}.txt" for number in range(12)), "README.md"]
    for name in names:
        env.world.push_from_elsewhere(SAMPLE_BASE, name)
    out = finish(env, capsys)
    [line] = _brought(out)
    assert [name for name in names if f" {name}" not in line] == []


def test_a_second_finish_in_the_same_worktree_touches_nothing(env: Env, capsys) -> None:
    """Started while the first one is in its gate, whose merge it would undo."""
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    seen: list[Any] = []

    def second() -> None:
        before = _state_of(env)
        seen.append((finish(env, capsys), _state_of(env) == before))

    env.gates.during = second
    out = finish(env, capsys)
    [(other, untouched)] = seen
    assert other["status"] == "error" and "another finish" in other["message"] and untouched
    assert "No merge of the base was pushed" in other["message"]
    assert out["status"] == "done" and len(_brought(out)) == 1


def test_a_second_finish_says_that_the_first_one_pushed(env: Env, capsys) -> None:
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    env.pr["checks"] = PENDING
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    pushed = env.world.branch_head()
    env.world.push_from_elsewhere(SAMPLE_BASE, "again.txt")
    seen: list[dict[str, Any]] = []
    env.gates.during = lambda: seen.append(finish(env, capsys))
    finish(env, capsys, wait=0)
    assert seen[0]["status"] == "error" and pushed[:10] in seen[0]["message"]


def test_a_red_gate_is_said_though_its_merge_cannot_be_undone(env: Env, capsys) -> None:
    """The gate rewrote a file that the base had changed too: nothing of it is dropped, and the user is told which."""
    source = f"{SAMPLE_PRODUCT}/__init__.py"
    _elsewhere(env).push_from_elsewhere({source: "theirs\n"})
    before, path = _state_of(env), env.world.work / source
    env.gates.during = lambda: path.write_text("formatted\n")
    env.gates.codes = [1, 1]
    out = finish(env, capsys)
    assert out["status"] == "blocked" and "[verify] FAIL (check; no test was run)" in out["message"]
    assert "could not be undone" in out["message"] and source in out["message"]
    assert "was undone" not in out["message"] and path.read_text() == "formatted\n"
    out = finish(env, capsys)
    assert out["status"] == "error" and source in out["message"]
    # Once the user dropped it, the next run undoes the merge.
    env.world.git("checkout", "-q", "--", source, cwd=env.world.work)
    assert finish(env, capsys)["status"] == "blocked"
    assert _state_of(env) == before


def test_a_merge_is_undone_though_the_base_records_a_commit_of_no_branch(sub_env: Env, capsys) -> None:
    """The harness's branch was squashed and deleted after the base took a commit of it: that is no work of the
    worktree's."""
    harness = _harness(sub_env)
    pinned = harness.version({"a.py": "a\n"}, branch="side")
    harness.recorded_elsewhere(pinned)
    harness.drop("side")
    before, old = _state_of(sub_env), _inside(sub_env, sub_env.world.work)
    sub_env.gates.codes = [1]
    out = finish(sub_env, capsys)
    assert out["status"] == "blocked", out
    assert _state_of(sub_env) == before and _inside(sub_env, sub_env.world.work) == old


def test_a_gate_with_no_record_in_a_shell_that_says_ci_names_the_cause(env: Env, capsys, monkeypatch) -> None:
    env.world.push_from_elsewhere(BRANCH, "fix.txt")
    env.gates.records = False
    assert "GITHUB_ACTIONS" not in finish(env, capsys)["message"]
    monkeypatch.setenv("CI", "1")
    out = finish(env, capsys)
    assert out["status"] == "error" and "CI or GITHUB_ACTIONS" in out["message"] and "unset" in out["message"]


LIBRARY = "my lib"


def _repository(env: Env, name: str, files: dict[str, str]) -> HarnessOrigin:
    """A repository of its own, beside the project's, with one commit."""
    root = env.world.root
    made = HarnessOrigin(origin=root / f"{name}.git", clone=root / name)
    made.git("init", "-q", "--bare", str(made.origin), cwd=root)
    made.git("clone", "-q", str(made.origin), str(made.clone), cwd=root)
    write_files(made.clone, files)
    made.git("add", "-A")
    made.git("commit", "-q", "--allow-empty", "-m", "first")
    made.git("push", "-q", "origin", f"HEAD:{SAMPLE_BASE}")
    return made


def _with_a_library(env: Env) -> HarnessOrigin:
    """The project holds a submodule of its own, which holds another one; the worktree has filled both, and they hold
    files that git ignores. The repository of the first."""
    world = env.world
    library = _repository(env, "library", {".gitignore": "*.log\n", "lib.py": "1\n"})
    nested = _repository(env, "nested", {".gitignore": "*.log\n", "dep.py": "1\n"})
    library.git("submodule", "--quiet", "add", f"file://{nested.origin}", "dep")
    library.git("commit", "-q", "-m", "a dependency")
    library.git("push", "-q", "origin", f"HEAD:{SAMPLE_BASE}")
    world.git("submodule", "--quiet", "add", f"file://{library.origin}", LIBRARY)
    world.git("commit", "-q", "-m", "a library")
    world.git("push", "-q", "origin", SAMPLE_BASE)
    world.git("reset", "-q", "--hard", f"origin/{SAMPLE_BASE}", cwd=world.work)
    world.git("submodule", "--quiet", "update", "--init", "--recursive", cwd=world.work)
    world.commit("feature.txt")
    world.git("push", "-q", "-f", "origin", BRANCH, cwd=world.work)
    write_files(world.work / LIBRARY, {"mine.log": "mine\n", "dep/mine.log": "mine too\n"})
    return library


def _library_at(env: Env, path: str = LIBRARY) -> str | None:
    """The commit of the submodule in the worktree, ``None`` when it is not filled there."""
    inside = env.world.work / path
    return env.world.git("rev-parse", "HEAD", cwd=inside) if (inside / ".git").exists() else None


def _every_file(env: Env) -> dict[str, bytes]:
    """The files of the worktree and of its submodules, the ignored ones and the links to git included, but for what the
    gate says."""
    work = env.world.work
    found = {path.relative_to(work).as_posix(): path for path in work.rglob("*") if path.is_file()}
    return {name: path.read_bytes() for name, path in found.items() if not name.startswith(".sph/verify/")}


WAYS = [
    *("another version", "another version of its own submodule", "a version without its own submodule"),
    *("another address", "removed", "renamed", "renamed, at another address", "a fork at its place"),
    *("plain files at its place", "one more"),
]


def _the_base_changes_the_library(env: Env, library: HarnessOrigin, how: str) -> dict[str, str | None]:
    """The base changes the library, as ``how`` says, and something else; what the worktree must hold once this is merged:
    the text of a file by its path, ``None`` for one that is not there."""
    old, declared = _library_at(env), env.world.git("show", f"{SAMPLE_BASE}:.gitmodules")
    assert old is not None
    files: dict[str, str | Recorded | None] = {}
    expected: dict[str, str | None] = {f"{LIBRARY}/lib.py": "2\n", f"{LIBRARY}/dep/dep.py": "1\n"}

    def moved_to_another_address() -> str:
        """Its repository was moved, and has a version that the former address lacks."""
        other = library.origin.with_name("elsewhere.git")
        library.git("clone", "-q", "--bare", str(library.origin), str(other), cwd=env.world.root)
        files[LIBRARY] = Recorded(commit_on(other, SAMPLE_BASE, {"lib.py": "2\n"}))
        return declared.replace(str(library.origin), str(other))

    if how == "another version":
        files = {LIBRARY: Recorded(library.version({"lib.py": "2\n"}))}
        expected[f"{LIBRARY}/mine.log"] = "mine\n"
    elif how == "another version of its own submodule":
        nested = library.origin.with_name("nested.git")
        dep = Recorded(commit_on(nested, SAMPLE_BASE, {"dep.py": "2\n"}))
        files = {LIBRARY: Recorded(commit_on(library.origin, SAMPLE_BASE, {"lib.py": "2\n", "dep": dep}))}
        expected.update({f"{LIBRARY}/dep/dep.py": "2\n", f"{LIBRARY}/dep/mine.log": "mine too\n"})
    elif how == "a version without its own submodule":
        dropped: dict[str, str | Recorded | None] = {"lib.py": "2\n", "dep": None, ".gitmodules": None}
        files = {LIBRARY: Recorded(commit_on(library.origin, SAMPLE_BASE, dropped))}
        expected[f"{LIBRARY}/dep/dep.py"] = None
    elif how == "another address":
        files[".gitmodules"] = moved_to_another_address()
    elif how == "removed":
        files = {LIBRARY: None, ".gitmodules": None}
        expected = {f"{LIBRARY}/lib.py": None}
    elif how.startswith("renamed"):
        text = moved_to_another_address() if how.endswith("address") else declared
        new = files.get(LIBRARY) or Recorded(library.version({"lib.py": "2\n"}))
        files = {
            LIBRARY: None,
            ".gitmodules": text.replace(f"path = {LIBRARY}", "path = vendor/lib"),
            "vendor/lib": new,
        }
        expected = {f"{LIBRARY}/lib.py": None, "vendor/lib/lib.py": "2\n", "vendor/lib/dep/dep.py": "1\n"}
    elif how == "a fork at its place":
        fork = _repository(env, "fork", {"lib.py": "the fork's\n"})
        text = declared.replace(f'"{LIBRARY}"', '"fork"').replace(str(library.origin), str(fork.origin))
        files = {".gitmodules": text, LIBRARY: Recorded(fork.git("rev-parse", "HEAD"))}
        expected = {f"{LIBRARY}/lib.py": "the fork's\n"}
    elif how == "plain files at its place":
        files = {LIBRARY: None, ".gitmodules": None, f"{LIBRARY}/lib.py": "plain\n"}
        expected = {f"{LIBRARY}/lib.py": "plain\n"}
    else:
        more = f'[submodule "more"]\n\tpath = more\n\turl = file://{library.origin}\n'
        files = {".gitmodules": f"{declared}\n{more}", "more": Recorded(old)}
        # An empty one stays so: filling it is the project's step.
        expected = {"more/lib.py": None, f"{LIBRARY}/lib.py": "1\n", f"{LIBRARY}/mine.log": "mine\n"}
    commit_on(env.world.origin, SAMPLE_BASE, {**files, "theirs.txt": "theirs\n"})
    return expected


# Those where each submodule keeps its place, with all that it holds: the message gives the commands. For the others, it
# gives the facts.
IN_PLACE = ("another version", "another version of its own submodule", "another address", "one more")

IN_THE_SESSION = "In the implement session: "
IN_THE_WORKTREE = "To bring it to what the project records, run in the worktree: "


def _follow(tree: Path, message: str, start: str) -> None:
    """Run in ``tree`` the commands that the message gives after ``start``."""
    assert "rm -rf" not in message and NO_COMMAND not in message
    commands = message.partition(start)[2].splitlines()[0].partition(", then ")[0].partition(" && GITHUB_BASE_REF=")[0]
    done = subprocess.run(["bash", "-ec", commands], cwd=tree, check=False, capture_output=True, text=True)
    assert done.returncode == 0, f"{commands}\n{done.stderr}"


NO_COMMAND = "no command is right in every layout"


def _facts_alone(message: str) -> None:
    assert NO_COMMAND in message and "rm -rf" not in message
    assert "git submodule init" not in message and "git submodule update --init" not in message, message


def _bring_in_line(env: Env, tree: Path) -> None:
    """What the user does once they saved what they want: the folders of the submodules go, and git fills them again."""
    for path in (LIBRARY, "vendor/lib"):
        shutil.rmtree(tree / path, ignore_errors=True)
    env.world.git("restore", ".", cwd=tree)
    env.world.git("submodule", "--quiet", "sync", "--recursive", cwd=tree)
    env.world.git("submodule", "--quiet", "update", "--init", "--recursive", cwd=tree)
    assert env.world.git("status", "--porcelain", "--ignore-submodules=none", cwd=tree) == ""


@pytest.mark.parametrize("how", WAYS)
def test_a_base_that_changes_a_submodule_of_the_project_stops_the_finish(env: Env, capsys, how: str) -> None:
    """Before it touches anything. The commands of the message do the merge by hand, and the next run goes
    through. When a submodule does not keep its place, the message says what the base did, and gives none for it."""
    expected = _the_base_changes_the_library(env, _with_a_library(env), how)
    work, before, files = env.world.work, _state_of(env), _every_file(env)
    for _ in range(2):
        out = finish(env, capsys)
        assert (out["status"], out["failed"], env.gates.runs) == ("blocked", [], [])
        assert "Work to save" not in out["message"]
        assert ("more" if how == "one more" else LIBRARY) in out["message"].splitlines()[0]
        assert _state_of(env) == before and _every_file(env) == files
    assert_untouched(env)

    if how not in IN_PLACE:
        _facts_alone(out["message"])
        said = _said_of(out)
        assert LIBRARY in said[0]
        below = (
            [f"{LIBRARY}/dep: does not keep its place in the new version"]
            if how == "a version without its own submodule"
            else []
        )
        assert said[1:] == below
        return
    assert ("that the new version tracks" in out["message"]) is (how != "one more")
    _follow(work, out["message"], IN_THE_SESSION)
    held = {name: (work / name).read_text() if (work / name).is_file() else None for name in expected}
    assert held == expected
    assert env.world.git("status", "--porcelain", cwd=work) == ""
    passed(work)
    env.world.git("push", "-q", "origin", BRANCH, cwd=work)
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == [], out


@pytest.mark.parametrize("why", ["never pushed", "no answer", "its own submodule never pushed", "a former address"])
def test_a_version_that_its_origin_does_not_give_deletes_nothing(env: Env, capsys, why: str) -> None:
    """A clone would fail too, once the folder is gone. The message says what is missing and who was asked, with no
    command; the next run, once the version can be had, updates in place. A copy that asks a former address is no such
    case: the recorded one is asked too."""
    library, git = _with_a_library(env), env.world.git
    nested = library.origin.with_name("nested.git")
    where, asked, moved = LIBRARY, library.origin, {"lib.py": "2\n"}
    if why == "never pushed":
        # Made in a copy of the repository, which is pushed at the end.
        copy = library.origin.with_name("copy.git")
        git("clone", "-q", "--bare", str(library.origin), str(copy), cwd=env.world.root)
        new = missing = commit_on(copy, SAMPLE_BASE, moved)
    elif why == "its own submodule never pushed":
        copy = nested.with_name("copy.git")
        git("clone", "-q", "--bare", str(nested), str(copy), cwd=env.world.root)
        missing = commit_on(copy, SAMPLE_BASE, {"dep.py": "2\n"})
        new = commit_on(library.origin, SAMPLE_BASE, {**moved, "dep": Recorded(missing)})
        where, asked = f"{LIBRARY}/dep", nested
    else:
        new = missing = library.version(moved)
    if why == "a former address":
        asked = library.origin.with_name("former.git")
        git("remote", "set-url", "origin", f"file://{asked}", cwd=env.world.work / LIBRARY)
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(new)})
    if why == "no answer":
        library.gone()

    before, files = _state_of(env), _every_file(env)
    out = finish(env, capsys)
    message = out["message"]
    assert out["status"] == "blocked" and _state_of(env) == before and _every_file(env) == files
    if why != "a former address":
        assert "In the implement session" not in message, message
        [line] = [line for line in message.splitlines() if missing[:10] in line]
        assert where in line and f"file://{asked}" in line
        if why == "no answer":
            library.back()
        else:
            git("push", "-q", str(asked), SAMPLE_BASE, cwd=copy)
        message = finish(env, capsys)["message"]
    _follow(env.world.work, message, IN_THE_SESSION)
    assert env.world.git("status", "--porcelain", "--ignore-submodules=none", cwd=env.world.work) == ""
    if why == "a former address":
        assert git("remote", "get-url", "origin", cwd=env.world.work / LIBRARY) == f"file://{library.origin}"


@pytest.mark.parametrize("former", [False, True])
def test_a_relative_address_is_compared_as_git_reads_it(env: Env, capsys, former: bool) -> None:
    """From the origin of the project: the copy that asks it has no other address to ask."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    declared = git("show", "HEAD:.gitmodules").replace(f"file://{library.origin}", "../library.git") + "\n"
    commit_on(env.world.origin, SAMPLE_BASE, {".gitmodules": declared})
    _merged_by_hand(env)
    git("submodule", "--quiet", "sync", "--", LIBRARY, cwd=work)
    if former:
        git("remote", "set-url", "origin", str(library.origin.with_name("former.git")), cwd=work / LIBRARY)
    missing = "1" * 40
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(missing)})
    out = finish(env, capsys)
    [line] = [line for line in out["message"].splitlines() if missing[:10] in line]
    assert (f"nor from {library.origin}:" in line) is former


def test_the_former_address_of_a_nested_submodule_is_corrected(env: Env, capsys) -> None:
    library, git = _with_a_library(env), env.world.git
    nested = library.origin.with_name("nested.git")
    inside = env.world.work / LIBRARY
    git("remote", "set-url", "origin", f"file://{nested.with_name('former.git')}", cwd=inside / "dep")
    dep = Recorded(commit_on(nested, SAMPLE_BASE, {"dep.py": "2\n"}))
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(commit_on(library.origin, SAMPLE_BASE, {"dep": dep}))})
    _follow(env.world.work, finish(env, capsys)["message"], IN_THE_SESSION)
    assert (inside / "dep/dep.py").read_text() == "2\n"
    assert git("remote", "get-url", "origin", cwd=inside / "dep") == f"file://{nested}"


def test_all_the_work_of_the_submodules_to_bring_in_is_named(env: Env, capsys) -> None:
    """At every depth, a line for each, before what asks to delete the folder; a setting hides it from git's
    status."""
    library = _with_a_library(env)
    env.world.git("config", f"submodule.{LIBRARY}.ignore", "all")
    _the_base_changes_the_library(env, library, "removed")
    inside = env.world.work / LIBRARY
    write_files(inside, {"mine.txt": "mine\n"})
    library.git("switch", "-q", "-c", "mine", cwd=inside / "dep")
    library.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=inside / "dep")
    library.git("switch", "-q", "--detach", "HEAD^", cwd=inside / "dep")
    out = finish(env, capsys)
    assert out["status"] == "blocked" and env.gates.runs == []
    outer, nested = [line for line in out["message"].splitlines() if line.startswith("Work to save first")]
    assert f"{inside} holds 1 file(s)" in outer and f"{inside / 'dep'} holds 1 commit(s)" in nested
    assert out["message"].index(nested) < out["message"].index(NO_COMMAND)
    assert (inside / "mine.txt").is_file()


def _conflict(env: Env, seen_by: str) -> None:
    """The base and the task changed the same file; ``seen_by`` GitHub, or by the finish alone."""
    commit_on(env.world.origin, SAMPLE_BASE, {"feature.txt": "theirs\n"})
    if seen_by == "GitHub":
        env.pr.update(mergeable="CONFLICTING", mergeStateStatus="DIRTY")


def _said_of(out: dict[str, Any]) -> list[str]:
    """What the message says that a commit did to the submodules, a line for each."""
    return [line.strip().removeprefix("- ") for line in out["message"].splitlines() if line.startswith("  - ")]


def _said_of_submodules(out: dict[str, Any]) -> list[str]:
    """What the advice on a conflict says that the base did to the submodules, a line for each."""
    assert out["status"] == "blocked" and "- conflict:" in out["message"]
    assert "rm -rf" not in out["message"] and "submodule update" not in out["message"]
    return _said_of(out)


@pytest.mark.parametrize("seen_by", ["the finish", "GitHub"])
@pytest.mark.parametrize(
    "how",
    [
        *("another version", "another address", "removed", "renamed", "one more"),
        *("plain files at its place", "a fork at its place"),
    ],
)
def test_a_conflict_says_what_the_base_did_to_the_submodules(env: Env, capsys, how: str, seen_by: str) -> None:
    """The facts, and no command: the merge does not exist yet, and who solves the conflict decides what it holds."""
    library = _with_a_library(env)
    _the_base_changes_the_library(env, library, how)
    _conflict(env, seen_by)
    new = env.world.git("ls-tree", "-r", SAMPLE_BASE, cwd=env.world.origin).splitlines()
    commits = [line.split()[2][:10] for line in new if line.startswith("160000")]
    before, files = _state_of(env), _every_file(env)
    write_files(env.world.work, {f"{LIBRARY}/mine.txt": "mine\n"})
    env.world.git("config", f"submodule.{LIBRARY}.ignore", "all")
    out = finish(env, capsys)
    [line] = _said_of_submodules(out)
    said = {
        "another version": (LIBRARY, "version", *commits[:1]),
        "another address": (LIBRARY, "version", *commits[:1], "elsewhere.git"),
        "removed": (LIBRARY, "removed"),
        "renamed": (LIBRARY, "moved to vendor/lib", *commits[:1]),
        "one more": ("more", "added", *commits[-1:]),
        "plain files at its place": (LIBRARY, "removed", "out of the way before the merge"),
        "a fork at its place": (LIBRARY, "replaced by another submodule", *commits[:1], "fork.git"),
    }[how]
    assert [word for word in said if word not in line] == [], line
    assert ("out of the way" in line) is (how == "plain files at its place")
    assert "loses the files that git ignores there" in out["message"]
    assert "before any git add -A or commit" in out["message"]
    work = [line for line in out["message"].splitlines() if line.startswith("Work to save first")]
    assert [f"{LIBRARY} holds 1 file(s)" in line for line in work] == ([] if how == "one more" else [True])
    (env.world.work / LIBRARY / "mine.txt").unlink()
    assert _state_of(env) == before and _every_file(env) == files


@pytest.mark.parametrize("seen_by", ["the finish", "GitHub"])
def test_a_conflict_blames_the_base_for_its_own_changes_alone(env: Env, capsys, seen_by: str) -> None:
    """The task moved a submodule, and has another one that is not pushed: the base only took a new version of the
    first."""
    world = env.world
    library = _with_a_library(env)
    old = _library_at(env)
    (world.work / "vendor").mkdir()
    world.git("mv", LIBRARY, "vendor/lib", cwd=world.work)
    world.git("commit", "-q", "-m", "move it", cwd=world.work)
    world.git("push", "-q", "origin", BRANCH, cwd=world.work)
    if seen_by == "GitHub":
        world.git("submodule", "--quiet", "add", f"file://{library.origin}", "newlib", cwd=world.work)
        world.git("commit", "-q", "-m", "a new one", cwd=world.work)
    new = library.version({"lib.py": "2\n"})
    commit_on(world.origin, SAMPLE_BASE, {LIBRARY: Recorded(new)})
    _conflict(env, seen_by)
    out = finish(env, capsys)
    [line] = _said_of_submodules(out)
    assert old is not None and new[:10] in line and old[:10] in line
    assert "newlib" not in out["message"] and "moved" not in line and "removed" not in line


@pytest.mark.parametrize("seen_by", ["the finish", "GitHub"])
def test_a_conflict_says_nothing_of_a_submodule_that_the_task_alone_changes(env: Env, capsys, seen_by: str) -> None:
    library = _with_a_library(env)
    inside = env.world.work / LIBRARY
    library.git("fetch", "-q", "origin", library.version({"lib.py": "2\n"}), cwd=inside)
    library.git("checkout", "-q", "FETCH_HEAD", cwd=inside)
    env.world.git("commit", "-q", "-a", "-m", "take it", cwd=env.world.work)
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)
    _conflict(env, seen_by)
    out = finish(env, capsys)
    assert _said_of_submodules(out) == [] and LIBRARY not in out["message"]


def test_a_worktree_behind_a_pr_that_changes_a_submodule_is_not_touched(env: Env, capsys) -> None:
    """The PR's own commit, pushed from another computer."""
    _with_a_library(env)
    commit_on(env.world.origin, BRANCH, {LIBRARY: None, ".gitmodules": None, "theirs.txt": "theirs\n"})
    before, files = env.world.git("rev-parse", "HEAD", cwd=env.world.work), _every_file(env)
    out = finish(env, capsys)
    assert out["status"] == "blocked" and f"git merge --ff-only origin/{BRANCH}" in out["message"]
    assert env.world.git("rev-parse", "HEAD", cwd=env.world.work) == before and _every_file(env) == files


def test_a_submodule_that_the_base_leaves_alone_stays_as_it_is(env: Env, capsys) -> None:
    """The merge of the base and its undoing do not reach it, nor what the gate writes there."""
    _with_a_library(env)
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    before, files = _state_of(env), _every_file(env)
    report = env.world.work / LIBRARY / "report.log"
    env.gates.during, env.gates.codes = lambda: report.write_text("a report\n"), [1]
    out = finish(env, capsys)
    assert out["status"] == "blocked" and "rm -rf" not in out["message"]
    assert _state_of(env) == before
    assert _every_file(env) == {**files, f"{LIBRARY}/report.log": b"a report\n"}
    assert finish(env, capsys)["status"] == "done"


def test_a_gate_with_no_record_names_the_submodule_that_holds_files(sub_env: Env, capsys) -> None:
    """Git is told to ignore them, and nothing else says why no record is left."""
    sub_env.world.git("config", "submodule.SPHarness.ignore", "dirty")
    sub_env.world.push_from_elsewhere(BRANCH, "fix.txt")
    write_files(sub_env.world.work, {"SPHarness/built.txt": "built\n"})
    sub_env.gates.records = False
    out = finish(sub_env, capsys)
    assert out["status"] == "error" and "SPHarness" in out["message"].partition("whole output")[2].partition(")")[2]


@pytest.mark.parametrize("cut", ["an error", "a stop"])
def test_a_merge_that_reached_github_is_told_though_its_push_was_cut(env: Env, capsys, cut: str) -> None:
    """GitHub took the commit, and the finish did not hear it: the report names what was brought all the same."""
    import processes  # type: ignore[import-not-found]

    def answer() -> subprocess.CompletedProcess[str]:
        if cut == "a stop":
            raise processes.Stopped(15)
        return subprocess.CompletedProcess(["git", "push"], 1, "", "fatal: the remote hung up")

    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    env.runner.cut_git = (("push", "origin"), answer)
    out = finish(env, capsys)
    if cut == "a stop":
        assert out["status"] == "error" and "Nothing was merged or pushed" not in out["message"]
        assert env.world.branch_head()[:10] in out["message"]
        out = finish(env, capsys)
    assert out["status"] == "done", out
    [line] = _brought(out)
    assert "theirs.txt" in line and "[verify] PASS" in line and len(env.gates.runs) == 1


def test_a_push_that_nobody_can_tell_the_end_of_is_said_so(env: Env, capsys) -> None:
    """The network drops while git pushes, and is still down just after: neither "pushed" nor "nothing was pushed" is
    known. The next run reads it."""

    def answer() -> subprocess.CompletedProcess[str]:
        env.runner.fail_git = ("ls-remote",)
        return subprocess.CompletedProcess(["git", "push"], 1, "", "fatal: the remote hung up")

    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    env.runner.cut_git = (("push", "origin"), answer)
    for _ in range(2):
        out = finish(env, capsys)
        assert out["status"] == "error" and "could not be read" in out["message"]
        assert "Nothing was merged or pushed" not in out["message"] and "The PR is not merged." in out["message"]
    env.runner.fail_git = None
    out = finish(env, capsys)
    assert out["status"] == "done" and len(_brought(out)) == 1 and len(env.gates.runs) == 1


def test_a_merge_refused_because_the_base_moved_starts_over(env: Env, capsys) -> None:
    env.gh.refuse = {"pr merge"}
    _slips_in(env, "theirs.txt")
    out = finish(env, capsys)
    assert out["status"] == "waiting" and "starts over" in out["message"]
    env.gh.refuse = set()
    out = finish(env, capsys)
    assert out["status"] == "done" and len(_brought(out)) == 1


def _elsewhere(env: Env) -> Sample:
    return Sample(root=env.world.root, origin=env.world.origin, main=env.world.main, env=dict(os.environ))


def _slips_in(env: Env, name: str = "slipped.txt") -> None:
    """Someone pushes ``name`` to the base right before GitHub makes the merge."""
    env.gh.during("pr merge", lambda: env.world.push_from_elsewhere(SAMPLE_BASE, name))


@pytest.mark.parametrize("later", [False, True], ids=["same run", "later run"])
@pytest.mark.parametrize("code", [0, 1, 2])
def test_a_commit_that_slipped_in_is_told_and_checked(env: Env, capsys, monkeypatch, code: int, later: bool) -> None:
    """The gate runs in the main checkout, once updated, with the task's change set: since the base before the merge."""
    _in_own_session(env, monkeypatch)
    env.gates.codes = [code]
    if later:
        env.gh.merge_queue = True
        assert finish(env, capsys, wait=0)["status"] == "waiting"
        env.world.push_from_elsewhere(SAMPLE_BASE, "slipped.txt")
        env.gh.merge(PR)
    else:
        _slips_in(env)
    out = finish(env, capsys)
    assert out["status"] == "done", out
    merge = refs_of(env.world.origin)[SAMPLE_BASE]
    before = env.world.git("rev-parse", f"{merge}^1")
    assert env.gates.runs == [(env.world.main, ["--branch", BRANCH], before, merge)]
    line = out["message"].splitlines()[1]
    assert "slipped.txt" in line
    assert line.startswith("Warning:") is (code != 0)
    assert (f"GITHUB_BASE_REF={before} python SPHarness/scripts/verify.py --commit --branch {BRANCH}" in line) is (
        code != 0
    )
    assert (out["close_session"] is None) is (code != 0)
    assert_cleaned(env)


def test_a_neutral_commit_that_slipped_in_is_not_told(env: Env, capsys) -> None:
    _slips_in(env, "README.md")
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == []
    assert "README.md" not in out["message"]


@pytest.mark.parametrize("why", ["another branch", "local files"])
def test_a_commit_that_slipped_in_is_a_warning_where_the_gate_cannot_run(env: Env, capsys, why: str) -> None:
    """The main checkout is on another branch, or holds files that are not the base's: the report gives the command."""
    if why == "another branch":
        env.world.git("checkout", "-q", "-b", "elsewhere")
    else:
        write_files(env.world.main, {"mine.txt": "half written\n"})
    _slips_in(env)
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == []
    line = out["message"].splitlines()[1]
    assert line.startswith("Warning:") and "slipped.txt" in line and "verify.py --commit --branch" in line
    assert ("mine.txt" in line) is (why == "local files")


@pytest.mark.parametrize(
    "why",
    [
        *("another version", "another version that a setting hides", "another address", "a fork at its place"),
        *("its own submodule alone", "its own submodule at another address", "both at another address"),
        *("a version without its own submodule", "renamed", "renamed, at another address"),
    ],
)
def test_a_main_checkout_whose_submodule_is_left_behind_gets_the_commands(env: Env, capsys, why: str) -> None:
    """A commit that slipped in moves a submodule, and the main checkout keeps the former version: it is no file to
    commit, and a gate there would check the wrong content."""
    library, git = _with_a_library(env), env.world.git
    nested = library.origin.with_name("nested.git")
    git("submodule", "--quiet", "update", "--init", "--recursive")
    if why == "its own submodule alone":
        inside = env.world.main / LIBRARY / "dep"
        git("fetch", "-q", "origin", commit_on(nested, SAMPLE_BASE, {"dep.py": "2\n"}), cwd=inside)
        git("checkout", "-q", "FETCH_HEAD", cwd=inside)
        _slips_in(env)
    elif why in ("its own submodule at another address", "both at another address"):
        other, holder = nested.with_name("nested-elsewhere.git"), library.origin
        git("clone", "-q", "--bare", str(nested), str(other), cwd=env.world.root)
        files: dict[str, str | Recorded | None] = {}
        if why == "both at another address":
            holder = library.origin.with_name("library-elsewhere.git")
            git("clone", "-q", "--bare", str(library.origin), str(holder), cwd=env.world.root)
            files[".gitmodules"] = git("show", "HEAD:.gitmodules").replace(str(library.origin), str(holder)) + "\n"
        dep = Recorded(commit_on(other, SAMPLE_BASE, {"dep.py": "2\n"}))
        declared = library.git("show", "HEAD:.gitmodules").replace(str(nested), str(other)) + "\n"
        files[LIBRARY] = Recorded(commit_on(holder, SAMPLE_BASE, {".gitmodules": declared, "dep": dep}))
        env.gh.during("pr merge", lambda: commit_on(env.world.origin, SAMPLE_BASE, files))
    else:
        if "hides" in why:
            git("config", f"submodule.{LIBRARY}.ignore", "all")
        how = why.partition(" that")[0]
        env.gh.during("pr merge", lambda: _the_base_changes_the_library(env, library, how))
    out = finish(env, capsys)
    assert out["status"] == "done" and env.world.main not in [tree for tree, *_ in env.gates.runs]
    [line] = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
    assert LIBRARY in line and "not committed" not in line, line
    if why.startswith("renamed") or why in ("a fork at its place", "a version without its own submodule"):
        _facts_alone(line)
        return
    assert "that the new version tracks" in line
    _follow(env.world.main, line, "up to date: ")
    marks = git("submodule", "status", "--recursive").splitlines()
    assert marks and [mark for mark in marks if mark[0] in "+-"] == []
    assert git("status", "--porcelain", "--ignore-submodules=none") == ""


def test_a_version_that_the_main_checkout_cannot_have_gets_no_command(env: Env, capsys) -> None:
    """But the gate's, for once it is there."""
    _with_a_library(env)

    def slips_in() -> None:
        commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded("1" * 40)})

    env.gh.during("pr merge", slips_in)
    [line] = [line for line in finish(env, capsys)["message"].splitlines() if line.startswith("Warning:")]
    assert "could not be fetched" in line and "verify.py --commit" in line and "git submodule" not in line
    # Whoever updates it later has no other word on them.
    assert "the files that git ignores there" in line


def test_the_files_of_a_main_checkout_are_named_apart_from_a_submodule_left_behind(env: Env, capsys) -> None:
    """With the work that the submodule holds."""
    library = _with_a_library(env)
    write_files(env.world.main, {"mine.txt": "half written\n", f"{LIBRARY}/draft.txt": "half written\n"})
    env.gh.during("pr merge", lambda: _the_base_changes_the_library(env, library, "another version"))
    out = finish(env, capsys)
    [line] = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
    files = line.partition("files that are not committed")[2].partition(")")[0]
    assert "mine.txt" in files and LIBRARY not in files
    assert f"{LIBRARY} holds 1 file(s)" in line and "submodule update" in line


def test_a_submodule_at_its_version_whose_files_a_setting_ignores_lets_the_gate_run(env: Env, capsys) -> None:
    _with_a_library(env)
    env.world.git("config", f"submodule.{LIBRARY}.ignore", "dirty")
    write_files(env.world.main, {f"{LIBRARY}/mine.txt": "mine\n"})
    # The gate that runs there passes, and can leave no record beside that file.
    passed(env.world.work)
    env.gates.records = False
    _slips_in(env)
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs[-1][0] == env.world.main
    assert "Warning:" not in out["message"]


def _merged_by_hand(env: Env) -> None:
    """In the worktree, and pushed; the folders of the submodules stay as they were."""
    git, work = env.world.git, env.world.work
    git("fetch", "-q", "--no-recurse-submodules", "origin", cwd=work)
    git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}", cwd=work)
    git("push", "-q", "origin", BRANCH, cwd=work)


@pytest.mark.parametrize(
    "how",
    [
        *("another version", "a version without its own submodule", "its own submodule alone", "hidden", "held back"),
        *("renamed", "renamed, filled at its new place", "removed", "a fork at its place"),
    ],
)
def test_a_submodule_left_behind_by_a_merge_by_hand_is_not_to_commit(env: Env, capsys, how: str) -> None:
    """The base changed it, and the merge did not touch its folder: a commit would undo the base's update. A setting may
    hide it from git's status, and then no gate runs on it either, or keep git's update from it."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    if how == "hidden":
        git("config", f"submodule.{LIBRARY}.ignore", "all")
    if how == "held back":
        git("config", f"submodule.{LIBRARY}.update", "none")
    if how == "its own submodule alone":
        nested, inside = library.origin.with_name("nested.git"), work / LIBRARY / "dep"
        git("fetch", "-q", "origin", commit_on(nested, SAMPLE_BASE, {"dep.py": "2\n"}), cwd=inside)
        git("checkout", "-q", "FETCH_HEAD", cwd=inside)
    else:
        known = how.partition(",")[0]
        _the_base_changes_the_library(env, library, known if known in WAYS else "another version")
        _merged_by_hand(env)
    if how == "renamed, filled at its new place":
        git("submodule", "--quiet", "update", "--init", "--recursive", "--", "vendor/lib", cwd=work)
        write_files(work, {"vendor/lib/theirs.txt": "not in the former folder\n"})
    out = finish(env, capsys)
    message = out["message"]
    assert out["status"] == "blocked" and env.gates.runs == [], message
    # The repository of the former folder answers for the new one: what is not committed there is not known.
    unknown = [
        line for line in message.splitlines() if line.startswith("Work to save") and "can no longer tell" in line
    ]
    assert message.count("Work to save") == len(unknown) == (how == "renamed, filled at its new place")
    (work / "vendor/lib/theirs.txt").unlink(missing_ok=True)
    [line] = [line for line in message.splitlines() if line.startswith(f"- {LIBRARY} ")]
    gone = how in ("renamed", "renamed, filled at its new place", "removed")
    assert ("moved to vendor/lib" in line) is (how == "renamed")
    other = gone or how in ("its own submodule alone", "a fork at its place")
    assert (f"git add -f -- {shlex.quote(LIBRARY)}" in line) is not other
    assert "verify.py" not in message
    if gone or how in ("a version without its own submodule", "a fork at its place"):
        _facts_alone(message)
        _bring_in_line(env, work)
    else:
        _follow(work, message, IN_THE_WORKTREE)
        assert git("status", "--porcelain", "--ignore-submodules=none", cwd=work) == ""
    assert finish(env, capsys)["status"] == "done"


@pytest.mark.parametrize("where", ["the submodule", "its own submodule"])
@pytest.mark.parametrize("merged", [False, True], ids=["to merge", "merged by hand"])
def test_an_ignored_file_that_the_new_version_tracks_stops_the_commands(
    env: Env, capsys, where: str, merged: bool
) -> None:
    """Git names it, and nothing is replaced; once it is put aside, the same commands go to their end."""
    library, work = _with_a_library(env), env.world.work
    mine = work / LIBRARY / ("mine.log" if where == "the submodule" else "dep/mine.log")
    if where == "the submodule":
        new = library.version({"mine.log": "theirs\n"})
    else:
        nested = library.origin.with_name("nested.git")
        dep = Recorded(commit_on(nested, SAMPLE_BASE, {"mine.log": "theirs\n"}))
        new = commit_on(library.origin, SAMPLE_BASE, {"dep": dep})
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(new)})
    # Set so, git's checkout goes on to the submodules below by itself, and refuses nothing there.
    env.world.git("config", "submodule.recurse", "true")
    before = mine.read_text()
    if merged:
        _merged_by_hand(env)
    message = finish(env, capsys)["message"]
    mark = "run in the worktree: " if merged else "In the implement session: "
    commands = message.partition(mark)[2].splitlines()[0].partition(", then ")[0]
    for stops in (True, False):
        done = subprocess.run(["bash", "-ec", commands], cwd=work, check=False, capture_output=True, text=True)
        assert (done.returncode != 0) is stops, f"{commands}\n{done.stderr}"
        if stops:
            assert "mine.log" in done.stderr and mine.read_text() == before
            mine.unlink()
    assert mine.read_text() == "theirs\n"


def test_a_worktree_of_a_submodule_is_no_folder_left_behind(env: Env, capsys) -> None:
    """The user made it, inside the task's worktree: it is an untracked folder like another."""
    library, work = _with_a_library(env), env.world.work
    library.git("worktree", "add", "-q", "--detach", "../lib-fix", cwd=work / LIBRARY)
    out = finish(env, capsys)
    assert out["status"] == "blocked" and "lib-fix" in out["message"]
    assert NO_COMMAND not in out["message"] and "no longer has" not in out["message"]


def test_the_folder_left_inside_a_submodule_at_its_version_is_named(env: Env, capsys) -> None:
    """The library was updated by hand, and git left there the one that it holds no more."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    _the_base_changes_the_library(env, library, "a version without its own submodule")
    _merged_by_hand(env)
    git("submodule", "--quiet", "update", "--init", "--recursive", cwd=work)
    out = finish(env, capsys)
    assert f"- {LIBRARY}/dep is the folder of a submodule" in out["message"]
    _facts_alone(out["message"])
    shutil.rmtree(work / LIBRARY / "dep")
    assert finish(env, capsys)["status"] == "done"


def test_a_folder_that_also_holds_files_of_the_project_is_named(env: Env, capsys) -> None:
    """The base removed the library, and has a file of its own in its folder: what the library left is beside it."""
    git, work = env.world.git, env.world.work
    _with_a_library(env)
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: None, ".gitmodules": None, f"{LIBRARY}/README": "plain\n"})
    git("fetch", "-q", "--no-recurse-submodules", "origin", cwd=work)
    # Git refuses to merge over the folder: it is put aside meanwhile, then brought back.
    (work / LIBRARY).rename(work.parent / "aside")
    git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}", cwd=work)
    git("push", "-q", "origin", BRANCH, cwd=work)
    shutil.copytree(work.parent / "aside", work / LIBRARY, dirs_exist_ok=True)
    message = finish(env, capsys)["message"]
    assert f"- {LIBRARY} is the folder of a submodule" in message
    _facts_alone(message)


def test_a_merge_filled_in_then_undone_is_said(env: Env, capsys) -> None:
    """The base moved the library: git gave its repository to the new place, and its status fails in the project once that
    one is deleted. Done in the order that the message gives, the next run goes through."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    before = git("rev-parse", "HEAD", cwd=work)
    moved = git("show", "HEAD:.gitmodules").replace(f"path = {LIBRARY}", "path = vendor/lib") + "\n"
    files = {LIBRARY: None, ".gitmodules": moved, "vendor/lib": Recorded(str(_library_at(env)))}
    commit_on(env.world.origin, SAMPLE_BASE, files)
    git("fetch", "-q", "origin", cwd=work)
    git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}", cwd=work)
    git("submodule", "--quiet", "update", "--init", "--recursive", cwd=work)
    git("reset", "-q", "--hard", before, cwd=work)
    message = finish(env, capsys)["message"]
    _facts_alone(message)
    lines = message.splitlines()
    assert [line for line in lines if line.startswith("Work to save first: every file that you added or changed in")]
    for each in (LIBRARY, f"{LIBRARY}/dep"):
        assert [
            line for line in lines if line.startswith(f"- {each} is no longer the folder that its repository serves")
        ]
    assert [line for line in lines if line.startswith("- vendor/lib is the folder of a submodule")]
    git("submodule", "--quiet", "update", "--init", "--recursive", "--", LIBRARY, cwd=work)
    shutil.rmtree(work / "vendor")
    assert git("status", "--porcelain", "--ignore-submodules=none", cwd=work) == ""
    assert library.git("rev-parse", "--show-toplevel", cwd=work / LIBRARY) == str((work / LIBRARY).resolve())


def test_a_submodule_that_comes_back_is_not_said_to_be_gone(env: Env, capsys) -> None:
    """The base went back to a version that holds it, and its folder is still there, untracked meanwhile."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    old = str(_library_at(env))
    _the_base_changes_the_library(env, library, "a version without its own submodule")
    _merged_by_hand(env)
    git("submodule", "--quiet", "update", "--init", "--recursive", cwd=work)
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(old)})
    _merged_by_hand(env)
    message = finish(env, capsys)["message"]
    assert "no longer has" not in message, message
    _follow(work, message, IN_THE_WORKTREE)
    assert git("status", "--porcelain", "--ignore-submodules=none", cwd=work) == ""


@pytest.mark.on_machine
def test_a_folder_under_another_letter_case_is_the_same_one(env: Env) -> None:
    """As after a rename by the case alone, on a volume that ignores it: its unpushed commit is named."""
    import other_submodules  # type: ignore[import-not-found]

    library, other = _with_a_library(env), env.world.work / LIBRARY.upper()
    if not other.exists():
        pytest.skip("this volume tells the letter case")
    library.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=env.world.work / LIBRARY)
    [line] = other_submodules.work_in(other)
    assert "holds 1 commit(s)" in line


def test_another_submodule_in_a_former_folder_is_not_taken_for_the_one_that_moved(env: Env, capsys) -> None:
    """It is at its version, and the one that moved is empty at its new place, which is the project's to fill."""
    _with_a_library(env)
    git, work = env.world.git, env.world.work
    fork = _repository(env, "fork", {"lib.py": "the fork's\n"})
    declared = git("show", "HEAD:.gitmodules").replace(f"path = {LIBRARY}", "path = vendor/lib")
    files = {
        ".gitmodules": f'{declared}\n[submodule "fork"]\n\tpath = {LIBRARY}\n\turl = file://{fork.origin}\n',
        "vendor/lib": Recorded(str(_library_at(env))),
        LIBRARY: Recorded(fork.git("rev-parse", "HEAD")),
    }
    commit_on(env.world.origin, SAMPLE_BASE, files)
    _merged_by_hand(env)
    subprocess.run(["rm", "-rf", LIBRARY], cwd=work, check=True)
    git("submodule", "--quiet", "update", "--init", "--", LIBRARY, cwd=work)
    out = finish(env, capsys)
    assert out["status"] == "done", out["message"]


def test_the_addresses_below_are_read_from_the_corrected_one(env: Env, capsys) -> None:
    """The library moved to another host, with a submodule at a relative address, whose new version is there alone."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    nested = library.origin.with_name("nested.git")
    declared = library.git("show", "HEAD:.gitmodules").replace(f"file://{nested}", "../nested.git") + "\n"
    relative = commit_on(library.origin, SAMPLE_BASE, {".gitmodules": declared})
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(relative)})
    _merged_by_hand(env)
    git("submodule", "--quiet", "update", "--init", "--recursive", cwd=work)
    host = env.world.root / "host"
    for each in (library.origin, nested):
        git("clone", "-q", "--bare", str(each), str(host / each.name), cwd=env.world.root)
    dep = Recorded(commit_on(host / nested.name, SAMPLE_BASE, {"dep.py": "2\n"}))
    files = {
        ".gitmodules": git("show", "HEAD:.gitmodules").replace(str(library.origin), str(host / library.origin.name))
        + "\n",
        LIBRARY: Recorded(commit_on(host / library.origin.name, SAMPLE_BASE, {"dep": dep})),
    }
    commit_on(env.world.origin, SAMPLE_BASE, files)
    _merged_by_hand(env)
    message = finish(env, capsys)["message"]
    assert "could not be fetched" not in message
    _follow(work, message, IN_THE_WORKTREE)
    assert git("status", "--porcelain", "--ignore-submodules=none", cwd=work) == ""


@pytest.mark.parametrize("merged", [False, True], ids=["to merge", "merged by hand"])
def test_a_missing_version_is_said_beside_a_submodule_that_goes(env: Env, capsys, merged: bool) -> None:
    """And nothing is to run while it is missing, the merge included."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    old = str(_library_at(env))
    more = git("show", "HEAD:.gitmodules") + f'\n[submodule "more"]\n\tpath = more\n\turl = file://{library.origin}\n'
    commit_on(env.world.origin, SAMPLE_BASE, {".gitmodules": more, "more": Recorded(old)})
    _merged_by_hand(env)
    git("submodule", "--quiet", "update", "--init", "--recursive", cwd=work)
    left = f'[submodule "more"]\n\tpath = more\n\turl = file://{library.origin}\n'
    files = {".gitmodules": left, LIBRARY: None, "more": Recorded("1" * 40)}
    commit_on(env.world.origin, SAMPLE_BASE, files)
    if merged:
        _merged_by_hand(env)
    message = finish(env, capsys)["message"]
    assert "The version 1111111111 of more could not be fetched" in message, message
    assert LIBRARY in message and "git merge" not in message and "git submodule" not in message


def test_a_folder_whose_repository_is_gone_hides_no_other(env: Env, capsys) -> None:
    """The user deleted by hand the repository that git kept for it."""
    git, work = env.world.git, env.world.work
    _with_a_library(env)
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: None, ".gitmodules": None})
    _merged_by_hand(env)
    write_files(work, {"stale/file.txt": "1\n", "stale/.git": f"gitdir: {work.parent}/nowhere\n"})
    message = finish(env, capsys)["message"]
    assert f"- {LIBRARY} is the folder of a submodule" in message and "could not be read" not in message
    assert git("status", "--porcelain", cwd=work) != ""


def test_a_former_folder_whose_new_version_cannot_be_had_is_not_deleted(env: Env, capsys) -> None:
    """The base moved the submodule, with a version that was never pushed: a clone at the new place would fail."""
    library, git = _with_a_library(env), env.world.git
    copy = library.origin.with_name("copy.git")
    git("clone", "-q", "--bare", str(library.origin), str(copy), cwd=env.world.root)
    new = commit_on(copy, SAMPLE_BASE, {"lib.py": "2\n"})
    moved = git("show", "HEAD:.gitmodules").replace(f"path = {LIBRARY}", "path = vendor/lib") + "\n"
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: None, ".gitmodules": moved, "vendor/lib": Recorded(new)})
    _merged_by_hand(env)
    out = finish(env, capsys)
    assert out["status"] == "blocked"
    _facts_alone(out["message"])


def test_a_gitmodules_in_conflict_is_said(env: Env, capsys) -> None:
    """Git cannot read it: that is not a project with no submodule."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    declared = git("show", "HEAD:.gitmodules")
    write_files(work, {".gitmodules": f"{declared}\n# mine\n"})
    git("commit", "-q", "-a", "-m", "mine", cwd=work)
    git("push", "-q", "origin", BRANCH, cwd=work)
    new = library.version({"lib.py": "2\n"})
    commit_on(env.world.origin, SAMPLE_BASE, {".gitmodules": f"{declared}\n# theirs\n", LIBRARY: Recorded(new)})
    git("fetch", "-q", "origin", cwd=work)
    subprocess.run(["git", "merge", "-q", f"origin/{SAMPLE_BASE}"], cwd=work, check=False, capture_output=True)
    env.pr.update(mergeable="CONFLICTING", mergeStateStatus="DIRTY")
    out = finish(env, capsys)
    assert out["status"] == "blocked" and "could not be read" in out["message"]
    # What the base did does not hang on that file.
    [line] = _said_of_submodules(out)
    assert new[:10] in line


def test_a_file_in_the_place_of_a_parent_folder_is_said(env: Env, capsys) -> None:
    """The merge would delete the folder of the submodule, or refuse to start."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    _the_base_changes_the_library(env, library, "renamed")
    _merged_by_hand(env)
    subprocess.run(["rm", "-rf", LIBRARY], cwd=work, check=True)
    git("submodule", "--quiet", "update", "--init", "--recursive", cwd=work)
    commit_on(env.world.origin, SAMPLE_BASE, {"vendor/lib": None, ".gitmodules": None, "vendor": "a file\n"})
    _conflict(env, "GitHub")
    [line] = _said_of_submodules(finish(env, capsys))
    assert "vendor/lib: removed" in line and "out of the way before the merge" in line


def test_a_submodule_in_conflict_gets_no_command(env: Env, capsys) -> None:
    """The task and the base both moved it, and the merge by hand is not finished: no side is the recorded one."""
    library, git, work = _with_a_library(env), env.world.git, env.world.work
    git("fetch", "-q", "origin", library.version({"mine.py": "mine\n"}, branch="mine"), cwd=work / LIBRARY)
    git("checkout", "-q", "FETCH_HEAD", cwd=work / LIBRARY)
    git("commit", "-q", "-a", "-m", "take it", cwd=work)
    git("push", "-q", "origin", BRANCH, cwd=work)
    commit_on(env.world.origin, SAMPLE_BASE, {LIBRARY: Recorded(library.version({"lib.py": "2\n"}))})
    git("fetch", "-q", "origin", cwd=work)
    merged = subprocess.run(["git", "merge", "-q", f"origin/{SAMPLE_BASE}"], cwd=work, check=False, capture_output=True)
    assert merged.returncode == 1
    out = finish(env, capsys)
    [line] = [line for line in out["message"].splitlines() if line.startswith(f"- {LIBRARY} ")]
    assert out["status"] == "blocked" and "is in conflict" in line
    assert "submodule update" not in out["message"] and "git add" not in out["message"]


def test_a_queue_that_merges_during_the_run_that_follows_it_is_checked(env: Env, capsys, monkeypatch) -> None:
    """That run listed the pull request as open, with no merge commit."""
    import pr_ready  # type: ignore[import-not-found]

    env.gh.merge_queue = True
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.world.push_from_elsewhere(SAMPLE_BASE, "slipped.txt")

    def sleep(seconds: float) -> None:
        env.clock.sleep(seconds)
        if env.pr["state"] == "OPEN":
            env.gh.merge(PR)

    monkeypatch.setattr(pr_ready, "_sleep", sleep)
    out = finish(env, capsys)
    assert out["status"] == "done" and [tree for tree, *_ in env.gates.runs] == [env.world.main]
    assert "slipped.txt" in out["message"].splitlines()[1] and "Warning" not in out["message"]


def test_a_second_pr_of_the_same_worktree_takes_nothing_from_the_first(env: Env, capsys) -> None:
    """The user kept the worktree after the first merge, and goes on there."""
    env.world.push_from_elsewhere(SAMPLE_BASE, "first.txt")
    env.gh.merge_queue = True
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.world.push_from_elsewhere(SAMPLE_BASE, "slipped-first.txt")
    env.gh.merge(PR)
    write_files(env.world.work, {"notes.txt": "more\n"})
    out = finish(env, capsys, "--keep-worktree")
    assert out["status"] == "done" and "slipped-first.txt" in out["message"]

    env.gh.merge_queue = False
    env.world.commit("notes.txt")
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)
    second = env.gh.add_pr(BRANCH, PR + 1, checks=GREEN, files=[])
    _slips_in(env, "slipped-second.txt")
    out = finish(env, capsys)
    assert (out["status"], out["pr"], second["state"]) == ("done", PR + 1, "MERGED"), out
    told = "\n".join(out["message"].splitlines()[1:4])
    assert "slipped-second.txt" in told and " first.txt" not in out["message"]


def test_the_gate_on_the_base_is_not_run_again_by_a_rerun(env: Env, capsys) -> None:
    _slips_in(env)
    env.runner.fail_git = ("push", "origin", "--delete")
    assert finish(env, capsys)["status"] == "error"
    env.runner.fail_git = None
    out = finish(env, capsys)
    assert out["status"] == "done" and len(env.gates.runs) == 1
    assert "slipped.txt" in out["message"].splitlines()[1]


def test_a_pr_merged_by_hand_is_cleaned_up_with_no_check(env: Env, capsys) -> None:
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    env.gh.merge(PR)
    out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == []


def test_a_conflict_with_the_base_is_undone(env: Env, capsys) -> None:
    """GitHub has not computed it yet."""
    _elsewhere(env).push_from_elsewhere({"feature.txt": "theirs\n"})
    before = _state_of(env)
    out = finish(env, capsys)
    assert out["status"] == "blocked" and env.gates.runs == []
    assert "feature.txt" in out["message"]
    assert f"- conflict: merge origin/{SAMPLE_BASE} into the branch in the implement session, and push" in (
        out["message"].splitlines()
    )
    assert _state_of(env) == before
    assert not Path(env.world.git("rev-parse", "--absolute-git-dir", cwd=env.world.work), "MERGE_HEAD").exists()
    assert_untouched(env)


@pytest.mark.parametrize("queued", [False, True], ids=["merged at once", "queued"])
def test_merge_anyway_goes_past_the_local_gate(env: Env, capsys, queued: bool) -> None:
    """Neither the base brought in, nor a gate, before the merge or after it, also when a later run sees it made."""
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    head = env.world.branch_head()
    env.gh.merge_queue = queued
    out = finish(env, capsys, "--merge-anyway", wait=0)
    if queued:
        assert out["status"] == "waiting"
        env.gh.merge(PR)
        out = finish(env, capsys)
    assert out["status"] == "done" and env.gates.runs == []
    assert env.gh.asked("pr", "merge")[0][6] == head
    [line] = [line for line in out["message"].splitlines() if line.startswith("Merged")]
    assert "without the local gate" in line and "on the user's word" in line and head[:10] in line


def _killed_in_its_gate(env: Env) -> None:
    """A finish that ends with its merge of the base in the worktree, as a ``SIGKILL`` leaves it."""
    real, calls = env.module._undo_merge, []

    def undo(task: Any) -> Any:
        calls.append(1)
        if len(calls) > 1:
            raise SystemExit(137)
        return real(task)

    env.gates.codes = [1]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(env.module, "_undo_merge", undo)
        with pytest.raises(SystemExit):
            env.module.main(["--work-dir", str(env.world.work)])


@pytest.mark.parametrize("on_top", ["nothing", "a commit"])
def test_a_merge_left_by_a_killed_run_is_undone(env: Env, capsys, on_top: str) -> None:
    """The next run undoes it before anything is read; with a commit of the user's on top of it, it is local work."""
    env.world.push_from_elsewhere(SAMPLE_BASE, "theirs.txt")
    before = _state_of(env)
    _killed_in_its_gate(env)
    left = env.world.git("rev-parse", "HEAD", cwd=env.world.work)
    assert left != before[0]
    if on_top == "a commit":
        mine = env.world.commit("mine.txt")
        for _ in range(2):
            out = finish(env, capsys)
            assert out["status"] == "blocked" and "- unpushed:" in out["message"]
            assert env.world.git("rev-parse", "HEAD", cwd=env.world.work) == mine
        return
    env.gh.refuse = {"pr list"}
    assert finish(env, capsys)["status"] == "error"
    assert _state_of(env) == before


# --------------------------------------------------------------------------- #
# GitHub accepts the merge, and has not merged yet: a merge queue
# --------------------------------------------------------------------------- #


def assert_merge_asked(env: Env) -> None:
    """The merge was asked for once, and nothing was cleaned: neither here nor on the issue."""
    assert len(env.gh.asked("pr", "merge")) == 1
    assert env.world.work.is_dir() and local_branch(env)
    assert BRANCH in env.world.origin_heads()
    assert env.gh.asked("issue", "edit") == [] and env.gh.asked("issue", "close") == []
    assert env.issue.state == "OPEN"
    assert env.world.gate_calls() == []


def test_a_queued_pr_is_a_wait(env: Env, capsys) -> None:
    """``gh pr merge`` answers 0 when it only puts the pull request in the queue."""
    env.gh.merge_queue = True
    out = finish(env, capsys, wait=0)
    assert out["status"] == "waiting"
    assert out["run"] == f"python SPHarness/scripts/finish_task.py --work-dir {env.world.work}"
    assert sum(env.clock.sleeps) == 30  # what GitHub needs for a plain merge, whatever WAIT_S is
    assert_merge_asked(env)


def test_a_queued_pr_merged_during_the_run_is_cleaned_up(env: Env, capsys, monkeypatch) -> None:
    import pr_ready  # type: ignore[import-not-found]

    env.gh.merge_queue = True

    def sleep(seconds: float) -> None:
        env.clock.sleep(seconds)
        if len(env.clock.sleeps) == 3:
            env.gh.merge(PR)

    monkeypatch.setattr(pr_ready, "_sleep", sleep)
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert len(env.clock.sleeps) == 3  # nothing was cleaned before
    assert len(env.gh.asked("pr", "merge")) == 1
    assert_cleaned(env)


@pytest.mark.parametrize("merge_state", ["CLEAN", "BLOCKED"])
def test_a_pr_still_queued_is_not_merged_again(env: Env, capsys, merge_state: str) -> None:
    """The next runs wait for the queue, whatever the state of the pull request reads, at the pace of the wait for CI;
    after 30 minutes, a question that does not offer to merge anyway."""
    env.gh.merge_queue = True
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.pr["mergeStateStatus"] = merge_state
    env.clock.sleeps.clear()
    assert finish(env, capsys, wait=60)["status"] == "waiting"
    assert sum(env.clock.sleeps) == 60
    env.wall["t"] += 25 * 60
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.wall["t"] += 10 * 60
    out = finish(env, capsys, wait=0)
    assert out["status"] == "question"
    assert [answer["answer"] for answer in out["answers"]] == ["keep waiting", "stop and leave everything as it is"]
    assert_merge_asked(env)
    env.gh.merge(PR)
    assert finish(env, capsys)["status"] == "done"
    assert len(env.gh.asked("pr", "merge")) == 1
    assert_cleaned(env)


def test_a_pr_that_left_the_queue_is_said_then_merged_again(env: Env, capsys) -> None:
    env.gh.merge_queue = True
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.pr["isInMergeQueue"] = env.gh.merge_queue = False
    out = finish(env, capsys)
    assert out["status"] == "blocked"
    assert "left the merge queue" in out["message"] and PR_URL in out["message"]
    assert_merge_asked(env)
    # The run after it starts over.
    assert finish(env, capsys)["status"] == "done"


def test_a_new_commit_after_the_merge_was_asked_starts_over(env: Env, capsys) -> None:
    """The queue drops a pull request that gets one: its CI is waited for."""
    env.gh.merge_queue = True
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.pr["isInMergeQueue"] = False
    env.world.push_from_elsewhere(BRANCH, "fix.txt")
    env.pr["checks"] = PENDING
    out = finish(env, capsys, wait=0)
    assert out["status"] == "waiting" and "check(s) pending" in out["message"]
    assert_merge_asked(env)


def test_merge_anyway_is_not_said_again_for_a_queued_pr(env: Env, capsys) -> None:
    """The user's words were for the checks that they saw: the next runs follow the queue."""
    env.gh.merge_queue = True
    out = finish(env, capsys, "--merge-anyway", wait=0)
    assert out["status"] == "waiting"
    assert "--merge-anyway" not in out["run"]
    env.wall["t"] += 31 * 60
    out = finish(env, capsys, wait=0)
    assert [answer["run"] for answer in out["answers"] if "--merge-anyway" in (answer["run"] or "")] == []
    assert_merge_asked(env)


def test_a_merged_pr_is_cleaned_up_though_the_queue_cannot_be_read(env: Env, capsys) -> None:
    env.gh.merge_queue = True
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.gh.merge(PR)
    env.gh.refuse = {"queue"}
    assert finish(env, capsys)["status"] == "done"


def test_what_cannot_be_read_after_the_merge_is_a_wait(env: Env, capsys) -> None:
    """Nobody knows that it is merged; the next run does not either while the queue cannot be read."""
    env.gh.merge_queue = True
    env.gh.during("pr merge", lambda: env.gh.refuse.add("pr view"))
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    env.gh.refuse = {"queue"}
    out = finish(env, capsys, wait=0)
    assert out["status"] == "waiting" and "Bad Gateway" in out["message"]
    env.gh.refuse = set()
    assert finish(env, capsys, wait=0)["status"] == "waiting"
    assert_merge_asked(env)


# --------------------------------------------------------------------------- #
# GitHub refuses the merge
# --------------------------------------------------------------------------- #


def test_a_refused_merge_blocks_and_removes_nothing(env: Env, capsys) -> None:
    env.gh.refuse = {"pr merge"}
    out = finish(env, capsys)
    assert out["status"] == "blocked"
    assert "GitHub refused to merge PR #7: GraphQL: Pull request is not mergeable" in out["message"]
    assert len(env.gh.asked("pr", "merge")) == 1
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()
    assert env.world.gate_calls() == []


def test_a_merge_refused_because_already_merged_is_cleaned_up(env: Env, capsys) -> None:
    env.gh.during("pr merge", lambda: env.gh.merge(PR))
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert_cleaned(env)


def test_a_merge_refused_for_a_new_commit_waits_for_its_ci(env: Env, capsys) -> None:
    env.gh.during("pr merge", lambda: env.world.push_from_elsewhere(BRANCH, "pushed-meanwhile.txt"))
    out = finish(env, capsys)
    assert out["status"] == "waiting"
    assert len(env.gh.asked("pr", "merge")) == 1
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()
    # The next run merges the new head.
    assert finish(env, capsys)["status"] == "done"
    assert env.gh.asked("pr", "merge")[1][6] == env.pr["headRefOid"]


# --------------------------------------------------------------------------- #
# A PR merged before the run
# --------------------------------------------------------------------------- #


def test_local_work_after_the_merge_is_a_question(env: Env, capsys) -> None:
    """Asked; its yes, ``--discard-local-work``, cleans up, with no merge and no reading of the checks."""
    env.gh.merge(PR)
    (env.world.work / "notes.txt").write_text("not committed\n")
    out = finish(env, capsys)
    assert out["status"] == "question"
    command = f"python SPHarness/scripts/finish_task.py --work-dir {env.world.work}"
    assert out["answers"] == [
        {"answer": "yes", "run": f"{command} --discard-local-work"},
        {"answer": "no, keep the worktree", "run": f"{command} --keep-worktree"},
    ]
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()
    assert env.world.gate_calls() == []

    assert finish(env, capsys, "--discard-local-work")["status"] == "done"
    assert_cleaned(env)
    assert env.gh.asked("pr", "merge") == [] and env.gh.asked("pr", "checks") == []
    assert env.world.gate_calls() == [["--after-merge", str(env.world.work)]]


def test_a_commit_that_the_pr_does_not_hold_keeps_the_local_branch(env: Env, capsys) -> None:
    """The user dropped the worktree, not the commit: the branch is all that holds it."""
    env.gh.merge(PR)
    mine = env.world.commit("local-only.txt")
    out = finish(env, capsys, "--discard-local-work")
    assert out["status"] == "done"
    assert not env.world.work.exists()
    assert env.world.local(BRANCH) == mine
    assert [line for line in out["message"].splitlines() if f"local branch {BRANCH}" in line and "kept" in line]


def test_keep_worktree_does_everything_else(env: Env, capsys) -> None:
    env.gh.merge(PR)
    (env.world.work / "notes.txt").write_text("not committed\n")
    out = finish(env, capsys, "--keep-worktree")
    assert out["status"] == "done"
    assert (env.world.work / "notes.txt").is_file()
    assert BRANCH not in env.world.origin_heads()
    assert (env.world.main / ".rendered").exists()
    assert f"Worktree kept, with its local work: {env.world.work}" in out["message"]
    assert local_branch(env)
    assert [line for line in out["message"].splitlines() if f"local branch {BRANCH}" in line and "kept" in line]


# --------------------------------------------------------------------------- #
# No PR, or a PR closed unmerged
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("state", ["no PR", "closed"])
def test_with_nothing_to_merge_the_finish_changes_nothing(env: Env, capsys, state: str) -> None:
    """It only merges: it names what abandons a task, in a project that has the command and in one that does not yet."""
    record = _record_sessions(env, PLAN, IMPLEM)
    if state == "no PR":
        env.gh.prs.clear()
    else:
        env.pr["state"] = "CLOSED"
    out = finish(env, capsys)
    assert (out["status"], out["pr"]) == ("blocked", None if state == "no PR" else PR)
    assert out["answers"] == [] and out["run"] is None
    assert "/sph-abandon-task" in out["message"]
    assert f"python SPHarness/scripts/abandon_task.py --work-dir {env.world.work}" in out["message"]
    assert_untouched(env)
    assert local_branch(env) and record.exists() and env.removed == []
    assert env.gh.asked("pr", "close") == env.gh.asked("issue", "close") == []


def _fork_pr(owner: str, number: int = 99, state: str = "OPEN") -> dict[str, Any]:
    return {
        "number": number,
        "url": f"https://github.com/acme/sample/pull/{number}",
        "state": state,
        "baseRefName": SAMPLE_BASE,
        "mergeCommit": None,
        "isCrossRepository": True,
        "headRepositoryOwner": {"login": owner},
    }


def test_the_pr_of_the_users_fork_is_the_tasks_and_a_strangers_is_never_merged(env: Env, capsys) -> None:
    """A clone of the user's fork opens its pull requests upstream. Anyone may open one, from a branch of the task's
    name: a newer one comes first in GitHub's list."""
    owner = env.world.origin.parent.name  # the address of origin: <owner>/origin.git
    theirs = {**_fork_pr(owner.upper(), number=PR), "checks": GREEN}
    stranger = _fork_pr("stranger")
    env.gh.prs[BRANCH] = [stranger, theirs]
    out = finish(env, capsys)
    assert [cmd[3] for cmd in env.gh.asked("pr", "merge")] == [str(PR)]
    assert (out["status"], out["pr"]) == ("done", PR)
    assert (theirs["state"], stranger["state"]) == ("MERGED", "OPEN")


def test_a_strangers_pr_alone_is_no_pr(env: Env, capsys) -> None:
    env.gh.prs[BRANCH] = [_fork_pr("stranger")]
    out = finish(env, capsys)
    assert env.gh.asked("pr", "merge") == []
    assert (out["status"], out["pr"]) == ("blocked", None)
    assert "has no PR" in out["message"]


def _on_the_merge(env: Env) -> None:
    """The PR is merged, and the task's branch is at the base's tip, which holds that merge: a setup started it again
    there, or the user brought it there by hand. Git does not tell which."""
    env.gh.merge(PR)
    env.world.git("fetch", "-q", "origin")
    env.world.git("merge", "-q", "--ff-only", f"origin/{env.world.base}", cwd=env.world.work)
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)


def test_the_merged_pr_of_earlier_work_is_not_the_restarted_tasks(env: Env, capsys) -> None:
    """The issue is open again: nothing of the new work was merged, and nothing is lost."""
    _on_the_merge(env)
    out = finish(env, capsys)
    assert (out["status"], out["pr"]) == ("blocked", None)
    assert "has no PR" in out["message"] and f"#{PR}" in out["message"] and "is open" in out["message"]
    assert env.gh.asked("issue", "edit") == env.gh.asked("issue", "close") == [] and env.world.gate_calls() == []
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()


def test_a_branch_brought_to_the_merge_by_hand_keeps_its_pr(env: Env, capsys) -> None:
    """GitHub closed the issue at the merge: everything that follows a merge is done, and no work is said to be lost."""
    _on_the_merge(env)
    env.issue.state = "CLOSED"
    out = finish(env, capsys)
    assert (out["status"], out["pr"]) == ("done", PR)
    assert f"issue #{ISSUE} is closed" in out["message"]
    [line] = [line for line in out["message"].splitlines() if f"local branch {BRANCH}" in line]
    assert "kept" in line and "not in the merged PR" not in line
    assert env.world.gate_calls() == [["--after-merge", str(env.world.work)]]
    assert not env.world.work.exists()


@pytest.mark.parametrize("on_the_merge", [True, False])
def test_a_commit_pushed_after_the_merge_is_asked_before_the_removal(env: Env, capsys, on_the_merge: bool) -> None:
    """On the task's branch of origin alone, which the finish deletes: no PR brought it to the base. The worktree has
    it, and its local branch keeps it."""
    if on_the_merge:
        _on_the_merge(env)
        env.issue.state = "CLOSED"
    else:
        env.gh.merge(PR)
    mine = env.world.commit("after.txt")
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)
    out = finish(env, capsys)
    assert (out["status"], out["pr"]) == ("question", PR)
    assert "not on GitHub" not in out["message"] and "loses" not in out["message"]
    assert "1 commit" in out["message"] and "after.txt" in out["message"]
    assert f"{BRANCH} on GitHub" in out["message"]
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()

    assert run_answer(env, capsys, out, "yes")["status"] == "done"
    assert not env.world.work.exists() and BRANCH not in env.world.origin_heads()
    assert env.world.local(BRANCH) == mine


# --------------------------------------------------------------------------- #
# What only the branch on GitHub holds
# --------------------------------------------------------------------------- #


def test_a_question_right_after_the_merge_says_that_it_is_made(env: Env, capsys) -> None:
    """Nothing else would tell the user: the next run finds the PR merged already."""
    env.pr["checks"] = PENDING
    head = env.world.branch_head()
    env.gh.during("pr merge", lambda: env.world.push_from_elsewhere(BRANCH, "elsewhere.txt"), after=True)
    out = finish(env, capsys, "--merge-anyway")
    assert out["status"] == "question"
    assert env.gh.asked("pr", "merge")[0][-1] == "--admin" and env.clock.sleeps == []
    made, question = out["message"].splitlines()
    assert made.startswith("Merged without green checks") and made.endswith(f"on the user's word: head {head[:10]}.")
    assert question.startswith(f"PR #{PR} is merged.") and "elsewhere.txt" in question


def test_keeping_the_worktree_keeps_the_commits_of_the_branch(env: Env, capsys) -> None:
    """A "no" that deleted their only copy would be no refusal."""
    env.gh.merge(PR)
    theirs = env.world.push_from_elsewhere(BRANCH, "elsewhere.txt")
    out = finish(env, capsys, "--keep-worktree")
    assert out["status"] == "done"
    assert BRANCH in env.world.origin_heads() and env.world.branch_head() == theirs
    assert [line for line in out["message"].splitlines() if f"{BRANCH} on GitHub is kept" in line]


def test_a_commit_pushed_during_the_finish_is_not_deleted(env: Env, capsys, monkeypatch) -> None:
    """The branch is deleted at the commit that was read, and a yes covers the commits that its question showed."""
    env.gh.merge(PR)
    unblocked, pushed = env.module._unblocked, []

    def push_then(task: Any) -> str:
        if not pushed:
            pushed.append(env.world.push_from_elsewhere(BRANCH, "meanwhile.txt"))
        return unblocked(task)

    monkeypatch.setattr(env.module, "_unblocked", push_then)
    assert finish(env, capsys)["status"] == "error"
    assert BRANCH in env.world.origin_heads() and env.world.branch_head() == pushed[0]
    assert env.world.work.is_dir()

    asked = finish(env, capsys)
    assert asked["status"] == "question" and "meanwhile.txt" in asked["message"]
    last = env.world.push_from_elsewhere(BRANCH, "later.txt")
    again = run_answer(env, capsys, asked, "yes")
    assert again["status"] == "question"
    assert "meanwhile.txt" in again["message"] and "later.txt" in again["message"]
    assert env.world.branch_head() == last
    assert run_answer(env, capsys, again, "yes")["status"] == "done"
    assert_cleaned(env)


def test_local_work_and_the_commits_of_the_branch_take_both_yeses(env: Env, capsys) -> None:
    """Each yes is its own: neither covers what the other one is for."""
    env.gh.merge(PR)
    (env.world.work / "notes.txt").write_text("not committed\n")
    theirs = env.world.push_from_elsewhere(BRANCH, "elsewhere.txt")
    for alone in (["--discard-local-work"], ["--delete-pushed", theirs]):
        out = finish(env, capsys, *alone)
        assert out["status"] == "question"
        for said in ("notes.txt", "1 commit", "elsewhere.txt", BRANCH):
            assert said in out["message"], said
        assert env.world.work.is_dir() and env.world.branch_head() == theirs
    assert run_answer(env, capsys, out, "yes")["status"] == "done"
    assert_cleaned(env)


@pytest.mark.parametrize("flags", [(), ("--keep-worktree",)], ids=["no flag", "keep"])
def test_a_task_whose_base_is_gone_is_finished(integration_env: Env, capsys, flags: tuple[str, ...]) -> None:
    """The branch that received the merge was itself merged and deleted, and the local refs know it."""
    env = integration_env
    _on_the_merge(env)
    env.world.git("update-ref", "-d", "refs/heads/integration", cwd=env.world.origin)
    env.world.git("fetch", "-q", "--prune", "origin")
    out = finish(env, capsys, "--merged-pr", "task", *flags)
    assert (out["status"], out["pr"]) == ("done", PR), out
    assert BRANCH not in env.world.origin_heads()


def test_a_branch_gone_from_github_holds_nothing(integration_env: Env, capsys) -> None:
    """The local ref of a branch deleted on origin still holds the commit, which only the task's branch has there."""
    env = integration_env
    env.gh.merge(PR)
    env.world.push_from_elsewhere("integration", "next.txt")
    env.world.git("fetch", "-q", "origin")
    env.world.git("merge", "-q", "--ff-only", "origin/integration", cwd=env.world.work)
    env.world.git("push", "-q", "origin", BRANCH, cwd=env.world.work)
    env.world.git("update-ref", "-d", "refs/heads/integration", cwd=env.world.origin)
    out = finish(env, capsys, "--merged-pr", "task")
    assert (out["status"], out["pr"]) == ("question", PR)
    assert "next.txt" in out["message"]
    assert BRANCH in env.world.origin_heads()


@pytest.mark.parametrize("unread", ["ls-remote", "fetch"])
def test_a_branch_that_cannot_be_read_is_not_deleted(env: Env, capsys, unread: str) -> None:
    """Neither its tip nor the commit there can be taken for nothing to lose."""
    env.gh.merge(PR)
    env.world.push_from_elsewhere(BRANCH, "elsewhere.txt")
    env.runner.fail_git = (unread,)
    out = finish(env, capsys)
    assert out["status"] == "error" and "the remote hung up" in out["message"]
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()


@pytest.mark.parametrize("answer", ["this task's", "the earlier work's"])
def test_whose_the_merged_pr_is_is_asked_when_nothing_tells(integration_env: Env, capsys, answer: str) -> None:
    """GitHub leaves the issue open after a merge into a branch that is not the default one."""
    env = integration_env
    _on_the_merge(env)
    out = finish(env, capsys)
    assert (out["status"], out["pr"]) == ("question", PR)
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()
    [chosen] = [each["run"] for each in out["answers"] if answer in each["answer"]]
    out = finish(env, capsys, *chosen.split(str(env.world.work))[1].split())
    ours = answer == "this task's"
    assert (out["status"], out["pr"]) == (("done", PR) if ours else ("blocked", None))
    assert env.issue.state == ("CLOSED" if ours else "OPEN")


@pytest.mark.parametrize("unread", ["issue view", "repo view"])
def test_a_merged_pr_that_cannot_be_told_removes_nothing(env: Env, capsys, unread: str) -> None:
    _on_the_merge(env)
    env.gh.refuse = {unread}
    out = finish(env, capsys)
    assert out["status"] == "error" and "Bad Gateway" in out["message"]
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()


def test_a_merged_base_does_not_hide_the_merged_pr(env: Env, capsys) -> None:
    """The base merged into the task's branch after the merge holds it too: the PR is still the task's."""
    env.gh.merge(PR)
    env.world.commit("local-only.txt")
    env.world.git("fetch", "-q", "origin")
    env.world.git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}", cwd=env.world.work)
    out = finish(env, capsys)
    assert (out["status"], out["pr"]) == ("question", PR)


# --------------------------------------------------------------------------- #
# Doubts and failures: nothing is removed
# --------------------------------------------------------------------------- #


def test_an_unreadable_pr_list_is_not_taken_for_no_pr(env: Env, capsys) -> None:
    env.gh.refuse = {"pr list"}
    out = finish(env, capsys)
    assert out["status"] == "error"
    assert "Bad Gateway" in out["message"]
    assert_untouched(env)


def test_an_unreadable_pr_is_an_error(env: Env, capsys) -> None:
    env.gh.refuse = {"pr view"}
    out = finish(env, capsys, "--merge-anyway")
    assert out["status"] == "error"
    assert_untouched(env)


def test_the_main_checkout_is_refused(env: Env, capsys) -> None:
    out = finish(env, capsys, work_dir=env.world.main)
    assert out["status"] == "error"
    assert "is the main checkout" in out["message"]
    assert env.gh.calls == []
    assert_untouched(env)


def test_a_worktree_that_is_not_on_a_task_branch_is_refused(env: Env, capsys) -> None:
    other = env.world.root / "repo-worktrees" / "scratch"
    env.world.git("worktree", "add", "-q", "-b", "scratch", str(other), f"origin/{SAMPLE_BASE}")
    out = finish(env, capsys, work_dir=other)
    assert out["status"] == "error"
    assert "not on a task branch" in out["message"]
    assert other.is_dir() and env.gh.calls == []


def test_a_directory_that_is_no_work_tree_is_refused(env: Env, capsys, tmp_path: Path) -> None:
    out = finish(env, capsys, work_dir=tmp_path / "nowhere")
    assert out["status"] == "error"
    assert env.gh.calls == []


def test_bad_arguments_are_an_error_object(env: Env, capsys) -> None:
    rc = env.module.main(["--merged-pr", "nobody"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 2 and out["status"] == "error" and set(out) == KEYS
    assert env.gh.calls == []


def test_a_clean_up_step_that_fails_stops_there_and_a_rerun_completes(env: Env, capsys) -> None:
    env.runner.fail_git = ("push", "origin", "--delete")
    out = finish(env, capsys)
    assert out["status"] == "error"
    assert "the remote branch SMP_42 could not be deleted" in out["message"]
    assert "Run finish-task again" in out["message"]
    assert env.pr["state"] == "MERGED"
    # The step after the failed one did not run.
    assert env.world.work.is_dir() and BRANCH in env.world.origin_heads()

    env.runner.fail_git = None
    assert finish(env, capsys)["status"] == "done"
    assert len(env.gh.asked("pr", "merge")) == 1
    assert_cleaned(env)


def test_a_branch_that_ends_with_the_tasks_name_is_not_its_branch(env: Env, capsys) -> None:
    """The task's own is already deleted on origin, as GitHub does on a merge when it is set to."""
    env.gh.merge(PR)
    env.world.git("update-ref", f"refs/heads/old/{BRANCH}", SAMPLE_BASE, cwd=env.world.origin)
    head = env.world.git("rev-parse", BRANCH)
    env.world.git("update-ref", "-d", f"refs/heads/{BRANCH}", head, cwd=env.world.origin)
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert f"old/{BRANCH}" in env.world.origin_heads()
    assert_cleaned(env)


def test_an_unexpected_exception_is_an_error_object(env: Env, capsys, monkeypatch) -> None:
    def boom(*_a: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(env.module, "find_pr", boom)
    out = finish(env, capsys)
    assert out["status"] == "error" and "boom" in out["message"]
    assert_untouched(env)


# --------------------------------------------------------------------------- #
# The sessions the pipeline started are removed when the task is done
# --------------------------------------------------------------------------- #

STAYS_LISTED = "stays listed"
PLAN = {"phase": "create-plan", "id": "aaaa1111", "session_id": "aaaa1111-full", "title": "SMP_42 sph-plan a b"}
IMPLEM = {"phase": "implement-task", "id": "bbbb2222", "session_id": "bbbb2222-full", "title": "SMP_42 sph-implem a b"}


def _record_sessions(env: Env, *entries: dict[str, Any]) -> Path:
    from launchers import sessions  # type: ignore[import-not-found]

    path = sessions.record_path(env.world.main, ISSUE)
    assert path is not None and env.world.root in path.parents  # the throwaway repository, never the real one
    assert sessions.save(path, {"short_name": "a b", "sessions": list(entries)})
    return path


def _ready_for(env: Env, path_name: str) -> tuple[str, ...]:
    if path_name == "merge":
        return ()
    env.gh.merge(PR)
    return ("--keep-worktree",)


@pytest.mark.parametrize("path_name", ["merge", "keep-worktree"])
def test_done_removes_the_task_sessions(env: Env, capsys, path_name: str) -> None:
    """Every recorded session is removed, named in ``done`` and ``message``; the record is deleted, with the files of
    its runs."""
    from launchers import sessions  # type: ignore[import-not-found]

    record = _record_sessions(env, PLAN, IMPLEM)
    runs = sessions.runs_dir(record)
    runs.mkdir()
    (runs / "run-1.jsonl").write_text("{}\n", encoding="utf-8")  # the events of a phase run as a process
    out = finish(env, capsys, *_ready_for(env, path_name))
    assert out["status"] == "done"
    assert not runs.exists()
    assert env.removed == ["aaaa1111", "bbbb2222"]
    for line in ("Session removed: SMP_42 sph-plan a b.", "Session removed: SMP_42 sph-implem a b."):
        assert line in out["message"].splitlines()
    assert not record.exists()
    assert out["close_session"] is None
    # Run from no recorded session: no "stays listed" line, a kept worktree included.
    assert STAYS_LISTED not in out["message"]


@pytest.mark.parametrize("path_name", ["merge", "keep-worktree"])
def test_done_archives_the_conversations_of_the_worktree(env: Env, capsys, monkeypatch, path_name: str) -> None:
    """Every one started in it or beneath it, recorded or not, the own session's included: the desktop app lists each
    until it is marked. They are kept as they are, and a sibling task's are left alone."""
    _in_own_session(env, monkeypatch)
    work = env.world.work
    ours = [
        write_conversation(work, "aaaa1111-full", {"archived": False, "at": "x", "by": "cli"}),
        write_conversation(work, "bbbb2222-full"),
        write_conversation(work, "a-run"),
        write_conversation(work, "opened-by-hand"),
        write_conversation(work / ".trial" / "repo", "beneath"),
    ]
    other = work.with_name(f"{work.name}0")
    other.mkdir()
    sibling = write_conversation(other, "sibling")
    before = [path.read_bytes() for path in ours]
    out = finish(env, capsys, *_ready_for(env, path_name))
    assert out["status"] == "done"
    assert [path.stem for path in ours if not is_archived(path)] == []
    assert [path.read_bytes() for path in ours] == before
    assert not is_archived(sibling)
    [line] = [line for line in out["message"].splitlines() if "claude --resume" in line]
    assert line.startswith("5 conversations")


def test_a_conversation_that_cannot_be_archived_is_a_warning(env: Env, capsys, monkeypatch) -> None:
    """The finish is done all the same, and its session stays open on the warning."""
    _in_own_session(env, monkeypatch)
    write_conversation(env.world.work, "unknown", "not json")
    out = finish(env, capsys)
    assert out["status"] == "done"
    [warning] = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
    assert "unknown" in warning
    assert out["close_session"] is None
    assert_cleaned(env)


def test_an_old_conversation_that_cannot_be_archived_does_not_keep_the_session(env: Env, capsys, monkeypatch) -> None:
    """One of a worktree removed long ago: the sweep meets it at every finish."""
    _in_own_session(env, monkeypatch)
    write_conversation(env.world.work.with_name("SMP_7"), "unknown", "not json")
    out = finish(env, capsys)
    assert any("unknown" in line for line in out["message"].splitlines())
    assert out["close_session"] == "claude rm bbbb2222"


@pytest.mark.parametrize("state", ["waiting", "question", "blocked", "error"])
def test_an_unfinished_run_removes_no_session(
    env: Env, capsys, monkeypatch, fake_claude: FakeClaude, state: str
) -> None:
    """It does not close the session it runs in either, and lists no session for the sweep."""
    record = _record_sessions(env, PLAN, IMPLEM)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbb2222-full")
    if state == "waiting":
        env.pr["checks"] = PENDING
    elif state == "question":
        env.gh.merge(PR)
        (env.world.work / "notes.txt").write_text("not committed\n")
    elif state == "blocked":
        env.pr["checks"] = RED
    else:
        env.gh.refuse = {"pr view"}
    out = finish(env, capsys)
    assert out["status"] == state
    assert env.removed == []
    assert record.exists()
    assert out["close_session"] is None
    assert fake_claude.calls() == []


def test_a_failed_removal_is_a_warning(env: Env, capsys) -> None:
    record = _record_sessions(env, PLAN, IMPLEM)
    env.rm_errors["aaaa1111"] = "claude was not found"
    out = finish(env, capsys)
    assert out["status"] == "done"
    warning = (
        "Warning: the session SMP_42 sph-plan a b could not be removed (claude was not found); "
        "remove it with claude rm aaaa1111."
    )
    assert warning in out["message"].splitlines()
    assert "Session removed: SMP_42 sph-implem a b." in out["message"].splitlines()
    assert not record.exists()


def test_a_record_that_cannot_be_deleted_is_a_warning(env: Env, capsys, monkeypatch) -> None:
    record = _record_sessions(env, PLAN)
    real_unlink = Path.unlink

    def unlink(self: Path, *a: Any, **k: Any) -> None:
        if self == record:
            raise PermissionError(13, "Permission denied")
        real_unlink(self, *a, **k)

    monkeypatch.setattr(Path, "unlink", unlink)
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert any(
        line.startswith(f"Warning: the session record {record} could not be deleted")
        for line in out["message"].splitlines()
    )


def test_an_unusable_record_is_kept_with_a_warning(env: Env, capsys) -> None:
    """A record that cannot be used is not deleted, and ``done`` says how to find its sessions."""
    content = "{truncated"
    record = _record_sessions(env, PLAN)
    record.write_text(content, encoding="utf-8")
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert env.removed == []
    assert record.read_text(encoding="utf-8") == content
    warning = next(
        line for line in out["message"].splitlines() if line.startswith(f"Warning: the session record {record}")
    )
    assert "claude agents" in warning and "claude rm <id>" in warning
    assert out["close_session"] is None


def test_the_sessions_are_removed_in_parallel(env: Env, capsys, monkeypatch) -> None:
    """The removals run at the same time, so a slow ``claude rm`` does not add up per session."""
    import threading

    _record_sessions(env, PLAN, IMPLEM)
    barrier = threading.Barrier(2, timeout=5)

    def remove_session(session: str, timeout: int = 0) -> str | None:
        barrier.wait()  # raises BrokenBarrierError when the calls run one after another
        env.removed.append(session)
        return None

    monkeypatch.setattr(env.module.claude_cli, "remove_session", remove_session)
    out = finish(env, capsys)
    assert sorted(env.removed) == ["aaaa1111", "bbbb2222"]
    # The lines keep the order of the record.
    lines = [line for line in out["message"].splitlines() if line.startswith("Session removed")]
    assert lines == ["Session removed: SMP_42 sph-plan a b.", "Session removed: SMP_42 sph-implem a b."]


# --------------------------------------------------------------------------- #
# A finish that is done sweeps the sessions whose worktree is gone
# --------------------------------------------------------------------------- #

BY_HAND = "dddd4444"


def _listed_by_hand(env: Env, fake_claude: FakeClaude) -> None:
    """A session of the task started by hand with the manual line: in the worktree, in no record."""
    entry = {"id": BY_HAND, "kind": "background", "name": "SMP_42 sph-implem a b", "cwd": str(env.world.work)}
    fake_claude.agents([entry])


def test_a_kept_worktree_keeps_its_sessions(env: Env, capsys, fake_claude: FakeClaude) -> None:
    """With ``--keep-worktree`` the sweep runs and removes nothing of this task."""
    _listed_by_hand(env, fake_claude)
    out = finish(env, capsys, *_ready_for(env, "keep-worktree"))
    assert out["status"] == "done"
    assert env.removed == []
    assert ["agents", "--json", "--all"] in fake_claude.calls()


def test_the_finish_forgets_the_guard_states(env: Env, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    """The guard state of every recorded session is deleted, the own session's included."""
    from launchers import sessions  # type: ignore[import-not-found]

    directory = _record_sessions(env, PLAN, IMPLEM).parent
    for entry in (PLAN, IMPLEM):
        sessions.write_guard_state(directory, entry["id"], "connected")
        assert sessions.write_cleared_session(directory, entry["id"], f"{entry['id']}-cleared")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbb2222-full")
    out = finish(env, capsys)
    assert out["close_session"] == "claude rm bbbb2222"
    assert sessions.read_guard_state(directory, "aaaa1111") is None
    assert sessions.read_guard_state(directory, "bbbb2222") is None
    assert list((directory / "guard").iterdir()) == []


def test_a_sweep_that_cannot_list_does_not_fail_the_finish(env: Env, fake_claude: FakeClaude, capsys) -> None:
    """The finish is ``done`` all the same; the listing is a ``warning:`` on stderr."""
    _record_sessions(env, PLAN)
    fake_claude.agents("{not json")
    rc = env.module.main(["--work-dir", str(env.world.work)])
    captured = capsys.readouterr()
    out = json.loads(captured.out)
    assert rc == 0 and out["status"] == "done"
    assert set(out) == KEYS
    assert "Session removed: SMP_42 sph-plan a b." in out["message"].splitlines()
    assert not any("worktree is gone" in line for line in out["message"].splitlines())
    assert "warning: the running sessions could not be read (its output is not JSON)" in captured.err


def test_a_cleared_session_is_still_the_own_one(env: Env, capsys, monkeypatch) -> None:
    """Run from a session whose id changed with /clear, the finish keeps it, for ``close_session``."""
    _record_sessions(env, PLAN, IMPLEM)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "8106c72e-de71-482b-b6ff-f23244229314")
    monkeypatch.setenv("CLAUDE_JOB_DIR", "/Users/x/.claude/jobs/bbbb2222")
    out = finish(env, capsys)
    assert env.removed == ["aaaa1111"]
    assert out["close_session"] == "claude rm bbbb2222"


# --------------------------------------------------------------------------- #
# A clean finish closes its session; one with something to act on leaves it open
# --------------------------------------------------------------------------- #


def _in_own_session(env: Env, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The task's sessions are recorded, and the finish runs in the implement session; the record."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbb2222-full")
    return _record_sessions(env, PLAN, IMPLEM)


def _archived_session(env: Env, *, over: bool) -> None:
    """The notice of an archived session of task 43; its phase can be started again unless it is ``over``."""
    from launchers import sessions  # type: ignore[import-not-found]

    notice = write_notice(env.world.main, 43, id="eeee5555")
    if not over:
        Path(notice["worktree"]).mkdir()
        entry = {"phase": notice["phase"], "id": notice["id"], "session_id": None, "title": notice["title"]}
        assert sessions.save(sessions.record_path(env.world.main, 43), {"short_name": "a b", "sessions": [entry]})


@pytest.mark.parametrize("readable", [True, False])
def test_what_the_report_names_next_does_not_keep_the_session(env: Env, capsys, monkeypatch, readable: bool) -> None:
    """The unblocked issues, read or not, the release and a notice without a command are no reason to stay; issues
    that cannot be read stop nothing."""
    _in_own_session(env, monkeypatch)
    _archived_session(env, over=True)
    env.pr["files"] = changed(f"{SAMPLE_PRODUCT}/core/load.py")
    env.issue.title = "This task"
    env.gh.add(50, title="The next task", labels=["kind:feature", "target:factory"], blocked_by=[ISSUE])
    if not readable:
        env.gh.refuse = {"bulk"}
    out = finish(env, capsys)
    assert out["status"] == "done"
    if readable:
        assert "| #50 | The next task |" in out["message"]
        assert "/sph-setup-task --issue <N>" in out["message"]
    else:
        assert "What this merge unblocked could not be read" in out["message"]
    assert "/sph-release" in out["message"]
    assert any("(eeee5555) was archived on" in line for line in out["message"].splitlines())
    assert out["close_session"] == "claude rm bbbb2222"


def test_a_warning_keeps_the_session(env: Env, capsys, monkeypatch) -> None:
    """A warning of the report is something to act on."""
    _in_own_session(env, monkeypatch)
    env.rm_errors["aaaa1111"] = "claude was not found"
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert any(line.startswith("Warning:") for line in out["message"].splitlines())
    assert out["close_session"] is None
    assert STAYS_LISTED not in out["message"]


def test_a_warning_of_the_sweep_keeps_the_session(
    env: Env, capsys, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The verdict is taken after the sweep."""
    _in_own_session(env, monkeypatch)
    _listed_by_hand(env, fake_claude)
    env.rm_errors[BY_HAND] = "claude was not found"
    out = finish(env, capsys)
    assert "\nWarning: the session SMP_42 sph-implem a b" in out["message"]
    assert out["close_session"] is None


def test_a_notice_with_a_command_does_not_keep_the_session(env: Env, capsys, monkeypatch) -> None:
    """The next setup, hand-off or finish prints it again: it does not go with the session."""
    _in_own_session(env, monkeypatch)
    _archived_session(env, over=False)
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert "SPHarness/scripts/next_step.py --next-cmd implement-task" in out["message"]
    assert out["close_session"] == "claude rm bbbb2222"


def test_a_worktree_that_the_settings_no_longer_give_closes_its_session_all_the_same(
    env: Env, capsys, monkeypatch
) -> None:
    """The directory of the worktrees changed while the task ran: the script would take its session for no session of
    the task, once the record is deleted."""
    write_files(env.world.main, {"SPHarness/scripts/close_session.py": ""})
    _in_own_session(env, monkeypatch)
    monkeypatch.setattr(env.module.sweep, "_worktrees_dirs", lambda main_dir: {"/elsewhere"})
    out = finish(env, capsys)
    assert out["status"] == "done" and out["close_session"] == "claude rm bbbb2222"


def test_a_finished_session_is_closed_by_the_script_that_checks_it(env: Env, capsys, monkeypatch) -> None:
    """The main checkout's, by its whole path: the session's shell is in no directory of the project any more."""
    write_files(env.world.main, {"SPHarness/scripts/close_session.py": ""})
    _in_own_session(env, monkeypatch)
    out = finish(env, capsys)
    script = env.world.main.resolve() / "SPHarness" / "scripts" / "close_session.py"
    assert out["close_session"] == f"python {script} --issue 42 bbbb2222"


# --------------------------------------------------------------------------- #
# Another prefix, and the order of the clean-up
# --------------------------------------------------------------------------- #

ZZ_PLAN = {"phase": "create-plan", "id": "aaaa1111", "session_id": "aaaa1111-full", "title": "ZZ_7 sph-plan a b"}
ZZ_IMPLEM = {"phase": "implement-task", "id": "bbbb2222", "session_id": "bbbb2222-full", "title": "ZZ_7 sph-implem a b"}


@dataclass
class Order:
    """What happened around the worktree's removal."""

    events: list[str] = field(default_factory=list)
    after_removal: list[str] = field(default_factory=list)  # what touched the worktree or the prefix afterwards
    removed_worktree: bool = False


@pytest.fixture
def zz_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    world = make_world(tmp_path, monkeypatch, branch="ZZ_7", settings={"project_prefix": "ZZ"})
    env = make_env(world, monkeypatch)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "bbbb2222-full")
    return env


def _zz_record(env: Env) -> Path:
    from launchers import sessions  # type: ignore[import-not-found]

    path = Path(os.environ["SPH_SESSIONS_DIR"]) / "ZZ_7.json"
    assert sessions.save(path, {"short_name": "a b", "sessions": [ZZ_PLAN, ZZ_IMPLEM]})
    return path


def _watch(env: Env, monkeypatch: pytest.MonkeyPatch, record: Path) -> Order:
    """Log the session removals, the worktree's removal and what runs after it."""
    import cleanup_worktree  # type: ignore[import-not-found]
    import project_settings  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    order = Order()
    work = str(env.world.work)
    remove_session = env.module.claude_cli.remove_session

    def logged_remove_session(session: str, timeout: int = 0) -> str | None:
        order.events.append(f"rm {session}")
        return remove_session(session, timeout)

    real_remove = cleanup_worktree.remove_worktree

    def remove_worktree(work_dir: Path) -> str | None:
        order.events.append(f"worktree (record {'kept' if record.exists() else 'gone'})")
        error = real_remove(work_dir)
        order.removed_worktree = not env.world.work.exists()
        return error

    real_run = subprocess.run

    def run(cmd: Any, *a: Any, **k: Any) -> Any:
        if order.removed_worktree:
            words = [str(word) for word in cmd] if isinstance(cmd, list) else [str(cmd)]
            if any(work in word for word in words) or work in str(k.get("cwd") or os.getcwd()):
                order.after_removal.append(f"command {words}")
        return real_run(cmd, *a, **k)

    real_prefix = project_settings.project_prefix
    real_names = task_names.names

    def project_prefix(main: Any) -> Any:
        if order.removed_worktree:
            order.after_removal.append(f"project_prefix({main})")
        return real_prefix(main)

    def names(where: Any = None, *, main: Any = None) -> Any:
        if order.removed_worktree and (where is not None or main is not None):
            order.after_removal.append(f"names({where}, main={main})")
        return real_names(where, main=main)

    def unlink(self: Path, *a: Any, **k: Any) -> None:
        if self == record:
            order.events.append("record deleted")
        real_unlink(self, *a, **k)

    real_unlink = Path.unlink
    monkeypatch.setattr(env.module.claude_cli, "remove_session", logged_remove_session)
    monkeypatch.setattr(cleanup_worktree, "remove_worktree", remove_worktree)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(project_settings, "project_prefix", project_prefix)
    monkeypatch.setattr(task_names, "names", names)
    monkeypatch.setattr(Path, "unlink", unlink)
    return order


@pytest.mark.real_task_names
def test_the_sessions_go_before_the_worktree_and_the_record_after_it(
    zz_env: Env, capsys, fake_claude: FakeClaude, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = zz_env
    record = _zz_record(env)
    ghost = {"id": "cccc3333", "kind": "background", "name": "ZZ_7 sph-plan by hand", "cwd": str(env.world.work)}
    fake_claude.agents([ghost])
    order = _watch(env, monkeypatch, record)
    out = finish(env, capsys)
    assert out["status"] == "done", out
    assert order.events == ["rm aaaa1111", "worktree (record kept)", "record deleted", "rm cccc3333"]
    assert order.after_removal == []
    assert "Session removed: ZZ_7 sph-plan a b." in out["message"].splitlines()
    # The session started by hand is swept last; the own session is left to close itself.
    swept = "Removed a session whose worktree is gone: ZZ_7 sph-plan by hand (cccc3333)."
    assert swept in out["message"].splitlines()
    assert "Session removed: ZZ_7 sph-implem a b." not in out["message"]
    assert STAYS_LISTED not in out["message"]
    assert out["close_session"] == "claude rm bbbb2222"
    assert not record.exists()
    assert not env.world.work.exists()


def test_a_failed_worktree_removal_keeps_the_record_for_the_rerun(
    env: Env, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    import cleanup_worktree  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    record = _in_own_session(env, monkeypatch)
    real_remove = cleanup_worktree.remove_worktree
    monkeypatch.setattr(cleanup_worktree, "remove_worktree", lambda work_dir: "refusing to remove it: no proof")
    out = finish(env, capsys)
    assert out["status"] == "error"
    assert "the worktree could not be removed: refusing to remove it: no proof" in out["message"]
    assert env.world.work.is_dir()
    assert out["close_session"] is None
    assert env.removed == ["aaaa1111"]
    assert record.exists()
    assert [entry["id"] for entry in sessions.read(record)[0]["sessions"]] == ["bbbb2222"]

    monkeypatch.setattr(cleanup_worktree, "remove_worktree", real_remove)
    out = finish(env, capsys)
    assert out["status"] == "done", out
    assert env.removed == ["aaaa1111"]
    assert not any("session" in line.lower() and "could not" in line for line in out["message"].splitlines())
    assert out["close_session"] == "claude rm bbbb2222"
    assert not record.exists()


def test_keep_worktree_removes_the_sessions_and_deletes_the_record(env: Env, capsys, monkeypatch) -> None:
    record = _in_own_session(env, monkeypatch)
    env.gh.merge(PR)
    out = finish(env, capsys, "--keep-worktree")
    assert out["status"] == "done", out
    assert env.removed == ["aaaa1111"]
    assert env.world.work.is_dir()
    assert not record.exists()
    # A kept worktree keeps the session, and the report says how to remove it.
    assert out["close_session"] is None
    assert "claude rm bbbb2222" in out["message"].rsplit("\n\n", 1)[1]
    assert STAYS_LISTED in out["message"]


@pytest.mark.real_task_names
def test_bad_settings_stop_the_finish_before_anything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """Status ``error``, every key and ``error``/``detail``, exit 2, nothing on stderr, nothing touched."""
    env = make_env(make_world(tmp_path, monkeypatch, settings_text="not json"), monkeypatch)
    path = env.world.main / ".sph" / "settings.json"
    rc = env.module.main(["--work-dir", str(env.world.work)])
    captured = capsys.readouterr()
    out = json.loads(captured.out)
    assert rc == 2
    assert set(out) == KEYS | {"error", "detail"}
    assert out["status"] == "error"
    assert out["error"] == "bad project settings"
    assert out["detail"].startswith(str(path))
    assert str(path) in out["message"]
    assert captured.err == ""
    assert env.gh.calls == []
    assert_untouched(env)


def test_a_session_added_meanwhile_stays_in_the_kept_record(env: Env, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    """The record is trimmed under its lock from its current content, not from the copy read first."""
    import cleanup_worktree  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    record = _in_own_session(env, monkeypatch)
    late = {
        "phase": "implement-task",
        "id": "dddd4444",
        "session_id": "dddd4444-full",
        "title": "SMP_42 sph-implem late",
    }
    remove_session = env.module.claude_cli.remove_session

    def remove_and_hand_off(session: str, timeout: int = 0) -> str | None:
        with sessions.locked(record):
            current = sessions.load(record)
            current["sessions"].append(late)
            sessions.save(record, current)
        return remove_session(session, timeout)

    monkeypatch.setattr(env.module.claude_cli, "remove_session", remove_and_hand_off)
    monkeypatch.setattr(cleanup_worktree, "remove_worktree", lambda work_dir: "refusing to remove it: no proof")
    assert finish(env, capsys)["status"] == "error"
    assert [entry["id"] for entry in sessions.read(record)[0]["sessions"]] == ["bbbb2222", "dddd4444"]


# --------------------------------------------------------------------------- #
# The PR's base
# --------------------------------------------------------------------------- #


@pytest.fixture
def integration_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    """A task cut from ``origin/integration``, as its issue says, whose PR goes to ``integration``; the main checkout on
    the base."""
    env = make_env(make_world(tmp_path, monkeypatch, base="integration"), monkeypatch)
    _label(env, "integration")
    return env


def _label(env: Env, *bases: str) -> None:
    """``bases`` are the task's, by the labels of its issue, which the repository has."""
    env.issue.labels = ["kind:feature", "target:factory", *(f"base:{base}" for base in bases)]
    env.gh.labels = [*env.issue.labels]


def test_a_labelled_issue_is_not_edited(env: Env, capsys) -> None:
    env.issue.labels.append("base:trunk")
    env.gh.labels.append("base:trunk")
    finish(env, capsys)
    assert env.gh.asked("issue", "edit") == [] and env.gh.asked("label") == []


def test_a_merge_into_another_branch_closes_the_issue(integration_env: Env, capsys) -> None:
    """Merged by hand into a base that is not the task's. The main checkout on the base is left with the warning;
    ``base:trunk`` replaced; the issue closed."""
    env = integration_env
    _label(env, "trunk")
    env.gh.merge(PR)
    main_head = env.world.git("rev-parse", "HEAD")
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert "PR #7 is merged into integration." in out["message"]
    assert "Warning: the main checkout is on 'trunk', not on integration: it was left as it is." in out["message"]
    assert env.world.git("rev-parse", "HEAD") == main_head
    # Left as it is: neither rendered nor refreshed.
    assert not (env.world.main / ".rendered").exists()
    assert env.world.gate_calls() == []
    assert env.issue.labels == ["kind:feature", "target:factory", "base:integration"]
    assert env.gh.asked("issue", "close") == [
        ["gh", "issue", "close", str(ISSUE), "--comment", f"Merged into integration by #{PR}."]
    ]
    assert env.issue.state == "CLOSED"
    assert "Issue #42 closed: merged into integration." in out["message"]
    assert "/sph-release" not in out["message"]
    assert_cleaned(env)


def test_a_merge_into_another_branch_fast_forwards_a_checkout_on_it(integration_env: Env, capsys) -> None:
    """The main checkout on ``integration`` is fast-forwarded to ``origin/integration``."""
    env = integration_env
    env.world.git("checkout", "-q", "-b", "integration", "origin/integration")
    out = finish(env, capsys)
    assert "Main checkout fast-forwarded to origin/integration." in out["message"]
    assert env.world.git("rev-parse", "HEAD") == env.world.git(
        "rev-parse", "refs/heads/integration", cwd=env.world.origin
    )
    assert (env.world.main / "feature.txt").is_file()


def test_an_issue_already_closed_is_not_closed_again(integration_env: Env, capsys) -> None:
    """The default branch is not read for it."""
    integration_env.issue.state = "CLOSED"
    finish(integration_env, capsys)
    assert integration_env.gh.asked("issue", "close") == []
    assert integration_env.gh.asked("repo", "view") == []


def test_a_pr_retargeted_during_the_wait_follows_its_new_base(integration_env: Env, capsys) -> None:
    """The PR listed on the base is merged into ``integration``; the finish follows the merged base."""
    env = integration_env
    _label(env, SAMPLE_BASE)
    env.pr["baseRefName"] = SAMPLE_BASE
    env.gh.during("pr merge", lambda: env.pr.update(baseRefName="integration"))
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert "PR #7 is merged into integration." in out["message"]
    assert env.issue.labels == ["kind:feature", "target:factory", "base:integration"]
    assert env.issue.state == "CLOSED"


@pytest.mark.parametrize("answer", ["merge", "merged-meanwhile"])
def test_an_unreadable_merged_base_is_a_wait(integration_env: Env, capsys, answer: str) -> None:
    """The base listed before the merge may not be the one it was merged into: nothing is done on a guess."""
    env = integration_env
    if answer == "merged-meanwhile":
        env.gh.during("pr merge", lambda: env.gh.merge(PR))
    env.gh.refuse = {"pr view:state,baseRefName,mergeCommit"}
    assert finish(env, capsys)["status"] == "waiting"
    env.gh.refuse = set()
    assert_merge_asked(env)
    assert finish(env, capsys)["status"] == "done"
    assert env.issue.state == "CLOSED"
    assert len(env.gh.asked("pr", "merge")) == 1


def test_the_release_is_suggested_only_for_the_setting_base(integration_env: Env, capsys) -> None:
    """No hint, and no list of files asked, for a merge into another base."""
    integration_env.pr["files"] = changed(f"{SAMPLE_PRODUCT}/core/load.py")
    out = finish(integration_env, capsys)
    assert "/sph-release" not in out["message"]
    assert integration_env.gh.asked("api", "--paginate") == []


def test_another_default_branch_closes_a_merge_into_main(env: Env, capsys) -> None:
    """The default branch is read from GitHub, not taken for the setting."""
    env.gh.default_branch = "develop"
    out = finish(env, capsys)
    assert env.issue.state == "CLOSED"
    assert "Issue #42 closed: merged into trunk." in out["message"]


@pytest.mark.parametrize(
    ("refused", "command"),
    [
        ("issue view", "gh issue edit 42 --add-label base:integration"),
        ("label list", "gh label create base:integration"),
        ("repo view", "gh issue close 42 --comment"),
        ("issue close", "gh issue close 42 --comment"),
    ],
)
def test_a_failed_label_or_close_is_a_warning(integration_env: Env, capsys, refused: str, command: str) -> None:
    """Each failure is a ``Warning:`` line that names the command to run by hand; the clean-up goes on."""
    env = integration_env
    if refused == "label list":
        # The label is made only where the PR, merged by hand, went to another base than the task's.
        _label(env)
        env.gh.merge(PR)
    # The issue is read before the merge too, for the task's base.
    env.gh.during("pr merge" if refused == "issue view" else "pr list", lambda: env.gh.refuse.add(refused))
    out = finish(env, capsys)
    assert out["status"] == "done"
    warnings = [line for line in out["message"].splitlines() if line.startswith("Warning:")]
    assert any(command in line for line in warnings), warnings
    assert_cleaned(env)


def test_a_base_with_a_problem_skips_the_label_and_the_close(integration_env: Env, capsys) -> None:
    """A PR merged by hand into a task branch: no label, no close, a warning."""
    env = integration_env
    env.world.git("push", "-q", "origin", "origin/integration:refs/heads/SMP_12")
    env.pr["baseRefName"] = "SMP_12"
    env.gh.merge(PR)
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert env.gh.asked("issue") == [] and env.gh.asked("label") == []
    assert any(line.startswith("Warning:") and "SMP_12" in line for line in out["message"].splitlines())


def test_the_conflict_advice_names_the_base(integration_env: Env, capsys) -> None:
    integration_env.pr.update(mergeable="CONFLICTING", mergeStateStatus="DIRTY")
    out = finish(integration_env, capsys)
    assert "merge origin/integration into the branch in the implement session, and push" in out["message"]


# The two ways out of a changed base, for a task of ``trunk`` whose PR goes to ``integration``.
TAKE_THE_NEW = [
    "git merge origin/integration",
    "git commit --allow-empty",
    "gh issue edit 42 --add-label base:integration --remove-label base:trunk",
]
BACK_TO_THE_OLD = "gh pr edit 7 --base trunk"


@pytest.fixture
def retargeted_env(integration_env: Env) -> Env:
    """A task of ``trunk`` whose PR, green, was sent to ``integration`` on GitHub."""
    _label(integration_env, "trunk")
    return integration_env


@pytest.mark.parametrize("case", ["both", "old-base-gone", "new-base-of-a-task", "conflict"])
def test_a_changed_base_blocks_the_merge(retargeted_env: Env, capsys, case: str) -> None:
    """The green checks are the old base's: nothing is merged, and the message gives the ways out that exist."""
    env = retargeted_env
    new, ways = "integration", [*TAKE_THE_NEW, BACK_TO_THE_OLD]
    if case == "old-base-gone":
        env.world.git("update-ref", "-d", "refs/heads/trunk", cwd=env.world.origin)
        ways = TAKE_THE_NEW
    elif case == "new-base-of-a-task":
        env.world.git("push", "-q", "origin", "origin/integration:refs/heads/SMP_12")
        env.pr["baseRefName"] = new = "SMP_12"
        ways = [BACK_TO_THE_OLD]
    elif case == "conflict":
        env.pr.update(mergeable="CONFLICTING", mergeStateStatus="DIRTY")
    out = finish(env, capsys)
    assert out["status"] == "blocked"
    message = out["message"]
    assert "- base-changed:" in message and new in message and "trunk" in message
    assert [way for way in [*TAKE_THE_NEW, BACK_TO_THE_OLD] if way in message] == ways
    # The label lets the merge through: last. And no advice to merge the new base but as one of the two ways.
    assert sorted(ways, key=message.index) == ways
    assert message.count("git merge ") == ("git merge origin/integration" in ways)
    assert "- conflict:" not in message
    assert env.gh.asked("pr", "checks") == [] and env.clock.sleeps == []
    assert_untouched(env)
    assert env.gh.asked("issue", "edit") == [] and env.gh.asked("label") == []


def _said_if_right(out: dict[str, Any], base: str) -> str:
    """What the message says of the submodules that ``base`` changed, if it is the right one."""
    assert out["status"] == "blocked"
    said = out["message"].partition(f"If {base} is right: ")[2]
    assert "rm -rf" not in said and "submodule update" not in said
    return str(said)


@pytest.mark.parametrize("new", ["integration", "SMP_12"])
def test_a_changed_base_says_what_it_did_to_the_submodules(retargeted_env: Env, capsys, new: str) -> None:
    """The merge that the message gives does not touch their folders. Nothing for a branch that cannot be a base."""
    env = retargeted_env
    library = _with_a_library(env)
    env.world.git("push", "-q", "-f", "origin", f"{SAMPLE_BASE}:refs/heads/{new}")
    version = library.version({"lib.py": "2\n"})
    commit_on(env.world.origin, new, {LIBRARY: Recorded(version)})
    env.pr["baseRefName"] = new
    before = _state_of(env)
    out = finish(env, capsys)
    if new == "SMP_12":
        assert out["status"] == "blocked" and LIBRARY not in out["message"]
        return
    said = _said_if_right(out, new)
    assert LIBRARY in said and version[:10] in said and "before any git add -A" in said
    assert _state_of(env) == before
    assert_untouched(env)


def test_an_issue_with_no_label_has_none_to_remove(integration_env: Env, capsys) -> None:
    """Its base is the setting's."""
    _label(integration_env)
    message = finish(integration_env, capsys)["message"]
    assert "gh issue edit 42 --add-label base:integration" in message and "--remove-label" not in message
    assert BACK_TO_THE_OLD in message


def test_the_corrected_label_lets_the_merge_through(retargeted_env: Env, capsys) -> None:
    env = retargeted_env
    assert finish(env, capsys)["status"] == "blocked"
    _label(env, "integration")
    out = finish(env, capsys)
    assert out["status"] == "done"
    assert "PR #7 is merged into integration." in out["message"]
    assert_cleaned(env)


def test_a_base_changed_during_the_wait_blocks(retargeted_env: Env, capsys, monkeypatch) -> None:
    import pr_ready  # type: ignore[import-not-found]

    env = retargeted_env
    env.pr.update(baseRefName="trunk", checks=PENDING)

    def sleep(seconds: float) -> None:
        env.clock.sleep(seconds)
        env.pr.update(baseRefName="integration", checks=GREEN)

    monkeypatch.setattr(pr_ready, "_sleep", sleep)
    out = finish(env, capsys)
    assert out["status"] == "blocked" and len(env.clock.sleeps) == 1
    assert all(way in out["message"] for way in [*TAKE_THE_NEW, BACK_TO_THE_OLD])
    assert_untouched(env)


def test_a_pr_retargeted_and_merged_by_hand_during_the_wait_follows_its_new_base(
    retargeted_env: Env, capsys, monkeypatch
) -> None:
    import pr_ready  # type: ignore[import-not-found]

    env = retargeted_env
    env.pr.update(baseRefName="trunk", checks=PENDING)

    def sleep(seconds: float) -> None:
        env.clock.sleep(seconds)
        env.pr["baseRefName"] = "integration"
        env.gh.merge(PR)

    monkeypatch.setattr(pr_ready, "_sleep", sleep)
    out = finish(env, capsys)
    assert out["status"] == "done" and len(env.clock.sleeps) == 1
    assert "PR #7 is merged into integration." in out["message"]
    assert (env.issue.labels[-1], env.issue.state) == ("base:integration", "CLOSED")
    assert_cleaned(env)


@pytest.mark.parametrize("case", ["two-labels", "unreadable"])
def test_a_base_that_cannot_be_told_merges_nothing(env: Env, capsys, case: str) -> None:
    """There is nothing to compare with, whatever the user said of the checks."""
    if case == "two-labels":
        _label(env, "trunk", "integration")
        _the_base_changes_the_library(env, _with_a_library(env), "another version")
    else:
        env.gh.refuse = {"issue view"}
    for flags in ((), ("--merge-anyway",)):
        out = finish(env, capsys, *flags)
        if case == "two-labels":
            assert out["status"] == "blocked"
            assert "base:trunk" in out["message"] and "base:integration" in out["message"]
            # The label left may be a new base of the PR, whose green checks are the old one's: a commit comes first.
            commit = out["message"].index("git commit --allow-empty")
            assert out["message"].index("git merge origin/trunk") < commit < out["message"].index("one base label")
            said = _said_if_right(out, "trunk")
            assert f"{LIBRARY}: version" in said and "before any git add -A" in said
        else:
            assert out["status"] == "error" and "Bad Gateway" in out["message"]
        assert (out["pr"], out["pr_url"]) == ((PR, PR_URL) if case == "two-labels" else (None, None))
    assert env.gh.asked("pr", "view") == []
    assert_untouched(env)


def test_the_protected_branches_are_never_deleted(env: Env) -> None:
    """``main``, ``master`` (always), the setting's base and the PR's base."""
    module = env.module
    for branch, setting, pr_base in (
        ("main", SAMPLE_BASE, None),
        ("master", SAMPLE_BASE, None),
        (SAMPLE_BASE, SAMPLE_BASE, None),
        ("beta-test", "beta-test", None),
        ("integration", SAMPLE_BASE, "integration"),
    ):
        task = module.Task(
            work_dir=env.world.work, main_dir=env.world.main, branch=branch, issue=ISSUE, setting=setting
        )
        with pytest.raises(module.Stop) as exc:
            module._delete_remote_branch(task, "", [], pr_base)
        assert "protected" in exc.value.message
    assert {SAMPLE_BASE, "SMP_42"} <= env.world.origin_heads()


# --------------------------------------------------------------------------- #
# The harness as a submodule
# --------------------------------------------------------------------------- #

UPDATE = "git submodule update --init SPHarness"


@pytest.fixture
def sub_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    return make_env(make_world(tmp_path, monkeypatch, submodule=True), monkeypatch)


def _harness(env: Env) -> HarnessOrigin:
    assert env.world.harness is not None
    return env.world.harness


def _inside(env: Env, tree: Path) -> str:
    return _harness(env).git("rev-parse", "HEAD", cwd=tree / "SPHarness")


def _commit_recorded(env: Env) -> str:
    """A commit made in the submodule of the worktree, on no branch of its origin; recorded by the branch, pushed."""
    work = env.world.work
    commit = _harness(env).commit_inside(work)
    env.world.git("commit", "-q", "-m", "record mine", "SPHarness", cwd=work)
    env.world.git("push", "-q", "origin", "HEAD", cwd=work)
    return commit


def _move_harness(env: Env, files: dict[str, str]) -> str:
    """The task moves the harness to a new published version, committed and pushed."""
    work = env.world.work
    commit = _harness(env).version(files)
    env.world.git("fetch", "-q", "origin", cwd=work / "SPHarness")
    env.world.git("checkout", "-q", commit, cwd=work / "SPHarness")
    env.world.git("commit", "-q", "-m", "move the harness", "SPHarness", cwd=work)
    env.world.git("push", "-q", "origin", BRANCH, cwd=work)
    return commit


def test_the_merged_version_reaches_the_main_checkout_before_the_render(sub_env: Env, capsys) -> None:
    """The render and the after-merge step are the new version's."""
    new = _move_harness(sub_env, {"scripts/render_agents.py": RENDER_STUB.replace(".rendered", ".rendered-new")})
    (sub_env.world.main / ".git" / "info" / "exclude").write_text(".rendered-new\n")
    out = finish(sub_env, capsys)
    main = sub_env.world.main
    assert out["status"] == "done", out
    assert _inside(sub_env, main) == new
    assert (main / ".rendered-new").is_file() and not (main / ".rendered").exists()
    [line] = [line for line in out["message"].splitlines() if "SPHarness" in line]
    assert new[:10] in line and not line.startswith("Warning")
    assert out["message"].splitlines().index(line) < out["message"].splitlines().index("Agents rendered on main.")
    assert sub_env.world.git("status", "--porcelain") == ""


def test_the_main_checkouts_submodule_keeps_its_work(sub_env: Env, capsys) -> None:
    """Its own work is left as it is, and the finish goes on."""
    main = sub_env.world.main
    (main / "SPHarness" / "scripts" / "verify.py").write_text(GATE_STUB + "# mine\n")
    before = _inside(sub_env, main)
    new = _move_harness(sub_env, {"new.py": "new\n"})
    out = finish(sub_env, capsys)
    assert out["status"] == "done", out
    assert "Main checkout fast-forwarded to origin/trunk." in out["message"].splitlines()
    assert_cleaned(sub_env)
    [line] = [line for line in out["message"].splitlines() if "SPHarness" in line]
    assert line.startswith("Warning: ") and line.endswith(f"run: {UPDATE}")
    assert _inside(sub_env, main) == before != new
    assert line.index("commit or drop the files first") < line.index(UPDATE)


def test_the_main_checkout_whose_directory_became_a_submodule(env: Env, capsys) -> None:
    """The task replaces the directory by the submodule, and the main checkout holds a file that git does not track, so
    that the submodule is not filled: one warning says what to do and what did not run."""
    main = env.world.main
    make_submodule(env.world.root, env.world.work)
    write_files(main / "SPHarness" / "scripts", {"mine.log": "mine\n"})
    out = finish(env, capsys)
    assert out["status"] == "done", out
    assert_cleaned(env)
    lines = out["message"].splitlines()
    [warning] = [line for line in lines if line.startswith("Warning")]
    assert "the agents were not rendered and the project's after-merge step did not run" in warning
    assert warning.endswith("run python SPHarness/scripts/render_agents.py there.")
    assert "Agents rendered on main." not in lines and AFTER_MERGE_LINE not in lines
    assert f"rm -rf SPHarness && {UPDATE}" in warning
    assert "it holds scripts/mine.log: move out what you want to keep" in warning
    assert (main / "SPHarness" / "scripts" / "mine.log").read_text() == "mine\n"


def _leave(env: Env, work: str) -> None:
    """Leave ``work`` in the submodule of the worktree, pushed nowhere."""
    inside = env.world.work / "SPHarness"
    if work == "edited file":
        (inside / "scripts" / "verify.py").write_text("mine\n")
    elif work == "new file":
        (inside / "new.py").write_text("mine\n")
    elif work == "recorded commit":
        _commit_recorded(env)
    else:
        (inside / "scripts" / "verify.py").write_text("mine\n")
        env.world.git("stash", "-q", cwd=inside)


@pytest.mark.parametrize("work", ["edited file", "new file", "recorded commit", "stash"])
def test_work_inside_the_submodule_blocks_the_merge(sub_env: Env, capsys, work: str) -> None:
    """The blockers are checked before the flag: what blocks a plain run blocks this one."""
    _leave(sub_env, work)
    out = finish(sub_env, capsys, "--merge-anyway")
    assert out["status"] == "blocked"
    if work.endswith("file"):
        assert "- uncommitted:" in out["message"] and "M SPHarness" in out["message"]
        assert UPDATE not in out["message"]
    else:
        [line] = [line for line in out["message"].splitlines() if line.startswith("- harness-unpushed:")]
        assert "push them to a branch of its origin, or move SPHarness/ to a commit that is on one" in line
    assert_untouched(sub_env)


@pytest.mark.parametrize("work", ["edited file", "recorded commit"])
def test_work_inside_the_submodule_is_asked_before_the_removal(sub_env: Env, capsys, work: str) -> None:
    """Merged on GitHub, its base records the commit, which is still nowhere but here."""
    _leave(sub_env, work)
    sub_env.gh.merge(PR)
    sub_env.world.git("fetch", "-q", "origin")
    out = finish(sub_env, capsys)
    assert out["status"] == "question", out
    assert sub_env.world.work.is_dir()
    commit = work == "recorded commit"
    said = "1 commit(s) inside SPHarness/" if commit else "uncommitted or untracked file(s)"
    assert said in out["message"]
    lost = "the commits inside SPHarness/" if commit else "the uncommitted files"
    assert f"A yes loses {lost}." in out["message"]
    out = finish(sub_env, capsys, "--discard-local-work")
    assert out["status"] == "done", out
    assert not sub_env.world.work.exists()


def test_a_commit_that_the_base_records_is_no_work_of_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """A branch of the harness squashed and deleted after the project took a commit of it: a task that leaves the
    submodule alone finishes as with a directory."""
    world = make_world(tmp_path, monkeypatch, submodule=True)
    env = make_env(world, monkeypatch)
    harness = _harness(env)
    pinned = harness.version({"a.py": "a\n"}, branch="side")
    for tree in (world.main, world.work):
        world.git("fetch", "-q", "origin", "side", cwd=tree / "SPHarness")
        world.git("checkout", "-q", pinned, cwd=tree / "SPHarness")
    world.git("commit", "-q", "-m", "take it", "SPHarness")
    world.git("push", "-q", "origin", SAMPLE_BASE)
    world.git("reset", "-q", "--hard", f"origin/{SAMPLE_BASE}", cwd=world.work)
    world.commit("feature.txt")
    world.git("push", "-q", "-f", "origin", BRANCH, cwd=world.work)
    harness.drop("side")
    for tree in (world.main, world.work):
        world.git("fetch", "-q", "--prune", "origin", cwd=tree / "SPHarness")
    out = finish(env, capsys)
    assert out["status"] == "done", out
    assert [line for line in out["message"].splitlines() if "SPHarness" in line or line.startswith("Warning")] == []
    assert world.git("status", "--porcelain") == ""
    assert_cleaned(env)


def _base_moves(env: Env) -> None:
    """The base moves the harness, and the task merges the base: git moves the recorded commit, not the files."""
    world, harness = env.world, _harness(env)
    harness.recorded_elsewhere(harness.version({"base.py": "base\n"}))
    world.git("fetch", "-q", "origin", cwd=world.work)
    world.git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}", cwd=world.work)
    world.git("push", "-q", "origin", BRANCH, cwd=world.work)


@pytest.mark.parametrize("unpushed", [False, True])
def test_after_a_merge_of_the_base_the_advice_names_the_command(sub_env: Env, capsys, unpushed: bool) -> None:
    """Its work, when it holds some, is pushed first: the command takes a commit out of sight."""
    if unpushed:
        _harness(sub_env).commit_inside(sub_env.world.work)
    _base_moves(sub_env)
    out = finish(sub_env, capsys)
    assert out["status"] == "blocked"
    [line] = [line for line in out["message"].splitlines() if UPDATE in line]
    assert f"run: {UPDATE}, or git add SPHarness when this task moves the harness" in line
    assert ("once its commits are pushed" in line) is unpushed
    if not unpushed:
        sub_env.world.git("submodule", "--quiet", "update", "--init", "SPHarness", cwd=sub_env.world.work)
        assert finish(sub_env, capsys)["status"] == "done"


def test_the_conflict_advice_adds_the_command_for_a_submodule(sub_env: Env, capsys) -> None:
    sub_env.pr.update(mergeable="CONFLICTING", mergeStateStatus="DIRTY")
    out = finish(sub_env, capsys)
    assert (f"merge origin/{SAMPLE_BASE} into the branch in the implement session, then run {UPDATE}, and push") in out[
        "message"
    ]


def test_a_pushed_commit_is_counted_though_its_submodule_cannot_be_fetched(sub_env: Env, capsys) -> None:
    """Another computer pushed a commit that records a harness never published: git gets the commit, then fails on the
    submodule, which the count does not need."""
    world, there = sub_env.world, sub_env.world.root / "there"
    sub_env.gh.merge(PR)
    # A project that took its harness by hand has git's own default, which the sample turns off.
    world.git("config", "submodule.SPHarness.fetchRecurseSubmodules", "on-demand")
    world.git("clone", "-q", "-b", BRANCH, str(world.origin), str(there))
    world.git("update-index", "--cacheinfo", f"160000,{'1' * 40},SPHarness", cwd=there)
    world.git("commit", "-q", "-m", "their harness", cwd=there)
    world.git("push", "-q", "origin", BRANCH, cwd=there)
    out = finish(sub_env, capsys)
    assert out["status"] == "question", out["message"]
    assert "their harness" in out["message"]


def test_a_submodule_that_cannot_be_read_removes_nothing(sub_env: Env, capsys) -> None:
    (sub_env.world.work / "SPHarness" / ".git").write_text("gitdir: nowhere\n")
    sub_env.gh.merge(PR)
    out = finish(sub_env, capsys)
    assert out["status"] == "error"
    assert sub_env.world.work.is_dir()


def test_a_base_that_moved_meanwhile_is_fetched_before_it_blocks(sub_env: Env, capsys) -> None:
    """The base took a commit of the harness whose branch is gone, and GitHub merged that base into the PR: nothing here
    has fetched it, and the commit is no work of the task."""
    harness = _harness(sub_env)
    pinned = harness.version({"a.py": "a\n"}, branch="side")
    harness.recorded_elsewhere(pinned)
    harness.drop("side")
    sub_env.gh.merge_commit(BRANCH, SAMPLE_BASE, "the base")
    out = finish(sub_env, capsys)
    assert out["status"] == "done", out
    assert_cleaned(sub_env)


@pytest.mark.parametrize("state", ["open", "merged"])
def test_an_empty_submodule_is_said_with_the_command(sub_env: Env, capsys, state: str) -> None:
    """The PR moves the harness to a published commit, and the worktree has no file of it to say where that commit
    is."""
    world = sub_env.world
    _move_harness(sub_env, {"new.py": "new\n"})
    world.git("submodule", "--quiet", "deinit", "-f", "SPHarness", cwd=world.work)
    if state == "merged":
        sub_env.gh.merge(PR)
        assert "SPHarness/, which is empty" in finish(sub_env, capsys)["message"]
        return
    out = finish(sub_env, capsys)
    assert out["status"] == "blocked"
    [line] = [line for line in out["message"].splitlines() if line.startswith("- harness-unpushed:")]
    assert line == f"- harness-unpushed: SPHarness/ is empty, run: {UPDATE}"
    world.git("submodule", "--quiet", "update", "--init", "SPHarness", cwd=world.work)
    assert finish(sub_env, capsys)["status"] == "done"
