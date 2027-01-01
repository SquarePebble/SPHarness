#!/usr/bin/env python3
"""Check that the product's code docs stay in sync with their ``covers:`` source.

A code doc, under the code-docs root ``targets.CODE_DOCS_ROOT``
(``docs/product/``), declares a ``covers:`` list in its YAML frontmatter —
the source files it summarizes. A page there whose first line is not
``---`` has no frontmatter: it is tied to no source, and skipped. This
script:

1. Walks every ``*.md`` under the code-docs root, parses the frontmatter,
   and builds the inverse index ``source -> [docs]`` of the tracked
   entries: those ``targets.Classes`` gives ``product`` with the setting
   ``paths`` of the checked tree (the product's
   code, and the tests that guarantee it), outside the code-docs root.
2. Validates that every ``covers:`` entry, wherever it points, is the path
   of something that exists in the repository (a typo, a renamed or deleted
   source produces exit 2 because the doc still claims to describe it). An
   entry is read as the path it means: ``./src/x.py``, a doubled ``/``, a
   ``..`` or a final ``/`` change nothing. Its letter case counts, whatever
   the disk makes of it.
3. Reads a list of modified paths, ``--paths``, required (what the quality
   gate passes: the branch's change set).
4. Flags as stale every doc that covers a modified source, unless the
   doc is satisfied one of two ways: it is itself in the modified paths,
   or the task's story declares it not concerned with one line, anywhere
   in the file::

       Doc-OK: <doc path> — <reason>

The story is ``docs/stories/<prefix>-<N>.story.md``, found from the
``<prefix>_<N>`` branch (``--branch``, default the current branch), the
prefix being the project's (``task_names.py``). With no story, only a
modified doc satisfies.

This is a correspondence table, not a reading: it says which docs
describe the touched files, not whether a doc must really change. That
judgment is the planner's and the implementer's; the pre-commit run
(``verify.py --commit``) and CI (``verify.py --doc-drift``) verify it was
made.

Exit codes:
    0 — clean
    1 — drift detected (covered source changed, covering doc neither
        modified nor declared ``Doc-OK``)
    2 — malformed frontmatter, missing ``covers:`` path, no ``--paths``,
        non-existent ``--repo-root``; or project settings that cannot
        be used (the JSON stop ``bad project settings`` on stdout, its
        line on stderr): the setting ``paths`` of the checked tree, read
        first; or, when a doc drifted and the branch is shaped like a
        task's, the prefix

When both stale docs and malformed/missing covers are present, **exit 2
wins**: drift is reported only when the doc tree is internally
consistent.

Output, on stdout, one line for each doc or entry::

    malformed: <doc>
    missing covers path: <doc>::<the entry, as the doc writes it>
    doc-ok: <doc> — <reason>
    stale: <doc> (sources: <a>, <b>)

A stale doc's line is followed by what to do. A ``covers:`` entry that exists
and is not tracked is ignored (a warning on stderr only).
"""

from __future__ import annotations

import argparse
import os
import posixpath
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

import change_set  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

# Run as a script on an interpreter without PyYAML, re-run on the tree's harness interpreter, before the
# import. Imported as a module, the caller handles the ImportError.
if __name__ == "__main__":
    harness_env.warn_outside()
    harness_env.require("yaml")

import yaml  # noqa: E402 - after the re-run above, which must come first

# Resolve paths relative to repo root (parent of SPHarness/scripts/).
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPO_ROOT = SCRIPT_DIR.parent.parent

# Subprocess hard timeout: a git that hangs can't stall the caller
# indefinitely.
GIT_TIMEOUT_S = 30

# The line by which a task's story declares a doc not
# concerned by the change. The separator is an em dash; a plain dash is
# accepted too. A reason is required: a line without one declares nothing.
DOC_OK_RE = re.compile(r"^\s*(?:[-*]\s+)?Doc-OK:\s*`?(?P<doc>[^\s`]+)`?\s+(?:—|–|--?)\s+(?P<reason>\S.*)$")


# ---------------------------------------------------------------------------
# Frontmatter parsing


