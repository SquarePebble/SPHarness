#!/usr/bin/env python3
"""Read and write an issue's native GitHub links.

Two relations, both GitHub's own:

- **sub-issue** — the filiation: which task an issue was born from;
- **blocked by** — the order: what an issue must wait for.

This module is the only place that reads or writes them, for the CLI and
for :mod:`context` alike.

Usage::

    SPHarness/sph SPHarness/scripts/issue_links.py add --issue N [--parent P [--replace-parent]] [--blocked-by M[,M…]]
    SPHarness/sph SPHarness/scripts/issue_links.py remove --issue N --blocked-by M[,M…]
    SPHarness/sph SPHarness/scripts/issue_links.py dependents --issue N
    SPHarness/sph SPHarness/scripts/issue_links.py epic --issue N
    SPHarness/sph SPHarness/scripts/issue_links.py retitle --issue N --title T --mark L

``add`` posts the missing links; with ``--replace-parent``, an issue that
has another parent leaves it for ``P`` — a task that becomes part of an
epic. ``remove`` deletes "blocked by" links — the issues that waited for
a task and now wait for another one. Both print ``{"issue", "links"}``.
``dependents`` is read-only: it prints ``{"issue", "dependents"}``, the
open issues that ``N`` blocks, each ``{"number", "title"}``
(:func:`read_dependents`).
``epic`` is read-only: it prints ``{"issue", "epic"}``, the epic that ``N``
belongs to, the nearest issue above it that has the label of one,
``{"number", "state"}``, ``state`` ``open`` or ``closed``; ``null`` when
there is none up to the top.
``retitle`` sets the title of ``N`` and puts the line ``L`` first in its
body (:func:`retitle_and_mark`); it prints ``{"issue", "retitled",
"marked", "status", "detail"}``. :func:`read_open_issues` reads every
open issue with its links in one paginated query, for ``what_next.py``;
:func:`read_epic` reads an epic and its tasks, and
:func:`read_pull_requests` the pull requests of their branches, for
``epic_state.py``.

Exit codes: 0 = done (``retitle``: ``updated`` or ``unchanged``); 1 = a
link failed (``retitle``: ``failed``); 2 = bad arguments, or GitHub could
not be read or written (an ``{"error", "detail"}`` object).

Never decide "blocked" from the issue's ``issue_dependencies_summary`` or
from the ``is:blocked`` search: both lag after a write. An issue is
blocked when at least one of its blockers is open.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from typing import Any

import harness_env  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]

from utils import output_json, run_gh  # type: ignore[import-not-found]

QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{issue(number:$number){number title state body repository{nameWithOwner} labels(first:100){nodes{name}} "
    "parent{number state labels(first:100){nodes{name}} repository{nameWithOwner}} "
    "blockedBy(first:100){nodes{number title state stateReason closedAt repository{nameWithOwner}}}}}}"
)
# The parent alone, for the walk up to an epic: no blocker, which the token may not see, is asked for.
PARENT_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{issue(number:$number){number repository{nameWithOwner} "
    "parent{number state labels(first:100){nodes{name}} repository{nameWithOwner}}}}}"
)
# Every open issue, newest first, 100 per page.
OPEN_QUERY = (
    "query($owner:String!,$name:String!,$cursor:String){repository(owner:$owner,name:$name)"
    "{issues(states:OPEN,first:100,after:$cursor,orderBy:{field:CREATED_AT,direction:DESC})"
    "{pageInfo{hasNextPage endCursor} nodes{number title createdAt repository{nameWithOwner} "
    "labels(first:100){nodes{name}} parent{number title repository{nameWithOwner}} "
    "blockedBy(first:100){nodes{number title state stateReason closedAt repository{nameWithOwner}}}}}}}"
)
# An epic with its sub-issues, in their order: GitHub holds 100 of them at most.
EPIC_QUERY = (
    "query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name)"
    "{issue(number:$number){number title state stateReason repository{nameWithOwner} labels(first:100){nodes{name}} "
    "blockedBy(first:100){nodes{number title state stateReason closedAt repository{nameWithOwner}}} "
    "subIssues(first:100){nodes{number title state stateReason repository{nameWithOwner} "
    "labels(first:100){nodes{name}} "
    "blockedBy(first:100){nodes{number title state stateReason closedAt repository{nameWithOwner}}}}}}}}"
)
# The pull requests of one branch, in the query of :func:`read_pull_requests`: the newest first, as many as ``gh pr list``.
BRANCH_PRS = (
    "pullRequests(headRefName:%s,first:30,orderBy:{field:CREATED_AT,direction:DESC})"
    "{nodes{number url state isCrossRepository}}"
)
ISSUES = "repos/{owner}/{repo}/issues/"

# A CommonMark fence: up to 3 spaces, then 3+ backticks or tildes, then an
# info string (which, for a backtick fence, holds no backtick).
_FENCE_RE = re.compile(r"^( {0,3})(`{3,}|~{3,})(.*)$")
# A list item's first line: its marker, then the item's content.
_LIST_RE = re.compile(r"^( *)([-*+]|\d{1,9}[.)])( +)(.*)$")
# Where GitHub may null a linked issue of the bulk read, with an ``errors``
# entry pointing at it: under one open issue, its parent or one node of its
# blocker list.
_OPEN_NODES_PATH = ["repository", "issues", "nodes"]
# The same, for a blocker of a sub-issue of an epic, then for one of the epic's own.
_SUB_NODES_PATH = ["repository", "issue", "subIssues", "nodes"]
_OWN_BLOCKERS_PATH = ["repository", "issue", "blockedBy", "nodes"]
_RUN_ERRORS = (OSError, subprocess.SubprocessError)


class LinkError(Exception):
    """``gh`` answered, and the answer is unusable.

    Raised only for a non-zero exit, unparseable JSON, a GraphQL
    ``errors`` field, a null issue, a missing key or a value of the wrong
    shape. An exception raised by the subprocess call itself (``OSError``
    when ``gh`` is missing) propagates unchanged.
    """


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def _int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"expected an integer, got {value!r}")
    return value


def _str(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise TypeError(f"expected a string, got {value!r}")
    return value


def _ref(node: Any) -> dict[str, Any]:
    """An issue reference reduced to its number and lower-case state."""
    state = node["state"]
    if not isinstance(state, str):
        raise TypeError(f"expected a state, got {state!r}")
    return {"number": _int(node["number"]), "state": state.lower()}


def _blocker_ref(node: Any) -> dict[str, Any]:
    """A blocker reference: number, title, lower-case state, close reason and time.

    ``state_reason`` is GitHub's ``stateReason`` in lower case for a closed
    blocker (``completed``, ``not_planned``, ``duplicate``), ``""`` when
    GitHub sends ``null`` for a closed one (an old issue — it counts as
    done), and ``""`` for an open one whatever GitHub sends. ``closed_at``
    is GitHub's ``closedAt`` (``None`` when null). Every key is read
    strictly.
    """
    ref = _ref(node)
    reason = node["stateReason"]
    if reason is not None and not isinstance(reason, str):
        raise TypeError(f"expected a state reason, got {reason!r}")
    closed_at = node["closedAt"]
    return {
        "number": ref["number"],
        "title": _str(node["title"]),
        "state": ref["state"],
        "state_reason": (reason or "").lower() if ref["state"] == "closed" else "",
        "closed_at": None if closed_at is None else _str(closed_at),
    }


def _repo(node: Any) -> str:
    return _str(node["repository"]["nameWithOwner"]).lower()


def _outside(nodes: list[Any], own: str) -> list[dict[str, Any]]:
    """The open blockers among ``nodes`` that are of another repository than ``own``: each a blocker reference
    (:func:`_blocker_ref`) plus its ``repository``, in the order of their repository, then of their number."""
    found = [
        {**_blocker_ref(node), "repository": _str(node["repository"]["nameWithOwner"])}
        for node in nodes
        if node is not None and _repo(node) != own
    ]
    return sorted(
        (ref for ref in found if ref["state"] != "closed"), key=lambda ref: (ref["repository"], ref["number"])
    )


def shown(ref: dict[str, Any]) -> str:
    """How a blocker is shown: ``#<N>``, or ``<owner>/<repo>#<N>`` for one of ``outside_blockers``."""
    return f"{ref.get('repository') or ''}#{ref['number']}"


