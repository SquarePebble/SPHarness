# HAR-14 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete-planner | improve | AC-4 says that only the fixtures of `test_chain.py` change, but D4 changes the body of the test that replaces the directory. | resolved: AC-4 says how a test gets its installed sample |
| R1-2 | concrete-planner | improve | AC-1 names a command that `docs/project/rules.md` does not hold. | resolved: the page and the command of `quality-gate.md` |
| R1-3 | concrete-planner | improve | AC-6's `git diff` compares two tips, and fails once `main` moves. | resolved: `origin/main...HEAD` |
| R1-4 | concrete-planner | clarify | The plan does not say whether `rendered_root()` and `agents_dir()` move to the shared render; moved, one test that looks for their path breaks. | resolved: D6, Design and AC-3 keep them once per worker |
| R1-5 | concrete-planner | clarify | AC-9 does not say which command is timed, nor what the prototype's figures hold. | resolved: D8, `Notes` |
| R1-6 | dev-proxy | improve | Without `probe-within`, nothing proves the day that the probe computes from the week's reset. | resolved: folded into `usage-failed`, whose probe is on its line |
| R1-7 | dev-proxy | improve | Without `retry-401` and `retry-403`, nothing proves that these two statuses refuse the key. | resolved: both cases stay |
| R1-8 | dev-proxy | clarify | A shared render names a directory that is renamed once built; its name must not hold the labels. | resolved: Design |
| R1-9 | dev-proxy | clarify | AC-4 forbids a change that D4 requires. | resolved: with R1-1 |
| R1-10 | dev-proxy | clarify | The GitHub state of the move's tests must start with the labels of the installation. | resolved: Design |
| R1-11 | dev-proxy | clarify | D8's fixed calculation is not named. | resolved: `Notes for the implementer` gives the command |
| R1-12 | slice-auditor | discuss | Slice 1 could be narrowed to the shared states and the sharing; most of its cuts gain no time. | resolved: the user chose the cut at intake, "cuts and cheaper set-up in the dozen slow modules" |
| R1-13 | slice-auditor | discuss | Slice 2 may be more than one reviewable PR: split it now, or let its planner decide. | resolved: planner's call, its planner decides; the brief gives its size and where half of it is |
| R1-14 | slice-auditor | clarify | The brief's size counts the untouched modules of `agents/`; `docs/test_agent_dir_links.py` is in no list. | resolved: both corrected in the brief |
| R1-15 | scope-guardian | improve | The cuts of `retry-401`, `retry-403` and `SIGINT` take the last test of each. | resolved: the three stay |
| R1-16 | scope-guardian | clarify | `docs/test_agent_dir_links.py` is in neither slice. | resolved: with R1-14 |
| R1-17 | scope-guardian | discuss | The user chose the perimeter on 2:15; the prototype measured 2:35, and no issue holds the rest of the goal. | resolved: the user, 2:35 is enough; the goal of two minutes is dropped, no follow-up (D2) |
| R1-18 | scope-guardian | discuss | C-1 changes a contract on a planner's call, and reaches the projects. | resolved: the user chose it at intake, "the better sharing of tests between workers"; D3 says so, and that it reaches the projects |

split_hash: 3f17cc188aeb
story_hash: 36e6494e710fac838abb6d38520e12c3e1277d34

## Alignment check

| Question | Answer |
|---|---|
| How should this task make the run faster? | Share the preparation first: matches the story. No planner's call reopened. |
| A broken installation: what should the user see? | Many tests fail together, with the same error: matches the story (D4). |
| The order of the tests changes from one run to the next, in the projects too: what is acceptable? | Shared as they go, everywhere: matches the story (D3). The first pick, "only here", was a slip that the user corrected. |

story_hash: 36e6494e710fac838abb6d38520e12c3e1277d34

story_hash: 1516ac664b5749f8e04941c499eb8bc4a26af3ff
