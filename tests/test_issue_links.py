"""Tests for ``SPHarness/scripts/issue_links.py`` — native issue links.

Every test patches ``utils.run`` and only ``utils.run`` with the stateful
fake of :mod:`SPHarness.tests._fake_github`, so every ``gh`` call the module
makes is seen, in order.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest

from SPHarness.tests._fake_github import STDERR_422, FakeGitHub, flag_of


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> FakeGitHub:
    import utils  # type: ignore[import-not-found]

    fake = FakeGitHub()
    monkeypatch.setattr(utils, "run", fake)
    return fake


def _main(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    import issue_links  # type: ignore[import-not-found]

    rc = issue_links.main(argv)
    return rc, json.loads(capsys.readouterr().out)


def _read(issue: int) -> dict[str, Any]:
    """The issue's links as :func:`issue_links.read_links` returns them, without the body."""
    import issue_links  # type: ignore[import-not-found]

    links = issue_links.read_links(issue)
    links.pop("body")
    return links


def _statuses(out: dict[str, Any]) -> list[tuple[str, int, str]]:
    return [(link["type"], link["target"], link["status"]) for link in out["links"]]


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def test_read_reports_parent_and_blockers(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(467, title="Recipe search", state="CLOSED", labels=["scale:epic"])
    gh.add(471, title="Shopping list", state="OPEN")
    gh.add(
        470,
        title="Grandma's recipes",
        labels=["kind:feature", "target:factory"],
        parent=467,
        blocked_by=[471, 467],
        body="hidden",
    )

    out = _read(470)

    assert out == {
        "issue": 470,
        "title": "Grandma's recipes",
        "state": "open",
        "labels": ["kind:feature", "target:factory"],
        "parent": {"number": 467, "state": "closed", "labels": ["scale:epic"]},
        "blocked_by": [
            {
                "number": 467,
                "title": "Recipe search",
                "state": "closed",
                "state_reason": "completed",
                "closed_at": "2026-01-02T00:00:00Z",
            },
            {"number": 471, "title": "Shopping list", "state": "open", "state_reason": "", "closed_at": None},
        ],
        "outside_blockers": [],
    }
    [read] = gh.select("read")
    assert flag_of(read, "number=") == "-F"
    assert "number=470" in read
    assert flag_of(read, "owner=") == "-F"
    assert flag_of(read, "name=") == "-F"


def _blocker_node(number: int, state: str = "OPEN", reason: str | None = None, **extra: Any) -> dict[str, Any]:
    """A raw GraphQL blocker node, as GitHub sends it (raw casing)."""
    return {
        "number": number,
        "title": f"Blocker {number}",
        "state": state,
        "stateReason": reason,
        "closedAt": None,
        "repository": {"nameWithOwner": "acme/sample"},
        **extra,
    }


_GOOD_NODE = {
    "number": 5,
    "repository": {"nameWithOwner": "acme/sample"},
    "title": "t",
    "state": "OPEN",
    "body": "b",
    "labels": {"nodes": []},
    "parent": None,
    "blockedBy": {"nodes": []},
}


@pytest.mark.parametrize(
    ("refuse", "answer"),
    [
        pytest.param({"read"}, None, id="non-zero-exit"),
        pytest.param(set(), "not json", id="unparseable"),
        pytest.param(set(), json.dumps({"errors": [{"message": "Field 'blockedBy' doesn't exist"}]}), id="errors"),
        pytest.param(set(), json.dumps({"data": {"repository": {"issue": None}}}), id="null-issue"),
        pytest.param(
            set(),
            json.dumps({"data": {"repository": {"issue": {**_GOOD_NODE, "parent": {"number": "x", "state": "OPEN"}}}}}),
            id="wrong-shape",
        ),
    ],
)
def test_read_links_unusable_answer_raises_link_error(gh: FakeGitHub, refuse: set[str], answer: str | None) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.refuse = refuse
    gh.read_answer = answer
    with pytest.raises(issue_links.LinkError):
        issue_links.read_links(5)


def test_read_links_null_body_is_empty(gh: FakeGitHub) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.read_answer = json.dumps(
        {
            "data": {
                "repository": {
                    "issue": {**_GOOD_NODE, "title": None, "body": None, "labels": None, "blockedBy": {"nodes": None}}
                }
            }
        }
    )

    links = issue_links.read_links(5)

    assert links["body"] == ""
    assert links["title"] == ""
    assert links["labels"] == []
    assert links["blocked_by"] == []


def test_read_links_lets_a_subprocess_exception_propagate(monkeypatch: pytest.MonkeyPatch) -> None:
    import issue_links  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    def boom(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("gh")

    monkeypatch.setattr(utils, "run", boom)
    with pytest.raises(FileNotFoundError):
        issue_links.read_links(5)


# ---------------------------------------------------------------------------
# Writing the links
# ---------------------------------------------------------------------------


def test_add_posts_only_missing_links(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(467)
    gh.add(471)
    gh.add(470, blocked_by=[471])

    rc, out = _main(capsys, ["add", "--issue", "470", "--parent", "467", "--blocked-by", "471,467"])

    assert rc == 0
    assert _statuses(out) == [("parent", 467, "added"), ("blocked_by", 471, "already"), ("blocked_by", 467, "added")]
    posts = gh.select("post")
    assert len(posts) == 2
    parent_post, blocker_post = posts
    # The child's own REST id goes to the parent's sub_issues route.
    assert parent_post[4] == "repos/{owner}/{repo}/issues/467/sub_issues"
    assert f"sub_issue_id={gh.issue(470).rest_id}" in parent_post
    assert flag_of(parent_post, "sub_issue_id=") == "-F"
    # The blocker's REST id goes to the issue's blocked_by route.
    assert blocker_post[4] == "repos/{owner}/{repo}/issues/470/dependencies/blocked_by"
    assert f"issue_id={gh.issue(467).rest_id}" in blocker_post
    assert flag_of(blocker_post, "issue_id=") == "-F"
    assert gh.parent_of(470) == 467
    assert sorted(gh.blockers_of(470)) == [467, 471]
    # The links are GitHub's own: the issue's body is neither read again nor written.
    assert set(out) == {"issue", "links"}
    assert gh.select("body") == []
    assert gh.select("patch") == []


def test_add_refused_post_found_on_reread_is_already(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10)
    gh.add(11)
    gh.link_unseen(10, parent=11, blocker=11)
    gh.lagging = 1  # the first read misses both links; GitHub refuses the POSTs

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11", "--blocked-by", "11"])

    assert rc == 0
    assert _statuses(out) == [("parent", 11, "already"), ("blocked_by", 11, "already")]
    assert len(gh.select("post")) == 2


def test_add_continues_after_a_failed_post(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10)
    gh.add(11)
    gh.add(12)
    gh.refuse = {"post-parent"}

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11", "--blocked-by", "12"])

    assert rc == 1
    assert _statuses(out) == [("parent", 11, "failed"), ("blocked_by", 12, "added")]
    assert out["links"][0]["detail"] == STDERR_422


def test_add_failed_post_whose_reread_fails_is_failed(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10)
    gh.add(11)
    gh.refuse = {"post-parent", "read-again"}

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11"])

    assert rc == 1
    assert _statuses(out) == [("parent", 11, "failed")]
    assert out["links"][0]["detail"] == STDERR_422


def test_add_id_lookup_failure_fails_only_that_link(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10)
    gh.add(11)
    gh.add(12)
    gh.refuse = {"id:12"}

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11", "--blocked-by", "12"])

    assert rc == 1
    assert _statuses(out) == [("parent", 11, "added"), ("blocked_by", 12, "failed")]
    assert out["links"][1]["detail"] == "gh: Not Found (HTTP 404)"


def test_add_refuses_a_second_parent(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(9)
    gh.add(11)
    gh.add(12)
    gh.add(10, parent=9)

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11", "--blocked-by", "12"])

    assert rc == 1
    assert _statuses(out) == [("parent", 11, "failed"), ("blocked_by", 12, "added")]
    assert out["links"][0]["detail"] == "already a sub-issue of #9"
    assert gh.parent_of(10) == 9
    assert all("sub_issues" not in cmd[4] for cmd in gh.select("post"))


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["--issue", "10"], id="no-flag"),
        pytest.param(["--issue", "10", "--parent", "10"], id="self-parent"),
        pytest.param(["--issue", "10", "--blocked-by", "11,10"], id="self-blocker"),
    ],
)
def test_add_refuses_bad_arguments(gh: FakeGitHub, argv: list[str]) -> None:
    import issue_links  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as exc:
        issue_links.main(["add", *argv])

    assert exc.value.code == 2
    assert gh.calls == []


@pytest.mark.parametrize("cause", ["link-error", "no-gh"])
def test_add_with_unreadable_links_writes_nothing(
    monkeypatch: pytest.MonkeyPatch, gh: FakeGitHub, capsys: pytest.CaptureFixture[str], cause: str
) -> None:
    import utils  # type: ignore[import-not-found]

    if cause == "link-error":
        gh.refuse = {"read"}
    else:

        def boom(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("gh")

        monkeypatch.setattr(utils, "run", boom)

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11"])

    assert rc == 2
    assert set(out) == {"error", "detail"}
    assert gh.select("post") == []


# ---------------------------------------------------------------------------
# Failures in the middle of a run; links that are not this pipeline's
# ---------------------------------------------------------------------------


def test_links_to_other_repositories_are_left_out(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    """A parent or blocker in another repository is not a link of this pipeline."""
    gh.add(900, repo="acme/library")
    gh.add(901, repo="acme/library")
    gh.add(12)
    gh.add(10, parent=900, blocked_by=[901, 12])

    out = _read(10)
    assert out["parent"] is None
    assert out["blocked_by"] == [
        {"number": 12, "title": "An issue", "state": "open", "state_reason": "", "closed_at": None}
    ]


def test_an_open_blocker_of_another_repository_is_given_apart(gh: FakeGitHub) -> None:
    """Every read gives it with its repository: its number alone would name a local issue. One that is closed, whatever
    the reason, holds nothing back."""
    import issue_links  # type: ignore[import-not-found]

    gh.add(900, repo="acme/library", state="CLOSED")
    gh.add(901, title="Outside", repo="acme/Library")
    gh.add(902, repo="acme/library", state="CLOSED", state_reason="NOT_PLANNED")
    gh.add(12)
    gh.add(7)
    gh.add(10, parent=7, blocked_by=[901, 900, 12, 902])
    outside = {"number": 901, "title": "Outside", "state": "open", "state_reason": "", "closed_at": None}

    [open_issue] = [issue for issue in issue_links.read_open_issues() if issue["number"] == 10]
    epic = issue_links.read_epic(7)
    for read in (issue_links.read_links(10), open_issue, epic["tasks"][0], issue_links.read_epic(10)["own"]):
        assert read["outside_blockers"] == [{**outside, "repository": "acme/Library"}]
        assert [ref["number"] for ref in read["blocked_by"]] == [12]
    assert epic["own"]["outside_blockers"] == []


def test_a_link_github_does_not_show_makes_the_links_unreadable(gh: FakeGitHub) -> None:
    """An issue the token cannot see comes as a null node, with no error: the link is never read as "no link"."""
    import issue_links  # type: ignore[import-not-found]

    answer = {"data": {"repository": {"issue": {**_GOOD_NODE, "blockedBy": {"nodes": [_blocker_node(3), None]}}}}}
    gh.read_answer = json.dumps(answer)

    with pytest.raises(issue_links.LinkError):
        issue_links.read_links(5)


def test_repeated_blocked_by_flags_accumulate(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    """``--blocked-by 3 --blocked-by 4`` links both; a blocker named twice is linked once."""
    gh.add(9)
    gh.add(3)
    gh.add(4)

    rc, out = _main(capsys, ["add", "--issue", "9", "--blocked-by", "3", "--blocked-by", "4,3"])

    assert rc == 0
    assert _statuses(out) == [("blocked_by", 3, "added"), ("blocked_by", 4, "added")]
    assert len(gh.select("post")) == 2


# ---------------------------------------------------------------------------
# Blocker titles and close reasons; the bulk read of open issues
# ---------------------------------------------------------------------------


def test_read_links_blocker_carries_title_and_state_reason(gh: FakeGitHub) -> None:
    """``state_reason`` is lower case for a closed blocker, ``""`` for
    an open one whatever GitHub sends, and ``""`` for a closed one GitHub
    answers ``null`` for (an old issue — it counts as done)."""
    import issue_links  # type: ignore[import-not-found]

    nodes = [
        _blocker_node(1, "CLOSED", "NOT_PLANNED", closedAt="2026-12-02T10:00:00Z"),
        _blocker_node(3, "CLOSED", None),
        _blocker_node(5, "OPEN", "REOPENED"),
    ]
    gh.read_answer = json.dumps({"data": {"repository": {"issue": {**_GOOD_NODE, "blockedBy": {"nodes": nodes}}}}})

    links = issue_links.read_links(5)

    assert links["blocked_by"] == [
        {
            "number": 1,
            "title": "Blocker 1",
            "state": "closed",
            "state_reason": "not_planned",
            "closed_at": "2026-12-02T10:00:00Z",
        },
        {"number": 3, "title": "Blocker 3", "state": "closed", "state_reason": "", "closed_at": None},
        {"number": 5, "title": "Blocker 5", "state": "open", "state_reason": "", "closed_at": None},
    ]
    assert gh.select("read")[0][4].startswith("query=")
    assert "stateReason" in gh.select("read")[0][4]


@pytest.mark.parametrize(
    "node",
    [
        pytest.param({k: v for k, v in _blocker_node(3).items() if k != "stateReason"}, id="no-state-reason"),
        pytest.param(_blocker_node(3, "CLOSED", 7), id="reason-not-a-string"),
    ],
)
def test_read_links_blocker_node_is_read_strictly(gh: FakeGitHub, node: dict[str, Any]) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.read_answer = json.dumps({"data": {"repository": {"issue": {**_GOOD_NODE, "blockedBy": {"nodes": [node]}}}}})
    with pytest.raises(issue_links.LinkError):
        issue_links.read_links(5)


def test_read_open_issues_pages(gh: FakeGitHub) -> None:
    """Page 1 without a cursor, then ``-f cursor=<endCursor>`` until
    ``hasNextPage`` is false; newest first; owner/name as ``-F``."""
    import issue_links  # type: ignore[import-not-found]

    for number in range(1, 6):
        gh.add(number, title=f"Issue {number}", created_at=f"2026-12-0{number}T09:00:00Z")
    gh.add(9, state="CLOSED")
    gh.page_size = 2

    issues = issue_links.read_open_issues()

    assert [issue["number"] for issue in issues] == [5, 4, 3, 2, 1]
    first, second, third = gh.select("bulk")
    assert not any(arg.startswith("cursor=") for arg in first)
    assert flag_of(second, "cursor=") == "-f"
    assert "cursor=2" in second
    assert "cursor=4" in third
    assert flag_of(first, "owner=") == "-F"
    assert flag_of(first, "name=") == "-F"
    assert "first:100" in first[4]
    assert issues[0] == {
        "number": 5,
        "title": "Issue 5",
        "created_at": "2026-12-05T09:00:00Z",
        "labels": [],
        "parent": None,
        "blocked_by": [],
        "outside_blockers": [],
        "hidden_blockers": 0,
    }


def test_read_open_issues_other_repo(gh: FakeGitHub) -> None:
    """A parent or blocker in another repository is not a link of
    this pipeline; blockers are sorted by number."""
    import issue_links  # type: ignore[import-not-found]

    gh.add(900, repo="acme/library", state="CLOSED")
    gh.add(901, repo="acme/library", state="CLOSED")
    gh.add(467, title="Parent", state="CLOSED")
    gh.add(13, title="B13", state="CLOSED", closed_at="2026-12-04T10:00:00Z")
    gh.add(12, title="B12", state="OPEN")
    gh.add(10, title="Child", labels=["kind:feature"], parent=467, blocked_by=[13, 901, 12])
    gh.add(11, parent=900)

    issues = {issue["number"]: issue for issue in issue_links.read_open_issues()}

    assert issues[10]["parent"] == {"number": 467, "title": "Parent"}
    assert issues[10]["labels"] == ["kind:feature"]
    assert issues[10]["blocked_by"] == [
        {"number": 12, "title": "B12", "state": "open", "state_reason": "", "closed_at": None},
        {
            "number": 13,
            "title": "B13",
            "state": "closed",
            "state_reason": "completed",
            "closed_at": "2026-12-04T10:00:00Z",
        },
    ]
    assert issues[11]["parent"] is None


def _bulk_answer(nodes: list[Any], errors: list[Any] | None = None, *, more: bool = False, cursor: Any = "c1") -> str:
    connection = {"pageInfo": {"hasNextPage": more, "endCursor": cursor}, "nodes": nodes}
    answer: dict[str, Any] = {"data": {"repository": {"issues": connection}}}
    if errors is not None:
        answer["errors"] = errors
    return json.dumps(answer)


def _open_node(number: int, **extra: Any) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"Issue {number}",
        "createdAt": "2026-12-01T00:00:00Z",
        "repository": {"nameWithOwner": "acme/sample"},
        "labels": {"nodes": []},
        "parent": None,
        "blockedBy": {"nodes": []},
        **extra,
    }


def test_read_open_issues_hidden_links_are_not_fatal(gh: FakeGitHub) -> None:
    """A hidden parent is dropped; a hidden blocker is counted
    and kept out of ``blocked_by`` — the numbered blocker next to it stays."""
    import issue_links  # type: ignore[import-not-found]

    blocker = _blocker_node(3, "CLOSED", "COMPLETED", closedAt="2026-12-02T00:00:00Z")
    nodes = [_open_node(20), _open_node(21, parent=None, blockedBy={"nodes": [blocker, None]})]
    errors = [
        {"type": "NOT_FOUND", "path": ["repository", "issues", "nodes", 0, "parent"], "message": "hidden"},
        {
            "type": "FORBIDDEN",
            "path": ["repository", "issues", "nodes", 1, "blockedBy", "nodes", 1],
            "message": "hidden",
        },
    ]
    gh.bulk_answers = [_bulk_answer(nodes, errors)]

    issues = issue_links.read_open_issues()

    assert issues[0]["parent"] is None
    assert issues[0]["hidden_blockers"] == 0
    assert issues[1]["hidden_blockers"] == 1
    assert [ref["number"] for ref in issues[1]["blocked_by"]] == [3]


@pytest.mark.parametrize(
    ("refuse", "answer"),
    [
        pytest.param(
            set(),
            _bulk_answer([_open_node(20)], [{"type": "X", "path": ["repository", "issues", "nodes", 0, "title"]}]),
            id="error-elsewhere",
        ),
        pytest.param(
            set(),
            _bulk_answer([_open_node(20)], [{"type": "X", "path": ["repository", "issues", "nodes", 0, "blockedBy"]}]),
            id="error-on-a-whole-blocker-list",
        ),
        pytest.param(set(), json.dumps({"data": {"repository": None}}), id="null-repository"),
        pytest.param(set(), _bulk_answer([_open_node(20)], more=True, cursor=None), id="next-page-without-cursor"),
    ],
)
def test_read_open_issues_other_error_is_fatal(gh: FakeGitHub, refuse: set[str], answer: str | None) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.refuse = refuse
    gh.bulk_answers = None if answer is None else [answer]
    with pytest.raises(issue_links.LinkError):
        issue_links.read_open_issues()


def test_read_open_issues_lets_a_subprocess_exception_propagate(gh: FakeGitHub) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.explode = {"bulk"}
    with pytest.raises(OSError):
        issue_links.read_open_issues()


# ---------------------------------------------------------------------------
# Fenced lines, retitle-and-mark, removing a link
# ---------------------------------------------------------------------------

MARKER = "> Cut down to its part: the rest is in the epic #9."


def test_fenced_lines_follows_a_list_item_fence() -> None:
    import issue_links  # type: ignore[import-not-found]

    lines = ["- step\n", "- ```\n", "  foo\n", "  ```\n", "\n", "Text\n"]
    assert issue_links.fenced_lines(lines) == [False, True, True, True, False, False]


def test_fenced_lines_takes_lines_without_their_ending() -> None:
    import issue_links  # type: ignore[import-not-found]

    assert issue_links.fenced_lines(["a", "```", "## Scope", "```", "b"]) == [False, True, True, True, False]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        pytest.param("Original text\n", MARKER + "\n\nOriginal text\n", id="lf"),
        pytest.param("Original\r\ntext\r\n", MARKER + "\r\n\r\nOriginal\r\ntext\r\n", id="crlf"),
        pytest.param("", MARKER, id="empty"),
    ],
)
def test_retitle_and_mark_writes_title_and_marker_in_one_patch(gh: FakeGitHub, body: str, expected: str) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.add(10, title="Old title", body=body)

    result = issue_links.retitle_and_mark(10, "Its part", MARKER, known_title="Old title", known_body=body)

    assert result == {"retitled": True, "marked": True, "status": "updated", "detail": ""}
    [patch] = gh.select("patch")
    assert "title=Its part" in patch
    assert flag_of(patch, "title=") == "-f"
    assert flag_of(patch, "body=") == "-f"
    assert gh.issue(10).title == "Its part"
    assert gh.issue(10).body == expected
    assert len(gh.select("body")) == 1  # read once more right before the write


@pytest.mark.parametrize("what", ["title", "marker"])
def test_retitle_and_mark_patches_both_fields_when_one_differs(gh: FakeGitHub, what: str) -> None:
    import issue_links  # type: ignore[import-not-found]

    marked = MARKER + "\r\n\r\nOriginal text"
    body = marked if what == "title" else "Original text"
    title = "Old title" if what == "title" else "Its part"
    gh.add(10, title=title, body=body)

    result = issue_links.retitle_and_mark(10, "Its part", MARKER, known_title=title, known_body=body)

    assert result["status"] == "updated"
    assert (result["retitled"], result["marked"]) == (what == "title", what == "marker")
    [patch] = gh.select("patch")
    assert "title=Its part" in patch
    assert gh.issue(10).body.count(MARKER) == 1
    assert gh.issue(10).body.startswith(MARKER)
    if what == "title":
        assert gh.issue(10).body == marked


@pytest.mark.parametrize(
    ("how", "key", "detail"),
    [
        ("refuse", "body", "its body could not be read again"),
        ("refuse", "patch", "gh: Forbidden (HTTP 403)"),
        ("explode", "patch", "gh vanished during patch"),
    ],
)
def test_retitle_and_mark_never_raises_the_errors_it_expects(gh: FakeGitHub, how: str, key: str, detail: str) -> None:
    import issue_links  # type: ignore[import-not-found]

    gh.add(10, title="Old title", body="Original text")
    setattr(gh, how, {key})

    result = issue_links.retitle_and_mark(10, "Its part", MARKER, known_title="Old title", known_body="Original text")

    assert (result["retitled"], result["marked"], result["status"]) == (False, False, "failed")
    assert result["detail"] == detail
    assert gh.issue(10).title == "Old title"
    assert gh.issue(10).body == "Original text"


def test_remove_deletes_the_link(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(12)
    gh.add(13)
    gh.add(10, body="Text", blocked_by=[12, 13])

    rc, out = _main(capsys, ["remove", "--issue", "10", "--blocked-by", "13"])

    assert rc == 0
    assert out == {"issue": 10, "links": [{"type": "blocked_by", "target": 13, "status": "removed", "detail": ""}]}
    [delete] = gh.select("delete")
    assert delete == [
        "gh",
        "api",
        "-X",
        "DELETE",
        f"repos/{{owner}}/{{repo}}/issues/10/dependencies/blocked_by/{gh.issue(13).rest_id}",
    ]
    assert gh.blockers_of(10) == [12]
    assert gh.issue(10).body == "Text"


def test_remove_of_a_missing_link_is_absent_and_writes_nothing(
    gh: FakeGitHub, capsys: pytest.CaptureFixture[str]
) -> None:
    gh.add(12)
    gh.add(13)
    gh.add(10, blocked_by=[12])

    rc, out = _main(capsys, ["remove", "--issue", "10", "--blocked-by", "13"])

    assert rc == 0
    assert _statuses(out) == [("blocked_by", 13, "absent")]
    assert gh.select("delete") == []
    assert gh.select("patch") == []
    assert gh.select("id") == []


@pytest.mark.parametrize(
    ("how", "key"),
    [("refuse", "delete-blocker:12"), ("explode", "delete-blocker:12"), ("refuse", "id:12")],
)
def test_remove_failure_exits_1_and_keeps_the_link(
    gh: FakeGitHub, capsys: pytest.CaptureFixture[str], how: str, key: str
) -> None:
    gh.add(12)
    gh.add(10, blocked_by=[12])
    setattr(gh, how, {key})

    rc, out = _main(capsys, ["remove", "--issue", "10", "--blocked-by", "12"])

    assert rc == 1
    assert _statuses(out) == [("blocked_by", 12, "failed")]
    assert out["links"][0]["detail"]
    assert gh.blockers_of(10) == [12]


@pytest.mark.parametrize(
    "argv",
    [
        ["remove", "--issue", "10"],
        ["remove", "--issue", "10", "--parent", "11", "--blocked-by", "12"],
    ],
    ids=["no-blocker", "parent"],
)
def test_remove_refuses_bad_arguments(gh: FakeGitHub, argv: list[str]) -> None:
    import issue_links  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as exc:
        issue_links.main(argv)

    assert exc.value.code == 2
    assert gh.calls == []


def test_filed_already_adopts_by_title_parent_and_opening(monkeypatch: pytest.MonkeyPatch) -> None:
    """Same title, no other parent, the expected first line: lowest first; an unreadable body is returned."""
    import issue_links  # type: ignore[import-not-found]

    bodies = {5: "Follow-up of SMP-1\n\nbrief", 3: "Follow-up of SMP-1", 7: "Other opening", 9: "Follow-up of SMP-1"}

    def read_links(number: int) -> dict[str, Any]:
        if number == 11:
            raise issue_links.LinkError("unreadable")
        return {"body": bodies[number]}

    monkeypatch.setattr(issue_links, "read_links", read_links)
    open_issues = [
        {"number": 5, "title": "T", "parent": None},
        {"number": 3, "title": "T", "parent": {"number": 1}},
        {"number": 7, "title": "T", "parent": None},
        {"number": 9, "title": "T", "parent": {"number": 2}},
        {"number": 4, "title": "Other", "parent": None},
        {"number": 1, "title": "T", "parent": None},
        {"number": 11, "title": "T", "parent": None},
    ]

    found, failed = issue_links.filed_already(open_issues, "T", "Follow-up of SMP-1", 1)

    assert found == [3, 5]
    assert [number for number, _exc in failed] == [11]


# ---------------------------------------------------------------------------
# The issues that wait for a task, moving it under an epic, retitling it
# ---------------------------------------------------------------------------


def test_dependents_lists_the_open_issues_the_issue_blocks(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10, title="The task")
    gh.add(14, title="Waits too", blocked_by=[10])
    gh.add(12, title="Waits for it", blocked_by=[10, 11])
    gh.add(13, title="Done already", state="CLOSED", blocked_by=[10])
    gh.add(15, title="Elsewhere", repo="acme/other", blocked_by=[10])
    gh.add(16, title="Its own sub-issue", parent=10, blocked_by=[10])
    gh.add(17, title="Waits for another", blocked_by=[11])

    rc, out = _main(capsys, ["dependents", "--issue", "10"])

    assert rc == 0
    assert out == {
        "issue": 10,
        "dependents": [
            {"number": 12, "title": "Waits for it"},
            {"number": 14, "title": "Waits too"},
            {"number": 16, "title": "Its own sub-issue"},
        ],
    }
    assert gh.select("post") == gh.select("patch") == gh.select("delete") == []
    assert len(gh.select("bulk")) == 1  # the read of every open issue, which what_next and the finish use


@pytest.mark.parametrize("how", ["refuse", "explode"])
def test_dependents_exits_2_when_github_cannot_be_read(
    gh: FakeGitHub, capsys: pytest.CaptureFixture[str], how: str
) -> None:
    gh.add(10)
    setattr(gh, how, {"bulk"})

    rc, out = _main(capsys, ["dependents", "--issue", "10"])

    assert rc == 2
    assert set(out) == {"error", "detail"}


@pytest.mark.parametrize("state", ["OPEN", "CLOSED"])
def test_epic_is_the_nearest_one_above(gh: FakeGitHub, capsys: pytest.CaptureFixture[str], state: str) -> None:
    gh.add(1, labels=["scale:epic"])
    gh.add(47, labels=["scale:epic", "kind:feature"], state=state, parent=1)
    gh.add(10, labels=["kind:feature"], parent=47)
    gh.add(12, parent=10, blocked_by=[90])
    gh.hidden = {90}  # a blocker that the token cannot see plays no part here
    assert _main(capsys, ["epic", "--issue", "12"]) == (
        0,
        {"issue": 12, "epic": {"number": 47, "state": state.lower()}},
    )


def test_an_issue_with_no_epic_above_has_none(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    """An epic is not above itself."""
    gh.add(9, labels=["kind:feature"])
    gh.add(10, labels=["scale:epic"], parent=9)
    assert _main(capsys, ["epic", "--issue", "10"]) == (0, {"issue": 10, "epic": None})


def test_epic_exits_2_when_an_issue_on_the_way_cannot_be_read(
    gh: FakeGitHub, capsys: pytest.CaptureFixture[str]
) -> None:
    gh.add(47, labels=["scale:epic"])
    gh.add(10, parent=47)
    gh.add(12, parent=10)
    gh.refuse = {"read:10"}
    rc, out = _main(capsys, ["epic", "--issue", "12"])
    assert rc == 2
    assert set(out) == {"error", "detail"}


def test_add_replace_parent_moves_an_issue_that_has_another_parent(
    gh: FakeGitHub, capsys: pytest.CaptureFixture[str]
) -> None:
    gh.add(9)
    gh.add(11, labels=["scale:epic"])
    gh.add(10, parent=9)

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11", "--replace-parent"])

    assert rc == 0
    assert _statuses(out) == [("parent", 11, "added")]
    [post] = gh.select("post")
    assert post[4] == "repos/{owner}/{repo}/issues/11/sub_issues"
    assert "replace_parent=true" in post
    assert flag_of(post, "replace_parent=") == "-F"
    assert gh.parent_of(10) == 11


@pytest.mark.parametrize(("parent", "status", "posts"), [(None, "added", 1), (11, "already", 0)])
def test_add_replace_parent_without_another_parent_is_add(
    gh: FakeGitHub, capsys: pytest.CaptureFixture[str], parent: int | None, status: str, posts: int
) -> None:
    gh.add(11)
    gh.add(10, parent=parent)

    rc, out = _main(capsys, ["add", "--issue", "10", "--parent", "11", "--replace-parent"])

    assert rc == 0
    assert _statuses(out) == [("parent", 11, status)]
    assert len(gh.select("post")) == posts
    assert gh.parent_of(10) == 11


def test_add_replace_parent_needs_a_parent(gh: FakeGitHub) -> None:
    import issue_links  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as exc:
        issue_links.main(["add", "--issue", "10", "--blocked-by", "12", "--replace-parent"])

    assert exc.value.code == 2
    assert gh.calls == []


def test_retitle_sets_the_title_and_the_marker_line(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10, title="Old title", body="Original text")

    rc, out = _main(capsys, ["retitle", "--issue", "10", "--title", "Its part", "--mark", MARKER])

    assert rc == 0
    assert out == {"issue": 10, "retitled": True, "marked": True, "status": "updated", "detail": ""}
    assert gh.issue(10).title == "Its part"
    assert gh.issue(10).body == MARKER + "\n\nOriginal text"


def test_retitle_of_an_issue_already_retitled_is_unchanged(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10, title="Its part", body=MARKER + "\n\nOriginal text")

    rc, out = _main(capsys, ["retitle", "--issue", "10", "--title", "Its part", "--mark", MARKER])

    assert rc == 0
    assert out == {"issue": 10, "retitled": False, "marked": False, "status": "unchanged", "detail": ""}
    assert gh.select("patch") == []


def test_retitle_of_a_body_edited_meanwhile_fails(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10, title="Old title", body="Original text")
    gh.concurrent_edit = "Edited in the web UI"

    rc, out = _main(capsys, ["retitle", "--issue", "10", "--title", "Its part", "--mark", MARKER])

    assert rc == 1
    assert out["status"] == "failed"
    assert out["detail"] == "its body was edited meanwhile"
    assert gh.issue(10).title == "Old title"
    assert gh.select("patch") == []


def test_retitle_of_an_issue_that_cannot_be_read_exits_2(gh: FakeGitHub, capsys: pytest.CaptureFixture[str]) -> None:
    gh.add(10)
    gh.refuse = {"read"}

    rc, out = _main(capsys, ["retitle", "--issue", "10", "--title", "Its part", "--mark", MARKER])

    assert rc == 2
    assert set(out) == {"error", "detail"}
    assert gh.select("patch") == []


@pytest.mark.parametrize(
    "argv",
    [
        pytest.param(["--issue", "10", "--title", "Its part"], id="no-mark"),
        pytest.param(["--issue", "10", "--mark", MARKER], id="no-title"),
        pytest.param(["--issue", "10", "--title", " ", "--mark", MARKER], id="blank-title"),
        pytest.param(["--issue", "10", "--title", "Its part", "--mark", "two\nlines"], id="two-line-mark"),
    ],
)
def test_retitle_refuses_bad_arguments(gh: FakeGitHub, argv: list[str]) -> None:
    import issue_links  # type: ignore[import-not-found]

    with pytest.raises(SystemExit) as exc:
        issue_links.main(["retitle", *argv])

    assert exc.value.code == 2
    assert gh.calls == []


def test_an_epic_is_read_with_the_issue_itself_as_a_task(gh: FakeGitHub) -> None:
    """A task led alone is watched as those of an epic are. A blocker of its own that the token cannot see is counted,
    as for a sub-issue."""
    import issue_links  # type: ignore[import-not-found]

    gh.add(7, title="Alone", labels=["kind:feature"], blocked_by=[8, 90], state_reason="REOPENED")
    gh.add(8, title="First", state="CLOSED")
    gh.hidden = {90}
    read = issue_links.read_epic(7)
    assert read["tasks"] == []
    assert read["own"] == {
        "number": 7,
        "title": "Alone",
        "state": "open",
        "state_reason": "reopened",
        "labels": ["kind:feature"],
        "blocked_by": [
            {
                "number": 8,
                "title": "First",
                "state": "closed",
                "state_reason": "completed",
                "closed_at": "2026-01-02T00:00:00Z",
            }
        ],
        "outside_blockers": [],
        "hidden_blockers": 1,
    }
