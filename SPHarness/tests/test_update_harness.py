"""update_harness.py: the move of a project to a published version of the harness.

On the sample, its harness a submodule whose local origin publishes versions (``release-v*`` tags on ``release``, each
with its ``VERSION``), installed as ``SPHarness/docs/install.md`` says (``test_chain.py``). GitHub is the fake, as a
program first on ``PATH``; ``claude`` is the conftest's fake. The tests share one starting state, a move just set up
(:func:`_set_up`), and each verb runs at least once as the agents run it: ``start`` on the main checkout, the others in
the task's worktree, from the main checkout's harness, which passes each call on to the version that the move goes to
when that one is the newer. What a verb decides beside that runs in this process (:meth:`Move.inside`).
"""

from __future__ import annotations

import contextlib
import inspect
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub, FakeIssue
from SPHarness.tests._sample import (
    HARNESS_RELEASE,
    SAMPLE_NAMES,
    HarnessOrigin,
    Sample,
    built_state,
    copy_state,
    refs_of,
)
from SPHarness.tests.conftest import NO_CACHE, NO_PIP, FakeClaude, write_harness_python, write_own_python
from SPHarness.tests.test_chain import FILED, LABELS, SESSION, Chain, _missing, installed_chain

# The versions of the shared state: the base records FIRST, the open move goes to SECOND; OLDEST has a broken mover and
# none of its rights. A test publishes the later ones.
OLDEST, FIRST, SECOND, THIRD = "2025.12.01.0", "2026.01.05.0", "2026.02.10.0", "2026.03.15.1"
WHOLE = pytest.mark.many_files("the whole harness in two versions, in a project and in the worktree of its move")
NOTE = "The project names its release step"
NOTE_TEXT = "Every project writes `scripts/project/release.sh`.\n\n```bash\n## not a heading\n```"
NOTES_PAGE = "# Upgrade notes\n\nWhat a version asks of the projects.\n"
ADDED = "Bash(python SPHarness/scripts/newer.py:*)"
REMOVED = "Bash(python **/SPHarness/scripts/sweep_sessions.py:*)"
OWN_RIGHTS = [
    "Bash(python SPHarness/scripts/abandon_task.py:*)",
    "Bash(python **/SPHarness/scripts/abandon_task.py:*)",
    "Bash(python SPHarness/scripts/update_harness.py:*)",
    "Bash(python **/SPHarness/scripts/update_harness.py:*)",
]


class Move:
    """The sample, installed with its harness a submodule, and a GitHub of many issues."""

    def __init__(self, chain: Chain, monkeypatch: pytest.MonkeyPatch) -> None:
        self.chain = chain
        self._monkeypatch = monkeypatch
        assert chain.harness is not None
        self.harness: HarnessOrigin = chain.harness
        self.main = chain.sample.main
        self.script = self.main / "SPHarness" / "scripts" / "update_harness.py"

    # -- GitHub ---------------------------------------------------------------

    @property
    def github(self) -> FakeGitHub:
        return self.chain.github

    def refuse(self, *keys: str) -> None:
        """GitHub refuses the commands of ``keys``, and no other."""
        with self.chain.program.changed() as github:
            github.refuse = set(keys)

    def issue(self, number: int) -> FakeIssue:
        return self.github.issues[number]

    def rewrite(self, number: int, body: str) -> None:
        """The issue's text is changed on GitHub."""
        with self.chain.program.changed() as github:
            github.issues[number].body = body

    def closed_by_hand(self, branch: str, head: str) -> None:
        """The pull request of ``branch``, at ``head``, was closed on GitHub."""
        with self.chain.program.changed() as github:
            github.add_pr(branch, 9, state="CLOSED", headRefOid=head)

    def filed(self) -> list[int]:
        return sorted(self.github.issues)

    def goes_to(self, number: str) -> None:
        """The open move goes to the version ``number``, published by now."""
        self.rewrite(FILED, self.issue(FILED).body.replace(SECOND, number))

    def remote_branch(self, issue: int) -> str | None:
        """The commit of the branch of ``issue`` on the project's origin; ``None`` when it is gone."""
        return refs_of(self.chain.sample.origin).get(SAMPLE_NAMES.branch(issue))

    # -- versions -------------------------------------------------------------

    def publish(self, number: str, files: dict[str, str] | None = None, removed: tuple[str, ...] = ()) -> str:
        return self.harness.publish(number, files, removed=removed)

    def record(self, commit: str) -> None:
        """The project's base records ``commit``, which its main checkout holds."""
        git = self.chain.sample.git
        git("fetch", "-q", "origin", cwd=self.main / "SPHarness")
        git("checkout", "-q", commit, cwd=self.main / "SPHarness")
        git("commit", "-q", "-m", "take the harness", "SPHarness")
        git("push", "-q")

    def original(self, path: str) -> str:
        """A file of the harness as its base holds it, which no version changed."""
        return (self.harness.clone / path).read_text(encoding="utf-8")

    def settings_original(self, *, add: tuple[str, ...] = (), remove: tuple[str, ...] = ()) -> str:
        data = json.loads(self.original("install/claude-settings.json"))
        allow = data["permissions"]["allow"]
        data["permissions"]["allow"] = [rule for rule in allow if rule not in remove] + list(add)
        return json.dumps(data, indent=2) + "\n"

    # -- runs -----------------------------------------------------------------

    def start(self, *args: str, code: int = 0) -> dict[str, Any]:
        return self.chain.json(self.main, "update_harness.py", "start", *args, code=code)

    def call(self, work: Path, *args: str, code: int = 0, stdin: str = "", script: str | None = None) -> str:
        """What a verb prints, run in ``work`` from the main checkout's harness, as the move's agent runs it, or from
        ``script``."""
        command = [sys.executable, script or str(self.script), *args]
        result = self.chain.program.run(command, cwd=work, env=self.chain.env, input=stdin)
        assert result.returncode == code, f"{args}:\n{result.stdout}\n{result.stderr}"
        assert "Traceback" not in result.stderr, result.stderr
        return result.stdout or result.stderr

    def verb(self, work: Path, *args: str, code: int = 0, stdin: str = "", script: str | None = None) -> dict[str, Any]:
        """:meth:`call`, for a verb that prints JSON."""
        return json.loads(self.call(work, *args, code=code, stdin=stdin, script=script))

    @contextlib.contextmanager
    def here(self, work: Path, *, script: Path | None = None) -> Iterator[Any]:
        """``update_harness`` in this process, run in ``work`` as the version that leads runs it, or as ``script``: its
        ``gh`` is the fake, its git and the scripts that it starts are real."""
        import project_settings  # type: ignore[import-not-found]
        import update_harness  # type: ignore[import-not-found]

        import utils  # type: ignore[import-not-found]

        real = utils.run

        def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if cmd[0] != "gh":
                return real(cmd, **kwargs)
            with self.chain.program.changed() as github:
                return github(cmd, **kwargs)

        with self._monkeypatch.context() as patch:
            patch.chdir(work)
            patch.setattr(utils, "run", run)
            patch.setattr(project_settings, "_PLACES", {})
            for name in ("PATH", "SAMPLE_LOG"):
                patch.setenv(name, self.chain.env[name])
            if script is not None:
                patch.setattr(update_harness, "HERE", script.parent)
            yield update_harness

    def inside(self, work: Path, *args: str, code: int = 0, script: Path | None = None) -> dict[str, Any]:
        """What a verb prints, run in this process (:meth:`here`)."""
        printed = io.StringIO()
        with self.here(work, script=script) as update_harness, contextlib.redirect_stdout(printed):
            assert update_harness.main(list(args)) == code, printed.getvalue()
        return json.loads(printed.getvalue())

    def run(self, command: str, code: int = 0) -> dict[str, Any]:
        """A command that a JSON gives, as the session runs it, on the main checkout."""
        argv = shlex.split(command)
        assert argv[0] == "python" and "SPHarness/scripts/" in argv[1]
        result = self.chain.program.run([sys.executable, *argv[1:]], cwd=self.main, env=self.chain.env)
        assert result.returncode == code, f"{command}:\n{result.stdout}\n{result.stderr}"
        return json.loads(result.stdout)

    def worktree(self, issue: int) -> Path:
        return self.chain.sample.worktrees / SAMPLE_NAMES.branch(issue)

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return self.chain.sample.git(*args, cwd=cwd).stdout


