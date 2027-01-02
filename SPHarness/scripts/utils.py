"""Shared utilities for the pipeline's scripts.

Git, gh, story-file discovery and commit/PR plumbing. What is specific to
Claude Code lives in :mod:`SPHarness.scripts.launchers`.

Exit codes of the scripts: 0 = success; 1 = the check failed, or the
answer is "no"; 2 = usage or environment error (bad arguments, ``gh`` or
git unusable). A script that departs from it says so in its docstring.
Its error is one JSON object on stdout, ``{"error": <what failed>, "detail":
<why, or what to do>}``, both always there
(``SPHarness/docs/harness-files.md``, "The errors of a script").
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import harness_env  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from processes import run, time_limit  # type: ignore[import-not-found]  # noqa: F401  # re-exported
from project_settings import (  # type: ignore[import-not-found]  # noqa: F401  # re-exported
    git_common_dir,
    listed_worktrees,
    main_checkout_of,
    toplevel_of,
)

# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------


def last_line(result: subprocess.CompletedProcess[str] | subprocess.CalledProcessError) -> str:
    """The last line of a failed command's stderr, else of its stdout, else ``exit <code>``."""
    lines = ((result.stderr or "").strip() or (result.stdout or "").strip()).splitlines()
    return lines[-1] if lines else f"exit {result.returncode}"


