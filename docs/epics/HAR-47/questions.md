# Questions

Every question that the phases of the epic sent, as the orchestrator keeps them
(`answers.md`, 7), in four parts: for the user, for the orchestrator, in discussion, settled.
A settled question says who answered and the answer; an answer given in the user's place
also says what it rests on: the user's decision that settles it, or why only one answer holds.

## For the user

None.

## For the orchestrator

None.

## In discussion

None.

## Settled

### #52 · D-1, the follow-up it meant to offer (raised by the orchestrator, 2026-12-21 11:40)

D-1 ("a plan's story can't be read from the phone at its last check") duplicates F-012, which the user
chose. The orchestrator advised not to offer it as a follow-up. **Settled by the user**: tell #52 to
record D-1 as fixed by F-012, no follow-up.

### #52 · implement-task · the story's link (an instruction of the orchestrator, 2026-12-21 10:40)

**Answered in the user's place, by the orchestrator** (found when the user asked, 2026-12-21): after the
404 of #74's story link, the orchestrator told #52 to fix the link "if small, inside #52's scope" and to
say what it chose. #52 chose a link to the branch's last commit (`<url>/blob/<commit>/<story path>`),
over a link to the base branch after the merge, and recorded it in its story's D3 as the orchestrator's
answer. Rests on: nothing the user had decided; the user may change it until #52's merge.

### #52 · implement-task · review round 1 of PR #78 (received 2026-12-21 11:00)

Fixed by default, open to change until the merge: F-001 (a turn stopped after an intermediate answer
counts as stopped), F-016 (AC-11 points to D17). The phase asks first: apply every recommendation, or
one by one?
- **F-002** — a late notice's reply replaces the phase's question. A. The turn's message is its last
  answer that opens on a phase line, else its last answer (recommended). B. Keep the last answer.
- **F-006** — a refused chained command: the allow rule may not cover it. A. Allow the whole command
  and each of its parts, for that turn only (recommended). B. Keep it until a real refusal shows it.
- **F-007** — a refused file action: rule form. A. Claude Code's own forms, `Edit(//abs/path)`,
  `Read(//abs/path)`; contract C-2 changes (recommended). B. Keep `<Tool>(<path>)`.
- **F-012** — principle 7: in process mode the story cannot be read on the phone before the last
  check. A. Push the story's commit before the last check, with its link in the question
  (recommended). B. Keep it, knowingly breaking the principle; D-1 as a follow-up.

  **Settled 2026-12-21 by the user**: apply every recommendation — F-002 A, F-006 A, F-007 A,
  F-012 A. F-001 and F-016 not reopened.

### #52 · implement-task · trial step 3: open #74's story from its link on the phone (received 2026-12-21 10:25)

The lead's last message in "TRIAL 73 lead (process mode)" gives the story's link,
https://github.com/SquarePebble/SPHarness/blob/HAR_74/docs/stories/HAR-74.story.md. A. It opened and
reads well. B. It did not, or reads badly (say what was seen).

### #52 · implement-task · trial step 5: finish #74, merge PR #76 into trial-har52 (received 2026-12-21 10:35)

