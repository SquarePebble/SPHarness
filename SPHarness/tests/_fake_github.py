"""The fake GitHub of the harness's tests: the one stand-in for ``gh``, in the test's process or as a program.

**In the process**, a :class:`FakeGitHub` stands in for ``utils.run``. **As a program**, for the scripts that a test
runs as subprocesses, :class:`Program` writes a ``gh`` in a directory of the test, to put first on ``PATH``, and its
state in a file: each call loads the state, asks the same class and saves it, one call at a time.

It is **stateful**: it keeps issues with their links, labels, pull requests, runs and comments, and a command changes
them as GitHub does. It answers what the scripts send, and only that: a command, an option or a field of ``--json`` that
it does not know raises :class:`Unanswered`, which no ``except Exception`` catches; the program writes it down, and
:meth:`Program.run` fails on it. A script that asks GitHub for something new teaches it here.

What it answers, each with the name of its family (:meth:`FakeGitHub.select`):

- ``gh api graphql``: ``read``, an issue and its links; ``bulk``, every open issue, paged by ``page_size``, newest first;
  ``epic``, an issue and its sub-issues, in the order the issues were added; ``prs``, the pull requests of several
  branches; ``queue``, a pull request and its merge queue;
- ``gh api``: ``id``, ``body``, ``patch``, ``post`` (the two links), ``delete`` (a "blocked by" link), ``comment`` (a
  comment replaced by its number), ``files`` (of a pull request, one page of ``page_size`` without ``--paginate``);
- ``gh issue view | list | create | edit | close``, ``gh label list | create``, ``gh repo view``, ``gh run list | view``,
  ``gh pr list | view | checks | create | comment | close | merge``: the family is the two words, but for ``create`` (an
  issue) and ``pr_list``;
- ``ls_remote``, ``git ls-remote --heads origin …``, answered from ``branches``.

As on GitHub: a sub-issue is refused when the child already has a parent, unless ``replace_parent=true`` moves it, and
a blocker when it is already there; a label that does not exist cannot be put on an issue; a pull request with no number
is the one of the current branch, ``branch`` when the test sets it, else git's in the ``cwd`` of the call; its last
commit is the one of its branch on the bare repository ``origin``, until it is merged; it is merged at the commit that
``--match-head-commit`` names, on ``origin``, by the kind of merge that is asked for; merged into the default branch, it closes the issue that
its text names (``Fixes #<N>``). A pull request is a plain dict in ``prs``, by branch, the newest first: a field that it
lacks has the value of :data:`PULL_REQUEST`; one that it holds, ``headRefOid`` and ``files`` included, is what is shown.

**The switches of a test.** A *key* names commands: the two words of one (``"pr view"``), the same with its fields
(``"pr view:state,baseRefName"``), ``"read"``, ``"read-again"`` (every read after the first one), ``"read:<issue>"``,
``"id:<n>"``, ``"post-parent"``, ``"post-blocker:<m>"``, ``"delete-blocker:<m>"``, ``"patch"``, ``"body"``, ``"create"``,
``"bulk"``, ``"ls-remote"``, ``"epic"``, ``"labels"`` (an issue's labels alone), ``"prs:<branch>"``, ``"queue"``,
``"files"``, ``"comment"``.

- ``only`` — the keys, or the families, that the scripts of the test may ask: any other command is unknown;
- ``refuse`` — the keys answered with a non-zero exit; ``explode``, raising ``OSError`` (``gh`` vanishing in the middle
  of a run); ``silent``, with nothing and exit 0;
- ``answers`` — for a key, the answers given in turn, the last one for good, in place of the state: an exit code, a
  stdout and a stderr; an exception, raised; or what the state is then, for ``run list`` its runs, for ``pr checks`` its
  checks, for ``pr view`` the fields that differ, shown as the state is;
- :meth:`FakeGitHub.during` — what happens on GitHub at the next command of a key, before or after its answer;
- ``merge_queue`` — a merge is accepted, and nothing moves;
- ``merge_methods`` — the kinds of merge that the repository allows, all three by default;
- ``new_pr`` — what a pull request made by ``gh pr create`` holds, beside its text;
- ``concurrent_edit`` — a body someone writes in the web UI right before the REST read that precedes a PATCH;
- ``lagging`` — the first ``lagging`` reads ignore the links the POSTs added (a stale read);
  :meth:`FakeGitHub.link_unseen` adds a link that only a non-lagging read shows;
- ``read_answer`` — a raw stdout returned by every read, for the shape tests; ``bulk_answers``, by the bulk reads, one
  per page, in order;
- ``hidden`` — the issues the token cannot see: null, with an ``errors`` entry, where an epic or one of its sub-issues
  is blocked by one.

Every command is recorded, in ``calls`` as its words and in ``log`` with how it was run.

**What is no fake GitHub**, and stays in its test: a stand-in that gives the same answer whatever it is asked, one that
only fails, and the replacement of a script's functions by a test of their caller, as long as it keeps no issue nor pull
request of its own. One that chooses its answer from the ``gh`` command, or keeps such a state, is a fake GitHub: use
this one. Standard library only: the program holds this module alone.
"""

from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

OWNER_REPO = "repos/{owner}/{repo}/issues/"
REPO_URL = "https://github.com/acme/sample"
ISSUE_URL = f"{REPO_URL}/issues/"
PULL_URL = f"{REPO_URL}/pull/"
STDERR_422 = "gh: Validation Failed (HTTP 422)"
BAD_GATEWAY = "gh: Bad Gateway (HTTP 502)"

