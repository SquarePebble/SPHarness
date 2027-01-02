#!/usr/bin/env python3
"""Say what the project, and this machine, lack for the harness to work, and what to do about each thing.

It looks at the tree that holds it and changes nothing there, then at the two
commands that the harness needs on the machine, ``claude`` and ``gh``, each
installed and logged in, then at the labels on GitHub. One line for each
thing:

- ``ok: <thing>``
- ``missing: <thing> — <what to do>``
- ``skipped: <thing> — <why>``: it needs something that is missing, or an
  answer that did not come;
- ``note: <thing> — <what it means>``: a choice of the project, never a
  failure.

The last line is ``nothing is missing``, exit 0, or ``<n> missing``, exit 1.
A project's CI, where neither command is expected, calls
:func:`installation`, which says nothing of the machine.
What each thing is for, and how to write it, is in
``SPHarness/docs/install.md``. A file that is still its skeleton
(``skeletons.py``) is one ``missing:`` line, and nothing else is said of it.

It runs no test of the project, but it starts its ``verify.sh`` with a verb
that does not exist, which must do nothing and exit 2.

The issue forms and the agents need the harness's packages, which the launcher
gives: with no environment, it says so and starts nothing. Started directly on an
interpreter that lacks them, the script runs itself again on ``.sph/venv``
(``harness_env.reach``); with no environment the list is then whole all the same:
the environment is missing, and these two are skipped.

Usage::

    SPHarness/sph SPHarness/scripts/check_project.py
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

import bricks  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import skeletons  # type: ignore[import-not-found]
import sync_project  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import claude_cli  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

HARNESS = Path(__file__).resolve().parents[1]
REPO_ROOT = HARNESS.parent

SETTINGS = project_settings.SETTINGS_FILES[0]
METHOD_RULES = "SPHarness/docs/rules.md"
# The sections an agent is sent to, and the one that has no heading of the method's.
REQUIRED_SECTIONS = ("Lanes", "The quality gate", "Doc maintenance")
OWN_SECTION = "Product rules"
INTERVIEW = "SPHarness/docs/principles-interview.md"
# An item of the list of the principles: further from the margin, it belongs to the item above. Then what ends the
# paragraph that opens it, a blank line or a list under it, and the title in bold that opens that paragraph, up to the
# next ``**``.
PRINCIPLE = re.compile(r"^ {0,2}(\d+)[.)](?=\s)", re.MULTILINE)
PARAGRAPH_END = re.compile(r"\n[ \t]*(?:\n|(?:[-*+]|\d+[.)])\s)")
TITLE = re.compile(r"\*\*([^\s*](?:(?!\*\*).)*)(?<!\s)\*\*", re.DOTALL)
# Each entry file, and the line it must hold.
ENTRY_FILES = ((skeletons.AGENTS, "@SPHarness/docs/method.md"), ("CLAUDE.md", "@AGENTS.md"))
BRICKS_PAGE = "SPHarness/docs/project-scripts.md"
# The one file of the issue forms' directory that is no form.
CONFIG = "config.yml"
UNKNOWN_VERB = "no-such-verb"
# The bricks a project may go without, and what it then goes without.
OPTIONAL_BRICKS = {
    bricks.WORKTREE: "a new worktree takes nothing from the main checkout",
    bricks.AFTER_MERGE: "nothing is done after a merge",
    bricks.RELEASE: "a release is refused",
    bricks.RELEASE_DRY_RUN: "the dry run of a release says nothing of the release step",
}

OK, MISSING, SKIPPED, NOTE = "ok", "missing", "skipped", "note"


class Line(NamedTuple):
    """What is said of one thing."""

    state: str
    thing: str
    more: str = ""

    def __str__(self) -> str:
        return f"{self.state}: {self.thing}" + (f" — {self.more}" if self.more else "")


def _first_line(result: subprocess.CompletedProcess[str]) -> str:
    """The first line a failed command wrote on stderr: the cause, before what it advises or quotes."""
    return next(iter(result.stderr.strip().splitlines()), f"exit {result.returncode}")


def _text(path: Path) -> str:
    """The text of a page, whatever its bytes; nothing when it cannot be read."""
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def _still_skeleton(root: Path, path: str) -> Line | None:
    """The one line about ``path`` while it holds the mark of its skeleton."""
    if not skeletons.is_skeleton(_text(root / path)):
        return None
    return Line(MISSING, path, f'it is still the skeleton: write it, then delete its line "{skeletons.MARK} …"')


# --------------------------------------------------------------------------- #
# The settings and the pages
# --------------------------------------------------------------------------- #


def _settings(root: Path) -> list[Line]:
    """Every key the harness reads, each error once."""
    if not os.path.lexists(root / SETTINGS):
        return [Line(MISSING, SETTINGS, "write it, with at least project_prefix and paths")]
    skeleton = _still_skeleton(root, SETTINGS)
    if skeleton is not None:
        return [skeleton]
    errors: dict[str, None] = {}

    def read(getter: Callable[..., Any], *args: Any) -> Any:
        try:
            return getter(*args)
        except project_settings.SettingsError as exc:
            errors[str(exc).removeprefix(f"{root}{os.sep}")] = None
            return None

    names = read(lambda: task_names.names(main=root))
    paths = read(targets.paths, root)
    read(project_settings.load, root)
    read(project_settings.reviewer_api_key_helper, root)
    read(project_settings.epic_tasks_at_once, root)
    read(project_settings.epic_stronger_model, root)
    read(project_settings.epic_phases, root)
    read(project_settings.phase_context_limit, root)
    read(project_settings.epic_context_limit, root)
    read(project_settings.tests_in, root)
    read(project_settings.gate_runs_at_once, root)
    if names is None:
        read(project_settings.base_branch, root)
        read(project_settings.project_terms, root)
    else:
        read(task_base.setting, root, names)
        read(project_settings.project_terms, root, names.prefix_in)
    said = [Line(MISSING, *error.split(": ", 1)) for error in errors] or [Line(OK, SETTINGS)]
    if paths is not None and targets.ships_the_harness(paths):
        ships = (
            f"paths: shipped lists {targets.HARNESS_PLACE}, which makes the harness this project's product: only the "
            "harness's own repository has a reason to say so"
        )
        said.append(Line(NOTE, SETTINGS, ships))
    return said


def _pages(root: Path) -> list[Line]:
    what = f'write it: {METHOD_RULES}, "Sources of truth", says what it holds'
    return [
        (_still_skeleton(root, page) or Line(OK, page)) if (root / page).is_file() else Line(MISSING, page, what)
        for page in targets.REQUIRED_PAGES
    ]


def sections(text: str) -> list[tuple[str, str]]:
    """Each ``## `` heading of a page with the text under it, in order; a fenced block holds no heading."""
    parts = re.split(r"^## (.+)$", issue_links.without_fences(text), flags=re.MULTILINE)
    return [(parts[i].strip(), parts[i + 1]) for i in range(1, len(parts), 2)]


