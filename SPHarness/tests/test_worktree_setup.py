"""Real-git tests for ``SPHarness/scripts/worktree-setup.sh``.

The ``<prefix>_<N>`` task path: a branch cut from ``origin/<base>``, published
with an upstream; a re-run is a no-op. The script links and copies nothing
of the main checkout but the harness's environment: a project's own
worktree step, which it finds by itself, does.

The fixture is the sample project (``SPHarness/tests/_sample.py``: a bare ``origin``
on the base ``trunk`` plus its clone, with an isolated git config) holding a
copy of the script; the branches are the sample's names.

A run of the script starts some fifty processes, and git some more: each state
that several tests start from, the task's worktree already set up first of all,
is built once per run, and copied for each test (``built_state``). A test runs
the script for what it alone proves: once a command that an error gives has done
its work, the setup that follows is not run again when another test runs it from
the same place. The script runs under ``/bin/bash`` when it exists (macOS bash
3.2), else ``bash``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest

from SPHarness.tests._gitrepo import Repo, make_repo
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_PATHS,
    SAMPLE_SETTINGS,
    HarnessOrigin,
    Recorded,
    built_state,
    commit_on,
    copy_state,
    make_submodule,
    refs_of,
    write_files,
)
from SPHarness.tests.conftest import harness_python, write_brick, write_harness_python, write_step

# The subject is a shell script, which coverage does not measure; the Python scripts that it calls have tests of their own.
pytestmark = pytest.mark.usefixtures("unmeasured")

BRANCH = SAMPLE_NAMES.branch(42)
OTHER_BRANCH = SAMPLE_NAMES.branch(43)
UPSTREAM = f"origin/{BRANCH}"

Result = subprocess.CompletedProcess[str]


# --------------------------------------------------------------------------- #
# The states that the tests start from
# --------------------------------------------------------------------------- #


def _copied(
    name: str, build: Callable[[Path, pytest.MonkeyPatch], None], root: Path, monkeypatch: pytest.MonkeyPatch
) -> Repo:
    """A copy, under ``root``, of the state ``name`` that ``build`` makes once per run."""
    state = built_state(f"worktree-setup-{name}", lambda work: build(work, monkeypatch))
    repo: Repo = Repo.at(root.resolve(), copy_state(state, root, monkeypatch), SAMPLE_SETTINGS)
    return repo


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    return make_repo(tmp_path, monkeypatch)


def _build_task(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _done(make_repo(work, monkeypatch).setup(BRANCH))


@pytest.fixture
def task(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, Path]:
    """The project, and its task's worktree, set up."""
    repo = _copied("task", _build_task, tmp_path, monkeypatch)
    return repo, repo.worktrees / BRANCH


def _build_relative(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = make_repo(work, monkeypatch)
    repo.git("config", "worktree.useRelativePaths", "true")
    _done(repo.setup(BRANCH))
    if "gitdir: /" in (repo.worktrees / BRANCH / ".git").read_text():
        pytest.skip("git older than 2.48 writes absolute paths")


@pytest.fixture
def relative(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, Path]:
    """As ``task``, with ``worktree.useRelativePaths``: the worktree's ``.git`` file and its registration hold relative
    paths."""
    repo = _copied("relative", _build_relative, tmp_path, monkeypatch)
    return repo, repo.worktrees / BRANCH


def _build_submodule(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = make_repo(work, monkeypatch)
    (repo.clone / "SPHarness" / "version").write_text("1\n", encoding="utf-8")
    make_submodule(repo.root, repo.main)


@pytest.fixture
def submodule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, HarnessOrigin]:
    """The project with the harness as a submodule, which holds a file ``version``; and the harness's repository."""
    repo = _copied("submodule", _build_submodule, tmp_path, monkeypatch)
    return repo, HarnessOrigin.at(repo.root)


def _build_filled(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _done(_copied("submodule", _build_submodule, work, monkeypatch).setup(BRANCH))


@pytest.fixture
def filled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, HarnessOrigin, Path]:
    """As ``submodule``, and the task's worktree, set up."""
    repo = _copied("filled", _build_filled, tmp_path, monkeypatch)
    return repo, HarnessOrigin.at(repo.root), repo.worktrees / BRANCH


def _build_killed(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _copied("filled", _build_filled, work, monkeypatch)
    _record_version(repo, HarnessOrigin.at(repo.root), BRANCH, "2")
    _killed_setup(repo)


@pytest.fixture
def killed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, HarnessOrigin, Path]:
    """As ``filled``, after a setup killed in its move to a new version of the harness: the worktree is at origin's tip,
    its harness at the old version."""
    repo = _copied("killed", _build_killed, tmp_path, monkeypatch)
    return repo, HarnessOrigin.at(repo.root), repo.worktrees / BRANCH


def _build_merged(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = make_repo(work, monkeypatch)
    (repo.clone / "SPHarness" / "version").write_text("1\n", encoding="utf-8")
    repo.git("add", "SPHarness")
    repo.git("commit", "-q", "-m", "a version")
    repo.git("push", "-q")
    _done(repo.setup(BRANCH))
    make_submodule(repo.root, repo.main)
    repo.git("merge", "-q", SAMPLE_BASE, cwd=repo.worktrees / BRANCH)


@pytest.fixture
def merged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, Path]:
    """The project, and its task's worktree, which held ``SPHarness/`` as a directory and merged the base that made it a
    submodule: ``SPHarness/`` is empty there."""
    repo = _copied("merged", _build_merged, tmp_path, monkeypatch)
    return repo, repo.worktrees / BRANCH


# A submodule of the project that is not the harness, in the worktree. Its name holds a space and a slash.
LIBRARY = "libs/my lib"


def _build_libraries(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = make_repo(work, monkeypatch)
    for name in ("nested", "lib"):
        source = repo.root / f"{name}-source"
        repo.git("init", "-q", "--bare", str(repo.root / f"{name}.git"))
        repo.git("clone", "-q", str(repo.root / f"{name}.git"), str(source))
        if name == "lib":
            repo.git("submodule", "--quiet", "add", f"file://{repo.root}/nested.git", "nested", cwd=source)
        _commit(repo, source, "version")
        repo.git("push", "-q", "origin", "HEAD", cwd=source)
    commit_on(repo.root / "lib.git", "side", {"version": "1\n"})
    repo.git("submodule", "--quiet", "add", "-b", "side", f"file://{repo.root}/lib.git", LIBRARY)
    repo.git("submodule", "--quiet", "add", f"file://{repo.root}/nested.git", "unfilled")
    repo.git("commit", "-q", "-m", "two libraries")
    repo.git("push", "-q")
    _done(repo.setup(BRANCH))
    repo.git("submodule", "--quiet", "update", "--init", "--recursive", LIBRARY, cwd=repo.worktrees / BRANCH)


@pytest.fixture
def libraries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, Path]:
    """The project with two submodules, and its task's worktree, where ``LIBRARY`` alone is filled, with the one that it
    nests. It is recorded at the tip of ``side``, a branch of its origin ``lib.git``."""
    repo = _copied("libraries", _build_libraries, tmp_path, monkeypatch)
    return repo, repo.worktrees / BRANCH


def _build_replaced(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _copied("libraries", _build_libraries, work, monkeypatch)
    make_submodule(repo.root, repo.main)
    repo.git("push", "-q", "origin", f"{SAMPLE_BASE}:refs/heads/{BRANCH}")


@pytest.fixture
def replaced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, HarnessOrigin, Path]:
    """As ``libraries``: the task's worktree holds ``SPHarness/`` as a directory, and is behind the change that makes it
    a submodule."""
    repo = _copied("replaced", _build_replaced, tmp_path, monkeypatch)
    return repo, HarnessOrigin.at(repo.root), repo.worktrees / BRANCH


# --------------------------------------------------------------------------- #
# What the tests do and look at
# --------------------------------------------------------------------------- #


def _done(res: Result) -> Result:
    assert res.returncode == 0, res.stdout + res.stderr
    return res


def _refused(res: Result) -> Result:
    assert res.returncode == 1, res.stdout + res.stderr
    assert "already set up" not in res.stdout
    return res


class _State(NamedTuple):
    commit: str
    branch: str
    upstream: str
    changes: list[str]


def _state(repo: Repo, wt: Path) -> _State:
    """What git says of a tree, in one command. Its branch is ``(detached)`` on none."""
    lines = repo.git("status", "--porcelain=v2", "--branch", cwd=wt).stdout.splitlines()
    said = dict(line[2:].split(" ", 1) for line in lines if line.startswith("# "))
    changes = [line for line in lines if not line.startswith("# ")]
    return _State(said["branch.oid"], said["branch.head"], said.get("branch.upstream", ""), changes)


def _head(tree: Path) -> str:
    """The commit that ``tree`` is at."""
    asked = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tree, capture_output=True, text=True, check=True)
    return asked.stdout.strip()


def _local(repo: Repo) -> dict[str, str]:
    """The commit of each branch of the main checkout."""
    return refs_of(repo.clone / ".git")


def _registration(repo: Repo) -> Path:
    """Git's own directory of the task's worktree."""
    return repo.clone / ".git" / "worktrees" / BRANCH


def _worktrees(repo: Repo) -> dict[str, str]:
    """The path of each worktree that git lists, as it prints it, and its branch: empty on none."""
    listed = {}
    for block in repo.git("worktree", "list", "--porcelain").stdout.strip().split("\n\n"):
        path, *rest = block.splitlines()
        on = [line.removeprefix("branch refs/heads/") for line in rest if line.startswith("branch ")]
        listed[path.removeprefix("worktree ")] = on[0] if on else ""
    return listed


def _listed(repo: Repo, branch: str = BRANCH) -> list[str]:
    """The paths where git lists a worktree on ``branch``."""
    return [path for path, on in _worktrees(repo).items() if on == branch]


def _commit(repo: Repo, wt: Path, name: str) -> str:
    (wt / name).write_text(f"{name}\n")
    repo.git("add", name, cwd=wt)
    repo.git("commit", "-q", "-m", name, cwd=wt)
    return _head(wt)


def _shown(repo: Repo, wanted: str, cwd: Path | None = None) -> str:
    return repo.git("show", wanted, cwd=cwd).stdout


def _partial(repo: Repo, wt: Path) -> None:
    """The worktree has no upstream, as after a setup that stopped: the next one rebuilds it."""
    repo.git("branch", "--unset-upstream", cwd=wt)


def _hook(repo: Repo, name: str, body: str) -> Path:
    """The main checkout's git hook ``name``, which every worktree runs."""
    hook = repo.clone / ".git" / "hooks" / name
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


def _killed_setup(repo: Repo) -> None:
    """A setup killed once the files of the kept worktree are moved, before its submodules follow."""
    # git runs the hook once the files are moved; the script is the parent of that git
    hook = _hook(repo, "post-checkout", 'kill -9 "$(ps -o ppid= -p "$PPID" | tr -d " ")"')
    assert repo.setup(BRANCH).returncode == -9
    hook.unlink()


def _push_elsewhere(repo: Repo, name: str) -> str:
    """Another computer adds the file ``name`` to the task's branch of origin; the commit."""
    return repo.push_from_elsewhere({name: f"{name}\n"}, BRANCH, message=name)


