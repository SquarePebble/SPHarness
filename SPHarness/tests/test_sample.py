"""The sample project: what ``make_sample`` builds, and what the conftest's defaults answer."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_NAMES,
    SAMPLE_PAGES,
    SAMPLE_PATHS,
    SAMPLE_PREFIX,
    SAMPLE_PRODUCT,
    SAMPLE_SETTINGS,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
    write_files,
)


def _git(sample: Sample, *args: str, cwd: Path | None = None) -> str:
    return sample.git(*args, cwd=cwd).stdout.strip()


# ---------------------------------------------------------------------------
# What make_sample builds
# ---------------------------------------------------------------------------


def test_the_constants_are_the_samples() -> None:
    assert (SAMPLE_PREFIX, SAMPLE_BASE, SAMPLE_PRODUCT) == ("SMP", "trunk", "src/sample")
    assert SAMPLE_SETTINGS == {"project_prefix": "SMP", "base_branch": "trunk", "paths": SAMPLE_PATHS}
    assert SAMPLE_NAMES.prefix == "SMP"
    assert SAMPLE_NAMES.branch(7) == "SMP_7"


def test_the_origin_is_bare_on_the_base(sample: Sample) -> None:
    assert sample.origin == sample.root / "origin.git"
    assert _git(sample, "rev-parse", "--is-bare-repository", cwd=sample.origin) == "true"
    assert _git(sample, "symbolic-ref", "HEAD", cwd=sample.origin) == "refs/heads/trunk"


def test_the_main_checkout_tracks_the_base_and_is_clean(sample: Sample) -> None:
    assert sample.main == sample.root / "repo"
    assert sample.root == sample.root.resolve()
    assert _git(sample, "branch", "--show-current") == "trunk"
    assert _git(sample, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}") == "origin/trunk"
    assert _git(sample, "status", "--porcelain") == ""
    assert _git(sample, "rev-parse", "HEAD") == _git(sample, "rev-parse", "trunk", cwd=sample.origin)


def test_the_tracked_files_are_there(sample: Sample) -> None:
    import targets  # type: ignore[import-not-found]

    tracked = set(_git(sample, "ls-files").splitlines())
    assert {".sph/settings.json", "src/sample/__init__.py", "README.md", *SAMPLE_PAGES} <= tracked
    assert sorted(SAMPLE_PAGES) == sorted(targets.REQUIRED_PAGES)
    assert json.loads((sample.main / ".sph" / "settings.json").read_text(encoding="utf-8")) == SAMPLE_SETTINGS


def test_project_settings_reads_the_sample(sample: Sample) -> None:
    import project_settings  # type: ignore[import-not-found]

    assert project_settings.project_prefix(sample.main) == "SMP"
    assert project_settings.base_branch(sample.main) == "trunk"


@pytest.mark.real_paths
def test_project_settings_reads_the_samples_paths(sample: Sample) -> None:
    """They are usable, and the sample holds no ``tools/``, one of them."""
    import targets  # type: ignore[import-not-found]

    assert targets.paths(sample.main) == SAMPLE_PATHS
    assert not (sample.main / "tools").exists()


def test_the_sample_gives_its_names(sample: Sample) -> None:
    assert sample.prefix == "SMP"
    assert sample.names.prefix == "SMP"
    assert sample.base == "trunk"
    assert sample.product == sample.main / "src/sample"
    assert sample.worktrees == sample.root / "repo-worktrees"
    assert sample.settings == SAMPLE_SETTINGS


def test_files_and_settings_are_merged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    built = make_sample(
        tmp_path / "s",
        monkeypatch,
        settings={"project_prefix": "AB", "base_branch": "develop"},
        files={"docs/a.md": "a\n", "x.txt": "x"},
    )
    import project_settings  # type: ignore[import-not-found]

    assert (built.main / "docs" / "a.md").read_text(encoding="utf-8") == "a\n"
    assert {"docs/a.md", "x.txt"} <= set(_git(built, "ls-files").splitlines())
    assert project_settings.project_prefix(built.main) == "AB"
    assert project_settings.base_branch(built.main) == "develop"
    assert (built.prefix, built.names.prefix, built.base) == ("AB", "AB", "develop")
    assert _git(built, "branch", "--show-current") == "develop"
    assert _git(built, "symbolic-ref", "HEAD", cwd=built.origin) == "refs/heads/develop"


def test_a_commit_after_the_build_succeeds_both_ways(sample: Sample) -> None:
    (sample.main / "one.txt").write_text("1", encoding="utf-8")
    sample.git("add", "one.txt")
    sample.git("commit", "-q", "-m", "one")
    (sample.main / "two.txt").write_text("2", encoding="utf-8")
    subprocess.run(["git", "-C", str(sample.main), "add", "two.txt"], check=True)
    subprocess.run(["git", "-C", str(sample.main), "commit", "-q", "-m", "two"], check=True)
    assert _git(sample, "log", "--format=%s", "-2").splitlines() == ["two", "one"]


def test_the_developers_global_config_is_read_by_neither(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    developer = tmp_path / "developer"
    developer.mkdir()
    (developer / ".gitconfig").write_text("[user]\n\tname = Developer Leak\n[alias]\n\tleak = log\n")
    monkeypatch.setenv("HOME", str(developer))
    built = make_sample(tmp_path / "s", monkeypatch)
    in_env = built.git("config", "--get", "user.name").stdout.strip()
    in_process = subprocess.run(
        ["git", "-C", str(built.main), "config", "--get", "user.name"], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert in_env == in_process != "Developer Leak"
    assert built.git("config", "--get", "alias.leak", check=False).returncode == 1
    leak = subprocess.run(["git", "-C", str(built.main), "config", "--get", "alias.leak"], check=False)
    assert leak.returncode == 1


# ---------------------------------------------------------------------------
# A copy of a shared state is the test's own
# ---------------------------------------------------------------------------


def _with_worktree_and_submodule(monkeypatch: pytest.MonkeyPatch) -> Callable[[Path], None]:
    """A state's build: the sample, its harness a submodule, and a linked worktree ``feature`` with it filled."""

    def build(work: Path) -> None:
        sample = make_sample(work, monkeypatch, files={"SPHarness/tool.py": "1\n"})
        make_submodule(work, sample.main)
        sample.git("worktree", "add", "-q", "-b", "feature", str(sample.worktrees / "feature"))
        sample.git("submodule", "--quiet", "update", "--init", "SPHarness", cwd=sample.worktrees / "feature")

    return build


