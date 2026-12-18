# HAR-3 — plan review

## Round 1

Reviewers: concrete planner, scope guardian.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope guardian | clarify | The case-2 rule assumes the plan foresaw the case; a case 2 found by the trial at implementation has no rule, and case 1 is never declared. | resolved — D11 (no row means nothing new) and D15 (the user's answer to R1-17: the implementer asks before declaring a case 2); AC-11 |
| R1-2 | scope guardian | clarify | Step 1's fetch from `origin` has no decision behind it and clashes with "leaves nothing"; the ref used is unclear. | resolved — D13: `origin/<base>` after a fetch, the fetch named as the one change in the project's repository |
| R1-3 | scope guardian | discuss | `test-impacted` runs the whole of `scripts/tests/` on every commit, docs-only ones included. | resolved — the user's choice: `test-impacted` runs the tests only when the change set touches `scripts/` or `SPHarness/` (D10, Contracts, AC-10) |
| R1-4 | scope guardian | discuss | `last.log` is an output the issue does not ask for. | resolved — the user keeps it (D8) |
| R1-5 | concrete planner | critical | `git worktree prune` removes the registration of every missing worktree of the project, not only the trial's. | resolved — cleanup removes only the copy's own admin directory; AC-1 checks a stale registration survives |
| R1-6 | concrete planner | redesign | D6 skips the harness's `project_check` tests, which every project's CI runs: the trial can pass while the project's CI fails. | resolved — new step `harness checks`; D6 rewritten |
| R1-7 | concrete planner | redesign | Concurrent runs from two task worktrees remove each other's copies and overwrite the log. | resolved — D8: one directory per running tree, a lock, leftovers swept only when their lock is free; AC-6 |
| R1-8 | concrete planner | improve | No way given to write a case-2 patch without changing the project. | resolved — D14: a recipe in `docs/project/rules.md` |
| R1-9 | concrete planner | improve | Where the project list lives and its format are on no page the user reads. | resolved — AC-11 and `--help` |
| R1-10 | concrete planner | clarify | Exit code and output for a stale listed project beside good ones are undefined. | resolved — `FAIL worktree`, counted, exit 1; AC-7 |
| R1-11 | concrete planner | clarify | Which ref the copy starts from. | resolved — D13 |
| R1-12 | concrete planner | clarify | `bricks.run` cannot also give a process group of its own. | resolved — Design: `bricks.find` and `bricks.environment`, the tool starts `bash` in a new session |
| R1-13 | concrete planner | clarify | `worktree.sh`'s second argument is not named. | resolved — D7 |
| R1-14 | concrete planner | clarify | `ok (none)` and the absent `patch` line fall outside the output contract. | resolved — exact lines in Contracts |
| R1-15 | concrete planner | clarify | Leftovers removed per project in Design, per run in Contracts. | resolved — swept per run, by lock |
| R1-16 | concrete planner | clarify | Nothing verifies that `check` lints `scripts/`. | resolved — AC-10 names the check |
| R1-17 | concrete planner | discuss | Principle: The user decides what matters, and only that — the implementing agent alone would classify a failure as case 2, which asks every project to adapt. | resolved — the user's choice: the implementer asks before declaring a case 2 (D15, AC-11) |

The three answers were asked again one by one at the user's request: R1-17 option A with two precisions (a declared and accepted case 2 is not asked again; a plain defect is fixed without asking), R1-3 and R1-4 as recommended.

Counts: 17 findings — 17 resolved (13 corrected by the planner, 4 by the user's answers), 0 rejected, 0 deferred.

## Check after round 1

Delta auditor alone. R1-5, R1-6, R1-7: addressed. D10, the `test-impacted` contract and AC-10 agree; D15 matches D11 and AC-11.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-18 | delta auditor | clarify | The leftover sweep, as written, removes whole tree directories with a free lock, so it would delete another tree's `last.log` and lock file after a normal run. | resolved — Contracts "Leftovers": only the throwaway copies are removed; the tree directory, its lock file and `last.log` stay; copies are created only once the lock is held |

## Alignment check

| Question | Answer |
|---|---|
| Scope of the trial: upgrade only, upgrade + project checks and tests (the plan), or also all the harness's tests | the plan's: upgrade + checks + project tests |
| What the trial writes in a project's git: fetch + temporary worktree (the plan), or a separate clone | the plan's, provided the worktree is detached and lives under this repository's `.trial/`, never in the project's worktrees directory → D13 rewritten as the user's choice |
| When the agents run it: only on request, before the PR and go on without a list (the plan), or blocking | the plan's, provided a skipped trial is visible in the PR body, the story and the finish's report. Challenged: the PR body is barred by the method's rule "Pull requests", and the finish is harness code (out of scope). The user chose: a `Trial: not run — <why>` line in the story's `Risks`, repeated in the implementer's message before "Finish the task?" → D16, AC-11 |
| An option to skip the project's checks and tests | no: always every step (the plan) |

Planner's calls listed in the first question (D4–D9, D11–D14): none reopened, D13 completed by the user. No durable decision: every rule this task adds is recorded by its update of `docs/project/rules.md` (AC-11).
