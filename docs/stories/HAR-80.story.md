# HAR-80 — A lost phase is resumed with its conversation, and a rebuilt worktree sets nothing aside in silence

A task of the epic #47, cut from #72 (#72's D3). It holds #52's F-029. Its blockers, #52 and #72, are merged.

## Problem

On 2026-12-21 the implementation of a task of an epic vanished overnight: its session's process ended. A new session
was started from the story and a summary (`SPHarness/docs/lead-epic.md`, "Take an epic over", step 4: "no session is
left: start its phase again"). Yet the old conversation, which held everything the phase had read, tried and decided,
could still have been resumed. The cause is in the harness: `next_step.py --launch` starts a new session whenever the
phase's recorded session is no longer listed. The notice of an archived session gives that same command. And
`SPHarness/docs/harness.md` says that `claude --bg --resume <session id>` wakes a stopped session, but that "no
pipeline command does it".

When a task's worktree is built again, `setup_task.py` moves the earlier setup's `claude -p` runs to the record's
`earlier_runs` without a word, even a run whose process still works. `run_phase.py --start` then no longer refuses
beside it, so a second process may run beside a live one in the same worktree (#52's F-029). The earlier setup's
sessions are worse off: the sweep removes those whose worktree is gone and drops them from the record, and the setup
forgets the rest. None of them can be found again to be resumed.

Principle 2: nothing that matters is lost without the user knowing.

## Goal

A phase whose session or process is gone, with its conversation kept, is resumed with its whole conversation, in the
mode it ran in, as the task's record says. It is started again only when its conversation cannot be resumed. The
command that starts a phase does this by itself, for the user by hand and for the orchestrator alike. A rebuilt
worktree names every run and session it sets aside. They stay in the record and can be resumed later, but only on a
command that names them. A resume never starts beside the session it resumes, a working run of the task or another
session of the phase; no launch starts beside a set-aside session that runs; no run starts beside a set-aside run
that works.

## Out of scope

- The account a phase runs on (subscription or API credits): #70 adds it, after the epic (order O-4 of #47). The
  resume of a run then carries it too; this task only keeps the place for it (Follow-ups).
- A session opened by hand (in the desktop app, or with the manual line): it is not recorded, so nothing knows it to
  resume it. The same holds today.
- A conversation that Claude Code no longer keeps: the phase is started again, as today, and the launch says so.
- The reviewers of a cut phase: they died with it. The cut line tells the resumed phase to start such a step again
  (D1).
- The finish: its own sweep removes a set-aside session left running in the worktree, which is a ghost once the
  worktree is gone, as today.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | **The usual launch resumes by itself.** `next_step.py --launch`, with or without `--led`, resumes the phase's recorded session when it has stopped and its conversation is kept: the whole conversation, its agent, its name and Remote Control. It starts a new session only when it cannot resume, and says which it did. The command of the archived notice is that same launch, so it resumes too. `--fresh` starts a new session anyway. **The resume refuses** while the old session is in fact still running, as a live process or a session open in the same worktree, so that two sessions never run there: it says so, and starts nothing. **The resumed phase's first message** says that it was resumed and that it must read again the pages it follows. When its last turn did not end, the message also says what was cut, as #52's D22 does for a take-over (the user's answer through the orchestrator, question 1 of the intake: "A, with the two precisions", 2026-12-22; it replaces an earlier answer that the user had clicked by mistake) | The incident happened because the obvious command started over; with this, the obvious command does the right thing (principles 2 and 4). `--fresh` keeps a clean start for a conversation that went wrong. Two sessions in one worktree would both commit there. A running session follows a fixed page only once it reads the page again (#72's trial) | A separate resume command, which whoever forgets it skips, as on 2026-12-21; a resume with no refusal; a first message that says nothing of the cut |
| D2 | **Not cut short**: no cap on the review rounds below the method's, and no shortcut (order O-2 of epic #47, the user, 2026-12-21: "#80 is not cut short"; the user calls it difficult and very important). Nothing of the issue's scope is dropped | The user's order | — |
| D3 | **Each phase is resumed in the mode it ran in, read from the task's record, never from memory.** A session as a session, in one of two forms (C-4). When Claude Code still lists its job, stopped (`claude agents --json --all`), it is woken by `claude --bg --resume <conversation id> <message>`, with no other flag, which keeps its agent, its name and Remote Control (`harness.md`). When its job was removed (`claude rm`, by the sweep or the archive guard), only its conversation is left. It is then resumed in the form of the take-over (`session_argv` with `resume`): the phase's agent, the session's title as name and Remote Control, and the model of its first launch when one was recorded. A `claude -p` process is resumed through `run_phase.py --resume`, with the model and permission mode of its run, as today (the issue's scope; the two forms: planner's call) | With flags, Claude Code starts a copy of a job that still exists or loses the agent's model (`harness.md`); with no job, the no-flag form has nothing to keep, and the take-over's form is the one already tried. The record is the one place that knows the mode | Resuming every phase as a session; one form for both cases; a mode the orchestrator remembers |
| D4 | **A set-aside run or session is never resumed by itself**, only on a command that names it: `next_step.py --launch --resume <id>` for a session, `run_phase.py --resume <session id>` for a run. Resuming it makes it the task's current one again: once the resume has started, it moves back from `earlier_sessions` or `earlier_runs` to `sessions` or `runs`. A resume that fails leaves it set aside. `run_phase.py --wait` and `--take-over` refuse a set-aside run. Nothing reads one as the task's current session or run before that. The lead resumes one only on the user's word (planner's call, shown to the user at intake and not reopened; the issue: "never acted on as the task's current run"; `--wait` and `--take-over` left out at review, round 1) | An earlier setup's question must never be answered as the current one's (#52's D23). An explicit command keeps it the user's choice, and one command is the only way back | Resuming the earlier setup's phase after a rebuild by itself; set-aside entries that can never be resumed; following or taking over a set-aside run, whose outcome the lead would read as the current phase's |
| D5 | **The sessions that a rebuild forgets are set aside, as the runs are.** The record gains `earlier_sessions`, in the form of `sessions`. The sweep moves there the sessions it removed because their worktree is gone, where today it drops them. A setup that builds a fresh worktree moves there the sessions still recorded, where today it forgets them; its warning about each stays. When a session is set aside, its entry's `session_id` becomes its conversation id (D6), read before the sweep deletes the guard's files. Setting aside never creates a record that does not exist or cannot be used, as `drop_sessions` today (planner's call, shown at intake and not reopened) | The issue: "a session that the rebuild forgot can be resumed too". `claude rm` removes the job, not the conversation (checked by the trial, AC-14). The guard's `.cleared` file is deleted with the session's guard state, and a finished task's record must not come back | Keeping today's drop |
| D6 | **The resumed session is the latest recorded session of the phase.** The launch looks at the latest current entry of the phase's word, and only that one. An older entry, or a set-aside one, is resumed only by `--resume <id>`. Its conversation is the session id that the archive guard recorded at its last `/clear`, else the record's `session_id`. Once resumed, the entry's `id` is the one that the launch printed, and its `session_id` the conversation that was resumed (planner's call) | The latest one is the phase as it stood; an older one was left behind on purpose (a `--fresh`, a restart). A `/clear` gives the session a new id, which the guard already records; written into the entry, it survives a new short id and the removal of the guard's files | Trying each older entry in turn |
| D7 | **"Its conversation is kept"** means that its transcript, `<id>.jsonl`, is found under Claude Code's projects directory, where `last_message` already reads it. An entry with no full session id cannot be resumed. Then the launch starts a new session and says why, and `--resume <id>` refuses (planner's call) | The one sign that `--resume` will find the conversation; Claude Code promises no other | Trying `claude --resume` and reading its failure: it would start a session on the wrong path |
| D8 | **A turn counts as ended only when its conversation shows it.** The reader skips the lines that are not messages (system, hook, summary entries) and looks at the last message. The turn ended when that message is the assistant's with `stop_reason` `end_turn`, or when it ends on an unanswered call of the question tool (`AskUserQuestion`): the phase was waiting for an answer. Otherwise, including a transcript that cannot be read, the first message carries the cut line (planner's call) | A cut line on a turn that had ended costs one look at `git status`; a turn cut without the line loses work silently (principle 2). A phase that waits on a question card was not cut: the resumed line asks it to ask again | The cut line only when the cut is proven; a waiting question read as a cut |
| D9 | **`run_phase.py --resume` adds the same two lines**, the resumed line and the cut line, after the orchestrator's message, when the run's last turn did not end. That is the rule `--wait` and `--take-over` already use: an outcome written with `_did_not_end`, or a run whose process is gone with no outcome, whose events are then read as `take_over` reads them, its outcome written. A turn that ended on a question gets its answer and no line (the user's precision of D1, "the resumed phase's first message also says what was cut, as #52's D22 does for a take-over", read as covering a resumed run: D22 is about runs, and the issue's scope resumes processes too; confirmed by the user through the orchestrator at the alignment check, question 4: "your reading of the precision is the user's: it covered processes") | A process cut by the Mac's sleep is the same loss as a session's. One rule for every reader of a run's last turn | Lines only for sessions; the orchestrator writing them by hand |
| D10 | **`--fresh` keeps today's launch.** It starts a new session even when one could be resumed, and starts nothing while a recorded session of the phase is listed as running, as today (planner's call) | "Anyway" is about a session that could be resumed, not about two sessions at once (D1) | `--fresh` starting beside a running session |
| D11 | **No launch starts beside a set-aside session that runs in the worktree.** A launch, new or resumed (`next_step.py`, and the setup's), refuses while a session of `earlier_sessions` is listed open, and says so with its `claude rm <id>` (planner's call, review round 1) | A setup on a rebuilt worktree would otherwise start a second session beside one that the sweep could not remove; D1: two sessions never run in one worktree | A warning only |
| D12 | **`epic_state.py` gives each phase what resuming it needs**: every recorded session or run, open or not, current or set aside, with `set_aside` and `resume`, the command line that resumes it, or `null` when it cannot be resumed. `resume` is given to entries of the task's current phase only, the one its worktree is pinned to (any phase when there is no worktree): its latest current entry and its set-aside ones; an older current entry, or one of an earlier phase, set aside or not, has `null` (changed at review round 1, the user's answer through the orchestrator: D15). For a session the command is `next_step.py … --launch --led --resume <id>`; for a run, `run_phase.py … --resume <session id>`, the message on standard input (planner's call) | The issue's scope ("with what resuming needs"); a command built by the script, never by the orchestrator from memory (D3). An older entry was left behind on purpose (D6) | A flag "resumable" with no command; a command on every entry |
| D13 | **A trial before the merge**, with the real Claude Code, in a throwaway clone of the repository on a throwaway branch made from `HAR_80`, the user on the phone. It checks what no test can: what each form of the resume keeps (the same id, agent, name, Remote Control, model, the whole conversation), an archived session resumed and not removed again by the guard, a turn that ended and one that was cut, the refusals, a rebuilt worktree, and a process killed in the middle of a turn (AC-14). Everything it made is removed at its end (planner's call, asked at the alignment check: it costs the user's time) | The design rests on behaviours of Claude Code that are only asserted, never tried with the pipeline. #52 and #72 were tried the same way | Merging on the tests' fakes alone; trying it on #47's real tasks |
| D15 | **Review round 1, the user's answers through the orchestrator** (2026-12-22): only the task's current phase, the one the worktree is pinned to, is offered a `resume` (an earlier phase's session is over, and `lead-epic.md` says so); every resumed line also says that the background work it waited for died with its process and must be started again; any session resumed becomes the phase's latest entry, a current one too; an older harness that drops `earlier_sessions` is a window accepted (Risks). Round 2: a session that a take-over made from a run, resumed with no job, keeps that run's permission mode | A finished plan woken beside the implementation; reviewers that died with the process, waited for in vain; a launch that goes back to the session the user left | A resume for every phase; the resumed line alone; only a set-aside entry moved; a file of its own for the set-aside sessions |
| D14 | **The archived notice's hint says "resume"**: `RESTART_HINT` becomes `To resume or start that phase again: `. The finish reads the constant, so it follows (planner's call, review round 1) | Its command now resumes when it can (D1) | Keeping "To start that phase again", which says the opposite of what the command does |

## Contracts

### New

- **C-1, the record's `earlier_sessions`** (`launchers/sessions.py`): a list in the form of `sessions`. It holds an
  earlier setup's sessions, kept with their ids and never read as the task's current ones. A record that never set one
  aside has no such key, and every writer keeps it as it found it. `read` accepts it and keeps it; a record whose
  `earlier_sessions` is not a list of valid sessions is "not a session record".
- **C-2, `next_step.py --fresh`**, with `--launch` only: it starts a new session even when the phase's session could be
  resumed. A session of the phase listed as running still starts nothing.
- **C-3, `next_step.py --resume <id>`**, with `--launch` only: it resumes the recorded session whose short `id` or full
  `session_id` is `<id>`, current or set aside. A set-aside one moves back to the end of `sessions` once the resume has
  started; a current one moves to the end of `sessions` too, the phase's latest (D15). `--fresh` and `--resume` exclude each other. Bad combinations are argparse errors, exit 2.
  - `next_step.py` reads the record before it renders: exit 1, `{"error", "value"}`, with nothing rendered, pinned or
    started, for `"no such session"` (the record holds no such session) and `"another phase"` (its phase word is not
    that of `--next-cmd`).
  - The same checks run again under the record's lock in `build_payload`. One that fails only there (the record changed
    meanwhile) is a `launch_error`, with nothing started.
  - Its conversation not kept is a `launch_error`, exit 0, starting nothing: no new session in its place.
