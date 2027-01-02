#!/usr/bin/env python3
"""Move a project to a published version of the harness, held as a submodule.

Usage::

    SPHarness/sph SPHarness/scripts/update_harness.py start [--tag release-vYYYY.MM.DD.N] [--rollback] [--replace-open N]
    <main checkout>/SPHarness/sph <main checkout>/SPHarness/scripts/update_harness.py steps
    <main checkout>/SPHarness/sph <main checkout>/SPHarness/scripts/update_harness.py move
    <main checkout>/SPHarness/sph <main checkout>/SPHarness/scripts/update_harness.py sync
    <main checkout>/SPHarness/sph <main checkout>/SPHarness/scripts/update_harness.py handoff (--notes | --failure-file <path>)

Each verb acts on the tree it is run in, wherever the script lies: ``start`` on the main checkout, the four others in
the worktree of the move's task. The session of that task runs them from the main checkout's harness: ``move`` changes
the worktree's, and an older version may not have this script. What the person who moves a project sees and is asked is
in ``SPHarness/docs/install.md``, "Move to another version".

**The newer version leads.** The project is where the harness is the older one: a defect fixed in the move then serves
the very move that brings the fix, and a version can add a step to its own move. A rollback is led by the version in
place: the older one may have a defect that was fixed since, or lack this script. A version that predates this rule
leads its own next move. The main checkout's script is the only one that is called, and it passes each call on when
the version in place there (``HEAD`` of the main checkout's ``SPHarness/``) comes before the version asked for in the
harness's history (:func:`_leader`): that version's own script then answers, with the same arguments, standard input,
output, exit code and current directory. The version asked for is, for ``start``, ``--tag``, else the newest one; for
any other verb, one that this version does not know included, the tag that the issue of the worktree's task names. In
every other case this script answers: an older version asked for, the same one, a tag that is not published, an issue
that names none, a place where the verb does not run. A script run from anywhere else, the one passed to included,
passes nothing on. These two commits alone say who leads, not the base's: on a main checkout behind its base, a version
between the two leads, though ``start`` calls that move a rollback. So this version decides three things only: the version asked for, who leads, and the refusals below.

- *What is run*: the commit that the harness's origin publishes under the tag, extracted from git, never the files of a
  checkout, which an agent could have edited; in a temporary directory outside the project, removed when the call ends.
  Nothing is kept between two calls.
- *When it fails*, exit 2 and nothing filed, set up or changed, ``{"status": "error", "message"}`` for ``start`` and
  ``{"error", "detail"}`` for the others: the origin or GitHub does not answer, the extraction fails, or that version
  needs a newer Python and the environment for it cannot be built. This version never leads in its place.
- *What it runs on*: the harness's interpreter of the main checkout, by which a move starts every script, whatever runs
  this one; without that environment, the one that runs this script. When it is too old for that version, the
  environment is built again first, for that version, on the harness's own Python (``harness_env.build``), which then serves the
  version in place as well.

**What each later version keeps**, for the older ones that call it (``test_what_an_older_version_calls_is_there``):

- this script's place, ``scripts/update_harness.py``, and the files from which the version in place builds the environment
  for it: ``scripts/.python-version``, ``scripts/requirements.txt`` and ``scripts/requirements-lint.txt``;
- ``start`` with ``--tag``, ``--rollback`` and ``--replace-open``, and its statuses, which the older command reads;
- ``steps``, and the line ``Harness version:`` of the issue;
- the steps rely, in the older prompt that runs them, only on the title **Waiting for the user.** and its point 4, on
  the tools ``Bash``, ``Read``, ``Agent`` and ``AskUserQuestion``, and on the agent ``sph-finish-task``; and, before
  ``move``, on ``context.py`` with its fields ``issue`` and ``pr_number``, and ``pr_lookup``, which an older version may
  lack: the steps then say nothing with it;
- it runs from any directory, with the standard library and the ``jinja2`` of the environment in place, on a project
  that has not adapted to it yet: until ``sync``, it needs no page and no setting that its upgrade notes ask for;
- it calls the ``setup_task.py`` and the ``abandon_task.py`` in place, or, when that version has none, its
  ``finish_task.py``, and gives the command of the ``next_step.py`` in
  place ("Pick it up"), with the options that it uses today, and no other. The version asked for could refuse a project
  that lacks what its own upgrade notes ask for, before showing them. ``/sph-finish-task`` and ``/sph-abandon-task``,
  typed in the worktree, run that worktree's own script, as in every task: the version moved to's, once ``move`` has run.

The version a project is at is the commit that ``origin/<base>`` records for ``SPHarness``, never the index nor the
files: the main checkout may be behind the base, and the index holds the new commit once ``move`` has staged it. A
version is shown as the ``VERSION`` file of its commit, else its ``release-v*`` tag, else its short commit.

**start**, on the main checkout. One JSON object, always with ``status`` and ``message``, the text to show as it is:

- ``started`` (exit 0): the task is set up (``setup_task.py --new``, the lane ``feature`` × ``factory``, the next phase
  ``update-harness``, the short name ``harness <YYYY.MM.DD.N>``) and its session started; with ``from``, ``to``,
  ``issue`` and ``setup``, the JSON of the setup. The issue is titled ``Move the harness to <version>`` (``Roll the
  harness back to <version>``), and its body holds the line ``Harness version: <tag>``, which the other verbs read;
- ``current`` (exit 0): the base already records that version;
- ``unknown`` (exit 1): the tag is not a ``release-v*`` tag of the harness's origin;
- ``rollback`` (exit 0): the version is older than the one recorded and ``--rollback`` is not given; ``from`` and
  ``to`` name both, for the question that asks;
- ``not-submodule`` (exit 1): the harness is plain files;
- ``open-move`` (exit 0): a move is still open, an open issue of the lane of a move (``kind:feature``,
  ``target:factory``) whose body holds the line ``Harness version:`` outside a code fence; with ``issue`` and
  ``answers``, a list of ``{"label", "run"}``: pick it up, its session started again, or its setup run again when it has
  no worktree; or abandon it and start this one. ``--replace-open N`` abandons that move first: its PR closed unmerged
  when one is open, its worktree and its branches removed by ``abandon_task.py --agreed --keep-issue``, or, when the
  version in place has none, by its ``finish_task.py --discard-local-work``, N closed as not planned. It abandons
  nothing when ``claude`` is missing or not logged in, which the setup would refuse: ``error``. When that script
  asks something, about commits that nothing else keeps for instance, the answer is ``error``, with
  its JSON under ``finish``: the session asks its question, runs the answer, then the same ``start`` again. On a no, N
  stays open, its PR already closed;
- ``error`` (exit 2): the harness's origin does not answer, a commit cannot be found, the settings cannot be used,
  or the setup failed (its JSON under ``setup``; when it had filed the issue, ``message`` gives the command that sets
  that issue up again);
- ``wrong-place`` (exit 2): run outside the main checkout.

Without ``--tag``, the newest ``release-v*`` tag of the harness's origin. ``wrong-place`` and ``not-submodule`` are
checked before any fetch, ``open-move`` once the version is known to need a move and a rollback is confirmed. Nothing
is filed nor set up but on ``started``.

**steps**, in the task's worktree: prints, as text, what the move's agent does (``agent_templates/_move_steps.md.j2``
of the version that runs), exit 0; an error is the JSON of the other verbs, with their exit codes. The commands that the
steps give run the main checkout's script; but steps that the worktree's own script printed give that one: a move that
a version with no ``steps`` started is picked up that way after ``move``.

**move**, in the task's worktree: reads the tag from the issue, fetches it in ``SPHarness/``, checks it out and stages
``SPHarness``. JSON ``from``, ``to``, ``notes`` (the sections of the new ``docs/upgrade-notes.md`` whose title the old
one lacks, each ``{"title", "text"}``) and ``moved`` (false when it was already there: a rerun changes nothing). It also
writes the rights of this script and of ``abandon_task.py`` in the worktree's ``.claude/settings.local.json``, which git
ignores, when the project's settings lack them: the worktree's own script abandons the move when the version in place has
none. They serve a script called from the worktree's root alone: no right covers the main checkout's, by its whole path,
which auto mode judges and another mode asks for. Exit 0; 1 the issue holds no such line or the tag is gone; 2 git or ``gh`` failed.

**sync**, in the task's worktree: when ``SPHarness/`` holds exactly the commit that the origin publishes under the
issue's tag, with nothing that ``git status`` reports in it, runs ``harness_env.py --setup``, ``sync_project.py`` and
``check_project.py`` of the worktree's ``SPHarness/``, in that order, the first that fails ending the run. JSON
``steps`` (one ``{"name", "exit", "output"}`` per step run) and ``ok``; when every step passed, also ``summary``
(the Markdown for ``create_pr.py --summary``), ``from``, ``to``, ``notes``, ``files`` (the paths outside
``SPHarness/`` that differ from the base, committed or not), ``rights`` (``{"added", "removed"}``, the entries of
``permissions`` of ``.claude/settings.json``) and ``settings`` (its other keys that changed). Exit 0 every step
passed; 1 a step failed, or ``refused`` (why ``SPHarness/`` is not the published tag untouched; no step run); 2 git
failed. The summary comes out of this verb, not of one run after it: a rollback to a version without this script
removes its right.

**handoff**, in the task's worktree: files an issue of the project for the work the move cannot do, labelled
``kind:feature`` and ``target:factory``, titled as the move's with ``and adapt`` at the end, a sub-issue of the move's
issue, its body saying how to make the move by hand (``--notes``: it holds the upgrade notes, computed as ``move`` does;
``--failure-file``: the text of the file, or of the standard input for ``-``, its start cut past :data:`FAILURE_LIMIT`
characters), or takes the one an earlier run filed (``issue_links.filed_already``), linked when it is not yet; then
closes the move's PR when one is open and the move's issue as not planned, with a comment naming the new one. The new
issue's body never holds a line ``Harness version:``. JSON ``issue``, ``url`` and ``finish``, the command that removes
the worktree. Exit 0; 1 the tag is gone; 2 ``gh`` or git failed — when the filing failed, nothing is closed.

The two install commands, ``sync_project.py`` and ``check_project.py``, have no right of their own: an agent could
edit the original of the rights, then widen its own. ``sync`` runs them on the files that the harness's maintainer
published, and on those alone (``SPHarness/docs/install.md``, "Why no right for these three commands").
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NamedTuple, NoReturn

import create_issue  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from harness_submodule import GitError, answer  # type: ignore[import-not-found]
from launchers import claude_cli  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    VERSION_FORM,
    GhFailed,
    IssueReadError,
    atomic_write,
    close_prs,
    git_in,
    last_line,
    output_json,
    private_mode,
    read_issue,
    run_gh,
    worktree_of_branch,
)

HERE = Path(__file__).resolve().parent
NAME = harness_submodule.NAME
PHASE = "update-harness"
LABELS = ["kind:feature", "target:factory"]
LINE = "Harness version:"
TAG = re.compile(rf"release-v{VERSION_FORM}")
# The line of an issue's body that names the version a move goes to: a move's issue holds it, and no other issue. A
# body edited on GitHub's page ends its lines with "\r\n".
_LINE_RE = re.compile(rf"^{re.escape(LINE)}[ \t]*(\S+)[ \t\r]*$", re.MULTILINE)
NOTES = "docs/upgrade-notes.md"
SETTINGS = ".claude/settings.json"
LOCAL_SETTINGS = ".claude/settings.local.json"
INSTALL_PAGE = "SPHarness/docs/install.md"
HAND_STEPS = f'{INSTALL_PAGE}, "The harness as a submodule", "Move to another version"'
REPLACE = f'{INSTALL_PAGE}, "Replace the directory by the submodule"'
_SHORT = 10
# The longest failure text a hand-off's issue holds, with room for the rest of the body under GitHub's limit.
FAILURE_LIMIT = 60000


class Failed(Exception):
    """A verb stops: what it prints, and its exit code."""

    def __init__(self, data: dict[str, Any], code: int) -> None:
        super().__init__(data.get("message") or data.get("error"))
        self.data, self.code = data, code


def _stop(status: str, message: str, code: int, **extra: Any) -> NoReturn:
    raise Failed({"status": status, "message": message, **extra}, code)


def _error(error: str, detail: str, code: int = 2, **extra: Any) -> NoReturn:
    raise Failed({"error": error, "detail": detail, **extra}, code)


# --------------------------------------------------------------------------- #
# Git, and the versions
# --------------------------------------------------------------------------- #


def _toplevel() -> Path:
    """The tree of the current directory; raises :class:`GitError` outside a repository."""
    return Path(answer(Path.cwd(), "rev-parse", "--show-toplevel", what="this directory").strip()).resolve()


def _key(tag: str) -> tuple[int, ...]:
    match = TAG.fullmatch(tag)
    assert match is not None
    return tuple(int(part) for part in match.groups())


def published(inside: Path) -> dict[str, str]:
    """Every ``release-v*`` tag of the origin of the submodule ``inside``, with its commit; raises
    :class:`GitError` when the origin does not answer."""
    out = answer(inside, "ls-remote", "--tags", "origin", "refs/tags/release-v*", what="the harness's origin")
    tags: dict[str, str] = {}
    for line in out.splitlines():
        commit, _, ref = line.partition("\t")
        name = ref.removeprefix("refs/tags/")
        peeled = name.endswith("^{}")
        name = name.removesuffix("^{}")
        if TAG.fullmatch(name) and (peeled or name not in tags):
            tags[name] = commit
    return tags


def _fetch_tag(inside: Path, tag: str) -> None:
    answer(inside, "fetch", "-q", "--no-tags", "origin", f"+refs/tags/{tag}:refs/tags/{tag}", what=f"the tag {tag}")


def _have(inside: Path, commit: str) -> bool:
    return git_in(inside, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def _ensure(inside: Path, commit: str) -> None:
    """``commit``, its full hash, in the submodule ``inside``, fetched from its origin when it is not there; raises
    :class:`GitError` when git cannot find it. It is asked for by itself: a copy may follow one branch alone, its history
    cut."""
    if _have(inside, commit):
        return
    git_in(inside, "fetch", "-q", "--no-recurse-submodules", "origin", commit)
    if not _have(inside, commit):
        raise GitError(f"the commit {commit[:_SHORT]} of the harness cannot be found, even on its origin")


def _older(inside: Path, commit: str, than: str) -> bool:
    """Whether ``commit`` comes before ``than`` in the harness's history: a move to it is a rollback. Raises
    :class:`GitError` when git cannot tell.

    In a shallow copy, git sees no parent past the cut: its "no" may only mean that the link between the two is not
    there. The rest of the history is then fetched, and git asked again. A "yes" is always right."""
    if commit == than:
        return False

    def linked() -> bool:
        told = git_in(inside, "merge-base", "--is-ancestor", commit, than)
        if told.returncode not in (0, 1):
            raise GitError(f"the versions of the harness cannot be compared: {last_line(told)}")
        return told.returncode == 0

    if linked():
        return True
    if answer(inside, "rev-parse", "--is-shallow-repository").strip() != "true":
        return False
    what = "the history of the harness, needed to compare its versions"
    answer(inside, "fetch", "-q", "--no-tags", "--no-recurse-submodules", "--unshallow", "origin", what=what)
    return linked()


def version(inside: Path, commit: str, tags: dict[str, str] | None = None) -> str:
    """How ``commit`` is shown: its ``VERSION`` file, else its ``release-v*`` tag, else its short commit."""
    shown = git_in(inside, "show", f"{commit}:VERSION")
    if shown.returncode == 0 and shown.stdout.strip():
        return shown.stdout.strip().splitlines()[0]
    named = sorted((tag for tag, at in (tags or {}).items() if at == commit), key=_key)
    return named[-1] if named else commit[:_SHORT]


def _point(inside: Path, commit: str, tags: dict[str, str] | None = None, tag: str | None = None) -> dict[str, str]:
    point = {"version": version(inside, commit, tags), "commit": commit}
    return {**point, "tag": tag} if tag is not None else point


def _move_words(rollback: bool) -> str:
    return "Roll the harness back to" if rollback else "Move the harness to"


# --------------------------------------------------------------------------- #
# The upgrade notes
# --------------------------------------------------------------------------- #


def _page(inside: Path, commit: str) -> str:
    shown = git_in(inside, "show", f"{commit}:{NOTES}")
    return shown.stdout if shown.returncode == 0 else ""


def new_notes(inside: Path, old: str, new: str) -> list[dict[str, str]]:
    """The sections of the notes page at ``new`` whose title the page at ``old`` lacks: a missing page holds none."""
    before = {part["title"] for part in issue_links.sections(_page(inside, old))}
    return [part for part in issue_links.sections(_page(inside, new)) if part["title"] not in before]


# --------------------------------------------------------------------------- #
# The task
# --------------------------------------------------------------------------- #


def body_of(tag: str, rollback: bool, version_shown: str) -> str:
    """The body of a move's issue: what it is, and the line the other verbs read."""
    what = "rolls the harness back to" if rollback else "moves the harness to"
    return (
        f"This task {what} the published version {version_shown}, as `/sph-update-harness` set it up: its session "
        "moves the submodule, rebuilds, syncs, checks and opens the pull request.\n\n"
        f"{LINE} {tag}\n"
    )


