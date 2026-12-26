"""The whole chain on a project that holds this harness alone.

It starts from an empty repository with ``SPHarness/`` in it, tracked: the
harness installs itself there, and the test writes what it says is missing.
Then every script runs from the sample's own copy, as a subprocess, the way
the agents run it — setup, context, render, hand-off, the pre-commit run, the
PR, one review round, the readiness verdict, the finish.
A script that read a file of the project would not find it. GitHub and
``claude`` (the conftest's fake) are executables first on ``PATH``; git is
real.

The chain runs in the two cases: ``SPHarness/`` a directory, and a submodule
whose origin is local. Shorter runs: two worktrees on two versions of the
submodule, a task that moves it to another one, and a task that replaces the
directory by the submodule. These start from a copy of the installed sample
(:func:`installed_chain`); the whole chain installs it by itself.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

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
    write_files,
)
from SPHarness.tests.conftest import FakeClaude, write_harness_python
from SPHarness.tests.test_run_reviewers import answers, reports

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

# A GitHub of one issue and at most one PR, kept in a JSON file, one call at a time, and of the issues filed there, with their links; any
# other number is that one issue. The PR's head and diff are read from the bare
# origin, and a merge moves its base there. A command it does not know fails, and is named in the log.
_FAKE_GH = f"""#!{sys.executable}
import fcntl, json, os, pathlib, re, subprocess, sys

path = pathlib.Path(os.environ["SPH_FAKE_GH_STATE"])
# Held until this call ends: a script may run several at once, and one would read the file that another is writing.
turn = open(str(path) + ".lock", "w")
fcntl.flock(turn, fcntl.LOCK_EX)
state = json.loads(path.read_text(encoding="utf-8"))
args = sys.argv[1:]
issue, pr, filed = state["issue"], state["pr"], state["filed"]

def git(*command):
    return subprocess.run(["git", "--git-dir", state["origin"], *command], capture_output=True, text=True, check=True).stdout

def value(flag):
    return args[args.index(flag) + 1]

def values(flag):
    return [args[i + 1] for i, arg in enumerate(args) if arg == flag]

def pull_request():
    head = "refs/heads/" + pr["headRefName"]
    return {{**pr, "headRefOid": git("rev-parse", head).strip()}} if pr["state"] == "OPEN" else pr

def answer(data):
    print(json.dumps(data))

def ref(number):
    other = filed[str(number)]
    return {{"number": number, "title": other["title"], "state": other["state"], "stateReason": None, "closedAt": None,
            "labels": {{"nodes": other["labels"]}}, "repository": {{"nameWithOwner": "acme/sample"}}}}

def graph(one):
    parent = one.get("parent")
    return {{**one, "createdAt": "2026-01-01T00:00:00Z", "repository": {{"nameWithOwner": "acme/sample"}},
            "labels": {{"nodes": one["labels"]}}, "parent": None if parent is None else ref(parent),
            "blockedBy": {{"nodes": [ref(number) for number in one.get("blocked_by", [])]}},
            "stateReason": None, "subIssues": {{"nodes": [
                {{**ref(other["number"]), "blockedBy": {{"nodes": [ref(n) for n in other.get("blocked_by", [])]}}}}
                for other in filed.values() if other.get("parent") == one["number"]]}}}}

command = " ".join(args[:2])
if command == "issue view":
    answer(filed.get(args[2], issue))
elif command == "issue create":
    number = {FILED} + len(filed)
    names = value("--label").split(",")
    filed[str(number)] = {{"number": number, "title": value("--title"), "body": value("--body"), "state": "OPEN",
                          "labels": [{{"name": name}} for name in names]}}
    print(f"https://github.com/acme/sample/issues/{{number}}")
elif command == "issue edit" and "--body-file" in args:
    filed[args[2]]["body"] = pathlib.Path(value("--body-file")).read_text(encoding="utf-8")
elif args[0] == "api" and args[2:] == ["--jq", ".id"]:
    print(1000 + int(args[1].split("/")[-1]))
elif args[:3] == ["api", "-X", "POST"]:
    kind, number = args[3].split("/")[-1], int(args[3].split("/issues/")[1].split("/")[0])
    other = int(args[5].split("=")[1]) - 1000
    if kind == "sub_issues":
        filed[str(other)]["parent"] = number
    else:
        filed[str(number)].setdefault("blocked_by", []).append(other)
    answer({{}})
