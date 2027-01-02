#!/usr/bin/env python3
"""The harness tests a change set calls for: nothing, all of ``SPHarness/tests``, or some of its modules.

``verify.py --commit`` runs what :func:`select` returns for its change set
(``change_set.fetched_changes``). The selection is
static: it reads the tree's ``SPHarness/scripts`` and ``SPHarness/tests`` with ``ast`` and
runs nothing.

- **Nothing** — a known change set that holds no factory, harness or ``unknown``
  path (``targets.Classes``), no code doc (``targets.CODE_DOCS_ROOT``) and
  no ``SPHarness/__init__.py``; and a change set whose selection is empty (a
  factory Python file outside ``SPHarness/scripts`` and ``SPHarness/tests``, or an
  ``unknown`` non-Python path, selects no module).
- **All of ``SPHarness/tests``** — an unknown change set; a path of the harness that is
  not Python and whose readers are not known: in no place of :data:`READERS`, deleted, or ``SPHarness``
  itself, a submodule; a changed ``SPHarness/__init__.py``, which every harness run imports; a selection that
  holds at least half of the ``test_*.py`` modules under ``SPHarness/tests``.
- **Else the modules**, the union of:

  - for any other path of the harness that is not Python, whatever its class, which the setting may make product:
    the modules that read it as text (:func:`readers`);
  - for a factory path outside the harness that is not Python: the modules marked ``project_check``, the only ones
    that may read the project (``SPHarness/tests/test_project_check_guard.py``);
  - for a changed code doc (a non-Python path): the modules that read the
    code docs (:data:`CODE_DOC_TESTS`);
  - for a changed ``SPHarness/scripts`` module: the guards that read every script
    as text (:data:`SCRIPT_GUARD_TESTS`) and the closure
    (:func:`_closure_tests`): the scripts the module reaches, then the
    test modules that run one, or import one;
  - for a changed ``SPHarness/tests`` module: itself when it is a test module,
    and the guards that read every test module as text
    (:data:`HARNESS_GUARD_TESTS`);
  - for any changed ``.py`` of ``SPHarness/scripts`` or ``SPHarness/tests``: the
    check of the project's traces (:data:`TRACES_TESTS`), which reads them
    as text.

  Each ``SPHarness/tests`` module so reached passes the selection on
  (:func:`_carry`): a ``conftest.py`` or a package's ``__init__.py`` to the
  test modules below its directory, any other module to the test modules
  that import it, and on through them. A module the change set deletes
  counts as imported by the modules that still import it.

A script names another one that it runs by a string that is a path and nothing
else (``"verify.py"``); a message that names one is no edge. In a test module,
any string counts, since a test may start a script through a line of shell.

Not seen: a script loaded by a name built at run time, by ``python -m``, or by
another script through a whole command line in one string; nor the modules of
:data:`LEFT_TO_CI`, left out on purpose. CI runs every harness test on every PR.

Standard library only, with its siblings ``targets`` and ``gate_helpers``.
"""

from __future__ import annotations

import ast
import functools
import re
from pathlib import Path
from typing import NamedTuple

import gate_helpers  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]

HARNESS_TESTS = gate_helpers.HARNESS_TESTS
_SCRIPTS = gate_helpers.HARNESS_CODE

