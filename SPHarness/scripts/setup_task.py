#!/usr/bin/env python3
"""Set a task up: issue, branch, worktree, agents, and the next phase's session.

Usage::

    SPHarness/sph SPHarness/scripts/setup_task.py <issue_number> [--title "..."]
    SPHarness/sph SPHarness/scripts/setup_task.py --new --title "..." --body-file F --labels kind:K,target:T
    SPHarness/sph SPHarness/scripts/setup_task.py --auto
        [--short-name "two or three words"] [--no-worktree] [--next-cmd "/create-plan"] [--despite-blockers]
        [--base <branch>] [--no-launch | --led [--model <id>] [--account credits|subscription]]

The issue is an existing one, a new one (``--new``: the body is read
from ``--body-file``, the labels must declare the lane), or the one
``what_next.py`` picks (``--auto``). The next phase follows the lane:
``diagnose-task`` for ``bug-product``, ``create-plan`` for every other
lane (``launchers/phases.py``), unless ``--next-cmd`` names one.

An unknown ``--next-cmd`` is refused before any ``gh`` or git call; a plan or
an implementation phase that is not of the task's lane, as soon as the lane
is known: before ``--new`` files the issue, and before the blockers of an
existing one are checked.
With a worktree, the project settings (``.sph/settings.json``) are
read and the worktrees directory checked next, before any issue, branch
or worktree is created. The project's prefix is read from the
main checkout's tracked file by every setup: with a worktree, just before
the worktrees directory is checked; without one, for ``--new`` before the
issue is filed, and for an existing issue after the lane and blocker
checks, before ``git fetch``. A tracked file that cannot give the prefix,
or the key ``project_prefix`` in the local file, stops every setup there
with exit 2 (``bad project settings``). So does the setting ``paths``, which every setup's
render needs and reads next. Otherwise bad settings never stop a branch-only setup
(``--no-worktree``): it does not check the worktrees directory, and its sweep falls back on
the default one. In a new or rebuilt worktree, ``worktree-setup.sh`` runs the project's
brick ``worktree.sh`` (``bricks.py``); it runs in the environment this script
gives it, without the harness's. The worktree is
``<prefix>_<N>`` in the
directory the settings give, unless git already lists one for branch
``<prefix>_<N>`` in a directory of that name: that one is kept, wherever it is,
while it holds its ``.git`` (one deleted, or recreated without it,
is rebuilt in the settings' directory, ``worktree-setup.sh`` clearing its
registration).
Whether the directory the worktree is in, or will be created in, can be
created is checked on that directory only: with ``--new`` on the
settings directory, before the issue is filed; otherwise right after git
is asked for the listed worktree, still before anything is created, on
the kept worktree's parent when there is one, since the script may
rebuild it there.
With a worktree, ``claude`` must be on the machine and logged in, whatever pays for
the phase, and with ``--no-launch`` too: the reviews of every phase run it. Else the
setup exits 1 once the command line and the settings are checked, before it
picks, reads or files an issue: ``the claude command is missing`` or ``the claude
command is not logged in``, with what to do as ``detail``. It is asked by
``claude auth status``, in the environment of this script as it is: the key of
the credits is not added, and an ``ANTHROPIC_API_KEY`` already there is a
login. An answer that cannot be read stops nothing.
The task's base branch is read with the prefix: the setting
``base_branch`` (exit 2 ``bad project settings`` when it cannot be used).
``--base <branch>`` gives the task another base. The base is checked on
origin before any issue is filed or labelled and before ``git fetch``,
then recorded as the issue's one ``base:<branch>`` label (the label is
created in the repository when missing). For ``--new`` the label joins
the issue's labels at creation. For an existing issue, whose task branch
may already exist (locally or on origin): with the branch, its base is
its issue's ``base:`` label, else the setting, and a different ``--base``
is refused; without it, the base is ``--base``, else the label, else the
setting, and every other ``base:`` label is replaced. A bad name, a base
missing on origin, a mismatch or unusable labels exit 2 (``bad base
branch``); origin that cannot be read exits 1 (``could not read
origin``), a label that cannot be made or set exits 1 (``Failed to label
the task's base``). The branch and the worktree start from
``origin/<base>``, or from origin's task branch when it has one. A local
branch with nothing of its own is brought there, with a worktree
(``worktree-setup.sh``) or without: a line ``From origin:`` of the message
says so. One that holds a commit of its own is kept; a branch-only setup
says it on a ``Warning:`` line.

A closed issue is set up all the same, with a ``Warning:`` line that says
it: the user named it.

An epic, an issue with the label ``scale:epic``, is never set up: it stops
the setup before its lane is checked, and ``--new`` refuses the label.

Before any branch or worktree, the issue's blockers are checked: an open
blocker, of another repository included, or one closed as "not planned", stops the setup for the user's
decision, unless ``--despite-blockers``.

After the fetch, before any branch or worktree, the repository is
swept: the background sessions whose worktree is gone are removed,
each said by a ``Sessions:`` line of the message (of an error's
``detail`` on a failure that follows), and set aside in the task's record.

A worktree built again, the one before it removed without the finish, sets
aside the sessions and the runs that its task's record still holds: an
earlier setup's, kept with their conversations, never read as this
setup's; ``next_step.py --launch --resume <id>`` or ``run_phase.py
--resume`` brings one back. A ``Warning:`` line names each: a session with
the command that removes it, a run with its session id, and whether its
process still works.

Once the worktree exists, the next phase's session is started in the
background (``launchers/phase_launch.py``): running this script is the user's
yes to it. On a worktree that was kept, a stopped session of the phase is
resumed, as ``next_step.py --launch`` does; when the setup moved that
worktree forward, the two commits are in the task's record until the next
session resumed there is told. Nothing starts while a run of the task works,
one that it has just set aside included, or while a session that an earlier
setup left is open: ``launch_error`` says which, and the way out. The session's
title ends with ``--short-name`` (else the name stored for
the task, else the issue title's first three words), which is stored for
the later hand-offs. ``--no-worktree`` starts nothing. With ``--no-launch``,
the setup is whole, the phase pinned, and no session starts: the session that
asked for it starts the phase itself, to lead it
(``SPHarness/docs/leading-a-phase.md``). With ``--led``, the session starts, led by
the one that runs this script, on the model ``--model`` when it is given: as
``next_step.py`` does. ``--account``, with ``--led`` only, is what pays for the
phase, by default the account of the mode (``api_mode.py``), checked before
anything is created. On the credits, or when the setting ``epic_phases`` is
``"processes"``, a phase that would start a new session
starts none, and ``run`` is the command that runs it as a process.

Output: JSON. Every outcome but a failure carries ``message``, the text
to show the user as it is. On success it also carries the worktree path,
the branch, its ``base``, ``links_warning`` (``""``, or why the issue's links could
not be read: no blocker was checked) and the launcher's keys:
``agent``, ``phase_agent_pinned``, ``phase_model``, ``launch_error``
(why the session did not start, else ``null``: a failed launch is still
exit 0), ``run``.

Exit codes: 0 = done; 1 = a failure (a JSON ``error``, ``--account credits``
with no key command set, ``no key``, a ``--next-cmd`` of another lane, ``not a phase of the lane``, and an incomplete lane declaration included, with its ``missing`` axes; once ``--new`` has
filed its issue, every failure also carries ``filed_issue``, its number,
for a rerun on that issue instead of filing another); 2 = bad
arguments, an unknown ``--next-cmd`` included, or project settings (``bad project settings``, ``worktrees
directory not usable``, ``bad base branch``); 3 = stopped for the user's decision (a JSON ``{"stop",
"message", ...}``: ``open_blockers`` and ``abandoned_blockers`` carry
``issue``, ``blockers`` (the ``repository`` of each, ``null`` for this one) and ``answers``; ``nothing_to_start`` is an ``--auto`` with
no pick, and ``epic``, with its ``issue``, an epic; both have no ``answers``).

``answers`` lists the ways forward that ``message`` gives, each
``{"answer": <label>, "run": <shell command, or null>}``, for the agent
to ask as one question and to run the one chosen: ``set it up anyway``
(this call again on the issue's number, its ``--title``,
``--short-name``, ``--next-cmd``, ``--base``, ``--no-worktree`` and
``--no-launch`` kept, with ``--despite-blockers``); ``close this task`` (``gh issue close``,
when a blocker was closed as not planned); ``reopen #<M> and set it up``
(``gh issue reopen <M>``, one per such blocker); ``wait`` (``null``, on
an open blocker).
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple

import api_mode  # type: ignore[import-not-found]
import bricks  # type: ignore[import-not-found]
import create_issue  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
import what_next  # type: ignore[import-not-found]
from launchers import claude_cli, phase_launch, sessions, sweep  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    NOT_OF_LANE,
    UnknownPhaseError,
    first_phase,
    not_of_lane,
    phase_name,
    resolve_agent_for_next_cmd,
)

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    get_main_worktree,
    git_in,
    last_line,
    read_issue,
    run_git,
    worktree_of_branch,
)
from utils import output_json as _print_json  # type: ignore[import-not-found]

_LINK_ERRORS = (issue_links.LinkError, OSError, subprocess.SubprocessError)

# The issue this run filed (``--new``), once it exists: every failure that follows names it.
_filed: list[int] = []


def output_json(data: dict) -> None:
    """Print ``data``; a failure after this run filed its issue carries ``filed_issue``, its number."""
    if _filed and "error" in data:
        data = {**data, "filed_issue": _filed[0]}
    _print_json(data)


def epic_message(issue: int, title: str) -> str:
    """What to tell the user when the issue to set up is an epic."""
    return (
        f"#{issue} — {title} — is an epic (label {targets.EPIC_LABEL}): no code is written on it, so it is never set up. "
        "Start one of its tasks: /sph-what-next lists the ones that can start now."
    )


class _Issue(NamedTuple):
    """The issue to set up, read once; ``links`` are those of :func:`issue_links.read_links`, ``None`` when nothing
    was read: a new issue, which has none, or links that ``links_warning`` says could not be read."""

    title: str
    labels: list[str]
    closed: bool = False
    links: dict[str, Any] | None = None
    links_warning: str = ""


def read_existing(issue: int) -> _Issue:
    """``issue`` and its links, in one call. When the links cannot be read, one blocker that the token cannot see being
    enough, the issue is read alone; exit 1 when it cannot be read either."""
    try:
        links = issue_links.read_links(issue)
        return _Issue(links["title"], links["labels"], links["state"] == "closed", links)
    except _LINK_ERRORS as exc:
        warning = f"the links of #{issue} could not be read ({str(exc) or repr(exc)}); no blocker was checked"
    try:
        data = read_issue(issue, "labels,title,state")
    except IssueReadError as exc:
        output_json({"error": exc.error, "detail": exc.detail})
        sys.exit(1)
    return _Issue(data["title"], data["labels"], data["state"].lower() == "closed", links_warning=warning)


def check_declaration(issue: int, title: str, labels: list[str]) -> None:
    """Refuse to proceed unless ``labels``, those of ``issue``, are a complete lane declaration; an epic is a stop,
    exit 3, first.

    The validity rule lives in :func:`targets.validate_declaration`; the refusal's ``detail`` carries the exact ``gh issue
    edit`` commands.
    """
    if targets.is_epic(labels):
        output_json({"stop": "epic", "issue": issue, "message": epic_message(issue, title)})
        sys.exit(3)
    ok, missing, message = targets.validate_declaration(labels)
    if not ok:
        output_json(
            {
                "error": f"issue #{issue} has no complete lane declaration — refusing to proceed",
                "missing": missing,
                "detail": message.replace("<N>", str(issue)),
            }
        )
        sys.exit(1)


def _lane(labels: list[str]) -> str | None:
    return targets.parse_axes(labels)["lane"] or None


def check_next_cmd(next_cmd: str | None, labels: list[str]) -> None:
    """Exit 1 when ``--next-cmd`` names a phase of another lane than the one that ``labels`` declare."""
    refused = not_of_lane(next_cmd, _lane(labels)) if next_cmd is not None else None
    if refused is not None:
        output_json({"error": NOT_OF_LANE, "detail": refused})
        sys.exit(1)


def blocker_message(kind: str, issue: int, blockers: list[dict]) -> str:
    """What to tell the user on a blocker stop: the blockers and each way forward."""
    abandoned = [ref for ref in blockers if ref["state_reason"] == "not_planned"]
    lines = []
    for ref in blockers:
        if ref in abandoned:
            closed = (ref["closed_at"] or "")[:10] or "an unknown date"
            lines.append(f"#{ref['number']} — {ref['title']} — closed as not planned on {closed}")
        else:
            lines.append(f"{issue_links.shown(ref)} — {ref['title']} — open")
    lines.append("")
    for ref in abandoned:
        lines.append(
            f"#{issue} was written to come after #{ref['number']}, which was closed without being done (not planned)."
        )
    if kind == "open_blockers":
        waiting = ", ".join(issue_links.shown(ref) for ref in blockers if ref not in abandoned)
        lines.append(f"- wait for {waiting} to be done")
    if abandoned:
        lines.append(f'- close this task: gh issue close {issue} --reason "not planned"')
    lines.append(f"- set it up anyway: /sph-setup-task --issue {issue} --despite-blockers")
    for ref in abandoned:
        number = ref["number"]
        lines.append(
            f"- reopen #{number} and set it up first: gh issue reopen {number}, then /sph-setup-task --issue {number}"
        )
    return "\n".join(lines)


def blocker_answers(kind: str, issue: int, blockers: list[dict], anyway: str) -> list[dict[str, Any]]:
    """The ways forward of a blocker stop, the ones ``blocker_message`` lists, each with the command it runs.

    ``anyway`` is the refused call again, with ``--despite-blockers``; ``wait`` runs nothing.
    """
    abandoned = [ref for ref in blockers if ref["state_reason"] == "not_planned"]
    answers: list[dict[str, Any]] = [{"answer": "set it up anyway", "run": anyway}]
    if abandoned:
        answers.append({"answer": "close this task", "run": f'gh issue close {issue} --reason "not planned"'})
    for ref in abandoned:
        number = ref["number"]
        answers.append({"answer": f"reopen #{number} and set it up", "run": f"gh issue reopen {number}"})
    if kind == "open_blockers":
        answers.append({"answer": "wait", "run": None})
    return answers


def rerun_despite_blockers(args: argparse.Namespace, issue: int) -> str:
    """The refused call again, on its issue number, with ``--despite-blockers``."""
    argv = harness_env.launched("SPHarness/scripts/setup_task.py", str(issue))
    for flag, value in (("--title", args.title), ("--short-name", args.short_name), ("--next-cmd", args.next_cmd)):
        if value is not None:
            argv += [flag, value]
    if args.base is not None:
        argv += ["--base", args.base]
    if args.no_worktree:
        argv.append("--no-worktree")
    if args.no_launch:
        argv.append("--no-launch")
    return shlex.join([*argv, *_led_flags(args), "--despite-blockers"])


def _led_flags(args: argparse.Namespace) -> list[str]:
    return [
        *(["--led"] if args.led else []),
        *(["--account", args.account] if args.account is not None else []),
        *(["--model", args.model] if args.model is not None else []),
    ]


def _stop(kind: str, issue: int, blockers: list[dict], anyway: str) -> None:
    output_json(
        {
            "stop": kind,
            "issue": issue,
            "blockers": [
                {key: ref.get(key) for key in ("number", "title", "state", "state_reason", "closed_at", "repository")}
                for ref in blockers
            ],
            "message": blocker_message(kind, issue, blockers),
            "answers": blocker_answers(kind, issue, blockers, anyway),
        }
    )
    sys.exit(3)


def check_links(issue: int, links: dict[str, Any], anyway: str) -> None:
    """Check the issue's blockers, in the ``links`` read, before anything is created: an open blocker, of another
    repository included, prints the ``open_blockers`` stop
    object (the open and the abandoned blockers) and exits 3; else a
    blocker closed as ``not_planned`` prints the ``abandoned_blockers``
    stop object and exits 3. ``anyway`` is the command of the stop's
    "set it up anyway" answer.
    """
    blockers = [*links["blocked_by"], *links["outside_blockers"]]
    abandoned = [ref for ref in blockers if ref["state_reason"] == "not_planned"]
    if any(ref["state"] != "closed" for ref in blockers):
        _stop("open_blockers", issue, [ref for ref in blockers if ref["state"] != "closed" or ref in abandoned], anyway)
    if abandoned:
        _stop("abandoned_blockers", issue, abandoned, anyway)


def check_worktrees_dir(main_dir: Path) -> Path:
    """The worktrees directory the settings of ``main_dir`` give, checked; called before anything is
    created. Stops with exit 2 when the settings cannot be read, or name a directory inside the main checkout
    that git does not ignore. Whether it can be created is checked only when a worktree is created in it
    (:func:`check_creatable`)."""
    try:
        directory = project_settings.worktrees_dir(main_dir)
    except project_settings.SettingsError as exc:
        output_json({"error": "bad project settings", "detail": str(exc)})
        sys.exit(2)
    problem = project_settings.unignored_problem(main_dir, directory, task_names.names().branch(0))
    if problem is not None:
        output_json({"error": "worktrees directory not usable", "detail": problem})
        sys.exit(2)
    return directory


def check_creatable(directory: Path) -> None:
    """Stop with exit 2 when ``directory``, where a worktree will be created, cannot be created."""
    problem = project_settings.uncreatable_problem(directory)
    if problem is not None:
        output_json({"error": "worktrees directory not usable", "detail": problem})
        sys.exit(2)


def pick_auto() -> tuple[int, str]:
    """The issue ``what_next.py`` picks, and why; exit 3 when there is none."""
    try:
        result = what_next.ready()
    except what_next.READ_ERRORS as exc:
        output_json({"error": "the open issues could not be read", "detail": str(exc) or repr(exc)})
        sys.exit(1)
    pick = result["pick"]
    if pick is None:
        message = f"{result['table']}\n\nNothing unblocked to start automatically."
        output_json({"stop": "nothing_to_start", "message": message})
        sys.exit(3)
    why = next(entry["why"] for entry in result["unblocked"] if entry["number"] == pick)
    return pick, why


def read_new(body_file: str, labels: list[str]) -> str:
    """The body of the new issue; an incomplete lane or an unreadable body file exits 2, before any ``gh`` call."""
    ok, missing, message = targets.validate_declaration(labels)
    if not ok:
        output_json({"error": "--labels does not declare one lane", "missing": missing, "detail": message})
        sys.exit(2)
    try:
        return Path(body_file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        output_json({"error": "the body file could not be read", "detail": str(exc)})
        sys.exit(2)


def create_new(title: str, body: str, labels: list[str]) -> int:
    """File the new issue, whose body and lane :func:`read_new` checked."""
    out = create_issue.create_linked(title, body, labels, None, [])
    if "error" in out:
        output_json(out)
        sys.exit(1)
    _filed.append(out["issue_number"])
    return out["issue_number"]


def _bad_base(detail: str) -> None:
    output_json({"error": "bad base branch", "detail": detail})
    sys.exit(2)


def check_base_name(base: str | None, names: task_names.TaskNames) -> None:
    """Exit 2 ``bad base branch`` when ``--base`` is given and is not a usable base name."""
    if base is not None and (problem := task_base.problem(base, names)) is not None:
        _bad_base(f"--base {base}: {problem}")


def check_on_origin(main_dir: Path, base: str) -> None:
    """Exit 2 when ``base`` is not a branch of origin, 1 when origin cannot be read."""
    heads = task_base.remote_heads(main_dir, [base])
    if isinstance(heads, str):
        output_json({"error": "could not read origin", "detail": heads})
        sys.exit(1)
    if base not in heads:
        _bad_base(f"{base} does not exist on origin")


def _labelled(error: str | None) -> None:
    if error is not None:
        output_json({"error": "Failed to label the task's base", "detail": error})
        sys.exit(1)


class _Base(NamedTuple):
    """The base of an existing issue's task, the issue's labels as edited, and whether origin has the task's branch."""

    base: str
    labels: list[str]
    on_origin: bool


