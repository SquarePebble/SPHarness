"""The whole chain on a project that holds this harness alone.

It starts from an empty repository with ``SPHarness/`` in it, tracked: the
harness installs itself there, and the test writes what it says is missing.
Then every script runs from the sample's own copy, as a subprocess, the way
the agents run it — an epic, its first task's setup, context, render, hand-off,
the pre-commit run, the PR, one review round, the readiness verdict, the finish.
A script that read a file of the project would not find it. GitHub
(``SPHarness/tests/_fake_github.py``, as a program) and ``claude`` (the
conftest's fake) are executables first on ``PATH``; git is real.

The whole chain runs with ``SPHarness/`` a directory. Shorter runs hold it as a
submodule, whose origin is local: two worktrees on two versions of it, a task
that moves it to another one, and a task that replaces the directory by the
submodule. Each starts from a copy of the installed sample
(:func:`installed_chain`), where the harness installed itself once.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._ci_runs import ci_run
from SPHarness.tests._fake_github import FakeGitHub, Program
from SPHarness.tests._paths import HARNESS_DIR, HARNESS_DOCS, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_BRICKS,
    SAMPLE_ENTRY_FILES,
    SAMPLE_NAMES,
    SAMPLE_PAGES,
    SAMPLE_PRODUCT,
    SAMPLE_SETTINGS,
    SAMPLE_TESTS,
    HarnessOrigin,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
    publish_harness,
    refs_of,
    write_files,
)
from SPHarness.tests.conftest import NO_CACHE, FakeClaude, write_harness_python, write_step
from SPHarness.tests.test_run_reviewers import answers, reports

# Every test sets the whole harness up in a project, then runs a task there: scripts that have tests of their own.
pytestmark = [
    pytest.mark.many_files("the whole harness, installed in a project and in the worktrees of its tasks"),
    pytest.mark.usefixtures("unmeasured"),
]

ISSUE = 7
PR = 8
BRANCH = SAMPLE_NAMES.branch(ISSUE)
SESSION = "abcd1234"
# The first issue that a test files.
FILED = 20
# The labels of GitHub that every project has: the installation makes them.
LABELS = ("kind:bug", "kind:feature", "target:product", "target:factory")
# The one that the sync makes by itself.
EPIC_LABEL = "scale:epic"

# A stand-in for the harness's project checks, which the pre-commit run starts too: it logs that it ran, after the
# bricks. The harness's other tests, of no changed file, stay out of it.
_PROJECT_CHECK = """\
import os
import pytest

pytestmark = pytest.mark.project_check

def test_the_project():
    with open(os.environ["SAMPLE_LOG"], "a", encoding="utf-8") as log:
        log.write("a project check\\n")
"""
_HARNESS_TEST = """\
def test_the_harness():
    raise AssertionError("no changed file calls for this test")