SCRIPT = "scripts/update_harness.py"
STEPS = "scripts/agent_templates/_move_steps.md.j2"
MAIN_GUARD = 'if __name__ == "__main__":\n'
# A verb that one version alone has: it says what reached it, and exits with a code of its own.
PROBE = """
_served = main


def main(argv: list[str] | None = None) -> int:
    if sys.argv[1:2] != ["probe"]:
        return _served(argv)
    output_json({"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": str(Path.cwd()), "script": __file__})
    return 7


"""
OF_THE_SECOND = "A step that the second version alone has."
# What the oldest version lacks: the command of the move and what it calls.
OWN_FILES = (
    "scripts/abandon_task.py",
    "install/commands/sph-update-harness.md",
    "scripts/agent_templates/sph-update-harness.md.j2",
)


def _leading(move: Move) -> dict[str, str]:
    """The files of a version whose ``start``, ``move``, steps and verbs are told from the ones in place."""
    script = move.original(SCRIPT).replace(MAIN_GUARD, PROBE + MAIN_GUARD)
    script = script.replace('"Moving the harness"', '"The second version moves the harness"')
    script = script.replace('"moved": ', '"led_by": "the second version", "moved": ')
    assert all(part in script for part in ("_served", "The second version moves", "led_by"))
    return {SCRIPT: script, STEPS: f"{move.original(STEPS)}\n{OF_THE_SECOND}\n"}


def _github(sample: Sample) -> FakeGitHub:
    """A GitHub that has no issue yet, and answers what the move asks, its setup and its finish included."""
    only = {
        *("issue view", "issue list", "create", "issue close", "label list", "label create"),
        *("pr list", "pr view", "pr close", "read", "bulk", "id", "post"),
    }
    return FakeGitHub(labels=[*LABELS, "base:trunk"], origin=str(sample.origin), next_number=FILED, only=only)


def _set_up(work: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude) -> None:
    """The shared state: the versions published, the base at the first, and the move to the second just set up, whose
    issue is kept in a file."""
    chain = installed_chain(tmp_path, monkeypatch, fake_claude, submodule=True, root=work)
    chain.env["PYTHONDONTWRITEBYTECODE"] = "1"  # a cache would hold the path of the build
    chain.program.put(_github(chain.sample))
    write_harness_python(chain.sample.main, first=f"{NO_PIP}\n{NO_CACHE}")
    move = Move(chain, monkeypatch)
    settings = "install/claude-settings.json"
    older = {
        settings: move.settings_original(remove=tuple(OWN_RIGHTS)),
        SCRIPT: BROKEN,
        "docs/upgrade-notes.md": NOTES_PAGE,
    }
    move.publish(OLDEST, older, removed=OWN_FILES)
    kept = {path: move.original(path) for path in (settings, SCRIPT, *OWN_FILES)}
    move.record(move.publish(FIRST, kept))
    # A second version that brings a note, one right, and loses two others, one of this script.
    second = {
        "docs/upgrade-notes.md": f"{NOTES_PAGE}\n## {NOTE}\n\n{NOTE_TEXT}\n",
        settings: move.settings_original(add=(ADDED,), remove=(REMOVED, OWN_RIGHTS[0])),
    }
    move.publish(SECOND, {**second, **_leading(move)})
    started = move.start()
    assert (started["status"], started["issue"]) == ("started", FILED), started
    issue = move.issue(FILED)
    kept_issue = {"title": issue.title, "body": issue.body, "labels": issue.labels}
    (work / "issue.json").write_text(json.dumps(kept_issue), encoding="utf-8")
    # What the setup wrote with the path of the build, git's files aside: the fixture makes the link again, and a script
    # that needs an agent renders it.
    shutil.rmtree(move.worktree(FILED) / ".claude" / "agents")
    (move.worktree(FILED) / ".sph" / "venv").unlink()


