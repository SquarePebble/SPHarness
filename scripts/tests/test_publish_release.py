"""``scripts/publish_release.py``: ``SPHarness/`` of a tagged commit of ``main``, written on ``release`` with its tag.

Each test runs the script in a clone of a bare origin of its own, as the release workflow's checkout is: no network.
Several releases follow one another there, as they do on GitHub, and each refusal leaves the origin as it was.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from conftest import ROOT, git, run

SCRIPT = str(ROOT / "scripts" / "publish_release.py")
FIRST = "2026.12.18.1"
SECOND = "2026.12.18.2"
THIRD = "2026.12.18.3"
FOURTH = "2026.12.18.4"


@dataclass
class Repo:
    origin: Path
    work: Path
    clone: Path

    def remote(self) -> dict[str, str]:
        """Every ref of the origin, by name."""
        lines = git(self.work, "ls-remote", str(self.origin)).splitlines()
        return {ref: sha for sha, ref in (line.split("\t") for line in lines)}

    def release(self, version: str, content: str = "The harness.\n", *, file_version: str | None = None) -> str:
        """A commit on ``main`` whose ``SPHarness/VERSION`` is ``file_version`` (``version`` by default), tagged
        ``v<version>``, both pushed; its id."""
        harness = self.work / "SPHarness"
        (harness / "README.md").write_text(content, encoding="utf-8")
        (harness / "VERSION").write_text(f"{file_version or version}\n", encoding="utf-8")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", f"bump version to {version}")
        git(self.work, "tag", f"v{version}")
        git(self.work, "push", "-q", "origin", "main", f"v{version}")
        return git(self.work, "rev-parse", "HEAD")

    def publish(self, *args: str) -> tuple[int, dict]:
        """The script run in the clone: its exit code and its JSON."""
        result = run(self.clone, sys.executable, SCRIPT, *args)
        try:
            output = json.loads(result.stdout)
        except json.JSONDecodeError:
            output = {"stdout": result.stdout, "stderr": result.stderr}
        return result.returncode, output


@pytest.fixture(name="repo")
def repo_fixture(tmp_path: Path) -> Repo:
    """An origin whose ``release`` holds one commit made by hand and whose ``main`` holds the project, the harness in
    ``SPHarness/``; and a clone of it with all its history."""
    origin, work, clone = tmp_path / "origin.git", tmp_path / "work", tmp_path / "clone"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "init", "-q", "-b", "release", str(work))
    (work / "README.md").write_text("The harness, by hand.\n", encoding="utf-8")
    git(work, "add", "-A")
    git(work, "commit", "-q", "-m", "The harness")
    git(work, "checkout", "-q", "--orphan", "main")
    git(work, "rm", "-q", "-rf", ".")
    (work / "AGENTS.md").write_text("The project.\n", encoding="utf-8")
    (work / "SPHarness").mkdir()
    (work / "SPHarness" / "LICENSE").write_text("The licence.\n", encoding="utf-8")
    git(work, "remote", "add", "origin", str(origin))
    repo = Repo(origin, work, clone)
    repo.release(FIRST)
    git(work, "push", "-q", "origin", "release")
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    return repo


def test_a_release_is_published(repo: Repo) -> None:
    before = repo.remote()
    tagged = before[f"refs/tags/v{FIRST}"]
    code, output = repo.publish("--tag", f"v{FIRST}")
    assert code == 0, output
    after = repo.remote()
    commit = after["refs/heads/release"]
    assert output == {
        "status": "published",
        "tag": f"v{FIRST}",
        "release_tag": f"release-v{FIRST}",
        "commit": commit,
        "main": tagged,
        "release": before["refs/heads/release"],
    }
    assert after[f"refs/tags/release-v{FIRST}"] == commit
    git(repo.work, "fetch", "-q", "origin")
    assert git(repo.work, "rev-parse", f"{commit}^{{tree}}") == git(repo.work, "rev-parse", f"{tagged}:SPHarness")
    assert git(repo.work, "log", "-1", "--format=%P", commit) == before["refs/heads/release"]
    assert git(repo.work, "log", "-1", "--format=%B", commit) == f"Publish v{FIRST}\n\nPublished-from: {tagged}"
    assert {ref: sha for ref, sha in after.items() if ref not in before} == {f"refs/tags/release-v{FIRST}": commit}

    # A run started again.
    code, again = repo.publish("--tag", f"v{FIRST}")
    assert code == 0, again
    release_tag = f"release-v{FIRST}"
    assert again == {
        "status": "already published",
        "tag": f"v{FIRST}",
        "release_tag": release_tag,
        "commit": commit,
    }
    assert repo.remote() == after

    # The next release changes the version alone.
    tagged = repo.release(SECOND)
    code, second = repo.publish("--tag", f"v{SECOND}")
    assert code == 0, second
    assert (second["status"], second["release"]) == ("published", commit)
    assert repo.remote()[f"refs/tags/release-v{SECOND}"] == second["commit"]
    git(repo.work, "fetch", "-q", "origin")
    assert git(repo.work, "diff", "--name-only", commit, second["commit"]).splitlines() == ["VERSION"]
    assert git(repo.work, "show", f"{second['commit']}:VERSION") == SECOND
    assert git(repo.work, "log", "-1", "--format=%B", second["commit"]).endswith(f"Published-from: {tagged}")


def test_what_is_refused(repo: Repo) -> None:
    def refused(version: str) -> dict[str, str]:
        before = repo.remote()
        code, output = repo.publish("--tag", f"v{version}")
        assert code == 1, output
        assert repo.remote() == before
        return output

    # A run of an older release started again after a newer one was published (a re-run on GitHub): ``release`` never
    # goes back.
    repo.release(SECOND)
    code, newer = repo.publish("--tag", f"v{SECOND}")
    assert code == 0, newer
    error = refused(FIRST)["error"]
    assert "older" in error and f"v{FIRST}" in error

    # Its release tag is on another commit.
    git(repo.work, "push", "-q", "origin", f"release:refs/tags/release-v{FIRST}")
    assert f"release-v{FIRST}" in refused(FIRST)["error"]

    # The file does not hold the version of the tag.
    repo.release(THIRD, "The harness, changed.\n", file_version=FIRST)
    output = refused(THIRD)
    assert "VERSION" in output["error"] and FIRST in output["detail"]

    # The tag is not on main.
    git(repo.work, "checkout", "-q", "-b", "elsewhere")
    repo.release(FOURTH)  # pushes the tag, and main as it was
    git(repo.work, "push", "-q", "origin", "elsewhere")
    assert "main" in refused(FOURTH)["error"]


def test_bad_arguments_exit_2(repo: Repo) -> None:
    before = repo.remote()
    for args in ((), ("--tag", "2026.12.18.1"), ("--tag", "v2026.12.18"), ("--tag", "v1.2.3.4")):
        code, _ = repo.publish(*args)
        assert code == 2, args
    assert repo.remote() == before
