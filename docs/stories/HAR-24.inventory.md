# HAR-24 — inventory of the rendered agents

Measured as HAR-20's: `build_render_context` bound to issue 24 with the labels of each
lane (and `base:main`, a one-letter title), then `render_all` on the worktree, its
settings and pages; a line is a line of the rendered file, a word a run of non-blank
characters. "Base" is the commit the branch starts from (a word or so differs from
HAR-20's "after" columns: the title), "after" this slice.

## Lines and words, by lane

Each cell is `lines / words`, base → after.

| Agent | feature-product | feature-factory | bug-product | bug-factory |
|---|---|---|---|---|
| `sph-create-plan` | 612 / 5461 → **614 / 5498** | 597 / 5326 → **599 / 5363** | 595 / 5281 | 579 / 5141 |
| `sph-diag-fix-minimalist` | 108 / 761 | 108 / 761 | 108 / 761 | 108 / 761 |
| `sph-diag-root-cause-skeptic` | 88 / 583 | 88 / 583 | 88 / 583 | 88 / 583 |
| `sph-diagnose-task` | 673 / 5964 → **658 / 5853** | 661 / 5863 → **646 / 5752** | 669 / 5934 → **654 / 5823** | 661 / 5863 → **646 / 5752** |
| `sph-finish-task` | 155 / 1285 | 155 / 1285 | 155 / 1285 | 155 / 1285 |
| `sph-implement-setup-task` | 531 / 4246 → **464 / 3696** | 531 / 4246 → **464 / 3696** | 528 / 4221 → **461 / 3671** | 527 / 4216 → **460 / 3666** |
| `sph-implement-task` | 538 / 4304 → **469 / 3728** | 538 / 4304 → **469 / 3728** | 535 / 4279 → **469 / 3728** | 534 / 4274 → **468 / 3723** |
| `sph-plan-concrete-planner` | 107 / 736 | 129 / 937 | 107 / 736 | 129 / 937 |
| `sph-plan-delta-auditor` | 90 / 601 | 90 / 601 | 90 / 601 | 90 / 601 |
| `sph-plan-dev-proxy` | 124 / 892 | 124 / 892 | 124 / 892 | 124 / 892 |
| `sph-plan-scope-guardian` | 101 / 731 | 101 / 731 | 101 / 731 | 101 / 731 |
| `sph-plan-slice-auditor` | 108 / 811 | 108 / 811 | 108 / 811 | 108 / 811 |
| `sph-release` | 109 / 917 | 109 / 917 | 109 / 917 | 109 / 917 |
| `sph-review-acceptance-auditor` | 111 / 777 | 111 / 777 | 111 / 777 | 111 / 777 |
| `sph-review-correctness-hunter` | 213 / 1832 | 213 / 1832 | 213 / 1832 | 213 / 1832 |
| `sph-review-edge-case-hunter` | 100 / 612 | 100 / 612 | 100 / 612 | 100 / 612 |
| `sph-review-finding-verifier` | 330 / 3225 | 330 / 3225 | 330 / 3225 | 330 / 3225 |
| `sph-review-fit-auditor` | 247 / 2121 | 247 / 2121 | 247 / 2121 | 247 / 2121 |
| `sph-review-regression-proof` | 108 / 738 | 108 / 738 | 108 / 738 | 108 / 738 |
| `sph-setup-task` | 216 / 1704 | 216 / 1704 | 216 / 1704 | 216 / 1704 |
| `sph-update-harness` (merged from the base branch during the review) | — → **234 / 1807** | — → **234 / 1807** | — → **234 / 1807** | — → **234 / 1807** |

The implement agents lose 66 to 69 lines and 550 to 575 words in each lane, after
gaining the rule of the user's surface (D9, 11 lines); the diagnosis loses 15 lines
(its finish offer); `sph-create-plan` gains D10's clause where it can split. `sph-update-harness`, merged from the base branch during the review, renders the same slimmed finish offer: its own `blocked` answer, the page for `question`. Every
agent stays well under its tripwire (1,000 lines for a phase agent, 500 for a
sub-agent): the largest phase agent is `sph-diagnose-task` (658), the largest
sub-agent `sph-review-finding-verifier` (330).

## Passages

Sizes are lines of the rendered `sph-implement-task`, `feature-product` lane.

| Passage (template, heading) | Lines | Fate | Where it lives now |
|---|---|---|---|
| Action `done`, steps 1–3: sort, drafts and question, record (`review_loop()`) | 41 | moved (D3) | `SPHarness/docs/implement-cases.md`, "Offering the follow-ups"; the action's opening, its `followups` call and `finish` stay, the pointer (3 lines) between them, its case `candidates` or `malformed` |
| "On the user's request", the change of a settled finding (`review_loop()`) | 6 | moved (D4) | `implement-cases.md`, "Changing a settled finding"; a pointer of 2 lines |
| Finish answers `blocked` and `question` (`finish_offer()`) | 7 | moved (D5) | `implement-cases.md`, "A finish that is blocked or asks"; a pointer of 2 lines, in the implement agents and the diagnosis |
| The spawn prompt's instructions (`finish_offer()`) | 9 | said twice (D2) | `sph-finish-task.md.j2`, "Run as a sub-agent" (and "The loop" for the run's timeout); the prompt is `Run the finish of this task: <command>` |
| `fix-then-finish` (`review_loop()`, action `fix-then-review`) | 3 | rendered only where it applies (D7) | `sph-implement-setup-task` alone |
| The `bug-product` options sentence (`review_loop()`, action `triage`) | 3 | rendered only where it applies (D7) | `sph-implement-task`, in a render whose kind is not `feature` |
| Reference map (`_base.md.j2`) | 22 | shortened (D8) | the macro `short_map()` of `_macros.md.j2`, for the planners and the implement agents (3 lines); setup, finish and release keep the whole map |
| The `Principle:`, `Pre-existing:`, `Altitude:` options (`review_loop()`) | 9 | stay (D6) | — |
| Finish answers `done` and `error` (`finish_offer()`) | 10 | stay (D5) | — |
| `_implement.md.j2`: the factory edit scope's story that needs product code | 4 | stays (D13) | — |
| `_implement.md.j2`: the line that no real use reaches | 3 | stays (D13) | — |
| `_implement.md.j2`: the `Split` paragraph (already a pointer) | 5 | stays (D13) | — |
| `_implement.md.j2`: step 6's report of the `settled` of `finish` | 5 | stays (D13) | — |
| `SPHarness/docs/adversarial-review.md`, "The code-review loop" and "Triage buckets" (the three kinds' options) | — | said twice (D11) | the procedure in `review_loop()` and `implement-cases.md`; the page summarises it and names both |
