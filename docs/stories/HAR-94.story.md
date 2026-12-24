# HAR-94 — Rare cases where a launch misreports a stopped phase session

The last task of the epic #47 (order O-7 of #47, on the user's yes), a follow-up of #92: four findings of round 3 of its
review, left open there. A bug of the product: the fix is in `SPHarness/`.

## Symptom

#92 made a launch resume a phase whose process Claude Code stopped, and name the stopped sessions that may hold a question of
the user. In four rare cases, what it says or records about such a session is wrong:

1. **Two contrary answers** (F-013). The phase's recorded session has stopped; the user started the phase again by hand, and
   that session runs. A hand-off without `--launch` says that the phase is already running, then that a new session starts
   without the old conversation (nothing starts), with a command to resume it that the launch would refuse.
2. **The phase's old session, reported as unknown** (F-014). After the launch woke the job that holds the phase's
   conversation under another id, the old recorded job, still listed, is reported as a session that no record holds: "open it
   to read it". Opening it continues the same conversation beside the phase.
3. **A command without `--led`** (F-015). A session that leads the phase and runs, as printed, the command that resumes the
   phase's stopped session resumes a phase that does not learn who leads it.
4. **A phase resumed under another name and another model** (F-016). The job that the launch wakes may be one made by hand
   with `claude --bg --resume <conversation>` alone. The launch announces it under the phase's name, which it does not have.

Expected: the "Done when" of the issue, with the user's choice for case 4 (D1).

## Evidence

Read in the code and reproduced by throwaway tests on today's code (5 failed, each for the reason below). For cases 2 and 4,
also tried on the real Claude Code 2.1.357 on 2026-12-23: throwaway sessions, in a folder of their own, all removed since,
their conversations marked archived.

