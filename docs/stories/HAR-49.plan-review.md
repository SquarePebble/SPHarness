# HAR-49 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | dev-proxy | critical | A `conflict` has no way out: every later `push` meets it again | resolved (D6, C-3, AC-5; tried in a throwaway repository) |
| R1-2 | dev-proxy | critical | A document that git ignores is deleted with the directory, the answer being `pushed` | resolved (C-3, AC-4) |
| R1-3 | scope-guardian | redesign | `create_issue.py` creating the label is a second mechanism for a failure that is already safe | resolved (C-11 removed) |
| R1-4 | scope-guardian | redesign | The words "task of an epic" in `what_next.py` are not asked for, and change a query | resolved (removed from D9) |
| R1-5 | scope-guardian | redesign | The key `epic` of `fetch_issue.py` repeats its `labels` | resolved (C-8 removed) |
| R1-6 | scope-guardian | improve | "A task's plan cites a decision that is only in the epic" has no criterion | resolved (AC-11) |
| R1-7 | dev-proxy | improve | A `gh` failure read as "no pull request" would overwrite the open one's documents | resolved (Design, AC-6) |
| R1-8 | dev-proxy | improve | The label must be created in the repository of the tree that holds the sync, and the tests must never reach the real GitHub | resolved (C-10, Notes) |
| R1-9 | dev-proxy | improve | Two sessions editing one epic share a directory without knowing it | resolved (C-2, the page) |
| R1-10 | dev-proxy, concrete-planner | improve | `git ls-tree` is not among the harness's rights | resolved (`git show <ref>:<directory>`) |
| R1-11 | concrete-planner | improve | Task 4 breaks tests of the sync's output that no task repairs | resolved (Notes) |
| R1-12 | concrete-planner | improve | Task 1 breaks tests and fakes that it does not name | resolved (Notes) |
| R1-13 | concrete-planner | improve | The new script fails two lists of `test_project_prefix.py` | resolved (Notes) |
| R1-14 | concrete-planner | improve | C-5 has no criterion | resolved (AC-12) |
| R1-15 | concrete-planner | improve | Two criteria name no test | resolved (AC-8, AC-9) |
| R1-16 | scope-guardian | clarify | AC-11 pushes a document of #47 from unreviewed code, its content unsaid | resolved (the document is out of AC-11; the user is asked at the alignment check) |
| R1-17 | concrete-planner | clarify | C-7 does not say what happens with a bad `base_branch` or unknown links | resolved (C-7) |
| R1-18 | concrete-planner | clarify | C-9 leaves open whether the JSON's `parent` changes | resolved (it does not: R1-4) |
| R1-19 | concrete-planner, dev-proxy | clarify | C-10 does not say what is printed when only the label was created | resolved (C-10) |
| R1-20 | concrete-planner | clarify | C-2 and C-3 leave the shape of some answers undefined | resolved (C-2, C-3) |
| R1-21 | dev-proxy | clarify | What the refusal checks is said in two ways | resolved (one commit: D6, AC-4) |
| R1-22 | dev-proxy | clarify | `docs/epics` has two homes | resolved (`task_names.py`; the label in `targets.py`) |
| R1-23 | dev-proxy | clarify | What a planner does when the epic has no document on the ref | resolved (the page) |
| R1-24 | scope-guardian | discuss | The label created by `sync_project.py`, or a fifth label of `check_project.py` | resolved (the user's choice, in #49: "which the harness creates") |
| R1-25 | scope-guardian | discuss | Does a follow-up or a slice of an epic's task belong to the epic? | resolved (the user: a split-off part is linked to the epic, a follow-up to its task alone: D13, C-12, AC-13) |
| R1-26 | scope-guardian | discuss | Only the planners read the epic, or the implement agents too? | resolved (the user: the planners only: D10) |

story_hash: 956d660717803993db1aca521728d0529af9bae5

## Check after round 1

R1-1 to R1-5: resolved, says the auditor. No new critical or redesign finding.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-27 | delta-auditor | clarify | The design does not say what becomes of the commit of a refused push | resolved (Design, step 4) |
| R1-28 | delta-auditor | clarify | No criterion covers the line that C-12 puts on the task's body; C-12 and AC-12 are out of order | resolved (AC-13, the order) |

story_hash: 70802d0fe84d98e082a65b96f1a5dd13ca4b91e5

## Alignment check

- How an epic is started until #50: asking in plain words — matches the story. The planner's
  calls D2, D5, D8, D11 and D12 were listed; none was reopened.
- A refused push: the user merges, with two additions: the session asks on a card and merges on
  the yes once the checks pass; a waiting document is never silent (D7, C-7, C-13, AC-3, AC-14).
- The setup on an epic: say so and stop — matches the story.
- The real epic #47: the label and one document, the push last, after a clean code review and on
  the user's yes; the text comes from the session that coordinates the epic, and names no project
  that uses the harness (D14, AC-15).
- No decision is durable without a doc: AC-10 updates the pages of the method.

story_hash: c7b6bfe453b167dfab8b1808c9c2df044cee84f0

## Check after round 1, second (the answers of the alignment check)

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-29 | delta-auditor | clarify | With no check at all, `merge` can never merge, and its answer does not say so | resolved (C-13, Design) |
| R1-30 | delta-auditor | clarify | AC-15 does not say what happens when its push becomes a pull request | resolved (AC-15) |
| R1-31 | delta-auditor | clarify | Nothing says that `context.py` tells "none" from "could not be read" | resolved (Design, one reader) |
| R1-32 | delta-auditor | improve | Task 2 changes `pr_ready.py` without naming the tests that hold the finish | resolved (Notes) |

story_hash: 05eb2c51c4898e886079059e66176881e0c98b7c
