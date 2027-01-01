"""The test verbs of ``scripts/project/verify.sh``: this repository's tests, never the harness's.

They run in a copy of the brick, beside a harness whose one test fails and a test of the project that passes: the
brick run on this repository would run this very file again. The copy is in no repository, so its tests always run on
this machine.
"""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest
from conftest import ROOT, run, trap_python

BRICK = "scripts/project/verify.sh"
IMPACTED = "scripts/impacted_tests.py"


@pytest.fixture(name="tree")
def tree_fixture(tmp_path: Path) -> Path:
    (tmp_path / "scripts" / "project").mkdir(parents=True)
    shutil.copy(ROOT / BRICK, tmp_path / BRICK)
    shutil.copy(ROOT / IMPACTED, tmp_path / IMPACTED)
    # The script that runs the tests, and its siblings.
    (tmp_path / "SPHarness" / "scripts").mkdir(parents=True)
    for script in (ROOT / "SPHarness" / "scripts").glob("*.py"):
        shutil.copy(script, tmp_path / "SPHarness" / "scripts")
    (tmp_path / ".sph").mkdir()
    (tmp_path / ".sph" / "venv").symlink_to((ROOT / ".sph" / "venv").resolve())
    (tmp_path / "scripts" / "tests").mkdir()
    (tmp_path / "scripts" / "tests" / "test_project.py").write_text("def test_project():\n    pass\n", encoding="utf-8")
    (tmp_path / "SPHarness" / "tests").mkdir()
    (tmp_path / "SPHarness" / "tests" / "test_harness.py").write_text(
        "def test_harness():\n    raise AssertionError('the harness test ran')\n", encoding="utf-8"
    )
    return tmp_path


@pytest.mark.parametrize("verb", [("test", "."), ("test-impacted",), ("test-all",)])
def test_the_verbs_run_the_project_tests_only(tree: Path, verb: tuple[str, ...]) -> None:
    result = run(tree, "bash", BRICK, *verb)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert "test_harness" not in result.stdout


def test_a_failing_test_fails_and_says_how_to_rerun(tree: Path) -> None:
    (tree / "scripts" / "tests" / "test_project.py").write_text(
        "def test_project():\n    assert False\n", encoding="utf-8"
    )
    result = run(tree, "bash", BRICK, "test-all")
    assert result.returncode == 1
    assert "rerun: bash scripts/project/verify.sh test scripts/tests" in result.stderr


def test_test_with_no_path_is_a_wrong_call(tree: Path) -> None:
    assert run(tree, "bash", BRICK, "test").returncode == 2


def test_a_path_that_does_not_exist_is_a_wrong_call(tree: Path) -> None:
    result = run(tree, "bash", BRICK, "test", "scripts/tests/test_gone.py::test_one")
    assert result.returncode == 2
    assert "scripts/tests/test_gone.py" in result.stderr
    assert "passed" not in result.stdout


@pytest.mark.parametrize("broken", ["test_broken.py", "conftest.py"])
def test_a_test_that_cannot_be_collected_fails(tree: Path, broken: str) -> None:
    """pytest has codes of its own for a module or a conftest it cannot import; for the gate each is a failed test,
    never a tool that is missing (2)."""
    (tree / "scripts" / "tests" / broken).write_text("import no_such_module\n", encoding="utf-8")
    result = run(tree, "bash", BRICK, "test", "scripts/tests")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "rerun: bash scripts/project/verify.sh test scripts/tests" in result.stderr


@pytest.fixture(name="using_tree")
def using_tree_fixture(tree: Path) -> Path:
    """The tree, with a tool that imports one script of the harness and starts another by its path, and a test that
    names a third as an example."""
    files = {
        "scripts/tool.py": 'import imported\n\nSCRIPT = "SPHarness/scripts/started.py"\n',
        "scripts/tests/test_project.py": 'def test_project():\n    assert "SPHarness/scripts/unused.py"\n',
        "SPHarness/scripts/imported.py": "def late():\n    import behind_imported\n",
        "SPHarness/scripts/behind_imported.py": "",
        "SPHarness/scripts/started.py": "import behind_started\n",
        "SPHarness/scripts/behind_started.py": "",
        "SPHarness/scripts/unused.py": "",
    }
    for path, text in files.items():
        (tree / path).write_text(text, encoding="utf-8")
    return tree