def _error_path(error: Any) -> list[Any]:
    path = error.get("path") if isinstance(error, dict) else None
    return path if isinstance(path, list) else []


def _on_an_open_issue_parent(error: Any) -> bool:
    path = _error_path(error)
    return path[:3] == _OPEN_NODES_PATH and len(path) >= 5 and path[4] == "parent"


def _on_a_blocker(error: Any, issues: list[Any]) -> bool:
    """Whether ``error`` is on one blocker of one of the issues that the path ``issues`` lists."""
    path, at = _error_path(error), len(issues)
    return path[:at] == issues and len(path) >= at + 4 and path[at + 1 : at + 3] == ["blockedBy", "nodes"]


def _nodes(connection: Any) -> list[Any]:
    if connection is None:
        return []
    nodes = connection["nodes"]
    if nodes is None:
        return []
    if not isinstance(nodes, list):
        raise TypeError(f"expected a list, got {nodes!r}")
    return nodes


def _labels(node: Any) -> list[str]:
    """The names of the labels of an issue."""
    return [_str(label["name"]) for label in _nodes(node["labels"])]


def graphql(args: list[str], *, stdin: int | None = None) -> Any:
    """Run ``gh api graphql`` and parse its answer; :class:`LinkError` when unusable.

    ``gh`` exits 1 as soon as the answer holds ``errors``, even on one node of
    a list: such an answer is given back, and the caller says which errors it
    takes.
    """
    result = run_gh(["api", "graphql", *args], check=False, stdin=stdin)
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        data = None
        if result.returncode == 0:
            raise LinkError(f"unparseable answer: {exc}") from exc
    partial = isinstance(data, dict) and data.get("data") and data.get("errors")
    if result.returncode != 0 and not partial:
        raise LinkError(result.stderr.strip() or f"gh api graphql exited {result.returncode}")
    return data


