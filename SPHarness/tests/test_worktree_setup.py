"""Real-git tests for ``SPHarness/scripts/worktree-setup.sh``.

The ``<prefix>_<N>`` task path: a branch cut from ``origin/<base>``, published
with an upstream; a re-run is a no-op. The script links and copies nothing
of the main checkout but the harness's environment: a project's own
worktree step, which it finds by itself, does.

The fixture is the sample project (``SPHarness/tests/_sample.py``: a bare ``origin``
on the base ``trunk`` plus its clone, with an isolated git config) holding a
copy of the script; the branches are the sample's names. The two worlds where the
harness is a submodule are built once per run, and copied for each test
(``built_state``). The script runs
under ``/bin/bash`` when it exists (macOS bash 3.2), else ``bash``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from SPHarness.tests._gitrepo import Repo, make_repo
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_PATHS,
    SAMPLE_SETTINGS,
    HarnessOrigin,
    built_state,
    copy_state,
    make_submodule,
    write_files,
)
from SPHarness.tests.conftest import write_brick, write_harness_python, write_step

BRANCH = SAMPLE_NAMES.branch(42)
OTHER_BRANCH = SAMPLE_NAMES.branch(43)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Repo]:
    yield make_repo(tmp_path, monkeypatch)


def assert_not_seeded(repo: Repo, wt: Path) -> None:
    """With no step, the worktree holds none of the main checkout's untracked items, though the main
    checkout holds them."""
    for item in ("venv", "config/secrets.yaml", ".mypy_cache", ".testmondata"):
        assert (repo.clone / item).exists()
        assert not (wt / item).exists()
        assert not (wt / item).is_symlink()
    assert not (wt / "config").exists()


def upstream(repo: Repo, cwd: Path) -> str:
    res = repo.git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", cwd=cwd, check=False)
    return res.stdout.strip() if res.returncode == 0 else ""


def origin_heads(repo: Repo) -> set[str]:
    out = repo.git("ls-remote", "--heads", str(repo.origin)).stdout
    return {line.split()[1].removeprefix("refs/heads/") for line in out.splitlines()}


def test_task_mode(repo: Repo) -> None:
    """A published branch in its worktree; nothing untracked of the main checkout there, a package beside the
    tracked ones included."""
    packages = Path(SAMPLE_PATHS["shipped"][0])
    (repo.clone / packages / "other").mkdir(parents=True)
    (repo.clone / packages / "other" / "__init__.py").write_text("")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    wt = repo.worktrees / BRANCH
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == BRANCH
    assert upstream(repo, wt) == f"origin/{BRANCH}"
    assert BRANCH in origin_heads(repo)
    assert_not_seeded(repo, wt)
    assert (wt / packages / "__init__.py").is_file()
    assert not (wt / packages / "other").exists()
    assert not (wt / packages / "other").is_symlink()

    again = repo.setup(BRANCH)
    assert again.returncode == 0
    assert "already set up" in again.stdout
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    # setup_task.py reads this line to keep the recorded sessions.
    assert setup_task._worktree_kept(again.stdout, BRANCH)


def test_a_partial_worktree_is_reported_rebuilt(repo: Repo) -> None:
    """setup_task.py reads the recovery line of a rebuilt tracked worktree."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("branch", "--unset-upstream", cwd=wt)
    again = repo.setup(BRANCH)
    assert again.returncode == 0, again.stdout + again.stderr
    assert setup_task._worktree_rebuilt(again.stdout, again.stderr)
    assert not setup_task._worktree_kept(again.stdout, BRANCH)


def test_a_locked_partial_worktree_is_not_reported_rebuilt(repo: Repo) -> None:
    """A locked worktree survives the failed `git worktree remove --force`, so it was not rebuilt."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("branch", "--unset-upstream", cwd=wt)
    repo.git("worktree", "lock", str(wt))
    again = repo.setup(BRANCH)
    assert again.returncode != 0, again.stdout + again.stderr
    assert setup_task._RECOVERY_LINES[0] in setup_task._lines(again.stdout)
    assert str(wt) in repo.git("worktree", "list", "--porcelain").stdout
    assert not setup_task._worktree_rebuilt(again.stdout, again.stderr)


@pytest.mark.on_machine
def test_a_stale_directory_is_reported_rebuilt(repo: Repo) -> None:
    """setup_task.py reads the recovery line of a directory that is not a worktree."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    (repo.worktrees / BRANCH).mkdir(parents=True)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert setup_task._worktree_rebuilt(res.stdout, res.stderr)
    assert not setup_task._worktree_kept(res.stdout, BRANCH)


@pytest.mark.parametrize(
    "args",
    [
        [BRANCH, "<dir>", SAMPLE_BASE],
        [BRANCH, "<dir>", SAMPLE_BASE, "<main>"],
        [BRANCH, "<dir>", SAMPLE_BASE, "<main>", sys.executable, "x"],
        [BRANCH, "relative/dir", SAMPLE_BASE, "<main>", sys.executable],
        [BRANCH, "<dir>", SAMPLE_BASE, "relative/dir", sys.executable],
        [BRANCH, "<dir>", SAMPLE_BASE, "<main>", "relative/dir"],
        ["", "<dir>", SAMPLE_BASE, "<main>", sys.executable],
        ["../x", "<dir>", SAMPLE_BASE, "<main>", sys.executable],
        ["a/b", "<dir>", SAMPLE_BASE, "<main>", sys.executable],
        ["..", "<dir>", SAMPLE_BASE, "<main>", sys.executable],
        ["-x", "<dir>", SAMPLE_BASE, "<main>", sys.executable],
        [BRANCH, "<dir>", "a..b", "<main>", sys.executable],
        [BRANCH, "<dir>", "@{-1}", "<main>", sys.executable],
        [BRANCH, "<dir>", "", "<main>", sys.executable],
    ],
)
def test_usage_errors(repo: Repo, args: list[str]) -> None:
    """The first argument is a plain directory name, the directory, the main checkout and the Python required absolute
    paths, the base a branch name; nothing is created on a usage error."""
    given = repo.root / "given"
    places = {"<dir>": str(given), "<main>": str(repo.clone)}
    res = repo.raw(*[places.get(arg, arg) for arg in args])
    assert res.returncode == 1, res.stdout + res.stderr
    if "relative/dir" not in args:  # a good directory: the count, the branch or the base is what is refused
        assert res.stderr.startswith("Usage: "), res.stderr
        assert "<base>" in res.stderr
    assert not repo.worktrees.exists()
    assert not given.exists()
    assert not (repo.clone / "relative").exists()
    assert repo.git("worktree", "list", "--porcelain").stdout.count("worktree ") == 1


def _hook(repo: Repo, name: str, body: str) -> Path:
    """The main checkout's git hook ``name``, which every worktree runs."""
    hook = repo.clone / ".git" / "hooks" / name
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    hook.chmod(0o755)
    return hook


def test_a_refused_push_is_said_on_stderr(repo: Repo) -> None:
    """The last step: git has already written on stderr, which is what setup_task.py shows."""
    _hook(repo, "pre-push", "exit 1")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"Error: 'git push -u origin {BRANCH}' failed." in res.stderr.splitlines()
    assert f"  cd {repo.worktrees / BRANCH} && git push -u origin {BRANCH}" in res.stderr.splitlines()


@pytest.mark.parametrize(
    "case",
    [
        "detached",
        "uncommitted",
        pytest.param("bad-git-file", marks=pytest.mark.on_machine),
        "unreadable",
        pytest.param("brick-switches", marks=pytest.mark.on_machine),
    ],
)
def test_every_error_is_on_stderr(repo: Repo, case: str) -> None:
    """The errors that no other test reaches. :meth:`Repo.run` checks that none is on stdout."""
    if case == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads any directory")
    wt = repo.worktrees / BRANCH
    if case == "unreadable":
        wt.mkdir(parents=True)
        wt.chmod(0)
    elif case == "brick-switches":
        write_brick(repo.clone, "worktree.sh", 'git -C "$2" checkout -q -b elsewhere')
    else:
        assert repo.setup(BRANCH).returncode == 0
    if case == "detached":
        repo.git("checkout", "-q", "--detach", cwd=wt)
    elif case == "uncommitted":
        repo.git("branch", "--unset-upstream", cwd=wt)
        (wt / "mine.txt").write_text("mine\n")
    elif case == "bad-git-file":
        (wt / ".git").write_text(f"gitdir: {repo.root / 'nowhere'}\n")
    try:
        res = repo.setup(BRANCH)
    finally:
        wt.chmod(0o755)
    # The script puts the worktree back on its branch by itself after a brick that left it.
    assert res.returncode == (0 if case == "brick-switches" else 1), res.stdout + res.stderr
    assert any(line.startswith("Error:") for line in res.stderr.splitlines()), res.stderr
    if case == "uncommitted":
        assert (wt / "mine.txt").read_text() == "mine\n"


def test_a_stash_made_elsewhere_does_not_stop_a_rebuild(repo: Repo) -> None:
    """The stashes are the repository's: removing a worktree removes none."""
    assert repo.setup(BRANCH).returncode == 0
    (repo.clone / "README.md").write_text("mine\n")
    repo.git("stash")
    stashes = repo.git("stash", "list").stdout
    repo.git("branch", "--unset-upstream", cwd=repo.worktrees / BRANCH)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert upstream(repo, repo.worktrees / BRANCH) == f"origin/{BRANCH}"
    assert stashes and repo.git("stash", "list").stdout == stashes


def test_worktree_in_a_given_directory(repo: Repo) -> None:
    """A directory outside the repository at another depth, and an ignored one inside it."""
    outside = repo.root / "a" / "b" / "c"
    res = repo.setup(BRANCH, outside)
    assert res.returncode == 0, res.stdout + res.stderr
    wt = outside / BRANCH
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == BRANCH
    assert upstream(repo, wt) == f"origin/{BRANCH}"
    assert_not_seeded(repo, wt)
    assert not repo.worktrees.exists()

    again = repo.setup(BRANCH, outside)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "already set up" in again.stdout

    (repo.clone / ".git" / "info").mkdir(exist_ok=True)
    (repo.clone / ".git" / "info" / "exclude").write_text("/.worktrees/\n")
    inside = repo.clone / ".worktrees"
    res = repo.setup(OTHER_BRANCH, inside)
    assert res.returncode == 0, res.stdout + res.stderr
    assert_not_seeded(repo, inside / OTHER_BRANCH)
    assert repo.git("status", "--porcelain").stdout == ""


# ---------------------------------------------------------------------------
# A worktree git still lists but whose directory was deleted
# ---------------------------------------------------------------------------


def _listed(repo: Repo, branch: str) -> list[str]:
    """The paths git lists, in porcelain form, for a worktree on ``branch``."""
    paths = []
    for block in repo.git("worktree", "list", "--porcelain").stdout.split("\n\n"):
        lines = block.splitlines()
        if f"branch refs/heads/{branch}" in lines:
            paths.append(lines[0].removeprefix("worktree "))
    return paths


def _commit(repo: Repo, wt: Path, name: str) -> str:
    (wt / name).write_text(f"{name}\n")
    repo.git("add", name, cwd=wt)
    repo.git("commit", "-q", "-m", name, cwd=wt)
    return repo.git("rev-parse", "HEAD", cwd=wt).stdout.strip()


def test_a_deleted_worktree_is_rebuilt(repo: Repo) -> None:
    """The directory removed by hand, no prune: a re-run rebuilds the worktree. The script reads no prefix: any
    task branch is one."""
    branch = "XY_42"
    assert repo.setup(branch).returncode == 0
    wt = repo.worktrees / branch
    shutil.rmtree(wt)
    res = repo.setup(branch)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "is listed by git but its directory is gone." in res.stdout
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == branch
    assert upstream(repo, wt) == f"origin/{branch}"
    assert_not_seeded(repo, wt)
    assert len(_listed(repo, branch)) == 1


