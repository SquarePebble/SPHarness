"""The project's settings: ``.sph/settings.json`` and its per-machine override.

Two files. Where they are read depends on what the read is for: a read
that describes a tree's own files (``paths``; the check of the project's
traces, ``project_traces.py``) reads those of that tree; every
other read, those of the **main checkout**, never a worktree's copy
(which may be at an older commit):

- ``.sph/settings.json``, tracked, which holds the two required keys,
  ``project_prefix`` and ``paths``;
- ``.sph/settings.local.json``, optional, ignored by git: a key it holds
  replaces the same key of the tracked file — but ``project_prefix``,
  which it may not hold, nor ``paths``, nor ``base_branch``, nor
  ``project_terms``.

Each is a JSON object, read as UTF-8 (a byte order mark is accepted). A
key the pipeline does not know is ignored. These keys are read:

- ``worktrees_dir``: the directory in which the worktree of issue
  ``<N>`` is the task's branch name. Every ``{project}`` in it is
  replaced by the project's name, the name of the main checkout's
  directory. Then ``~`` is expanded and a relative path is resolved
  against the main checkout; the result is normalized, symlinks left as
  they are. Absent from both files, it is :data:`DEFAULT_WORKTREES_DIR`.
- ``project_prefix``: the prefix of the task names, required; read by
  :func:`project_prefix` from the tracked file only.
- ``paths``: the project's paths by class, required; read by
  :func:`paths` from the tracked file only. ``targets.py`` adds the
  harness's own places and classifies.
- ``base_branch``: the project's default base branch, read by
  :func:`base_branch` from the tracked file only;
  :data:`DEFAULT_BASE_BRANCH` when absent. This module is the one home of
  the literals of the base and protected branches
  (:data:`DEFAULT_BASE_BRANCH`, :data:`ALWAYS_PROTECTED`): the guard of
  ``SPHarness/tests/test_base_branch_guard.py`` keeps it so.
- ``project_terms``: the words that name the project, which
  ``project_traces.py`` refuses in the pipeline's files; read by
  :func:`project_terms` from the tracked file only, ``[]`` when absent.
- ``reviewer_api_key_helper``: the person's own shell command that prints
  an API key for the reviewer runs; read by
  :func:`reviewer_api_key_helper` from the local file only. The harness
  never runs it: Claude Code does.
- ``epic_tasks_at_once`` and ``epic_stronger_model``: how many tasks of
  an epic run at once, and whether a phase may run on a stronger model
  than the session that leads it; read by :func:`epic_tasks_at_once` and
  :func:`epic_stronger_model` from either file, the local one first.
- ``epic_phases``: how the phases that a session leads run, of an epic or
  of a task alone, ``"sessions"`` (each a
  background session) or ``"processes"`` (each a ``claude -p`` process);
  read by :func:`epic_phases` from either file, the local one first.
- ``phase_context_limit``: the size, in tokens, near which Claude Code
  may summarise the conversation of a phase, or ``false``; read by
  :func:`phase_context_limit` from either file, the local one first.
- ``epic_context_limit``: the size, in tokens, from which the session
  that leads an epic tells its user to start it afresh, or ``false``;
  read by :func:`epic_context_limit` from either file, the local one
  first.
- ``tests_in``: where the tests run before a commit, ``"machine"`` or
  ``"docker"``; read by :func:`tests_in` from either file, the local one
  first.
- ``gate_runs_at_once``: how many heavy runs of the gate go at once on the
  machine; read by :func:`gate_runs_at_once` from either file, the local
  one first.

Where a directory is in git lives here too, and ``utils.py`` re-exports
it: its main checkout (:func:`main_checkout_of`), its git directory
(:func:`git_common_dir`), the top of its work tree (:func:`toplevel_of`),
each asked once per run, and the repository's worktrees
(:func:`listed_worktrees`), asked at each call. The user's doc is
``SPHarness/docs/settings.md``.

Standard library only, and one sibling import, ``processes``, which has
none: ``task_names.py`` imports this module.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any, NamedTuple

import processes  # type: ignore[import-not-found]

DEFAULT_WORKTREES_DIR = "../{project}-worktrees"
DEFAULT_EPIC_TASKS_AT_ONCE = 3
EPIC_PHASES = ("sessions", "processes")
DEFAULT_EPIC_CONTEXT_LIMIT = 400_000
TESTS_PLACES = ("machine", "docker")
DEFAULT_GATE_RUNS_AT_ONCE = 1
# The smallest size of a conversation that a setting may name. Claude Code takes no smaller one: it ignores it without a
# word; and a session that leads an epic is about there before any work.
MIN_CONTEXT_LIMIT = 100_000

# The base branch of a project whose settings name none, and the branches never taken for a task branch.
DEFAULT_BASE_BRANCH = "main"
ALWAYS_PROTECTED = ("main", "master")

# 50, GitHub's limit on a label's name, minus the "base:" of the task's base label.
_BASE_MAX = 45

SETTINGS_FILES = (".sph/settings.json", ".sph/settings.local.json")

# The lists of the setting ``paths``, and what an entry of one may be.
PATH_LISTS = ("shipped", "product", "factory", "neutral")
_SEGMENT = r"(?!\.{1,2}(?:/|\Z))[A-Za-z0-9._@+-]+"
_PATH = re.compile(rf"(?!-){_SEGMENT}(?:/{_SEGMENT})*/?")

# What project_prefix may hold: ASCII letters and digits, a letter first, 16 at most. task_names.is_task_dir_shape
# accepts the same prefixes, followed by "_<N>": a test keeps the two in step.
_PREFIX = re.compile(r"[A-Za-z][A-Za-z0-9]{0,15}")

# What a project term may be: printable ASCII words separated by single spaces, a letter first — the terms
# project_traces.term_pattern counts as written.
_TERM = re.compile(r"[A-Za-z][!-~]*(?: [!-~]+)*")


class SettingsError(Exception):
    """A settings file cannot be used; the message names the file and what is wrong with it."""


class DirectoryNotFound(SettingsError):
    """A directory whose project is asked for does not exist; the message names it."""


def load(main: str | Path) -> dict[str, Any]:
    """The merged settings of the main checkout ``main``: the local file's keys over the tracked file's.

    Raises :class:`SettingsError`, naming the file, on a file that cannot
    be read or decoded, is not JSON, is not a JSON object, or whose
    ``worktrees_dir`` is not a non-empty string.
    """
    root = Path(os.path.abspath(main))
    merged: dict[str, Any] = {}
    for name in SETTINGS_FILES:
        merged.update(_read(root / name))
    return merged


def project_prefix(main: str | Path) -> str:
    """The prefix the settings of the tree ``main`` give; runs no git command.

    ``main`` is the main checkout for every read that names a task, the
    tree it checks for the check of the traces.

    Raises :class:`SettingsError`, whose message starts with the file's
    path, when ``.sph/settings.json`` cannot be read, decoded or parsed,
    is not a JSON object, or holds a ``project_prefix`` that is not 1 to 16
    ASCII letters and digits starting with a letter (its ``worktrees_dir``
    is not looked at); else when ``.sph/settings.local.json`` is a JSON
    object that holds the key, whatever its value; else when the tracked
    file does not exist or holds no such key. A local file that cannot be
    used otherwise is ignored here.
    """
    return _required(main, "project_prefix", _prefix_problem, "the prefix of the task names")


def paths(tree: str | Path, reserved: Collection[str] = (), shippable: Collection[str] = ()) -> dict[str, list[str]]:
    """The project's paths by class, from the tracked file of ``tree``: the four lists of :data:`PATH_LISTS`, a
    missing one empty, each entry as written. Runs no git command.

    An entry is a repository-relative path: segments of ASCII letters,
    digits and ``._@+-`` separated by ``/``, none of them ``.`` nor ``..``,
    no leading ``/`` nor ``-``, a trailing ``/`` allowed and without
    meaning. Raises :class:`SettingsError` as :func:`project_prefix` does,
    the missing key included; a bad value is also another key than the four
    lists, a list that is none, an entry of another form, one listed twice,
    in one list or two, and one of ``reserved``, which the caller classifies
    itself — but one of ``shippable`` (also in ``reserved``) under ``shipped``.
    """
    given = _required(
        tree, "paths", lambda value: _paths_problem(value, reserved, shippable), "the project's paths by class"
    )
    return {name: list(given.get(name, [])) for name in PATH_LISTS}


def _paths_problem(value: object, reserved: Collection[str], shippable: Collection[str]) -> str | None:
    lists = ", ".join(PATH_LISTS)
    if not isinstance(value, dict):
        return f"paths must be an object of lists ({lists}), not {json.dumps(value)}"
    taken = {path.rstrip("/") for path in reserved}
    may_ship = {path.rstrip("/") for path in shippable}
    seen: set[str] = set()
    for name, entries in value.items():
        if name not in PATH_LISTS:
            return f"paths: {json.dumps(name)} is none of its lists ({lists})"
        if not isinstance(entries, list):
            return f"paths: {name} must be a list of paths, not {json.dumps(entries)}"
        for entry in entries:
            if not isinstance(entry, str) or not _PATH.fullmatch(entry):
                return (
                    f"paths: {name}: {json.dumps(entry)} must be a path relative to the repository, its segments of "
                    "ASCII letters, digits and ._@+- separated by /, none of them . nor .., with no leading / nor -"
                )
            path = entry.rstrip("/")
            if path in may_ship and name != "shipped":
                return (
                    f"paths: {name}: {json.dumps(entry)} is one of the harness's own places, which a setting lists "
                    "only under shipped"
                )
            if path in taken and path not in may_ship:
                return f"paths: {name}: {json.dumps(entry)} is one of the harness's own places, which no setting lists"
            if path in seen:
                return f"paths: {name}: {json.dumps(entry)} is listed twice"
            seen.add(path)
    return None


def project_terms(main: str | Path, prefix_in: Callable[[str], str | None] | None = None) -> list[str]:
    """The terms of the project the tracked file of the main checkout ``main`` lists, in file order; ``[]`` when
    it lists none. Runs no git command.

    Each term is printable ASCII words (``!`` to ``~``) separated by
    single spaces, the first character an ASCII letter: the terms
    ``project_traces.py`` finds as written; no two are equal ignoring case; and,
    ``prefix_in`` given, it answers ``None`` for each: it gives the prefix
    of the task names a term holds, which this module does not know
    (``TaskNames.prefix_in``). Raises :class:`SettingsError` as
    :func:`project_prefix` does, starting with the tracked file's path on
    a bad value, with the local file's path when it holds the key.
    """
    terms = _tracked_only(main, "project_terms", lambda value: _terms_problem(value, prefix_in))
    return [] if terms is None else list(terms)


def _terms_problem(value: object, prefix_in: Callable[[str], str | None] | None) -> str | None:
    if not isinstance(value, list):
        return f"project_terms must be a list of strings, not {json.dumps(value)}"
    seen: set[str] = set()
    for term in value:
        if not isinstance(term, str):
            return f"project_terms must be a list of strings, not one holding {json.dumps(term)}"
        if (found := _term_problem(term)) is not None:
            return f"project_terms: {json.dumps(term)} {found}"
        if term.lower() in seen:
            return f"project_terms: {json.dumps(term)} is listed twice, ignoring case"
        seen.add(term.lower())
        held = None if prefix_in is None else prefix_in(term)
        if held is not None:
            return (
                f"project_terms: {json.dumps(term)} holds {held}, the prefix of the task names, which is counted "
                "already: the term would count it twice"
            )
    return None


def _term_problem(term: str) -> str | None:
    """What is wrong with the one term ``term``, ``None`` when nothing is."""
    if _TERM.fullmatch(term):
        return None
    return "must be printable ASCII, start with a letter and separate its words with single spaces"


def _prefix_problem(value: object) -> str | None:
    if isinstance(value, str) and _PREFIX.fullmatch(value):
        return None
    return f"project_prefix must be 1 to 16 ASCII letters and digits, starting with a letter, not {json.dumps(value)}"


def _tracked_only(main: str | Path, key: str, problem: Callable[[Any], str | None]) -> Any:
    """The value of ``key`` in the tracked file of the main checkout ``main``, ``None`` when absent; a key that
    only the tracked file may hold.

    Raises :class:`SettingsError` starting with the tracked file's path when
    that file cannot be read, decoded or parsed, is not a JSON object, or
    holds a value ``problem`` answers a text for (the text follows the
    path); else starting with the local file's path when
    ``.sph/settings.local.json`` is a JSON object that holds the key. A local
    file that cannot be used otherwise is ignored here.
    """
    root = Path(os.path.abspath(main))
    tracked, local = (root / name for name in SETTINGS_FILES)
    data = _read_object(tracked)
    if key in data and (found := problem(data[key])) is not None:
        raise SettingsError(f"{tracked}: {found}")
    try:
        overrides = _read_object(local)
    except SettingsError:
        overrides = {}
    if key in overrides:
        raise SettingsError(
            f"{local}: {key} cannot be set here; it belongs in {SETTINGS_FILES[0]}, the project's tracked file"
        )
    return data.get(key)


def reviewer_api_key_helper(main: str | Path) -> str | None:
    """The shell command that prints the API key of the reviewer runs, from the local file of the main checkout
    ``main``; ``None`` when that file does not exist or holds no such key. Runs no command.

    The choice is the person's, not the project's: the one key that only the
    local file may hold. Raises :class:`SettingsError` starting with the
    tracked file's path when that file cannot be used or holds the key; else
    with the local file's path when that file exists and cannot be used, so
    that a stray comma never turns the credits off with nobody told, or
    holds a value that is not a non-empty string. No message repeats the
    value.
    """
    key = "reviewer_api_key_helper"
    tracked, local = (Path(os.path.abspath(main)) / name for name in SETTINGS_FILES)
    if key in _read_object(tracked):
        raise SettingsError(
            f"{tracked}: {key} cannot be set here: it is each person's choice, and belongs in {SETTINGS_FILES[1]}"
        )
    overrides = _read_object(local)
    if key not in overrides:
        return None
    value = overrides[key]
    if not isinstance(value, str) or not value.strip():
        raise SettingsError(f"{local}: {key} must be a non-empty string, the shell command that prints the key")
    return value


def epic_tasks_at_once(main: str | Path) -> int:
    """How many tasks of an epic run at once, 1 or more; raises what :func:`_either` raises."""
    return _count(main, "epic_tasks_at_once", DEFAULT_EPIC_TASKS_AT_ONCE)


def gate_runs_at_once(main: str | Path) -> int:
    """How many heavy runs of the gate go at once on the machine, 1 or more; raises what :func:`_either` raises."""
    return _count(main, "gate_runs_at_once", DEFAULT_GATE_RUNS_AT_ONCE)


def _count(main: str | Path, key: str, default: int) -> int:
    """The whole number from 1 that ``key`` gives; raises what :func:`_either` raises."""

    def problem(value: object) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
            return None
        return f"{key} must be a whole number from 1, not {json.dumps(value)}"

    return int(_either(main, key, default, problem))


def epic_stronger_model(main: str | Path) -> bool:
    """Whether a phase of an epic may run on a stronger model than the session that leads it, without asking; raises
    what :func:`_either` raises."""

    def problem(value: object) -> str | None:
        return (
            None if isinstance(value, bool) else f"epic_stronger_model must be true or false, not {json.dumps(value)}"
        )

    return bool(_either(main, "epic_stronger_model", False, problem))


def epic_phases(main: str | Path) -> str:
    """How the phases of an epic run, one of :data:`EPIC_PHASES`, the first by default; raises what :func:`_either`
    raises."""
    return _one_of(main, "epic_phases", EPIC_PHASES)


def tests_in(main: str | Path) -> str:
    """Where the tests run before a commit, one of :data:`TESTS_PLACES`, the first by default; raises what
    :func:`_either` raises."""
    return _one_of(main, "tests_in", TESTS_PLACES)


def _one_of(main: str | Path, key: str, values: tuple[str, ...]) -> str:
    """The one of ``values`` that ``key`` gives, the first by default; raises what :func:`_either` raises."""

    def problem(value: object) -> str | None:
        if value in values:
            return None
        return f"{key} must be {' or '.join(json.dumps(one) for one in values)}, not {json.dumps(value)}"

    return str(_either(main, key, values[0], problem))


def phase_context_limit(main: str | Path) -> int | None:
    """The size, in tokens, near which Claude Code may summarise the conversation of a phase; ``None``, no limit of the
    harness's, for ``false`` as with no key. Raises what :func:`_either` raises."""
    return _context_limit(main, "phase_context_limit", False)