# The guard that no module of the harness imports one of the project: it reads the scripts and the harness
# tests as text.
_CALLER_GUARD_TESTS = f"{HARNESS_TESTS}/test_verify_project.py"
# The check that no harness test copies the wording of a page, a template or a command: it reads every test as text.
_WORDING_TESTS = f"{HARNESS_TESTS}/test_no_copied_wording.py"
# The check that no file of the harness cites a past task: it reads every file as text.
_CITATION_TESTS = f"{HARNESS_TESTS}/test_no_past_task.py"
# The check that every command of the harness starts with its launcher: it reads every file but the tests as text.
_COMMAND_TESTS = f"{HARNESS_TESTS}/test_launched_commands.py"
# The modules that read every script as text: the base guard, the bricks' place, how Python and git are started, the way a
# file is written, the reads of the prefix and the main guard (`test_only_a_main_stops`), the caller guard, the check of the
# citations and the one of the commands.
SCRIPT_GUARD_TESTS = (
    f"{HARNESS_TESTS}/test_base_branch_guard.py",
    f"{HARNESS_TESTS}/test_bricks.py",
    f"{HARNESS_TESTS}/test_processes.py",
    f"{HARNESS_TESTS}/test_state_files.py",
    f"{HARNESS_TESTS}/test_task_names.py",
    _CALLER_GUARD_TESTS,
    _CITATION_TESTS,
    _COMMAND_TESTS,
)
# The modules that read every harness test module as text: the project-check guard, the caller guard, the check of the
# citations and the check of the copied wording.
HARNESS_GUARD_TESTS = (
    f"{HARNESS_TESTS}/test_project_check_guard.py",
    _CALLER_GUARD_TESTS,
    _CITATION_TESTS,
    _WORDING_TESTS,
)
# The modules that read the project's code docs, measured by recording every file access under their root in
# a run of the harness tests. `test_project_check_guard.py` fails when a marked module that names the root, or one
# that imports it, is missing; the module of the installation names no root, and is here by hand.
CODE_DOC_TESTS = (
    f"{HARNESS_TESTS}/docs/test_agent_dir_links.py",
    f"{HARNESS_TESTS}/docs/test_doc_links_resolve_project.py",
    f"{HARNESS_TESTS}/test_installation_project.py",
)
# The check that the harness's files hold no trace of the project.
TRACES_TESTS = f"{HARNESS_TESTS}/test_project_traces_project.py"

# --------------------------------------------------------------------------- #
# Who reads which file of the harness that is not Python
# --------------------------------------------------------------------------- #


def _modules(*names: str) -> tuple[str, ...]:
    """The test modules ``names``, written without their directory and their suffix."""
    return tuple(f"{HARNESS_TESTS}/{name}.py" for name in names)


# The checks that read every file of the harness.
_EVERY = ("test_launched_commands", "test_no_past_task", "test_project_traces_project")
_LINKS = ("docs/test_doc_links_resolve",)
# The modules that install the harness in a sample, or check an installation.
_INSTALLERS = (
    "test_adopt",
    "test_adoption",
    "test_chain",
    "test_check_project",
    "test_harness_env",
    "test_installation_project",
    "test_setup_checkout",
    "test_update_harness",
)
# From a place — a file, or a directory with a trailing `/` — to the test modules that read it as text. A file's readers
# are those of every place that covers it. A file in no place selects every test: the list holds what changes often.
# A test that reads a file of a place, and that the place does not list, fails and names both (SPHarness/tests/_reads.py).
# A test that lists a directory, or checks that a file exists, reads nothing: it is here by hand (`test_models`).
READERS: dict[str, tuple[str, ...]] = {
    "SPHarness/README.md": _modules(*_EVERY, *_LINKS, "test_adopt", "test_setup_checkout"),
    "SPHarness/docs/": _modules(
        *_EVERY,
        *_LINKS,
        "agents/test_markers",
        "agents/test_shell_quotes",
        "docs/test_agent_dir_links",
        "docs/test_doc_links_resolve_project",
        "docs/test_on_demand_docs",
        "test_no_copied_wording",
    ),
    "SPHarness/docs/create-epic.md": _modules("agents/test_reviewers_run_by_script"),
    "SPHarness/docs/explained-cards.md": _modules("test_epic_ledger"),
    "SPHarness/docs/implement-cases.md": _modules("agents/test_prompts_match_code"),
    "SPHarness/docs/install.md": _modules("test_adopt", "test_adoption", "test_chain"),
    "SPHarness/docs/lanes/": _modules("test_models", "test_render_agents"),
    "SPHarness/docs/led-phase.md": _modules("launchers/test_phase_mapping"),
    "SPHarness/docs/method.md": _modules("agents/test_rule_files"),
    "SPHarness/docs/rules.md": _modules(
        *_INSTALLERS,
        "agents/test_rule_files",
        "test_render_agents",
    ),
    "SPHarness/install/": _modules(*_EVERY, *_INSTALLERS, "test_sync_project"),
    "SPHarness/install/claude-settings.json": _modules("agents/test_claude_settings"),
    "SPHarness/install/commands/": _modules(
        *_LINKS,
        "agents/test_claude_settings",
        "agents/test_prompts_match_code",
        "agents/test_shell_quotes",
        "agents/test_slash_commands",
        "docs/test_on_demand_docs",
        "test_no_copied_wording",
    ),
    "SPHarness/install/commands/sph-update-harness.md": _modules("agents/test_update_harness_agent"),
    "SPHarness/install/gitignore": _modules("test_gitignore_claude_local_settings"),
    "SPHarness/install/issue-forms/": _modules("test_issue_templates"),
    "SPHarness/install/workflows/": _modules("test_github_workflows"),
    "SPHarness/scripts/agent_templates/": _modules(
        *_EVERY,
        "agents/test_agent_tools",
        "agents/test_claude_settings",
        "agents/test_finding_rule",
        "agents/test_led_phase_agents",
        "agents/test_markers",
        "agents/test_planner_variants",
        "agents/test_principles",
        "agents/test_prompts_match_code",
        "agents/test_question_rule",
        "agents/test_reviewers_run_by_script",
        "agents/test_rule_files",
        "agents/test_shell_quotes",
        "agents/test_update_harness_agent",
        "agents/test_waiting_rule",
        "docs/test_on_demand_docs",
        "launchers/test_next_step_cli",
        "test_base_branch_guard",
        "test_models",
        "test_no_copied_wording",
        "test_render_agents",
        "test_render_agents_project",
    ),
}