"""
_HARNESS_SETTINGS = "[pytest]\nmarkers =\n    project_check: a check of the project\n"

# What the scripts of these tests ask GitHub.
ASKED = {
    *("issue view", "create", "issue edit", "issue close", "label list", "label create", "repo view", "run list"),
    *("pr list", "pr view", "pr checks", "pr create", "pr comment", "pr merge", "files"),
    *("read", "bulk", "epic", "prs", "id", "post"),
}


class Chain:
    """The sample, its fakes, and a way to run a script of a tree's own copy of the harness."""

    def __init__(
        self, sample: Sample, directory: Path, harness: HarnessOrigin | None, made: tuple[str, ...] = ()
    ) -> None:
        """The fakes are written in ``directory``; ``made`` are the labels that GitHub already has."""
        self.sample = sample
        self.harness = harness  # its own repository, when it is a submodule
        self.log = directory / "bricks.log"
        github = FakeGitHub(
            labels=list(made),
            origin=str(sample.origin),
            runs=[ci_run("ci")],
            new_pr={"checks": [{"name": "ci", "state": "SUCCESS", "bucket": "pass", "link": "https://ci"}]},
            next_number=FILED,
            next_pr=PR,
            only=ASKED,
        )
        labels = ["kind:feature", "target:factory"]
        github.add(ISSUE, title="A greeting for all", body="Say hello.", labels=labels)
        self.program = Program(directory, github)
        self.env = {
            **os.environ,  # make_sample isolated git there too
            "PATH": self.program.path,
            "SAMPLE_LOG": str(self.log),
        }
        # The real directory, under the sample's git directory; and the caches of Python, beside the scripts.
        # And the gate's short output, and its base, as on a developer's machine.
        for name in (
            *("SPH_SESSIONS_DIR", "PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"),
            *("CI", "GITHUB_ACTIONS", "GITHUB_BASE_REF"),
        ):
            self.env.pop(name, None)
        # The machine has no python: one that is started says it, and fails.
        self._started = directory / "python.log"
        for name in ("python", "python3"):
            trap = f'#!/bin/sh\nprintf "%s\\n" "{name} $*" >> "{self._started}"\nexit 1\n'
            write_step(directory, f"bin/{name}", trap)

    @property
    def github(self) -> FakeGitHub:
        return self.program.github

    def ran(self) -> list[str]:
        """What the bricks and the harness's tests logged since the last call."""
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return lines

    def run(
        self, command: list[str], tree: Path, *, stdin: str = "", code: int = 0
    ) -> subprocess.CompletedProcess[str]:
        """``command``, run from ``tree``; it must exit ``code``, and start no ``python`` of the machine."""
        result = self.program.run(command, cwd=tree, env=self.env, input=stdin)
        assert result.returncode == code, f"{command}:\n{result.stdout}\n{result.stderr}"
        assert "Traceback" not in result.stderr, result.stderr
        assert not self._started.exists(), f"{command}:\n{self._started.read_text(encoding='utf-8')}"
        return result

    def script(self, tree: Path, name: str, *args: str, stdin: str = "", code: int = 0) -> str:
        """The stdout of ``<tree>/SPHarness/scripts/<name> <args>``, run from ``tree`` by its launcher."""
        command = ["SPHarness/sph", f"SPHarness/scripts/{name}", *args]
        return self.run(command, tree, stdin=stdin, code=code).stdout

    def stage(self, tree: Path, agent: str) -> set[str]:
        """The staged paths of ``tree`` once the one ``git add`` line of its rendered ``agent`` has run."""
        text = (tree / ".claude" / "agents" / f"{agent}.md").read_text(encoding="utf-8")
        [line] = re.findall(r"^git add .*':\(exclude\).*$", text, re.MULTILINE)
        result = subprocess.run(
            ["bash", "-c", line], cwd=tree, env=self.env, capture_output=True, text=True, check=False
        )
        assert (result.returncode, result.stderr) == (0, ""), result.stderr
        return set(self.sample.git("diff", "--cached", "--name-only", cwd=tree).stdout.splitlines())

    @contextlib.contextmanager
    def commands_of_git(self) -> Iterator[Callable[[], list[str]]]:
        """While it lasts, every git of a script writes its arguments down; what is given answers the lines since the
        last call."""
        log = self.log.with_name("git.log")
        git = Path(self.program.path.split(os.pathsep)[0]) / "git"
        text = f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\nexec "{shutil.which("git")}" "$@"\n'
        git.write_text(text, encoding="utf-8")
        git.chmod(0o755)

        def since() -> list[str]:
            lines = log.read_text(encoding="utf-8").splitlines()
            log.unlink()
            return lines

        try:
            yield since
        finally:
            git.unlink()

    def json(self, tree: Path, name: str, *args: str, stdin: str = "", code: int = 0) -> dict[str, Any]:
        return json.loads(self.script(tree, name, *args, stdin=stdin, code=code))