def _parent_ref(node: Any) -> dict[str, Any] | None:
    """The parent of the issue ``node``, ``{"number", "state", "labels"}``; ``None`` without one in its repository."""
    parent = node["parent"]
    if parent is None or _repo(parent) != _repo(node):
        return None
    return {**_ref(parent), "labels": _labels(parent)}


def _read_issue_node(query: str, issue: int, *, stdin: int | None = None) -> Any:
    """The node of ``issue`` that ``query`` asks for; :class:`LinkError` for any ``errors`` entry, or no such issue."""
    data = graphql(
        ["-f", f"query={query}", "-F", "owner={owner}", "-F", "name={repo}", "-F", f"number={issue}"],
        stdin=stdin,
    )
    if data.get("errors"):
        raise LinkError(f"GraphQL errors: {json.dumps(data['errors'])}")
    node = data["data"]["repository"]["issue"]
    if node is None:
        raise LinkError(f"issue #{issue} not found")
    return node


def read_links(issue: int, *, stdin: int | None = None) -> dict[str, Any]:
    """Read an issue's title, state, labels, body and links in ONE GraphQL call.

    Returns ``{"issue", "title", "state", "labels", "parent", "blocked_by",
    "outside_blockers", "body"}``: ``parent`` is ``{"number", "state", "labels"}`` or ``None``;
    ``blocked_by`` lists every blocker, open or closed, ascending, each
    ``{"number", "title", "state", "state_reason", "closed_at"}`` (see
    :func:`_blocker_ref`) with a lower-case state, as the issue's own; ``labels`` is a list
    of names. A null title or body becomes ``""``, a null list ``[]``.

    Only links inside the issue's own repository are this pipeline's
    links: a parent or blocker in another repository is left out — its
    number would otherwise be read as a local issue. The blockers of
    another repository that are open hold the issue back all the same:
    ``outside_blockers`` lists them (:func:`_outside`); one that is closed
    is said nowhere.

    Raises :class:`LinkError` when the answer is unusable. Any ``errors``
    entry makes it so, and so does a blocker GitHub answers as null (an
    issue the token cannot see, or a failure on that node): a link that
    cannot be read is never read as "no link". Lets an exception of the
    subprocess call propagate.
    """
    try:
        node = _read_issue_node(QUERY, issue, stdin=stdin)
        own = _repo(node)
        nodes = _nodes(node["blockedBy"])
        if None in nodes:
            raise LinkError(f"issue #{issue} has a blocker GitHub does not show")
        blockers = [_blocker_ref(n) for n in nodes if _repo(n) == own]
        blockers.sort(key=lambda ref: ref["number"])
        return {
            "issue": _int(node["number"]),
            "title": _str(node["title"]),
            "state": _ref(node)["state"],
            "labels": _labels(node),
            "parent": _parent_ref(node),
            "blocked_by": blockers,
            "outside_blockers": _outside(nodes, own),
            "body": _str(node["body"]),
        }
    except (KeyError, TypeError, AttributeError) as exc:
        raise LinkError(f"unexpected answer shape: {exc!r}") from exc


def _blockers(node: Any) -> dict[str, Any]:
    """The blockers of an issue of a bulk read: ``blocked_by``, those of its own repository, ascending;
    ``outside_blockers``, the open ones of another (:func:`_outside`); and ``hidden_blockers``, how many the token cannot
    see."""
    own = _repo(node)
    nodes = _nodes(node["blockedBy"])
    seen = [_blocker_ref(n) for n in nodes if n is not None and _repo(n) == own]
    return {
        "blocked_by": sorted(seen, key=lambda ref: ref["number"]),
        "outside_blockers": _outside(nodes, own),
        "hidden_blockers": nodes.count(None),
    }


def _open_issue(node: Any) -> dict[str, Any]:
    """One open issue of the bulk read (see :func:`read_open_issues`)."""
    own = _repo(node)
    parent = node["parent"]
    parent_ref = None
    if parent is not None and _repo(parent) == own:
        parent_ref = {"number": _int(parent["number"]), "title": _str(parent["title"])}
    return {
        "number": _int(node["number"]),
        "title": _str(node["title"]),
        "created_at": _str(node["createdAt"]),
        "labels": _labels(node),
        "parent": parent_ref,
        **_blockers(node),
    }


