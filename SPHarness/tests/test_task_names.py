"""Tests for ``SPHarness/scripts/task_names.py``: the one module that builds every task name.

``TaskNames`` built with another prefix gives every name with that
prefix, and reads back only names of its own prefix. No other
script reads the prefix; that no file of the harness writes it is the check of the project's traces
(``SPHarness/tests/test_project_traces_project.py``).
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_NAMES
from SPHarness.tests.conftest import git_commit_all, write_settings
from SPHarness.tests.test_project_settings import BAD_PREFIXES, GOOD_PREFIXES


def leaked_prefixes(text: str) -> list[str]:
    """Every standalone occurrence in ``text`` of the sample's prefix."""
    return SAMPLE_NAMES.standalone_prefix().findall(text)


def _tn() -> Any:
    import task_names  # type: ignore[import-not-found]

    return task_names


# --------------------------------------------------------------------------- #
# The names, built
# --------------------------------------------------------------------------- #


def test_every_name_is_built_from_the_prefix() -> None:
    """The conftest answers the sample's names."""
    names = _tn().names()
    assert names.prefix == "SMP"
    assert names.branch(519) == "SMP_519"
    assert names.ref(519) == "SMP-519"
    assert names.story_path(519) == "docs/stories/SMP-519.story.md"
    assert names.ledger_path(519) == "docs/stories/SMP-519.review_ledger.json"
    assert names.plan_review_path(519) == "docs/stories/SMP-519.plan-review.md"
    assert names.review_dir(519) == ".sph/review/SMP-519"
    assert names.subject(519, "a title") == "SMP-519: a title"
    assert names.session_name(519, "sph-plan", "week menu") == "SMP_519 sph-plan week menu"
    assert names.sessions_record(519) == "SMP_519.json"
    assert names.followup_opening(519) == "Follow-up of SMP-519"
    assert names.branch_glob() == "SMP_*"


def test_another_prefix_gives_every_name_with_it() -> None:
    names = _tn().TaskNames("ZZ")
    built = [
        names.branch(7),
        names.ref(7),
        names.story_path(7),
        names.ledger_path(7),
        names.plan_review_path(7),
        names.review_dir(7),
        names.subject(7, "x"),
        names.session_name(7, "sph-plan", "short"),
        names.sessions_record(7),
        names.followup_opening(7),
        names.branch_glob(),
    ]
    assert all("ZZ" in name for name in built)
    assert [name for name in built if leaked_prefixes(name)] == []
    assert names.branch(7) == "ZZ_7"
    assert names.story_path(7) == "docs/stories/ZZ-7.story.md"


def test_task_names_loads_only_re() -> None:
    """The session guard imports it before its cheap checks, on every shell command: no heavy import."""
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1]); import task_names; "
        "print(sorted(m for m in ('dataclasses', 'inspect', 'typing') if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-c", probe, str(HARNESS_SCRIPTS)], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


# --------------------------------------------------------------------------- #
# The names, read back
# --------------------------------------------------------------------------- #


def test_another_prefix_reads_back_its_own_names_only() -> None:
    names = _tn().TaskNames("ZZ")
    assert names.issue_from_branch("ZZ_7") == 7
    assert names.issue_from_branch("SMP_7") is None
    assert names.issue_from_dir("ZZ_7") == 7
    assert names.issue_from_dir("SMP_7") is None
    assert names.parse_session("ZZ_7 sph-plan short") == (7, "sph-plan")
    assert names.parse_session("SMP_7 sph-plan short") is None


@pytest.mark.parametrize("name", ["SMP_519", "SMP_007"])
def test_a_branch_gives_its_issue(name: str) -> None:
    assert _tn().names().issue_from_branch(name) == int(name[4:])
    assert _tn().names().issue_from_dir(name) == int(name[4:])


@pytest.mark.parametrize(
    "name",
    [
        "SMP_369_1",
        "SMP_",
        "SMP_٣",
        "SMP_" + "9" * 5000,
        "trunk",
        "SMP-7",
        "smp_7",
        "SMP_7 ",
    ],
)
def test_a_name_that_is_not_a_task_gives_none(name: str) -> None:
    names = _tn().names()
    assert names.issue_from_branch(name) is None
    assert names.issue_from_dir(name) is None
    assert names.parse_session(name + " sph-plan x") is None


