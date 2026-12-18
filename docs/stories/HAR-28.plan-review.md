# HAR-28 — Plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete-planner | improve | The manual check of AC-3 runs only after the fix: it never shows the bug (the unchanged tests passing on a broken trial), which the rule "a bug fix starts with a test that reproduces the bug" asks for. | resolved — AC-3 and the tasks run each sabotage first on the unchanged tests (they pass), then on the fixed ones (they fail); D2 says how this meets the rule. |
| R1-2 | concrete-planner | clarify | The Design does not say the other assertions keep their place; AC-3's expected message relies on the exit-code checks staying before the one on the process. | resolved — the Design says every assertion keeps its place. |

Scope-guardian: no findings.

story_hash: 7ce93afc6f481c6d2396b915e34e9a4a391ca755

## Alignment check

| Question | Answer |
|---|---|
| Approach: fix the two tests in place, as the release test does, rather than a shared helper for the three tests | Fix in place — matches the story. |

Planner's call listed, not reopened: D2.

story_hash: 7ce93afc6f481c6d2396b915e34e9a4a391ca755
