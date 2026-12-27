"""update_harness.py: the move of a project to a published version of the harness.

On the sample, its harness a submodule whose local origin publishes versions (``release-v*`` tags on ``release``, each
with its ``VERSION``), installed as ``SPHarness/docs/install.md`` says (``test_chain.py``). GitHub is a fake ``gh`` of
many issues, first on ``PATH``; ``claude`` is the conftest's fake. The scripts run as the agents run them: ``start``
on the main checkout, the other verbs in the task's worktree, from the main checkout's harness, which passes each call
on to the version that the move goes to when that one is the newer: most moves of this module run that way.
"""

from __future__ import annotations

import inspect
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import HARNESS_RELEASE, SAMPLE_NAMES, HarnessOrigin
from SPHarness.tests.conftest import FakeClaude, write_harness_python
from SPHarness.tests.test_chain import LABELS, Chain, _missing, installed_chain

FIRST, SECOND, THIRD, FOURTH = "2026.01.05.0", "2026.02.10.0", "2026.03.15.1", "2026.04.20.0"
NOTE = "The project names its release step"
NOTE_TEXT = "Every project writes `scripts/project/release.sh`.\n\n```bash\n## not a heading\n```"
NOTES_PAGE = "# Upgrade notes\n\nWhat a version asks of the projects.\n"
ADDED = "Bash(python SPHarness/scripts/newer.py:*)"
REMOVED = "Bash(python **/SPHarness/scripts/sweep_sessions.py:*)"
OWN_RIGHTS = [
    "Bash(python SPHarness/scripts/update_harness.py:*)",
    "Bash(python **/SPHarness/scripts/update_harness.py:*)",
]

# A GitHub of many issues and PRs, kept in a JSON file. A command listed in `fail` is refused; one it does not know
# fails, and is named in the log that the chain's runs check.
_FAKE_GH = f"""#!{sys.executable}
import json, os, pathlib, sys

path = pathlib.Path(os.environ["SPH_FAKE_GH_STATE"])
state = json.loads(path.read_text(encoding="utf-8"))
args = sys.argv[1:]
issues, prs, parents = state["issues"], state["prs"], state["parents"]
if any(" ".join(args).startswith(refused) for refused in state["fail"]):
    print("gh: refused (HTTP 502)", file=sys.stderr)
    sys.exit(1)

def value(flag):
    return args[args.index(flag) + 1]

def answer(data):
    print(json.dumps(data))

def node(issue):
    return {{**issue, "labels": [{{"name": name}} for name in issue["labels"]]}}

def fields(issue, wanted):
    return {{key: node(issue)[key] for key in wanted.split(",")}}

def ref(number):
    issue = issues[str(number)]
    return {{"number": number, "title": issue["title"], "state": issue["state"], "stateReason": issue["stateReason"],
            "closedAt": None, "labels": {{"nodes": [{{"name": name}} for name in issue["labels"]]}},
            "repository": {{"nameWithOwner": "acme/sample"}}}}

def graph(issue):
    parent = parents.get(str(issue["number"]))
    return {{**issue, "createdAt": "2026-01-01T00:00:00Z", "repository": {{"nameWithOwner": "acme/sample"}},
            "labels": {{"nodes": [{{"name": name}} for name in issue["labels"]]}},
            "parent": None if parent is None else ref(parent), "blockedBy": {{"nodes": []}}}}

command = " ".join(args[:2])
if command == "issue view":
    answer(fields(issues[args[2]], value("--json")))
elif command == "issue list":
    answer([fields(issue, value("--json")) for issue in issues.values() if issue["state"] == "OPEN"])
elif command == "issue create":
    number = state["next"]
    state["next"] += 1
    labels = value("--label").split(",") if "--label" in args else []
    url = f"https://github.com/acme/sample/issues/{{number}}"
    issues[str(number)] = {{"number": number, "title": value("--title"), "body": value("--body"), "state": "OPEN",
                           "stateReason": None, "labels": labels, "comments": [], "url": url}}
    print(url)
elif command == "issue close":
    issue = issues[args[2]]
    issue["state"] = "CLOSED"
    issue["stateReason"] = "NOT_PLANNED" if "--reason" in args and value("--reason") == "not planned" else "COMPLETED"
    if "--comment" in args:
        issue["comments"].append(value("--comment"))
elif command == "label list":
    answer(state["labels"])
elif command == "label create":
    state["labels"].append({{"name": args[2]}})
elif command == "api graphql":
    if any("issues(" in arg for arg in args):
        nodes = [graph(issue) for issue in issues.values() if issue["state"] == "OPEN"]
        answer({{"data": {{"repository": {{"issues": {{"pageInfo": {{"hasNextPage": False, "endCursor": None}},
                                                      "nodes": nodes}}}}}}}})
    else:
        number = next(arg for arg in args if arg.startswith("number=")).removeprefix("number=")
        answer({{"data": {{"repository": {{"issue": graph(issues[number])}}}}}})
elif args[:3] == ["api", "-X", "POST"] and args[3].endswith("/sub_issues"):
    child = int(next(arg for arg in args if arg.startswith("sub_issue_id=")).removeprefix("sub_issue_id=")) - 1000
    parents[str(child)] = int(args[3].split("/")[-2])
    answer({{}})
elif args[0] == "api" and "--jq" in args and value("--jq") == ".id":
    print(1000 + int(args[1].split("/")[-1]))
elif args[0] == "api" and args[1].endswith("/sub_issues"):
    parent = int(args[1].split("/")[-2])
    answer([{{"number": issue["number"], "title": issue["title"], "state": issue["state"].lower(),
              "html_url": f"https://github.com/acme/sample/issues/{{issue['number']}}"}}
            for issue in issues.values() if parents.get(str(issue["number"])) == parent])
elif command == "pr list":
    head, wanted = value("--head"), value("--state").upper() if "--state" in args else "OPEN"
    answer([pr for pr in prs if pr["headRefName"] == head and wanted in ("ALL", pr["state"])])
elif command == "pr view":
    pr = next(pr for pr in prs if pr["number"] == int(args[2]))
    print(pr[value("--jq").removeprefix(".")]) if "--jq" in args else answer(pr)
elif command == "pr close":
    next(pr for pr in prs if pr["number"] == int(args[2]))["state"] = "CLOSED"
else:
    with open(str(path) + ".unknown", "a", encoding="utf-8") as log:
        log.write(json.dumps(args) + "\\n")
    sys.exit(9)
path.write_text(json.dumps(state), encoding="utf-8")
"""

