"""``check_project.py``: each thing a project can lack, where it is missing and where it is there."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._in_process import Machine
from SPHarness.tests._sample import (
    SAMPLE_BRICKS,
    SAMPLE_ENTRY_FILES,
    SAMPLE_SETTINGS,
    HarnessOrigin,
    Sample,
    make_sample,
    make_submodule,
)
from SPHarness.tests.conftest import FakeClaude, write_brick, write_harness_python, write_settings

# The settings of the checked tree are the subject.
pytestmark = [pytest.mark.real_task_names, pytest.mark.real_task_base, pytest.mark.real_paths]

LABELS = ["kind:bug", "kind:feature", "target:product", "target:factory"]
FORMS = ".github/ISSUE_TEMPLATE"
RULES = "docs/project/rules.md"
PRINCIPLES = "docs/product/principles.md"
THE_FORM = f"{PRINCIPLES}, its form"
VERIFY = "scripts/project/verify.sh"
SETTINGS = ".sph/settings.json"
ENVIRONMENT = "the harness's environment (.sph/venv)"
STATES = ("ok", "missing", "skipped", "note")


class Checked:
    """A complete project, its labels on GitHub, and the script run on it."""

    def __init__(self, sample: Sample, capsys: pytest.CaptureFixture[str]) -> None:
        self.sample = sample
        self.root = sample.main
        self.labels: Callable[[], subprocess.CompletedProcess[str]] = lambda: self.answer(LABELS)
        self._capsys = capsys

    @staticmethod
    def answer(names: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, json.dumps([{"name": name} for name in names]), "")

    def said(self) -> dict[str, list[str]]:
        """One run of the script: the lines of each state, without it. The last line and the exit code agree with what
        is missing."""
        import check_project  # type: ignore[import-not-found]

        self._capsys.readouterr()
        code = check_project.main([])
        *lines, last = self._capsys.readouterr().out.splitlines()
        said: dict[str, list[str]] = {state: [] for state in STATES}
        for line in lines:
            state, _, thing = line.partition(": ")
            said[state].append(thing)
        missing = len(said["missing"])
        assert (code, last) == ((1, f"{missing} missing") if missing else (0, "nothing is missing"))
        return said

    def put(self, path: str, text: str) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def replace(self, path: str, old: str, new: str) -> None:
        text = (self.root / path).read_text(encoding="utf-8")
        assert old in text
        self.put(path, text.replace(old, new))

    def files(self) -> dict[str, bytes]:
        return {str(path): path.read_bytes() for path in sorted(self.root.rglob("*")) if path.is_file()}


@pytest.fixture
def project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], machine: Machine
) -> Checked:
    import check_project  # type: ignore[import-not-found]
    import sync_project  # type: ignore[import-not-found]

    sample = make_sample(tmp_path / "sample", monkeypatch, files={**SAMPLE_BRICKS, **SAMPLE_ENTRY_FILES})
    monkeypatch.setattr(sync_project, "REPO_ROOT", sample.main)
    monkeypatch.setattr(check_project, "REPO_ROOT", sample.main)
    monkeypatch.setenv("SAMPLE_LOG", str(tmp_path / "bricks.log"))
    assert sync_project.main(["--files-only"]) == 0
    write_harness_python(sample.main)
    checked = Checked(sample, capsys)

    def run_gh(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert (args[:2], kwargs["cwd"]) == (["label", "list"], str(sample.main))
        return checked.labels()

    monkeypatch.setattr(check_project.utils, "run_gh", run_gh)
    return checked


def test_a_complete_project_lacks_nothing_and_stays_as_it_was(project: Checked, tmp_path: Path) -> None:
    before = project.files()
    said = project.said()
    assert said["ok"] == [
        SETTINGS,
        *["docs/project/context.md", RULES, PRINCIPLES],
        f"{RULES}, its sections",
        THE_FORM,
        "AGENTS.md",
        "CLAUDE.md",
        *[VERIFY, *(f"scripts/project/{name}.sh" for name in ("worktree", "after_merge", "release"))],
        # The sample has no dry-run brick: its absence is said, and is fine.
        "scripts/project/release_dry_run.sh, absent: the dry run of a release says nothing of the release step",
        "what sync_project.py writes",
        *(f"{FORMS}/{lane}.yml" for lane in ("bug-factory", "bug-product", "feature-factory", "feature-product")),
        "blank issues, off",
        ENVIRONMENT,
        "the agents",
        "the claude command, logged in",
        "gh, logged in",
        *(f"label {name}" for name in LABELS),
    ]
    assert said["missing"] == said["skipped"] == said["note"] == []
    assert project.files() == before
    assert not (tmp_path / "bricks.log").exists(), "the unknown verb did something"


# --------------------------------------------------------------------------- #
# The settings and the pages
# --------------------------------------------------------------------------- #


def test_missing_settings(project: Checked) -> None:
    (project.root / SETTINGS).unlink()
    said = project.said()
    assert said["missing"] == [f"{SETTINGS} — write it, with at least project_prefix and paths"]
    assert said["skipped"] == [f"the agents — missing: {SETTINGS}"]


@pytest.mark.parametrize(
    ("changes", "errors"),
    [
        ({"project_prefix": None, "paths": None}, ["project_prefix is missing", "paths is missing"]),
        ({"project_prefix": "1", "base_branch": "a,b"}, ["project_prefix must be", "base_branch: a base"]),
        ({"base_branch": "SMP_1", "worktrees_dir": ""}, ["worktrees_dir must be", "base_branch: "]),
        ({"project_terms": ["an SMP term"]}, ['project_terms: "an SMP term" holds SMP']),
        ({"reviewer_api_key_helper": "print-a-key"}, ["reviewer_api_key_helper cannot be set here"]),
        ({"epic_tasks_at_once": 0}, ["epic_tasks_at_once must be"]),
        ({"epic_stronger_model": "no"}, ["epic_stronger_model must be"]),
        ({"epic_phases": "process"}, ["epic_phases must be"]),
        ({"phase_context_limit": "600k"}, ["phase_context_limit must be"]),
        ({"epic_context_limit": True}, ["epic_context_limit must be"]),
        ({"tests_in": "container"}, ["tests_in must be"]),
        ({"gate_runs_at_once": 0}, ["gate_runs_at_once must be"]),
    ],
)
def test_each_bad_setting_is_said(project: Checked, changes: dict[str, Any], errors: list[str]) -> None:
    settings = {key: value for key, value in {**SAMPLE_SETTINGS, **changes}.items() if value is not None}
    write_settings(project.root, settings)
    missing = project.said()["missing"]
    assert len(missing) == len(errors), missing
    assert all(line.startswith(f"{SETTINGS} — {error}") for line, error in zip(missing, errors, strict=True)), missing


def test_settings_that_ship_the_harness_are_a_note(project: Checked) -> None:
    """Only the harness's own repository has a reason to say it; it fails nothing."""
    paths = {**SAMPLE_SETTINGS["paths"], "shipped": [*SAMPLE_SETTINGS["paths"]["shipped"], "SPHarness/"]}
    write_settings(project.root, {**SAMPLE_SETTINGS, "paths": paths})
    said = project.said()
    assert said["missing"] == []
    assert SETTINGS in said["ok"]
    assert said["note"] == [
        f"{SETTINGS} — paths: shipped lists SPHarness/, which makes the harness this project's product: only the "
        "harness's own repository has a reason to say so"
    ]
    write_settings(project.root, {**SAMPLE_SETTINGS, "paths": paths, "project_prefix": "1"})
    said = project.said()
    assert (len(said["missing"]), len(said["note"])) == (1, 1)


