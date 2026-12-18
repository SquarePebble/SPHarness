# HAR-30 — plan review

## Round 1

Reviewers: concrete planner, dev proxy, scope guardian.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope guardian | discuss | D8 refuses every older published version, a narrowing of the issue under a planner's call. | resolved — user's choice: an older published version is a rollback, asked on a card, same steps (D8, AC-5) |
| R1-2 | scope guardian | discuss | D13 changes the contract of `create_pr.py` under a planner's call. | resolved — user's choice: the recommended option (D13) |
| R1-3 | scope guardian | discuss | The issue's "failing check" case on the sample project has no criterion; AC-10 only reads the prompt. | resolved — the issue asks it (case 1): AC-14 |
| R1-4 | scope guardian | improve | The notes stop works only once the factory rule writes notes in the page: file the follow-up. | resolved — the entry is in `Follow-ups`, offered at the alignment check |
| R1-5 | concrete planner | critical | A rendered agent naming `sync_project.py` and `check_project.py` fails the test that every script an agent runs has a right, whose fix would break D7. | resolved — after R1-22 the agent names neither command (`sync` runs them, D7): the test needs no exemption |
| R1-6 | concrete planner | improve | The tests that pin the phases, orchestrators, models and tools are not named; AC-9 names the wrong files. | resolved — Task 1 and AC-9 |
| R1-7 | concrete planner | improve | This repository's own synced copies (`.claude/commands/`, `.claude/settings.json`) are in no task: CI fails. | resolved — Task 1 |
| R1-8 | concrete planner | improve | `harness.md` ("Ways to start a phase", traps) and `rules.md` "Pull requests" go stale. | resolved — `harness.md` in AC-13; `rules.md` follows R1-2 |
| R1-9 | concrete planner | improve | `_sample.py` publishes no tagged version. | resolved — Task 2 |
| R1-10 | concrete planner | improve | Task 1's `start` needs the phase of Task 2. | resolved — the phase and command first |
| R1-11 | concrete planner | clarify | One name, two roles: what `start` and the agent do in the other place. | resolved — `wrong-place`; the agent stops outside a task worktree; AC-15 |
| R1-12 | concrete planner | clarify | Where `summary` takes the notes from. | resolved — recomputed from base and `HEAD`; `notes` field; AC-8 |
| R1-13 | concrete planner | clarify | The session word is not given. | resolved — `sph-update` |
| R1-14 | concrete planner | clarify | AC-10 names a directory, not a test. | resolved |
| R1-15 | dev proxy | improve | Same as R1-5. | resolved — as R1-5 |
| R1-16 | dev proxy | improve | `from` read from the index: a rerun after a stop loses the notes. | resolved — D9: `from` is the base's commit; AC-7 |
| R1-17 | dev proxy | improve | The pre-commit run has no time limit; the finish offer's macro. | resolved — Design step 2 and 4; Task 1 |
| R1-18 | dev proxy | improve | `harness.md`; the "By hand" form of `method.md`. | resolved — AC-13 |
| R1-19 | dev proxy | improve | A setup that fails after filing the issue leads to a second issue. | resolved — `error`'s message; AC-15 |
| R1-20 | dev proxy | improve | Task order; `_sample.py`. | resolved — as R1-9, R1-10 |
| R1-21 | dev proxy | clarify | A recorded commit off `release` reads as `older`; a missing commit. | resolved — D9 |
| R1-22 | dev proxy | discuss | Principle: Everything can be followed and decided from a phone — the two permission prompts of D7 may need the computer. | resolved — user's choice: `update_harness.py sync` runs them on the untouched published files (D7, AC-16); no breach |