- **C-4, the resume of a session** (`launchers/claude.py`), run in the worktree. Its job is the entry of `claude agents
  --json --all` whose `id` is the entry's short `id`; a job keeps its id across a `/clear` (`$CLAUDE_JOB_DIR`). That
  listing only chooses the form; every refusal reads `claude agents --json`, the open sessions (C-6, C-11):
  - its job listed: `claude --bg --resume <its session id> <message>`, with no other flag, the session id that the
    listing gives the job, the one it was started with: the job continues the conversation of its last `/clear`
    (woken by that conversation's id, Claude Code starts another job with no name: the trial, point 5);
  - no job listed: `session_argv(<phase's agent>, <its title>, <message>, model=<model>, resume=<conversation id>)`,
    the take-over's form. `<model>` is the one recorded for it by `write_leader`, else none. A session that a
    take-over made from a run gets `permission_mode=<that run's>` too, read in the record (review round 2, D15): the
    run's `taken_over` names the session by its conversation, and follows it when a set-aside or a resume records the
    one of a `/clear` (review round 3).

  The conversation id is the one of D6. When the resume fails, the manual line that the message gives is that resume
  command, never a new session's. When `claude agents --json --all` cannot be read, the form cannot be told: nothing
  starts, and `launch_error` says why (a wrong form could start a copy; review round 1).
- **C-5, the first message of a resumed phase.** For a session: `[orchestrator] session <name>` and a blank line when
  led (`--led`), then the resumed line. A turn that did not end (D8) adds the cut line after it. For a run
  (`run_phase.py --resume`) whose last turn did not end (D9), both lines follow the message read on standard input,
  after a blank line. The two lines, constants of `launchers/claude.py` that the agents act on:
  - the resumed line: `You were resumed: your process had stopped, and your conversation is kept. Read again the
    pages you follow, then go on; ask again a question that was waiting for its answer. Background work that you were
    waiting for (reviewers, a command) died with your process: start it again.` (its last sentence added at review
    round 1, D15)
  - the cut line: `Your turn was cut when your process stopped: first tell the user what it cut (the step you were
    in, the files left uncommitted); start again a step whose effects stay in the worktree, and report one that may
    have acted outside it (a push, a pull request, a comment, an issue) and wait.`
- **C-6, the refusals of a resume** (the launch's own resume and `--resume <id>` alike). Nothing starts, `launch_error`
  says why, and `message` says that nothing started, when:
  - the open sessions cannot be read (`claude agents --json`, the listing of every refusal here);
  - an open session is that conversation (its `sessionId` is the conversation id, or its `id` is the entry's);
  - a run of the task works, in `runs` or `earlier_runs`;
  - another session is open in the worktree, of the same phase word or of one that cannot be told: the rule of
    `run_phase.py --start`;
  - the stopped jobs cannot be read (`claude agents --json --all`, which chooses the form, C-4).

  Exit 0, as every failed launch of `next_step.py`.
- **C-7, the message of a resume** (`build_payload`, so `next_step.py` and `setup_task.py`): it opens with `Resumed
  "<title>" (session <id>), with its whole conversation.`. A launch that could not resume the phase's latest recorded
  session, and started a new one, says why in a `Warning:` line. The payload's keys do not change.
- **C-8, the set-aside runs in `run_phase.py`.**
  - `--resume` finds a run in `earlier_runs` too. It refuses as `--start` does: exit 1 `"a run works"` while another
    run of the task works, in `runs` or `earlier_runs`, or that run itself, and `"a session is open"` beside a session
    open in the worktree that may work on its phase (review round 1). Once its process has started, the run moves back to the end of `runs`, under the record's lock.
  - `--wait` and `--take-over` on a set-aside run refuse, exit 1 `{"error": "set aside", "detail": "the run <session
    id> is an earlier setup's, set aside: only --resume brings it back"}`.
  - `--start` refuses, exit 1 `{"error": "a run works", "detail": "the <phase> run <session id>, set aside by a
    rebuilt worktree, still works"}`, while a run of `earlier_runs` works.
  - The end of a turn of a set-aside run, followed by the command that started it before the rebuild, still writes its
    outcome and clears its `pid` in `earlier_runs`.
- **C-9, the warning of a set-aside run** (`setup_task.py`): for each run it sets aside, one warning line in the output,
  in the same places as the sessions' lines: `an earlier setup of #<N> left a <phase> run, set aside: session <session
  id>`, followed by `, which still works` when its process lives.
- **C-10, `epic_state.py`'s `sessions`.** Every entry gains `set_aside` (a boolean) and `resume` (a command line, or
  `null`). The entries are:
  - the sessions open in the worktree, as today, with `resume` `null`. One that is an `earlier_sessions` entry, by the
    launch's rule (its short `id`, or its conversation as `sessionId`), has `set_aside` `true`. A run of `runs` or `earlier_runs` that Claude Code lists is shown
    as a process only, as a run of `runs` is today;
  - then each recorded session, current or set aside, that no open session is: `kind` `"session"`, its `id`, its
    conversation id as `session_id`, its `title` as `name`, `status` `"stopped"`, and its `last`. Its `resume` is
    `python SPHarness/scripts/next_step.py --next-cmd <phase> --work-dir <worktree> --issue <N> --title <task title>
    --launch --led --resume <id>`, shell-quoted, when its conversation is kept, it is of the task's current phase (the
    one the worktree is pinned to, any phase when there is no worktree: D15), and it is set aside or that phase's
    latest current entry; else `null`;
  - then the runs, as today, followed by those of `earlier_runs`. A run's `resume` is `python
    SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --resume <session id>` when it is `ended`, its
    last turn was not cut by a take-over, its conversation is kept, it is of the task's current phase, and it is set
    aside or that phase's latest current run; else `null`.

  `<worktree>` is the task's worktree, or where it was when it is gone.

### Changed

- **C-11, the launch** (`build_payload`: `next_step.py --launch` and the setup's launch), without `--fresh` or
  `--resume`: when no recorded session of the phase is listed open (`claude agents --json`), it resumes the latest recorded one (D6) when its
  conversation is kept (D7), under C-6's refusals. Otherwise it starts a new session, as today. Every launch, new or
  resumed, refuses while a session of `earlier_sessions` is listed open, its `launch_error` naming it with its `claude
  rm <id>` (D11). A setup on a kept worktree resumes the same way.
- **C-12, the sweep** (`launchers/claude.py`): a session it removed because its worktree is gone moves to its record's
  `earlier_sessions`, where it was dropped (D5). The lines it prints are unchanged.
- **C-13, `setup_task.py` on a fresh worktree** (and on a failed setup that made it fresh): the recorded sessions move
  to `earlier_sessions`, where they were forgotten, with today's warning line for each.
- **C-14, the archived notice's hint**: `RESTART_HINT` is `To resume or start that phase again: ` (D14).

## Design

### The record (`launchers/sessions.py`)

`earlier_sessions` is read, validated and kept like `earlier_runs`. New helpers:

- set sessions aside, all of them or the ones a sweep names, under the lock, writing the conversation id into each
  entry (D5);
- find a session by short or full id in either list;
- move a set-aside session or run back.

The lookup that closes a run's turn reads both lists (C-8). `drop_sessions` stays for the finish.

### The launch (`launchers/claude.py`, `build_payload`)

Under the record's lock, as today:

1. `mine`: the current sessions of the phase's word. One of them listed → "already running", as today. A session of
   `earlier_sessions` listed open → refused (D11). The sessions are listed when the record holds any, current or set
   aside.
2. With `--resume <id>`, the entry named; without it and without `--fresh`, the latest of `mine`. Then its
   conversation id (D6), and whether the conversation is kept (D7).
3. For a resume, C-6's checks. The listing is read once: `open_sessions()`, the runs of the record, and
   `sessions_beside`. Any check that holds → `launch_error`, and nothing starts.
4. The resume: C-4's form, chosen by `background_sessions()`, with C-5's message. The cut line follows D8, a reader
   beside `last_message`. On success the entry takes the printed `id` and the resumed conversation as `session_id`
   (D6), and a set-aside one moves back. When led, the leader is recorded again (`write_leader`), with the model
   recorded at its first launch.
5. No resume: a new session, as today, with a `Warning:` line when a recorded session could not be resumed and why.

`next_step.py` adds `--fresh` and `--resume`, checks a named session against the record before it renders (C-3), and
passes them on. `setup_task.py` passes neither: on a kept worktree its launch resumes (C-11), and on a rebuilt one the
earlier sessions are set aside (D4).

### The sweep and the setup

- The sweep calls the set-aside helper where it called `drop_sessions` (C-12). It reads each conversation id before
  `forget_guard_state` deletes the `.cleared` file, and writes nothing when the record does not exist or cannot be
  used.
- `_prepare_record` and `_forget_sessions` set the sessions aside (C-13), and add C-9's line for each run that
  `set_aside_runs` moves. "Still works" is `run_works`, read before the move.

### `run_phase.py`

`resume` looks in `runs`, then in `earlier_runs`, and moves a set-aside run back once its process has started (C-8).
`wait` and `take_over` refuse a set-aside run. `start` also checks `earlier_runs`. `resume` adds C-5's lines by D9's
rule.

### `epic_state.py`

`_sessions` builds C-10's entries from the record and the listing. The `resume` command lines are built by the
script, with the worktree, the issue, the phase and the task's title.

### The pages

- `SPHarness/docs/harness.md`:
  - "The launch": `--fresh` and `--resume` in the usage line; the resume and its refusals beside "no second one
    starts";
  - "The record, and the sessions' end": `earlier_sessions`; the launch resumes (D1, C-11) in one of two forms, and
    the line "No pipeline command does it" goes; the sweep and the setup set aside, and the setup names each run;
  - the archive guard's paragraph: the notice's command resumes the phase when it can (D14).
- `SPHarness/docs/lead-epic.md`:
  - "Take an epic over", step 4:
    - "no session is left" becomes: the launch (`next_step.py … --launch --led`) resumes the phase's session when its
      conversation is kept, else starts it again, and its message says which;
    - a current entry that is `stopped` is resumed first, by that launch; it is never answered while it is stopped,
      and its waiting question comes back once it is resumed;
    - a `set_aside` entry is never answered, waited for or resumed as the task's current one; one with a `resume` is
      offered to the user;
    - a `worktree` that is `null`, with a session or run of the task whose conversation is kept: the question to the
      user also offers to resume it, with `setup_task.py <T> --no-launch …` and then its `resume`.
  - "Watch": the table's row "no session, or no worktree" resumes as step 4 says; a process whose last turn did not
    end is resumed with `Go on.`, and `run_phase.py` adds the lines.
  - "When something stops": after a restart of the Mac, "Take an epic over" resumes each phase.
- `SPHarness/docs/led-phase.md`: "A turn cut by a take-over" also covers a resumed phase. It knows it by C-5's lines,
  reads its pages again, says what the cut line asks, and sends again a question that was waiting. "Leading a phase"
  names `--fresh` and `--resume`.
- The docstrings and `--help` of `next_step.py`, `run_phase.py`, `setup_task.py` and `epic_state.py`.

## Acceptance criteria

- **AC-1** — A record with `earlier_sessions` is read and saved with it, and one without it gets none. An invalid
  `earlier_sessions` makes the record "not a session record". Verified by: `SPHarness/tests/launchers/test_sessions.py`.
- **AC-2** — A launch (and `--led`) whose phase's latest recorded session is not listed, and whose conversation is
  kept, resumes it in C-4's form: the no-flag form when its job is listed, the take-over's form with its title, agent
  and recorded model when it is not.
  - The message is C-5's, led or not. The cut line appears exactly when D8 says the turn did not end: not after
    `end_turn`, nor after an unanswered question call.
  - It records no second entry, rewrites the entry's `id` and `session_id` (D6), and gives C-7's message. When led, it
    records the leader again.
  - A failed resume gives the resume command as its manual line.

  The test that pins today's restart, `test_a_recorded_session_no_longer_listed_is_started_again`, changes with it.
  Verified by: `SPHarness/tests/launchers/test_claude_launcher.py` (faked `claude`).
- **AC-3** — The conversation id is the one that the guard recorded at a `/clear` when there is one. Two resumes in a
  row after a `/clear` both resume the cleared conversation. A conversation not kept, or an entry with no full id,
  starts a new session with C-7's `Warning:` line. Verified by: `SPHarness/tests/launchers/test_claude_launcher.py`.
- **AC-4** — Each refusal of C-6 starts nothing, sets `launch_error` and says so, for the launch's own resume and for
  `--resume <id>`. A launch beside a listed set-aside session refuses (D11). Verified by:
  `SPHarness/tests/launchers/test_claude_launcher.py`.
- **AC-5** — The two new flags (C-2, C-3):
  - `--fresh` starts a new session beside a resumable one, and nothing while one of the phase is listed;
  - `--resume <id>` resumes a set-aside session and moves it back to `sessions`; a failed one leaves it set aside;
  - `--resume <id>` answers exit 1 `"no such session"` and `"another phase"` with nothing rendered or pinned, and gives
    a `launch_error` with nothing started when the conversation is not kept;
  - the flags' bad combinations exit 2.

  Verified by: `SPHarness/tests/launchers/test_next_step_cli.py` and
  `SPHarness/tests/launchers/test_claude_launcher.py`.
- **AC-6** — The sweep moves the sessions it removes to `earlier_sessions`, with their conversation id (a `/clear`'s
  included), and prints the same lines. It creates no record that does not exist. Verified by:
  `SPHarness/tests/launchers/test_sweep.py`.
- **AC-7** — A setup that builds a fresh worktree, or fails after making it fresh, moves the recorded sessions to
  `earlier_sessions`. It names each run it sets aside with C-9's line, `, which still works` exactly when its process
  lives. A setup on a kept worktree resumes the phase's stopped session. Verified by:
  `SPHarness/tests/test_setup_task.py`.
- **AC-8** — `run_phase.py --start` refuses with C-8's detail while a run of `earlier_runs` works. Verified by:
  `SPHarness/tests/test_run_phase.py`.
- **AC-9** — `run_phase.py --resume` on a set-aside run resumes it and moves it back to `runs`; it refuses while a run
  of `runs` works. `--wait` and `--take-over` on a set-aside run refuse with C-8's detail. The end of a set-aside run's
  turn writes its outcome and clears its `pid`. Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-10** — `run_phase.py --resume` adds C-5's two lines after the message when the last turn did not end: an outcome
  that `_did_not_end` reads so, or a process gone with no outcome whose events hold no phase line. It adds none after a
  turn that ended, including one whose process is gone after its question. Verified by:
  `SPHarness/tests/test_run_phase.py`.
- **AC-11** — The archived notice gives C-14's hint, and the finish still keeps its session open on it. Verified by:
  `SPHarness/tests/launchers/test_sweep.py` and `SPHarness/tests/test_finish_task.py`.
- **AC-12** — `epic_state.py` gives C-10's entries, each with `set_aside` and `resume` as C-10 says:
  - open sessions, an open set-aside one marked `set_aside`;
  - stopped recorded sessions, current and set aside, an older current one with `resume` `null`;
  - then runs and set-aside runs, a listed set-aside run shown as a process only.

  Verified by: `SPHarness/tests/test_epic_state.py`.
- **AC-13** — The pages say what "The pages" (Design) lists. `harness.md` no longer says that no pipeline command
  resumes a session. `lead-epic.md` (step 4, "Watch" and "When something stops") resumes before it starts again, and
  keeps a set-aside entry the user's. `led-phase.md` tells a resumed phase what to do with C-5's lines. Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py`, whose pin "no session is left: start its phase again" is replaced by
  pins of the resume before a new start, of a `set_aside` entry never answered, and of C-5's lines in `led-phase.md`;
  and a named manual check, "the pages read against the design", by the code review's acceptance auditor.
- **AC-14** — **The trial (D13)**, with the real Claude Code, each point seen and written in the story's `Trials`:
  1. a led session of a phase, started with `--model`, is stopped after a turn that ended.
     `next_step.py --launch --led` resumes it in the no-flag form: the same session id, agent, name and model, Remote
     Control seen on the phone, its whole conversation, and no cut line. Another one, stopped in the middle of a
     turn, is resumed with the cut line and says what was cut;
  2. a session archived from the phone, its job removed by the guard: the notice's command resumes it in the
     take-over's form, with its name, agent and model, and the archive guard does not remove it again;
  3. a resume with the old session open again starts nothing and says so; `--fresh` starts a new session;
  4. a worktree removed and built again: the setup names the set-aside session and run, and `--resume <id>` brings
     the session back with its conversation;
  5. a session `/clear`ed, then stopped: its resume finds its job and continues the cleared conversation;
  6. a `claude -p` run killed in the middle of a turn: `--start` refuses beside it once set aside, and `--resume`
     with `Go on.` continues it with C-5's lines.

  At the end, the throwaway issues, branches, sessions and clone are removed. Verified by: a named manual check, "the
  resume trial", whose record is the story's `Trials` section.

## Task breakdown

1. `launchers/sessions.py`: `earlier_sessions` (C-1) and its helpers. Tests: AC-1.
2. `launchers/claude.py`: the resume (C-4 to C-7, C-11, D11), the readers of the conversation (kept, its last turn
   ended), the sweep's set-aside (C-12) and the hint (C-14). Tests: AC-2 to AC-4, AC-6, AC-11.
3. `next_step.py`: `--fresh`, `--resume` (C-2, C-3). Tests: AC-5.
4. `setup_task.py`: the sessions set aside and the runs named (C-9, C-13). Tests: AC-7.
5. `run_phase.py`: the set-aside runs and the resumed lines (C-5, C-8, D9). Tests: AC-8 to AC-10.
6. `epic_state.py`: C-10. Tests: AC-12.
7. The pages, the docstrings and `SPHarness/tests/docs/test_on_demand_docs.py` (AC-13).
8. The trial (AC-14), before the pull request is merged; its findings go into the story's `Trials`.

## Notes for the implementer

- `SPHarness/tests/test_no_real_sessions.py`: no test starts, lists or removes a real session; every `claude` is
  faked.
- A file of the harness cites no task (`rules.md`, "A file of the harness says why, never a number"): the incident and
  #72's lesson are told in words.

## Risks

- An older harness drops `earlier_sessions`: a task branched before this merge whose worktree is rebuilt runs its
  branch's own scripts, whose next save of the record erases the set-aside sessions, with no message, until that branch
  merges `main`. The setup has named each of them, with its `claude rm <id>`. The user accepted that window (D15).

- What each form of the resume keeps (the agent, the name, Remote Control, the model of a session started with
  `--model`) is asserted in `harness.md` for the no-flag form, and tried only for a `claude -p` conversation for the
  take-over's form. The trial (AC-14) checks both. If one loses something, the implementer stops and asks the user:
  other flags may start a copy.
- The form of Claude Code's transcripts is not promised: the readers of D7 and D8 may stop working on a new version.
  D8 then errs on the side of the cut line, and D7 on a new session, never on a silent loss.
- The archive guard keeps the state `archived` of a session that the user archived. A resume must not be removed
  again at once (AC-14, point 2).
- A session started with `--model` without being led keeps no record of its model: resumed with no job, it runs on
  its agent's model.

## Trials

### The resume trial (AC-14), 2026-12-22, Claude Code 2.1.352

In a throwaway clone of the repository under this worktree's `.trial/` (git ignores it), on a branch made from
`HAR_80` at the round-1 fixes, with a local bare repository as its origin: nothing reached GitHub, which the setup only
read (issue #80's labels). The clone's planner agent was a stand-in that does only what it is told, on Haiku. The user,
on the phone, through the orchestrator: trusted the clone's folder on the Mac (Claude Code starts no background session
in a folder it was never told to trust), looked at the sessions, archived one and typed a `/clear`. At the end, the
trial's sessions, processes, clone and origin were removed; Claude Code keeps their conversations, and the folder's
trust in its own settings.

1. **A led session, started with `--model` (Sonnet), stopped after a turn that ended** (`claude stop`), then resumed by
   `next_step.py --launch --led`, with no `--model`: the no-flag form, the same session id, name, agent and model, its
   whole conversation (it quoted its first message word for word), no cut line, and Remote Control (Claude Code said so,
   and the user saw it on the phone). **Stopped in the middle of a turn**, during a long command: resumed with the cut
   line, it said what was cut (its command, no file touched) and started that step again. Seen on the way: a session
   whose process is killed is restarted by Claude Code by itself, under the same id; only a stopped job loses the phase,
   as a restart of the Mac leaves it. `claude stop` in the middle of a turn writes a synthetic assistant message
   ("No response requested.", `stop_reason` `stop_sequence`), read as a cut, rightly.
2. **Archived from the phone**: the session was idle, so no hook ran (the limit `harness.md` names); at its next command
   the guard blocked it, removed its job and left the notice. The notice's command, run as it is, resumed it in the
   take-over's form: the same short id, its name, agent, model (Sonnet, kept by the leader's file) and Remote Control;
   the guard kept it `connected`, and did not remove it again. **Found and fixed**: the message that woke it arrived as
   a line that Claude Code marks as its own (`isMeta`), which the reader of the last turn skipped, so the turn cut right
   after it got no cut line. A message that arrived with no answer now counts as a cut (`turn_ended`).
3. **The refusals**: with the conversation opened by hand in another session of the worktree, the launch started
   nothing and said why; woken by hand with no flag, the session was listed, and the launch said "already running";
   `--fresh` started nothing while it ran, then a new session beside it once it was stopped. Seen: with flags, while its
   job exists, `claude --bg --resume <conversation>` starts a copy under a new session id, as `harness.md` says.
4. **The worktree removed without the finish, then built again** by `setup_task.py --no-launch`: the setup named the two
   sessions that it set aside, with their `claude rm <id>`, and the run, "which still works"; the cleared session kept
   its cleared conversation. `next_step.py --launch --led --resume <id>` brought the session back, its job woken, with
   its conversation, and moved it back to `sessions`.
5. **A session `/clear`ed from the phone, then stopped**: the guard recorded the cleared conversation. **Found and
   fixed**: the stopped job is listed with the session id it was started with, not the cleared one; woken by the
   cleared conversation's id, Claude Code started another job, under a name of its own, and left the job stopped beside
   it. Woken by the job's own session id, as the listing gives it, it continued the cleared conversation, with its name,
   agent, model and Remote Control ("woke session … with its saved options"). The no-flag form now names the job by
   that id (C-4).
6. **A `claude -p` run killed in the middle of a turn**, its worktree removed and built again while it worked: set aside,
   `--start` refused beside it, and `--wait` and `--take-over` refused it; the command that followed it wrote its
   outcome and cleared its process in `earlier_runs`. `run_phase.py --resume` with `Go on.` resumed it, the two lines
   after the message, on its model, and moved it back to `runs`.

**For #89 (the ghost entries of the app's list)**: the disconnected entry that the phone showed beside the resumed
session was the same session (one conversation, one session id, one job), not a copy: each new process of a
conversation shows as a Remote Control entry of its own, and the one before stays there, disconnected. A copy with a
new session id is made only by `claude --bg --resume` with flags while its job exists, which the launch never does.
The conversation of a phase run as a process (`claude -p`, entrypoint `sdk-cli`) has no title, where every session of
the pipeline keeps its own: an "Untitled" entry may be one of them; the ones under HAR_72 could not be told from here,
its kept conversations having their titles.

## Follow-ups

- #70 (the phases on API credits) records the run's account, and its resume runs on that account (the issue: "once
  #70 exists"). #70's scope already holds it ("kept when the phase is resumed"), and the orchestrator completed that
  line on 2026-12-22 with the resume of a run that a rebuilt worktree set aside. Nothing was filed or posted (the
  user's answer through the orchestrator).
