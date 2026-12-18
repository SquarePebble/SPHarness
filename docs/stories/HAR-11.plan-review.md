# HAR-11 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | improve | No criterion proves that two pre-commit runs take turns: AC-1 checks `--harness-tests` only, so `--commit`, `--full` and `--harness-checks` could stay unlocked. | resolved — AC-1 covers the four heavy modes, in `test_verify.py` |
| R1-2 | scope-guardian | improve | The Ctrl-C note adds untested behaviour that nothing asks for. | resolved — note dropped |
| R1-3 | scope-guardian | discuss | D7 (the waiting line names the holder) changes C-2 and C-3: the user's choice, not a planner's call. | resolved — the user kept it (D7) |
| R1-4 | scope-guardian | discuss | D8 (a lock that cannot be had: warn and run unlocked) is a behaviour choice: the user's. | resolved — the user: run unlocked, warning repeated before the last line (D8, C-5) |
| R1-5 | concrete-planner | improve | C-1 untested for `--commit`, `--full`, `--harness-checks`; no test file named for it; a double taking in `commit()` would pass. | resolved — with R1-1; task 3 names `test_verify.py` |
| R1-6 | concrete-planner | improve | If #19 merged first, `install.md` gives only the release step as the hour's reason. | resolved — C-7: both reasons, in both cases |
| R1-7 | concrete-planner | clarify | C-6's spaced number fails HAR-16's pattern `a time limit of (\d+) ms`; the AC-7 test's owner is ambiguous. | resolved — C-6 gives the exact sentence; AC-7 names this task's test |
| R1-8 | concrete-planner | clarify | Which tree the subprocess runs of AC-1 to AC-3 use: a real-tree `--harness-tests` would rerun the whole suite. | resolved — note: in-process `verify.main` with `test_verify.py`'s fixtures, holder in a subprocess |
| R1-9 | concrete-planner | clarify | `--harness-tests` "before its first run" contradicts "a run that stops before its tests never takes it" (missing environment, bad floor). | resolved — C-1: after the environment and the floor are read |
| R1-10 | concrete-planner | clarify | The Ctrl-C behaviour has no contract nor test. | resolved — with R1-2 |
| R1-11 | dev-proxy | improve | No test that the four modes take the lock, nor that `--commit` holds it across its two test parts. | resolved — with R1-1; AC-1's second test |
| R1-12 | dev-proxy | improve | `project-scripts.md` ("What the harness does around them", a test that starts the gate) not updated. | resolved — Design and AC-8 |
| R1-13 | dev-proxy | clarify | Task 2 holds tests that only task 3 can pass, without the fixtures of `test_verify.py`. | resolved — AC-1 and AC-3 moved to task 3, `test_verify.py` |
| R1-14 | dev-proxy | clarify | `--harness-tests` with a missing environment or bad floor would wait, then exit 2. | resolved — with R1-9; AC-3 covers it |
| R1-15 | dev-proxy | clarify | C-7: where #19's lines come from, which test is this task's, install.md in each case. | resolved — Design: `gh pr diff 19` as it stands; AC-7 names the test; C-7 install.md |
| R1-16 | dev-proxy | discuss | Principle: It is pleasant to use — a pre-commit run whose project and harness tests run nothing still waits behind another run. | resolved — the user accepted the wait: `Principle accepted: It is pleasant to use` (D1) |
| R1-17 | dev-proxy | discuss | Principle: Nothing that matters is merged or lost without the user knowing — the "no lock" warning is printed before a long test output, where it hides. | resolved — with R1-4: the warning is repeated just before the last line (C-5) |

The user applied every recommended option for R1-3, R1-4, R1-16 and R1-17.

story_hash: ab148619316ae8ed28804eede3970778c3e95ab3

## Check after round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-18 | delta-auditor | clarify | C-1's "second taking skipped (C-4)" does not hold for a run left unlocked (C-5): a nested taking could print the warning again. | resolved — C-1: taken once per run, at one place; an unlocked run counts as taken |
| R1-19 | delta-auditor | clarify | The Ctrl-C note was removed: deliberate? | rejected — deliberate, R1-2: no requirement asks for it |
| R1-20 | delta-auditor | clarify | AC-8's `install.md` part belongs to no task. | resolved — task 4 names it |

story_hash: 99acd9abfadd8a0656a681e45b2a0a696c397ba5

## Alignment check

- The approach (D1, the lock from the first test to the verdict): the story's choice. No planner's call reopened (D4, D5, D6, D9, D10).
- A long queue: differs from the story. The user: `verify.py` gives up, only while still waiting (never once its tests started), and the agent then asks on a card, `Try again` / `Stop here`, never re-queuing by itself. Integrated as D11 (45 minutes, the option's figure), D12 (planner's call), C-8, C-6, AC-10, AC-11.
- The trial (`try_harness.py`): a follow-up, no new issue: #18 already changes the trial; the maintainer adds the lock there, #18 waiting for this task. Recorded under `Follow-ups`; nothing filed.

story_hash: e7f0b50187701a1a8b9935f6f72c239c304f2bb9

## Check after round 1 (from FINALIZE, after the alignment check)

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-21 | delta-auditor | clarify | C-1 says exit codes and verdict lines are unchanged, but C-8 adds exit 2 and a verdict. | resolved — C-1: unchanged but for the give-up of C-8 |
| R1-22 | delta-auditor | clarify | C-8 gives no last line for `--harness-tests`; AC-10 covers verdict modes only. | resolved — C-8: `--harness-tests` ends on the give-up line; AC-10 names `--commit` and `--harness-tests` |
| R1-23 | delta-auditor | improve | Design says the lock "blocks", which cannot give up after 45 minutes. | resolved — a false sentence: it waits by trying again at short intervals until free or the limit passed |

story_hash: 7969a5005639ab55d933dd25456bc0b657c55380
