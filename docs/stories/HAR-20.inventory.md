# HAR-20 — inventory of the rendered agents

Measured with the renderer: `build_render_context` bound to issue 20 with the labels of
each lane, then `render_all` on this worktree, its settings and pages; a line is a line of
the rendered file, a word a run of non-blank characters. "Base" is the commit the
branch starts from, "after" this slice.

## Lines and words, by lane

Each cell is `lines / words`, base → after.

| Agent | feature-product | feature-factory | bug-product | bug-factory |
|---|---|---|---|---|
| `sph-create-plan` | 638 / 5694 → **611 / 5450** | 623 / 5559 → **596 / 5315** | 621 / 5514 → **594 / 5270** | 605 / 5374 → **578 / 5130** |
| `sph-diag-fix-minimalist` | 108 / 761 | 108 / 761 | 108 / 761 | 108 / 761 |
| `sph-diag-root-cause-skeptic` | 88 / 583 | 88 / 583 | 88 / 583 | 88 / 583 |
| `sph-diagnose-task` | 699 / 6197 → **672 / 5953** | 687 / 6096 → **660 / 5852** | 695 / 6167 → **668 / 5923** | 687 / 6096 → **660 / 5852** |
| `sph-finish-task` | 155 / 1286 | 155 / 1286 | 155 / 1286 | 155 / 1286 |
| `sph-implement-setup-task` | 531 / 4247 | 531 / 4247 | 528 / 4222 | 527 / 4217 |
| `sph-implement-task` | 538 / 4305 | 538 / 4305 | 535 / 4280 | 534 / 4275 |
| `sph-plan-concrete-planner` | 107 / 736 | 129 / 937 | 107 / 736 | 129 / 937 |
| `sph-plan-delta-auditor` | 90 / 601 | 90 / 601 | 90 / 601 | 90 / 601 |
| `sph-plan-dev-proxy` | 124 / 892 | 124 / 892 | 124 / 892 | 124 / 892 |
| `sph-plan-scope-guardian` | 101 / 731 | 101 / 731 | 101 / 731 | 101 / 731 |
| `sph-plan-slice-auditor` | 108 / 811 | 108 / 811 | 108 / 811 | 108 / 811 |
| `sph-release` | 109 / 918 | 109 / 918 | 109 / 918 | 109 / 918 |
| `sph-review-acceptance-auditor` | 111 / 777 | 111 / 777 | 111 / 777 | 111 / 777 |
| `sph-review-correctness-hunter` | 213 / 1832 | 213 / 1832 | 213 / 1832 | 213 / 1832 |
| `sph-review-edge-case-hunter` | 100 / 612 | 100 / 612 | 100 / 612 | 100 / 612 |
| `sph-review-finding-verifier` | 330 / 3225 | 330 / 3225 | 330 / 3225 | 330 / 3225 |
| `sph-review-fit-auditor` | 247 / 2121 | 247 / 2121 | 247 / 2121 | 247 / 2121 |
| `sph-review-regression-proof` | 108 / 738 | 108 / 738 | 108 / 738 | 108 / 738 |
| `sph-setup-task` | 216 / 1705 | 216 / 1705 | 216 / 1705 | 216 / 1705 |

Only the two planners change: 27 lines and about 245 words fewer in each lane. Every
agent stays well under its tripwire (1,000 lines for a phase agent, 500 for a
sub-agent): the largest phase agent is `sph-diagnose-task` (672), the largest
sub-agent `sph-review-finding-verifier` (330).

## Passages

| Passage (template, heading) | Fate | Where it lives now |
|---|---|---|
| `principle_rule()`, rendered in `_planner.md.j2` ("Your own calls") | moved (D7) | `SPHarness/docs/rules.md`, "Sources of truth", linked from "Your own calls" and from TRIAGE's `Principle:` exception; the macro stays in the reviewers and the verifier |
| The skip of a review at "finalize" (`_planner.md.j2`, "A story no round has read"): its `Decisions` row and its `## Review skipped` section | moved | `SPHarness/docs/planner-issues.md`, "Finalize before a review", named with its case |
| The `Decisions` row's definition (`sph-create-plan.md.j2`, "The story"; `sph-diagnose-task.md.j2`, "The story") | said twice | one macro, `decisions_row()` of `_macros.md.j2` |
| The reference map (`_base.md.j2`, "Reference map"), in the planners | shortened (D9) | the planners' map names `SPHarness/docs/rules.md`, whose on-demand table lists the pages, and `docs/stories/` (and `docs/product/index.md` when it exists); the other phase agents keep the whole map |
| The planners' loop restated in `SPHarness/docs/adversarial-review.md`, "What the planner does with the findings" | said twice | the procedure in `_planner.md.j2`; the page summarises it for people and names the template (D10) |
| **Durable decisions** (`_planner.md.j2`) | stays (D13) | — |
| The hand-off's failure (`handoff()` of `_macros.md.j2`) | stays (D14) | — |
| `finish_offer("cleanup")` (`sph-diagnose-task`) | stays (D8) | — |
| Links unknown or open blockers; a change sent while a review runs (`_planner.md.j2`) | stay (D6) | — |

The planners also gain the rule of the user's surface (D15): about 10 lines, in
"Your own calls", TRIAGE and the alignment check, with its full text in
`SPHarness/docs/rules.md`, "Asking the user".