def test_a_deleted_worktree_is_rebuilt_elsewhere(repo: Repo) -> None:
    """The whole old directory A deleted, the re-run given B: the worktree is in B, A is gone."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    shutil.rmtree(a)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    wt = b / BRANCH
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == BRANCH
    assert upstream(repo, wt) == f"origin/{BRANCH}"
    assert _listed(repo, BRANCH) == [str(wt)]
    assert str(a) not in repo.git("worktree", "list", "--porcelain").stdout
    assert not a.exists()


def _run_shell(repo: Repo, command: str) -> None:
    """Run ``command`` as the error prints it, as the user would."""
    done = subprocess.run(["sh", "-c", command], cwd=repo.clone, env=repo.env, capture_output=True, text=True)
    assert done.returncode == 0, f"{command}: {done.stdout}{done.stderr}"


def _run_printed(repo: Repo, res: subprocess.CompletedProcess[str], part: str = "  cd ") -> None:
    """Run the one command of the error, on a line of its own, that holds ``part``."""
    (command,) = [line for line in res.stderr.splitlines() if line.startswith("  ") and part in line]
    _run_shell(repo, command)


def _save_each(repo: Repo, res: subprocess.CompletedProcess[str]) -> list[str]:
    """Save on a new branch each thing that the error says to save, with its command; the branches, in their order."""
    commands = [line for line in res.stderr.splitlines() if "<new branch>" in line]
    branches = [f"kept-{number}" for number in range(len(commands))]
    for command, branch in zip(commands, branches, strict=True):
        _run_shell(repo, command.replace("<new branch>", branch))
    return branches


def _drop(repo: Repo, res: subprocess.CompletedProcess[str]) -> None:
    """Run the command that drops what the error names."""
    (last,) = [line for line in res.stderr.splitlines() if "To drop them" in line]
    _run_shell(repo, last.rpartition(": ")[2])


def _stop_a_rebase(repo: Repo, wt: Path, *options: str) -> None:
    """Leave ``wt`` in the middle of a rebase, on a detached ``HEAD`` whose commits its branch has."""
    _commit(repo, wt, "mine.txt")
    repo.git("rebase", *options, "--exec", "false", "HEAD~1", cwd=wt, check=False)
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == "HEAD"


@pytest.mark.parametrize("state", ["rebase", "other-branch"])
def test_a_deleted_worktree_left_off_its_branch_is_rebuilt(repo: Repo, state: str) -> None:
    """Git lists it on no branch, or on another one, and refuses a new worktree in its place all the same."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    if state == "rebase":
        _stop_a_rebase(repo, wt)
    else:
        repo.git("checkout", "-q", "-b", "other", cwd=wt)
        _commit(repo, wt, "mine.txt")
    shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(wt)]


def test_a_worktree_deleted_in_a_rebase_is_rebuilt_elsewhere(repo: Repo) -> None:
    """Git lists it on no branch, and refuses the task's branch in any other directory."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    _stop_a_rebase(repo, a / BRANCH)
    shutil.rmtree(a)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]
    assert str(a) not in repo.git("worktree", "list", "--porcelain").stdout


@pytest.mark.parametrize("left", ["nothing", "empty-directory"])
def test_the_command_that_drops_what_no_branch_has_works(repo: Repo, left: str) -> None:
    """Git refuses to remove a worktree whose directory is there without its ``.git``."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("checkout", "-q", "--detach", cwd=wt)
    _commit(repo, wt, "mine.txt")
    shutil.rmtree(wt)
    if left == "empty-directory":
        wt.mkdir()
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    _drop(repo, res)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize("made", ["commit", "rebase", "merge"])
def test_a_deleted_worktree_keeps_what_no_branch_has(repo: Repo, made: str) -> None:
    """Its registration alone holds it: a commit made on a detached ``HEAD``, or the changes that a rebase or a merge set
    apart. What the error says to run saves it."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    if made == "commit":
        repo.git("checkout", "-q", "--detach", cwd=wt)
        _commit(repo, wt, "mine.txt")
    elif made == "rebase":
        (wt / "README.md").write_text("mine\n")
        _stop_a_rebase(repo, wt, "--autostash")
    else:
        repo.git("checkout", "-q", "-b", "other", cwd=wt)
        _commit(repo, wt, "theirs.txt")
        repo.git("checkout", "-q", BRANCH, cwd=wt)
        (wt / "README.md").write_text("mine\n")
        repo.git("merge", "-q", "--autostash", "--no-ff", "--no-commit", "other", cwd=wt)
    shutil.rmtree(wt)
    before = repo.git("worktree", "list", "--porcelain").stdout
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert repo.git("worktree", "list", "--porcelain").stdout == before
    saved = _save_each(repo, res)
    assert len(saved) == (2 if made == "merge" else 1), res.stderr
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    kept = "mine.txt" if made == "commit" else "README.md"
    assert "mine" in repo.git("show", f"{saved[0]}:{kept}").stdout


def _stop_on_a_conflict(repo: Repo, wt: Path, *resolved: str) -> None:
    """Leave ``wt`` in a rebase stopped at its first commit, in conflict on two files, ``resolved`` staged."""
    names = ("README.md", "two.txt")

    def write(text: str) -> None:
        for name in names:
            (wt / name).write_text(text)
        repo.git("add", *names, cwd=wt)
        repo.git("commit", "-q", "-m", text.strip(), cwd=wt)

    write("before\n")
    repo.git("checkout", "-q", "-b", "onto", cwd=wt)
    write("theirs\n")
    repo.git("checkout", "-q", BRANCH, cwd=wt)
    write("mine\n")
    repo.git("rebase", "onto", cwd=wt, check=False)
    assert len(repo.git("diff", "--name-only", "--diff-filter=U", cwd=wt).stdout.split()) == 2
    for name in resolved:
        (wt / name).write_text("resolved\n")
        repo.git("add", name, cwd=wt)


@pytest.mark.parametrize("state", ["on-its-branch", "resolved", "half-resolved"])
def test_a_deleted_worktree_keeps_what_was_staged(repo: Repo, state: str) -> None:
    """Its index alone holds it. A path still in conflict counts as in ``HEAD``: the command saves the others."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    expected = {"README.md": "resolved\n", "two.txt": "theirs\n" if state == "half-resolved" else "resolved\n"}
    if state == "on-its-branch":
        (wt / "mine.txt").write_text("mine\n")
        repo.git("add", "mine.txt", cwd=wt)
        expected = {"mine.txt": "mine\n"}
    else:
        _stop_on_a_conflict(repo, wt, *(["README.md"] if state == "half-resolved" else ["README.md", "two.txt"]))
    shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert str(wt) in repo.git("worktree", "list", "--porcelain").stdout
    (saved,) = _save_each(repo, res)
    assert {name: repo.git("show", f"{saved}:{name}").stdout for name in expected} == expected
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(wt)]


def test_a_deleted_worktree_whose_index_cannot_be_read_stops_the_setup(repo: Repo) -> None:
    """Nobody knows what was staged there: its registration is not removed."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    index = Path(repo.git("rev-parse", "--absolute-git-dir", cwd=wt).stdout.strip()) / "index"
    index.write_bytes(b"no index")
    shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert str(index) in res.stderr
    assert _listed(repo, BRANCH) == [str(wt)]


def _set_up_with_relative_paths(repo: Repo, directory: Path) -> Path:
    """The task's worktree in ``directory``, whose registration holds a relative path."""
    repo.git("config", "worktree.useRelativePaths", "true")
    assert repo.setup(BRANCH, directory).returncode == 0
    wt = directory / BRANCH
    if "gitdir: /" in (wt / ".git").read_text():
        pytest.skip("git older than 2.48 writes absolute paths")
    return wt


@pytest.mark.parametrize("made", [pytest.param("merge", marks=pytest.mark.on_machine), "rebase"])
def test_a_worktree_with_relative_paths_deleted_with_its_parents_is_checked(repo: Repo, made: str) -> None:
    """Its registration is found whatever is gone above it: what it alone keeps is named, and a rebase is recognised."""
    b = repo.root / "B"
    wt = _set_up_with_relative_paths(repo, repo.root / "P" / "Q" / "A")
    if made == "rebase":
        _stop_a_rebase(repo, wt)
    else:
        repo.git("checkout", "-q", "-b", "other", cwd=wt)
        _commit(repo, wt, "theirs.txt")
        repo.git("checkout", "-q", BRANCH, cwd=wt)
        (wt / "README.md").write_text("mine\n")
        repo.git("merge", "-q", "--autostash", "--no-ff", "--no-commit", "other", cwd=wt)
    shutil.rmtree(repo.root / "P")
    res = repo.setup(BRANCH, b)
    if made == "merge":
        assert res.returncode == 1, res.stdout + res.stderr
        saved = _save_each(repo, res)
        assert "mine" in repo.git("show", f"{saved[0]}:README.md").stdout
        res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]
    assert str(repo.root / "P") not in repo.git("worktree", "list", "--porcelain").stdout


def test_a_worktree_whose_registration_is_not_found_stops_the_setup(repo: Repo) -> None:
    """Git lists it through a link that leads nowhere: nothing could be checked, so nothing is removed."""
    a, b, c = repo.root / "A", repo.root / "B", repo.root / "C"
    _set_up_with_relative_paths(repo, a)
    a.rename(c)
    a.symlink_to(c)
    shutil.rmtree(c)
    before = _listed(repo, BRANCH)
    assert before == [str(c / BRANCH)]
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == before
    _run_printed(repo, res, "worktree remove")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]


def _start_a_bisect(repo: Repo, wt: Path) -> None:
    """Leave ``wt`` in the middle of a bisect of its branch, on a detached ``HEAD``."""
    for number in range(5):
        _commit(repo, wt, f"{number}.txt")
    repo.git("bisect", "start", "HEAD", "HEAD~4", cwd=wt)
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == "HEAD"


@pytest.mark.parametrize("made", ["nothing", "commit"])
def test_a_worktree_deleted_in_a_bisect_is_rebuilt_elsewhere(repo: Repo, made: str) -> None:
    """Git lists it on no branch, and refuses the task's branch in any other directory. A commit made there is named."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    _start_a_bisect(repo, a / BRANCH)
    mine = _commit(repo, a / BRANCH, "mine.txt") if made == "commit" else ""
    shutil.rmtree(a)
    res = repo.setup(BRANCH, b)
    if made == "commit":
        assert res.returncode == 1, res.stdout + res.stderr
        (saved,) = _save_each(repo, res)
        assert repo.git("rev-parse", saved).stdout.strip() == mine
        res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]
    assert str(a) not in repo.git("worktree", "list", "--porcelain").stdout


def test_a_deleted_locked_worktree_is_refused(repo: Repo) -> None:
    """A locked registration is never removed: exit 1 with the unlock hint."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("worktree", "lock", "--reason", "on an external volume", str(wt))
    (listed,) = _listed(repo, BRANCH)
    shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"  git worktree unlock {listed}" in res.stderr.splitlines()
    assert _listed(repo, BRANCH) == [listed]


