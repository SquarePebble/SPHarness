# HAR-63 — plan review

## Round 1

Reviewers: concrete-planner, scope-guardian. Q-1 (the empty-name text) was left open on purpose.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | clarify | The non-empty format `Goodbye, <name>!` rests on no decision; it could diverge from `hello`. | resolved — C-1 and D2 define `goodbye` as `hello` with `Goodbye` for `Hello` |
| R1-2 | concrete-planner | improve | The whitespace strip of HAR-62 (`hello("  Ada  ")`, whitespace-only name) is not in C-1 nor the ACs. | resolved — C-1, D2, AC-2, AC-3 (a Contracts entry, so corrected in place) |
| R1-3 | concrete-planner | clarify | AC-3 assumes the empty name returns text; HAR-62's Q still allows a `ValueError`. | resolved — D2, C-1, AC-3 follow `hello`'s form, exception included |

story_hash: d53fa8eabe5bde0133611a7d6a43c3a84da12e38

## Check after round 1

Run after the user's answer on HAR-62's D3 (the empty name gives `Hello!`, so `Goodbye!`) changed D2, C-1 and AC-3 and closed Q-1. Delta auditor alone.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-4 | delta-auditor | clarify | Tasks and notes might still speak of an unknown rule or an exception. | resolved — searched, none left; task 2 now names the two literal assertions |
| R1-5 | delta-auditor | clarify | Nothing says what to do if the merged `hello("")` is not `Hello!`. | resolved (note) — one line under the notes for the implementer |

story_hash: a7d042f846144096bbcbc7d325bb35c9e427fd75

## Alignment check

Answers relayed by the orchestrator as the user's (`The user's answer:`):

1. How `goodbye` relates to `hello` — own small function mirroring `hello`, with its own tests (the story's choice).
2. The concrete results — exactly the story's, `goodbye("Ada.")` is `Goodbye, Ada.!`, no stripping of a trailing full stop (the story's choice). Wording added to AC-2.

No durable decision, no follow-up. The story's only planner's call is D3 (a plain function, no I/O), listed in question 1.

story_hash: 82021e0fdf914e3fe671eb18951128beb54762f6

## Check after the reopening

The plan was reopened after the user's answer in HAR-62's alignment check, question 1, relayed by the orchestrator: a non-empty name is used as given, no stripping (`hello(" Ada ")` is `Hello,  Ada !`); the empty rule stays. D2, C-1 and AC-2 changed; R1-2's stripping is superseded on purpose, and no alignment question was asked again (the user's answer settles the point; the rest of alignment answer 2 stands: own function, full stop kept). Delta auditor alone.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-6 | delta-auditor | clarify | The guard note covers only `hello("")`, not a non-empty name that a merged `hello` might still strip. | resolved (note) — the note now also names `hello(" Ada ")` |

story_hash: 0738a6e4757062fda8a5ccdabe37d51993cb3be2