elif command == "issue edit":
    issue = filed.get(args[2], issue)
    removed = values("--remove-label")
    names = [label["name"] for label in issue["labels"]] + values("--add-label")
    issue["labels"] = [{{"name": name}} for name in names if name not in removed]
elif command == "issue close":
    issue["state"] = "CLOSED"
elif command == "label list":
    answer(state["labels"])
elif command == "label create":
    state["labels"].append({{"name": args[2]}})
elif command == "api graphql":
    if any("issues(" in arg for arg in args):
        answer({{"data": {{"repository": {{"issues": {{"pageInfo": {{"hasNextPage": False, "endCursor": None}},
                "nodes": [graph(one) for one in filed.values()]}}}}}}}})
    elif any("pullRequests(" in arg for arg in args):
        query = next(arg for arg in args if arg.startswith("query="))
        asked = re.findall(r'(b[0-9]+):pullRequests[(]headRefName:"([^"]+)"', query)
        answer({{"data": {{"repository": {{alias: {{"nodes": [{{**pull_request(), "isCrossRepository": False}}]
                if pr and branch == pr["headRefName"] else []}} for alias, branch in asked}}}}}})
    else:
        number = next(arg for arg in args if arg.startswith("number=")).removeprefix("number=")
        answer({{"data": {{"repository": {{"issue": graph(filed.get(number, issue))}}}}}})
elif command == "repo view" and value("--json") == "url":
    print("https://github.com/acme/sample")
elif command == "repo view":
    answer({{"defaultBranchRef": {{"name": state["base"]}}}})
elif command == "pr list":
    mine = pr and value("--head") == pr["headRefName"]
    answer([pull_request()] if mine and ("--state" in args or pr["state"] == "OPEN") else [])
elif command == "pr create":
    branch = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True, check=True).stdout.strip()
    url = "https://github.com/acme/sample/pull/{PR}"
    state["pr"] = {{"number": {PR}, "url": url, "title": value("--title"), "body": value("--body"), "state": "OPEN",
                   "baseRefName": value("--base"), "headRefName": branch, "isDraft": False, "mergeable": "MERGEABLE",
                   "mergeStateStatus": "CLEAN", "mergeCommit": None, "comments": []}}
    print(url)
elif command == "pr view":
    print(pull_request()[value("--jq").removeprefix(".")]) if "--jq" in args else answer(pull_request())
elif command == "run list":
    answer([{{"name": "ci", "status": "completed", "conclusion": "success"}}])
elif command == "pr checks":
    answer([{{"name": "ci", "state": "SUCCESS", "bucket": "pass", "link": "https://ci"}}])
elif command == "api --paginate":  # the files of the PR, merged by then: its head is on the base
    print(git("diff", "--name-only", state["pr_base"], pr["headRefOid"]), end="")
elif command == "pr comment":
    pr["comments"].append({{"body": sys.stdin.read()}})
elif command == "pr merge":
    head = value("--match-head-commit")
    state["pr_base"] = git("rev-parse", "refs/heads/" + pr["baseRefName"]).strip()
    git("update-ref", "refs/heads/" + pr["baseRefName"], head)
    pr.update(state="MERGED", headRefOid=head)
    filed.get(pr["headRefName"].split("_")[-1], issue)["state"] = "CLOSED"
else:
    with open(str(path) + ".unknown", "a", encoding="utf-8") as log:
        log.write(json.dumps(args) + "\\n")
    sys.exit(9)
