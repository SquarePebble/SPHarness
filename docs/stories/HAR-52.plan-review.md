# HAR-52 — plan review

## Round 1

Reviewers: sph-plan-concrete-planner, sph-plan-dev-proxy, sph-plan-scope-guardian, on the subscription.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | redesign | C-5's rule on a refused action applied to every led phase, so it changed the sessions mode too | resolved — limited to a phase run as a process |
| R1-2 | scope-guardian | improve | `gh browse`, a new right for every project, where `gh repo view` already gives the address | resolved — C-6 keeps `run_phase.py` alone; the link is built from `gh repo view --json url` |
| R1-3 | concrete-planner | improve | `test_on_demand_docs.py` pins the "As `claude -p`" lines that Task 6 replaces, and C-5 had no test | resolved — Task 6 and AC-9 update `LED_RULES`, `LEAD_RULES` and the ceiling test |
| R1-4 | concrete-planner | improve | `--start` did not refuse a phase that already runs | resolved — D12, C-2, AC-2 |
| R1-5 | concrete-planner | improve | "Take an epic over" in process mode was missing | resolved — Design, AC-9, AC-11 |
| R1-6 | concrete-planner | clarify | `runs` could be dropped by the other writers of the record; an empty `runs` would break exact-equality tests | resolved — C-3, Task 2, a note |
| R1-7 | concrete-planner | clarify | Which `pid`, when it is cleared, and the run detached | resolved — C-3, D6 |
| R1-8 | concrete-planner | clarify | The fallback without auto mode: the record, and the mode of later turns | resolved — C-2, C-3, D13 |
| R1-9 | concrete-planner | clarify | A process entry's `session_id`, and a listing that fails | resolved — C-4 |
| R1-10 | dev-proxy | redesign | A run read through a pipe dies with the orchestrator, and a new orchestrator cannot get a run's outcome or be woken by its end | resolved — D6 (detached run, its events in a file), `--wait` |
| R1-11 | dev-proxy | improve | `--start` beside a working run or an open session | resolved — same as R1-4 |
| R1-12 | dev-proxy | improve | `runs: []` in every record breaks the exact-equality tests | resolved — same as R1-6 |
| R1-13 | dev-proxy | improve | The docs' contract tests break, and the new rules get no test | resolved — same as R1-3 |
| R1-14 | dev-proxy | improve | `--resume` and `--take-over` could lose the model the user chose | resolved — D13, C-2, C-3 |
| R1-15 | dev-proxy | improve | A bare pid can be reused after a restart | resolved — C-3: the process's start time too |
| R1-16 | dev-proxy | clarify | How the fallback is detected, and the first attempt | resolved — C-2 |
| R1-17 | dev-proxy | clarify | Whether `--resume` adds an entry or updates one | resolved — C-3: one entry per run |
| R1-18 | dev-proxy | clarify | Which parts of the reviewers' runner are reused, and the phase's flags | resolved — Design, C-2, a note |
| R1-19 | dev-proxy | clarify | A refused action would reach the user twice | resolved — Design, *receive* |
| R1-20 | dev-proxy | clarify | Where a take-over that waits is kept | resolved — D9, Design |
| R1-21 | dev-proxy | clarify | `Go on.` once after a usage limit | resolved — Design, *watch* |
| R1-22 | dev-proxy | clarify | Whose name goes into the take-over message | resolved — Design, *take over* |
| R1-23 | dev-proxy | discuss | The place of the setting is the user's surface, not the planner's call | resolved — the user chose either file, the local one first (A), after round 1 |

Accepted 22 (R1-11 to R1-13 merged with earlier rows), rejected 0, deferred 0. R1-23 answered by the user: A.

story_hash: 369c653d78fb43d8edf4f2d0350729c30fe3f424

## Check after round 1

Reviewer: sph-plan-delta-auditor, on the subscription. R1-1 to R1-23: resolved, the two redesign rows included.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-24 | delta-auditor | clarify | `--wait` on a run whose process died with no outcome (the Mac asleep, the script stopped too) had nothing to read and could hang | resolved — C-2 and AC-2: `--wait` writes the `ok: false` outcome itself |

story_hash: c807068a91ef367bc51eca37112493cbdc9d7086

## Alignment check

Asked through the orchestrator, one question at a time; the user's answers.

1. The approach (run_phase.py, a detached process, recorded, waking the orchestrator; `--wait` for a new one): B, the story's choice. No planner's call reopened (D6, D7, D8, D10, D11, D12, D13).
2. A take-over of a phase mid-turn: B, against the story's choice — the process is stopped at once and its conversation becomes a session right away. D9 rewritten; C-2 (`--take-over` stops a working run, `stopped`), C-5, the Design and AC-4, AC-9 and AC-11 follow. D14 (planner's call): the session first says what the stop cut, then starts that step again.
3. A change of the setting mid-epic: B, the story's choice — the phases started after the change use the new mode; a running phase keeps its own.

Follow-up offered: the phases on API credits — filed on the user's yes as #70, sub-issue of #52, blocked by #52. D14 shown to the user, not reopened.

story_hash: 99e548f50b5f9f0d4726c486380d09c75e82b75c

## Check after round 1, after the alignment check

Reviewer: sph-plan-delta-auditor, on the subscription. No finding to verify: C-2 and C-5 changed by the user's answer 2.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-25 | delta-auditor | redesign | A run stopped by a take-over ends `ok: false`, which the watch rule resumes: a second copy beside the new session | resolved — C-3 `taken_over`, C-4 `taken over`, `--resume` refuses it, the watch skips it, AC-4 |
| R1-26 | delta-auditor | clarify | The phase cannot tell that its turn was cut | resolved — C-2 and C-5: the line `Your turn was cut by this take-over.` |
| R1-27 | delta-auditor | clarify | D9 and D14 pulled apart, and a step that acted outside the worktree is not safe to redo | resolved — D9 reworded; D14 redoes only a step that stays in the worktree, reports the others and waits |
| R1-28 | delta-auditor | clarify | Two writers of a cut turn's outcome; a cut conversation's resume untried | resolved — C-2: the take-over writes it under the lock and clears `pid`; a risk, tried in AC-11 |

story_hash: 47018415a1b6008099540dcb8c4180d844eb7bf6
story_hash: 1ff1224505b005fa8a43c359d1d9f9325f344ff3
