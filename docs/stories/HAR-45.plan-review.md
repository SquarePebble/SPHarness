# HAR-45 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | critical | The test of a `last_verified` that is no date goes as "no real use", but a quoted date, written by hand, takes that path: the issue keeps such tests. | resolved: the test stays, and the entry leaves `Added to #23` |
| R1-2 | scope-guardian | improve | AC-6 does not say what happens below the 90 % tripwire. | resolved: the maintainer is asked, as the issue says |
| R1-3 | scope-guardian | improve | `test_class_of` goes with no proof named. | resolved: `test_render_custom_delimiters_and_macro`, which fails when `class_of` is turned round |
| R1-4 | scope-guardian | clarify | D7 removes four whole tests of the guards and cites the issue, which allows fewer cases only. | resolved: the four stay |
| R1-5 | scope-guardian | clarify | The `.bak` case goes for a reason that its module contradicts. | resolved: the reason is the `.tmp` case; the docstring is in the notes |
| R1-6 | scope-guardian | discuss | D4 takes every test from a documented default mode of `check_doc_drift.py`. | resolved: planner's call. One test stays, so that no contract loses its last one, and #23 decides |
| R1-7 | concrete-planner | improve | Five cases that HAR-34 cites by their id go, or their id comes to mean another case. | resolved: the five are kept and get their id by hand (`Earlier proofs`) |
| R1-8 | concrete-planner | improve | The `except OSError` of `unignored_problem`, `git` missing, is neither cut nor listed for #23. | resolved: both |
| R1-9 | concrete-planner | improve | A kept test still reads `UnknownPhaseError.phase`, which #23 is told nobody reads. | resolved: it checks `.value` |
| R1-10 | concrete-planner | improve | HAR-34 relies on `test_sample.py` as a whole. | resolved: a row of `Earlier proofs` |
| R1-11 | concrete-planner | improve | `test_table_format` does not prove that the "why" cell is escaped. | resolved: the true reason is given |
| R1-12 | concrete-planner | improve | No task corrects the docstring about the `.bak`. | resolved: with R1-5 |
| R1-13 | concrete-planner | clarify | The eight paths kept in `test_a_setting_that_ships_the_harness_makes_it_product` are not named. | resolved: named |
| R1-14 | concrete-planner | clarify | Two "keeps" of `test_targets.py` match no row, or three. | resolved: named |
| R1-15 | dev-proxy | improve | "On a branch that is no task's, no setting is read", which `settings.md` documents, loses its two proofs. | resolved: the lane check's test and the doc check's two cases stay |
| R1-16 | dev-proxy | improve | `sync_project.py --check` loses the only proof that a foreign file alone exits 1. | resolved: the test stays |
| R1-17 | dev-proxy | improve | The base-branch guard loses the only example of three dots and of single quotes. | resolved: both rows stay |
| R1-18 | dev-proxy | improve | `no-start` is the only proof that an orphan end of the block is refused. | resolved: it stays |
| R1-19 | dev-proxy | improve | The ids that HAR-34 cites (as R1-7). | resolved: with R1-7 |
| R1-20 | dev-proxy | clarify | The eight paths are not named (as R1-13). | resolved: with R1-13 |
| R1-21 | dev-proxy | clarify | Three docstrings or comments become false. | resolved: in the notes |
| R1-22 | dev-proxy | clarify | "Nobody reads `.phase`" (as R1-9). | resolved: with R1-9 |
| R1-23 | dev-proxy | clarify | Two reasons of the tables are inaccurate. | resolved: corrected |

The reviewers found wrong proofs that the coverage of lines had not shown, so the planner broke the scripts on
purpose, 997 small changes one at a time (`Notes for the implementer`). 20 were caught by removed tests only: 16 in
paths of `Added to #23`, and four real uses, whose tests stay: `test_parent_alone_is_linked` (an issue filed with a
parent and no blocker), the no-drift case of `test_the_prefix_is_not_read_without_a_story_lookup`, the pair
`["Widget", "widget"]` of the terms, and `test_the_warning_comes_before_the_notices`.

story_hash: c735d4a3e79d35893a04d3b640f0666b12ae5dad

## Check after round 1

R1-1 is resolved, the counts and D4 and D7 agree with the tables. No findings.

story_hash: c735d4a3e79d35893a04d3b640f0666b12ae5dad

## Alignment check

| Question | Answer |
|---|---|
| How far should this cut go? | One proof per check: matches the story. No planner's call reopened. |
| What happens to the tests of paths that no real use reaches, such as a machine without `git`? | They go, and the paths are listed in #23: matches the story. |
| How much should the examples of the guards protect against a pattern rewritten wrong? | One example per form, with one check added: break each guard's pattern on purpose before any row goes, compare the full and the reduced tables, put back any row that alone catches a plausible mistake, and record the result in the story. Integrated: D7, `Notes for the implementer`. 796 changes; 14 rows are back. |

story_hash: 86cb23b8872443006ef176b72d3f05acac2255b0