Answers to the round's questions (one batch): the recommended options for R1-2 and
R1-22; for R1-1, the user's own answer — going back to an older published version is the
emergency move when a new version breaks a project, and it must work from the phone, so
it is accepted after a card that names it a rollback. The planner added D16 (the verbs
run from the main checkout's harness) so that a rollback below this command's first
version still works.

story_hash: 35b724dbe26aa38cae9370d24232a894edf96aeb

## Check after round 1

Delta auditor alone, on the diff since round 1. Every round-1 finding: resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-23 | delta auditor | improve | After a rollback below this command's first version, `sync` removes the right of `update_harness.py`; `summary`, run after it, waits on a permission prompt. | resolved — the summary comes out of `sync` (D10, D12, AC-8, AC-17); a second `sync` after a fix in that case is a Risk |
| R1-24 | delta auditor | clarify | Whether ignored files count as a local change for `sync`; a rerun after the first run's caches. | resolved — D7: what `git status` reports, the harness's own `.gitignore` ignoring Python's caches; AC-16 rerun case |
| R1-25 | delta auditor | clarify | How the agent finds the main checkout's script; on which tree the verbs act. | resolved — D10: a render variable; each verb acts on the tree it is run in |
| R1-26 | delta auditor | clarify | A right with no script between Task 1 and Task 2 turns the gate red. | resolved — `test_claude_settings.py` checks the script exists: the phase, command, rights and script land in one commit |

story_hash: dbee25bdecdd1edd84315983023bc2b9076f8659

## Alignment check

| Question | Answer |
|---|---|
| The approach (command on the main checkout, a task, a worktree session; no plan, no review). | The story's choice. D14 reopened: the `fast` class, the one `models.py` gives to mechanical work. |
| [Durable decision] D3 — the notes page, and this repository's case-2 rule writing it. | Rule as a follow-up (the story's choice). D3 marked `(durable → docs/project/rules.md)`; owner factory: a follow-up. |
| Who reviews the adaptation to a note. | First "one review round"; then replaced, with the model question, by a change of approach: the move stays purely mechanical — a note that asks the project to adapt, or a check that needs a real fix, is handed to an issue of the project (offered on a card, filed on yes), and the move's task is abandoned cleanly; that issue goes through the normal pipeline. D6, D14, D18, D19. |
| A second `/sph-update-harness` while a move is open. | Detect it, and offer on a card to pick the open move up or to abandon it and start the new one. D17, AC-19. |
| Follow-up question: the brief of a review round on an adaptation. | Falls with the change of approach: no review round, no story for a move. |

story_hash: a9592f402274f64db2cca4e7f6e9fc4bb7376e6e

## Check after round 1 (alignment)

Delta auditor alone, on the diff since the last check; no finding to verify.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-27 | delta auditor | improve | `handoff` rerun after a partial failure files a second issue. | resolved — D18: an open sub-issue with that title is reused; AC-18 |
| R1-28 | delta auditor | improve | The hand-off's `finish` with no PR: `--cleanup-closed-pr` is for a closed PR. | resolved — `--discard-local-work`, `--cleanup-closed-pr` only after closing a PR (handoff, `--replace-open`); AC-18 |
| R1-29 | delta auditor | clarify | Where `handoff --notes` takes the notes from. | resolved — computed as `move` does, from the base's commit |
| R1-30 | delta auditor | clarify | D12's "judged" needs an input `sync` does not have. | resolved — D12: the notes the new version brings, which the user went on past |
| R1-31 | delta auditor | clarify | Whether the `fast` class exists. | rejected — `models.py` has it (finish, release) |
| R1-32 | delta auditor | clarify | "Try again" on a `missing:` line or a refused sync cannot change the outcome. | resolved — D19: not offered there |
| R1-33 | delta auditor | clarify | Order of `rollback` and `open-move`. | resolved — `rollback` first; `open-move` on the confirmed call; the abandon run keeps `--rollback` |
| R1-34 | delta auditor | clarify | The failure file under `.sph/explain/` vs "changes no file of the project". | resolved — Design: ignored by git |

story_hash: ea3dfc30e7d8e04211dd0b5e8ff4d74e4ccf8891
story_hash: be37085477f02fbcaf884eafb77275c688202231