def _bare_chain(root: Path, fakes: Path, monkeypatch: pytest.MonkeyPatch) -> Chain:
    """The sample under ``root``, which holds this harness alone, not installed; its fakes in ``fakes``."""
    sample = make_sample(root, monkeypatch, empty=True)
    harness = sample.main / "SPHarness"
    for directory in (HARNESS_SCRIPTS, HARNESS_DOCS, HARNESS_INSTALL):
        shutil.copytree(directory, harness / directory.name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in (".gitignore", "sph"):
        shutil.copy(HARNESS_DIR / name, harness)  # with its mode
    # Two other modules: a selection of half of them would be all of them.
    tests = {"test_h.py": _HARNESS_TEST, "test_i.py": _HARNESS_TEST, "test_p.py": _PROJECT_CHECK}
    write_files(harness, {"pytest.ini": _HARNESS_SETTINGS, **{f"tests/{name}": text for name, text in tests.items()}})
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the harness")
    sample.git("push", "-q")
    return Chain(sample, fakes, None)


def installed_chain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_claude: FakeClaude,
    *,
    submodule: bool,
    root: Path | None = None,
) -> Chain:
    """The sample with its harness installed, as a directory, which is made a submodule when ``submodule``: a copy of the
    one built once per run, under ``root`` when it is given, with fakes of its own, whose GitHub has the labels that the
    installation made."""

    def build(work: Path) -> None:
        if submodule:
            make_submodule(
                work, installed_chain(tmp_path, monkeypatch, fake_claude, submodule=False, root=work).sample.main
            )
            return
        fakes = tmp_path / "installation"
        fakes.mkdir()
        chain = _bare_chain(work, fakes, monkeypatch)
        chain.env["PYTHONDONTWRITEBYTECODE"] = "1"  # a cache would hold the path of the build
        _install(chain)

    state = built_state(f"installed-{'submodule' if submodule else 'directory'}", build)
    root = (root or tmp_path / "sample").resolve()
    sample = Sample.at(root, copy_state(state, root, monkeypatch))
    write_harness_python(sample.main)
    fake_claude.background(SESSION)
    return Chain(sample, tmp_path, HarnessOrigin.at(root) if submodule else None, (*LABELS, EPIC_LABEL))


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude) -> Chain:
    """The sample with its harness as a submodule, installed."""
    return installed_chain(tmp_path, monkeypatch, fake_claude, submodule=True)


def _missing(report: str) -> dict[str, str]:
    """Each thing that the report of ``check_project.py`` says missing, with what to do."""
    lines = [line.removeprefix("missing: ") for line in report.splitlines() if line.startswith("missing: ")]
    assert report.splitlines()[-1] == (f"{len(lines)} missing" if lines else "nothing is missing")
    return {thing: what for thing, _, what in (line.partition(" — ") for line in lines)}


def _install(chain: Chain) -> None:
    """The harness in the sample, as ``SPHarness/docs/install.md`` says: the environment, the sync, then what the check
    asks for."""
    import sync_project  # type: ignore[import-not-found]

    main = chain.sample.main
    given = set(sync_project.written_paths(HARNESS_INSTALL))
    labels = {f"label {name}" for name in LABELS}
    own = {".sph/settings.json", *SAMPLE_PAGES, *SAMPLE_ENTRY_FILES, "scripts/project/verify.sh", *labels}
    environment = "the harness's environment (.sph/venv)"
    # Before there is an environment: a direct start, which the launcher would refuse.
    bare = chain.run([sys.executable, "SPHarness/scripts/check_project.py"], main, code=1)
    assert _missing(bare.stdout).keys() == own | given | {environment}

    write_harness_python(main, first=NO_CACHE)
    written = chain.script(main, "sync_project.py").splitlines()
    assert sorted(written) == sorted([f"created: label {EPIC_LABEL}", *(f"written: {path}" for path in given)])
    asked = _missing(chain.script(main, "check_project.py", code=1))
    assert asked.keys() == own

    files = {
        ".sph/settings.json": json.dumps(SAMPLE_SETTINGS, indent=2) + "\n",
        **SAMPLE_PAGES,
        **SAMPLE_ENTRY_FILES,
        **SAMPLE_BRICKS,
        # The rest of the project: its product, and its other listed paths; `tools/`, one of its factory paths, exists
        # nowhere.
        "README.md": "The sample project.\n",
        f"{SAMPLE_PRODUCT}/__init__.py": "",
        "build.cfg": "[build]\n",
        f"{SAMPLE_TESTS}/test_build.py": "",
        f"{SAMPLE_TESTS}/test_sample.py": "",
        ".gitignore": (main / ".gitignore").read_text(encoding="utf-8") + ".pytest_cache/\nlocal.txt\n",
    }
    write_files(main, {**files, "local.txt": "not tracked\n"})
    for label in labels:
        subprocess.run(["bash", "-c", asked[label].removeprefix("run: ")], cwd=main, env=chain.env, check=True)
    report = chain.script(main, "check_project.py")
    assert _missing(report) == {}
    assert "skipped: " not in report and "note: " not in report
    chain.sample.git("add", "-A")
    chain.sample.git("commit", "-q", "-m", "the installation")
    chain.sample.git("push", "-q")