@pytest.mark.parametrize("case", ["stale-directory", "diverged"])
def test_a_deleted_worktree_keeps_local_commits(repo: Repo, case: str) -> None:
    """The local branch survives the deleted directory; its commits are never reset away."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    old = a / BRANCH
    base = repo.git("rev-parse", "HEAD", cwd=old).stdout.strip()
    if case == "diverged":
        tree = repo.git("rev-parse", f"{base}^{{tree}}").stdout.strip()
        other = repo.git("commit-tree", tree, "-p", base, "-m", "elsewhere").stdout.strip()
        repo.git("push", "-q", "origin", f"{other}:refs/heads/{BRANCH}")
    tip = _commit(repo, old, "local.txt")
    shutil.rmtree(old)
    target = a
    if case == "stale-directory":
        target = b
        (b / BRANCH).mkdir(parents=True)
    res = repo.setup(BRANCH, target)
    assert repo.git("rev-parse", f"refs/heads/{BRANCH}").stdout.strip() == tip
    if case == "diverged":
        assert res.returncode == 1, res.stdout + res.stderr
        assert "has commits not in local" in res.stderr
        return
    assert res.returncode == 0, res.stdout + res.stderr
    wt = target / BRANCH
    assert repo.git("rev-parse", "HEAD", cwd=wt).stdout.strip() == tip
    assert repo.git("ls-remote", "--heads", str(repo.origin), BRANCH).stdout.split()[0] == tip
    assert _from_origin(res.stdout) == []


def test_every_deleted_registration_of_the_branch_is_removed(repo: Repo) -> None:
    """Two registrations on the branch (a `git worktree add -f` by hand), both deleted: each one is
    removed, the worktree rebuilt."""
    a, c = repo.root / "A", repo.root / "C"
    assert repo.setup(BRANCH, a).returncode == 0
    shutil.rmtree(a / BRANCH)
    repo.git("worktree", "add", "-q", "-f", str(c / BRANCH), BRANCH)
    assert len(_listed(repo, BRANCH)) == 2
    shutil.rmtree(c / BRANCH)
    res = repo.setup(BRANCH, a)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(a / BRANCH)]
    assert "git worktree unlock" not in res.stderr


def test_a_recreated_directory_holding_only_clutter_is_rebuilt(repo: Repo) -> None:
    """The directory deleted, then recreated without its `.git` holding only tool clutter: the
    registration is removed, that directory with it, and the worktree rebuilt in the one now given."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    old, wt = a / BRANCH, b / BRANCH
    shutil.rmtree(old)
    (old / "__pycache__").mkdir(parents=True)
    (old / ".DS_Store").write_text("")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(wt)]
    assert repo.git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt).stdout.strip() == BRANCH
    assert not old.exists()


@pytest.mark.parametrize(
    "case", ["files", "a-file", "locked", "dotfile", pytest.param("many", marks=pytest.mark.on_machine)]
)
def test_a_recreated_directory_holding_files_is_refused(repo: Repo, case: str) -> None:
    """The path recreated without its `.git` holds files, is not a directory, or its registration is
    locked: exit 1 with the reason, nothing touched. A user dotfile (`.envrc`) is not clutter there.
    A directory with many entries is refused with its message, not killed by SIGPIPE."""
    assert repo.setup(BRANCH).returncode == 0
    old = repo.worktrees / BRANCH
    (listed,) = _listed(repo, BRANCH)
    if case == "locked":
        repo.git("worktree", "lock", str(old))
    shutil.rmtree(old)
    if case == "a-file":
        old.write_text("keep me\n")
        kept = old
    elif case == "dotfile":
        old.mkdir(parents=True)
        kept = old / ".envrc"
        kept.write_text("keep me\n")
    elif case == "many":
        old.mkdir(parents=True)
        for i in range(3000):
            (old / f"note-{i:04d}-{'x' * 40}.md").write_text("")
        kept = old / "keep.md"
        kept.write_text("keep me\n")
    else:
        (old / ".claude").mkdir(parents=True)
        kept = old / ".claude" / "notes.md"
        kept.write_text("keep me\n")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    expected = {
        "files": f"  {listed}/.claude",
        "a-file": "  (not a readable directory)",
        "locked": f"  git worktree unlock {listed}",
        "dotfile": f"  {listed}/.envrc",
        "many": f"Move these files out of {listed}, remove the directory, and re-run the setup.",
    }[case]
    assert expected in res.stderr.splitlines(), res.stderr
    assert kept.read_text() == "keep me\n"
    assert _listed(repo, BRANCH) == [listed]


def test_a_moved_worktree_is_repaired_not_rebuilt(repo: Repo) -> None:
    """A worktree moved by hand into the directory given is relinked with `git worktree repair`;
    its ignored files survive."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    (a / BRANCH / "config").mkdir()
    (a / BRANCH / "config" / "local.yaml").write_text("mine\n")  # ignored: config/
    b.mkdir()
    (a / BRANCH).rename(b / BRANCH)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout
    assert (b / BRANCH / "config" / "local.yaml").read_text() == "mine\n"
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]


def test_a_worktree_moved_in_a_rebase_keeps_it(repo: Repo) -> None:
    """Git lists it on no branch: it is relinked all the same, and the setup stops on its detached ``HEAD``."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    _stop_a_rebase(repo, a / BRANCH)
    (a / BRANCH / "staged.txt").write_text("mine\n")
    repo.git("add", "staged.txt", cwd=a / BRANCH)
    b.mkdir()
    (a / BRANCH).rename(b / BRANCH)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "detached-HEAD" in res.stderr
    assert repo.git("diff", "--cached", "--name-only", cwd=b / BRANCH).stdout.split() == ["staged.txt"]
    repo.git("commit", "-q", "-m", "staged", cwd=b / BRANCH)
    repo.git("rebase", "--continue", cwd=b / BRANCH)
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.on_machine
def test_a_worktree_moved_in_a_bisect_keeps_it(repo: Repo) -> None:
    """Git lists it on no branch: it is relinked all the same, and the setup says how to leave the bisect."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    _start_a_bisect(repo, a / BRANCH)
    b.mkdir()
    (a / BRANCH).rename(b / BRANCH)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "detached-HEAD" in res.stderr
    _run_printed(repo, res, "bisect reset")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]


@pytest.mark.parametrize("how", ["copied", "moved"])
def test_the_way_out_of_a_worktree_on_no_branch_copied_or_moved_works(repo: Repo, how: str) -> None:
    """Git lists none in the directory given: a command for a worktree fails there."""
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    repo.git("checkout", "-q", "--detach", cwd=a / BRANCH)
    mine = _commit(repo, a / BRANCH, "mine.txt")
    if how == "copied":
        shutil.copytree(a / BRANCH, b / BRANCH, symlinks=True)
    else:
        b.mkdir()
        (a / BRANCH).rename(b / BRANCH)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (b / BRANCH / "mine.txt").is_file()
    assert mine[:7] in res.stderr
    assert "another project" in res.stderr  # the command below would delete its work
    _run_printed(repo, res, "rm -rf")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]
    if how == "copied":
        assert _head(repo, a / BRANCH) == mine


@pytest.mark.parametrize("state", ["pruned", "copied"])
def test_the_way_out_of_a_worktree_that_git_cannot_read_works(repo: Repo, state: str) -> None:
    """Moved by hand, then forgotten by a ``git worktree prune``; or copied to another depth with relative paths: its work
    cannot be checked, and it may be another project's."""
    a, b = repo.root / "A", repo.root / "B" / "sub"
    if state == "copied":
        _set_up_with_relative_paths(repo, a)
        shutil.copytree(a / BRANCH, b / BRANCH, symlinks=True)
        repo.git("checkout", "-q", "--detach", cwd=a / BRANCH)
    else:
        assert repo.setup(BRANCH, a).returncode == 0
        b.mkdir(parents=True)
        (a / BRANCH).rename(b / BRANCH)
        repo.git("worktree", "prune")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (b / BRANCH / ".git").is_file()
    assert "another project" in res.stderr
    _run_printed(repo, res, "rm -rf")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]


@pytest.mark.on_machine
def test_a_worktree_on_no_branch_moved_with_relative_paths_is_moved_back(repo: Repo) -> None:
    """At another depth git cannot read it, and its place is known."""
    a, b = repo.root / "A", repo.root / "B" / "sub"
    wt = _set_up_with_relative_paths(repo, a)
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    b.mkdir(parents=True)
    wt.rename(b / BRANCH)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    _run_printed(repo, res, "mv ")
    assert _head(repo, wt) == mine


@pytest.mark.parametrize("state", ["bisect", "deleted-bisect", "deleted-rebase"])
def test_the_commit_where_a_bisect_or_a_rebase_started_is_named(repo: Repo, state: str) -> None:
    """Started from a commit made on no branch, it leaves ``HEAD`` elsewhere: git's directory of the worktree alone holds
    that commit, once."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    for number in range(4):
        _commit(repo, wt, f"{number}.txt")
    repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    if state == "deleted-rebase":
        repo.git("rebase", "--onto", "HEAD~3", "HEAD~1", "--exec", "false", cwd=wt, check=False)
        repo.git("reset", "-q", "--hard", BRANCH, cwd=wt)
    else:
        repo.git("bisect", "start", "HEAD", "HEAD~4", cwd=wt)
    assert _head(repo, wt) != mine
    if state != "bisect":
        shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    (saved,) = _save_each(repo, res)
    assert repo.git("rev-parse", saved).stdout.strip() == mine
    if state == "bisect":
        _run_printed(repo, res, "bisect reset")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize("state", ["bisect", "nothing"])
def test_the_way_out_of_a_detached_head_keeps_its_commit(repo: Repo, state: str) -> None:
    """A checkout of the branch would leave on no branch a commit made there: it is named first, with how to save it."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    if state == "bisect":
        _start_a_bisect(repo, wt)
    else:
        repo.git("checkout", "-q", "--detach", cwd=wt)
    mine = _commit(repo, wt, "mine.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert mine[:7] in res.stderr
    (saved,) = _save_each(repo, res)
    assert repo.git("rev-parse", saved).stdout.strip() == mine
    _run_printed(repo, res, "bisect reset" if state == "bisect" else "git checkout")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout
    assert not (Path(repo.git("rev-parse", "--absolute-git-dir", cwd=wt).stdout.strip()) / "BISECT_LOG").exists()


@pytest.mark.parametrize("way", ["--continue", "--abort"])
def test_the_way_out_of_a_rebase_ends_it(repo: Repo, way: str) -> None:
    """A checkout of the branch would leave the rebase unfinished, and its commits on no branch."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _stop_a_rebase(repo, wt, "--signoff")
    assert _head(repo, wt) != _local_tip(repo)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "git checkout" not in res.stderr
    _run_printed(repo, res, f"rebase {way}")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout
    assert not (Path(repo.git("rev-parse", "--absolute-git-dir", cwd=wt).stdout.strip()) / "rebase-merge").exists()
    assert (wt / "mine.txt").is_file()


@pytest.mark.parametrize(
    ("operation", "way"),
    [
        ("merge", "--continue"),
        ("merge", "--abort"),
        ("cherry-pick", "--abort"),
        ("revert", "--abort"),
        ("am", "--abort"),
    ],
)
def test_the_way_out_of_another_operation_in_progress_ends_it(repo: Repo, operation: str, way: str) -> None:
    """In conflict on a detached ``HEAD``, git refuses a checkout, or leaves the operation open after it: the setup says to
    end it first, and then how to go back to the branch."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH

    def write(text: str) -> str:
        (wt / "README.md").write_text(f"{text}\n")
        repo.git("commit", "-q", "-am", text, cwd=wt)
        return _head(repo, wt)

    repo.git("checkout", "-q", "-b", "other", cwd=wt)
    theirs = write("theirs")
    repo.git("checkout", "-q", "--detach", BRANCH, cwd=wt)
    old = write("old")
    mine = write("mine")
    if operation == "am":
        patch = repo.root / "theirs.patch"
        patch.write_text(repo.git("format-patch", "-1", "--stdout", theirs, cwd=wt).stdout)
        repo.git("am", str(patch), cwd=wt, check=False)
    else:
        repo.git(operation, {"merge": "other", "cherry-pick": theirs, "revert": old}[operation], cwd=wt, check=False)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert mine[:7] in res.stderr
    assert "git checkout" not in res.stderr
    if way == "--continue":
        (wt / "README.md").write_text("both\n")
        repo.git("add", "README.md", cwd=wt)
        repo.env = {**repo.env, "GIT_EDITOR": "true"}
    _run_printed(repo, res, f"git {operation} {way}")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    _save_each(repo, res)
    _run_printed(repo, res, "git checkout")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout


def test_an_unreadable_worktree_is_not_taken_for_a_deleted_one(repo: Repo) -> None:
    """A listed worktree that cannot be read stops the setup on its permissions; nothing is removed."""
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    (listed,) = _listed(repo, BRANCH)
    wt.chmod(0)
    try:
        res = repo.setup(BRANCH)
    finally:
        wt.chmod(0o755)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"Error: worktree {listed} is listed by git but cannot be read." in res.stderr.splitlines(), res.stderr
    assert "Move these files" not in res.stderr
    assert _listed(repo, BRANCH) == [listed]
    assert (wt / ".git").exists()


@pytest.mark.parametrize("deeper", [False, True])
def test_a_moved_worktree_with_relative_paths_is_repaired(repo: Repo, deeper: bool) -> None:
    """With `worktree.useRelativePaths` (git 2.48+) the `.git` file and the registration hold
    relative paths; the moved worktree is still recognised and repaired. Moved to another depth, its
    relative `gitdir:` no longer resolves, and its registration is found by name, as `git worktree repair` does."""
    repo.git("config", "worktree.useRelativePaths", "true")
    a, b = repo.root / "A", repo.root / ("B/sub" if deeper else "B")
    assert repo.setup(BRANCH, a).returncode == 0
    gitfile = (a / BRANCH / ".git").read_text()
    if "gitdir: /" in gitfile:
        pytest.skip("git older than 2.48 writes absolute paths")
    (a / BRANCH / "config").mkdir()
    (a / BRANCH / "config" / "local.yaml").write_text("mine\n")
    b.mkdir(parents=True)
    (a / BRANCH).rename(b / BRANCH)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "was moved here by hand" in res.stdout
    assert (b / BRANCH / "config" / "local.yaml").read_text() == "mine\n"
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]


