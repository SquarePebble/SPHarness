"""The launch and the resume of a phase: what the hand-offs run (:func:`build_payload`), what holds a phase back
(:func:`in_the_way`), the command lines of a phase's session, and what the user and the phase are told.

The rules are in ``SPHarness/docs/harness.md``, "The launch", and ``SPHarness/docs/sessions.md``, "The resume" and "The
record, and the sessions' end".
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import harness_env  # type: ignore[import-not-found]
import models  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers import claude_cli, pin, sessions, transcripts  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    PHASE_WORD,
    REPORT_LINE,
    deciding_line,
    phase_name,
    phase_word,
    resolve_agent_for_next_cmd,
)

# --------------------------------------------------------------------------- #
# What is said, and the command lines
# --------------------------------------------------------------------------- #

_BY_HAND = "To start it by hand (such a session is not recorded: archiving it does not stop it):"
_BY_HAND_RESUME = "To resume it by hand:"
_MAY_HAVE_STARTED = "It may have started anyway: look for it with claude agents before starting it by hand."
# The first message of a phase that was resumed, and the line added when its last turn did not end. The agents act on
# them (``SPHarness/docs/led-phase.md``).
RESUMED_LINE = (
    "You were resumed: your process had stopped, and your conversation is kept. Read again the pages you follow, "
    "then go on; ask again a question that was waiting for its answer. Background work that you were waiting for "
    "(reviewers, a command) died with your process: start it again."
)
MOVED_LINE = (
    "Your worktree was moved forward: a setup took the commits that origin had, from {before} to {after}. Read again "
    "what you rely on there, the story included: git diff {before} {after}"
)
TURN_CUT_LINE = (
    "Your turn was cut when your process stopped: first tell the user what it cut (the step you were in, the files "
    "left uncommitted); start again a step whose effects stay in the worktree, and report one that may have acted "
    "outside it (a push, a pull request, a comment, an issue) and wait."
)


def session_title(issue: int | str, next_cmd: str, short_name: str) -> str:
    """``<prefix>_<N> <phase word> <short name>``."""
    return task_names.names().session_name(issue, phase_word(next_cmd), short_name)


def launch_argv(
    agent: str, title: str, next_cmd: str, *, leader: str | None = None, model: str | None = None
) -> list[str]:
    """The launch command, with no model but the one given. With ``leader``, the name of the session that leads the
    phase, its first message makes it led (``SPHarness/docs/led-phase.md``)."""
    led = "" if leader is None else f"[orchestrator] session {leader}\n\n"
    return session_argv(agent, title, f"{led}Start the {phase_name(next_cmd)} phase.", model=model)


def session_argv(
    agent: str,
    title: str,
    message: str,
    *,
    model: str | None = None,
    resume: str | None = None,
    permission_mode: str | None = None,
) -> list[str]:
    """A phase's background session, as its agent, named and with Remote Control, ``message`` its first message. With
    ``resume``, it continues that conversation, under the same id: a phase's process that the user takes over."""
    return [
        "claude",
        "--bg",
        *([] if resume is None else ["--resume", resume]),
        "--agent",
        agent,
        "-n",
        title,
        "--remote-control",
        title,
        *([] if model is None else ["--model", model]),
        *([] if permission_mode is None else ["--permission-mode", permission_mode]),
        message,
    ]


def resumed_message(leader: str | None, ended: bool, moved: Sequence[str] | None = None) -> str:
    """The first message of a resumed session: led by ``leader`` when it is given; the line of the move when its worktree
    was ``moved`` from a commit to another since; the cut line unless its last turn ``ended``."""
    led = "" if leader is None else f"[orchestrator] session {leader}\n\n"
    return led + "\n\n".join([RESUMED_LINE, *moved_lines(moved), *([] if ended else [TURN_CUT_LINE])])


def moved_lines(moved: Sequence[str] | None) -> list[str]:
    """The line that tells a conversation that goes on that its worktree was ``moved``; none when it was not."""
    return [] if moved is None else [MOVED_LINE.format(before=moved[0], after=moved[1])]


def resume_argv(
    agent: str,
    title: str,
    conversation: str,
    message: str,
    *,
    job: bool,
    model: str | None = None,
    permission_mode: str | None = None,
) -> list[str]:
    """The resume of a session whose process stopped, in one of two forms (``SPHarness/docs/sessions.md``, "The record,
    and the sessions' end"). Its job still listed (``job``), it is woken by ``conversation``, the session id it was
    started with, and no other flag. With no job left, its conversation is resumed with its agent, ``title``, ``model``
    and the ``permission_mode`` of the run that a take-over made it from."""
    if job:
        return ["claude", "--bg", "--resume", conversation, message]
    return session_argv(agent, title, message, model=model, resume=conversation, permission_mode=permission_mode)


def manual_command(work_dir: str, argv: list[str]) -> str:
    """One shell line that starts the same session by hand."""
    return f"cd {shlex.quote(work_dir)} && {shlex.join(argv)}"


# --------------------------------------------------------------------------- #
# What already runs, and what is left stopped
# --------------------------------------------------------------------------- #


def leader_address(entries: list[dict[str, Any]] | None) -> tuple[str, str | None]:
    """The address of the session this runs in, for the phase that it is about to lead: its name, the one thing by which
    a session out of the desktop app reaches one of the app. ``("", why there is none)`` when a message sent there would
    reach nobody, or another session. ``entries`` is what :func:`claude_cli.listing` gave: a session of the same name
    whose process stopped counts, since a message sent by that name could go to it."""
    own = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not own:
        return "", "this runs in no session of Claude Code: a led phase needs the session that leads it"
    if entries is None:
        return "", "the running sessions could not be read (claude agents --json), so the phase has no address to ask"
    names = [entry.get("name") for entry in entries if entry.get("sessionId") == own]
    if not names or not isinstance(names[0], str) or not names[0].strip():
        return "", "this session has no name in claude agents --json, so the phase has no address to ask"
    if sum(entry.get("name") == names[0] for entry in entries) > 1:
        return "", f'another open session is named "{names[0]}" too: rename this one, then start the phase again'
    return names[0], None