def resolve_base(
    main_dir: Path, issue: int, branch: str, labels: list[str], given: str | None, setting: str, names: Any
) -> _Base:
    """The base of an existing issue's task, checked on origin and recorded as its label. Origin is asked once, for the task branch and every base it may take. Every
    refusal comes before any change."""
    try:
        labelled, label_error = task_base.from_labels(labels, names), None
    except task_base.TaskBaseError as exc:
        labelled, label_error = None, f"#{issue}: {exc}"
    local = task_base.local_branch(main_dir, branch)
    candidates = list(dict.fromkeys(name for name in (branch, given, labelled, setting) if name))
    heads = task_base.remote_heads(main_dir, candidates) if not isinstance(local, str) else local
    if isinstance(heads, str):
        output_json({"error": "could not read origin", "detail": heads})
        sys.exit(1)
    exists = local is True or branch in heads
    remedy = ""
    if exists or given is None:
        if label_error is not None:
            _bad_base(label_error)
        base = labelled or setting
        if exists:
            if given is not None and given != base:
                _bad_base(f"the branch {branch} exists, and its base is {base}, not {given}")
            remedy = (
                f"; the branch {branch} exists: give issue #{issue} the base:<branch> label of the branch it was cut"
                f" from (gh issue edit {issue} --add-label base:<branch> --remove-label {task_base.label(base)})"
            )
    else:
        base = given
    if base not in heads:
        _bad_base(f"{base} does not exist on origin{remedy}")
    _labelled(task_base.set_label(main_dir, issue, base, labels))
    return _Base(base, task_base.edited(labels, base), branch in heads)


