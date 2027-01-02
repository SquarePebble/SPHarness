"""``adoption.py``: what an adoption finds in a project, and its end, from the yes to a main checkout ready for a task.

The project is the sample that lived, adopted by ``adopt.py`` (``SPHarness/tests/_adoption.py``). Git is real; GitHub is
the fake, which merges on the bare origin. In ``filled``, what the adoption asks of the project is written and pushed, and
its pull request is open: the harness of that sample, a submodule, is a stand-in of a few files. It is the whole one in
``whole``, for the tests that run its scripts.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._adoption import BRANCH, LABELS, RIGHTS, Adoption, adoption_state
from SPHarness.tests._ci_runs import Clock, ci_run
from SPHarness.tests._paths import HARNESS_DOCS, HARNESS_INSTALL
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_BRICKS,
    SAMPLE_ENTRY_FILES,
    SAMPLE_LIVED,
    SAMPLE_PAGES,
    SAMPLE_PREFIX,
    Recorded,
    Sample,
    built_state,
    copy_state,
    refs_of,
    write_files,
)

pytestmark = [pytest.mark.real_task_names, pytest.mark.real_task_base, pytest.mark.real_paths]

IDEA = ".github/ISSUE_TEMPLATE/idea.yml"
PATHS = {
    "shipped": ["src/"],
    "product": [],
    "factory": ["scripts/", ".github/", ".gitignore"],
    "neutral": ["README.md"],
}
# What the session writes in the project, with its user.
FILLED = {
    **SAMPLE_PAGES,
    ".sph/settings.json": json.dumps(
        {"project_prefix": SAMPLE_PREFIX, "base_branch": SAMPLE_BASE, "paths": PATHS}, indent=2
    )
    + "\n",
    "AGENTS.md": f"# The sample\n\nRun `make check` before each commit.\n\n{SAMPLE_ENTRY_FILES['AGENTS.md']}",
    "CLAUDE.md": SAMPLE_ENTRY_FILES["CLAUDE.md"],
    "scripts/project/verify.sh": SAMPLE_BRICKS["scripts/project/verify.sh"],
    IDEA: SAMPLE_LIVED[IDEA].replace('["enhancement"]', '["kind:feature", "target:product"]'),
}
GREEN = [{"name": "ci", "state": "SUCCESS", "bucket": "pass", "link": "https://ci"}]
RUNNING = [{**GREEN[0], "state": "IN_PROGRESS", "bucket": "pending"}]
RED = [{**GREEN[0], "state": "FAILURE", "bucket": "fail"}]
PR = 7
WHOLE = pytest.mark.many_files("it runs the scripts of the whole harness")


class Adopting:
    """The project under adoption, and ``adoption.py`` run on it."""

    def __init__(self, adoption: Adoption, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
        import adoption as script  # type: ignore[import-not-found]
        import pr_ready  # type: ignore[import-not-found]

        import utils  # type: ignore[import-not-found]

        self.adoption, self.root, self.git, self.github = adoption, adoption.root, adoption.git, adoption.github
        self.origin = adoption.sample.origin
        self.fail: str | None = None  # the end of a word of a command, which then fails
        self._script, self._capfd, self._real_run = script, capfd, utils.run
        self.clock = Clock()
        monkeypatch.setattr(script, "REPO_ROOT", self.root)
        monkeypatch.setattr(utils, "run", self._run)
        monkeypatch.setattr(pr_ready, "_now", self.clock.now)
        monkeypatch.setattr(pr_ready, "_sleep", self.clock.sleep)
        self.github.origin = str(self.origin)

    def _run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "gh":
            return self.github(cmd, **kwargs)
        if self.fail is not None and any(word.endswith(self.fail) for word in cmd):
            return subprocess.CompletedProcess(cmd, 1, "", "it failed")
        return self._real_run(cmd, **kwargs)

    def run(self, *args: str) -> tuple[int, dict[str, Any]]:
        self._capfd.readouterr()
        try:
            code = self._script.main(list(args))
        except SystemExit as exc:
            code = exc.code
        return code, json.loads(self._capfd.readouterr().out)

    def inventory(self, status: str, code: int) -> dict[str, Any]:
        found = self.run("inventory")
        assert (found[0], found[1]["status"]) == (code, status), found
        return found[1]

    def finish(self, status: str, *options: str, head: str | None = None) -> dict[str, Any]:
        code, answer = self.run("finish", "--head", head or self.head, *options)
        assert (answer["status"], code) == (status, self._script.EXIT_CODES[status]), answer
        assert {"message", "url", "merged"} <= set(answer)
        return answer

    @property
    def head(self) -> str:
        """The commit of the branch here, the one that the user is shown."""
        return self.git("rev-parse", BRANCH)

    @property
    def pr(self) -> dict[str, Any]:
        return self.github.pr(PR)

    def push(self) -> None:
        self.git("push", "-q", "origin", f"+{BRANCH}")

    def is_back(self) -> None:
        """The main checkout is on the base, as GitHub has it, with the harness and its agents, and nothing left over."""
        assert self.git("branch", "--show-current") == SAMPLE_BASE
        assert self.git("rev-parse", "HEAD") == refs_of(self.origin)[SAMPLE_BASE]
        assert self.git("rev-parse", "HEAD:SPHarness") == self.git("-C", "SPHarness", "rev-parse", "HEAD")
        assert self.adoption.status() == []
        assert (self.root / ".claude" / "agents" / "sph-setup-task.md").is_file()
        assert BRANCH not in {*refs_of(self.origin), *refs_of(self.root / ".git")}

    def untouched(self) -> tuple[Any, ...]:
        """All that a refusal must leave: the project, and what GitHub holds."""
        return self.adoption.files(), self.git("for-each-ref", "refs/heads"), refs_of(self.origin), self.pr["state"]


Start = Callable[[str], Adopting]


@pytest.fixture
def start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> Start:
    return lambda name: Adopting(adoption_state(name, tmp_path / "sample", monkeypatch, capfd), monkeypatch, capfd)


@pytest.fixture
def adopting(start: Start) -> Adopting:
    """The project right after ``adopt.py``."""
    return start("adopted")


@pytest.fixture
def filled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> Adopting:
    """The adoption whose pull request is open, its checks green."""
    return _filled("bare", tmp_path, monkeypatch, capfd)


@pytest.fixture
def whole(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> Adopting:
    """The same, with the whole harness."""
    return _filled("whole", tmp_path, monkeypatch, capfd)


def _filled(name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> Adopting:

    def build(work: Path) -> None:
        # What a run replaces, its GitHub first, is not the test's.
        with pytest.MonkeyPatch.context() as patch:
            adoption = adoption_state(name, work, patch, capfd)
            adoption.add()
            adoption.run()
            write_files(adoption.root, FILLED)
            adoption.commit("What the project writes")
            adoption.git("push", "-q", "origin", BRANCH)

    state = built_state(f"adoption-filled-{name}", build)
    root = (tmp_path / "sample").resolve()
    adoption = Adoption(Sample.at(root, copy_state(state, root, monkeypatch)), monkeypatch, capfd)
    adoption.github.labels += ["scale:epic", *LABELS]
    adoption.github.runs = [ci_run("CI")]
    adoption.github.add_pr(BRANCH, PR, checks=GREEN)
    return Adopting(adoption, monkeypatch, capfd)


# --------------------------------------------------------------------------- #
# The inventory
# --------------------------------------------------------------------------- #


def test_the_inventory(adopting: Adopting) -> None:
    before = adopting.git("rev-parse", SAMPLE_BASE)
    found = adopting.inventory("adopting", 0)
    assert found["instructions"] == [{"path": "CLAUDE.md", "lines": 5, "link": None}]
    assert found["claude"] == [".claude/commands/ship.md", RIGHTS]
    assert found["workflows"] == [".github/workflows/tests.yml"]
    assert found["same_text"] is False
    assert found["uncovered"] == [{"path": "README.md", "files": 1}, {"path": "src/", "files": 1}]
    assert found["cut_from"] == before

    ours = "# {}\n\nRun `make check`.\n"
    adopting.adoption.put("CLAUDE.md", ours.format("CLAUDE.md"))
    adopting.adoption.put("AGENTS.md", ours.format("AGENTS.md"))
    adopting.adoption.put(".cursor/rules/style.mdc", "Ours.\n")
    adopting.adoption.put("src/part/notes.txt", "Ours.\n")
    (adopting.root / "src" / "GEMINI.md").symlink_to("../AGENTS.md")
    adopting.adoption.put(".sph/settings.json", json.dumps({"project_prefix": "SMP", "paths": PATHS}))
    found = adopting.inventory("adopting", 0)
    assert found["same_text"] is True
    # AGENTS.md is the adoption's: the project had none.
    assert [(each["path"], each["link"]) for each in found["instructions"]] == [
        (".cursor/rules/style.mdc", None),
        ("CLAUDE.md", None),
        ("src/GEMINI.md", "../AGENTS.md"),
    ]
    assert found["uncovered"] == [{"path": ".cursor/", "files": 1}]


def test_the_inventory_of_a_project_that_shows_signatures(adopting: Adopting, tmp_path: Path) -> None:
    """With ``log.showSignature``, git says the signature of a commit before what it is asked for."""
    gpg = tmp_path / "gpg"
    gpg.write_text(
        """#!/bin/sh
