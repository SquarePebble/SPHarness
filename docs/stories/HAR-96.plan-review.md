# HAR-96 — plan review record

## Round 1

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | dev-proxy | critical | A phase cannot record the correction of a review finding that the user had skipped or sent to a follow-up: `review_ledger.py set` refuses it (checked in `cmd_set` and `test_set_from_non_open_fails`) | resolved (the user's answer through the orchestrator, "A: in this task": D10, C-7, AC-8, AC-9) |
| R1-2 | scope-guardian | redesign | The line `Settled again:` has no requirement: the orchestrator's correction of its own answer is its own word already | resolved (C-4, D5: one line) |
| R1-3 | scope-guardian | redesign | The review of what rests on the corrected answer is unasked, and contradicts "Out of scope" for an instruction | resolved (kept, as D9, a planner's call; its wording corrected) |
| R1-4 | scope-guardian | discuss | `withdraw` of a corrected answer that no phase will receive: as planned, or left out | resolved (its evidence, with R1-5 and R1-6, shows that the planned one loses the user's decision: D8, C-6) |
| R1-5 | concrete-planner | improve | Once withdrawn, a corrected answer is no longer a basis, nor corrected again | resolved (D8, C-6, AC-7) |
| R1-6 | dev-proxy | improve | Same as R1-5 | resolved (as R1-5) |
| R1-7 | concrete-planner | improve | A correction between a plan's end and the implementation's start arrives after the work is built on the wrong answer, for phases run as processes | resolved (Design, `lead-epic.md`: sent to the phase that ended, resumed) |
| R1-8 | dev-proxy | improve | Same as R1-7, and a process that works takes no message | resolved (as R1-7; at the end of its turn) |
| R1-9 | concrete-planner | improve | The phase is not told to correct the review ledger and the review record | resolved (Design, `led-phase.md`) |
| R1-10 | dev-proxy | improve | The line alone is not enough for a later phase, which never saw the question | resolved (C-4; a phase that cannot tell asks) |
| R1-11 | concrete-planner | clarify | "The old answer" is ambiguous when the last one was never sent | resolved (C-4) |
| R1-12 | dev-proxy | clarify | Same as R1-11 | resolved (as R1-11) |
| R1-13 | scope-guardian | clarify | `summary` "unchanged", but its entries hold `history` | resolved (D4) |
| R1-14 | scope-guardian | clarify | What stands behind the phase's procedure on a correction is not said | resolved (D5; asked at the alignment check) |
| R1-15 | concrete-planner | clarify | `correct` seems to apply to instructions | resolved (Design, `lead-epic.md`) |
| R1-16 | dev-proxy | clarify | Same as R1-15 | resolved (as R1-15) |
| R1-17 | dev-proxy | clarify | The orchestrator's own questions about the epic are not covered | resolved (D4; Design, `lead-epic.md`) |
| R1-18 | dev-proxy | clarify | The mark `(orchestrator's answer)` stays on a row that the user corrected | resolved (Design, `led-phase.md`) |

story_hash: fc30277f42bb8977b3d377bfca4db8a8a1d12318

## Check after round 1

`sph-plan-delta-auditor`, alone. R1-1, R1-2 and R1-3: resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-19 | delta-auditor | improve | A session that takes the epic over could send an answer that the orchestrator corrected itself as the user's decision | resolved (C-4 limited to an answer of the user's; Design, `lead-epic.md` and `led-phase.md`) |

story_hash: ea1122bb2a7850a3f3e39b48b6cec4e3ca41b790

## Alignment check

Four questions, answered by the user through the orchestrator. The story is unchanged. No durable decision: the pages that
state these rules are changed by the task.

1. The approach: the wrong answer is replaced and kept in the history, the entry not sent again until the phase heard the
   correction. **B, plan's choice.** The planner's calls listed with it (D1, D3, D4, D7, D9) were not reopened.
2. A correction that arrives late, the work already done: the phase redoes it at once and says what changed.
   **A, plan's choice.**
3. A correction after the merge: recorded as the user's decision, the user told what it would need, no work started by
   itself. **C, plan's choice.**
4. What can be amended: the note of a done to-do only. **B, plan's choice.**

story_hash: ea1122bb2a7850a3f3e39b48b6cec4e3ca41b790