def tag_of(body: str) -> str | None:
    """The tag that the line ``Harness version:`` of ``body`` names; ``None`` when there is no such line."""
    match = _LINE_RE.search(body)
    return match.group(1) if match else None


def _published_form(body: str) -> str | None:
    """:func:`tag_of`, when it is written as the tag of a version."""
    tag = tag_of(body)
    return tag if tag is not None and TAG.fullmatch(tag) else None


class Place(NamedTuple):
    """The worktree of a task, where every verb but ``start`` runs."""

    tree: Path
    main: Path
    names: Any
    branch: str
    issue: int


def _place() -> Place:
    """The task's worktree of the current directory; stops when it is not one."""
    try:
        tree = _toplevel()
    except GitError as exc:
        _error("not in a task's worktree", str(exc))
    main = project_settings.main_checkout_of(tree)
    if main is None or main == tree:
        _error(
            "not in a task's worktree",
            f"{tree} is the main checkout: this verb runs in the worktree of a move, set up by /sph-update-harness",
        )
    try:
        names = task_names.names(tree)
    except project_settings.SettingsError as exc:
        _error("bad project settings", str(exc))
    branch = answer(tree, "branch", "--show-current", what="the task's branch").strip()
    issue = names.issue_from_branch(branch) if branch else None
    if issue is None:
        _error("not in a task's worktree", f"the branch {branch or '(none)'} of {tree} is no task's")
    return Place(tree, main, names, branch, issue)


