# HAR-25 — inventory of the rendered agents

Measured as HAR-20's and HAR-24's: `build_render_context` bound to issue 25 with the
labels of each lane (and `base:main`, a one-letter title), then `render_all` on the
worktree, its settings and pages; a line is a line of the rendered file, a word a run of
non-blank characters. "Base" is the commit the branch starts from, "after" this slice.

## Lines and words, by lane

Each cell is `lines / words`, base → after.

| Agent | feature-product | feature-factory | bug-product | bug-factory |
|---|---|---|---|---|
| `sph-create-plan` | 614 / 5498 | 599 / 5363 | 595 / 5281 | 579 / 5141 |
| `sph-diag-fix-minimalist` | 108 / 761 | 108 / 761 | 108 / 761 | 108 / 761 |
| `sph-diag-root-cause-skeptic` | 88 / 583 | 88 / 583 | 88 / 583 | 88 / 583 |
| `sph-diagnose-task` | 658 / 5853 | 646 / 5752 | 654 / 5823 | 646 / 5752 |
| `sph-finish-task` | 155 / 1285 → **137 / 1159** | 155 / 1285 → **137 / 1159** | 155 / 1285 → **137 / 1159** | 155 / 1285 → **137 / 1159** |
| `sph-implement-setup-task` | 464 / 3696 | 464 / 3696 | 461 / 3671 | 460 / 3666 |
| `sph-implement-task` | 469 / 3728 | 469 / 3728 | 469 / 3728 | 468 / 3723 |
| `sph-plan-concrete-planner` | 107 / 736 | 129 / 937 | 107 / 736 | 129 / 937 |
| `sph-plan-delta-auditor` | 90 / 601 | 90 / 601 | 90 / 601 | 90 / 601 |
| `sph-plan-dev-proxy` | 124 / 892 | 124 / 892 | 124 / 892 | 124 / 892 |
| `sph-plan-scope-guardian` | 101 / 731 | 101 / 731 | 101 / 731 | 101 / 731 |
| `sph-plan-slice-auditor` | 108 / 811 | 108 / 811 | 108 / 811 | 108 / 811 |
| `sph-release` | 109 / 917 → **91 / 791** | 109 / 917 → **91 / 791** | 109 / 917 → **91 / 791** | 109 / 917 → **91 / 791** |
| `sph-review-acceptance-auditor` | 111 / 777 → **107 / 778** | 111 / 777 → **107 / 778** | 111 / 777 → **107 / 778** | 111 / 777 → **107 / 778** |
| `sph-review-correctness-hunter` | 213 / 1832 → **209 / 1832** | 213 / 1832 → **209 / 1832** | 213 / 1832 → **209 / 1832** | 213 / 1832 → **209 / 1832** |
| `sph-review-edge-case-hunter` | 100 / 612 → **95 / 616** | 100 / 612 → **95 / 616** | 100 / 612 → **95 / 616** | 100 / 612 → **95 / 616** |
| `sph-review-finding-verifier` | 330 / 3225 | 330 / 3225 | 330 / 3225 | 330 / 3225 |
| `sph-review-fit-auditor` | 247 / 2121 → **243 / 2121** | 247 / 2121 → **243 / 2121** | 247 / 2121 → **243 / 2121** | 247 / 2121 → **243 / 2121** |
| `sph-review-regression-proof` | 108 / 738 → **106 / 738** | 108 / 738 → **106 / 738** | 108 / 738 → **106 / 738** | 108 / 738 → **106 / 738** |
| `sph-setup-task` | 216 / 1704 → **188 / 1467** | 216 / 1704 → **188 / 1467** | 216 / 1704 → **188 / 1467** | 216 / 1704 → **188 / 1467** |
| `sph-update-harness` | 234 / 1807 → **216 / 1681** | 234 / 1807 → **216 / 1681** | 234 / 1807 → **216 / 1681** | 234 / 1807 → **216 / 1681** |

