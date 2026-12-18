# HAR-35 — plan review

## Round 1

Roster: concrete planner, dev proxy, scope guardian (no `Split` section).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete planner, dev proxy, scope guardian | improve | The totals are two short: two removed tests come back as cases of kept tests, so 61 and 125 cases stay, not 59 and 123. | resolved — "Tests removed", CL-8; the counts of the other groups separate what goes from what folds |
| R1-2 | concrete planner, dev proxy, scope guardian | improve | A kept test still asserts the `floor` parameter that D4 gives to #23. | resolved — the signature asserts go (row added); the versions below and at the floor stay |
| R1-3 | concrete planner, dev proxy, scope guardian | improve | The cuts make a docstring of `test_next_step_unit.py` false, a file AC-5 forbids changing. | resolved — D1, AC-5, task 4 |
| R1-4 | concrete planner, dev proxy | improve | No task names `launchers/conftest.py`, whose docstrings the cuts make false. | resolved — D1, task 2 |
| R1-5 | scope guardian | improve | The kept mode test uses `0600`, also the mode of a new file: a writer that forces `0600` would pass. | resolved — its mode becomes `0640` under a umask of `022` |
| R1-6 | concrete planner | clarify | D6 does not name the tests of HAR-13 that must stay. | resolved — D6 |
| R1-7 | dev proxy | clarify | The fold on a failed render does not say how one test checks the real payload and the lane. | resolved — the row: the real `build_payload`, wrapped to record the lane |

story_hash: b21a0905c4f7318afbcc6ad7676816bfc4df7e6d

## Alignment check

- The approach (fewer tests; speed only; both): "Fewer tests", as the story.
- How a hand-off broken for one phase is caught: two real runs, chosen to cover both kinds
  of start, a task's worktree and the main checkout (the user's own answer). The story had
  both runs in a worktree: D3, AC-3 and the row of the valid phase change. `release` is the
  main checkout's run; the user also named `update-harness`, whose session starts in a
  worktree.
- The wrong docstring of the test helper (D-1 of HAR-34): "Correct it now". The story handed
  it to #36: D8, D1, D11, AC-5, AC-8, AC-9 and the tasks change.

No durable decision, no follow-up issue to file. No `Contracts` entry changed: no check.

story_hash: 24ab3dafb8079752365325e230cb26eca78dd335