def epic_context_limit(main: str | Path) -> int | None:
    """The size, in tokens, from which the session that leads an epic tells its user to start it afresh; ``None`` for
    ``false``, which switches that off. Raises what :func:`_either` raises."""
    return _context_limit(main, "epic_context_limit", DEFAULT_EPIC_CONTEXT_LIMIT)


def _context_limit(main: str | Path, key: str, default: int | bool) -> int | None:
    """The size of a conversation that ``key`` gives; ``None`` for ``false``. Raises what :func:`_either` raises."""

    def problem(value: object) -> str | None:
        # ``True`` is an ``int`` in Python.
        if value is False or (isinstance(value, int) and value is not True and value >= MIN_CONTEXT_LIMIT):
            return None
        return f"{key} must be a whole number from {MIN_CONTEXT_LIMIT}, or false, not {json.dumps(value)}"

    return _either(main, key, default, problem) or None


def _either(main: str | Path, key: str, default: Any, problem: Callable[[Any], str | None]) -> Any:
    """The value of ``key``, which either file of the main checkout ``main`` may hold: the local file's, else the
    tracked one's, else ``default``.

    Raises :class:`SettingsError` starting with the path of a file that cannot be used, or whose value ``problem``
    answers a text for, even when the other file's value would win.
    """
    value = default
    for name in SETTINGS_FILES:
        path = Path(os.path.abspath(main)) / name
        data = _read_object(path)
        if key in data:
            if (found := problem(data[key])) is not None:
                raise SettingsError(f"{path}: {found}")
            value = data[key]
    return value


