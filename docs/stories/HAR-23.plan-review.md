# HAR-23 — plan review

## Round 1

Reviewers: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | redesign | The story removes the "no round" test of `start-round` too; the issue lists `followups` only. | resolved: two places, `start-round` unchanged |
| R1-2 | scope-guardian, concrete-planner, dev-proxy | clarify | The numbering is undefined when the check runs again after a round, and for the offer of a follow-up issue. | resolved: in `Contracts` |
| R1-3 | concrete-planner, dev-proxy | improve | Without the model override, three renderer tests stay green on "no model policy row" and prove nothing; the list of the templates with no row is short. | resolved: the notes and task 8 |
| R1-4 | concrete-planner | improve | `test_create_pr.py` calls the script without `--issue` almost everywhere; no task says so. | resolved: task 6 |
| R1-5 | concrete-planner | improve | The three new refusals are proven by a manual check only, and two exit codes are missing from `Contracts`. | resolved: AC-6 has a test each; exit 2 written |
| R1-6 | concrete-planner | improve | The test of AC-5 does not prove that the page is named. | resolved: it asserts the `malformed:` line |
| R1-7 | concrete-planner, dev-proxy | improve | Two pages describe the form of an alignment question, and no task updates them. | resolved: AC-10, task 2 |
| R1-8 | concrete-planner | improve | `Contracts` omits the path forms that `--paths` stops accepting. | resolved: in `Contracts` |
| R1-9 | concrete-planner | clarify | AC-7 names neither its test nor what it asserts. | resolved: named |
| R1-10 | dev-proxy | improve | Two assertions of `test_task_names.py` still pin the `re.escape` that goes. | resolved: task 5 |
| R1-11 | dev-proxy | discuss | In a diagnosis that ends with no fix, "Last check before the implementation" is false. | resolved: the user chose other words there, `Last check before closing the diagnosis, …` (D4) |

story_hash: 10b73efd9ecbfce9f39729df5e568d67b0b0b850

## Check after round 1

Reviewer: `sph-plan-delta-auditor`. R1-1: resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-12 | delta-auditor | clarify | The rejected alternatives of D4 read badly. | resolved: reworded |
| R1-13 | delta-auditor | clarify | AC-6 does not give the exit code of each refusal. | rejected — it does, in its `Verified by:` (2, 2 and 1) |

story_hash: 979a78d29aed13533edbfc5b12f8cfe4b50a583f

## Alignment check

| Question | Answer |
|---|---|
| At intake: what to do with the list of unreached code. | Remove everything, the "no git" messages included; keep the protected-branch clause of `finish_task.py`, and any entry whose removal would let a merge or a deletion go on (D1, D2). |
| At intake: the divergence warning of the setup, that nobody sees. | Remove it (D3). |
| How the clean-up and the two visible changes are delivered; D5, D6 and D7 listed. | All in one pull request, as the story says. No planner's call reopened. |
| The guard of `cleanup_worktree.py` before the deletion of a leftover directory, when git cannot answer. | Remove it, as the story says: nothing is deleted either way. |

story_hash: 979a78d29aed13533edbfc5b12f8cfe4b50a583f
