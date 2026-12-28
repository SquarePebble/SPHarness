"""``epic_docs.py``: the documents of an epic reach the base branch, and nothing else does.

Git is real: the sample project, its bare origin, and a second clone for what
someone else pushes meanwhile. GitHub is the fake
(``SPHarness/tests/_fake_github.py``), which merges the pull request of the
documents on the origin.

A test starts from the documents as they are on the base (``docs``), once they are opened (``opened``), or once they
wait in a pull request (``waiting``): each state is made by the script itself, once per run, and copied.
"""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._ci_runs import ci_run
from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
    refs_of,
    write_files,
)

EPIC = 47
DOCUMENTS = f"docs/epics/SMP-{EPIC}"
PAGE = f"{DOCUMENTS}/README.md"
BRANCH = f"SMP-{EPIC}-docs"
PR_URL = "https://github.com/acme/sample/pull/9"
TITLE = f"SMP-{EPIC}: what was tried"
LINK = f"https://github.com/acme/sample/tree/{SAMPLE_BASE}/{DOCUMENTS}"
GREEN = [{"name": "ci", "state": "SUCCESS", "bucket": "pass", "link": "https://ci"}]
RUNNING = [{**GREEN[0], "state": "IN_PROGRESS", "bucket": "pending"}]
RED = [{**GREEN[0], "state": "FAILURE", "bucket": "fail"}]


class Runner:
    """Stands in for ``utils.run``: ``git`` is the real one, ``gh`` the fake GitHub. ``before_push`` runs once, right
    before a push."""

    def __init__(self, real_run: Callable[..., subprocess.CompletedProcess[str]], github: FakeGitHub) -> None:
        self.real_run = real_run
        self.github = github
        self.before_push: Callable[[], object] | None = None

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh":
            return self.github(cmd, **kwargs)
        if "push" in cmd and self.before_push is not None:
            action, self.before_push = self.before_push, None
            action()
        return self.real_run(cmd, **kwargs)


class Docs:
    """The sample, its GitHub, and the script run from its main checkout."""

    def __init__(self, sample: Sample, runner: Runner, capsys: pytest.CaptureFixture[str]) -> None:
        self.sample = sample
        self.runner = runner
        self.github = runner.github
        self.work = sample.main / ".sph" / "epics" / f"SMP-{EPIC}"
        self._capsys = capsys

    def run(self, *args: str, code: int = 0) -> dict[str, Any]:
        import epic_docs  # type: ignore[import-not-found]

        result = epic_docs.main(list(args))
        out = json.loads(self._capsys.readouterr().out)
        assert result == code, out
        self.asked_for_the_documents()
        return out

    def asked_for_the_documents(self) -> None:
        """GitHub is asked from the main checkout, and for the pull request of the documents alone, to the base."""
        for call in self.github.log:
            assert call.cwd in (None, str(self.sample.main)), call
            for option, value in (("--head", BRANCH), ("--base", SAMPLE_BASE)):
                assert option not in call.cmd or call.cmd[call.cmd.index(option) + 1] == value, call
        assert all("--head" in cmd and "--base" in cmd for cmd in self.github.asked("pr", "create"))

    def head(self, branch: str) -> str:
        """The last commit of ``branch`` on the origin."""
        return refs_of(self.sample.origin)[branch]

    @property
    def pr(self) -> dict[str, Any] | None:
        """The pull request of the documents."""
        return next(iter(self.github.prs.get(BRANCH, [])), None)

    def merges(self) -> list[list[str]]:
        """The merges that GitHub was asked for."""
        return self.github.asked("pr", "merge")

    def open(self, **kwargs: int) -> dict[str, Any]:
        return self.run("open", "--issue", str(EPIC), **kwargs)

    def push(self, **kwargs: int) -> dict[str, Any]:
        return self.run("push", "--issue", str(EPIC), "--message", "what was tried", **kwargs)

    def merge(self, head: str | None = None, wait: int = 0, **kwargs: int) -> dict[str, Any]:
        """On a yes to the commit ``head``, the branch's one by default; it waits ``wait`` seconds for its checks."""
        import epic_docs  # type: ignore[import-not-found]

        seen = head or self.head(BRANCH)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(epic_docs, "WAIT_S", wait)
            return self.run("merge", "--issue", str(EPIC), "--head", seen, **kwargs)

    def edit(self, text: str, path: str = PAGE) -> None:
        write_files(self.work, {path: text})

    def text(self, path: str = PAGE) -> str:
        return (self.work / path).read_text(encoding="utf-8")

    def remote(self, path: str = PAGE, branch: str = SAMPLE_BASE) -> str | None:
        """The text of ``path`` on ``branch`` of the origin, ``None`` when it is not there."""
        shown = self.sample.git("show", f"{branch}:{path}", cwd=self.sample.origin, check=False)
        return shown.stdout if shown.returncode == 0 else None

    def ever_touched(self, path: str) -> bool:
        """Whether a commit of the remote base, after the sample's first one, touched ``path``."""
        log = self.sample.git("rev-list", "--min-parents=1", SAMPLE_BASE, "--", path, cwd=self.sample.origin)
        return bool(log.stdout)

    def main_checkout(self) -> list[str]:
        """What an edit of the documents must leave as it was in the main checkout: its branch, those of the repository
        and its files."""
        return [
            self.sample.git("for-each-ref", "--format=%(HEAD) %(objectname) %(refname)", "refs/heads").stdout,
            self.sample.git("status", "--porcelain", "--untracked-files=all").stdout,
        ]

    def refuse_by(self, what: str) -> None:
        """The base refuses every push: by a hook of the ``remote``, as a protected branch does, or by the project's
        own ``pre-push`` hook."""
        if what == "remote":
            hook = self.sample.origin / "hooks" / "update"
            body = f'[ "$1" != refs/heads/{SAMPLE_BASE} ] || {{ echo "protected branch" >&2; exit 1; }}'
        else:
            hook = self.sample.main / ".git" / "hooks" / "pre-push"
            body = f"! grep -q ' refs/heads/{SAMPLE_BASE} '"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        hook.chmod(0o755)