def test_settings_that_are_no_json_are_said_once(project: Checked) -> None:
    write_settings(project.root, "{")
    [line] = project.said()["missing"]
    assert line.startswith(f"{SETTINGS} — not valid JSON")


def test_a_key_that_the_local_settings_may_not_hold_is_said(project: Checked) -> None:
    write_settings(project.root, {"project_prefix": "AB"}, "settings.local.json")
    [line] = project.said()["missing"]
    assert line.startswith(".sph/settings.local.json — project_prefix cannot be set here")


def test_a_missing_page(project: Checked) -> None:
    """Each page is said the same way; the sections of the project's rules are skipped besides, and nothing is said of
    the form of the principles."""
    (project.root / RULES).unlink()
    said = project.said()
    [line] = said["missing"]
    assert line.startswith(f"{RULES} — write it: ")
    assert said["skipped"] == [f"{RULES}, its sections — {RULES} is missing", f"the agents — missing: {RULES}"]

    (project.root / PRINCIPLES).unlink()
    said = project.said()
    assert [line.split(" — ")[0] for line in said["missing"]] == [RULES, PRINCIPLES]
    assert [line for state in STATES for line in said[state] if line.startswith(THE_FORM)] == []


def _opening(heading: str) -> str:
    return f'[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "{heading}"'


