"""``harness_select``: the harness tests a change set calls for, on sample trees.

Moved from the project's gate, testmon's part replaced by a static import
closure. Each tree is written under ``tmp_path``; the last tests read a copy
of the harness's own.
"""

from __future__ import annotations

import functools
import shutil
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_PREFIX, SAMPLE_PRODUCT
from SPHarness.tests.conftest import write_settings


@pytest.fixture
def hs() -> Any:
    import harness_select  # type: ignore[import-not-found]

    return harness_select


@pytest.fixture
def read_once(hs: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole harness is two hundred modules, and each question reads them again: in a test that asks several on one
    tree, which nothing changes meanwhile, a module is parsed, its strings and its imports read, once."""
    for name in ("_parse", "_string_constants", "_import_targets"):
        monkeypatch.setattr(hs, name, functools.cache(getattr(hs, name)))


def _put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def closure_tree(tmp_path: Path) -> Path:
    """A small ``SPHarness/scripts`` and ``SPHarness/tests`` for the closure's rule."""
    scripts = {
        "SPHarness/scripts/check_doc_drift.py": "import names\n",
        "SPHarness/scripts/runner.py": "import subprocess\nsubprocess.run(['python', 'check_doc_drift.py'])\n",
        "SPHarness/scripts/names.py": "X = 1\n",
        "SPHarness/scripts/task_names.py": "Y = 1\n",
        "SPHarness/scripts/finish_task.py": '"""Runs runner.py, says the docstring only."""\nimport task_names\n',
        "SPHarness/scripts/launchers/__init__.py": "",
        "SPHarness/scripts/launchers/sessions.py": "Z = 1\n",
        "SPHarness/scripts/launchers/claude.py": "from launchers import sessions\n",
        "SPHarness/scripts/other/sessions.py": "W = 1\n",
        "SPHarness/scripts/launch.py": "import subprocess\nsubprocess.run(['python', 'launchers/claude.py'])\n",
        "SPHarness/scripts/lonely.py": "V = 1\n",
    }
    tests = {
        "SPHarness/tests/__init__.py": "",
        "SPHarness/tests/test_gate.py": "SCRIPT = 'SPHarness/scripts/runner.py'\n",
        "SPHarness/tests/test_drift.py": "from pathlib import Path\nS = Path('x') / 'check_doc_drift.py'\n",
        "SPHarness/tests/test_names.py": "S = 'task_names.py'\n",
        "SPHarness/tests/test_docstring.py": '"""Runs runner.py."""\n# also check_doc_drift.py in a comment\nX = 1\n',
        "SPHarness/tests/test_launch.py": "S = 'launch.py'\n",
        "SPHarness/tests/test_sessions_dir.py": "from pathlib import Path\nS = Path('s') / 'launchers' / 'sessions.py'\n",
        "SPHarness/tests/test_sessions_bare.py": "S = 'sessions.py'\n",
        "SPHarness/tests/_runner.py": "SCRIPT = 'runner.py'\n",
        "SPHarness/tests/test_via_helper.py": "from SPHarness.tests._runner import SCRIPT\n",
        "SPHarness/tests/sub/__init__.py": "",
        "SPHarness/tests/sub/conftest.py": "SCRIPT = 'names.py'\n",
        "SPHarness/tests/sub/test_under_conftest.py": "X = 1\n",
        "SPHarness/tests/test_gone.py": "S = 'gone.py'\n",
        # A child process that imports the module by name.
        "SPHarness/tests/test_child_import.py": "CODE = 'import sys; from launchers import sessions; print(1)'\n",
        "SPHarness/tests/test_child_top.py": "CODE = 'import sys; import task_names'\n",
        # An import in the module's own code, in place of testmon.
        "SPHarness/tests/test_in_process.py": "def test_x():\n    import lonely\n",
        "SPHarness/tests/_imports_claude.py": "from launchers import claude\n",
        "SPHarness/tests/test_via_import_helper.py": "from SPHarness.tests import _imports_claude\n",
    }
    for rel, text in {**scripts, **tests}.items():
        _put(tmp_path, rel, text)
    return tmp_path


class TestClosure:
    """A change to a module selects the tests that run it, import it, or reach it through another script."""

    @staticmethod
    def _sel(hs: Any, root: Path, *changed: str) -> list[str]:
        return [p.removeprefix("SPHarness/tests/") for p in hs._closure_tests(list(changed), root)]

    def test_a_script_run_by_another_script(self, hs: Any, closure_tree: Path) -> None:
        """check_doc_drift.py is run by runner.py: the modules that run either are selected."""
        assert self._sel(hs, closure_tree, "SPHarness/scripts/check_doc_drift.py") == [
            "test_drift.py",
            "test_gate.py",
            "test_via_helper.py",
        ]

    def test_through_an_import(self, hs: Any, closure_tree: Path) -> None:
        """names.py is imported by check_doc_drift.py, which runner.py runs; a conftest that names it covers its
        directory."""
        assert self._sel(hs, closure_tree, "SPHarness/scripts/names.py") == [
            "sub/test_under_conftest.py",
            "test_drift.py",
            "test_gate.py",
            "test_via_helper.py",
        ]

    def test_names_py_does_not_match_task_names_py(self, hs: Any, closure_tree: Path) -> None:
        assert "test_names.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/names.py")
        assert self._sel(hs, closure_tree, "SPHarness/scripts/task_names.py") == ["test_child_top.py", "test_names.py"]

    def test_from_a_package_import_a_module_is_an_edge(self, hs: Any, closure_tree: Path) -> None:
        """``from launchers import sessions`` (launchers/claude.py) is an edge to launchers/sessions.py."""
        assert self._sel(hs, closure_tree, "SPHarness/scripts/launchers/sessions.py") == [
            "test_child_import.py",
            "test_launch.py",
            "test_sessions_dir.py",
            "test_via_import_helper.py",
        ]

    def test_a_child_process_that_imports_the_module_by_name(self, hs: Any, closure_tree: Path) -> None:
        """``import <module>`` / ``from <package> import <module>`` in a string run as a child."""
        assert "test_child_import.py" in self._sel(hs, closure_tree, "SPHarness/scripts/launchers/sessions.py")
        assert "test_child_top.py" in self._sel(hs, closure_tree, "SPHarness/scripts/task_names.py")
        assert "test_child_top.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/names.py")
        assert "test_child_import.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/other/sessions.py")

    def test_a_package_init_reaches_the_scripts_that_import_its_submodules(self, hs: Any, closure_tree: Path) -> None:
        """``import a.b`` and ``from a.b import x`` run ``a/__init__.py`` too."""
        _put(closure_tree, "SPHarness/scripts/deep.py", "from launchers.sessions import Z\n")
        _put(closure_tree, "SPHarness/scripts/dotted.py", "import launchers.sessions\n")
        _put(closure_tree, "SPHarness/tests/test_deep.py", "S = 'deep.py'\n")
        _put(closure_tree, "SPHarness/tests/test_dotted.py", "S = 'dotted.py'\n")
        selected = self._sel(hs, closure_tree, "SPHarness/scripts/launchers/__init__.py")
        assert {"test_deep.py", "test_dotted.py"} <= set(selected)

    def test_a_shared_basename_needs_its_directory(self, hs: Any, closure_tree: Path) -> None:
        """``sessions.py`` is not unique: a bare name does not select, the name with its directory does."""
        assert "test_sessions_bare.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/launchers/sessions.py")
        assert "test_sessions_dir.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/other/sessions.py")

    def test_docstrings_and_comments_do_not_count(self, hs: Any, closure_tree: Path) -> None:
        assert "test_docstring.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/check_doc_drift.py")
        # finish_task.py names runner.py in its docstring only: no edge.
        assert self._sel(hs, closure_tree, "SPHarness/scripts/runner.py") == ["test_gate.py", "test_via_helper.py"]

    def test_a_message_that_names_a_script_does_not_count(self, hs: Any, closure_tree: Path) -> None:
        """A script's string is an edge when it is a path and nothing else; a test module's, whatever it holds."""
        for name, text in {
            "says": "print('rerun: SPHarness/sph SPHarness/scripts/lonely.py --quick <paths>')\n",
            "helps": "HELP = 'The checks (lonely.py --lint).'\nLINE = f'in lonely.py {HELP}'\n",
            "runs": "PATH = 'SPHarness/scripts/lonely.py'\n",
            "joins": "import sys\nPATH = f'{sys.argv[0]}/lonely.py'\n",
            "child": "CODE = 'import sys; import lonely; print(1)'\n",
        }.items():
            _put(closure_tree, f"SPHarness/scripts/{name}.py", text)
            _put(closure_tree, f"SPHarness/tests/test_{name}.py", f"S = '{name}.py'\n")
        _put(closure_tree, "SPHarness/tests/test_shell.py", "LINE = 'cd x && python lonely.py --all'\n")
        assert self._sel(hs, closure_tree, "SPHarness/scripts/lonely.py") == [
            "test_child.py",
            "test_in_process.py",
            "test_joins.py",
            "test_runs.py",
            "test_shell.py",
        ]

    def test_a_deleted_module_matches_by_its_own_name(self, hs: Any, closure_tree: Path) -> None:
        assert self._sel(hs, closure_tree, "SPHarness/scripts/gone.py") == ["test_gone.py"]

    def test_only_the_harness_scripts_python_modules_count(self, hs: Any, closure_tree: Path) -> None:
        assert (
            self._sel(
                hs, closure_tree, "SPHarness/tests/test_gate.py", "docs/x.md", "SPHarness/scripts/agent_templates/a.j2"
            )
            == []
        )

    def test_a_test_module_that_imports_the_script_in_its_own_code(self, hs: Any, closure_tree: Path) -> None:
        """An ``import`` anywhere in the module, run in-process, replaces testmon's selection."""
        assert self._sel(hs, closure_tree, "SPHarness/scripts/lonely.py") == ["test_in_process.py"]

    def test_a_helper_that_imports_a_reached_script_passes_it_on(self, hs: Any, closure_tree: Path) -> None:
        """``_imports_claude.py`` imports launchers/claude.py, which imports sessions.py."""
        assert "test_via_import_helper.py" in self._sel(hs, closure_tree, "SPHarness/scripts/launchers/claude.py")
        assert "test_via_import_helper.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/lonely.py")

    def test_an_import_of_another_package_is_no_edge(self, hs: Any, closure_tree: Path) -> None:
        _put(
            closure_tree,
            "SPHarness/tests/test_stdlib.py",
            "import json\nfrom SPHarness.tests import _runner\nfrom . import x\n",
        )
        assert "test_stdlib.py" not in self._sel(hs, closure_tree, "SPHarness/scripts/lonely.py")

    def test_a_missing_tests_directory_selects_nothing(self, hs: Any, tmp_path: Path) -> None:
        _put(tmp_path, "SPHarness/scripts/a.py", "X = 1\n")
        assert hs._closure_tests(["SPHarness/scripts/a.py"], tmp_path) == []

    def test_an_unparsable_file_is_skipped(self, hs: Any, closure_tree: Path) -> None:
        _put(closure_tree, "SPHarness/scripts/broken.py", "def (:\n")
        _put(closure_tree, "SPHarness/tests/test_broken.py", "def (:\n")
        assert self._sel(hs, closure_tree, "SPHarness/scripts/lonely.py") == ["test_in_process.py"]