path.write_text(json.dumps(state), encoding="utf-8")
"""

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


class Chain:
    """The sample, its fakes, and a way to run a script of a tree's own copy of the harness."""

    def __init__(
        self, sample: Sample, directory: Path, harness: HarnessOrigin | None, made: tuple[str, ...] = ()
    ) -> None:
        """The fakes are written in ``directory``; ``made`` are the labels that GitHub already has."""
        self.sample = sample
        self.harness = harness  # its own repository, when it is a submodule
        self.state_file = directory / "github.json"
        self.log = directory / "bricks.log"
        fakes = directory / "bin"
        fakes.mkdir()
        (fakes / "gh").write_text(_FAKE_GH, encoding="utf-8")
        (fakes / "gh").chmod(0o755)
        labels = [{"name": name} for name in ("kind:feature", "target:factory")]
        issue = {
            "number": ISSUE,
            "title": "A greeting for all",
            "body": "Say hello.",
            "state": "OPEN",
            "labels": labels,
        }
        self.state_file.write_text(
            json.dumps(
                {
                    "origin": str(sample.origin),
                    "base": SAMPLE_BASE,
                    "issue": issue,
                    "filed": {},
                    "pr": None,
                    "labels": [{"name": name} for name in made],
                }
            ),
            encoding="utf-8",
        )
        self.env = {
            **os.environ,  # make_sample isolated git there too
            "PATH": f"{fakes}{os.pathsep}{os.environ['PATH']}",
            "SPH_FAKE_GH_STATE": str(self.state_file),
            "SAMPLE_LOG": str(self.log),
        }
        # The real directory, under the sample's git directory; and the caches of Python, beside the scripts.
        # And the gate's short output, as on a developer's machine.
        for name in (
            *("SPH_SESSIONS_DIR", "PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"),
            *("CI", "GITHUB_ACTIONS"),
        ):
            self.env.pop(name, None)

    @property
    def github(self) -> dict[str, Any]:
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def ran(self) -> list[str]:
        """What the bricks and the harness's tests logged since the last call."""
        lines = self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []
        self.log.unlink(missing_ok=True)
        return lines

    def script(self, tree: Path, name: str, *args: str, stdin: str = "", code: int = 0) -> str:
        """The stdout of ``<tree>/SPHarness/scripts/<name> <args>``, run from ``tree``; it must exit ``code``."""
        result = subprocess.run(
            [sys.executable, f"SPHarness/scripts/{name}", *args],
            cwd=tree,
            env=self.env,
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )
        unknown = Path(f"{self.state_file}.unknown")
        assert not unknown.exists(), unknown.read_text(encoding="utf-8")
        assert result.returncode == code, f"{name} {args}:\n{result.stdout}\n{result.stderr}"
        assert "Traceback" not in result.stderr, result.stderr
        return result.stdout

    def stage(self, tree: Path, agent: str) -> set[str]:
        """The staged paths of ``tree`` once the one ``git add`` line of its rendered ``agent`` has run."""
        text = (tree / ".claude" / "agents" / f"{agent}.md").read_text(encoding="utf-8")
        [line] = re.findall(r"^git add .*':\(exclude\).*$", text, re.MULTILINE)
        result = subprocess.run(
            ["bash", "-c", line], cwd=tree, env=self.env, capture_output=True, text=True, check=False
        )
        assert (result.returncode, result.stderr) == (0, ""), result.stderr
        return set(self.sample.git("diff", "--cached", "--name-only", cwd=tree).stdout.splitlines())

    def json(self, tree: Path, name: str, *args: str, stdin: str = "", code: int = 0) -> dict[str, Any]:
        return json.loads(self.script(tree, name, *args, stdin=stdin, code=code))


def _bare_chain(root: Path, fakes: Path, monkeypatch: pytest.MonkeyPatch, *, submodule: bool) -> Chain:
    """The sample under ``root``, which holds this harness alone, not installed; its fakes in ``fakes``."""
    sample = make_sample(root, monkeypatch, empty=True)
    harness = sample.main / "SPHarness"
    for directory in (HARNESS_SCRIPTS, HARNESS_DOCS, HARNESS_INSTALL):
        shutil.copytree(directory, harness / directory.name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(HARNESS_DIR / ".gitignore", harness)
    # Two other modules: a selection of half of them would be all of them.
    tests = {"test_h.py": _HARNESS_TEST, "test_i.py": _HARNESS_TEST, "test_p.py": _PROJECT_CHECK}
    write_files(harness, {"pytest.ini": _HARNESS_SETTINGS, **{f"tests/{name}": text for name, text in tests.items()}})
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the harness")
    sample.git("push", "-q")
    origin = make_submodule(sample.root, sample.main) if submodule else None
    return Chain(sample, fakes, origin)


def installed_chain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude, *, submodule: bool
) -> Chain:
    """The sample with its harness installed, as a submodule or a directory: a copy of the one built once per run, with
    fakes of its own, whose GitHub has the labels that the installation made."""

    def build(work: Path) -> None:
        fakes = tmp_path / "installation"
        fakes.mkdir()
        chain = _bare_chain(work, fakes, monkeypatch, submodule=submodule)
        chain.env["PYTHONDONTWRITEBYTECODE"] = "1"  # a cache would hold the path of the build
        _install(chain)

    state = built_state(f"installed-{'submodule' if submodule else 'directory'}", build)
    root = (tmp_path / "sample").resolve()
    sample = Sample.at(root, copy_state(state, root, monkeypatch))
    fake_claude.background(SESSION)
    return Chain(sample, tmp_path, HarnessOrigin.at(root) if submodule else None, (*LABELS, EPIC_LABEL))