def test_a_failed_content_check_removes_nothing(repo: Repo) -> None:
    """The content check before `rm -rf` fails closed: a `find` that fails (not a SIGPIPE) stops the
    setup with a message, and the recreated directory is left as it is."""
    assert repo.setup(BRANCH).returncode == 0
    old = repo.worktrees / BRANCH
    (listed,) = _listed(repo, BRANCH)
    shutil.rmtree(old)
    (old / "__pycache__").mkdir(parents=True)
    shim = repo.root / "shim"
    shim.mkdir()
    (shim / "find").write_text("#!/bin/sh\nexit 1\n")
    (shim / "find").chmod(0o755)
    repo.env = {**repo.env, "PATH": f"{shim}:{repo.env['PATH']}"}
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"Error: could not list the content of {listed}." in res.stderr.splitlines(), res.stderr
    assert (old / "__pycache__").is_dir()
    assert _listed(repo, BRANCH) == [listed]


# --------------------------------------------------------------------------- #
# A branch that origin has, alone or ahead of the local one
# --------------------------------------------------------------------------- #


def _push_elsewhere(repo: Repo, name: str) -> str:
    """Another computer adds the file ``name`` to the task's branch of origin; the commit."""
    return repo.push_from_elsewhere({name: f"{name}\n"}, BRANCH, message=name)


def _head(repo: Repo, wt: Path) -> str:
    return repo.git("rev-parse", "HEAD", cwd=wt).stdout.strip()


def _local_tip(repo: Repo) -> str:
    return repo.git("rev-parse", f"refs/heads/{BRANCH}").stdout.strip()


def _from_origin(output: str) -> list[str]:
    """The lines that setup_task.py shows to the user."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    return setup_task._from_origin(output)


def test_a_branch_on_origin_alone_is_taken_from_there(repo: Repo) -> None:
    """A task started on another computer: the first setup here is at its tip, and says it."""
    tip = _push_elsewhere(repo, "theirs.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    wt = repo.worktrees / BRANCH
    assert _head(repo, wt) == tip
    assert (wt / "theirs.txt").is_file()
    assert upstream(repo, wt) == f"origin/{BRANCH}"
    (line,) = _from_origin(res.stdout)
    assert tip.startswith(line.split()[-1])


@pytest.mark.parametrize("kept", [False, True], ids=["removed", "kept"])
def test_a_branch_behind_origin_is_moved_forward(repo: Repo, kept: bool) -> None:
    """Back on the first computer after the second has pushed, its worktree removed or still there."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    if not kept:
        repo.git("worktree", "remove", str(wt))
    tip = _push_elsewhere(repo, "theirs.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt) == tip
    assert (wt / "theirs.txt").is_file()
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    (line,) = _from_origin(res.stdout)
    assert tip.startswith(line.split()[-1])
    assert ("already set up" in res.stdout) is kept


@pytest.mark.parametrize(
    "tracking", [True, pytest.param(False, marks=pytest.mark.on_machine)], ids=["upstream", "no-upstream"]
)
def test_commits_on_both_sides_are_refused_at_every_run(repo: Repo, tracking: bool) -> None:
    """The worktree that the first refusal leaves makes the second run neither accept the branch nor reset it."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    mine = _commit(repo, wt, "mine.txt")
    if not tracking:
        repo.git("branch", "--unset-upstream", cwd=wt)
    repo.git("worktree", "remove", str(wt))
    _push_elsewhere(repo, "theirs.txt")
    runs = [repo.setup(BRANCH) for _run in range(2)]
    assert ([res.returncode for res in runs], _local_tip(repo)) == ([1, 1], mine)
    assert all("has commits not in local" in res.stderr for res in runs)


def test_a_rebuilt_worktree_keeps_the_commits_never_pushed(repo: Repo) -> None:
    """Its branch is ahead of origin's: kept, and pushed."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    mine = _commit(repo, wt, "mine.txt")
    repo.git("branch", "--unset-upstream", cwd=wt)  # a partial state: the next setup rebuilds it
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt) == mine
    assert repo.git("ls-remote", str(repo.origin), f"refs/heads/{BRANCH}").stdout.split()[0] == mine
    assert _from_origin(res.stdout) == []


@pytest.mark.on_machine
@pytest.mark.parametrize("name", ["README.md", "theirs.txt"], ids=["tracked", "untracked"])
def test_uncommitted_work_stops_the_move_forward(repo: Repo, name: str) -> None:
    """A tracked file changed, which origin's commit does not touch, or an untracked one that it would overwrite."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    before = _head(repo, wt)
    assert (wt / name).exists() is (name == "README.md")
    (wt / name).write_text("mine\n")
    _push_elsewhere(repo, "theirs.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert name in res.stderr
    assert "already set up" not in res.stdout
    assert (wt / name).read_text() == "mine\n"
    assert _head(repo, wt) == before


@pytest.mark.on_machine
def test_what_came_from_origin_is_said_when_the_setup_then_fails(repo: Repo) -> None:
    """The branch has moved: the next setup has nothing left to say. setup_task.py shows the errors of a failure."""
    _push_elsewhere(repo, "theirs.txt")
    write_brick(repo.clone, "worktree.sh", "exit 3")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert len(_from_origin(res.stderr)) == 1


@pytest.mark.parametrize("kept", [False, True], ids=["removed", "kept"])
def test_commits_of_the_base_are_no_work_of_the_task(repo: Repo, kept: bool) -> None:
    """The local branch holds what the base gained since, and nothing else that origin's lacks: it is brought to origin's
    tip, as one that is behind."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    tip = _push_elsewhere(repo, "theirs.txt")
    repo.push_from_elsewhere({"base.txt": "base\n"})
    repo.git("fetch", "-q", "origin")
    repo.git("merge", "-q", "--ff-only", f"origin/{SAMPLE_BASE}", cwd=wt)
    if not kept:
        repo.git("worktree", "remove", str(wt))
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (_head(repo, wt), upstream(repo, wt)) == (tip, f"origin/{BRANCH}")
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    assert len(_from_origin(res.stdout)) == 1


def test_a_branch_deleted_on_origin_is_not_brought_back(repo: Repo) -> None:
    """The setup fetches without pruning: the clone still holds the ref of the deleted branch."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _commit(repo, wt, "old.txt")
    repo.git("push", "-q", "origin", BRANCH, cwd=wt)
    repo.git("worktree", "remove", str(wt))
    repo.git("branch", "-q", "-D", BRANCH)
    repo.git("update-ref", "-d", f"refs/heads/{BRANCH}", cwd=repo.origin)
    assert repo.git("show-ref", "--verify", f"refs/remotes/origin/{BRANCH}").returncode == 0
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt) == repo.git("rev-parse", f"origin/{SAMPLE_BASE}").stdout.strip()
    assert _from_origin(res.stdout) == []


@pytest.mark.parametrize("own", [False, True], ids=["merged", "with-a-commit"])
def test_a_leftover_branch_restarts_from_the_base(repo: Repo, own: bool) -> None:
    """The branch of a finished task, which origin has no more: its commits are all in the base, and the task starts
    again from there. One commit that the base has not keeps it as it is."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    tip = _commit(repo, wt, "done.txt")
    repo.git("merge", "-q", "--ff-only", BRANCH)
    repo.git("push", "-q", "origin", SAMPLE_BASE)
    repo.git("push", "-q", "origin", "--delete", BRANCH)
    if own:
        tip = _commit(repo, wt, "more.txt")
    repo.git("worktree", "remove", str(wt))
    base = repo.push_from_elsewhere({"later.txt": "later\n"})
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt) == (tip if own else base)
    assert len(_from_origin(res.stdout)) == (0 if own else 1)


# --------------------------------------------------------------------------- #
# The task's base
# --------------------------------------------------------------------------- #


def test_a_new_branch_starts_from_the_base(repo: Repo) -> None:
    """A new branch is cut from ``origin/<base>``, which no local branch needs to hold."""
    (repo.clone / "INTEGRATION.md").write_text("on integration\n")
    repo.git("checkout", "-q", "-b", "integration")
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "integration")
    repo.git("push", "-q", "origin", "integration")
    repo.git("checkout", "-q", SAMPLE_BASE)
    repo.git("branch", "-q", "-D", "integration")
    res = repo.setup(BRANCH, base="integration")
    assert res.returncode == 0, res.stdout + res.stderr
    wt = repo.worktrees / BRANCH
    assert (wt / "INTEGRATION.md").exists()
    tip = repo.git("rev-parse", "origin/integration").stdout.strip()
    assert repo.git("merge-base", "HEAD", "origin/integration", cwd=wt).stdout.strip() == tip
    assert upstream(repo, wt) == f"origin/{BRANCH}"


# --------------------------------------------------------------------------- #
# The project's worktree brick
# --------------------------------------------------------------------------- #


def _recording_step(repo: Repo, status: int = 0, extra: str = "") -> tuple[Path, Path]:
    """The main checkout's brick ``worktree.sh``, neither tracked nor executable: it appends to its log its directory, its arguments and the task
    branches origin holds when it runs, runs ``extra``, prints a line on each stream, and exits ``status``."""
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