def sessions_beside(
    entries: list[dict[str, Any]], work_dir: str, record: dict[str, Any]
) -> list[tuple[dict[str, Any], str | None]]:
    """The sessions of ``entries`` that may work where a phase of the task of ``record`` runs, each with its phase
    word, ``None`` when it cannot be told: a recorded session by its id, any other open in ``work_dir`` or below it,
    its phase read in its name. The session that this runs in is left out."""
    recorded = {entry["id"]: PHASE_WORD.get(entry["phase"]) for entry in record["sessions"]}
    found = []
    for entry in entries:
        short, full, name = (entry.get(key) for key in ("id", "sessionId", "name"))
        known = recorded.get(short) if isinstance(short, str) else None
        if known is None:
            if not claude_cli.open_in(work_dir, entry):
                continue
            parsed = task_names.names().parse_session(name) if isinstance(name, str) else None
            known = parsed[1] if parsed is not None and parsed[1] in PHASE_WORD.values() else None
        own = isinstance(full, str) and full == os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not own and not (isinstance(short, str) and claude_cli.is_current_session(short)):
            found.append((entry, known))
    return found


def sessions_of(record: dict[str, Any], word: str | None) -> list[dict[str, Any]]:
    """The current sessions of ``record`` whose phase has the word ``word``: the two implement phases are one."""
    return [entry for entry in record["sessions"] if PHASE_WORD.get(entry["phase"]) == word]


def _beside(
    entries: list[dict[str, Any]] | None, work_dir: str, word: str, record: dict[str, Any], *, others: bool
) -> tuple[str | None, list[str]]:
    """What already runs, of ``entries``, where a phase is prepared for the one who leads it: ``(the id of a session of
    the phase ``word``, or None, the warnings)``, the full id of one opened in the app or in a terminal, which has no
    short one. The warnings name the other sessions open there, but one whose phase is over (:func:`_phase_over`): it
    commits nothing more. Without ``others``, no other session is looked at."""
    if entries is None:
        return None, [
            "the running sessions could not be read (claude agents --json): make sure that none works on this phase "
            "before you start one."
        ]
    warnings = []
    for entry, known in sessions_beside(entries, work_dir, record):
        short, full, name = (entry.get(key) for key in ("id", "sessionId", "name"))
        if known == word and (short or full):
            return short or full, []
        if not others or (known is not None and _phase_over(entry)):
            continue
        which = "session" if known is None else f"{known} session"
        warnings.append(
            f'another {which} is open in this worktree: "{name}" (session {short or full}). Look at what it '
            "does: both would commit here."
        )
    return None, warnings


def _phase_over(entry: dict[str, Any]) -> bool:
    """Whether the phase of the listed session ``entry`` is over (``SPHarness/docs/harness.md``, "The launch"). Its state
    alone does not tell: Claude Code reads it in what the session says, and may take a report for a question."""
    if entry.get("state") == "done":
        return True
    turn = transcripts.last_turn(entry.get("sessionId"))
    return turn is not None and deciding_line(turn.text or "") == REPORT_LINE


def kept_conversation(entries: list[dict[str, Any]], directory: Path | None, entry: dict[str, Any]) -> str | None:
    """The conversation of the recorded session ``entry``: the record's (``sessions.conversation``), else the one that
    ``entries``, the listing, gives its short id: the record lacks it when the listing failed at the first launch."""
    recorded = sessions.conversation(directory, entry)
    if recorded is not None:
        return recorded
    listed = open_as(entries, entry, None)
    full = None if listed is None else listed.get("sessionId")
    return full if isinstance(full, str) else None


def stopped_unrecorded(
    entries: list[dict[str, Any]],
    work_dir: str,
    record: dict[str, Any],
    directory: Path | None,
    word: str | None = None,
) -> list[str]:
    """A warning for each session of ``entries`` that has no process, in ``work_dir`` or below it, and that ``record``
    does not hold, current or set aside: it may wait on a question that nobody would see. With ``word``, those that are
    known to be of another phase are left out."""
    recorded = [
        (each, sessions.conversation(directory, each))
        for each in [*record["sessions"], *sessions.earlier_sessions(record)]
    ]
    stopped = [
        entry
        for entry in entries
        if "pid" not in entry
        and not any(open_as([entry], each, conversation) is not None for each, conversation in recorded)
    ]
    return [
        f"a {'' if known is None else f'{known} '}session that the record of the task does not hold has stopped: "
        f'"{entry.get("name")}" (session {entry.get("id")}), in {entry.get("cwd")}. It may hold a question that waits '
        f"for you: open it to read it, or remove it with claude rm {entry.get('id')}."
        for entry, known in sessions_beside(stopped, work_dir, record)
        if word is None or known is None or known == word
    ]


def resume_command(work_dir: str, issue: int | str, entry: dict[str, Any], *, led: bool) -> str:
    """The command that resumes the recorded session ``entry``; ``led`` by the session that runs it."""
    return shlex.join(harness_env.launched(
        "SPHarness/scripts/next_step.py", "--next-cmd", entry["phase"], "--work-dir", work_dir,
        "--issue", str(issue), "--launch", *(["--led"] if led else []), "--resume", entry["id"],
    ))  # fmt: skip


