"""Tests for ``SPHarness/scripts/project_settings.py``: the project's settings, ``.sph/settings.json``.

The settings are read in a temporary main checkout. The git calls of
``unignored_problem`` run in ``git_main`` (``SPHarness/tests/conftest.py``), under an
isolated git configuration: the developer's global excludes are never read.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_NAMES
from SPHarness.tests.conftest import git_commit_all, write_settings


def _ps() -> Any:
    import project_settings  # type: ignore[import-not-found]

    return project_settings


@pytest.fixture
def main(tmp_path: Path) -> Path:
    """A main checkout named ``repo``, without settings."""
    repo = tmp_path / "work" / "repo"
    repo.mkdir(parents=True)
    return repo


# --------------------------------------------------------------------------- #
# The shipped file keeps today's directory: test_project_settings_project.py
# --------------------------------------------------------------------------- #


def test_no_settings_file_gives_the_default(main: Path) -> None:
    ps = _ps()
    assert ps.DEFAULT_WORKTREES_DIR == "../{project}-worktrees"
    assert ps.load(main) == {}
    assert ps.worktrees_dir(main) == main.parent / "repo-worktrees"
    assert ps.default_worktrees_dir(main) == main.parent / "repo-worktrees"


def test_a_relative_main_is_made_absolute(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(main.parent)
    write_settings(main, {"worktrees_dir": "wt"})
    assert _ps().worktrees_dir("repo") == main / "wt"
    assert _ps().default_worktrees_dir("repo/") == main.parent / "repo-worktrees"


# --------------------------------------------------------------------------- #
# The forms of the value
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("../worktrees/{project}", "<parent>/worktrees/repo"),
        ("/any/{project}/x/../y", "/any/repo/y"),
        ("~/wt/{project}", "<home>/wt/repo"),
        (".worktrees", "<main>/.worktrees"),
        ("{project}/{project}", "<main>/repo/repo"),
        ("{other}/{ project }", "<main>/{other}/{ project }"),
    ],
)
def test_worktrees_dir_forms(main: Path, monkeypatch: pytest.MonkeyPatch, value: str, expected: str) -> None:
    home = main.parent.parent / "home"
    monkeypatch.setenv("HOME", str(home))
    write_settings(main, {"worktrees_dir": value})
    want = expected.replace("<parent>", str(main.parent)).replace("<home>", str(home)).replace("<main>", str(main))
    assert _ps().worktrees_dir(main) == Path(want)


# --------------------------------------------------------------------------- #
# The local file over the tracked one
# --------------------------------------------------------------------------- #


def test_local_file_overrides_the_tracked_one(main: Path) -> None:
    ps = _ps()
    write_settings(main, {"worktrees_dir": "/tracked", "other": 1})
    assert ps.worktrees_dir(main) == Path("/tracked")
    write_settings(main, {"worktrees_dir": "/local", "unknown": [1]}, "settings.local.json")
    assert ps.load(main) == {"worktrees_dir": "/local", "other": 1, "unknown": [1]}
    assert ps.worktrees_dir(main) == Path("/local")


# --------------------------------------------------------------------------- #
# A bad file is an error that names it
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "content", "what"),
    [
        ("settings.json", b"\xff\xfe{}", "decoded"),
        ("settings.json", "not json", "JSON"),
        ("settings.json", "[]", "object"),
        ("settings.json", {"worktrees_dir": None}, "worktrees_dir"),
        ("settings.json", {"worktrees_dir": ""}, "worktrees_dir"),
        ("settings.json", {"worktrees_dir": 3}, "worktrees_dir"),
        ("settings.json", {"worktrees_dir": "/a\u0000b"}, "worktrees_dir"),
        ("settings.json", {"worktrees_dir": "/a\udc80b"}, "worktrees_dir"),  # a lone surrogate
        ("settings.json", "[" * 1_000_000 + "]" * 1_000_000, "JSON"),  # RecursionError in json.loads
        ("settings.local.json", "not json", "JSON"),
        pytest.param(
            "settings.local.json",
            {"worktrees_dir": None},
            "worktrees_dir",
            id="content4-worktrees_dir-settings.local.json",
        ),
    ],
)
def test_bad_settings_name_the_file(main: Path, name: str, content: Any, what: str) -> None:
    """One function reads both files."""
    ps = _ps()
    if name == "settings.local.json":
        write_settings(main, {"worktrees_dir": "/ok"})
    path = write_settings(main, content, name)
    for call in (ps.load, ps.worktrees_dir):
        with pytest.raises(ps.SettingsError) as exc:
            call(main)
        assert str(path) in str(exc.value)
        assert what in str(exc.value)


def test_a_settings_path_that_cannot_be_read_names_the_file(main: Path) -> None:
    ps = _ps()
    path = main / ".sph" / "settings.json"
    path.mkdir(parents=True)
    with pytest.raises(ps.SettingsError) as exc:
        ps.load(main)
    assert str(path) in str(exc.value)


def test_a_byte_order_mark_is_read(main: Path) -> None:
    write_settings(main, b"\xef\xbb\xbf" + json.dumps({"worktrees_dir": "/bom"}).encode())
    assert _ps().worktrees_dir(main) == Path("/bom")


# --------------------------------------------------------------------------- #
# A directory inside the main checkout
# --------------------------------------------------------------------------- #


def test_directory_inside_the_repository(git_main: Path, tmp_path: Path) -> None:
    ps = _ps()
    alias = tmp_path / "alias"
    alias.symlink_to(git_main.parent)
    for main in (git_main, alias / "repo"):
        # The main checkout itself, and its .git: refused, each with its own text.
        itself = ps.unignored_problem(main, main, SAMPLE_NAMES.branch(0))
        in_git = ps.unignored_problem(main, main / ".git" / "wt", SAMPLE_NAMES.branch(0))
        assert itself is not None and "main checkout itself" in itself
        assert in_git is not None and "main checkout's .git" in in_git
        assert "main checkout's .git" in (ps.unignored_problem(main, main / ".git", SAMPLE_NAMES.branch(0)) or "")
        # Not ignored: the line to add, from the repository root.
        problem = ps.unignored_problem(main, main / ".worktrees", SAMPLE_NAMES.branch(0))
        assert problem is not None and "/.worktrees/" in problem
        assert ".gitignore" in problem and ".git/info/exclude" in problem
        nested = ps.unignored_problem(main, main / "a" / "b", SAMPLE_NAMES.branch(0))
        assert nested is not None and "/a/b/" in nested

    (git_main / ".gitignore").write_text("/.worktrees/\n")
    (git_main / ".git" / "info").mkdir(exist_ok=True)
    (git_main / ".git" / "info" / "exclude").write_text("/a/\n")
    for main in (git_main, alias / "repo"):
        assert ps.unignored_problem(main, main / ".worktrees", SAMPLE_NAMES.branch(0)) is None
        assert ps.unignored_problem(main, main / "a" / "b", SAMPLE_NAMES.branch(0)) is None


def test_a_directory_whose_name_starts_with_a_dash(git_main: Path) -> None:
    """The path is given to git after ``--``, never read as an option."""
    ps = _ps()
    problem = ps.unignored_problem(git_main, git_main / "-wt", SAMPLE_NAMES.branch(0))
    assert problem is not None and "/-wt/" in problem
    (git_main / ".gitignore").write_text("/-wt/\n")
    assert ps.unignored_problem(git_main, git_main / "-wt", SAMPLE_NAMES.branch(0)) is None


def test_a_directory_whose_name_starts_with_a_colon(git_main: Path) -> None:
    """``:wt`` is not read as pathspec magic (which would check ``wt``)."""
    ps = _ps()
    (git_main / ".gitignore").write_text("/wt/\n")
    problem = ps.unignored_problem(git_main, git_main / ":wt", SAMPLE_NAMES.branch(0))
    assert problem is not None and "/:wt/" in problem
    assert ps.unignored_problem(git_main, git_main / "wt", SAMPLE_NAMES.branch(0)) is None


def test_the_probe_is_the_name_git_is_asked_about(git_main: Path) -> None:
    """The worktree name tested is the caller's, so a rule for another prefix is read right."""
    ps = _ps()
    (git_main / ".gitignore").write_text("/wt/ZZ_*\n")
    assert ps.unignored_problem(git_main, git_main / "wt", "ZZ_0") is None
    assert ps.unignored_problem(git_main, git_main / "wt", SAMPLE_NAMES.branch(0)) is not None


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root writes anywhere")
def test_a_directory_that_cannot_be_created(tmp_path: Path) -> None:
    """The deepest existing ancestor must be a writable directory."""
    ps = _ps()
    assert ps.uncreatable_problem(tmp_path / "a" / "b") is None
    assert ps.uncreatable_problem(tmp_path) is None
    blocker = tmp_path / "file"
    blocker.write_text("x")
    problem = ps.uncreatable_problem(blocker / "wt")
    assert problem is not None and str(blocker) in problem
    dangling = tmp_path / "link"  # a link to an unmounted volume
    dangling.symlink_to(tmp_path / "nowhere" / "wt")
    problem = ps.uncreatable_problem(dangling / "repo")
    assert problem is not None and str(dangling) in problem
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        problem = ps.uncreatable_problem(locked / "wt" / "repo")
        assert problem is not None and str(locked) in problem
    finally:
        locked.chmod(0o700)