class _Placed(NamedTuple):
    """What a branch-only setup did with the task's branch: a line ``From origin:``, a warning, or git's error."""

    from_origin: str | None = None
    warning: str | None = None
    error: str | None = None


def _place_branch(main_dir: Path, branch: str, base: str, *, on_origin: bool) -> _Placed:
    """Make the task's branch, or bring the local one to its start, with no worktree: origin's branch when origin has
    it (``on_origin``), fetched here, else ``origin/<base>``. As ``worktree-setup.sh`` does, a local branch is brought
    there when all it holds is there or in the base; else, or when git refuses because a worktree holds it, it is left
    as it is, with a warning."""
    named = start = f"origin/{branch}" if on_origin else f"origin/{base}"
    ref = f"refs/heads/{branch}"

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return git_in(main_dir, *args)

    def commits(*revisions: str) -> str:
        count = git("rev-list", "--count", *revisions).stdout.strip()
        return "1 commit" if count == "1" else f"{count} commits"

    def short(revision: str) -> str:
        return git("rev-parse", "--short", revision).stdout.strip()

    if on_origin:
        # The branch itself: a clone made for one branch does not follow it, and holds no ref of it, or an old one.
        fetched = git("fetch", "--no-recurse-submodules", "origin", ref)
        if fetched.returncode != 0:
            return _Placed(error=f"could not fetch {branch} from origin: {fetched.stderr.strip()}")
        start = git("rev-parse", "FETCH_HEAD").stdout.strip()
    made = git("branch", branch, start)
    if made.returncode != 0 and "already exists" not in made.stderr:
        return _Placed(error=made.stderr.strip())
    if made.returncode == 0:
        taken = (
            f"From origin: {branch} taken with its {commits(f'origin/{base}..{start}')} past {base}, to {short(start)}"
        )
        return _Placed(from_origin=taken if on_origin else None)
    if git("rev-parse", ref).stdout == git("rev-parse", start).stdout:
        return _Placed()
    left = f"the local branch {branch} was left as it is, at {short(ref)}"
    own = git("rev-list", "--max-count=1", ref, f"^{start}", f"^origin/{base}")
    if own.returncode != 0:
        return _Placed(error=own.stderr.strip())
    if own.stdout.strip():
        return _Placed(warning=f"{left}: it holds {commits(ref, f'^{start}', f'^origin/{base}')} that {named} has not")
    if git("merge-base", "--is-ancestor", start, ref).returncode == 0:
        return _Placed()  # ahead, by commits of the base alone
    done = (
        f"moved forward by {commits(start, f'^{ref}')}, from {short(ref)} to {short(start)}"
        if on_origin
        else f"restarted from {base}, which has all its commits, at {short(start)}"
    )
    moved = git("branch", "--force", "--no-track", branch, start)
    if moved.returncode != 0:
        return _Placed(warning=f"{left}, behind {named}: {last_line(moved)}")
    return _Placed(from_origin=f"From origin: {branch} {done}")