def _record_version(repo: Repo, harness: HarnessOrigin, branch: str, version: str) -> str:
    """``branch`` of origin records a new version of the harness, pushed from another computer; its commit."""
    commit = commit_on(harness.origin, SAMPLE_BASE, {"version": f"{version}\n"})
    repo.push_from_elsewhere({"SPHarness": Recorded(commit)}, branch)
    return commit


def _version(tree: Path) -> str:
    return (tree / "SPHarness" / "version").read_text(encoding="utf-8")


def _run_shell(repo: Repo, command: str) -> None:
    """Run ``command`` as the error prints it, as the user would."""
    done = subprocess.run(["sh", "-c", command], cwd=repo.clone, env=repo.env, capture_output=True, text=True)
    assert done.returncode == 0, f"{command}: {done.stdout}{done.stderr}"


def _run_printed(repo: Repo, res: Result, part: str = "  cd ") -> None:
    """Run the one command of the error, on a line of its own, that holds ``part``."""
    (command,) = [line for line in res.stderr.splitlines() if line.startswith("  ") and part in line]
    _run_shell(repo, command)


def _save_each(repo: Repo, res: Result) -> list[str]:
    """Save on a new branch each thing that the error says to save, with its command; the branches, in their order."""
    commands = [line for line in res.stderr.splitlines() if " branch <new branch> " in line]
    branches = [f"kept-{number}" for number in range(len(commands))]
    for command, branch in zip(commands, branches, strict=True):
        _run_shell(repo, command.replace("<new branch>", branch))
    return branches


def _save(repo: Repo, res: Result, commit: str) -> None:
    """Push ``commit``, of a submodule, to a branch ``kept`` as the error says to, with its command as it is printed."""
    (command,) = [line for line in res.stderr.splitlines() if " push origin " in line]
    _run_shell(repo, command.replace("<commit>", commit).replace("<new branch>", "kept"))


def _from_origin(output: str) -> list[str]:
    """The lines that setup_task.py shows to the user."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    return setup_task._from_origin(output)


def _rebuilt(res: Result) -> bool:
    """Whether setup_task.py takes the worktree for a rebuilt one."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    return setup_task._worktree_rebuilt(res.stdout, res.stderr)


def _kept(res: Result) -> bool:
    """Whether setup_task.py takes the worktree for one that was already set up."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    return setup_task._worktree_kept(res.stdout, BRANCH)


def assert_not_seeded(repo: Repo, wt: Path) -> None:
    """With no step that takes them, the worktree holds none of the main checkout's untracked items, though the main
    checkout holds them."""
    for item in ("venv", "config/secrets.yaml", ".mypy_cache", ".testmondata"):
        assert (repo.clone / item).exists()
        assert not (wt / item).exists()
        assert not (wt / item).is_symlink()
    assert not (wt / "config").exists()


# --------------------------------------------------------------------------- #
# A new worktree
# --------------------------------------------------------------------------- #


def _recording_step(repo: Repo, status: int = 0, extra: str = "") -> tuple[Path, Path]:
    """The main checkout's brick ``worktree.sh``, neither tracked nor executable: it appends to its log its directory, its arguments and the number
    of branches origin holds when it runs, runs ``extra``, prints a line on each stream, and exits ``status``."""
    log = repo.root / "step.log"
    body = (
        f'printf "%s|%s|%s|%s\\n" "$PWD" "$1" "$2" "$(git ls-remote --heads origin | wc -l | tr -d " ")" >> "{log}"\n'
        f"{extra}\n"
        "echo 'the step says out'\n"
        "echo 'the step says err' >&2\n"
        f"exit {status}"
    )
    return write_brick(repo.clone, "worktree.sh", body), log


def _runs(log: Path) -> list[list[str]]:
    return [line.split("|") for line in log.read_text().splitlines()] if log.exists() else []


def test_task_mode(repo: Repo) -> None:
    """A published branch in its worktree; nothing untracked of the main checkout there, a package beside the
    tracked ones included. The harness's environment is linked, then the project's step runs once, in the worktree,
    before the push, its output on the script's stderr. A second setup keeps it all."""
    packages = Path(SAMPLE_PATHS["shipped"][0])
    write_files(repo.clone / packages, {"other/__init__.py": ""})
    venv = repo.clone / ".sph" / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "python").write_text("#!/bin/sh\nexit 0\n")
    _, log = _recording_step(repo, extra='test -L "$2/.sph/venv" || exit 9')
    res = _done(repo.setup(BRANCH))
    wt = repo.worktrees / BRANCH
    state = _state(repo, wt)
    assert (state.branch, state.upstream, state.changes) == (BRANCH, UPSTREAM, [])
    assert refs_of(repo.origin)[BRANCH] == state.commit
    assert_not_seeded(repo, wt)
    assert (wt / packages / "__init__.py").is_file()
    assert not (wt / packages / "other").exists() and not (wt / packages / "other").is_symlink()
    link = wt / ".sph" / "venv"
    assert link.is_symlink() and link.resolve() == venv.resolve()
    assert f"linked: {link} -> {venv}" in res.stderr.splitlines()
    ((cwd, given_main, given_wt, heads),) = _runs(log)
    assert Path(cwd).resolve() == wt.resolve()
    assert (given_main, given_wt) == (str(repo.clone), str(wt))
    assert heads == "1"  # the base alone: the task branch is pushed after the step
    for line in ("the step says out", "the step says err"):
        assert line in res.stderr.splitlines()
        assert line not in res.stdout
    assert res.stdout.splitlines()[-1] == f"To start working: cd {wt}"

    again = _done(repo.setup(BRANCH))
    assert _kept(again)
    assert len(_runs(log)) == 1


def test_another_base_and_another_directory(repo: Repo) -> None:
    """A new branch is cut from ``origin/<base>``, which no local branch needs to hold. The directory may be an ignored
    one inside the main checkout. The script reads no prefix: any task branch is one."""
    branch = "XY_42"
    tip = repo.push_from_elsewhere({"INTEGRATION.md": "on integration\n"}, "integration")
    write_files(repo.clone / ".git" / "info", {"exclude": "/.worktrees/\n"})
    inside = repo.clone / ".worktrees"
    _done(repo.setup(branch, inside, base="integration"))
    assert _state(repo, inside / branch) == (tip, branch, f"origin/{branch}", [])
    assert_not_seeded(repo, inside / branch)
    assert not repo.worktrees.exists()
    assert repo.git("status", "--porcelain").stdout == ""


def test_usage_errors(repo: Repo) -> None:
    """The first argument is a plain directory name, the directory, the main checkout and the Python required absolute
    paths, the base a branch name; nothing is created on a usage error."""
    given, main, python = str(repo.root / "given"), str(repo.clone), sys.executable
    for args in (
        [BRANCH, given, SAMPLE_BASE],
        [BRANCH, given, SAMPLE_BASE, main],
        [BRANCH, given, SAMPLE_BASE, main, python, "x"],
        [BRANCH, "relative/dir", SAMPLE_BASE, main, python],
        [BRANCH, given, SAMPLE_BASE, "relative/dir", python],
        [BRANCH, given, SAMPLE_BASE, main, "relative/dir"],
        ["", given, SAMPLE_BASE, main, python],
        ["../x", given, SAMPLE_BASE, main, python],
        ["a/b", given, SAMPLE_BASE, main, python],
        ["..", given, SAMPLE_BASE, main, python],
        ["-x", given, SAMPLE_BASE, main, python],
        [BRANCH, given, "a..b", main, python],
        [BRANCH, given, "@{-1}", main, python],
        [BRANCH, given, "", main, python],
    ):
        res = repo.raw(*args)
        assert res.returncode == 1, (args, res.stdout + res.stderr)
        if "relative/dir" not in args:  # a good directory: the count, the branch or the base is what is refused
            assert res.stderr.startswith("Usage: ") and "<base>" in res.stderr, (args, res.stderr)
        assert not repo.worktrees.exists() and not (repo.root / "given").exists(), args
        assert not (repo.clone / "relative").exists(), args
    assert list(_worktrees(repo)) == [main]


def test_a_refused_push_is_said_on_stderr(repo: Repo) -> None:
    """The last step: git has already written on stderr, which is what setup_task.py shows."""
    _hook(repo, "pre-push", "exit 1")
    res = _refused(repo.setup(BRANCH))
    assert f"Error: 'git push -u origin {BRANCH}' failed." in res.stderr.splitlines()
    assert f"  cd {repo.worktrees / BRANCH} && git push -u origin {BRANCH}" in res.stderr.splitlines()


def test_a_step_that_leaves_the_branch_is_repaired(repo: Repo) -> None:
    """The script puts the worktree back on its branch by itself, and says it on stderr (:meth:`Repo.raw`)."""
    write_brick(repo.clone, "worktree.sh", 'git -C "$2" checkout -q -b elsewhere')
    res = _done(repo.setup(BRANCH))
    assert any(line.startswith("Error:") for line in res.stderr.splitlines()), res.stderr
    assert _state(repo, repo.worktrees / BRANCH).branch == BRANCH


def test_a_failing_step_fails_the_setup_and_the_next_one_runs_it_again(task: tuple[Repo, Path]) -> None:
    """Exit 1, the error line on stderr, the worktree removed and its branch kept, at the tip of origin's, which the
    setup has just taken and says: the next setup has nothing left to say of it. That one creates the worktree again and
    runs the step, though the failed one wrote a file that git does not ignore."""
    repo, wt = task
    tip = _push_elsewhere(repo, "theirs.txt")
    _partial(repo, wt)
    failing, log = _recording_step(repo, status=3, extra='touch "$2/generated.txt"')
    res = _refused(repo.setup(BRANCH))
    assert f"Error: the project's worktree step failed (exit 3): {failing}" in res.stderr.splitlines()
    assert "the step says out" in res.stderr.splitlines()
    assert len(_from_origin(res.stderr)) == 1
    assert not wt.exists() and _listed(repo) == []
    assert _local(repo)[BRANCH] == tip

    _recording_step(repo)
    assert not _kept(_done(repo.setup(BRANCH)))
    assert len(_runs(log)) == 2
    assert _state(repo, wt) == (tip, BRANCH, UPSTREAM, [])


def test_a_worktree_the_failed_step_cannot_remove_is_said(repo: Repo) -> None:
    """When the worktree a failed step leaves cannot be removed (here a step that locks it), the script says so
    on stderr and still exits 1. Nothing is pushed."""
    failing, _ = _recording_step(repo, status=3, extra='git -C "$2" worktree lock "$2"')
    res = _refused(repo.setup(BRANCH))
    wt = repo.worktrees / BRANCH
    assert f"Warning: could not remove the worktree {wt}; remove it before the next setup:" in res.stderr
    assert f"Error: the project's worktree step failed (exit 3): {failing}" in res.stderr.splitlines()
    assert BRANCH not in refs_of(repo.origin)