case " $* " in
*" --verify "*)
    echo "gpg: Good signature" >&2
    echo "[GNUPG:] GOODSIG 0 ours" ;;
*)
    cat > /dev/null
    echo "[GNUPG:] SIG_CREATED D" >&2
    printf -- '-----BEGIN PGP SIGNATURE-----\\n\\nours\\n-----END PGP SIGNATURE-----\\n' ;;
esac
"""
    )
    gpg.chmod(0o755)
    adopting.git("config", "--global", "gpg.program", str(gpg))
    adopting.git("config", "--global", "log.showSignature", "true")
    adopting.git("commit", "-q", "--amend", "--no-edit", "-S")
    assert len(adopting.git("log", "-1", "--format=%H").splitlines()) > 1
    assert adopting.inventory("adopting", 0)["cut_from"] == adopting.git("rev-parse", SAMPLE_BASE)


def test_where_the_adoption_stands(start: Start) -> None:
    adopting = start("adopted")
    adopting.adoption.put(".sph/settings.json", "{")
    message = adopting.inventory("error", 2)["message"]
    assert "settings.json" in message and "/sph-adopt" in message
    adopting.git("stash", "push", "-q", "--include-untracked")

    adopting.git("switch", "-q", SAMPLE_BASE)
    assert f"git switch {BRANCH}" in adopting.inventory("elsewhere", 1)["message"]
    # As a rebase that stopped leaves it.
    adopting.git("checkout", "-q", "--detach", BRANCH)
    assert "git rebase --abort" in adopting.inventory("elsewhere", 1)["message"]
    # A branch cut from the adoption's holds the harness as the base does, once merged.
    adopting.git("switch", "-q", "-C", SAMPLE_BASE, BRANCH)
    message = adopting.inventory("adopted", 1)["message"]
    assert f"SPHarness/sph SPHarness/scripts/adoption.py finish --head {adopting.head}" in message
    adopting.git("branch", "-q", "-D", BRANCH)
    assert "/sph-principles" in adopting.inventory("adopted", 1)["message"]


def test_no_adoption_is_started(start: Start) -> None:
    adopting = start("added")
    assert "adopt.py" in adopting.inventory("not-started", 1)["message"]
    adopting.git("switch", "-q", "-c", BRANCH)
    assert "adopt.py" in adopting.inventory("not-started", 1)["message"]


# --------------------------------------------------------------------------- #
# The finish
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("method", ["merge", "squash", "rebase"])
def test_the_finish(filled: Adopting, method: str) -> None:
    head, tree = filled.head, filled.git("rev-parse", f"{BRANCH}^{{tree}}")
    answer = filled.finish("done", *([] if method == "merge" else ["--method", method]))
    assert (answer["merged"], answer["url"]) == (True, filled.pr["url"])
    [merge] = filled.github.asked("pr", "merge")
    assert merge[3:] == [str(PR), f"--{method}", "--match-head-commit", head]
    filled.is_back()
    assert filled.git("rev-parse", "HEAD^{tree}") == tree
    assert f"The branch {BRANCH} was deleted on GitHub and here" in answer["message"]


def test_a_branch_with_a_commit_of_its_own_is_kept(filled: Adopting) -> None:
    """Here, and on GitHub, once the pull request is merged without it."""
    head = filled.head
    filled.github.merge(PR)
    filled.adoption.put("notes.txt", "mine\n")
    filled.adoption.commit()
    mine = filled.head
    said = filled.finish("done", head=head)["message"]
    assert f"local branch {BRANCH} is kept" in said
    assert refs_of(filled.root / ".git")[BRANCH] == mine and BRANCH not in refs_of(filled.origin)

    filled.push()
    filled.git("branch", "-q", "-f", BRANCH, head)
    said = filled.finish("done", head=head)["message"]
    assert f"{BRANCH} on GitHub is kept" in said
    assert refs_of(filled.origin)[BRANCH] == mine and BRANCH not in refs_of(filled.root / ".git")


def _another_head(adopting: Adopting) -> None:
    adopting.adoption.sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, BRANCH)


def _red(adopting: Adopting) -> None:
    adopting.pr["checks"] = RED


def _running(adopting: Adopting) -> None:
    adopting.pr["checks"] = RUNNING


def _local_work(adopting: Adopting) -> None:
    adopting.adoption.put("notes.txt", "mine\n")


def _no_approval(adopting: Adopting) -> None:
    adopting.pr["mergeStateStatus"] = "BLOCKED"


def _refused(adopting: Adopting) -> None:
    adopting.github.refuse = {"pr merge"}


def _queued(adopting: Adopting) -> None:
    adopting.github.merge_queue = True


def _base_ahead(adopting: Adopting) -> None:
    tree = adopting.git("rev-parse", f"{SAMPLE_BASE}^{{tree}}")
    adopting.git("branch", "-f", SAMPLE_BASE, adopting.git("commit-tree", tree, "-p", SAMPLE_BASE, "-m", "mine alone"))


def _base_diverged(adopting: Adopting) -> None:
    _base_ahead(adopting)
    adopting.adoption.sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, SAMPLE_BASE)


def _squash_alone(adopting: Adopting) -> None:
    adopting.github.merge_methods = ["squash"]


def _another_base(adopting: Adopting) -> None:
    adopting.git("push", "-q", "origin", f"{SAMPLE_BASE}:refs/heads/other")
    adopting.pr["baseRefName"] = "other"


def _adopted_meanwhile(adopting: Adopting) -> None:
    adopting.github.merge_commit(SAMPLE_BASE, adopting.head, "adopted by someone")


def _another_branch(adopting: Adopting) -> None:
    adopting.git("switch", "-q", "-c", "mine")


def _closed(adopting: Adopting) -> None:
    adopting.pr["state"] = "CLOSED"


@pytest.mark.parametrize(
    ("change", "status", "why"),
    [
        (_another_head, "changed", "another commit"),
        (_red, "blocked", "ci"),
        (_running, "waiting", "Run the same command again"),
        (_local_work, "blocked", "notes.txt"),
        (_no_approval, "waiting", "approval"),
        (_refused, "blocked", "GitHub refused it"),
        (_queued, "waiting", "merge queue"),
        (_base_ahead, "blocked", "mine alone"),
        (_base_diverged, "blocked", "someone else's"),
        (_squash_alone, "method", "later task"),
        (_another_base, "blocked", "other"),
        (_adopted_meanwhile, "blocked", "already holds the harness"),
        (_another_branch, "blocked", f"git switch {BRANCH}"),
        (_closed, "blocked", "no open pull request"),
    ],
)
def test_the_finish_merges_nothing(filled: Adopting, change: Callable[[Adopting], None], status: str, why: str) -> None:
    change(filled)
    before = filled.untouched()
    answer = filled.finish(status)
    assert why in answer["message"] and answer["merged"] is False
    if change is _base_diverged:
        # GitHub would refuse a push.
        assert "mine alone" in answer["message"] and "push" not in answer["message"].lower()
    assert filled.untouched() == before
    expected = {
        _another_head: {"head": refs_of(filled.origin)[BRANCH]},
        _running: {"again": True},
        _no_approval: {"again": False},
        _queued: {"again": True},
        _squash_alone: {"allowed": ["squash"]},
    }.get(change, {})
    assert {key: answer[key] for key in expected} == expected


def test_what_can_be_no_adoption_is_refused(filled: Adopting) -> None:
    """A bad commit, and a pull request merged by an adoption that was removed since: no return, no branch deleted."""
    assert filled.finish("error", head="abc")["merged"] is False
    filled.github.merge(PR)
    base = SAMPLE_BASE
    filled.adoption.sample.push_from_elsewhere({"SPHarness": None}, base, message="remove the harness")
    before = filled.untouched()
    assert "no open pull request" in filled.finish("blocked")["message"]
    assert filled.untouched() == before
    filled.git("switch", "-q", base)
    filled.git("branch", "-q", "-D", BRANCH)
    assert "nothing to finish" in filled.finish("blocked", head="0" * 40)["message"]


@pytest.mark.parametrize("one_branch", [False, True])
def test_a_base_that_was_never_checked_out_here(filled: Adopting, one_branch: bool) -> None:
    """It follows the one of GitHub, for the ``git pull`` that comes later, in a clone of another branch alone too."""
    filled.git("branch", "-q", "-D", SAMPLE_BASE)
    if one_branch:
        filled.git("push", "-q", "origin", "HEAD:refs/heads/other")
        filled.git("config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
    filled.finish("done")
    filled.git("pull", "-q")
    filled.is_back()


def test_a_merge_that_cannot_be_read_since(filled: Adopting) -> None:
    filled.github.during("pr merge", lambda: filled.github.refuse.add("pr view"), after=True)
    assert "GitHub accepted the merge" in filled.finish("error")["message"]
    filled.github.refuse.clear()
    filled.finish("done")
    filled.is_back()


# The end of a word of the command that each step of the return runs.
STEPS = {
    "fetch": f"refs/heads/{SAMPLE_BASE}:refs/heads/{SAMPLE_BASE}",
    "switch": "switch",
    "harness": "submodule",
    "render": "render_agents.py",
    "on-github": "--delete",
    "here": "-D",
}


@pytest.mark.parametrize("step", STEPS)
def test_a_finish_run_again(filled: Adopting, step: str) -> None:
    """After a merge made on GitHub, of another commit than the one shown, and a return cut at one step."""
    shown = filled.head
    # It holds another version of the harness too, which the return brings.
    moved = Recorded(filled.adoption.harness.publish("2026.02.01.1", {"more.txt": "more\n"}))
    filled.adoption.sample.push_from_elsewhere({"more.txt": "more\n", "SPHarness": moved}, BRANCH)
    filled.github.merge(PR)
    filled.fail = STEPS[step]
    assert filled.finish("blocked", head=shown)["merged"] is True
    assert BRANCH in refs_of(filled.root / ".git")
    if step not in ("fetch", "switch"):
        assert f"finish --head {filled.head}" in filled.inventory("adopted", 1)["message"]
    filled.fail = None
    assert filled.finish("done", head=shown)["merged"] is True
    filled.is_back()
    assert filled.github.asked("pr", "merge") == []


def test_a_return_with_local_work_waits(filled: Adopting) -> None:
    filled.github.merge(PR)
    filled.adoption.put("notes.txt", "mine\n")
    answer = filled.finish("blocked")
    assert answer["merged"] is True and "notes.txt" in answer["message"]
    assert filled.git("branch", "--show-current") == BRANCH


@WHOLE
def test_ready_for_a_first_task(whole: Adopting, capfd: pytest.CaptureFixture[str]) -> None:
    """Nothing is missing on the branch, nor on the base once the adoption is finished."""
    import check_project  # type: ignore[import-not-found]

    def check() -> str:
        capfd.readouterr()
        check_project.main([])
        return capfd.readouterr().out

    assert check().splitlines()[-1] == "nothing is missing"
    whole.finish("done")
    whole.is_back()
    assert check().splitlines()[-1] == "nothing is missing"


# --------------------------------------------------------------------------- #
# The way before, and the way back
# --------------------------------------------------------------------------- #


@WHOLE
def test_the_way_before_still_works(
    whole: Adopting, capfd: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A branch that is no task's passes the harness's checks, its hooks say nothing, and the project's own files are as
    before, but for what an adoption changes in them."""
    import change_set  # type: ignore[import-not-found]
    import check_doc_drift  # type: ignore[import-not-found]
    import check_project  # type: ignore[import-not-found]
    import lane_check  # type: ignore[import-not-found]

    before = whole.git("rev-parse", SAMPLE_BASE)
    whole.finish("done")
    changed = whole.git("diff", "--name-only", "--diff-filter=a", before, "HEAD").splitlines()
    assert set(changed) == {".gitignore", RIGHTS, "CLAUDE.md", IDEA}
    assert (whole.root / ".gitignore").read_text(encoding="utf-8").startswith(SAMPLE_LIVED[".gitignore"])
    old, new = json.loads(SAMPLE_LIVED[RIGHTS]), json.loads((whole.root / RIGHTS).read_text(encoding="utf-8"))
    assert new["permissions"]["deny"] == old["permissions"]["deny"]
    assert set(old["permissions"]["allow"]) <= set(new["permissions"]["allow"])
    assert new["hooks"]["Stop"][0] == old["hooks"]["Stop"][0]

    whole.git("switch", "-q", "-c", "fix-the-greeting")
    whole.adoption.put("src/app.sh", "echo hello, world\n")
    whole.adoption.commit()
    # The lane check reads the branch of the tree that holds its script: here, the one where the tests run.
    monkeypatch.setattr(change_set, "REPO_ROOT", whole.root)
    assert lane_check.check("fix-the-greeting") == lane_check.LaneCheckResult()
    given = ["--repo-root", str(whole.root), "--branch", "fix-the-greeting", "--paths", "src/app.sh"]
    assert check_doc_drift.main(given) == 0
    assert check_project.main([]) == 0
    capfd.readouterr()

    ours = [hook["command"] for groups in new["hooks"].values() for group in groups for hook in group["hooks"]]
    ours = [command for command in ours if "SPHarness" in command]
    events = ("SessionStart", "PreToolUse", "Stop")
    assert len(ours) == len(events)
    for command, event in zip(ours, events, strict=True):
        told = {"hook_event_name": event, "session_id": "s", "cwd": str(whole.root), "tool_name": "Bash"}
        told["tool_input"] = {"command": "make check"}
        done = subprocess.run(
            ["sh", "-c", command],
            cwd=whole.root,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(whole.root)},
            input=json.dumps(told),
            capture_output=True,
            text=True,
            check=False,
        )
        assert (done.returncode, done.stdout, done.stderr) == (0, "", ""), event