def own_stopped(
    entries: list[dict[str, Any]],
    work_dir: str,
    issue: int | str,
    record: dict[str, Any],
    directory: Path | None,
    word: str,
    *,
    led: bool = False,
    running: bool = False,
) -> list[str]:
    """The warning, or none, on the latest session of the phase ``word`` that ``record`` holds, when ``entries``, the
    listing, does not show it open and its conversation is kept. It gives the command that resumes it, ``led`` by the
    one who reads it or not; none when the phase is already ``running`` in another session, beside which the launch
    would refuse it."""
    mine = sessions_of(record, word)
    if not mine:
        return []
    latest, conversation = mine[-1], kept_conversation(entries, directory, mine[-1])
    if (
        transcripts.conversation_file(conversation) is None
        or open_as(claude_cli.with_process(entries), latest, conversation) is not None
    ):
        return []
    if running:
        return [
            f'"{latest["title"]}" (session {latest["id"]}), the recorded session of this phase, has stopped, and its '
            "conversation is kept: it may hold a question that waits for you, and the session that runs does not know it."
        ]
    command = resume_command(work_dir, issue, latest, led=led)
    leads = "" if led else " (a session that leads the phase adds --led)"
    return [
        f'"{latest["title"]}" (session {latest["id"]}), the session of this phase, has stopped, and its conversation is '
        f"kept: a new one starts without it. To resume it instead{leads}: {command}"
    ]


def remove_replaced(
    path: Path | None,
    record: dict[str, Any],
    replaced: Sequence[dict[str, Any]],
    work_dir: str,
    issue: int | str,
    *,
    led: bool,
) -> list[str]:
    """Remove the stopped jobs of the recorded sessions ``replaced``, whose place a new session of the phase has just
    taken (``SPHarness/docs/sessions.md``, "The resume"): the lines to show, with the command that resumes each, ``led``
    or not. The conversation of each is saved in ``record``, at ``path``, before its job is removed."""
    if path is None or not replaced:
        return []
    jobs, why = claude_cli.background_sessions()
    if jobs is None:
        ways = ", ".join(f"claude rm {entry['id']}" for entry in replaced)
        return [
            f"the stopped sessions could not be read (claude agents --json --all: {why}): those of the phase that the new "
            f"one replaces may still be listed. Do not open them; remove them with {ways}."
        ]
    stopped = [job for job in jobs if "pid" not in job]
    lines = []
    for entry in replaced:
        conversation = kept_conversation(jobs, path.parent, entry)
        # By its conversation too: a resume by hand, or one that timed out, left it a job of another id.
        held = [job for job in stopped if open_as([job], entry, conversation) is not None]
        stopped = [job for job in stopped if job not in held]
        for job in held:
            failed: str | None = "no conversation of it is kept"
            if transcripts.conversation_file(conversation) is not None:
                sessions.follow_conversation(record, entry, conversation)
                failed = (
                    claude_cli.remove_session(job["id"])
                    if sessions.save(path, record)
                    else "its conversation was not recorded"
                )
            which = (
                f'"{entry["title"]}" (session {job["id"]}), a stopped session of the phase that the new one replaces,'
            )
            lines.append(
                f"{which} was removed from the list, its conversation kept. To resume it, once the new one is closed: "
                f"{resume_command(work_dir, issue, entry, led=led)}"
                if failed is None
                else f"{which} was not removed ({failed}): do not open it, it would work beside the new one; remove it "
                f"with claude rm {job['id']}."
            )
    return lines


def _launch_message(
    *,
    title: str,
    manual: str,
    started: str | None,
    running: str | None,
    removable: bool,
    refused: str | None,
    error: str | None,
    recorded: bool,
    warnings: Sequence[str] = (),
    resumed: bool = False,
    run: str | None = None,
    on_credits: bool = False,
) -> str:
    """``removable``: ``claude rm`` takes the id ``running``. ``refused``: why the launch was not even tried.
    ``resumed``: the session was resumed, with its conversation, rather than started. ``run``: the command of a phase
    that runs as a process, for which no session starts, because of the credits (``on_credits``) or of the setting."""
    said = [f"Warning: {line}" for line in warnings]
    if run is not None:
        why = (
            "On the API credits, as a process" if on_credits else 'As a process (the setting epic_phases: "processes")'
        )
        return "\n".join([f"{why}: no session starts. Run it in the background:", f"  {run}", *said])
    if running is not None:
        line = f'"{title}" is already running (session {running}). Open it and tell it to go on.'
        archived = f"If you archived it, it cannot be opened: remove it with claude rm {running}, then start it again."
        return "\n".join([line, *([archived] if removable else []), *said])
    if refused is not None:
        return "\n".join([f"Not started: {refused}.", *said])
    if started is not None:
        lines = [
            (
                f'Resumed "{title}" (session {started}), with its whole conversation.'
                if resumed
                else f'Started "{title}" (session {started}).'
            )
            + " It is in the desktop app's sidebar and on the phone.",
            f"In a terminal: claude attach {started}",
        ]
        if not recorded:
            lines.append(f"Not recorded: archiving it does not stop it (claude rm {started}).")
        return "\n".join([*lines, *said])
    if error is None:
        return "\n".join([f"Not started. {_BY_HAND}", f"  {manual}", *said])
    by_hand = _BY_HAND_RESUME if resumed else _BY_HAND
    return "\n".join([f"The session did not start: {error}", _MAY_HAVE_STARTED, by_hand, f"  {manual}", *said])


_UNREADABLE = "the running sessions could not be read (claude agents --json): this one may run already"


