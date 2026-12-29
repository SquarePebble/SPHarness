"""The content that the local gate passed last, and what of a base a commit does not hold yet.

A green ``verify.py --commit`` leaves a record in the tree that it checked,
:data:`RECORD`: ``{"content", "base"}``. The finish (``finish_task.py``) merges
only a content that has one, and runs the gate when it has none.

**The content** is a hash of the files, each by its mode, its object and its
path, without those that ``targets.Classes`` calls neutral. So the commit of a
story or of a review ledger, made after the last run, changes nothing, and the
hash of a working tree (:func:`of_tree`) is the one of the commit made from it
(:func:`of_commit`). ``base`` is the name of the base branch that the run
compared the tree with: the gate chooses its tests by that change set.

- :func:`write` and :func:`passed`: the record;
- :func:`arrived`: the paths, not neutral, that changed on a base since a commit
  left it; :func:`commits`: the commits that brought them.

They raise :class:`Unreadable` when git cannot answer, and
``project_settings.SettingsError`` when the setting ``paths`` of the tree cannot
be used. Standard library only, with its siblings: ``verify.py`` imports it, on
a bare interpreter.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path

import targets  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

RECORD = ".sph/verify/passed.json"


class Unreadable(Exception):
    """Git could not answer, or what the tree holds cannot be known by a commit."""


def _git(tree: Path, *args: str, env: dict[str, str] | None = None) -> str:
    result = utils.run_git(["-C", str(tree), *args], check=False, env=env)
    if result.returncode != 0:
        raise Unreadable(f"git {args[0]} failed in {tree}: {utils.last_line(result)}")
    return str(result.stdout)


def _hash(tree: Path, entries: Iterable[tuple[str, str, str]]) -> str:
    """The hash of the ``entries`` of ``tree``, each a mode, an object and a path, the neutral paths left out."""
    classes = targets.Classes(tree)
    kept = sorted((path, mode, thing) for mode, thing, path in entries if classes.classify(path) != "neutral")
    return hashlib.sha256(json.dumps(kept).encode()).hexdigest()


def _listed(text: str) -> Iterator[tuple[list[str], str]]:
    """The entries that git lists with ``-z``: the words before the tabulation, and the path."""
    for entry in filter(None, text.split("\0")):
        words, _, path = entry.partition("\t")
        yield words.split(), path


def of_commit(tree: Path, commit: str) -> str:
    """The hash of the content of ``commit``, by the setting ``paths`` of the tree ``tree``."""
    listed = _listed(_git(tree, "ls-tree", "-r", "-z", "--full-tree", commit))
    return _hash(tree, ((mode, thing, path) for (mode, _kind, thing), path in listed))


def of_tree(tree: Path) -> str:
    """The hash of the files of the working tree ``tree`` as they are, the untracked ones included and the ignored ones
    not: the one of the commit that would take them all. Its index is not touched.

    Raises :class:`Unreadable` too when a submodule holds files that are not committed: no commit of ``tree`` would hold
    them."""
    for line in _git(tree, "status", "--porcelain=v2", "--ignore-submodules=none").splitlines():
        fields = line.split(" ", 3)
        # `<kind> <XY> S<commit><modified><untracked> …`, a dot for each that is not.
        if fields[0] in ("1", "2", "u") and fields[2][0] == "S" and fields[2][2:] != "..":
            raise Unreadable(f"a submodule of {tree} holds files that are not committed: {line.split(' ')[-1]}")
    index = tree / _git(tree, "rev-parse", "--git-path", "index").strip()
    with tempfile.TemporaryDirectory(prefix="sph-index-") as directory:
        copy = Path(directory) / "index"
        if index.is_file():
            shutil.copy2(index, copy)
        env = {"GIT_INDEX_FILE": str(copy)}
        _git(tree, "add", "-A", env=env)
        listed = _listed(_git(tree, "ls-files", "-s", "-z", env=env))
        return _hash(tree, ((mode, thing, path) for (mode, thing, _stage), path in listed))


def write(tree: Path, content: str, base: str) -> None:
    """The local gate passed ``content`` in ``tree``, compared with ``base``: it replaces the record. Raises
    ``OSError``."""
    utils.atomic_write(tree / RECORD, json.dumps({"content": content, "base": base}) + "\n")


def passed(tree: Path, content: str, base: str) -> bool:
    """Whether the last content that the gate passed in ``tree`` is ``content``, compared with ``base``."""
    try:
        record = json.loads((tree / RECORD).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return False
    return bool(record == {"content": content, "base": base})


def arrived(tree: Path, commit: str, base: str) -> list[str]:
    """The paths, not neutral, that ``base``, a commit or a ref, changed since ``commit`` left it, sorted."""
    fork = _git(tree, "merge-base", commit, base).strip()
    classes = targets.Classes(tree)
    paths = _git(tree, "diff", "--name-only", "-z", "--no-renames", fork, base).split("\0")
    return sorted(path for path in paths if path and classes.classify(path) != "neutral")


def commits(tree: Path, commit: str, base: str) -> dict[str, str]:
    """The commits of the own line of ``base`` that ``commit`` does not hold, the newest first, without those that
    changed neutral files alone: the subject of each by its hash. A pull request merged there is one, its merge."""
    classes = targets.Classes(tree)
    options = ("--first-parent", "--diff-merges=first-parent", "--no-renames", "--name-only", "--no-show-signature")
    listed = _git(tree, "-c", "core.quotePath=false", "log", *options, "--format=%x01%H %s", base, "--not", commit)
    found: dict[str, str] = {}
    for entry in listed.split("\x01")[1:]:
        lines = entry.splitlines()
        paths = [line for line in lines[1:] if line]
        if any(classes.classify(path) != "neutral" for path in paths):
            name, _, subject = lines[0].partition(" ")
            found[name] = subject
    return found
