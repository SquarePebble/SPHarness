# Questions

Every question that the phases of the epic sent, as the orchestrator keeps them
(`answers.md`, 7), in four parts: for the user, for the orchestrator, in discussion, settled.
A settled question says who answered and the answer; an answer given in the user's place
also says what it rests on: the user's decision that settles it, or why only one answer holds.

## For the user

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

## For the orchestrator

None.

## In discussion

None.

## Settled

The questions settled before this page existed are in the stories of #51 and #52: every one was
answered by the user, none in their place.