# The harness's interpreter of the sample: this one, but pip, which installs nothing.
_PYTHON = f"""#!/bin/sh
if [ "$1" = "-m" ] && [ "$2" = "pip" ]; then echo "pip: nothing to install"; exit 0; fi
exec "{sys.executable}" "$@"
"""


class Move:
    """The sample, installed with its harness a submodule, and a GitHub of many issues."""

    def __init__(self, chain: Chain) -> None:
        self.chain = chain
        assert chain.harness is not None
        self.harness: HarnessOrigin = chain.harness
        self.main = chain.sample.main
        self.script = self.main / "SPHarness" / "scripts" / "update_harness.py"

    # -- GitHub ---------------------------------------------------------------

    @property
    def github(self) -> dict[str, Any]:
        return json.loads(self.chain.state_file.read_text(encoding="utf-8"))

    def change(self, **values: Any) -> None:
        state = self.github
        state.update(values)
        self.chain.state_file.write_text(json.dumps(state), encoding="utf-8")

    def issue(self, number: int) -> dict[str, Any]:
        return self.github["issues"][str(number)]

    def filed(self) -> list[int]:
        return sorted(int(number) for number in self.github["issues"])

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
        result = subprocess.run(
            [sys.executable, script or str(self.script), *args],
            cwd=work,
            env=self.chain.env,
            input=stdin,
            capture_output=True,
            text=True,
        )
        unknown = Path(f"{self.chain.state_file}.unknown")
        assert not unknown.exists(), unknown.read_text(encoding="utf-8")
        assert result.returncode == code, f"{args}:\n{result.stdout}\n{result.stderr}"
        assert "Traceback" not in result.stderr, result.stderr
        return result.stdout or result.stderr

    def verb(self, work: Path, *args: str, code: int = 0, stdin: str = "", script: str | None = None) -> dict[str, Any]:
        """:meth:`call`, for a verb that prints JSON."""
        return json.loads(self.call(work, *args, code=code, stdin=stdin, script=script))

    def run(self, command: str, code: int = 0) -> dict[str, Any]:
        """A command that a JSON gives, as the session runs it, on the main checkout."""
        argv = shlex.split(command)
        assert argv[0] == "python" and "SPHarness/scripts/" in argv[1]
        result = subprocess.run(
            [sys.executable, *argv[1:]], cwd=self.main, env=self.chain.env, capture_output=True, text=True
        )
        assert result.returncode == code, f"{command}:\n{result.stdout}\n{result.stderr}"
        return json.loads(result.stdout)

    def worktree(self, issue: int) -> Path:
        return self.chain.sample.worktrees / SAMPLE_NAMES.branch(issue)

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return self.chain.sample.git(*args, cwd=cwd).stdout


def _installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude, *, submodule: bool) -> Chain:
    """The sample installed, with this GitHub of many issues and a harness's interpreter that installs nothing."""
    chain = installed_chain(tmp_path, monkeypatch, fake_claude, submodule=submodule)
    (tmp_path / "bin" / "gh").write_text(_FAKE_GH, encoding="utf-8")
    labels = [{"name": name} for name in LABELS]
    state = {"issues": {}, "prs": [], "parents": {}, "labels": labels, "fail": [], "next": 20}
    chain.state_file.write_text(json.dumps(state), encoding="utf-8")
    write_harness_python(chain.sample.main, _PYTHON)
    return chain


@pytest.fixture
def move(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude) -> Move:
    return Move(_installed(tmp_path, monkeypatch, fake_claude, submodule=True))


def _version_line(tag: str) -> str:
    return f"Harness version: {tag}"


# --------------------------------------------------------------------------- #
# start
# --------------------------------------------------------------------------- #


