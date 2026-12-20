# HAR-51 — plan review

## Round 1

Reviewers: sph-plan-concrete-planner, sph-plan-dev-proxy, sph-plan-scope-guardian.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | Scope-Guardian | redesign | `epic_session.py --short-name` has no caller | resolved |
| R1-2 | Scope-Guardian | clarify | The `sub_issue` flag of `dependents` is used by nothing | resolved — field dropped |
| R1-3 | Scope-Guardian | discuss | D11, a new epic placed under a parent that is not an epic, changes behaviour: ask the user | resolved — D2 and D11, the user's decision |
| R1-4 | Concrete-Planner | improve | `test_project_prefix.py` lists `split_task.py` and must list `epic_session.py` | resolved — AC-5, task 2 |
| R1-5 | Concrete-Planner | improve | Three tests read `split.md` or the slice auditor's lines; `harness_select.py`'s readers | resolved — AC-11, AC-12, task 5 |
| R1-6 | Concrete-Planner | improve | The planner's intro forbids writing the epic's documents | resolved — AC-8, task 4 |
| R1-7 | Concrete-Planner | improve | AC-1's `grep -r` reads untracked bytecode | resolved — `git grep` |
| R1-8 | Concrete-Planner | clarify | "In this session" fails for a resumed plan; where the FINALIZE text goes | resolved — D16, task 4 |
| R1-9 | Concrete-Planner | clarify | `session` and `launch_error` when `epic_session.py` starts nothing | resolved — the contract's four cases |
| R1-10 | Concrete-Planner | clarify | "A bug never splits" lines and the `_macros.md.j2` comment in no task | resolved — D14, task 4 |
| R1-11 | Concrete-Planner | discuss | A joined epic may already have a leading session opened by hand: a second one would start | resolved — D18, the user's answer A |
| R1-12 | Dev-Proxy | improve | The FINALIZE rule must rest on something that lasts; a report even with no address | resolved — D16, FINALIZE |
| R1-13 | Dev-Proxy | improve | A refused push leaves the `answers.md` line in a pull request that the epic's session does not read | resolved — D12 (planner's call) |
| R1-14 | Dev-Proxy | improve | FINALIZE promises a session that may not run: run `epic_session.py` again | resolved — FINALIZE |
| R1-15 | Dev-Proxy | improve | A joined epic's list keeps the old "after #N" of the tasks handed over | resolved — step 4 |
| R1-16 | Dev-Proxy | improve | `epic_session.py` should reuse the launcher's code | resolved (note) |
| R1-17 | Dev-Proxy | improve | AC-1's `grep -r` reads untracked bytecode | resolved — as R1-7 |
| R1-18 | Dev-Proxy | improve | The prefix refusal belongs in `test_project_prefix.py` | resolved — as R1-4 |
| R1-19 | Dev-Proxy | clarify | Is a task the user took over from an orchestrator started by hand or led? | resolved — "Who is led", D13 |
| R1-20 | Dev-Proxy | clarify | The planner's intro and `description` | resolved — as R1-6 |
| R1-21 | Dev-Proxy | clarify | `retitle_and_mark` does not read the title and body itself | resolved — the contract |
| R1-22 | Dev-Proxy | discuss | A joined epic led by hand would be switched to a leading session | resolved — D18, as R1-11 |
| R1-23 | Dev-Proxy | discuss | D11 changes what the user sees on GitHub | resolved — as R1-3 |
| R1-24 | Dev-Proxy | discuss | `retitle_and_mark`'s `replaces` has no caller left | resolved — D17 (planner's call) |

story_hash: e85f12cd430a5acc2dbb4de99cbbeadf76181119

## Check after round 1

Reviewer: sph-plan-delta-auditor. R1-1 verified resolved; no contradiction found in the other changes.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| — | Delta-Auditor | — | No findings. | — |

story_hash: e85f12cd430a5acc2dbb4de99cbbeadf76181119

## Alignment check

Asked through the orchestrator, which asked the user one question at a time with no recommendation.

1. An interruption halfway through the creation: B, read what exists and go on, filing nothing twice — matches the story (D9). No call of the planner (D6, D7, D8, D9, D12, D14, D15, D16, D17) was reopened.
2. What an issue that waited for the task waits for: A, the task it really needs, proposed and changeable — matches the story (D10). The user first leaned to B, then chose A.
3. The epic's session closed at the plan's end: follows the plan (C, the plan starts it again and hands off without starting the implementation).
4. A bug that needs wider work: B, the Iceberg issue — matches the story (D14).
5. When the cut auditor looks at a task's size: follows the plan (C, once before the question and when the user asks).

story_hash: e85f12cd430a5acc2dbb4de99cbbeadf76181119