The four phase agents that kept the whole map lose 18 lines and 126 words each (D2);
setup loses 10 lines and 111 words more (D4). The code reviewers keep their words: a
macro said once in the templates renders the same text in each, and the few lines they
lose are only the macros' longer lines. The edge-case hunter gains 4 words and the
acceptance auditor 1, the shared "Do not re-litigate the design." in place of their
own wording of it (D6). Every agent stays well under its tripwire (1,000 lines for a
phase agent, 500 for a sub-agent): the largest phase agent is `sph-diagnose-task`
(658), the largest sub-agent `sph-review-finding-verifier` (330).

## Passages

Sizes are lines of the rendered agent, `feature-product` lane, base.

| Passage (template, heading) | Lines | Fate | Where it lives now |
|---|---|---|---|
| Whole reference map (`_base.md.j2`), in setup, finish, release and the move of the harness | 22 | goes (D2) | `short_map()` of `_macros.md.j2`, rendered by `_base.md.j2` for every phase agent (3 lines); the overrides of the block in `_planner.md.j2` and `_implement.md.j2` go |
| Setup's "Exit 3 with `answers`" (`sph-setup-task.md.j2`, step 4) | 12 | moved (D4) | `SPHarness/docs/issue-links.md`, "A setup stopped by a blocker"; a pointer of 2 lines that opens on its case |
| Setup's retry of a failed launch | 14 | stays (D5) | — |
| Setup's other exits (no `answers`, exit 2, exit 1, any other failure) | 18 | stay (D5) | — |
| Finish's statuses and "Merge anyway" (`sph-finish-task.md.j2`) | — | stay (D5) | — |
| Release's steps (`sph-release.md.j2`) | — | stay (D5) | — |
| The move's hand-off (`sph-update-harness.md.j2`) | — | stays (D5) | — |
| What counts as agent text (fit auditor, correctness hunter twice, edge-case hunter) | 3–6 each | said once (D6) | `agent_text_files()`; the correctness hunter's second copy with `changed=true` |
| What counts as code (fit auditor, correctness hunter) | 3 each | said once (D6) | `code_files()`; the edge-case hunter renders the list alone |
| The story read for intent only (fit auditor, correctness hunter) | 5–6 each | said once (D6) | `story_for_intent()`; the correctness hunter's "another reviewer's job" stays in its template |
| "Report what you half believe" (fit auditor, correctness hunter) | 4 each | said once (D6) | `half_believe(line)`, the line each reviewer writes as its parameter |
| "One mistake, one finding" (fit auditor, correctness hunter) | 2 each | said once (D6) | `one_mistake()` |
| The `[discuss]` paragraph (all five reviewers) | 3–6 each | said once (D6) | `discuss_tag(place, reason, keep)`: the placement and the reason are parameters; the fit auditor's fixed cases render with no "Keep it in its severity section" (`keep=false`) |
| "Do not re-litigate the design" (fit auditor, correctness hunter, edge-case hunter, acceptance auditor) | 2–4 each | said once (D6) | `no_relitigation(then)`: the correctness hunter's sentence by default, the fit auditor's altitude sentence and the acceptance auditor's "Just verify" as parameters |
| The exclusion of what the quality gate reports (fit auditor, correctness hunter) | 2–3 each | said once (D6) | `gate_reports()`, the end of each reviewer's own sentence |
| The finding verifier, the plan and diagnosis reviewers | — | stay (D7) | — |
| The acceptance auditor, the regression-proof reviewer, the edge-case hunter, outside D6's macros | — | stay (D7) | — |
| `SPHarness/docs/adversarial-review.md`, "Code reviewers" (page lines) | 84 → 66 | summarised (D3) | each reviewer's template, named; the brief, the diffs and "The PR body is not evidence" stay |
| `SPHarness/docs/adversarial-review.md`, "The finding verifier grades" (page lines) | 80 → 65 | summarised (D3) | `sph-review-finding-verifier.md.j2`, named; what `add` enforces and refuses, the source of a merged entry and the unverified round stay, and the sentences the loop's pages cite |