def test_start_sets_a_move_up_and_finds_it_open_until_it_is_abandoned(move: Move, fake_claude: FakeClaude) -> None:
    move.record(move.publish(FIRST))
    move.publish(SECOND)
    move.publish(THIRD)

    started = move.start("--tag", f"release-v{SECOND}")
    assert started["status"] == "started", started
    assert (started["from"]["version"], started["to"]["version"]) == (FIRST, SECOND)
    assert started["to"]["tag"] == f"release-v{SECOND}"
    first = started["issue"]
    issue = move.issue(first)
    assert issue["title"] == f"Move the harness to {SECOND}"
    assert {"kind:feature", "target:factory"} <= set(issue["labels"])
    assert _version_line(f"release-v{SECOND}") in issue["body"].splitlines()
    assert started["setup"]["agent"] == "sph-update-harness"
    assert started["setup"]["message"] in started["message"]
    work = move.worktree(first)
    assert work.is_dir()
    starts = [call for call in fake_claude.calls() if call[0] == "--bg"]
    assert starts[-1][starts[-1].index("-n") + 1] == SAMPLE_NAMES.session_name(first, "sph-update", f"harness {SECOND}")

    # In the task's worktree, start says where to run it, and does nothing.
    filed = move.filed()
    wrong = move.chain.json(work, "update_harness.py", "start", code=2)
    assert wrong["status"] == "wrong-place"
    assert "claude --agent sph-update-harness" in wrong["message"]
    assert move.filed() == filed

    # A second move while the first is open: the two ways forward, nothing filed.
    open_move = move.start()
    assert (open_move["status"], open_move["issue"]) == ("open-move", first)
    labels = ["Pick it up", "Abandon it and start this one"]  # wording: the labels of the two options
    assert [answer["label"] for answer in open_move["answers"]] == labels
    assert "next_step.py --next-cmd update-harness" in open_move["answers"][0]["run"]
    assert move.filed() == filed

    # Abandon it, its PR already closed by hand: the first move closed as not planned, its worktree and remote branch
    # gone; the newest version set up.
    branch = SAMPLE_NAMES.branch(first)
    head = move.git("ls-remote", "--heads", "origin", branch).split()[0]
    pr = {
        "number": 9,
        "state": "CLOSED",
        "headRefName": branch,
        "headRefOid": head,
        "baseRefName": "trunk",
        "mergeCommit": None,
        "url": "",
    }
    move.change(prs=[pr])
    replaced = move.run(open_move["answers"][1]["run"])
    assert replaced["status"] == "started", replaced
    assert replaced["to"]["tag"] == f"release-v{THIRD}"
    assert (move.issue(first)["state"], move.issue(first)["stateReason"]) == ("CLOSED", "NOT_PLANNED")
    assert not work.exists()
    assert not move.git("ls-remote", "--heads", "origin", SAMPLE_NAMES.branch(first)).strip()
    second = move.issue(replaced["issue"])
    assert second["title"] == f"Move the harness to {THIRD}"
    assert _version_line(f"release-v{THIRD}") in second["body"].splitlines()


def test_an_abandoned_move_asks_about_the_commits_that_only_its_branch_holds(move: Move) -> None:
    """The question of the finish comes back with its answers; after its yes, the same command goes on."""
    move.record(move.publish(FIRST))
    move.publish(SECOND)
    first = move.start()["issue"]
    move.publish(THIRD)
    branch = SAMPLE_NAMES.branch(first)
    head = move.git("ls-remote", "--heads", "origin", branch).split()[0]
    pr = {"number": 9, "state": "CLOSED", "headRefName": branch, "headRefOid": head, "baseRefName": "trunk"}
    move.change(prs=[{**pr, "mergeCommit": None, "url": ""}])
    theirs = move.chain.sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, branch, message="their work")
    abandon = move.start()["answers"][1]["run"]

    stopped = move.run(abandon, code=2)
    assert (stopped["status"], stopped["finish"]["status"]) == ("error", "question"), stopped
    assert "their work" in stopped["finish"]["question"]
    assert move.git("ls-remote", "--heads", "origin", branch).split()[0] == theirs
    assert move.issue(first)["state"] == "OPEN"

    [yes] = [answer["run"] for answer in stopped["finish"]["answers"] if answer["answer"] == "yes"]
    # By its whole path: the finish of the worktree may be of a version that does not know this question.
    assert Path(shlex.split(yes)[1]).resolve() == move.script.with_name("finish_task.py").resolve()
    assert move.run(yes)["status"] == "done"
    assert not move.git("ls-remote", "--heads", "origin", branch).strip()
    assert move.run(abandon)["status"] == "started"
    assert move.issue(first)["state"] == "CLOSED"