def _read_issue(issue: int, fields: str) -> dict[str, Any]:
    """The ``fields`` of the task's issue; stops when GitHub does not give them."""
    try:
        data: dict[str, Any] = read_issue(issue, fields)
    except IssueReadError as exc:
        _error(exc.error, exc.detail)
    return data


@dataclass
class Task:
    """The move's task, read from the worktree it is run in."""

    tree: Path
    main: Path
    inside: Path
    issue: int
    title: str
    state: str
    tag: str
    base: str
    branch: str


def _task() -> Task:
    """The task of the worktree this verb runs in, and its tag; stops when it is not one, or its issue names none."""
    tree, main, names, branch, issue = _place()
    try:
        setting = task_base.setting(main, names)
    except project_settings.SettingsError as exc:
        _error("bad project settings", str(exc))
    data = _read_issue(issue, "body,labels,title,state")
    try:
        base = task_base.of_task(data["labels"], setting, names)
    except task_base.TaskBaseError as exc:
        _error("the task's base is unknown", f"#{issue}: {exc}")
    tag = _published_form(data["body"])
    if tag is None:
        _error("no version to move to", f"the body of #{issue} holds no line `{LINE} release-vYYYY.MM.DD.N`", 1)
    if harness_submodule.recorded(tree) is None or harness_submodule.is_empty(tree):
        _error("no submodule", f"{tree / NAME} is no filled submodule: run git submodule update --init {NAME} there")
    return Task(tree, main, tree / NAME, issue, data["title"], data["state"], tag, base, branch)