def _said_of(name: str, manual: str, **what: Any) -> str:
    """What is said of the session ``name``, which leads no phase, and that nothing records."""
    given = {"started": None, "running": None, "removable": False, "refused": None, "error": None, "recorded": True}
    return _launch_message(title=name, manual=manual, **{**given, **what})


def start_session(
    main_dir: Path, name: str, order: str, *, manual: str | None = None, here: bool = False, only_look: bool = False
) -> dict[str, object]:
    """Start the session ``name`` in ``main_dir``, whose first message is ``order``, unless one of that name is listed: a
    session that leads no phase, and that nothing records. ``{"session", "name", "launch_error", "message"}``.

    ``manual`` is the command that ``message`` gives to type, by default the one that failed. ``here``: only a session
    open in ``main_dir`` counts, for a name that another project may have too. ``only_look``: none is started, and
    ``message`` gives that command."""
    argv = ["claude", "--bg", "-n", name, "--remote-control", name, order]
    by_hand = manual or manual_command(str(main_dir), argv)
    # The whole listing: one whose process stopped is woken, with its conversation, by opening it.
    entries = claude_cli.listing()
    if entries is None:
        message = _said_of(name, by_hand, warnings=[_UNREADABLE])
        return {"session": None, "name": name, "launch_error": _UNREADABLE, "message": message}
    known = [entry for entry in entries if entry.get("name") == name]
    listed = next((entry for entry in known if not here or claude_cli.open_in(str(main_dir), entry)), None)
    if listed is not None:
        short, full = listed.get("id"), listed.get("sessionId")
        running = short if isinstance(short, str) else full if isinstance(full, str) else "?"
        message = _said_of(name, by_hand, running=running, removable=isinstance(short, str))
        return {"session": running, "name": name, "launch_error": None, "message": message}
    if only_look:
        return {"session": None, "name": name, "launch_error": None, "message": _said_of(name, by_hand)}
    started, error = claude_cli.launch_session(str(main_dir), argv)
    message = _said_of(name, by_hand, started=started, error=error, recorded=False)
    return {"session": started, "name": name, "launch_error": error, "message": message}


def open_as(entries: list[dict[str, Any]], entry: dict[str, Any], conversation: str | None) -> dict[str, Any] | None:
    """The listed session of ``entries`` that is the recorded session ``entry``: by its short id, or by its
    conversation."""
    return next(
        (
            each
            for each in entries
            if each.get("id") == entry["id"] or (conversation is not None and each.get("sessionId") == conversation)
        ),
        None,
    )


def _own(listed: dict[str, Any]) -> bool:
    """Whether the listed session ``listed`` is the one that this runs in."""
    short, full = listed.get("id"), listed.get("sessionId")
    return (isinstance(full, str) and full == os.environ.get("CLAUDE_CODE_SESSION_ID")) or (
        isinstance(short, str) and claude_cli.is_current_session(short)
    )