# From a place, as in READERS, to the modules that read it and that a change of it does not select: CI alone runs them on
# it. The installers render the agents on their way, and take a minute; what a template says is tested by its readers.
LEFT_TO_CI: dict[str, tuple[str, ...]] = {"SPHarness/scripts/agent_templates/": _modules(*_INSTALLERS)}


def _listed(path: str, table: dict[str, tuple[str, ...]]) -> set[str] | None:
    """The modules that ``table`` gives to ``path``: those of every place that covers it; ``None`` when none does."""
    places = [place for place in table if path == place or (place.endswith("/") and path.startswith(place))]
    return {module for place in places for module in table[place]} if places else None


def readers(path: str) -> set[str] | None:
    """The test modules that a change of ``path``, a file of the harness, selects; ``None`` when no place of
    :data:`READERS` covers it."""
    return _listed(path, READERS)


def left_to_ci(path: str) -> set[str]:
    """The test modules that read ``path`` and that a change of it does not select (:data:`LEFT_TO_CI`)."""
    return _listed(path, LEFT_TO_CI) or set()


# Every harness run imports the package that holds `SPHarness.tests`.
PACKAGE_INIT = "SPHarness/__init__.py"

NONE = "none"
ALL = "all"
MODULES = "modules"


class Selection(NamedTuple):
    """What to run: ``kind`` is :data:`NONE`, :data:`ALL` or :data:`MODULES`; ``modules`` the repository-relative
    test modules of :data:`MODULES`, sorted; ``reason`` why, one phrase."""

    kind: str
    modules: list[str]
    reason: str


def select(paths: list[str] | None, root: Path) -> Selection:
    """The harness tests the change set ``paths`` (``None``: unknown) calls for, in the tree ``root``, whose setting
    ``paths`` classifies them: ``project_settings.SettingsError`` when it cannot be used."""
    if paths is None:
        return Selection(ALL, [], "the change set could not be computed")
    classes = targets.Classes(root)
    harness = targets.HARNESS_PLACE.rstrip("/")
    of_files: set[str] = set()
    project = False
    for path in paths:
        if path.endswith(".py"):
            continue
        if path == harness or path.startswith(targets.HARNESS_PLACE):
            known = readers(path) if (root / path).is_file() else None
            if known is None:
                return Selection(ALL, [], f"{path} changed: the harness tests read it as text")
            of_files |= known
        elif classes.classify(path) == "factory":
            project = True
    if PACKAGE_INIT in paths:
        return Selection(ALL, [], f"{PACKAGE_INIT} changed: every harness run imports it")
    scripts = [p for p in paths if p.startswith(_SCRIPTS + "/") and p.endswith(".py")]
    tests = [p for p in paths if p.startswith(HARNESS_TESTS + "/") and p.endswith(".py")]
    code_docs = any(p.startswith(targets.CODE_DOCS_ROOT) and not p.endswith(".py") for p in paths)
    candidates: list[str] = []
    reasons: list[str] = []
    if scripts:
        candidates += SCRIPT_GUARD_TESTS
        candidates += _closure_tests(scripts, root)
    if tests:
        candidates += HARNESS_GUARD_TESTS
        candidates += _changed_tests(tests, root)
    if scripts or tests:
        candidates.append(TRACES_TESTS)
        reasons.append("the tests of the changed harness files")
    if code_docs:
        candidates += CODE_DOC_TESTS
        reasons.append("the tests that read the code docs")
    if of_files:
        candidates += of_files
        reasons.append("the tests that read the changed files of the harness")
    if project:
        candidates += project_checks(root)
        reasons.append("the checks of the project")
    selected = sorted({c for c in candidates if (root / c).is_file()})
    if not selected:
        return Selection(NONE, [], "the change set touches nothing the harness tests read")
    total = count(root)
    if 2 * len(selected) >= total:
        return Selection(ALL, [], f"{len(selected)} of {total} test modules selected: half or more")
    return Selection(MODULES, selected, " and ".join(reasons))


