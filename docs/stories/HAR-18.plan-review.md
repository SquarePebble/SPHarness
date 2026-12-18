# HAR-18 — plan review

## Round 1

Reviewers: concrete planner, scope guardian.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete planner | critical | A stopped release step: a bash trap runs only after its foreground child ends, and nothing passes the signal to the trial, so the version comes back late or an orphaned trial keeps both locks. | resolved |
| R1-2 | concrete planner | critical | The release step's tests through `conftest.run` keep the real `HOME`: under the pre-commit run, their trial would wait for the gate's own lock. | resolved |
| R1-3 | concrete planner | improve | `test_a_live_run_is_left_alone` runs two trials at once, which the lock now forbids; it is not named. | resolved |
| R1-4 | concrete planner | clarify | AC-1's "the only file changed" fails on the trial's log and caches: read it through `git status`. | resolved |
| R1-5 | concrete planner | clarify | The stream of the repeated lock warning is not said. | resolved |

Scope guardian: no findings.

During the round, the user moved the trial's list into `.sph/settings.local.json`, key `trial_projects` (D10, with D11 and D12).
story_hash: 197d85cf1c5fe301d8a370ddbb6188a4acebdbf6

## Round 2

Reviewers: concrete planner, scope guardian, delta auditor. Delta auditor: R1-1 to R1-5 resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | delta auditor | improve | The Problem still says the list is `.trial/projects`, against D10. | rejected — the Problem states today's state; the Goal and D10 state the change |
| R2-2 | delta auditor | clarify | D13 and the contract say "just before the last `trial:` line" (two streams), AC-7 says "the last stderr line". | resolved |
| R2-3 | delta auditor | clarify | Which tracked file a test writes for D11, and that a missing one is no error. | rejected — moot: D11 dropped (R2-4) |
| R2-4 | scope guardian | redesign | D11 (refuse the key in the tracked file) has no ground: the D10 message already names the right file, and the check fires after the paths are committed. | resolved — D11 dropped |
| R2-5 | scope guardian | redesign | D12 (the old-file hint) serves one machine's migration, which task 4 already does by hand. | resolved — D12 dropped |
| R2-6 | scope guardian | improve | The `.gitignore` comment on `.trial/` still says it holds the machine's projects. | resolved (note) |
| R2-7 | concrete planner | improve | When the hour kills `release.py`, writing the report to a closed stdout can stop the step before it puts the version back. | resolved (note) |
| R2-8 | concrete planner | improve | The hand run gives no time limit: the default one would stop it. | resolved (note) |
| R2-9 | concrete planner | improve | Same as R2-6. | resolved (note) |
| R2-10 | concrete planner | clarify | `test_a_passing_trial_leaves_nothing` writes comment lines into the list and breaks; task 1 does not name it. | rejected — implementation detail |
story_hash: da0f7be472e184e46fa4ec09b2e3043e855a3a32

## Check after round 2

Delta auditor: R2-4, R2-5 and R2-2 resolved; no leftover reference.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-11 | delta auditor | improve | "The tracked `.sph/settings.json` is not read" has no decision row nor test: a key there is ignored silently. | rejected — hypothetical: nothing puts the key in the tracked file; the sentence only describes |
story_hash: da0f7be472e184e46fa4ec09b2e3043e855a3a32

## Alignment check

| Question | Answer |
|---|---|
| The approach: the release step runs the whole trial (planner's calls D5–D9, D13 listed) | The release step runs it — matches the story; no call reopened |
| The step stopped by the release's hour | Stop the trial, then put the version back — matches D8 |
| The release and the machine's lock | The release waits its turn, refused after 45 minutes — matches D1 |
| The old `.trial/projects` after the move | Refuse, naming the file and the key — matches D10 |

No durable decision: the story's doc tasks record D1, D4 and D10. No follow-up.
story_hash: da0f7be472e184e46fa4ec09b2e3043e855a3a32
story_hash: d8219803c1278b56adbfda6510ce46a525debb2e