def test_start_answers_for_the_version_asked(move: Move) -> None:
    first = move.publish(FIRST)
    move.publish(SECOND)
    move.record(move.publish(THIRD))

    current = move.start()
    assert current["status"] == "current" and THIRD in current["message"]
    for tag in ("release-v2099.01.01.0", f"v{SECOND}"):
        unknown = move.start("--tag", tag, code=1)
        assert unknown["status"] == "unknown" and tag in unknown["message"]
    rollback = move.start("--tag", f"release-v{FIRST}")
    assert rollback["status"] == "rollback"
    assert FIRST in rollback["message"] and THIRD in rollback["message"]
    assert (rollback["from"]["version"], rollback["to"]["commit"]) == (THIRD, first)
    assert move.filed() == []

    # Issues that quote a move's line are no open move: one has not the lane of a move, the other quotes it in a fence.
    line = _version_line(f"release-v{SECOND}")
    quoted = {
        "90": {"labels": ["kind:bug", "target:factory"], "body": f"The move failed:\n\n{line}\n"},
        "91": {"labels": ["kind:feature", "target:factory"], "body": f"Its body:\n\n```\n{line}\n```\n"},
    }
    issues = {
        number: {
            "number": int(number),
            "title": "A report",
            "state": "OPEN",
            "stateReason": None,
            "comments": [],
            **rest,
        }
        for number, rest in quoted.items()
    }
    move.change(issues=issues)
    started = move.start("--tag", f"release-v{FIRST}", "--rollback")
    assert started["status"] == "started", started
    assert move.issue(started["issue"])["title"] == f"Roll the harness back to {FIRST}"


def test_a_shallow_copy_tells_a_rollback_from_a_move_forward(move: Move) -> None:
    """The main checkout's copy is cut at the version in place: git sees none of the older ones behind it."""
    inside = move.main / "SPHarness"
    move.publish(FIRST)
    second = move.publish(SECOND)
    move.record(second)
    move.publish(THIRD)

    def cut() -> None:
        move.git("submodule", "deinit", "-q", "-f", "SPHarness")
        shutil.rmtree(move.main / ".git" / "modules" / "SPHarness")
        move.git("submodule", "--quiet", "update", "--init", "--depth", "1", "SPHarness")
        behind = move.chain.sample.git("rev-parse", "-q", "--verify", f"{second}^", cwd=inside, check=False)
        assert behind.returncode != 0, "the copy is not cut at the version in place"

    cut()
    rollback = move.start("--tag", f"release-v{FIRST}")
    assert rollback["status"] == "rollback"
    assert move.filed() == []

    cut()
    assert move.git("rev-parse", "--is-shallow-repository", cwd=inside).strip() == "true"
    started = move.start()
    assert started["status"] == "started", started
    assert move.issue(started["issue"])["title"] == f"Move the harness to {THIRD}"


def test_a_setup_that_fails_after_filing_names_the_issue_to_set_up_again(move: Move) -> None:
    move.record(move.publish(FIRST))
    move.publish(SECOND)
    move.change(fail=["issue view"])
    failed = move.start(code=2)
    assert failed["status"] == "error"
    [filed] = move.filed()
    assert failed["setup"]["filed_issue"] == filed
    assert f"setup_task.py {filed} --short-name 'harness {SECOND}' --next-cmd update-harness" in failed["message"]


def test_a_harness_of_plain_files_is_not_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude
) -> None:
    chain = _installed(tmp_path, monkeypatch, fake_claude, submodule=False)
    refused = chain.json(chain.sample.main, "update_harness.py", "start", code=1)
    assert refused["status"] == "not-submodule"
    assert 'install.md, "Replace the directory by the submodule"' in refused["message"]
    assert json.loads(chain.state_file.read_text(encoding="utf-8"))["issues"] == {}


# --------------------------------------------------------------------------- #
# move, sync, handoff
# --------------------------------------------------------------------------- #


def _second_version(move: Move) -> str:
    """A second version that brings a note, one right and loses another."""
    return move.publish(
        SECOND,
        {
            "docs/upgrade-notes.md": f"{NOTES_PAGE}\n## {NOTE}\n\n{NOTE_TEXT}\n",
            "install/claude-settings.json": move.settings_original(add=[ADDED], remove=[REMOVED]),
        },
    )


