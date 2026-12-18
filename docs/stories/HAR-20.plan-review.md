# HAR-20 — plan review record

## Round 1

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`,
`sph-plan-slice-auditor` (the `Split` section appeared).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | discuss | D9 shortened the implement agents' map in slice 1, across the slice boundary the user set (D4). | resolved — the user's choice: D4 puts the implement agents in slice 2; only the planners' map is shortened now, and slice 2's brief takes theirs. |
| R1-2 | scope-guardian | discuss | D5 removes `planner-issues.md` (a rename) on a planner's call; keeping the page and adding the sections is cheaper. | resolved — (planner's call) the page keeps its name and gains the sections (D5). |
| R1-3 | scope-guardian | clarify | AC-3's "no file names it" fails on this task's own story and inventory. | resolved — no rename, so AC-3 no longer says it. |
| R1-4 | slice-auditor | clarify | Slice 3's brief does not say whether the plan and diagnosis reviewers are in it. | resolved — the brief is retitled "every other agent" and names them. |
| R1-5 | slice-auditor | clarify | Slice 2's brief does not say what slice 1 did to the implement agents' map. | resolved — the brief says the planners' map was shortened and slice 2 shortens theirs. |
| R1-6 | slice-auditor | discuss | Slice 1 is not the smallest perimeter: the rules and the tripwire alone would ship. | resolved — the user's choice: D4 takes the rules, the tripwire and the planners first. |
| R1-7 | concrete-planner | critical | Moving the durable decisions' doc list to a page loses the render-time condition on `docs/product/architecture.md`, against "A missing optional page is never named to an agent", and fails `test_render_agents.py`. | resolved — D13: the passage stays in the prompt; only the restatement of `rules.md` becomes a link; rule 2 says a passage that names an optional page never moves. |
| R1-8 | concrete-planner | improve | `test_a_failed_launch_at_the_hand_off_follows_the_error_rule` pins the hand-off's failure and is named nowhere. | resolved — named in AC-5 and Task 5. |
| R1-9 | concrete-planner | improve | Task 6 misses `test_the_docs_say_any_question_can_be_explained`, and `test_the_docs_state_the_automatic_steps` also pins other pages. | resolved — AC-8 keeps the sentence; Task 6 names each test and trims the second one. |
| R1-10 | concrete-planner | improve | AC-7's test does not check `ask_format()`. | resolved — added to its fragments. |
| R1-11 | concrete-planner | improve | The planned "A durable decision" section restates `rules.md`, "Doc maintenance", against the story's own rule 3. | resolved — D13: a link to `rules.md`, no section. |
| R1-12 | concrete-planner | improve | The tripwire leaves out the renders with missing labels that the cap covered. | resolved — over `_EVERY_LANE_LABELS` and no labels (D2, Contracts). |
| R1-13 | concrete-planner | clarify | AC-6's "unchanged" map conflicts with the renamed page. | resolved — no rename. |
| R1-14 | concrete-planner | clarify | AC-3's check: the templates name the page as a code path, which the named tests do not read. | resolved — no rename. |
| R1-15 | concrete-planner | clarify | The AC-4 test is written before the pointers it checks exist. | resolved — moved to Task 5. |
| R1-16 | dev-proxy | critical | Same as R1-7 (the optional architecture page in the durable route). | resolved — as R1-7. |
| R1-17 | dev-proxy | improve | Same as R1-11. | resolved — as R1-11. |
| R1-18 | dev-proxy | improve | "The hand-off fails" makes a second home beside `harness.md`, "The launch", which setup shares. | resolved — D14: the retry goes to `harness.md`; slice 3's brief points setup there. |
| R1-19 | dev-proxy | improve | Task 6 and AC-5 leave out tests that pin moved or summarised passages. | resolved — as R1-8 and R1-9. |
| R1-20 | dev-proxy | clarify | The durable route branches at render time (known or unknown target, diagnosis). | resolved — the passage stays in the prompt with its branches (D13). |
| R1-21 | dev-proxy | clarify | The TRIAGE exception points to "**A breach of a principle.**", which leaves with `principle_rule()`. | resolved — the Design says the link to `rules.md` replaces it. |
| R1-22 | dev-proxy | clarify | Same as R1-13. | resolved — no rename. |
| R1-23 | dev-proxy | clarify | D10 and AC-8 disagree, and the story hash would lose its only page for people. | resolved — D10 says "in full"; AC-8 keeps a sentence on the story hash. |
| R1-24 | dev-proxy | clarify | `ask_format()` is not rendered in every phase agent. | resolved — the Contracts and AC-7 say where each macro is rendered. |

Counts: 24 accepted, 0 rejected, 0 deferred.

split_hash: 5e362019af2d
story_hash: 7629c65f78dcdc46baf293f1036436965867069b

## Round 2

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`,
`sph-plan-delta-auditor` (the `Split` section unchanged since round 1: no slice
auditor). The story changed since round 1 by its corrections and by the maintainer's
rule of the user's surface (D15, D16), added after round 1. The delta auditor found all
24 findings of round 1 resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | delta-auditor | clarify | "Out of scope" still says no phase changes what it does, against D15; the Split row of slice 1 omits the rule. | resolved — a false sentence, corrected: "but for D15"; the row names the rule. |
| R2-2 | delta-auditor | clarify | The second part of the user's surface ("local files") is too loose for a planner to apply. | resolved — AC-11: a file or setting the user opens or edits by hand, and one example of what is not the surface. |
| R2-3 | delta-auditor | clarify | AC-8 states the surface rule a second time in `adversarial-review.md`. | resolved — AC-8: one clause linked to `rules.md`, no restatement. |
| R2-4 | scope-guardian | redesign | Moving the hand-off's retry check to `harness.md` breaks the plan's own D6: the pointer is as long as the passage, and it adds a read where a second session could start. | resolved — D14: the passage stays in `handoff()`; the `harness.md` entry, its parts of AC-4, AC-5 and Task 4, and slice 3's line are gone. |
| R2-5 | scope-guardian | improve | No test checks the links that replace the rules leaving the planners (D7). | resolved (note) |
| R2-6 | scope-guardian | clarify | Same as R2-3. | resolved — as R2-3. |
| R2-7 | scope-guardian | discuss | Two writing rules come from planner's calls and would bind slices 2 and 3: a passage moves only when its pointer is clearly shorter (D6); a page that describes a prompt's procedure summarises it and names the template (D10). | resolved — the user: write both in the page (D6, D10 rewritten as the user's choices). |
| R2-8 | concrete-planner | critical | D13 links away sentences that two tests pin, while AC-5 says they stay unchanged. | resolved — D13: **Durable decisions** stays whole. |
| R2-9 | concrete-planner | clarify | AC-5 lists `test_a_story_no_round_has_read_is_reviewed_by_itself`, which pins a passage that does not move. | resolved — removed from the list. |
| R2-10 | dev-proxy | improve | Same as R2-4. | resolved — as R2-4. |
| R2-11 | dev-proxy | improve | After a compaction, "the user's surface" has no meaning in the prompt. | resolved (note) |
| R2-12 | dev-proxy | improve | AC-6 drops the map's line of `rules.md`, the planners' one way to the on-demand table after a compaction. | resolved — AC-6 contradicted D9's own reason; it keeps that line. |
| R2-13 | dev-proxy | clarify | Same as R2-8. | resolved — as R2-8. |
| R2-14 | dev-proxy | clarify | Same as R2-9. | resolved — as R2-9. |
| R2-15 | dev-proxy | clarify | "No second confirmation" is in neither macro: a brief "Asking the user" would drop it. | resolved — Contracts: what neither macro holds stays in `rules.md` in full. |
| R2-16 | dev-proxy | clarify | AC-3's tests check neither the page's new opening nor the table's row. | resolved — a manual check added. |
| R2-17 | dev-proxy | clarify | The line left for "A story no round has read" must keep "starts REVIEW by itself": the Design moved it. | resolved — the Design row moved a rule out of the prompt, against "every rule keeps its effect"; corrected: only the skip's procedure moves. |

Counts: 17 accepted, 0 rejected, 0 deferred.

split_hash: f6e3e7d91ea5
story_hash: ebb6d19c05b6bf38d3fb4697dfb2dc6a934e3985

## Check after round 2

The delta auditor alone, on the diff since round 2: R2-8 and R2-4 resolved, no new
finding.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|

story_hash: ebb6d19c05b6bf38d3fb4697dfb2dc6a934e3985

## Alignment check

| Question | Answer | Outcome |
|---|---|---|
| How deep the planners' pass goes (only what is rare and longer than its pointer, about 10%; or also the occasional steps, about 25%). The planner's calls listed: D5, D7, D8, D11, D12, D13, D14, D16. | Rare and long only. | Matches the story; no call reopened. |
| D2: a prompt over its limit fails the gate, or only warns. | The gate fails. | Matches the story. |
| D15: who applies the rule of the user's surface. | The planners now, the implement agents in slice 2. | Differs from the story (planners only): D17 added; slice 2's brief applies the rule in the implement agents. |

No durable decision: every rule this story adds is written by its own tasks (D1, D3,
D15) or by slice 2's brief (D17).

split_hash: b251105e1c8f
story_hash: 22c17765c4df2102e37998ad885027e3c3708017
story_hash: c56239b25a59a723170007ba79fa83f6edb69202
