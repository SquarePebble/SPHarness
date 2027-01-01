"""What a test reads of the harness's files that are not Python, recorded by the interpreter itself.

``harness_select.READERS`` says which test modules read which file, and the conftest holds each test to it: it fails
one that read a file which the list does not give it. This module only records:

- :func:`install` makes this process record. The file :data:`VARIABLE` names receives one line per read, the path from
  the root of the harness's tree, ``SPHarness/docs/rules.md``; with no such variable, nothing is recorded.
- :func:`for_children` puts a copy of this module in a directory, as ``sitecustomize.py``: every Python started with
  that directory first on ``PYTHONPATH`` records too, and every one of an environment whose packages are there, which
  ``-E`` and ``-s`` do not stop.
- :func:`kept` and :func:`give` are for a state that tests share: what its build reads is kept beside it, then given to
  each test that takes it, so that the verdict does not depend on the test that built it.

What it does not see is in ``SPHarness/docs/harness-tests.md``, "The selection". Standard library only, with no other
module of the harness: a child process holds it alone.
"""

from __future__ import annotations

import contextlib
import inspect
import os
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

VARIABLE = "SPH_TEST_READS"
_NAME = "SPHarness"
# What makes a directory of that name a harness, the real one or a copy in a sample. The name alone does not: the
# checkout of the harness's own repository may have it.
_PROOF = os.path.join("scripts", "harness_select.py")
_COPIER = shutil.__file__


def install() -> None:
    """This process records what it reads, from now on: the interpreter calls :func:`_seen` at each event it audits."""
    sys.addaudithook(_seen)


def for_children(directory: Path) -> None:
    """Put this module in ``directory``, under the name that every Python imports when it starts."""
    source = inspect.getsourcefile(install)
    assert source is not None
    shutil.copy(source, directory / "sitecustomize.py")


@contextlib.contextmanager
def kept(record: Path) -> Iterator[None]:
    """What is read inside goes to ``record``, made anew, and not to the test's own record."""
    record.write_text("", encoding="utf-8")
    before = os.environ.get(VARIABLE)
    os.environ[VARIABLE] = str(record)
    try:
        yield
    finally:
        if before is None:
            del os.environ[VARIABLE]
        else:
            os.environ[VARIABLE] = before


def give(record: Path) -> None:
    """The current test has read what ``record`` holds."""
    if VARIABLE in os.environ:
        _add(os.environ[VARIABLE], record.read_text(encoding="utf-8"))


def read(record: Path) -> list[str]:
    """The files that ``record`` holds, each once."""
    return sorted(set(record.read_text(encoding="utf-8").splitlines())) if record.exists() else []


def _add(record: str, lines: str) -> None:
    """Add ``lines`` in one write: several processes may share the record."""
    with open(record, "a", encoding="utf-8") as out:
        out.write(lines)


def _seen(event: str, args: tuple) -> None:
    """The audit hook. ``open`` comes with the path (or a descriptor), the mode and the flags."""
    if event != "open":
        return
    record = os.environ.get(VARIABLE)
    path, _, flags = args
    if record is None or isinstance(path, int) or flags & os.O_ACCMODE == os.O_WRONLY:
        return
    where = os.path.abspath(os.fsdecode(path))
    if where.endswith((".py", ".pyc")) or f"{os.sep}{_NAME}{os.sep}" not in where:
        return
    # Frame 1 is the caller of `open`: a copy that shutil makes is no read.
    if sys._getframe(1).f_code.co_filename == _COPIER:
        return
    inside = _inside_a_harness(where)
    if inside is not None:
        _add(record, f"{inside}\n")


def _inside_a_harness(where: str) -> str | None:
    """The path from its tree's root of ``where``, a file of a harness; ``None`` for a file of none."""
    parts = where.split(os.sep)
    for at in range(len(parts) - 2, 0, -1):
        if parts[at] == _NAME and os.path.exists(os.path.join(os.sep, *parts[1 : at + 1], _PROOF)):
            return "/".join(parts[at:])
    return None


if __name__ == "sitecustomize":
    install()
