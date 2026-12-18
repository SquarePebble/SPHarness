# HAR-34 — plan review

## Round 1

Roster: concrete planner, dev proxy, scope guardian (no `Split` section).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | dev proxy | critical | D3 answers `claude agents` in `_main` and `_run_setup` only; four kept tests call `setup_task.main()` directly and still start the fake `claude`; AC-4's check (the fake off `PATH`) cannot fail and could reach the real `claude`. | resolved — D3: one autouse fixture of the module, installed before any patch, that fails a test whose fake `claude` logged a call; AC-4 |
| R1-2 | concrete planner | critical | The same as R1-1; the in-process answer must not replace an earlier patch of `subprocess.run`. | resolved — as R1-1 |
| R1-3 | dev proxy | clarify | Where the in-process answer is installed: in `_main` it would override the ST-9 tests' own listings. | resolved — as R1-1 (installed first; a test's own patch replaces it) |
| R1-4 | dev proxy | clarify | D2 does not say how a submodule test gets its `Repo` once `harness` is a shared state. | resolved — Design: one fixture copies the state and gives the `Repo` and the `HarnessOrigin`; the tests no longer take `repo` |
| R1-5 | dev proxy | clarify | AC-5's "the full run" would be run locally, against the gate's rule. | resolved — "the full run, in CI" |
| R1-6 | scope guardian | improve | The issue's path below the tripwire (ask the maintainer) is missing. | resolved — AC-7, task 5 |
| R1-7 | scope guardian | discuss | The comment on #14 is not asked by the issue: keep it, or drop it. | resolved — planner's call: kept (D11), as HAR-13's D12; posted only on the user's yes; rejected alternative: rely on #14's planner reading the chain's stories |
| R1-8 | scope guardian | discuss | D5 adds to #23 a warning that real use reaches but no caller shows: add it to #23, cut the tests without an entry, or keep one test. | resolved — the user: as planned (cut, and the #23 entry); D5 |
| R1-9 | concrete planner | improve | `test_sample.py`'s copy test, the proof of D2's copies, is missing from the #14 list. | resolved — Follow-ups |
| R1-10 | concrete planner | clarify | AC-4's "fake absent from `PATH`" gives no means, and could send a call to the real `claude`. | resolved — as R1-1 |
| R1-11 | concrete planner | clarify | The fourth-argument row says `[args4]` gains an assert it already has. | resolved — the row names what `[args4]` proves; the usage tail is W |

story_hash: d56c6756ac3836116504930cb149972ece1445e5

## Check after round 1

The delta auditor alone, on the diff since round 1, for R1-1 and R1-2: both resolved; no new contradiction.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-12 | delta auditor | clarify | AC-4 does not say whether the log assert covers the tests that patch `subprocess.run` themselves. | resolved — AC-4: the log is read when every test ends, those included |

story_hash: d73e763e6b5e8016d9fd6535f8bf352a04963467

## Alignment check

| Question | Answer |
|---|---|
| The approach: share only, cut only, or cut and share | Cut and share — as the story (D2, the tables) |
| The `ImportError` guard of the render: list it on #23 and rework the five remedy tests, or keep it as a guard | Keep it as a guard — as the story (D6) |
| The closing comments: #23 and #14, or #23 only | #23 and #14 — as the story (D11) |

No planner's call reopened; no durable decision; no change of the user's surface. Every answer matches the story.

story_hash: d73e763e6b5e8016d9fd6535f8bf352a04963467