def test_the_chain_runs_on_a_project_that_holds_this_harness_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude
) -> None:
    chain = installed_chain(tmp_path, monkeypatch, fake_claude, submodule=False)
    main = chain.sample.main
    # The installation wrote these, the three required pages, and no optional one.
    tracked = set(chain.sample.git("ls-files").stdout.splitlines())
    installed = {".claude", ".github", ".gitignore", ".sph", "AGENTS.md", "CLAUDE.md", "SPHarness"}
    tops = {path.split("/", 1)[0] for path in tracked}
    assert tops == {*installed, "README.md", "build.cfg", "checks", "docs", "scripts", "src"}
    assert {path for path in tracked if path.startswith("docs/")} == set(SAMPLE_PAGES)
    assert json.loads((main / ".sph" / "settings.json").read_text(encoding="utf-8")).keys() >= SAMPLE_SETTINGS.keys()

    # With the commands of ``SPHarness/docs/create-epic.md``: an epic, two tasks in order, a document.
    epic, issue, second = FILED, FILED + 1, FILED + 2
    with chain.program.changed() as github:
        github.issues.clear()  # the epic and its tasks alone
    chain.json(main, "create_issue.py", "--title", "Greet", "--body", "The goal.", "--labels", EPIC_LABEL)
    for title, after in (("A greeting for all", ()), ("Say goodbye", ("--blocked-by", str(issue)))):
        given = ("--title", title, "--body", "Why.", "--labels", "kind:feature,target:factory", "--parent", str(epic))
        chain.json(main, "create_issue.py", *given, *after)
    filed = chain.github.issues
    assert [number for number, task in filed.items() if task.parent == epic] == [issue, second]
    assert filed[second].blocked_by == [issue]
    opened = chain.json(main, "epic_docs.py", "open", "--issue", str(epic))
    assert opened["status"] == "opened"
    (Path(opened["directory"]) / "README.md").write_text("What was tried.\n", encoding="utf-8")
    pushed = chain.json(main, "epic_docs.py", "push", "--issue", str(epic), "--message", "the trials")
    assert (pushed["status"], pushed["link"].endswith(SAMPLE_NAMES.epic_dir(epic))) == ("pushed", True)
    page = f"{SAMPLE_NAMES.epic_dir(epic)}/README.md"
    assert chain.sample.git("show", f"{SAMPLE_BASE}:{page}", cwd=chain.sample.origin).stdout == "What was tried.\n"
    body = tmp_path / "body.md"
    body.write_text(f"The goal.\n\n1. #{issue}\n2. #{second}, after #{issue}\n", encoding="utf-8")
    subprocess.run(["gh", "issue", "edit", str(epic), "--body-file", str(body)], env=chain.env, check=True)
    assert chain.sample.git("status", "--porcelain").stdout == ""

    # The epic itself is never set up nor listed, and nothing is made.
    before = chain.github
    stop = chain.json(main, "setup_task.py", str(epic), code=3)
    assert (stop["stop"], stop["issue"], "answers" in stop) == ("epic", epic, False)
    assert chain.github == before
    for repository in (chain.sample.origin, main / ".git"):
        assert SAMPLE_NAMES.branch(epic) not in refs_of(repository)
    assert not (chain.sample.worktrees / SAMPLE_NAMES.branch(epic)).exists()
    listed = chain.json(main, "what_next.py")
    assert [entry["number"] for entry in listed["roots"]] == [issue]
    assert [entry["number"] for entry in listed["still_blocked"]] == [second]

    def followed() -> tuple[list[str], int]:
        """What the session that leads the epic sees from the main checkout: the statuses, and the free places."""
        state = chain.json(main, "epic_state.py", "--issue", str(epic), "--full")
        assert [task["number"] for task in state["tasks"]] == [issue, second]
        return [task["status"] for task in state["tasks"]], state["free"]

    # Setup: the worktree, its environment, its agents, the plan's session.
    # Every script asks where the main checkout is: the answer is kept for the run, and the worktrees are listed again
    # only where they may have changed. Two of the listings are the ones of worktree-setup.sh, which no Python script can
    # answer.
    listing = "worktree list --porcelain"
    with chain.commands_of_git() as commands:
        setup = chain.json(main, "setup_task.py", str(issue), "--short-name", "say hello")
        assert 2 < len([line for line in commands() if line.endswith(listing)]) <= 2 + 3
    work, branch = Path(setup["worktree_path"]), SAMPLE_NAMES.branch(issue)
    assert (setup["branch"], setup["agent"], setup["launch_error"]) == (branch, "sph-create-plan", None)
    assert (work / ".sph" / "venv").resolve() == (main / ".sph" / "venv").resolve()
    # The project's worktree brick ran, between the main checkout and the worktree.
    assert chain.ran() == [f"worktree.sh {main} {work}"]
    assert (work / "local.txt").read_text(encoding="utf-8") == "not tracked\n"
    agents = {path.name for path in (work / ".claude" / "agents").iterdir()}
    templates = (HARNESS_SCRIPTS / "agent_templates").glob("sph-*.md.j2")
    assert agents == {path.name.removesuffix(".j2") for path in templates}

    # The planner reads the document as the remote has it, changed since the worktree was made.
    chain.sample.push_from_elsewhere({page: "What was tried, and measured.\n"})
    context = chain.json(work, "context.py")
    assert (context["issue"], context["lane"], context["pr_number"]) == (issue, "feature-factory", None)
    assert (context["parent"], context["parent_story"]) == (epic, "")
    found = context["epic"]
    ref = f"origin/{SAMPLE_BASE}"
    assert found == {"issue": epic, "documents": SAMPLE_NAMES.epic_dir(epic), "ref": ref, "waiting": None}
    chain.sample.git("fetch", "-q", "origin", cwd=work)
    read = chain.sample.git("show", f"{found['ref']}:{found['documents']}/README.md", cwd=work).stdout
    assert read == "What was tried, and measured.\n"
    assert (work / page).read_text(encoding="utf-8") == "What was tried.\n"
    assert followed() == (["running", "blocked"], 2)

    # Render by hand, then the plan: the story, committed, and the implementation's session.
    chain.script(work, "render_agents.py")
    story = work / SAMPLE_NAMES.story_path(issue)
    story.parent.mkdir(parents=True)
    story.write_text("# A greeting for all\n", encoding="utf-8")
    chain.sample.git("add", "-A", cwd=work)
    chain.sample.git("commit", "-q", "-m", "create plan", cwd=work)
    handoff = ("--next-cmd", "implement-setup-task", "--work-dir", str(work), "--issue", str(issue))
    with chain.commands_of_git() as commands:
        launched = chain.json(main, "next_step.py", *handoff, "--launch")
        assert 0 < len([line for line in commands() if line.endswith(listing)]) <= 2
    assert (launched["agent"], launched["launch_error"]) == ("sph-implement-setup-task", None)
    starts = [call for call in fake_claude.calls() if call[0] == "--bg"]
    assert [start[start.index("-n") + 1] for start in starts] == [
        SAMPLE_NAMES.session_name(issue, word, "say hello") for word in ("sph-plan", "sph-implem")
    ]
    record = main / ".git" / "sph-sessions" / SAMPLE_NAMES.sessions_record(issue)
    assert record.is_file()

    # The implementation: the pre-commit run stops on a failed check, then runs every part in its order.
    (work / "README.md").write_text("The sample project.\nhello\n", encoding="utf-8")
    with open(work / "scripts" / "project" / "release.sh", "a", encoding="utf-8") as brick:
        brick.write("# A factory file that is not Python: it calls for the project checks.\n")
    (work / "broken").write_text("", encoding="utf-8")
    chain.script(work, "verify.py", "--commit", code=1)
    assert "broken: remove it" in (work / ".sph" / "verify" / "commit.log").read_text(encoding="utf-8")
    assert chain.ran() == ["verify.sh check"]
    (work / "broken").unlink()
    chain.script(work, "verify.py", "--commit")
    assert chain.ran() == ["verify.sh check", "verify.sh test-impacted", "a project check"]
    # The commit takes what the rendered `git add` line of each implement agent stages, run as printed: every listed
    # path that exists, though one does not.
    product = [f"{SAMPLE_PRODUCT}/hello.py", f"{SAMPLE_TESTS}/test_sample.py", "docs/product/principles.md"]
    factory = [".gitignore", ".sph/settings.json", "build.cfg", "docs/project/rules.md", "scripts/project/release.sh"]
    factory += [f"{SAMPLE_TESTS}/test_build.py", "docs/a-page.md"]
    factory.append("SPHarness/pytest.ini")
    for path in [*product, *factory]:
        with open(work / path, "a", encoding="utf-8") as changed:
            changed.write("\n")
    assert chain.stage(work, "sph-implement-task") == {*product, f"{SAMPLE_TESTS}/test_build.py"}
    assert chain.stage(work, "sph-implement-setup-task") == {*product, *factory}
    # All of it but that file, which would call for the harness's tests: they fail here.
    chain.sample.git("restore", "--staged", "--worktree", "SPHarness/pytest.ini", cwd=work)
    chain.sample.git("add", "README.md", cwd=work)
    chain.sample.git("commit", "-q", "-m", "hello", cwd=work)
    assert chain.sample.git("status", "--porcelain", cwd=work).stdout == ""
    pr = chain.json(work, "create_pr.py", "--title", "Hello", "--summary", "- hello", "--issue", str(issue))
    assert pr["pr_number"] == PR
    assert f"Fixes #{issue}" in chain.github.pr(PR)["body"]
    crossing = re.findall(r"^- `(.+)`$", chain.github.pr(PR)["body"].partition("## Lane note")[2], re.MULTILINE)
    assert sorted(crossing) == sorted(product)

    # One review round, with one finding the default decisions settle.
    def ledger(command: str, *args: str, stdin: str = "") -> dict[str, Any]:
        return chain.json(work, "review_ledger.py", command, "--issue", str(issue), *args, stdin=stdin)

    assert ledger("next-round")["action"] == "review"
    roster = [f"sph-review-{name}" for name in ("edge-case-hunter", "correctness-hunter", "fit-auditor")]
    roster.append("sph-review-acceptance-auditor")
    found = {"source": roster[0], "severity": "nice-to-have", "where": "README.md:2", "title": "A word"}
    verdict = {
        "graded": "nice-to-have",
        "verdict": "CONFIRMED",
        "evidence": "README.md:2",
        "reproduces_when": "always",
        "note": "cosmetic",
    }
    answer = {"key": "C-1", **found, **verdict, "relation": {"kind": "NEW", "ref": None}}
    merge = answers([{**found, "body": "It could be shorter."}])
    fake_claude.script(
        **{
            "subscription:sph-review-runner": [*reports(*roster), merge],
            "subscription:sph-review-finding-verifier": [
                answers({"mode": "verified", "checks": [], "findings": [answer]})
            ],
        }
    )
    chain.env["SPH_FAKE_CLAUDE_RUNS"] = os.environ["SPH_FAKE_CLAUDE_RUNS"]
    recorded = chain.json(work, "run_reviewers.py", "--issue", str(issue), "--round")
    assert (recorded["user"], recorded["next"]["action"]) == ([], "done")
    assert all((work / ".claude" / "agents" / f"{name}.md").is_file() for name in roster)
    folder = work / SAMPLE_NAMES.review_dir(issue)
    assert "+hello" in (folder / "diff.patch").read_text(encoding="utf-8")
    assert all("git diff --irreversible-delete " in (folder / "prompts" / f"{name}.md").read_text() for name in roster)
    for candidate in ledger("followups")["candidates"]:
        ledger("followup", "--keys", candidate["key"], "--drop", "cosmetic")
    assert ledger("finish")["comment"] == "posted"
    assert chain.github.pr(PR)["comments"][0]["body"].startswith("Review loop: 1 round(s), 1 finding(s)")

    # The finish: the base, which moved, brought into the branch, and the gate on the result; the merge, main's own render
    # and after-merge step, the clean-up.
    chain.sample.push_from_elsewhere({f"{SAMPLE_PRODUCT}/theirs.py": "THEIRS = 1\n"}, message="theirs")
    done = chain.json(main, "finish_task.py", "--work-dir", str(work))
    assert done["status"] == "done", done
    assert not [line for line in done["message"].splitlines() if line.startswith("Warning")], done
    assert chain.github.pr(PR)["state"] == "MERGED"
    assert (main / "README.md").read_text(encoding="utf-8").endswith("hello\n")
    assert (main / ".claude" / "agents" / "sph-finish-task.md").is_file()
    gate = ["verify.sh check", "verify.sh test-impacted", "a project check"]
    assert chain.ran() == [*gate, f"after_merge.sh {work}"]
    [brought] = [line for line in done["message"].splitlines() if line.startswith("Brought from")]
    assert "theirs" in brought and "[verify] PASS" in brought
    assert (main / SAMPLE_PRODUCT / "theirs.py").is_file()
    assert "The sample is refreshed." in done["message"].splitlines()
    assert "/sph-release" in done["message"]  # a shipped path of the sample was merged
    assert not work.exists()
    assert not record.exists()
    # What the scripts wrote beside themselves, in the main checkout too, is ignored.
    assert list((main / "SPHarness").rglob("__pycache__"))
    assert chain.sample.git("status", "--porcelain").stdout == ""
    assert followed() == (["done", "ready"], 3)