def run_gh(args: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    """Run a ``gh`` CLI command."""
    return run(["gh", *args], **kwargs)


def gh_logged_out(result: subprocess.CompletedProcess[str]) -> bool:
    """Whether a ``gh`` command failed for want of a login: ``gh`` exits with 4 when it has none, and GitHub answers 401
    to one that it refuses."""
    return result.returncode == 4 or (result.returncode != 0 and "HTTP 401" in result.stderr)


def run_git(args: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
    """Run a ``git`` command."""
    return run(["git", *args], **kwargs)


def git_in(where: str | Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """``git -C <where> <args>``, with ``env`` over the environment, whatever it answers: the caller reads the exit
    code."""
    return run_git(["-C", str(where), *args], check=False, env=env)


def render_agents(main: Path) -> str | None:
    """Render the agents of the main checkout ``main`` by its own renderer, in a process of its own: a merge or a pull
    may have brought a newer one than the modules of the caller. ``None``, or why it failed."""
    script = main / "SPHarness" / "scripts" / "render_agents.py"
    try:
        command = harness_env.command(main, str(script), "--work-dir", str(main))
    except harness_env.Missing as exc:
        return str(exc)
    result = run(command, check=False, cwd=str(main))
    return None if result.returncode == 0 else last_line(result)


# ---------------------------------------------------------------------------
# Repo / worktree discovery
# ---------------------------------------------------------------------------


def get_main_worktree() -> Path:
    """The main checkout of the repository of the current directory; git's ``CalledProcessError`` outside one."""
    main = main_checkout_of(".")
    if main is None:
        listed_worktrees(".")  # git's error
        raise RuntimeError("No git worktrees found")
    return main


def get_repo_root() -> Path:
    """Return the git repo root of the current working directory."""
    return toplevel_of(".")


def get_current_branch() -> str:
    """Return the current branch name."""
    result = run_git(["branch", "--show-current"])
    return result.stdout.strip()


def get_issue_from_branch(branch: str | None = None) -> int | None:
    """Parse the issue number out of ``<prefix>_<N>`` branch names.

    Pure digits only: ``int()`` accepts underscore digit-grouping and
    surrounding spaces, so ``<prefix>_17_1`` would parse as issue 171 — the same
    fix ``change_set.task_issue`` carries.
    """
    branch = branch or get_current_branch()
    return task_names.names().issue_from_branch(branch)


def worktrees(main: str | Path) -> dict[str, Path] | None:
    """The worktrees git lists in the repository of ``main``, by branch, the main checkout excluded.

    Whether or not their directories still exist. ``None`` when git fails.
    """
    try:
        linked = listed_worktrees(main)[1:]
    except OSError, subprocess.CalledProcessError:
        return None
    return {worktree.branch: worktree.path for worktree in linked if worktree.branch is not None}


def worktree_of_branch(branch: str, main: str | Path) -> Path | None:
    """The worktree of ``branch`` (:func:`worktrees`); ``None`` when there is none or git fails."""
    return (worktrees(main) or {}).get(branch)


def is_worktree(work_dir: str | Path) -> bool:
    """Return ``True`` if ``work_dir`` is **not the main checkout**.

    Read the name literally at your peril: this is a single inequality
    against ``get_main_worktree()``, not a containment check. Any path that
    is not the main checkout answers ``True`` — a throwaway directory, a
    second full clone, an unrelated repo. And because
    ``get_main_worktree()`` takes no ``cwd``, "the main checkout" is
    whichever repo the *ambient* cwd sits in, so even this repo's own main
    checkout answers ``True`` when called from elsewhere. Callers needing
    "is a worktree of this repo" must add their own check — see
    ``launchers/pin.py::_is_linked_worktree``.
    """
    try:
        return Path(work_dir).resolve() != get_main_worktree().resolve()
    except subprocess.CalledProcessError, OSError, RuntimeError:
        return False


# ---------------------------------------------------------------------------
# JSON output (LLM consumption)
# ---------------------------------------------------------------------------


def output_json(data: dict) -> None:
    """Print ``data`` as pretty JSON to stdout, its accents and dashes as they are: an agent shows its texts as it reads
    them. One that stdout cannot hold, such as half of a character in the name of a file, makes it all escaped."""
    text = json.dumps(data, indent=2, ensure_ascii=False)
    try:
        text.encode(sys.stdout.encoding or "utf-8")
    except UnicodeEncodeError:
        text = json.dumps(data, indent=2)
    print(text)


class DuplicateKey(ValueError):
    """An object of a JSON holds ``key`` twice."""

    def __init__(self, key: str) -> None:
        super().__init__(f"the key {key!r} is there twice")
        self.key = key


def strict_json(text: str) -> Any:
    """The JSON of ``text``, given by an agent; ``ValueError`` when it is none, when an object holds a key twice
    (:class:`DuplicateKey`), of which one would be lost, or when a text of it, half of a character that JSON can escape, could not be written."""

    def pairs(found: list[tuple[str, Any]]) -> dict[str, Any]:
        made: dict[str, Any] = {}
        for key, value in found:
            if key in made:
                raise DuplicateKey(key)
            made[key] = value
        return made

    try:
        given = json.loads(text, object_pairs_hook=pairs)
        json.dumps(given, ensure_ascii=False).encode()
    except RecursionError as exc:
        raise ValueError(str(exc)) from None
    return given


def read_object(path: Path, empty: dict[str, Any], valid: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    """The JSON object of ``path``, a file that the harness writes; ``empty`` when it does not exist. ``ValueError``,
    which names the file, when it cannot be read or is not ``valid``."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty
    except (OSError, ValueError, RecursionError) as exc:
        raise ValueError(f"{path}: {exc}") from None
    if not isinstance(found, dict) or not valid(found):
        raise ValueError(f"{path}: it does not hold what the harness writes there")
    return found


def private_mode(path: Path) -> int:
    """The mode to write ``path`` with, a settings file that may hold a token: its own when it exists, else its
    owner's alone."""
    try:
        return stat.S_IMODE(path.stat().st_mode)
    except FileNotFoundError:
        return 0o600


def atomic_write(path: Path, text: str, *, tmp_dir: Path | None = None, mode: int | None = None) -> None:
    """Write ``text`` to ``path`` as UTF-8 at once: a temporary file, then ``os.replace``; parents created.

    The one way a script of the harness writes a state file
    (``SPHarness/docs/harness-files.md``, "Writing a file").

    The temporary file, ``<name of path>.<random>.tmp``, is a sibling of
    ``path``, or in ``tmp_dir``, a directory of the same filesystem, when a
    file left there by a crash must never be taken for one of ``path``'s
    directory. The file gets ``mode``, by default the one a plain ``open``
    gives (``0o666`` less the umask); on a disk that refuses to set it, it
    keeps the ``0o600`` of a temporary file. Raises ``OSError``, or
    ``ValueError`` for a text UTF-8 cannot encode (a lone surrogate); the
    temporary file never outlives the call.
    """
    tmp: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(tmp_dir or path.parent), prefix=f"{path.name}.", suffix=".tmp")
        tmp = Path(tmp_name)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        if mode is None:
            umask = os.umask(0)
            os.umask(umask)
            mode = 0o666 & ~umask
        with contextlib.suppress(OSError):
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        # The cleanup never masks the error in flight: missing_ok for a replaced temp, suppress for a directory
        # whose mode changed mid-call.
        if tmp is not None:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)


def table_cell(text: str) -> str:
    """``text`` as a Markdown table cell: ``\\`` escaped first, so that ``\\|`` never ends the cell."""
    return text.replace("\\", "\\\\").replace("|", "\\|")


# The form of a version, ``YYYY.MM.DD.N``, a group for each number; a tag puts its prefix before it.
VERSION_FORM = r"(\d{4})\.(\d{2})\.(\d{2})\.(\d+)"


# ---------------------------------------------------------------------------
# Reading an issue
# ---------------------------------------------------------------------------


class IssueReadError(Exception):
    """``gh issue view`` failed, or its answer cannot be used.

    ``error`` and ``detail`` are the two values of the JSON error object
    the scripts print.
    """

    def __init__(self, error: str, detail: str) -> None:
        super().__init__(f"{error}: {detail}")
        self.error = error
        self.detail = detail


def read_issue(
    issue: int,
    fields: str = "labels",
    *,
    stdin: int | None = None,
    cwd: str | None = None,
    timeout: float | None = None,
) -> dict:
    """``gh issue view <issue> --json <fields>``, the one reader of an issue's fields when its links are not needed
    (``SPHarness/docs/harness-files.md``, "Reading an issue").

    ``fields`` is ``gh``'s comma list. ``labels`` comes back as a list of
    names and ``number`` as GitHub sends it; any other field is a string.
    A field GitHub answers ``null`` is its empty value (``[]``, ``""``).
    Raises :class:`IssueReadError` when ``gh`` cannot be run, when it does not
    answer within ``timeout`` seconds, on a non-zero
    exit, an answer that is
    not a JSON object, a missing ``number`` or a malformed label. ``stdin``,
    ``cwd``, the directory whose repository is asked, and ``timeout`` are
    forwarded to :func:`run`.
    """
    try:
        result = run_gh(
            ["issue", "view", str(issue), "--json", fields], check=False, stdin=stdin, cwd=cwd, timeout=timeout
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise IssueReadError(f"Failed to fetch issue #{issue}", str(exc) or repr(exc)) from exc
    if result.returncode != 0:
        raise IssueReadError(f"Failed to fetch issue #{issue}", result.stderr.strip())
    try:
        data = json.loads(result.stdout)
        out: dict = {}
        for key in fields.split(","):
            if key == "labels":
                out[key] = [label["name"] for label in data.get(key) or []]
            elif key == "number":
                out[key] = data[key]
            else:
                out[key] = data.get(key) or ""
    except json.JSONDecodeError, TypeError, KeyError, AttributeError:
        raise IssueReadError("Invalid JSON from gh CLI", result.stdout.strip()) from None
    return out


def make_label(name: str, color: str, description: str, *, cwd: str | None = None) -> tuple[bool, str | None]:
    """Make sure the repository of ``cwd`` has the label ``name``: whether this call made it, and the error text or
    ``None``.

    An existing label whose name differs only in case is an error: GitHub
    label names ignore case, so it would be the one put on the issue.
    """
    try:
        listed = run_gh(["label", "list", "--search", name, "--json", "name", "--limit", "100"], check=False, cwd=cwd)
    except OSError as exc:
        return False, f"gh label list failed: {exc}"
    if listed.returncode != 0:
        return False, f"gh label list failed: {last_line(listed)}"
    try:
        existing = [entry["name"] for entry in json.loads(listed.stdout or "[]")]
    except (ValueError, TypeError, KeyError) as exc:
        return False, f"gh label list gave an answer that cannot be read ({exc})"
    if name in existing:
        return False, None
    clash = next((other for other in existing if other.lower() == name.lower()), None)
    if clash is not None:
        return (
            False,
            f"the repository has the label {clash}, which differs from {name} only in case: rename it to {name}",
        )
    try:
        created = run_gh(
            ["label", "create", name, "--color", color, "--description", description], check=False, cwd=cwd
        )
    except OSError as exc:
        return False, f"gh label create failed: {exc}"
    if created.returncode == 0:
        return True, None
    if "already exists" in (created.stderr or ""):
        return False, None
    return False, f"gh label create failed: {last_line(created)}"


# ---------------------------------------------------------------------------
# Story file discovery
# ---------------------------------------------------------------------------


def find_story_file(issue: int) -> Path | None:
    """Return the story file for an issue, or ``None`` if not found."""
    root = get_repo_root()
    direct = root / task_names.names().story_path(issue)
    if direct.is_file():
        return direct
    return None


# ---------------------------------------------------------------------------
# Commit + PR plumbing
# ---------------------------------------------------------------------------


def get_changed_files(base: str) -> list[str]:
    """Return the files changed in this branch since it left ``origin/<base>``; ``[]`` when git fails.

    ``origin/<base>``, not the local ``<base>``: a base such as
    ``integration`` usually has no local branch.
    """
    result = run_git(["diff", "--name-only", f"origin/{base}...HEAD"], check=False)
    if result.returncode != 0:
        return []
    return [f for f in result.stdout.strip().split("\n") if f]


class PrReadError(Exception):
    """The open pull request of a branch could not be read: never to be taken for "none"."""


# The part before the repository's name, in an address of either form: https://host/owner/name, git@host:owner/name.
_OWNER = re.compile(r"[/:]([\w-]+)/[^/]+/?$")


def _origin_owner(stdin: int | None, cwd: str | None) -> str:
    """The owner of the repository that ``origin`` is, in lower case, read from its address; raises
    :class:`PrReadError` when that gives none."""
    address = run_git(["remote", "get-url", "origin"], check=False, stdin=stdin, cwd=cwd)
    found = _OWNER.search(address.stdout.strip()) if address.returncode == 0 else None
    if found is None:
        raise PrReadError(
            "a pull request of this branch comes from a fork, and the address of origin "
            f"({address.stdout.strip() or last_line(address)}) does not say whether the fork is the user's"
        )
    return found[1].lower()


def prs_of(
    branch: str,
    fields: Sequence[str],
    *options: str,
    forks: bool = False,
    stdin: int | None = None,
    cwd: str | None = None,
) -> list[dict]:
    """``fields`` of each open pull request from ``branch``, the newest first; ``options`` go to ``gh pr list``, as
    ``--state all``.

    Anyone may give a branch of a fork this name. One from a fork counts only with ``forks``, and when the owner of the
    fork is the one of ``origin``: the user's clone is one of their own fork. Raises :class:`PrReadError` when GitHub, or
    the address of ``origin``, cannot say; an exception of the subprocess call itself propagates. ``stdin`` and ``cwd``
    are forwarded to :func:`run`.
    """
    asked = ",".join([*fields, "isCrossRepository", *(["headRepositoryOwner"] if forks else [])])
    result = run_gh(["pr", "list", "--head", branch, *options, "--json", asked], check=False, stdin=stdin, cwd=cwd)
    if result.returncode != 0:
        raise PrReadError(f"gh pr list failed: {last_line(result)}")
    try:
        found = json.loads(result.stdout)
        if forks and any(pr.get("isCrossRepository") for pr in found):
            user = _origin_owner(stdin, cwd)
            # GitHub gives no owner for a fork that was deleted.
            own = [
                pr
                for pr in found
                if not pr.get("isCrossRepository") or (pr["headRepositoryOwner"] or {}).get("login", "").lower() == user
            ]
        else:
            own = [pr for pr in found if not pr.get("isCrossRepository")]
        return [{field: pr[field] for field in fields} for pr in own]
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise PrReadError(f"gh pr list gave an answer that cannot be read ({exc!r})") from None


def open_pr(branch: str, *, forks: bool = False, stdin: int | None = None, cwd: str | None = None) -> dict | None:
    """``{"pr_number", "url"}`` of the open pull request from ``branch``, ``None`` when there is none; the rest as
    :func:`prs_of`."""
    found = prs_of(branch, ("number", "url"), forks=forks, stdin=stdin, cwd=cwd)
    return {"pr_number": found[0]["number"], "url": found[0]["url"]} if found else None


def find_pr_for_branch(branch: str) -> dict | None:
    """:func:`open_pr`, the user's fork's included, where a lookup that fails counts as none: for ``create_pr.py``
    alone, whose creation GitHub refuses when there is one."""
    try:
        return open_pr(branch, forks=True)
    except PrReadError:
        return None


class GhFailed(Exception):
    """``gh`` could not do it."""


def close_prs(branch: str, comment: str, *, cwd: str | None = None) -> bool:
    """Close the open PRs of ``branch`` unmerged, that of the user's own fork included, with ``comment``; whether it now
    has one closed unmerged, an earlier one included. Raises :class:`GhFailed`."""
    try:
        listed = prs_of(branch, ("number", "state"), "--state", "all", forks=True, cwd=cwd)
    except PrReadError as exc:
        raise GhFailed(f"the PRs of {branch} could not be read: {exc}") from None
    states = [(pr["number"], pr["state"]) for pr in listed]
    for number, state in states:
        if state == "OPEN":
            closed = run_gh(["pr", "close", str(number), "--comment", comment], check=False, cwd=cwd)
            if closed.returncode != 0:
                raise GhFailed(f"the PR #{number} could not be closed: {last_line(closed)}")
    return any(state in ("OPEN", "CLOSED") for _, state in states)
