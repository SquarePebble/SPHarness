# HAR-4 — plan review

## Round 1

Reviewers: `sph-plan-concrete-planner`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | discuss | D6 rewrites the setup's lane wording for every project under a planner's call; lines 51 and 78 of the setup template still tie "harness" to `factory`. | resolved — the user chose to reword everywhere, by paths, the three places included (D6) |
| R1-2 | scope-guardian | discuss | D1 does not weigh the zero-code form (listing each path below `SPHarness/` under `shipped`, which the rule allows today). | resolved — added to D1's rejected alternatives with its costs (no change of behaviour, scope or contract) |
| R1-3 | concrete-planner | clarify | Design 1 does not say where the `shipped` exception is checked; a signature change breaks the `paths` stub of `SPHarness/tests/conftest.py`, in no task. | resolved — Design 1 says where the check lives; `conftest.py` joins Task 1 |
| R1-4 | concrete-planner | clarify | AC-2 promises the existing `test_targets.py` cases pass unchanged, but the refusal test's `SPHarness` cases change under AC-3. | resolved — AC-2 names the classification tests; Task 1 says which refusal cases move |
| R1-5 | concrete-planner | improve | D6's new wording ("what builds or operates the pipeline") still reads as `SPHarness/` here; describe `factory` by its paths, as `product` is. | resolved — with R1-1 (D6) |
| R1-6 | concrete-planner | improve | The product implement agent is told that the gate covers every changed product line; here the pre-commit run measures none — `docs/project/rules.md` "The quality gate" should say how the product's coverage is held here. | resolved — Design 7 and AC-9 |
| R1-7 | concrete-planner | improve | `SPHarness/docs/rules.md` "Lanes" says the harness completes the setting with its own places, with no exception. | resolved — Design 7 and AC-9 add a pointer to `settings.md` |
| R1-8 | concrete-planner | discuss | The shared issue forms (`SPHarness/install/issue-forms/*-factory.yml`) call `factory` "the development pipeline (its agents, scripts, checks and workflows)": here a harness bug filed by form still lands in `target:factory`. | resolved — the user chose to reword the originals and this repository's copies; existing projects keep theirs (D8) |

Counts: 8 findings — 8 accepted (3 by the user's answers), 0 rejected, 0 deferred. No `critical` nor `redesign`: no check is due, and no `Contracts` entry changed.

## Alignment check

| Question | Answer |
|---|---|
| How a project says it (D1; planner's calls D2, D4, D5, D7 listed, none reopened) | `SPHarness/` listed under `shipped` — as the story |
| What counts as product here | all of `SPHarness/`, the prompts included — as the story; `docs/project/rules.md` "Lanes" also names the diagnosis's fallback for a prompt bug |
| How this task and #2 meet | merge in any order — as the story (D3) |
| The coverage of product tasks here | write down the CI floor in `docs/project/rules.md` — as the story |

No durable decision left unrouted: the rule of D1/D2 goes to `settings.md`, D4 to `quality-gate.md`, the lanes and the coverage here to `docs/project/rules.md`, all in this task. No follow-up filed: #2 already covers the release.
