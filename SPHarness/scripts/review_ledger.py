#!/usr/bin/env python3
"""Deterministic review-finding ledger.

The implement agents (``sph-implement-task``, ``sph-implement-setup-task``)
run the review loop on their own PR and record every finding, decision
and state change of its rounds in
``docs/stories/<prefix>-<N>.review_ledger.json`` through this script — the
single writer. Every subcommand takes ``--issue N [--root PATH]`` and
prints JSON.

The loop, one command per step:

- ``next-round`` says what to do next (``action``), with the findings to
  fix or the question to ask;
- ``start-round`` syncs the branch with origin, opens a round, names
  its reviewers (``roster``, kept in the round) and writes the prompt of
  each, the round's ``brief``;
- ``consolidate`` keys the merged reviewer findings and writes the
  finding verifier's prompt and input files; ``missing``: the reviewers
  of the round that gave no report;
- ``add`` records the verifier's answer (``--fallback``: no answer), then
  does what ``triage`` does;
- ``triage`` applies the default decisions, and closes the round when none
  is left to the user; ``set`` records the user's —
  on an open finding, or a change of an accepted one or of one that the
  user decided;
- ``close-round`` commits the round; ``--fixed`` names the accepted
  findings whose fix is committed, the only ones that a stop of the loop
  counts as done (``--fixed-late``: a fix made after the last round of a
  factory loop, that no review read);
- ``cap`` records the user's stop, at any moment (``--decision finish``),
  one more round at the cap (``extend``), or the end of a factory loop's
  unreviewed fix (``fixed``); its own ``--fixed`` names the fixes that no
  ``close-round`` named;
- ``followups`` lists what the loop leaves behind, ``followup`` files one
  as a linked issue or drops it;
- ``finish`` commits, pushes and posts the PR comment, or updates it;
- ``show`` prints the ledger.

``run_reviewers.py --round`` runs the first four of a round
(:func:`answer`). ``add``, ``triage``, ``close-round`` and ``cap`` give, in
``next``, the answer of ``next-round`` once they are done: ``null`` while a
finding of the round waits for the user. What fails once the round or the
decision is recorded, a commit or ``next-round`` itself, is in ``next``,
whole, and the command exits 0.

Convergence: from round 3 on only a ``must-fix`` is fixed or asked
about, and a fix that the user chose and that a check finds missing,
whatever its severity: it is made again without asking, but for a new
question on it. From round 3 on too, reviewers read a fix only when it is
a serious one (a ``must-fix``, or a finding that is grave if true and that
the user has fixed) or a large one (``LARGE_FIX_LINES``; the lines of tests
count in a rework of tests alone, ``review_loop.changes._reworks_tests``); any other fix, one
that touches no code included, opens a ``check`` round — the verifier alone,
no reviewer. The round cap is extended only while a fix is waiting.

What a round reads after round 1, and what opens one, is what the task
itself changed since the last round (``review_loop.changes._own_changes``): a merge of the
base counts only for what was solved by hand in it. Once a round leaves
nothing to fix, only new code of the task opens another; the comment on the
pull request says what no round read. When git cannot tell the task's
changes apart, the round is full.

A breach of a principle of the project, told by its title (``Principle:``,
after an optional ``[discuss] ``), is always the user's: ``add`` refuses a
verified answer that would fix, skip or settle it without asking them, or
hide it behind another finding. The fix that they chose is made again like
any other when a check finds it missing. A breach has no follow-up: a stop of the loop is
refused until the user decided about one still to fix, and the answer to a question that
names it (``ask-user``) records it as kept.

The lane: ``start-round`` records the task's lane in the ledger
(``"lane"``) when it opens round 1 from the issue's labels. A factory
lane (``*-factory``) has a shorter loop: round 1, then at most a
``check`` round 2 of round 1's must-fix fixes; the fixes left at the end
of the reviews are made with no further review (``fix-then-finish``,
then ``cap --decision fixed``, refused until each one is named as
fixed), and code committed after the last round is not reviewed — CI
judges it. A review that the user asks for (``--force-full``) is served all
the same. A ledger without a lane follows the product rules.

Round lifecycle = git: a *finished* round has the ledger clean vs
``HEAD``; a *started* round has it dirty (or untracked) with >= 1 round
— or, after the last round was recorded, holds decisions or follow-up
records not yet committed.

Exit codes: 0 ok; 1 invalid input / transition / unknown ID / not a repo
/ wrong lifecycle state / a git or GitHub call failed (argparse errors
too); 2 corrupt ledger, project settings that cannot give the prefix
or the base (``bad project settings``, or ``directory not found`` for a
``--root`` that does not exist, its line on stderr), or an unexpected
error of a command, a write that failed included (``unexpected error``,
its ``detail``, the traceback on stderr). On exit 1/2 stdout
carries ``{"error": "...", ...}``, with a ``hint`` when the next step is
known.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from collections.abc import Callable
from typing import Any, NoReturn

import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from review_loop import vcs  # type: ignore[import-not-found]
from review_loop.cap import cmd_cap  # type: ignore[import-not-found]
from review_loop.decisions import cmd_close_round, cmd_set, cmd_triage  # type: ignore[import-not-found]
from review_loop.finish import cmd_finish, cmd_show  # type: ignore[import-not-found]
from review_loop.followups import cmd_followup, cmd_followups  # type: ignore[import-not-found]
from review_loop.next_action import cmd_next_round  # type: ignore[import-not-found]
from review_loop.recording import cmd_add, cmd_consolidate  # type: ignore[import-not-found]
from review_loop.rounds import cmd_start_round  # type: ignore[import-not-found]
from review_loop.store import LedgerError, _Ctx  # type: ignore[import-not-found]


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise LedgerError(1, f"usage: {message}")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="review_ledger.py", description="Review-finding ledger")
    sub = parser.add_subparsers(dest="cmd", required=True, parser_class=_Parser)

    def common(name: str) -> argparse.ArgumentParser:
        sp = sub.add_parser(name)
        sp.add_argument("--issue", type=int, required=True)
        sp.add_argument("--root")
        return sp

    sr = common("start-round")
    sr.add_argument(
        "--force-full",
        action="store_true",
        help="the review that the user asks for: a full round, in a factory task too, whatever changed",
    )
    sr.add_argument(
        "--bug-product",
        action=argparse.BooleanOptionalAction,
        help="override the roster: the bug × product lane's reviewers, or not (default: read from the issue's labels)",
    )
    sr.add_argument(
        "--fixed-no-commit",
        action="store_true",
        help="the accepted findings are fixed although no commit shows it "
        "(a full round 2; from round 3 on, what the changes since the last round call for)",
    )
    common("next-round")
    common("consolidate")
    ad = common("add")
    ad.add_argument("--fallback", action="store_true", help="the verifier gave no usable answer: record unverified")
    common("triage")
    st = common("set")
    st.add_argument("--id", required=True)
    st.add_argument("--to", required=True, choices=("accepted", "rejected"))
    st.add_argument("--by", choices=("user",), help="required with --to rejected: whose decision is recorded")
    st.add_argument("--note")
    st.add_argument(
        "--followup",
        action="store_true",
        help="with --to rejected --by user: keep the finding for a follow-up issue "
        '(with --note, only one that starts with "orchestrator\'s answer:")',
    )
    cr = common("close-round")
    cr.add_argument(
        "--fixed",
        metavar="F-x,F-y",
        help="the accepted findings whose fix is committed: one that is not named is not fixed; "
        "run it again to add one",
    )
    cr.add_argument(
        "--fixed-late",
        metavar="F-x,F-y",
        help="the same, for a fix made after the last round of a factory task, of a finding that this round did not "
        "check: the pull request's comment names it as not reviewed",
    )
    cp = common("cap")
    cp.add_argument(
        "--decision",
        required=True,
        choices=("finish", "extend", "fixed"),
        help="finish: stop the loop, at any moment; extend: one more round, at the cap (product); "
        "fixed: a factory task's last fixes are committed, unreviewed, and each one is named",
    )
    cp.add_argument(
        "--fixed",
        metavar="F-x,F-y",
        help="with --decision finish or fixed: the accepted findings whose fix is committed and that close-round --fixed "
        "did not name; finish leaves the others as follow-ups, fixed is refused while one is missing",
    )
    cp.add_argument("--note")
    sh = common("show")
    sh.add_argument("--format", choices=("json", "md"), default="json")
    sh.add_argument("--head")
    common("followups")
    fu = common("followup")
    fu.add_argument(
        "--keys", required=True, help="comma-separated candidate keys of `followups`: one issue, or one drop"
    )
    fu.add_argument("--drop", metavar="REASON", help='drop the group, with the reason ("not yet" is one)')
    fu.add_argument("--title", help="file the group: the issue title (its body is read from stdin)")
    fu.add_argument("--kind", choices=targets.KINDS, help="file the group: bug when any item is a defect")
    fu.add_argument("--target", choices=targets.TARGETS, help="where the work lands (default: the task's own area)")
    common("finish")
    return parser


_COMMANDS = {
    "next-round": cmd_next_round,
    "start-round": cmd_start_round,
    "consolidate": cmd_consolidate,
    "add": cmd_add,
    "triage": cmd_triage,
    "set": cmd_set,
    "close-round": cmd_close_round,
    "cap": cmd_cap,
    "show": cmd_show,
    "followups": cmd_followups,
    "followup": cmd_followup,
    "finish": cmd_finish,
}


def answer(
    argv: list[str] | None, protected: frozenset[str], read: Callable[[], str] = lambda: sys.stdin.read()
) -> tuple[int, Any]:
    """The exit code and the answer of one command, its input given by ``read``, for another script too: its ``main``
    checked the settings, and gives the ``protected`` branches. An unexpected error is exit 2: a 1 may be the fault of the
    input, which the caller then asks for again."""
    try:
        args = build_parser().parse_args(argv)
        return 0, _COMMANDS[args.cmd](_Ctx(vcs.resolve_root(args.root), args.issue, protected, read), args)
    except LedgerError as exc:
        return exc.code, exc.payload
    except Exception as exc:
        traceback.print_exc()
        return 2, {"error": "unexpected error", "detail": f"{type(exc).__name__}: {exc}"}


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        names = task_names.require_names(args.root)  # --root, else the current directory: the same repository
        setting = task_base.require_setting(project_settings.main_checkout_of(vcs.resolve_root(args.root)), names)
    except LedgerError as exc:
        code, out = exc.code, exc.payload
    else:
        code, out = answer(argv, task_base.protected(setting))
    print(out if isinstance(out, str) else json.dumps(out, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
