# HAR-50 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete-planner, dev-proxy, scope-guardian | critical | The rule that holds two tasks changing the same files compares with what the branch changed, and an implementation commits only at its end: both would start | resolved |
| R1-2 | scope-guardian | improve | Nothing proves that a silent phase is noticed, nor that the scheduled prompt wakes the orchestrator | resolved |
| R1-3 | scope-guardian | improve | The design reminds the user of a waiting document, without saying that the orchestrator merges it | resolved |
| R1-4 | scope-guardian | clarify | `base`, `story` and `pr` of `epic_state.py` have no stated reader | resolved: `base` is gone; `story` serves the comparison after a plan, `pr` tells a merged task |
| R1-5 | scope-guardian | discuss | The four fixes could leave as their own issue | resolved: the issue lists them in this task's scope |
| R1-6 | scope-guardian | discuss | Closing the epic's issue at the end is in no decision | resolved: D18, the user's choice |
| R1-7 | concrete-planner | improve | The stronger model (D11) has no place in the design and no criterion | resolved |
| R1-8 | concrete-planner | improve | `answers.md` is missing from the design and from the pages to update | resolved |
| R1-9 | concrete-planner, dev-proxy | improve | Branches that cannot be read would show a running task as ready | resolved |
| R1-10 | concrete-planner, dev-proxy | improve | On a take-over, a held implementation looks like an interrupted one, and would start | resolved |
| R1-11 | concrete-planner | clarify | Which `status` wins when several apply | resolved |
| R1-12 | dev-proxy | improve | A take-over makes no scheduled prompt, and such a prompt expires | resolved (Claude Code's page says 30 days) |
| R1-13 | dev-proxy | improve | A task just merged, its issue not closed yet, would be ready again | resolved |
| R1-14 | dev-proxy | improve | Where the base refuses a push, the answers cost one merge card per phase | resolved |
| R1-15 | dev-proxy | improve | The user is not told in the conversation of an answer given in their place | resolved |
| R1-16 | dev-proxy | clarify | Which id `sessions` gives | resolved |
| R1-17 | dev-proxy | clarify | How "stronger" is decided, and that the reviewers keep their models | resolved |
| R1-18 | dev-proxy | clarify | Two pages disagree on when a finished plan's session is closed | resolved: after the merge, as the issue says |
| R1-19 | dev-proxy | clarify | The last line of a message has no form for an epic that is paused | resolved |
| R1-20 | dev-proxy | clarify | Two existing tests constrain the new files | resolved (note) |
| R1-21 | dev-proxy | discuss | Principle: going on after the app has closed needs the computer | resolved: accepted by the user, D17 |

story_hash: e70fb6854e5e6cfcb62b2d62ffa27db2a9a7e5b8

## Check after round 1

The delta auditor found R1-1 resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-22 | delta-auditor | clarify | Which tasks count as being implemented, and in which order two finished plans are compared | resolved |

story_hash: c17800ecf5b57c4f4fe1ec38d2993fcee52fa6ef

## Alignment check

Every answer is the user's, and matches the story.

| Question | Answer |
|---|---|
| Which session leads, and where the progress is kept (D1 to D3); no planner's call reopened | The session you talk in |
| Where the user's questions appear (D5) | In the orchestrator |
| Asking before each task starts, once the epic is accepted | No, it starts them |
| The sessions of a merged task (D14) | Archived |
| A phase planned on a stronger model (D11) | Asked once per epic |
| Where the two settings live (D10) | Either file |
| When a silent phase is reported (D7) | After one hour |

story_hash: c17800ecf5b57c4f4fe1ec38d2993fcee52fa6ef
