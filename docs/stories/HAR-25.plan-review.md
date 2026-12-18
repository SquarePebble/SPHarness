# HAR-25 — plan review record

## Round 1

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | clarify | D6's "one wording" for two copies can change what a reviewer does (the `[discuss]` placements, the fit auditor's "Code only", the correctness hunter's extra clause) | resolved — D6: a macro holds only the shared words; a differing clause is a parameter or stays outside |
| R1-2 | scope-guardian | clarify | D5's "four lines at most each" reads as a cap or as an order to shorten; the launch retry is 9 lines | resolved — D5: those passages stay word for word |
| R1-3 | scope-guardian | clarify | D7 and D6 disagree on the acceptance auditor and the regression-proof reviewer | resolved — D7 rewritten: those two and the edge-case hunter keep their text but for D6's macros |
| R1-4 | scope-guardian | improve | "Do not re-litigate the design", in four reviewers, is missing from D6 | resolved — added to D6, the fit auditor's altitude sentence outside |
| R1-5 | concrete-planner | improve | `test_the_method_page_is_code_for_the_reviewers` counts the `method.md` exception on the page that D3 summarises; no task updates it | resolved — D8, AC-4 and task 5 name it, and what it pins after |
| R1-6 | concrete-planner | improve | AC-2 checks nothing for "setup no longer holds the moved steps" | resolved — AC-2: "More than 4 answers" and "reopen a blocker first" absent |
| R1-7 | concrete-planner | clarify | D7 against D6 on the acceptance auditor and regression-proof | resolved — as R1-3 |
| R1-8 | concrete-planner | clarify | The `[discuss]` placements differ; one parameter would move a tag | resolved — D6: placement and reason are parameters |
| R1-9 | concrete-planner | clarify | D5's reading of setup's other exits | resolved — as R1-2 |
| R1-10 | dev-proxy | improve | The same method-page test breaks under D6 and D3 | resolved — as R1-5; D8 says the per-reviewer counts stay |
| R1-11 | dev-proxy | improve | "The finding verifier grades" is cited by `phase-protocols.md` and the page's own "Code reviewers" for the `needs_user`/`settled` rules, which the summary could drop | resolved — D3, Contracts and AC-5 keep those sentences |
| R1-12 | dev-proxy | improve | `issue-links.md`'s bullet already says how the answers are asked, and its opening misses the case | resolved — Contracts Changed: the bullet names the section, the opening names the case |
| R1-13 | dev-proxy | improve | `short_map()`'s comment and the AC-3 test's name rest on "read at the start" | resolved — task 3 |
| R1-14 | dev-proxy | clarify | D5's "four lines at most" | resolved — as R1-2 |
| R1-15 | dev-proxy | clarify | The `[discuss]` placement and the fit auditor's fixed cases | resolved — as R1-8 and R1-1 |
| R1-16 | dev-proxy | clarify | Hypothetical: the new section says "step 4" from a static page | rejected — hypothetical (the wording "setup's step 4" was still written into the Contracts, at no cost) |

story_hash: 5e57d0a042e97076719417bdcc2c5b3ebd5bc8d8

## Alignment check

| Question | Answer |
|---|---|
| The approach: how far the slice trims the remaining agents (map, setup and the review page only; plus the reviewers' shared blocks as macros; plus deeper cuts in the verifier) | Plus the shared macros — the story's choice. The planner's calls D4 to D9 were listed; none reopened. |

No durable decision, no change of the user's surface, no follow-up.

story_hash: 5e57d0a042e97076719417bdcc2c5b3ebd5bc8d8
