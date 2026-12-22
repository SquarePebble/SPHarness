# HAR-89 — review record

## Round 1

Reviewers: sph-diag-root-cause-skeptic, sph-diag-fix-minimalist (on the subscription).

| ID | Reviewer | Category | Finding | State |
| --- | --- | --- | --- | --- |
| R1-1 | root-cause-skeptic | critical | The `SessionStart` mark misses a fresh launch: the launcher adds the session to the record only after `claude --bg` returns, so the guard finds no entry at that hook; the guard test seeded ahead would not catch it. | resolved — the guard marks at every hook it runs on when the mark is not `true` (Fix plan 4, D3, AC-3 with a record filled after `SessionStart`) |
| R1-2 | root-cause-skeptic | improve | The order of Claude Code's unarchive on a resume and the guard's hook was never observed. | resolved — marking at every hook repairs a later `false`; Risks and AC-6 say so |
| R1-3 | root-cause-skeptic | improve | A name-prefix match on folders takes `HAR_90` when finishing `HAR_9`. | resolved — the `cwd` a conversation records decides; the name only narrows (equal, or followed by `-`); a sibling fixture in the red tests |
| R1-4 | root-cause-skeptic | improve | After a `/clear`, the conversation left is never marked. | resolved — with marking at every hook it was marked while it ran, and keeps it (Fix plan 4) |
| R1-5 | root-cause-skeptic | clarify | Evidence 2: four entries for five conversations contradicts "one per conversation"; D5 leans on `claude -p` runs being listed. | resolved — Evidence 2 and D5 corrected |
| R1-6 | root-cause-skeptic | clarify | Whether a `--keep-worktree` finish marks. | resolved — it marks (D8), in AC-1 and its test |
| R1-7 | root-cause-skeptic | clarify | Hypothetical: trial 3 was not a recorded session, so whether the mark could make the guard remove a phase is open. | rejected — hypothetical (the clause on trial 3's Remote Control was added for R1-9) |
| R1-8 | fix-minimalist | improve | The mark's survival of a resume is unproven; the Risk cited trial 3's mid-run mark. | resolved — as R1-2 |
| R1-9 | fix-minimalist | improve | Blast radius silent on the guard's own archive detection, which removes a phase whose Remote Control ends. | resolved — a blast-radius line citing Evidence 3d; AC-6 checks the phase still runs after its first shell command |
| R1-10 | fix-minimalist | clarify | Which finish paths mark: abandon also ends `done`; `--keep-worktree`; place relative to `_remove_worktree`. | resolved — both paths named and tested, right after `_remove_sessions`, before the worktree goes |
| R1-11 | fix-minimalist | clarify | "Beneath" undefined; no function names for step 1. | resolved (the rule); the function names rejected — implementation detail |
| R1-12 | fix-minimalist | clarify | Test spec and AC-3 name different `SessionStart` sources. | resolved — every hook, whatever its source |
| R1-13 | fix-minimalist | discuss | Principle 3, "It does not reinvent the wheel": the harness writes Claude Code's own archive file, in a format it does not promise; no `Principle accepted` row. The Python Agent SDK was not checked. | resolved — the Python Agent SDK checked: `rename_session`, `tag_session`, no archive; the user accepted writing the mark against principle 3 (A), recorded as D2's `Principle accepted:` line |

Counts: 12 accepted, 1 rejected (and one part of R1-11). The check is due (R1-1 accepted).

story_hash: c7b3e71afa9aaa60bc83b66b8e584718321f81ee
story_hash: 7f94d4d2defce65b9bf17d70271065c75c1a498f

## Check after round 1

The delta auditor alone. R1-1: resolved. R1-13's `Principle accepted:` line: present, consistent.

| ID | Reviewer | Category | Finding | State |
| --- | --- | --- | --- | --- |
| R1-14 | delta-auditor | clarify | A fresh launch also shows its "Untitled" twin until its first hook; Risks named the resume only, and AC-6's first bullet was ambiguous about the twin before the first hook. | resolved — Risks names both; AC-6 says "at the latest after its first shell command" |

story_hash: bfd4093c2439644a134d9bf81565731f45eb274b