def test_a_brick_that_is_no_file_fails_the_setup(repo: Repo) -> None:
    """A dangling link is no "nothing to do": the project meant to have one."""
    brick = repo.clone / "scripts" / "project" / "worktree.sh"
    brick.parent.mkdir(parents=True)
    brick.symlink_to(repo.root / "nowhere")
    res = _refused(repo.setup(BRANCH))
    assert f"step failed (exit 127): {brick}" in res.stderr


# --------------------------------------------------------------------------- #
# A directory that is there, and is not a worktree set up
# --------------------------------------------------------------------------- #


def test_a_partial_worktree_is_rebuilt_when_nothing_stops_it(task: tuple[Repo, Path]) -> None:
    """Uncommitted work stops it, and a lock. Rebuilt, it keeps its commits, which are pushed; the stashes are the
    repository's, and stay too. setup_task.py reads what became of it."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    repo, wt = task
    mine = _commit(repo, wt, "mine.txt")
    _partial(repo, wt)
    (repo.clone / "README.md").write_text("mine\n")
    repo.git("stash")
    stashed = refs_of(repo.clone / ".git", "refs")["stash"]

    (wt / "new.txt").write_text("mine\n")
    res = _refused(repo.setup(BRANCH))
    assert "new.txt" in res.stderr and (wt / "new.txt").read_text() == "mine\n"
    (wt / "new.txt").unlink()

    repo.git("worktree", "lock", str(wt))
    res = _refused(repo.setup(BRANCH))
    assert setup_task._RECOVERY_LINES[0] in setup_task._lines(res.stdout)
    assert _listed(repo) == [str(wt)] and not _rebuilt(res)
    repo.git("worktree", "unlock", str(wt))

    res = _done(repo.setup(BRANCH))
    assert _rebuilt(res) and not _kept(res)
    assert _state(repo, wt) == (mine, BRANCH, UPSTREAM, [])
    assert refs_of(repo.origin)[BRANCH] == mine
    assert refs_of(repo.clone / ".git", "refs")["stash"] == stashed
    assert _from_origin(res.stdout) == []


def test_a_worktree_whose_git_file_is_wrong_stops_the_setup(task: tuple[Repo, Path]) -> None:
    repo, wt = task
    (wt / ".git").write_text(f"gitdir: {repo.root / 'nowhere'}\n")
    res = _refused(repo.setup(BRANCH))
    assert any(line.startswith("Error:") for line in res.stderr.splitlines()), res.stderr
    assert (wt / "README.md").is_file()


def test_a_directory_that_holds_files_and_no_git_is_not_removed(repo: Repo) -> None:
    """Git lists nothing there: nobody knows whose files they are."""
    wt = repo.worktrees / BRANCH
    write_files(wt, {"notes.md": "mine\n"})
    res = _refused(repo.setup(BRANCH))
    assert "notes.md" in res.stderr
    assert (wt / "notes.md").read_text() == "mine\n"


def test_an_unreadable_directory_stops_the_setup(repo: Repo) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    wt = repo.worktrees / BRANCH
    wt.mkdir(parents=True)
    wt.chmod(0)
    try:
        res = _refused(repo.setup(BRANCH))
    finally:
        wt.chmod(0o755)
    assert any(line.startswith("Error:") for line in res.stderr.splitlines()), res.stderr


def test_an_unreadable_worktree_is_not_taken_for_a_deleted_one(task: tuple[Repo, Path]) -> None:
    """A listed worktree that cannot be read stops the setup on its permissions; nothing is removed."""
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    repo, wt = task
    wt.chmod(0)
    try:
        res = _refused(repo.setup(BRANCH))
    finally:
        wt.chmod(0o755)
    assert f"Error: worktree {wt} is listed by git but cannot be read." in res.stderr.splitlines(), res.stderr
    assert "Move these files" not in res.stderr
    assert _listed(repo) == [str(wt)]
    assert (wt / ".git").exists()


def test_a_repository_cloned_by_hand_there_is_not_deleted_with_its_work(repo: Repo) -> None:
    """No worktree of this repository: its stashes are its own, and so are its commits. Without any work, it still holds
    the files that git ignores: the setup names the command that removes it, and removes nothing."""
    wt = repo.worktrees / BRANCH
    repo.git("clone", "-q", str(repo.origin), str(wt))
    mine = _commit(repo, wt, "mine.txt")
    (wt / "README.md").write_text("mine\n")
    repo.git("stash", cwd=wt)
    stashed = refs_of(wt / ".git", "refs")["stash"]
    res = _refused(repo.setup(BRANCH))
    assert str(wt) in res.stderr and mine[:7] in res.stderr and stashed[:7] in res.stderr
    assert (wt / ".git").is_dir()
    repo.git("stash", "clear", cwd=wt)
    repo.git("reset", "-q", "--hard", f"origin/{SAMPLE_BASE}", cwd=wt)
    write_files(wt, {"config/local.yaml": "mine\n"})  # ignored: config/
    res = _refused(repo.setup(BRANCH))
    assert (wt / "config" / "local.yaml").is_file()
    assert not _rebuilt(res)
    _run_printed(repo, res, "rm -rf")
    _done(repo.setup(BRANCH))
    assert _listed(repo) == [str(wt)]


def test_a_worktree_of_another_repository_there_is_not_deleted(repo: Repo) -> None:
    """Two projects may share a directory and a prefix: git lists none there for this one."""
    wt, other = repo.worktrees / BRANCH, repo.root / "other"
    repo.git("clone", "-q", str(repo.origin), str(other))
    repo.git("worktree", "add", "-q", "-b", BRANCH, str(wt), cwd=other)
    res = _refused(repo.setup(BRANCH))
    assert (wt / ".git").is_file()
    assert not _rebuilt(res)
    _run_printed(repo, res, "rm -rf")
    _done(repo.setup(BRANCH))
    assert _listed(repo) == [str(wt)]


@pytest.mark.parametrize(
    "there",
    [
        "clone-on-the-base",
        "clone-on-the-task-branch",
        "clone-on-no-branch",
        "worktree-of-another-clone",
    ],
)
def test_the_way_out_of_another_repository_in_the_place_of_a_listed_worktree_works(
    task: tuple[Repo, Path], there: str
) -> None:
    """The worktree's directory deleted by hand, with no prune, then the project cloned there; or another project, which
    shares the directory and the prefix, sets its worktree up there. Git still lists the first one, and refuses to
    remove it: every command given works."""
    repo, wt = task
    shutil.rmtree(wt)
    if there == "worktree-of-another-clone":
        other = repo.root / "other"
        repo.git("clone", "-q", str(repo.origin), str(other))
        repo.git("worktree", "add", "-q", str(wt), BRANCH, cwd=other)
    else:
        branch = SAMPLE_BASE if there == "clone-on-the-base" else BRANCH
        repo.git("clone", "-q", "-b", branch, str(repo.origin), str(wt))
    if there == "clone-on-no-branch":
        repo.git("checkout", "-q", "--detach", cwd=wt)
    res = _refused(repo.setup(BRANCH))
    assert (wt / ".git").exists() and _listed(repo) == [str(wt)]
    assert not _rebuilt(res)
    commands = [line.strip() for line in res.stderr.splitlines() if line.startswith("  ")]
    assert commands, res.stderr
    for command in commands:
        _run_shell(repo, command)
    _done(repo.setup(BRANCH))
    assert (wt / ".git").is_file() and _listed(repo) == [str(wt)]


# --------------------------------------------------------------------------- #
# A worktree git still lists but whose directory was deleted
# --------------------------------------------------------------------------- #


def _stop_a_rebase(repo: Repo, wt: Path, *options: str) -> None:
    """Leave ``wt`` in the middle of a rebase, on a detached ``HEAD`` whose commits its branch has."""
    _commit(repo, wt, "mine.txt")
    repo.git("rebase", *options, "--exec", "false", "HEAD~1", cwd=wt, check=False)
    assert (_registration(repo) / "rebase-merge").is_dir()


def _start_a_bisect(repo: Repo, wt: Path) -> None:
    """Leave ``wt`` in the middle of a bisect of three commits, on a detached ``HEAD``."""
    repo.git("bisect", "start", "HEAD", "HEAD~2", cwd=wt)
    assert (_registration(repo) / "BISECT_LOG").is_file()


def test_a_deleted_worktree_is_rebuilt_elsewhere(task: tuple[Repo, Path]) -> None:
    """Two registrations on the branch (one of a ``git worktree add -f`` by hand), the directory of one deleted with its
    parent, the one of the other recreated without its ``.git`` and holding only tool clutter: each is removed, that
    directory too, and the worktree is built in the directory now given, over an empty one. A commit never pushed is
    never reset away: it is pushed."""
    repo, old = task
    b, c = repo.root / "B", repo.root / "C"
    tip = _commit(repo, old, "local.txt")
    shutil.rmtree(old)
    repo.git("worktree", "add", "-q", "-f", str(c / BRANCH), BRANCH)
    assert len(_listed(repo)) == 2
    shutil.rmtree(c)
    write_files(old, {"__pycache__/a.pyc": "x", ".DS_Store": ""})
    (b / BRANCH).mkdir(parents=True)
    res = _done(repo.setup(BRANCH, b))
    assert f"Worktree {c / BRANCH} is listed by git but its directory is gone." in res.stdout.splitlines()
    assert "git worktree unlock" not in res.stderr
    assert _rebuilt(res) and not _kept(res)
    assert list(_worktrees(repo)) == [str(repo.clone), str(b / BRANCH)]
    assert not old.exists() and not c.exists()
    assert _state(repo, b / BRANCH) == (tip, BRANCH, UPSTREAM, [])
    assert refs_of(repo.origin)[BRANCH] == tip
    assert _from_origin(res.stdout) == []


def test_a_deleted_worktree_off_its_branch_is_rebuilt(task: tuple[Repo, Path]) -> None:
    """Git lists on no branch the one deleted in a rebase, and refuses the task's branch in any other directory; it
    refuses a new worktree in the place of one that was on another branch too."""
    repo, wt = task
    b = repo.root / "B" / BRANCH
    _stop_a_rebase(repo, wt)
    shutil.rmtree(wt)
    repo.git("worktree", "add", "-q", "-b", "other", str(b))
    shutil.rmtree(b)
    _done(repo.setup(BRANCH, b.parent))
    assert _worktrees(repo) == {str(repo.clone): SAMPLE_BASE, str(b): BRANCH}


@pytest.mark.parametrize("left", ["nothing", "empty-directory"])
def test_a_commit_that_a_deleted_worktree_alone_keeps_is_saved_or_dropped(task: tuple[Repo, Path], left: str) -> None:
    """Made on no branch: each command given works, though git refuses to remove a worktree whose directory is there
    without its ``.git``."""
    repo, wt = task
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    shutil.rmtree(wt)
    if left == "empty-directory":
        wt.mkdir()
    res = _refused(repo.setup(BRANCH))
    assert str(wt) in _worktrees(repo)
    (saved,) = _save_each(repo, res)
    assert _local(repo)[saved] == mine
    (last,) = [line for line in res.stderr.splitlines() if "To drop them" in line]
    _run_shell(repo, last.rpartition(": ")[2])
    assert str(wt) not in _worktrees(repo) and not wt.exists()


def test_a_deleted_worktree_keeps_what_a_merge_left(task: tuple[Repo, Path]) -> None:
    """Its registration alone holds the changes that the merge set apart, and what it staged. What the error says to run
    saves both, and the next setup goes on."""
    repo, wt = task
    commit_on(repo.clone / ".git", "other", {"theirs.txt": "theirs\n"})
    (wt / "README.md").write_text("mine\n")
    repo.git("merge", "-q", "--autostash", "--no-ff", "--no-commit", "other", cwd=wt)
    shutil.rmtree(wt)
    res = _refused(repo.setup(BRANCH))
    assert _listed(repo) == [str(wt)]
    apart, staged = _save_each(repo, res)
    assert _shown(repo, f"{apart}:README.md") == "mine\n"
    assert _shown(repo, f"{staged}:theirs.txt") == "theirs\n"
    _done(repo.setup(BRANCH))
    assert _listed(repo) == [str(wt)]


def test_a_worktree_with_relative_paths_deleted_with_its_parent_is_checked(relative: tuple[Repo, Path]) -> None:
    """Its registration is found whatever is gone above it: the rebase is recognised, and the changes that it set apart
    are named."""
    repo, wt = relative
    b = repo.root / "B"
    (wt / "README.md").write_text("mine\n")
    _stop_a_rebase(repo, wt, "--autostash")
    shutil.rmtree(wt.parent)
    res = _refused(repo.setup(BRANCH, b))
    (saved,) = _save_each(repo, res)
    assert _shown(repo, f"{saved}:README.md") == "mine\n"
    _done(repo.setup(BRANCH, b))
    assert _worktrees(repo) == {str(repo.clone): SAMPLE_BASE, str(b / BRANCH): BRANCH}


@pytest.mark.parametrize(
    "resolved",
    [["README.md"], ["README.md", "two.txt"]],
    ids=["half", "whole"],
)
def test_what_was_staged_in_a_conflict_is_kept(task: tuple[Repo, Path], resolved: list[str]) -> None:
    """The index of the deleted worktree alone holds it. A path still in conflict counts as in ``HEAD``: the command
    saves the others, and the next setup knows them for saved."""
    repo, wt = task
    commit_on(repo.clone / ".git", "onto", {"README.md": "theirs\n", "two.txt": "theirs\n"}, start=BRANCH)
    write_files(wt, {"README.md": "mine\n", "two.txt": "mine\n"})
    repo.git("add", "-A", cwd=wt)
    repo.git("commit", "-q", "-m", "mine", cwd=wt)
    repo.git("rebase", "onto", cwd=wt, check=False)
    assert sorted(line.split()[-1] for line in _state(repo, wt).changes if line[0] == "u") == ["README.md", "two.txt"]
    write_files(wt, dict.fromkeys(resolved, "resolved\n"))
    repo.git("add", *resolved, cwd=wt)
    shutil.rmtree(wt)
    res = _refused(repo.setup(BRANCH))
    assert str(wt) in _worktrees(repo)
    (saved,) = _save_each(repo, res)
    for name in ("README.md", "two.txt"):
        assert _shown(repo, f"{saved}:{name}") == ("resolved\n" if name in resolved else "theirs\n")
    _done(repo.setup(BRANCH))
    assert _listed(repo) == [str(wt)]


def test_a_deleted_worktree_whose_index_cannot_be_read_stops_the_setup(task: tuple[Repo, Path]) -> None:
    """Nobody knows what was staged there: its registration is not removed."""
    repo, wt = task
    index = _registration(repo) / "index"
    index.write_bytes(b"no index")
    shutil.rmtree(wt)
    res = _refused(repo.setup(BRANCH))
    assert str(index) in res.stderr
    assert _listed(repo) == [str(wt)]


def test_a_worktree_whose_registration_is_not_found_stops_the_setup(relative: tuple[Repo, Path]) -> None:
    """Git lists it through a link that leads nowhere: nothing could be checked, so nothing is removed, but by the
    command given."""
    repo, wt = relative
    a, b, c = wt.parent, repo.root / "B", repo.root / "C"
    a.rename(c)
    a.symlink_to(c)
    shutil.rmtree(c)
    assert _listed(repo) == [str(c / BRANCH)]
    res = _refused(repo.setup(BRANCH, b))
    assert _listed(repo) == [str(c / BRANCH)]
    _run_printed(repo, res, "worktree remove")
    _done(repo.setup(BRANCH, b))
    assert _listed(repo) == [str(b / BRANCH)]


@pytest.mark.parametrize("operation", ["rebase", "bisect"])
def test_the_commit_where_a_rebase_or_a_bisect_started_is_named(task: tuple[Repo, Path], operation: str) -> None:
    """Started from a commit made on no branch, it leaves ``HEAD`` elsewhere: git's directory of the deleted worktree
    alone holds that commit, which is named once."""
    repo, wt = task
    for name in ("0.txt", "1.txt"):
        _commit(repo, wt, name)
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    if operation == "rebase":
        repo.git("rebase", "--onto", "HEAD~3", "HEAD~1", "--exec", "false", cwd=wt, check=False)
        repo.git("reset", "-q", "--hard", BRANCH, cwd=wt)
    else:
        repo.git("bisect", "start", "HEAD~1", "HEAD~3", cwd=wt)  # that commit is none of those marked
    assert _head(wt) != mine
    shutil.rmtree(wt)
    (saved,) = _save_each(repo, _refused(repo.setup(BRANCH)))
    assert _local(repo)[saved] == mine
    _done(repo.setup(BRANCH))


def test_a_worktree_deleted_in_a_bisect_is_rebuilt_elsewhere(task: tuple[Repo, Path]) -> None:
    """Git lists it on no branch, and refuses the task's branch in any other directory. A commit made there is named."""
    repo, wt = task
    b = repo.root / "B"
    for name in ("0.txt", "1.txt"):
        _commit(repo, wt, name)
    _start_a_bisect(repo, wt)
    mine = _commit(repo, wt, "mine.txt")
    shutil.rmtree(wt)
    (saved,) = _save_each(repo, _refused(repo.setup(BRANCH, b)))
    assert _local(repo)[saved] == mine
    _done(repo.setup(BRANCH, b))
    assert _worktrees(repo) == {str(repo.clone): SAMPLE_BASE, str(b / BRANCH): BRANCH}