@pytest.fixture(params=[False, True], ids=["directory", "submodule"])
def chain(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude
) -> Chain:
    fake_claude.background(SESSION)
    return _bare_chain(tmp_path / "sample", tmp_path, monkeypatch, submodule=request.param)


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
    assert _missing(chain.script(main, "check_project.py", code=1)).keys() == own | given | {environment}

    write_harness_python(main)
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


def test_the_chain_runs_on_a_project_that_holds_this_harness_alone(chain: Chain, fake_claude: FakeClaude) -> None:
    main = chain.sample.main
    _install(chain)
    tops = {path.split("/", 1)[0] for path in chain.sample.git("ls-files").stdout.splitlines()}
    submodule = chain.harness is not None
    installed = {".claude", ".github", ".gitignore", ".sph", "AGENTS.md", "CLAUDE.md", "SPHarness"}
    installed |= {".gitmodules"} if submodule else set()
    assert tops == {*installed, "README.md", "build.cfg", "checks", "docs", "scripts", "src"}
    # The three required pages, and no optional one.
    assert set(chain.sample.git("ls-files", "docs").stdout.splitlines()) == set(SAMPLE_PAGES)
    assert json.loads((main / ".sph" / "settings.json").read_text(encoding="utf-8")).keys() >= SAMPLE_SETTINGS.keys()

    # Setup: the worktree, its environment, its agents, the plan's session.
    setup = chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "say hello")
    work = Path(setup["worktree_path"])
    assert (setup["branch"], setup["agent"], setup["launch_error"]) == (BRANCH, "sph-create-plan", None)
    assert (work / ".sph" / "venv").resolve() == (main / ".sph" / "venv").resolve()
    # The project's worktree brick ran, between the main checkout and the worktree.
    assert chain.ran() == [f"worktree.sh {main} {work}"]
    assert (work / "local.txt").read_text(encoding="utf-8") == "not tracked\n"
    agents = {path.name for path in (work / ".claude" / "agents").iterdir()}
    templates = (HARNESS_SCRIPTS / "agent_templates").glob("sph-*.md.j2")
    assert agents == {path.name.removesuffix(".j2") for path in templates}

    context = chain.json(work, "context.py")
    assert (context["issue"], context["lane"], context["pr_number"]) == (ISSUE, "feature-factory", None)

    # Render by hand, then the plan: the story, committed, and the implementation's session.
    chain.script(work, "render_agents.py")
    story = work / SAMPLE_NAMES.story_path(ISSUE)
    story.parent.mkdir(parents=True)
    story.write_text("# A greeting for all\n", encoding="utf-8")
    chain.sample.git("add", "-A", cwd=work)
    chain.sample.git("commit", "-q", "-m", "create plan", cwd=work)
    handoff = ("--next-cmd", "implement-setup-task", "--work-dir", str(work), "--issue", str(ISSUE))
    launched = chain.json(main, "next_step.py", *handoff, "--title", "A greeting for all", "--launch")
    assert (launched["agent"], launched["launch_error"]) == ("sph-implement-setup-task", None)
    starts = [call for call in fake_claude.calls() if call[0] == "--bg"]
    assert [start[start.index("-n") + 1] for start in starts] == [
        SAMPLE_NAMES.session_name(ISSUE, word, "say hello") for word in ("sph-plan", "sph-implem")
    ]
    record = main / ".git" / "sph-sessions" / SAMPLE_NAMES.sessions_record(ISSUE)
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
    # The file that declares the submodules; what is inside one is not the project's to stage.
    factory.append(".gitmodules" if submodule else "SPHarness/pytest.ini")
    for path in [*product, *factory]:
        with open(work / path, "a", encoding="utf-8") as changed:
            changed.write("\n")
    assert chain.stage(work, "sph-implement-task") == {*product, f"{SAMPLE_TESTS}/test_build.py"}
    assert chain.stage(work, "sph-implement-setup-task") == {*product, *factory}
    chain.sample.git("add", "README.md", cwd=work)
    chain.sample.git("commit", "-q", "-m", "hello", cwd=work)
    assert chain.sample.git("status", "--porcelain", cwd=work).stdout == ""
    pr = chain.json(work, "create_pr.py", "--title", "Hello", "--summary", "- hello", "--issue", str(ISSUE))
    assert pr["pr_number"] == PR
    assert f"Fixes #{ISSUE}" in chain.github["pr"]["body"]
    crossing = re.findall(r"^- `(.+)`$", chain.github["pr"]["body"].partition("## Lane note")[2], re.MULTILINE)
    assert sorted(crossing) == sorted(product)

    # One review round, with one finding the default decisions settle.
    def ledger(command: str, *args: str, stdin: str = "") -> dict[str, Any]:
        return chain.json(work, "review_ledger.py", command, "--issue", str(ISSUE), *args, stdin=stdin)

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
    recorded = chain.json(work, "run_reviewers.py", "--issue", str(ISSUE), "--round")
    assert (recorded["user"], recorded["next"]["action"]) == ([], "done")
    assert all((work / ".claude" / "agents" / f"{name}.md").is_file() for name in roster)
    folder = work / SAMPLE_NAMES.review_dir(ISSUE)
    assert "+hello" in (folder / "diff.patch").read_text(encoding="utf-8")
    assert all("git diff --irreversible-delete " in (folder / "prompts" / f"{name}.md").read_text() for name in roster)
    for candidate in ledger("followups")["candidates"]:
        ledger("followup", "--keys", candidate["key"], "--drop", "cosmetic")
    assert ledger("finish")["comment"] == "posted"
    assert chain.github["pr"]["comments"][0]["body"].startswith("Review loop: 1 round(s), 1 finding(s)")

    # The finish: the merge, main's own render and after-merge step, the clean-up.
    ready = chain.json(work, "pr_ready.py", "--pr", str(PR), "--work-dir", str(work))
    assert ready["status"] == "ready"
    done = chain.json(main, "finish_task.py", "--work-dir", str(work))
    assert done["status"] == "done", done
    assert not [line for line in done["done"] if line.startswith("Warning")], done
    assert chain.github["pr"]["state"] == "MERGED"
    assert (main / "README.md").read_text(encoding="utf-8").endswith("hello\n")
    assert (main / ".claude" / "agents" / "sph-finish-task.md").is_file()
    assert chain.ran() == [f"after_merge.sh {work}"]
    assert "The sample is refreshed." in done["done"]
    assert "/sph-release" in done["message"]  # a shipped path of the sample was merged
    assert not work.exists()
    assert not record.exists()
    # What the scripts wrote beside themselves, in the main checkout too, is ignored in both cases.
    assert list((main / "SPHarness").rglob("__pycache__"))
    assert chain.sample.git("status", "--porcelain").stdout == ""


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
    chain, main = installed, installed.sample.main
    trees = {}
    for number, word in ((ISSUE, "the first version"), (ISSUE + 4, "the second version")):
        _take(chain, main, _new_version(chain, word))
        chain.sample.git("commit", "-q", "-m", word, "SPHarness")
        chain.sample.git("push", "-q")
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

    # Not staged yet, the new commit is an accident for the check; then the one change of the task.
    _take(chain, work, new)
    assert _missing(chain.script(work, "check_project.py", code=1)).keys() == {
        "SPHarness/, at the commit the project records"
    }
    assert chain.stage(work, "sph-implement-setup-task") == {"SPHarness"}
    assert _missing(chain.script(work, "check_project.py")) == {}
    checked = chain.script(work, "verify.py", "--commit")
    checked += (work / ".sph" / "verify" / "commit.log").read_text(encoding="utf-8")
    assert chain.ran() == ["verify.sh check", "verify.sh test-impacted", "a project check"]
    assert "SKIP" not in checked and "WARNING" not in checked.upper(), checked
    chain.sample.git("commit", "-q", "-m", "move the harness", cwd=work)
    chain.script(work, "render_agents.py")

    chain.json(work, "create_pr.py", "--title", "Move it", "--summary", "- the harness", "--issue", str(ISSUE))
    assert "## Lane note" not in chain.github["pr"]["body"]
    ledger = ("--issue", str(ISSUE))
    chain.json(work, "review_ledger.py", "start-round", *ledger)
    folder = chain.json(work, "review_ledger.py", "consolidate", *ledger, stdin="[]")["verifier_input"]
    diff = (work / folder / "diff.patch").read_text(encoding="utf-8").splitlines()
    assert [f"-Subproject commit {old}", f"+Subproject commit {new}"] == diff[-2:]
    chain.sample.git("clean", "-fdq", "docs/stories", cwd=work)  # the ledger of a round that goes no further

    # Back on the old commit, as a merge of the base would leave a worktree: the finish says how to go on.
    _take(chain, work, old)
    blocked = chain.json(main, "finish_task.py", "--work-dir", str(work), code=1)
    assert "git submodule update --init SPHarness" in blocked["message"]
    _take(chain, work, new)

    assert "the new version" not in _agent(main)
    done = chain.json(main, "finish_task.py", "--work-dir", str(work))
    assert done["status"] == "done", done
    assert not [line for line in done["done"] if line.startswith("Warning")], done
    assert _checked_out(chain, main) == new
    assert "the new version" in _agent(main)
    assert chain.sample.git("status", "--porcelain").stdout == ""
    assert not work.exists()