def _with_sessions(detail: str, swept: list[str]) -> str:
    """An error's ``detail``, followed by the sweep's lines."""
    return "\n".join([detail, *(f"Sessions: {line}" for line in swept)])


def _fail_render(
    exc: Exception,
    work_dir: str,
    issue: int,
    next_cmd: str,
    *,
    launch: bool = True,
    led: Sequence[str] = (),
    warnings: list[str] | None = None,
    swept: list[str] | None = None,
) -> None:
    """Emit the JSON render-failure error and exit 1.

    The branch/worktree already exist, so the remedy is to render by hand
    and then hand off from the existing worktree; the ``detail`` names both
    commands, with the real next phase. The hand-off carries ``--launch``
    (the user already agreed to the session), except for a setup that
    starts none: a branch-only one, or ``--no-launch``.
    """
    render = harness_env.launched("SPHarness/scripts/render_agents.py", "--work-dir", str(work_dir))
    hand_off = harness_env.launched(
        "SPHarness/scripts/next_step.py",
        *("--next-cmd", phase_name(next_cmd), "--work-dir", str(work_dir), "--issue", str(issue)),
        *(["--launch", *led] if launch else []),
    )
    output_json(
        {
            "error": "agent render failed",
            "detail": _with_sessions(
                f"{exc}. Remedy: {shlex.join(render)}, then {shlex.join(hand_off)}"
                + "".join(f". Warning: {line}" for line in warnings or []),
                swept or [],
            ),
        }
    )
    sys.exit(1)