# --------------------------------------------------------------------------- #
# The versions of a submodule
# --------------------------------------------------------------------------- #

# The template that a new version changes: what it renders says which version rendered it.
_TEMPLATE = "scripts/agent_templates/sph-finish-task.md.j2"


def _new_version(chain: Chain, word: str) -> str:
    """Publish a version of the harness whose finish agent says ``word``, and whose ``which.py`` prints it."""
    assert chain.harness is not None
    before, block, after = (chain.harness.clone / _TEMPLATE).read_text(encoding="utf-8").rpartition("[% endblock")
    assert block
    return chain.harness.version(
        {_TEMPLATE: f"{before}\n{word}\n{block}{after}", "scripts/which.py": f"print({word!r})\n"}
    )


def _take(chain: Chain, tree: Path, commit: str) -> None:
    """Check out ``commit`` in the submodule of ``tree``, as a task that moves the harness does."""
    chain.sample.git("fetch", "-q", "origin", cwd=tree / "SPHarness")
    chain.sample.git("checkout", "-q", commit, cwd=tree / "SPHarness")


def _checked_out(chain: Chain, tree: Path) -> str:
    return chain.sample.git("rev-parse", "HEAD", cwd=tree / "SPHarness").stdout.strip()


def _agent(tree: Path) -> str:
    return (tree / ".claude" / "agents" / "sph-finish-task.md").read_text(encoding="utf-8")