def _rules(root: Path) -> list[Line]:
    """The project's part of the rules: the sections an agent is sent to, and where each says it comes from."""
    thing = f"{targets.PROJECT_RULES}, its sections"
    if not (root / targets.PROJECT_RULES).is_file():
        return [Line(SKIPPED, thing, f"{targets.PROJECT_RULES} is missing")]
    if _still_skeleton(root, targets.PROJECT_RULES) is not None:
        return []
    method = {heading for heading, _ in sections(_text(HARNESS / "docs" / "rules.md"))}
    found = sections(_text(root / targets.PROJECT_RULES))
    counts = Counter(heading for heading, _ in found)

    def opening(heading: str) -> str:
        return f'[{METHOD_RULES}](../../{METHOD_RULES}) "{heading}"'

    problems = {
        heading: f"add it, opening on {opening(heading)}" for heading in REQUIRED_SECTIONS if heading not in counts
    }
    for heading, body in found:
        first = " ".join(body.strip().split("\n\n", 1)[0].split())
        if counts[heading] > 1:
            problems[heading] = "it is there twice: keep one"
        elif heading == OWN_SECTION:
            continue
        elif heading not in method:
            problems[heading] = f'{METHOD_RULES} has no such heading: use one of its own, or "{OWN_SECTION}"'
        elif opening(heading) not in first:
            problems[heading] = f"open it on {opening(heading)}"
    return [
        Line(MISSING, f'{targets.PROJECT_RULES}, section "{heading}"', what) for heading, what in problems.items()
    ] or [Line(OK, thing)]