def make_docs[D: Docs](
    kind: type[D],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    state: str = "closed",
) -> D:
    """The sample, whose base holds one document of the epic, its GitHub, run from its main checkout: with its documents
    ``closed``, ``opened``, or ``waiting`` in a pull request that a ``pre-push`` hook led to, with one more in it."""
    built = built_state(f"epic-docs-{state}", lambda work: _build_docs(work, state, capsys))
    root = (tmp_path / "sample").resolve()
    sample = Sample.at(root, copy_state(built, root, monkeypatch))
    runner = _runner(sample, monkeypatch)
    if state == "waiting":
        runner.github.add_pr(BRANCH, runner.github.next_pr, title=TITLE, baseRefName=SAMPLE_BASE)
        runner.github.next_pr += 1
    return kind(sample, runner, capsys)


def _build_docs(root: Path, state: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.MonkeyPatch.context() as patch:
        files = {PAGE: "# The epic\n\nfirst\n", ".gitignore": ".sph/epics/\n*.log\n"}
        sample = make_sample(root, patch, files=files)
        docs = Docs(sample, _runner(sample, patch), capsys)
        if state != "closed":
            docs.open()
        if state == "waiting":
            docs.refuse_by("hook")
            docs.edit("one\n", f"{DOCUMENTS}/one.md")
            assert docs.push()["status"] == "pull-request"
            assert docs.pr is not None
            assert (docs.pr["url"], docs.pr["title"], docs.pr["baseRefName"]) == (PR_URL, TITLE, SAMPLE_BASE)


def _runner(sample: Sample, monkeypatch: pytest.MonkeyPatch) -> Runner:
    """The commands of the script run in the main checkout of ``sample``, whose GitHub holds the epic."""
    import utils  # type: ignore[import-not-found]

    only = {
        "issue view",
        "repo view",
        "run list",
        *(f"pr {word}" for word in ("list", "view", "checks", "create", "merge")),
    }
    github = FakeGitHub(origin=str(sample.origin), runs=[ci_run("CI")], next_pr=9, only=only)
    github.add(EPIC, labels=["scale:epic"])
    runner = Runner(utils.run, github)
    monkeypatch.setattr(utils, "run", runner)
    monkeypatch.chdir(sample.main)
    return runner


@pytest.fixture
def docs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Docs:
    return make_docs(Docs, tmp_path, monkeypatch, capsys)


@pytest.fixture
def opened(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Docs:
    return make_docs(Docs, tmp_path, monkeypatch, capsys, "opened")


@pytest.fixture
def waiting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Docs:
    return make_docs(Docs, tmp_path, monkeypatch, capsys, "waiting")


# --------------------------------------------------------------------------- #
# open
# --------------------------------------------------------------------------- #


def test_open_gives_the_documents_as_the_remote_has_them(docs: Docs) -> None:
    docs.sample.push_from_elsewhere({PAGE: "# The epic\n\nnewer\n"})
    before = docs.main_checkout()
    out = docs.open()
    assert out == {"issue": EPIC, "directory": str(docs.work / DOCUMENTS), "status": "opened", "changes": []}
    assert docs.text() == "# The epic\n\nnewer\n"

    # Opened again, it is kept as it is, whoever left it there.
    assert docs.open()["status"] == "resumed"
    docs.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    assert docs.open() == {**out, "status": "resumed", "changes": [f"{DOCUMENTS}/trials.md"]}
    assert docs.text(f"{DOCUMENTS}/trials.md") == "a trial\n"
    assert docs.main_checkout() == before


def test_only_an_epic_has_documents(docs: Docs) -> None:
    docs.github.issue(EPIC).labels = ["kind:feature", "target:product"]
    assert docs.open(code=1)["error"] == "not an epic"
    assert not docs.work.exists()


def test_a_directory_deleted_by_hand_is_made_again(opened: Docs) -> None:
    subprocess.run(["rm", "-rf", str(opened.work)], check=True)
    assert opened.open()["status"] == "opened"


def test_a_directory_made_by_half_is_made_again(docs: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git failed, or the run was killed, after the directory was made and before its starting commit was kept."""
    import epic_docs  # type: ignore[import-not-found]

    real = epic_docs.git

    def fails(where: Path, *args: str, **kwargs: Any) -> str:
        if args[0] == "update-ref":
            raise epic_docs.Failure("git update-ref failed", "no space left")
        return real(where, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(epic_docs, "git", fails)
        assert docs.open(code=2)["detail"] == "no space left"
    assert not docs.work.exists()
    docs.sample.git("worktree", "add", "-q", "--detach", str(docs.work))
    assert docs.push(code=2)["error"] == "nothing was opened for this issue"
    assert docs.open()["status"] == "opened"
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    assert docs.push()["status"] == "pushed"


def test_a_directory_whose_making_was_killed_is_made_again(docs: Docs) -> None:
    """Git locks the registration while it makes the directory: killed there, by a time limit, it leaves it locked."""
    docs.sample.git("worktree", "add", "-q", "--detach", str(docs.work))
    registered = Path(docs.sample.git("rev-parse", "--absolute-git-dir", cwd=docs.work).stdout.strip())
    (registered / "locked").write_text("initializing", encoding="utf-8")
    assert docs.open()["status"] == "opened"


def test_a_push_with_nothing_opened_is_an_error(docs: Docs) -> None:
    """A directory with no repository of its own is never pushed: git would take the main checkout for it."""
    (docs.sample.main / "README.md").write_text("work in progress\n", encoding="utf-8")
    before = docs.main_checkout()
    assert docs.push(code=2)["error"] == "nothing was opened for this issue"
    docs.edit("mine\n")
    assert docs.push(code=2)["error"] == "nothing was opened for this issue"
    assert docs.main_checkout() == before


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["open"],
        ["push", "--issue", "47"],
        ["push", "--issue", "47", "--message", " "],
        ["merge", "--issue", "47"],
        ["merge", "--issue", "47", "--head", "abc"],
    ],
)
def test_bad_arguments_are_an_error_in_json(docs: Docs, args: list[str]) -> None:
    assert docs.run(*args, code=2)["error"] == "bad arguments"


# --------------------------------------------------------------------------- #
# push: what it refuses
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("change", ["edited, added and moved out", "moved in", "committed"])
def test_a_path_outside_is_refused(opened: Docs, change: str) -> None:
    if change == "moved in":
        outside = ["README.md"]
        (opened.work / "README.md").rename(opened.work / DOCUMENTS / "moved.md")
    elif change == "committed":
        outside = ["README.md"]
        opened.edit("changed\n", "README.md")
        opened.sample.git("commit", "-q", "-a", "-m", "by hand", cwd=opened.work)
    else:
        outside = ["README.md", "docs/README.md", "docs/new.md"]
        opened.edit("changed\n", "README.md")
        opened.edit("new\n", "docs/new.md")
        (opened.work / PAGE).rename(opened.work / "docs" / "README.md")
    opened.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    head = opened.head(SAMPLE_BASE)
    for _ in range(2 if change == "committed" else 1):  # the same answer while the change is there
        out = opened.push(code=1)
        assert (out["status"], out["outside"], out["ignored"]) == ("refused", outside, [])
        assert all(path in out["message"] for path in outside)
    assert opened.head(SAMPLE_BASE) == head
    assert opened.text(f"{DOCUMENTS}/trials.md") == "a trial\n"

    # Undone, the rest is published, and no commit of the base ever touched the path.
    # It is undone as any change of a working tree is: no commit of it is left there.
    opened.sample.git("restore", "--", "README.md", PAGE, cwd=opened.work)
    for path in ("docs/README.md", "docs/new.md", f"{DOCUMENTS}/moved.md"):
        (opened.work / path).unlink(missing_ok=True)
    assert opened.push()["status"] == "pushed"
    assert opened.remote(f"{DOCUMENTS}/trials.md") == "a trial\n"
    assert not any(opened.ever_touched(path) for path in outside)


def test_an_ignored_document_is_refused(opened: Docs) -> None:
    """Git would leave it out, and the directory's removal would delete it."""
    opened.edit("a measure\n", f"{DOCUMENTS}/run.log")
    opened.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    out = opened.push(code=1)
    assert (out["status"], out["outside"], out["ignored"]) == ("refused", [], [f"{DOCUMENTS}/run.log"])
    assert opened.remote(f"{DOCUMENTS}/trials.md") is None
    (opened.work / DOCUMENTS / "run.log").rename(opened.work / DOCUMENTS / "run.txt")
    assert opened.push()["status"] == "pushed"
    assert opened.remote(f"{DOCUMENTS}/run.txt") == "a measure\n"


# --------------------------------------------------------------------------- #
# push: onto the base
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("when", ["before the push", "during the push"])
def test_a_push_lands_on_the_moved_base(opened: Docs, when: str) -> None:
    before = opened.main_checkout()
    opened.edit("# The epic\n\nfirst\nsecond\n")

    def someone() -> None:
        opened.sample.push_from_elsewhere({"README.md": "someone else's\n", f"{DOCUMENTS}/other.md": "theirs\n"})

    if when == "before the push":
        someone()
    else:
        opened.runner.before_push = someone
    out = opened.push()
    assert (out["status"], out["link"]) == ("pushed", LINK)
    assert LINK in out["message"]
    assert opened.remote() == "# The epic\n\nfirst\nsecond\n"
    assert (opened.remote("README.md"), opened.remote(f"{DOCUMENTS}/other.md")) == ("someone else's\n", "theirs\n")
    log = opened.sample.git("log", "--format=%s", SAMPLE_BASE, cwd=opened.sample.origin).stdout.splitlines()
    assert log == ["what was tried", "someone else's", "sample"]
    assert not opened.work.exists()
    assert str(opened.work) not in opened.sample.git("worktree", "list").stdout
    assert opened.main_checkout() == before


def test_a_push_with_no_change_removes_the_directory(opened: Docs) -> None:
    head = opened.head(SAMPLE_BASE)
    assert opened.push()["status"] == "nothing"
    assert not opened.work.exists()
    # The remote already holds the same change.
    opened.open()
    opened.edit("the same\n")
    opened.sample.push_from_elsewhere({PAGE: "the same\n"})
    assert opened.push()["status"] == "nothing"
    assert opened.head(SAMPLE_BASE) != head
    assert not opened.work.exists()


@pytest.mark.parametrize("verb", ["open", "push"])
def test_open_and_push_wait_for_the_documents_lock(opened: Docs, monkeypatch: pytest.MonkeyPatch, verb: str) -> None:
    """The ledger's writes hold the same lock: a push never removes the directory under one, nor pushes it half
    written."""
    import fcntl

    opened.edit("mine\n")
    lock = opened.work.with_name(f"{opened.work.name}.lock")
    head = opened.head(SAMPLE_BASE)
    done: list[dict[str, Any]] = []
    real, asked = fcntl.flock, threading.Event()

    def flock(handle: Any, how: int) -> None:
        asked.set()
        real(handle, how)

    with open(lock, "a") as held:
        real(held, fcntl.LOCK_EX)
        monkeypatch.setattr(fcntl, "flock", flock)
        runs = threading.Thread(target=lambda: done.append(opened.open() if verb == "open" else opened.push()))
        runs.start()
        assert asked.wait(30)
        runs.join(0.02)
        assert runs.is_alive() and not done
        assert opened.head(SAMPLE_BASE) == head
    runs.join(30)
    assert done[0]["status"] == ("resumed" if verb == "open" else "pushed")


def test_a_conflict_is_edited_then_pushed(opened: Docs) -> None:
    opened.edit("# The epic\n\nmine\n")
    opened.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    opened.sample.push_from_elsewhere({PAGE: "# The epic\n\ntheirs\n"})
    head = opened.head(SAMPLE_BASE)
    out = opened.push(code=1)
    assert (out["status"], out["paths"]) == ("conflict", [PAGE])
    assert all(word in opened.text() for word in ("<<<<<<< ", "mine", "theirs", ">>>>>>> "))
    git_dir = Path(opened.sample.git("rev-parse", "--absolute-git-dir", cwd=opened.work).stdout.strip())
    assert not (git_dir / "CHERRY_PICK_HEAD").exists()
    assert opened.sample.git("ls-files", "--unmerged", cwd=opened.work).stdout == ""

    again = opened.push(code=1)
    assert (again["status"], again["paths"]) == ("conflict", [PAGE])
    assert opened.head(SAMPLE_BASE) == head
    opened.edit("# The epic\n\ntheirs\nmine\n")
    assert opened.push()["status"] == "pushed"
    assert opened.remote() == "# The epic\n\ntheirs\nmine\n"
    assert opened.remote(f"{DOCUMENTS}/trials.md") == "a trial\n"


def test_a_heading_underlined_like_a_marker_is_no_conflict(opened: Docs) -> None:
    """Neither in the document of the conflict, once edited, nor in another one that quotes git's markers."""
    heading = "Results\n=======\n\n"
    opened.edit(f"{heading}mine\n")
    opened.edit("<<<<<<< a quoted marker\n", f"{DOCUMENTS}/trials.md")
    opened.sample.push_from_elsewhere({PAGE: "# The epic\n\ntheirs\n"})
    assert opened.push(code=1)["paths"] == [PAGE]
    opened.edit(f"{heading}mine and theirs\n")
    assert opened.push()["status"] == "pushed"
    assert opened.remote() == f"{heading}mine and theirs\n"


def test_a_document_deleted_on_the_remote_is_a_conflict(opened: Docs) -> None:
    """No marker shows it: the answer names the path, and the next push publishes the version that is kept."""
    opened.edit("# The epic\n\nmine\n")
    opened.sample.push_from_elsewhere({PAGE: None})
    assert opened.push(code=1)["paths"] == [PAGE]
    assert opened.text() == "# The epic\n\nmine\n"
    assert opened.push()["status"] == "pushed"
    assert opened.remote() == "# The epic\n\nmine\n"


# --------------------------------------------------------------------------- #
# push: through a pull request
# --------------------------------------------------------------------------- #


def test_a_refused_push_goes_through_a_pull_request(opened: Docs) -> None:
    """Refused by the remote; ``waiting`` is what a push refused by the project's hook gives."""
    opened.refuse_by("remote")
    head = opened.head(SAMPLE_BASE)
    opened.edit("one\n", f"{DOCUMENTS}/one.md")
    out = opened.push()
    assert (out["status"], out["url"], out["head"]) == ("pull-request", PR_URL, opened.head(BRANCH))
    assert PR_URL in out["message"]
    assert opened.pr is not None and opened.pr["title"] == f"SMP-{EPIC}: what was tried"
    assert opened.head(SAMPLE_BASE) == head
    assert opened.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"
    assert not opened.work.exists()

    # The next edit starts from its branch, and adds to it.
    opened.open()
    assert opened.text(f"{DOCUMENTS}/one.md") == "one\n"
    opened.edit("two\n", f"{DOCUMENTS}/two.md")
    assert opened.push()["status"] == "pull-request"
    assert opened.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"
    assert opened.remote(f"{DOCUMENTS}/two.md", BRANCH) == "two\n"
    assert len(opened.github.asked("pr", "create")) == 1


def test_a_push_says_whether_its_pull_request_holds_the_ledger_alone(opened: Docs) -> None:
    """What the base got meanwhile is no change of it."""
    opened.refuse_by("remote")

    def push(name: str, text: str) -> bool:
        opened.open()
        opened.edit(text, f"{DOCUMENTS}/{name}")
        out = opened.push()
        assert out["status"] == "pull-request"
        return bool(out["ledger_only"])

    assert push("ledger.json", "{}\n") is True
    # Straight in the origin, whose hook refuses a push there.
    hook = opened.sample.origin / "hooks" / "update"
    hook.rename(hook.with_suffix(".off"))
    opened.sample.push_from_elsewhere({f"{DOCUMENTS}/other.md": "someone else's\n"})
    hook.with_suffix(".off").rename(hook)
    assert push("ledger.json", '{"a": 1}\n') is True


def test_a_push_of_the_ledger_to_a_pull_request_that_holds_more_is_not_the_ledger_alone(waiting: Docs) -> None:
    """All that the pull request changes counts, not the last push."""
    waiting.open()
    waiting.edit("{}\n", f"{DOCUMENTS}/ledger.json")
    out = waiting.push()
    assert (out["status"], out["ledger_only"]) == ("pull-request", False)


def test_a_branch_left_by_a_merged_pull_request_is_replaced(docs: Docs) -> None:
    """All it holds is on the base, whatever the way it was merged: here as another commit, then changed there."""
    docs.sample.git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    docs.sample.push_from_elsewhere({f"{DOCUMENTS}/old.md": "old\n"}, BRANCH)
    docs.sample.push_from_elsewhere({f"{DOCUMENTS}/old.md": "old\n"})
    docs.sample.push_from_elsewhere({"README.md": "later\n"})
    docs.refuse_by("remote")
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    assert docs.push()["status"] == "pull-request"
    assert docs.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"


def test_a_branch_left_by_a_squash_is_replaced_by_an_edit_of_the_same_lines(docs: Docs) -> None:
    """Git alone sees two changes of the same lines there: GitHub says that the branch's last commit was merged."""
    docs.sample.git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    docs.sample.push_from_elsewhere({PAGE: "# The epic\n\nfirst\nsecond\n"}, BRANCH)
    docs.sample.push_from_elsewhere({PAGE: "# The epic\n\nfirst\nsecond\n"})
    docs.refuse_by("remote")
    docs.open()
    docs.edit("# The epic\n\nfirst\nsecond, corrected\n")
    docs.github.add_pr(BRANCH, 8, state="MERGED", headRefOid=docs.head(BRANCH))
    assert docs.push()["status"] == "pull-request"
    assert docs.remote(PAGE, BRANCH) == "# The epic\n\nfirst\nsecond, corrected\n"


def test_a_git_that_recurses_into_submodules_pushes_too(docs: Docs) -> None:
    """The directory never fills the project's submodules."""
    docs.sample.git("checkout", "-q", SAMPLE_BASE)
    write_files(docs.sample.main, {"SPHarness/tool.py": "1\n"})
    docs.sample.git("add", "-A")
    docs.sample.git("commit", "-q", "-m", "a directory")
    make_submodule(docs.sample.root, docs.sample.main)
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    docs.sample.push_from_elsewhere({"README.md": "someone else's\n"})
    docs.sample.git("config", "--global", "submodule.recurse", "true")
    assert docs.push()["status"] == "pushed"
    assert docs.remote(f"{DOCUMENTS}/one.md") == "one\n"
    assert not docs.work.exists()


def test_a_branch_that_holds_unmerged_work_is_never_overwritten(docs: Docs) -> None:
    """Its pull request was closed without a merge: the user decides whether that work can go."""
    docs.refuse_by("remote")
    docs.sample.git("push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
    docs.sample.push_from_elsewhere({f"{DOCUMENTS}/old.md": "old\n"}, BRANCH)
    left = docs.head(BRANCH)
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    out = docs.push(code=1)
    assert (out["status"], out["branch"], out["paths"]) == ("unmerged", BRANCH, [f"{DOCUMENTS}/old.md"])
    assert BRANCH in out["message"] and f"{DOCUMENTS}/old.md" in out["message"]
    assert docs.head(BRANCH) == left
    assert docs.pr is None
    assert docs.text(f"{DOCUMENTS}/one.md") == "one\n"

    docs.sample.git("push", "-q", "origin", "--delete", BRANCH)
    assert docs.push()["status"] == "pull-request"


def test_the_hooks_that_need_the_projects_tools_never_block_a_document(docs: Docs) -> None:
    """The directory holds no tool of the project: only the push to the base runs a hook of it, which leads to the
    pull request."""
    for name in ("post-checkout", "pre-commit", "commit-msg", "pre-push"):
        hook = docs.sample.main / ".git" / "hooks" / name
        hook.parent.mkdir(exist_ok=True)
        hook.write_text("#!/bin/sh\necho no tool here >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    assert docs.push()["status"] == "pull-request"
    docs.open()
    docs.edit("two\n", f"{DOCUMENTS}/two.md")
    assert docs.push()["status"] == "pull-request"
    assert docs.remote(f"{DOCUMENTS}/two.md", BRANCH) == "two\n"


@pytest.mark.parametrize("silent", ["origin", "pr list", "repo view", "pr create"])
def test_no_answer_is_an_error(opened: Docs, silent: str) -> None:
    """Nothing reaches the base, and the directory stays, with its changes: the same command goes on."""
    opened.edit("one\n", f"{DOCUMENTS}/one.md")
    head = opened.head(SAMPLE_BASE)
    if silent == "pr create":
        opened.refuse_by("remote")
    away = opened.sample.origin.with_suffix(".away")
    if silent == "origin":
        opened.sample.origin.rename(away)
    else:
        opened.github.refuse = {silent}
    assert opened.push(code=2)["detail"]
    if silent == "origin":
        away.rename(opened.sample.origin)
    opened.github.refuse = set()
    assert opened.head(SAMPLE_BASE) == head
    assert opened.open()["changes"] == [f"{DOCUMENTS}/one.md"]
    opened.edit("one, and more\n", f"{DOCUMENTS}/one.md")  # over what a first try left on the branch
    assert opened.push()["status"] == ("pull-request" if silent == "pr create" else "pushed")


def test_open_never_takes_an_unread_pull_request_for_none(docs: Docs) -> None:
    docs.github.refuse = {"pr list"}
    assert docs.open(code=2)["detail"]
    assert not docs.work.exists()


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #


def test_merge_waits_for_the_checks(waiting: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    import pr_ready  # type: ignore[import-not-found]

    out = waiting.merge(code=4)
    assert (out["status"], out["again"], out["url"]) == ("waiting", False, PR_URL)
    none = out["message"]
    assert waiting.pr is not None
    waiting.pr["checks"] = RUNNING
    out = waiting.merge(code=4)
    assert (out["status"], out["again"]) == ("waiting", True)
    assert out["message"] != none and PR_URL in out["message"]
    assert waiting.merges() == []

    # Within one wait, the checks pass: it merges the commit it read, and removes the branch.
    head = waiting.head(BRANCH)
    monkeypatch.setattr(pr_ready, "_sleep", lambda seconds: waiting.github.pr(9).update(checks=GREEN))
    out = waiting.merge(wait=60)
    assert (out["status"], out["url"]) == ("merged", PR_URL)
    assert waiting.merges() == [["gh", "pr", "merge", "9", "--merge", "--match-head-commit", head]]
    assert waiting.remote(f"{DOCUMENTS}/one.md") == "one\n"
    assert waiting.sample.git("branch", "--list", BRANCH, cwd=waiting.sample.origin).stdout == ""


@pytest.mark.parametrize(
    ("checks", "state", "fail"),
    [
        pytest.param(RED, {}, set(), id="a-failed-check"),
        pytest.param(GREEN, {"mergeable": "CONFLICTING"}, set(), id="a-conflict"),
        pytest.param(GREEN, {"isDraft": True}, set(), id="a-draft"),
        pytest.param(GREEN, {}, {"pr merge"}, id="refused-by-github"),
    ],
)
def test_merge_never_merges_what_is_not_green(
    waiting: Docs, checks: list[dict[str, str]], state: dict[str, Any], fail: set[str]
) -> None:
    assert waiting.pr is not None
    waiting.pr.update(state, checks=checks)
    waiting.github.refuse = fail
    out = waiting.merge(code=1)
    assert (out["status"], out["url"]) == ("blocked", PR_URL)
    assert PR_URL in out["message"]
    assert waiting.remote(f"{DOCUMENTS}/one.md") is None
    assert waiting.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"
    assert waiting.merges() == ([] if not fail else waiting.merges()[:1])


@pytest.mark.parametrize("when", ["before the merge", "during the wait"])
def test_a_yes_never_covers_what_was_added_since(waiting: Docs, monkeypatch: pytest.MonkeyPatch, when: str) -> None:
    import pr_ready  # type: ignore[import-not-found]

    seen = waiting.head(BRANCH)

    def added(_seconds: float = 0) -> None:
        waiting.sample.push_from_elsewhere({f"{DOCUMENTS}/two.md": "two\n"}, BRANCH)
        waiting.github.pr(9)["checks"] = GREEN

    if when == "before the merge":
        added()
    else:
        waiting.github.pr(9)["checks"] = RUNNING
        monkeypatch.setattr(pr_ready, "_sleep", added)
    out = waiting.merge(head=seen, wait=15, code=1)
    assert (out["status"], out["url"], out["head"]) == ("changed", PR_URL, waiting.head(BRANCH))
    assert waiting.merges() == []
    # Asked again, the user says yes to what is there now.
    assert waiting.merge(head=out["head"])["status"] == "merged"
    assert waiting.remote(f"{DOCUMENTS}/two.md") == "two\n"


def test_what_was_added_since_is_said_at_once(waiting: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    """The checks of the new commit still run: the yes does not cover it, whatever they say, so nobody waits for them."""
    import pr_ready  # type: ignore[import-not-found]

    def no_wait(_seconds: float) -> None:
        raise AssertionError("it waits for the checks of a commit that the user never saw")

    seen = waiting.head(BRANCH)
    waiting.sample.push_from_elsewhere({f"{DOCUMENTS}/two.md": "two\n"}, BRANCH)
    waiting.github.pr(9)["checks"] = RUNNING
    monkeypatch.setattr(pr_ready, "_sleep", no_wait)
    out = waiting.merge(head=seen, wait=60, code=1)
    assert (out["status"], out["head"]) == ("changed", waiting.head(BRANCH))


def test_an_accepted_merge_is_never_told_as_a_failed_one(waiting: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub does not answer right after it: it is read again, then the error says that the merge was accepted."""
    import pr_ready  # type: ignore[import-not-found]

    github, pr = waiting.github, waiting.github.pr(9)
    pr["checks"] = GREEN
    github.during("pr merge", lambda: github.refuse.add("pr view"), after=True)
    monkeypatch.setattr(pr_ready, "_sleep", lambda _seconds: None)
    out = waiting.merge(code=2)
    assert "accepted the merge" in out["detail"] and PR_URL in out["detail"]

    pr["state"] = "OPEN"
    github.refuse = set()
    github.during("pr merge", lambda: github.refuse.add("pr view"), after=True)
    monkeypatch.setattr(pr_ready, "_sleep", lambda _seconds: github.refuse.clear())
    assert waiting.merge()["status"] == "merged"


@pytest.mark.parametrize("state", ["BEHIND", "BLOCKED", "queue"])
def test_merge_says_what_only_the_link_can_do(waiting: Docs, state: str) -> None:
    """Its checks passed and it is not merged: each case has its own message, and the branch stays."""
    waiting.github.pr(9).update(checks=GREEN, mergeStateStatus="CLEAN" if state == "queue" else state)
    waiting.github.merge_queue = state == "queue"
    out = waiting.merge(code=4)
    assert (out["status"], out["again"], out["url"]) == ("waiting", False, PR_URL)
    said = {"BEHIND": "behind", "BLOCKED": "approval", "queue": "queue"}[state]
    assert said in out["message"] and PR_URL in out["message"]
    if state == "BEHIND":  # updated, the branch has a new last commit, which the yes does not cover
        assert "ask the user again" in out["message"] and "same command" not in out["message"]
    assert waiting.remote(f"{DOCUMENTS}/one.md") is None
    assert waiting.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"


def test_merge_with_no_open_pull_request_is_blocked(docs: Docs) -> None:
    out = docs.merge(head="0" * 40, code=1)
    assert (out["status"], out["url"]) == ("blocked", None)
    docs.github.refuse = {"pr list"}
    assert docs.merge(head="0" * 40, code=2)["detail"]