def test_a_locked_registration_is_never_removed(task: tuple[Repo, Path]) -> None:
    """Its volume may only be unmounted: the unlock hint, whether its directory is gone or was made again."""
    repo, wt = task
    repo.git("worktree", "lock", "--reason", "on an external volume", str(wt))
    shutil.rmtree(wt)
    assert f"  git worktree unlock {wt}" in _refused(repo.setup(BRANCH)).stderr.splitlines()
    write_files(wt, {"__pycache__/a.pyc": "x"})
    assert f"  git worktree unlock {wt}" in _refused(repo.setup(BRANCH)).stderr.splitlines()
    assert (wt / "__pycache__" / "a.pyc").is_file()
    assert _listed(repo) == [str(wt)]


MANY = pytest.mark.many_files("its subject is a directory of thousands of files")


@pytest.mark.parametrize("case", ["files", "a-file", pytest.param("many", marks=MANY)])
def test_a_recreated_directory_holding_files_is_refused(task: tuple[Repo, Path], case: str) -> None:
    """The path recreated without its `.git` holds files, or is not a directory: exit 1 with the reason, nothing touched.
    A user dotfile (`.envrc`) is not clutter there. A directory with many entries is refused with its message, not killed
    by SIGPIPE."""
    repo, wt = task
    shutil.rmtree(wt)
    if case == "a-file":
        wt.write_text("keep me\n")
        expected = {"  (not a readable directory)"}
    elif case == "files":
        write_files(wt, {".claude/notes.md": "keep me\n", ".envrc": "keep me\n"})
        expected = {f"  {wt}/.claude", f"  {wt}/.envrc"}
    else:
        write_files(wt, {f"note-{i:04d}-{'x' * 40}.md": "keep me\n" for i in range(3000)})
        expected = {f"Move these files out of {wt}, remove the directory, and re-run the setup."}
    before = sorted(wt.rglob("*"))
    res = _refused(repo.setup(BRANCH))
    assert expected <= set(res.stderr.splitlines()), res.stderr
    assert wt.exists() and sorted(wt.rglob("*")) == before
    assert _listed(repo) == [str(wt)]


def test_a_failed_content_check_removes_nothing(task: tuple[Repo, Path]) -> None:
    """The content check before `rm -rf` fails closed: a `find` that fails (not a SIGPIPE) stops the
    setup with a message, and the recreated directory is left as it is."""
    repo, wt = task
    shutil.rmtree(wt)
    (wt / "__pycache__").mkdir(parents=True)
    write_step(repo.root / "shim", "find", "#!/bin/sh\nexit 1\n")
    repo.env = {**repo.env, "PATH": f"{repo.root / 'shim'}:{repo.env['PATH']}"}
    res = _refused(repo.setup(BRANCH))
    assert f"Error: could not list the content of {wt}." in res.stderr.splitlines(), res.stderr
    assert (wt / "__pycache__").is_dir()
    assert _listed(repo) == [str(wt)]


# --------------------------------------------------------------------------- #
# A worktree moved or copied by hand
# --------------------------------------------------------------------------- #


def _moved(repo: Repo, directory: Path) -> Path:
    """The task's worktree moved by hand into ``directory``; its new place."""
    directory.mkdir(parents=True)
    return (repo.worktrees / BRANCH).rename(directory / BRANCH)


def _assert_repaired(repo: Repo, directory: Path) -> None:
    """A worktree moved by hand into ``directory`` is relinked, not rebuilt: its ignored files survive."""
    write_files(repo.worktrees / BRANCH, {"config/local.yaml": "mine\n"})  # ignored: config/
    wt = _moved(repo, directory)
    res = _done(repo.setup(BRANCH, directory))
    assert "was moved here by hand" in res.stdout and _kept(res)
    assert (wt / "config" / "local.yaml").read_text() == "mine\n"
    assert _listed(repo) == [str(wt)]


def test_a_moved_worktree_is_repaired_not_rebuilt(task: tuple[Repo, Path]) -> None:
    repo, _wt = task
    _assert_repaired(repo, repo.root / "B")


@pytest.mark.parametrize("place", ["B", "B/sub"], ids=["beside", "deeper"])
def test_a_moved_worktree_with_relative_paths_is_repaired(relative: tuple[Repo, Path], place: str) -> None:
    """Git 2.48+ may write relative paths. Moved to another depth, its relative `gitdir:` no longer resolves, and its
    registration is found by name, as `git worktree repair` does."""
    repo, _wt = relative
    _assert_repaired(repo, repo.root / place)