def _required(main: str | Path, key: str, problem: Callable[[Any], str | None], what: str) -> Any:
    """:func:`_tracked_only`, a missing ``key`` raised too: ``what`` says what it gives."""
    value = _tracked_only(main, key, problem)
    if value is None:
        tracked = Path(os.path.abspath(main)) / SETTINGS_FILES[0]
        raise SettingsError(f"{tracked}: {key} is missing: it is required, {what}")
    return value


def base_problem(value: object) -> str | None:
    """``None`` when ``value`` may name a base branch, else one line saying what is wrong.

    A string of 45 characters at most, holding no ``,``, not ``@`` nor ``HEAD``
    in any case nor a name ending in ``_HEAD`` (git's pseudo-refs),
    that ``git check-ref-format --branch`` accepts and prints back as it
    is (which refuses ``@{-1}``). Whether it is a task branch is
    ``task_base``'s check. Git runs only for a string that passes the
    other checks.
    """
    if not isinstance(value, str) or not value:
        return f"a base branch must be a non-empty string, not {json.dumps(value)}"
    if value == "@" or value.upper() == "HEAD":
        # "@" is git's shorthand for HEAD; a case-insensitive filesystem opens .git/HEAD for "head".
        return f"{value} is not a branch name: git reads it as the current commit"
    if value.upper().endswith("_HEAD"):  # FETCH_HEAD, ORIG_HEAD, MERGE_HEAD…: git's pseudo-refs
        return f"{value} is not a branch name: git reads it as one of its own pseudo-refs"
    if "," in value:
        return f"a base branch cannot hold a comma: {value}"
    if len(value) > _BASE_MAX:
        return f"a base branch has at most {_BASE_MAX} characters: {value}"
    if not _is_path(value):  # a NUL or a lone surrogate, which no git argument can hold
        return f"a base branch cannot hold a NUL or a lone surrogate: {json.dumps(value)}"
    result = processes.run(["git", "check-ref-format", "--branch", value], check=False)
    if result.returncode != 0 or result.stdout.strip() != value:
        return f"not a valid branch name: {value}"
    return None


