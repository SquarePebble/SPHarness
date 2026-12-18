# HAR-16 — plan review

## Round 1

Reviewers: concrete planner, scope guardian, slice auditor, dev proxy.
split_hash: 56c011d10f48

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope guardian | improve | `project-scripts.md` "What every brick can count on" (where each brick runs, how many) is left out of the doc task. | resolved |
| R1-2 | slice auditor | improve | The background wait is never run before slice 2 relies on it; slice 2's brief does not say so. | resolved |
| R1-3 | slice auditor | clarify | Slice 2's brief asks for "no output tails" while changing the trial is out of scope: two readings. | resolved |
| R1-4 | slice auditor | discuss | Slice 1 holds two parts that could ship alone (the wait, the dry-run brick); the auditor recommends keeping one slice. | resolved |
| R1-5 | concrete planner | improve | Step 3's waiting mechanism is not named: the tool that reads a background run, `tools:`, the wording clear of the test's forbidden "and end your turn". | resolved |
| R1-6 | concrete planner | improve | When the base moved since the dry run, step 3 asks again with the error's values: the new HEAD is approved without `release_step`, and a refusal on it is not seen before the yes. | resolved |
| R1-7 | concrete planner | improve | AC-7 cites a parametrized test that does not exist; two tests of `test_check_project.py` that pin the brick lines break, unnamed. | resolved |
| R1-8 | concrete planner | improve | `project-scripts.md` lines on the bricks' directory and on "two exceptions" to showing the output become false. | resolved |
| R1-9 | concrete planner | clarify | What step 1 says for `the release step would refuse`: rerun or end the phase. | resolved |
| R1-10 | dev proxy | critical | The agent's tools cannot wait for and read a background run, and ending the turn to wait breaks the waiting rule. | resolved |
| R1-11 | dev proxy | improve | The dry-run brick runs inside the foreground dry run: the contract must say it is quick. | resolved |
| R1-12 | dev proxy | improve | The output join and the failure detail repeat `run_step`'s. | resolved |
| R1-13 | dev proxy | improve | More `project-scripts.md` passages become false: the directories, the clean tree, the example's "It has no". | resolved |
| R1-14 | dev proxy | clarify | "Any other code counts as 2" contradicts the common brick rule ("any other code counts as failed"). | resolved |
| R1-15 | dev proxy | discuss | The background run against a foreground run with Claude Code's command limit raised in the settings the harness writes. | resolved |

R1-15 answered by the user: a foreground run with Claude Code's command ceiling raised to one hour in the settings the harness writes (D4); R1-5 and R1-10 resolved by it.
story_hash: 7602348526adf565b3a9b4d2710edf1577ca4be9

## Check after round 1

Delta auditor alone, on the story's diff since round 1. R1-10: resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-16 | delta auditor | clarify | What the session reports when the hour stops a run, and whether "nothing published" holds. | resolved |
| R1-17 | delta auditor | clarify | Exit 126, 127 or a signal of a broken dry-run brick reads as "would refuse". | rejected — the common brick rule holds, and the detail carries bash's own message |
| R1-18 | delta auditor | discuss | A project not synced again keeps the 10-minute ceiling: check the setting before the real run? | resolved |
story_hash: 0cb67c93e327f106c7540c5b9be55d5eace477c8

## Alignment check

- D2, the dry run's line from a separate optional script: the user chose it, as the story.
- D4, a release step may run one hour: the user chose it, as the story.
- D3, a refusal by the dry-run script stops the dry run: the user chose it, as the story.
- The one-hour ceiling written into every project by the sync: the user chose it, as the story.
- Planner's calls D5–D11 listed; none reopened. No durable decision outside a doc update the story plans.
story_hash: 0cb67c93e327f106c7540c5b9be55d5eace477c8
story_hash: bd7d47f97fb23623950e0c93e31364670cba9801