def read_open_issues() -> list[dict[str, Any]]:
    """Every open issue of the repository with its links.

    One paginated GraphQL query (:data:`OPEN_QUERY`), 100 per page, newest
    first: page 1 without a cursor, then ``-f cursor=<endCursor>`` until
    ``hasNextPage`` is false. Each item is ``{"number", "title",
    "created_at", "labels", "parent", "blocked_by", "outside_blockers",
    "hidden_blockers"}``: ``parent`` is ``{"number", "title"}`` or ``None``; ``blocked_by`` lists
    blocker refs ascending, each ``{"number", "title", "state",
    "state_reason", "closed_at"}`` (see :func:`_blocker_ref`).

    Same-repository rule as :func:`read_links`. A linked issue the token
    cannot see (a null node, with an ``errors`` entry on it) is not fatal
    here — one issue must not hide the whole list: a hidden parent gives
    ``parent: None``; a hidden blocker is counted in ``hidden_blockers``
    and left out of ``blocked_by``. Any other ``errors`` entry is fatal.

    Raises :class:`LinkError` when an answer is unusable; lets an exception
    of the subprocess call propagate.
    """
    issues: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        args = ["-f", f"query={OPEN_QUERY}", "-F", "owner={owner}", "-F", "name={repo}"]
        if cursor is not None:
            # `-f`: a cursor is an opaque string, never a number.
            args += ["-f", f"cursor={cursor}"]
        data = graphql(args)
        try:
            errors = data.get("errors") or []
            if not isinstance(errors, list):
                raise LinkError(f"GraphQL errors: {json.dumps(errors)}")
            fatal = [e for e in errors if not (_on_an_open_issue_parent(e) or _on_a_blocker(e, _OPEN_NODES_PATH))]
            if fatal:
                raise LinkError(f"GraphQL errors: {json.dumps(fatal)}")
            connection = data["data"]["repository"]["issues"]
            issues += [_open_issue(node) for node in _nodes(connection)]
            page = connection["pageInfo"]
            if not page["hasNextPage"]:
                return issues
            cursor = _str(page["endCursor"])
            if not cursor:
                raise LinkError("a next page without a cursor")
        except (KeyError, TypeError, AttributeError) as exc:
            raise LinkError(f"unexpected answer shape: {exc!r}") from exc


def _sub_issue(node: Any) -> dict[str, Any]:
    """One task of an epic, or the epic itself (see :func:`read_epic`)."""
    return {
        **_ref(node),
        "title": _str(node["title"]),
        "state_reason": _str(node["stateReason"]).lower(),
        "labels": _labels(node),
        **_blockers(node),
    }


def read_epic(issue: int) -> dict[str, Any]:
    """The issue, its title and its labels, with its sub-issues in their order, in ONE GraphQL call.

    Returns ``{"issue", "title", "labels", "tasks", "own"}``, ``own`` being
    the issue itself in the shape of a task, for one led alone. Each task is
    ``{"number", "title", "state", "state_reason", "labels", "blocked_by",
    "outside_blockers", "hidden_blockers"}``: ``state_reason`` is GitHub's ``stateReason`` in
    lower case, also for an open issue (``reopened``), ``""`` when null; the
    blockers are those of :func:`read_open_issues`.

    Same-repository rule as :func:`read_links`. A blocker the token cannot
    see is counted in ``hidden_blockers``; a sub-issue it cannot see, as any
    other ``errors`` entry, makes the answer unusable. Raises
    :class:`LinkError` then; lets an exception of the subprocess call
    propagate.
    """
    data = graphql(["-f", f"query={EPIC_QUERY}", "-F", "owner={owner}", "-F", "name={repo}", "-F", f"number={issue}"])
    try:
        fatal = [
            error
            for error in data.get("errors") or []
            if not _on_a_blocker(error, _SUB_NODES_PATH) and _error_path(error)[:4] != _OWN_BLOCKERS_PATH
        ]
        if fatal:
            raise LinkError(f"GraphQL errors: {json.dumps(fatal)}")
        node = data["data"]["repository"]["issue"]
        if node is None:
            raise LinkError(f"issue #{issue} not found")
        own = _repo(node)
        nodes = _nodes(node["subIssues"])
        if None in nodes:
            raise LinkError(f"issue #{issue} has a sub-issue GitHub does not show")
        return {
            "issue": _int(node["number"]),
            "title": _str(node["title"]),
            "labels": _labels(node),
            "tasks": [_sub_issue(n) for n in nodes if _repo(n) == own],
            "own": _sub_issue(node),
        }
    except (KeyError, TypeError, AttributeError) as exc:
        raise LinkError(f"unexpected answer shape: {exc!r}") from exc