def _parse_frontmatter(path: Path) -> dict[str, Any] | None:
    """Return the YAML frontmatter of ``path`` as a dict, or ``None`` when its first line is not ``---``.

    Raises ``ValueError`` (or ``yaml.YAMLError``) if the frontmatter
    can't be parsed — the scan of the docs counts the page as
    malformed.

    Robust to:
    - UTF-8 BOM (``utf-8-sig``).
    - Closing ``---`` at end of file with no trailing newline.
    """
    # ``utf-8-sig`` transparently strips a UTF-8 BOM if present.
    text = path.read_text(encoding="utf-8-sig")

    first, _, rest = text.partition("\n")
    if first.rstrip() != "---":
        return None

    end = rest.find("\n---\n")
    if end == -1:
        # Fall back to ``\n---`` at end-of-file (no trailing newline).
        stripped = rest.rstrip()
        if stripped.endswith("\n---"):
            end = len(stripped) - len("\n---")
        else:
            raise ValueError(f"{path}: missing closing '---' delimiter")

    data = yaml.safe_load(rest[:end])
    if not isinstance(data, dict):
        raise ValueError(f"{path}: frontmatter is not a mapping")
    return data


# ---------------------------------------------------------------------------
# Path normalization


def _normalize_path(raw: str, repo_root: Path) -> str:
    """Normalize a path string for comparison with ``source_to_docs`` keys.

    Covers the forms that agents and automation realistically produce —
    leading ``./``, absolute paths from ``$PWD`` expansion, stray
    whitespace.

    - Strip leading ``./`` (any number of times).
    - If absolute, attempt to relativize against ``repo_root``; if the
      path lives outside the repo, leave it absolute (the caller will
      then see no match in ``source_to_docs``, which is correct —
      drift detection only fires for in-tree paths).
    """
    s = raw.strip()
    while s.startswith("./"):
        s = s[2:]

    # Detect absolute paths. POSIX: leading ``/``. Windows-style drive
    # letters (``C:/...``) are not used in this repo but we tolerate
    # them for forward compatibility.
    is_absolute = s.startswith("/") or (len(s) >= 2 and s[1] == ":")
    if is_absolute:
        try:
            s = Path(s).resolve().relative_to(repo_root).as_posix()
        except ValueError, OSError:
            # Outside ``repo_root`` (or unresolvable): leave the
            # absolute string alone. No tracked source could ever match.
            pass
    return s


def _names_a_file(entry: str, repo_root: Path) -> bool:
    """Whether the normalized ``entry`` is the path of something in the repository, as git and CI write it: a disk that
    ignores the letter case finds ``src/X.py`` for ``src/x.py``, which no changed path would ever match."""
    path = Path(entry)
    if path.is_absolute() or ".." in path.parts or not (repo_root / path).exists():
        return False

    def same(name: str) -> str:
        return unicodedata.normalize("NFC", name)  # some disks give an accent back in two characters

    return all(
        same(part) in {same(name) for name in os.listdir(repo_root.joinpath(*path.parts[:depth]))}
        for depth, part in enumerate(path.parts)
    )


# ---------------------------------------------------------------------------
# Doc-tree scan


def _tracked(entry: str, classes: targets.Classes) -> bool:
    """A ``covers:`` entry is drift-tracked when ``classes`` gives it ``product``, outside the code docs."""
    return classes.classify(entry) == "product" and not entry.startswith(targets.CODE_DOCS_ROOT)


