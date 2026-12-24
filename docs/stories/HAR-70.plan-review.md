# HAR-70 — plan review record

## Round 1

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete-planner | critical | A 429 in the middle of a turn is also the API's ordinary rate limit: C-5 would cut a healthy phase | resolved (C-5, AC-5) |
| R1-2 | dev-proxy | critical | Same as R1-1 | resolved (as R1-1) |
| R1-3 | dev-proxy | critical | The cost baseline is lost by a cut turn, a take-over or a `--wait`, so earlier turns are counted twice | resolved (C-2, Design "The cost", AC-6) |
| R1-4 | concrete-planner | improve | Same as R1-3, for a cut turn | resolved (as R1-3; Risks for a run started before the change) |
| R1-5 | scope-guardian | redesign | The option and the `run` key of `setup_task.py` and `next_step.py` can go: `run_phase.py` is enough | rejected — the user asked for the option at the setup and at the launch of a phase (answer 1); D13 now says so |
| R1-6 | scope-guardian | redesign | D15 warns a user with no key command, against "nothing changes" | resolved (D15: only once a key command is set) |
| R1-7 | concrete-planner | improve | The finish deletes the key's settings file while its own turn works | resolved (D16, AC-4, AC-14) |
| R1-8 | dev-proxy | improve | Same as R1-7 | resolved (as R1-7) |
| R1-9 | concrete-planner | improve | An older harness does not only fail to read the record: it overwrites it | resolved (D19: the account in a file of its own; C-2) |
| R1-10 | dev-proxy | improve | Same as R1-9 | resolved (as R1-9) |
| R1-11 | concrete-planner | improve | The macro `run_reviewers` says `--limit-reached` takes the credits, untrue in a led phase | resolved (C-8, AC-8, AC-13, task 6) |
| R1-12 | scope-guardian | improve | Same as R1-11 | resolved (as R1-11) |
| R1-13 | dev-proxy | clarify | Same as R1-11 | resolved (as R1-11) |
| R1-14 | concrete-planner | improve | `phase-protocols.md`, the table of `rules.md` and `test_claude_settings.py` are in no task | resolved (tasks 7 and 8, AC-13) |
| R1-15 | scope-guardian | improve | Outside an epic nothing wakes the orchestrator | resolved (D3; Design, "Looking": the wake-up in `led-phase.md`) |
| R1-16 | dev-proxy | improve | Same as R1-15 | resolved (as R1-15) |
| R1-17 | dev-proxy | improve | The 2-minute rule takes a phase that thinks for long for a refusal | resolved (Design, partial messages; C-5, AC-5) |
| R1-18 | dev-proxy | improve | A phase that gave its report is resumed on the credits after "quota mode" | resolved (D5, C-3, AC-4) |
| R1-19 | dev-proxy | improve | The command in `run` may lose the account or the model | resolved (C-3, AC-7) |
| R1-20 | concrete-planner | clarify | Same as R1-19 | resolved (as R1-19) |
| R1-21 | dev-proxy | improve | A phase on the credits loses the claude.ai connectors, and nothing says so | resolved (the confirmation of API mode; AC-13) |
| R1-22 | concrete-planner | clarify | Two ways to start a phase in API mode | resolved (C-3: one way; Design, "Starting a phase in API mode") |
| R1-23 | dev-proxy | clarify | Same as R1-22 | resolved (as R1-22) |
| R1-24 | concrete-planner | clarify | "A session that an orchestrator leads" is read from two places that disagree after a take-over | resolved (C-8, AC-8: `led_phase.py`'s state) |
| R1-25 | dev-proxy | clarify | Same as R1-24 | resolved (as R1-24) |
| R1-26 | concrete-planner | clarify | A mode file that cannot be read: three readers not covered | resolved (C-2: one rule) |
| R1-27 | scope-guardian | clarify | `propose` held back while the credits rest: in no decision | resolved (removed) |
| R1-28 | dev-proxy | clarify | `3h 25m of 5h` may be read as time left | resolved (Design: elapsed) |
| R1-29 | dev-proxy | clarify | The way back from a refusal at the first answer is left to the trial | resolved (C-5: `--start`) |
| R1-30 | dev-proxy | clarify | `check` with no key command may still measure | resolved (C-1) |
| R1-31 | dev-proxy | clarify | A run that changes account keeps a permission mode that the new one may not have | resolved (C-3, AC-4, AC-14) |
| R1-32 | scope-guardian | discuss | The mode covers the repository: API mode said to one orchestrator moves the phases of the others | resolved (already shown to the user and not reopened: D12; the confirmation now says it; asked again at the alignment check) |
| R1-33 | scope-guardian | discuss | Moving a phase under way from the subscription to the credits has no decision | resolved (already shown to the user and not reopened: D5, on a yes that names the phase) |

story_hash: 21899240e62cd92290cc1d3a4996679a2dd7d1a9

## Check after round 1

`sph-plan-delta-auditor` alone. R1-1, R1-2 and R1-6 resolved; R1-3 partial (R1-34).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-34 | delta-auditor | critical | A `--wait` that reads a turn's results behind the script that started it counts them twice, by the rule on a lower total | resolved (Design "The cost": only a higher total counts; the rule is gone) |
| R1-35 | delta-auditor | clarify | After `--limit-reached`, the next step only makes sense on the subscription | resolved (C-8; Design, "The subscription's limit") |
| R1-36 | delta-auditor | clarify | Nothing says what an epic set to sessions reads in API mode | resolved (C-7; Design, "Starting a phase in API mode") |

story_hash: 1b4c73d62cbe0908fcd6cea138bb3fa690f39574

## Alignment check

Asked through the orchestrator, on the story at commit `64e35df`. The answers are the user's.

| # | Question | Answer |
|---|---|---|
| 1 | The approach: a phase runs on the quota when API mode is switched on, two start later | A, the plan's choice: only the phases started after the switch. None of the planner's calls listed there (D2, D3, D5, D8, D13, D15 to D19) was reopened |
| 2 | Who follows the mode, with two orchestrators open | B, the plan's choice: every orchestrator of the repository on this Mac (D12) |
| 3 | No spending limit: a phase that goes wrong at night | A, the plan's choice: an alert at each $30, nothing stops (D7). The confirmation of API mode names the hard limit, the one of their Anthropic account |
| 4 | Taking over a phase that runs on the API | C, the plan's choice: a session on the quota, which waits when it is used up, said before they confirm (D11) |
| 5 | A trial with real money | C, the plan's choice, with a lower alert step for the trial (D20, AC-14). Corrected by the user during the implementation: as short as possible, $15 to $35 being too much for what it must show: the fewest exchanges, review rounds and reviewers that prove that it works |

No durable decision without its doc in the plan, no follow-up.

story_hash: 4c96ff11e8990d1de3234fe8d64d2dcc797c3aac