def test_a_name_too_long_cannot_be_looked_at(tmp_path: Path) -> None:
    """A path lstat cannot look at (a component over 255 bytes) is reported, not taken as missing."""
    directory = tmp_path / ("x" * 256) / "wt"
    problem = _ps().uncreatable_problem(directory)
    assert problem is not None and f"{directory} cannot be looked at (" in problem


def test_a_name_too_long_below_a_missing_directory(tmp_path: Path) -> None:
    """``lstat`` stops at the first missing directory, so a too-long name below it is caught by
    its length against the filesystem's limit."""
    long = "x" * 256
    for directory in (tmp_path / "missing" / long / "wt", tmp_path / "missing" / long):
        problem = _ps().uncreatable_problem(directory)
        assert problem is not None and f"{directory} cannot be created: the name {long} is longer than" in problem
    assert _ps().uncreatable_problem(tmp_path / "missing" / ("x" * 255) / "wt") is None


def _case_insensitive(path: Path) -> bool:
    probe = path / "CaseProbe"
    probe.mkdir()
    try:
        return (path / "caseprobe").exists()
    finally:
        probe.rmdir()


@pytest.mark.on_machine
def test_paths_written_in_another_case(git_main: Path) -> None:
    """On a case-insensitive volume (macOS), the checks compare the directories, not their spelling."""
    if not _case_insensitive(git_main.parent):
        pytest.skip("the volume is case-sensitive")
    ps = _ps()
    (git_main / ".gitignore").write_text("/.GIT/wt/\n/wt/\n")
    other_case = git_main.parent / git_main.name.upper()
    assert "main checkout's .git" in (
        ps.unignored_problem(git_main, git_main / ".GIT" / "wt", SAMPLE_NAMES.branch(0)) or ""
    )
    assert "main checkout itself" in (ps.unignored_problem(git_main, other_case, SAMPLE_NAMES.branch(0)) or "")
    nested = ps.unignored_problem(git_main, other_case / "tasks", SAMPLE_NAMES.branch(0))
    assert nested is not None and "/tasks/" in nested
    assert ps.unignored_problem(git_main, other_case / "wt", SAMPLE_NAMES.branch(0)) is None