def test_the_step_runs_once_in_the_worktree_before_the_push(repo: Repo) -> None:
    """Once, with the main checkout and the worktree, in the worktree, before the push; its output on the
    script's stderr. Not again on a worktree already set up."""
    _, log = _recording_step(repo)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    wt = repo.worktrees / BRANCH
    main_dir = repo.git("worktree", "list", "--porcelain").stdout.splitlines()[0].removeprefix("worktree ")
    ((cwd, given_main, given_wt, heads),) = _runs(log)
    assert Path(cwd).resolve() == wt.resolve()
    assert given_main == main_dir
    assert given_wt == str(wt)
    assert heads == "1"  # the base alone: the task branch is pushed after the step
    assert BRANCH in origin_heads(repo)
    for line in ("the step says out", "the step says err"):
        assert line in res.stderr.splitlines()
        assert line not in res.stdout
    assert res.stdout.splitlines()[-1] == f"To start working: cd {wt}"

    again = repo.setup(BRANCH)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "already set up" in again.stdout
    assert len(_runs(log)) == 1


@pytest.mark.parametrize("case", ["tracked-branch", "unignored-file"])
def test_a_failing_step_fails_the_setup_and_the_next_one_runs_it_again(repo: Repo, case: str) -> None:
    """Exit 1, the error line on stderr, nothing pushed, the worktree removed and its branch kept; the
    next setup creates the worktree again and runs the step. On a branch that already tracks
    ``origin/<branch>``, which the early return would otherwise keep; after a step that wrote a file git
    does not ignore, which the cleanliness check would otherwise refuse."""
    wt = repo.worktrees / BRANCH
    _, log = _recording_step(repo)
    if case == "tracked-branch":
        assert repo.setup(BRANCH).returncode == 0
        shutil.rmtree(wt)
    extra = 'touch "$2/generated.txt"' if case == "unignored-file" else ""
    failing, _ = _recording_step(repo, status=3, extra=extra)
    tip = repo.git("rev-parse", BRANCH, check=False).stdout.strip()
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"Error: the project's worktree step failed (exit 3): {failing}" in res.stderr.splitlines()
    assert "the step says out" in res.stderr.splitlines()
    assert (BRANCH in origin_heads(repo)) is (case == "tracked-branch")
    assert not wt.exists()
    assert _listed(repo, BRANCH) == []
    if case == "tracked-branch":
        assert repo.git("rev-parse", BRANCH).stdout.strip() == tip

    runs = len(_runs(log))
    _recording_step(repo)
    again = repo.setup(BRANCH)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "already set up" not in again.stdout
    assert len(_runs(log)) == runs + 1
    assert not (wt / "generated.txt").exists()
    assert BRANCH in origin_heads(repo)
    assert upstream(repo, wt) == f"origin/{BRANCH}"


def test_a_worktree_the_failed_step_cannot_remove_is_said(repo: Repo) -> None:
    """When the worktree a failed step leaves cannot be removed (here a step that locks it), the script says so
    on stderr and still exits 1."""
    failing, _ = _recording_step(repo, status=3, extra='git -C "$2" worktree lock "$2"')
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    wt = repo.worktrees / BRANCH
    assert f"Warning: could not remove the worktree {wt}; remove it before the next setup:" in res.stderr
    assert f"Error: the project's worktree step failed (exit 3): {failing}" in res.stderr.splitlines()


def test_a_brick_that_is_no_file_fails_the_setup(repo: Repo) -> None:
    """A dangling link is no "nothing to do": the project meant to have one."""
    brick = repo.clone / "scripts" / "project" / "worktree.sh"
    brick.parent.mkdir(parents=True)
    brick.symlink_to(repo.root / "nowhere")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"step failed (exit 127): {brick}" in res.stderr


# --------------------------------------------------------------------------- #
# The harness's environment is linked, before the project's step
# --------------------------------------------------------------------------- #


def test_the_harness_environment_is_linked_before_the_step(repo: Repo) -> None:
    """The worktree's ``.sph/venv`` is a link to the main checkout's, made before the step runs; said on
    stderr."""
    venv = repo.clone / ".sph" / "venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "python").write_text("#!/bin/sh\nexit 0\n")
    _, log = _recording_step(repo, extra='test -L "$2/.sph/venv" || exit 9')
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    link = repo.worktrees / BRANCH / ".sph" / "venv"
    assert link.is_symlink() and link.resolve() == venv.resolve()
    assert len(_runs(log)) == 1
    assert f"linked: {link} -> {venv}" in res.stderr.splitlines()
    assert repo.git("status", "--porcelain", cwd=repo.worktrees / BRANCH).stdout == ""


# --------------------------------------------------------------------------- #
# The harness as a submodule
# --------------------------------------------------------------------------- #

SUBMODULE_COMMAND = "git submodule update --init SPHarness"


def _build_submodule(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The repository of :func:`make_repo`, its ``SPHarness/`` made a submodule that holds a file ``version``."""
    repo = make_repo(work, monkeypatch)
    (repo.clone / "SPHarness" / "version").write_text("1\n", encoding="utf-8")
    make_submodule(repo.root, repo.main)


def _build_merged(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A task's worktree that held ``SPHarness/`` as a directory, and merged the base that made it a submodule."""
    repo = make_repo(work, monkeypatch)
    (repo.clone / "SPHarness" / "version").write_text("1\n", encoding="utf-8")
    repo.git("add", "SPHarness")
    repo.git("commit", "-q", "-m", "a version")
    repo.git("push", "-q")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    make_submodule(repo.root, repo.main)
    repo.git("merge", "-q", SAMPLE_BASE, cwd=repo.worktrees / BRANCH)


def _copied(state: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, HarnessOrigin]:
    """The test's own copy of a shared state: the project, and the harness's repository beside it."""
    repo: Repo = Repo.at(tmp_path.resolve(), copy_state(state, tmp_path, monkeypatch), SAMPLE_SETTINGS)
    return repo, HarnessOrigin.at(repo.root)


@pytest.fixture
def submodule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, HarnessOrigin]:
    """The project with the harness as a submodule, and the harness's repository."""
    state = built_state("worktree-setup-submodule", lambda work: _build_submodule(work, monkeypatch))
    return _copied(state, tmp_path, monkeypatch)


@pytest.fixture
def merged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Repo, Path]:
    """The project, and its task's worktree that merged the move to the submodule, ``SPHarness/`` empty there."""
    state = built_state("worktree-setup-merged", lambda work: _build_merged(work, monkeypatch))
    repo, _harness = _copied(state, tmp_path, monkeypatch)
    return repo, repo.worktrees / BRANCH


def _version(tree: Path) -> str:
    return (tree / "SPHarness" / "version").read_text(encoding="utf-8")


def _record_version(harness: HarnessOrigin, branch: str, version: str) -> None:
    """``branch`` of origin records a new version of the harness, pushed from another checkout."""
    harness.recorded_elsewhere(harness.version({"version": f"{version}\n"}), branch=branch)


def _seen_by_the_brick(repo: Repo) -> Path:
    """The brick logs the version of the harness that its worktree holds when it runs."""
    log = repo.root / "seen"
    write_brick(repo.clone, "worktree.sh", f'cat "$2/SPHarness/version" >>"{log}"')
    return log