BROKEN = 'raise SystemExit("a broken mover")\n'


@pytest.fixture
def move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude) -> Move:
    """A move just set up (:func:`_set_up`): a copy, with a GitHub of its own."""
    state = built_state("move", lambda work: _set_up(work, tmp_path, monkeypatch, fake_claude))
    root = (tmp_path / "sample").resolve()
    sample = Sample.at(root, copy_state(state, root, monkeypatch))
    fake_claude.background(SESSION)
    chain = Chain(sample, tmp_path, HarnessOrigin.at(root))
    github = _github(sample)
    github.add(FILED, **json.loads((root / "issue.json").read_text(encoding="utf-8")))
    github.next_number = FILED + 1
    chain.program.put(github)
    move = Move(chain, monkeypatch)
    write_harness_python(sample.main, first=NO_PIP)
    write_own_python(sample.main)
    (move.worktree(FILED) / ".sph" / "venv").symlink_to(sample.main / ".sph" / "venv", target_is_directory=True)
    return move


def _local_rights(work: Path) -> list[str]:
    """The rights of the worktree's own settings, which git ignores."""
    path = work / ".claude" / "settings.local.json"
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return settings.get("permissions", {}).get("allow", [])


def _version_line(tag: str) -> str:
    return f"Harness version: {tag}"


# --------------------------------------------------------------------------- #
# start
# --------------------------------------------------------------------------- #


@WHOLE
def test_an_open_move_is_found_then_abandoned_for_the_newest_version(move: Move, fake_claude: FakeClaude) -> None:
    """The question of the abandon comes back with its answers; after its yes, the same command goes on. The installed
    scripts abandon and set up: those of the version asked for would refuse this project."""
    broken = 'raise SystemExit("refused by the version moved to")\n'
    move.publish(THIRD, dict.fromkeys(("scripts/setup_task.py", "scripts/abandon_task.py"), broken))
    work = move.worktree(FILED)
    assert work.is_dir()

    # In the task's worktree, start says where to run it, and does nothing.
    wrong = move.chain.json(work, "update_harness.py", "start", code=2)
    assert wrong["status"] == "wrong-place"
    assert "claude --agent sph-update-harness" in wrong["message"]

    # A second move while the first is open: the two ways forward, nothing filed.
    open_move = move.start()
    assert (open_move["status"], open_move["issue"]) == ("open-move", FILED)
    labels = ["Pick it up", "Abandon it and start this one"]  # wording: the labels of the two options
    assert [answer["label"] for answer in open_move["answers"]] == labels
    assert "next_step.py --next-cmd update-harness" in open_move["answers"][0]["run"]
    assert move.filed() == [FILED]
    abandon = open_move["answers"][1]["run"]

    # Its PR already closed by hand; its branch holds someone's commit, that nothing else keeps.
    branch, head = SAMPLE_NAMES.branch(FILED), move.remote_branch(FILED)
    assert head is not None
    move.closed_by_hand(branch, head)
    theirs = move.chain.sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, branch, message="their work")
    stopped = move.run(abandon, code=2)
    assert (stopped["status"], stopped["finish"]["status"]) == ("error", "question"), stopped
    assert "their work" in stopped["finish"]["message"]
    assert (move.remote_branch(FILED), move.issue(FILED).state) == (theirs, "OPEN")

    [yes] = [answer["run"] for answer in stopped["finish"]["answers"] if answer["run"] is not None]
    assert move.run(yes)["status"] == "done"
    assert not work.exists() and move.remote_branch(FILED) is None

    # The same command: the first move closed as not planned, the newest version set up.
    started = move.run(abandon)
    assert started["status"] == "started", started
    assert started["message"].startswith("The second version moves the harness")
    assert started["setup"]["message"] in started["message"]
    assert started["setup"]["agent"] == "sph-update-harness"
    assert (started["from"]["version"], started["to"]["version"]) == (FIRST, THIRD)
    assert started["to"]["tag"] == f"release-v{THIRD}"
    assert (move.issue(FILED).state, move.issue(FILED).state_reason) == ("CLOSED", "NOT_PLANNED")
    issue = move.issue(started["issue"])
    assert issue.title == f"Move the harness to {THIRD}"
    assert {"kind:feature", "target:factory"} <= set(issue.labels)
    assert _version_line(f"release-v{THIRD}") in issue.body.splitlines()
    assert move.worktree(issue.number).is_dir()
    starts = [call for call in fake_claude.calls() if call[0] == "--bg"]
    name = SAMPLE_NAMES.session_name(issue.number, "sph-update", f"harness {THIRD}")
    assert starts[-1][starts[-1].index("-n") + 1] == name