@pytest.mark.parametrize(
    ("old", "new", "section", "said"),
    [
        ("## Lanes", "```\n## Lanes", "Lanes", f"add it, opening on {_opening('Lanes')}"),
        (_opening("Lanes"), f"See below.\n\n{_opening('Lanes')}", "Lanes", f"open it on {_opening('Lanes')}"),
        (
            "## Lanes",
            f"## Tests\n\n{_opening('Tests')}\n\n## Tests\n\n{_opening('Tests')}\n\n## Lanes",
            "Tests",
            "twice",
        ),
        ("## Lanes", "## Our habits\n\nOurs.\n\n## Lanes", "Our habits", "has no such heading"),
    ],
    ids=["in-a-fence", "late-link", "twice", "unknown"],
)
def test_the_sections_of_the_projects_rules(project: Checked, old: str, new: str, section: str, said: str) -> None:
    project.replace(RULES, old, new)
    [line] = [line for line in project.said()["missing"] if line.startswith(f'{RULES}, section "{section}" — ')]
    assert said in line


def test_the_product_rules_are_the_projects_alone(project: Checked) -> None:
    project.replace(RULES, "## Lanes", "## Product rules\n\nOurs.\n\n## Lanes")
    assert project.said()["missing"] == []


HOW = 'write each principle as "1. **<Title>.** …", as SPHarness/docs/principles-interview.md, "The form of the page", says'


@pytest.mark.parametrize(
    "text",
    [
        "",
        "# Ours\n\nWe like **simple** things.\n",
        "# Ours\n\n- **Simple.** Always.\n",
        "# Ours\n\n```markdown\n1. **Simple.** Always.\n```\n",
    ],
    ids=["empty", "paragraphs", "bullets", "in-a-fence"],
)
def test_a_principles_page_with_no_list(project: Checked, text: str) -> None:
    """The page is there: the agents are checked all the same."""
    project.put(PRINCIPLES, text)
    said = project.said()
    assert said["missing"] == [f"{THE_FORM} — it has no numbered list of principles: {HOW}"]
    assert {PRINCIPLES, "the agents"} <= set(said["ok"])


def test_principles_with_no_title_in_bold(project: Checked) -> None:
    """A title that comes late, an empty one, one never closed, with bold text further down, and one in the
    paragraph after an empty item."""
    page = (
        "# Ours\n\n1. **Simple.** Always.\n2. Fast, **always.**\n3) **** Nothing.\n4. **Open. Text.\n\n   More **bold**.\n"
        "5. **Clear.** Always.\n6.\n\n**After.** The item is empty.\n\n"
        "7. **Open. Text.\n   - **Forbids:** a maze.\n8. **Open. Text.\n   1. **First.** A case.\n9. **Open. Not **bold**.\n"
    )
    project.put(PRINCIPLES, page)
    assert project.said()["missing"] == [f"{THE_FORM} — no title in bold opens 2, 3, 4, 6, 7, 8, 9: {HOW}"]


@pytest.mark.parametrize(
    "text",
    [
        "1. **A title that goes on\n   over two lines.** Always.\n",
        "1. **Simple.** Always.\n   - Forbids: a maze.\n   1. a first case;\n   2. a second one.\n2. **Fast.** Always.\n",
        " 9. **Simple.** Always.\n10. **Fast.** Always.\n",
        "1) **Simple.** Always.\n2) **Fast.** Always.\n",
        "1. **Simple.** Always.\n\n## The spirit\n\n1. First, listen.\n2. Then, write.\n",
    ],
    ids=["two-lines", "lists-under-it", "aligned-on-the-right", "parentheses", "a-later-list"],
)
def test_a_principles_page_in_the_form(project: Checked, text: str) -> None:
    project.put(PRINCIPLES, f"# Ours\n\nWhat every task respects.\n\n{text}")
    said = project.said()
    assert said["missing"] == []
    assert THE_FORM in said["ok"]