def set_aside_open(
    entries: list[dict[str, Any]], record: dict[str, Any], directory: Path | None
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The sessions of ``record`` that an earlier setup left, set aside, that ``entries`` lists open: each entry with its
    listed session."""
    found = []
    for entry in sessions.earlier_sessions(record):
        listed = open_as(entries, entry, sessions.conversation(directory, entry))
        if listed is not None:
            found.append((entry, listed))
    return found


def _set_aside_open(entries: list[dict[str, Any]], record: dict[str, Any], directory: Path | None) -> str | None:
    """Why no phase starts: a session that an earlier setup of the task left still runs where it would; or ``None``. The
    way out named is the listed session's own: ``claude rm`` of its short id, or, opened by hand (no short id), closing
    it. The session that this runs in, when it is such a session, is told so."""
    for entry, listed in set_aside_open(entries, record, directory):
        if _own(listed):
            return (
                f'this session, "{entry["title"]}", is one that an earlier setup of the task left, set aside: it '
                "starts no phase of the task; tell the user, who may resume it as the task's current one"
            )
        short = listed.get("id")
        way = (
            f"remove it with claude rm {short}"
            if isinstance(short, str) and short
            else f"close it (session {listed.get('sessionId')}, opened by hand)"
        )
        return (
            f'"{entry["title"]}", a session that an earlier setup of the task left, is open '
            f"(session {short or listed.get('sessionId')}): both would work in this worktree; {way}, then try again"
        )
    return None


# --------------------------------------------------------------------------- #
# What holds a phase back
# --------------------------------------------------------------------------- #

# The ``error`` of :func:`in_the_way`.
RUN_WORKS = "a run works"
SESSION_OPEN = "a session is open"


def in_the_way(
    entries: list[dict[str, Any]] | None,
    work_dir: str,
    word: str,
    record: dict[str, Any],
    directory: Path | None,
    *,
    new: bool = False,
    own: str | None = None,
) -> tuple[str, str] | None:
    """What holds back the phase ``word`` of the task of ``record``, ``(error, detail)``, or ``None``. What does, for a
    new session, a resume, a run and a take-over: ``SPHarness/docs/sessions.md``, "The resume".

    ``entries``: the sessions that have a process (:func:`claude_cli.with_process`), ``None`` when they could not be
    read; ``directory``: the record's. ``new``: for a new session, a take-over's included. ``own``: the session id of
    the run that is taken over, which does not hold itself back.
    """
    for run, set_aside in [
        *((run, "") for run in sessions.runs(record)),
        *((run, ", set aside by a rebuilt worktree,") for run in sessions.earlier_runs(record)),
    ]:
        if run["session_id"] != own and sessions.run_works(run):
            return RUN_WORKS, f"the {run['phase']} run {run['session_id']}{set_aside} still works"
    left = _set_aside_open(entries or [], record, directory)
    if left is not None:
        return SESSION_OPEN, left
    if entries is None:
        why = "the running sessions could not be read (claude agents --json): one may work in this worktree"
        return None if new else (SESSION_OPEN, why)
    for entry, known in sessions_beside(entries, work_dir, record):
        if known == word or (known is None and not new):
            which = entry.get("id") or entry.get("sessionId")
            return SESSION_OPEN, f'another session is open in the worktree: "{entry.get("name")}" (session {which})'
    return None


def _launch_refusal(
    entries: list[dict[str, Any]],
    work_dir: str,
    word: str,
    record: dict[str, Any],
    directory: Path | None,
    *,
    new: bool = False,
) -> str | None:
    """:func:`in_the_way` for a launch: the detail, with the way out of a run that works."""
    found = in_the_way(entries, work_dir, word, record, directory, new=new)
    if found is None:
        return None
    error, detail = found
    if error != RUN_WORKS:
        return detail
    current = next((run["session_id"] for run in sessions.runs(record) if sessions.run_works(run)), None)
    way = "" if current is None else f", or take it over (run_phase.py --take-over {current})"
    return f"{detail}: wait for its end{way}"


def _resume_refusal(
    entries: list[dict[str, Any]],
    work_dir: str,
    word: str,
    record: dict[str, Any],
    directory: Path | None,
    entry: dict[str, Any],
    kept: str,
) -> str | None:
    """Why the recorded session ``entry``, whose conversation is ``kept``, is not resumed now: it would run beside
    itself, or something else is in the way (:func:`_launch_refusal`); ``None`` when nothing is."""
    listed = open_as(entries, entry, kept)
    if listed is not None:
        return (
            f'the conversation of "{entry["title"]}" is open again (session {listed.get("id") or listed.get("sessionId")})'
            ": open that one rather than resume it"
        )
    return _launch_refusal(entries, work_dir, word, record, directory)


# --------------------------------------------------------------------------- #
# The launch and the resume
# --------------------------------------------------------------------------- #


@dataclass
class _Launch:
    """What a launch did: the session it started or resumed, or why not."""

    title: str
    manual: str
    started: str | None = None
    running: str | None = None
    refused: str | None = None
    error: str | None = None
    resumed: bool = False
    run: str | None = None  # the command that runs the phase as a process, when no session starts


def phase_run_command(work_dir: str, issue: int | str, phase: str, account: str, model: str | None) -> str:
    """The command that runs ``phase`` as a process on ``account``, for a background command of the orchestrator."""
    return shlex.join(harness_env.launched(
        "SPHarness/scripts/run_phase.py", "--work-dir", work_dir, "--issue", str(issue), "--start", phase,
        "--account", account, *([] if model is None else ["--model", model]),
    ))  # fmt: skip


def _taken_mode(record: dict[str, Any], entry: dict[str, Any]) -> str | None:
    """The permission mode of the run that a take-over made the recorded session ``entry`` from, else ``None``."""
    made = {entry["session_id"], entry["id"]} - {None}
    run = next(
        (run for run in [*sessions.runs(record), *sessions.earlier_runs(record)] if run["taken_over"] in made), None
    )
    return None if run is None else run["permission_mode"]


def _resume(
    work_dir: str,
    record: dict[str, Any],
    entry: dict[str, Any],
    conversation: str,
    *,
    agent: str,
    leader: str | None,
    led_dir: Path | None,
    warnings: list[str],
) -> _Launch:
    """Resume the recorded session ``entry`` from ``conversation``, in one of the two forms of :func:`resume_argv`. A
    job that does not have the phase's name is removed first (:func:`_put_back`), and its conversation resumed.
    ``warnings`` receives what was removed.

    On success the entry takes the id printed and the conversation resumed, and is the phase's latest session, a
    set-aside one the task's current one again; its old job, still listed under another id, is removed
    (:func:`_remove_old`). A job woken keeps its id: another one printed is a copy, removed (:func:`_drop_copy`), and
    nothing is resumed. The notices of the phase's archived sessions are settled: a session resumed may take the same id
    again, so the record alone does not say it.
    """
    of_phase = {entry["id"], *(each["id"] for each in sessions_of(record, PHASE_WORD.get(entry["phase"])))}
    jobs, why = claude_cli.background_sessions()
    if jobs is None:
        refused = (
            f"the stopped sessions could not be read (claude agents --json --all: {why}), so the way to resume it "
            "cannot be told: one way would start a copy of it"
        )
        return _Launch(title=entry["title"], manual="", refused=refused, error=refused)
    # Who led it, and the model of its first launch, which that one recorded; else none: its agent's.
    led = (sessions.leaders(led_dir).get(entry["id"]) or {}) if led_dir is not None else {}
    model = led.get("model")
    job = _job_of(jobs, entry["id"], conversation)
    old = next((each for each in jobs if each["id"] == entry["id"] and each is not job), None)
    if job is not None and job.get("name") != entry["title"]:
        # Once the job is gone, nothing else may give its conversation: the record may lack it.
        sessions.follow_conversation(record, entry, conversation)
        refused = _put_back(entry, job, conversation, model, warnings)
        if refused is not None:
            return _Launch(title=entry["title"], manual="", refused=refused, error=refused)
        job = None
    message = resumed_message(leader, transcripts.turn_ended(conversation), record.get("moved"))
    # The session id that the job was started with, as its listing gives it: by another one, Claude Code starts a job.
    woken = job.get("sessionId") if job is not None and isinstance(job.get("sessionId"), str) else None
    argv = (
        resume_argv(agent, entry["title"], woken or conversation, message, job=True)
        if job is not None
        else resume_argv(
            agent,
            entry["title"],
            conversation,
            message,
            job=False,
            model=model,
            permission_mode=_taken_mode(record, entry),
        )
    )
    done = _Launch(title=entry["title"], manual=manual_command(work_dir, argv), resumed=True)
    done.started, done.error = claude_cli.launch_session(work_dir, argv)
    if job is not None and done.started is not None and done.started != job["id"]:
        refused = _drop_copy(entry["title"], job["id"], done.started)
        return _Launch(title=entry["title"], manual="", refused=refused, error=refused)
    if done.started is not None:
        sessions.move_told(record)
        entry["id"] = done.started
        sessions.follow_conversation(record, entry, conversation)
        # The phase as it stands now: its latest session, the one a later launch resumes.
        sessions.bring_back_session(record, entry)
        if led_dir is not None:
            sessions.drop_notices(led_dir, of_phase)
        # Under a new id, it keeps the model and the leader that were recorded under the one it had.
        leads = leader or led.get("leader")
        if leads and led_dir is not None:
            sessions.write_leader(led_dir, done.started, leads, model)
        if old is not None and old["id"] != done.started:
            warnings.append(_remove_old(entry, old, conversation, done.started))
    return done


def _named(job: dict[str, Any]) -> str:
    """How a message says the name that the listing gives ``job``, or that it gives none."""
    return f'named "{job["name"]}"' if job.get("name") else "with no name"


def _begun_before(job: dict[str, Any], conversation: str) -> str:
    """What to say of ``job``, that holds the phase's recorded id without its name, when it was started with another
    conversation than ``conversation``, the one resumed; else ``""``. The listing does not tell whether it is the
    phase's, renamed after a ``/clear``, or one made by hand, with work of its own."""
    began = job.get("sessionId")
    if began == conversation or transcripts.conversation_file(began) is None:
        return ""
    return (
        " The conversation resumed is the one of the phase's last /clear; that session was started with the one before "
        "it, kept too: if you went on with that one by hand, what you did is there "
        f"(claude --resume {began})."
    )


def _put_back(
    entry: dict[str, Any], job: dict[str, Any], conversation: str, model: str | None, warnings: list[str]
) -> str | None:
    """Remove ``job``, that holds the phase of the recorded session ``entry`` without its name, for the caller to resume
    ``conversation`` under it, on ``model`` (``None``: its agent's). ``None``, with a line in ``warnings``, true whether
    that resume then succeeds or fails; or why nothing can be resumed: it could not be removed, or it has a process and
    may be at work."""
    short, was = job["id"], _named(job)
    held = f'the conversation of "{entry["title"]}" is held by a session {was} (session {short})'
    if "pid" in job:
        return (
            f"{held}, which Claude Code has just started again: open it and tell it to go on; or, once its turn has "
            f"ended, remove it with claude rm {short}, then launch again"
        )
    failed = claude_cli.remove_session(short)
    if failed is not None:
        return f"{held}, which could not be removed ({failed}): remove it with claude rm {short}, then launch again"
    more = (
        _begun_before(job, conversation)
        if short == entry["id"]
        else " A /clear made in it is not followed: neither the record nor Claude Code's list tells it."
    )
    warnings.append(
        f"the phase's session was {was} (session {short}). It was removed, its conversation kept, to be resumed as "
        f'"{entry["title"]}" on {"its agent's model" if model is None else f"the model of its first launch, {model}"}.'
        f"{more}"
    )
    return None


def _remove_old(entry: dict[str, Any], old: dict[str, Any], conversation: str, started: str) -> str:
    """Remove ``old``, the job that the record held for the phase of ``entry``, now resumed from ``conversation`` as the
    session ``started``. What to say of it; one that has a process may be at work, and stays."""
    short = old["id"]
    before = "" if old.get("name") == entry["title"] else _begun_before(old, conversation)
    which = f"the phase's old session, {_named(old)} (session {short}),"
    failed = "it runs" if "pid" in old else claude_cli.remove_session(short)
    if failed is None:
        goes_on = "the phase" if before else "its conversation"
        return f"{which} was removed: {goes_on} goes on in the session {started}.{before}"
    beside = "work" if before else "continue the same conversation"
    return (
        f"{which} was not removed ({failed}): do not open it, it would {beside} beside the session {started}; "
        f"remove it with claude rm {short}.{before}"
    )


def _job_of(jobs: list[dict[str, Any]], short: str, conversation: str) -> dict[str, Any] | None:
    """The job that holds the phase for the recorded session ``short``, whose conversation is ``conversation``: the one
    started with that conversation, whatever its id and its name, else the recorded one, which goes on with the
    conversation of its last ``/clear``."""
    holding = [job for job in jobs if job.get("sessionId") == conversation]
    recorded = [job for job in jobs if job["id"] == short]
    both = [job for job in holding if job["id"] == short]
    return next(iter([*both, *holding, *recorded]), None)


def _drop_copy(title: str, short: str, copy: str) -> str:
    """Remove the session ``copy``, that Claude Code started in place of waking the job ``short``, named ``title``, and
    say why nothing was resumed. ``claude rm`` keeps the copy's conversation, which the desktop app would list as a
    second phase: it is marked archived."""
    full = (claude_cli.listed_sessions() or {}).get(copy)
    failed = claude_cli.remove_session(copy)
    conversation = transcripts.conversation_file(full)
    unmarked = (
        "its conversation, not found, could not be marked archived: the desktop app may list it"
        if conversation is None
        else transcripts.archive_conversation(conversation)
    )
    dropped = (
        "it started a copy of it, which was removed"
        if failed is None
        else f"it started a copy of it, which could not be removed ({failed}): remove it with claude rm {copy}"
    )
    return (
        f'Claude Code already runs "{title}" (session {short}), or is starting it again; {dropped}'
        f"{'' if unmarked is None else f'; {unmarked}'}. Launch again in a moment; if the answer is the same, open the "
        f"session (in the app, or claude attach {short}) and tell it to go on"
    )


NO_SUCH_SESSION = "no such session"
ANOTHER_PHASE = "another phase"


def named_session(record: dict[str, Any], given: str, phase: str) -> tuple[dict[str, Any] | None, str | None]:
    """The recorded session that ``--resume given`` names for the phase ``phase``, current or set aside, and ``None``;
    or ``None`` and why it names none: :data:`NO_SUCH_SESSION`, or :data:`ANOTHER_PHASE` for a session of another phase
    word. ``next_step.py`` asks it before it renders, the launch again under the record's lock."""
    found = sessions.find_session(record, given)
    if found is None:
        return None, NO_SUCH_SESSION
    if PHASE_WORD.get(found[0]["phase"]) != phase_word(phase):
        return None, ANOTHER_PHASE
    return found[0], None


def _launch_or_resume(
    work_dir: str,
    record: dict[str, Any],
    done: _Launch,
    argv: list[str],
    *,
    mine: list[dict[str, Any]],
    listed: set[Any],
    entries: list[dict[str, Any]],
    every: list[dict[str, Any]],
    word: str,
    phase: str,
    agent: str,
    leader: str | None,
    model: str | None,
    fresh: bool,
    resume: str | None,
    beside: Path | None,
    warnings: list[str],
    title_shown: str,
    run: str | None,
    unaddressed: str | None,
) -> _Launch:
    """The launch of :func:`build_payload` once nothing refused it: a session of the phase still open (``listed``, the
    ids of the open ones) is pointed to; else the session named by ``resume``, or the phase's latest one unless
    ``fresh``, is resumed when its conversation is kept; else, unless something is in the way (:func:`in_the_way`), a
    new session starts (``argv``), and is recorded, or, given ``run``, none does: the phase runs by that command.
    ``unaddressed``: why this session cannot lead another. ``entries`` are the open sessions of the listing
    ``every``."""
    done.running = next((entry["id"] for entry in reversed(mine) if entry["id"] in listed), None)
    if done.running is not None:
        return done
    target = mine[-1] if mine and not fresh else None
    if resume is not None:
        target, wrong = named_session(record, resume, phase)
        if target is None:
            done.refused = done.error = (
                f"the task's record holds no session {resume}"
                if wrong == NO_SUCH_SESSION
                else f"the session {resume} is of another phase than {phase}"
            )
            return done
    if target is not None:
        conversation = kept_conversation(every, beside, target)
        lost = (
            "the record holds no id of"
            if conversation is None
            else "Claude Code no longer keeps"
            if transcripts.conversation_file(conversation) is None
            else None
        )
        if lost is None and conversation is not None:
            done.refused = done.error = unaddressed or _resume_refusal(
                entries, work_dir, word, record, beside, target, conversation
            )
            if done.error is not None:
                return done
            return _resume(
                work_dir, record, target, conversation, agent=agent, leader=leader, led_dir=beside, warnings=warnings
            )
        if resume is not None:
            done.refused = done.error = f'{lost} the conversation of "{target["title"]}" (session {target["id"]})'
            return done
        warnings.append(f'"{target["title"]}" (session {target["id"]}) was not resumed: {lost} its conversation.')
    done.refused = done.error = _launch_refusal(entries, work_dir, word, record, beside, new=True)
    if done.error is not None:
        return done
    if run is not None:
        done.run = run
        return done
    done.started, done.error = claude_cli.launch_session(work_dir, argv)
    if done.started is not None:
        sessions.move_told(record)
        full = (claude_cli.listed_sessions() or {}).get(done.started)
        sessions.add_session(record, phase=phase, id=done.started, session_id=full, title=title_shown)
        if leader and beside is not None:
            sessions.write_leader(beside, done.started, leader, model)
    return done


def build_payload(
    work_dir: str,
    issue: int | str,
    title: str,
    *,
    next_cmd: str,
    lane: str | None = None,
    short_name: str | None = None,
    launch: bool = False,
    led: bool = False,
    model: str | None = None,
    fresh: bool = False,
    resume: str | None = None,
    account: str = "subscription",
    as_process: bool = False,
) -> dict:
    """Pin the next phase's agent and, with ``launch``, start its session, or resume it (``SPHarness/docs/harness.md``,
    "The launch"; ``SPHarness/docs/sessions.md``, "The resume"). Without ``launch``, ``message`` says what already runs,
    and how to start the phase by hand.

    ``lane`` gives the model and the effort. ``short_name``, else the stored one, else the title's first three words, is
    stored and names the session. ``led``: the session that runs this leads the phase; nothing starts when it has no
    address to give (:func:`leader_address`). ``model`` replaces the agent's own. ``fresh`` starts a new session instead
    of a resume; ``resume`` names the recorded session to resume, current or set aside, by its short or full id. On the
    ``account`` ``"credits"``, since Remote Control refuses an API key, and with ``as_process``, the setting
    ``epic_phases``, a led phase that would start a new session starts none: ``run`` is the command that runs it as a
    process. A stopped session is resumed all the same, on the subscription.

    An unknown phase raises ``UnknownPhaseError``, a ``ValueError``, before anything is written; the pin is written
    before anything is launched. A record that cannot be located or saved never fails the call: a session that started
    without being recorded is reported as such.

    Returns ``agent``, ``phase_agent_pinned``, ``phase_model``, ``launch_error`` (why the launch failed, else ``None``),
    ``run`` (else ``None``) and ``message`` (the text to show the user as it is).
    """
    agent = resolve_agent_for_next_cmd(next_cmd)
    phase = phase_name(next_cmd)
    # ``agent`` is a PHASE_TO_AGENT value here, and every one has a policy
    # row (SPHarness/tests/test_models.py). The model is resolved BEFORE the
    # settings write: a class lacking a model row would otherwise leave the
    # pin written and then raise.
    model_class = models.resolve(lane, agent)
    effort = models.effort_for(model_class)
    phase_model = models.model_for(model_class)
    limit, limit_warning = pin._context_limit(work_dir, agent)
    pinned = pin._write_phase_agent(work_dir, agent, effort, limit)
    if limit is not None and not pinned:
        # Said here too: nobody is shown the error output, where the write says why.
        limit_warning = (
            f"the context limit of this phase could not be written in {Path(work_dir) / '.claude' / 'settings.local.json'}: "
            "it has none, or an earlier one. If that file is damaged or is a link, repair or remove it, then run this again."
        )

    path = sessions.record_path(work_dir, issue)
    # The guard's files and the leaders sit beside the record (``sessions.sessions_dir``).
    beside = None if path is None else path.parent
    # Load, check, launch and save under the record's lock: a second hand-off
    # of the task waits, then sees the session this one started.
    with sessions.locked(path):
        unusable = None
        try:
            record = sessions.load(path)
        except sessions.UnusableRecord as exc:
            record, unusable = sessions.empty(), str(exc)
        name = sessions.resolve_short_name(record, short_name, title)
        title_shown = session_title(issue, phase, name)
        leader = None
        warnings: list[str] = []
        # One session per phase word — the two implement phases share one worktree.
        word = phase_word(phase)
        mine = sessions_of(record, word)
        earlier = sessions.earlier_sessions(record)
        refused = unusable if launch else None
        looked = refused is None and pin._is_linked_worktree(work_dir)
        # Listed once for all that follows, and only when something below reads it.
        reads = led or looked or (launch and (mine or earlier or resume))
        every = claude_cli.listing() if refused is None and reads else []
        entries = None if every is None else claude_cli.with_process(every)
        done = _Launch(title=title_shown, manual="", refused=refused, error=refused)
        by_process = led and (account == "credits" or as_process)
        run = phase_run_command(work_dir, issue, phase, account, model) if by_process else None
        unaddressed = None
        if led and refused is None:
            leader, unaddressed = leader_address(every)
            # A process has no address to be given: only a session to resume needs one then.
            done.refused = done.error = unaddressed if run is None else None
        argv = launch_argv(agent, title_shown, phase, leader=leader or None, model=model)
        done.manual = manual_command(work_dir, argv)
        if launch and done.error is None and entries is not None:
            done.refused = done.error = _set_aside_open(entries, record, beside)
        if looked and done.error is None:
            # An earlier setup's session that is open is named as such, never as the phase that runs.
            aside = set_aside_open(entries, record, beside) if entries is not None else []
            # A plain launch says nothing of the other sessions: the user, who starts the next phase, knows them.
            done.running, warnings = _beside(
                None if entries is None else [each for each in entries if not any(each is open_one for _entry, open_one in aside)],
                work_dir, word, record, others=led or not launch,
            )  # fmt: skip
            warnings += [
                f'"{entry["title"]}", a session that an earlier setup of the task left, set aside, is open in this '
                f"worktree (session {listed.get('id') or listed.get('sessionId')}): it is not the task's current one."
                for entry, listed in aside
                if not _own(listed)
            ]
        if limit_warning is not None:
            warnings.append(limit_warning)
        if unusable is None:
            warnings += stopped_unrecorded(every or [], work_dir, record, beside, word)
        elif not launch:
            warnings.append(f"{unusable}.")
        if looked and not launch and every is not None:
            warnings += own_stopped(every, work_dir, issue, record, beside, word, running=done.running is not None)
        listed = {entry.get("id") for entry in entries or []}
        if launch and done.error is None and done.running is None:
            if entries is None and (mine or earlier or resume):
                recorded_id = mine[-1]["id"] if mine else resume or earlier[-1]["id"]
                done.refused = done.error = (
                    "the running sessions could not be read (claude agents --json), and a session of the task "
                    f"is recorded ({recorded_id}): not starting a second one"
                )
            else:
                done = _launch_or_resume(
                    work_dir, record, done, argv, mine=mine, listed=listed, entries=entries or [], every=every or [], word=word,
                    phase=phase, agent=agent, leader=leader or None, model=model, fresh=fresh, resume=resume,
                    beside=beside, warnings=warnings, title_shown=title_shown, run=run, unaddressed=unaddressed,
                )  # fmt: skip
                if fresh and done.started is not None:
                    warnings += remove_replaced(path, record, mine, work_dir, issue, led=led)
        recorded = path is not None and unusable is None and sessions.save(path, record)

    return {
        "agent": agent,
        "phase_agent_pinned": pinned,
        "phase_model": phase_model,
        "launch_error": done.error,
        "run": done.run,
        "message": _launch_message(
            title=done.title,
            manual=done.manual,
            started=done.started,
            running=done.running,
            removable=done.running in listed,
            refused=done.refused,
            error=done.error,
            recorded=recorded,
            warnings=warnings,
            resumed=done.resumed,
            run=done.run,
            on_credits=account == "credits",
        ),
    }
