#!/usr/bin/env python3
"""Hand off to the next phase: render the agents, pin the phase, and with ``--launch`` start its session.

A phase ends by calling this script. Without ``--launch`` it renders the
worktree's agents, writes the phase pin and starts nothing; with it, it
then starts the next phase's session in the background and records it
(``launchers/phase_launch.py``).

Usage::

    SPHarness/sph SPHarness/scripts/next_step.py \\
        --next-cmd "/create-plan" \\
        --work-dir /path/to/worktree \\
        --issue 42 \\
        [--launch [--led [--account credits|subscription]] [--model <id>] [--fresh | --resume <id>]]

With ``--launch``, a phase whose latest recorded session has stopped is
resumed, with its whole conversation, when Claude Code still keeps it; a new
session starts only when it cannot be resumed, and the message says which it
did. ``--fresh`` starts a new session instead of a resume; ``--resume <id>``
resumes the recorded session of that short or full id, one that an earlier
setup left included, which is then the task's current session again. No launch
starts, ``--fresh`` included, while a run of the task works, one that an
earlier setup left included, or while a session that an earlier setup left is
open: ``launch_error`` says which, and the way out. Nor does a resume while
that session is open again, or another session open in the worktree may work on
the phase.

The session's name ends with the task's stored short name; with none stored, with the first three words
of ``--title``, by default the issue's title, read on GitHub, else ``Issue #<N>``.

With ``--led``, the session that runs this script leads the phase
(``SPHarness/docs/leading-a-phase.md``): the first message of the phase gives it the
name of that session, where it sends its questions; in an epic, the watch of
that session reads them (``epic_watch.py``). Nothing starts when that name would reach nobody, or another session (``launch_error`` says why).
``--model`` runs the phase on another model than its agent's.

``--account``, with ``--led`` only, is what pays for the phase; without it,
the account of the mode (``api_mode.py``). On the credits, or when the setting
``epic_phases`` is ``"processes"``, a phase that would
start a new session starts none: ``run`` is the command that runs it as a
process (``run_phase.py``). A stopped session is resumed as without it, on the
subscription.

Output: JSON with ``agent``, ``phase_agent_pinned``, ``phase_model``,
``launch_error`` (why the launch failed, else ``null``), ``run`` (else
``null``) and ``message``
(the text to show the user as it is). A failed launch is exit 0.

The worktree's templates render its agents, but when they have none for the
phase handed to (a task that moved its harness to a version older than that
phase): this harness's then render them, so that the phase's agent exists.

With or without ``--launch``, a hand-off then sweeps the repository of
``--work-dir``: the background sessions whose worktree is gone
are removed, and the lines that say so, and the notices of the sessions
found archived, follow the launch text after a blank line. A listing that
cannot be read is a ``warning:`` on stderr. An error exit sweeps nothing.

``--next-cmd`` accepts both ``/create-plan`` and ``create-plan``; it is
resolved through ``launchers/phases.py`` (a static dict, so this script
works from any CWD).

Exit shapes:

- **Argparse errors** (exit 2, stderr banner) — a missing required flag,
  an empty ``--work-dir``.
- **Project settings that cannot give the prefix, or with ``--led`` the
  account or ``epic_phases``** (exit 2) —
  ``{"error": "bad project settings", "detail": ...}`` on stdout and its
  line on stderr, or ``"directory not found"`` for a ``--work-dir`` that
  does not exist; nothing rendered, pinned or started. Checked after
  ``--next-cmd``.
- **A bad phase** (exit 2, JSON ``{"error": "unknown phase", "detail": ...}``
  on stdout, its line on stderr) — an unknown or empty ``--next-cmd``; ``detail`` gives it and the known phases. Checked first.
- **Refusals** (exit 1, JSON ``{"error", "detail"}``
  on stdout) — a plan or an implementation phase that is not of the
  task's lane (``"not a phase of the lane"``), when the labels give one:
  nothing rendered, pinned or started; a phase agent with no model policy row; ``--account
  credits`` with no key command set (``"no key"``); for ``--resume``,
  ``"no such session"`` (the task's record holds none of that id),
  ``"another phase"`` (it is not of the phase of ``--next-cmd``) and
  ``"the session record cannot be used"``, with
  nothing rendered, pinned or started.
- **Programmer errors** — any other exception propagates as a traceback.
"""