@pytest.mark.parametrize(
    ("name", "parsed"),
    [
        ("SMP_466 sph-plan import recipes", (466, "sph-plan")),
        ("SMP_466 sph-implem", (466, "sph-implem")),
    ],
)
def test_a_session_name_gives_its_issue_and_phase_word(name: str, parsed: tuple[int, str]) -> None:
    assert _tn().names().parse_session(name) == parsed


@pytest.mark.parametrize(
    "name",
    ["SMP_466", "SMP_466x sph-plan", "my SMP_466 sph-plan"],
)
def test_a_session_name_that_is_not_a_tasks_gives_none(name: str) -> None:
    assert _tn().names().parse_session(name) is None


# --------------------------------------------------------------------------- #
# The prefix's patterns, for the check of the traces
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("zZ", "zZ"),
        ("ZZ_SESSIONS_DIR", "ZZ"),
        ("a.ZZ/b", "ZZ"),
        ("ZZTop", None),
        ("aZZ", None),
    ],
)
def test_prefix_in_finds_the_standalone_prefix_in_any_case(text: str, found: str | None) -> None:
    """A term that holds the prefix would count its occurrences twice."""
    assert _tn().TaskNames("ZZ").prefix_in(text) == found


def test_prefix_in_is_ascii_case_only() -> None:
    """The Kelvin sign lowers to ``k``; the ASCII matching of the check of the traces never takes it for one."""
    assert _tn().TaskNames("KS").prefix_in("\u212aS") is None


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("ZZ_17 and ZZ-17.story.md", ["ZZ", "ZZ"]),
        ("ZZTop zz aZZ ZZ9", []),
    ],
)
def test_standalone_prefix_is_this_prefix_only(text: str, found: list[str]) -> None:
    assert _tn().TaskNames("ZZ").standalone_prefix().findall(text) == found


# --------------------------------------------------------------------------- #
# No other script reads the prefix
# --------------------------------------------------------------------------- #


def prefix_reads(source: str) -> list[int]:
    """The lines of ``source`` that read a ``.prefix``, but for ``sys.prefix``."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Attribute)
        and node.attr == "prefix"
        and not (isinstance(node.value, ast.Name) and node.value.id == "sys")
    ]


def test_a_script_takes_its_names_and_never_the_prefix() -> None:
    """But for the module that builds the names, and the renderer, which hands the prefix to the templates."""
    scripts = [
        path for path in sorted(HARNESS_SCRIPTS.rglob("*.py")) if path.name not in ("task_names.py", "render_agents.py")
    ]
    assert scripts
    reads = [f"{path.name}:{line}" for path in scripts for line in prefix_reads(path.read_text(encoding="utf-8"))]
    assert reads == []


@pytest.mark.parametrize(
    ("source", "lines"),
    [
        ("x = 1\ny = names.prefix", [2]),
        ("x = task_names.names().prefix", [1]),
        ("x = sys.prefix", []),
        ("prefix = 1", []),
    ],
)
def test_a_read_of_the_prefix_is_seen(source: str, lines: list[int]) -> None:
    assert prefix_reads(source) == lines


# --------------------------------------------------------------------------- #
# The names of a project, with the real read
# --------------------------------------------------------------------------- #


def _ps() -> Any:
    import project_settings  # type: ignore[import-not-found]

    return project_settings


def _nowhere(directory: Path) -> str:
    """What ``task_names.names`` says of a directory in no repository."""
    return f"{directory}: in no git repository: the prefix of the task names is read from a repository's settings"


def _no_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_call(cmd: Any, *_a: Any, **_k: Any) -> Any:
        raise AssertionError(f"a command ran: {cmd}")

    monkeypatch.setattr(subprocess, "run", no_call)


@pytest.fixture
def zz_repo(git_main: Path) -> Path:
    """A real main checkout whose settings say ``ZZ``."""
    write_settings(git_main, {"project_prefix": "ZZ"})
    return git_main


@pytest.mark.real_task_names
@pytest.mark.parametrize(
    "content", [pytest.param(None, id="None-main"), pytest.param({"worktrees_dir": "../wt"}, id="content1-main")]
)
def test_no_file_or_no_key_stops(git_main: Path, content: Any, capsys: pytest.CaptureFixture[str]) -> None:
    """The prefix is required; the stop names the tracked file and the setting."""
    if content is not None:
        write_settings(git_main, content)
    tracked = git_main.resolve() / ".sph" / "settings.json"
    with pytest.raises(SystemExit) as exc:
        _tn().require_names(main=git_main.resolve())
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out) == {
        "error": "bad project settings",
        "detail": f"{tracked}: project_prefix is missing: it is required, the prefix of the task names",
    }
    assert _tn()._project is None


@pytest.mark.real_task_names
def test_a_worktree_reads_its_main_checkout(zz_repo: Path) -> None:
    git_commit_all(zz_repo)
    work = zz_repo.parent / "ZZ_7"
    subprocess.run(["git", "-C", str(zz_repo), "worktree", "add", "-q", "-b", "ZZ_7", str(work)], check=True)
    write_settings(work, {"project_prefix": "YY"})
    assert _tn().names(work).prefix == "ZZ"
    assert _tn().names(work).branch(7) == "ZZ_7"


@pytest.mark.real_task_names
def test_main_runs_no_git_command(zz_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_git(monkeypatch)
    assert _tn().names(main=zz_repo).prefix == "ZZ"


@pytest.mark.real_task_names
def test_a_directory_in_no_repository_stops(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Outside any repository there is nothing true to answer."""
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(SystemExit) as exc:
        _tn().require_names(plain)
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out) == {"error": "bad project settings", "detail": _nowhere(plain)}