def _base_commit(task: Task) -> str:
    """The commit that ``origin/<base>`` records, after a fetch of the project's base."""
    answer(task.tree, "fetch", "-q", "--no-recurse-submodules", "origin", task.base, what="the project's base")
    recorded = harness_submodule.recorded(task.tree, f"origin/{task.base}")
    if recorded is None:
        raise GitError(f"origin/{task.base} records no submodule {NAME}")
    _ensure(task.inside, recorded)
    return recorded


def _tag_commit(task: Task) -> str:
    """The commit that the origin publishes under the task's tag, fetched; exit 1 when the tag is gone."""
    commit = published(task.inside).get(task.tag)
    if commit is None:
        _error("the tag is gone", f"the harness's origin has no tag {task.tag} any more", 1)
    _fetch_tag(task.inside, task.tag)
    return commit


# --------------------------------------------------------------------------- #
# Who leads the move
# --------------------------------------------------------------------------- #


def _asked_tag(argv: list[str]) -> str | None:
    """The ``--tag`` of ``start``, among arguments that the version asked for may be alone to know."""
    parser = argparse.ArgumentParser(prog="update_harness.py start", add_help=False)
    parser.add_argument("--tag", default=None)
    tag: str | None = parser.parse_known_args(argv)[0].tag
    return tag


def _leader(argv: list[str]) -> tuple[Path, str] | None:
    """The main checkout's harness and the commit of the version asked for, when it is the newer of the two and so
    leads this call; ``None`` when this script does. Raises :class:`GitError` when the origin does not answer."""
    if not argv or argv[0].startswith("-"):
        return None
    starts = argv[0] == "start"
    try:
        tree = _toplevel()
    except GitError:
        return None
    main = project_settings.main_checkout_of(tree)
    if main is None or main / NAME / "scripts" != HERE:
        return None
    if starts != (tree == main) or not harness_submodule.is_submodule(main):
        return None
    if starts:
        tag = _asked_tag(argv[1:])
    else:
        try:
            place = _place()
        except Failed:
            return None  # the verb says it
        tag = _published_form(_read_issue(place.issue, "body")["body"])
        if tag is None:
            return None
    inside = main / NAME
    tags = published(inside)
    if tag is None and tags:
        tag = max(tags, key=_key)
    if tag is None or tag not in tags:
        return None
    if not _have(inside, tags[tag]):
        _fetch_tag(inside, tag)
    installed = harness_submodule.checked_out(main)
    return (inside, tags[tag]) if installed is not None and _older(inside, installed, tags[tag]) else None


def _python(main: Path) -> list[str]:
    """What starts each script of a move: the harness's interpreter of the main checkout, whichever version the script is
    of, for that one may have no environment beside it; isolated from the project."""
    return [harness_env.running(main), *harness_env.OPTIONS]


def _pass_on(inside: Path, commit: str, argv: list[str]) -> int:
    """Run the call with the script of ``commit``, extracted from the harness ``inside`` for this call alone; its exit
    code. Builds the environment again first when that version needs a newer Python. Stops, nothing run, when that version
    cannot be extracted or its environment cannot be built."""
    with tempfile.TemporaryDirectory(prefix="sph-move-") as directory:
        archive, harness = Path(directory) / "harness.tar", Path(directory) / NAME
        try:
            what = "the version to move to"
            answer(inside, "archive", "--format=tar", f"--output={archive}", commit, what=what)
            with tarfile.open(archive) as files:
                files.extractall(harness, filter="data")
            too_old = harness_env.running_too_old(inside.parent, harness / "scripts" / ".python-version")
        except (OSError, tarfile.TarError, ValueError) as exc:
            raise Failed(_failure_of(argv[0], "the version to move to could not be prepared", str(exc)), 2) from exc
        problem = harness_env.build(inside.parent, harness=harness) if too_old else None
        if problem is not None:
            why = f"its environment could not be built: {problem}. Then run the move again"
            raise Failed(_failure_of(argv[0], "the version to move to cannot run", why), 2)
        script = harness / "scripts" / Path(__file__).name
        return subprocess.run([*_python(inside.parent), str(script), *argv], check=False).returncode


def _failure_of(verb: str, error: str, detail: str) -> dict[str, Any]:
    """The JSON of an error of ``verb``, in its own form."""
    if verb == "start":
        return {"status": "error", "message": f"{error}: {detail}"}
    return {"error": error, "detail": detail}


# --------------------------------------------------------------------------- #
# start
# --------------------------------------------------------------------------- #


def _is_move(issue: dict[str, Any]) -> bool:
    """Whether an open issue is a move's: the lane of a move, and the line outside a code fence. An issue that quotes
    a move's body, a report of a failed move say, is none."""
    labels = {label.get("name") for label in issue.get("labels") or []}
    return set(LABELS) <= labels and tag_of(issue_links.without_fences(issue.get("body") or "")) is not None


def _open_moves() -> list[dict[str, Any]]:
    """The open issues of the moves, lowest first."""
    result = run_gh(
        ["issue", "list", "--state", "open", "--limit", "1000", "--json", "number,title,body,labels"],
        check=False,
    )
    if result.returncode != 0:
        _stop("error", f"the open issues could not be read: {last_line(result)}", 2)
    try:
        moves = [issue for issue in json.loads(result.stdout) if _is_move(issue)]
        return sorted(moves, key=lambda issue: int(issue["number"]))
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        _stop("error", f"the open issues could not be read: {exc}", 2)