def base_branch(main: str | Path, also: Callable[[str], str | None] | None = None) -> str:
    """The base branch the settings of the main checkout ``main`` give; :data:`DEFAULT_BASE_BRANCH` when none.

    No git command runs when ``.sph/settings.json`` does not exist or holds
    no ``base_branch``. Raises :class:`SettingsError`, whose message starts
    with the file's path, when that file cannot be read, decoded or parsed,
    is not a JSON object, or holds a value with a :func:`base_problem` or,
    given, an ``also`` problem (the caller's own check); else when
    ``.sph/settings.local.json`` is a JSON object that holds the key,
    whatever its value. A local file that cannot be used otherwise is
    ignored here.
    """

    def problem(value: object) -> str | None:
        found = base_problem(value) or (also(value) if also is not None and isinstance(value, str) else None)
        return None if found is None else f"base_branch: {found}"

    value = _tracked_only(main, "base_branch", problem)
    return DEFAULT_BASE_BRANCH if value is None else value


def _read(path: Path) -> dict[str, Any]:
    data = _read_object(path)
    if "worktrees_dir" in data and not _is_path(data["worktrees_dir"]):
        raise SettingsError(
            f"{path}: worktrees_dir must be a non-empty string that a path can hold (no NUL, no lone surrogate), "
            f"not {json.dumps(data['worktrees_dir'])}"
        )
    return data