def principles(text: str) -> list[tuple[str, str]]:
    """The number and the title of each item of the first numbered list of a page, up to the next heading; the title is
    empty when no text in bold opens the item. A fenced block holds no item."""
    text = issue_links.without_fences(text)
    first = PRINCIPLE.search(text)
    if first is None:
        return []
    parts = PRINCIPLE.split(re.split(r"^#{1,6}\s", text[first.start() :], maxsplit=1, flags=re.MULTILINE)[0])
    found = []
    for number, body in zip(parts[1::2], parts[2::2], strict=True):
        title = TITLE.match(PARAGRAPH_END.split(body, maxsplit=1)[0].strip())
        found.append((number, " ".join(title[1].split()) if title else ""))
    return found


def _principles(root: Path) -> list[Line]:
    """The form of the principles, which a reviewer names by their titles; nothing while the page itself is missing."""
    page, thing = root / targets.PRINCIPLES, f"{targets.PRINCIPLES}, its form"
    if not page.is_file() or _still_skeleton(root, targets.PRINCIPLES) is not None:
        return []
    how = f'write each principle as "1. **<Title>.** …", as {INTERVIEW}, "The form of the page", says'
    found = principles(_text(page))
    if not found:
        return [Line(MISSING, thing, f"it has no numbered list of principles: {how}")]
    untitled = [number for number, title in found if not title]
    if untitled:
        return [Line(MISSING, thing, f"no title in bold opens {', '.join(untitled)}: {how}")]
    given = {title for _, title in principles(skeletons.original(targets.PRINCIPLES))}
    unwritten = [number for number, title in found if title in given]
    if unwritten:
        what = f"put a principle of the project in its place, by the interview of {INTERVIEW}"
        return [Line(MISSING, thing, f"{', '.join(unwritten)} still has the title of the skeleton: {what}")]
    return [Line(OK, thing)]


def holds_line(text: str, wanted: str) -> bool:
    """Whether the text of an entry file holds the line ``wanted``, alone on its line and outside any fence."""
    return wanted in [line.rstrip() for line in issue_links.without_fences(text).splitlines()]


def same_text(root: Path) -> bool:
    """Whether the two entry files are files of their own with the same text, not empty, after their first line: the
    project keeps them identical, often by a check."""
    texts = []
    for name, _ in ENTRY_FILES:
        if (root / name).is_symlink() or not (root / name).is_file():
            return False
        texts.append("\n".join(_text(root / name).splitlines()[1:]).strip())
    return texts[0] == texts[1] != ""


def _entry_files(root: Path) -> Iterator[Line]:
    """Each holds its line; ``CLAUDE.md`` may hold more, which is said."""
    for name, wanted in ENTRY_FILES:
        text = _text(root / name)
        skeleton = _still_skeleton(root, name)
        if skeleton is not None:
            yield skeleton
            continue
        yield (
            Line(OK, name)
            if holds_line(text, wanted)
            else Line(MISSING, name, f"it must hold, on a line of its own: {wanted}")
        )
        if name == "CLAUDE.md" and any(line.strip() not in ("", wanted) for line in text.splitlines()):
            yield Line(
                NOTE,
                name,
                "it holds more than its line: instructions for every tool belong in AGENTS.md, only what is specific "
                "to Claude Code stays here",
            )


# --------------------------------------------------------------------------- #
# The bricks
# --------------------------------------------------------------------------- #


