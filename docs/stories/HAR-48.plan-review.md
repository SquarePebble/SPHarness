# HAR-48 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian, concrete-planner, dev-proxy | improve | `phase-protocols.md` becomes false (the hand-off, the setup's launch) and no task updates it; `quality-gate.md` too | resolved |
| R1-2 | concrete-planner, dev-proxy | improve | `--no-launch` is lost after a blocker stop and in the remedy of a failed render | resolved |
| R1-3 | concrete-planner, dev-proxy | improve | The hooks' events and command are not given: a missing script would block every prompt, in sessions started by hand too | resolved |
| R1-4 | concrete-planner | improve | The order of the tasks leaves the tests red between two tasks | resolved |
| R1-5 | concrete-planner | improve | No criterion holds the new permissions and the new ignored path | resolved |
| R1-6 | dev-proxy | improve | A led phase ends turns that hold no form (its reviewers run): the orchestrator may answer them | resolved |
| R1-7 | dev-proxy | improve | The default wait of `claude -p` is shorter than the limit of the reviewers' script | resolved |
| R1-8 | dev-proxy | improve | An orchestrator's answer would be recorded as the user's, in the story and in the ledger | resolved |
| R1-9 | concrete-planner, dev-proxy | clarify | Who leads when a line of the orchestrator arrives after a take-over | resolved |
| R1-10 | concrete-planner, dev-proxy | clarify | How the hook and `lead` find the same session and state | resolved |
| R1-11 | scope-guardian, dev-proxy | clarify | The line `The user's answer:` is binding and missing from `Contracts` | resolved |
| R1-12 | scope-guardian | clarify | Sending by `SendMessage` as well rests on an untested "may": build it only if the trial shows the need | rejected — a take-over that the orchestrator never hears of leaves it waiting, and a message received twice costs nothing |
| R1-13 | scope-guardian | clarify | AC-10 can be read as describing the start of a led phase in a second place | resolved |
| R1-14 | dev-proxy | clarify | "A message with none of these lines is the user's" is false for the notices of Claude Code | resolved |
| R1-15 | dev-proxy | clarify | `[orchestrator: ask the user]` has no meaning with `claude -p` | resolved |
| R1-16 | dev-proxy | clarify | One throwaway issue cannot serve three trials | resolved |
| R1-17 | dev-proxy | clarify | The launcher does not see a led session, and could start a second one | resolved |
| R1-18 | dev-proxy | discuss | Principle: "The user decides what matters, and only that." The orchestrator may settle real choices | resolved — the user's answer (D8, D13, D15) |
| R1-19 | dev-proxy | discuss | Principle: "Everything can be followed and decided from a phone." The linked trial may need the computer | resolved — the user's answer: from the phone only (D12) |
| R1-20 | scope-guardian | discuss | Shipping the hook is the largest addition, behind a planner's call only | resolved — the user ships the hook (D3) |
| R1-21 | scope-guardian | discuss | What to do if a linked session ignores the pinned effort | resolved — the user's answer (D16) |
| R1-22 | scope-guardian | discuss | D11 limits the phases that can be led, which is scope | resolved — the user confirms the limit (D11) |
| R1-23 | scope-guardian | discuss | `--no-launch` is a new contract marked as a planner's call | resolved — the issue asks that an orchestrator can start a phase (D10) |
| R1-24 | dev-proxy | discuss | The led alignment check shows the story's choice as recommended, which the check forbids | resolved — the issue's form gives the orchestrator the recommended option; it is named `Story's choice:` and not shown to the user |

story_hash: d0078f94ead637fc337c2b717091acd51cd1366b

## Check after round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-25 | delta-auditor | clarify | The contract does not say what the hook and the phase do with a notice of Claude Code | resolved |
| R1-26 | delta-auditor | clarify | The linked trial does not record whether the end of a turn that the user started wakes the orchestrator, which D14 says is unknown | resolved |

story_hash: be17cc9b3f82623b8b77c6c8461fed18753e4bc6

## Alignment check

| Question | Answer |
|---|---|
| What makes a phase led: the task's folder, a message, or separate agents | The message: as the story. The planner's calls D1, D2, D4 and D14 were listed, none reopened |
| Who starts the next phase after a take-over that was not given back | The orchestrator, which says so in one line; but when the user took over the whole task, no further phase is led until they give it back. Differs from the story: D17 |
| A led phase asks and the orchestrator has stopped | Nothing here: as the story. It belongs to #50 |
| Who closes the sessions of a led task | The orchestrator: as the story |

story_hash: 23d2e2b586614f26d70cc7195ba6143fb434c78b

## Check after round 1, after the alignment check

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-27 | delta-auditor | clarify | What the phase tells the user when they take over the whole task can be read two ways | resolved |

story_hash: 1f3d8233ffdf990dbfc37a2c7a7d23f50292ff9f