def test_an_epic_and_its_tasks(installed: Chain, tmp_path: Path) -> None:
    """With the commands of ``SPHarness/docs/create-epic.md``: an epic, two tasks in order, a document; then the setup, which
    refuses the epic and takes its first task, whose planner reads the document as the remote has it."""
    chain, main = installed, installed.sample.main
    epic, first, second = FILED, FILED + 1, FILED + 2
    chain.json(main, "create_issue.py", "--title", "Greet", "--body", "The goal.", "--labels", EPIC_LABEL)
    for title, after in (("Say hello", ()), ("Say goodbye", ("--blocked-by", str(first)))):
        given = ("--title", title, "--body", "Why.", "--labels", "kind:feature,target:product", "--parent", str(epic))
        chain.json(main, "create_issue.py", *given, *after)
    filed = chain.github["filed"]
    assert [number for number, issue in filed.items() if issue.get("parent") == epic] == [str(first), str(second)]
    assert filed[str(second)]["blocked_by"] == [first]

    def document(text: str) -> None:
        opened = chain.json(main, "epic_docs.py", "open", "--issue", str(epic))
        assert opened["status"] == "opened"
        (Path(opened["directory"]) / "README.md").write_text(text, encoding="utf-8")
        pushed = chain.json(main, "epic_docs.py", "push", "--issue", str(epic), "--message", "the trials")
        assert (pushed["status"], pushed["link"].endswith(SAMPLE_NAMES.epic_dir(epic))) == ("pushed", True)

    document("What was tried.\n")
    page = f"{SAMPLE_NAMES.epic_dir(epic)}/README.md"
    assert chain.sample.git("show", f"{SAMPLE_BASE}:{page}", cwd=chain.sample.origin).stdout == "What was tried.\n"
    body = tmp_path / "body.md"
    body.write_text(f"The goal.\n\n1. #{first}\n2. #{second}, after #{first}\n", encoding="utf-8")
    subprocess.run(["gh", "issue", "edit", str(epic), "--body-file", str(body)], env=chain.env, check=True)
    assert chain.sample.git("status", "--porcelain").stdout == ""

    # Never set up nor listed, with a lane or without; nothing is made.
    def made() -> list[Any]:
        refs = [chain.sample.git("for-each-ref", cwd=where).stdout for where in (main, chain.sample.origin)]
        return [refs, chain.sample.git("worktree", "list").stdout, chain.github]

    before = made()
    stop = chain.json(main, "setup_task.py", str(epic), code=3)
    assert (stop["stop"], stop["issue"], "answers" in stop) == ("epic", epic, False)
    assert made() == before
    listed = chain.json(main, "what_next.py")
    assert [entry["number"] for entry in listed["roots"]] == [first]
    assert [entry["number"] for entry in listed["still_blocked"]] == [second]

    state = chain.json(main, "epic_state.py", "--issue", str(epic), "--full")
    before_setup = ([task["status"] for task in state["tasks"]], state["free"])

    # Its first task; the document changes after its worktree was made.
    setup = chain.json(main, "setup_task.py", str(first), "--short-name", "say hello")
    work = Path(setup["worktree_path"])
    document("What was tried, and measured.\n")
    context = chain.json(work, "context.py")
    assert (context["parent"], context["parent_story"]) == (epic, "")
    found = context["epic"]
    assert found == {
        "issue": epic,
        "documents": SAMPLE_NAMES.epic_dir(epic),
        "ref": f"origin/{SAMPLE_BASE}",
        "waiting": None,
    }
    chain.sample.git("fetch", "-q", "origin", cwd=work)
    assert "README.md" in chain.sample.git("show", f"{found['ref']}:{found['documents']}", cwd=work).stdout
    read = chain.sample.git("show", f"{found['ref']}:{found['documents']}/README.md", cwd=work).stdout
    assert read == "What was tried, and measured.\n"
    assert (work / page).read_text(encoding="utf-8") == "What was tried.\n"

    # The session that leads the epic follows it from the main checkout: the first task runs, then frees the second.
    def statuses() -> tuple[list[str], int]:
        state = chain.json(main, "epic_state.py", "--issue", str(epic), "--full")
        assert [task["number"] for task in state["tasks"]] == [first, second]
        return [task["status"] for task in state["tasks"]], state["free"]

    assert before_setup == (["ready", "blocked"], 3)
    assert statuses() == (["running", "blocked"], 2)
    write_files(work, {f"{SAMPLE_PRODUCT}/hello.py": '"""Hello."""\n'})
    chain.sample.git("add", "-A", cwd=work)
    chain.sample.git("commit", "-q", "-m", "hello", cwd=work)
    chain.json(work, "create_pr.py", "--title", "Say hello", "--summary", "- it", "--issue", str(first))
    done = chain.json(main, "finish_task.py", "--work-dir", str(work), "--wait", "0")
    assert done["status"] == "done", done
    assert statuses() == (["done", "ready"], 3)


