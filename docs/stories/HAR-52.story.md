# HAR-52 — A setting runs the phases of an epic as claude -p

## Problem

The orchestrator of an epic (#50) leads each phase as a background session of Claude Code,
listed in the desktop app and on the phone. That ties a phase to an interactive session, to
the account the app is signed in with, and to Claude Code's interactive mode. Running each phase as a
separate `claude -p` process frees that choice: another model, API credits later, another
vendor's agent one day (principle 6). Today the orchestrator can lead one phase as `claude -p`
by hand (`SPHarness/docs/led-phase.md`, "As `claude -p`"), but nothing records such a run. Nobody
can approve its commands, and the user cannot see it or step in.

## Goal

With one setting, an orchestrator leads every phase of its epic as a `claude -p` process, with
the same rules as today, from the first task to the last merge, with no session started for a phase. The
user follows it from the orchestrator's session, on the phone too, and can turn any phase back
into a session to watch or step in. With the setting off, nothing changes.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | One setting, `epic_phases`: `"sessions"`, the default (today's mode), or `"processes"`. Either settings file may hold it, the local one first, as for the two settings of the epic (the user, after round 1) | The epic's two settings already live there: how a phase runs depends on each person's account as well as on the project | A flag that the orchestrator is given at each start: lost when another session takes the epic over |
| D2 | In process mode, Claude Code's auto mode decides each action: its check allows the safe ones and refuses the risky ones; anything that would wait for an approval is refused. A refused action comes back to the user as a question, and on their yes the phase's next turn is allowed that one action. Where the account has no auto mode, the phase runs with file edits allowed and the project's allowed commands, and the rest is refused and asked the same way (the user, at intake) | No list to maintain, and it uses what Claude Code does already (principle 3) | A fixed list alone: more questions during the first epics |
| D3 | The user follows a process phase from the orchestrator's messages: when a plan ends they link its story at the last commit of its branch, and once a pull request exists, the pull request. At the trial, a link on the branch gave the user a 404 once the finish had deleted the branch: the link names the commit since (orchestrator's answer: the fix it offered, after the user's report). To watch or step in, the user takes the phase over: its conversation becomes a background session, in the app and on the phone, and from then on they lead it as by hand. The pull request flow does not change (the user, at intake) | A draft pull request would show nothing but the story until the implementation ends, which commits its code only then | A draft pull request opened when the plan is pushed |
| D4 | Phases run on the subscription; no API credits in this task. The model is chosen as today, `--model` (the user, at intake) | Spending money on whole phases is a policy of its own, and the issue's scope does not ask for it | Credits under the reviewers' rule; credits always when a key is set |
| D5 | Before the merge, a throwaway epic of two tiny tasks is led into a throwaway branch with the setting on, to its last merge (the user, at intake). This is the issue's first "Done when" | The mode changes how every phase runs; the same choice as for #50 | The first real epic as the proof |
| D6 | One script, `run_phase.py`, starts a phase as a process, answers it, waits for it and turns it into a session. The `claude -p` process runs detached, in its own process session, its events going to a file beside the task's record; the script follows that file and, at the end of the turn, writes the turn's outcome there too. The orchestrator runs the script as a background command of its own session, whose end wakes it. A new orchestrator gets the same from `--wait` (planner's call) | A run outlives the session that started it, and another session can find its outcome and be woken by its end, with nothing kept in the orchestrator's session (`lead-epic.md`) | The raw `claude -p` command; a run read through a pipe, cut when its orchestrator stops; a detached run with no `--wait`, which wakes nobody but the 30-minute prompt |
| D7 | The phase is prepared by the scripts of today, `setup_task.py --no-launch` and `next_step.py` without `--launch`; `run_phase.py` only runs it (planner's call) | They already render the agents, pin the phase and record the short name | A script that prepares and runs: two ways to prepare a phase |
| D8 | Reviewers stay sub-agents of the phase (epic #47, decision 3: "Reviewers stay as they are"). The phase's process waits for them up to one hour, the reviewers' own deadline being 45 minutes. The earlier measure of `claude -p` reviewers, 21 to 43 % slower than sub-agents, does not apply: no reviewer changes how it runs (planner's call) | The measure was about reviewers, and they do not change | Reviewers as processes too |
| D9 | A take-over of a process phase is done at once: a run that still works is stopped, and its conversation becomes a session right away, even in the middle of a turn. The user, in that session, learns what the stop cut and can stop what the phase does about it (D14) (the user, at the alignment check, against the story's first choice) | The user wants to be in at once | Waiting for the turn to end, up to the end of a 45-minute review |
| D10 | A process run's conversation is kept, never removed: there is no session to close after a merge; the finish deletes the record as today, and `claude --resume <session id>` opens the conversation again (planner's call) | It costs nothing and keeps what the phase did | Runs with `--no-session-persistence`, as the reviewers: no answer, no take-over |
| D11 | The task is not made an epic (planner's call) | The mode does not ship without its permissions, and the take-over is how the user sees a phase: no part is usable alone | A first task of the mode without the take-over |
| D12 | `--start` refuses, as today's launch does, when a run of the task still works or a session of the task is open in its worktree (planner's call) | Two agents would commit in the same worktree (`led-phase.md`) | Trusting the orchestrator to check |
| D13 | A run keeps the model and the permission mode of its first turn: every later turn and the take-over use them (planner's call) | A turn that lost them would run on the agent's stronger model against the user's answer, or try auto mode again on an account without it | Passing them again at each turn |
| D14 | A phase taken over in the middle of a turn first tells the user what the stop cut (the step it was in, the files left uncommitted). A step whose effects stay in the worktree (a review, the tests, files being written) it starts again; a step that may have acted outside it (a push, a pull request, a comment, an issue) it reports, and waits for the user. The user, who leads it now, can stop either (planner's call) | Nothing cut is lost without the user knowing (principle 2); redoing a step that stays in the worktree is what they would ask almost always, and one that acted outside may not be safe to redo | Asking first whether to redo every step: one more question for an obvious answer; redoing every step: a second push or comment |
| D15 | `--start` refuses beside a session open in the worktree of the same phase, or whose phase cannot be told; a recorded session of another phase does not count (implementer's call) | The plan's session stays open until the merge (`lead-epic.md`, "After a merge"): refusing beside it would stop every implementation after a plan that the user took over. It is the rule of today's launch, which only warns of a session of another phase | Refusing beside any session of the task |
| D16 | The phase's process has a runner of its own in `run_phase.py`; only the reading of the events is shared with the reviewers, in `launchers/claude.py`. The conversation's id is given to Claude Code (`--session-id`), which names the events file before the first event (implementer's call) | A reviewer's process is read through a pipe and ends with its call; a phase's writes to a file and outlives the script (D6): the two share no code but the reading of a line | Moving the reviewers' runner into the launcher module, as the plan said |
| D17 | The trial leaves the path of a refused action to the tests: no action was refused in any of its phases, and its record says so (the user, after the trial) | Auto mode allowed every action of the trial; making one refused on purpose would rest on a guess about what auto mode refuses | One more throwaway task made to need a refused action |
| D18 | In a phase run as a process, a plan commits its story and its review record and pushes its branch before it asks the alignment check, and its question gives the link to the story at that commit; the orchestrator gives that link with the question (the user, at the code review) | The last check is the decision that most needs the story, and a process has no session on the phone: the user reads the plan before deciding on it (principle 7) | The breach kept, recorded in the review ledger, and D-1 as a follow-up |
| D19 | The rule of a refused action is written in Claude Code's own forms: `Edit(//<path>)` for a change of a file, `Read(//<path>)` for a read, `Bash(<the command>)` for a command, exactly as it appeared (no wider pattern), for that turn only, a chained one included (D25) (the user, at the code review; the user's precision: the yes must not grow wider) | Claude Code opens an absolute path with `//`: a rule in another form may not allow the action, and the user's yes would do nothing | `<Tool>(<path>)`, as the contract said first; each part of a chained command allowed with the whole, which D25 replaced |
| D20 | A turn's message is its last answer that holds a line of a phase (`[phase: …]`), else its last answer (the user, at the code review) | A late notice of the phase's own background work runs one more short turn whose answer ("No response requested.") would hide the phase's question | The last answer, whatever it says |
| D21 | When a run's process is gone with no outcome written, a turn whose answer holds a line of a phase ended well, its question or report asked; any other did not end (the user, at the code review) | The lead's session may stop while its phase ends its turn on a question: that question must reach the user, and a process killed after an answer of its own work holds no such line | Every turn whose process is gone counted as one that did not end; the question given with `ok: false` |
| D22 | A take-over adds the cut line whenever the run's last turn did not end: one it stops, one an earlier take-over stopped, or one whose process was gone (the user, at the code review) | The session reports what was cut, whatever cut it (D14) | The line only for a turn that the take-over itself stops |
| D23 | A worktree built again sets the earlier setup's runs aside, in the record's `earlier_runs`, with their ids, and deletes none of their conversations (D10); no lead reads them as current (the user, at the code review, with their precision) | A lost phase can be resumed with its whole conversation later (#72), and an old question must never be acted on as current | Forgetting the runs with the sessions; keeping them as current, the lead told to ignore them |
| D24 | A file's rule escapes `*`, `?` and `[`; a command that holds a `*` gets no rule, only a take-over (the user, at the code review) | Claude Code reads them as patterns: the user's yes would allow more than the refused action, or nothing at all (D19, the user's precision) | Keeping the rule of a command with a `*`, its question saying that it covers every command that starts the same |
| D25 | A refused command, a chained one included, gets its exact rule, with no parsing: on the user's yes the answer allows it for the next turn and tells the phase that if it is refused again, it runs it again as separate commands; each goes through auto mode by itself, and one that is refused becomes its own question, with its exact rule. The hand-written splitting of a chained command, which D19 had added, is removed, and no library is added (the user, at the code review, under principle 3, It does not reinvent the wheel: less code over a parser or a library; revised by the user at round 4, after a check for chained commands took quoted separators for chains) | Each review round found another kind of command that the splitting cut wrong; Claude Code's refusal names the whole chained command, not the part it refused (checked on the real CLI, at the code review), so no rule can name that part alone | Splitting with a shell parsing library (tree-sitter-bash), one more compiled dependency in every project; keeping the hand-written splitter, the principle knowingly broken |
## Contracts

### New

- **C-1 — the setting `epic_phases`**, `"sessions"` (the default) or `"processes"`, in either
  settings file, the local one first. Another value, or a file that cannot be read: `bad project
  settings`, exit 2, naming the file, as for the epic's two settings.
- **C-2 — `run_phase.py`**, run from the main checkout or any checkout of the repository:

  ```text
  python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --start <phase> [--model <id>]
  python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --resume <session id> [--allow <rule>]…
  python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --wait <session id>
  python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --take-over <session id>
  ```

  - `--start` runs the phase's agent (`<phase>` bare or with its `/`, as `next_step.py` takes it)
    in the worktree as `claude -p`, its message being `[orchestrator]`, a blank line, then
    `Start the <phase> phase.`. The run keeps its conversation, and has the MCP servers that a
    session of the phase has. It runs in auto mode, every permission prompt refused. When Claude
    Code does not run it in auto mode (its first event names another mode, or it refuses the mode
    before that event), that first process is stopped before any tool call and the run starts
    again, once, with file edits allowed (`acceptEdits`); the record keeps the second one only. The process
    waits for its reviewers up to one hour.
  - `--resume` runs one more turn of that run, its message read from standard input, with the
    run's model and permission mode. Each `--allow` rule is allowed for that turn only.
  - `--start`, `--resume` and `--wait` block until the turn ends, then print:

    ```json
    {"session_id": "…", "phase": "create-plan", "ok": true, "result": "<the last message>",
     "permission_mode": "auto", "denied": [{"tool": "Bash", "input": {…}, "rule": "Bash(<command>)"}],
     "error": null}
    ```

    `denied` holds the actions refused during the turn, each with the `rule` that `--allow` takes:
    `Bash(<the command>)` for a command, Claude Code's own forms for a file, `Edit(//<path>)` for a
    change and `Read(//<path>)` for a read (`Read(//<directory>/**)` for a search), the path's `*`,
    `?` and `[` escaped; `null` for a command that holds a `*`, which only a take-over does (D24); else the tool's
    name (D19). `result` is the turn's last answer that holds a line of a phase (`[phase: …]`), else
    its last answer (D20). `ok` is `false` when Claude Code failed or was stopped, a process of the
    script that ends with an error or by a signal included, whatever answer it gave before; `error`
    says why; `result` is then what the phase said last, or `null`. `--wait` on a turn that has already ended prints its
    outcome at once. On a run whose process is gone with no outcome written (the script and the
    process both stopped, the Mac asleep), `--wait` writes the outcome itself, clears `pid`, and
    prints it: a turn whose answer holds a line of a phase ended well, its question or its report
    the `result`; any other did not end, `ok` `false` and `error` saying so (D21).
  - `--take-over` first stops the run's process when it still works: the turn is cut, and the
    take-over writes its outcome, under the record's lock, `ok` `false` and `error` saying that a
    take-over stopped it, and clears `pid`; the script that followed the turn then writes nothing.
    It then starts the run's conversation as a background session, with the phase's agent
    and the run's model, named as the phase's session (`<prefix>_<N> <phase word> <short name>`),
    with Remote Control, its first message read from standard input, to which it adds the line
    `Your turn was cut by this take-over.` when the run's last turn did not end: it stopped it, an
    earlier take-over did, or its process was gone (D22). The run is marked as taken
    over (C-3), and the session is recorded as a session
    of the task, which the finish removes, led by the session that its message names (`[orchestrator]
    session <name>`): no sweep removes it once its worktree is gone. A take-over whose session did not
    start leaves the turn cut: the next take-over adds the line all the same. A run taken over is not taken over twice (exit 1). It prints `{"session", "stopped", "launch_error",
    "message"}`, `stopped` telling whether a working turn was cut,
    `message` to show as it is, as `next_step.py` does.
  - Exit 0 when the run or the launch was attempted, whatever its `ok` or `launch_error`. Exit 1,
    `{"error", "detail"}`, nothing run: an unknown phase; an empty message; a session id that the
    task's record does not hold; for `--resume`, a run of that session that
    still works or was taken over, or whose last turn a take-over cut; for `--take-over`, a run already taken over; for `--start`, a run of the task
    that still works, a session open in the worktree of the same phase or whose phase cannot be told (D15), or
    sessions that cannot be listed. Exit 2: bad arguments, no such worktree, project settings that cannot be
    read.

### Changed

- **C-3 — the task's record** (`launchers/sessions.py`) gains `runs`: one entry per run,
  `{"phase", "session_id", "pid", "started", "model", "permission_mode", "taken_over"}`, written as soon as
  Claude Code gives the run's session id and updated by each turn. `pid` is the `claude`
  process's while a turn works, with `started` the time that process started, and `null` once
  the turn has ended; `taken_over` is `null`, or the session id of the session that a take-over
  started from it. A run "still works" when that process is alive and started then. Every
  writer of the record keeps `runs`, but the setup of a new worktree (D23). A record with no run holds no `runs` key, and is read as one
  with an empty list. The runs' files, their events and the outcome of their last turn, are in
  `<prefix>_<N>.runs/` beside the record, which the finish deletes with it. A worktree built again
  moves the runs of the setup before it to `earlier_runs`, in the same form: kept, with their ids
  and their files, never read as the task's current runs (D23).
- **C-4 — `epic_state.py`**: `phases`, the setting of C-1. Each entry of a task's `sessions`
  gains `kind`, `"session"` or `"process"`. A process entry, one per run of the record, has `id`
  `null`, `name` `null`, `session_id` the run's, `status` `"working"`, `"ended"` or `"taken
  over"`, and `last`
  read as for a session. A session entry with `id` `null` is still one opened by hand. When the
  sessions cannot be listed, `sessions` is `null`, as today.
- **C-5 — the messages of a led phase** (`led-phase.md`): an `[orchestrator]` message may hold
  `The user takes over: "<their words>"`. The phase then runs `led_phase.py lead --to user`, as
  when the user tells it, and goes on as `led-phase.md` says. A phase taken over in the middle of a turn first says what the stop cut, then starts that step
  again or reports it (D14); it knows its turn was cut by the line `Your turn was cut by this
  take-over.`. In a phase run as a process (one
  with no address), an action that was refused ends the turn on `[phase: question]`: the action,
  why it is needed, and `Whose: the user's`; the phase does not get it done another way. A led
  session asks as today.
- **C-6 — the project's rights** (`SPHarness/install/claude-settings.json`): `run_phase.py`, from
  any checkout.

## Design

**`run_phase.py`** reuses the reviewers' reading of the stream of events in `launchers/claude.py`,
which gains the session id, the permission mode, the agent's last text and the refused actions; its
process runner is its own (D16). It starts `claude` detached, its
events going to a file beside the task's record, reads the session id and the permission mode
from the first event, records the run (C-3) under the record's lock, then follows the file to the
end of the process: each `result` event ends one turn of the agent, and the process may run more
of them for its background work (the trial); the turn's message is its last answer that holds a
line of a phase, else its last answer (D20), with the refused actions of all of them. At the end of the turn it
writes the outcome beside the events and clears `pid`. The run's phase, model and permission mode
for `--resume`, `--wait` and `--take-over` are the recorded ones. The environment of the run sets
`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` to one hour (D8). The effort is the phase's, from the pin
in the worktree's settings, as for a session.

**The orchestrator** (`lead-epic.md`) reads `phases` from `epic_state.py` at each round. A change of
the setting counts for the phases started after it: a phase that runs keeps its mode to its end.
In process mode:

- *start*: `setup_task.py <T> --no-launch`, or `next_step.py` without `--launch`, then
  `run_phase.py --start` as a background command; never `--launch`;
- *receive*: the end of that command; its `result` is the phase's last message, read as a message
  of the phase. A refused action is one question to the user: the phase's question, with the
  `rule` of `denied`; a refusal that the phase did not ask about is asked all the same;
- *answer*: `run_phase.py --resume`, the answer on standard input, as a background command; a
  refused action that the user allowed goes in `--allow` for that turn alone;
- *follow*: at a plan's report, the link to its story at the last commit of its branch, built from
  the repository's address (`gh repo view --json url`) and that commit (`git ls-remote origin
  <branch>`): a link to the branch dies with it at the finish (the trial); once a pull request
  exists, its link;
- *take over*: when the user says so, at once, `run_phase.py --take-over`, its message `[orchestrator]
  session <the orchestrator's name, the address of epic_state.py>` and `The user takes over:
  "<their words>"`; a working turn is stopped first (D9), and the end of its background command,
  `ok: false` for a take-over, is no error to resume. The phase then reports to the orchestrator
  as a led session does, and the next phase runs as a process again;
- *take an epic over*: for a run that works, `run_phase.py --wait` as a background command; for
  one that has ended, `--wait` gives its outcome at once, handled as a message received. "The
  round", step 4, reads the runs that have ended as
  it reads the sessions that are `idle`;
- *watch*: a run's `last` says since when it is silent, as for a session; a run taken over is the
  session's now, and is never resumed; a run that ended with `ok: false` is resumed with `Go on.`, as the watch table says: after the reset time for a usage
  limit, once for an error;
- *after a merge*: a process has nothing to close (D10).

The three actions that depend on the mode are described once, in `led-phase.md`, "Leading a
phase", which replaces its "As `claude -p`" with them (epic #47, decision 4); `lead-epic.md`
links to it. With the setting `"sessions"`, every path of today is unchanged.

## Acceptance criteria

- **AC-1** The setting holds C-1: the default, each value, the local file first, a bad value naming
  its file.
  Verified by: `SPHarness/tests/test_project_settings.py`.
- **AC-2** `run_phase.py --start`, `--resume` and `--wait`, against a fake `claude`, run the phase's
  agent detached in the worktree in auto mode with prompts refused, with the message of C-2, the
  model, the `--allow` rules for that turn only and the one-hour wait. They record the run as soon
  as its session id arrives, keep its model and mode for the next turn, and print C-2 with the last
  message and the refused actions and their rules. `--wait` on an ended turn prints its outcome at
  once, on a working one waits for its end, and on one whose process is gone with no outcome
  writes and prints `ok: false`. The refusals of C-2 are exit 1, with nothing run:
  `--start` beside a working run, and beside a session open in the worktree, among them.
  Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-3** A run that Claude Code does not run in auto mode is stopped and runs again, once, with
  file edits allowed; the record holds the second one, `permission_mode` says so, and the next
  turn uses that mode directly.
  Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-4** `--take-over` stops a run that still works, writes its outcome once and clears `pid`,
  starts the session of C-2 with its message, the line of a cut turn and the run's model, records
  it as a session of the task, marks the run as taken over, and says whether a turn was cut;
  `--resume` then refuses that run, and `epic_state.py` shows it `taken over`.
  Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-5** The record holds C-3: one entry per run, updated by each turn, `pid` cleared at the end
  of a turn, a reused process number not taken for the run, `runs` kept by a hand-off's save, and
  an older record still read.
  Verified by: `SPHarness/tests/launchers/test_sessions.py`.
- **AC-6** `epic_state.py` gives C-4: `phases`, a task with a session and a process run, a run
  working and one ended.
  Verified by: `SPHarness/tests/test_epic_state.py`.
- **AC-7** With the setting at its default, nothing changes: the tests of the launch, the hand-off,
  the setup and the epic's state pass with no change to what they expect, but for the new fields
  of C-4.
  Verified by: `SPHarness/tests/launchers/test_claude_launcher.py`,
  `SPHarness/tests/launchers/test_next_step_cli.py`, `SPHarness/tests/test_setup_task.py`,
  `SPHarness/tests/test_epic_state.py`.
- **AC-8** A project gets the right of C-6.
  Verified by: `SPHarness/tests/test_sync_project.py`,
  `SPHarness/tests/agents/test_claude_settings.py`.
- **AC-9** `led-phase.md` holds the three actions in process mode in one place, in place of
  "As `claude -p`", C-5 and the take-over; `lead-epic.md` holds the orchestrator's part of
  "Design", D9, D10 and D14. The rules that the agents follow from these pages — C-5, the process
  lines of "Leading a phase", and those of "Take an epic over", "The round", "Watch" and "After a
  merge" — are pinned, and the one-hour wait of `run_phase.py` outlasts the reviewers' deadline.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py` (`LED_RULES`, `LEAD_RULES`, the
  ceiling test).
- **AC-10** `settings.md` holds C-1; `harness.md` holds the record's `runs` and that a process run
  is never removed; `led-phase.md` and `lead-epic.md` read right against the code.
  Verified by: manual check, reading each page against the code.
- **AC-11** The trial epic of D5: two tiny tasks, one after the other, the setting on, led from
  their start to the last merge with no session started for a phase. During it, a question goes to the user and
  is answered, a plan's story is reached from its link on the phone, one phase is taken over in
  the middle of a turn, becomes a session visible on the phone that says what was cut and starts
  that step again, and is given back, and the orchestrator is stopped while
  a run works and a new one takes the epic over with `--wait`. The runs' `permission_mode`, and
  whatever the trial corrects, go under `Trials`. A refused action, asked of the user and allowed for
  one turn, is left to the tests of AC-2: none happened in the trial (D17).
  Verified by: manual check "the trial epic in process mode", before the pull request.

## Task breakdown

1. `project_settings.py` and its test (AC-1).
2. `launchers/sessions.py`, the record's `runs` kept by every reader and writer, and its test
   (AC-5).
3. `run_phase.py`, the process runner moved into the launcher module, the phase's command line
   and the new event fields in `launchers/claude.py`, and `test_run_phase.py` (AC-2 to AC-4).
4. `epic_state.py` and its test (AC-6, AC-7).
5. The right in `SPHarness/install/claude-settings.json`, `run_phase.py` in the scripts that
   `test_claude_settings.py` checks, then `sync_project.py` for the copies here (AC-8).
6. `led-phase.md`, `lead-epic.md`, `settings.md`, `harness.md`, and `test_on_demand_docs.py`
   (AC-9, AC-10).
7. The trial (AC-11): a throwaway clone whose main checkout is on a throwaway branch that holds
   this change and names itself as `base_branch`, the setting `"processes"` in its local
   settings. The implementer asks before creating the issues, and removes the issues, branches,
   labels, worktrees and the clone at the end.

## Out of scope

- Another vendor's agent (the issue).
- API credits for the phases (D4): a follow-up.
- A draft pull request at the end of the plan (D3).
- Process mode for a task led by hand, outside an epic.

## Trials

Made before the pull request (2026-12-21), in a throwaway clone whose main checkout was on a
throwaway branch, `trial-har52`, that held this change and named itself as `base_branch`, with
`epic_phases` at `"processes"` in its local settings. A throwaway epic of two tiny tasks of the
factory lane, the second after the first, was led from its start to its last merge into that
branch by a session of the app started in the clone with `/sph-epic <N>`. The user followed and
answered from the phone. No session was started for a phase; the only session of a phase was the
one that the take-over made. Every run had `permission_mode` `auto`: the account has auto mode,
and the fallback to `acceptEdits` was never used.

**What held:**

- Each phase ran as a `claude -p` process, recorded under `runs`, started and resumed by the
  orchestrator as background commands whose end woke it. Its questions came as the commands'
  `result`, and the orchestrator asked them on its cards: the plan's last check, then "Finish the
  task?" twice. The user's answers went on with `--resume`.
- The plan's story was linked in the orchestrator's message; a plan's last check stayed the
  user's, asked with no recommended label. That link named the branch, and gave a 404 once the
  finish had deleted it (below); at the code review, the user opened on the phone a link to a story
  at a commit, the form given since (D3, D18): it opened and read.
- The take-over cut #75's plan in the middle of its review round. Its conversation went on as a
  session, `<prefix>_<N> sph-plan <short name>`, in the app and on the phone, with its agent and
  model. It said what the stop had cut (the review, the story left uncommitted, nothing pushed nor
  filed), took the lead (`[phase: user leads] … · this phase`) and started the round again. Given
  back by a free answer on its open card, it passed its waiting question to the orchestrator, which
  asked it on its own card. The implementation then ran as a process again, beside the plan's
  session still open (D15).
- The orchestrator was stopped while #75's implementation worked; the process went on. A new one,
  `/sph-epic <N>` in a new session, took the epic over, followed the run with `--wait`, and led the
  epic to its end: the epic's issue closed as not planned, on the user's answer.
- No action was refused in any phase: auto mode allowed every one, pushes, pull requests and the
  two merges included. The path of a refused action (its question, `--allow` for one turn) was not
  seen with the real CLI; the tests hold it against a fake.

**What the trial corrected:**

- *A result is not the end of a turn.* In `claude -p`, a `result` event ends one turn of the agent;
  the process then runs more of them for its background work: the reviewers' notices when the
  agent waits for them, and on a resume a notice left from the turn before, which first gives an
  empty `result`. The script took the first one for the end and stopped the process five seconds
  later: twice, #75's implementation was killed, once in the middle of its review. The turn is
  followed to the end of its process now; its message is its last answer, with the refused actions
  of all its turns. Proven on the real CLI: the third turn went to its end.
- *The finish's report was lost.* The finish deletes the task's record and the runs' files while
  its own turn still works, and the script read the events by their path: #74's turn ended with
  no report. The events are read through one handle to their end now; #75's report came.
- *The story's link died with its branch*, which the finish deletes: the user got a 404 on the
  phone. The link names the branch's last commit now (D3).
- *`--led` with `--no-launch`*: the page said to prepare the first phase so, which `setup_task.py`
  refuses. It says without `--led` now.
- *A working process listed twice*: Claude Code lists a running `claude -p` among its sessions, and
  `epic_state.py` showed it a second time, as a session opened by hand. It is left out now.

**Seen, not changed:**

- The orchestrator's session asked an approval for one command, a `cd <dir> && …` that Claude
  Code always asks for; the user allowed it from the phone.
- At a plan's last check, the story was not pushed yet: the orchestrator could give its path on the
  Mac only. Corrected at the code review (D18).
- The `last` of a run may read "No response requested.", the agent's answer to a background
  notice, not what it said to the user.

## Follow-ups

- The phases of an epic on API credits, in process mode: when, and under what rule, a phase runs
  on the person's credits instead of the subscription (D4). #70
- A refused search of a single file gets a directory's rule (review round 3, F-027). #79
- A worktree built again sets the earlier setup's runs aside in silence, a working one included
  (review round 3, F-029): moved to #72, which resumes lost phases from `earlier_runs` and changes
  the same files (the user's answer, on the orchestrator's advice).

### Found during implementation

- ~~D-1 — A plan's story cannot be read from the phone at its last check — in process mode, the
  last check comes before the plan pushes its story, so the orchestrator can only give the story's
  path on the Mac, and the user answers from the question's summary alone (the trial). Blocked by
  #52.~~ Absorbed: the user chose to fix it in this task, at the code review (D18).

## Risks

- How auto mode behaves in `claude -p`, and how an account without it shows it, are known from
  the CLI's help only; so is whether the last event lists the refused actions. The tests use a
  fake `claude`; the trial shows the real one, and the script follows it.
- Whether `claude --bg --resume` of a `-p` conversation keeps its agent, and takes a name and
  Remote Control, is not tried: today a session resumed with flags may start a copy
  (`harness.md`). The trial settles it before the merge.
- How a conversation cut in the middle of a turn (a tool call left without its result) resumes as
  a session is not tried; the trial's take-over in the middle of a turn shows it.
- A Mac that sleeps stops a run: it ends with `ok: false`, and is resumed.
- A refused command is allowed exactly as it appeared, for one turn (D19); but Claude Code's rule
  of a command names its text, never the directory it runs in: when the user allows
  `git push origin y`, the turn may run it from another directory than the worktree. No rule form
  binds a command to the task's worktree.

## Notes for the implementer

- A script that calls `require_names` is listed in `SPHarness/tests/test_project_prefix.py`
  (`SCRIPT_NAMES` and `_scripts`): `run_phase.py` joins it.
- The effort of an agent's frontmatter reaches a sub-agent only (`reviewer_argv`): the phase's
  effort comes from the pin in the worktree's settings, which `claude -p` reads.
- The reviewers' command line holds `--no-session-persistence` and `--strict-mcp-config`: the
  phase's holds neither (D10, C-2).
- `test_a_led_claude_p_run_outwaits_the_reviewers` reads the ceiling from `led-phase.md` today; it
  moves to `run_phase.py`'s constant, compared with `run_reviewers.DEADLINE_S`.
- Exact-equality tests of the saved record (`test_setup_task.py`, `test_claude_launcher.py`) hold
  because a record with no run has no `runs` key.
