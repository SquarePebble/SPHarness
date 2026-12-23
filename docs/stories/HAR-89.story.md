# HAR-89 — Finished and resumed phases leave ghost entries in the app's session list

A task of the epic #47, after #80 (order O-5 of #47: "it must be in the epic: it is an orchestration bug"). A bug of
the product: the fix is in `SPHarness/`.

## Symptom

The desktop app's sidebar fills with "Untitled" entries, grouped under each task's worktree folder (HAR_72, HAR_80,
HAR_83, HAR_84, HAR_87…). Opened, an entry shows no conversation, only the app's screen "this workspace isn't trusted
yet", and it has no link to copy. They are on the desktop only: the phone does not list them. The user cannot tell
them from the live phases, and archives them by hand (they did so for HAR_51 and HAR_52).

Expected (the issue's "Done when"): after a task's finish, its phases leave no entry in the desktop sidebar nor on the
phone, and their conversations can still be resumed; a resumed phase shows one entry, under its own name.

## Evidence

All of it from 2026-12-22, Claude Code 2.1.355, on the user's Mac.

1. **On disk, nothing is lost.** Every phase conversation of HAR_72, HAR_80 and HAR_87 keeps its name
   (`custom-title` lines, and `<id>/custom-title.json` with the title sent to the server). The desktop app's own
   session store (`claude-code-sessions/…/local_*.json`) holds no record of these folders. The app keeps three kinds of
   entries in its web storage: `local_<id>` (its own sessions), `session_01…` (Remote Control sessions, which carry the
   phases' names) and `local_cli_<hash>` (command-line conversations found on the Mac). The entry the user opened under
   HAR_72 is a `local_cli_…` one, with an empty title.
2. **The user's screenshot, this morning**: one "Untitled" entry per phase session. HAR_72, HAR_80, HAR_83 and HAR_84
   each show two (plan and implementation). HAR_87 showed one, its plan, while that plan still ran. No entry under these
   folders carried a phase's name. Later, #80's removed trial folder showed four "Untitled" entries where there had been
   one. Its folder holds five conversations, none marked archived: four sessions, and one `claude -p` run. Which of the
   five has no entry was not checked; the `claude -p` run is the likely one. So the app lists conversations, grouped by
   folder, and finds them after the fact.
3. **The trial in this worktree** (the user's eyes on the sidebar and the phone; three throwaway sessions on Haiku,
   started as the launcher starts a phase: `claude --bg -n <title> --remote-control <title> <prompt>`):
   - (a) Started: each session shows twice. It appears named under "SPHarness" (the repository's group, on the
     desktop and the phone) and "Untitled" under "HAR_89" (the worktree's folder, desktop only). This session shows
     twice too. Trial 2 was started without any of the inherited `CLAUDE*` variables, so it had no "launched by" link
     to the orchestrator in its conversation. It also showed twice: that link is not the cause.
   - (b) After `claude rm` of trials 1 and 2: both named entries are gone, on the desktop and the phone; the three
     "Untitled" entries stay. Opened, one shows only "this workspace isn't trusted yet".
   - (c) The user archived one "Untitled" entry from its menu: it left the list, nothing else changed. A snapshot of the
     disk before and after shows the archive wrote one file, `<config>/projects/<folder>/<id>/archived.json` =
     `{"archived":true,"at":"2026-12-22T13:13:15.302Z","by":"sdk"}`, beside the conversation, which stayed
     byte-identical. 50 such files exist on the Mac, among them the HAR_51 and HAR_52 conversations the user cleaned up
     by hand; HAR_72's two conversations have none.
   - Then `claude -p --resume` of that archived conversation answered with its whole context, and Claude Code itself
     rewrote the file to `{"archived":false,"at":"2026-12-22T13:14:48.219Z","by":"cli"}`. A resume unarchives by
     itself, so #80's resume of a lost phase keeps working on an archived conversation.
   - (d) Trial 3 was started, and its conversation marked archived by hand (the file as above) while it ran. Its named
     entry stayed, on the desktop and the phone, so its Remote Control stayed connected; its "Untitled" twin left the
     list. It still answered a message sent to it through Claude Code's messaging between sessions, and the mark held
     through that turn. Trial 3 was in no task's record, so the archive guard did not act on it.
4. **No Claude Code way to archive**: no command, flag or slash command (`claude --help`, the CLI and commands
   reference); `claude rm` removes the background job only ("Its conversation is kept"). The Python Agent SDK has
   `rename_session` and `tag_session`, no archive. The TypeScript Agent SDK names "the functions that rename, tag,
   archive, and delete sessions" without documenting the archive one; the harness is Python and uses no Node SDK.

## Root cause

The pipeline never marks a phase's conversation archived. The desktop app lists every Claude Code conversation it
finds on the Mac, and keeps an entry until the conversation has `<id>/archived.json` with `"archived": true`. In a
worktree folder that the app has not trusted itself, the entry is "Untitled". But the pipeline ends a phase's session
with `claude rm` only: `finish_task.py` `_remove_sessions`, the sweep in `launchers/claude.py` `_sweep` /
`remove_sessions`, and the finish's `close_session`. That removes the background job and its named entry and leaves
the conversation, and with it the "Untitled" entry. Nothing in the pipeline marks the conversation while the phase
runs either, so a running or resumed phase shows twice: named, and "Untitled".

The "Untitled" title itself comes from the desktop app's trust of the worktree folder, which the pipeline does not set
and should not: the fix hides the entry instead.

## Repro strategy

The app's listing cannot run in a test; what it does with the mark was proven by the trial (Evidence 3, steps c and
d). The red tests prove the pipeline's side, which is the defect: after each moment where the pipeline ends a session
for good, and while a phase runs, the conversation carries the mark. Fixtures follow the evidence:

- **A conversation**: `$CLAUDE_CONFIG_DIR/projects/<folder>/<id>.jsonl`, with a `custom-title` line and a line that
  records its `cwd`. `<folder>` is the worktree's path with every character other than a letter or a digit replaced
  by `-`, as Claude Code names it: `/…/HAR_80/.trial/resume-80/repo-worktrees/HAR_80` →
  `-…-HAR-80--trial-resume-80-repo-worktrees-HAR-80`.
- **The existing marks**: the two shapes of `archived.json` observed above.
- **A sibling task**: the folder of a task whose number extends this one's (`HAR_<N>0` beside `HAR_<N>`), which must
  stay unmarked.

The red tests:

- `SPHarness/tests/test_finish_task.py`: a finish after a merge, an abandon, and a finish with `--keep-worktree`. The
  task's record holds a session; its worktree's folder holds that session's conversation, a `claude -p` run's
  conversation and a conversation opened by hand; a folder beneath the worktree holds one more. After each of the
  three, every one of these has `<id>/archived.json` with `"archived": true` and its `.jsonl` unchanged, and the
  sibling task's conversations have none. **Fails today**: the finish writes no mark.
- `SPHarness/tests/launchers/test_sweep.py`: a sweep marks the conversations of every removed task worktree of the
  repository, whether or not it had a ghost session to remove (the backlog, D6). It marks a folder beneath such a
  worktree too. It leaves unmarked the conversations of a task worktree that still exists, those of a sibling task's
  existing worktree, and those of a folder that is not a task worktree of this repository. **Fails today.**
- `SPHarness/tests/test_session_guard.py`: in a recorded pipeline session, each hook the guard runs on (`SessionStart`,
  `PreToolUse`, `Stop`) marks the conversation of `CLAUDE_CODE_SESSION_ID` when its mark is not already `true`. That
  includes overwriting `{"archived":false,…,"by":"cli"}`, as a resume leaves it. It also includes a fresh launch,
  where the record has no entry for the session at `SessionStart` and gets one before the next hook: that hook marks
  it. A session that is not the pipeline's gets no mark. **Fails today.**
- `SPHarness/tests/launchers/test_claude_launcher.py`, the marking itself: absent → written; `"archived": false` →
  `true`; already `true` → left as it is; a file of another shape (not JSON, not an object, or a key other than
  `archived`, `at`, `by`) → left as it is, and a reason naming the conversation is returned; a write that fails → a
  reason, never an exception. **Fails today**: nothing marks.

## Fix plan

1. `SPHarness/scripts/launchers/claude.py`, next to `conversation_file`: the mark. It marks one conversation by its
   session id, and the conversations of a worktree by its path. A conversation is the worktree's when the `cwd` its
   lines record is the worktree or a path beneath it. The folder's name only narrows the search, to folders whose name
   is the worktree's encoded name, or that name followed by `-` (so `HAR_9` never takes `HAR_90`). A mark writes
   `{"archived": true, "at": <now, UTC, ISO>, "by": "sdk"}` atomically, only over a file that is absent or of the
   observed shape (D2). A failure is a reason naming the conversation, never an exception.
2. `SPHarness/scripts/finish_task.py`: right after `_remove_sessions`, before the worktree is removed (a stop there
   must not skip it), both paths that remove the task's sessions mark every conversation of the task's worktree, its
   own session's included: the finish after a merge (with or without `--keep-worktree`, D8) and the abandon. A reason
   is a warning line of the report, so `close_session` is then `null`, as for any warning. The report says how many
   conversations were archived and that they can still be resumed.
3. `SPHarness/scripts/launchers/claude.py` `_sweep`: at each sweep (every setup, hand-off and finish), the
   conversations of every removed task worktree of the repository are marked. A task worktree is a directory of the
   repository's worktree root shaped as a task's (`<prefix>_<N>`), and it is removed when that directory no longer
   exists. The conversations found are those of a removed worktree or beneath it, by the `cwd` they record, as in
   step 1. This covers the ghosts it removes and today's backlog (HAR_72, HAR_80…) alike (D6); a conversation already
   marked is left as it is. Since this pass comes back to the same old worktrees at every sweep, its failures are one
   summary line (how many conversations, the first one named) in the sweep's output. That line is not a warning that
   keeps a finishing session open: otherwise one old conversation that cannot be marked would hold every later finish's
   `close_session`.
4. `SPHarness/scripts/session_guard.py`: on every hook the guard runs on (`SessionStart`, `PreToolUse` on `Bash`,
   `Stop`), once it has found the session's entry in the record, the conversation of `CLAUDE_CODE_SESSION_ID` is
   marked when its mark is not already `true`. It is a read of one small file in the common case (D3). The first hook
   after the launcher records a fresh session marks it; a resume's own `"archived": false` is marked again at the next
   hook. A `/clear` moves the mark to the new conversation, and the old one keeps the mark it got while it ran. The
   guard stays silent on a failure, as its contract says for anything it cannot write (D4).
5. `SPHarness/docs/harness.md`, "The record, and the sessions' end": the mark, when it is written, that the
   conversation stays and a resume unarchives it, and the risk of the format (Risks). Where the launcher's docstring
   says a phase "is listed in the desktop app's sidebar", it should say that the phase is listed once, by its name.

Blast radius:

- **The guard** runs on every hook of every session of the repository. The mark is added after its existing checks,
  so only a recorded pipeline session reaches it. It writes the same file that the app writes when the user archives a
  conversation, and the guard removes a phase whose Remote Control it sees end. Trial 3 kept its Remote Control under
  the mark (Evidence 3d), and AC-6 checks it on a recorded phase.
- **The finish and the sweep** gain one step that cannot fail them.
- **Nothing is deleted**: the conversations, `claude --resume` and #80's resume are unchanged.
- **#87** also changed `launchers/claude.py`; it is merged into this branch.

## Iceberg check

Local. The cause is one missing step at the places where the pipeline starts and ends sessions. It is not a wider
design fault: the pipeline's record of sessions, the guard and the sweep already sit at exactly those places, and the
fix adds to each. The "Untitled" title (the app's trust of a worktree) is the desktop app's business. With the mark,
the entry is hidden and the title no longer matters. No Iceberg issue.

## Risks

- **The mark is Claude Code's own file, in a format it does not promise** (`<id>/archived.json`, written by the
  desktop app as `"by":"sdk"` and by the command line as `"by":"cli"`). Claude Code offers no command to write it
  (Evidence 4). So the harness writes it only over a file that is absent or of the shape observed. Any other shape is
  left alone. A mark that fails is a warning naming the conversation, and never fails a finish, a sweep or a session
  (D2). If Claude Code changes the format, the entries come back as today's ghosts, and the warnings say so.
- **Claude Code's own unarchive on a resume**, before or after the guard's first hook, was not observed in that order.
  Since the guard marks again at every hook, a resumed phase may show its "Untitled" twin until its first hook (a
  shell command or the end of its first turn), no longer. So may a freshly launched one, whose first hook comes before
  the launcher records it. AC-6 checks both.

## Acceptance

- AC-1: after a finish after a merge (with or without `--keep-worktree`) and after an abandon, every conversation of
  the task's worktree (by the `cwd` it records: the worktree or beneath it) has `<id>/archived.json` with
  `"archived": true`. Each `.jsonl` is unchanged, and a sibling task's conversations (`HAR_<N>0`) are not marked (the
  red test in `test_finish_task.py`).
- AC-2: a sweep marks the conversations of every removed task worktree of the repository, and of the folders
  beneath it, the same way, whether or not a ghost session was removed. It marks none of an existing worktree's, nor
  of a folder outside the repository's task worktrees (`launchers/test_sweep.py`).
- AC-3: every hook the guard runs on, in a recorded pipeline session, marks that session's current conversation when
  its mark is not already `true`. This covers a session that the record holds only from its second hook, and a mark
  set to `false` by a resume. No other session is marked (`test_session_guard.py`).
- AC-4: the mark is written only over an absent file or one whose keys are among `archived`, `at`, `by`. A file that
  already says `"archived": true` is left as it is, silently, whatever its other keys. Any other file is left
  byte-identical, and the caller gets a reason naming the conversation. The sweep's pass over removed worktrees gives
  its failures as one summary line that does not make `close_session` `null` (`launchers/test_sweep.py`). No failure raises, and none
  changes a finish's or a sweep's outcome beyond a warning line (`launchers/test_claude_launcher.py`,
  `test_finish_task.py`).
- AC-5: `SPHarness/docs/harness.md` states when the pipeline marks a conversation archived, that the conversation is
  kept, that a resume unarchives it, and the risk of the format.
- AC-6, a trial with the user's eyes, at the end of the implementation, on a throwaway task:
  - a phase started by the launcher shows once in the desktop sidebar, by its name, at the latest after its first
    shell command (its "Untitled" twin may show before), and is still running after that command;
  - after it is stopped and resumed by `next_step.py --launch`, it shows once again, at the latest after its first
    shell command;
  - after the task's finish, none of its sessions is listed, on the desktop or the phone, and `claude --resume <id>`
    still opens a conversation.

## Decisions

| ID | Decision | Why | Rejected |
| --- | --- | --- | --- |
| D1 | Diagnose with a trial in this worktree, three throwaway sessions on Haiku, the user looking at the sidebar and the phone (the user's answer, "Lance"). | The issue asks to find the cause with the real Claude Code and the desktop app. | A throwaway folder outside the repo; no trial. |
| D2 | No Claude Code way to archive exists, so the harness writes `<id>/archived.json` itself. It writes only over a file that is absent or of the observed shape, and a failed mark is a warning naming the conversation, never an error of a finish, a sweep or a launch (the orchestrator's precision, kept by the user, at the trial's last step). Principle accepted: It does not reinvent the wheel — the harness writes Claude Code's own archive mark, in a format Claude Code does not promise, because no command or Python call writes it; the user's answer after review round 1 (A, "accept", with these safeguards). | The format is Claude Code's, not promised; the pipeline's runs must not depend on it. | Failing the finish on a mark; a Node Agent SDK dependency for an undocumented call. |
| D3 | A running phase's conversation is marked by the archive guard, at every hook it runs on, when the mark is not already `true`. (planner's call) | At `SessionStart` of a fresh launch the record does not hold the session yet: the launcher adds it after `claude --bg` returns (`launchers/claude.py`, the launch path). A resume rewrites the mark to `false` at a moment not observed. Marking at every hook settles both, and also follows a `/clear`'s new conversation; in the common case it costs reading one small file. | Marking at `SessionStart` only (misses a fresh launch); marking by the launcher after the launch (races the session's own start, misses a `/clear`). |
| D4 | The guard stays silent when a mark fails; the finish and the sweep report it. (planner's call) | The guard's contract leaves a session alone on anything it cannot write, and a hook's output would land in every phase. The finish marks the conversation again and warns. | A warning from the hook. |
| D5 | The finish marks every conversation recorded in the worktree or beneath it, not only the record's sessions and runs. The user's answer at the alignment check, question 3 (A). | Sessions opened by hand there and trials beneath it are listed as "Untitled" entries too (Evidence 2, #80's trial folder). A `claude -p` run's conversation may not be listed, and marking it changes nothing then. | Only the recorded sessions and runs. |
| D6 | The sweep also marks the conversations of every removed task worktree of the repository, so today's ghosts (HAR_72, HAR_80, and older removed worktrees) leave at the next setup, hand-off or finish; the conversations stay, resumable. The user's answer at the alignment check, question 2 (B). | What the user sees the day after the merge; one rule covers the backlog and every later removed worktree. | A one-off clean-up run on demand; leaving the old ghosts for the user to archive by hand. |
| D7 | The mark is written as the desktop app writes it, `"by": "sdk"`. (planner's call) | The only shape seen to hide an entry; an unknown value might not. | `"by": "sph"`. |
| D8 | A finish with `--keep-worktree` marks too. (planner's call) | The task is over; its phases' entries are ghosts all the same. A session the user opens there afterwards is a new conversation, unmarked, and a resume unarchives an old one by itself. | Leaving a kept worktree's conversations listed. |

## Notes for the implementer

- The trial's three conversations in this worktree's folder are already marked; nothing to clean.
- HAR_83 and HAR_84's ghosts belong to #72's throwaway clone of the repository (`SPHarness-trial`), outside this
  repository's worktree root: the sweep does not reach them, and the user archives them by hand.
- The finish runs inside the implement session: marking its own conversation while it runs is what trial 3 did, and
  `close_session` then removes the job.

## Progress

**The red tests**, run before the fix (`verify.py --quick` on the 13 new tests: 24 cases failed, 3 passed). The three
that passed are the cases where nothing must be marked: `test_the_conversation_of_no_other_session_is_archived` (two)
and `test_a_mark_that_cannot_be_written_is_silent`. The failures are the diagnosed one, no mark written:

```text
test_finish_task.py::test_done_archives_the_conversations_of_the_worktree[merge], [keep-worktree], [abandon]
E   AssertionError: assert ['aaaa1111-fu...d', 'beneath'] == []
E     Left contains 5 more items, first extra item: 'aaaa1111-full'
test_finish_task.py::test_a_conversation_that_cannot_be_archived_is_a_warning
E   ValueError: not enough values to unpack (expected 1, got 0)
test_finish_task.py::test_an_old_conversation_that_cannot_be_archived_does_not_keep_the_session
E   assert False: no line of the report names the conversation
launchers/test_sweep.py::test_the_conversations_of_the_removed_worktrees_are_archived
E   AssertionError: assert ['with-a-ghos...the-settings'] == []
E     Left contains 4 more items, first extra item: 'with-a-ghost'
launchers/test_sweep.py::test_the_conversations_that_cannot_be_archived_are_one_line
E   ValueError: not enough values to unpack (expected 1, got 0)
test_session_guard.py::test_each_hook_archives_the_sessions_conversation (3 hooks x 2 marks)
test_session_guard.py::test_a_session_recorded_after_its_start_is_archived_at_its_next_hook
test_session_guard.py::test_a_cleared_sessions_new_conversation_is_archived
E   AssertionError: assert False
E    +  where False = is_archived(PosixPath('…/projects/…-repo-worktrees-SMP-42/aaaa1111-….jsonl'))
launchers/test_claude_launcher.py, the marking itself (9 cases)
E   AttributeError: module 'launchers.claude' has no attribute 'archive_conversation'
```

**Files beyond the plan's list**: `SPHarness/docs/phase-protocols.md`, which gives the order of the finish's clean-up,
now with the mark; the docstring of `SPHarness/scripts/sweep_sessions.py`, whose output gains the sweep's line;
`SPHarness/tests/conftest.py`, the conversation fixtures that the four test files share.

**A resume once the worktree is gone** (review finding F-006), checked on 2026-12-23 with Claude Code 2.1.355, in a
throwaway repository: a `claude -p` conversation was started in a worktree and marked archived, then the worktree was
removed. `claude -p --resume <id>` answered with the conversation's memory from the main checkout and from a directory
outside the repository. The sentence of the finish's report holds. AC-6 repeats it on a real phase.

**AC-6, the trial**, 2026-12-23, Claude Code 2.1.355, on the code of commit `e3abff5`: a throwaway clone under this
worktree's `.trial/`, with a local origin and a stand-in planner on Haiku, the task HAR_9089. The user looked at the
Mac and the phone, through the orchestrator; a watcher logged each change of the mark. As expected at each step:

1. **Started by the launcher** (`next_step.py --launch`): listed once by its name on the Mac and the phone, no
   "Untitled" under HAR_9089. Recorded, its conversation was marked at its first shell command, about 2 s after the
   start; the guard kept it `connected`, and it was still running after the command.
2. **A message typed in it**: Claude Code unmarked the conversation (`"archived":false,"by":"cli"`, F-007 and F-008
   seen live); the phase's first command marked it again 0.9 s later. The user saw no "Untitled" at any time.
3. **Stopped, then resumed** by `next_step.py --launch`: unmarked by the resume's message, marked again 1.2 s later;
   listed once on both, its whole conversation shown.
4. **Finished** by `finish_task.py` (no PR: the abandon): gone from the Mac and the phone, no "Untitled" left.
   `claude -p --resume` of its conversation, from the clone's main checkout, the worktree removed, answered with its
   memory. That unmarked it, as documented; it was marked again with the clean-up of the trial.

Seen on the way: the Mac listed the trial's phase under "No folder", from its start, where a phase of this repository
is under "SPHarness". The probable cause is the clone, whose origin is a local directory with no GitHub address (the
app's rule was not read). A real phase is unaffected: this task's implementation session, marked by the same code, was
listed once, under "SPHarness", with no "Untitled" under HAR_89.

**A read-only pass on the user's Mac** of what the sweep selects: the conversations of the removed task worktrees of
this repository, HAR_80's five trial ones beneath it included, and none of this worktree's, which exists. It takes
0.04 s.