@WHOLE
def test_start_answers_for_the_version_asked(move: Move) -> None:
    """The main checkout's copy is cut at the version in place: git sees none of the older ones behind it."""
    sample, inside = move.chain.sample, move.main / "SPHarness"
    first = move.harness.published(FIRST)

    def cut() -> None:
        sample.git("submodule", "deinit", "-q", "-f", "SPHarness")
        shutil.rmtree(move.main / ".git" / "modules" / "SPHarness")
        sample.git("submodule", "--quiet", "update", "--init", "--depth", "1", "SPHarness")
        behind = sample.git("rev-parse", "-q", "--verify", f"{first}^", cwd=inside, check=False)
        assert behind.returncode != 0, "the copy is not cut at the version in place"

    cut()
    rollback = move.start("--tag", f"release-v{OLDEST}")
    assert rollback["status"] == "rollback"
    assert OLDEST in rollback["message"] and FIRST in rollback["message"]
    assert (rollback["from"]["version"], rollback["to"]["commit"]) == (FIRST, move.harness.published(OLDEST))
    current = move.start("--tag", f"release-v{FIRST}")
    assert current["status"] == "current" and FIRST in current["message"]
    unknown = move.start("--tag", f"v{FIRST}", code=1)
    assert unknown["status"] == "unknown" and f"v{FIRST}" in unknown["message"]
    assert move.filed() == [FILED]

    # Issues that quote a move's line are no open move: one has not the lane of a move, the other quotes it in a fence.
    line = _version_line(f"release-v{SECOND}")
    with move.chain.program.changed() as github:
        del github.issues[FILED]
        github.add(90, labels=["kind:bug", "target:factory"], body=f"The move failed:\n\n{line}\n")
        github.add(91, labels=["kind:feature", "target:factory"], body=f"Its body:\n\n```\n{line}\n```\n")
    started = move.start("--tag", f"release-v{OLDEST}", "--rollback")
    assert started["status"] == "started", started
    assert move.issue(started["issue"]).title == f"Roll the harness back to {OLDEST}"
    assert move.worktree(started["issue"]).is_dir()

    # A move forward goes to the version asked, not to the newest; the copy is cut again, since the rollback brought it the
    # rest of the history. A setup that fails after it filed the issue names it,
    # with the command that sets it up again.
    move.publish(THIRD)
    with move.chain.program.changed() as github:
        del github.issues[started["issue"]]
    (move.main / "scripts" / "project" / "worktree.sh").write_text("exit 1\n", encoding="utf-8")
    cut()
    failed = move.start("--tag", f"release-v{SECOND}", code=2)
    assert failed["status"] == "error"
    [filed] = [number for number in move.filed() if number not in (90, 91)]
    assert move.issue(filed).title == f"Move the harness to {SECOND}"
    assert failed["setup"]["filed_issue"] == filed
    assert f"setup_task.py {filed} --short-name 'harness {SECOND}' --next-cmd update-harness" in failed["message"]


@WHOLE
def test_start_has_nothing_to_do_when_the_newest_version_is_in_place(move: Move) -> None:
    move.record(move.harness.published(SECOND))
    newest = move.start()
    assert newest["status"] == "current" and SECOND in newest["message"], newest
    assert move.filed() == [FILED]


# --------------------------------------------------------------------------- #
# steps, move, sync, handoff
# --------------------------------------------------------------------------- #


@WHOLE
def test_a_move_goes_from_its_steps_to_its_summary(move: Move, tmp_path: Path) -> None:
    """Led by the version moved to, on its published files alone: an agent may write in the main checkout's harness, and
    neither the steps nor the rights that are kept come from there. Nothing is left in the temporary space."""
    work, target = move.worktree(FILED), move.harness.published(SECOND)
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    move.chain.env["TMPDIR"] = str(temporary)
    rights = move.settings_original(add=("Bash(rm /update_harness.py:*)",))
    for path, text in ((STEPS, "An edited step.\n"), ("install/claude-settings.json", rights)):
        (move.main / "SPHarness" / path).write_text(text, encoding="utf-8")

    steps = move.call(work, "steps")
    assert OF_THE_SECOND in steps and "An edited step." not in steps
    assert f"python {move.script} move" in steps
    probed = move.verb(work, "probe", "--an-option", "of its own", code=7, stdin="a line\n")
    assert probed["argv"] == ["probe", "--an-option", "of its own"]
    assert (probed["stdin"], Path(probed["cwd"]).resolve()) == ("a line\n", work.resolve())
    # Extracted outside the project.
    assert not Path(probed["script"]).is_relative_to(move.main.parent)

    # The move stages the version and gives its new notes; again, it changes nothing.
    moved = move.verb(work, "move")
    assert (moved["moved"], moved["led_by"]) == (True, "the second version")
    assert (moved["from"]["version"], moved["to"]["version"], moved["to"]["commit"]) == (FIRST, SECOND, target)
    assert moved["notes"] == [{"title": NOTE, "text": NOTE_TEXT}]
    assert _local_rights(work) == []
    assert move.git("rev-parse", "HEAD", cwd=work / "SPHarness").strip() == target
    assert move.git("ls-files", "-s", "SPHarness", cwd=work).split()[1] == target
    status = move.git("status", "--porcelain", cwd=work)
    again = move.inside(work, "move")
    assert again["moved"] is False
    assert (again["from"], again["notes"]) == (moved["from"], moved["notes"])
    assert move.git("status", "--porcelain", cwd=work) == status
    body = move.issue(FILED).body
    move.rewrite(FILED, "No line.")
    assert move.inside(work, "move", code=1, script=move.script)["error"] == "no version to move to"
    move.rewrite(FILED, body)

    synced = move.verb(work, "sync")
    assert [step["name"] for step in synced["steps"]] == [
        "harness_env.py --setup",
        "sync_project.py",
        "check_project.py",
    ]
    assert synced["ok"] is True
    assert _missing(synced["steps"][-1]["output"]) == {}
    assert synced["rights"]["added"] == [ADDED]
    assert sorted(synced["rights"]["removed"]) == sorted([REMOVED, OWN_RIGHTS[0]])
    # That version took a right of this script out: the ones kept are those of the harness that runs.
    assert synced["kept_rights"] == []
    assert ".claude/settings.json" in synced["files"]
    assert not [path for path in synced["files"] if path == "SPHarness" or path.startswith("SPHarness/")]
    assert [note["title"] for note in synced["notes"]] == [NOTE]
    for part in (FIRST, SECOND, NOTE, ADDED, REMOVED):
        assert part in synced["summary"], part
    settings = (work / ".claude" / "settings.json").read_text(encoding="utf-8")
    assert ADDED in settings and REMOVED not in settings
    # The hooks that it wrote go through the launcher of the version moved to, and run.
    [guard] = json.loads(settings)["hooks"]["PreToolUse"][0]["hooks"]
    assert '/SPHarness/sph" ' in guard["command"]
    env = {**move.chain.env, "CLAUDE_PROJECT_DIR": str(work)}
    ran = subprocess.run(
        ["sh", "-c", guard["command"]], env=env, input="{}", capture_output=True, text=True, check=False
    )
    assert (ran.returncode, ran.stderr) == (0, "")
    # The caches of Python that it wrote in SPHarness/ are no change of the published files: a new sync runs.
    assert list((work / "SPHarness").rglob("__pycache__"))
    assert move.git("status", "--porcelain", cwd=work / "SPHarness") == ""

    # Not the published files: refused, nothing run.
    original = work / "SPHarness" / "install" / "claude-settings.json"
    original.write_text(original.read_text(encoding="utf-8").replace(ADDED, "Bash(rm:*)"), encoding="utf-8")
    refused = move.verb(work, "sync", code=1)
    assert (refused["steps"], refused["ok"]) == ([], False) and "install/claude-settings.json" in refused["refused"]
    assert list(temporary.iterdir()) == []
    move.git("checkout", "--", "install/claude-settings.json", cwd=work / "SPHarness")
    move.harness.commit_inside(work)
    refused = move.inside(work, "sync", code=1)
    assert refused["steps"] == [] and "refused" in refused
    assert (work / ".claude" / "settings.json").read_text(encoding="utf-8") == settings

    # A page or a setting that the version moved to asks for: its notes say so, and the steps show the notes.
    for tree in (move.main, work):
        (tree / "docs" / "project" / "rules.md").unlink()
        path = tree / ".sph" / "settings.json"
        project = json.loads(path.read_text(encoding="utf-8"))
        del project["paths"]
        path.write_text(json.dumps(project), encoding="utf-8")
    assert OF_THE_SECOND in move.call(work, "steps")


