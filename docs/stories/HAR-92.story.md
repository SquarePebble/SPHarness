# HAR-92 — A phase whose job is listed with no process is reported as running, not resumed

A task of the epic #47, after #89 (order O-6 of #47, on the user's yes). A bug of the product: the fix is in
`SPHarness/`. It repairs the resume that #80 built.

## Symptom

On 2026-12-23, around 00:40 CET, the diagnosis session of #89 (`1f5be38c`) had no process any more.
`next_step.py --next-cmd diagnose-task … --launch --led` answered that it was "already running (session 1f5be38c). Open
it and tell it to go on", and resumed nothing. A message sent to it reached an offline entry. The phase stayed lost until
a session woke it by hand, with `claude --bg --resume <session id>`: it then went on with its whole conversation.

Expected (the issue's "Done when"): the launch wakes such a phase, with its whole conversation, and says so; a phase whose
process runs is still reported as running, and never woken twice.

## Evidence

All of it on the user's Mac; Claude Code 2.1.355 at the incident, 2.1.357 for the trials of 2026-12-23.

1. **What stopped #89's session is Claude Code, not the sleep itself.** Its conversation ends, before the wake by hand,
   on "API Error: Your computer went to sleep mid-response", at 13:49:37Z on 12-22. Claude Code's own log
   (`~/.claude/daemon.log`) then says, at 22:37:30Z: `bg retire 1f5be38c: idle-prompt, idle 9h`. The log holds 12 such
   retirements of sessions since 12-09, idle from 61 minutes to 9 hours, most at 8 hours. So a phase that waits
   for an answer overnight is stopped the same way, with no sleep of the Mac.
2. **Claude Code's documentation says that the listing holds such sessions** (its page "agent view"). A session
   "finished or waiting for your next message, and unattached for an hour or more" may have its process stopped, its
   conversation kept. `claude agents --json`, without `--all`, lists "sessions with a running process" and "background
   sessions in the `working` or `blocked` state that have no running process". `pid` and `status` are there "while the
   process is alive". `blocked` means that the session waits for the user.
3. **The listing, reproduced.** A throwaway session that ended its turn on a question is listed
   `state: blocked, status: idle, pid: …`. Its process killed, it stays in `claude agents --json`, `state: blocked`,
   with neither `pid` nor `status`. The listing that the epic's session read at the incident (23:49:49Z) holds the same
   entry for `1f5be38c`: `state: blocked`, neither `pid` nor `status`.
4. **A killed session is not a retired one.** Claude Code restarted that killed session by itself, under the same id,
   after 8 to 13 seconds (seen twice). During that gap, `claude --bg --resume <session id>` does not wake it: it
   prints `note: session ce942a15 is already running in the background, so this started a copy as c275b85c`, then
   `backgrounded · c275b85c`. The copy is a second session, of another id, in the same directory. A resume of a session
   that is alive does the same. The two states look the same in the listing.
   Not tried: a `working` session with no process, and sessions that died with Claude Code's supervisor (a restart of the
   Mac). The documentation says that these show as `failed`, then `stopped`: they are not in the plain listing, and the
   launch already handles them as stopped.
5. **A true wake prints the job's own id**: `note: woke session 5fa89dd7 with its saved options`, then
   `backgrounded · 5fa89dd7`. That session had been stopped with `claude stop`. The retired one of the incident, woken by
   hand with no message, printed its own id too: `backgrounded · 1f5be38c … (idle — send a prompt to start)`. A retired
   session woken with a message, as the launcher does it, is proven by AC-5 only. A session started or woken has its `pid`
   in the listing at once (0.1 s).
6. A session whose turn finished (`state: done`) leaves the plain listing as soon as its process ends. That is why #80's
   trial, which stopped its sessions with `claude stop`, never met the bug.

## Root cause

`open_sessions` in `SPHarness/scripts/launchers/claude.py` returns every entry of `claude agents --json` as an open
session, while Claude Code also lists there the `blocked` and `working` sessions that have no process.

Every reader inherits it. In `_launch_or_resume`, the recorded session is found among the listed ids: "already running",
before the resume is even considered. In `epic_state.py`, `_stopped` leaves the session out, since it is "open", and
`_sessions` shows it as an open one, with `resume: null`.

## Repro strategy

