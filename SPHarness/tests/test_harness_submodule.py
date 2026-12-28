"""``harness_submodule.py``: what a tree's ``SPHarness/`` is, what it holds, and how it is brought up to date."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import (
    SAMPLE_BASE,
    HarnessOrigin,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
    write_files,
)

NAME = "SPHarness"
COMMAND = "git submodule update --init SPHarness"


@pytest.fixture
def hs() -> Any:
    import harness_submodule  # type: ignore[import-not-found]

    return harness_submodule


def _plain(root: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    return make_sample(root, monkeypatch, files={"SPHarness/tool.py": "VERSION = 1\n"})


@pytest.fixture
def plain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    """The sample whose ``SPHarness/`` is a directory."""
    return _plain(tmp_path / "sample", monkeypatch)


def _build_submodule(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The sample of ``plain``, its ``SPHarness/`` made a submodule."""
    sample = _plain(work, monkeypatch)
    make_submodule(sample.root, sample.main)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    """The sample whose ``SPHarness/`` is a submodule: a copy of the one built once per run."""
    state = built_state("harness-submodule", lambda work: _build_submodule(work, monkeypatch))
    root = (tmp_path / "sample").resolve()
    return Sample.at(root, copy_state(state, root, monkeypatch))


@pytest.fixture
def harness(project: Sample) -> HarnessOrigin:
    """The harness's own repository, the origin of the submodule of ``project``."""
    return HarnessOrigin.at(project.root)


def _recorded(sample: Sample) -> str:
    return sample.git("ls-files", "-s", NAME).stdout.split()[1]


def _record(sample: Sample) -> None:
    """The project records the commit checked out in its submodule."""
    sample.git("add", NAME)
    sample.git("commit", "-q", "-m", "move the harness")


# --------------------------------------------------------------------------- #
# What it is
# --------------------------------------------------------------------------- #


def test_a_directory_is_no_submodule(hs: Any, plain: Sample) -> None:
    """Nothing to count, nothing to bring, nothing to say."""
    assert hs.recorded(plain.main) is None
    assert hs.recorded(plain.main, "HEAD") is None
    assert not hs.is_submodule(plain.main)
    assert len(hs.unpublished(plain.main, head="HEAD", base="HEAD")) == 0
    assert hs.update(plain.main) is None
    assert hs.off_record(plain.main) is None