# What a pull request is when the test, or its script, says nothing else; its keys are the fields that `--json` may ask.
PULL_REQUEST: dict[str, Any] = {
    "number": 0,
    "url": "",
    "title": "A pull request",
    "body": "",
    "state": "OPEN",
    "isDraft": False,
    "mergeable": "MERGEABLE",
    "mergeStateStatus": "CLEAN",
    "headRefName": "",
    "headRefOid": None,
    "baseRefName": None,  # the default branch
    "mergeCommit": None,
    "isCrossRepository": False,
    "headRepositoryOwner": {"login": "acme"},
    "comments": [],
    "files": [],
    "mergedAt": None,
}
ISSUE_FIELDS = ("number", "title", "body", "state", "stateReason", "labels", "url")
RUN_FIELDS = (
    *("name", "workflowName", "status", "conclusion", "databaseId", "workflowDatabaseId", "event", "url"),
    *("headBranch", "headSha"),
)
# The kinds of merge, by the field of `gh repo view` that says whether the repository allows each.
_METHODS = {"mergeCommitAllowed": "merge", "squashMergeAllowed": "squash", "rebaseMergeAllowed": "rebase"}
CHECK_FIELDS = ("name", "state", "bucket", "link")
# The fields that the `--json` of each command may ask: it asks at least one.
_FIELDS = {
    "issue view": ISSUE_FIELDS,
    "issue list": ISSUE_FIELDS,
    "label list": ("name",),
    "repo view": ("defaultBranchRef", "nameWithOwner", "url", *_METHODS),
    "run list": RUN_FIELDS,
    "run view": ("jobs",),
    "pr list": PULL_REQUEST,
    "pr view": PULL_REQUEST,
    "pr checks": CHECK_FIELDS,
}

# The options of each command: those that take a value, then the others.
_OPTIONS = {
    "api": ("-X -f -F --jq", "--paginate --silent"),
    "issue view": ("--json", ""),
    "issue list": ("--state --limit --json", ""),
    "issue create": ("--title --body --label", ""),
    "issue edit": ("--add-label --remove-label --body-file", ""),
    "issue close": ("--reason --comment", ""),
    "label list": ("--search --limit --json", ""),
    "label create": ("--color --description", ""),
    "repo view": ("--json --jq", ""),
    "run list": ("--commit --branch --workflow --status --limit --json", ""),
    "run view": ("--json", ""),
    "pr list": ("--head --state --limit --json", ""),
    "pr view": ("--json --jq", ""),
    "pr checks": ("--json", ""),
    "pr create": ("--title --body --base --head", ""),
    "pr comment": ("--body-file", ""),
    "pr close": ("--comment", ""),
    "pr merge": ("--match-head-commit", "--merge --squash --rebase --admin"),
}
# The options that the scripts always give, by family, with their one value when it matters.
_ALWAYS: dict[str, dict[str, str | None]] = {
    "issue list": {"--state": "open"},
    "pr comment": {"--body-file": "-"},  # the text is on the standard input
    "comment": {"-F": "body=@-"},  # the same: `-f` would send "@-" itself
    "pr merge": {"--match-head-commit": None},
}
# What a refused command answers, where it is not `BAD_GATEWAY` with exit 1.
_REFUSALS = {
    "read": (1, "", "gh: Could not resolve to an Issue (HTTP 502)"),
    "ls_remote": (128, "", "fatal: unable to access origin"),
    "id": (1, "", "gh: Not Found (HTTP 404)"),
    "post": (1, '{"message": "Validation Failed"}', STDERR_422),
    "delete": (1, '{"message": "Not Found"}', "gh: Not Found (HTTP 404)"),
    "patch": (1, "", "gh: Forbidden (HTTP 403)"),
    "create": (1, "", "gh: could not create issue"),
    "pr merge": (1, "", "GraphQL: Pull request is not mergeable (mergePullRequest)"),
}
_CLOSES = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?) #(\d+)", re.IGNORECASE)
_run = subprocess.run  # the real one, whatever a test puts in its place

Response = tuple[int, str, str]


class Unanswered(BaseException):
    """The scripts asked GitHub for something that the fake does not know: the test fails, whatever its caller catches."""


class _Refused(Exception):
    """GitHub's own refusal: a non-zero exit, and why."""


class Call(NamedTuple):
    """One command, and how it was run."""

    cmd: list[str]
    cwd: str | None
    input: str | None
    check: bool


