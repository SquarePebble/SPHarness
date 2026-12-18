# HAR-5 — plan review record

## Round 1

Roster: `sph-plan-concrete-planner`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | redesign | The planned principle-1 sentence in `ask_format()` repeats point 2 of the waiting macro in the same four agents: the rule would be written twice. | resolved — dropped; the macro is the rule's one home |
| R1-2 | scope-guardian | clarify | D7–D12 are neither the user's choices nor planner's calls, and D8, D11, D12 change behaviour or a contract. | resolved — marked "(to confirm at the alignment check)", with D10 and D13 |
| R1-3 | scope-guardian | clarify | D11 covers only "no `target:*` label"; two labels and a failed lookup still stop on text. | resolved — two labels: remove the one not chosen; failed lookup: error rule |
| R1-4 | concrete-planner | improve | The old "later round only on the user's request" stays in the delta auditor's description, `split.md` and parts of `adversarial-review.md` that no task names. | resolved — added to Tasks 2 and 7 and to AC-10 |
| R1-5 | concrete-planner | improve | The test plan does not say what `test_waiting_rule.py` checks for AC-6–AC-9, and names none of the existing tests that pin the old text; `test_question_rule.py` pins none of it. | resolved — one check per place listed; the seven planner tests and the two setup tests named; `test_question_rule.py` dropped |
| R1-6 | concrete-planner | improve | A failed launch at a hand-off (planners, setup's `launch_error`) leaves a command to type; release step 1's dry-run error and setup's exit 2 are not placed under D3 or D5. | resolved — D13 (error rule), and both errors placed under D3 |
| R1-7 | concrete-planner | clarify | The `run` of "set it up anyway" can be read as the slash command of `message` or as the refused script call; the docstring is not in the task. | resolved — a shell command built from the refused call's arguments; docstring in Task 5 |
| R1-8 | concrete-planner | clarify | "Offer to set the reopened blocker up" would ask again what the user just chose. | resolved — go to step 1 with `--issue <M>`; the label says "reopen #M and set it up" |
| R1-9 | concrete-planner | clarify | Unsaid whether a resumed session, which cannot tell whether the story changed, starts a round by itself. | resolved — D14 (planner's call): no round; the advisory asks at FINALIZE |
| R1-10 | concrete-planner | clarify | A change sent while a review runs can be read as starting a round or the check, once D9 removes DISCUSS edits from the check. | resolved — it counts as an edit in DISCUSS (D2): the next round |
| R1-11 | concrete-planner | clarify | D11: two labels and a failed lookup (same as R1-3). | resolved — merged with R1-3 |

## Check after round 1

Verified: R1-1 resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-12 | delta-auditor | clarify | Once the line tying the state line to step 1 was removed, the state line's "changed: yes" of a session that cannot tell could be read as triggering step 1, against D14 and AC-4. | resolved — Design says step 1 reads what the session knows, the state line is information only; the planner test pins it |

## Alignment check

| Question | Answer |
|---|---|
| The approach: one rule, every place fixed and tested | The story's (rule + the 14 fixes). D14 reopened: a resumed session should compare the story with a stored hash instead of asking at FINALIZE |
| [Durable] Where the rule lives (D6) | Rules + agents: a section "Asking the user" of `SPHarness/docs/rules.md`, applied by the shared macro |
| After a change that matters, once a round ran (D2) | A full round by itself |
| Setup's blocker stop (D8) | A card whose click runs the way chosen, closing and reopening included |
| Finish, release, setup: a click runs the option (D7, D8) | Yes, with no second confirmation (the user's note) |
| D14: the stored hash does not exist today (only `split_hash`, for the Split section) | Add it: the hash alone; any difference starts a round |
| "finalize" on a story no round read as it stands (D10) | A round starts by itself in both cases (changed, never reviewed); the one way out is the user's explicit "finalize without review", recorded in `Decisions` |
| Unknown target (D11) | A card, then the planner sets the label |
| Factory story needing product code, failed launch (D12, D13) | Both become questions |

## Check after round 1 (after the alignment check)

Verified: the alignment answers are integrated faithfully.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-13 | delta-auditor | clarify | "The delta auditor joins every round after round 1" contradicts D14's round without it, in AC-4 and the Changed entry. | resolved — the exception is written in both |
| R1-14 | delta-auditor | clarify | Unsaid what a resumed session does when the record has no `story_hash:` line (an older record). | resolved — it counts as different: a round |
| R1-15 | delta-auditor | clarify | The "finalize without review" `Decisions` row changes the story after the last hash line: a resume would start the skipped review. | resolved — a `## Review skipped` section with its `story_hash:` line, written after the row |