def test_a_worktree_moved_in_a_rebase_keeps_it(task: tuple[Repo, Path]) -> None:
    """Git lists it on no branch: it is relinked all the same, and the setup stops on its detached ``HEAD``."""
    repo, wt = task
    _stop_a_rebase(repo, wt)
    (wt / "staged.txt").write_text("mine\n")
    repo.git("add", "staged.txt", cwd=wt)
    b = _moved(repo, repo.root / "B")
    res = _refused(repo.setup(BRANCH, b.parent))
    assert "detached-HEAD" in res.stderr
    assert (b / "staged.txt").is_file() and _state(repo, b).changes
    repo.git("commit", "-q", "-m", "staged", cwd=b)
    repo.git("rebase", "--continue", cwd=b)
    assert _listed(repo) == [str(b)]
    _done(repo.setup(BRANCH, b.parent))


@pytest.mark.parametrize("how", ["copied", "moved"])
def test_the_way_out_of_a_worktree_on_no_branch_copied_or_moved_works(task: tuple[Repo, Path], how: str) -> None:
    """Git lists none in the directory given: a command for a worktree fails there."""
    repo, wt = task
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    b = repo.root / "B" / BRANCH
    if how == "copied":
        shutil.copytree(wt, b, symlinks=True)
    else:
        _moved(repo, b.parent)
    res = _refused(repo.setup(BRANCH, b.parent))
    assert (b / "mine.txt").is_file()
    assert mine[:7] in res.stderr
    assert "another project" in res.stderr  # the command below would delete its work
    _run_printed(repo, res, "rm -rf")
    _done(repo.setup(BRANCH, b.parent))
    assert _listed(repo) == [str(b)]
    if how == "copied":
        assert _state(repo, wt) == (mine, "(detached)", "", [])


@pytest.mark.parametrize("state", ["pruned", "copied"])
def test_the_way_out_of_a_worktree_that_git_cannot_read_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    """Moved by hand, then forgotten by a ``git worktree prune``; or copied to another depth with relative paths: its work
    cannot be checked, and it may be another project's."""
    build = _build_relative if state == "copied" else _build_task
    repo = _copied("relative" if state == "copied" else "task", build, tmp_path, monkeypatch)
    b = repo.root / "B" / "sub" / BRANCH
    if state == "copied":
        shutil.copytree(repo.worktrees / BRANCH, b, symlinks=True)
        repo.git("checkout", "-q", "--detach", cwd=repo.worktrees / BRANCH)
    else:
        _moved(repo, b.parent)
        repo.git("worktree", "prune")
    res = _refused(repo.setup(BRANCH, b.parent))
    assert (b / ".git").is_file()
    assert "another project" in res.stderr
    _run_printed(repo, res, "rm -rf")
    _done(repo.setup(BRANCH, b.parent))
    assert _listed(repo) == [str(b)]


def test_a_worktree_on_no_branch_moved_with_relative_paths_is_moved_back(relative: tuple[Repo, Path]) -> None:
    """At another depth git cannot read it, and its place is known."""
    repo, wt = relative
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    b = _moved(repo, repo.root / "B" / "sub")
    _run_printed(repo, _refused(repo.setup(BRANCH, b.parent)), "mv ")
    assert _state(repo, wt) == (mine, "(detached)", "", [])


# --------------------------------------------------------------------------- #
# A worktree on no branch: how to leave what is in progress there
# --------------------------------------------------------------------------- #


def test_the_way_out_of_a_detached_head_keeps_its_commit(task: tuple[Repo, Path]) -> None:
    """A checkout of the branch would leave on no branch a commit made there: it is named first, with how to save it."""
    repo, wt = task
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    res = _refused(repo.setup(BRANCH))
    assert mine[:7] in res.stderr
    (saved,) = _save_each(repo, res)
    assert _local(repo)[saved] == mine
    _run_printed(repo, res, "git checkout")
    assert _kept(_done(repo.setup(BRANCH)))
    assert _state(repo, wt).branch == BRANCH


def test_the_way_out_of_a_bisect_keeps_its_commits(task: tuple[Repo, Path]) -> None:
    """The commit where it started, on no branch, and one made since: a checkout of the branch would leave the bisect
    unfinished."""
    repo, wt = task
    _commit(repo, wt, "0.txt")
    repo.git("checkout", "-q", "--detach", cwd=wt)
    started = _commit(repo, wt, "started.txt")
    _start_a_bisect(repo, wt)
    mine = _commit(repo, wt, "mine.txt")
    res = _refused(repo.setup(BRANCH))
    assert [_local(repo)[branch] for branch in _save_each(repo, res)] == [started, mine]
    _run_printed(repo, res, "bisect reset")
    assert _kept(_done(repo.setup(BRANCH)))
    assert not (_registration(repo) / "BISECT_LOG").exists()


def test_the_way_out_of_a_rebase_ends_it(task: tuple[Repo, Path]) -> None:
    """A checkout of the branch would leave the rebase unfinished, and its commits on no branch."""
    repo, wt = task
    _stop_a_rebase(repo, wt, "--signoff")
    assert _head(wt) != _local(repo)[BRANCH]
    res = _refused(repo.setup(BRANCH))
    assert "git checkout" not in res.stderr
    assert any(line.endswith("git rebase --abort") for line in res.stderr.splitlines())
    _run_printed(repo, res, "rebase --continue")
    assert _kept(_done(repo.setup(BRANCH)))
    assert not (_registration(repo) / "rebase-merge").exists()
    assert (wt / "mine.txt").is_file()


def test_the_way_out_of_another_operation_in_progress_ends_it(task: tuple[Repo, Path]) -> None:
    """In conflict on a detached ``HEAD``, git refuses a checkout, or leaves the operation open after it: the setup says
    to end it first, whichever it is."""
    repo, wt = task

    def write(text: str) -> str:
        (wt / "README.md").write_text(f"{text}\n")
        repo.git("commit", "-q", "-am", text, cwd=wt)
        return _head(wt)

    theirs = commit_on(repo.clone / ".git", "other", {"README.md": "theirs\n"}, start=BRANCH)
    repo.git("checkout", "-q", "--detach", BRANCH, cwd=wt)
    old, mine = write("old"), write("mine")
    patch = repo.root / "theirs.patch"
    patch.write_text(repo.git("format-patch", "-1", "--stdout", theirs, cwd=wt).stdout)
    repo.env = {**repo.env, "GIT_EDITOR": "true"}
    for operation, given, way in (
        ("cherry-pick", theirs, "--abort"),
        ("revert", old, "--abort"),
        ("am", str(patch), "--abort"),
        ("merge", "other", "--continue"),
    ):
        repo.git(operation, given, cwd=wt, check=False)
        res = _refused(repo.setup(BRANCH))
        assert mine[:7] in res.stderr, operation
        assert "git checkout" not in res.stderr, operation
        if way == "--continue":
            (wt / "README.md").write_text("both\n")
            repo.git("add", "README.md", cwd=wt)
        _run_printed(repo, res, f"git {operation} {way}")
        marks = ("CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-apply", "MERGE_HEAD", "sequencer")
        assert not [mark for mark in marks if (_registration(repo) / mark).exists()], operation
        assert (_head(wt) == mine) is (way == "--abort"), operation


# --------------------------------------------------------------------------- #
# A branch that origin has, alone or ahead of the local one
# --------------------------------------------------------------------------- #


def test_a_branch_on_origin_alone_is_taken_from_there(repo: Repo) -> None:
    """A task started on another computer: the first setup here is at its tip, and says it. A directory left there with
    nothing in it is no obstacle."""
    tip = _push_elsewhere(repo, "theirs.txt")
    wt = repo.worktrees / BRANCH
    wt.mkdir(parents=True)
    res = _done(repo.setup(BRANCH))
    assert _state(repo, wt) == (tip, BRANCH, UPSTREAM, [])
    (line,) = _from_origin(res.stdout)
    assert tip.startswith(line.split()[-1])
    assert _rebuilt(res) and not _kept(res)


@pytest.mark.parametrize("kept", [False, True], ids=["removed", "kept"])
def test_a_branch_behind_origin_is_moved_forward(task: tuple[Repo, Path], kept: bool) -> None:
    """Back on the first computer after the second has pushed, its worktree removed or still there. What the local branch
    holds that the base gained since is no work of the task: it is brought to origin's tip all the same."""
    repo, wt = task
    tip = _push_elsewhere(repo, "theirs.txt")
    repo.push_from_elsewhere({"base.txt": "base\n"})
    repo.git("fetch", "-q", "origin")
    repo.git("merge", "-q", "--ff-only", f"origin/{SAMPLE_BASE}", cwd=wt)
    if not kept:
        repo.git("worktree", "remove", str(wt))
    res = _done(repo.setup(BRANCH))
    assert _state(repo, wt) == (tip, BRANCH, UPSTREAM, [])
    (line,) = _from_origin(res.stdout)
    assert tip.startswith(line.split()[-1])
    assert _kept(res) is kept


def _said_of_both_sides(res: Result) -> str:
    """What the setup says of commits on both sides, which holds no git command: none is right for every project."""
    _before, found, said = res.stderr.partition("Error: origin/")
    assert found, res.stderr
    assert "git " not in said
    return said


def test_commits_on_both_sides_are_refused_at_every_run(task: tuple[Repo, Path]) -> None:
    """The worktree that the first refusal leaves makes the second run neither accept the branch nor reset it."""
    repo, wt = task
    mine = _commit(repo, wt, "mine.txt")
    _partial(repo, wt)
    repo.git("worktree", "remove", str(wt))
    theirs = _push_elsewhere(repo, "theirs.txt")
    for _run in range(2):
        said = _said_of_both_sides(_refused(repo.setup(BRANCH)))
        assert mine in said and theirs in said
        assert (_local(repo)[BRANCH], refs_of(repo.origin)[BRANCH]) == (mine, theirs)


@pytest.mark.parametrize("name", ["README.md", "theirs.txt"], ids=["tracked", "untracked"])
def test_uncommitted_work_stops_the_move_forward(task: tuple[Repo, Path], name: str) -> None:
    """A tracked file changed, which origin's commit does not touch, or an untracked one that it would overwrite."""
    repo, wt = task
    before = _head(wt)
    assert (wt / name).exists() is (name == "README.md")
    (wt / name).write_text("mine\n")
    _push_elsewhere(repo, "theirs.txt")
    assert name in _refused(repo.setup(BRANCH)).stderr
    assert (wt / name).read_text() == "mine\n"
    assert _head(wt) == before


def test_a_branch_deleted_on_origin_is_not_brought_back(repo: Repo) -> None:
    """The setup fetches without pruning: the clone still holds the ref of the deleted branch."""
    _push_elsewhere(repo, "old.txt")
    repo.git("fetch", "-q", "origin")
    repo.git("update-ref", "-d", f"refs/heads/{BRANCH}", cwd=repo.origin)
    assert BRANCH in refs_of(repo.clone / ".git", "refs/remotes/origin")
    res = _done(repo.setup(BRANCH))
    assert _head(repo.worktrees / BRANCH) == refs_of(repo.origin)[SAMPLE_BASE]
    assert _from_origin(res.stdout) == []