def read_pull_requests(branches: Sequence[str]) -> list[list[dict[str, Any]]]:
    """The pull requests of each of ``branches``, open or not, in ONE GraphQL call, one alias per branch.

    For each branch, in the order given, ``[{"number", "url", "state"}]``,
    the newest first, ``state`` in GitHub's upper case. One from a fork,
    where anyone may give a branch this name, is left out. No branch, no
    call: GitHub refuses an empty selection. Raises :class:`LinkError`
    when the answer is unusable, any ``errors`` entry included; lets an
    exception of the subprocess call propagate.
    """
    if not branches:
        return []
    asked = " ".join(f"b{index}:{BRANCH_PRS % json.dumps(branch)}" for index, branch in enumerate(branches))
    query = "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){" + asked + "}}"
    data = graphql(["-f", f"query={query}", "-F", "owner={owner}", "-F", "name={repo}"])
    try:
        if data.get("errors"):
            raise LinkError(f"GraphQL errors: {json.dumps(data['errors'])}")
        found = data["data"]["repository"]
        return [
            [
                {"number": _int(pr["number"]), "url": _str(pr["url"]), "state": _str(pr["state"])}
                for pr in found[f"b{index}"]["nodes"]
                if not pr["isCrossRepository"]
            ]
            for index in range(len(branches))
        ]
    except (KeyError, TypeError, AttributeError) as exc:
        raise LinkError(f"unexpected answer shape: {exc!r}") from exc


def read_epic_above(issue: int) -> dict[str, Any] | None:
    """The nearest issue above ``issue`` that is an epic, ``{"number", "state"}``, ``None`` with none up to the top.

    One call per issue on the way, which reads its parent alone, by the rules of :func:`read_links`: a blocker that the
    token cannot see does not count here. Raises what :func:`read_links` raises.
    """
    while True:
        try:
            parent = _parent_ref(_read_issue_node(PARENT_QUERY, issue))
        except (KeyError, TypeError, AttributeError) as exc:
            raise LinkError(f"unexpected answer shape: {exc!r}") from exc
        if parent is None:
            return None
        if targets.is_epic(parent["labels"]):
            return {"number": parent["number"], "state": parent["state"]}
        issue = parent["number"]


def read_dependents(issue: int) -> list[dict[str, Any]]:
    """The open issues that ``issue`` blocks, ascending, each ``{"number", "title"}``.

    Its own sub-issues and an epic's tasks are among them when they wait
    for it. Read from :func:`read_open_issues`, so its rules hold: the same
    repository only, and an issue the token cannot see is left out. Raises
    what it raises.
    """
    found = [
        {"number": other["number"], "title": other["title"]}
        for other in read_open_issues()
        if any(ref["number"] == issue for ref in other["blocked_by"])
    ]
    return sorted(found, key=lambda ref: ref["number"])


def filed_already(
    open_issues: list[dict[str, Any]], title: str, opening: str, *parents: int
) -> tuple[list[int], list[tuple[int, Exception]]]:
    """The open issues an earlier run filed as ``title`` under one of ``parents``, lowest first.

    The adoption rule of every script that files a linked issue: the exact
    title, no other parent than ``parents``, and a body whose first line is
    ``opening``. The caller adopts the lowest number and reports the others
    as duplicates. A body that cannot be read is returned in the second
    list with its error, so the caller decides whether that stops it.
    """
    found: list[int] = []
    failed: list[tuple[int, Exception]] = []
    for other in open_issues:
        if other["number"] in parents or other["title"] != title:
            continue
        if other["parent"] is not None and other["parent"]["number"] not in parents:
            continue
        try:
            body = read_links(other["number"])["body"]
        except (LinkError, *_RUN_ERRORS) as exc:
            failed.append((other["number"], exc))
            continue
        if body.split("\n", 1)[0].strip() == opening:
            found.append(other["number"])
    return sorted(found), failed


# ---------------------------------------------------------------------------
# Writing the links
# ---------------------------------------------------------------------------


def _rest_id(number: int) -> tuple[int | None, str]:
    """The REST ``id`` of an issue (not its number), or ``(None, gh's error line)``."""
    result = run_gh(["api", f"{ISSUES}{number}", "--jq", ".id"], check=False)
    if result.returncode != 0:
        return None, result.stderr.strip()
    try:
        return int(result.stdout.strip()), ""
    except ValueError:
        return None, f"unexpected id answer: {result.stdout.strip()!r}"


def _link(kind: str, target: int, status: str, detail: str = "") -> dict[str, Any]:
    return {"type": kind, "target": target, "status": status, "detail": detail}


def _has_link(links: dict[str, Any], kind: str, target: int) -> bool:
    if kind == "parent":
        return links["parent"] is not None and links["parent"]["number"] == target
    return any(ref["number"] == target for ref in links["blocked_by"])


