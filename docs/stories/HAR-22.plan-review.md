# HAR-22 — plan review record

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian, concrete-planner, dev-proxy | critical | Removing `Agent` from `sph-diagnose-task` breaks its finish offer (exits 2 and 3); the removal is not asked by the issue. | resolved — the planners keep their tools; D12 dropped, AC-10's prompt test enforces the one way |
| R1-2 | scope-guardian | redesign | `start-round` writing `brief.md` is not needed: the brief is a few lines the agent writes as a prompt file. | resolved — `start-round` unchanged (D10) |
| R1-3 | scope-guardian | improve | Nothing reads the top-level `credits` and `retry_after` of the script's JSON. | resolved — dropped; `message` carries them |
| R1-4 | scope-guardian, concrete-planner, dev-proxy | clarify | The 120-second stall window reads two ways (start only, or the whole run). | resolved — the watch ends at the first event after `init`; AC-3 holds the case |
| R1-5 | scope-guardian | discuss | An inline `--settings` JSON departs from the maintainer's decision (a settings file outside the repository). | resolved — the user had decided (issue): a temporary file outside the repository, removed at the end (D3) |
| R1-6 | concrete-planner | critical | The verifier's template must change, and a `reports/` folder shared across rounds and phases would feed it stale reports. | resolved — the verifier's template in T6; `reports/` emptied at each call; the verifier reads only the files its prompt names |
| R1-7 | concrete-planner | improve | `run_reviewers.py` names a task: `test_project_prefix.py`'s registry and the `bad project settings` exit. | resolved |
| R1-8 | concrete-planner | improve | The prompts naming the script fail `test_claude_settings.py` until the allow rules exist. | resolved — the allow rules come before the prompts (T5) |
| R1-9 | concrete-planner | improve | Nothing checks that `.claude/settings.json` is synced. | resolved — AC-11 adds a manual check |
| R1-10 | concrete-planner, dev-proxy | clarify | 45 minutes per run, with a fallback, can pass the 60-minute command limit. | resolved — one deadline for the call (D11, AC-5) |
| R1-11 | concrete-planner, dev-proxy | clarify | The pin writer's behaviour on a refused setting is not said. | resolved — no rule, a warning naming the file, the pin written (AC-9) |
| R1-12 | concrete-planner | clarify | Steps 1 and 5 of the review loop also describe the old path. | resolved — T6 names steps 1, 2, 4 and 5 |
| R1-13 | dev-proxy | critical | The reports inline in the JSON can pass Claude Code's limit on a command's output and cut it. | resolved — the JSON names `report_file`, no report text (D10) |
| R1-14 | dev-proxy | improve | The Claude Code-specific code belongs in the launcher module (`harness.md`). | resolved — D12 (planner's call) |
| R1-15 | dev-proxy | improve | Nothing keeps the implementation from starting before #20 is merged. | resolved — T0; the hand-off is asked at the alignment check |
| R1-16 | dev-proxy | improve | T1 does not try `--effort` nor a run started from a pipeline session's Bash tool. | resolved — AC-14; the subscription case was tried during planning (Notes) |
| R1-17 | dev-proxy | improve | The planners' prompts forbid writing the prompt files they would now write. | resolved — T6 |
| R1-18 | dev-proxy | clarify | `report_file` of a failed run, and a stale file in its place. | resolved — `null`, no file (contract) |
| R1-19 | dev-proxy | discuss | A round becomes one long command: the session is busy and shows no reviewer running. | resolved — the user chose the background (D11) |

story_hash: 09238520fd3a51da7700f947f41aaa3166d3872c

## Check after round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-20 | delta-auditor | critical | Emptying `reports/` at each call deletes the reports the verifier's call and a retry need (R1-6 partial). | resolved — a call removes only the files of the agents it runs (D10, contract, AC-6) |
| R1-21 | delta-auditor | clarify | The stall clock reads two ways, and a run with no `init` is not covered. | resolved — 120 s from the run's start, `init` or not; the watch ends at the first other event (contract, AC-3) |
| R1-22 | delta-auditor | clarify | AC-11 carries an automated and a manual `Verified by:`. | resolved — the sync is AC-15 |

Verified: R1-1, R1-2, R1-13 resolved; R1-6 partial, completed by R1-20.

story_hash: c20694013d68ca8b9f289c56a391e2b975538d67

## Round 2

Reviewed the story with the pace rule (D15), the probe (D16) and D17. While the round ran, the user replaced the probe by `/usage`, added the 5-hour window (80 %), and set the simple rule (credits first) when the measure cannot be read: taken in after the triage, as an edit of the discussion.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | delta-auditor | improve | AC-2 and D3 say a batch is keyed by "no marker"; the settings file is not written for a run moved by D17. | resolved — a false sentence: AC-2 and D3 now say "the first time the call needs a keyed run" |
| R2-2 | delta-auditor | clarify | The probe is not inside the call's deadline (R1-10 partial). | resolved — the deadline counts from the call's start, the measure included (contract, D11, AC-5) |
| R2-3 | delta-auditor | clarify | D4 and D17 can chase each other in one batch. | resolved — a run is moved at most once (D17, contract, AC-17) |
| R2-4 | delta-auditor | clarify | A probe on a subscription at its limit may give a 429 and no `rate_limit_event`. | resolved — superseded: the measure is now `/usage`, which makes no model call (user) |
| R2-5 | delta-auditor | discuss | The pace rule falls back silently to the subscription when the week's reading is missing. | resolved — the user decided: no measure → credits first, said in the message (D15) |
| R2-6 | scope-guardian | improve | `auth`, `fell_back` and the marker's `reason` have no reader but the tests. | rejected — they make each reviewer's account readable in the JSON the message is built from (D5), and cost nothing |
| R2-7 | scope-guardian | clarify | D17 may repeat what the round's retry does. | rejected — D17's reason says it: the quota can run out between the measure and the run, and a moved run keeps the round |
| R2-8 | concrete-planner | improve | No render variable for the review folder. | resolved (note) |
| R2-9 | concrete-planner, dev-proxy | improve | The stall watch could end on a hook or warning event before the API answers. | resolved — "first answer" defined by its events (contract, AC-3); T1 records the events |
| R2-10 | concrete-planner | improve | A prompt as the last argument breaks on a diff (`---`) and on a long prompt. | resolved — a false sentence: the prompt is the run's standard input (D10, contract, AC-6) |
| R2-11 | concrete-planner | improve | AC-12 leaves out sections the change makes false. | resolved — the loop table, "The finding verifier grades" and "GUI launch surface" added to AC-12 |
| R2-12 | concrete-planner | clarify | Exit 2's handling in the prompts and its `error` value are not said. | resolved — `bad project settings`; shown with `Try again` / `Stop here` (contract, AC-7, AC-10) |
| R2-13 | concrete-planner | clarify | The verifier's input leaves `prompts/` open. | resolved — its own files, never its subfolders, and the named reports (contract, AC-10) |
| R2-14 | dev-proxy | critical | A background run makes the agent end its turn, which the waiting rule forbids. | resolved — D18: the rule gains the background case (contract, AC-10, AC-13) |
| R2-15 | dev-proxy | improve | A stop must kill a run's process tree; a killed script leaves runs and the settings file. | resolved (note) |
| R2-16 | dev-proxy | improve | Each run may be saved as a session of the worktree. | resolved (note); T1 checks it (AC-14) |

story_hash: a783806edb7fe278de03f4a84b9d67951bba4e47

## Round 3

The concrete planner and the dev proxy were cut off by the weekly limit and run again on the same story.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R3-1 | delta-auditor, dev-proxy | improve | Nothing checks that an idle phase session is woken when its background command ends, which D11 and D18 rest on. | resolved (note) — T1 checks it, and stops if it fails |
| R3-2 | delta-auditor | clarify | The settings file could be written twice by two runs moved at once. | resolved (note) |
| R3-3 | scope-guardian | discuss | D17 changes behaviour but is marked a planner's call, and may be redundant with the retry. | resolved — the user had chosen it after round 1 ("… or when the subscription refuses"); D17's row now cites that answer |
| R3-4 | concrete-planner | improve | The product implement agent's edit scope does not cover the prompt files; `phase-protocols.md` states the scopes. | resolved — a false sentence: the contract, T6, T7 and AC-12 cover it |
| R3-5 | concrete-planner | improve | The verifier's re-ask after `add` refuses its answer assumes a live conversation. | resolved — a false sentence: the re-ask is a second call whose prompt carries the answer and the error (contract, T6) |
| R3-6 | concrete-planner | improve | No criterion verifies the slice audit in `split.md`. | resolved (note) |
| R3-7 | concrete-planner, dev-proxy | improve | A worktree pinned before the setting gets no deny rules until its next hand-off; an implement session never does. | resolved — a false sentence of the Design: each review call adds the missing rules (contract, Design) |
| R3-8 | dev-proxy | improve | The measure's temporary directory may leave saved sessions. | resolved (note) |

story_hash: 7fe32deaa58c4b5ceff9613dcda45d6cccf62b6a

## Round 4

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R4-1 | delta-auditor | improve | The reading assumes one `rate_limit_event` carries both windows. | resolved (note) — measured during triage: both windows, on the account whose `/usage` shows none; T1 checks again |
| R4-2 | delta-auditor, scope-guardian, concrete-planner | clarify | AC-12 leaves the probe out of the docs. | resolved — AC-12 names it, and its cost in `install.md`'s limits |
| R4-3 | delta-auditor | clarify | AC-18 sits before AC-17. | rejected — numbering only |
| R4-4 | concrete-planner | improve | The reading does not say which account it was taken on. | resolved (note) |
| R4-5 | concrete-planner | improve | The R3-8 note's fixed directory next to the marker sits in `.git/`, where Claude Code loads `CLAUDE.md`. | resolved — a false sentence of the note, corrected |
| R4-6 | concrete-planner, dev-proxy | clarify | `K` from the reading can start at 0; the scale of `utilization` is implicit. | resolved — the formula and the ×100 in D16 |
| R4-7 | concrete-planner, dev-proxy | clarify | "A few hundred tokens" for the probe is not checked. | resolved — a false sentence: measured during triage, a plain call costs 38 576 tokens; with a one-line system prompt, no tools, no MCP and no settings, 928 tokens in under 1 s; D16 gives those flags and figures |
| R4-8 | dev-proxy | improve | Runs of one call can write the reading and the marker at once. | resolved (note) |
| R4-9 | dev-proxy | improve | T1 does not check sources 2 and 3 on the account they are for. | resolved (note) |
| R4-10 | dev-proxy | clarify | "The same launcher function" could be read as the pin writer, which would re-pin the worktree. | resolved — one function that touches only `permissions.deny`, with the pin writer's guards (contract) |

story_hash: b89e027dfd245ba86a83b5bb7f50bae58ad0e42b
story_hash: 6c543e729056a202185b28874881c500af0779a3

## Round 5

Against the code after #20, #24, #25 and the other merged tasks (the branch fast-forwarded to `main`). The story had not changed since round 4: no delta auditor.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R5-1 | scope-guardian | clarify | D14 and T0 gate on "possibly one more task", which no one named. | resolved — false now: the user said to go ahead after #25's merge; D14 and T0 name #20, #24, #25 only |
| R5-2 | scope-guardian | clarify | The R4-4 note stores an account hash in the reading, which the reading's contract and AC-18 forbid. | resolved — the note contradicted the contract: removed; the limit (a reading from another account decides for up to an hour) is in Risks |
| R5-3 | concrete-planner, dev-proxy | improve | No criterion tests that `run_reviewers.py` writes the deny rules into the worktree. | resolved (note) |
| R5-4 | concrete-planner | clarify | "A failed run asks the user" can be read as replacing the verifier's `add --fallback`. | resolved — the contract separates the reviewers (ask) and the verifier (`add --fallback`, as today) |
| R5-5 | concrete-planner, dev-proxy | clarify | A local settings file that is not valid JSON: refused or ignored? | resolved (planner's call) — refused, naming the file: exit 2 for the script, a warning for the pin write (contract, AC-7, AC-9); ignoring it would run the reviews on the subscription unsaid |
| R5-6 | dev-proxy | improve | T4 builds a second fake `claude` beside the suite's `FakeClaude`. | resolved (note) |
| R5-7 | dev-proxy | improve | The "how to run the reviewers" block would be written twice, against `agent-templates.md` rule 3. | resolved (note) |
| R5-8 | dev-proxy | improve | The reviewer runs load the user's MCP servers; the 120 s net may trip. | resolved (note) — T1 measures it |
| R5-9 | dev-proxy | improve | T1 never runs a whole keyed batch (per-minute limits, 429). | resolved (note) |
| R5-10 | dev-proxy | improve | T6 leaves out the tests that read the planners' REVIEW. | resolved (note) |
| R5-11 | dev-proxy | clarify | "In the background" can be read as a shell `&`, which wakes nobody. | resolved — the contract names the Bash tool's `run_in_background`; T1's wake-up check too |
| R5-12 | dev-proxy | clarify | AC-12 asks for the account rule in two pages. | resolved — `overview.md` links to `adversarial-review.md`, "Spawning", its one home |

story_hash: d0bbe5b9173844c81eb63b1ec728b0890b2e5dcb

## Round 6

After round 5's triage and D19 (the user's request after round 5).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R6-1 | delta-auditor | improve | A plain session may not read `rules.md`, so it may not reach the section. | resolved (note) — the check of AC-19 finds out; if it fails, ask the user |
| R6-2 | delta-auditor | improve | AC-19 does not say the session runs neither the Keychain command nor the key command. | resolved (note) |
| R6-3 | delta-auditor | clarify | Which file the answer names when asked from a worktree. | resolved — AC-19: the main checkout's file, whichever checkout the session runs in |
| R6-4 | scope-guardian | improve | T0's check of #20, #24 and #25 can no longer fire. | rejected — one cheap line, and T0 still brings the branch up to date |
| R6-5 | scope-guardian | clarify | "It may write the setting's line" is not the user's. | resolved — removed: the user asked for the procedure, done by hand |
| R6-6 | concrete-planner, dev-proxy | improve | AC-19 cannot be checked where it says: the main checkout has the base's docs, the worktree's sessions are pinned. | resolved — a false sentence: AC-19 is checked in a detached checkout of the branch, with no pin |
| R6-7 | concrete-planner | clarify | `install.md`'s opening line does not name the new reason to read it. | resolved — AC-12 |
| R6-8 | dev-proxy | improve | Nobody tries the Keychain procedure as `install.md` will write it. | resolved (note) — T1 records the commands, T7 copies them |
| R6-9 | dev-proxy | discuss | Principle: Everything can be followed and decided from a phone. Setting the key up needs the Mac's Terminal. | resolved — the user accepted the breach (a one-time setup at the Mac); D19 holds the `Principle accepted:` line |

story_hash: 305308efd0ad90d5fbca3e081f398f702b7ddd11
story_hash: afd182ea1694aa3833487b513a80434df6390bd1

## Alignment check

| Question | Answer |
|---|---|
| Approach — D7: the reviewers always run through `run_reviewers.py`, key or no key (the planner's calls D8–D13, D17, D18 listed) | Script always, as planned. Added: measure one real round with no key, before and after (time, and the usage it reports), written in the story → AC-20, T1, T4 |
| [Durable] D6 — where the deny rule goes | The main checkout's `.claude/settings.local.json` too, nothing else changed in it → D6, the contract "The deny rules", Design, AC-9, AC-12's limits |
| D4 — an API outage: pause the key | Pause it for 1 hour, as planned |
| After the plan | Start the implementation right away, as planned |

D6 stays routed to `SPHarness/docs/rules.md`, whose owner is `product`, this task's target: AC-13 and T7 update it. No follow-up to offer: the story has no `Follow-ups`.

story_hash: 4dca2ed6eecc6aa028501a8d059b8913816afe24

## Check after round 6

The deny rules' contract changed at the alignment check (the main checkout too); AC-20 added.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R6-10 | delta-auditor | clarify | D19 says the session may write the setting's line, and that the user does "both steps". | resolved — the first sentence was already gone; "both steps" now named: the Keychain command and the setting's line |
| R6-11 | delta-auditor | clarify | AC-20 compares different token counts, with no margin for a single round's noise, and does not say the setting is unset. | resolved — total tokens (the sub-agent's total; a run's `usage` summed, each field written), the setting unset, a 10 % margin (planner's call) |
| R6-12 | delta-auditor | clarify | AC-20's "after" round in T4 has no prompt files before T6. | resolved — T1 saves the prompts, T4's round uses them as `prompts/<agent>.md` |
| R6-13 | delta-auditor | clarify | D6's "Why" says the main checkout's sessions are covered, without the contract's qualifier. | resolved — "once a hand-off or a review has run with the setting" |

story_hash: 2012888f348ad6b50cd889c0644291653a8a6546