def _gone_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = tmp_path / "gone-cwd"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()


@pytest.mark.real_task_names
def test_a_first_call_from_a_gone_directory_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gone_cwd(tmp_path, monkeypatch)
    with pytest.raises(_ps().DirectoryNotFound) as exc:
        _tn().names()
    assert "current directory" in str(exc.value)


@pytest.mark.real_task_names
def test_the_processs_project_survives_a_gone_directory(
    zz_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _tn().names(zz_repo).prefix == "ZZ"
    _gone_cwd(tmp_path, monkeypatch)
    assert _tn().names().prefix == "ZZ"


@pytest.mark.real_task_names
def test_the_processs_project_stays_the_first_one(zz_repo: Path, tmp_path: Path) -> None:
    """A first call outside any repository sets nothing; a later project replaces no first one."""
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(_ps().SettingsError):
        _tn().names(plain)
    write_settings(plain, {"project_prefix": "YY"})
    assert _tn().names(zz_repo).prefix == "ZZ"
    assert _tn().names(main=plain).prefix == "YY"
    assert _tn().names().prefix == "ZZ"


@pytest.mark.parametrize("value", GOOD_PREFIXES)
def test_every_valid_prefix_is_a_task_dir_shape(value: str) -> None:
    assert _tn().is_task_dir_shape(f"{value}_7")
    assert _ps()._PREFIX.fullmatch(value)


@pytest.mark.parametrize("value", [value for value in BAD_PREFIXES if isinstance(value, str)])
def test_every_rejected_prefix_is_no_task_dir_shape(value: str) -> None:
    assert not _tn().is_task_dir_shape(f"{value}_7")


@pytest.mark.parametrize("name", ["SMP_", "SMP_7_1", "SMP-7", "sample-project", "SMP_٣"])
def test_other_names_are_no_task_dir_shape(name: str) -> None:
    assert not _tn().is_task_dir_shape(name)


# --------------------------------------------------------------------------- #
# require_names stops, and only a main calls it
# --------------------------------------------------------------------------- #


@pytest.mark.real_task_names
def test_require_names_stops_on_bad_settings(git_main: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = write_settings(git_main, {"project_prefix": "7x"})
    with pytest.raises(SystemExit) as exc:
        _tn().require_names(main=git_main)
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    data = json.loads(out)
    assert data["error"] == "bad project settings"
    assert data["detail"].startswith(str(path))
    assert out == json.dumps(data, indent=2) + "\n"
    assert err == f"error: bad project settings: {data['detail']}\n"


@pytest.mark.real_task_names
def test_require_names_stops_on_a_missing_directory(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        _tn().require_names(tmp_path / "gone")
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    assert json.loads(out)["error"] == "directory not found"
    assert str(tmp_path / "gone") in json.loads(out)["detail"]
    assert err.startswith("error: directory not found: ")


STOPPERS = ("require_names", "require_setting", "require_classes")


def require_names_offences(path: Path) -> list[str]:
    """The calls of ``require_names``, ``require_setting`` or ``require_classes`` in ``path`` that are not in a function
    named ``main``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offences: list[str] = []

    def visit(node: ast.AST, function: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
                visit(child, getattr(child, "name", "<lambda>"))
                continue
            if isinstance(child, ast.Call):
                func = child.func
                called = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
                if called in STOPPERS and function != "main":
                    offences.append(f"{path.name}:{child.lineno}: {called} called in {function or 'the module'}")
            visit(child, function)

    visit(tree, None)
    return offences


def test_only_a_main_stops() -> None:
    """Only a script's ``main`` prints the bad-settings error and exits."""
    scripts = sorted(HARNESS_SCRIPTS.rglob("*.py"))
    assert [line for path in scripts for line in require_names_offences(path)] == []
    assert any("require_names(" in path.read_text(encoding="utf-8") for path in scripts if path.name != "task_names.py")
    assert any(
        "require_setting(" in path.read_text(encoding="utf-8") for path in scripts if path.name != "task_base.py"
    )


@pytest.mark.parametrize(
    ("source", "offends"),
    [
        ("def main():\n    task_names.require_names()", False),
        ("def helper():\n    task_names.require_names()", True),
        ("task_names.require_names()", True),
        ("def main():\n    def inner():\n        require_names()", True),
        ("def helper():\n    task_names.names()", False),
        ("def helper():\n    task_base.require_setting(m, n)", True),
        ("def helper():\n    targets.require_classes(t)", True),
    ],
)
def test_the_main_guard_sees_what_it_must(tmp_path: Path, source: str, offends: bool) -> None:
    path = tmp_path / "some_script.py"
    path.write_text(source + "\n", encoding="utf-8")
    assert bool(require_names_offences(path)) is offends


# --------------------------------------------------------------------------- #
# Which main checkout, and which stop
# --------------------------------------------------------------------------- #


@pytest.mark.real_task_names
def test_every_reader_takes_the_main_checkout_git_lists(tmp_path: Path, git_main: Path) -> None:
    """The main checkout is the first worktree git lists, as the setup and the finish find it, not the
    parent of the git common dir. In a --separate-git-dir layout git lists the git directory itself."""
    project = tmp_path / "proj"
    (tmp_path / "elsewhere").mkdir()
    git_dir = tmp_path / "elsewhere" / "x.git"
    subprocess.run(["git", "init", "-q", f"--separate-git-dir={git_dir}", str(project)], check=True)
    (project / "sub").mkdir()
    listed = (
        subprocess.run(
            ["git", "-C", str(project), "worktree", "list", "--porcelain"], capture_output=True, text=True, check=True
        )
        .stdout.splitlines()[0]
        .removeprefix("worktree ")
    )
    assert _ps().main_checkout_of(project / "sub") == Path(listed).resolve() == git_dir.resolve()
    write_settings(git_dir, {"project_prefix": "ZZ"})
    assert _tn().names(project / "sub").prefix == "ZZ"
    assert _tn().names(main=Path(listed)).prefix == "ZZ"


@pytest.mark.real_task_names
def test_an_empty_path_is_the_current_directory(zz_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty path is ".", as ``Path("")`` is: not a directory that does not exist."""
    monkeypatch.chdir(zz_repo)
    assert _tn().names("").prefix == "ZZ"
    assert _tn().names(main="").prefix == "ZZ"


def test_a_stop_is_printed_as_any_answer(capsys: pytest.CaptureFixture[str]) -> None:
    import task_names  # type: ignore[import-not-found]

    assert task_names.stop_with("bad project settings", "le préfixe — absent").code == 2
    assert '"detail": "le préfixe — absent"' in capsys.readouterr().out