# --------------------------------------------------------------------------- #
# The entry files
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "line", "text"),
    [
        ("AGENTS.md", "@SPHarness/docs/method.md", "```\n{}\n```\n"),
        ("CLAUDE.md", "@AGENTS.md", "See {}\n"),
    ],
    ids=["agents-in-a-fence", "claude-inside-a-line"],
)
def test_an_entry_file_without_its_line(project: Checked, name: str, line: str, text: str) -> None:
    project.put(name, text.format(line))
    assert project.said()["missing"] == [f"{name} — it must hold, on a line of its own: {line}"]


def test_more_than_its_line_in_claude_md_is_a_note(project: Checked) -> None:
    project.put("CLAUDE.md", "# Ours\n\n@AGENTS.md\n\nUse the plan mode.\n")
    said = project.said()
    assert said["missing"] == []
    [note] = said["note"]
    assert note.startswith("CLAUDE.md — it holds more than its line: instructions for every tool belong in AGENTS.md")


# --------------------------------------------------------------------------- #
# The bricks
# --------------------------------------------------------------------------- #


def test_a_missing_verify(project: Checked) -> None:
    (project.root / VERIFY).unlink()
    [line] = project.said()["missing"]
    assert line.startswith(f"{VERIFY} — write it: SPHarness/docs/project-scripts.md")


def test_a_verify_that_takes_an_unknown_verb(project: Checked) -> None:
    write_brick(project.root, "verify.sh", "exit 0")
    [line] = project.said()["missing"]
    assert line.startswith(f"{VERIFY} — an unknown verb must do nothing and exit 2") and line.endswith("not 0")


@pytest.mark.parametrize("name", ["verify", "release"])
def test_a_brick_that_bash_cannot_read(project: Checked, name: str) -> None:
    write_brick(project.root, f"{name}.sh", "if true; then")
    [line] = project.said()["missing"]
    assert line.startswith(f"scripts/project/{name}.sh — bash cannot read it: ") and "syntax error" in line


def test_an_absent_optional_brick_is_ok_and_says_what_it_means(project: Checked) -> None:
    for name in ("worktree", "after_merge", "release"):
        (project.root / "scripts" / "project" / f"{name}.sh").unlink()
    said = project.said()
    assert said["missing"] == []
    assert [line.partition(", absent: ")[::2] for line in said["ok"] if "absent" in line] == [
        ("scripts/project/worktree.sh", "a new worktree takes nothing from the main checkout"),
        ("scripts/project/after_merge.sh", "nothing is done after a merge"),
        ("scripts/project/release.sh", "a release is refused"),
        ("scripts/project/release_dry_run.sh", "the dry run of a release says nothing of the release step"),
    ]


def test_without_bash_no_brick_can_be_read(project: Checked, monkeypatch: pytest.MonkeyPatch) -> None:
    import check_project  # type: ignore[import-not-found]

    real = subprocess.run

    def run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
        if cmd[0] == "bash":
            raise FileNotFoundError(2, "No such file or directory", "bash")
        return real(cmd, *args, **kwargs)

    monkeypatch.setattr(check_project.subprocess, "run", run)
    assert [line.split(" (")[0] for line in project.said()["missing"]] == [
        f"scripts/project/{name}.sh — bash cannot be started"
        for name in ("verify", "worktree", "after_merge", "release")
    ]


# --------------------------------------------------------------------------- #
# What sync_project.py writes
# --------------------------------------------------------------------------- #