from __future__ import annotations

import argparse
import shlex
import sys
from typing import NoReturn

import api_mode  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import phase_launch, sessions, sweep  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    NOT_OF_LANE,
    UnknownPhaseError,
    not_of_lane,
    resolve_agent_for_next_cmd,
)
from models import ModelPolicyError  # type: ignore[import-not-found]

from utils import (  # type: ignore[import-not-found]
    IssueReadError,
    main_checkout_of,
    output_json,
    read_issue,
)


def _refuse(error: str, detail: str) -> NoReturn:
    output_json({"error": error, "detail": detail})
    sys.exit(1)


def _issue_title(work_dir: str, issue: int) -> str | None:
    """The title of ``issue``, read on GitHub, for a task with no stored short name; ``None`` when none is needed or
    GitHub does not give it."""
    if sessions.read(sessions.record_path(work_dir, issue))[0]["short_name"]:
        return None
    try:
        return str(read_issue(issue, "title")["title"])
    except IssueReadError:
        return None


def _check_resumable(args: argparse.Namespace) -> None:
    """Exit 1 when the task's record holds no session ``--resume``, or one of another phase than ``--next-cmd``, or cannot
    be used:
    before anything is rendered, pinned or started. The launch checks it again under the record's lock."""
    try:
        record = sessions.load(sessions.record_path(args.work_dir, args.issue))
    except sessions.UnusableRecord as exc:
        _refuse(sessions.UNUSABLE, str(exc))
    _found, error = phase_launch.named_session(record, args.resume, args.next_cmd)
    if error is not None:
        _refuse(error, f"--resume {args.resume}, for the phase {args.next_cmd} of task #{args.issue}")