def count(root: Path) -> int:
    """How many test modules ``SPHarness/tests`` holds."""
    return len(list((root / HARNESS_TESTS).rglob("test_*.py")))


# --------------------------------------------------------------------------- #
# The modules' texts and imports
# --------------------------------------------------------------------------- #

_WORD_EDGE = r"[A-Za-z0-9_]"


def _string_constants(tree: ast.AST) -> list[str]:
    """Every string constant of ``tree`` but the docstrings (f-string pieces included)."""
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"))
    except OSError, SyntaxError, ValueError:
        return None


@functools.cache
def _name_pattern(name: str) -> re.Pattern[str]:
    """``name`` where no letter, digit or ``_`` touches it on either side."""
    return re.compile(rf"(?<!{_WORD_EDGE}){re.escape(name)}(?!{_WORD_EDGE})")


# A string that is a path and nothing else: how a script names one that it runs. A message holds a space.
_PATH_ALONE = re.compile(r"[A-Za-z0-9_./-]+")


class _Texts(NamedTuple):
    """A module's string constants (docstrings left out): ``code``, all of them, joined once; ``joined``, the ones that
    may name a script, joined once, and ``pieces``, the same, stripped."""

    code: str
    joined: str
    pieces: frozenset[str]


def _texts(tree: ast.AST, *, paths_only: bool = False) -> _Texts:
    """The texts of ``tree``; ``paths_only``, for a script: only a string that is a path alone may name a script."""
    constants = _string_constants(tree)
    naming = [text for text in constants if _PATH_ALONE.fullmatch(text)] if paths_only else constants
    return _Texts("\n".join(constants), "\n".join(naming), frozenset(text.strip("/") for text in naming))


@functools.cache
def _import_pattern(rel: str) -> re.Pattern[str]:
    """The script ``rel`` (relative to ``SPHarness/scripts``) imported by name in code held by a string.

    ``import <module>`` and ``from <module> import …``, and for a module in a
    package, ``from <package> import …, <name>, …``. An ``__init__.py`` is its
    package.
    """
    dotted = rel.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
    forms = [rf"\bimport\s+{re.escape(dotted)}(?!\w)", rf"\bfrom\s+{re.escape(dotted)}\s+import\b"]
    if "." in dotted:
        package, name = dotted.rsplit(".", 1)
        forms.append(rf"\bfrom\s+{re.escape(package)}\s+import\s+[^\n;]*?(?<![\w.]){re.escape(name)}(?!\w)")
    return re.compile("|".join(forms))


def _names_script(texts: _Texts, rel: str, unique: bool) -> bool:
    """Whether ``texts`` name the script ``rel`` (relative to ``SPHarness/scripts``), to run or to import it.

    By its relative path; by its basename when that basename is unique under
    ``SPHarness/scripts``; else by its basename together with its directory's name as
    another piece (``HARNESS_SCRIPTS / "launchers" / "sessions.py"``); each at
    a word boundary. An ``__init__.py`` never matches by basename. Or by an
    import of it written in a string, which a child process runs.
    """

    def holds(name: str) -> bool:
        return name in texts.joined and _name_pattern(name).search(texts.joined) is not None

    if "import" in texts.code and _import_pattern(rel).search(texts.code):
        return True
    if "/" in rel and holds(rel):
        return True
    base = rel.rsplit("/", 1)[-1]
    if base == "__init__.py" or not holds(base):
        return False
    if unique or "/" not in rel:
        return True
    directory = rel.rsplit("/", 1)[0].rsplit("/", 1)[-1]
    return any(piece == directory or piece.endswith("/" + directory) for piece in texts.pieces)