@WHOLE
def test_a_move_in_a_hostile_project(move: Move, tmp_path: Path, hostile_project: Path) -> None:
    """Whatever Python runs the main checkout's script, each one that the move starts is on the main checkout's harness
    environment, isolated: the version moved to, which leads, then its steps."""
    move.inside(move.worktree(FILED), "move")
    log = tmp_path / "started"
    write_harness_python(move.main, first=f'echo "$*" >>"{log}"\n{NO_PIP}')
    move.chain.env["PYTHONPATH"] = str(hostile_project)
    move.chain.env["PATH"] = os.pathsep.join([str(hostile_project / "bin"), move.chain.env["PATH"]])
    synced = move.verb(move.worktree(FILED), "sync")
    assert synced["ok"] is True, synced
    started = [line.split() for line in log.read_text(encoding="utf-8").splitlines()]
    assert all(words[:2] == ["-E", "-s"] for words in started), started
    scripts = [Path(words[2]).name for words in started if words[2].endswith(".py")]
    names = ["update_harness.py", "harness_env.py", "sync_project.py", "check_project.py"]
    assert [name for name in scripts if name in names] == names


@WHOLE
def test_a_failed_check_stops_the_sync_and_is_handed_off(move: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    check = 'print("missing: a page of the new version — write it")\nprint("1 missing")\nraise SystemExit(1)\n'
    move.publish(THIRD, {"scripts/check_project.py": check})
    move.goes_to(THIRD)
    work = move.worktree(FILED)
    move.inside(work, "move")

    failed = move.inside(work, "sync", code=1)
    assert failed["ok"] is False
    assert failed["steps"][-1]["name"] == "check_project.py"
    assert "missing: a page of the new version" in failed["steps"][-1]["output"]

    # A long output, on the standard input: its start is cut, its end, where the cause is, kept.
    output = "a line of a long report\n" * 4000 + failed["steps"][-1]["output"]
    monkeypatch.setattr(sys, "stdin", io.StringIO(output))
    handed = move.inside(work, "handoff", "--failure-file", "-")
    body = move.issue(handed["issue"]).body
    assert "missing: a page of the new version" in body
    assert "characters are cut" in body and len(body) < 65536
    assert "Harness version:" not in body


def test_the_hand_off_takes_a_file_that_is_not_all_utf8(tmp_path: Path) -> None:
    """The gate's file holds what the tools printed, byte for byte."""
    import update_harness  # type: ignore[import-not-found]

    (tmp_path / "commit.log").write_bytes(b"caf\xe9.py: red\n")
    assert update_harness._failure(str(tmp_path / "commit.log")) == "caf\ufffd.py: red\n"


@WHOLE
def test_the_hand_off_files_the_notes_once_and_abandons_the_move(move: Move) -> None:
    work = move.worktree(FILED)
    move.inside(work, "move")
    # Anyone may give a branch of their fork the name of the move's.
    stranger = {"isCrossRepository": True, "headRepositoryOwner": {"login": "stranger"}}
    with move.chain.program.changed() as github:
        github.add_pr(SAMPLE_NAMES.branch(FILED), 9, **stranger)

    move.refuse("issue create")
    assert move.inside(work, "handoff", "--notes", code=2)["error"]
    assert move.filed() == [FILED] and move.issue(FILED).state == "OPEN"

    # Filed but not linked, then not closed: each new run takes the issue filed, links it, and closes the move.
    move.refuse("post-parent")
    assert move.inside(work, "handoff", "--notes", code=2)["error"] == "the issue is filed, not linked"
    move.refuse("issue close")
    move.inside(work, "handoff", "--notes", code=2)
    move.refuse()
    handed = move.verb(work, "handoff", "--notes")
    [new] = [number for number in move.filed() if number != FILED]
    assert handed["issue"] == new
    # Taken from an earlier run, it still has its link, to tap on the phone.
    assert handed["url"].endswith(f"/issues/{new}")
    filed = move.issue(new)
    assert filed.title == f"Move the harness to {SECOND} and adapt"
    assert {"kind:feature", "target:factory"} <= set(filed.labels)
    assert move.issue(new).parent == FILED
    assert NOTE in filed.body and "scripts/project/release.sh" in filed.body and SECOND in filed.body
    assert not [line for line in filed.body.splitlines() if line.startswith("Harness version:")]
    assert move.github.pr(9)["state"] == "OPEN"
    closed = move.issue(FILED)
    assert (closed.state, closed.state_reason) == ("CLOSED", "NOT_PLANNED")
    assert f"#{new}" in closed.comments[-1]["body"]

    # The script of the version in place, wherever the command is run: the worktree holds the version moved to.
    script = str(move.script.with_name("abandon_task.py"))
    assert shlex.split(handed["finish"])[1:] == [script, "--work-dir", str(work), "--agreed", "--keep-issue"]
    done = move.run(handed["finish"])
    assert done["status"] == "done", done
    assert not work.exists()
    assert move.remote_branch(FILED) is None


# A finish of before ``abandon_task.py``: it abandons, with the options that it had then.
OLDER_FINISH = """
import argparse, json, subprocess
parser = argparse.ArgumentParser()
parser.add_argument("--work-dir", required=True)
parser.add_argument("--discard-local-work", action="store_true", required=True)
parser.add_argument("--cleanup-closed-pr", action="store_true")
args = parser.parse_args()
subprocess.run(["git", "worktree", "remove", "--force", args.work_dir], check=True)
print(json.dumps({"status": "done", "message": "by the older finish", "closed": args.cleanup_closed_pr}))
"""


@WHOLE
def test_a_version_in_place_with_no_abandon_removes_the_worktree_by_its_finish(move: Move) -> None:
    """The script leads the move from a newer version than the one in place."""
    scripts, work = move.script.parent, move.worktree(FILED)
    (scripts / "abandon_task.py").unlink()
    (scripts / "finish_task.py").write_text(OLDER_FINISH, encoding="utf-8")
    # The settings of a version that has no such script give it no right: `sync` would come too late for a user who
    # abandons the move at the card of the notes.
    settings = work / ".claude" / "settings.json"
    data = json.loads(settings.read_text(encoding="utf-8"))
    data["permissions"]["allow"] = [rule for rule in data["permissions"]["allow"] if "abandon_task" not in rule]
    settings.write_text(json.dumps(data), encoding="utf-8")
    move.inside(work, "move")
    assert _local_rights(work) == [rule for rule in OWN_RIGHTS if "abandon_task" in rule]

    older = [str(scripts / "finish_task.py"), "--work-dir", str(work), "--discard-local-work"]
    head = move.remote_branch(FILED)
    assert head is not None
    move.closed_by_hand(work.name, head)
    finish = move.inside(work, "handoff", "--notes")["finish"]
    assert shlex.split(finish) == ["python", *older, "--cleanup-closed-pr"]
    with move.here(move.main) as update_harness:
        assert update_harness._removal(move.main, work, False) == older
        update_harness._replace(move.main, FILED, SAMPLE_NAMES)
    assert not work.exists()


def test_the_moves_own_pull_requests_are_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """That of the repository, and that of the user's own fork, from which they may work."""
    import utils  # type: ignore[import-not-found]

    github = FakeGitHub()

    def pr(number: int, fork: str | None) -> dict[str, Any]:
        owner = {"login": fork or "acme"}
        return github.add_pr("a-branch", number, isCrossRepository=fork is not None, headRepositoryOwner=owner)

    def run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 0, "git@github.com:me/sample.git\n", "")
        return github(cmd, **kwargs)

    monkeypatch.setattr(utils, "run", run)
    prs = [pr(1, None), pr(2, "Me"), pr(3, "stranger")]
    assert utils.close_prs("a-branch", "Abandoned.") is True
    assert [each["state"] for each in prs] == ["CLOSED", "CLOSED", "OPEN"]
    assert [cmd[3] for cmd in github.asked("pr", "close")] == ["2", "1"]
    [listed] = github.asked("pr", "list")
    assert listed[listed.index("--state") + 1] == "all"
    github.prs["a-branch"] = [prs[2]]
    assert utils.close_prs("a-branch", "Abandoned.") is False