def _brick(root: Path, name: str) -> Line | None:
    """A brick that is there: ``bash`` can read it. ``None`` when it is not there."""
    brick = bricks.find(root, name)
    if brick is None:
        return None
    thing = f"{bricks.DIRECTORY}/{name}"
    try:
        result = subprocess.run(
            ["bash", "-n", str(brick)], capture_output=True, text=True, errors="replace", check=False
        )
    except OSError as exc:
        return Line(MISSING, thing, f"bash cannot be started ({exc})")
    return (
        Line(OK, thing)
        if result.returncode == 0
        else Line(MISSING, thing, f"bash cannot read it: {_first_line(result)}")
    )


def _bricks(root: Path) -> Iterator[Line]:
    verify, thing = _brick(root, bricks.VERIFY), skeletons.VERIFY
    skeleton = _still_skeleton(root, thing)
    if skeleton is not None:
        yield skeleton
    elif verify is None:
        yield Line(MISSING, thing, f"write it: {BRICKS_PAGE} says what it does")
    elif verify.state == MISSING:
        yield verify
    else:
        code = bricks.run(bricks.path(root, bricks.VERIFY), UNKNOWN_VERB, tree=root, capture=True).returncode
        what = f"an unknown verb must do nothing and exit 2 ({BRICKS_PAGE}), not {code}"
        yield verify if code == 2 else Line(MISSING, thing, what)
    for name, without in OPTIONAL_BRICKS.items():
        yield _brick(root, name) or Line(OK, f"{bricks.DIRECTORY}/{name}, absent: {without}")


# --------------------------------------------------------------------------- #
# What sync_project.py writes
# --------------------------------------------------------------------------- #

_TO_SYNC = {
    sync_project.MISSING: "",
    sync_project.DIFFERS: "it is not what the harness gives; ",
    sync_project.LEFT_OVER: "the harness no longer gives it; ",
}


class GitSilent(Exception):
    """Git cannot say what it ignores; the message says why."""


def ignored(root: Path, paths: list[str]) -> dict[str, str]:
    """The files of ``paths`` that git ignores in ``root``, each with the pattern that hides it and its place; a tracked
    file is never ignored. Raises :class:`GitSilent`."""
    try:
        result = utils.run(
            ["git", "-C", str(root), "check-ignore", "-v", "-z", "--stdin"], check=False, input="\0".join(paths)
        )
    except OSError as exc:
        raise GitSilent(f"git cannot be started ({exc})") from None
    if result.returncode not in (0, 1):
        raise GitSilent(f"git cannot say it: {_first_line(result)}")
    fields = result.stdout.split("\0")
    matches = zip(fields[0::4], fields[1::4], fields[2::4], fields[3::4], strict=False)
    return {
        path: f"{pattern} ({source}:{line})" for source, line, pattern, path in matches if not pattern.startswith("!")
    }


def _ignored(root: Path) -> list[Line]:
    """The files to commit that git ignores: missing for what the sync writes and the settings, a note for the others
    that the project writes. Git is asked for those apart: it answers nothing at all when one path is behind a link or
    inside a submodule, which asks nothing of the project."""
    needed = [*sync_project.written_paths(sync_project.INSTALL), SETTINGS]
    written = [*skeletons.PLACES, *(name for name, _ in ENTRY_FILES)]
    lines = []
    for state, paths in ((MISSING, needed), (NOTE, [path for path in dict.fromkeys(written) if path not in needed])):
        try:
            hidden = ignored(root, paths)
        except GitSilent as exc:
            return [*lines, Line(state, "what git ignores", str(exc))]
        lines += [
            Line(state, f"{path}, in git", f"git ignores it, by {by}: change that pattern")
            for path, by in hidden.items()
        ]
    return lines


def _installed(root: Path) -> list[Line]:
    found = sync_project.plan(root, sync_project.INSTALL)
    lines = [
        *(Line(MISSING, c.path, f"{_TO_SYNC[c.state]}run: {sync_project.COMMAND}") for c in found.changes),
        *(Line(MISSING, problem.path, problem.reason) for problem in found.problems),
        *_ignored(root),
    ]
    whole = [] if any(line.state == MISSING for line in lines) else [Line(OK, "what sync_project.py writes")]
    return [*whole, *lines]