def _short_name(tag: str) -> str:
    return f"harness {tag.removeprefix('release-v')}" if TAG.fullmatch(tag) else "harness move"


def _setup_again(issue: int, tag: str) -> str:
    return shlex.join(
        harness_env.launched(
            "SPHarness/scripts/setup_task.py", str(issue), "--short-name", _short_name(tag), "--next-cmd", PHASE
        )
    )


def _answers(main: Path, move: dict[str, Any], names: Any, args: argparse.Namespace) -> list[dict[str, str]]:
    """The two ways forward of an open move: pick it up, or abandon it and start this one."""
    number = int(move["number"])
    worktree = worktree_of_branch(names.branch(number), main)
    if worktree is not None and worktree.is_dir():
        pick = shlex.join(
            harness_env.launched(
                "SPHarness/scripts/next_step.py",
                "--next-cmd",
                PHASE,
                "--work-dir",
                str(worktree),
                "--issue",
                str(number),
                "--title",
                str(move["title"]),
                "--launch",
            )
        )
    else:
        pick = _setup_again(number, tag_of(move["body"]) or "")
    again = harness_env.launched("SPHarness/scripts/update_harness.py", "start")
    again += [*(["--tag", args.tag] if args.tag else []), *(["--rollback"] if args.rollback else [])]
    again += ["--replace-open", str(number)]
    return [
        {"label": "Pick it up", "run": pick},
        {"label": "Abandon it and start this one", "run": shlex.join(again)},
    ]


def _in_place(main: Path, script: str) -> Path:
    """The ``script`` of the version in place in the main checkout, whichever version leads: the one asked for could
    refuse a project that lacks what its own upgrade notes ask for, before the user sees them."""
    return main / NAME / "scripts" / script


def _removal(main: Path, worktree: Path, closed_pr: bool) -> list[str]:
    """What removes the ``worktree`` of an abandoned move and its branches, its PR and its issue being this script's to
    close: the script of the version in place and its arguments. A version that has no ``abandon_task.py`` does it with
    its ``finish_task.py``, which then still abandons; ``closed_pr`` is for that one."""
    script = _in_place(main, "abandon_task.py")
    if script.is_file():
        return [str(script), "--work-dir", str(worktree), "--agreed", "--keep-issue"]
    older = [str(_in_place(main, "finish_task.py")), "--work-dir", str(worktree), "--discard-local-work"]
    return [*older, *(["--cleanup-closed-pr"] if closed_pr else [])]


def _replace(main: Path, number: int, names: Any) -> None:
    """Abandon the move ``number``: its PR closed unmerged, its worktree removed, the issue closed as not planned."""
    branch = names.branch(number)
    try:
        closed_pr = close_prs(branch, "Abandoned for a new move.")
    except GhFailed as exc:
        _stop("error", f"#{number}: {exc}", 2)
    worktree = worktree_of_branch(branch, main)
    if worktree is not None and worktree.is_dir():
        remove = [*_python(main), *_removal(main, worktree, closed_pr)]
        ran = subprocess.run(remove, cwd=str(main), capture_output=True, text=True, check=False)
        try:
            done = json.loads(ran.stdout)
        except ValueError:
            done = {"status": "error", "message": (ran.stdout + ran.stderr).strip()}
        if done.get("status") != "done":
            _stop("error", f"the worktree of #{number} could not be removed: {done.get('message')}", 2, finish=done)
    closed = run_gh(
        ["issue", "close", str(number), "--reason", "not planned", "--comment", "Abandoned for a new move."],
        check=False,
    )
    if closed.returncode != 0:
        _stop("error", f"#{number} could not be closed: {last_line(closed)}", 2)


