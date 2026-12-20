# Answers

## Answers given in the user's place

| Date | Task | Question | Answer | Rests on |
|---|---|---|---|---|
| 2026-12-20 | #63 plan | What does hello("") return, so goodbye("") can match? | Wait for #62's answer; write the rule in the story as a stated dependency (option A) | Issue #63: an empty name behaves as hello() does; #62's answer is not given yet, so no other answer holds |
| 2026-12-20 | #63 plan | Run the plan review now with the empty-name literal open, or wait? | Review now (option A) | Only one answer is sensible: the literal changes nothing the reviewers judge, and waiting idles the session |
| 2026-12-20 | #62 plan | Does the greeting end with a full stop or an exclamation mark? | Exclamation mark (option A) | The epic decision of #61: every greeting ends with an exclamation mark |

## How the user wants the epic led

- 2026-12-20: create the epic and start the tasks on the yes of the first question; ask nothing before each task. Tasks #62 and #63 change the same file with no "blocked by" link, on purpose: both plans run at once, the second implementation is held.
- 2026-12-20: phases run on their pinned stronger model (Opus 5.5) when it is stronger than the orchestrator's (Sonnet 5.5), for the whole epic. The reviewers keep their own models.
- 2026-12-20: user's answer on #62: an empty name (whitespace-only counts as empty) gives 'Hello!'; goodbye() does the same ('Goodbye!').
- 2026-12-20: user's answers to the alignment check of #63: goodbye is its own function mirroring hello (not a shared helper, not a call to hello); results exactly as the story lists, `Goodbye, Ada.!` included.
