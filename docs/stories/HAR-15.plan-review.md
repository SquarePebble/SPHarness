# HAR-15 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | dev-proxy | critical | The check takes this repository's own pages for the harness's where the checkout is itself named `SPHarness`, as in CI. | resolved: Design says what a harness is; a case in AC-5 |
| R1-2 | concrete-planner | critical | `test_verify.py` uses `CODE_DOC_TESTS`, which the plan removes, and no task holds it (dev-proxy and scope-guardian too). | resolved: the list stays (R1-3) |
| R1-3 | scope-guardian | redesign | The `docs/product/` half of D6 widens the selection of a code doc, and nobody asked for it. | resolved: removed; `CODE_DOC_TESTS` and its guard stay |
| R1-4 | scope-guardian | discuss | What a factory file outside `SPHarness/` selects is a contract change that the issue does not name: every such file, the synced copies only, or as today. | resolved: the user, every such file (D6) |
| R1-5 | concrete-planner | improve | The table of rewritten tests omits two tests of `test_harness_select.py` (dev-proxy and scope-guardian too). | resolved: both added |
| R1-6 | concrete-planner | improve | A test that lists a directory is no reader for the check: `test_models.py` would miss an added lane page or template. | resolved: listed by hand; the limit is in Design |
| R1-7 | dev-proxy | improve | D6 breaks `test_chain.py`, and "marked" is undefined (concrete-planner too). | resolved: C-2 defines it; the file is in task 1 and in the table |
| R1-8 | scope-guardian | improve | No criterion covers a workflow changed with its copy, the real case. | resolved: AC-4 |
| R1-9 | dev-proxy | improve | The plan does not say how the verdict finds the test's module; the two obvious ways fail. | resolved: `Notes` |
| R1-10 | dev-proxy | improve | A second passage of `quality-gate.md` becomes false. | resolved: Design, AC-8 |
| R1-11 | dev-proxy | improve | Reading the mark would copy the guard's parser. | resolved: moved to `gate_helpers.py`, task 1 |
| R1-12 | concrete-planner | clarify | C-3 does not say what a deleted page does. | resolved: the path alone decides |
| R1-13 | scope-guardian | clarify | D3 and D9 disagree on what the user's "simplest form" covered. | resolved: it covered the whole check; D3 says why its form is the simplest that meets D2, `Risks` its cost and the cheaper way |
| R1-14 | dev-proxy | clarify | How a child process knows the list's places. | resolved: it does not; the conftest filters |
| R1-15 | dev-proxy | clarify | How a copy is told from a read. | resolved: Design |
| R1-16 | dev-proxy | clarify | Three tests undo `monkeypatch` midway, which would stop the recording. | resolved: `Notes` |
| R1-17 | dev-proxy | clarify | With the conftest importing `harness_select`, a change of that file selects every test. | resolved: accepted, `Notes` says it |

story_hash: 88b921e3b582cb0e9614ed6c5899af764cd2d281

## Check after round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| — | delta-auditor | — | No findings; R1-1, R1-2 and R1-3 are resolved. | — |

story_hash: 88b921e3b582cb0e9614ed6c5899af764cd2d281

## Alignment check

| Question | Answer |
|---|---|
| When a forgotten reader shows: only in CI, or at the test's first run (with the cost, and the planner's calls D3, D4, D5, D7, D9 to reopen) | At the test's first run: matches the story. No call reopened. |
| A task that changes a page and a widely used script still runs everything: keep the limit, a follow-up, or widen this task | Keep the limit: matches the story; no follow-up. |

story_hash: 88b921e3b582cb0e9614ed6c5899af764cd2d281