def test_two_worktrees_run_the_version_that_each_branch_records(installed: Chain) -> None:
    """The base moved the harness since the main checkout was updated: a setup takes it from the harness's origin, and
    says it when that one does not answer."""
    chain, main = installed, installed.sample.main
    assert chain.harness is not None
    trees = {}
    with chain.program.changed() as github:
        github.add(ISSUE + 4, labels=github.issue(ISSUE).labels)
    chain.harness.recorded_elsewhere(_new_version(chain, "the first version"))
    chain.harness.gone()
    failed = chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "a word", code=1)
    assert failed["error"] == "Worktree setup failed"
    assert failed["detail"].splitlines()[-1].endswith("then run the setup again")
    chain.harness.back()
    for number, word in ((ISSUE, "the first version"), (ISSUE + 4, "the second version")):
        if number != ISSUE:
            chain.harness.recorded_elsewhere(_new_version(chain, word))
        trees[word] = Path(chain.json(main, "setup_task.py", str(number), "--short-name", "a word")["worktree_path"])
    assert len(set(trees.values())) == 2
    for word, tree in trees.items():
        assert chain.script(tree, "which.py").strip() == word
        assert word in _agent(tree)
        assert chain.sample.git("status", "--porcelain", cwd=tree).stdout == ""


def test_a_task_that_moves_the_harness_goes_from_setup_to_finish(installed: Chain) -> None:
    """The main checkout follows: its files, then its agents, rendered by the new version. The finish runs from the
    files that it replaces."""
    chain, main = installed, installed.sample.main
    chain.script(main, "render_agents.py")
    old = _checked_out(chain, main)
    work = Path(chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "move it")["worktree_path"])
    new = _new_version(chain, "the new version")
    chain.ran()

    # The one change of the task.
    _take(chain, work, new)
    assert chain.stage(work, "sph-implement-setup-task") == {"SPHarness"}
    checked = chain.script(work, "verify.py", "--commit")
    checked += (work / ".sph" / "verify" / "commit.log").read_text(encoding="utf-8")
    assert chain.ran() == ["verify.sh check", "verify.sh test-impacted", "a project check"]
    assert "SKIP" not in checked and "WARNING" not in checked.upper(), checked
    chain.sample.git("commit", "-q", "-m", "move the harness", cwd=work)
    chain.script(work, "render_agents.py")

    chain.json(work, "create_pr.py", "--title", "Move it", "--summary", "- the harness", "--issue", str(ISSUE))
    assert "## Lane note" not in chain.github.pr(PR)["body"]
    ledger = ("--issue", str(ISSUE))
    chain.json(work, "review_ledger.py", "start-round", *ledger)
    folder = chain.json(work, "review_ledger.py", "consolidate", *ledger, stdin="[]")["verifier_input"]
    diff = (work / folder / "diff.patch").read_text(encoding="utf-8").splitlines()
    assert [f"-Subproject commit {old}", f"+Subproject commit {new}"] == diff[-2:]
    chain.sample.git("clean", "-fdq", "docs/stories", cwd=work)  # the ledger of a round that goes no further

    assert "the new version" not in _agent(main)
    done = chain.json(main, "finish_task.py", "--work-dir", str(work))
    assert done["status"] == "done", done
    assert chain.ran() == [f"after_merge.sh {work}"]  # the gate passed this content before the commit
    assert not [line for line in done["message"].splitlines() if line.startswith("Warning")], done
    assert _checked_out(chain, main) == new
    assert "the new version" in _agent(main)
    assert chain.sample.git("status", "--porcelain").stdout == ""
    assert not work.exists()