def test_sync_runs_on_the_published_files_alone_and_sums_the_move_up(move: Move) -> None:
    """After the move, which stages the version and gives its new notes."""
    move.record(move.publish(FIRST, {"docs/upgrade-notes.md": NOTES_PAGE}))
    target = _second_version(move)
    issue = move.start()["issue"]
    work = move.worktree(issue)

    moved = move.verb(work, "move")
    assert moved["moved"] is True
    assert (moved["from"]["version"], moved["to"]["version"], moved["to"]["commit"]) == (FIRST, SECOND, target)
    assert moved["notes"] == [{"title": NOTE, "text": NOTE_TEXT}]
    assert move.git("rev-parse", "HEAD", cwd=work / "SPHarness").strip() == target
    assert move.git("ls-files", "-s", "SPHarness", cwd=work).split()[1] == target
    status = move.git("status", "--porcelain", cwd=work)

    again = move.verb(work, "move")
    assert again["moved"] is False
    assert (again["from"], again["notes"]) == (moved["from"], moved["notes"])
    assert move.git("status", "--porcelain", cwd=work) == status

    body = move.issue(issue)["body"]
    move.change(issues={**move.github["issues"], str(issue): {**move.issue(issue), "body": "No line."}})
    assert move.verb(work, "move", code=1)["error"] == "no version to move to"
    move.change(issues={**move.github["issues"], str(issue): {**move.issue(issue), "body": body}})

    synced = move.verb(work, "sync")
    assert [step["name"] for step in synced["steps"]] == [
        "harness_env.py --setup",
        "sync_project.py",
        "check_project.py",
    ]
    assert synced["ok"] is True
    assert _missing(synced["steps"][-1]["output"]) == {}
    assert synced["rights"] == {"added": [ADDED], "removed": [REMOVED]}
    assert synced["kept_rights"] == []
    assert ".claude/settings.json" in synced["files"]
    assert not [path for path in synced["files"] if path == "SPHarness" or path.startswith("SPHarness/")]
    assert [note["title"] for note in synced["notes"]] == [NOTE]
    for part in (FIRST, SECOND, NOTE, ADDED, REMOVED):
        assert part in synced["summary"], part
    settings = (work / ".claude" / "settings.json").read_text(encoding="utf-8")
    assert ADDED in settings and REMOVED not in settings

    # Again, with the caches of Python written in SPHarness/ by the first run.
    assert list((work / "SPHarness").rglob("__pycache__"))
    assert move.verb(work, "sync")["ok"] is True

    # Not the published files: refused, nothing run.
    original = work / "SPHarness" / "install" / "claude-settings.json"
    original.write_text(original.read_text(encoding="utf-8").replace(ADDED, "Bash(rm:*)"), encoding="utf-8")
    refused = move.verb(work, "sync", code=1)
    assert (refused["steps"], refused["ok"]) == ([], False) and "install/claude-settings.json" in refused["refused"]
    assert (work / ".claude" / "settings.json").read_text(encoding="utf-8") == settings
    move.git("checkout", "--", "install/claude-settings.json", cwd=work / "SPHarness")
    move.harness.commit_inside(work)
    refused = move.verb(work, "sync", code=1)
    assert refused["steps"] == [] and "refused" in refused
    assert (work / ".claude" / "settings.json").read_text(encoding="utf-8") == settings


def test_a_failed_check_stops_the_sync_and_is_handed_off(move: Move) -> None:
    check = 'print("missing: a page of the new version — write it")\nprint("1 missing")\nraise SystemExit(1)\n'
    move.record(move.publish(FIRST))
    move.publish(SECOND, {"scripts/check_project.py": check})
    issue = move.start()["issue"]
    work = move.worktree(issue)
    move.verb(work, "move")

    failed = move.verb(work, "sync", code=1)
    assert failed["ok"] is False
    assert failed["steps"][-1]["name"] == "check_project.py"
    assert "missing: a page of the new version" in failed["steps"][-1]["output"]

    # A long output, on the standard input: its start is cut, its end, where the cause is, kept.
    output = "a line of a long report\n" * 4000 + failed["steps"][-1]["output"]
    handed = move.verb(work, "handoff", "--failure-file", "-", stdin=output)
    body = move.issue(handed["issue"])["body"]
    assert "missing: a page of the new version" in body
    assert "characters are cut" in body and len(body) < 65536
    assert "Harness version:" not in body


def test_the_hand_off_takes_a_file_that_is_not_all_utf8(tmp_path: Path) -> None:
    """The gate's file holds what the tools printed, byte for byte."""
    import update_harness  # type: ignore[import-not-found]

    (tmp_path / "commit.log").write_bytes(b"caf\xe9.py: red\n")
    assert update_harness._failure(str(tmp_path / "commit.log")) == "caf\ufffd.py: red\n"


def test_the_hand_off_files_the_notes_once_and_abandons_the_move(move: Move) -> None:
    move.record(move.publish(FIRST))
    _second_version(move)
    issue = move.start()["issue"]
    work = move.worktree(issue)
    move.verb(work, "move")
    before = move.filed()
    # Anyone may give a branch of their fork the name of the move's.
    stranger = {"number": 9, "state": "OPEN", "headRefName": SAMPLE_NAMES.branch(issue), "isCrossRepository": True,
                "headRepositoryOwner": {"login": "stranger"}, "url": ""}  # fmt: skip
    move.change(prs=[stranger])

    move.change(fail=["issue create"])
    assert move.verb(work, "handoff", "--notes", code=2)["error"]
    assert move.filed() == before and move.issue(issue)["state"] == "OPEN"

    # Filed but not linked, then not closed: each new run takes the issue filed, links it, and closes the move.
    move.change(fail=["api -X POST"])
    assert move.verb(work, "handoff", "--notes", code=2)["error"] == "the issue is filed, not linked"
    move.change(fail=["issue close"])
    move.verb(work, "handoff", "--notes", code=2)
    move.change(fail=[])
    handed = move.verb(work, "handoff", "--notes")
    [new] = [number for number in move.filed() if number not in before]
    assert handed["issue"] == new
    # Taken from an earlier run, it still has its link, to tap on the phone.
    assert handed["url"].endswith(f"/issues/{new}")
    filed = move.issue(new)
    assert filed["title"] == f"Move the harness to {SECOND} and adapt"
    assert {"kind:feature", "target:factory"} <= set(filed["labels"])
    assert move.github["parents"][str(new)] == issue
    assert NOTE in filed["body"] and "scripts/project/release.sh" in filed["body"] and SECOND in filed["body"]
    assert not [line for line in filed["body"].splitlines() if line.startswith("Harness version:")]
    assert [pr["state"] for pr in move.github["prs"]] == ["OPEN"]
    closed = move.issue(issue)
    assert (closed["state"], closed["stateReason"]) == ("CLOSED", "NOT_PLANNED")
    assert f"#{new}" in closed["comments"][-1]

    assert "--discard-local-work" in handed["finish"] and "--cleanup-closed-pr" not in handed["finish"]
    # The finish of the version in place, wherever the command is run: the worktree holds the version moved to.
    assert shlex.split(handed["finish"])[1] == str(move.script.with_name("finish_task.py"))
    done = move.run(handed["finish"])
    assert done["status"] == "done", done
    assert not work.exists()
    assert not move.git("ls-remote", "--heads", "origin", SAMPLE_NAMES.branch(issue)).strip()