@WHOLE
def test_a_shallow_copy_finds_a_commit_and_compares_the_versions(move: Move, tmp_path: Path) -> None:
    """A submodule made with ``--depth 1`` holds the last commit of one branch: neither another branch nor an older
    commit of its own, and git sees no parent past the cut."""
    import update_harness  # type: ignore[import-not-found]

    first, second = move.harness.published(FIRST), move.harness.published(SECOND)
    elsewhere = move.harness.version({"elsewhere.py": "1\n"}, branch="other")
    below, both, alone = (tmp_path / name for name in ("below", "both", "alone"))
    for copy in (below, both, alone):
        address = move.harness.origin.as_uri()
        move.harness.git("clone", "-q", "--depth", "1", "--branch", HARNESS_RELEASE, address, str(copy))
    third = move.publish(THIRD)

    # Cut below the version in place, which came later with the history that follows the cut.
    for commit in (elsewhere, third, first):
        update_harness._ensure(below, commit)
        assert move.harness.git("cat-file", "-t", commit, cwd=below) == "commit"
    with pytest.raises(update_harness.GitError):
        update_harness._ensure(below, "0" * 40)
    # Both versions cut: the newer one leads a move forward.
    move.harness.git("fetch", "-q", "--depth", "1", "origin", third, cwd=both)
    told = {"below": update_harness._older(below, first, third), "both": update_harness._older(both, second, third)}
    assert told == {"below": True, "both": True}
    assert update_harness._older(both, third, second) is False

    # The rest of the history cannot be had: no answer, rather than a wrong one.
    update_harness._ensure(alone, first)
    move.harness.gone()
    with pytest.raises(update_harness.GitError):
        update_harness._older(alone, first, second)