def test_each_difference_and_each_error_of_the_sync_is_a_thing(project: Checked) -> None:
    """A missing form is said here, and counted once."""
    left_over = ".claude/commands/sph-gone.md"
    command = (project.root / ".claude/commands/sph-release.md").read_text(encoding="utf-8")
    project.put(left_over, command.replace("sph-release.md", "sph-gone.md"))
    (project.root / FORMS / "bug-product.yml").unlink()
    project.put(".gitignore", "dist/\n")
    project.put(".github/workflows/sph-harness.yml", "name: ours\n")
    project.put(".claude/settings.json", "{")
    run = "run: SPHarness/sph SPHarness/scripts/sync_project.py"
    missing = project.said()["missing"]
    assert missing[:3] == [
        f"{left_over} — the harness no longer gives it; {run}",
        f"{FORMS}/bug-product.yml — {run}",
        f".gitignore — it is not what the harness gives; {run}",
    ]
    assert [line.split(" (")[0] for line in missing[3:]] == [
        ".github/workflows/sph-harness.yml — the harness writes a file of this name, and this one does not bear its "
        "mark: move it or delete it",
        ".claude/settings.json — not valid JSON",
    ]


def test_a_file_to_commit_that_git_ignores(project: Checked) -> None:
    """A pattern that hides one, and one that another pattern shows again."""
    text = (project.root / ".gitignore").read_text(encoding="utf-8")
    hidden = [".claude/*", "!.claude/commands/", "/.sph/"]
    project.put(".gitignore", "\n".join(hidden) + "\n" + text)
    # A tracked file is never ignored.
    project.sample.git("rm", "-q", "--cached", SETTINGS)
    assert project.said()["missing"] == [
        ".claude/settings.json, in git — git ignores it, by .claude/* (.gitignore:1): change that pattern",
        f"{SETTINGS}, in git — git ignores it, by /.sph/ (.gitignore:3): change that pattern",
    ]
    project.sample.git("add", "-f", SETTINGS, ".claude/settings.json")
    assert project.said()["missing"] == []


@pytest.mark.parametrize("there", [True, False], ids=["no-repository", "no-git"])
def test_git_that_cannot_answer_is_said(project: Checked, monkeypatch: pytest.MonkeyPatch, there: bool) -> None:
    import check_project  # type: ignore[import-not-found]

    real = subprocess.run

    def run(cmd: list[str], *args: Any, **kwargs: Any) -> Any:
        if "check-ignore" not in cmd:
            return real(cmd, *args, **kwargs)
        if not there:
            raise FileNotFoundError(2, "No such file or directory", "git")
        return subprocess.CompletedProcess(cmd, 128, "", "fatal: not a git repository\nmore\n")

    monkeypatch.setattr(check_project.subprocess, "run", run)
    [line] = project.said()["missing"]
    said = "git cannot say it: fatal: not a git repository" if there else "git cannot be started ("
    assert line.startswith(f"what git ignores — {said}")


def test_a_file_of_the_project_that_git_ignores_is_a_note(project: Checked) -> None:
    """The project writes it: it is told, and nothing new is asked of it."""
    text = (project.root / ".gitignore").read_text(encoding="utf-8")
    project.put(".gitignore", "/docs/\nCLAUDE.md\n" + text)
    project.sample.git("rm", "-q", "--cached", RULES, "CLAUDE.md")
    said = project.said()
    assert said["missing"] == []
    assert said["note"] == [
        f"{RULES}, in git — git ignores it, by /docs/ (.gitignore:1): change that pattern",
        "CLAUDE.md, in git — git ignores it, by CLAUDE.md (.gitignore:2): change that pattern",
    ]
    assert "what sync_project.py writes" in said["ok"]


def test_a_page_that_git_cannot_look_at_asks_nothing_of_the_project(project: Checked) -> None:
    """Behind a link, git answers nothing at all: what it says of the files of the sync stays."""
    (project.root / "docs").rename(project.root / "pages")
    (project.root / "docs").symlink_to("pages")
    said = project.said()
    assert said["missing"] == []
    [note] = said["note"]
    assert note.startswith("what git ignores — git cannot say it: ")


# --------------------------------------------------------------------------- #
# The skeletons
# --------------------------------------------------------------------------- #

MARK = "SPHarness skeleton:"
# Each file that has one, and whether it is complete once the line of its mark is deleted.
SKELETONS = {
    "docs/project/context.md": True,
    RULES: True,
    PRINCIPLES: False,
    SETTINGS: False,
    "AGENTS.md": True,
    VERIFY: True,
}