def _read_object(path: Path) -> dict[str, Any]:
    """The JSON object of the file ``path``, read as UTF-8 (a byte order mark accepted); ``{}`` when it does not
    exist. :class:`SettingsError`, whose message starts with the path, when it cannot be read or decoded, is not
    JSON, or is no JSON object."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise SettingsError(f"{path}: cannot be read ({exc})") from None
    except ValueError as exc:
        raise SettingsError(f"{path}: cannot be decoded as UTF-8 ({exc})") from None
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise SettingsError(f"{path}: not valid JSON ({exc})") from None
    if not isinstance(data, dict):
        raise SettingsError(f"{path}: not a JSON object")
    return data


def _is_path(value: Any) -> bool:
    """A non-empty string the filesystem calls accept: no NUL, and strict UTF-8 (no lone surrogate, which a
    JSON ``\\ud800`` or ``\\udc80`` escape gives; ``os.fsencode`` would let the second through)."""
    if not isinstance(value, str) or not value or "\0" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def worktrees_dir(main: str | Path) -> Path:
    """The directory of the worktrees, as the settings of ``main`` give it; raises what :func:`load` raises."""
    return _resolve(main, load(main).get("worktrees_dir", DEFAULT_WORKTREES_DIR))


def default_worktrees_dir(main: str | Path) -> Path:
    """:data:`DEFAULT_WORKTREES_DIR`, resolved for ``main``, whatever the files say; reads no file, never raises."""
    return _resolve(main, DEFAULT_WORKTREES_DIR)


def _resolve(main: str | Path, value: str) -> Path:
    root = os.path.abspath(main)
    path = os.path.expanduser(value.replace("{project}", os.path.basename(root)))
    return Path(os.path.normpath(os.path.join(root, path)))


class Worktree(NamedTuple):
    """A worktree that git lists: its ``path`` as git writes it, and its ``branch``, ``None`` when detached."""

    path: Path
    branch: str | None


# What :func:`_remembered` keeps for the process: the place found, by lookup and by resolved directory.
_PLACES: dict[tuple[str, str], Path] = {}


def _remembered(lookup: str, path: str | Path, ask: Callable[[], Path | None]) -> Path | None:
    """The answer of ``ask``, asked once per run for ``path``: the place of a directory in git does not change during
    one. A failure is not kept, and the answer kept for a directory that no longer exists is not given."""
    try:
        where = os.path.realpath(path)
    except OSError:  # a relative path, from a directory that is gone
        return ask()
    known = _PLACES.get((lookup, where))
    if known is not None and os.path.isdir(where):
        return known
    found = ask()
    if found is not None:
        _PLACES[lookup, where] = found
    return found


def git_common_dir(path: Path) -> Path | None:
    """The git common dir of the repository ``path`` is in (``<main>/.git``), or ``None``; asked once per run.

    ``None`` when git fails — a ``path`` that does not exist or is outside
    any repository included. ``git -C`` names the directory, so
    no ``cwd=``: the caller's own directory may already be gone.
    """

    def ask() -> Path | None:
        result = processes.run(["git", "-C", str(path), "rev-parse", "--git-common-dir"], check=False)
        if result.returncode != 0 or not result.stdout.strip():
            return None
        common = Path(result.stdout.strip())
        if not common.is_absolute():
            common = path / common
        return Path(os.path.realpath(common))

    return _remembered("git directory", path, ask)


def main_checkout_of(path: str | Path) -> Path | None:
    """The main checkout of the repository ``path`` is in, resolved; else ``None`` (git fails); asked once per run.

    The first worktree of :func:`listed_worktrees`, as the setup
    and the finish find it: in a ``--separate-git-dir`` layout the parent of
    the git common dir is not the main checkout.
    """

    def ask() -> Path | None:
        try:
            listed = listed_worktrees(path)
        except subprocess.CalledProcessError:
            return None
        return Path(os.path.realpath(listed[0].path)) if listed else None

    return _remembered("main checkout", path, ask)


def toplevel_of(path: str | Path) -> Path:
    """The top directory of the work tree ``path`` is in, as git writes it; asked once per run. Raises
    ``subprocess.CalledProcessError``, with git's code and its error text, when git fails."""

    def ask() -> Path:
        return Path(processes.run(["git", "-C", str(path), "rev-parse", "--show-toplevel"]).stdout.strip())

    found = _remembered("top directory", path, ask)
    assert found is not None  # ``ask`` gives a path, or raises
    return found