def _setup(main: Path, title: str, body: str, tag: str) -> dict[str, Any]:
    """``setup_task.py --new`` for the move: its JSON; stops with ``error`` when it fails."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as handle:
        handle.write(body)
    try:
        command = [*_python(main), str(_in_place(main, "setup_task.py")), "--new", "--title", title]
        command += ["--body-file", handle.name, "--labels", ",".join(LABELS)]
        command += ["--short-name", _short_name(tag), "--next-cmd", PHASE]
        ran = subprocess.run(command, cwd=str(main), capture_output=True, text=True, check=False)
    finally:
        Path(handle.name).unlink(missing_ok=True)
    try:
        setup = json.loads(ran.stdout)
    except ValueError:
        setup = {"error": "the setup printed no JSON", "detail": (ran.stdout + ran.stderr).strip()}
    if ran.returncode == 0 and "error" not in setup:
        return setup
    why = f"the setup failed: {setup.get('error') or setup.get('stop')}: {setup.get('detail') or setup.get('message')}"
    filed = setup.get("filed_issue")
    if filed is not None:
        why += f"\nIssue #{filed} is filed: once the cause is fixed, set it up again with: {_setup_again(filed, tag)}"
    _stop("error", why, 2, setup=setup)


def start(args: argparse.Namespace) -> dict[str, Any]:
    try:
        tree: Path | None = _toplevel()
    except GitError:
        tree = None
    main = project_settings.main_checkout_of(tree) if tree is not None else None
    if tree is None or main is None or main != tree:
        where = f" ({main})" if main is not None else ""
        _stop(
            "wrong-place",
            f"Run /sph-update-harness on the main checkout of the project{where}, not in {tree or Path.cwd()}. To pick a stopped "
            "move up, start `claude --agent sph-update-harness` in its worktree.",
            2,
        )
    if not harness_submodule.is_submodule(main):
        _stop(
            "not-submodule",
            "The harness of this project is plain files, not a submodule: the project records no address of the "
            f"harness's repository, and nothing was done. Replace the directory by the submodule first ({REPLACE}).",
            1,
        )
    try:
        names = task_names.names(main=main)
        base = task_base.setting(main, names)
    except project_settings.SettingsError as exc:
        _stop("error", f"bad project settings: {exc}", 2)
    inside = main / NAME
    if harness_submodule.is_empty(main):
        _stop("error", f"{inside} is empty: run git submodule update --init {NAME}", 2)
    answer(main, "fetch", "-q", "--no-recurse-submodules", "origin", base, what="the project's base")
    recorded = harness_submodule.recorded(main, f"origin/{base}")
    if recorded is None:
        _stop("error", f"origin/{base} records no submodule {NAME}: merge the change that adds it first", 2)
    tags = published(inside)
    newest = max(tags, key=_key) if tags else None
    tag = args.tag or newest
    if tag is None or tag not in tags:
        shown = f"the newest is {newest}" if newest else "it publishes none"
        _stop(
            "unknown",
            f"{tag or 'No version'} is not a published version of the harness: its origin has no such release-v* "
            f"tag ({shown}). Nothing was done.",
            1,
        )
    _fetch_tag(inside, tag)
    _ensure(inside, recorded)
    to = _point(inside, tags[tag], tags, tag)
    source = _point(inside, recorded, tags)
    if tags[tag] == recorded:
        _stop("current", f"The project is already at {to['version']} ({tag}): nothing to do.", 0, **{"from": source})
    rollback = _older(inside, tags[tag], recorded)
    if rollback and not args.rollback:
        _stop(
            "rollback",
            f"{to['version']} ({tag}) is older than {source['version']}, the version the project records: moving "
            f"to it is a rollback, from {source['version']} to {to['version']}.",
            0,
            **{"from": source, "to": to},
        )
    moves = _open_moves()
    others = [move for move in moves if int(move["number"]) != args.replace_open]
    if others:
        move = others[0]
        _stop(
            "open-move",
            f"A move of the harness is still open: #{move['number']} — {move['title']}. Pick it up, or abandon it "
            "and start this one. Abandoned, it loses its worktree, with the files that are not committed there, and its "
            "branch, and a phase at work there is stopped.",
            0,
            issue=int(move["number"]),
            answers=_answers(main, move, names, args),
        )
    if args.replace_open is not None and any(int(move["number"]) == args.replace_open for move in moves):
        # The setup refuses it too, but once the open move is gone.
        claude = claude_cli.readiness()
        if claude.why:
            kept = f"Nothing was done: the move #{args.replace_open} is still open."
            _stop("error", f"the claude command is {claude.why}: {claude.to_do}\n{kept}", 2)
        _replace(main, args.replace_open, names)
    title = f"{_move_words(rollback)} {to['version']}"
    setup = _setup(main, title, body_of(tag, rollback, to["version"]), tag)
    verb = "Rolling the harness back" if rollback else "Moving the harness"
    return {
        "status": "started",
        "message": f"{verb} from {source['version']} to {to['version']} ({tag}).\n\n{setup.get('message', '')}",
        "from": source,
        "to": to,
        "issue": setup.get("issue_number"),
        "setup": setup,
    }


# --------------------------------------------------------------------------- #
# steps
# --------------------------------------------------------------------------- #


def render_steps(names: Any, issue: int | str, worktree: str | Path, script: str, abandoner: str) -> str:
    """What the move's agent does, for the task ``issue`` in ``worktree``, its commands run through ``script``, and
    ``abandoner``, the ``abandon_task.py`` that abandons the move when the user asks for it. These
    variables alone: a whole render context reads settings that the project may not have yet."""
    import render_agents  # type: ignore[import-not-found]  # noqa: PLC0415 - it needs jinja2, which `steps` reaches

    variables = {
        "mover": script,
        "abandoner": abandoner,
        "task_issue": str(issue),
        "task_ref": names.ref(issue),
        "task_worktree": str(worktree),
    }
    try:
        text: str = render_agents.render_text(HERE / "agent_templates", "_move_steps", variables)
    except render_agents.RenderError as exc:
        _error("the steps cannot be rendered", str(exc))
    return text


def steps(args: argparse.Namespace) -> str:
    place = _place()
    missing = harness_env.reach("jinja2", place.main)
    if missing is not None:
        _error("the steps cannot be rendered", missing)
    task = _task()
    if task.inside / "scripts" == HERE:
        script = f"{NAME}/scripts/{Path(__file__).name}"
    else:
        script = str(_in_place(place.main, Path(__file__).name))
    # The version in place may have none: the worktree has the version moved to's once ``move`` has run.
    abandoner = _in_place(place.main, "abandon_task.py")
    abandoner = str(abandoner) if abandoner.is_file() else f"{NAME}/scripts/{abandoner.name}"
    return render_steps(place.names, task.issue, task.tree, script, abandoner)


# --------------------------------------------------------------------------- #
# move
# --------------------------------------------------------------------------- #


def move(args: argparse.Namespace) -> dict[str, Any]:
    task = _task()
    source = _base_commit(task)
    target = _tag_commit(task)
    staged = harness_submodule.recorded(task.tree)
    there = harness_submodule.checked_out(task.tree)
    if there != target:
        answer(task.inside, "checkout", "-q", "--detach", target, what=f"the checkout of {task.tag}")
    if staged != target:
        answer(task.tree, "add", NAME, what="the staging of the harness")
    # Before `sync` writes the new version's rights: the user may abandon the move at the card of the notes.
    _keep_own_rights(task.tree)
    notes = new_notes(task.inside, source, target)
    return {
        "from": _point(task.inside, source),
        "to": _point(task.inside, target, tag=task.tag),
        "notes": notes,
        "moved": there != target or staged != target,
    }


# --------------------------------------------------------------------------- #
# sync
# --------------------------------------------------------------------------- #


def _refusal(task: Task, target: str) -> str | None:
    """Why ``SPHarness/`` is not the published tag untouched; ``None`` when it is."""
    there = harness_submodule.checked_out(task.tree)
    if there != target:
        return (
            f"{NAME}/ holds {str(there)[:_SHORT]}, not {target[:_SHORT]}, the commit that the harness's origin "
            f"publishes as {task.tag}: a commit made there, or another checkout"
        )
    status = answer(task.inside, "status", "--porcelain", what="the state of the harness")
    if status.strip():
        changed = [line[3:] for line in status.splitlines()]
        more = f" and {len(changed) - 3} more" if len(changed) > 3 else ""
        return f"{NAME}/ holds local changes ({', '.join(changed[:3])}{more}): the published files only are run"
    return None


def _steps(task: Task) -> Iterator[tuple[str, list[str]]]:
    """The steps of ``sync``, by their names: the scripts of the version moved to. Each command is made when its turn
    comes: the first step builds the environment that the others run on."""
    for step in (("harness_env.py", "--setup"), ("sync_project.py",), ("check_project.py",)):
        script, *options = step
        yield " ".join(step), [*_python(task.main), str(task.inside / "scripts" / script), *options]


def own_rights() -> list[str]:
    """The rights of this script, and of ``abandon_task.py``, which its hand-off calls, as the settings original of the
    harness that runs it gives them."""
    original = json.loads((HERE.parent / "install" / "claude-settings.json").read_text(encoding="utf-8"))
    called = ("/update_harness.py", "/abandon_task.py")
    return [rule for rule in original["permissions"]["allow"] if any(script in rule for script in called)]


def _keep_own_rights(tree: Path) -> None:
    """Write in the worktree's ``.claude/settings.local.json``, which git ignores, the rights of :func:`own_rights` that
    its ``.claude/settings.json`` lacks: the version left had none for ``abandon_task.py``. They serve the worktree's own
    scripts alone, called from its root: those of the main checkout, which the steps of a move call by their whole path,
    have no right. The worktree goes with them at the finish."""
    _, allow = _allow(_settings(_read(tree / SETTINGS)))
    lacking = [rule for rule in own_rights() if rule not in allow]
    if not lacking:
        return
    path = tree / LOCAL_SETTINGS
    local = _settings(_read(path))
    there, kept = _allow(local)
    added = [rule for rule in lacking if rule not in kept]
    if added:
        local["permissions"] = {**there, "allow": [*kept, *added]}
        atomic_write(path, json.dumps(local, indent=2) + "\n", mode=private_mode(path))


def _allow(settings: dict[str, Any]) -> tuple[dict[str, Any], list[Any]]:
    """The ``permissions`` of ``settings``, and their ``allow`` list; empty when they are not there or not of that
    shape."""
    permissions = settings.get("permissions")
    there: dict[str, Any] = permissions if isinstance(permissions, dict) else {}
    allow = there.get("allow")
    return there, allow if isinstance(allow, list) else []


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError, UnicodeDecodeError:
        return None


def _settings(text: str | None) -> dict[str, Any]:
    try:
        data = json.loads(text) if text else {}
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _entries(settings: dict[str, Any]) -> list[str]:
    """The entries of the lists of ``permissions``: an ``allow`` entry as it is, another as ``<list>: <entry>``."""
    permissions = settings.get("permissions")
    if not isinstance(permissions, dict):
        return []
    entries: list[str] = []
    for key, value in permissions.items():
        if isinstance(value, list):
            entries += [str(entry) if key == "allow" else f"{key}: {entry}" for entry in value]
    return entries


def _other_keys(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """The keys of the settings, but the lists of ``permissions``, whose value changed."""
    changed = [key for key in sorted({*old, *new} - {"permissions"}) if old.get(key) != new.get(key)]
    before, after = old.get("permissions"), new.get("permissions")
    before = before if isinstance(before, dict) else {}
    after = after if isinstance(after, dict) else {}
    for key in sorted({*before, *after}):
        lists = isinstance(before.get(key, []), list) and isinstance(after.get(key, []), list)
        if not lists and before.get(key) != after.get(key):
            changed.append(f"permissions.{key}")
    return changed


def _changes(task: Task) -> tuple[list[str], dict[str, list[str]], list[str]]:
    """The paths outside ``SPHarness/`` that differ from where the task left its base, the rights added and removed,
    and the other keys of the settings that changed."""
    fork = answer(task.tree, "merge-base", f"origin/{task.base}", "HEAD", what="the task's base").strip()
    tracked = answer(task.tree, "diff", "--name-only", "--no-renames", fork, what="the changed files").splitlines()
    untracked = answer(task.tree, "ls-files", "--others", "--exclude-standard", what="the new files").splitlines()
    files = sorted({path for path in [*tracked, *untracked] if path != NAME and not path.startswith(f"{NAME}/")})
    shown = git_in(task.tree, "show", f"{fork}:{SETTINGS}")
    old = _settings(shown.stdout if shown.returncode == 0 else None)
    path = task.tree / SETTINGS
    new = _settings(path.read_text(encoding="utf-8") if path.is_file() else None)
    before, after = _entries(old), _entries(new)
    rights = {
        "added": [entry for entry in after if entry not in before],
        "removed": [entry for entry in before if entry not in after],
    }
    return files, rights, _other_keys(old, new)


def summary(
    source: dict[str, str],
    to: dict[str, str],
    rollback: bool,
    notes: list[dict[str, str]],
    files: list[str],
    rights: dict[str, list[str]],
    settings: list[str],
) -> str:
    """The pull request's summary: the versions, the change of rights first, the notes, the files."""
    verb = "Rolls the harness back" if rollback else "Moves the harness"
    lines = [f"{verb} from {source['version']} to {to['version']} (`{to['tag']}`).", ""]
    lines.append("**Rights of the agents** (`.claude/settings.json`), to read before the merge:")
    lines += [f"- added: `{entry}`" for entry in rights["added"]]
    lines += [f"- removed: `{entry}`" for entry in rights["removed"]]
    if not rights["added"] and not rights["removed"]:
        lines.append("- none added or removed")
    if settings:
        lines.append(f"- other settings changed: {', '.join(f'`{key}`' for key in settings)}")
    lines.append("")
    if notes:
        lines.append("**Upgrade notes** of the new version, which the move went on past:")
        lines += [f"- {note['title']}" for note in notes]
    else:
        lines.append("**Upgrade notes**: none.")
    lines.append("")
    lines.append(f"**Files changed outside `{NAME}/`:**")
    lines += [f"- `{path}`" for path in files] or ["- none"]
    return "\n".join(lines)