def _refs(repo: Path) -> str:
    """The refs of ``repo``, read without writing to it."""
    return subprocess.run(
        ["git", f"--git-dir={repo}", "for-each-ref"], capture_output=True, text=True, check=True
    ).stdout


def test_a_copy_pushes_into_its_own_origins_and_leaves_the_state_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = built_state("a-copy-is-its-own", _with_worktree_and_submodule(monkeypatch))
    links = sorted((state / "repo" / ".git" / "worktrees").glob("*/gitdir"))

    def snapshot() -> dict[str, Any]:
        """What a copy must leave as it is: the state's origins, its worktree's link and the links to it."""
        return {
            "origin": _refs(state / "origin.git"),
            "harness": _refs(state / "harness.git"),
            "dotgit": (state / "repo-worktrees" / "feature" / ".git").read_text(encoding="utf-8"),
            "links": [link.read_text(encoding="utf-8") for link in links],
        }

    before = snapshot()
    assert links

    copy_state(state, tmp_path / "copy", monkeypatch)
    copy = (tmp_path / "copy").resolve()
    work, clone = copy / "repo-worktrees" / "feature", copy / "harness"

    def commit(where: Path, name: str) -> str:
        write_files(where, {name: f"{name}\n"})
        subprocess.run(["git", "add", name], cwd=where, check=True)
        subprocess.run(["git", "commit", "-q", "-m", name], cwd=where, check=True)
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=where, capture_output=True, text=True).stdout.strip()

    def at(repo: Path, ref: str) -> str:
        return subprocess.run(
            ["git", f"--git-dir={repo}", "rev-parse", ref], capture_output=True, text=True, check=True
        ).stdout.strip()

    project = commit(work, "work.txt")
    subprocess.run(["git", "push", "-q", "origin", "feature"], cwd=work, check=True)
    harness = commit(clone, "harness.txt")
    subprocess.run(["git", "push", "-q", "origin", SAMPLE_BASE], cwd=clone, check=True)

    # The copy's pushes are in the copy's origins.
    assert at(copy / "origin.git", "refs/heads/feature") == project
    assert at(copy / "harness.git", f"refs/heads/{SAMPLE_BASE}") == harness
    # The worktree's submodule fetches from the copy's harness, and so does the URL the project committed.
    subprocess.run(["git", "fetch", "-q", "origin"], cwd=work / "SPHarness", check=True)
    assert at(work / "SPHarness" / ".git", f"origin/{SAMPLE_BASE}") == harness
    url = subprocess.run(
        ["git", "config", "-f", ".gitmodules", "submodule.SPHarness.url"],
        cwd=copy / "repo",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    listed = subprocess.run(["git", "ls-remote", url, SAMPLE_BASE], capture_output=True, text=True, check=True)
    assert listed.stdout.split()[0] == harness
    # A new clone of the project clones the submodule again, by the URL the project committed.
    new = copy / "new"
    command = ["git", "clone", "-q", "--recurse-submodules", str(copy / "origin.git"), str(new)]
    cloned = subprocess.run(command, capture_output=True, text=True, check=False)
    assert cloned.returncode == 0, cloned.stderr
    assert at(new / "SPHarness" / ".git", f"origin/{SAMPLE_BASE}") == harness
    # The state is as it was built.
    assert snapshot() == before


# ---------------------------------------------------------------------------
# What the conftest's defaults answer
# ---------------------------------------------------------------------------


def test_the_conftest_answers_the_sample(sample: Sample) -> None:
    import project_settings  # type: ignore[import-not-found]
    import task_base  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    names = task_names.names()
    assert names.prefix == "SMP" == project_settings.project_prefix(sample.main)
    assert task_base.setting(sample.main, names) == "trunk" == project_settings.base_branch(sample.main)


def test_the_conftest_reads_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import project_settings  # type: ignore[import-not-found]
    import task_base  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("no git command")

    monkeypatch.setattr(subprocess, "run", refuse)
    missing = tmp_path / "nowhere"
    assert project_settings.paths(missing) == SAMPLE_PATHS
    assert task_names.names(missing).prefix == "SMP"
    assert task_base.setting(missing, task_names.names()) == "trunk"


@pytest.mark.real_task_names
def test_real_task_names_reads_the_tracked_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import task_base  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    plain = make_sample(tmp_path / "plain", monkeypatch)
    other = make_sample(tmp_path / "other", monkeypatch, settings={"project_prefix": "AB", "base_branch": "develop"})
    assert task_names.names(main=plain.main).prefix == "SMP"
    assert task_names.names(main=other.main).prefix == "AB"
    assert task_base.setting(other.main, task_names.names(main=other.main)) == "trunk"


@pytest.mark.real_task_base
def test_real_task_base_reads_the_tracked_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import task_base  # type: ignore[import-not-found]
    import task_names  # type: ignore[import-not-found]

    plain = make_sample(tmp_path / "plain", monkeypatch)
    other = make_sample(tmp_path / "other", monkeypatch, settings={"project_prefix": "AB", "base_branch": "develop"})
    assert task_base.setting(plain.main, plain.names) == "trunk"
    assert task_base.setting(other.main, other.names) == "develop"
    assert task_names.names(main=other.main).prefix == "SMP"