def _submodule(root: Path) -> Iterator[Line]:
    """When ``SPHarness/`` is a submodule: whether its files are the ones that the project records, in its index,
    and whether the project fetches without it."""
    if not harness_submodule.is_submodule(root):
        return
    thing = f"{harness_submodule.NAME}/, at the commit the project records"
    try:
        what = harness_submodule.off_record(root)
    except harness_submodule.GitError as exc:
        what = str(exc)
    yield Line(MISSING, thing, what) if what else Line(OK, thing)
    thing = f".gitmodules, no fetch of {harness_submodule.NAME}/ with the project"
    what = harness_submodule.fetches_alone(root)
    yield Line(MISSING, thing, what) if what else Line(OK, thing)


# --------------------------------------------------------------------------- #
# What needs the harness's packages
# --------------------------------------------------------------------------- #

ENVIRONMENT = "the harness's environment (.sph/venv)"


def _environment(root: Path) -> Line:
    if harness_env.missing(root) is not None:
        return Line(MISSING, ENVIRONMENT, f"run: {harness_env.SETUP}")
    for package in harness_env.PACKAGES:
        try:
            importlib.import_module(package)
        except ImportError:
            return Line(MISSING, ENVIRONMENT, f"it lacks {package}; run: {harness_env.SETUP}")
    return Line(OK, ENVIRONMENT)


def _yaml(path: Path) -> tuple[Any, str]:
    """What the file holds, and why it cannot be read: one of the two is empty."""
    import yaml  # type: ignore[import-untyped]  # noqa: PLC0415 - the environment is checked first

    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")), ""
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return None, f"it cannot be read: {' '.join(str(exc).split())}"


def _lane_problem(form: Any, lane: str | None) -> str:
    """What is wrong with the labels of an issue form, whose lane is ``lane`` when the harness gives it."""
    given = form.get("labels") if isinstance(form, dict) else None
    # GitHub takes a list, or one string with commas.
    labels = [label.strip() for label in given.split(",")] if isinstance(given, str) else given
    labels = [label for label in labels if isinstance(label, str)] if isinstance(labels, list) else []
    if targets.validate_declaration(labels)[0] and lane in (None, targets.parse_axes(labels)["lane"]):
        return ""
    if lane is None:
        return "its labels must declare one lane: kind:bug or kind:feature, and target:product or target:factory"
    kind, target = lane.split("-")
    return f"its labels must declare its lane: kind:{kind} and target:{target}, and no other kind or target"


def _forms(root: Path) -> Iterator[Line]:
    """Every form that is there, the project's own too: an issue opened without its lane stops the setup of its task.
    A missing one is said by :func:`_installed`."""
    directory, pattern, where = sync_project.FORMS
    given = {path.name for path in (sync_project.INSTALL / directory).glob(pattern)}
    for path in sorted((root / where).glob("*")):
        if path.suffix not in (".yml", ".yaml") or path.name == CONFIG:
            continue
        form, problem = _yaml(path)
        problem = problem or _lane_problem(form, path.stem if path.name in given else None)
        yield Line(MISSING if problem else OK, f"{where}/{path.name}", problem)


def _config(root: Path) -> Path:
    return root / sync_project.FORMS[2] / CONFIG


def _blank_issues(root: Path) -> Iterator[Line]:
    """Whether they are on; a missing file is said by :func:`_installed`."""
    path = _config(root)
    if not path.exists():
        return
    config, problem = _yaml(path)
    if problem:
        yield Line(NOTE, "blank issues", f"{path.name}: {problem}")
    elif isinstance(config, dict) and config.get("blank_issues_enabled") is False:
        yield Line(OK, "blank issues, off")
    else:
        yield Line(
            NOTE, "blank issues", "they are on: an issue opened so has no lane, and the setup of its task asks for it"
        )