def test_a_submodule_is_filled_before_the_step(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """At the commit that the branch records, not the one of the main checkout, which is behind."""
    repo, harness = submodule
    _record_version(harness, SAMPLE_BASE, "2")
    seen = _seen_by_the_brick(repo)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    wt = repo.worktrees / BRANCH
    assert (_version(wt), seen.read_text(encoding="utf-8"), _version(repo.clone)) == ("2\n", "2\n", "1\n")
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    assert "already set up" in repo.setup(BRANCH).stdout


def test_a_rebuilt_worktree_moved_to_its_origin_branch_has_its_version(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The local branch is behind origin's: it is moved forward before the worktree is filled."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _record_version(harness, BRANCH, "2")
    repo.git("branch", "--unset-upstream", cwd=wt)  # a partial state: the next setup rebuilds it
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert len(_from_origin(res.stdout)) == 1
    assert _version(wt) == "2\n"
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""


@pytest.mark.on_machine
def test_a_kept_worktree_moved_forward_has_the_version_of_its_branch(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """When that version cannot be downloaded, the worktree is as before: moved, the next setup would take it for up to
    date, with the old version."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    before = _head(repo, wt)
    _record_version(harness, BRANCH, "2")
    harness.gone()
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (_head(repo, wt), _version(wt)) == (before, "1\n")
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    harness.back()
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (_head(repo, wt) != before, _version(wt)) == (True, "2\n")
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""


def test_the_way_out_of_commits_on_both_sides_updates_the_harness(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """A rebase moves the commit that the branch records, not the files: the next setup would keep the old ones."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _commit(repo, wt, "mine.txt")
    _record_version(harness, BRANCH, "2")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    _run_printed(repo, res)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "2\n"
    assert (wt / "mine.txt").is_file()


def test_a_harness_left_behind_by_a_pull_is_not_to_be_committed(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """Git calls it changed: committed, it would put the old version on the branch. The error gives the command that
    brings it to the version of the branch."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _record_version(harness, BRANCH, "2")
    repo.git("pull", "-q", cwd=wt)
    assert repo.git("status", "--porcelain", cwd=wt).stdout == " M SPHarness\n"
    tip = _push_elsewhere(repo, "theirs.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    _run_printed(repo, res)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (_head(repo, wt), _version(wt)) == (tip, "2\n")


def _killed_setup(repo: Repo) -> None:
    """A setup killed once the files of the kept worktree are moved, before its submodules follow."""
    # git runs the hook once the files are moved; the script is the parent of that git
    hook = _hook(repo, "post-checkout", 'kill -9 "$(ps -o ppid= -p "$PPID" | tr -d " ")"')
    assert repo.setup(BRANCH).returncode == -9
    hook.unlink()


@pytest.mark.on_machine
def test_a_setup_killed_before_the_harness_follows_is_finished(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The worktree is at origin's tip, its harness at the old version: the next setup does not take it for up to
    date."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _record_version(harness, BRANCH, "2")
    _killed_setup(repo)
    assert _version(wt) == "1\n"
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "2\n"
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    assert len(_from_origin(res.stdout)) == 1  # the killed setup said nothing


def test_a_hook_that_fails_after_the_move_puts_the_worktree_back(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """Git answers with the status of the hook, once the files are moved: the next setup does not take the worktree for up
    to date, with its harness at the old version."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    before = _head(repo, wt)
    _record_version(harness, BRANCH, "2")
    hook = _hook(repo, "post-checkout", "exit 1")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _head(repo, wt) == before
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    assert "post-checkout" in res.stderr
    hook.unlink()
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "2\n"


def test_a_commit_made_in_the_harness_after_a_kill_stops_the_setup(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The setup that finishes the move would check another commit out over it, without a word. Recorded in the project,
    it is the version of the branch."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _record_version(harness, BRANCH, "2")
    _killed_setup(repo)
    mine = harness.commit_inside(wt)
    moved = _head(repo, wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (_head(repo, wt), _head(repo, wt / "SPHarness")) == (moved, mine)
    assert mine in res.stderr and "SPHarness" in res.stderr
    repo.git("commit", "-q", "-am", "my version", cwd=wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt / "SPHarness") == mine


def test_a_commit_made_in_a_nested_submodule_after_a_kill_stops_the_setup(repo: Repo) -> None:
    """The update that finishes the move goes down to it. What the error gives leaves the commit for the recorded one."""
    inner, _ = _add_library(repo, "inner"), _add_library(repo, "lib")
    source = repo.root / "lib-source"
    repo.git("submodule", "--quiet", "add", f"file://{inner}", "nested", cwd=source)
    repo.git("commit", "-q", "-m", "nested", cwd=source)
    repo.git("push", "-q", "origin", "HEAD", cwd=source)
    repo.git("pull", "-q", cwd=repo.clone / "lib")
    repo.git("commit", "-q", "-am", "a library that has one")
    repo.git("push", "-q")
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("submodule", "--quiet", "update", "--init", "--recursive", "lib", cwd=wt)
    _push_elsewhere(repo, "theirs.txt")
    _killed_setup(repo)
    recorded = _head(repo, wt / "lib" / "nested")
    mine = _commit(repo, wt / "lib" / "nested", "mine.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert mine in res.stderr and "lib/nested" in res.stderr
    assert _head(repo, wt / "lib" / "nested") == mine
    [command] = [line for line in res.stderr.splitlines() if "git submodule update" in line]
    subprocess.run(["sh", "-c", command], env=repo.env, check=True, capture_output=True)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt / "lib" / "nested") == recorded


def test_a_fill_cut_during_a_killed_move_is_finished(replaced: tuple[Repo, HarnessOrigin]) -> None:
    """The harness was a directory: the submodule cloned in its place holds no file yet, at a commit that nobody made
    here."""
    repo, harness = replaced
    wt = repo.worktrees / BRANCH
    recorded = harness.git("rev-parse", "HEAD")
    harness.version({"version": "2\n"})  # the clone is first at the tip of its origin, not at the recorded commit
    _killed_setup(repo)
    shutil.rmtree(wt / "SPHarness")
    repo.git("submodule", "update", "--init", "SPHarness", cwd=wt)
    repo.git("checkout", "-q", "--detach", "origin/HEAD", cwd=wt / "SPHarness")
    for path in (wt / "SPHarness").iterdir():
        if path.name != ".git":
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    assert _head(repo, wt / "SPHarness") != recorded
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt / "SPHarness") == recorded
    assert (wt / "SPHarness" / "scripts").is_dir()


def test_the_way_out_of_a_new_address_works(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The version to reach is at the new address only: the command given, run as it is printed, then the setup."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    moved_to = repo.root / "new address.git"
    shutil.copytree(harness.origin, moved_to)
    harness.git("remote", "set-url", "origin", str(moved_to))
    commit = harness.version({"version": "2\n"})
    harness.recorded_elsewhere(commit, branch=BRANCH)
    other = repo.root / "elsewhere"
    repo.git("config", "-f", ".gitmodules", "submodule.SPHarness.url", f"file://{moved_to}", cwd=other)
    repo.git("commit", "-q", "-m", "a new address", ".gitmodules", cwd=other)
    repo.git("push", "-q", "origin", BRANCH, cwd=other)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    commands = {line for line in res.stderr.splitlines() if " remote set-url " in line}
    assert len(commands) == 1, res.stderr
    subprocess.run(["sh", "-c", commands.pop()], env=repo.env, check=True, capture_output=True)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (_head(repo, wt / "SPHarness"), _version(wt)) == (commit, "2\n")


@pytest.mark.parametrize("state", ["as-recorded", "one-commit-more", "killed"])
def test_a_repository_committed_by_accident_does_not_stop_the_setup(repo: Repo, state: str) -> None:
    """Git calls ``foo`` a submodule, which no ``.gitmodules`` names: no step touches it, whatever its commit is."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    foo = wt / "foo"
    foo.mkdir()
    repo.git("init", "-q", cwd=foo)
    _commit(repo, foo, "a.txt")
    repo.git("add", "foo", cwd=wt)
    repo.git("commit", "-q", "-m", "by accident", cwd=wt)
    repo.git("push", "-q", cwd=wt)
    mine = _commit(repo, foo, "b.txt") if state == "one-commit-more" else _head(repo, foo)
    tip = _push_elsewhere(repo, "theirs.txt")
    if state == "killed":
        _killed_setup(repo)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (_head(repo, wt), _head(repo, foo)) == (tip, mine)
    assert (foo / "a.txt").is_file()


@pytest.mark.parametrize("made", ["commit", "recorded", "stash"])
def test_a_rebuild_never_deletes_what_was_made_in_the_harness(submodule: tuple[Repo, HarnessOrigin], made: str) -> None:
    """The submodule's own repository goes with the worktree. Once pushed to a branch of the harness's origin, nothing
    is lost."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    inside = wt / "SPHarness"
    repo.git("branch", "--unset-upstream", cwd=wt)
    if made == "stash":
        (inside / "version").write_text("mine\n")
        repo.git("stash", cwd=inside)
        mine = repo.git("rev-parse", "stash@{0}", cwd=inside).stdout.strip()
    else:
        mine = harness.commit_inside(wt)
    if made == "recorded":
        repo.git("commit", "-q", "-am", "my version", cwd=wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert repo.git("cat-file", "-t", mine, cwd=inside).stdout.strip() == "commit"
    count = 2 if made == "stash" else 1  # git keeps the index of a stash in a commit of its own
    assert f"{count} commit" in res.stderr and "SPHarness/" in res.stderr
    if made == "recorded":
        harness.git("fetch", "-q", str(inside), "HEAD:refs/heads/mine")
        harness.git("push", "-q", "origin", "mine")
        harness.gone()
        res = repo.setup(BRANCH)
        assert res.returncode == 1, res.stdout + res.stderr
        assert "could not be read" in res.stderr
        assert _head(repo, inside) == mine
        harness.back()
        res = repo.setup(BRANCH)
        assert res.returncode == 0, res.stdout + res.stderr
        assert _head(repo, inside) == mine


def _save(repo: Repo, res: subprocess.CompletedProcess[str], commit: str) -> None:
    """Push ``commit`` as the error says to, with its command as it is printed."""
    (command,) = [line for line in res.stderr.splitlines() if " push origin " in line]
    command = command.replace("<commit>", commit).replace("<new branch>", "kept")
    subprocess.run(["sh", "-c", command], env=repo.env, check=True, capture_output=True)


@pytest.mark.parametrize("left", ["nothing", pytest.param("empty-directory", marks=pytest.mark.on_machine)])
def test_a_deleted_worktree_keeps_what_was_made_in_the_harness(
    submodule: tuple[Repo, HarnessOrigin], left: str
) -> None:
    """The directory deleted by hand, git still holds the submodule's repository, until the registration goes. What the
    error says to run saves the commit."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    mine = harness.commit_inside(wt)
    shutil.rmtree(wt)
    if left == "empty-directory":
        wt.mkdir()
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "1 commit" in res.stderr and "SPHarness" in res.stderr and mine[:7] in res.stderr
    assert len(_listed(repo, BRANCH)) == 1
    _save(repo, res, mine)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert repo.git("rev-parse", "refs/heads/kept", cwd=harness.origin).stdout.strip() == mine


@pytest.mark.parametrize("made", ["staged", "commit"])
def test_a_deleted_worktree_keeps_what_only_the_harness_holds(submodule: tuple[Repo, HarnessOrigin], made: str) -> None:
    """A file staged in the submodule, which its index alone holds; or a commit, in a worktree with relative paths whose
    parents are gone too."""
    repo, harness = submodule
    b = repo.root / "B"
    if made == "staged":
        assert repo.setup(BRANCH, repo.root / "P").returncode == 0
        inside = repo.root / "P" / BRANCH / "SPHarness"
        (inside / "version").write_text("mine\n")
        repo.git("add", "version", cwd=inside)
    else:
        harness.commit_inside(_set_up_with_relative_paths(repo, repo.root / "P" / "Q" / "A"))
    shutil.rmtree(repo.root / "P")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    lines = res.stderr.splitlines()
    (title,) = [number for number, line in enumerate(lines) if "1 commit" in line and "SPHarness/" in line]
    _save(repo, res, lines[title + 1].split()[0])
    if made == "staged":
        assert repo.git("show", "refs/heads/kept:version", cwd=harness.origin).stdout == "mine\n"
    res = repo.setup(BRANCH, b)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(b / BRANCH)]


@pytest.mark.parametrize("state", ["emptied", "with-five-commits"])
def test_what_was_staged_in_the_harness_is_always_named(submodule: tuple[Repo, HarnessOrigin], state: str) -> None:
    """Its directory emptied by hand in a worktree that is there, where ``git status`` says nothing; or beside more commits
    than the error lists."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    inside = wt / "SPHarness"
    if state == "with-five-commits":
        for number in range(5):
            _commit(repo, inside, f"{number}.txt")
    (inside / "version").write_text("mine\n")
    repo.git("add", "version", cwd=inside)
    if state == "emptied":
        shutil.rmtree(inside)
        inside.mkdir()
        repo.git("branch", "--unset-upstream", cwd=wt)
    else:
        shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    (staged,) = [line.split()[0] for line in res.stderr.splitlines() if " Staged" in line]
    _save(repo, res, staged)
    assert repo.git("show", "refs/heads/kept:version", cwd=harness.origin).stdout == "mine\n"
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr


def test_a_submodule_that_a_checkout_took_away_does_not_stop_a_rebuild(
    submodule: tuple[Repo, HarnessOrigin],
) -> None:
    """Git empties its index and leaves its ``HEAD``: nobody staged anything there."""
    repo, _harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("checkout", "-q", "-b", "without", cwd=wt)
    repo.git("rm", "-q", "SPHarness", cwd=wt)
    repo.git("commit", "-q", "-m", "no harness", cwd=wt)
    repo.git("checkout", "-q", BRANCH, cwd=wt)
    repo.git("submodule", "--quiet", "update", "--init", cwd=wt)
    repo.git("checkout", "-q", "--recurse-submodules", "without", cwd=wt)
    assert not (wt / "SPHarness" / "version").exists()
    shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "1\n"


def test_a_deleted_worktree_names_all_that_it_keeps_at_once(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """A commit of the project on no branch, and one of the harness: the command that drops one drops both."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("checkout", "-q", "--detach", cwd=wt)
    project = _commit(repo, wt, "mine.txt")
    inside = harness.commit_inside(wt)
    shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert project[:7] in res.stderr and inside[:7] in res.stderr


@pytest.mark.parametrize("deleted", [False, True], ids=["half-made", "deleted"])
def test_a_rebuild_never_deletes_what_was_made_in_another_submodule(
    submodule: tuple[Repo, HarnessOrigin], deleted: bool
) -> None:
    """Its name holds a space and a slash. The commit that the project records there is no work, though no branch of its
    origin has it any more."""
    repo, _harness = submodule
    name = "libs/my lib"
    origin, source = repo.root / "lib.git", repo.root / "lib-source"
    repo.git("init", "-q", "--bare", str(origin))
    repo.git("clone", "-q", str(origin), str(source))
    _commit(repo, source, "a.txt")
    repo.git("push", "-q", "origin", "HEAD:refs/heads/side", "HEAD:refs/heads/trunk", cwd=source)
    repo.git("submodule", "--quiet", "add", f"file://{origin}", name)
    pinned = _commit(repo, repo.clone / name, "pinned.txt")
    repo.git("push", "-q", "origin", "HEAD:refs/heads/side", cwd=repo.clone / name)
    repo.git("add", name)
    repo.git("commit", "-q", "-m", "a library")
    repo.git("push", "-q")
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("submodule", "--quiet", "update", "--init", cwd=wt)
    repo.git("update-ref", "-d", "refs/heads/side", cwd=origin)
    repo.git("fetch", "-q", "--prune", "origin", cwd=wt / name)
    repo.git("branch", "--unset-upstream", cwd=wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr

    repo.git("submodule", "--quiet", "update", "--init", cwd=wt)
    assert _head(repo, wt / name) == pinned
    (wt / name / "a.txt").write_text("mine\n")
    repo.git("stash", cwd=wt / name)
    mine = repo.git("rev-parse", "--short", "stash@{0}", cwd=wt / name).stdout.strip()
    repo.git("branch", "--unset-upstream", cwd=wt)
    if deleted:
        shutil.rmtree(wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "2 commit" in res.stderr and name in res.stderr
    assert [line for line in res.stderr.splitlines() if line.startswith(f"  {mine}")], res.stderr
    assert len(_listed(repo, BRANCH)) == 1


@pytest.mark.on_machine
def test_a_repository_committed_by_accident_is_not_deleted_by_a_rebuild(repo: Repo) -> None:
    """It has no origin: nobody else has its commits."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    (wt / "foo").mkdir()
    repo.git("init", "-q", cwd=wt / "foo")
    mine = _commit(repo, wt / "foo", "a.txt")
    repo.git("add", "foo", cwd=wt)
    repo.git("commit", "-q", "-m", "by accident", cwd=wt)
    repo.git("branch", "--unset-upstream", cwd=wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "foo" in res.stderr and _head(repo, wt / "foo") == mine


def test_the_way_out_of_an_unpublished_commit_works_in_a_clone_of_one_branch(
    submodule: tuple[Repo, HarnessOrigin],
) -> None:
    """As git makes one for ``shallow = true``: a plain fetch does not bring the new branch."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    one = f"+refs/heads/{SAMPLE_BASE}:refs/remotes/origin/{SAMPLE_BASE}"
    repo.git("config", "remote.origin.fetch", one, cwd=wt / "SPHarness")
    mine = harness.commit_inside(wt)
    repo.git("commit", "-q", "-am", "my version", cwd=wt)
    repo.git("branch", "--unset-upstream", cwd=wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    _save(repo, res, mine)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _head(repo, wt / "SPHarness") == mine


@pytest.mark.parametrize("made", ["stash", pytest.param("commit", marks=pytest.mark.on_machine)])
def test_a_repository_cloned_by_hand_there_is_not_deleted_with_its_work(repo: Repo, made: str) -> None:
    """No worktree of this repository: its stashes are its own. Without any work, it still holds the files that git
    ignores: the setup names the command that removes it, and removes nothing."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    wt = repo.worktrees / BRANCH
    repo.git("clone", "-q", str(repo.origin), str(wt))
    if made == "stash":
        (wt / "README.md").write_text("mine\n")
        repo.git("stash", cwd=wt)
    else:
        _commit(repo, wt, "mine.txt")
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert str(wt) in res.stderr and (wt / ".git").is_dir()
    repo.git("stash", "clear", cwd=wt)
    repo.git("reset", "-q", "--hard", f"origin/{SAMPLE_BASE}", cwd=wt)
    write_files(wt, {"config/local.yaml": "mine\n"})  # ignored: config/
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (wt / "config" / "local.yaml").is_file()
    assert not setup_task._worktree_rebuilt(res.stdout, res.stderr)
    _run_printed(repo, res, "rm -rf")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(wt)]


@pytest.mark.parametrize("listed", [False, True], ids=["not-listed", "still-listed"])
def test_a_worktree_of_another_repository_there_is_not_deleted(repo: Repo, listed: bool) -> None:
    """Two projects may share a directory and a prefix: git lists none there for this one, or still lists the one that
    was deleted by hand before the other project took its place."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    wt, other = repo.worktrees / BRANCH, repo.root / "other"
    if listed:
        assert repo.setup(BRANCH).returncode == 0
        shutil.rmtree(wt)
    repo.git("clone", "-q", str(repo.origin), str(other))
    repo.git(
        "worktree", "add", "-q", *([] if listed else ["-b", BRANCH]), str(wt), *([BRANCH] if listed else []), cwd=other
    )
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (wt / ".git").is_file()
    assert not setup_task._worktree_rebuilt(res.stdout, res.stderr)
    _run_printed(repo, res, "rm -rf")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _listed(repo, BRANCH) == [str(wt)]


@pytest.mark.parametrize("branch", [SAMPLE_BASE, BRANCH, ""], ids=["on-the-base", "on-the-task-branch", "detached"])
def test_the_way_out_of_a_clone_in_the_place_of_a_listed_worktree_works(repo: Repo, branch: str) -> None:
    """The worktree's directory deleted by hand, with no prune, then the project cloned there: git still lists the
    worktree, and refuses to remove it."""
    import setup_task  # SPHarness/scripts is on sys.path only through the autouse fixture

    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    shutil.rmtree(wt)
    repo.git("clone", "-q", "-b", branch or BRANCH, str(repo.origin), str(wt))
    if not branch:
        repo.git("checkout", "-q", "--detach", cwd=wt)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (wt / ".git").is_dir()
    assert len(_listed(repo, BRANCH)) == 1
    assert not setup_task._worktree_rebuilt(res.stdout, res.stderr)

    commands = [line.strip() for line in res.stderr.splitlines() if line.startswith("  ")]
    assert commands, res.stderr
    for command in commands:
        _run_shell(repo, command)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (wt / ".git").is_file()


def test_a_harness_commit_of_an_older_base_does_not_stop_a_rebuild(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The base recorded it when the task was cut, and no branch of the harness has it any more; the base records another
    since."""
    repo, harness = submodule
    harness.recorded_elsewhere(harness.version({"version": "2\n"}, branch="side"))
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    _commit(repo, wt, "mine.txt")
    harness.drop("side")
    repo.git("fetch", "-q", "--prune", "origin", cwd=wt / "SPHarness")
    _record_version(harness, SAMPLE_BASE, "3")
    repo.git("fetch", "-q", "origin")
    repo.git("branch", "--unset-upstream", cwd=wt)
    res = repo.setup(BRANCH)
    assert "on no branch" not in res.stderr, res.stderr


def test_an_ignored_file_of_the_harness_stops_the_move(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The new version tracks a path that the old one ignores: git would replace the user's file without a word."""
    repo, harness = submodule
    ignoring = harness.version({".gitignore": "mine.txt\n"})
    harness.recorded_elsewhere(ignoring)
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    before = _head(repo, wt)
    write_files(wt / "SPHarness", {"mine.txt": "mine\n"})
    harness.recorded_elsewhere(harness.version({".gitignore": "", "mine.txt": "theirs\n"}), branch=BRANCH)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "mine.txt" in res.stderr
    assert (wt / "SPHarness" / "mine.txt").read_text() == "mine\n"
    assert _head(repo, wt) == before
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""


def _add_library(repo: Repo, name: str) -> Path:
    """A submodule ``name`` of the project, on the base, at its version 1; its origin."""
    origin, source = repo.root / f"{name}.git", repo.root / f"{name}-source"
    repo.git("init", "-q", "--bare", str(origin))
    repo.git("clone", "-q", str(origin), str(source))
    _new_library_version(repo, name, "1")
    repo.git("submodule", "--quiet", "add", f"file://{origin}", name)
    repo.git("commit", "-q", "-m", name)
    repo.git("push", "-q")
    return origin


def _new_library_version(repo: Repo, name: str, version: str) -> str:
    source = repo.root / f"{name}-source"
    write_files(source, {"version": f"{version}\n"})
    repo.git("add", "-A", cwd=source)
    repo.git("commit", "-q", "-m", version, cwd=source)
    repo.git("push", "-q", "origin", "HEAD", cwd=source)
    return _head(repo, source)


def _record_library(repo: Repo, name: str, commit: str) -> None:
    """The task's branch of origin records ``commit`` of the submodule ``name``."""
    _push_elsewhere(repo, "theirs.txt")
    other = repo.root / "other"
    repo.git("update-index", "--cacheinfo", f"160000,{commit},{name}", cwd=other)
    repo.git("commit", "-q", "-m", f"move {name}", cwd=other)
    repo.git("push", "-q", "origin", BRANCH, cwd=other)


def test_another_submodule_of_the_project_follows_too(repo: Repo) -> None:
    """One that is filled there is at the commit that the branch records; when that commit cannot be downloaded, the
    worktree is as before. One that is not filled stays so."""
    origin = _add_library(repo, "lib")
    _add_library(repo, "unfilled")
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("submodule", "--quiet", "update", "--init", "lib", cwd=wt)
    before = _head(repo, wt)
    _record_library(repo, "lib", _new_library_version(repo, "lib", "2"))
    origin.rename(repo.root / "away")
    # Without the fetch of the caller, which goes into the submodules that the main checkout has filled.
    res = repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE)
    assert res.returncode == 1, res.stdout + res.stderr
    assert (_head(repo, wt), (wt / "lib" / "version").read_text()) == (before, "1\n")
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    (repo.root / "away").rename(origin)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (wt / "lib" / "version").read_text() == "2\n"
    assert not list((wt / "unfilled").iterdir())
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""


def test_a_submodule_git_no_longer_knows_follows_too(repo: Repo) -> None:
    """A ``git submodule deinit`` elsewhere: the worktrees share the configuration, and git skips it without a word."""
    _add_library(repo, "lib")
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("submodule", "--quiet", "update", "--init", "lib", cwd=wt)
    _record_library(repo, "lib", _new_library_version(repo, "lib", "2"))
    repo.git("submodule", "--quiet", "deinit", "-f", "lib")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (wt / "lib" / "version").read_text() == "2\n"


def test_a_harness_just_filled_goes_when_another_submodule_fails(repo: Repo) -> None:
    """Origin's commits make ``SPHarness/`` a submodule and move a library that cannot be reached: the directory is
    back."""
    origin = _add_library(repo, "lib")
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    repo.git("submodule", "--quiet", "update", "--init", "lib", cwd=wt)
    before = _head(repo, wt)
    make_submodule(repo.root, repo.main)
    repo.git("push", "-q", "origin", f"{SAMPLE_BASE}:refs/heads/{BRANCH}")
    _record_library(repo, "lib", _new_library_version(repo, "lib", "2"))
    origin.rename(repo.root / "away")
    # Without the fetch of the caller, which goes into the submodules that the main checkout has filled.
    res = repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _head(repo, wt) == before
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""
    assert not (wt / "SPHarness" / ".git").exists()


@pytest.fixture
def replaced(repo: Repo) -> tuple[Repo, HarnessOrigin]:
    """A task's worktree that holds ``SPHarness/`` as a directory, and is behind the change that makes it a
    submodule."""
    assert repo.setup(BRANCH).returncode == 0
    harness = make_submodule(repo.root, repo.main)
    repo.git("push", "-q", "origin", f"{SAMPLE_BASE}:refs/heads/{BRANCH}")
    return repo, harness


def test_a_file_in_the_way_of_the_submodule_leaves_the_directory(replaced: tuple[Repo, HarnessOrigin]) -> None:
    """The worktree goes back to the directory, whose files no command given may delete: the file named is to be moved
    out, and the next setup succeeds."""
    repo, _harness = replaced
    wt = repo.worktrees / BRANCH
    before = _head(repo, wt)
    write_files(wt / "SPHarness", {"notes.md": "mine\n"})
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _head(repo, wt) == before
    assert "  notes.md" in res.stderr.splitlines() and "rm -rf" not in res.stderr
    (wt / "SPHarness" / "notes.md").rename(repo.root / "notes.md")
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (wt / "SPHarness" / ".git").exists()


@pytest.mark.on_machine
def test_a_worktree_put_back_holds_nothing_of_the_submodule(replaced: tuple[Repo, HarnessOrigin]) -> None:
    """The commit that origin's branch records was never published: the harness is cloned, then the move fails."""
    repo, harness = replaced
    wt = repo.worktrees / BRANCH
    before = _head(repo, wt)
    write_files(harness.clone, {"version": "2\n"})
    harness.git("add", "-A")
    harness.git("commit", "-q", "-m", "never pushed")
    harness.recorded_elsewhere(harness.git("rev-parse", "HEAD"), branch=BRANCH)
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert _head(repo, wt) == before
    assert not (wt / "SPHarness" / ".git").exists()
    assert repo.git("status", "--porcelain", "--ignored", cwd=wt / "SPHarness").stdout == ""


def test_a_submodule_that_cannot_be_filled_leaves_no_worktree(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """Its origin cannot be reached: git's error and what to run, the worktree removed, the branch kept; the next setup
    succeeds."""
    repo, harness = submodule
    wt = repo.worktrees / BRANCH
    _record_version(harness, SAMPLE_BASE, "2")
    harness.gone()
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "fatal: " in res.stderr  # git's own words
    last = res.stderr.splitlines()[-1]
    assert last.startswith("Error: SPHarness/ could not be filled"), res.stderr
    assert last.endswith("then run the setup again")
    for command in (SUBMODULE_COMMAND, "git submodule sync SPHarness"):  # the second for an address that changed
        assert command in last
    assert not wt.exists()
    assert _listed(repo, BRANCH) == []
    assert repo.git("show-ref", "--verify", f"refs/heads/{BRANCH}").returncode == 0
    harness.back()
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "2\n"


def test_a_failed_step_in_a_rebuilt_worktree_lets_the_next_setup_succeed(repo: Repo) -> None:
    """The local branch was behind origin's: it is aligned before anything can fail."""
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    tip = _commit(repo, wt, "more.txt")
    repo.git("push", "-q", "origin", BRANCH, cwd=wt)
    repo.git("reset", "-q", "--hard", "HEAD~1", cwd=wt)
    repo.git("branch", "--unset-upstream", cwd=wt)
    brick = write_brick(repo.clone, "worktree.sh", "exit 3")
    assert repo.setup(BRANCH).returncode == 1
    brick.unlink()
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert repo.git("rev-parse", "HEAD", cwd=wt).stdout.strip() == tip


def test_a_worktree_left_empty_is_filled_where_it_is(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """A setup killed while it filled it leaves a worktree that looks set up. What else it holds stays, and a fill that
    fails removes nothing: this run did not make it."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    # The submodule stays registered in the main checkout's configuration, as a kill leaves it.
    shutil.rmtree(wt / "SPHarness")
    (wt / "SPHarness").mkdir()
    shutil.rmtree(repo.clone / ".git" / "worktrees" / BRANCH / "modules")
    (wt / "notes.txt").write_text("mine\n")
    harness.gone()
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert res.stderr.splitlines()[-1].startswith("Error: SPHarness/ could not be filled")
    assert (wt / "notes.txt").is_file()
    harness.back()
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout
    assert _version(wt) == "1\n"
    assert (wt / "notes.txt").is_file()


CACHES = {"scripts/__pycache__/a.cpython-314.pyc": "x", "tests/agents/__pycache__/b.cpython-314.pyc": "x"}


def test_a_worktree_that_merged_the_move_is_filled(merged: tuple[Repo, Path]) -> None:
    """Its caches look like a harness, and git fills no directory that holds something."""
    repo, wt = merged
    write_files(wt / "SPHarness", CACHES)
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout
    assert _version(wt) == "1\n"
    assert not (wt / "SPHarness" / "tests").exists()
    assert repo.git("status", "--porcelain", cwd=wt).stdout == ""


@pytest.mark.parametrize("name", ["scripts/__pycache__/mine.md", "scripts/__pycache__/sub/a.pyc", "a.pyc"])
def test_another_file_there_stops_the_setup(merged: tuple[Repo, Path], name: str) -> None:
    """Named, with nothing removed; what the message says works."""
    repo, wt = merged
    write_files(wt / "SPHarness", {**CACHES, name: "mine\n"})
    before = sorted(wt.rglob("*"))
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "already set up" not in res.stdout
    said = res.stderr.splitlines()
    assert f"  {name}" in said and not any(line.endswith("cpython-314.pyc") for line in said)
    command = f"  rm -rf SPHarness && {SUBMODULE_COMMAND}"
    assert command in said and "move out what you want to keep" in res.stderr
    assert sorted(wt.rglob("*")) == before
    subprocess.run(["sh", "-c", command], cwd=wt, check=True, capture_output=True)
    assert repo.setup(BRANCH).returncode == 0
    assert _version(wt) == "1\n"


@pytest.mark.parametrize("count", [pytest.param(5, marks=pytest.mark.on_machine), 3000])
def test_the_setup_says_when_it_does_not_name_every_file(merged: tuple[Repo, Path], count: int) -> None:
    """The command it gives deletes them all. Many files are no SIGPIPE."""
    repo, wt = merged
    write_files(wt / "SPHarness", {f"n{number}.md": "mine\n" for number in range(count)})
    res = repo.setup(BRANCH)
    assert res.returncode == 1, res.stdout + res.stderr
    said = res.stderr.splitlines()
    assert len([line for line in said if line.startswith("  n")]) == 5
    assert ("  and more" in said) is (count > 5)


def test_a_directory_there_that_cannot_be_read_stops_the_setup(merged: tuple[Repo, Path]) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    repo, wt = merged
    write_files(wt / "SPHarness", CACHES)
    closed = wt / "SPHarness" / "tests"
    closed.chmod(0)
    try:
        res = repo.setup(BRANCH)
    finally:
        closed.chmod(0o755)
    assert res.returncode == 1, res.stdout + res.stderr
    assert str(closed) in res.stderr and "could not be removed" in res.stderr
    assert all((wt / "SPHarness" / name).is_file() for name in CACHES)


def test_a_fill_killed_after_its_git_file_is_finished(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """The submodule is cloned and none of its files is written: git, whose ``HEAD`` is already at the recorded commit,
    finds nothing to do."""
    repo, harness = submodule
    assert repo.setup(BRANCH).returncode == 0
    wt = repo.worktrees / BRANCH
    (Path(harness.git("rev-parse", "--absolute-git-dir", cwd=wt / "SPHarness")) / "index").unlink()
    shutil.rmtree(wt / "SPHarness" / "scripts")
    for name in ("version", ".gitignore"):
        (wt / "SPHarness" / name).unlink()
    assert [path.name for path in (wt / "SPHarness").iterdir()] == [".git"]
    repo.git("submodule", "update", "--init", "SPHarness", cwd=wt)
    assert not (wt / "SPHarness" / "version").exists()
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "1\n"


def test_a_moved_worktree_that_holds_the_submodule_stops_the_setup(submodule: tuple[Repo, HarnessOrigin]) -> None:
    """Git no longer manages such a folder: nothing is changed, and the place to move it back to is named."""
    repo, _harness = submodule
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    (listed,) = _listed(repo, BRANCH)
    b.mkdir()
    (a / BRANCH).rename(b / BRANCH)
    gitfile = (b / BRANCH / ".git").read_text(encoding="utf-8")
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"  mv {b / BRANCH} {listed}" in res.stderr.splitlines()
    assert _listed(repo, BRANCH) == [listed]
    assert (b / BRANCH / ".git").read_text(encoding="utf-8") == gitfile
    (b / BRANCH).rename(listed)
    res = repo.setup(BRANCH, a)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "already set up" in res.stdout
    assert repo.git("status", "--porcelain", cwd=Path(listed)).stdout == ""


@pytest.mark.parametrize("parent", ["kept", "renamed", "recreated"])
def test_a_worktree_on_no_branch_moved_with_the_submodule_stops_the_setup(
    submodule: tuple[Repo, HarnessOrigin], parent: str
) -> None:
    """Git cannot read it where it is, whatever its ``HEAD``: the command printed brings it back, also when the directory
    that held it was the one renamed. A directory made since at its old place is to be removed first."""
    repo, _harness = submodule
    a, b = repo.root / "A", repo.root / "B"
    assert repo.setup(BRANCH, a).returncode == 0
    repo.git("checkout", "-q", "--detach", cwd=a / BRANCH)
    mine = _commit(repo, a / BRANCH, "mine.txt")
    if parent == "renamed":
        a.rename(b)
    else:
        b.mkdir()
        (a / BRANCH).rename(b / BRANCH)
    if parent == "recreated":
        (a / BRANCH / ".pytest_cache").mkdir(parents=True)
    res = repo.setup(BRANCH, b)
    assert res.returncode == 1, res.stdout + res.stderr
    assert f"mv {b / BRANCH} " in res.stderr
    assert ("exists again" in res.stderr) == (parent == "recreated")
    if parent == "recreated":
        shutil.rmtree(a / BRANCH)
    _run_printed(repo, res, "mv ")
    assert _head(repo, a / BRANCH) == mine
    assert repo.git("status", "--porcelain", cwd=a / BRANCH).stdout == ""


# --------------------------------------------------------------------------- #
# What the script asks the Python modules
# --------------------------------------------------------------------------- #


def _python(repo: Repo, body: str) -> tuple[str, Path]:
    """A Python that logs what it is asked, then runs ``body``, where ``$real`` is the one of the tests; and its log."""
    log = repo.root / "asked"
    lines = ["#!/bin/sh", f'echo "$*" >>"{log}"', f'real="{sys.executable}"', body]
    python = write_step(repo.root, "python", "\n".join(lines) + "\n")
    return str(python), log


def _asked(log: Path) -> list[str]:
    """What the script asked: the module and its command, one per call."""
    calls = [line.split() for line in log.read_text(encoding="utf-8").splitlines()]
    log.unlink()
    return [f"{Path(call[0]).name} {call[1]}" for call in calls]


def test_a_python_without_any_package_is_enough(merged: tuple[Repo, Path]) -> None:
    """On a new machine, the one that runs ``setup_task.py`` may have none: each question is asked once, and no call
    starts itself again."""
    repo, wt = merged
    write_harness_python(repo.clone, "#!/bin/sh\necho 'started again' >&2\nexit 9\n")
    python, log = _python(repo, 'exec "$real" -S "$@"')
    write_files(wt / "SPHarness", CACHES)
    res = repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(wt) == "1\n"
    assert _asked(log) == ["harness_submodule.py recorded", "harness_submodule.py empty"]
    res = repo.run(OTHER_BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python)
    assert res.returncode == 0, res.stdout + res.stderr
    assert (repo.worktrees / OTHER_BRANCH / ".sph" / "venv").is_symlink()
    assert _version(repo.worktrees / OTHER_BRANCH) == "1\n"
    assert _asked(log) == ["harness_submodule.py recorded", "harness_env.py --link"]


_AT = {
    "recorded": "harness_submodule.py recorded",
    "empty": "harness_submodule.py empty",
    "link": "harness_env.py --link",
}


@pytest.mark.parametrize("answer", ["exit 2", "echo no; exit 1", "echo Traceback; exit 0", "exit 0"])
@pytest.mark.parametrize("question", ["recorded", "empty"])
def test_a_question_without_an_answer_stops_the_setup(merged: tuple[Repo, Path], question: str, answer: str) -> None:
    """Never read as "no submodule", which would leave the worktree without its harness and say that it is ready."""
    repo, wt = merged
    write_files(wt / "SPHarness", CACHES)
    python, _log = _python(repo, f'case "$*" in *" {question} "*) {answer} ;; esac\nexec "$real" "$@"')
    res = repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python)
    assert res.returncode == 1, res.stdout + res.stderr
    assert res.stderr.splitlines()[-1].startswith("Error: ") and _AT[question] in res.stderr
    assert "already set up" not in res.stdout
    assert all((wt / "SPHarness" / name).is_file() for name in CACHES)


@pytest.mark.parametrize("question", ["recorded", "link"])
def test_a_new_worktree_goes_with_a_question_without_an_answer(
    submodule: tuple[Repo, HarnessOrigin], question: str
) -> None:
    """As after a failed step of the project: the next setup builds it whole."""
    repo, _harness = submodule
    python, _log = _python(repo, f'case "$*" in *"{question} "*) exit 1 ;; esac\nexec "$real" "$@"')
    res = repo.run(BRANCH, str(repo.worktrees), SAMPLE_BASE, python=python)
    assert res.returncode == 1, res.stdout + res.stderr
    assert res.stderr.splitlines()[-1].startswith("Error: ") and _AT[question] in res.stderr
    assert not (repo.worktrees / BRANCH).exists() and _listed(repo, BRANCH) == []
    res = repo.setup(BRANCH)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _version(repo.worktrees / BRANCH) == "1\n"