def test_a_directory_outside_needs_no_git_call(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ps = _ps()

    def no_call(cmd: list[str], **_kwargs: Any) -> Any:
        raise AssertionError(f"a command ran: {cmd}")

    monkeypatch.setattr(ps.processes, "run", no_call)
    assert ps.unignored_problem(main, main.parent / "repo-worktrees", SAMPLE_NAMES.branch(0)) is None
    assert ps.unignored_problem(main, main.parent / "repo2", SAMPLE_NAMES.branch(0)) is None
    assert ps.unignored_problem(main, Path("/elsewhere"), SAMPLE_NAMES.branch(0)) is None


def test_a_check_git_cannot_answer_says_it_failed(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ps = _ps()
    # A real git, in a directory that is no repository: exit 128.
    problem = ps.unignored_problem(main, main / ".worktrees", SAMPLE_NAMES.branch(0))
    assert problem is not None and "could not check" in problem and "git" in problem
    monkeypatch.setattr(ps.processes, "run", lambda cmd, **_k: subprocess.CompletedProcess(cmd, 2, "", ""))
    problem = ps.unignored_problem(main, main / ".worktrees", SAMPLE_NAMES.branch(0))
    assert problem is not None and "exited 2" in problem


# --------------------------------------------------------------------------- #
# The project's prefix, from the tracked file
# --------------------------------------------------------------------------- #

# test_task_names.py imports both lists.
GOOD_PREFIXES = ["A", "Ab" + "c" * 14, "x1Y2"]
BAD_PREFIXES: list[Any] = [None, 3, "", "7x", "a_b", "SMP\n", "A" * 17, "é", "Qé"]


@pytest.mark.parametrize("value", GOOD_PREFIXES)
def test_a_good_prefix_is_returned_as_it_is(main: Path, value: str) -> None:
    write_settings(main, {"project_prefix": value})
    assert _ps().project_prefix(main) == value


@pytest.mark.parametrize("value", BAD_PREFIXES)
def test_a_bad_prefix_names_the_tracked_file(main: Path, value: Any) -> None:
    ps = _ps()
    path = write_settings(main, {"project_prefix": value})
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_prefix(main)
    assert str(exc.value).startswith(str(path))
    assert "project_prefix" in str(exc.value)


def test_an_unusable_tracked_file_names_it(main: Path) -> None:
    ps = _ps()
    path = write_settings(main, "not json")
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_prefix(main)
    assert str(exc.value).startswith(str(path))


def test_a_bad_worktrees_dir_does_not_hide_the_prefix(main: Path) -> None:
    write_settings(main, {"worktrees_dir": None, "project_prefix": "ZZ"})
    assert _ps().project_prefix(main) == "ZZ"


# --------------------------------------------------------------------------- #
# The key is refused in the local file
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("tracked", "value"),
    [
        pytest.param(None, "ZZ", id="None-ZZ"),
        pytest.param({"project_prefix": "SMP"}, None, id="a-null-beside-a-tracked-prefix"),
    ],
)
def test_the_key_in_the_local_file_names_it(main: Path, tracked: Any, value: Any) -> None:
    """Refused for being there: its value is not read."""
    ps = _ps()
    if tracked is not None:
        write_settings(main, tracked)
    path = write_settings(main, {"project_prefix": value}, "settings.local.json")
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_prefix(main)
    assert str(exc.value).startswith(str(path))
    assert ".sph/settings.json" in str(exc.value)


def test_the_tracked_file_is_named_first(main: Path) -> None:
    ps = _ps()
    tracked = write_settings(main, {"project_prefix": "7x"})
    write_settings(main, {"project_prefix": "ZZ"}, "settings.local.json")
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_prefix(main)
    assert str(exc.value).startswith(str(tracked))


@pytest.mark.parametrize("content", ["not json", {"worktrees_dir": None}])
def test_an_unusable_local_file_does_not_stop_the_prefix(main: Path, content: Any) -> None:
    write_settings(main, {"project_prefix": "ZZ"})
    write_settings(main, content, "settings.local.json")
    assert _ps().project_prefix(main) == "ZZ"


# --------------------------------------------------------------------------- #
# The project's terms, from the tracked file
# --------------------------------------------------------------------------- #


def test_no_file_or_no_key_gives_no_term(main: Path) -> None:
    assert _ps().project_terms(main) == []
    write_settings(main, {"project_prefix": "ZZ"})
    assert _ps().project_terms(main) == []


def test_the_terms_are_returned_in_file_order(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_call(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a command ran")

    monkeypatch.setattr(subprocess, "run", no_call)
    terms = ["widget", "Acme Corp", "acme_x", "w.json", "w9", "a-b c.d/e"]
    write_settings(main, {"project_terms": terms})
    assert _ps().project_terms(main) == terms
    assert _ps().project_terms(main, lambda text: None) == terms


@pytest.mark.parametrize(
    "value",
    [None, "acme", [3], ["acme", "ACME"], ["Widget", "widget"]],
)
def test_a_bad_term_list_names_the_tracked_file(main: Path, value: Any) -> None:
    ps = _ps()
    path = write_settings(main, {"project_terms": value})
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_terms(main)
    assert str(exc.value).startswith(str(path))
    assert "project_terms" in str(exc.value)


@pytest.mark.parametrize(
    "term",
    [
        pytest.param("Big\tCorp", id="tab"),
        pytest.param("Big\u00a0Corp", id="nbsp"),
        pytest.param("Big  Corp", id="two-spaces"),
        pytest.param("545 fix", id="leading-digits"),
        pytest.param("\u00e9nergie", id="non-ascii"),
        pytest.param("Acme\x7fCorp", id="del"),
        pytest.param("", id="empty"),
        pytest.param("acme\n", id="trailing-newline"),
    ],
)
def test_a_refused_term_is_named(main: Path, term: str) -> None:
    """One rule; the error names the term and the file."""
    ps = _ps()
    path = write_settings(main, {"project_terms": ["acme", term]})
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_terms(main)
    assert str(exc.value) == (
        f"{path}: project_terms: {json.dumps(term)} must be printable ASCII, start with a letter and separate "
        "its words with single spaces"
    )


@pytest.mark.real_task_names
def test_a_term_holding_the_explicit_prefix_is_refused(main: Path) -> None:
    """The error names the term, the prefix it holds, and the file."""
    import task_names  # type: ignore[import-not-found]

    ps = _ps()
    path = write_settings(main, {"project_prefix": "ZZ", "project_terms": ["acme", "ZZ_SESSIONS_DIR"]})
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_terms(main, task_names.names(main=main).prefix_in)
    assert str(exc.value).startswith(str(path))
    assert '"ZZ_SESSIONS_DIR" holds ZZ, the prefix of the task names' in str(exc.value)


@pytest.mark.real_task_names
def test_a_term_with_the_prefix_inside_a_word_is_accepted(main: Path) -> None:
    import task_names  # type: ignore[import-not-found]

    write_settings(main, {"project_prefix": "ZZ", "project_terms": ["ZZTop", "jazz"]})
    assert _ps().project_terms(main, task_names.names(main=main).prefix_in) == ["ZZTop", "jazz"]


def test_the_terms_in_the_local_file_name_it(main: Path) -> None:
    ps = _ps()
    write_settings(main, {"project_terms": ["widget"]})
    path = write_settings(main, {"project_terms": ["acme"]}, "settings.local.json")
    with pytest.raises(ps.SettingsError) as exc:
        ps.project_terms(main)
    assert str(exc.value).startswith(str(path))
    assert "project_terms cannot be set here" in str(exc.value)


# --------------------------------------------------------------------------- #
# The setting base_branch
# --------------------------------------------------------------------------- #


def test_no_file_or_no_key_gives_main_with_no_git(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"unexpected command {args}")

    monkeypatch.setattr(subprocess, "run", refuse)
    assert _ps().base_branch(main) == "main"
    write_settings(main, {"project_prefix": "ZZ"})
    assert _ps().base_branch(main) == "main"


@pytest.mark.parametrize("value", ["release_2", "feature/x", "a" * 45])
def test_a_good_base_is_returned_as_it_is(main: Path, value: str) -> None:
    write_settings(main, {"base_branch": value})
    assert _ps().base_branch(main) == value
    assert _ps().base_problem(value) is None


@pytest.mark.parametrize(
    "value",
    [None, "", 7, "a..b", "a,b", "HEAD", "@", "-x", "a" * 46, "a\0b", "\udc80"],
)
def test_a_bad_base_names_the_tracked_file(main: Path, value: Any) -> None:
    ps = _ps()
    assert ps.base_problem(value) is not None
    path = write_settings(main, {"base_branch": value})
    with pytest.raises(ps.SettingsError) as exc:
        ps.base_branch(main)
    assert str(exc.value).startswith(str(path))
    assert "base_branch" in str(exc.value)


def test_the_problem_refuses_what_git_rewrites(monkeypatch: pytest.MonkeyPatch) -> None:
    """``check-ref-format --branch`` exits 0 but prints another name (``@{-1}`` in a repository)."""
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 0, stdout="other\n", stderr="")
    )
    assert _ps().base_problem("@{-1}") is not None


def test_the_base_in_the_local_file_names_it(main: Path) -> None:
    ps = _ps()
    write_settings(main, {"base_branch": "main"})
    path = write_settings(main, {"base_branch": "main"}, "settings.local.json")
    with pytest.raises(ps.SettingsError) as exc:
        ps.base_branch(main)
    assert str(exc.value).startswith(str(path))
    assert ".sph/settings.json" in str(exc.value)


@pytest.mark.parametrize("value", ["head", "fetch_head"])
def test_names_git_reads_as_special_refs_are_refused(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    """HEAD in any case (a case-insensitive filesystem opens .git/HEAD) and every *_HEAD pseudo-ref,
    refused by name, before git runs."""

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"unexpected command {args}")

    monkeypatch.setattr(subprocess, "run", refuse)
    problem = _ps().base_problem(value)
    assert problem is not None and value in problem


@pytest.mark.parametrize("value", ["ahead", "my_head_branch"])
def test_names_that_only_hold_head_stay_valid(value: str) -> None:
    assert _ps().base_problem(value) is None


# --------------------------------------------------------------------------- #
# The project's paths, from the tracked file
# --------------------------------------------------------------------------- #


@pytest.mark.real_paths
def test_the_paths_are_returned_as_written(main: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_call(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a command ran")

    monkeypatch.setattr(subprocess, "run", no_call)
    given = {"neutral": ["a.b/c_d", "x-1/@y+z/"], "shipped": ["src/", ".hidden", "..odd"]}
    write_settings(main, {"paths": given})
    assert _ps().paths(main) == {"shipped": given["shipped"], "product": [], "factory": [], "neutral": given["neutral"]}


@pytest.mark.real_paths
@pytest.mark.parametrize("content", [None, {"project_prefix": "ZZ"}])
def test_missing_paths_are_an_error(main: Path, content: Any) -> None:
    ps = _ps()
    if content is not None:
        write_settings(main, content)
    with pytest.raises(ps.SettingsError) as exc:
        ps.paths(main)
    assert str(exc.value) == (
        f"{main / '.sph' / 'settings.json'}: paths is missing: it is required, the project's paths by class"
    )


# A refused value of ``paths``, and what its error names.
BAD_PATHS = [
    pytest.param(None, "paths must be an object", id="null"),
    pytest.param(["src/"], "paths must be an object", id="list"),
    pytest.param({"prodcut": []}, '"prodcut"', id="another-key"),
    pytest.param({"product": "src/"}, "paths: product must be a list", id="list-is-string"),
    pytest.param({"product": [3]}, "paths: product: 3 must be", id="entry-is-number"),
    *(
        pytest.param({"product": ["ok", entry]}, f"paths: product: {json.dumps(entry)} must be", id=f"form-{n}")
        # The number is the case's id: it stays when another case goes.
        for n, entry in {
            0: "",
            3: "./src",
            4: "../src",
            5: "src/..",
            7: "/src",
            8: "-src",
            9: "src//x",
            10: "src//",
            12: "src/*",
            13: "\u00e9",
            14: "src\n",
        }.items()
    ),
    pytest.param({"product": ["src/", "src"]}, 'paths: product: "src" is listed twice', id="twice-in-one"),
    pytest.param({"shipped": ["src"], "product": ["src/"]}, '"src/" is listed twice', id="twice-in-two"),
    pytest.param({"factory": ["own"]}, '"own" is one of the harness\'s own places', id="reserved"),
]


@pytest.mark.real_paths
@pytest.mark.parametrize(("value", "named"), BAD_PATHS)
def test_bad_paths_name_the_tracked_file_and_the_entry(main: Path, value: Any, named: str) -> None:
    ps = _ps()
    path = write_settings(main, {"paths": value})
    with pytest.raises(ps.SettingsError) as exc:
        ps.paths(main, ["own/"])
    assert str(exc.value).startswith(f"{path}: ")
    assert named in str(exc.value)


@pytest.mark.real_paths
def test_the_paths_in_the_local_file_name_it(main: Path) -> None:
    ps = _ps()
    write_settings(main, {"paths": {}})
    path = write_settings(main, {"paths": {}}, "settings.local.json")
    with pytest.raises(ps.SettingsError) as exc:
        ps.paths(main)
    assert str(exc.value).startswith(str(path))
    assert "paths cannot be set here" in str(exc.value)


# --------------------------------------------------------------------------- #
# reviewer_api_key_helper: the person's own, in the local file only
# --------------------------------------------------------------------------- #

KEY_COMMAND = "security find-generic-password -s an-entry -w"


def test_reviewer_api_key_helper(main: Path) -> None:
    """The command of the local file, as written; ``None`` with no local file, or one without the key."""
    ps = _ps()
    write_settings(main, {"project_prefix": "SMP"})
    assert ps.reviewer_api_key_helper(main) is None
    write_settings(main, {"worktrees_dir": "wt"}, "settings.local.json")
    assert ps.reviewer_api_key_helper(main) is None
    write_settings(main, {"reviewer_api_key_helper": KEY_COMMAND}, "settings.local.json")
    assert ps.reviewer_api_key_helper(main) == KEY_COMMAND


@pytest.mark.parametrize(
    ("name", "content", "what"),
    [
        pytest.param("settings.json", {"reviewer_api_key_helper": KEY_COMMAND}, "cannot be set here", id="tracked"),
        pytest.param("settings.local.json", {"reviewer_api_key_helper": "  "}, "non-empty string", id="blank"),
        pytest.param("settings.local.json", {"reviewer_api_key_helper": None}, "non-empty string", id="null"),
        pytest.param("settings.local.json", '{"trial_projects": [],}', "not valid JSON", id="stray-comma"),
    ],
)
def test_a_refused_key_command_names_the_file(main: Path, name: str, content: Any, what: str) -> None:
    """Never ignored: the reviews would run on the subscription with nobody told. The value is not repeated."""
    ps = _ps()
    path = write_settings(main, content, name)
    with pytest.raises(ps.SettingsError) as exc:
        ps.reviewer_api_key_helper(main)
    assert str(exc.value).startswith(str(path))
    assert what in str(exc.value)
    assert KEY_COMMAND not in str(exc.value)


# --------------------------------------------------------------------------- #
# The settings of an epic: in either file, the local one first
# --------------------------------------------------------------------------- #


def test_the_settings_of_an_epic(main: Path) -> None:
    ps = _ps()

    def read() -> tuple[int, bool, str]:
        return ps.epic_tasks_at_once(main), ps.epic_stronger_model(main), ps.epic_phases(main)

    assert read() == (3, False, "sessions")
    write_settings(main, {"epic_tasks_at_once": 5, "epic_stronger_model": True, "epic_phases": "processes"})
    assert read() == (5, True, "processes")
    write_settings(
        main,
        {"epic_tasks_at_once": 1, "epic_stronger_model": False, "epic_phases": "sessions"},
        "settings.local.json",
    )
    assert read() == (1, False, "sessions")


def test_how_many_runs_go_at_once(main: Path) -> None:
    """And where their tests run: the local file of a machine wins over the shared one."""
    ps = _ps()

    def read() -> tuple[int, str]:
        return ps.gate_runs_at_once(main), ps.tests_in(main)

    assert read() == (1, "machine")
    write_settings(main, {"gate_runs_at_once": 3, "tests_in": "docker"})
    assert read() == (3, "docker")
    write_settings(main, {"gate_runs_at_once": 2, "tests_in": "machine"}, "settings.local.json")
    assert read() == (2, "machine")


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json"])
@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("gate_runs_at_once", 0),
        ("tests_in", "container"),
        ("tests_in", True),
        ("epic_tasks_at_once", 0),
        ("epic_tasks_at_once", "3"),
        ("epic_tasks_at_once", 2.5),
        ("epic_tasks_at_once", True),
        ("epic_tasks_at_once", None),
        ("epic_stronger_model", "yes"),
        ("epic_stronger_model", 1),
        ("epic_phases", "process"),
        ("epic_phases", None),
        ("epic_phases", True),
    ],
)
def test_a_bad_setting_of_either_file_names_its_file(main: Path, name: str, key: str, value: object) -> None:
    ps = _ps()
    path = write_settings(main, {key: value}, name)
    with pytest.raises(ps.SettingsError) as caught:
        getattr(ps, key)(main)
    assert str(caught.value).startswith(f"{path}: {key} must be ")


@pytest.mark.parametrize("name", ["settings.json", "settings.local.json"])
@pytest.mark.parametrize(("key", "default"), [("phase_context_limit", None), ("epic_context_limit", 400000)])
def test_the_context_limit_settings(main: Path, name: str, key: str, default: int | None) -> None:
    """A number from 100000 is taken as given, ``false`` is no limit, no key is the default; anything else is refused,
    its file named."""
    ps = _ps()
    read = getattr(ps, key)
    write_settings(main, {})
    assert read(main) == default
    for value in (100000, 1000000, 2000000):
        write_settings(main, {key: value}, name)
        assert read(main) == value
    write_settings(main, {key: False}, name)
    assert read(main) is None
    for value in (99999, 600000.5, True, None, "auto", "600k"):
        path = write_settings(main, {key: value}, name)
        with pytest.raises(ps.SettingsError) as caught:
            read(main)
        assert str(caught.value).startswith(f"{path}: {key} must be ")


def test_the_local_context_limit_of_an_epic_wins(main: Path) -> None:
    ps = _ps()
    write_settings(main, {"epic_context_limit": 300000})
    write_settings(main, {"epic_context_limit": False}, "settings.local.json")
    assert ps.epic_context_limit(main) is None


# --------------------------------------------------------------------------- #
# Where a directory is in git: asked once per run
# --------------------------------------------------------------------------- #


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """The commands that ``project_settings`` starts, each run for real."""
    ps = _ps()
    real = ps.processes.run
    commands: list[list[str]] = []

    def run(cmd: list[str], **kwargs: Any) -> Any:
        commands.append(cmd)
        return real(cmd, **kwargs)

    monkeypatch.setattr(ps.processes, "run", run)
    return commands


def _asks(lookup: str, path: Path) -> Path | None:
    """The answer of ``lookup``, ``None`` when it was not found, however it says it."""
    try:
        return getattr(_ps(), lookup)(path)
    except subprocess.CalledProcessError as exc:
        assert exc.returncode == 128 and exc.stderr.startswith("fatal: ")
        return None


LOOKUPS = pytest.mark.parametrize("lookup", ["main_checkout_of", "git_common_dir", "toplevel_of"])


@LOOKUPS
def test_the_place_of_a_directory_is_asked_once(
    git_main: Path, tmp_path: Path, started: list[list[str]], monkeypatch: pytest.MonkeyPatch, lookup: str
) -> None:
    inside = git_main / "sub"
    inside.mkdir()
    link = tmp_path / "link"
    link.symlink_to(inside)
    expected = git_main.resolve() / ".git" if lookup == "git_common_dir" else git_main.resolve()
    assert _asks(lookup, inside) == expected
    monkeypatch.chdir(inside)
    assert [_asks(lookup, path) for path in (inside, link, Path("."))] == [expected] * 3
    assert len(started) == 1
    # Another directory is another question.
    assert _asks(lookup, git_main) == expected
    assert len(started) == 2


@LOOKUPS
def test_a_place_that_was_not_found_is_asked_again(
    git_main: Path, tmp_path: Path, started: list[list[str]], monkeypatch: pytest.MonkeyPatch, lookup: str
) -> None:
    later = tmp_path / "later"
    later.mkdir()
    assert _asks(lookup, later) is None
    subprocess.run(["git", "init", "-q", str(later)], check=True)
    assert _asks(lookup, later) is not None
    assert len(started) == 2
    # A directory that was there, and is gone: named, then as the current one.
    gone = git_main / "gone"
    gone.mkdir()
    assert _asks(lookup, gone) is not None
    monkeypatch.chdir(gone)
    gone.rmdir()
    assert (_asks(lookup, gone), _asks(lookup, Path("."))) == (None, None)
    assert len(started) == 5


def test_the_worktrees_are_listed_afresh(git_main: Path, tmp_path: Path) -> None:
    ps = _ps()
    git_commit_all(git_main)
    branch = subprocess.run(
        ["git", "-C", str(git_main), "branch", "--show-current"], capture_output=True, text=True, check=True
    ).stdout.strip()
    listed = [(git_main.resolve(), branch)]
    assert ps.listed_worktrees(git_main) == listed
    trees = tmp_path.resolve() / "trees"
    for name, options in (("a b", ["-b", "zz/one"]), ("detached", ["--detach"])):
        subprocess.run(["git", "-C", str(git_main), "worktree", "add", "-q", *options, str(trees / name)], check=True)
        listed.append((trees / name, "zz/one" if options[0] == "-b" else None))
        assert ps.listed_worktrees(git_main) == listed
    with pytest.raises(subprocess.CalledProcessError) as raised:
        ps.listed_worktrees(tmp_path)
    assert raised.value.returncode == 128 and "not a git repository" in raised.value.stderr
