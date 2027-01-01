"""The check of ``harness_select.READERS``: a test that reads a file of the harness which the list does not give it fails.

Each case runs a small harness of its own, by pytest as a person runs it: the harness's scripts, conftest and two
pages, with test modules that read. ``test_no_past_task.py`` is listed for every page, ``test_unlisted.py`` for none.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from SPHarness.tests._sample import write_files
from SPHarness.tests.conftest import run_small_harness

LISTED = "SPHarness/tests/test_no_past_task.py"
UNLISTED = "SPHarness/tests/test_unlisted.py"
PAGE = "SPHarness/docs/overview.md"

READS = """\
from SPHarness.tests._paths import HARNESS_DOCS

def test_reads():
    assert (HARNESS_DOCS / "overview.md").read_text(encoding="utf-8")
"""
# A script of the harness that reads a page, started by the test.
SCRIPT = {
    "SPHarness/scripts/reads_a_page.py": (
        "from pathlib import Path\n"
        "print((Path(__file__).resolve().parents[1] / 'docs' / 'overview.md').read_text(encoding='utf-8'))\n"
    )
}
STARTS_IT = """\
import subprocess
import sys

from SPHarness.tests._paths import HARNESS_SCRIPTS

def test_reads():
    subprocess.run([sys.executable, str(HARNESS_SCRIPTS / "reads_a_page.py")], check=True)
"""
# The same, as a script of the harness starts another one: nothing of the environment says to record.
STARTS_IT_ISOLATED = STARTS_IT.replace("[sys.executable, ", '[str(harness_python()), "-E", "-s", ').replace(
    "import HARNESS_SCRIPTS\n", "import HARNESS_SCRIPTS\nfrom SPHarness.tests.conftest import harness_python\n"
)
# A state that the first test of the run builds, and whose build reads the page.
TAKES_A_STATE = """\
import shutil

from SPHarness.tests._paths import HARNESS_DOCS
from SPHarness.tests._sample import built_state

def build(work):
    (work / "page").write_text((HARNESS_DOCS / "overview.md").read_text(encoding="utf-8"), encoding="utf-8")

def test_reads():
    assert (built_state("a-page", build) / "page").is_file()
"""


@pytest.fixture
def harness(small_harness: Path) -> Path:
    write_files(small_harness, {PAGE: "# A page\n", "SPHarness/docs/rules.md": "# Another\n"})
    return small_harness


@pytest.mark.parametrize(
    ("files", "ended"),
    [
        ({UNLISTED: READS}, "1 passed, 1 error"),
        ({UNLISTED: STARTS_IT, **SCRIPT}, "1 passed, 1 error"),
        ({UNLISTED: STARTS_IT_ISOLATED, **SCRIPT}, "1 passed, 1 error"),
        # The listed module runs first, and builds the state; the other one only takes it.
        ({LISTED: TAKES_A_STATE, UNLISTED: TAKES_A_STATE}, "2 passed, 1 error"),
    ],
    ids=["itself", "a script it starts", "an isolated script it starts", "a shared state that another test built"],
)
def test_an_unlisted_reader_fails(harness: Path, files: dict[str, str], ended: str) -> None:
    write_files(harness, files)
    result = run_small_harness(harness)
    assert result.returncode == 1, result.stdout + result.stderr
    assert ended in result.stdout
    assert f"ERROR {UNLISTED}::test_reads" in result.stdout
    for said in (UNLISTED, PAGE, "READERS", "SPHarness/scripts/harness_select.py"):
        assert said in result.stdout
    assert "SPHarness/docs/rules.md" not in result.stdout  # what it did not read


def test_a_listed_reader_passes(harness: Path) -> None:
    """And so does a test that copies the pages, and reads none."""
    copies = (
        "import shutil\nfrom SPHarness.tests._paths import HARNESS_DOCS\n"
        "def test_copies(tmp_path):\n    shutil.copytree(HARNESS_DOCS, tmp_path / 'docs')\n"
    )
    write_files(harness, {LISTED: READS, UNLISTED: copies})
    result = run_small_harness(harness)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout


def test_a_reader_left_to_ci_passes(harness: Path) -> None:
    """A module that reads a file whose change does not select it is on a list of its own."""
    template = "SPHarness/scripts/agent_templates/a.md.j2"
    reads = READS.replace("HARNESS_DOCS", "AGENT_TEMPLATES").replace("overview.md", "a.md.j2")
    write_files(harness, {template: "text\n", "SPHarness/tests/test_chain.py": reads})
    result = run_small_harness(harness)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_a_checkout_named_like_the_harness_is_not_one(harness: Path, tmp_path: Path) -> None:
    """The harness's own repository has the harness's name: a project's page there is no page of the harness."""
    checkout = harness.rename(tmp_path / "SPHarness")
    write_files(
        checkout,
        {
            "docs/overview.md": "# A page of the project\n",
            UNLISTED: READS.replace("HARNESS_DOCS", "PROJECT_ROOT").replace('"overview.md"', '"docs" / "overview.md"'),
        },
    )
    result = run_small_harness(checkout)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


def test_a_project_that_is_a_package_changes_nothing(harness: Path) -> None:
    """With an ``__init__.py`` at the project's root, pytest names the test modules from the directory above it."""
    write_files(harness, {"__init__.py": "", LISTED: READS})
    result = run_small_harness(harness)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