def test_a_setup_whose_harness_cannot_be_reached_says_it(installed: Chain) -> None:
    """The base moved the harness since the main checkout was updated, and its origin does not answer."""
    chain, main = installed, installed.sample.main
    assert chain.harness is not None
    chain.harness.recorded_elsewhere(_new_version(chain, "the new version"))
    chain.harness.gone()
    failed = chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "a word", code=1)
    assert failed["error"] == "Worktree setup failed"
    assert failed["detail"].splitlines()[-1].endswith("then run the setup again")
    chain.harness.back()
    work = Path(chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "a word")["worktree_path"])
    assert chain.script(work, "which.py").strip() == "the new version"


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


@pytest.mark.parametrize("started", ["worktree", "main checkout"])
def test_a_task_that_replaces_the_directory_by_the_submodule_goes_to_its_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake_claude: FakeClaude, started: str
) -> None:
    """With the commands of the page, as they are written there. The main checkout, where the harness ran, holds its
    caches: the finish removes them, whichever of the two harnesses runs it."""
    chain = installed_chain(tmp_path, monkeypatch, fake_claude, submodule=False)
    main = chain.sample.main
    work = Path(chain.json(main, "setup_task.py", str(ISSUE), "--short-name", "move it")["worktree_path"])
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
    done = chain.json(work if started == "worktree" else main, "finish_task.py", "--work-dir", str(work))
    assert done["status"] == "done", done
    assert not [line for line in done["done"] if line.startswith("Warning")], done
    assert "Agents rendered on main." in done["done"]
    assert _checked_out(chain, main) == chain.sample.git("ls-files", "-s", "SPHarness").stdout.split()[1]
    assert (main / ".claude" / "agents" / "sph-finish-task.md").is_file()
    assert chain.sample.git("status", "--porcelain").stdout == ""
    assert not work.exists()