def _module_files(base: Path, parts: list[str], gone: frozenset[Path]) -> list[Path]:
    """``gate_helpers.module_files``, the files of ``gone`` (deleted by the change set) counted as present."""
    found = gate_helpers.module_files(base, parts)
    if gone:
        target = base.joinpath(*parts)
        candidates = [target / "__init__.py"] if not parts else [target.with_suffix(".py"), target / "__init__.py"]
        found += [candidate for candidate in candidates if candidate in gone]
    return found


def _import_targets(
    root: Path, module: Path, tree: ast.Module, package: str = "", gone: frozenset[Path] = frozenset()
) -> set[Path]:
    """The files under ``root`` that ``module`` imports, at top level and in functions.

    ``package`` is the dotted name of ``root`` (``""`` for ``SPHarness/scripts``, whose
    modules are imported by bare name; ``SPHarness.tests`` for the tests). ``from a
    import x`` also names ``a/x.py`` when it exists, and ``a.b`` names the
    package ``a/__init__.py`` as well, which Python runs first. A relative
    import counts from ``module``'s directory, wherever that is. A file of
    ``gone``, which the change set deletes, counts as present: a module
    that still imports it is broken by the change.
    """
    found: set[Path] = set()
    prefix = package.split(".") if package else []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names = alias.name.split(".")
                if names[: len(prefix)] == prefix:
                    parts = names[len(prefix) :]
                    # `import a.b` runs `a/__init__.py` too.
                    for depth in range(1, len(parts) + 1):
                        found.update(_module_files(root, parts[:depth], gone))
        elif isinstance(node, ast.ImportFrom):
            where = gate_helpers.import_base(node, module, root, package)
            if where is None:
                continue
            base, parts = where
            for depth in range(1, len(parts) + 1):
                found.update(_module_files(base, parts[:depth], gone))
            if not parts:
                found.update(_module_files(base, parts, gone))
            for alias in node.names:
                found.update(_module_files(base, [*parts, alias.name], gone))
    return found


# --------------------------------------------------------------------------- #
# The test modules a change reaches
# --------------------------------------------------------------------------- #


class _Tests(NamedTuple):
    """The ``SPHarness/tests`` of a tree: its Python files, and the ones that parse, with their trees."""

    directory: Path
    files: list[Path]
    trees: dict[Path, ast.Module]


def _read_tests(root: Path) -> _Tests:
    directory = root / HARNESS_TESTS
    files = sorted(directory.rglob("*.py"))
    return _Tests(directory, files, {f: tree for f in files if (tree := _parse(f)) is not None})


def _is_test(path: Path) -> bool:
    return path.name.startswith("test_")


def _gone(root: Path, changed: list[str]) -> frozenset[Path]:
    """The Python files of the change set that no longer exist: the change deletes them."""
    return frozenset(root / p for p in changed if p.endswith(".py") and not (root / p).exists())


def _carry(tests: _Tests, reached: set[Path], gone: frozenset[Path] = frozenset()) -> set[Path]:
    """The test modules that ``reached`` (files of ``tests``, or of ``gone``) select.

    A test module selects itself. Each reached file passes the selection on:
    a ``conftest.py`` or a package's ``__init__.py`` to every module below
    its directory; any other file, test modules included, to
    the modules that import it, and so on through them.
    """
    selected: set[Path] = set()
    carriers = list(reached)
    seen = set(carriers)
    imports = {f: _import_targets(tests.directory, f, tree, "SPHarness.tests", gone) for f, tree in tests.trees.items()}
    while carriers:
        carrier = carriers.pop()
        if _is_test(carrier):
            selected.add(carrier)
        if carrier.name in ("conftest.py", "__init__.py"):
            users = {f for f in tests.files if f.is_relative_to(carrier.parent) and f != carrier}
        else:
            users = {f for f, targets_of in imports.items() if carrier in targets_of}
        for user in users - seen:
            seen.add(user)
            carriers.append(user)
    return selected


