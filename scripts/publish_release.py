"""Publish a release of the harness: ``SPHarness/`` of a tagged commit of ``main``, written on the branch ``release``.

    python scripts/publish_release.py --tag vYYYY.MM.DD.N

Run by the release workflow alone (``.github/workflows/release.yml``) once the tree to publish passed its checks, in a
clone whose ``origin`` is this repository and whose git identity is set. By the ``python`` of its job, not by the launcher
``SPHarness/sph``: that job has no harness's environment. It fetches origin's ``main``, ``release`` and the
tag, then refuses, writing nothing:

- a tag whose commit is not on origin's ``main``;
- a commit whose ``SPHarness/VERSION`` is not the tag's version;
- a tag ``release-<tag>`` already on origin, unless its commit was published from that same tagged commit: then the
  release is already published (a run started again), exit 0;
- a tagged commit older than the one that origin's ``release`` was last published from (a run of an older release
  started again on GitHub, after a newer one was published): ``release`` never goes back.

Otherwise it writes one commit whose tree is ``<tag>:SPHarness``, whose only parent is origin's ``release``, with the
message ``Publish <tag>``, a blank line and ``Published-from: <tagged commit>``, without touching a branch or the
working tree, and pushes it to ``release`` with the tag ``release-<tag>`` in one atomic push: the tag never exists
without its commit.

Output, one JSON object: ``{"status": "published", "tag", "release_tag", "commit", "main", "release"}`` (``main``:
the tagged commit; ``release``: the former head), ``{"status": "already published", "tag", "release_tag", "commit"}``,
or ``{"error", "detail"}``. Exit 0 published or already published, 1 refused or failed, 2 bad arguments.

Standard library and ``git`` only: the job that runs it holds the token that can push, and installs nothing.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

TAG = re.compile(r"v(\d{4}\.\d{2}\.\d{2}\.\d+)")
TRAILER = "Published-from: "


class Refused(Exception):
    """Nothing was written: ``error`` says why, ``detail`` what was found."""

    def __init__(self, error: str, detail: str = "") -> None:
        super().__init__(error)
        self.error, self.detail = error, detail


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=False)


def _out(*args: str) -> str:
    """``git args``' output, stripped; a failure is refused with git's message."""
    result = _git(*args)
    if result.returncode != 0:
        raise Refused(f"git {args[0]} failed", (result.stderr or result.stdout).strip())
    return result.stdout.strip()


def _published_from(commit: str) -> str:
    """The commit of ``main`` that the release commit ``commit`` was published from; empty for one made by hand."""
    for line in _out("log", "-1", "--format=%B", commit).splitlines():
        if line.startswith(TRAILER):
            return line.removeprefix(TRAILER).strip()
    return ""


def publish(tag: str, version: str) -> dict[str, str]:
    """Publish ``tag`` (whose version is ``version``) on origin's ``release``: the JSON to print."""
    release_tag = f"release-{tag}"
    _out(
        "fetch",
        "--quiet",
        "origin",
        "+refs/heads/main:refs/remotes/origin/main",
        "+refs/heads/release:refs/remotes/origin/release",
        f"+refs/tags/{tag}:refs/tags/{tag}",
    )
    tagged = _out("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")

    if _git("merge-base", "--is-ancestor", tagged, "refs/remotes/origin/main").returncode != 0:
        raise Refused(f"{tag} is not on origin's main", f"{tag} → {tagged}")

    found = _git("show", f"{tagged}:SPHarness/VERSION")
    if found.returncode != 0 or found.stdout.strip() != version:
        detail = found.stdout.strip() if found.returncode == 0 else "no SPHarness/VERSION"
        raise Refused(f"SPHarness/VERSION of {tag} is not {version}", detail)

    existing = _out("ls-remote", "origin", f"refs/tags/{release_tag}")
    if existing:
        commit = existing.split()[0]
        _out("fetch", "--quiet", "origin", f"+refs/tags/{release_tag}:refs/tags/{release_tag}")
        if _published_from(commit) == tagged:
            return {"status": "already published", "tag": tag, "release_tag": release_tag, "commit": commit}
        raise Refused(f"{release_tag} is already on origin, on a commit not published from {tag}", commit)

    former = _out("rev-parse", "--verify", "refs/remotes/origin/release^{commit}")
    last = _published_from(former)
    if last:
        older = _git("merge-base", "--is-ancestor", tagged, last)
        if older.returncode == 0:
            raise Refused(f"{tag} is older than the last release published", f"release {former} ← {last}")
        if older.returncode != 1:
            raise Refused("git merge-base failed", older.stderr.strip())
    tree = _out("rev-parse", "--verify", f"{tagged}:SPHarness")
    commit = _out("commit-tree", tree, "-p", former, "-m", f"Publish {tag}", "-m", f"{TRAILER}{tagged}")
    _out("push", "--quiet", "--atomic", "origin", f"{commit}:refs/heads/release", f"{commit}:refs/tags/{release_tag}")
    return {
        "status": "published",
        "tag": tag,
        "release_tag": release_tag,
        "commit": commit,
        "main": tagged,
        "release": former,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish SPHarness/ of a tagged commit of main on the branch release.")
    parser.add_argument("--tag", required=True, help="The release's tag, vYYYY.MM.DD.N.")
    args = parser.parse_args(argv)
    shape = TAG.fullmatch(args.tag)
    if not shape:
        print(json.dumps({"error": "the tag is not shaped vYYYY.MM.DD.N", "detail": args.tag}))
        return 2
    try:
        output = publish(args.tag, shape.group(1))
    except Refused as refused:
        print(json.dumps({"error": refused.error, "detail": refused.detail}))
        return 1
    print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
