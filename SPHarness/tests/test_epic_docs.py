"""``epic_docs.py``: the documents of an epic reach the base branch, and nothing else does.

Git is real: the sample project, its bare origin, and a second clone for what
someone else pushes meanwhile. ``gh`` is answered in this process by
:class:`GitHub`, which keeps the pull request of the documents and merges it
on the origin.
"""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_BASE, Sample, make_sample, make_submodule, write_files

EPIC = 47
DOCUMENTS = f"docs/epics/SMP-{EPIC}"
PAGE = f"{DOCUMENTS}/README.md"
BRANCH = f"SMP-{EPIC}-docs"
PR_URL = "https://github.com/acme/sample/pull/9"
LINK = f"https://github.com/acme/sample/tree/{SAMPLE_BASE}/{DOCUMENTS}"
GREEN = [{"name": "ci", "state": "SUCCESS", "bucket": "pass", "link": "https://ci"}]
RUNNING = [{**GREEN[0], "state": "IN_PROGRESS", "bucket": "pending"}]
RED = [{**GREEN[0], "state": "FAILURE", "bucket": "fail"}]


class GitHub:
    """Answers ``gh`` and passes ``git`` on to the real runner; ``before_push`` runs once, right before a push."""

    def __init__(self, sample: Sample, real_run: Callable[..., subprocess.CompletedProcess[str]]) -> None:
        self.sample = sample
        self.real_run = real_run
        self.labels = ["scale:epic"]
        self.pr: dict[str, Any] | None = None
        self.checks: list[dict[str, str]] = []
        self.fail: set[str] = set()
        self.merged_heads: list[str] = []  # of the merged pull requests of the branch
        self.after_merge: Callable[[], object] | None = None
        self.queue = False  # the base has a merge queue: a merge only puts the pull request in it
        self.before_push: Callable[[], object] | None = None
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            if "push" in cmd and self.before_push is not None:
                action, self.before_push = self.before_push, None
                action()
            return self.real_run(cmd, **kwargs)
        assert kwargs.get("cwd") in (None, str(self.sample.main)), cmd
        self.calls.append(cmd[1:])
        family = " ".join(cmd[1:3])
        if family in self.fail:
            return subprocess.CompletedProcess(cmd, 1, "", f"gh: {family} refused (HTTP 502)")
        out = getattr(self, f"_{family.replace(' ', '_')}")(cmd)
        return subprocess.CompletedProcess(cmd, 0, out if isinstance(out, str) else json.dumps(out), "")

    def head(self, branch: str) -> str:
        return self.sample.git("rev-parse", f"refs/heads/{branch}", cwd=self.sample.origin).stdout.strip()

    def merged(self) -> list[list[str]]:
        return [call for call in self.calls if call[:2] == ["pr", "merge"]]

    def _issue_view(self, _cmd: list[str]) -> Any:
        return {"labels": [{"name": name} for name in self.labels]}

    def _repo_view(self, _cmd: list[str]) -> str:
        return "https://github.com/acme/sample\n"

    def _pr_list(self, cmd: list[str]) -> Any:
        assert cmd[cmd.index("--head") + 1] == BRANCH
        if "merged" in cmd:
            return [{"headRefOid": head} for head in self.merged_heads]
        return [self.pr] if self.pr is not None and self.pr["state"] == "OPEN" else []

    def _pr_create(self, cmd: list[str]) -> str:
        given = dict(zip(cmd[3::2], cmd[4::2], strict=True))
        assert (given["--head"], given["--base"]) == (BRANCH, SAMPLE_BASE)
        self.head(BRANCH)  # the branch is there
        self.pr = {
            "number": 9,
            "url": PR_URL,
            "title": given["--title"],
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "mergeStateStatus": "CLEAN",
            "headRefName": BRANCH,
            "baseRefName": SAMPLE_BASE,
        }
        return f"{PR_URL}\n"

    def _pr_view(self, _cmd: list[str]) -> Any:
        assert self.pr is not None
        return {**self.pr, "headRefOid": self.head(BRANCH)}

    def _run_list(self, _cmd: list[str]) -> Any:
        return [{"name": "CI", "status": "completed", "conclusion": "success"}]

    def _pr_checks(self, _cmd: list[str]) -> Any:
        return self.checks

    def _pr_merge(self, cmd: list[str]) -> str:
        assert self.pr is not None
        head = cmd[cmd.index("--match-head-commit") + 1]
        assert head == self.head(BRANCH)
        if self.queue:
            return ""
        self.sample.git("update-ref", f"refs/heads/{SAMPLE_BASE}", head, cwd=self.sample.origin)
        self.pr["state"] = "MERGED"
        if self.after_merge is not None:
            self.after_merge()
        return ""