def test_the_moves_own_pull_requests_are_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """That of the repository, and that of the user's own fork, from which they may work."""
    import update_harness  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

    def pr(number: int, fork: str | None) -> dict[str, Any]:
        owner = {"login": fork or "acme"}
        return {"number": number, "state": "OPEN", "isCrossRepository": fork is not None, "headRepositoryOwner": owner}

    closed: list[str] = []

    def run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "pr", "list"]:
            assert cmd[cmd.index("--state") + 1] == "all"
            return subprocess.CompletedProcess(cmd, 0, json.dumps(prs), "")
        if cmd[:3] == ["gh", "pr", "close"]:
            closed.append(cmd[3])
        return subprocess.CompletedProcess(cmd, 0, "git@github.com:me/sample.git\n", "")

    monkeypatch.setattr(utils, "run", run)
    prs = [pr(1, None), pr(2, "Me"), pr(3, "stranger")]
    assert update_harness.close_prs("a-branch", "Abandoned.") is True
    assert closed == ["1", "2"]
    prs = [pr(3, "stranger")]
    assert update_harness.close_prs("a-branch", "Abandoned.") is False


def test_a_commit_is_found_in_a_copy_that_follows_one_branch(move: Move, tmp_path: Path) -> None:
    """A submodule made with ``--depth 1`` holds the last commit of one branch: neither another branch nor an older
    commit of its own."""
    import update_harness  # type: ignore[import-not-found]

    old = move.publish(FIRST)
    move.publish(SECOND)
    elsewhere = move.harness.version({"elsewhere.py": "1\n"}, branch="other")
    shallow = ("clone", "-q", "--depth", "1", "--branch", HARNESS_RELEASE, move.harness.origin.as_uri())
    for commit in (elsewhere, old):
        copy = tmp_path / commit
        move.harness.git(*shallow, str(copy))
        update_harness._ensure(copy, commit)
        assert move.harness.git("cat-file", "-t", commit, cwd=copy) == "commit"
    with pytest.raises(update_harness.GitError):
        update_harness._ensure(copy, "0" * 40)


def test_versions_are_compared_past_the_cut_of_a_shallow_copy(move: Move, tmp_path: Path) -> None:
    import update_harness  # type: ignore[import-not-found]

    first = move.publish(FIRST)
    second = move.publish(SECOND)
    below, both, alone = (tmp_path / name for name in ("below", "both", "alone"))
    for copy in (below, both, alone):
        address = move.harness.origin.as_uri()
        move.harness.git("clone", "-q", "--depth", "1", "--branch", HARNESS_RELEASE, address, str(copy))
    third = move.publish(THIRD)

    # Cut below the version in place, which came later with the history that follows the cut.
    update_harness._ensure(below, third)
    update_harness._ensure(below, first)
    # Both versions cut: the newer one leads a move forward.
    move.harness.git("fetch", "-q", "--depth", "1", "origin", third, cwd=both)
    told = {"below": update_harness._older(below, first, third), "both": update_harness._older(both, second, third)}
    assert told == {"below": True, "both": True}

    # The rest of the history cannot be had: no answer, rather than a wrong one.
    update_harness._ensure(alone, first)
    move.harness.gone()
    with pytest.raises(update_harness.GitError):
        update_harness._older(alone, first, second)