def _way_back() -> list[str]:
    """The blocks of commands of the section that removes the harness, in their order: what finds the commits, the
    versions, the revert, and what each machine does."""
    page = (HARNESS_DOCS / "install.md").read_text(encoding="utf-8")
    section = page.split("\n## Remove the harness\n")[1].split("\n## ")[0]
    return re.findall(r"^```bash\n(.*?)^```$", section, re.MULTILINE | re.DOTALL)


@pytest.mark.parametrize("lived", [False, True], ids=["at-once", "after-a-task-and-a-version"])
@pytest.mark.parametrize("method", ["merge", "squash", "rebase"])
def test_the_way_back(whole: Adopting, method: str, lived: bool) -> None:
    before = whole.git("rev-parse", f"{SAMPLE_BASE}^{{tree}}")
    whole.finish("done", *([] if method == "merge" else ["--method", method]))
    theirs = {}
    if lived:
        theirs = _a_task_and_a_version(whole)

    find, versions, revert, machine = _way_back()
    first, last = whole.git(*shlex.split(find.splitlines()[0])[1:]), whole.pr["mergeCommit"]["oid"]
    assert (first == last) == (method != "rebase")

    def shell(block: str) -> None:
        whole.adoption.shell(block.replace("<first>", first).replace("<last>", last))

    shell(versions)
    shell(revert)
    whole.git("commit", "-q", "-m", "remove the harness")
    # In zsh, the shell of macOS, a pattern that matches nothing stops the command.
    subprocess.run(["bash", "-O", "failglob", "-ec", machine], cwd=whole.root, capture_output=True, check=True)

    assert whole.adoption.status() == []
    changed = whole.git("diff", "--name-only", before, "HEAD").splitlines()
    assert sorted(changed) == sorted(theirs)
    assert {path: (whole.root / path).read_text(encoding="utf-8") for path in theirs} == theirs
    left = {path.name for path in whole.root.iterdir()}
    assert left == {".git", *(line.split("/")[0] for line in whole.git("ls-files").splitlines())}
    assert "submodule" not in whole.git("config", "--local", "--list")


