# HAR-12 — Plan review

## Round 1

Reviewers: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | improve | AC-5 let any file under `SPHarness/tests/` change, the shared helpers of slice 4 included; D7 left a `conftest.py` exception no task used. | resolved — D7 and AC-5 name the three modules and `docs/stories/HAR-12.*`; no shared helper changes |
| R1-2 | scope-guardian | clarify | Hypothetical: no step asks the maintainer about the 90 % tripwire. | rejected — hypothetical: coverage is 98.7 %, the cuts remove a handful of coverage-only tests |
| R1-3 | scope-guardian | discuss | D8 measured each module's summed time too, beyond the issue's full-run time. | resolved — planner's call (D8): the full run only; the Goal's figure is an estimate |
| R1-4 | dev-proxy | improve | The `_merge_base` stand-in is the HEAD when `Ledger` is built, not the first commit: on a copied state every full-round diff would start from the wrong commit. | resolved — the stand-in names the template's root commit; `based` records its fork on disk (Design, AC-3) |
| R1-5 | dev-proxy | improve | A session-scoped builder runs outside the per-test patches of `conftest.py` and without `capsys`/`monkeypatch`; in-memory fakes are not copied. | resolved — states built inside the first test that needs them, with its own patches; a state carries only what is on disk (Design) |
| R1-6 | dev-proxy | improve | A build that fails half-way leaves a partial state that other workers copy. | resolved — built in a temporary sibling, renamed into place once complete (Design, AC-3) |
| R1-7 | dev-proxy | improve | Kept builders send `"mode": "fallback"` on stdin, the input D2 leaves untested: the follow-up would break them. | resolved — those states are built by `consolidate` + `add --fallback` (Design, AC-9) |
| R1-8 | dev-proxy | clarify | AC-3's "no test writes a starting state by hand" contradicts many kept hand-written ledgers. | resolved — AC-3 narrowed to the shared states; the kept hand-written ledgers listed by the implementer with their reason; a state no command makes falls under D2 (Design, AC-10) |
| R1-9 | dev-proxy | clarify | AC-4's commands both run with xdist (`verify.py` adds `-n auto`). | resolved — AC-4 adds a run with `-p no:xdist` and a node id alone; the Risks line fixed |
| R1-10 | dev-proxy | clarify | AC-5 fails on the plan-review record and the review ledger, which the pipeline commits. | resolved — AC-5 allows `docs/stories/HAR-12.*` |
| R1-11 | dev-proxy | clarify | A "Tests removed" row says `[plausible-fixed-REOPENS]` asserts `recommended == "fix"`; it does not. | resolved — the row says the kept case gains that assert |
| R1-12 | concrete-planner | improve | The `_merge_base` stand-in (as R1-4). | resolved — as R1-4 |
| R1-13 | concrete-planner | improve | Kept builders use `set --by default-skip` / `--by verifier`, the inputs D2 leaves untested. | resolved — built by `triage` (a default skip, a verifier drop) (Design, AC-9) |
| R1-14 | concrete-planner | improve | AC-4 never runs without xdist (as R1-9). | resolved — as R1-9 |
| R1-15 | concrete-planner | improve | A failed build leaves a partial state (as R1-6). | resolved — as R1-6 |
| R1-16 | concrete-planner | improve | `fenced_lines` on lines with their ending is a branch no caller reaches; its test goes on the planner's call instead of D2's route. | resolved — under D2: listed in the follow-up |
| R1-17 | concrete-planner | clarify | AC-3's hand-written states (as R1-8). | resolved — as R1-8 |
| R1-18 | concrete-planner | clarify | The `recommended == "fix"` row (as R1-11). | resolved — as R1-11 |

Accepted 17 (6 of them duplicates), rejected 1, deferred 0.

story_hash: a1fa7f446e018edc5b1a6fb06aea8c2190cfc89a

## Alignment check

| Question | Answer |
|---|---|
| How far the cut goes (with the planner's calls D3–D8 listed) | as the story: every test or case another kept test proves; a doubtful overlap stays — matches the story |
| Tests of a hand-edited or corrupt ledger, under D2 | differs: such guard tests stay and their guards stay off the follow-up (D9); confirmed: `followups` on a ledger stopped with no round still goes under D2 |
| The split and issue-links modules | as the story: cut as planned |

No durable decision. No contract changed: no check.

story_hash: cd9e37913c6cc877b8e2b150b1ec30626f0b55d8
story_hash: 669d58324c973d7373afe202666422ae388f0e09