def _prepare_record(
    work_dir: str, issue: int, given: str | None, title: str, *, new_worktree: bool, moved: tuple[str, str] | None
) -> list[str]:
    """Store the task's short name before the render, so a remedy run after a failed render still has it; and, with it,
    the commits between which the kept worktree was ``moved``, for the launch that resumes a session there.

    A new worktree means that the sessions and runs still recorded belong to
    an earlier setup of the issue, whose worktree was removed without the
    finish: they are set aside (:func:`_set_aside`) — otherwise the launch
    would take one of them for this task's — and returned as warning lines.
    Nothing is removed here. A record that cannot be used is left as it is, with a warning line.
    """
    path = sessions.record_path(work_dir, issue)
    if path is None:
        return []
    with sessions.locked(path):
        try:
            record = sessions.load(path)
        except sessions.UnusableRecord as exc:
            return [str(exc)]
        sessions.resolve_short_name(record, given, title)
        warnings = _set_aside(record, sessions.sessions_dir(work_dir), issue) if new_worktree else []
        if moved is not None and not new_worktree:
            sessions.note_move(record, *moved)
        sessions.save(path, record)
    return warnings


def _note_move(work_dir: str, issue: int, moved: tuple[str, str] | None) -> list[str]:
    """Note the move of a kept worktree when the setup then failed: the next one has nothing left to move. Without a
    record, no session is to be told; one that cannot be used is left as it is, with a warning line."""
    path = sessions.record_path(work_dir, issue)
    if moved is None or path is None or not path.exists():
        return []
    with sessions.locked(path):
        try:
            record = sessions.load(path)
        except sessions.UnusableRecord as exc:
            return [str(exc)]
        sessions.note_move(record, *moved)
        sessions.save(path, record)
    return []