1. **What a job made by hand is.** A session started with an agent, a name, `--remote-control` and the model Haiku was
   stopped and its job removed; then `claude --bg --resume <conversation> <message>`:
   - **the name is lost**: `claude agents --json` gives one that Claude Code made from the conversation
     (`number-hold-red-blue`);
   - **the model is lost**: Claude Code saved `--model fable` for the job, the user's default. Woken as the launch does it, it
     answered on Fable, though its agent's file says `model: haiku`. The wake says `woke session … with its saved
     options (--model)`: neither the agent, the name nor Remote Control is among them;
   - **the agent's instructions are kept**: it answered with a word that only they give;
   - **Remote Control is kept**: each wake shows `/remote-control is active`, on the same link. The conversation carries it.
     So the missing Remote Control that the review supposed is not there.
2. **It may have the recorded id.** Without a `/clear`, a job made by hand takes the first characters of the conversation's id,
   as the first one did: the id that the record holds. The review saw the case under another id only.
3. **Removed, then resumed with the phase's flags** (`claude rm <id>`, then the command of a session whose job was
   removed), it comes back under the phase's name, on its agent's model, on the same Remote Control link, with its whole
   conversation.
4. **The same, with the old recorded job still listed** (the case of F-014, after a `/clear`): that resume starts no copy; the old
   job, removed after it, leaves the resumed session running.
5. **The old recorded job continues the same conversation.** Stopped after its `/clear`, it is listed under its first session
   id, and woken it went on with the conversation of the `/clear`. Woken while the other job runs, it was a copy instead: a
   second session of the phase in both cases.

## Root cause

`SPHarness/scripts/launchers/claude.py` treats the phase's stopped session as one job that keeps the phase's options and stands
alone, while Claude Code may hold several for one conversation, and one that does not have them:

- **F-016 and F-014** — `_resume` wakes whatever job `_job_of` gives as if it were the one that the pipeline started: it never
  looks at the name that the listing gives it, and, when it writes that job's id in the record, it leaves the old one listed,
  which `stopped_unrecorded` then no longer finds in the record.
- **F-013 and F-015** — `own_stopped` writes one text, for one situation: a new session about to start, by a caller who does not
  lead. `build_payload` calls it without saying that the phase already runs, and the text does not say what a leader adds.

## Repro strategy

Unit tests reproduce the four cases, in `SPHarness/tests/launchers/test_claude_launcher.py`, with its fakes (`_Claude`,
`_stopped_record`, `_waiting`, `_listed`, `_job`, `conversations`). Each was run as a throwaway on today's code, and failed:

| Case | Set-up | Assertion | Today |
|---|---|---|---|
| F-013 | the recorded plan session `gone0000` listed with no `pid`, its conversation kept; `hand0000`, of the same title, listed with a `pid`; `build_payload` without `launch` | `already running (session hand0000)`; a warning names `gone0000`; no `--resume`, no word of a new session | `… is kept: a new one starts without it. To resume it instead: … --launch --resume gone0000` |
| F-014 | `gone0000` with a `/clear` recorded, still listed with no `pid`; `bbbb0000`, of the phase's title, holds that conversation; a launch | `claude rm gone0000` was called, and the message says it | no `claude rm`; `stopped_unrecorded` then says of `gone0000` "a session that the record of the task does not hold … open it to read it" |
| F-015 | `gone0000` alone, stopped; `build_payload` without `launch` | the warning holds `--led` | it does not |
| F-016 | a stopped job that holds the conversation, named `number-hold-red-blue`, under the id `gone0000`, then `bbbb0000`; a launch | `claude rm <id>`, then the resume with `--agent`, `-n` and `--remote-control` | no `claude rm`; woken with no flag, `Resumed "SMP_6 sph-plan s n"` |

## Fix plan

In `SPHarness/scripts/launchers/claude.py`:

1. **`_resume`, a job that does not have the phase's name** (F-016, D1). When the name that the listing gives the job is not the
   recorded title, or there is none:
   - the conversation is written in the record's entry first, which may lack it: once the job is gone, nothing else gives it;
   - the job is removed (`remove_session`), then the conversation is resumed in the form that exists for a session whose job was
     removed: the phase's agent, its title, Remote Control, and the model of its first launch when recorded, else its agent's;
   - the message has one `Warning:` line, true whether the resume then succeeds or fails: the phase's session was named
     `<other name>` (or had no name), with its id; it was removed, its conversation kept, to be resumed under the phase's name, on
     the recorded model or on its agent's (which one is said). Under another id than the recorded one, it adds that a `/clear` made
     in it is not followed: neither the record nor the listing knows it;
   - when the removal fails, nothing is resumed: a flag on a job still listed would start a copy. The launch is a
     refusal ("Not started: …") that gives the job's name, the reason and its `claude rm <id>`, and says to launch again. So it is, with no removal
     tried, when that listing gives the job a `pid`: Claude Code has just started it again, and it is open.
2. **`_resume`, the old recorded job** (F-014). Once the resume succeeded under another id than the recorded one, and only then,
   the old recorded job is removed when `claude agents --json --all` listed it with no `pid`, unless point 1 has just removed
   it. A `Warning:` line says that it was removed, and
   that its conversation goes on in the resumed session; when the removal fails, or the job has a `pid`, it gives the reason and `claude rm <id>`, and
   says not to open it: it would continue the same conversation beside the phase.
   The check that a wake printed the job's own id, else a copy is dropped, stays for a wake alone: after point 1, the id printed
   is the phase's, whatever it is.
3. **`own_stopped`** (F-013, F-015):
   - told by `build_payload` that the phase already runs, it says that the phase's recorded session has stopped and that its
     conversation is kept, with no command and no word of a new session;
   - else, when the command it gives has no `--led`, it adds in words that a session that leads the phase adds `--led` to
     it. `run_phase.py`, whose command has `--led`, keeps its text.

The other files:

- `SPHarness/docs/harness.md`: "The resume" and the paragraph on the forms of the resume in "The record, and the sessions' end" (a
  job with another name; the old job removed), and the paragraph on the stopped sessions named without `--launch` (the phase
  already running; `--led`);
- the docstrings of `_resume`, `_job_of`, `own_stopped` and `build_payload`;
- the tests, in `test_claude_launcher.py`.

**Blast radius.** The launch of a phase whose session has stopped, and the message of a hand-off without `--launch`. A phase's
session that has its name, the common case, is woken as today, with no flag. A session that the user renamed gets the phase's
name back, and the message says the name it had (D1); started with `--model` by a launch that was not led, which records no model, it
also comes back on its agent's model, which the message says. `epic_state.py`, `run_phase.py` and the finish do not change. A
throwaway prototype of points 1 and 2 left the 483 tests of the launcher, `run_phase.py`, `epic_state.py` and `setup_task.py`
green.

Left as it is: beside a session open in the worktree whose name does not say its phase, the warning on the phase's stopped session
still gives its command, which the launch refuses while that session is open, and says so.

## Iceberg check

Local. The rule of #92 and #80, one conversation resumed in one of two forms, stands: the fix chooses the second form in one more
case, and removes what the first one left. No Iceberg issue.

## Acceptance

Each test of AC-1 to AC-4 is red before the fix, then green, in `test_claude_launcher.py`.

- **AC-1** (F-013) — Without `--launch`, when the phase runs in another session than its recorded one, stopped, its conversation
  kept: `message` opens with "already running" and the running session's id, and one `Warning:` line names the stopped one and
  says that its conversation is kept. It holds no command that resumes and does not speak of a new session.
- **AC-2** (F-014) — A launch that resumes the phase under another id than the recorded one calls `claude rm` on the old recorded
  job when it is listed, after the resume, and `message` says it; when the removal fails, the launch still succeeds and
  `message` gives `claude rm <the old id>`. A resume that failed removes no old job, and neither does one whose old job has a `pid`.
  Both ways to resume are tested: `bbbb0000` woken under the phase's name, and `bbbb0000` of another name, the case met on the
  real Claude Code: `claude rm bbbb0000`, the resume with the flags, which prints a third id, then `claude rm gone0000`, in that order;
  the session printed is not removed, and the record holds its id.
- **AC-3** (F-015) — Without `--launch`, the warning on the phase's own stopped session says that a session that leads the phase
  adds `--led` to the command.
- **AC-4** (F-016) — A launch whose job to wake has another name than the phase's, or none, under the recorded id or another: the
  job is removed, then the conversation is resumed with the phase's agent, title, Remote Control and recorded model;
  `message` says `Resumed` and, in one `Warning:` line, the name it had and the model it resumes on. The recorded job itself, renamed,
  with a `/clear` recorded, gives one `claude rm` and one such line. When the removal fails, no `claude --bg` is run,
  `launch_error` is not `null`, and `message` gives `claude rm <id>`; a job that has a `pid` is not removed, and nothing starts. When the resume fails after the
  removal, `message` says that the job was removed and its conversation kept, the record holds the
  conversation, so that a later launch resumes it, and the line by hand is the one with the flags. A job under the recorded id that
  was started with another conversation than the one of the `/clear` resumed: the line also gives that conversation, with its
  `claude --resume <id>` (D6); so does the line of AC-2 on the old recorded job, when it does not have the phase's name. Resumed under a new id by a launch that is not led, the phase keeps its recorded model and leader.
- **AC-5** — `SPHarness/docs/harness.md` says what the launch does in the four cases.
- **AC-6** — A trial of the fixed launch (`build_payload`) on the real Claude Code, in a throwaway folder of the worktree with a
  throwaway record and sessions on the cheapest model, all removed at the end; its result goes in this story:
  1. a job made by hand under the recorded id, stopped: the launch resumes it under the phase's name, on its agent's model, and
     says the name it had;
  2. after a `/clear`, a job made by hand under another id, the recorded one still listed, both stopped: one session is left in
     `claude agents --json --all`, with the phase's name, and it remembers the conversation.

## Decisions

| # | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | A job to wake that does not have the phase's name is removed, its conversation kept, and the conversation is resumed with the phase's name, agent, model and Remote Control; the message says the name it had (the user's choice, after the trial; the last part is a precision of the orchestrator that the user kept) | The phase comes back whole, on its own model and under the name by which an orchestrator writes to it. Naming the old name keeps a rename by the user from being lost in silence | Waking it as it is and saying so: the work goes on with a model that nobody chose for it |
| D2 | The old recorded job is removed after the resume, never before, and a failed removal does not fail the launch (planner's call) | Before it, a resume that fails would leave neither. The phase is resumed all the same, and the message gives the command | Removing it first |
| D3 | A job is put back as the phase's when it does not have the phase's name, whatever made it: by hand, or renamed by the user. The listing gives nothing that tells the two apart (planner's call) | A job made by hand may have the recorded id (Evidence 2); a file of Claude Code (`~/.claude/jobs/`) holds the job's options, but its form is not promised | Reading that file; comparing the ids alone |
| D4 | F-013, F-014 and F-015 are fixed as the issue says (settled with the orchestrator) | The issue gives each fix, on the user's yes to the task | — |
| D5 | A job that has a process in the listing read just before is never removed (planner's call, review round 1) | Claude Code starts a session again by itself after a crash: `claude rm` would cut its turn, where today's wake leaves it alone | Trusting the first listing, read a moment earlier |
| D6 | A job under the recorded id may have been made by hand from the conversation before the recorded `/clear`: the conversation of the `/clear` is resumed all the same, and the message gives the other one, with its id (orchestrator's answer, review of the code: the user's answer 2 of the alignment check, a session made by hand is put back all the same and the message says what is not followed) | The listing does not tell it from a phase renamed after its `/clear`; nothing is lost without the user knowing | Resuming the conversation written to last: a guess on dates, beyond the story |

## Notes for the implementer

- `test_a_stopped_job_that_holds_the_phases_conversation_under_another_id_is_woken[still listed]` is the set-up of F-014: extend
  it rather than write another.
- `/clear` can be sent as a message: `claude --bg --resume <session id> "/clear"`. A throwaway folder must be inside the worktree and no
  repository of its own, or Claude Code does not trust it. An agent file in its `.claude/agents/` is enough.
- What D1 costs, against today's wake: a job made by hand under another id, then cleared by hand too, goes on today with the
  conversation of that `/clear`; put back as the phase's, it is resumed with the one before, and the message says so. The other
  conversation stays in Claude Code's list of conversations.
- Limit kept: when the removal of the old recorded job fails, the next reading of the list (`epic_state.py`, a run, a hand-off)
  names it again as a session that no record holds. The launch has said not to open it, and gave its `claude rm`.

## Progress

**Red, on the code before the fix** (`test_claude_launcher.py`; 14 failed, each for the cause diagnosed):

| Test | Failure |
|---|---|
| `test_without_launch_a_phase_that_runs_beside_its_stopped_session_gives_one_answer` (AC-1) | `assert ('--resume' not in '"SMP_6 sph-…ume gone0000'`: the message holds `--launch --resume gone0000` |
| `test_a_stopped_job_that_holds_the_phases_conversation_under_another_id_is_woken[still listed]` (AC-2) | `assert ['--bg'] == ['--bg', 'rm gone0000']` |
| `test_the_old_recorded_job_that_stays_is_said[the removal fails]` (AC-2) | `assert ['--bg'] == ['--bg', 'rm gone0000']` |
| `test_the_old_recorded_job_that_stays_is_said[it has a process]` (AC-2) | `ValueError: not enough values to unpack (expected 1, got 0)`: no warning |
| `test_without_launch_the_phases_own_stopped_session_is_named` (AC-3) | `assert '--led' in 'Warning: "SMP_6 sph-plan s n" (session gone0000), …'` |
| `test_a_job_without_the_phases_name_is_put_back_as_the_phases` (AC-4, 6 cases; AC-2 for another id) | `At index 4 diff: 'You were resumed: …'`, `Right contains 8 more items, first extra item: 'sph-create-plan'`: woken with no flag |
| `test_a_job_without_the_phases_name_that_stays_is_not_resumed[the removal fails]` (AC-4) | `assert ['--bg'] == ['rm gone0000']` |
| `test_a_job_without_the_phases_name_that_stays_is_not_resumed[it has a process]` (AC-4) | `assert ['--bg'] == []` |
| `test_a_resume_that_fails_once_the_job_is_removed_loses_no_conversation` (AC-4) | `assert ['--bg'] == ['rm gone0000', '--bg']` |

`test_the_old_recorded_job_that_stays_is_said[the resume fails]` was green before the fix too: it holds the order of D2, that a
resume that failed removes nothing.

**The trial of AC-6**, on Claude Code 2.1.357, 2026-12-24: `build_payload` itself, in a throwaway folder, with its own record. The
phase's agent ran on Haiku, the jobs made by hand on Sonnet, to tell the two apart.

1. The job made by hand under the recorded id was named `zorblax memory check`. The launch gave `Resumed "HAR_9994 sph-plan trial"`
   and `Warning: the phase's session was named "zorblax memory check" (session a15b8b36). It was removed, its conversation kept, to
   be resumed as "HAR_9994 sph-plan trial" on its agent's model.` The session answered on Haiku, with the word it had been told to
   remember. Launched once more, under the phase's name, it was woken with no warning.
2. After a `/clear`, a job made by hand under another id (`mango zorblax`), the recorded one still listed, both stopped: the launch
   removed both, with one line for each, and one session was left in `claude agents --json --all`, `HAR_9994 sph-plan trial`. It
   answered on Haiku, with the word told after the `/clear`. The guard did not write the `/clear` in the throwaway record: the
   trial wrote it.

A first try was void: it resumed a session right after its `claude stop`, and Claude Code started copies. The launch then refused
beside the open ones, as it does today. Every session of both tries was removed, and its conversation marked archived.

**The same trial again, on the code as fixed by the review** (`84fca3c`), 2026-12-24, on the user's request before the merge. Scenarios 1 and
2 gave the same results: one session left each time, `HAR_9994 sph-plan trial`, on Haiku, with the word it had been told to remember.
A third one tried the review's fixes:

3. F-001 and F-002: after another `/clear`, the recorded job was removed, and one made by hand from the conversation before that `/clear`
   took the recorded id again, on Sonnet, with a word of its own. The launch resumed the conversation of the `/clear`, on the recorded
   model (`on the model of its first launch, haiku`), and its line gave the other conversation, `claude --resume 0b0204f6-…`. The
   recorded leader and model followed under the new id.

The fix of F-006, the same sentence on the old recorded job, was not tried there: unit tests alone prove it. Every session was
removed, and its conversation marked archived.