def _post(issue: int, kind: str, target: int, *, replace_parent: bool = False) -> dict[str, Any]:
    """Post one missing link; on a refusal, read once more to classify it.

    ``replace_parent`` makes a sub-issue POST move a child that has another
    parent (GitHub's ``replace_parent``).
    """
    rest_id, error = _rest_id(issue if kind == "parent" else target)
    if rest_id is None:
        return _link(kind, target, "failed", error)
    if kind == "parent":
        cmd = ["api", "-X", "POST", f"{ISSUES}{target}/sub_issues", "-F", f"sub_issue_id={rest_id}"]
        if replace_parent:
            cmd += ["-F", "replace_parent=true"]
    else:
        cmd = ["api", "-X", "POST", f"{ISSUES}{issue}/dependencies/blocked_by", "-F", f"issue_id={rest_id}"]
    result = run_gh(cmd, check=False)
    if result.returncode == 0:
        return _link(kind, target, "added")
    error = result.stderr.strip()
    # A 422 does not say whether the link exists (a duplicate, or a stale
    # first read) or was refused: the links themselves say.
    try:
        if _has_link(read_links(issue), kind, target):
            return _link(kind, target, "already")
    except (LinkError, *_RUN_ERRORS):
        pass
    return _link(kind, target, "failed", error)


def _try_post(issue: int, kind: str, target: int, *, replace_parent: bool = False) -> dict[str, Any]:
    """:func:`_post`, with ``gh`` vanishing mid-run failing this link only."""
    try:
        return _post(issue, kind, target, replace_parent=replace_parent)
    except _RUN_ERRORS as exc:
        return _link(kind, target, "failed", str(exc) or repr(exc))


def add_links(
    issue: int, parent: int | None = None, blocked_by: Sequence[int] = (), *, replace_parent: bool = False
) -> list[dict[str, Any]]:
    """Add the missing links of ``issue``; return one status per requested link.

    Each entry is ``{"type": "parent"|"blocked_by", "target", "status":
    "added"|"already"|"failed", "detail"}``. A link that exists is
    ``already`` and is not posted; an issue that has another parent is
    re-parented only with ``replace_parent``, and then leaves that parent;
    a repeated blocker is linked once; one failed link
    — ``gh`` vanishing in the middle of the run included — never stops
    the others. Raises :class:`LinkError` when the current links cannot
    be read (and lets the subprocess error of that first read propagate).
    """
    current = read_links(issue)
    links: list[dict[str, Any]] = []
    if parent is not None:
        existing = current["parent"]
        if existing is not None and existing["number"] == parent:
            links.append(_link("parent", parent, "already"))
        elif existing is not None and not replace_parent:
            links.append(_link("parent", parent, "failed", f"already a sub-issue of #{existing['number']}"))
        else:
            links.append(_try_post(issue, "parent", parent, replace_parent=existing is not None))
    for blocker in dict.fromkeys(blocked_by):
        if _has_link(current, "blocked_by", blocker):
            links.append(_link("blocked_by", blocker, "already"))
        else:
            links.append(_try_post(issue, "blocked_by", blocker))
    return links


# ---------------------------------------------------------------------------
# Issue bodies
# ---------------------------------------------------------------------------


def fenced_lines(lines: list[str]) -> list[bool]:
    """One flag per line: true inside a code fence, its delimiter lines included.

    Each line may carry its line ending or not. Fences follow CommonMark:
    a closing fence uses the opening one's character, is at least as long
    and carries no info string; a backtick fence's info string holds no
    backtick (```` ```x``` ```` is inline code, not a fence); a fence may
    open on a list item's first line (``- ```` ``, ``1. ```` ``) or inside
    the item, and then ends with the item — at the first non-blank line
    indented less than the item's content; a top-level fence left open
    runs to the end.
    """
    flags: list[bool] = []
    fence = ""
    fence_col = 0
    items: list[int] = []
    for text in lines:
        indent = len(text) - len(text.lstrip(" "))
        blank = not text.strip()
        if fence and not (fence_col and not blank and indent < fence_col):
            match = _FENCE_RE.match(text[fence_col:])
            run, info = (match.group(2), match.group(3)) if match else ("", "x")
            if run[:1] == fence[0] and len(run) >= len(fence) and not info.strip():
                fence = ""
            flags.append(True)
            continue
        fence = ""  # a list item's fence ends with the item
        if not blank:
            while items and indent < items[-1]:
                items.pop()
        item = _LIST_RE.match(text)
        if item:
            items.append(len(item.group(1)) + len(item.group(2)) + len(item.group(3)))
            content = item.group(4)
        else:
            content = text[items[-1] :] if items else text
        match = _FENCE_RE.match(content)
        if match and not (match.group(2)[0] == "`" and "`" in match.group(3)):
            fence, fence_col = match.group(2), (items[-1] if items else 0)
            flags.append(True)
            continue
        flags.append(False)
    return flags


