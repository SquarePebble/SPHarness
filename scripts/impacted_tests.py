#!/usr/bin/env python3
"""Say whether a change set calls for the tests of ``scripts/tests``, for ``scripts/project/verify.sh test-impacted``.

    SPHarness/sph scripts/impacted_tests.py <file>

``<file>`` lists the changed paths, one per line, relative to the root (``SPH_CHANGED_FILES``). The tests are called
for when one of them is:

- a file of ``scripts/``;
- a workflow of this repository: the harness's copies, ``sph-*``, are the harness's to test;
- a Python file of the harness that ``scripts/`` uses: a script whose path a tool (``scripts/*.py``) names, since the
  tool starts it, or a file that such a script, a tool or a test of ``scripts/tests`` imports, directly or through
  others. It is read from the code at each run, so there is no list to keep;
- a deleted Python file of the harness, but for a test module: what is no longer there cannot be found among the files
  used, though a tool may still import it.

The tests also render the prompts, install the files of ``SPHarness/install/`` and start the harness's project checks.
A change of those does not start them: the harness's own tests read each of them in the same pre-commit run, and CI
runs all of ``scripts/tests``. A module loaded by a name built at run time is not seen either.

Exit code: 0, with a line that says so, when no test is to be run; 3 when they are called for. Any other code is a
failure of this script, after which the tests are run too.

Standard library only.
"""

from __future__ import annotations

import re
import sys
from modulefinder import ModuleFinder
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CALLED_FOR = 3
_NAMED = re.compile(r"SPHarness/scripts/[\w/]+\.py")


def used_files() -> set[str]:
    """The Python files that ``scripts/`` uses, its own included, relative to the root. None of them is run."""
    tools = ROOT / "scripts"
    named = {ROOT / name for tool in tools.glob("*.py") for name in _NAMED.findall(tool.read_text(encoding="utf-8"))}
    read = {*tools.rglob("*.py"), *(path for path in named if path.is_file())}
    finder = ModuleFinder(path=[str(path) for path in (tools / "tests", tools, ROOT / "SPHarness" / "scripts", ROOT)])
    for path in sorted(read):
        finder.load_file(str(path))
    imported = {Path(module.__file__) for module in finder.modules.values() if module.__file__}
    return {path.relative_to(ROOT).as_posix() for path in read | imported}


def calls_for_tests(changed: list[str]) -> bool:
    harness = []
    for path in changed:
        if path.startswith("scripts/"):
            return True
        if path.startswith(".github/workflows/") and not Path(path).name.startswith("sph-"):
            return True
        if path.startswith("SPHarness/") and path.endswith(".py"):
            harness.append(path)
    if any(not (ROOT / path).exists() and not Path(path).name.startswith("test_") for path in harness):
        return True
    return bool(harness) and not used_files().isdisjoint(harness)


def main() -> int:
    if calls_for_tests(Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()):
        return CALLED_FOR
    print("no test of scripts/tests to run: the change set touches nothing that they use in the code")
    return 0


if __name__ == "__main__":
    sys.exit(main())