def _forget_sessions(work_dir: str, issue: int) -> list[str]:
    """Set aside the sessions and runs still recorded for ``issue`` and return their warning lines.

    For a failed setup whose worktree was absent before the run, or removed
    by the run to rebuild it: those sessions are an earlier setup's, and a
    re-run after a fix by hand would find the worktree "already set up" and
    keep them. The short name is left as it is; with nothing to set aside,
    nothing is written, nor over a record that cannot be used, which is a
    warning line too.
    """
    path = sessions.record_path(work_dir, issue)
    if path is None or not path.exists():
        return []
    with sessions.locked(path):
        try:
            record = sessions.load(path)
        except sessions.UnusableRecord as exc:
            return [str(exc)]
        warnings = _set_aside(record, sessions.sessions_dir(work_dir), issue)
        if warnings:
            sessions.save(path, record)
    return warnings


def _set_aside(record: dict, directory: Path | None, issue: int) -> list[str]:
    """Set aside the sessions and the runs of ``record``, an earlier setup's: kept, with their conversations, to be
    resumed on a command that names them, never read as this setup's. One warning line for each: the command that
    removes a session that may still run, and whether a run's process still works, read before the move."""
    stale = sessions.set_aside_sessions(record, directory)
    runs = [(run, sessions.run_works(run)) for run in sessions.runs(record)]
    sessions.set_aside_runs(record)
    sessions.move_told(record)  # the worktree that moved is gone
    return [
        f"an earlier setup of #{issue} left a session that may still run: {entry['title']} (claude rm {entry['id']})"
        for entry in stale
    ] + [
        f"an earlier setup of #{issue} left a {run['phase']} run, set aside: session {run['session_id']}"
        + (", which still works" if works else "")
        for run, works in runs
    ]


def _worktree_kept(stdout: str, branch: str) -> bool:
    """worktree-setup.sh left the worktree as it was: it printed its early-return line.

    A whole line is matched: on the create and rebuild paths git prints
    commit subjects to stdout (``HEAD is now at <sha> <subject>``).
    """
    suffix = f" already set up on {branch} tracking origin/{branch}."
    return any(line.startswith("Worktree ") and line.endswith(suffix) for line in _lines(stdout))


def _from_origin(stdout: str) -> list[str]:
    """The line by which worktree-setup.sh says that it took the branch from origin, or moved it forward; two when
    it also finished the move of a killed setup. Whole lines, as in :func:`_worktree_kept`."""
    return [line for line in _lines(stdout) if line.startswith("From origin: ")]


_MOVED = re.compile(r" moved forward by .*, from (\w+) to (\w+)$")


def _moved(output: str) -> tuple[str, str] | None:
    """The commit that a kept worktree left and the one it reached, in what worktree-setup.sh wrote; over both moves
    when it also finished a killed setup's. ``None`` when it did not move."""
    moves = [found.groups() for line in _from_origin(output) if (found := _MOVED.search(line))]
    return (moves[0][0], moves[-1][1]) if moves else None


def _holds_git(path: Path) -> bool:
    """Whether ``path`` holds a worktree: its ``.git`` exists. An unreadable directory cannot be told
    and counts as holding one: ``worktree-setup.sh`` stops on its permissions, and nothing is taken for gone."""
    if path.is_dir() and not os.access(path, os.R_OK | os.X_OK):
        return True
    return (path / ".git").exists()


_RECOVERY_LINES = ("Removing tracked worktree to recover...", "Removing stale directory to recover...")
_REMOVAL_FAILED = ("Error: 'git worktree remove --force' failed on ", ".")


def _worktree_rebuilt(stdout: str, stderr: str) -> bool:
    """worktree-setup.sh removed the existing worktree to rebuild it: it printed one of its recovery lines,
    and not, with its errors, the one saying the removal failed (the worktree may then still be there).

    Read on a failed run: once removed, the worktree is fresh even if the
    script then fails, so the recorded sessions are an earlier setup's.
    """
    prefix, suffix = _REMOVAL_FAILED
    if any(line.startswith(prefix) and line.endswith(suffix) for line in _lines(stderr)):
        return False
    return any(line in _RECOVERY_LINES for line in _lines(stdout))


def _lines(stdout: str) -> list[str]:
    """The lines of the script's output. Split on "\n" only: splitlines() also splits on separators a
    commit subject can hold."""
    return [line.removesuffix("\r") for line in stdout.split("\n")]