@dataclass
class FakeIssue:
    """One issue of the fake repository."""

    number: int
    title: str = "An issue"
    body: str = ""
    labels: list[str] = field(default_factory=list)
    state: str = "OPEN"
    repo: str = "acme/sample"
    parent: int | None = None
    blocked_by: list[int] = field(default_factory=list)
    # ``"auto"`` is ``COMPLETED`` for a closed issue, ``None`` for an
    # open one (GitHub's ``stateReason``); a closed issue gets a close time.
    state_reason: str | None = "auto"
    closed_at: str | None = None
    created_at: str = "2026-01-01T00:00:00Z"
    comments: list[dict[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.labels, self.blocked_by = list(self.labels), list(self.blocked_by)  # its own: a command changes them
        if self.state_reason == "auto":
            self.state_reason = "COMPLETED" if self.state == "CLOSED" else None
        if self.state == "CLOSED" and self.closed_at is None:
            self.closed_at = "2026-01-02T00:00:00Z"

    @property
    def rest_id(self) -> int:
        # Above 2**31 on purpose: this repository's real ids are.
        return 6_700_000_000 + self.number

    @property
    def url(self) -> str:
        return f"{ISSUE_URL}{self.number}"


class _Asked:
    """A command, read: its family, its words, its options and the fields of its ``--json``. What it asks is checked
    here, whatever GitHub holds and answers."""

    def __init__(self, cmd: list[str]) -> None:
        self.cmd = cmd
        self.family = ""
        self.words: list[str] = []
        self.options: dict[str, list[str]] = {}
        self.fields: list[str] = []
        if cmd[:3] == ["git", "ls-remote", "--heads"]:
            self.family = "ls_remote"
            return
        name = "api" if cmd[:2] == ["gh", "api"] else " ".join(cmd[1:3])
        if cmd[:1] != ["gh"] or name not in _OPTIONS:
            raise Unanswered(f"the fake GitHub does not know this command: {cmd}")
        valued, others = (options.split() for options in _OPTIONS[name])
        rest = iter(cmd[1 + len(name.split()) :])
        for word in rest:
            if word in valued:
                self.options.setdefault(word, []).append(next(rest, ""))
            elif word in others:
                self.options[word] = []
            elif word.startswith("-"):
                raise Unanswered(f"the fake GitHub does not know the option {word}: {cmd}")
            else:
                self.words.append(word)
        self.family = (
            self._api_family() if name == "api" else {"issue create": "create", "pr list": "pr_list"}.get(name, name)
        )
        for option, value in _ALWAYS.get(self.family, {}).items():
            if option not in self.options or (value is not None and self.get(option) != value):
                raise Unanswered(f"the fake GitHub wants {option} {value or ''}: {cmd}")
        if name in _FIELDS:
            self.fields = self.get("--json", "").split(",")
            unknown = [field for field in self.fields if field not in _FIELDS[name]]
            if unknown or self.get("--jq", f".{self.fields[0]}").removeprefix(".") not in self.fields:
                raise Unanswered(f"the fake GitHub does not know these fields, {unknown}, or their --jq: {cmd}")

    def _api_family(self) -> str:
        path, method = self.words[0], self.get("-X", "GET")
        if path == "graphql":
            query = self.field("query")
            known = {"isInMergeQueue": "queue", "issues(": "bulk", "pullRequests(": "prs", "subIssues(": "epic"}
            for text, family in {**known, "issue(number:": "read"}.items():
                if text in query:
                    return family
        issue = re.escape(OWNER_REPO)
        for pattern, wanted, jq, family in (
            (rf"{issue}\d+", "GET", ".id", "id"),
            (rf"{issue}\d+", "GET", None, "body"),
            (rf"{issue}\d+", "PATCH", None, "patch"),
            (rf"{issue}\d+/(sub_issues|dependencies/blocked_by)", "POST", None, "post"),
            (rf"{issue}\d+/dependencies/blocked_by/\d+", "DELETE", None, "delete"),
            (rf"{issue}comments/\d+", "PATCH", None, "comment"),
            (r"repos/\{owner\}/\{repo\}/pulls/\d+/files\?per_page=100", "GET", ".[].filename", "files"),
        ):
            if re.fullmatch(pattern, path) and (method, self.get("--jq")) == (wanted, jq):
                return family
        raise Unanswered(f"the fake GitHub does not know this call of the API: {self.cmd}")

    def get(self, option: str, default: Any = None) -> Any:
        """The value of ``option``, given once."""
        return self.options.get(option, [default])[-1]

    def field(self, name: str) -> str:
        """The value of the one ``-f``/``-F`` field ``name``."""
        hits = [arg for flag in ("-f", "-F") for arg in self.options.get(flag, []) if arg.startswith(f"{name}=")]
        if len(hits) != 1:
            raise Unanswered(f"the fake GitHub wants one field {name}: {self.cmd}")
        return hits[0].removeprefix(f"{name}=")

    @property
    def number(self) -> int:
        """The issue or the pull request that the command names."""
        return int(re.findall(r"\d+", self.words[0])[0])

    def print(self, shown: dict[str, Any]) -> str:
        """``shown`` as ``--json`` prints it, or the one field that ``--jq`` takes out of it."""
        path = self.get("--jq")
        if path is None:
            return json.dumps(shown)
        return f"{shown[path.removeprefix('.')]}\n"


@dataclass
class FakeGitHub:
    """A callable standing in for ``utils.run``."""

    issues: dict[int, FakeIssue] = field(default_factory=dict)
    labels: list[str] = field(default_factory=list)  # of the repository
    prs: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    runs: list[dict[str, Any]] = field(default_factory=list)  # one with a `headSha`: of that commit alone
    default_branch: str = "trunk"
    origin: str | None = None  # the bare repository that the pull requests are read from and merged in
    branch: str | None = None  # the current branch, where git is faked too
    merge_queue: bool = False
    merge_methods: list[str] = field(default_factory=lambda: list(_METHODS.values()))  # that the repository allows
    new_pr: dict[str, Any] = field(default_factory=dict)
    next_number: int = 500
    next_pr: int = 900
    only: set[str] = field(default_factory=set)
    refuse: set[str] = field(default_factory=set)
    explode: set[str] = field(default_factory=set)
    silent: set[str] = field(default_factory=set)
    answers: dict[str, list[Any]] = field(default_factory=dict)
    concurrent_edit: str | None = None
    lagging: int = 0
    read_answer: str | None = None
    bulk_answers: list[str] | None = None
    page_size: int = 100
    branches: list[str] = field(default_factory=list)
    hidden: set[int] = field(default_factory=set)
    calls: list[list[str]] = field(default_factory=list)
    log: list[Call] = field(default_factory=list)
    _events: list[tuple[str, bool, Callable[[], object]]] = field(default_factory=list)
    _posted_parent: dict[int, int] = field(default_factory=dict)
    _posted_blockers: dict[int, list[int]] = field(default_factory=dict)

    # -- setup ----------------------------------------------------------------

    def add(self, number: int, **kwargs: Any) -> FakeIssue:
        issue = FakeIssue(number, **kwargs)
        self.issues[number] = issue
        return issue

    def issue(self, number: int) -> FakeIssue:
        if number not in self.issues:
            self.add(number)
        return self.issues[number]

    def link_unseen(self, number: int, *, parent: int | None = None, blocker: int | None = None) -> None:
        """A link that exists on GitHub but that a lagging read does not show yet."""
        self.issue(number)
        if parent is not None:
            self.issue(parent)
            self._posted_parent[number] = parent
        if blocker is not None:
            self.issue(blocker)
            self._posted_blockers.setdefault(number, []).append(blocker)

    def add_pr(self, branch: str, number: int, **fields: Any) -> dict[str, Any]:
        """The newest pull request of ``branch``, open unless ``fields`` say otherwise."""
        pr = {"number": number, "url": f"{PULL_URL}{number}", "state": "OPEN", "headRefName": branch, **fields}
        self.prs.setdefault(branch, []).insert(0, pr)
        return pr

    def during(self, key: str, action: Callable[[], object], *, after: bool = False) -> None:
        """``action`` happens on GitHub at the next command of ``key``, before it is answered or ``after``."""
        self._events.append((key, after, action))

    def close(self, number: int, reason: str = "COMPLETED") -> None:
        """The issue is closed on GitHub."""
        issue = self.issue(number)
        issue.state, issue.state_reason, issue.closed_at = "CLOSED", reason, "2026-01-02T00:00:00Z"

    def merge(self, number: int, method: str = "merge") -> None:
        """The pull request is merged on GitHub, as it is now: by a merge commit on its base, by one commit that holds it
        all (``squash``), or by its own commits put on the base (``rebase``)."""
        pr = self.pr(number)
        base, head, files = self._shown(pr, "baseRefName"), self._shown(pr, "headRefOid"), self._files(pr)
        commit = getattr(self, f"{method}_commit")(base, head, f"Merge #{number}")
        pr.update(state="MERGED", headRefOid=head, files=files, mergeCommit={"oid": commit}, isInMergeQueue=False)
        if base == self.default_branch:
            for issue in _CLOSES.findall(self._shown(pr, "body")):
                self.close(int(issue))

    # -- inspection -----------------------------------------------------------

    def select(self, family: str) -> list[list[str]]:
        """The recorded calls of one family."""
        return [cmd for cmd in self.calls if _Asked(cmd).family == family]

    def asked(self, *words: str) -> list[list[str]]:
        """The recorded ``gh`` commands that start with ``words``."""
        return [cmd for cmd in self.calls if cmd[: 1 + len(words)] == ["gh", *words]]

    def parent_of(self, number: int) -> int | None:
        return self._posted_parent.get(number, self.issue(number).parent)

    def blockers_of(self, number: int) -> list[int]:
        return [*self.issue(number).blocked_by, *self._posted_blockers.get(number, [])]

    def pr(self, number: int) -> dict[str, Any]:
        for branch, prs in self.prs.items():
            for pr in prs:
                if pr["number"] == number:
                    pr.setdefault("headRefName", branch)
                    return pr
        raise _Refused(
            f"GraphQL: Could not resolve to a PullRequest with the number of {number}. (repository.pullRequest)"
        )

    # -- the fake -------------------------------------------------------------

    def gh(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        """The stand-in for ``utils.run_gh``."""
        return self(["gh", *args], **kwargs)

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        call = Call(list(cmd), kwargs.get("cwd"), kwargs.get("input"), kwargs.get("check", True))
        self.calls.append(call.cmd)
        self.log.append(call)
        with _known(call.cmd):
            asked = _Asked(call.cmd)
            keys = self._keys(asked)
        if self.only and self.only.isdisjoint([asked.family, *keys]):
            raise Unanswered(f"nothing here asks GitHub for this: {call.cmd}")
        self._happens(keys, after=False)
        try:
            done = self._answer(asked, keys, call)
        except _Refused as exc:
            done = (1, "", str(exc))
        self._happens(keys, after=True)
        return subprocess.CompletedProcess(cmd, *done)

    def _keys(self, asked: _Asked) -> list[str]:
        """The keys that name the command."""
        family = asked.family
        if family == "read":
            number = asked.field("number")
            again = ["read-again"] if len(self.select("read")) > 1 else []
            return ["read", *again, f"read:{number}"]
        if family == "id":
            return [f"id:{asked.number}"]
        if family == "post":
            parent = asked.words[0].endswith("/sub_issues")
            return ["post-parent" if parent else f"post-blocker:{self._number_of_id(asked.field('issue_id'))}"]
        if family == "delete":
            return [f"delete-blocker:{self._number_of_id(asked.words[0].rpartition('/')[2])}"]
        if family == "prs":
            return [f"prs:{branch}" for _alias, branch in self._branches_asked(asked)]
        if family == "ls_remote":
            return ["ls-remote"]
        name = {"create": "issue create", "pr_list": "pr list"}.get(family, family)
        keys = [family, name, f"{name}:{asked.get('--json')}"]
        if family == "pr_list":
            keys.append(f"prs:{asked.get('--head')}")
        if keys[-1] == "issue view:labels":
            keys.append("labels")
        return keys

    def _happens(self, keys: list[str], *, after: bool) -> None:
        now = [event for event in self._events if event[0] in keys and event[1] is after]
        self._events = [event for event in self._events if event not in now]
        for _key, _after, action in now:
            action()

    def _answer(self, asked: _Asked, keys: list[str], call: Call) -> Response:
        for key in keys:
            if key in self.explode:
                raise OSError(f"gh vanished during {key}")
        if self.refuse.intersection(keys):
            return _REFUSALS.get(asked.family, (1, "", BAD_GATEWAY))
        if self.silent.intersection(keys):
            return (0, "", "")
        now = None
        for key in keys:
            if key in self.answers:
                queue = self.answers[key]
                now = queue.pop(0) if len(queue) > 1 else queue[0]
                break
        if isinstance(now, BaseException):
            raise now
        if isinstance(now, tuple):
            return now
        name = asked.family.replace(" ", "_")
        with _known(call.cmd):
            if now is not None:
                return getattr(self, f"_show_{name}")(asked, call, now)
            return getattr(self, f"_on_{name}")(asked, call)

    # -- the issues -----------------------------------------------------------

    def _ref(self, number: int) -> dict[str, Any]:
        other = self.issue(number)
        return {
            "number": number,
            "title": other.title,
            "state": other.state,
            "stateReason": other.state_reason,
            "closedAt": other.closed_at,
            "labels": {"nodes": _named(other.labels)},
            "repository": {"nameWithOwner": other.repo},
        }

    def _on_read(self, asked: _Asked, _call: Call) -> Response:
        if self.read_answer is not None:
            return _graphql(self.read_answer)
        number = int(asked.field("number"))
        issue = self.issue(number)
        lag = len(self.select("read")) <= self.lagging
        parent = issue.parent if lag else self.parent_of(number)
        blockers = issue.blocked_by if lag else self.blockers_of(number)
        node = {
            "number": number,
            "title": issue.title,
            "state": issue.state,
            "body": issue.body,
            "repository": {"nameWithOwner": issue.repo},
            "labels": {"nodes": _named(issue.labels)},
            "parent": None if parent is None else self._ref(parent),
            "blockedBy": {"nodes": [None if m in self.hidden else self._ref(m) for m in blockers]},
        }
        answer: dict[str, Any] = {"data": {"repository": {"issue": node}}}
        if "blockedBy" not in asked.field("query"):
            del node["blockedBy"]
        elif self.hidden.intersection(blockers):
            answer["errors"] = [{"type": "NOT_FOUND", "path": ["repository", "issue", "blockedBy", "nodes"]}]
        return _graphql(json.dumps(answer))

    def _open_issues(self) -> list[FakeIssue]:
        """The open issues, the newest first."""
        found = (issue for issue in self.issues.values() if issue.state == "OPEN")
        return sorted(found, key=lambda issue: (issue.created_at, issue.number), reverse=True)

    def _on_bulk(self, asked: _Asked, _call: Call) -> Response:
        if self.bulk_answers is not None:
            return _graphql(self.bulk_answers[len(self.select("bulk")) - 1])
        open_issues = self._open_issues()
        cursors = [arg for flag in ("-f", "-F") for arg in asked.options.get(flag, []) if arg.startswith("cursor=")]
        start = int(cursors[0].removeprefix("cursor=")) if cursors else 0
        page = open_issues[start : start + self.page_size]
        end = start + len(page)
        nodes = []
        for issue in page:
            parent = self.parent_of(issue.number)
            nodes.append(
                {
                    "number": issue.number,
                    "title": issue.title,
                    "createdAt": issue.created_at,
                    "repository": {"nameWithOwner": issue.repo},
                    "labels": {"nodes": _named(issue.labels)},
                    "parent": None if parent is None else self._ref(parent),
                    "blockedBy": {"nodes": [self._ref(m) for m in self.blockers_of(issue.number)]},
                }
            )
        connection = {"pageInfo": {"hasNextPage": end < len(open_issues), "endCursor": str(end)}, "nodes": nodes}
        return (0, json.dumps({"data": {"repository": {"issues": connection}}}), "")

    def _on_epic(self, asked: _Asked, _call: Call) -> Response:
        number = int(asked.field("number"))
        errors: list[dict[str, Any]] = []

        def node(issue: int, *where: Any) -> dict[str, Any]:
            blockers = self.blockers_of(issue)
            path = ["repository", "issue", *where, "blockedBy", "nodes"]
            errors.extend({"type": "NOT_FOUND", "path": [*path, i]} for i, m in enumerate(blockers) if m in self.hidden)
            seen = [None if m in self.hidden else self._ref(m) for m in blockers]
            return {**self._ref(issue), "blockedBy": {"nodes": seen}}

        children = [child for child in list(self.issues) if self.parent_of(child) == number]
        nodes = [node(child, "subIssues", "nodes", index) for index, child in enumerate(children)]
        answer: dict[str, Any] = {"data": {"repository": {"issue": {**node(number), "subIssues": {"nodes": nodes}}}}}
        return _graphql(json.dumps({**answer, "errors": errors} if errors else answer))

    def _on_id(self, asked: _Asked, _call: Call) -> Response:
        return (0, f"{self.issue(asked.number).rest_id}\n", "")

    def _number_of_id(self, rest_id: str) -> int:
        return next(n for n, issue in self.issues.items() if issue.rest_id == int(rest_id))

    def _on_post(self, asked: _Asked, _call: Call) -> Response:
        number = asked.number
        if asked.words[0].endswith("/sub_issues"):
            child = self._number_of_id(asked.field("sub_issue_id"))
            moves = "replace_parent=true" in asked.cmd
            if self.parent_of(child) is not None and not moves:
                return _REFUSALS["post"]
            self._posted_parent[child] = number
            return (0, "{}", "")
        blocker = self._number_of_id(asked.field("issue_id"))
        if blocker in self.blockers_of(number):
            return _REFUSALS["post"]
        self._posted_blockers.setdefault(number, []).append(blocker)
        return (0, "{}", "")

    def _on_delete(self, asked: _Asked, _call: Call) -> Response:
        number, blocker = asked.number, self._number_of_id(asked.words[0].rpartition("/")[2])
        if blocker not in self.blockers_of(number):
            return _REFUSALS["delete"]
        for blockers in (self.issue(number).blocked_by, self._posted_blockers.get(number, [])):
            if blocker in blockers:
                blockers.remove(blocker)
        return (0, "{}", "")

    def _on_body(self, asked: _Asked, _call: Call) -> Response:
        issue = self.issue(asked.number)
        if self.concurrent_edit is not None:
            issue.body = self.concurrent_edit
        return (0, json.dumps({"number": issue.number, "body": issue.body or None}), "")

    def _on_patch(self, asked: _Asked, _call: Call) -> Response:
        issue = self.issue(asked.number)
        issue.body = asked.field("body")
        if any(arg.startswith("title=") for arg in asked.options["-f"]):
            issue.title = asked.field("title")
        return (0, "{}", "")

    def _on_create(self, asked: _Asked, _call: Call) -> Response:
        number = self.next_number
        self.next_number += 1
        labels = asked.get("--label", "")
        self.add(
            number, title=asked.get("--title"), body=asked.get("--body"), labels=labels.split(",") if labels else []
        )
        return (0, f"{ISSUE_URL}{number}\n", "")

    def _there(self, number: int) -> FakeIssue:
        """An issue that exists: ``gh issue`` makes none by naming it."""
        if number not in self.issues:
            raise _Refused(f"GraphQL: Could not resolve to an issue or pull request with the number of {number}.")
        return self.issues[number]

    def _on_issue_view(self, asked: _Asked, _call: Call) -> Response:
        return (0, asked.print(_issue_fields(self._there(asked.number), asked)), "")

    def _on_issue_list(self, asked: _Asked, _call: Call) -> Response:
        found = self._open_issues()[: int(asked.get("--limit", 30))]
        return (0, json.dumps([_issue_fields(issue, asked) for issue in found]), "")

    def _on_issue_edit(self, asked: _Asked, _call: Call) -> Response:
        issue = self._there(asked.number)
        added, removed = asked.options.get("--add-label", []), asked.options.get("--remove-label", [])
        for name in (*added, *removed):
            if name not in self.labels:
                raise _Refused(f"failed to update {issue.url}: '{name}' not found")
        kept = [name for name in issue.labels if name not in removed]
        issue.labels = [*kept, *(name for name in added if name not in kept)]
        if "--body-file" in asked.options:
            issue.body = Path(asked.get("--body-file")).read_text(encoding="utf-8")
        return (0, f"{issue.url}\n", "")

    def _on_issue_close(self, asked: _Asked, _call: Call) -> Response:
        issue = self._there(asked.number)
        reasons = {"completed": "COMPLETED", "not planned": "NOT_PLANNED"}
        self.close(issue.number, reasons[asked.get("--reason", "completed")])
        if "--comment" in asked.options:
            self._comment(issue.comments, issue.url, asked.get("--comment"))
        return (0, "", "")

    # -- the repository --------------------------------------------------------

    def _on_label_list(self, asked: _Asked, _call: Call) -> Response:
        search = asked.get("--search", "").lower()
        found = [name for name in self.labels if search in name.lower()]
        return (0, json.dumps(_named(found[: int(asked.get("--limit", 30))])), "")

    def _on_label_create(self, asked: _Asked, _call: Call) -> Response:
        name = asked.words[0]
        if name.lower() in [other.lower() for other in self.labels]:
            raise _Refused(
                f'label with name "{name}" already exists; use `--force` to update its color and description'
            )
        self.labels.append(name)
        return (0, "", "")

    def _on_repo_view(self, asked: _Asked, _call: Call) -> Response:
        known = {"defaultBranchRef": {"name": self.default_branch}, "nameWithOwner": "acme/sample", "url": REPO_URL}
        known |= {name: method in self.merge_methods for name, method in _METHODS.items()}
        return (0, asked.print({name: known[name] for name in asked.fields}), "")

    def _on_run_list(self, asked: _Asked, call: Call) -> Response:
        return self._show_run_list(asked, call, self.runs)

    def _show_run_list(self, asked: _Asked, _call: Call, runs: list[dict[str, Any]]) -> Response:
        # A run counts for what it does not say.
        wanted = {
            "headSha": asked.get("--commit"),
            "headBranch": asked.get("--branch"),
            "conclusion": asked.get("--status"),
        }
        found = [run for run in runs if all(run.get(name, value) == value for name, value in wanted.items() if value)]
        shown = [{name: run.get(name) for name in asked.fields} for run in found]
        return (0, json.dumps(shown[: int(asked.get("--limit", 20))]), "")

    def _on_run_view(self, asked: _Asked, _call: Call) -> Response:
        found = next((run for run in self.runs if run.get("databaseId") == asked.number), None)
        if found is None:
            raise _Refused(f"failed to get run: HTTP 404: Not Found (run {asked.number})")
        return (0, asked.print({"jobs": found.get("jobs", [])}), "")

    def _on_ls_remote(self, _asked: _Asked, _call: Call) -> Response:
        lines = [f"{index:040x}\trefs/heads/{name}\n" for index, name in enumerate(self.branches, 1)]
        return (0, "".join(lines), "")

    # -- the pull requests ------------------------------------------------------

    def _git(self, *args: str) -> str:
        """Git's answer on the bare ``origin``."""
        if self.origin is None:
            raise Unanswered(f"the fake GitHub has no repository to run git {' '.join(args)} in: give it an origin")
        return _run(["git", *args], cwd=self.origin, capture_output=True, text=True, check=True).stdout.strip()

    def _head(self, branch: str) -> str | None:
        """The last commit of ``branch`` on the ``origin``, ``None`` when it is not there."""
        return self._git("for-each-ref", "--format=%(objectname)", f"refs/heads/{branch}") or None

    def merge_commit(self, base: str, head: str, message: str) -> str:
        """A merge commit of ``head``, the new tip of the branch ``base``."""
        return self._committed(base, head, message, "-p", head)

    def squash_commit(self, base: str, head: str, message: str) -> str:
        """All that ``head`` brings, in one commit, the new tip of the branch ``base``."""
        return self._committed(base, head, message)

    def rebase_commit(self, base: str, head: str, _message: str) -> str:
        """Each commit of ``head`` that ``base`` lacks, put on it; the last one."""
        last = ""
        for commit in self._git("rev-list", "--reverse", "--no-merges", f"{base}..{head}").splitlines():
            subject = self._git("log", "-1", "--format=%s", commit)
            last = self._committed(base, commit, subject, onto=f"{commit}^")
        return last

    def _committed(self, base: str, head: str, message: str, *parents: str, onto: str | None = None) -> str:
        """The new tip of the branch ``base``: a commit with what ``head`` changes since ``onto``, by default the commit
        that it left the base at."""
        since = [] if onto is None else [f"--merge-base={onto}"]
        tree = self._git("merge-tree", "--write-tree", *since, base, head).splitlines()[0]
        author = ("-c", "user.name=GitHub", "-c", "user.email=noreply@github.com")
        commit = self._git(*author, "commit-tree", tree, "-p", base, *parents, "-m", message)
        self._git("update-ref", f"refs/heads/{base}", commit)
        return commit

    def _files(self, pr: dict[str, Any]) -> list[dict[str, str]]:
        if "files" in pr or self.origin is None:
            return pr.get("files", PULL_REQUEST["files"])
        range_ = f"{self._shown(pr, 'baseRefName')}...{self._shown(pr, 'headRefOid')}"
        return [{"path": path} for path in self._git("diff", "--name-only", range_).splitlines()]

    def _shown(self, pr: dict[str, Any], name: str) -> Any:
        """The field ``name`` of ``pr``, as ``--json`` shows it."""
        if name == "files":
            return self._files(pr)
        if name == "headRefOid" and name not in pr and self.origin is not None:
            return self._head(pr["headRefName"])
        if name == "baseRefName" and name not in pr:
            return self.default_branch
        return pr.get(name, PULL_REQUEST[name])

    def _pr_fields(self, pr: dict[str, Any], asked: _Asked) -> dict[str, Any]:
        return {name: self._shown(pr, name) for name in asked.fields}

    def _current_branch(self, call: Call) -> str:
        if self.branch is not None:
            return self.branch
        return _run(
            ["git", "branch", "--show-current"], cwd=call.cwd, capture_output=True, text=True, check=True
        ).stdout.strip()

    def _asked_pr(self, asked: _Asked, call: Call) -> dict[str, Any]:
        """The pull request that the command names, or the one of the current branch."""
        if asked.words:
            return self.pr(int(asked.words[0]))
        branch = self._current_branch(call)
        if not self.prs.get(branch):
            raise _Refused(f'no pull requests found for branch "{branch}"')
        return self.pr(self.prs[branch][0]["number"])

    def _on_pr_list(self, asked: _Asked, _call: Call) -> Response:
        head, wanted = asked.get("--head"), asked.get("--state", "open")
        branches = self.prs if head is None else [head]
        found = [{"headRefName": branch, **pr} for branch in branches for pr in self.prs.get(branch, [])]
        shown = [self._pr_fields(pr, asked) for pr in found if wanted in ("all", pr["state"].lower())]
        return (0, json.dumps(shown[: int(asked.get("--limit", 30))]), "")

    def _branches_asked(self, asked: _Asked) -> list[tuple[str, str]]:
        """The alias and the branch of each part of the query ``prs``."""
        found = re.findall(r'(\w+):pullRequests\(headRefName:"([^"]+)"', asked.field("query"))
        if not found:
            raise Unanswered(f"GitHub refuses an empty selection: {asked.cmd}")
        return found

    def _on_prs(self, asked: _Asked, _call: Call) -> Response:
        found = {
            alias: {"nodes": [{"isCrossRepository": False, **pr} for pr in self.prs.get(branch, [])]}
            for alias, branch in self._branches_asked(asked)
        }
        return (0, json.dumps({"data": {"repository": found}}), "")

    def _on_queue(self, asked: _Asked, _call: Call) -> Response:
        pr = self.pr(int(asked.field("number")))
        node = {name: self._shown(pr, name) for name in ("state", "headRefOid")}
        node["isInMergeQueue"] = pr.get("isInMergeQueue", False)
        return (0, json.dumps({"data": {"repository": {"pullRequest": node}}}), "")

    def _on_pr_view(self, asked: _Asked, call: Call) -> Response:
        return self._show_pr_view(asked, call, {})

    def _show_pr_view(self, asked: _Asked, call: Call, now: dict[str, Any]) -> Response:
        return (0, asked.print(self._pr_fields({**self._asked_pr(asked, call), **now}, asked)), "")

    def _on_pr_checks(self, asked: _Asked, call: Call) -> Response:
        return self._show_pr_checks(asked, call, self._asked_pr(asked, call).get("checks", []))

    def _show_pr_checks(self, asked: _Asked, call: Call, checks: list[dict[str, Any]]) -> Response:
        if not checks:
            raise _Refused(f"no checks reported on the '{self._asked_pr(asked, call)['headRefName']}' branch")
        return (0, json.dumps([{name: check[name] for name in asked.fields} for check in checks]), "")

    def _on_files(self, asked: _Asked, _call: Call) -> Response:
        """The list of the files, its first page, or every page with ``--paginate``."""
        files = self._files(self.pr(asked.number))
        shown = files if "--paginate" in asked.options else files[: self.page_size]
        return (0, "".join(f"{file['path']}\n" for file in shown), "")

    def _on_pr_create(self, asked: _Asked, call: Call) -> Response:
        branch = asked.get("--head") or self._current_branch(call)
        if self.origin is not None and self._head(branch) is None:
            raise _Refused("pull request create failed: GraphQL: Head sha can't be blank (createPullRequest)")
        if any(pr["state"] == "OPEN" for pr in self.prs.get(branch, [])):
            raise _Refused(f'a pull request for branch "{branch}" already exists')
        given = {"title": asked.get("--title"), "body": asked.get("--body"), "baseRefName": asked.get("--base")}
        pr = self.add_pr(branch, self.next_pr, **json.loads(json.dumps(self.new_pr)), **given)
        self.next_pr += 1
        return (0, f"{pr['url']}\n", "")

    def _comment(self, comments: list[dict[str, str]], url: str, text: str) -> None:
        there = [comment for pr in self._every_pr() for comment in pr.get("comments", [])]
        there += [comment for issue in self.issues.values() for comment in issue.comments]
        comments.append({"body": text.strip(), "url": f"{url}#issuecomment-{len(there) + 1}"})

    def _every_pr(self) -> list[dict[str, Any]]:
        return [pr for prs in self.prs.values() for pr in prs]

    def _on_pr_comment(self, asked: _Asked, call: Call) -> Response:
        pr = self._asked_pr(asked, call)
        if call.input is None:
            raise Unanswered(f"the fake GitHub reads the text of a comment on the standard input: {asked.cmd}")
        self._comment(pr.setdefault("comments", []), self._shown(pr, "url"), call.input)
        return (0, "", "")

    def _on_comment(self, asked: _Asked, call: Call) -> Response:
        if call.input is None:
            raise Unanswered(f"the fake GitHub reads the text of a comment on the standard input: {asked.cmd}")
        there = [comment for pr in self._every_pr() for comment in pr.get("comments", [])]
        there = [comment for comment in there if comment["url"].endswith(f"#issuecomment-{asked.number}")]
        if not there:
            raise _Refused("gh: Not Found (HTTP 404)")
        there[0]["body"] = call.input.strip()
        return (0, "" if "--silent" in asked.options else "{}", "")

    def _on_pr_close(self, asked: _Asked, call: Call) -> Response:
        pr = self._asked_pr(asked, call)
        if pr["state"] == "MERGED":
            raise _Refused("Pull request can't be closed because it was already merged")
        pr["state"] = "CLOSED"
        if "--comment" in asked.options:
            self._comment(pr.setdefault("comments", []), self._shown(pr, "url"), asked.get("--comment"))
        return (0, "", "")

    def _on_pr_merge(self, asked: _Asked, call: Call) -> Response:
        pr, head = self._asked_pr(asked, call), asked.get("--match-head-commit")
        given = [method for method in _METHODS.values() if f"--{method}" in asked.options]
        if len(given) != 1:
            raise Unanswered(f"the fake GitHub wants one kind of merge: {asked.cmd}")
        if given[0] not in self.merge_methods:
            raise _Refused(f"GraphQL: {given[0]} merges are not allowed on this repository. (mergePullRequest)")
        if pr["state"] == "MERGED":
            raise _Refused("GraphQL: Pull request is already merged (mergePullRequest)")
        if head != self._shown(pr, "headRefOid"):
            raise _Refused("GraphQL: Head branch was modified. Review and try the merge again. (mergePullRequest)")
        if self.merge_queue:
            pr["isInMergeQueue"] = True
        else:
            self.merge(pr["number"], given[0])
        return (0, "", "")


@contextlib.contextmanager
def _known(cmd: list[str]) -> Iterator[None]:
    """An error of the fake itself is something that it does not know."""
    try:
        yield
    except _Refused:
        raise
    except Exception as exc:
        raise Unanswered(f"the fake GitHub does not know how to answer {cmd}: {exc!r}") from exc


def _named(names: list[str]) -> list[dict[str, str]]:
    return [{"name": name} for name in names]


def _issue_fields(issue: FakeIssue, asked: _Asked) -> dict[str, Any]:
    shown = {"labels": _named(issue.labels), "stateReason": issue.state_reason or ""}
    return {name: shown[name] if name in shown else getattr(issue, name) for name in asked.fields}


def flag_of(cmd: list[str], prefix: str) -> str:
    """The flag letter (``-f`` or ``-F``) that carries the field starting with ``prefix``."""
    index = next(i for i, arg in enumerate(cmd) if arg.startswith(prefix))
    return cmd[index - 1]


def _graphql(stdout: str) -> Response:
    """A GraphQL answer as ``gh`` gives it: printed whole, with exit 1 as soon as it holds ``errors``."""
    if '"errors"' in stdout:
        return (1, stdout, "gh: Could not resolve to a node")
    return (0, stdout, "")


# --------------------------------------------------------------------------- #
# As a program
# --------------------------------------------------------------------------- #

# The fields that the file of a program holds, beside the issues. The others are for a test in the process.
_KEPT = (
    "labels",
    "prs",
    "runs",
    "default_branch",
    "origin",
    "branch",
    "merge_queue",
    "merge_methods",
    "new_pr",
    "next_number",
    "next_pr",
)
_KEPT_SETS = ("only", "refuse")
_NEVER_KEPT = ("calls", "log", "_posted_parent", "_posted_blockers")
# `-S`: no package is read, coverage's start in each process included, which would cost ten times this program.
_GH = """#!{python} -S
import sys
sys.path.insert(0, {directory!r})
from {module} import answer_as_a_program
sys.exit(answer_as_a_program({state!r}, sys.argv[1:]))
"""


def _dump(github: FakeGitHub) -> str:
    issues = []
    for number, issue in list(github.issues.items()):
        links = {"parent": github.parent_of(number), "blocked_by": github.blockers_of(number)}
        issues.append({**dataclasses.asdict(issue), **links})
    state = {name: getattr(github, name) for name in _KEPT}
    empty = FakeGitHub()
    for name in [each.name for each in dataclasses.fields(github)]:
        if name not in (*_KEPT, *_NEVER_KEPT, "issues", *_KEPT_SETS) and getattr(github, name) != getattr(empty, name):
            raise ValueError(f"the fake GitHub as a program cannot hold {name}: it is for a test in the process")
    return json.dumps({**state, "issues": issues, **{name: sorted(getattr(github, name)) for name in _KEPT_SETS}})


def _load(text: str) -> FakeGitHub:
    state = json.loads(text)
    issues = {issue["number"]: FakeIssue(**issue) for issue in state.pop("issues")}
    sets = {name: set(state.pop(name)) for name in _KEPT_SETS}
    return FakeGitHub(issues=issues, **sets, **state)


@contextlib.contextmanager
def _opened(state: str) -> Iterator[FakeGitHub]:
    """The GitHub of the file ``state``, saved at the end, one at a time: a script may run several ``gh`` at once."""
    with open(f"{state}.lock", "w", encoding="utf-8") as turn:
        fcntl.flock(turn, fcntl.LOCK_EX)
        github = _load(Path(state).read_text(encoding="utf-8"))
        yield github
        Path(state).write_text(_dump(github), encoding="utf-8")


def answer_as_a_program(state: str, args: list[str]) -> int:
    """One ``gh <args>``: its exit code. What the fake does not know is written down, for :meth:`Program.run`."""
    given = sys.stdin.read() if "-" in args or "body=@-" in args else None
    try:
        with _opened(state) as github:
            done = github(["gh", *args], cwd=os.getcwd(), input=given)
    except Unanswered as exc:
        with open(f"{state}.unanswered", "a", encoding="utf-8") as log:
            log.write(f"{exc}\n")
        print(exc, file=sys.stderr)
        return 9
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


class Program:
    """The fake as the ``gh`` of ``<directory>/bin``, which :attr:`path` puts first on ``PATH``."""

    def __init__(self, directory: Path, github: FakeGitHub) -> None:
        source = inspect.getsourcefile(FakeGitHub)
        assert source is not None
        programs = directory / "bin"
        programs.mkdir(exist_ok=True)
        module = Path(shutil.copy(source, programs)).stem
        self._state = directory / "github.json"
        gh = programs / "gh"
        gh.write_text(
            _GH.format(python=sys.executable, directory=str(programs), module=module, state=str(self._state)),
            encoding="utf-8",
        )
        gh.chmod(0o755)
        self.path = f"{programs}{os.pathsep}{os.environ['PATH']}"
        self.put(github)

    def put(self, github: FakeGitHub) -> None:
        """``github`` takes the place of the one that was there."""
        self._state.write_text(_dump(github), encoding="utf-8")

    @property
    def github(self) -> FakeGitHub:
        """GitHub as it is now: a copy, to read."""
        return _load(self._state.read_text(encoding="utf-8"))

    def changed(self) -> contextlib.AbstractContextManager[FakeGitHub]:
        """GitHub, to change between two runs."""
        return _opened(str(self._state))

    def run(self, command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        """Run ``command``; it fails the test when GitHub was asked for something that the fake does not know, whatever
        the command made of it."""
        done = _run(command, capture_output=True, text=True, check=False, **kwargs)
        unanswered = Path(f"{self._state}.unanswered")
        if unanswered.exists():
            raise Unanswered(unanswered.read_text(encoding="utf-8"))
        return done
