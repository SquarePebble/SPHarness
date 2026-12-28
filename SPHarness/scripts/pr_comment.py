"""The comments that a script keeps on a pull request, one of each kind: posted once, then updated in place."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Protocol

import issue_links  # type: ignore[import-not-found]


class Gh(Protocol):
    """``gh <args>``, ``stdin`` as its input: its stdout. It raises the caller's own error when it fails."""

    def __call__(self, *args: str, stdin: str | None = None) -> str: ...


def keep_one(gh: Gh, body: str, ours: Callable[[str], Any], *pr: str) -> str:
    """Make ``body`` the one comment that ``ours`` knows by its text, on the pull request ``pr``, by default the one of
    the current branch: ``posted``, ``updated``, or ``already there`` when the comment says it already."""
    comments = json.loads(gh("pr", "view", *pr, "--json", "comments"))["comments"]
    found = [comment for comment in comments if ours(str(comment.get("body", "")))]
    if not found:
        gh("pr", "comment", *pr, "--body-file", "-", stdin=body)
        return "posted"
    if found[-1]["body"].replace("\r\n", "\n").strip() == body.strip():
        return "already there"
    path = f"{issue_links.ISSUES}comments/{found[-1]['url'].rpartition('-')[2]}"
    gh("api", path, "-X", "PATCH", "-F", "body=@-", "--silent", stdin=body)
    return "updated"