def _usage_error(args: argparse.Namespace) -> str | None:
    if sum([args.issue_number is not None, args.new, args.auto]) != 1:
        return "give exactly one of: an issue number, --new, --auto"
    if args.new and not (args.title and args.body_file and args.labels):
        return "--new needs --title, --body-file and --labels"
    if args.auto and args.no_worktree:
        return "--auto with --no-worktree: a branch-only setup is not pushed, so a later --auto would pick it again"
    if args.new and targets.is_epic([name.strip() for name in args.labels.split(",")]):
        return f"--new with the label {targets.EPIC_LABEL}: an epic is never set up (SPHarness/docs/create-epic.md creates one)"
    if args.despite_blockers and args.issue_number is None:
        return "--despite-blockers needs an issue number"
    if (args.led or args.model is not None) and (args.no_launch or args.no_worktree):
        return "--led and --model are for a session that starts: not with --no-launch nor --no-worktree"
    if args.account is not None and not args.led:
        return "--account is for a phase that this session leads: it needs --led"
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Set a task up: issue, branch, worktree, next phase's session")
    parser.add_argument("issue_number", type=int, nargs="?", default=None, help="An existing GitHub issue")
    parser.add_argument("--new", action="store_true", help="File a new issue first")
    parser.add_argument("--auto", action="store_true", help="Set up the issue what_next.py picks")
    parser.add_argument("--title", default=None, help="Issue title")
    parser.add_argument("--body-file", default=None, help="With --new: the issue body")
    parser.add_argument("--labels", default="", help="With --new: comma-separated labels, the lane included")
    parser.add_argument("--no-worktree", action="store_true", help="Branch only, no worktree, no session")
    parser.add_argument(
        "--no-launch", action="store_true", help="Start no session: the caller starts the phase itself, to lead it"
    )
    parser.add_argument("--led", action="store_true", help="This session leads the phase that starts")
    parser.add_argument("--model", default=None, help="Run the phase that starts on this model, not its agent's")
    parser.add_argument(
        "--account",
        choices=api_mode.ACCOUNTS,
        default=None,
        help="With --led: what pays for the phase, else the mode's",
    )
    parser.add_argument(
        "--short-name",
        default=None,
        help="Two or three words that end the task's session titles (<task branch> <phase word> <short name>)",
    )
    parser.add_argument("--next-cmd", default=None, help="The next phase; by default it follows the lane")
    parser.add_argument(
        "--despite-blockers",
        action="store_true",
        help="Set the issue up even when a blocker is open or was closed as not planned.",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="The task's base branch, when it is not the project's setting base_branch; it must exist on origin.",
    )
    args = parser.parse_args()
    _filed.clear()

    problem = _usage_error(args)
    if problem:
        output_json({"error": "bad arguments", "detail": problem})
        sys.exit(2)

    # The task's sessions run on the harness's environment: build it when the main checkout has
    # none (once per machine), then, on an interpreter without jinja2, re-run on it — before anything is created,
    # since the render below is fatal once the worktree exists.
    problem = harness_env.ensure()
    if problem is not None:
        output_json({"error": "the harness's environment could not be built", "detail": problem})
        sys.exit(1)
    missing = harness_env.reach("jinja2")
    if missing is not None:
        output_json({"error": "the harness's environment is missing", "detail": missing})
        sys.exit(1)

    # An unknown phase would cut a worktree for a launcher that cannot be built.
    if args.next_cmd is not None:
        try:
            resolve_agent_for_next_cmd(args.next_cmd)
        except UnknownPhaseError as exc:
            output_json(
                {
                    "error": f"unknown phase '{exc.value}' — refusing to set up",
                    "detail": "known phases: " + ", ".join(sorted(exc.known)),
                }
            )
            sys.exit(2)

    # Bad settings stop every setup that needs a worktree, before anything is created; a
    # tracked file that cannot give the prefix stops every setup, a branch-only one before its first change.
    # Whether the directory can be created is checked below, only where a worktree will be created.
    main_dir: Path | None = None
    names: task_names.TaskNames | None = None
    setting: str | None = None
    worktrees: Path | None = None
    if not args.no_worktree or args.new:
        main_dir = get_main_worktree()
        names = task_names.require_names(main=main_dir)
        setting = task_base.require_setting(main_dir, names)
        targets.require_classes(main_dir)
        check_base_name(args.base, names)
    if not args.no_worktree:
        assert main_dir is not None
        worktrees = check_worktrees_dir(main_dir)

    account, unread, as_process = api_mode.SUBSCRIPTION, None, False
    if args.led:
        assert main_dir is not None  # --led is never branch-only
        repo = api_mode.Repository(main_dir)
        as_process = api_mode.require_processes(repo)
        account, unread = api_mode.require_choice(repo, args.account)

    # The phase runs on ``claude``, and so do the reviews of every phase, whoever starts the session.
    if not args.no_worktree:
        claude = claude_cli.readiness()
        if claude.why:
            output_json({"error": f"the claude command is {claude.why}", "detail": claude.to_do})
            sys.exit(1)

    launch = not args.no_worktree and not args.no_launch
    header: list[str] = []
    base: str | None = None
    found: _Issue | None = None
    if args.auto:
        issue, why = pick_auto()
        header.append(f"Auto-picked #{issue} — {why}")
    elif args.new:
        assert main_dir is not None and setting is not None  # read for every --new
        if worktrees is not None:
            # A brand-new issue has no worktree yet: its directory is checked once, before the issue is filed.
            check_creatable(worktrees)
        given = args.labels.split(",")
        body = read_new(args.body_file, [name for name in given if not task_base.is_base_label(name)])
        check_next_cmd(args.next_cmd, given)
        # The base exists on origin and its label in the repository before the issue is filed.
        base = args.base or setting
        check_on_origin(main_dir, base)
        _labelled(task_base.ensure_label(base))
        labels = task_base.edited(given, base)
        issue = create_new(args.title, body, labels)
        found = _Issue(args.title, labels)
    else:
        issue = args.issue_number

    work: Path | None = None
    if main_dir is not None and worktrees is not None:
        assert names is not None  # read with main_dir when a worktree is wanted
        branch = names.branch(issue)
        # A worktree git already lists for the branch, under its own name, is the task's wherever it is, while
        # it holds its .git: the settings place the new ones and those that lost it (deleted,
        # or recreated since). Asked here, read-only, before anything is created: the directory the worktree
        # is in, or will be created or rebuilt in, must be creatable.
        listed = worktree_of_branch(branch, main_dir)
        work = worktrees / branch
        if listed is not None and listed.name == branch and _holds_git(listed):
            work = listed
        if not args.new:
            check_creatable(work.parent)

    if found is None:
        found = read_existing(issue)
        check_declaration(issue, found.title, found.labels)
        check_next_cmd(args.next_cmd, found.labels)
        if found.links is not None and not args.despite_blockers:
            check_links(issue, found.links, rerun_despite_blockers(args, issue))
    labels, links_warning = found.labels, found.links_warning
    lane = _lane(labels)
    next_cmd = args.next_cmd or first_phase(lane)

    if main_dir is None:
        # A branch-only setup of an existing issue: after the lane and blocker checks, before git fetch.
        main_dir = get_main_worktree()
        names = task_names.require_names(main=main_dir)
        setting = task_base.require_setting(main_dir, names)
        targets.require_classes(main_dir)
        check_base_name(args.base, names)
    assert names is not None and setting is not None
    branch = names.branch(issue)
    on_origin = False
    if base is None:
        # An existing issue's base, checked and labelled before git fetch.
        base, labels, on_origin = resolve_base(main_dir, issue, branch, labels, args.base, setting, names)
    fetched = run_git(["fetch", "origin"], cwd=str(main_dir), check=False)
    if fetched.returncode != 0:
        output_json({"error": "could not fetch origin", "detail": fetched.stderr.strip()})
        sys.exit(1)
    # Before the worktree: a session left by an earlier setup of this issue
    # is removed and set aside in the record, so it is not taken for this task's.
    swept = sweep.sweep_and_warn(main_dir)

    worktree_kept = False
    from_origin: list[str] = []
    moved: tuple[str, str] | None = None
    warnings = [f"issue #{issue} is closed; to open it again: gh issue reopen {issue}"] if found.closed else []
    if args.no_worktree:
        placed = _place_branch(main_dir, branch, base, on_origin=on_origin)
        if placed.error is not None:
            output_json({"error": "Failed to create branch", "detail": _with_sessions(placed.error, swept)})
            sys.exit(1)
        from_origin += [placed.from_origin] if placed.from_origin else []
        warnings += [placed.warning] if placed.warning else []
        work_dir = str(main_dir)
    else:
        # The worktree worked out, and its directory checked, before anything was created.
        assert work is not None  # set with main_dir when a worktree is wanted
        # Absent before the run, the worktree is fresh whatever the script answers:
        # a path without .git held none (the script may remove a
        # directory recreated there). A failed run also made it fresh when it had
        # removed it to rebuild it.
        worktree_absent = not _holds_git(work)
        setup_script = main_dir / "SPHarness" / "scripts" / "worktree-setup.sh"
        result = subprocess.run(
            # The script may remove the worktree by whose link this one runs.
            ["bash", str(setup_script), branch, str(work.parent), base, str(main_dir), harness_env.running(main_dir)],
            capture_output=True,
            text=True,
            cwd=str(main_dir),
            env=bricks.environment(main_dir),
        )
        if result.returncode != 0:
            fresh = worktree_absent or _worktree_rebuilt(result.stdout, result.stderr)
            stale_sessions = (
                _forget_sessions(str(main_dir), issue)
                if fresh
                else _note_move(str(main_dir), issue, _moved(result.stderr))
            )
            output_json(
                {
                    "error": "Worktree setup failed",
                    "detail": _with_sessions(
                        (result.stderr.strip() or result.stdout.strip())
                        + "".join(f". Warning: {line}" for line in stale_sessions),
                        swept,
                    ),
                }
            )
            sys.exit(1)
        # The script keeps a worktree only when it is already set up; every
        # other exit 0 built a new one, so the recorded sessions are an earlier setup's.
        worktree_kept = _worktree_kept(result.stdout, branch)
        from_origin = _from_origin(result.stdout)
        moved = _moved(result.stdout)
        work_dir = str(work)

    title = args.title or found.title or f"Issue #{issue}"
    new_worktree = not args.no_worktree and not worktree_kept
    stale_sessions = _prepare_record(work_dir, issue, args.short_name, title, new_worktree=new_worktree, moved=moved)

    # The branch and worktree exist now, so a render failure is fatal: a
    # session would open with no or stale agents. The import is local so a
    # missing jinja2 is caught here.
    try:
        import render_agents  # noqa: PLC0415

        render_context = render_agents.build_render_context(
            work_dir,
            issue=issue,
            title=title,
            labels=labels,
            fetch=False,
            names=names,
            setting=setting,
        )
        render_agents.render_all(work_dir, context=render_context)
    except ImportError as exc:
        _fail_render(
            exc,
            work_dir,
            issue,
            next_cmd,
            launch=launch,
            led=_led_flags(args),
            warnings=[*warnings, *stale_sessions],
            swept=swept,
        )
    except render_agents.RenderError as exc:
        _fail_render(
            exc,
            work_dir,
            issue,
            next_cmd,
            launch=launch,
            led=_led_flags(args),
            warnings=[*warnings, *stale_sessions],
            swept=swept,
        )

    # The lane feeds the pin's effortLevel. A branch-only setup starts no
    # session and prints no launch text.
    launcher_payload = phase_launch.build_payload(
        work_dir,
        issue,
        title,
        next_cmd=next_cmd,
        lane=lane,
        short_name=args.short_name,
        launch=launch,
        led=args.led,
        model=args.model,
        account=account,
        as_process=as_process,
    )

    header += [
        f"Task #{issue} set up.",
        f"  Worktree:  {work_dir}",
        f"  Branch:    {branch}" + ("" if args.no_worktree else "  (HEAD already checked out)"),
        *(f"  {line}" for line in from_origin),
    ]
    if base != setting:
        header.append(f"  Base:      {base}")
    if links_warning:
        header.append(f"  Warning:   {links_warning}")
    header += [f"  Warning:   {line}" for line in [*warnings, *([unread] if unread else []), *stale_sessions]]
    header += [f"  Sessions:  {line}" for line in swept]
    message = "\n".join(header)
    if not args.no_worktree:
        message += "\n\n" + launcher_payload["message"]

    output_json(
        {
            "issue_number": issue,
            "branch": branch,
            "base": base,
            "worktree_path": work_dir,
            "no_worktree": args.no_worktree,
            "links_warning": links_warning,
            **launcher_payload,
            "message": message,
        }
    )


if __name__ == "__main__":
    harness_env.warn_outside()
    main()