def listed_worktrees(path: str | Path) -> list[Worktree]:
    """The worktrees that git lists in the repository ``path`` is in, the main checkout first, whether or not their
    directories still exist; asked at each call, for they change during a setup and a finish. Raises as
    :func:`toplevel_of` does."""
    listing = processes.run(["git", "-C", str(path), "worktree", "list", "--porcelain"]).stdout
    found = []
    for entry in listing.split("\n\n"):
        first, *others = entry.splitlines() or [""]
        if first.startswith("worktree "):
            branches = [line.removeprefix("branch refs/heads/") for line in others if line.startswith("branch ")]
            found.append(Worktree(Path(first.removeprefix("worktree ")), branches[0] if branches else None))
    return found


def unignored_problem(main: str | Path, directory: Path, probe: str) -> str | None:
    """``None`` when ``directory`` may hold the worktrees of the main checkout ``main``, else the text to show.

    Both paths are resolved, and the directories compared by identity
    (``os.path.samefile`` on the existing ancestors of ``directory``), not
    by spelling: on a case-insensitive volume ``.GIT`` is ``.git``. A
    directory outside the main checkout is fine, with no git call. The
    main checkout itself and its ``.git`` are refused. Elsewhere inside the
    main checkout, git must ignore the worktree paths under the directory:
    ``git check-ignore``, which reads every ignore source git reads, tests
    ``<directory>/<probe>``, ``probe`` being the name of a worktree
    directory (the caller builds it); otherwise the text gives the line to
    add.
    """
    root = os.path.realpath(main)
    where = os.path.realpath(directory)
    git_dir = os.path.join(root, ".git")
    inside = None
    for ancestor in _ancestors(where):
        if same_file(ancestor, git_dir):
            return (
                f"the worktrees directory {directory} is inside the main checkout's .git: choose another worktrees_dir"
            )
        if same_file(ancestor, root):
            inside = ancestor
            break
    if inside is None:
        return None
    if inside == where:
        return f"the worktrees directory {directory} is the main checkout itself: choose another worktrees_dir"
    relative = Path(os.path.relpath(where, inside)).as_posix()
    # "./": a leading ":" would be read as pathspec magic, even after "--".
    result = processes.run(["git", "-C", root, "check-ignore", "-q", "--", f"./{relative}/{probe}"], check=False)
    if result.returncode == 0:
        return None
    if result.returncode == 1:
        return (
            f"the worktrees directory {directory} is inside the main checkout and git does not ignore it: "
            f"add the line /{relative}/ to .gitignore or to .git/info/exclude, then run the setup again"
        )
    reason = (result.stderr or "").strip() or f"git check-ignore exited {result.returncode}"
    return f"could not check that git ignores the worktrees directory {directory}: {reason}"


