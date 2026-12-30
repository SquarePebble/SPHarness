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

They raise ``harness_submodule.GitError`` when git cannot answer, and
``project_settings.SettingsError`` when the setting ``paths`` of the tree cannot
be used. Standard library only, with its siblings: ``verify.py`` imports it, on
a bare interpreter.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from pathlib import Path

import targets  # type: ignore[import-not-found]
from harness_submodule import GitError, answer  # type: ignore[import-not-found]

from utils import atomic_write  # type: ignore[import-not-found]

RECORD = ".sph/verify/passed.json"


def of_commit(tree: Path, commit: str) -> str:
    """The hash of the content of ``commit``, or of a git tree, by the setting ``paths`` of the tree ``tree``."""
    classes = targets.Classes(tree)
    # `<mode> <kind> <object>`, a tabulation, the path.
    listed = (entry.partition("\t") for entry in answer(tree, "ls-tree", "-r", "-z", "--full-tree", commit).split("\0"))
    kept = sorted((path, words) for words, _, path in listed if path and classes.classify(path) != "neutral")
    return hashlib.sha256(json.dumps(kept).encode()).hexdigest()


def of_tree(tree: Path) -> str:
    """The hash of the files of the working tree ``tree`` as they are, the untracked ones included and the ignored ones
    not: the one of the commit that would take them all. Its index is not touched.

    Raises :class:`GitError` too when a submodule holds files that are not committed: no commit of ``tree`` would hold
    them."""
    for line in answer(tree, "status", "--porcelain=v2", "--ignore-submodules=none").splitlines():
        # `<kind> <XY> S<commit><modified><untracked> …`, a dot for each that is not; the path is the last field.
        fields = line.split(" ", {"1": 8, "2": 9, "u": 10}.get(line[:1], 0))
        if len(fields) > 1 and fields[2][0] == "S" and fields[2][2:] != "..":
            raise GitError(f"the submodule {fields[-1]} holds files that are not committed")
    index = tree / answer(tree, "rev-parse", "--git-path", "index").strip()
    with tempfile.TemporaryDirectory(prefix="sph-index-") as directory:
        copy = Path(directory) / "index"
        if index.is_file():
            shutil.copy2(index, copy)
        env = {"GIT_INDEX_FILE": str(copy)}
        answer(tree, "add", "-A", env=env)
        return of_commit(tree, answer(tree, "write-tree", env=env).strip())


def write(tree: Path, content: str, base: str) -> None:
    """The local gate passed ``content`` in ``tree``, compared with ``base``: it replaces the record. Raises
    ``OSError``."""
    atomic_write(tree / RECORD, json.dumps({"content": content, "base": base}) + "\n")


def passed(tree: Path, content: str, base: str) -> bool:
    """Whether the last content that the gate passed in ``tree`` is ``content``, compared with ``base``."""
    try:
        record = json.loads((tree / RECORD).read_text(encoding="utf-8"))
    except OSError, ValueError:
        return False
    return bool(record == {"content": content, "base": base})


def arrived(tree: Path, commit: str, base: str) -> list[str]:
    """The paths, not neutral, that ``base``, a commit or a ref, changed since ``commit`` left it, sorted."""
    fork = answer(tree, "merge-base", commit, base).strip()
    classes = targets.Classes(tree)
    paths = answer(tree, "diff", "--name-only", "-z", "--no-renames", fork, base).split("\0")
    return sorted(path for path in paths if path and classes.classify(path) != "neutral")


def commits(tree: Path, commit: str, base: str, *, neutral: bool) -> dict[str, str]:
    """The commits of the own line of ``base`` that ``commit`` does not hold, the newest first: the subject of each by
    its hash. A pull request merged there is one, its merge. Those that changed neutral files alone count with
    ``neutral`` only."""
    classes = targets.Classes(tree)
    options = ("--first-parent", "--diff-merges=first-parent", "--no-renames", "--name-only", "--no-show-signature")
    listed = answer(tree, "-c", "core.quotePath=false", "log", *options, "--format=%x01%H %s", base, "--not", commit)
    found: dict[str, str] = {}
    for entry in listed.split("\x01")[1:]:
        lines = entry.splitlines()
        paths = [line for line in lines[1:] if line]
        if neutral or any(classes.classify(path) != "neutral" for path in paths):
            name, _, subject = lines[0].partition(" ")
            found[name] = subject
    return found