def test_each_skeleton_has_its_place() -> None:
    import skeletons  # type: ignore[import-not-found]

    assert set(skeletons.PLACES) == set(SKELETONS)
    originals = {path.name for path in skeletons.DIRECTORY.iterdir()}
    assert originals == {f"{Path(place).name}.skeleton" for place in SKELETONS}


@pytest.mark.parametrize("path", SKELETONS)
def test_a_skeleton_is_missing(project: Checked, path: str) -> None:
    """One line, in place of all that would be said of the file."""
    import skeletons  # type: ignore[import-not-found]

    text = skeletons.original(path)
    [marked] = [line for line in text.splitlines() if MARK in line]
    project.put(path, text)
    said = project.said()
    assert said["missing"] == [f'{path} — it is still the skeleton: write it, then delete its line "{MARK} …"']
    assert [line for state in ("ok", "note", "skipped") for line in said[state] if line.startswith(path)] == []

    project.put(path, text.replace(f"{marked}\n", ""))
    missing = project.said()["missing"]
    assert missing == [] if SKELETONS[path] else [line.split(" — ")[0].split(", ")[0] for line in missing] == [path]


def test_the_title_of_the_skeleton_is_no_principle(project: Checked) -> None:
    """The line of its mark deleted, the page is in the form and says nothing; the title may be wrapped elsewhere."""
    import skeletons  # type: ignore[import-not-found]

    text = "".join(line for line in skeletons.original(PRINCIPLES).splitlines(keepends=True) if MARK not in line)
    [title] = re.findall(r"^1\. \*\*(.+?)\*\*", text, flags=re.MULTILINE)
    for page in (text, text.replace(title, title.replace(" ", "\n   ", 1))):
        project.put(PRINCIPLES, f"{page}2. **Simple.** Always.\n")
        assert project.said()["missing"] == [
            f"{THE_FORM} — 1 still has the title of the skeleton: put a principle of the project in its place, by the "
            "interview of SPHarness/docs/principles-interview.md"
        ]
    project.put(PRINCIPLES, text.replace(title, "Simple."))
    assert project.said()["missing"] == []


@pytest.mark.parametrize("verb", ["check", "test", "test-impacted", "test-all"])
def test_the_skeleton_of_verify_refuses_every_verb(project: Checked, verb: str) -> None:
    """Never a gate that passes with nothing run."""
    import skeletons  # type: ignore[import-not-found]

    project.put(VERIFY, skeletons.original(VERIFY))
    result = subprocess.run(["bash", VERIFY, verb], cwd=project.root, capture_output=True, text=True, check=False)
    assert (result.returncode, result.stdout) == (2, "")
    assert f"the verb {verb} is not written" in result.stderr


# --------------------------------------------------------------------------- #
# The issue forms
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "text", "said"),
    [
        ("bug-product.yml", 'labels: ["kind:feature", "target:product"]\n', "kind:bug and target:product"),
        ("bug-product.yml", "- a list\n", "kind:bug and target:product"),
        ("bug-product.yml", "labels: [\n", "it cannot be read: "),
        ("question.yaml", "labels: [question]\n", "its labels must declare one lane"),
    ],
)
def test_a_form_with_wrong_labels(project: Checked, name: str, text: str, said: str) -> None:
    project.put(f"{FORMS}/{name}", text)
    [line] = project.said()["missing"]
    assert line.startswith(f"{FORMS}/{name} — ") and said in line


@pytest.mark.parametrize("labels", ['["kind:bug", "target:factory", "area:x"]', '"kind:bug, target:factory"'])
def test_a_form_of_the_project_may_share_a_lane_and_hold_other_labels(project: Checked, labels: str) -> None:
    project.put(f"{FORMS}/ours.yml", f"labels: {labels}\n")
    project.put(f"{FORMS}/notes.md", "No form.\n")
    said = project.said()
    assert said["missing"] == []
    assert f"{FORMS}/ours.yml" in said["ok"]


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("contact_links: []\n", "they are on"),
        ("", "they are on"),
        ("a: [\n", "config.yml: it cannot be read"),
    ],
    ids=["by-default", "empty", "unreadable"],
)
def test_blank_issues_are_a_note(project: Checked, text: str, why: str) -> None:
    project.put(f"{FORMS}/config.yml", text)
    said = project.said()
    assert said["missing"] == []
    [note] = said["note"]
    assert note.startswith(f"blank issues — {why}")