def sections(text: str) -> list[dict[str, str]]:
    """The ``## <title>`` sections of a page, each ``{"title", "text"}``; a heading inside a code fence is text. What
    comes before the first is no section."""
    lines = text.splitlines()
    found: list[dict[str, Any]] = []
    for line, inside in zip(lines, fenced_lines(lines), strict=True):
        if not inside and line.startswith("## "):
            found.append({"title": line[3:].strip(), "lines": []})
        elif found:
            found[-1]["lines"].append(line)
    return [{"title": part["title"], "text": "\n".join(part["lines"]).strip()} for part in found]


def without_fences(text: str) -> str:
    """``text`` with each line of a code fence blanked (:func:`fenced_lines`); the line count is kept."""
    lines = text.split("\n")
    return "\n".join("" if fenced else line for line, fenced in zip(lines, fenced_lines(lines), strict=True))


def _rest_body(issue: int) -> str | None:
    """The issue's body as GitHub holds it now, or ``None`` when unreadable."""
    result = run_gh(["api", f"{ISSUES}{issue}"], check=False)
    if result.returncode != 0:
        return None
    try:
        return _str(json.loads(result.stdout).get("body"))
    except json.JSONDecodeError, AttributeError, TypeError:
        return None


def _normalized(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").split("\n")).strip()


def _body_unchanged(issue: int, body: str) -> str | None:
    """``None`` when the issue's body is still ``body``; else why it cannot be written.

    Read once more right before writing a body whole: an edit made in the
    meantime (the web UI) wins. The reason is ``"could not be read
    again"`` or ``"was edited meanwhile"``.
    """
    current = _rest_body(issue)
    if current is None:
        return "could not be read again"
    if _normalized(current) != _normalized(body):
        return "was edited meanwhile"
    return None


def retitle_and_mark(issue: int, title: str, marker: str, *, known_title: str, known_body: str) -> dict[str, Any]:
    """Set the title of ``issue`` and put ``marker`` as its body's first line.

    ``known_title`` and ``known_body`` are the values the caller read.
    Returns ``{"retitled", "marked", "status", "detail"}``: ``status`` is
    ``"unchanged"`` (the title is ``title`` and the body's first line is
    the marker — no call is made), ``"updated"`` or ``"failed"``;
    ``retitled`` and ``marked`` say what this call wrote. The one PATCH
    always sends both ``title=`` and ``body=``. The marked body is the
    marker, a blank line, then the body as read, in the body's own line
    ending; an empty body becomes the marker alone. A body edited since it
    was read is never overwritten (``failed``). Never raises the errors it
    expects: ``gh`` vanishing in the middle is ``failed`` too.
    """
    retitle = known_title != title
    mark = known_body.partition("\n")[0].rstrip("\r") != marker
    if not retitle and not mark:
        return {"retitled": False, "marked": False, "status": "unchanged", "detail": ""}
    body = known_body
    if mark:
        eol = "\r\n" if "\r\n" in known_body else "\n"
        body = marker + eol + eol + known_body if known_body else marker
    try:
        reason = _body_unchanged(issue, known_body)
        if reason is not None:
            return {"retitled": False, "marked": False, "status": "failed", "detail": f"its body {reason}"}
        result = run_gh(
            ["api", "-X", "PATCH", f"{ISSUES}{issue}", "-f", f"title={title}", "-f", f"body={body}"], check=False
        )
    except _RUN_ERRORS as exc:
        return {"retitled": False, "marked": False, "status": "failed", "detail": str(exc) or repr(exc)}
    if result.returncode != 0:
        detail = result.stderr.strip() or f"gh api exited {result.returncode}"
        return {"retitled": False, "marked": False, "status": "failed", "detail": detail}
    return {"retitled": retitle, "marked": mark, "status": "updated", "detail": ""}


# ---------------------------------------------------------------------------
# Removing a link
# ---------------------------------------------------------------------------


def _delete(issue: int, blocker: int) -> dict[str, Any]:
    rest_id, error = _rest_id(blocker)
    if rest_id is None:
        return _link("blocked_by", blocker, "failed", error)
    result = run_gh(["api", "-X", "DELETE", f"{ISSUES}{issue}/dependencies/blocked_by/{rest_id}"], check=False)
    if result.returncode != 0:
        return _link("blocked_by", blocker, "failed", result.stderr.strip() or f"gh api exited {result.returncode}")
    return _link("blocked_by", blocker, "removed")


def remove_links(issue: int, blocked_by: Sequence[int]) -> list[dict[str, Any]]:
    """Delete the "blocked by" links of ``issue`` toward ``blocked_by``.

    Returns one entry per requested blocker, shaped as in
    :func:`add_links`, with the status ``"removed"``, ``"absent"`` (no
    such link — nothing is written) or ``"failed"``. One failed link —
    ``gh`` vanishing in the middle included — never stops the others.
    Raises :class:`LinkError` when the current links cannot be read (and
    lets the subprocess error of that first read propagate).
    """
    current = read_links(issue)
    links: list[dict[str, Any]] = []
    for blocker in dict.fromkeys(blocked_by):
        if not _has_link(current, "blocked_by", blocker):
            links.append(_link("blocked_by", blocker, "absent"))
            continue
        try:
            links.append(_delete(issue, blocker))
        except _RUN_ERRORS as exc:
            links.append(_link("blocked_by", blocker, "failed", str(exc) or repr(exc)))
    return links


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def positive(raw: str) -> int:
    """argparse ``type``: a positive issue number."""
    try:
        value = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an issue number: {raw!r}") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"issue number must be positive, got {value}")
    return value


def positive_list(raw: str) -> list[int]:
    """argparse ``type`` for ``--blocked-by``: comma-separated positive integers."""
    return [positive(part.strip()) for part in raw.split(",")]


def _cmd_dependents(args: argparse.Namespace) -> int:
    try:
        dependents = read_dependents(args.issue)
    except (LinkError, *_RUN_ERRORS) as exc:
        output_json({"error": "the issues that wait for it could not be read", "detail": str(exc) or repr(exc)})
        return 2
    output_json({"issue": args.issue, "dependents": dependents})
    return 0


def _cmd_epic(args: argparse.Namespace) -> int:
    try:
        epic = read_epic_above(args.issue)
    except (LinkError, *_RUN_ERRORS) as exc:
        output_json({"error": "an issue on the way up could not be read", "detail": str(exc) or repr(exc)})
        return 2
    output_json({"issue": args.issue, "epic": epic})
    return 0


def _cmd_retitle(args: argparse.Namespace) -> int:
    try:
        known = read_links(args.issue)
    except (LinkError, *_RUN_ERRORS) as exc:
        output_json({"error": "the issue could not be read", "detail": str(exc) or repr(exc)})
        return 2
    result = retitle_and_mark(args.issue, args.title, args.mark, known_title=known["title"], known_body=known["body"])
    output_json({"issue": args.issue, **result})
    return 1 if result["status"] == "failed" else 0


def _one_line(raw: str) -> str:
    """argparse ``type`` for ``--title`` and ``--mark``: one line, not blank."""
    if not raw.strip() or "\n" in raw or "\r" in raw:
        raise argparse.ArgumentTypeError(f"expected one line of text, got {raw!r}")
    return raw


def _cmd_links(args: argparse.Namespace) -> int:
    try:
        if args.command == "remove":
            links = remove_links(args.issue, args.blocked_by)
        else:
            links = add_links(
                args.issue, parent=args.parent, blocked_by=args.blocked_by or [], replace_parent=args.replace_parent
            )
    except (LinkError, *_RUN_ERRORS) as exc:
        output_json({"error": "issue links could not be read", "detail": str(exc) or repr(exc)})
        return 2
    output_json({"issue": args.issue, "links": links})
    return 1 if any(link["status"] == "failed" for link in links) else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read and write an issue's native GitHub links.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("add", "remove"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--issue", type=positive, required=True)
        if name == "add":
            cmd.add_argument("--parent", type=positive, default=None)
            cmd.add_argument("--replace-parent", action="store_true")
        # `extend`: a repeated flag adds its values.
        cmd.add_argument("--blocked-by", type=positive_list, action="extend", default=None, required=name == "remove")
    sub.add_parser("dependents").add_argument("--issue", type=positive, required=True)
    sub.add_parser("epic").add_argument("--issue", type=positive, required=True)
    retitle = sub.add_parser("retitle")
    retitle.add_argument("--issue", type=positive, required=True)
    retitle.add_argument("--title", type=_one_line, required=True)
    retitle.add_argument("--mark", type=_one_line, required=True)
    args = parser.parse_args(argv)
    if args.command == "dependents":
        return _cmd_dependents(args)
    if args.command == "epic":
        return _cmd_epic(args)
    if args.command == "retitle":
        return _cmd_retitle(args)
    if args.command == "add" and args.parent is None and not args.blocked_by:
        parser.error("add needs --parent or --blocked-by")
    if args.command == "add" and args.replace_parent and args.parent is None:
        parser.error("--replace-parent needs --parent")
    if getattr(args, "parent", None) == args.issue or args.issue in (args.blocked_by or []):
        parser.error(f"issue #{args.issue} cannot be its own parent or blocker")
    return _cmd_links(args)


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