def main() -> None:
    # On an interpreter without jinja2, re-run on the harness's; with none, the render warns (below).
    harness_env.reach("jinja2")
    parser = argparse.ArgumentParser(description="Hand off to the next phase; --launch starts its session.")
    parser.add_argument(
        "--next-cmd",
        required=True,
        help=("Phase name for the next step, bare ('create-plan') or with a leading slash ('/create-plan')."),
    )
    parser.add_argument("--work-dir", required=True, help="Worktree the new session should open in")
    parser.add_argument("--issue", type=int, required=True)
    parser.add_argument(
        "--title", default=None, help="Names the session of a task with no short name, in place of the issue's title."
    )
    parser.add_argument(
        "--launch",
        action="store_true",
        help="Start the next phase's session (the user said yes); without it nothing is started.",
    )
    parser.add_argument("--led", action="store_true", help="With --launch: this session leads the phase.")
    parser.add_argument("--model", default=None, help="With --launch: run the phase on this model, not its agent's.")
    parser.add_argument(
        "--account",
        choices=api_mode.ACCOUNTS,
        default=None,
        help="With --led: what pays for the phase, else the mode's.",
    )
    chosen = parser.add_mutually_exclusive_group()
    chosen.add_argument(
        "--fresh",
        action="store_true",
        help="With --launch: start a new session even when one could be resumed; never beside a run that works.",
    )
    chosen.add_argument(
        "--resume",
        metavar="ID",
        default=None,
        help="With --launch: resume the recorded session of this short or full id, one set aside included.",
    )
    args = parser.parse_args()
    if (args.led or args.model is not None or args.fresh or args.resume is not None) and not args.launch:
        parser.error("--led, --model, --fresh and --resume need --launch")
    if args.account is not None and not args.led:
        parser.error("--account needs --led")

    # In main() rather than an argparse ``type=``: this script reports user
    # errors as JSON, and an argparse type error prints a usage banner.
    try:
        agent = resolve_agent_for_next_cmd(args.next_cmd)
    except UnknownPhaseError as exc:
        raise task_names.stop_with("unknown phase", str(exc)) from None

    if not args.work_dir.strip():
        parser.error("--work-dir must be a non-empty path")
    args.work_dir = args.work_dir.strip()
    names = task_names.require_names(args.work_dir)
    if args.resume is not None:
        _check_resumable(args)

    account, unread, as_process = api_mode.SUBSCRIPTION, None, False
    if args.led:
        repo = api_mode.Repository.of(args.work_dir)
        as_process = api_mode.require_processes(repo)
        account, unread = api_mode.require_choice(repo, args.account)

    # Render the worktree's agent files before the handoff payload so the
    # next session opens with fresh definitions. Warn and continue — a render
    # failure must never break a handoff (the payload's
    # `phase_agent_pinned: false` is the second signal). The import is
    # function-local so a missing ``jinja2`` is caught here as ``ImportError``.
    render = harness_env.launched("SPHarness/scripts/render_agents.py", "--work-dir", args.work_dir)
    _render_warn = f"warning: agent render failed; run {shlex.join(render)}"
    # The lane selects the planning orchestrators' model class, hence the
    # pinned effortLevel and ``phase_model``. Bound before the ``try``: when
    # the render raises, the handoff falls back to the no-lane row, and the
    # warning below tells the user to re-render.
    lane: str | None = None
    title = args.title
    try:
        import render_agents  # noqa: PLC0415 — local so a missing jinja2 is caught here

        render_context = render_agents.build_render_context(args.work_dir, names=names)
        lane = render_context.get("lane")
        if render_context.get("issue") == args.issue:  # else its title is another task's, or there is none
            title = title or render_context.get("title")
            refused = not_of_lane(args.next_cmd, lane)
            if refused is not None:
                _refuse(NOT_OF_LANE, refused)
        # The phase's own agent is rendered, even by a worktree whose version predates the phase.
        templates = render_agents.templates_for(args.work_dir, agent)
        render_agents.render_all(args.work_dir, context=render_context, templates_dir=templates)
        if render_context["facts_state"] == "unbound":
            print(
                "warning: agent render is task-agnostic (branch does not "
                f"resolve to a {names.branch('<N>')} issue); run SPHarness/sph SPHarness/scripts/context.py",
                file=sys.stderr,
            )
        elif render_context["facts_state"] == "lookup_failed":
            print(
                "warning: agent render proceeded with lookup_failed task facts; run SPHarness/sph SPHarness/scripts/context.py",
                file=sys.stderr,
            )
    except ImportError as exc:
        print(f"{_render_warn} ({harness_env.explain(exc, 'jinja2')})", file=sys.stderr)
    except render_agents.RenderError as exc:
        print(f"{_render_warn} ({exc})", file=sys.stderr)

    title = title or _issue_title(args.work_dir, args.issue)
    try:
        payload = phase_launch.build_payload(
            args.work_dir,
            args.issue,
            title or f"Issue #{args.issue}",
            next_cmd=args.next_cmd,
            lane=lane,
            launch=args.launch,
            led=args.led,
            model=args.model,
            fresh=args.fresh,
            resume=args.resume,
            account=account,
            as_process=as_process,
        )
    except ModelPolicyError as exc:
        _refuse("no model policy row", str(exc))
    if unread is not None:
        payload["message"] += f"\nWarning: {unread}"
    swept = sweep.sweep_and_warn(main_checkout_of(args.work_dir))
    if swept:
        payload["message"] = "\n\n".join([payload["message"], "\n".join(swept)])
    output_json(payload)
    sys.exit(0)


if __name__ == "__main__":
    harness_env.warn_outside()
    main()