@pytest.mark.parametrize("own", [False, True], ids=["merged", "with-a-commit"])
def test_a_leftover_branch_restarts_from_the_base(repo: Repo, own: bool) -> None:
    """The branch of a finished task, which origin has no more: its commits are all in the base, and the task starts
    again from there. One commit that the base has not keeps it as it is."""
    repo.git("branch", BRANCH)
    tip = commit_on(repo.clone / ".git", BRANCH, {"more.txt": "more\n"}) if own else ""
    base = repo.push_from_elsewhere({"later.txt": "later\n"})
    res = _done(repo.setup(BRANCH))
    assert _head(repo.worktrees / BRANCH) == (tip or base)
    assert len(_from_origin(res.stdout)) == (0 if own else 1)


# --------------------------------------------------------------------------- #
# The harness as a submodule: filled, and at the commit of its branch
# --------------------------------------------------------------------------- #

SUBMODULE_COMMAND = "git submodule update --init SPHarness"


def test_a_submodule_is_filled_before_the_step(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """At the commit that the branch records, not the one of the main checkout, which is behind."""
    repo, harness = submodule
    _record_version(repo, harness, SAMPLE_BASE, "2")
    seen = repo.root / "seen"
    write_brick(repo.clone, "worktree.sh", f'cat "$2/SPHarness/version" >>"{seen}"')
    _done(repo.setup(BRANCH))
    wt = repo.worktrees / BRANCH
    assert (_version(wt), seen.read_text(encoding="utf-8"), _version(repo.clone)) == ("2\n", "2\n", "1\n")
    assert _state(repo, wt).changes == []
    assert _kept(_done(repo.setup(BRANCH)))


def test_a_rebuilt_worktree_moved_to_its_origin_branch_has_its_version(
    filled: tuple[Repo, HarnessOrigin, Path],
) -> None:
    """The local branch is behind origin's: it is moved forward before the worktree is filled."""
    repo, harness, wt = filled
    _record_version(repo, harness, BRANCH, "2")
    _partial(repo, wt)
    res = _done(repo.setup(BRANCH))
    assert len(_from_origin(res.stdout)) == 1
    assert _version(wt) == "2\n"
    assert _state(repo, wt).changes == []


def test_a_kept_worktree_moved_forward_has_the_version_of_its_branch(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """When that version cannot be downloaded, the worktree is as before: moved, the next setup would take it for up to
    date, with the old version."""
    repo, harness, wt = filled
    before = _head(wt)
    _record_version(repo, harness, BRANCH, "2")
    harness.gone()
    _refused(repo.setup(BRANCH))
    assert (_state(repo, wt), _version(wt)) == ((before, BRANCH, UPSTREAM, []), "1\n")
    harness.back()
    assert _kept(_done(repo.setup(BRANCH)))
    assert (_head(wt), _version(wt)) == (refs_of(repo.origin)[BRANCH], "2\n")
    assert _state(repo, wt).changes == []


def test_the_way_out_of_commits_on_both_sides_updates_the_harness(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """A merge moves the commit that the branch records, not the files: the next setup would keep the old ones. So the
    error names the harness, to be brought there too."""
    repo, harness, wt = filled
    _commit(repo, wt, "mine.txt")
    _record_version(repo, harness, BRANCH, "2")
    assert "SPHarness" in _said_of_both_sides(_refused(repo.setup(BRANCH)))
    repo.git("merge", "-q", "--no-edit", UPSTREAM, cwd=wt)
    repo.git("submodule", "update", "--recursive", cwd=wt)
    _done(repo.setup(BRANCH))
    assert (_version(wt), _state(repo, wt).changes) == ("2\n", [])
    assert (wt / "mine.txt").is_file()


def test_a_harness_left_behind_by_a_pull_is_not_to_be_committed(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """Git calls it changed: committed, it would put the old version on the branch. The error gives the command that
    brings it to the version of the branch."""
    repo, harness, wt = filled
    _record_version(repo, harness, BRANCH, "2")
    repo.git("pull", "-q", cwd=wt)
    assert [line.split()[-1] for line in _state(repo, wt).changes] == ["SPHarness"]
    tip = _push_elsewhere(repo, "theirs.txt")
    _run_printed(repo, _refused(repo.setup(BRANCH)))
    assert (_version(wt), _state(repo, wt).changes) == ("2\n", [])
    _done(repo.setup(BRANCH))
    assert (_head(wt), _version(wt)) == (tip, "2\n")


def test_a_hook_that_fails_after_the_move_puts_the_worktree_back(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """Git answers with the status of the hook, once the files are moved: the next setup does not take the worktree for up
    to date, with its harness at the old version."""
    repo, harness, wt = filled
    before = _head(wt)
    _record_version(repo, harness, BRANCH, "2")
    hook = _hook(repo, "post-checkout", "exit 1")
    assert "post-checkout" in _refused(repo.setup(BRANCH)).stderr
    assert (_state(repo, wt), _version(wt)) == ((before, BRANCH, UPSTREAM, []), "1\n")
    hook.unlink()
    _done(repo.setup(BRANCH))
    assert _version(wt) == "2\n"


def test_a_setup_killed_before_the_harness_follows_is_finished(killed: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The next setup does not take the worktree for up to date, and says what the killed one did not."""
    repo, _harness, wt = killed
    assert (_head(wt), _version(wt)) == (refs_of(repo.origin)[BRANCH], "1\n")
    res = _done(repo.setup(BRANCH))
    assert (_version(wt), _state(repo, wt).changes) == ("2\n", [])
    assert len(_from_origin(res.stdout)) == 1


def test_a_commit_made_in_the_harness_after_a_kill_stops_the_setup(killed: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The setup that finishes the move would check another commit out over it, without a word. Recorded in the project,
    it is the version of the branch."""
    repo, harness, wt = killed
    mine = harness.commit_inside(wt)
    moved = _head(wt)
    res = _refused(repo.setup(BRANCH))
    assert (_head(wt), _head(wt / "SPHarness")) == (moved, mine)
    assert mine in res.stderr and "SPHarness" in res.stderr
    _run_shell(repo, f"cd {wt} && git commit -q -am 'my version'")
    _done(repo.setup(BRANCH))
    assert _head(wt / "SPHarness") == mine


@pytest.mark.many_files("two submodules, one of which holds another, beside a clone of their origin")
def test_a_commit_made_in_a_nested_submodule_after_a_kill_stops_the_setup(libraries: tuple[Repo, Path]) -> None:
    """The update that finishes the move goes down to it. What the error gives leaves the commit for the recorded one."""
    repo, wt = libraries
    nested = wt / LIBRARY / "nested"
    recorded = _head(nested)
    _push_elsewhere(repo, "theirs.txt")
    _killed_setup(repo)
    mine = _commit(repo, nested, "mine.txt")
    res = _refused(repo.setup(BRANCH))
    assert mine in res.stderr and f"{LIBRARY}/nested" in res.stderr
    assert _head(nested) == mine
    _run_printed(repo, res, "git submodule update")
    _done(repo.setup(BRANCH))
    assert _head(nested) == recorded


@pytest.mark.many_files("two submodules, one of which holds another, beside a clone of their origin")
def test_a_fill_cut_during_a_killed_move_is_finished(replaced: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The harness was a directory: the submodule cloned in its place holds no file yet, at a commit that nobody made
    here."""
    repo, harness, wt = replaced
    inside = wt / "SPHarness"
    recorded = refs_of(harness.origin)[SAMPLE_BASE]
    commit_on(harness.origin, SAMPLE_BASE, {"version": "2\n"})
    _killed_setup(repo)
    shutil.rmtree(inside)
    # The clone is first at the tip of its origin, not at the recorded commit.
    repo.git("submodule", "update", "--init", "SPHarness", cwd=wt)
    repo.git("checkout", "-q", "--detach", "origin/HEAD", cwd=inside)
    for path in inside.iterdir():
        if path.name != ".git":
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    assert _head(inside) != recorded
    _done(repo.setup(BRANCH))
    assert _head(inside) == recorded
    assert (inside / "scripts").is_dir()


def test_the_way_out_of_a_new_address_works(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The version to reach is at the new address only: the command given, run as it is printed, then the setup."""
    repo, harness, wt = filled
    moved_to = repo.root / "new address.git"
    shutil.copytree(harness.origin, moved_to)
    commit = commit_on(moved_to, SAMPLE_BASE, {"version": "2\n"})
    modules, count = re.subn(r"(url = ).*", rf"\1file://{moved_to}", (wt / ".gitmodules").read_text(encoding="utf-8"))
    assert count == 1
    repo.push_from_elsewhere({".gitmodules": modules, "SPHarness": Recorded(commit)}, BRANCH)
    res = _refused(repo.setup(BRANCH))
    (command,) = {line for line in res.stderr.splitlines() if " remote set-url " in line}
    _run_shell(repo, command)
    _done(repo.setup(BRANCH))
    assert (_head(wt / "SPHarness"), _version(wt)) == (commit, "2\n")


def test_an_ignored_file_of_the_harness_stops_the_move(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The new version tracks a path that the old one ignores: git would replace the user's file without a word."""
    repo, harness, wt = filled
    before = _head(wt)
    ignored = "__pycache__/mine.txt"
    write_files(wt / "SPHarness", {ignored: "mine\n"})
    commit = commit_on(harness.origin, SAMPLE_BASE, {ignored: "theirs\n"})
    repo.push_from_elsewhere({"SPHarness": Recorded(commit)}, BRANCH)
    assert "mine.txt" in _refused(repo.setup(BRANCH)).stderr
    assert (wt / "SPHarness" / ignored).read_text() == "mine\n"
    assert _state(repo, wt) == (before, BRANCH, UPSTREAM, [])


def test_a_submodule_that_cannot_be_filled_leaves_no_worktree(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """Its origin cannot be reached: git's error and what to run, the worktree removed, the branch kept;
    the next setup succeeds."""
    repo, harness = submodule
    _record_version(repo, harness, SAMPLE_BASE, "2")
    harness.gone()
    res = _refused(repo.setup(BRANCH))
    assert "fatal: " in res.stderr  # git's own words
    last = res.stderr.splitlines()[-1]
    assert last.startswith("Error: SPHarness/ could not be filled"), res.stderr
    assert last.endswith("then run the setup again")
    for command in (SUBMODULE_COMMAND, "git submodule sync SPHarness"):  # the second for an address that changed
        assert command in last
    assert not (repo.worktrees / BRANCH).exists()
    assert _listed(repo) == [] and BRANCH in _local(repo)
    harness.back()
    _done(repo.setup(BRANCH))
    assert _version(repo.worktrees / BRANCH) == "2\n"


def test_a_worktree_left_empty_is_filled_where_it_is(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """A setup killed while it filled it leaves a worktree that looks set up. What else it holds stays, and a fill that
    fails removes nothing: this run did not make it."""
    repo, harness, wt = filled
    # The submodule stays registered in the main checkout's configuration, as a kill leaves it.
    shutil.rmtree(wt / "SPHarness")
    (wt / "SPHarness").mkdir()
    shutil.rmtree(_registration(repo) / "modules")
    (wt / "notes.txt").write_text("mine\n")
    harness.gone()
    res = _refused(repo.setup(BRANCH))
    assert res.stderr.splitlines()[-1].startswith("Error: SPHarness/ could not be filled")
    assert (wt / "notes.txt").is_file()
    harness.back()
    assert _kept(_done(repo.setup(BRANCH)))
    assert _version(wt) == "1\n"
    assert (wt / "notes.txt").is_file()


def test_a_fill_killed_after_its_git_file_is_finished(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The submodule is cloned and none of its files is written: git, whose ``HEAD`` is already at the recorded commit,
    finds nothing to do."""
    repo, _harness, wt = filled
    (_registration(repo) / "modules" / "SPHarness" / "index").unlink()
    shutil.rmtree(wt / "SPHarness" / "scripts")
    for name in ("version", ".gitignore"):
        (wt / "SPHarness" / name).unlink()
    assert [path.name for path in (wt / "SPHarness").iterdir()] == [".git"]
    repo.git("submodule", "update", "--init", "SPHarness", cwd=wt)
    assert not (wt / "SPHarness" / "version").exists()
    _done(repo.setup(BRANCH))
    assert _version(wt) == "1\n"


# --------------------------------------------------------------------------- #
# The project's other submodules
# --------------------------------------------------------------------------- #


@pytest.mark.many_files("two submodules, one of which holds another, beside a clone of their origin")
def test_another_submodule_of_the_project_follows_too(libraries: tuple[Repo, Path]) -> None:
    """One that is filled there is at the commit that the branch records, also after a ``git submodule deinit``
    elsewhere: the worktrees share the configuration, and git skips it without a word. So is the one that it nests. When
    that commit cannot be downloaded, the worktree is as before. One that is not filled stays so."""
    repo, wt = libraries
    nested = commit_on(repo.root / "nested.git", SAMPLE_BASE, {"version": "2\n"})
    commit = commit_on(repo.root / "lib.git", SAMPLE_BASE, {"version": "2\n", "nested": Recorded(nested)})
    repo.push_from_elsewhere({LIBRARY: Recorded(commit)}, BRANCH)
    before, origin, away = _head(wt), repo.root / "lib.git", repo.root / "away"
    origin.rename(away)
    # Without the fetch of the caller, which goes into the submodules of the main checkout: it fails on the nested one,
    # which is not filled there.
    _refused(repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE))
    assert _state(repo, wt) == (before, BRANCH, UPSTREAM, [])
    assert (wt / LIBRARY / "version").read_text() == "1\n"
    away.rename(origin)
    repo.git("submodule", "--quiet", "deinit", "-f", LIBRARY)
    _done(repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE))
    assert (wt / LIBRARY / "version").read_text() == "2\n"
    assert _head(wt / LIBRARY / "nested") == nested
    assert not list((wt / "unfilled").iterdir())
    assert _state(repo, wt).changes == []


@pytest.mark.many_files("two submodules, one of which holds another, beside a clone of their origin")
def test_a_harness_just_filled_goes_when_another_submodule_fails(replaced: tuple[Repo, HarnessOrigin, Path]) -> None:
    """Origin's commits make ``SPHarness/`` a submodule and move a library that cannot be reached: the directory is
    back, with nothing of the submodule."""
    repo, _harness, wt = replaced
    before = _head(wt)
    origin = repo.root / "lib.git"
    repo.push_from_elsewhere({LIBRARY: Recorded(commit_on(origin, SAMPLE_BASE, {"version": "2\n"}))}, BRANCH)
    origin.rename(repo.root / "away")
    # Without the fetch of the caller, which goes into the submodules that the main checkout has filled.
    _refused(repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE))
    assert _state(repo, wt) == (before, BRANCH, UPSTREAM, [])
    assert not (wt / "SPHarness" / ".git").exists()
    assert repo.git("status", "--porcelain", "--ignored", cwd=wt / "SPHarness").stdout == ""


def test_a_repository_committed_by_accident_does_not_stop_the_setup(task: tuple[Repo, Path]) -> None:
    """Git calls ``foo`` a submodule, which no ``.gitmodules`` names: no step touches it, whatever its commit is, in the
    move of the setup that is killed as in the one that finishes it."""
    repo, wt = task
    foo = wt / "foo"
    foo.mkdir()
    repo.git("init", "-q", cwd=foo)
    recorded = _commit(repo, foo, "a.txt")
    repo.push_from_elsewhere({"foo": Recorded(recorded)}, BRANCH)
    repo.git("pull", "-q", cwd=wt)
    mine = _commit(repo, foo, "b.txt")
    tip = _push_elsewhere(repo, "theirs.txt")
    _killed_setup(repo)
    _done(repo.setup(BRANCH))
    assert (_head(wt), _head(foo)) == (tip, mine)
    assert (foo / "a.txt").is_file()


# --------------------------------------------------------------------------- #
# What only a submodule of the worktree holds
# --------------------------------------------------------------------------- #


def test_a_rebuild_never_deletes_a_commit_of_the_harness(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The submodule's own repository goes with the worktree, a commit that the project records too. What the error says
    to run saves it, and the next setup finds it on its origin, once that can be read: by a fetch of every branch, since
    this copy follows one alone, as git makes it for ``shallow = true``."""
    repo, harness, wt = filled
    inside = wt / "SPHarness"
    one = f"+refs/heads/{SAMPLE_BASE}:refs/remotes/origin/{SAMPLE_BASE}"
    repo.git("config", "remote.origin.fetch", one, cwd=inside)
    mine = harness.commit_inside(wt)
    repo.git("commit", "-q", "-am", "my version", cwd=wt)
    _partial(repo, wt)
    res = _refused(repo.setup(BRANCH))
    assert "1 commit" in res.stderr and "SPHarness/" in res.stderr
    assert _head(inside) == mine
    _save(repo, res, mine)
    harness.gone()
    assert "could not be read" in _refused(repo.setup(BRANCH)).stderr
    assert _head(inside) == mine
    harness.back()
    _done(repo.setup(BRANCH))
    assert _head(inside) == mine


def test_a_deleted_worktree_names_all_that_it_keeps_at_once(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """A commit of the project on no branch, and what the harness's repository, which git still has, holds: a file
    staged, on a line of its own beside more commits than the error lists. Each command saves its part, and the next
    setup goes on."""
    repo, harness, wt = filled
    repo.git("checkout", "-q", "--detach", cwd=wt)
    project = _commit(repo, wt, "mine.txt")
    inside = wt / "SPHarness"
    for number in range(5):
        _commit(repo, inside, f"{number}.txt")
    (inside / "version").write_text("mine\n")
    repo.git("add", "version", cwd=inside)
    shutil.rmtree(wt)
    res = _refused(repo.setup(BRANCH))
    assert "6 commit" in res.stderr and "SPHarness/" in res.stderr
    assert str(wt) in _worktrees(repo)
    (saved,) = _save_each(repo, res)
    assert _local(repo)[saved] == project
    (staged,) = [line.split()[0] for line in res.stderr.splitlines() if " Staged" in line]
    _save(repo, res, staged)
    assert _shown(repo, "refs/heads/kept:version", cwd=harness.origin) == "mine\n"
    _done(repo.setup(BRANCH))
    assert _listed(repo) == [str(wt)]


def test_a_deleted_worktree_with_relative_paths_keeps_a_commit_of_the_harness(
    submodule: tuple[Repo, HarnessOrigin],
) -> None:
    """Its registration, and the submodule's repository in it, are found though its parents are gone too."""
    repo, harness = submodule
    repo.git("config", "worktree.useRelativePaths", "true")
    given, b = repo.root / "P" / "Q" / "A", repo.root / "B"
    _done(repo.setup(BRANCH, given))
    if "gitdir: /" in (given / BRANCH / ".git").read_text():
        pytest.skip("git older than 2.48 writes absolute paths")
    mine = harness.commit_inside(given / BRANCH)
    shutil.rmtree(repo.root / "P")
    res = _refused(repo.setup(BRANCH, b))
    assert "1 commit" in res.stderr and "SPHarness/" in res.stderr and mine[:7] in res.stderr
    _save(repo, res, mine)
    _done(repo.setup(BRANCH, b))
    assert _listed(repo) == [str(b / BRANCH)]
    assert refs_of(harness.origin)["kept"] == mine


def test_what_was_staged_in_an_emptied_harness_is_named(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """Its directory emptied by hand in a worktree that is there, where ``git status`` says nothing."""
    repo, harness, wt = filled
    inside = wt / "SPHarness"
    (inside / "version").write_text("mine\n")
    repo.git("add", "version", cwd=inside)
    shutil.rmtree(inside)
    inside.mkdir()
    _partial(repo, wt)
    res = _refused(repo.setup(BRANCH))
    (staged,) = [line.split()[0] for line in res.stderr.splitlines() if " Staged" in line]
    _save(repo, res, staged)
    assert _shown(repo, "refs/heads/kept:version", cwd=harness.origin) == "mine\n"
    _done(repo.setup(BRANCH))


def test_a_submodule_that_a_checkout_took_away_does_not_stop_a_rebuild(
    filled: tuple[Repo, HarnessOrigin, Path],
) -> None:
    """Git empties its index and leaves its ``HEAD``: nobody staged anything there."""
    repo, _harness, wt = filled
    repo.git("status", cwd=wt)  # the index of a copy does not know its files, which git would not remove
    commit_on(repo.clone / ".git", "without", {"SPHarness": None, ".gitmodules": None}, start=BRANCH)
    repo.git("checkout", "-q", "--recurse-submodules", "without", cwd=wt)
    assert not (wt / "SPHarness" / "version").exists()
    assert (_registration(repo) / "modules" / "SPHarness" / "index").exists()
    shutil.rmtree(wt)
    _done(repo.setup(BRANCH))
    assert _version(wt) == "1\n"


@pytest.mark.many_files("two submodules, one of which holds another, beside a clone of their origin")
def test_a_rebuild_never_deletes_what_was_made_in_another_submodule(libraries: tuple[Repo, Path]) -> None:
    """Its name holds a space and a slash. The commit that the project records there is no work, though no branch of its
    origin has it any more: the three that are counted are those of a stash, and one made on no branch."""
    repo, wt = libraries
    inside = wt / LIBRARY
    repo.git("update-ref", "-d", "refs/heads/side", cwd=repo.root / "lib.git")
    repo.git("fetch", "-q", "--prune", "origin", cwd=inside)
    _partial(repo, wt)
    _done(repo.setup(BRANCH))
    repo.git("submodule", "--quiet", "update", "--init", LIBRARY, cwd=wt)
    (inside / "version").write_text("mine\n")
    repo.git("stash", cwd=inside)
    stashed = refs_of(_registration(repo) / "modules" / LIBRARY, "refs")["stash"]
    mine = _commit(repo, inside, "mine.txt")
    _partial(repo, wt)
    res = _refused(repo.setup(BRANCH))
    assert "3 commit" in res.stderr and LIBRARY in res.stderr
    named = [line.split()[0] for line in res.stderr.splitlines() if line.startswith("  ")]
    assert {stashed[:7], mine[:7]} <= set(named), res.stderr
    assert _listed(repo) == [str(wt)] and inside.is_dir()


def test_a_repository_committed_by_accident_is_not_deleted_by_a_rebuild(task: tuple[Repo, Path]) -> None:
    """It has no origin: nobody else has its commits."""
    repo, wt = task
    (wt / "foo").mkdir()
    repo.git("init", "-q", cwd=wt / "foo")
    mine = _commit(repo, wt / "foo", "a.txt")
    repo.git("add", "foo", cwd=wt)
    repo.git("commit", "-q", "-m", "by accident", cwd=wt)
    _partial(repo, wt)
    assert "foo" in _refused(repo.setup(BRANCH)).stderr
    assert _head(wt / "foo") == mine


def test_a_harness_commit_of_an_older_base_does_not_stop_a_rebuild(filled: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The base recorded it when the task was cut, and no branch of the harness has it any more; the base records another
    since."""
    repo, harness, wt = filled
    old = commit_on(harness.origin, "side", {"version": "2\n"})
    repo.push_from_elsewhere({"SPHarness": Recorded(old)})
    repo.git("pull", "-q", "origin", SAMPLE_BASE, cwd=wt)
    repo.git("submodule", "--quiet", "update", cwd=wt)
    assert _head(wt / "SPHarness") == old
    harness.drop("side")
    repo.git("fetch", "-q", "--prune", "origin", cwd=wt / "SPHarness")
    _record_version(repo, harness, SAMPLE_BASE, "3")
    _partial(repo, wt)
    res = repo.setup(BRANCH)
    assert _rebuilt(res), res.stdout + res.stderr
    assert "on no branch" not in res.stderr, res.stderr


@pytest.mark.many_files("two submodules, one of which holds another, beside a clone of their origin")
def test_a_file_in_the_way_of_the_submodule_leaves_the_directory(replaced: tuple[Repo, HarnessOrigin, Path]) -> None:
    """The worktree goes back to the directory, whose files no command given may delete: the file named is to be moved
    out, and the next setup succeeds."""
    repo, _harness, wt = replaced
    before = _head(wt)
    write_files(wt / "SPHarness", {"notes.md": "mine\n"})
    res = _refused(repo.setup(BRANCH))
    assert _head(wt) == before
    assert "  notes.md" in res.stderr.splitlines() and "rm -rf" not in res.stderr
    (wt / "SPHarness" / "notes.md").rename(repo.root / "notes.md")
    _done(repo.setup(BRANCH))
    assert (wt / "SPHarness" / ".git").exists()


# --------------------------------------------------------------------------- #
# A plain directory that became the submodule, and what the script asks the Python modules
# --------------------------------------------------------------------------- #

CACHES = {"scripts/__pycache__/a.cpython-314.pyc": "x", "tests/agents/__pycache__/b.cpython-314.pyc": "x"}


def _python(repo: Repo, body: str) -> tuple[str, Path]:
    """A Python that logs what it is asked, then runs ``body``, where ``$real`` is the one of the tests; and its log."""
    log = repo.root / "asked"
    lines = ["#!/bin/sh", f'echo "$*" >>"{log}"', f'real="{harness_python()}"', body]
    python = write_step(repo.root, "python", "\n".join(lines) + "\n")
    return str(python), log


def _asked(log: Path) -> list[str]:
    """What the script asked: the module and its command, one per call, each isolated from the project."""
    calls = [line.split() for line in log.read_text(encoding="utf-8").splitlines()]
    log.unlink()
    assert all(call[:2] == ["-E", "-s"] for call in calls), calls
    return [f"{Path(call[2]).name} {call[3]}" for call in calls]


def test_a_worktree_that_merged_the_move_is_filled(merged: tuple[Repo, Path]) -> None:
    """Its caches look like a harness, and git fills no directory that holds something. On a new machine, the Python that
    runs ``setup_task.py`` may have no package: each question is asked once, and no call starts itself again."""
    repo, wt = merged
    write_harness_python(repo.clone, "#!/bin/sh\necho 'started again' >&2\nexit 9\n")
    python, log = _python(repo, 'exec "$real" -S "$@"')
    write_files(wt / "SPHarness", CACHES)
    assert _kept(_done(repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python)))
    assert _version(wt) == "1\n"
    assert not (wt / "SPHarness" / "tests").exists()
    assert _state(repo, wt).changes == []
    assert _asked(log) == ["harness_submodule.py recorded", "harness_submodule.py empty"]
    _done(repo.run(OTHER_BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python))
    assert (repo.worktrees / OTHER_BRANCH / ".sph" / "venv").is_symlink()
    assert _version(repo.worktrees / OTHER_BRANCH) == "1\n"
    assert _asked(log) == ["harness_submodule.py recorded", "harness_env.py --link"]


def test_the_setup_of_a_worktree_in_a_hostile_project(
    submodule: tuple[Repo, HarnessOrigin], hostile_project: Path
) -> None:
    """The modules that the script asks need no package: here the project has modules of its own with the names of
    Python's."""
    repo, _harness = submodule
    for name in ("argparse", "json"):
        (hostile_project / f"{name}.py").write_text("raise SystemExit('a module of the project was read')\n")
    (repo.clone / ".sph" / "venv").mkdir(parents=True, exist_ok=True)
    repo.env.update({name: os.environ[name] for name in ("PATH", "PYTHONPATH")})
    _done(repo.setup(OTHER_BRANCH))
    worktree = repo.worktrees / OTHER_BRANCH
    assert _version(worktree) == "1\n" and (worktree / ".sph" / "venv").is_symlink()


def test_other_files_there_stop_the_setup(merged: tuple[Repo, Path]) -> None:
    """Named, with nothing removed; what the message says works. Which file is another one is harness_submodule.py's to
    say, and tested there."""
    repo, wt = merged
    names = ["scripts/__pycache__/mine.md", "scripts/__pycache__/sub/a.pyc", "a.pyc", "b.md", "c.md"]
    write_files(wt / "SPHarness", {**CACHES, **dict.fromkeys(names, "mine\n")})
    before = sorted(wt.rglob("*"))
    res = _refused(repo.setup(BRANCH))
    said = res.stderr.splitlines()
    assert {f"  {name}" for name in names} <= set(said)
    assert "  and more" not in said and not any(line.endswith("cpython-314.pyc") for line in said)
    command = f"  rm -rf SPHarness && {SUBMODULE_COMMAND}"
    assert command in said and "move out what you want to keep" in res.stderr
    assert sorted(wt.rglob("*")) == before
    _run_shell(repo, f"cd {wt} && {command}")
    assert (_version(wt), _state(repo, wt).changes) == ("1\n", [])
    assert _kept(_done(repo.setup(BRANCH)))


@MANY
def test_the_setup_says_when_it_does_not_name_every_file(merged: tuple[Repo, Path]) -> None:
    """The command it gives deletes them all. Many files are no SIGPIPE."""
    repo, wt = merged
    write_files(wt / "SPHarness", {f"n{number}.md": "mine\n" for number in range(3000)})
    said = _refused(repo.setup(BRANCH)).stderr.splitlines()
    assert len([line for line in said if line.startswith("  n")]) == 5
    assert "  and more" in said


def test_a_directory_there_that_cannot_be_read_stops_the_setup(merged: tuple[Repo, Path]) -> None:
    """What it holds is not known: nothing is removed."""
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    repo, wt = merged
    write_files(wt / "SPHarness", CACHES)
    closed = wt / "SPHarness" / "tests"
    closed.chmod(0)
    try:
        res = _refused(repo.setup(BRANCH))
    finally:
        closed.chmod(0o755)
    assert str(closed) in res.stderr and "could not be removed" in res.stderr
    assert all((wt / "SPHarness" / name).is_file() for name in CACHES)


_AT = {
    "recorded": "harness_submodule.py recorded",
    "empty": "harness_submodule.py empty",
    "link": "harness_env.py --link",
}


@pytest.mark.parametrize(
    ("question", "answer"),
    [
        ("recorded", "echo no; exit 1"),
        ("recorded", "echo Traceback; exit 0"),
        ("empty", "echo emptied; exit 1"),
        ("empty", "exit 0"),
    ],
)
def test_a_question_without_an_answer_stops_the_setup(merged: tuple[Repo, Path], question: str, answer: str) -> None:
    """Never read as "no submodule", which would leave the worktree without its harness and say that it is ready: neither
    a good word of a program that fails, nor another word, nor none."""
    repo, wt = merged
    write_files(wt / "SPHarness", CACHES)
    python, _log = _python(repo, f'case "$*" in *" {question} "*) {answer} ;; esac\nexec "$real" "$@"')
    res = _refused(repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python))
    assert res.stderr.splitlines()[-1].startswith("Error: ") and _AT[question] in res.stderr
    assert all((wt / "SPHarness" / name).is_file() for name in CACHES)


@pytest.mark.parametrize("question", ["recorded", "link"])
def test_a_new_worktree_goes_with_a_question_without_an_answer(
    submodule: tuple[Repo, HarnessOrigin], question: str
) -> None:
    """As after a failed step of the project: the next setup builds it whole."""
    repo, _harness = submodule
    python, _log = _python(repo, f'case "$*" in *"{question} "*) exit 1 ;; esac\nexec "$real" "$@"')
    res = _refused(repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python))
    assert res.stderr.splitlines()[-1].startswith("Error: ") and _AT[question] in res.stderr
    assert not (repo.worktrees / BRANCH).exists() and _listed(repo) == []
    _done(repo.setup(BRANCH))
    assert _version(repo.worktrees / BRANCH) == "1\n"


@pytest.mark.parametrize("parent", ["kept", "renamed", "recreated"])
def test_a_moved_worktree_that_holds_the_submodule_stops_the_setup(
    filled: tuple[Repo, HarnessOrigin, Path], parent: str
) -> None:
    """Git cannot read it where it is, whether on its branch or on none: nothing is changed, and the command printed
    brings it back, also when the directory that held it was the one renamed. A directory made since at its old place is
    to be removed first."""
    repo, _harness, wt = filled
    if parent != "kept":
        repo.git("checkout", "-q", "--detach", cwd=wt)
    b = repo.root / "B" / BRANCH
    if parent == "renamed":
        wt.parent.rename(b.parent)
    else:
        _moved(repo, b.parent)
    if parent == "recreated":
        (wt / ".pytest_cache").mkdir(parents=True)
    before, gitfile = _head_of_registration(repo), (b / ".git").read_text(encoding="utf-8")
    res = _refused(repo.setup(BRANCH, b.parent))
    assert (b / ".git").read_text(encoding="utf-8") == gitfile
    assert ("exists again" in res.stderr) == (parent == "recreated")
    assert (f"  mv {b} {wt}" in res.stderr.splitlines()) == (parent != "renamed")
    if parent == "recreated":
        shutil.rmtree(wt)
    _run_printed(repo, res, "mv ")
    assert _state(repo, wt).changes == [] and _head_of_registration(repo) == before
    assert _worktrees(repo)[str(wt)] == (BRANCH if parent == "kept" else "")
    if parent == "kept":
        assert _kept(_done(repo.setup(BRANCH)))


def _head_of_registration(repo: Repo) -> str:
    """The commit of the task's worktree, asked in git's own directory of it: git cannot read a moved one."""
    return repo.git("--git-dir", str(_registration(repo)), "rev-parse", "HEAD").stdout