def sync(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    task = _task()
    target = _tag_commit(task)
    refused = _refusal(task, target)
    if refused is not None:
        return {"refused": refused, "steps": [], "ok": False}, 1
    steps: list[dict[str, Any]] = []
    for name, command in _steps(task):
        ran = subprocess.run(
            command, cwd=str(task.tree), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False
        )
        steps.append({"name": name, "exit": ran.returncode, "output": ran.stdout})
        if ran.returncode != 0:
            return {"steps": steps, "ok": False}, 1
    source = _base_commit(task)
    staged = harness_submodule.recorded(task.tree) or target
    notes = new_notes(task.inside, source, staged)
    files, rights, settings = _changes(task)
    rollback = _older(task.inside, staged, source)
    old, new = _point(task.inside, source), _point(task.inside, staged, tag=task.tag)
    return {
        "steps": steps,
        "ok": True,
        "summary": summary(old, new, rollback, notes, files, rights, settings),
        "from": old,
        "to": new,
        "notes": notes,
        "files": files,
        "rights": rights,
        "settings": settings,
    }, 0


# --------------------------------------------------------------------------- #
# handoff
# --------------------------------------------------------------------------- #


def _harmless(text: str) -> str:
    """``text`` with no line that a later ``start`` would take for an open move's."""
    return re.sub(rf"^(?={re.escape(LINE)})", "    ", text, flags=re.MULTILINE)


def _handoff_body(task: Task, shown: str, why: str, content: str) -> str:
    return _harmless(
        f"The move of the harness to {shown} (`{task.tag}`), #{task.issue}, stopped: {why}. This issue holds that "
        "work, through the normal pipeline; the move was abandoned, and is made again once this is done: "
        f'`/sph-update-harness {task.tag}` on the main checkout, or by hand ({HAND_STEPS}, then "Update").\n\n'
        f"{content.rstrip()}\n"
    )


def _cut(text: str) -> str:
    """``text``, its start cut when it is longer than :data:`FAILURE_LIMIT`: a failure ends with its cause, and
    GitHub refuses an issue body longer than 65536 characters."""
    text = text.rstrip()
    if len(text) <= FAILURE_LIMIT:
        return text
    return f"(the first {len(text) - FAILURE_LIMIT} characters are cut)\n{text[-FAILURE_LIMIT:]}"


def _failure(path: str) -> str:
    """The text of the failure: the file ``path``, whose bytes that are no UTF-8 are replaced, since the gate's file
    holds what the tools printed, or the standard input for ``-``."""
    try:
        return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError) as exc:
        _error("the failure could not be read", str(exc))


