# HAR-24 — plan review

## Round 1

Reviewers: concrete-planner, dev-proxy, scope-guardian (no `Split` section: no slice
auditor).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete-planner | critical | D7 drops `fix-then-finish` from the product agent, which fails `test_implement_agents_name_every_action_of_the_review_loop`; no AC names it. | resolved — AC-4 names it, adapted. |
| R1-2 | concrete-planner | improve | The pointer's case, `candidates` alone, never fires on a malformed discovery line: the user would not be told. | resolved — D3, the Design and AC-2: `candidates` or `malformed`. |
| R1-3 | concrete-planner | improve | D11 would cut the script's rules held in "Triage buckets"' paragraph with the options. | resolved — D11 and AC-8: only the list of options becomes the sentence. |
| R1-4 | concrete-planner | clarify | D10 does not say what a resumed session, which cannot see the diff, does. | resolved — D10, AC-7: it asks as before. |
| R1-5 | concrete-planner | clarify | Whether the opening of the action `done` and its `followups` call stay. | resolved — D3 and the Design: they stay, before the pointer. |
| R1-6 | dev-proxy | improve | `adversarial-review.md`, "What was settled without asking" and "Follow-ups and the end of the loop", describe the moved steps. | resolved — D11, AC-8: they keep their text (the script's rules) and name the page's section; the test that pins them stays unchanged. |
| R1-7 | dev-proxy | improve | Same as R1-2. | resolved — as R1-2. |
| R1-8 | dev-proxy | clarify | AC-10 forbids changing `test_id_rule.py`, which Task 3 changes. | resolved — AC-2 names the test, adapted. |
| R1-9 | dev-proxy | clarify | D10: what counts as a line that records the user's answer. | resolved — D10: the pick and a line that writes an answer down; a brief whose scope changed asks as before. |
| R1-10 | dev-proxy | clarify | AC-7 says "each planner", but only `sph-create-plan` can split. | resolved — AC-7 names `sph-create-plan` and the renders, and that the diagnosis never renders it. |
| R1-11 | dev-proxy | clarify | D9: is the user's pick of a fix that names the change the yes; how is a no to an accepted fix recorded. | resolved — D9, AC-6: the pick is the yes; a no goes through `set`. |
| R1-12 | scope-guardian | improve | "What was settled without asking" restates the moved change procedure. | resolved — as R1-6. |
| R1-13 | scope-guardian | improve | `_implement.md.j2`'s own passages are not weighed in the Design. | resolved — D13 and a Design row: they stay; AC-9 lists them. |

Counts: 13 accepted, 0 rejected, 0 deferred.

story_hash: 93ac739d87a8a7aa1618abd8bb390beb4f2acf77

## Check after round 1

The delta auditor alone, on the diff since round 1: R1-1 to R1-13 resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-14 | delta-auditor | clarify | D10 and Task 5 say "the planners", AC-7 `sph-create-plan` only. | resolved — D10 and Task 5: `sph-create-plan`, inside `can_split`, never the diagnosis. |
| R1-15 | delta-auditor | clarify | AC-4's claim that the ledger answers `fix-then-finish` only in a factory lane is not backed. | resolved — D7 cites `_factory()` of `review_ledger.py` (the recorded lane ends in `-factory`); the factory `ask-user` carries its own `then`. |

story_hash: d7b8e332d0a6717539d724a75b2db57d795dd527

## Alignment check

| Question | Answer | Outcome |
|---|---|---|
| How far the implement prompts are cut (only what is said twice; rare and long steps; also the short rare ones). The planner's calls listed: D4, D5, D6, D7, D8, D11, D12, D13. | Rare and long steps. | Matches the story; no call reopened. |
| D2: the finish's hand-over repeats the helper's behaviour, or gives the command alone. | One line, the command. | Matches the story. |
| D9 (the user's surface): when an implement agent stops and asks before a change of the user's surface. | Unless the user just chose it. | Matches the story; D9 marked as the user's choice. |
| D10 (the user's surface): when the planner files a changed split without asking. | Only when answer lines changed, in this session. | Matches the story; D10 marked as the user's choice. |

No durable decision outside this task's own doc updates: the new page and its row in
`rules.md` (D1), the split rule in `split.md` (D10), the rule of the user's surface
already stated in `rules.md` (D9). No follow-up.

story_hash: 701202f09700a60f28cb4b1940052c02e7e60718