A unit test reproduces it: the fakes of `claude agents --json` need only an entry with no `pid`. Two red tests:

- **the cause**, run as a throwaway on today's code, where it failed for the diagnosed reason: in
  `SPHarness/tests/launchers/test_claude_launcher.py`, a record whose plan session `gone0000` has its conversation kept,
  and the listing
  `{"id": "gone0000", "sessionId": <full>, "kind": "background", "name": <title>, "cwd": <worktree>, "state": "blocked"}`
  (then `"working"`). Assertion: one `claude --bg --resume <full> <resumed line>`, and a message that opens with
  `Resumed`. Today: no `--bg` call, and `"SMP_6 sph-plan s n" is already running (session gone0000)…`;
- **the copy**, which the first fix alone would expose: the same record, the job in the `--all` listing only
  (`agents=[]`, `stopped=[_job()]`), so that today's code reaches the wake, and `claude --bg` answering
  `backgrounded · c0c0c0c0`, another id than the job's. Tried with the filter as a prototype, the launch says
  `Resumed … (session c0c0c0c0)` and **writes the copy in the task's record** in the place of the phase.

## Fix plan

Three changes in `SPHarness/scripts/launchers/claude.py`:

1. **A session is open when it has a process.** `open_sessions` leaves out the entries with no `pid`, as `_sweep` already
   reads "has stopped" (`"pid" not in entry`). The launch and its refusals, `epic_state.py` and `run_phase.py` go through
   it. Three readers keep the whole listing, through a function of its own:
   - `listed_sessions`, which only finds the full id of a session just started;
   - `epic_session.py`, which keeps today's answer for an epic's session that waits with no process: it names it, and
     says to open it and tell it to go on, which wakes it with its conversation. With the filter, it would start a second
     session of the same name beside it, and two would lead the epic (D4);
   - `leader_address`, given the whole listing by its two callers (`build_payload`, `epic_state.py`): it still refuses a
     leader whose name another listed session carries, stopped or not, since a phase sends its questions by that name.

   The form of the wake is chosen by `background_sessions` (`--all`), as today.
2. **A copy is never taken for the phase.** In `_resume`, when the job is listed and `claude --bg` printed another id
   than the job's, Claude Code started a copy, because it holds the original (Evidence 4). Then:
   - the copy's full id is read in the listing, the copy is removed (`remove_session`), and its conversation is marked
     archived (`conversation_file`, `archive_conversation`): `claude rm` keeps it, and the desktop app would list it as a
     second phase;
   - the record is left as it was;
   - the launch is a refusal (`refused` and `error` both set, so the "Not started: …" form, with no line to resume by
     hand: that line would make another copy). It says that Claude Code already runs or restarts the session, that the
     copy it made was removed, and to launch again in a moment; if the answer is the same, to open the session (in
     the app, or `claude attach <id>`) and tell it to go on. When the copy cannot be removed, it gives the copy's
     `claude rm <id>` first.
3. **A stopped phase that no record holds is named** (D5). Where `build_payload` reads the listing, it looks for a session
   with no `pid`, in the worktree or below it, whose name says the phase about to start, and that the task's record holds
   neither among its current sessions nor among the ones set aside. The phase starts, or is resumed, all the same, and
   the message has one more `Warning:` line: the session's name, its id and its folder, that it may hold a question that
   waits for the user, and that they can open it to read it, or remove it with `claude rm <id>`.

The other files:

- `SPHarness/docs/harness.md`: "The resume"; the paragraph on what `claude agents` lists; in the limits of the archive
  guard, a session archived while idle answers "already running" only while its process lives;
- `SPHarness/docs/led-phase.md`, "Limits": beside a session opened by hand, `--led` starts nothing while its process runs,
  and names it in a warning once it has stopped;
- the docstrings that say what is open or listed: `open_sessions`, `background_sessions`, `build_payload` and
  `_launch_or_resume` in `claude.py`, `sessions` in `epic_state.py`;
- the tests: `SPHarness/tests/launchers/test_claude_launcher.py`, `SPHarness/tests/test_epic_state.py`,
  `SPHarness/tests/test_epic_session.py`, and the fakes of the listing, whose running sessions have no `pid` today.

**Blast radius.** For a launch, a run and `epic_state.py`, a `blocked` or `working` session with no process stops counting
as open, as a finished one with no process does today:

- it no longer holds a `--fresh`, a run, nor a launch beside a set-aside session. The old one stays in the app, stopped,
  and would run again only if someone answered it there. Without `--launch`, the message no longer says "already
  running": it names the session, and says that `--launch` resumes it (D7);
- a phase that no record holds (started with the manual line, or opened by hand), once stopped, no longer holds a led
  launch, which names it in a warning (Fix plan 3). `epic_state.py` and a run name it in a warning too (D6). A launch that is not led and
  finds no session in the record does not read the listing, and does not see it, as today.

Nothing changes for a session that has a process.

## Iceberg check

Local. One function misreads a documented listing, and its callers are right once it is. The wider fact, that Claude Code
stops idle phases, is no defect: the resume of #80 exists for it, and `lead-epic.md` already has the orchestrator resume a
`stopped` phase before it answers it, which `epic_state.py` will now show. No Iceberg issue.

## Acceptance

- **AC-1** — A launch whose phase's latest session is listed with no `pid`, `blocked` or `working`, resumes it with its
  conversation (`claude --bg --resume <its session id> <message>`, no other flag) and says `Resumed`. With a `pid`, it is
  still "already running", and nothing starts. Red test, then green: `test_claude_launcher.py`.
- **AC-2** — When the wake prints another id than the job's, the copy is removed (`claude rm`), the record is unchanged,
  the copy's conversation is marked archived, `launch_error` is not `null`, and `message` is `Not started:
  <launch_error>.`, with no command that resumes; when the removal fails, it holds the copy's `claude rm <id>`. Red test,
  then green: `test_claude_launcher.py`.
- **AC-3** — `epic_state.py` gives a recorded session listed with no `pid` once, `status` `"stopped"`, with its `resume`
  command. Red test, then green: `test_epic_state.py`.
- **AC-4** — `harness.md` says that Claude Code stops the process of a session left idle for hours, that `claude agents`
  still lists it when it waits for the user, that a session counts as running when it has a process (an epic's session with no
  process is still named, and nothing starts beside it: D4), and what a launch does when Claude Code answers with a copy; its limit on a session archived while idle, and `led-phase.md`'s on a
  session opened by hand, say "while its process runs", and that a stopped one is named in a warning.
- **AC-5** — A trial on the real Claude Code, run as soon as the code of the two changes is there, in the throwaway folder
  `.trial/t92`, with a throwaway record and sessions on the cheapest model, all removed at the end; its result goes in
  this story:
  1. a session that ended on a question, then retired by Claude Code itself — the line `bg retire <id>` in
     `~/.claude/daemon.log` says so —: the launch resumes it under the same id, and it quotes its first message;
  2. the same session, its process running: "already running", nothing started;
  3. its process killed, the launch run within the gap: no copy stays in `claude agents --json --all`, its conversation is
     marked archived, and a second launch, once the session is restarted, says "already running".
- **AC-6** — `epic_session.py` starts nothing beside an epic's session listed with no `pid`, and names it, as today. Test:
  `test_epic_session.py`.
- **AC-7** — A led launch beside a session of the phase listed with no `pid`, which the record does not hold, starts the
  phase, and its `message` has a `Warning:` line with that session's name, id and folder. A recorded one, current or set
  aside, gives no such line. Red test (today: "already running"), then green: `test_claude_launcher.py`. A session whose
  name says no phase is named too, and so do `run_phase.py --start` and `--resume` (`warnings` of the outcome), and
  `epic_state.py` for every phase (`warnings`): D6. Tests: `test_run_phase.py`, `test_epic_state.py`.
- **AC-8** — With a second session of the leader's name listed with no `pid`, a led launch still refuses that leader, and
  `epic_state.py` still gives no `address`, as today. Tests: `test_claude_launcher.py`, `test_epic_state.py`.

## Decisions

| # | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | A session is open when Claude Code gives it a `pid`; the rule is in `open_sessions`, for the launch, `epic_state.py` and `run_phase.py` (planner's call) | It is the documented sign of a live process, and the sweep's own. A rule in the launch alone would leave the same bug in the two others | Leaving out `state: blocked`: a live phase that waits for an answer is `blocked` too (Evidence 3) |
| D2 | A copy that Claude Code starts in place of a wake is removed at once, and the launch says to try again (planner's call) | Without it, the fix would open a second session in the worktree, recorded as the phase, when the process has just died (Evidence 4). The issue asks that a phase is never woken twice. The id printed is Claude Code's own answer. The copy lives about a second | Waiting 15 to 20 seconds before each wake, to see whether a process comes back: every true resume would pay it, and the delay is a guess |
| D3 | In the 8 to 13 seconds after a crash, before Claude Code restarts the process, a launch that is no wake (`--fresh`, a run) may start beside the session: a limit kept, not guarded (planner's call) | It needs a crash and one of these commands within the same seconds; nothing in the listing tells that gap from a retired session | Refusing while a session with no process is listed, as today: a retired phase would block them until `claude rm` |
| D4 | `epic_session.py` keeps today's answer beside an epic's session with no process: it names it, and starts nothing (planner's call, review round 1) | Opening that session wakes it with its conversation; a second one would lead the epic too, and the user's answer to the first would wake it beside the second | The filter there too: two leaders. Waking it by script, as a phase: new behaviour, beyond this bug |
| D5 | A launch starts a phase beside a stopped session of that phase that no record holds, and names that session in a warning: its id, its folder, and that it may hold a question that waits (the user's choice at the alignment check, against the plan's) | Principle 2: nothing that matters is lost without the user knowing. The work goes on, and the user knows where the old question is | Starting without naming it (the plan's); starting nothing, as today |
| D6 | A stopped session of the worktree that no record holds is also named, in a warning that blocks nothing, by a phase run as a process and by the epic's state; a launch also names one whose name does not say its phase (the user's choice, review round 1, on principle 2; it carries D5 further) | Principle 2: a question that waits must not be lost without the user knowing | A launch alone naming it: the principle knowingly broken elsewhere |
| D7 | A phase prepared without `--launch` whose own recorded session has stopped, its conversation kept: a warning names it and says that `--launch` resumes it; the line for a new session stays (the user's choice, review round 1) | The message would only offer a blank session, and the question that waited would be forgotten | The command that resumes it in place of the line; saying nothing |
| D8 | The phase's conversation held by a stopped job of another id than the recorded one: the launch wakes that job, and the record takes its id (settled in review round 2, without asking; the user may change it until the merge) | A resume that timed out but started all the same, or one done by hand, is the phase as it stands: resuming the recorded one would double it | Refusing, "open that one": the phase would be woken by hand, and the record keep the old id |
| D9 | `run_phase.py --start` beside the phase's own recorded session, stopped, its conversation kept: the run starts, and its `warnings` name that session and the command that resumes it (orchestrator's answer, review round 2) | The user's answer in D7, the same case one step later, and in D6: a warning that blocks nothing, in a run too | Refusing the start; saying nothing |

## Notes for the implementer

- The fakes' running sessions need a `pid`: `_Claude` of `test_claude_launcher.py`, `FakeClaude.agents` of `conftest.py`,
  and the listing written in `test_a_led_setup_starts_the_phase_that_this_session_leads` (`test_setup_task.py`). With the
  filter alone, over a dozen existing tests of the launcher fail for that reason only. A default `pid` added by a fake
  needs a way to say "no process": `test_sweep.py` says it today by leaving the key out.
- `test_a_stopped_session_whose_job_is_listed_is_woken_with_no_flag` and its neighbours answer a wake of `gone0000` with
  `backgrounded · d689aff2`: with D2 that is a copy. Their fake must print the job's id, as the real one does.
- Kill only processes of the trial's own sessions; Claude Code's supervisor serves the user's sessions too.
- Two sessions were left idle for AC-5 by the diagnosis, in `.trial/t92` (Haiku, no Remote Control): "trial t92 A"
  (`ce942a15`), idle since 21:12 on 2026-12-23, and "trial t92 D" (`f14b1793`), idle since 21:22. Claude Code
  retires such a session after one hour at the soonest, most often eight here. Remove them, and the conversations' marks
  as in #89, with the trial.

## Progress notes

**The red run** (2026-12-23, the product code untouched, the fakes' running sessions given a `pid`). `pytest <file>::<test> -v`,
6 failed, each for the diagnosed reason; the 470 other tests of the files concerned passed.

- `test_claude_launcher.py::test_a_session_still_listed_with_no_process_is_woken[blocked]` and `[working]` (AC-1): the
  session with no `pid` is taken for a running one, and nothing is woken:

  ```text
  E  AssertionError: assert [] == [['claude', '...t it again.']]
  E    Right contains one more item: ['claude', '--bg', '--resume', 'd689aff2-394c-4003-8f18-00aa9692ed24', 'You were resumed: …']
  ```

- `test_claude_launcher.py::test_a_copy_started_in_place_of_a_wake_is_removed_and_never_recorded[removed]` and
  `[not removed]` (AC-2): the copy is kept, and taken for the phase:

  ```text
  E  AssertionError: assert ['claude', 'rm', 'c0c0c0c0'] in [['claude', 'agents', '--json'], ['claude', 'agents', '--json', '--all'], ['claude', '--bg', '--resume', …]]
  ```

- `test_claude_launcher.py::test_a_led_launch_names_a_stopped_session_of_the_phase_that_no_record_holds` (AC-7): the
  launch answers "already running":

  ```text
  >  assert len(fake.bg_calls()) == 1 and payload["launch_error"] is None
  E  assert (0 == 1)
  ```

- `test_epic_state.py::test_a_recorded_session_listed_with_no_process_is_stopped` (AC-3):

  ```text
  E  AssertionError: assert ('aaaa1111', None) == ('aaaa1111', 'stopped')
  ```

AC-6 and AC-8 keep today's answers: their tests passed before the fix, and pass after it.

**The trial** (AC-5), Claude Code's real answers, sessions on Haiku, a throwaway record.

- Steps 2 and 3, on 2026-12-23, on a session of their own, "trial t92 E" (`e0d49200`), in a folder of its own: "trial t92 A" and
  "D", which wait for step 1, run in `.trial/t92`, and the launch refuses to resume beside a session it does not know.
  - Its process running: "already running (session e0d49200)", nothing started, the record unchanged.
  - Its process killed, the launch half a second later: listed `blocked` with no `pid`; `launch_error` "Claude Code already
    runs "trial t92 E" (session e0d49200), or is starting it again; it started a copy of it, which was removed. …", in
    2.3 s; the record unchanged; `claude agents --json --all` held the session alone, and the copy's conversation had
    `{"archived":true,…,"by":"sdk"}`. Twenty seconds later the session had a new `pid`, under its own id, and a second
    launch said "already running".
  - Removed, both conversations marked archived.
- Step 1, on 2026-12-23 with the code of review round 1, on "trial t92 A" (`ce942a15`), which waited on its question. The log:
  `[2026-12-23T21:10:40.264Z] [bg] bg retire ce942a15: idle-prompt, idle 60m`. It was then listed `blocked`, with neither `pid`
  nor `status`.
  - The launch: "Resumed "trial t92 A" (session ce942a15), with its whole conversation.", in 0.9 s, `launch_error` `null`, under
    the same id, with a new `pid`. One `Warning:` line named "trial t92 D" (`f14b1793`, retired at 21:22:40Z, `idle 61m`), its id
    and its folder: it was in no record.
  - Its conversation: the resumed session asked its question again, word for word as its first message had dictated it: "I need
    your decision: red or blue? I am blocked until you answer." Asked by a message of another session to quote that first
    message, it refused, since the request was not its user's: the question asked again is the proof, not a quote.
  - Steps 2 and 3 again, on the same session: running, "already running" and nothing started; killed, the copy (`4bf89bc2`)
    removed and its conversation marked archived, the record unchanged, then, 20 s later, "already running".
  - Both sessions removed, every conversation started in `.trial/t92` marked archived, the folder removed.

**Review round 1**, against the Fix plan: `run_phase.py` and `epic_state.py` now need the whole listing too (D6), so
`open_sessions` is gone: `listing` reads it, and `with_process` keeps what is open. The full id that the record lacks is
taken from the listing (`kept_conversation`), so that such a phase is resumed too. New in the file list:
`SPHarness/scripts/run_phase.py` (its `warnings`) and `SPHarness/docs/lead-epic.md` (what the orchestrator does with them).

**Review round 2**: the warnings on stopped sessions are also in the messages where nothing starts (already running, refused,
failed), after the text that AC-2 gives; the warning of D7 gives the whole `next_step.py … --launch` command, since the setup
prints it too and takes no `--launch`.