def project_checks(root: Path) -> list[str]:
    """The test modules marked ``project_check``, sorted, relative to ``root``."""
    trees = _read_tests(root).trees
    return _relative(root, {path for path, tree in trees.items() if gate_helpers.declares_project_check(tree)})


def machine_modules(where: Path) -> list[Path]:
    """The test modules that ``where``, one of them or a directory, holds with a test for the machine itself, sorted: one
    marked ``on_machine``, or the project checks."""
    files = sorted(where.rglob("test_*.py")) if where.is_dir() else [where]
    return [path for path in files if (tree := _parse(path)) is not None and _for_the_machine(tree)]


def _for_the_machine(tree: ast.Module) -> bool:
    return gate_helpers.declares_project_check(tree) or any(gate_helpers.is_on_machine(node) for node in ast.walk(tree))


def _relative(root: Path, files: set[Path]) -> list[str]:
    return sorted(f.relative_to(root).as_posix() for f in files if _is_test(f))


def _changed_tests(changed: list[str], root: Path) -> list[str]:
    """The test modules that the changed ``SPHarness/tests`` files ``changed`` select (:func:`_carry`)."""
    tests = _read_tests(root)
    return _relative(root, _carry(tests, {root / p for p in changed}, _gone(root, changed)))


def _closure_tests(changed: list[str], root: Path) -> list[str]:
    """The ``SPHarness/tests`` modules that run or import a script whose closure holds a changed ``SPHarness/scripts`` module.

    A changed module reaches itself and every script that imports it (an
    ``import`` anywhere in the file) or runs it (a string constant that is a
    path alone, not a docstring, that names ``<script>.py`` at a word
    boundary), directly or not. A file of ``SPHarness/tests`` takes part when one of its string constants
    names one of those scripts, when it imports one in code a child process
    runs (a string), or when it imports one in its own code; :func:`_carry`
    turns those files into test modules. Pure: it reads the tree under
    ``root``, and returns repository-relative paths, sorted.
    """
    scripts = root / _SCRIPTS
    prefix = _SCRIPTS + "/"
    changed_rels = sorted({p[len(prefix) :] for p in changed if p.startswith(prefix) and p.endswith(".py")})
    if not changed_rels:
        return []
    files = sorted(scripts.rglob("*.py"))
    rels = {f: f.relative_to(scripts).as_posix() for f in files}
    gone = _gone(root, changed)
    every_rel = {*rels.values(), *changed_rels}
    basenames: dict[str, int] = {}
    for rel in every_rel:
        base = rel.rsplit("/", 1)[-1]
        basenames[base] = basenames.get(base, 0) + 1

    def unique(rel: str) -> bool:
        return basenames.get(rel.rsplit("/", 1)[-1], 0) <= 1

    # affected_by[x] = the scripts that change when x changes
    affected_by: dict[str, set[str]] = {}
    for module, rel in rels.items():
        tree = _parse(module)
        if tree is None:
            continue
        for target in _import_targets(scripts, module, tree, gone=gone):
            affected_by.setdefault(target.relative_to(scripts).as_posix(), set()).add(rel)
        texts = _texts(tree, paths_only=True)
        for other in every_rel:
            if other != rel and _names_script(texts, other, unique(other)):
                affected_by.setdefault(other, set()).add(rel)
    reached = set(changed_rels)
    todo = list(changed_rels)
    while todo:
        for nxt in affected_by.get(todo.pop(), set()) - reached:
            reached.add(nxt)
            todo.append(nxt)

    tests = _read_tests(root)
    naming: set[Path] = set()
    for f, tree in tests.trees.items():
        texts = _texts(tree)
        imported = {
            target.relative_to(scripts).as_posix()
            for target in _import_targets(scripts, f, tree, gone=gone)
            if target.is_relative_to(scripts)
        }
        if imported & reached or any(_names_script(texts, r, unique(r)) for r in reached):
            naming.add(f)
    return _relative(root, _carry(tests, naming, gone))