# --------------------------------------------------------------------------- #
# From a directory to a submodule
# --------------------------------------------------------------------------- #


def _commands(after: str) -> str:
    """The first block of commands of ``SPHarness/docs/install.md`` after the words ``after``."""
    page = (HARNESS_DOCS / "install.md").read_text(encoding="utf-8")
    assert page.count(after) == 1, after
    block = re.search(r"^```bash\n(.*?)^```$", page.partition(after)[2], re.MULTILINE | re.DOTALL)
    assert block is not None
    return block.group(1)


def test_a_task_that_replaces_the_directory_by_the_submodule_goes_to_its_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude
) -> None:
    """With the commands of the page, as they are written there. The main checkout, where the harness ran, holds its
    caches: the finish removes them, whichever of the two harnesses runs it."""
    chain = installed_chain(tmp_path, monkeypatch, fake_claude, submodule=False)
    main = chain.sample.main
    refused = chain.json(main, "update_harness.py", "start", code=1)
    assert refused["status"] == "not-submodule"
    assert 'install.md, "Replace the directory by the submodule"' in refused["message"]
    work = Path(chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "move it")["worktree_path"])
    assert chain.github.issues.keys() == {ISSUE}
    shutil.copytree(main / "SPHarness", tmp_path / "content", ignore=shutil.ignore_patterns("__pycache__"))
    origin = publish_harness(chain.sample.root, tmp_path / "content").origin
    chain.ran()

    for after in ("### Replace the directory by the submodule", "**Add it**"):
        commands = _commands(after).replace("<the harness's URL>", str(origin))
        subprocess.run(["bash", "-ec", commands], cwd=work, env=chain.env, check=True, capture_output=True)
    assert chain.script(work, "sync_project.py").strip() == "nothing to change"
    assert _missing(chain.script(work, "check_project.py")) == {}
    assert chain.sample.git("status", "--porcelain", cwd=work).stdout == ""
    chain.json(work, "create_pr.py", "--title", "Move it", "--summary", "- a submodule", "--issue", str(ISSUE))

    caches = list((main / "SPHarness").rglob("*.pyc"))
    assert caches
    # The finish runs twice from the same place: the sample and GitHub are put back as they were in between.
    root, kept, github = chain.sample.root, tmp_path / "kept", chain.github
    shutil.copytree(root, kept, symlinks=True)
    for started in (work, main):
        if started == main:
            shutil.rmtree(root)
            kept.rename(root)
            chain.program.put(github)
        done = chain.json(started, "finish_task.py", "--work-dir", str(work))
        assert done["status"] == "done", done
        assert not [line for line in done["message"].splitlines() if line.startswith("Warning")], done
        assert "Agents rendered on main." in done["message"].splitlines()
        assert _checked_out(chain, main) == chain.sample.git("ls-files", "-s", "SPHarness").stdout.split()[1]
        assert (main / ".claude" / "agents" / "sph-finish-task.md").is_file()
        assert chain.sample.git("status", "--porcelain").stdout == ""
        assert not work.exists()