@WHOLE
def test_a_rollback_below_this_command_is_led_by_the_version_in_place(move: Move) -> None:
    """The version rolled back to has a broken mover, no right for it, nor the move's agent: the verbs still run, the
    summary says the rights go, and the move's session can still be started again."""
    move.goes_to(OLDEST)
    work = move.worktree(FILED)
    assert f"python {move.script} sync" in move.call(work, "steps")
    assert move.verb(work, "move")["to"]["version"] == OLDEST
    # The same, once the worktree holds the broken one.
    assert (work / "SPHarness" / SCRIPT).read_text(encoding="utf-8") == BROKEN
    again = move.verb(work, "move")
    assert (again["moved"], again["to"]["version"]) == (False, OLDEST)
    assert f"python {move.script} sync" in move.call(work, "steps")
    synced = move.verb(work, "sync")
    assert synced["ok"] is True
    assert synced["rights"]["removed"] == OWN_RIGHTS
    assert "Rolls the harness back" in synced["summary"]
    # The session runs this script again with no question: its rights, kept where git ignores them.
    assert synced["kept_rights"] == OWN_RIGHTS
    kept_in = work / ".claude" / "settings.local.json"
    assert json.loads(kept_in.read_text(encoding="utf-8"))["permissions"]["allow"] == OWN_RIGHTS
    assert kept_in.stat().st_mode & 0o777 == 0o600  # it may hold a token
    assert ".claude/settings.local.json" not in synced["files"]

    # Picked up again: the hand-off of the main checkout renders the move's agent, which the worktree's version lacks.
    agent = work / ".claude" / "agents" / "sph-update-harness.md"
    assert not agent.exists()
    given = ("--next-cmd", "update-harness", "--work-dir", str(work), "--issue", str(FILED), "--title", "Roll it back")
    move.chain.json(move.main, "next_step.py", *given)
    assert agent.is_file()


@WHOLE
@pytest.mark.parametrize("exact", [False, True], ids=["newer", "exact"])
def test_a_version_that_needs_a_newer_python_gets_it(
    move: Move, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exact: bool
) -> None:
    """The environment is built again for it, with its requirements, by the version in place, which runs on the one that is
    too old; then that version leads. The harness's own Python is there: no test downloads one."""
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    move.chain.env.pop("GITHUB_ACTIONS", None)
    major, minor, patch = sys.version_info[:3]
    wanted = f"{major}.{minor}.{patch}" if exact else f"{major}.{minor}"
    older = f"{major}.{minor}.{patch - 1}" if exact else "3.9.6"
    move.publish(THIRD, {**_leading(move), "scripts/.python-version": f"{wanted}\n"})
    move.goes_to(THIRD)
    # An environment that says an older version, and runs on this one all the same.
    says = f"""case "$*" in *version_info*) echo {older}; echo /; exit 0 ;; esac"""
    old = write_harness_python(move.main, first=f"{says}\n{NO_PIP}")
    (old.parent / "the-former-one").touch()
    log = tmp_path / "built"
    make = f"""echo "$*" >>"{log}"
case "$*" in *" -m venv "*) for venv; do :; done; mkdir -p "$venv/bin"; cp "$0" "$venv/bin/python"; exit 0 ;; esac"""
    write_own_python(move.main, first=f"{make}\n{NO_PIP}")
    work = move.worktree(FILED)

    move.chain.env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = move.chain.program.run([str(old), str(move.script), "move"], cwd=work, env=move.chain.env)
    assert result.returncode == 0, result.stderr
    moved = json.loads(result.stdout)
    assert (moved["led_by"], moved["to"]["version"]) == ("the second version", THIRD)
    assert "building the harness's environment again" in result.stderr
    assert not (old.parent / "the-former-one").exists()
    built = log.read_text(encoding="utf-8").splitlines()
    [requirements] = [line.split()[-1] for line in built if " pip install " in line]
    assert requirements.endswith("/scripts/requirements.txt")
    assert not Path(requirements).is_relative_to(move.main), "those of the version moved to"


@WHOLE
def test_a_hand_over_that_fails_changes_nothing(move: Move, monkeypatch: pytest.MonkeyPatch) -> None:
    """The version in place never leads in its stead."""
    work = move.worktree(FILED)
    recorded = move.git("ls-files", "-s", "SPHarness", cwd=work)

    def refuses(where: Path, verb: str) -> str:
        """``verb``, run by the main checkout's script, fails in its own form; why."""
        failed = move.inside(where, verb, code=2, script=move.script)
        assert set(failed) == ({"status", "message"} if verb == "start" else {"error", "detail"}), failed
        assert failed.get("status", "error") == "error"
        return failed["message" if verb == "start" else "detail"]

    # It needs a newer Python, which cannot be had: no test downloads one.
    move.publish(THIRD, {"scripts/.python-version": "99.0\n"})
    move.goes_to(THIRD)
    python = Path(move.main / ".sph" / "venv" / "bin" / "python")
    before = python.read_bytes()
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    for where, verb in ((move.main, "start"), (work, "move")):
        why = refuses(where, verb)
        assert "the download of uv failed" in why and "again" in why
        assert python.read_bytes() == before
    # GitHub, then the harness's origin, do not answer.
    move.refuse("issue view")
    refuses(work, "move")
    refuses(work, "steps")
    move.refuse()
    move.harness.gone()
    refuses(work, "move")

    assert move.filed() == [FILED]
    assert move.git("ls-files", "-s", "SPHarness", cwd=work) == recorded
    assert move.git("status", "--porcelain", cwd=work) == ""