# --------------------------------------------------------------------------- #
# The selection
# --------------------------------------------------------------------------- #

GUARDS = [
    "SPHarness/tests/test_base_branch_guard.py",
    "SPHarness/tests/test_bricks.py",
    "SPHarness/tests/test_task_names.py",
]
TRACES = "SPHarness/tests/test_project_traces_project.py"


def _tree(root: Path, modules: int) -> Path:
    """``modules`` test modules under SPHarness/tests, the script guards among them."""
    for i in range(modules - len(GUARDS)):
        _put(root, f"SPHarness/tests/test_m{i}.py", "X = 1\n")
    for guard in GUARDS:
        _put(root, guard, "X = 1\n")
    _put(root, "SPHarness/tests/_helper.py", "X = 1\n")
    _put(root, "SPHarness/scripts/a.py", "X = 1\n")
    return root


def _on_harness(hs: Any, root: Path, *paths: str) -> list[str]:
    """The modules that ``paths`` select in ``root``, a copy of the harness's own tree: some, never all."""
    selection = hs.select(list(paths), root)
    assert selection.kind == hs.MODULES, selection.reason
    return selection.modules


def test_the_readers_of_a_file_are_those_of_every_place_that_covers_it(
    hs: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    places = {"H/docs/": ("a", "b"), "H/docs/x.md": ("b", "c"), "H/docs/x": ("d",), "H/README.md": ("e",)}
    monkeypatch.setattr(hs, "READERS", places)
    assert hs.readers("H/docs/x.md") == {"a", "b", "c"}
    assert hs.readers("H/docs/sub/y.md") == {"a", "b"}
    assert hs.readers("H/docs.md") is None


@pytest.mark.parametrize("path", ["SPHarness/docs/quality-gate.md", "SPHarness/install/workflows/sph-harness.yml"])
def test_a_listed_file_selects_its_readers_only(hs: Any, harness_alone: Path, path: str) -> None:
    assert _on_harness(hs, harness_alone, path) == sorted(hs.readers(path))


def test_the_list_names_files_that_exist(hs: Any, harness_alone: Path) -> None:
    """A place renamed, or a module, would leave the lists in silence."""
    for place, modules in [*hs.READERS.items(), *hs.LEFT_TO_CI.items()]:
        there = harness_alone / place
        assert there.is_dir() if place.endswith("/") else there.is_file(), place
        assert [module for module in modules if not (harness_alone / module).is_file()] == [], place


def test_an_agent_template_leaves_the_installers_to_ci(hs: Any, harness_alone: Path) -> None:
    """They render the agents on their way, and are a minute of a run: a change of a prompt does not select them. What
    they read stays listed, which every run of them checks."""
    template = "SPHarness/scripts/agent_templates/_macros.md.j2"
    installers = {
        f"SPHarness/tests/{name}.py"
        for name in (
            "test_chain",
            "test_adopt",
            "test_adoption",
            "test_check_project",
            "test_harness_env",
            "test_installation_project",
            "test_setup_checkout",
            "test_update_harness",
        )
    }
    selected = _on_harness(hs, harness_alone, template)
    assert "SPHarness/tests/test_render_agents.py" in selected
    assert installers.isdisjoint(selected)
    assert hs.left_to_ci(template) == installers
    assert hs.left_to_ci("SPHarness/docs/rules.md") == set()


@pytest.mark.real_paths
@pytest.mark.parametrize("shipped", [[], ["SPHarness/"]])
@pytest.mark.parametrize(
    "path",
    ["SPHarness/scripts/worktree-setup.sh", "SPHarness/pytest.ini", "SPHarness/docs/gone.md", "SPHarness"],
)
def test_what_the_list_does_not_know_selects_all(hs: Any, tmp_path: Path, path: str, shipped: list[str]) -> None:
    """A file in no place, a deleted page, and the harness as a submodule — where the setting
    ships the harness too."""
    root = _tree(tmp_path, 12)
    for there in ("SPHarness/scripts/worktree-setup.sh", "SPHarness/pytest.ini", "SPHarness/docs/overview.md"):
        _put(root, there, "X\n")
    write_settings(root, {"paths": {"shipped": shipped}})
    selection = hs.select(["SPHarness/docs/overview.md", path], root)
    assert (selection.kind, selection.modules) == (hs.ALL, [])
    assert f"{path} " in selection.reason


# The project checks: every form of the mark that the guard allows, and what is none.
MARKED = {
    "SPHarness/tests/test_one_project.py": "import pytest\npytestmark = pytest.mark.project_check\n",
    "SPHarness/tests/docs/test_two_project.py": (
        "import pytest\npytestmark = [pytest.mark.slow, pytest.mark.project_check]\n"
    ),
}


def _project_tree(root: Path) -> Path:
    """A tree with the modules of :data:`MARKED`, and one that only speaks of the mark."""
    _tree(root, 12)
    for module, text in MARKED.items():
        _put(root, module, text)
    _put(root, "SPHarness/tests/test_speaks.py", "MARK = 'pytestmark = pytest.mark.project_check'\n")
    return root


@pytest.mark.parametrize(
    "path",
    [
        "scripts/build.sh",
        ".claude/commands/implement-task.md",
        ".claude/settings.json",
        ".sph/settings.json",
        "docs/project/rules.md",
        "CLAUDE.md",
        "build.cfg",
    ],
)
def test_a_project_file_selects_the_project_checks(hs: Any, tmp_path: Path, path: str) -> None:
    selection = hs.select([path], _project_tree(tmp_path))
    assert (selection.kind, selection.modules) == (hs.MODULES, sorted(MARKED))
    assert "project" in selection.reason


@pytest.mark.real_paths
@pytest.mark.many_files("a copy of all the harness, whose files are selected")
def test_a_workflow_and_its_copy_select_its_readers_and_the_project_checks(
    hs: Any, harness_alone: Path, tmp_path: Path, read_once: None
) -> None:
    """What ``sync_project.py`` writes changes with its original."""
    shutil.copytree(harness_alone, tmp_path, dirs_exist_ok=True)
    write_settings(tmp_path, {"paths": {"factory": [".github/"]}})
    original, copy = "SPHarness/install/workflows/sph-harness.yml", ".github/workflows/sph-harness.yml"
    checks = _on_harness(hs, tmp_path, copy)
    assert "SPHarness/tests/test_installation_project.py" in checks
    assert "SPHarness/tests/test_github_workflows.py" not in checks
    assert _on_harness(hs, tmp_path, original, copy) == sorted({*hs.readers(original), *checks})


CODE_DOC = "docs/product/concepts/x.md"


def _code_doc_tree(hs: Any, root: Path) -> Path:
    """A tree whose modules are the script guards, the ones that read the code docs, and enough others."""
    _tree(root, 16)
    for module in hs.CODE_DOC_TESTS:
        _put(root, module, "X = 1\n")
    return root


def test_a_changed_code_doc_selects_the_modules_that_read_the_code_docs(hs: Any, tmp_path: Path) -> None:
    """A product task's change set, its doc and its story included."""
    paths = [
        CODE_DOC,
        f"{SAMPLE_PRODUCT}/module.py",
        "tests/test_thing.py",
        f"docs/stories/{SAMPLE_PREFIX}-12.story.md",
    ]
    selection = hs.select(paths, _code_doc_tree(hs, tmp_path))
    assert (selection.kind, selection.modules) == (hs.MODULES, sorted(hs.CODE_DOC_TESTS))
    assert "code docs" in selection.reason
    assert "harness files" not in selection.reason


def test_a_code_doc_and_a_script_select_both_sets(hs: Any, tmp_path: Path) -> None:
    selection = hs.select([CODE_DOC, "SPHarness/scripts/a.py"], _code_doc_tree(hs, tmp_path))
    assert (selection.kind, selection.modules) == (hs.MODULES, sorted([*hs.CODE_DOC_TESTS, *GUARDS]))
    assert "code docs" in selection.reason
    assert "changed harness files" in selection.reason


def test_a_script_alone_gives_a_reason_without_the_code_docs(hs: Any, tmp_path: Path) -> None:
    selection = hs.select(["SPHarness/scripts/a.py"], _code_doc_tree(hs, tmp_path))
    assert selection.reason == "the tests of the changed harness files"


def test_a_code_doc_and_a_factory_file_select_both_sets(hs: Any, tmp_path: Path) -> None:
    root = _project_tree(_code_doc_tree(hs, tmp_path))
    assert hs.select([CODE_DOC, "CLAUDE.md"], root).modules == sorted([*hs.CODE_DOC_TESTS, *MARKED])


def test_an_unknown_change_set_selects_all(hs: Any, tmp_path: Path) -> None:
    selection = hs.select(None, tmp_path)
    assert selection.kind == hs.ALL
    assert selection.reason == "the change set could not be computed"


def test_the_package_init_selects_all(hs: Any, tmp_path: Path) -> None:
    """Every harness run imports the ``SPHarness`` package."""
    selection = hs.select(["SPHarness/__init__.py"], _tree(tmp_path, 8))
    assert selection.kind == hs.ALL
    assert "SPHarness/__init__.py" in selection.reason


def test_below_half_gives_the_modules(hs: Any, tmp_path: Path) -> None:
    """3 of 7 modules → those modules."""
    selection = hs.select(["SPHarness/scripts/a.py"], _tree(tmp_path, 7))
    assert (selection.kind, selection.modules) == (hs.MODULES, GUARDS)
    assert selection.reason


def test_exactly_half_gives_all(hs: Any, tmp_path: Path) -> None:
    """3 of 6 modules → all of SPHarness/tests."""
    selection = hs.select(["SPHarness/scripts/a.py"], _tree(tmp_path, 6))
    assert selection.kind == hs.ALL
    assert selection.reason == "3 of 6 test modules selected: half or more"


def test_guard_modules_count_once(hs: Any, tmp_path: Path) -> None:
    root = _tree(tmp_path, 9)
    _put(root, "SPHarness/tests/test_task_names.py", "S = 'a.py'\n")
    assert hs.select(["SPHarness/scripts/a.py"], root).modules == GUARDS


def test_a_missing_guard_module_is_not_selected(hs: Any, tmp_path: Path) -> None:
    root = _tree(tmp_path, 9)
    (root / "SPHarness/tests/test_base_branch_guard.py").unlink()
    assert hs.select(["SPHarness/scripts/a.py"], root).modules == GUARDS[1:]


def test_a_changed_python_file_of_the_harness_selects_the_check_of_the_traces(hs: Any, tmp_path: Path) -> None:
    """It reads the harness's files as text (moved from the gate's extra tests)."""
    root = _tree(tmp_path, 12)
    _put(root, TRACES, "X = 1\n")
    assert TRACES in hs.select(["SPHarness/scripts/a.py"], root).modules
    assert TRACES in hs.select(["SPHarness/tests/test_m0.py"], root).modules


def test_a_changed_test_module_selects_itself_and_the_guards_that_read_the_modules(hs: Any, tmp_path: Path) -> None:
    """The module itself, and the project-check guard, which reads the modules as text."""
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/test_project_check_guard.py", "X = 1\n")
    assert hs.select(["SPHarness/tests/test_m0.py"], root).modules == [
        "SPHarness/tests/test_m0.py",
        "SPHarness/tests/test_project_check_guard.py",
    ]


def test_a_deleted_test_module_selects_the_guards_only(hs: Any, tmp_path: Path) -> None:
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/test_project_check_guard.py", "X = 1\n")
    assert hs.select(["SPHarness/tests/test_gone.py"], root).modules == ["SPHarness/tests/test_project_check_guard.py"]


def test_a_changed_helper_selects_its_importers_through_the_helpers(hs: Any, tmp_path: Path) -> None:
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/_base.py", "X = 1\n")
    _put(root, "SPHarness/tests/_mid.py", "from SPHarness.tests._base import X\n")
    _put(root, "SPHarness/tests/test_direct.py", "from SPHarness.tests import _base\n")
    _put(root, "SPHarness/tests/test_through.py", "from SPHarness.tests._mid import X\n")
    _put(root, "SPHarness/tests/test_other.py", "from SPHarness.tests._helper import X\n")
    assert hs.select(["SPHarness/tests/_base.py"], root).modules == [
        "SPHarness/tests/test_direct.py",
        "SPHarness/tests/test_through.py",
    ]


def test_a_changed_test_module_selects_the_test_modules_that_import_it(hs: Any, tmp_path: Path) -> None:
    """A test module imported by another passes the selection on, as a helper does."""
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/test_base.py", "X = 1\n")
    _put(root, "SPHarness/tests/test_user.py", "from SPHarness.tests.test_base import X\n")
    _put(root, "SPHarness/tests/_mid.py", "from SPHarness.tests import test_user\n")
    _put(root, "SPHarness/tests/test_far.py", "from SPHarness.tests._mid import test_user\n")
    assert hs.select(["SPHarness/tests/test_base.py"], root).modules == [
        "SPHarness/tests/test_base.py",
        "SPHarness/tests/test_far.py",
        "SPHarness/tests/test_user.py",
    ]


def test_a_script_reaches_the_test_modules_that_import_its_test_module(hs: Any, tmp_path: Path) -> None:
    """A marked module may reach a script only through its unmarked twin."""
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/scripts/lanes.py", "L = 1\n")
    _put(root, "SPHarness/tests/test_lanes.py", "import lanes\n")
    _put(root, "SPHarness/tests/test_lanes_project.py", "from SPHarness.tests.test_lanes import lanes\n")
    assert hs.select(["SPHarness/scripts/lanes.py"], root).modules == sorted(
        [*GUARDS, "SPHarness/tests/test_lanes.py", "SPHarness/tests/test_lanes_project.py"]
    )


def test_a_deleted_script_still_imported_selects_its_importers(hs: Any, tmp_path: Path) -> None:
    """The import of a module the change set deletes is matched by the change set's path."""
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/test_stale.py", "def test_x():\n    import gone_script\n")
    _put(root, "SPHarness/scripts/user.py", "from launchers import gone_module\n")
    _put(root, "SPHarness/tests/test_user_script.py", "import user\n")
    assert hs.select(["SPHarness/scripts/gone_script.py"], root).modules == sorted(
        [*GUARDS, "SPHarness/tests/test_stale.py"]
    )
    assert (
        "SPHarness/tests/test_user_script.py" in hs.select(["SPHarness/scripts/launchers/gone_module.py"], root).modules
    )


def test_a_deleted_helper_still_imported_selects_its_importers(hs: Any, tmp_path: Path) -> None:
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/test_stale.py", "from SPHarness.tests._gone import X\n")
    assert hs.select(["SPHarness/tests/_gone.py"], root).modules == ["SPHarness/tests/test_stale.py"]


def test_a_changed_conftest_selects_the_modules_below_it(hs: Any, tmp_path: Path) -> None:
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/sub/conftest.py", "X = 1\n")
    _put(root, "SPHarness/tests/sub/test_a.py", "X = 1\n")
    _put(root, "SPHarness/tests/sub/deeper/test_b.py", "X = 1\n")
    assert hs.select(["SPHarness/tests/sub/conftest.py"], root).modules == [
        "SPHarness/tests/sub/deeper/test_b.py",
        "SPHarness/tests/sub/test_a.py",
    ]


def test_a_changed_package_init_under_the_tests_selects_the_modules_below_it(hs: Any, tmp_path: Path) -> None:
    """Python runs a package's ``__init__.py`` before any module below it."""
    root = _tree(tmp_path, 12)
    _put(root, "SPHarness/tests/sub/__init__.py", "")
    _put(root, "SPHarness/tests/sub/test_a.py", "X = 1\n")
    assert hs.select(["SPHarness/tests/sub/__init__.py"], root).modules == ["SPHarness/tests/sub/test_a.py"]


@pytest.mark.parametrize(
    "paths",
    [
        ["tests/test_thing.py", "README.md"],
        [f"{SAMPLE_PRODUCT}/messages.json"],
        [f"{SAMPLE_PRODUCT}/module.py"],
        ["README.md"],
        [f"docs/stories/{SAMPLE_PREFIX}-12.story.md"],
        # A factory Python file outside the harness adds no module.
        ["scripts/build-step.py"],
        ["scripts/gate.py", "tests/test_gate.py"],
        [],
    ],
    ids=lambda paths: paths[0] if paths else "empty",
)
def test_a_change_the_harness_tests_do_not_read_selects_nothing(hs: Any, tmp_path: Path, paths: list[str]) -> None:
    selection = hs.select(paths, _tree(tmp_path, 6))
    assert (selection.kind, selection.modules) == (hs.NONE, [])


def test_a_tree_without_tests_selects_nothing_for_a_script(hs: Any, tmp_path: Path) -> None:
    _put(tmp_path, "SPHarness/scripts/a.py", "X = 1\n")
    assert hs.select(["SPHarness/scripts/a.py"], tmp_path).kind == hs.NONE


def test_the_guard_lists_name_test_modules(hs: Any) -> None:
    for module in (*hs.SCRIPT_GUARD_TESTS, *hs.HARNESS_GUARD_TESTS, *hs.CODE_DOC_TESTS, hs.TRACES_TESTS):
        assert module.startswith("SPHarness/tests/")
        assert Path(module).name.startswith("test_") and module.endswith(".py")


def test_the_caller_guard_is_a_text_guard_of_scripts_and_tests(hs: Any) -> None:
    """``test_verify_project.py`` reads the scripts and the harness tests as text; the module of
    the bricks reads the scripts alone."""
    guard = "SPHarness/tests/test_verify_project.py"
    assert guard in hs.SCRIPT_GUARD_TESTS
    assert guard in hs.HARNESS_GUARD_TESTS
    assert "SPHarness/tests/test_bricks.py" in hs.SCRIPT_GUARD_TESTS


def test_the_check_of_the_wording_is_a_text_guard_of_the_tests(hs: Any, harness_alone: Path) -> None:
    """``test_no_copied_wording.py`` reads every harness test as text."""
    check = "SPHarness/tests/test_no_copied_wording.py"
    assert (harness_alone / check).is_file()
    assert check in hs.HARNESS_GUARD_TESTS


def test_the_check_of_the_citations_is_a_text_guard_of_scripts_and_tests(hs: Any, harness_alone: Path) -> None:
    """``test_no_past_task.py`` reads every file of the harness as text."""
    check = "SPHarness/tests/test_no_past_task.py"
    assert (harness_alone / check).is_file()
    assert check in hs.SCRIPT_GUARD_TESTS
    assert check in hs.HARNESS_GUARD_TESTS


@pytest.mark.real_paths
def test_the_paths_of_the_tree_decide_what_is_factory(hs: Any, tmp_path: Path) -> None:
    """Two trees whose settings differ, one changed file."""
    selected = {}
    for listed in ("factory", "product"):
        root = _project_tree(tmp_path / listed)
        write_settings(root, {"paths": {listed: ["ci/"]}})
        selected[listed] = hs.select(["ci/build.sh"], root).modules
    assert selected == {"factory": sorted(MARKED), "product": []}


@pytest.mark.real_paths
@pytest.mark.parametrize("path", ["SPHarness/docs/overview.md", "SPHarness/scripts/agent_templates/x.md.j2"])
@pytest.mark.parametrize("shipped", [[], ["SPHarness/"]])
def test_a_harness_file_read_as_text_selects_its_readers_whatever_its_class(
    hs: Any, tmp_path: Path, path: str, shipped: list[str]
) -> None:
    """The harness tests read the harness's pages and templates as text, where the setting ships the harness too."""
    readers = sorted(hs.readers(path))
    root = _tree(tmp_path, 2 * len(readers) + len(GUARDS))
    for rel in (path, *readers):
        _put(root, rel, "X = 1\n")
    write_settings(root, {"paths": {"shipped": shipped}})
    selection = hs.select([path], root)
    assert (selection.kind, selection.modules) == (hs.MODULES, readers)


# --------------------------------------------------------------------------- #
# The harness's own tree: the edges the sample trees cannot pin
# --------------------------------------------------------------------------- #


def test_what_the_harness_s_own_files_select(hs: Any, harness_alone: Path, read_once: None) -> None:
    root = harness_alone
    # A script-to-script edge: verify.py runs the checker.
    runners = hs._closure_tests(["SPHarness/scripts/verify.py"], root)
    assert runners
    assert set(runners) <= set(hs._closure_tests(["SPHarness/scripts/check_doc_drift.py"], root))
    # The messages of other scripts name verify.py, and nearly every test reaches those scripts: never all the modules.
    assert "SPHarness/tests/test_verify.py" in _on_harness(hs, root, "SPHarness/scripts/verify.py")
    # A page and a script select both sets.
    page, script = "SPHarness/docs/quality-gate.md", "SPHarness/scripts/run_reviewers.py"
    both, of_the_script = _on_harness(hs, root, page, script), _on_harness(hs, root, script)
    assert both == sorted({*hs.readers(page), *of_the_script})
    assert set(of_the_script) < set(both)
    # test_render_agents_project.py reaches ``render_agents`` only through test_render_agents.py.
    project = "SPHarness/tests/test_render_agents_project.py"
    assert project in hs._closure_tests(["SPHarness/scripts/render_agents.py"], root)
    assert project in hs._changed_tests(["SPHarness/tests/test_render_agents.py"], root)
    # A test module selects itself and the guards.
    selected = _on_harness(hs, root, "SPHarness/tests/test_targets.py")
    assert set(selected) == {"SPHarness/tests/test_targets.py", *hs.HARNESS_GUARD_TESTS, hs.TRACES_TESTS}


def test_the_project_checks_are_the_marked_modules(hs: Any, tmp_path: Path) -> None:
    assert hs.project_checks(_project_tree(tmp_path)) == sorted(MARKED)


def test_the_guard_lists_name_the_modules_that_scan_the_files(hs: Any, harness_alone: Path) -> None:
    """The modules that read every script, or every test module, as text are where the lists point (the main
    guard ``test_only_a_main_stops`` is in test_task_names.py)."""
    scripts = "".join((harness_alone / path).read_text(encoding="utf-8") for path in hs.SCRIPT_GUARD_TESTS)
    for scan in (
        "def test_a_script_takes_its_names_and_never_the_prefix",
        "def test_only_a_main_stops",
        "def test_the_tree_names_no_base_branch",
        "def test_the_bricks_place_has_two_homes",
        "def test_one_module_says_how_python_is_started",
        "def test_a_script_writes_its_files_with_atomic_write",
    ):
        assert scan in scripts, scan
    modules = "".join((harness_alone / path).read_text(encoding="utf-8") for path in hs.HARNESS_GUARD_TESTS)
    assert "rglob" in modules
    assert (harness_alone / hs.TRACES_TESTS).is_file()
