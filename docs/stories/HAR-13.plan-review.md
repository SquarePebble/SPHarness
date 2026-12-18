# HAR-13 — plan review

## Round 1

Roster: concrete planner, dev proxy, scope guardian, slice auditor (the `Split` section is new).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope guardian | improve | No task and no criterion add the D6 entries to #23. | resolved — D12, task 8, AC-11 |
| R1-2 | scope guardian | clarify | Hypothetical: AC-9 drops the path where the maintainer is asked to lower the tripwire. | rejected — hypothetical (coverage 98.68 %, a handful of lines) |
| R1-3 | scope guardian | discuss | D3 touches `test_review_ledger.py`, which the issue excludes. | resolved — planner's call: the move kept (one mechanism, imports and `_states` only); rejected alternative: leave the ledger's private copy to #14 |
| R1-4 | slice auditor | improve | The briefs of slices 3 and 4 list only part of the "still proven by" tests in their modules. | resolved — each brief lists them by node id |
| R1-5 | slice auditor | improve | `cleanup_worktree.py` would lose its run as a process in `test_cleanup_worktree.py`, and slice 4 could drop the last one in `test_project_prefix.py`. | resolved — D5: the run from inside stays a process; slice 4's brief keeps one process run |
| R1-6 | slice auditor | improve | #14 is not told which of its tests HAR-13 relies on. | resolved — D12: a comment on #14; Follow-ups, Risks |
| R1-7 | slice auditor | clarify | Slice 3's brief says "a later slice's" for the slice before it. | resolved |
| R1-8 | slice auditor | discuss | Slice 1 holds two perimeters: the shared sample (a suite-wide risk) and the finish's cuts; split it again? | resolved — the user's choice at intake (D1), which named this slice 1; the risk is held by AC-4 and AC-5 |
| R1-9 | concrete planner | critical | `git worktree repair` without a path, from the copy, rewrites the template's worktree. | resolved — D4, Notes: never without a path |
| R1-10 | concrete planner | critical | A new helper module imported by `_sample.py` breaks the small harness of `test_project_check_guard.py`, which copies `_sample.py` alone. | resolved — D3: the helpers go into `_sample.py` |
| R1-11 | concrete planner | improve | AC-4 proves only the plain sample's copy; the worktree and submodule copies are proven nowhere, and their copy code could stay private to the finish. | resolved — D4: one copy function in `_sample.py`; AC-4 on a state with a worktree and a submodule |
| R1-12 | concrete planner | improve | No task adds the D6 entries to #23. | resolved — as R1-1 |
| R1-13 | concrete planner | clarify | The new helper has no path; what `conftest.py` gains is unsaid. | resolved — `_sample.py`; `conftest.py` out of the list |
| R1-14 | concrete planner | clarify | `Sample.env` "re-pointed" could carry another test's per-test variables. | resolved — D4: the current test's `os.environ` |
| R1-15 | concrete planner | clarify | The paths in a state name the `.building` directory, not the final one. | resolved — D4: the build's directory, recorded with the state |
| R1-16 | concrete planner | clarify | Which configuration holds the `insteadOf`. | resolved — D4: the copy's `GIT_CONFIG_GLOBAL` file |
| R1-17 | concrete planner | clarify | D5's in-process answers name neither the stub points nor the tests that keep the processes. | resolved — D5: no process is replaced |
| R1-18 | concrete planner | clarify | The row of `test_bad_settings_stop_the_finish_before_anything` cites a test without the invalid prefix. | resolved — the row cites `settings.json-not json`, `test_project_settings.py`, `finish_task.py-local-key` |
| R1-19 | concrete planner | clarify | Whether `test_review_ledger.py` keeps its own `_states` directory. | resolved — it takes the shared directory; AC-6 |
| R1-20 | dev proxy | improve | The copy's paths name the `.building` directory; the `repair` hint does not work. | resolved — as R1-15 and R1-9 |
| R1-21 | dev proxy | improve | No task adds the D6 entries to #23. | resolved — as R1-1 |
| R1-22 | dev proxy | clarify | D5 does not say which tests keep the real render and step, nor what an in-process answer writes. | resolved — as R1-17 |
| R1-23 | dev proxy | clarify | Where the `insteadOf` goes. | resolved — as R1-16 |
| R1-24 | dev proxy | clarify | `Sample.env` of the copy. | resolved — as R1-14 |
| R1-25 | dev proxy | clarify | `_states` of the ledger module. | resolved — as R1-19 |

split_hash: 23925f795aba
story_hash: 85cef482a2f9b5eb8c1586ec829ef859bf169adc

## Check after round 1

The delta auditor alone, on the diff since round 1, for R1-9 and R1-10: both resolved; no new contradiction (no row of the tables still says "in-process" for a case D5 keeps as a process).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-26 | delta auditor | improve | Make explicit that `_sample.py` imports nothing outside the small harness's files. | resolved (note) |

story_hash: dfbe1b021e0cece52b133379916337d134f750fa

## Alignment check

| Question | Answer |
|---|---|
| The approach: cut only, share and cut, or share only | Share and cut — as the story (D3) |
| The protected-branch refusal no real run reaches: remove its test and list it on #23, or keep it | Keep the test — as the story (D7) |
| The finish's small child processes: keep them, or answer them in-process outside the tests of their subject | Keep every process — as the story (D5) |
| The command lines no agent runs (`pr_ready.py`, `cleanup_worktree.py`): list them on #23, or keep one test each | Keep one test each — as the story (D8) |

No planner's call reopened; no durable decision; no change of the user's surface. Every answer matches the story.

story_hash: dfbe1b021e0cece52b133379916337d134f750fa
story_hash: af6541c716f0bd49f04e33041b5095674be1b870
