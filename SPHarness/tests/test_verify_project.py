"""The harness calls the project's bricks: no module of the harness imports one of the project."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_SCRIPTS, HARNESS_TESTS, PROJECT_ROOT

pytestmark = pytest.mark.project_check


def _imports(tree: ast.Module) -> set[str]:
    """The top-level names of the modules ``tree`` imports, a relative import apart."""
    names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module and not node.level
    }
    return {name.split(".")[0] for name in names}


def _project_modules(root: Path) -> set[str]:
    """What a module of the project ``root`` is imported by: the repository's top-level packages but the harness's, and
    the modules of its ``scripts/``. A name that the harness's scripts or Python have too is not the project's: Python
    finds theirs first."""
    theirs = {path.stem for path in HARNESS_SCRIPTS.glob("*.py")} | sys.stdlib_module_names
    theirs |= {path.parent.name for path in HARNESS_SCRIPTS.glob("*/__init__.py")} | {HARNESS_DIR.name}
    packages = {path.parent.name for path in root.glob("*/__init__.py")}
    return (packages | {path.stem for path in (root / "scripts").glob("*.py")}) - theirs


def test_no_harness_module_or_test_imports_the_project() -> None:
    """The two sides meet at the bricks only."""
    modules = _project_modules(PROJECT_ROOT)
    found = {
        f"{path.relative_to(PROJECT_ROOT)}: {name}"
        for directory in (HARNESS_SCRIPTS, HARNESS_TESTS)
        for path in directory.rglob("*.py")
        for name in _imports(ast.parse(path.read_text(encoding="utf-8"))) & modules
    }
    assert found == set()


def test_the_import_scan_sees_an_import(tmp_path: Path) -> None:
    for path in ("scripts/gate.py", "library/__init__.py", "SPHarness/__init__.py", "pages/index.md"):
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).touch()
    assert _project_modules(tmp_path) == {"gate", "library"}
    source = "import gate\nfrom gate import x\nfrom a.b import c\nfrom .library import d\n"
    assert _imports(ast.parse(source)) == {"gate", "a"}


def test_a_project_module_named_like_one_of_the_harness_or_of_python_is_no_import(tmp_path: Path) -> None:
    """Python finds the harness's own module, or its own, first: the project's is never the one imported."""
    for path in (
        "scripts/gate.py",
        "scripts/utils.py",
        "scripts/json.py",
        "models/__init__.py",
        "launchers/__init__.py",
    ):
        (tmp_path / path).parent.mkdir(exist_ok=True)
        (tmp_path / path).touch()
    assert _project_modules(tmp_path) == {"gate"}