def _a_task_and_a_version(adopting: Adopting) -> dict[str, str]:
    """After the adoption: the work of a task, a setting of the project's own, and a version of the harness that brings a
    command and a right; what must stay of it, by path."""
    root, harness = adopting.root, adopting.adoption.harness
    original = json.loads((HARNESS_INSTALL / "claude-settings.json").read_text(encoding="utf-8"))
    original["permissions"]["allow"].insert(3, "Bash(SPHarness/sph SPHarness/scripts/brand_new.py:*)")
    command = "---\ndescription: New.\n---\n\nDo it: $ARGUMENTS\n"
    harness.publish(
        "2026.02.01.1",
        {
            "install/claude-settings.json": json.dumps(original),
            "install/commands/sph-brand-new.md": command,
            "scripts/brand_new.py": "",
        },
    )
    settings = {"cleanupPeriodDays": 20, **json.loads((root / RIGHTS).read_text(encoding="utf-8"))}
    adopting.adoption.put(RIGHTS, json.dumps(settings, indent=4) + "\n")
    theirs = {"src/app.sh": "echo hello, world\n", "docs/stories/SMP-3.story.md": "# SMP-3\n"}
    write_files(root, theirs)
    adopting.adoption.commit("the work of a task")

    move = "git -C SPHarness fetch -q --tags origin && git -C SPHarness checkout -q release-v2026.02.01.1"
    sync = f"{shlex.quote(sys.executable)} SPHarness/scripts/sync_project.py --files-only"
    adopting.adoption.shell(f"{move} && git add SPHarness && {sync}")
    adopting.adoption.commit("move the harness")
    assert "brand_new.py" in (root / RIGHTS).read_text(encoding="utf-8")
    assert (root / ".claude/commands/sph-brand-new.md").is_file()
    adopting.git("push", "-q", "origin", SAMPLE_BASE)
    own = {"cleanupPeriodDays": 20, **json.loads(SAMPLE_LIVED[RIGHTS])}
    return {**theirs, RIGHTS: json.dumps(own, indent=4) + "\n"}


@WHOLE
def test_the_way_back_stops_once_on_what_changed_since(whole: Adopting) -> None:
    """After a rebase, in files that several commits of the adoption wrote: what no conflict holds is reverted too."""
    whole.finish("done", "--method", "rebase")
    whole.adoption.put("AGENTS.md", FILLED["AGENTS.md"].replace("What it is.", "What it is now."))
    whole.adoption.commit("a rule written since")
    find, _, revert, _ = _way_back()
    first, last = whole.git(*shlex.split(find.splitlines()[0])[1:]), whole.pr["mergeCommit"]["oid"]
    command = revert.replace("<first>", first).replace("<last>", last)
    done = subprocess.run(["sh", "-c", command], cwd=whole.root, capture_output=True, text=True, check=False)
    assert done.returncode == 1
    assert whole.git("ls-files", "--unmerged", "--format=%(path)").split() == ["AGENTS.md", "AGENTS.md"]
    whole.git("rm", "-q", "AGENTS.md")
    whole.git("commit", "-q", "-m", "remove the harness")
    assert whole.git("diff", "--name-only", whole.git("rev-parse", f"{first}^"), "HEAD") == ""