def _file(task: Task, title: str, body: str) -> dict[str, Any]:
    """The issue of the hand-off, a sub-issue of the move's: the one an earlier run filed, linked when it is not yet,
    or a new one. Stops, with nothing closed, when it cannot be filed or linked."""
    try:
        opening = body.split("\n", 1)[0].strip()
        existing, failed = issue_links.filed_already(issue_links.read_open_issues(), title, opening, task.issue)
        if failed:
            raise failed[0][1]
        if existing:
            links = issue_links.add_links(existing[0], parent=task.issue)
            url = read_issue(existing[0], "url")["url"]
            filed: dict[str, Any] = {"issue_number": existing[0], "url": url, "links": links}
        else:
            filed = create_issue.create_linked(title, body, LABELS, task.issue, [])
    except (issue_links.LinkError, OSError, subprocess.SubprocessError, ValueError) as exc:
        _error("gh failed", f"the issue could not be filed: {str(exc) or repr(exc)}")
    except IssueReadError as exc:
        _error(exc.error, exc.detail)
    if "error" in filed:
        _error(filed["error"], filed.get("detail", ""))
    unlinked = [link for link in filed.get("links", []) if link["status"] == "failed"]
    if unlinked:
        _error(
            "the issue is filed, not linked",
            f"#{filed['issue_number']} is not a sub-issue of #{task.issue} ({unlinked[0].get('detail')}): run this "
            "command again, which links it",
        )
    return filed


def handoff(args: argparse.Namespace) -> dict[str, Any]:
    task = _task()
    failure = _failure(args.failure_file) if args.failure_file is not None else ""
    target = _tag_commit(task)
    shown = version(task.inside, target)
    rollback = task.title.startswith(_move_words(True))
    title = f"{_move_words(rollback)} {shown} and adapt"
    if args.notes:
        notes = new_notes(task.inside, _base_commit(task), target)
        why = "the new version asks the project to adapt, in its upgrade notes"
        content = "\n\n".join(f"## {note['title']}\n\n{note['text']}" for note in notes) or "(no upgrade note)"
    else:
        why = "a step of the move failed, and needs a real fix"
        content = f"## What failed\n\n```text\n{_cut(failure)}\n```"
    filed = _file(task, title, _handoff_body(task, shown, why, content))
    new = int(filed["issue_number"])
    try:
        closed_pr = close_prs(task.branch, "The move was handed off.")
    except GhFailed as exc:
        _error("gh failed", f"#{task.issue}: {exc}", issue=new)
    if task.state.upper() != "CLOSED":
        comment = f"Handed off to #{new}: the move is abandoned, and made again once #{new} is done."
        closed = run_gh(
            ["issue", "close", str(task.issue), "--reason", "not planned", "--comment", comment], check=False
        )
        if closed.returncode != 0:
            _error("gh failed", f"#{task.issue} could not be closed: {last_line(closed)}", issue=new)
    # By its whole path: in the worktree, where the agent runs it, another one would be the version moved to's.
    finish = harness_env.launched(*_removal(task.main, task.tree, closed_pr))
    return {"issue": new, "url": filed.get("url", ""), "finish": shlex.join(finish)}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="update_harness.py", description="Move the project to a published harness.")
    verbs = parser.add_subparsers(dest="verb", required=True)
    begin = verbs.add_parser("start", help="On the main checkout: check the version, then set the move's task up.")
    begin.add_argument("--tag", default=None, help="The version to take, release-vYYYY.MM.DD.N; the newest by default")
    begin.add_argument("--rollback", action="store_true", help="Confirm a move to an older version")
    begin.add_argument(
        "--replace-open", type=int, default=None, help="Abandon the open move of that issue, then start this one"
    )
    verbs.add_parser("steps", help="In the move's worktree: print what the move's agent does, as text.")
    verbs.add_parser("move", help="In the move's worktree: check out and stage the tag; the new upgrade notes.")
    verbs.add_parser("sync", help="In the move's worktree: rebuild, sync and check, on the published files only.")
    hand = verbs.add_parser("handoff", help="In the move's worktree: file the work as an issue, abandon the move.")
    given = hand.add_mutually_exclusive_group(required=True)
    given.add_argument("--notes", action="store_true", help="The issue's body: the new version's upgrade notes")
    given.add_argument(
        "--failure-file", default=None, help="The issue's body: the text of this file, or of the standard input for -"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        # Before the parser: a verb or an option that the version asked for alone has is passed on too.
        leader = _leader(argv)
        if leader is not None:
            return _pass_on(*leader, argv)
        args = _parser().parse_args(argv)
        if args.verb == "steps":
            print(steps(args), end="")
            return 0
        if args.verb == "start":
            data, code = start(args), 0
        elif args.verb == "move":
            data, code = move(args), 0
        elif args.verb == "sync":
            data, code = sync(args)
        else:
            data, code = handoff(args), 0
    except Failed as stop:
        data, code = stop.data, stop.code
    except GitError as exc:
        data, code = _failure_of(argv[0], "git failed", str(exc)), 2
    output_json(data)
    return code


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