@pytest.mark.parametrize(
    ("changed", "runs"),
    [
        ([], False),
        (["docs/x.md"], False),
        (["scripts/tool.py"], True),
        (["scripts/project/release.sh"], True),
        ([".github/workflows/release.yml"], True),
        ([".github/workflows/checks.yml"], True),
        ([".github/workflows/sph-harness.yml"], False),
        (["SPHarness/scripts/imported.py"], True),
        (["SPHarness/scripts/behind_imported.py"], True),
        (["SPHarness/scripts/started.py"], True),
        (["SPHarness/scripts/behind_started.py"], True),
        (["SPHarness/scripts/unused.py"], False),
        (["SPHarness/scripts/deleted.py"], True),
        (["SPHarness/tests/test_deleted.py"], False),
        (["SPHarness/tests/test_harness.py"], False),
        (["SPHarness/scripts/agent_templates/sph-release.md.j2"], False),
        (["SPHarness/install/commands/sph-release.md"], False),
        (["SPHarness/docs/quality-gate.md", "SPHarness/docs/rules.md"], False),
        (["SPHarness/docs/rules.md", "SPHarness/scripts/behind_started.py"], True),
    ],
    ids=lambda value: " ".join(value) or "nothing" if isinstance(value, list) else None,
)
def test_the_impacted_tests_follow_the_change_set(
    using_tree: Path, monkeypatch: pytest.MonkeyPatch, changed: list[str], runs: bool
) -> None:
    """What the tools and the tests of scripts/ use in the code runs them, anything else does not."""
    spec = importlib.util.spec_from_file_location("impacted_tests", ROOT / IMPACTED)
    assert spec is not None and spec.loader is not None
    impacted = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(impacted)
    monkeypatch.setattr(impacted, "ROOT", using_tree)
    assert impacted.calls_for_tests(changed) is runs


@pytest.mark.parametrize(("changed", "runs"), [("SPHarness/scripts/started.py", True), ("docs/x.md", False)])
def test_the_brick_runs_the_impacted_tests_or_says_that_none_is(using_tree: Path, changed: str, runs: bool) -> None:
    listing = using_tree / "changed-files"
    listing.write_text(f"{changed}\n", encoding="utf-8")
    result = run(using_tree, "bash", BRICK, "test-impacted", SPH_BASE="HEAD", SPH_CHANGED_FILES=str(listing))
    assert result.returncode == 0, result.stdout + result.stderr
    assert ("1 passed" in result.stdout) is runs
    assert ("no test of scripts/tests to run: " in result.stdout) is not runs


def test_the_scripts_it_starts_are_isolated(using_tree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The terminal's ``PYTHONPATH`` reaches the project's own tool, pytest asked for its version, and no script."""
    listing = using_tree / "changed-files"
    listing.write_text("SPHarness/scripts/started.py\n", encoding="utf-8")
    log = trap_python(tmp_path, monkeypatch)
    result = run(using_tree, "bash", BRICK, "test-impacted", SPH_BASE="HEAD", SPH_CHANGED_FILES=str(listing))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert log.read_text(encoding="utf-8").splitlines() == ["-m pytest --version"]


def test_an_unknown_verb_is_refused(tree: Path) -> None:
    result = run(tree, "bash", BRICK, "test-something")
    assert result.returncode == 2
    assert "1 passed" not in result.stdout


@pytest.mark.parametrize(
    "paths", [("./SPHarness/tests/test_harness.py::test_harness",), ("scripts/tests", "SPHarness")]
)
def test_a_path_of_the_harness_is_refused(tree: Path, paths: tuple[str, ...]) -> None:
    """The harness's tests are ``verify.py``'s: named by their path, they are refused, and nothing runs."""
    result = run(tree, "bash", BRICK, "test", *paths)
    assert result.returncode == 2
    assert "passed" not in result.stdout and "the harness test ran" not in result.stdout
    assert "run them with: SPHarness/sph SPHarness/scripts/verify.py --quick <paths>" in result.stderr
    assert paths[-1] in result.stderr