def _agents(root: Path) -> Line:
    """The render of the agents, with no task, in a directory of its own."""
    import render_agents  # type: ignore[import-not-found]  # noqa: PLC0415 - the environment is checked first

    try:
        context = render_agents.build_render_context(root, bound=False, fetch=False)
        with tempfile.TemporaryDirectory(prefix="sph-agents-") as directory:
            render_agents.render_all(root, context=context, out_root=directory)
    except render_agents.RenderError as exc:
        return Line(MISSING, "the agents", f"they cannot be rendered: {exc}")
    return Line(OK, "the agents")


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def installation(root: Path) -> Iterator[Line]:
    """What the tree ``root`` holds and lacks: all but the commands of the machine, and the labels, which GitHub
    holds."""
    settings, pages, environment = _settings(root), _pages(root), _environment(root)
    yield from settings
    yield from pages
    yield from _rules(root)
    yield from _principles(root)
    yield from _entry_files(root)
    yield from _bricks(root)
    yield from _installed(root)
    yield from _submodule(root)
    if environment.state == MISSING:
        yield Line(SKIPPED, "the labels of the issue forms", f"{ENVIRONMENT} is missing")
        if _config(root).exists():
            yield Line(SKIPPED, "blank issues", f"{ENVIRONMENT} is missing")
    else:
        yield from _forms(root)
        yield from _blank_issues(root)
    yield environment
    lacking = [line.thing for line in (*settings, *pages, environment) if line.state == MISSING]
    yield Line(SKIPPED, "the agents", f"missing: {', '.join(lacking)}") if lacking else _agents(root)


CLAUDE, GH, LABELS = "the claude command", "gh", "the labels of the lanes on GitHub"


def claude() -> Line:
    """The ``claude`` command of this machine."""
    found = claude_cli.readiness()
    if found.unread:
        return Line(SKIPPED, CLAUDE, found.unread)
    if found.why:
        missing = found.why == claude_cli.MISSING
        return Line(MISSING, CLAUDE, found.to_do if missing else f"it is {found.why}; {found.to_do}")
    return Line(OK, f"{CLAUDE}, logged in")


def github(root: Path) -> list[Line]:
    """The ``gh`` of this machine, and the labels that declare a lane, in the repository on GitHub: one call says both.
    Nothing is said of a ``gh`` that fails for another reason than its login."""
    try:
        result = utils.run_gh(
            ["label", "list", "--json", "name", "--limit", "1000"], check=False, cwd=str(root), stdin=subprocess.DEVNULL
        )
    except OSError:
        install = "install it: brew install gh, or https://cli.github.com — then run: gh auth login"
        return [Line(MISSING, GH, install), Line(SKIPPED, LABELS, "gh is missing")]
    if utils.gh_logged_out(result):
        login = "it is not logged in; run: gh auth login"
        return [Line(MISSING, GH, login), Line(SKIPPED, LABELS, "gh is not logged in")]
    if result.returncode != 0:
        return [Line(SKIPPED, LABELS, _first_line(result))]
    try:
        there = {label["name"] for label in json.loads(result.stdout)}
    except (ValueError, TypeError, KeyError) as exc:
        return [Line(SKIPPED, LABELS, f"gh gave no answer that can be read ({exc})")]
    return [
        Line(OK, f"{GH}, logged in"),
        *(
            Line(OK, f"label {name}")
            if name in there
            else Line(MISSING, f"label {name}", f"run: gh label create {name}")
            for name in targets.LANE_LABELS
        ),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check_project.py", description="Say what this project, and this machine, lack for the harness to work."
    )
    parser.parse_args(argv)
    missing = 0
    for lines in (installation(REPO_ROOT), [claude()], github(REPO_ROOT)):
        for line in lines:
            print(line)
            missing += line.state == MISSING
    print(f"{missing} missing" if missing else "nothing is missing")
    return 1 if missing else 0


if __name__ == "__main__":
    harness_env.warn_outside()
    for needed in harness_env.PACKAGES:
        harness_env.reach(needed)
    sys.exit(main())