class Docs:
    """The sample, its GitHub, and the script run from its main checkout."""

    def __init__(self, sample: Sample, github: GitHub, capsys: pytest.CaptureFixture[str]) -> None:
        self.sample = sample
        self.github = github
        self.work = sample.main / ".sph" / "epics" / f"SMP-{EPIC}"
        self._capsys = capsys

    def run(self, *args: str, code: int = 0) -> dict[str, Any]:
        import epic_docs  # type: ignore[import-not-found]

        result = epic_docs.main(list(args))
        out = json.loads(self._capsys.readouterr().out)
        assert result == code, out
        return out

    def open(self, **kwargs: int) -> dict[str, Any]:
        return self.run("open", "--issue", str(EPIC), **kwargs)

    def push(self, **kwargs: int) -> dict[str, Any]:
        return self.run("push", "--issue", str(EPIC), "--message", "what was tried", **kwargs)

    def merge(self, head: str | None = None, wait: int = 0, **kwargs: int) -> dict[str, Any]:
        """On a yes to the commit ``head``, the branch's one by default."""
        seen = head or self.github.head(BRANCH)
        return self.run("merge", "--issue", str(EPIC), "--head", seen, "--wait", str(wait), **kwargs)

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
        log = self.sample.git("log", "--format=%H", SAMPLE_BASE, "--", path, cwd=self.sample.origin).stdout.split()
        first = self.sample.git("rev-list", "--max-parents=0", SAMPLE_BASE, cwd=self.sample.origin).stdout.split()
        return bool(set(log) - set(first))

    def main_checkout(self) -> list[str]:
        """What an edit of the documents must leave as it was in the main checkout."""
        return [
            self.sample.git("rev-parse", "HEAD").stdout,
            self.sample.git("branch", "--list").stdout,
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
    kind: type[D], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> D:
    """The sample, whose base holds one document of the epic, its GitHub, run from its main checkout."""
    import utils  # type: ignore[import-not-found]

    files = {PAGE: "# The epic\n\nfirst\n", ".gitignore": ".sph/epics/\n*.log\n"}
    sample = make_sample(tmp_path / "sample", monkeypatch, files=files)
    github = GitHub(sample, utils.run)
    monkeypatch.setattr(utils, "run", github)
    monkeypatch.chdir(sample.main)
    return kind(sample, github, capsys)


@pytest.fixture
def docs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Docs:
    return make_docs(Docs, tmp_path, monkeypatch, capsys)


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
    docs.github.labels = ["kind:feature", "target:product"]
    assert docs.open(code=1)["error"] == "not an epic"
    assert not docs.work.exists()


def test_a_directory_deleted_by_hand_is_made_again(docs: Docs) -> None:
    docs.open()
    subprocess.run(["rm", "-rf", str(docs.work)], check=True)
    assert docs.open()["status"] == "opened"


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


def _edited(docs: Docs) -> list[str]:
    docs.edit("changed\n", "README.md")
    return ["README.md"]


def _added(docs: Docs) -> list[str]:
    docs.edit("new\n", "docs/new.md")
    return ["docs/new.md"]


def _moved_out(docs: Docs) -> list[str]:
    (docs.work / PAGE).rename(docs.work / "docs" / "README.md")
    return ["docs/README.md"]


def _moved_in(docs: Docs) -> list[str]:
    (docs.work / "README.md").rename(docs.work / DOCUMENTS / "moved.md")
    return ["README.md"]


def _committed(docs: Docs) -> list[str]:
    docs.edit("changed\n", "README.md")
    docs.sample.git("commit", "-q", "-a", "-m", "by hand", cwd=docs.work)
    return ["README.md"]


@pytest.mark.parametrize("change", [_edited, _added, _moved_out, _moved_in, _committed])
def test_a_path_outside_is_refused(docs: Docs, change: Callable[[Docs], list[str]]) -> None:
    docs.open()
    outside = change(docs)
    docs.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    head = docs.github.head(SAMPLE_BASE)
    for _ in range(2):  # the same answer while the change is there
        out = docs.push(code=1)
        assert (out["status"], out["outside"], out["ignored"]) == ("refused", outside, [])
        assert outside[0] in out["message"]
    assert docs.github.head(SAMPLE_BASE) == head
    assert docs.text(f"{DOCUMENTS}/trials.md") == "a trial\n"

    # Undone, the rest is published, and no commit of the base ever touched the path.
    # It is undone as any change of a working tree is: no commit of it is left there.
    tracked = [path for path in ("README.md", PAGE) if path in outside or not (docs.work / path).exists()]
    if tracked:
        docs.sample.git("restore", "--", *tracked, cwd=docs.work)
    for path in {*outside, f"{DOCUMENTS}/moved.md"} - {"README.md"}:
        (docs.work / path).unlink(missing_ok=True)
    assert docs.push()["status"] == "pushed"
    assert docs.remote(f"{DOCUMENTS}/trials.md") == "a trial\n"
    assert not any(docs.ever_touched(path) for path in outside)


def test_an_ignored_document_is_refused(docs: Docs) -> None:
    """Git would leave it out, and the directory's removal would delete it."""
    docs.open()
    docs.edit("a measure\n", f"{DOCUMENTS}/run.log")
    docs.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    out = docs.push(code=1)
    assert (out["status"], out["outside"], out["ignored"]) == ("refused", [], [f"{DOCUMENTS}/run.log"])
    assert docs.remote(f"{DOCUMENTS}/trials.md") is None
    (docs.work / DOCUMENTS / "run.log").rename(docs.work / DOCUMENTS / "run.txt")
    assert docs.push()["status"] == "pushed"
    assert docs.remote(f"{DOCUMENTS}/run.txt") == "a measure\n"


# --------------------------------------------------------------------------- #
# push: onto the base
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("when", ["before the push", "during the push"])
def test_a_push_lands_on_the_moved_base(docs: Docs, when: str) -> None:
    before = docs.main_checkout()
    docs.open()
    docs.edit("# The epic\n\nfirst\nsecond\n")

    def someone() -> None:
        docs.sample.push_from_elsewhere({"README.md": "someone else's\n", f"{DOCUMENTS}/other.md": "theirs\n"})

    if when == "before the push":
        someone()
    else:
        docs.github.before_push = someone
    out = docs.push()
    assert (out["status"], out["link"]) == ("pushed", LINK)
    assert LINK in out["message"]
    assert docs.remote() == "# The epic\n\nfirst\nsecond\n"
    assert (docs.remote("README.md"), docs.remote(f"{DOCUMENTS}/other.md")) == ("someone else's\n", "theirs\n")
    log = docs.sample.git("log", "--format=%s", SAMPLE_BASE, cwd=docs.sample.origin).stdout.splitlines()
    assert log == ["what was tried", "someone else's", "sample"]
    assert not docs.work.exists()
    assert str(docs.work) not in docs.sample.git("worktree", "list").stdout
    assert docs.main_checkout() == before


def test_a_push_with_no_change_removes_the_directory(docs: Docs) -> None:
    docs.open()
    head = docs.github.head(SAMPLE_BASE)
    assert docs.push()["status"] == "nothing"
    assert not docs.work.exists()
    # The remote already holds the same change.
    docs.open()
    docs.edit("the same\n")
    docs.sample.push_from_elsewhere({PAGE: "the same\n"})
    assert docs.push()["status"] == "nothing"
    assert docs.github.head(SAMPLE_BASE) != head
    assert not docs.work.exists()


@pytest.mark.parametrize("verb", ["open", "push"])
def test_open_and_push_wait_for_the_documents_lock(docs: Docs, verb: str) -> None:
    """The ledger's writes hold the same lock: a push never removes the directory under one, nor pushes it half
    written."""
    import fcntl

    docs.open()
    docs.edit("mine\n")
    lock = docs.work.with_name(f"{docs.work.name}.lock")
    head = docs.github.head(SAMPLE_BASE)
    done: list[dict[str, Any]] = []
    with open(lock, "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        runs = threading.Thread(target=lambda: done.append(docs.open() if verb == "open" else docs.push()))
        runs.start()
        runs.join(0.5)
        assert runs.is_alive() and not done
        assert docs.github.head(SAMPLE_BASE) == head
    runs.join(30)
    assert done[0]["status"] == ("resumed" if verb == "open" else "pushed")


def test_a_conflict_is_edited_then_pushed(docs: Docs) -> None:
    docs.open()
    docs.edit("# The epic\n\nmine\n")
    docs.edit("a trial\n", f"{DOCUMENTS}/trials.md")
    docs.sample.push_from_elsewhere({PAGE: "# The epic\n\ntheirs\n"})
    head = docs.github.head(SAMPLE_BASE)
    out = docs.push(code=1)
    assert (out["status"], out["paths"]) == ("conflict", [PAGE])
    assert all(word in docs.text() for word in ("<<<<<<< ", "mine", "theirs", ">>>>>>> "))
    git_dir = Path(docs.sample.git("rev-parse", "--absolute-git-dir", cwd=docs.work).stdout.strip())
    assert not (git_dir / "CHERRY_PICK_HEAD").exists()
    assert docs.sample.git("ls-files", "--unmerged", cwd=docs.work).stdout == ""

    again = docs.push(code=1)
    assert (again["status"], again["paths"]) == ("conflict", [PAGE])
    assert docs.github.head(SAMPLE_BASE) == head
    docs.edit("# The epic\n\ntheirs\nmine\n")
    assert docs.push()["status"] == "pushed"
    assert docs.remote() == "# The epic\n\ntheirs\nmine\n"
    assert docs.remote(f"{DOCUMENTS}/trials.md") == "a trial\n"


def test_a_heading_underlined_like_a_marker_is_no_conflict(docs: Docs) -> None:
    """Neither in the document of the conflict, once edited, nor in another one that quotes git's markers."""
    heading = "Results\n=======\n\n"
    docs.open()
    docs.edit(f"{heading}mine\n")
    docs.edit("<<<<<<< a quoted marker\n", f"{DOCUMENTS}/trials.md")
    docs.sample.push_from_elsewhere({PAGE: "# The epic\n\ntheirs\n"})
    assert docs.push(code=1)["paths"] == [PAGE]
    docs.edit(f"{heading}mine and theirs\n")
    assert docs.push()["status"] == "pushed"
    assert docs.remote() == f"{heading}mine and theirs\n"


def test_a_document_deleted_on_the_remote_is_a_conflict(docs: Docs) -> None:
    """No marker shows it: the answer names the path, and the next push publishes the version that is kept."""
    docs.open()
    docs.edit("# The epic\n\nmine\n")
    docs.sample.push_from_elsewhere({PAGE: None})
    assert docs.push(code=1)["paths"] == [PAGE]
    assert docs.text() == "# The epic\n\nmine\n"
    assert docs.push()["status"] == "pushed"
    assert docs.remote() == "# The epic\n\nmine\n"


# --------------------------------------------------------------------------- #
# push: through a pull request
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("refused_by", ["remote", "hook"])
def test_a_refused_push_goes_through_a_pull_request(docs: Docs, refused_by: str) -> None:
    docs.refuse_by(refused_by)
    head = docs.github.head(SAMPLE_BASE)
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    out = docs.push()
    assert (out["status"], out["url"], out["head"]) == ("pull-request", PR_URL, docs.github.head(BRANCH))
    assert PR_URL in out["message"]
    assert docs.github.pr is not None and docs.github.pr["title"] == f"SMP-{EPIC}: what was tried"
    assert docs.github.head(SAMPLE_BASE) == head
    assert docs.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"
    assert not docs.work.exists()

    # The next edit starts from its branch, and adds to it.
    docs.open()
    assert docs.text(f"{DOCUMENTS}/one.md") == "one\n"
    docs.edit("two\n", f"{DOCUMENTS}/two.md")
    assert docs.push()["status"] == "pull-request"
    assert docs.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"
    assert docs.remote(f"{DOCUMENTS}/two.md", BRANCH) == "two\n"
    assert len([call for call in docs.github.calls if call[:2] == ["pr", "create"]]) == 1


def test_a_push_says_whether_its_pull_request_holds_the_ledger_alone(docs: Docs) -> None:
    """All that the pull request changes, not the last push; what the base got meanwhile is no change of it."""
    docs.refuse_by("remote")

    def push(name: str, text: str) -> bool:
        docs.open()
        docs.edit(text, f"{DOCUMENTS}/{name}")
        out = docs.push()
        assert out["status"] == "pull-request"
        return bool(out["ledger_only"])

    assert push("ledger.json", "{}\n") is True
    # Straight in the origin, whose hook refuses a push there.
    hook = docs.sample.origin / "hooks" / "update"
    hook.rename(hook.with_suffix(".off"))
    docs.sample.push_from_elsewhere({f"{DOCUMENTS}/other.md": "someone else's\n"})
    hook.with_suffix(".off").rename(hook)
    assert push("ledger.json", '{"a": 1}\n') is True
    assert push("one.md", "one\n") is False
    assert push("ledger.json", "{}\n") is False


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
    docs.github.merged_heads = [docs.github.head(BRANCH)]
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
    left = docs.github.head(BRANCH)
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    for _ in range(2):
        out = docs.push(code=1)
        assert (out["status"], out["branch"], out["paths"]) == ("unmerged", BRANCH, [f"{DOCUMENTS}/old.md"])
        assert BRANCH in out["message"] and f"{DOCUMENTS}/old.md" in out["message"]
        assert docs.github.head(BRANCH) == left
    assert docs.github.pr is None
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
def test_no_answer_is_an_error(docs: Docs, silent: str) -> None:
    """Nothing reaches the base, and the directory stays, with its changes: the same command goes on."""
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    head = docs.github.head(SAMPLE_BASE)
    if silent == "pr create":
        docs.refuse_by("remote")
    away = docs.sample.origin.with_suffix(".away")
    if silent == "origin":
        docs.sample.origin.rename(away)
    else:
        docs.github.fail = {silent}
    assert docs.push(code=2)["detail"]
    if silent == "origin":
        away.rename(docs.sample.origin)
    docs.github.fail = set()
    assert docs.github.head(SAMPLE_BASE) == head
    assert docs.open()["changes"] == [f"{DOCUMENTS}/one.md"]
    docs.edit("one, and more\n", f"{DOCUMENTS}/one.md")  # over what a first try left on the branch
    assert docs.push()["status"] == ("pull-request" if silent == "pr create" else "pushed")


def test_open_never_takes_an_unread_pull_request_for_none(docs: Docs) -> None:
    docs.github.fail = {"pr list"}
    assert docs.open(code=2)["detail"]
    assert not docs.work.exists()


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #


@pytest.fixture
def waiting(docs: Docs) -> Docs:
    """The documents wait in an open pull request."""
    docs.refuse_by("hook")
    docs.open()
    docs.edit("one\n", f"{DOCUMENTS}/one.md")
    assert docs.push()["status"] == "pull-request"
    return docs


def test_merge_waits_for_the_checks(waiting: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    import pr_ready  # type: ignore[import-not-found]

    out = waiting.merge(code=4)
    assert (out["status"], out["again"], out["url"]) == ("waiting", False, PR_URL)
    none = out["message"]
    waiting.github.checks = RUNNING
    out = waiting.merge(code=4)
    assert (out["status"], out["again"]) == ("waiting", True)
    assert out["message"] != none and PR_URL in out["message"]
    assert waiting.github.merged() == []

    # Within one wait, the checks pass: it merges the commit it read, and removes the branch.
    head = waiting.github.head(BRANCH)
    monkeypatch.setattr(pr_ready, "_sleep", lambda seconds: setattr(waiting.github, "checks", GREEN))
    out = waiting.merge(wait=60)
    assert (out["status"], out["url"]) == ("merged", PR_URL)
    assert waiting.github.merged() == [["pr", "merge", "9", "--merge", "--match-head-commit", head]]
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
    assert waiting.github.pr is not None
    waiting.github.checks, waiting.github.fail = checks, fail
    waiting.github.pr.update(state)
    out = waiting.merge(code=1)
    assert (out["status"], out["url"]) == ("blocked", PR_URL)
    assert PR_URL in out["message"]
    assert waiting.remote(f"{DOCUMENTS}/one.md") is None
    assert waiting.remote(f"{DOCUMENTS}/one.md", BRANCH) == "one\n"
    assert waiting.github.merged() == ([] if not fail else waiting.github.merged()[:1])


@pytest.mark.parametrize("when", ["before the merge", "during the wait"])
def test_a_yes_never_covers_what_was_added_since(waiting: Docs, monkeypatch: pytest.MonkeyPatch, when: str) -> None:
    import pr_ready  # type: ignore[import-not-found]

    seen = waiting.github.head(BRANCH)

    def added(_seconds: float = 0) -> None:
        waiting.sample.push_from_elsewhere({f"{DOCUMENTS}/two.md": "two\n"}, BRANCH)
        waiting.github.checks = GREEN

    if when == "before the merge":
        added()
    else:
        waiting.github.checks = RUNNING
        monkeypatch.setattr(pr_ready, "_sleep", added)
    out = waiting.merge(head=seen, wait=15, code=1)
    assert (out["status"], out["url"], out["head"]) == ("changed", PR_URL, waiting.github.head(BRANCH))
    assert waiting.github.merged() == []
    # Asked again, the user says yes to what is there now.
    assert waiting.merge(head=out["head"])["status"] == "merged"
    assert waiting.remote(f"{DOCUMENTS}/two.md") == "two\n"


def test_what_was_added_since_is_said_at_once(waiting: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    """The checks of the new commit still run: the yes does not cover it, whatever they say, so nobody waits for them."""
    import pr_ready  # type: ignore[import-not-found]

    def no_wait(_seconds: float) -> None:
        raise AssertionError("it waits for the checks of a commit that the user never saw")

    seen = waiting.github.head(BRANCH)
    waiting.sample.push_from_elsewhere({f"{DOCUMENTS}/two.md": "two\n"}, BRANCH)
    waiting.github.checks = RUNNING
    monkeypatch.setattr(pr_ready, "_sleep", no_wait)
    out = waiting.merge(head=seen, wait=60, code=1)
    assert (out["status"], out["head"]) == ("changed", waiting.github.head(BRANCH))


def test_an_accepted_merge_is_never_told_as_a_failed_one(waiting: Docs, monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub does not answer right after it: it is read again, then the error says that the merge was accepted."""
    import pr_ready  # type: ignore[import-not-found]

    github = waiting.github
    github.checks = GREEN
    github.after_merge = lambda: github.fail.add("pr view")
    monkeypatch.setattr(pr_ready, "_sleep", lambda _seconds: None)
    out = waiting.merge(code=2)
    assert "accepted the merge" in out["detail"] and PR_URL in out["detail"]

    assert github.pr is not None
    github.pr["state"] = "OPEN"
    github.fail = set()
    monkeypatch.setattr(pr_ready, "_sleep", lambda _seconds: github.fail.clear())
    assert waiting.merge()["status"] == "merged"


@pytest.mark.parametrize("state", ["BEHIND", "BLOCKED", "queue"])
def test_merge_says_what_only_the_link_can_do(waiting: Docs, state: str) -> None:
    """Its checks passed and it is not merged: each case has its own message, and the branch stays."""
    assert waiting.github.pr is not None
    waiting.github.checks = GREEN
    waiting.github.queue = state == "queue"
    waiting.github.pr["mergeStateStatus"] = "CLEAN" if state == "queue" else state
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
    docs.github.fail = {"pr list"}
    assert docs.merge(head="0" * 40, code=2)["detail"]