def _scan_docs(
    repo_root: Path,
    classes: targets.Classes,
) -> tuple[
    dict[str, list[Path]],  # source-path -> [doc paths]
    list[Path],  # malformed docs
    list[tuple[Path, str]],  # missing covers: (doc, source_path)
]:
    """Walk the code-docs root and return the index + malformed/missing buckets."""
    docs_root = repo_root / targets.CODE_DOCS_ROOT
    source_to_docs: dict[str, list[Path]] = {}
    malformed: list[Path] = []
    missing: list[tuple[Path, str]] = []

    if not docs_root.exists():
        return source_to_docs, malformed, missing

    for doc_path in sorted(docs_root.rglob("*.md")):
        # A link that leads nowhere is no page: an editor's lock file beside
        # an open one (Emacs's ``.#page.md``).
        if not doc_path.is_file():
            continue
        try:
            fm = _parse_frontmatter(doc_path)
        except (ValueError, yaml.YAMLError) as exc:
            print(f"warning: {doc_path}: {exc}", file=sys.stderr)
            malformed.append(doc_path)
            continue

        if fm is None:
            continue

        if "covers" not in fm:
            # Index / glossary / persona docs that don't anchor to a
            # specific source file. They live happily inside the
            # code-docs tree without being drift-tracked.
            continue

        covers = fm["covers"]
        # Surface a clearer message when the
        # ``covers:`` key parses to ``None`` (the author wrote
        # ``covers:`` with no value).
        if covers is None:
            print(
                f"warning: {doc_path}: 'covers:' has no value — either omit the key or write 'covers: []'.",
                file=sys.stderr,
            )
            malformed.append(doc_path)
            continue
        if not isinstance(covers, list):
            print(
                f"warning: {doc_path}: 'covers' must be a list, got {type(covers).__name__}",
                file=sys.stderr,
            )
            malformed.append(doc_path)
            continue

        # Checked before the duplicates are removed: YAML reads
        # ``- src/x.py: the parser`` as a mapping, which has no hash.
        wrong = next((entry for entry in covers if not isinstance(entry, str)), None)
        if wrong is not None:
            print(
                f"warning: {doc_path}: 'covers' entry must be a string, got {type(wrong).__name__}",
                file=sys.stderr,
            )
            malformed.append(doc_path)
            continue

        # De-duplicate while preserving first-occurrence order. A
        # typo / paste error in a ``covers:`` list shouldn't
        # double-report drift.
        for written in dict.fromkeys(covers):
            # The path it means, before anything is asked of it: an entry
            # compared as it is typed would leave the check in silence.
            entry = posixpath.normpath(_normalize_path(written, repo_root))

            # Before its class: a typo in the directory makes it nobody's.
            if not _names_a_file(entry, repo_root):
                missing.append((doc_path, written.strip()))
                continue

            if not _tracked(entry, classes):
                # An entry outside the product, or another code doc: warn,
                # don't flag as an error nor add it to the drift index, so a
                # doc may name an out-of-scope path (a workflow doc).
                print(
                    f"warning: {doc_path}: covers entry {entry!r} is not a product file outside "
                    f"'{targets.CODE_DOCS_ROOT}'; ignored (not drift-tracked)",
                    file=sys.stderr,
                )
                continue

            # Directory entries don't cascade.
            # Reject them explicitly so the author writes a file
            # path (or a glob, when we support that).
            if (repo_root / entry).is_dir():
                print(
                    f"warning: {doc_path}: covers entry {entry!r} is a directory; "
                    "use a file path (directory entries don't cascade).",
                    file=sys.stderr,
                )
                malformed.append(doc_path)
                break

            source_to_docs.setdefault(entry, []).append(doc_path)

    return source_to_docs, malformed, missing


# ---------------------------------------------------------------------------
# The task's story and its Doc-OK lines


def _current_branch(repo_root: Path) -> str:
    """The checked-out branch, or ``""`` (detached HEAD, no git, git failure)."""
    result = change_set.run(["git", "branch", "--show-current"], timeout=GIT_TIMEOUT_S, cwd=str(repo_root))
    return result.stdout.strip() if result.returncode == 0 else ""


def _find_story(repo_root: Path, branch: str) -> Path | None:
    """The story of the task branch ``<prefix>_<N>``, or None: not a task branch, or no story yet."""
    names = task_names.names()
    issue = names.issue_from_branch(branch.strip())
    if issue is None:
        return None
    story = repo_root / names.story_path(issue)
    return story if story.is_file() else None


def _doc_ok_lines(story: Path, repo_root: Path) -> dict[str, str]:
    """Return ``doc path -> reason`` for every ``Doc-OK`` line of the story."""
    declared: dict[str, str] = {}
    for line in story.read_text(encoding="utf-8-sig").splitlines():
        match = DOC_OK_RE.match(line)
        if match:
            declared[_normalize_path(match.group("doc"), repo_root)] = match.group("reason").strip()
    return declared


# ---------------------------------------------------------------------------
# Drift detection


