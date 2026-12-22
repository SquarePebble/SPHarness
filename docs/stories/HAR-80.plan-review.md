# HAR-80 — plan review

## Round 1

Reviewers: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | redesign | `--wait` and `--take-over` on a set-aside run: the lead would read an earlier setup's outcome as the current phase's | resolved — only `--resume` touches a set-aside run; `--wait` and `--take-over` refuse it (D4, C-8) |
| R1-2 | scope-guardian | redesign | The finish removing the set-aside sessions (D11, C-14) has nothing behind it: the finish's own sweep removes them once the worktree is gone | resolved — removed (Out of scope); D11 now holds R1-12 |
| R1-3 | scope-guardian | redesign | The payload key `resumed` has no reader | resolved — dropped; C-7 keeps the message lines |
| R1-4 | scope-guardian | clarify | `epic_state.py` gives a `resume` to older current entries, left behind on purpose | resolved — only the latest current entry of a phase and the set-aside ones (D12, C-10) |
| R1-5 | scope-guardian | discuss | D9 (the lines on `run_phase.py --resume`) is a behaviour change marked as a planner's call | resolved — case 1: the user's precision ("the resumed phase's first message also says what was cut, as #52's D22 does for a take-over"), D22 being about runs; D9 cites it |
| R1-6 | dev-proxy | redesign | One resume form for two cases: a stopped job, and a conversation whose job `claude rm` removed (the sweep, the archive guard), where the no-flag form has no name, agent or model to keep | resolved — two forms, chosen by `claude agents --json --all`: the no-flag wake, and the take-over's form (D3, C-4); the trial checks both |
| R1-7 | dev-proxy | improve | The conversation id of a `/clear` lives only in the guard's file, which the sweep deletes and a new short id orphans | resolved — written into the entry's `session_id` when set aside and after each resume (D5, D6) |
| R1-8 | dev-proxy | improve | C-3's "nothing pinned or rendered" contradicts the order of `next_step.py` | resolved — checked against the record before the render, again under the lock (C-3) |
| R1-9 | dev-proxy | improve | `--wait` on a set-aside run never writes its outcome: the turn's closing looks in `runs` only | resolved — `--wait` refuses a set-aside run; the closing of a turn reads both lists (C-8) |
| R1-10 | dev-proxy | improve | The cut rule of `--resume` differs from that of `--wait` and `--take-over`, and puts the cut line after a question | resolved — the same rule, the events read as `take_over` reads them (D9) |
| R1-11 | dev-proxy | improve | The sweep's set-aside must not bring back a finished task's record | resolved — writes nothing when the record does not exist or cannot be used (D5) |
| R1-12 | dev-proxy | improve | A setup's launch on a rebuilt worktree starts beside a set-aside session that runs there | resolved — every launch refuses beside a listed set-aside session (D11, C-11) |
| R1-13 | dev-proxy | improve | The transcript lookup repeats `last_message`'s | rejected — implementation detail |
| R1-14 | dev-proxy | clarify | D8 names no transcript field; a phase waiting on a question card would read as cut | resolved — `stop_reason` `end_turn` or an unanswered question call ends the turn; non-message lines skipped; the resumed line asks to ask again (D8, C-5) |
| R1-15 | dev-proxy | clarify | A failed resume's manual line would offer a new session | resolved — the manual line is the resume command (C-4) |
| R1-16 | dev-proxy | clarify | A setup on a kept worktree resumes, which the Design denied | resolved — said, and tested (C-11, AC-7) |
| R1-17 | dev-proxy | clarify | C-14's "still listed" is ambiguous | resolved — C-14 (the finish) removed by R1-2 |
| R1-18 | dev-proxy | clarify | `lead-epic.md` does not say how a current `stopped` entry is treated | resolved — resumed first, never answered while stopped (The pages) |
| R1-19 | dev-proxy | clarify | Hypothetical: a worktree rebuilt at another path | rejected — hypothetical |
| R1-20 | concrete-planner | improve | `--wait` on a set-aside run never writes its outcome, so a later `--resume` adds the cut lines | resolved — as R1-9 |
| R1-21 | concrete-planner | improve | In `epic_state.py` an open set-aside session or run shows as a current one | resolved — `set_aside` on open entries; listed runs of `earlier_runs` shown as processes only (C-10) |
| R1-22 | concrete-planner | improve | `test_on_demand_docs.py` pins the text that Task 8 rewrites | resolved — in Task 7, and AC-13 verified by it |
| R1-23 | concrete-planner | improve | AC-2 to AC-4 name a test file that fakes `build_payload` away | resolved — `test_claude_launcher.py`, and today's restart test changes (AC-2) |
| R1-24 | concrete-planner | improve | `harness.md`, "The launch", would go stale | resolved — in The pages |
| R1-25 | concrete-planner | clarify | The mechanism of C-3's exit 1 is not written | resolved — as R1-8 |
| R1-26 | concrete-planner | clarify | Which fields of the entry a resume rewrites | resolved — as R1-7 (D6) |
| R1-27 | concrete-planner | clarify | When a set-aside session moves back | resolved — once the resume has started; a failed one stays set aside (D4, C-3, AC-5) |
| R1-28 | concrete-planner | clarify | D8 not defined on the transcript; the trial checks only the cut case | resolved — as R1-14; AC-14 point 1 adds a turn that ended |
| R1-29 | concrete-planner | clarify | C-14's "still listed" | resolved — as R1-17 |
| R1-30 | concrete-planner | clarify | A setup on a kept worktree resumes | resolved — as R1-16 |
| R1-31 | concrete-planner | clarify | The archived notice still says "start" while its command resumes | resolved — `RESTART_HINT` says "resume or start" (D14, C-14) |