# The lstat errors that say a path is missing: its parent is looked at instead.
_MISSING = (FileNotFoundError, NotADirectoryError)


def uncreatable_problem(directory: Path) -> str | None:
    """``None`` when ``directory`` exists or can be created, else the text to show.

    Its deepest ancestor that is not missing must be a directory this
    process can write into: an unmounted volume, a read-only parent or a
    regular file on the way fails here, before anything is created. A path
    that cannot be looked at (a name too long for the filesystem)
    fails too: it is reported, not taken as missing. So does a name below
    that ancestor longer than its filesystem allows (``PC_NAME_MAX``).
    """
    # lstat: a dangling link (an unmounted volume) is the ancestor, and not a directory. Any error but "missing"
    # stops the walk, else a name too long would pass on its writable parent. The root always answers, so there
    # is always one.
    where = os.path.abspath(directory)
    looked = ((path, _lstat_error(path)) for path in _ancestors(where))
    ancestor, error = next(item for item in looked if not isinstance(item[1], _MISSING))
    prefix = f"the worktrees directory {directory} cannot be created:"
    if error is not None:
        return f"{prefix} {ancestor} cannot be looked at ({error.strerror or error})"
    if not (os.path.isdir(ancestor) and os.access(ancestor, os.W_OK | os.X_OK)):
        return f"{prefix} {ancestor} is not a directory this user can write into"
    # lstat stops at the first missing directory, so it never sees a too-long name below it.
    limit = os.pathconf(ancestor, "PC_NAME_MAX")  # in bytes; negative when the filesystem sets none
    missing = Path(os.path.relpath(where, ancestor)).parts
    too_long = next((name for name in missing if 0 < limit < len(os.fsencode(name))), None)
    if too_long is not None:
        return f"{prefix} the name {too_long} is longer than the {limit} bytes the filesystem allows"
    return None


def _lstat_error(path: str) -> OSError | None:
    """The error ``os.lstat`` raises on ``path``; ``None`` when it answers."""
    try:
        os.lstat(path)
    except OSError as exc:
        return exc
    return None


def _ancestors(path: str) -> list[str]:
    """``path``, then each of its parents up to the root."""
    found = [path]
    while (parent := os.path.dirname(found[-1])) != found[-1]:
        found.append(parent)
    return found


def same_file(path: str | Path, other: str | Path) -> bool:
    """``path`` and ``other`` are the same existing file or directory, a link followed and another letter case
    recognized where the volume ignores it; ``False`` when either cannot be looked at."""
    try:
        return os.path.samefile(path, other)
    except OSError:
        return False