def _detect_drift(
    source_to_docs: dict[str, list[Path]],
    modified: set[str],
    repo_root: Path,
) -> dict[Path, list[str]]:
    """Return ``doc -> [stale sources]`` for every uncovered modification."""
    # Resolve modified doc paths against ``repo_root`` so we can
    # compare with the absolute paths returned by ``_scan_docs``.
    modified_docs: set[Path] = set()
    for entry in modified:
        if not entry.endswith(".md"):
            continue
        candidate = Path(entry)
        if not candidate.is_absolute():
            candidate = repo_root / candidate
        modified_docs.add(candidate.resolve())

    # Pre-resolve every doc once so the inner loop is a hash lookup
    # rather than an O(N) resolve per source.
    # On Windows / network filesystems, ``Path.resolve()`` is non-
    # trivial; hoisting the call here turns O(N×M) into O(N+M).
    all_docs = {doc for docs in source_to_docs.values() for doc in docs}
    resolved: dict[Path, Path] = {doc: doc.resolve() for doc in all_docs}

    stale: dict[Path, list[str]] = {}
    for source, docs in source_to_docs.items():
        if source not in modified:
            continue
        for doc in docs:
            if resolved[doc] in modified_docs:
                continue
            stale.setdefault(doc, []).append(source)
    return stale


# ---------------------------------------------------------------------------
# CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_doc_drift.py",
        description="Verify the code docs are in sync with their covers: source files.",
    )
    parser.add_argument(
        "--repo-root",
        default=str(DEFAULT_REPO_ROOT),
        help="Repository root (default: this script's grand-parent directory).",
    )
    parser.add_argument(
        "--paths",
        nargs="*",
        required=True,
        help=(
            "The modified paths, written with ``/`` and no ``/`` at their end. "
            "With no value, nothing is modified (clean gate). A leading "
            "``./`` is stripped, an absolute path inside ``--repo-root`` "
            "relativized."
        ),
    )
    parser.add_argument(
        "--branch",
        default=None,
        help=(
            "The task's branch, <prefix>_<N>, to find the story from, read for "
            "``Doc-OK: <doc path> — <reason>`` lines (default: the current branch)."
        ),
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()

    # A typo in ``--repo-root`` would otherwise scan nothing and pass.
    if not repo_root.is_dir():
        print(
            f"error: --repo-root does not exist or is not a directory: {repo_root}",
            file=sys.stderr,
        )
        return 2

    classes = targets.require_classes(repo_root)

    source_to_docs, malformed, missing = _scan_docs(repo_root, classes)

    modified = {_normalize_path(p, repo_root) for p in args.paths}

    def _rel(p: Path) -> str:
        # ``_scan_docs`` walks the code-docs root, so every
        # path in the report is guaranteed to be a descendant of
        # ``repo_root``. No fallback branch needed.
        return str(p.relative_to(repo_root))

    drifted = _detect_drift(source_to_docs, modified, repo_root)
    # The story only matters when a doc drifted: a clean run asks git nothing.
    story: Path | None = None
    if drifted:
        branch = args.branch if args.branch is not None else _current_branch(repo_root)
        # Only a branch shaped like a task's needs the project's names.
        if task_names.is_task_dir_shape(branch.strip()):
            task_names.require_names(repo_root)
            story = _find_story(repo_root, branch)
    declared_ok = _doc_ok_lines(story, repo_root) if story is not None else {}
    where = _rel(story) if story is not None else "the task's story (found from a <prefix>_<N> task branch)"
    by_name = sorted((_rel(doc), sources) for doc, sources in drifted.items())
    stale = [(doc, sources) for doc, sources in by_name if doc not in declared_ok]

    for path in sorted(_rel(p) for p in malformed):
        print(f"malformed: {path}")
    for entry in sorted(f"{_rel(doc)}::{src}" for doc, src in missing):
        print(f"missing covers path: {entry}")
    for doc, _ in by_name:
        if doc in declared_ok:
            print(f"doc-ok: {doc} — {declared_ok[doc]}")
    for doc, sources in stale:
        # Two ``covers:`` entries can differ by whitespace and
        # resolve to the same path: dedup for the report.
        print(f"stale: {doc} (sources: {', '.join(sorted(set(sources)))})")
        print(f"  either update {doc} in this change set,")
        print(f"  or declare it not concerned with one line in {where}:")
        print(f"    Doc-OK: {doc} — <why the doc stays true>")

    if malformed or missing:
        return 2
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