Counts: 29 accepted, 2 rejected, 0 deferred.

story_hash: fe8c9f1e8a6821acc0c115699b48fcfea0bd4f7b

## Check after round 1

`sph-plan-delta-auditor` alone. R1-1, R1-2, R1-3 and R1-6: resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-32 | delta-auditor | clarify | "Listed" means both the open sessions and `--all`, which lists stopped jobs: a stopped job would block its own resume | resolved — every refusal reads `claude agents --json`; `--all` only chooses the form (C-4, C-6, C-11) |
| R1-33 | delta-auditor | clarify | C-4 does not say which id finds the job, which differs from the conversation after a `/clear` | resolved — the entry's short `id` against the listing's `id`, kept across a `/clear` (C-4); AC-14 point 5 tries it |
| R1-34 | delta-auditor | clarify | The Goal's "nothing starts beside one that works" is wider than the design | resolved — the sentence narrowed to C-6, C-8 and D11 |

story_hash: 233ef11bf112e897b2f5e23e27713fabd5a7fc99

## Alignment check

Led: the questions went to the orchestrator (`SPH Epic 47`), and the user answered each one.

1. The approach: B, inside the existing commands — plan's choice (the user's answer). None of the planner's calls (D3, D5, D6, D7, D8, D10, D11, D12, D14) was reopened.
2. The trial before the merge: C, a full trial with the user on the phone — plan's choice (the user's answer).
3. A set-aside session still running in a rebuilt worktree: B, every launch refuses and gives its `claude rm <id>` — plan's choice (the user's answer).
4. A process killed in the middle of a turn: B, the same two lines as a session when its last turn did not end — plan's choice (the user's answer). The user confirmed that their intake precision covered processes, written in D9.
5. The follow-up offer (outside the check): neither option. #70's scope already holds the account kept on a resume, and the orchestrator completed that line with the set-aside runs. Nothing was posted. The story's Follow-ups say so.

story_hash: 58d0095b1a6819c5241eb8a0c86c35cd2d8cc4fd