def test_the_index_and_a_commit_say_which_commit_is_recorded(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    first = harness.git("rev-parse", "HEAD")
    second = harness.version({"tool.py": "VERSION = 2\n"})
    assert hs.is_submodule(project.main)
    assert hs.recorded(project.main) == hs.recorded(project.main, "HEAD") == hs.checked_out(project.main) == first
    assert hs.recorded(project.main, "HEAD~1") is None  # a directory there
    harness.git("pull", "-q", "origin", SAMPLE_BASE, cwd=project.main / NAME)
    assert (hs.recorded(project.main), hs.checked_out(project.main)) == (first, second)
    project.git("add", NAME)
    assert (hs.recorded(project.main), hs.recorded(project.main, "HEAD")) == (second, first)


def test_an_empty_directory_has_no_commit(hs: Any, project: Sample) -> None:
    """Git, asked there, would answer for the project."""
    empty = project.root / "empty"
    project.git("worktree", "add", "-q", str(empty), "-b", "empty")
    assert list((empty / NAME).iterdir()) == []
    assert hs.recorded(empty) == _recorded(project)
    assert hs.checked_out(empty) is None
    assert len(hs.unpublished(empty, head="HEAD", base=f"origin/{SAMPLE_BASE}")) == 0
    assert COMMAND in hs.off_record(empty)


def test_a_tree_git_cannot_read(hs: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The one who counts work is told; the one who only asks which case it is takes it for a directory, and so does it
    without git. Git says that it stopped at the edge of a file system when the temporary space is one of its own."""
    with pytest.raises(hs.GitError, match="not a git repository|filesystem boundary"):
        hs.recorded(tmp_path)
    with pytest.raises(hs.GitError):
        hs.recorded(tmp_path, "HEAD")
    assert not hs.is_submodule(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert not hs.is_submodule(tmp_path)


def test_a_submodule_git_cannot_read(hs: Any, project: Sample) -> None:
    (project.main / NAME / ".git").write_text("gitdir: ../nowhere\n", encoding="utf-8")
    with pytest.raises(hs.GitError):
        hs.checked_out(project.main)
    with pytest.raises(hs.GitError):
        hs.unpublished(project.main, head="HEAD", base="HEAD")
    warning = hs.update(project.main)
    assert not warning.done and COMMAND in warning.text


# --------------------------------------------------------------------------- #
# The commits on no branch of its origin
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("work", "count"), [("detached", 1), ("branch", 1), ("two stashes", 4)])
def test_the_commits_made_inside_are_counted(
    hs: Any, project: Sample, harness: HarnessOrigin, work: str, count: int
) -> None:
    """A stash is two commits: the files, and the index."""
    inside = project.main / NAME
    if work == "branch":
        harness.git("checkout", "-q", "-b", "mine", cwd=inside)
    if work in ("detached", "branch"):
        harness.commit_inside(project.main)
    if work == "branch":
        harness.git("checkout", "-q", "--detach", "HEAD~1", cwd=inside)
    if work == "two stashes":
        for number in (1, 2):
            (inside / "tool.py").write_text(f"VERSION = {number + 5}\n", encoding="utf-8")
            # Staged, so that the two commits of each stash are its own.
            harness.git("add", "tool.py", cwd=inside)
            harness.git("stash", "-q", cwd=inside)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == count


def test_a_commit_pushed_from_elsewhere_is_found_by_a_fetch(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    inside = project.main / NAME
    commit = harness.commit_inside(project.main)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == 1
    harness.git("fetch", "-q", str(inside), commit)
    harness.git("push", "-q", "origin", f"{commit}:refs/heads/theirs")
    harness.gone()
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == 1  # a failed fetch keeps the first answer
    harness.back()
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == 0


def test_a_commit_pushed_to_a_new_branch_is_found_in_a_copy_of_one_branch(
    hs: Any, project: Sample, harness: HarnessOrigin
) -> None:
    """As git makes one for ``shallow = true``: a plain fetch does not bring the new branch."""
    inside = project.main / NAME
    one = f"+refs/heads/{SAMPLE_BASE}:refs/remotes/origin/{SAMPLE_BASE}"
    harness.git("config", "remote.origin.fetch", one, cwd=inside)
    harness.commit_inside(project.main)
    _record(project)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD~1")) == 1
    harness.git("push", "-q", "origin", "HEAD:refs/heads/mine", cwd=inside)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD~1")) == 0


def test_nothing_to_doubt_fetches_nothing(hs: Any, project: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """The finish reads every 15 seconds while it waits for CI."""
    calls: list[str] = []
    real = hs.git_in

    def git_in(where: Path, *args: str) -> Any:
        calls.extend(args)
        return real(where, *args)

    monkeypatch.setattr(hs, "git_in", git_in)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == 0
    assert calls and "fetch" not in calls


def test_what_the_base_records_is_no_work_of_the_task(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    """A commit on no branch any more, that the base records, never counts, nor the ones before it; one made on it
    does."""
    inside = project.main / NAME
    harness.version({"a.py": "a\n"}, branch="side")
    pinned = harness.version({"b.py": "b\n"}, branch="side")
    harness.git("fetch", "-q", "origin", "side", cwd=inside)
    harness.git("checkout", "-q", pinned, cwd=inside)
    _record(project)
    harness.drop("side")
    harness.git("fetch", "-q", "--prune", "origin", cwd=inside)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == 0
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD~1")) == 2
    harness.commit_inside(project.main)
    assert len(hs.unpublished(project.main, head="HEAD", base="HEAD")) == 1


def test_a_recorded_commit_that_is_not_here_counts(hs: Any, plain: Sample) -> None:
    """The worktree is behind the head, which records a commit made in another checkout and never pushed; the same one,
    recorded by the base, does not count."""
    harness = make_submodule(plain.root, plain.main)
    other = plain.root / "other"
    plain.git("clone", "-q", "--recurse-submodules", str(plain.origin), str(other), cwd=plain.root)
    harness.commit_inside(other)
    plain.git("commit", "-q", "-a", "-m", "theirs", cwd=other)
    plain.git("push", "-q", cwd=other)
    plain.git("fetch", "-q", "--no-recurse-submodules", "origin")
    head = f"origin/{SAMPLE_BASE}"
    assert len(hs.unpublished(plain.main, head=head, base="HEAD")) == 1
    assert len(hs.unpublished(plain.main, head=head, base=head)) == 0
    # Pushed to its origin since, it counts no more.
    harness.git("push", "-q", "origin", "HEAD:refs/heads/theirs", cwd=other / NAME)
    assert len(hs.unpublished(plain.main, head=head, base="HEAD")) == 0


# --------------------------------------------------------------------------- #
# Bringing it to the recorded commit
# --------------------------------------------------------------------------- #


def _behind(project: Sample, harness: HarnessOrigin) -> str:
    """The index records a new version, which is returned; the files are the old one's, as after a merge."""
    new = harness.version({"tool.py": "VERSION = 2\n"})
    project.git("update-index", "--cacheinfo", f"160000,{new},{NAME}")
    project.git("commit", "-q", "-m", "move the harness")
    return new


def test_the_files_follow_the_recorded_commit(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    new = _behind(project, harness)
    brought = hs.update(project.main)
    assert brought.done and new[:10] in brought.text
    assert hs.checked_out(project.main) == new
    assert (project.main / NAME / "tool.py").read_text(encoding="utf-8") == "VERSION = 2\n"
    assert hs.update(project.main) is None  # nothing more to do


@pytest.mark.parametrize("gone", [False, True])
def test_an_empty_directory_is_filled(hs: Any, project: Sample, gone: bool) -> None:
    """So is one that was removed by hand."""
    project.git("submodule", "--quiet", "deinit", "-f", NAME)
    if gone:
        (project.main / NAME).rmdir()
    assert hs.checked_out(project.main) is None
    assert hs.update(project.main).done
    assert (project.main / NAME / "tool.py").is_file()


def test_another_published_commit_is_moved(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    """Checked out by hand, or left behind by an update that failed."""
    new = _behind(project, harness)
    other = harness.version({"tool.py": "VERSION = 3\n"})
    harness.git("fetch", "-q", "origin", cwd=project.main / NAME)
    harness.git("checkout", "-q", other, cwd=project.main / NAME)
    assert hs.update(project.main).done
    assert hs.checked_out(project.main) == new


def _unfilled(harness: HarnessOrigin, inside: Path) -> None:
    """``inside`` as git leaves it when it stops between the clone and the checkout: its ``.git``, and nothing else."""
    (Path(harness.git("rev-parse", "--absolute-git-dir", cwd=inside)) / "index").unlink()
    for path in inside.iterdir():
        if path.name != ".git":
            shutil.rmtree(path) if path.is_dir() else path.unlink()


def test_a_fill_that_failed_after_the_clone_is_finished_by_the_next_one(hs: Any, plain: Sample) -> None:
    """Git lists every file of the clone as deleted: they are no work of the user's."""
    harness = make_submodule(plain.root, plain.main)
    inside = plain.main / NAME
    pinned = harness.version({"tool.py": "VERSION = 2\n"}, branch="side")
    plain.git("update-index", "--cacheinfo", f"160000,{pinned},{NAME}")
    plain.git("commit", "-q", "-m", "move the harness")
    harness.forget("side")
    plain.git("submodule", "--quiet", "deinit", "-f", NAME)
    shutil.rmtree(plain.main / ".git" / "modules" / NAME)
    assert not hs.update(plain.main).done
    assert [path.name for path in inside.iterdir()] == [".git"]
    harness.git("push", "-q", "origin", "side")
    brought = hs.update(plain.main)
    assert brought.done, brought.text
    assert (inside / "tool.py").read_text(encoding="utf-8") == "VERSION = 2\n"
    assert plain.git("status", "--porcelain").stdout == ""


def test_a_clone_already_at_the_recorded_commit_gets_its_files(
    hs: Any, project: Sample, harness: HarnessOrigin
) -> None:
    """Git alone finds nothing to do there."""
    inside = project.main / NAME
    _unfilled(harness, inside)
    project.git("submodule", "update", "--init", NAME)
    assert not (inside / "tool.py").exists()
    assert hs.update(project.main).done
    assert (inside / "tool.py").is_file()
    assert hs.update(project.main) is None


def test_a_commit_made_inside_still_stops_an_unfilled_submodule(
    hs: Any, project: Sample, harness: HarnessOrigin
) -> None:
    commit = harness.commit_inside(project.main)
    _unfilled(harness, project.main / NAME)
    left = hs.update(project.main)
    assert not left.done
    assert "it holds 1 commit(s) that are on no branch of its origin: push" in left.text
    assert hs.checked_out(project.main) == commit


@pytest.mark.parametrize(
    ("work", "held", "save"),
    [
        ("edited", "2 file(s) not committed", "commit or drop"),
        ("commit", "1 commit(s) that are on no branch of its origin", "push"),
    ],
    ids=["edited", "commit"],
)
def test_work_is_left_as_it_is(
    hs: Any, project: Sample, harness: HarnessOrigin, work: str, held: str, save: str
) -> None:
    """An edited file and a new one, or a commit. The warning says to save it before the command, which takes an
    unpublished commit out of sight."""
    _behind(project, harness)
    inside = project.main / NAME
    if work == "commit":
        harness.commit_inside(project.main)
    else:
        write_files(inside, {"tool.py": "mine\n", "new.py": "mine\n"})
    before = harness.git("rev-parse", "HEAD", cwd=inside), harness.git("status", "--porcelain", cwd=inside)
    left = hs.update(project.main)
    assert not left.done
    assert held in left.text
    assert left.text.index(save) < left.text.index(COMMAND)
    assert before == (harness.git("rev-parse", "HEAD", cwd=inside), harness.git("status", "--porcelain", cwd=inside))


def test_what_the_project_recorded_once_is_no_work(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    """On no branch of its origin any more, but the project had recorded it, two moves ago: a checkout that an earlier
    update left behind is repaired."""
    inside = project.main / NAME
    pinned = harness.version({"a.py": "a\n"}, branch="side")
    harness.git("fetch", "-q", "origin", "side", cwd=inside)
    harness.git("checkout", "-q", pinned, cwd=inside)
    _record(project)
    harness.drop("side")
    harness.git("fetch", "-q", "--prune", "origin", cwd=inside)
    for number in (2, 3):
        new = harness.version({"tool.py": f"VERSION = {number}\n"})
        project.git("update-index", "--cacheinfo", f"160000,{new},{NAME}")
        project.git("commit", "-q", "-m", "move the harness")
    assert hs.checked_out(project.main) == pinned
    assert hs.update(project.main).done
    assert hs.checked_out(project.main) == new


# --------------------------------------------------------------------------- #
# A directory that became a submodule
# --------------------------------------------------------------------------- #

REPLACE = f"rm -rf {NAME} && {COMMAND}"


def _replaced(plain: Sample, leftovers: dict[str, str]) -> Path:
    """The main checkout of ``plain``, whose ``SPHarness/`` holds ``leftovers``, after the fast-forward to the commit
    that makes it a submodule; its ``SPHarness/``."""
    other = plain.root / "replaces"
    plain.git("clone", "-q", str(plain.origin), str(other), cwd=plain.root)
    make_submodule(plain.root, other)
    write_files(plain.main / NAME, leftovers)
    plain.git("pull", "-q", "--ff-only")
    return plain.main / NAME


def _files(directory: Path) -> set[str]:
    return {str(path.relative_to(directory)) for path in directory.rglob("*")}


CACHES = {"__pycache__/tool.cpython-314.pyc": "x", "scripts/launchers/__pycache__/a.cpython-314.opt-1.pyc": "x"}


def test_the_caches_of_the_directory_do_not_stop_the_submodule(hs: Any, plain: Sample) -> None:
    """Git removes the tracked files only, and refuses to fill a directory that is not empty."""
    (plain.main / ".git" / "info" / "exclude").write_text("__pycache__/\n", encoding="utf-8")
    where = _replaced(plain, CACHES)
    assert plain.git("submodule", "update", "--init", NAME, check=False).returncode != 0
    brought = hs.update(plain.main)
    assert brought.done, brought.text
    assert (where / "tool.py").read_text(encoding="utf-8") == "VERSION = 1\n"
    assert plain.git("status", "--porcelain").stdout == ""
    assert not (where / "scripts").exists()
    assert hs.update(plain.main) is None


@pytest.mark.parametrize("name", ["run.log", "scripts/__pycache__/notes.md", "tool.pyc"])
def test_another_file_is_kept_with_all_there_is_and_named(hs: Any, plain: Sample, name: str) -> None:
    """A log that git ignores, or a file among the caches: it may be the user's, and nothing at all is removed. The
    command that the text gives works."""
    (plain.main / ".git" / "info" / "exclude").write_text("*.log\n", encoding="utf-8")
    where = _replaced(plain, {**CACHES, name: "mine\n"})
    before = _files(where)
    left = hs.update(plain.main)
    assert not left.done
    assert f"it holds {name}:" in left.text
    assert "move out what you want to keep" in left.text
    assert left.text.endswith(f"then run in {plain.main}: {REPLACE}")
    assert _files(where) == before
    subprocess.run(["sh", "-c", REPLACE], cwd=plain.main, check=True, capture_output=True)
    assert (where / "tool.py").is_file()
    assert plain.git("status", "--porcelain").stdout == ""


def test_a_link_to_a_directory_is_another_file(hs: Any, plain: Sample) -> None:
    """Named among the first ones, with how many more there are."""
    where = _replaced(plain, {**CACHES, **{f"n{number}.md": "mine\n" for number in range(4)}})
    (plain.root / "mine").mkdir()
    (where / "link").symlink_to(plain.root / "mine")
    left = hs.update(plain.main)
    assert not left.done and "it holds link, n0.md, n1.md and 2 more:" in left.text
    assert (where / "link").is_symlink()


def test_a_directory_that_cannot_be_read_is_left(hs: Any, plain: Sample) -> None:
    """What it holds is not known: the same answer as for another file."""
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    where = _replaced(plain, CACHES)
    closed = where / "scripts"
    closed.chmod(0)
    try:
        left = hs.update(plain.main)
    finally:
        closed.chmod(0o755)
    assert not left.done
    assert "could not be emptied" in left.text and left.text.endswith(REPLACE)
    assert set(CACHES) <= _files(where)


# --------------------------------------------------------------------------- #
# The fetches of the project
# --------------------------------------------------------------------------- #


def test_the_project_fetches_without_its_submodule(hs: Any, project: Sample, harness: HarnessOrigin) -> None:
    """The line of ``.gitmodules`` says it once, for every fetch: the harness's origin out of reach stops none."""
    assert hs.fetches_alone(project.main) is None
    harness.recorded_elsewhere(harness.version({"tool.py": "VERSION = 2\n"}))
    harness.gone()
    assert project.git("pull", "-q", check=False).returncode == 0


def test_a_project_without_the_line_is_told_the_command(hs: Any, project: Sample) -> None:
    """The line with another value is not it. Whatever the name of the submodule, which is not always its path."""
    path = project.main / ".gitmodules"
    path.write_text(path.read_text(encoding="utf-8").replace('"SPHarness"', '"the harness"'), encoding="utf-8")
    key = "submodule.the harness.fetchRecurseSubmodules"
    project.git("config", "-f", ".gitmodules", key, "on-demand")
    said = hs.fetches_alone(project.main)
    assert said is not None
    command = said.removeprefix("run: ").split(", then")[0]
    project.git("config", "-f", ".gitmodules", key, "false")
    assert command == f"git config -f .gitmodules '{key}' false"
    assert hs.fetches_alone(project.main) is None


def test_a_project_without_the_file_is_told_to_write_it(hs: Any, project: Sample) -> None:
    (project.main / ".gitmodules").unlink()
    assert "submodule.SPHarness.fetchRecurseSubmodules" in hs.fetches_alone(project.main)


# --------------------------------------------------------------------------- #
# As a command, for worktree-setup.sh
# --------------------------------------------------------------------------- #


def _command(hs: Any, capsys: pytest.CaptureFixture[str], *args: object) -> tuple[int, str, str]:
    code = hs.main([str(arg) for arg in args])
    out, err = capsys.readouterr()
    return code, out, err


def test_the_command_says_whether_the_harness_is_a_submodule(
    hs: Any, plain: Sample, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """In the index, or in a commit; what git cannot answer is neither."""
    before = plain.git("rev-parse", "HEAD").stdout.strip()
    assert _command(hs, capsys, "recorded", plain.main) == (0, "no\n", "")
    make_submodule(plain.root, plain.main)
    assert _command(hs, capsys, "recorded", plain.main) == (0, "yes\n", "")
    assert _command(hs, capsys, "recorded", plain.main, "HEAD") == (0, "yes\n", "")
    assert _command(hs, capsys, "recorded", plain.main, before) == (0, "no\n", "")
    for asked in ((plain.main, "no-such-commit"), (tmp_path / "nowhere",)):
        code, out, err = _command(hs, capsys, "recorded", *asked)
        assert (code, out) == (2, "") and err.startswith("error: ")


def test_the_command_empties_what_python_alone_wrote(
    hs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every other file is listed, with nothing removed; a directory that is not there has nothing to remove."""
    where = tmp_path / NAME
    assert _command(hs, capsys, "empty", tmp_path) == (0, "emptied\n", "")
    write_files(where, {"scripts/__pycache__/a.pyc": "x", "notes.md": "mine\n", "a.pyc": "x", "docs/b/c.md": "mine\n"})
    before = sorted(where.rglob("*"))
    assert _command(hs, capsys, "empty", tmp_path) == (0, "held\na.pyc\ndocs/b/c.md\nnotes.md\n", "")
    assert sorted(where.rglob("*")) == before
    for name in ("notes.md", "a.pyc", "docs/b/c.md"):
        (where / name).unlink()
    assert _command(hs, capsys, "empty", tmp_path) == (0, "emptied\n", "")
    assert list(where.iterdir()) == []


def test_the_command_says_that_it_could_not_empty(hs: Any, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads any directory")
    closed = tmp_path / NAME / "closed"
    closed.mkdir(parents=True)
    closed.chmod(0)
    try:
        code, out, err = _command(hs, capsys, "empty", tmp_path)
    finally:
        closed.chmod(0o755)
    assert (code, out) == (2, "") and str(closed) in err