def _before_the_steps(script: str) -> str:
    """The script as a version that predates the hand-over has it: no verb ``steps``, and no call passed on."""
    old = script.replace('verbs.add_parser("steps", ', 'dict(name="steps", ')
    old = old.replace(MAIN_GUARD, f"def _leader(argv: list[str]) -> None:\n    return None\n\n\n{MAIN_GUARD}")
    assert old.count("def _leader(") == 2 and "dict(name=" in old
    return old


@WHOLE
def test_a_move_of_a_version_without_steps_is_picked_up(move: Move) -> None:
    """The worktree holds the new version by then: its own script prints the steps, and serves the rest."""
    move.script.write_text(_before_the_steps(move.original(SCRIPT)), encoding="utf-8")
    work = move.worktree(FILED)
    move.verb(work, "move")

    assert "invalid choice: 'steps'" in move.call(work, "steps", code=2)
    own = "SPHarness/scripts/update_harness.py"
    steps = move.call(work, "steps", script=own)
    calls = re.findall(r"python (\S*update_harness\.py) (\w+)", steps)
    assert {path for path, _ in calls} == {own}
    assert {"move", "sync", "handoff"} <= {verb for _, verb in calls}
    again = move.verb(work, "move", script=own)
    assert (again["moved"], again["led_by"]) == (False, "the second version")


# --------------------------------------------------------------------------- #
# What each later version keeps
# --------------------------------------------------------------------------- #

OLDER = (
    "a version of the harness that a project still holds calls this in every later one (the docstring of "
    "update_harness.py, 'What each later version keeps'): without it, that project cannot move any more"
)


def test_what_an_older_version_calls_is_there() -> None:
    import harness_env  # type: ignore[import-not-found]
    import update_harness  # type: ignore[import-not-found]

    from SPHarness.tests._paths import HARNESS_SCRIPTS
    from SPHarness.tests.agents._rendered import agents_dir, collapsed, move_steps

    # The places, the verbs, the options and the statuses.
    assert (HARNESS_SCRIPTS / "update_harness.py").is_file(), OLDER
    assert harness_env.minimum(HARNESS_SCRIPTS / ".python-version"), OLDER
    for requirements in ("requirements.txt", "requirements-lint.txt"):
        assert (HARNESS_SCRIPTS / requirements).is_file(), OLDER
    parser = update_harness._parser()
    given = ["start", "--tag", "release-v2026.01.05.0", "--rollback", "--replace-open", "7"]
    assert vars(parser.parse_args(given)) == {
        "verb": "start",
        "tag": "release-v2026.01.05.0",
        "rollback": True,
        "replace_open": 7,
    }, OLDER
    assert parser.parse_args(["steps"]).verb == "steps", OLDER
    source = inspect.getsource(update_harness)
    for status in ("started", "current", "unknown", "rollback", "not-submodule", "open-move", "error", "wrong-place"):
        assert f'"{status}"' in source, f"{status}: {OLDER}"
    assert update_harness.tag_of("Text.\n\nHarness version: release-v2026.01.05.0\n") == "release-v2026.01.05.0", OLDER

    # What the steps take from the prompt that runs them, which is the older version's.
    steps = move_steps()
    prompt = (agents_dir() / "sph-update-harness.md").read_text(encoding="utf-8")
    rule = prompt.partition("\n**Waiting for the user.**")[2].partition("**The steps.**")[0]
    assert "\n4. " in rule, OLDER
    assert "\ntools: Bash, Read, Agent, AskUserQuestion\n" in prompt, OLDER
    assert set(re.findall(r"\bpoint (\d)", steps)) == {"4"}, OLDER
    assert set(re.findall(r"`(sph-[\w-]+)`", steps)) == {"sph-finish-task"}, OLDER
    where = collapsed(steps[steps.index("**Where you are.**") : steps.index("## 1. Move")])
    # `pr_lookup`, a later field: a version that lacks it says nothing with it.
    assert set(re.findall(r"When `(\w+)` is", where)) == {"issue", "pr_number", "pr_lookup"}, OLDER

    # The three installed scripts, with the options that the older ones have.
    setup = {"--new", "--title", "--body-file", "--labels", "--short-name", "--next-cmd"}
    # Of ``abandon_task.py``, and of the ``finish_task.py`` of a version that has none.
    remove = {"--work-dir", "--agreed", "--keep-issue", "--discard-local-work", "--cleanup-closed-pr"}
    pick = {"--next-cmd", "--work-dir", "--issue", "--title", "--launch"}
    own = {"--tag", "--rollback", "--replace-open"}
    for functions, options in (
        ((update_harness._setup, update_harness._setup_again), setup),
        ((update_harness._removal, update_harness._replace, update_harness.handoff), remove),
        ((update_harness._answers,), pick | own),
    ):
        used = {flag for function in functions for flag in re.findall(r'"(--[a-z-]+)"', inspect.getsource(function))}
        used -= {"--reason", "--comment"}  # gh's
        assert used == options, f"an option that an installed script may not have: {used ^ options}"