@pytest.mark.parametrize("built", [True, False], ids=["built", "no-environment"])
def test_a_missing_config_is_said_once(project: Checked, built: bool) -> None:
    (project.root / FORMS / "config.yml").unlink()
    if not built:
        (project.root / ".sph/venv/bin/python").unlink()
    said = project.said()
    assert [line for line in said["missing"] if FORMS in line] == [
        f"{FORMS}/config.yml — run: SPHarness/sph SPHarness/scripts/sync_project.py"
    ]
    assert [line for state in ("ok", "note", "skipped") for line in said[state] if "blank" in line] == []


# --------------------------------------------------------------------------- #
# The environment and the agents
# --------------------------------------------------------------------------- #


def test_without_the_environment_the_list_is_whole(project: Checked) -> None:
    everything = len(project.said()["ok"])
    (project.root / ".sph/venv/bin/python").unlink()
    said = project.said()
    assert said["missing"] == [f"{ENVIRONMENT} — run: python3 SPHarness/scripts/harness_env.py --setup"]
    assert said["skipped"] == [
        f"the labels of the issue forms — {ENVIRONMENT} is missing",
        f"blank issues — {ENVIRONMENT} is missing",
        f"the agents — missing: {ENVIRONMENT}",
    ]
    # The four forms, the blank issues, the environment and the agents.
    assert len(said["ok"]) == everything - 7


def test_an_environment_without_a_package_is_missing(project: Checked, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "yaml", None)
    [line] = project.said()["missing"]
    assert line.startswith(f"{ENVIRONMENT} — it lacks yaml; run: ")


def test_agents_that_cannot_be_rendered(project: Checked, monkeypatch: pytest.MonkeyPatch) -> None:
    import render_agents  # type: ignore[import-not-found]

    def fail(*args: Any, **kwargs: Any) -> None:
        raise render_agents.RenderError("a template is broken")

    monkeypatch.setattr(render_agents, "render_all", fail)
    assert project.said()["missing"] == ["the agents — they cannot be rendered: a template is broken"]


# --------------------------------------------------------------------------- #
# The machine, and the labels on GitHub
# --------------------------------------------------------------------------- #


def test_a_missing_label_is_said_with_its_command(project: Checked) -> None:
    project.labels = lambda: project.answer(["kind:bug", "target:factory", "other"])
    assert project.said()["missing"] == [
        "label kind:feature — run: gh label create kind:feature",
        "label target:product — run: gh label create target:product",
    ]


EMAIL = "someone@example.com"
INSTALL_CLAUDE = (
    "the claude command — install it: curl -fsSL https://claude.ai/install.sh | bash — do what it says of your PATH, "
    "then, in a new terminal, run: claude auth login"
)


@pytest.mark.parametrize(
    ("answer", "state", "said"),
    [
        (None, "missing", INSTALL_CLAUDE),
        (
            {"loggedIn": False, "email": EMAIL},
            "missing",
            "the claude command — it is not logged in; run: claude auth login",
        ),
        (
            f"error: unknown command, {EMAIL}",
            "skipped",
            "the claude command — claude auth status gave no answer that can be read (exit 1)",
        ),
        ([EMAIL], "skipped", "the claude command — claude auth status gave no answer that can be read (exit 1)"),
    ],
    ids=["absent", "logged-out", "no-json", "no-object"],
)
def test_a_claude_command_that_is_not_ready(
    project: Checked, fake_claude: FakeClaude, answer: object, state: str, said: str
) -> None:
    """Nothing of the answer, which names the person, is printed."""
    if answer is None:
        fake_claude.absent()
    else:
        fake_claude.auth(answer)
    found = project.said()
    assert {each: found[each] for each in ("missing", "skipped")} == {"missing": [], "skipped": [], state: [said]}
    assert EMAIL not in str(found)


def _no_gh() -> subprocess.CompletedProcess[str]:
    raise FileNotFoundError(2, "No such file or directory", "gh")


INSTALL_GH = "gh — install it: brew install gh, or https://cli.github.com — then run: gh auth login"
LOG_GH_IN = "gh — it is not logged in; run: gh auth login"