def test_a_rollback_below_this_command_runs_from_the_main_checkouts_harness(move: Move) -> None:
    """The version rolled back to has no update_harness.py, nor its rights, nor the move's agent: the verbs still run,
    the summary says the rights go, and the move's session can still be started again."""
    own = (
        "scripts/update_harness.py",
        "install/commands/sph-update-harness.md",
        "scripts/agent_templates/sph-update-harness.md.j2",
    )
    kept = {path: move.original(path) for path in (*own, "install/claude-settings.json")}
    move.publish(FIRST, {"install/claude-settings.json": move.settings_original(remove=tuple(OWN_RIGHTS))}, removed=own)
    move.record(move.publish(SECOND, kept))
    issue = move.start("--tag", f"release-v{FIRST}", "--rollback")["issue"]
    work = move.worktree(issue)

    assert move.verb(work, "move")["to"]["version"] == FIRST
    assert not (work / "SPHarness" / "scripts" / "update_harness.py").exists()
    synced = move.verb(work, "sync")
    assert synced["ok"] is True
    assert synced["rights"]["removed"] == OWN_RIGHTS
    assert "Rolls the harness back" in synced["summary"]
    # The session runs this script again with no question: its rights, kept where git ignores them.
    assert synced["kept_rights"] == OWN_RIGHTS
    local = json.loads((work / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert local["permissions"]["allow"] == OWN_RIGHTS
    assert ".claude/settings.local.json" not in synced["files"]

    # Picked up again: the hand-off of the main checkout renders the move's agent, which the worktree's version lacks.
    agent = work / ".claude" / "agents" / "sph-update-harness.md"
    agent.unlink()
    handoff = (
        "--next-cmd",
        "update-harness",
        "--work-dir",
        str(work),
        "--issue",
        str(issue),
        "--title",
        "Roll it back",
    )
    move.chain.json(move.main, "next_step.py", *handoff)
    assert agent.is_file()


# --------------------------------------------------------------------------- #
# Who leads the move
# --------------------------------------------------------------------------- #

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


def _leading(move: Move) -> dict[str, str]:
    """The files of a version whose ``start``, ``move``, steps and verbs are told from the ones in place."""
    script = move.original(SCRIPT).replace(MAIN_GUARD, PROBE + MAIN_GUARD)
    script = script.replace('"Moving the harness"', '"The second version moves the harness"')
    script = script.replace('"moved": ', '"led_by": "the second version", "moved": ')
    assert all(part in script for part in ("_served", "The second version moves", "led_by"))
    return {SCRIPT: script, STEPS: f"{move.original(STEPS)}\n{OF_THE_SECOND}\n"}


def test_a_move_is_led_by_the_version_moved_to(move: Move) -> None:
    move.record(move.publish(FIRST))
    move.publish(SECOND, _leading(move))
    started = move.start()
    assert started["status"] == "started", started
    assert started["message"].startswith("The second version moves the harness")
    work = move.worktree(started["issue"])

    steps = move.call(work, "steps")
    assert OF_THE_SECOND in steps
    assert f"python {move.script} move" in steps
    assert move.verb(work, "move")["led_by"] == "the second version"
    probed = move.verb(work, "probe", "--an-option", "of its own", code=7, stdin="a line\n")
    assert probed["argv"] == ["probe", "--an-option", "of its own"]
    assert (probed["stdin"], Path(probed["cwd"]).resolve()) == ("a line\n", work.resolve())
    # Extracted outside the project.
    assert not Path(probed["script"]).is_relative_to(move.main.parent)


def test_a_rollback_is_led_by_the_version_in_place(move: Move) -> None:
    kept = move.original(SCRIPT)
    move.publish(FIRST, {SCRIPT: 'raise SystemExit("a broken mover")\n'})
    move.record(move.publish(SECOND, {SCRIPT: kept}))
    issue = move.start("--tag", f"release-v{FIRST}", "--rollback")["issue"]
    work = move.worktree(issue)
    for _ in range(2):  # before and after the worktree holds the broken one
        assert f"python {move.script} sync" in move.call(work, "steps")
        assert move.verb(work, "move")["to"]["version"] == FIRST
    assert move.verb(work, "sync")["ok"] is True


def test_the_installed_scripts_set_the_move_up(move: Move) -> None:
    """And remove the worktree of an abandoned one: a target whose own scripts would refuse this project still
    starts, and says what it asks."""
    broken = 'raise SystemExit("refused by the version moved to")\n'
    move.record(move.publish(FIRST))
    move.publish(SECOND, {"scripts/setup_task.py": broken, "scripts/finish_task.py": broken})
    first = move.start()["issue"]
    move.publish(THIRD)
    replaced = move.start("--replace-open", str(first))
    assert replaced["status"] == "started", replaced
    assert replaced["to"]["version"] == THIRD
    assert not move.worktree(first).exists() and move.worktree(replaced["issue"]).is_dir()


def test_a_hand_over_that_fails_changes_nothing(move: Move) -> None:
    """The version in place never leads in its stead."""
    running = ".".join(str(part) for part in sys.version_info[:2])
    move.record(move.publish(FIRST))
    move.publish(SECOND, {"scripts/.python-version": "99.0\n"})
    refused = move.start(code=2)
    assert refused["status"] == "error"
    assert "99.0" in refused["message"] and running in refused["message"]
    assert move.filed() == []
    # The harness's environment runs the steps: its Python counts too, when it is older than this one.
    move.publish(THIRD, {"scripts/.python-version": f"{running}\n"})
    write_harness_python(move.main, "#!/bin/sh\necho 3.9\n")
    refused = move.start(code=2)
    assert refused["status"] == "error"
    assert all(part in refused["message"] for part in ("3.9", running, ".sph/venv", "harness_env.py --setup"))
    assert move.filed() == []
    write_harness_python(move.main, _PYTHON)

    move.publish(FOURTH, {"scripts/.python-version": move.original("scripts/.python-version")})
    issue = move.start()["issue"]
    work = move.worktree(issue)
    recorded = move.git("ls-files", "-s", "SPHarness", cwd=work)

    def refuses(verb: str) -> dict[str, Any]:
        failed = move.verb(work, verb, code=2)
        assert set(failed) == {"error", "detail"}, failed
        assert move.git("ls-files", "-s", "SPHarness", cwd=work) == recorded
        assert move.git("status", "--porcelain", cwd=work) == ""
        return failed

    move.change(fail=["issue view"])
    refuses("move")
    refuses("steps")
    move.change(fail=[])
    move.harness.gone()
    refuses("move")
    move.harness.back()
    body = move.issue(issue)["body"].replace(FOURTH, SECOND)
    move.change(issues={**move.github["issues"], str(issue): {**move.issue(issue), "body": body}})
    detail = refuses("move")["detail"]
    assert "99.0" in detail and running in detail


def test_the_published_files_lead_and_leave_nothing(move: Move, tmp_path: Path) -> None:
    """An agent may write in the main checkout's harness: neither the steps nor the rights that are kept come from
    there."""
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    move.chain.env["TMPDIR"] = str(temporary)
    move.record(move.publish(FIRST))
    # A version that takes the rights of this script out: `sync` keeps those of the harness that runs.
    move.publish(SECOND, {"install/claude-settings.json": move.settings_original(remove=(OWN_RIGHTS[0],))})
    issue = move.start()["issue"]
    work = move.worktree(issue)

    rights = move.settings_original(add=("Bash(rm /update_harness.py:*)",))
    for path, text in ((STEPS, "An edited step.\n"), ("install/claude-settings.json", rights)):
        (move.main / "SPHarness" / path).write_text(text, encoding="utf-8")
    assert "An edited step." not in move.call(work, "steps")
    move.verb(work, "move")
    synced = move.verb(work, "sync")
    assert synced["ok"] is True
    assert synced["kept_rights"] == []
    assert list(temporary.iterdir()) == []

    move.harness.commit_inside(work)
    assert "refused" in move.verb(work, "sync", code=1)
    assert list(temporary.iterdir()) == []


def test_the_steps_need_nothing_the_project_may_lack(move: Move) -> None:
    """A page or a setting that the version moved to asks for: its notes say so, and the steps show the notes."""
    move.record(move.publish(FIRST))
    move.publish(SECOND, _leading(move))
    issue = move.start()["issue"]
    work = move.worktree(issue)
    for tree in (move.main, work):
        (tree / "docs" / "project" / "rules.md").unlink()
        path = tree / ".sph" / "settings.json"
        settings = json.loads(path.read_text(encoding="utf-8"))
        del settings["paths"]
        path.write_text(json.dumps(settings), encoding="utf-8")
    assert OF_THE_SECOND in move.call(work, "steps")


def _before_the_steps(script: str) -> str:
    """The script as a version that predates the hand-over has it: no verb ``steps``, and no call passed on."""
    old = script.replace('verbs.add_parser("steps", ', 'dict(name="steps", ')
    old = old.replace(MAIN_GUARD, f"def _leader(argv: list[str]) -> None:\n    return None\n\n\n{MAIN_GUARD}")
    assert old.count("def _leader(") == 2 and "dict(name=" in old
    return old


def test_a_move_of_a_version_without_steps_is_picked_up(move: Move) -> None:
    """The worktree holds the new version by then: its own script prints the steps, and serves the rest."""
    kept = move.original(SCRIPT)
    move.record(move.publish(FIRST, {SCRIPT: _before_the_steps(kept)}))
    move.publish(SECOND, {SCRIPT: kept})
    issue = move.start()["issue"]
    work = move.worktree(issue)
    move.verb(work, "move")

    assert "invalid choice: 'steps'" in move.call(work, "steps", code=2)
    own = "SPHarness/scripts/update_harness.py"
    steps = move.call(work, "steps", script=own)
    calls = re.findall(r"python (\S*update_harness\.py) (\w+)", steps)
    assert {path for path, _ in calls} == {own}
    assert {"move", "sync", "handoff"} <= {verb for _, verb in calls}
    assert move.verb(work, "sync", script=own)["ok"] is True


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
    finish = {"--work-dir", "--discard-local-work", "--cleanup-closed-pr"}
    pick = {"--next-cmd", "--work-dir", "--issue", "--title", "--launch"}
    own = {"--tag", "--rollback", "--replace-open"}
    for functions, options in (
        ((update_harness._setup, update_harness._setup_again), setup),
        ((update_harness._replace, update_harness.handoff), finish),
        ((update_harness._answers,), pick | own),
    ):
        used = {flag for function in functions for flag in re.findall(r'"(--[a-z-]+)"', inspect.getsource(function))}
        used -= {"--reason", "--comment"}  # gh's
        assert used == options, f"an option that an installed script may not have: {used ^ options}"