Step 4 (a take-over mid-turn) came too late: #74's review ended in two minutes; it moves to #75's plan.
On a card in "TRIAL 73 lead (process mode)": finish #74? It merges PR #76 into the throwaway branch
trial-har52 only, never main, and lets #75 start. A. "Finish it" (recommended). B. "Not now".

  **Settled 2026-12-21 by the user**, with the rest of the trial: step 3, the link opened but gave a
  404 (the finish had deleted the branch; #52 now links the commit); step 5, "Finish it". Later steps,
  answered the same way: the take-over mid-turn on #75's plan and its give-back, "Try once more" on
  #75's implementation that quit (a defect of #52, fixed), "Finish it" on #75, #73 closed as not
  planned, and the refused-action path left to the tests (A).

### #52 · implement-task · trial step 2: answer #74's last check on the phone (received 2026-12-21 10:00)

In "TRIAL 73 lead (process mode)", a card: "What should the new page docs/project/trial.md say?"
(1. the issue's words; 2. the same, pointing to epic #73 — the plan's choice; 3. a short paragraph;
4. follow the plan). Any answer serves the trial. A. Answer "follow the plan" (recommended).
B. Another option. Noted for the trial: at the last check the story was not pushed yet, so the lead
gave a path on the Mac, not a link that opens on a phone.

  **Settled 2026-12-21 by the user**: A, "Follow the plan" on the phone.

### #52 · implement-task · trial step: allow a read command on the phone (received 2026-12-21 09:50)

Trial clone `SPHarness-trial` (branch trial-har52), throwaway epic #73 with tasks #74 and #75, led by
"TRIAL 73 lead (process mode)". #74's plan ended on its last check; the lead is held by a permission
prompt for `gh repo view --json url -q .url; git ls-remote origin HAR_74` (read only, to build the
story's link). A. Allow it once, on the phone, in that session; don't answer the card that follows
yet (recommended). B. Deny it.

  **Settled 2026-12-21 by the user**: A, allowed once on the phone.

### #52 · implement-task · the real trial before the pull request? (received 2026-12-21 01:05)

Code done and committed (not pushed), main merged in, agents re-rendered, gate green, a smoke run
with the real CLI worked. The story asks for one real trial before the PR (D5, AC-11): a throwaway
epic of two tiny tasks led in process mode to its last merge, the user on the phone opening a
story from its link, answering a question, allowing one refused action, taking a phase over
mid-turn and giving it back; then the leading session stopped while a phase runs, and a new one
picking the epic up. It creates real issues (one epic, two tasks), branches and labels in this
repository, all removed at the end.
A. Run it now, in a throwaway clone on a throwaway branch with `epic_phases: "processes"`
(recommended: the take-over of a `claude -p` conversation and a cut turn are untested).
B. Open the PR first, trial during the review (against AC-11). C. Not now.

  **Settled 2026-12-21 by the user**: A, run it now.

### #51 · after its merge · a release? (from the orchestrator, 2026-12-21 01:00)

#51 changed the harness (a task too large becomes an epic, the split removed). The projects get it
only from a release (`/sph-release` on the main checkout, then `/sph-update-harness` in each project).
A. Cut a release now: the projects can get #51 at once. B. Wait for the end of the epic (#52, #72):
one release for the whole epic (recommended: #52 and #72 change the same pages again, and the projects
would move twice).

  **Settled 2026-12-21 by the user**: B, one release at the end of the epic.

### #51 · implement-task · finish the task? (received 2026-12-21 00:40)

PR #71: gate passed (3226 tests), three review rounds, the last one clean; nothing left for a
follow-up. Settled by the phase, open to change until the merge: F-002 (phase-protocols.md now says
that a plan made part of an epic leaves the implementation to the epic's session), F-009 (the epic's
session never answers a plan that the user leads).

- **Finish the task?** A. Finish it: wait for CI, merge PR #71 once green, remove the worktree and
  the branch (recommended: the review is clean and the gate green). B. Not now.
- After the merge, the harness changed: a release may be due (`/sph-release`).

  **Settled 2026-12-21 by the user**: A, finish it. Before asking, the orchestrator checked PR #71:
  CI green (3 checks), mergeable with no conflict, the base ahead only by the epic's documents,
  review clean, the trial epic #69 closed and its session removed. F-002 and F-009 not reopened.

### #51 · implement-task · review round 1 of PR #71 (received 2026-12-20 23:14)

The phase asks first whether to apply every recommended option (2A, 3A, 4B) or decide one by one.

- **F-005 — the note "the user leads this plan" still waits for its merge when the plan ends.**
  A plan started by hand that makes its task part of an epic opens the epic's session only once
  that note is on `main`; where `main` refuses a direct push, the note waits in a pull request.
  If it is still not merged at the plan's end, nothing says what happens.
  A. Ask once more for the merge, then open the epic's session anyway (recommended: the plan is
  over, so there is nothing left to take over). B. Ask once more, then end as any plan, starting
  its own implementation. C. Start nothing, and tell the user. D. Leave it unwritten.
- **F-006 — a follow-up of a follow-up of an epic's task proves too large.** The rule looks one
  level up only. A. Walk up the chain of parents until an epic or the top is found (recommended:
  what the user said in round 1 of the plan). B. Keep one level: the deeper one becomes its own
  epic. C. Leave it as written.
- **F-007 — the epic found may be closed.** A. Reopen it and add the tasks. B. Make a new epic at
  the top level that says which closed epic it came from (recommended: closing was the user's
  decision). C. Ask the user each time. D. Leave it unwritten.

Settled by the phase without asking, open to change until the merge: F-002 (phase-protocols.md
still says "file the split"), F-009 (the epic's session could answer a question of a plan that the
user leads).

  **Settled 2026-12-21 by the user**, after asking for an explanation of each: apply every
  recommendation — F-005 A, F-006 A, F-007 B. F-002 and F-009 not reopened.

The questions settled before this page existed are in the stories of #51 and #52: every one was
answered by the user, none in their place.