@pytest.mark.parametrize(
    ("answer", "said", "why"),
    [
        (_no_gh, INSTALL_GH, "gh is missing"),
        (
            lambda: subprocess.CompletedProcess([], 4, "", "gh: set the GH_TOKEN variable\n"),
            LOG_GH_IN,
            "gh is not logged in",
        ),
        (
            lambda: subprocess.CompletedProcess([], 1, "", "HTTP 401: Bad credentials (https://api.github.com)\n"),
            LOG_GH_IN,
            "gh is not logged in",
        ),
    ],
    ids=["no-gh", "no-token", "refused-token"],
)
def test_a_gh_that_is_not_ready(
    project: Checked, answer: Callable[[], subprocess.CompletedProcess[str]], said: str, why: str
) -> None:
    project.labels = answer
    found = project.said()
    assert (found["missing"], found["skipped"]) == ([said], [f"the labels of the lanes on GitHub — {why}"])


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda: subprocess.CompletedProcess([], 1, "", "no git remotes found\n\nexample:\n"), "no git remotes found"),
        (lambda: subprocess.CompletedProcess([], 1, "", ""), "exit 1"),
        (lambda: subprocess.CompletedProcess([], 0, "not JSON", ""), "gh gave no answer that can be read"),
    ],
    ids=["no-repository", "silent", "no-json"],
)
def test_labels_are_skipped_with_the_reason_of_gh(
    project: Checked, answer: Callable[[], subprocess.CompletedProcess[str]], reason: str
) -> None:
    """Nothing is said of ``gh`` itself."""
    project.labels = answer
    said = project.said()
    assert said["missing"] == []
    [line] = said["skipped"]
    assert line.startswith(f"the labels of the lanes on GitHub — {reason}")
    assert not [line for line in said["ok"] if line.startswith("gh")]


def test_the_tree_alone_says_nothing_of_the_machine(project: Checked, fake_claude: FakeClaude) -> None:
    """What the CI of a project runs, where neither command is expected."""
    import check_project  # type: ignore[import-not-found]

    fake_claude.absent()
    project.labels = _no_gh
    assert {line.state for line in check_project.installation(project.root)} == {"ok"}


# --------------------------------------------------------------------------- #
# The harness as a submodule
# --------------------------------------------------------------------------- #

AT_THE_COMMIT = "SPHarness/, at the commit the project records"
UPDATE = "git submodule update --init SPHarness"


@pytest.fixture
def harness(project: Checked) -> HarnessOrigin:
    """The checked project, its ``SPHarness/`` made a submodule. The script under test is this repository's."""
    project.put("SPHarness/tool.py", "1\n")
    project.sample.git("add", "-A")
    project.sample.git("commit", "-q", "-m", "the harness")
    return make_submodule(project.sample.root, project.root)


def test_what_is_wrong_with_a_submodule_is_said(project: Checked, harness: HarnessOrigin) -> None:
    # After a merge of the base, the recorded commit moved and the files did not. The index is what counts: a task that
    # moves the harness stages it.
    commit = harness.version({"tool.py": "2\n"})
    project.sample.git("update-index", "--cacheinfo", f"160000,{commit},SPHarness")
    ways = f"{AT_THE_COMMIT} — run: {UPDATE}, or git add SPHarness when this task moves the harness"
    fetched = ".gitmodules, no fetch of SPHarness/ with the project"
    said = project.said()
    assert said["missing"] == [ways] and fetched in said["ok"]
    project.sample.git("add", "SPHarness")

    # Without the line, a harness whose origin does not answer stops every fetch of the project.
    key = "submodule.SPHarness.fetchRecurseSubmodules"
    project.sample.git("config", "-f", ".gitmodules", "--unset", key)
    said = project.said()
    command = f"git config -f .gitmodules {key} false"
    assert said["missing"] == [f"{fetched} — run: {command}, then git add .gitmodules"] and AT_THE_COMMIT in said["ok"]

    project.put("SPHarness/.git", "gitdir: nowhere\n")
    [line] = [line for line in project.said()["missing"] if line.startswith(AT_THE_COMMIT)]
    assert "git rev-parse failed" in line
