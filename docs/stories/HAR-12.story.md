# HAR-12 — Cut the review-ledger, split and issue-links tests

Slice 3 of HAR-6 (its story, section `Split`).

## Problem

`SPHarness/tests/test_review_ledger.py` is the suite's largest module: 4,809 lines,
280 test functions, 631 cases, 41.9 % of the summed test time of the full run (slice
1's inventory, `docs/stories/HAR-6.inventory.md`). Each of its tests builds a git
repository of its own (`_repo`, about 0.33 s), then replays whole review rounds
through the script — about 45 git processes per test, 27,676 in all. The rule tables
(the triage buckets, the actions of `next-round`, the refusals of `add`) each replay
their starting state per row, and several tables are cross-products whose extra axis
never changes the path taken. Its module docstring still calls the tests "its
coverage contract", which principle 9 forbids.

`test_split_task.py` (121 cases) and `test_issue_links.py` (83 cases) cost under a
second together, but hold the same kinds of tests: repeated refusal cases, tests that
another test of the same or a neighbouring module already proves, one test of a line
no caller reaches.

Measured on the base (no coverage, `-n auto`, 10 cores, 2026-12-18): the ledger module
alone runs in 1:44 wall-clock, 1,001 s summed (204 s of it the per-test repository).

## Goal

The three modules keep one test for each contract of their scripts, each rule of the
method and each past failure, and nothing else; the ledger module stops rebuilding
the same repository and the same review rounds test after test. Expected: the ledger
module's summed time falls to about a third of what it is. The scripts do not change.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Every ledger test still drives the script's commands (`main()`, in-process) in a real git repository. That repository is built once per run and copied for each test. The starting states that several tests or rows share (rounds already played, a loop at its cap, a candidate follow-up) are produced once per run by the script's own commands, real rounds in that repository, then copied for each test; never written by hand. Rows go through the commands, not the script's internal functions (the user, intake). | The tests stay at the level of what the agents call, and a refactor of the script's internals breaks none of them; the copy gives the gain of a seeded ledger without its drift from what the script really writes. | Rule-table rows against the internal decision functions, on ledgers held in memory; starting ledgers written as files by hand. |
| D2 | The tests of inputs that no agent sends are removed and the code stays, untested: a verifier answer with `"mode": "fallback"` on stdin (the agents use `add --fallback`, where the script builds that answer itself) and `set --by default-skip` / `--by verifier` (the agents pass `--by user` only; the script records the two others itself). The same holds for a state that no command makes (`followups` with `closed` and no round), and a branch no caller reaches (`fenced_lines` on lines that keep their ending). One follow-up, filed at this plan's end, lists them: "Remove from the harness's scripts what no real use reaches"; its brief says that the later cut slices (#13, #14) add what they find to that same issue rather than filing their own (the user, intake). | The rule of `SPHarness/docs/rules.md` "Tests": a line no real use reaches is the user's decision, never a test written to cover it; this slice may not change the scripts. One issue gathers the removals of every cut slice. | Keeping those tests; a follow-up per slice. |
| D3 | The classification of every group of the three modules, and the planned fate of each test, are in this story (Design); the implementer keeps the table "Tests removed" true to what the PR does (planner's call). | The issue asks for both in the story; the plan is where the user sees what goes. | A sibling file, as slice 1's inventory. |
| D4 | A proposed deletion that rests on an overlap not confirmed by reading both tests is not made: the test stays. So stay `test_the_whole_pr_diff_leaves_the_ledger_out` (the full-round test never has the ledger committed, so it cannot show its exclusion), `test_a_base_that_moves_during_the_round_changes_nothing`, `test_followup_records_are_not_discarded_by_start_round`, `test_triage_does_not_list_a_settled_should_fix_of_round_3`, `test_triage_decides_a_committed_unfinished_round` and both cases of `test_start_round_refuses_to_discard_a_recorded_round` (their overlap was the scenario 4 this plan removes) (planner's call). | No contract and no rule may lose its last test on a guess. | Cutting on a likely overlap. |
| D5 | Where two tests prove the same thing, the one that proves more stays; of two identical ones, the one in the group of its subject: `test_corrupt_ledger_invalid_json_exits_2` stays, `test_next_round_corrupt_ledger_exits_2` goes; `test_start_round_check_mode_needs_a_linear_history` (both cases) stays, `test_start_round_merge_commit_since_base_is_full` goes (planner's call). | One proof each, at the place a reader looks for it. | Keeping both. |
| D6 | A shared state is built with the fewest real rounds that give it: a candidate follow-up for the tests of `followup` and `finish` comes from one round (a should-fix with a question, rejected by the user with `--followup`, the round closed) rather than the three rounds of `_late`; `_late` stays where the late reason is the subject (`test_followups_lists_late_should_fix`, `test_followups_late_survives_a_duplicate`, `test_followups_late_should_fix_reads_the_latest_decision`). `test_cap_fixed_is_refused_in_a_product_lane` is built from one round (planner's call). | `followup` and `finish` read only a candidate's key, kind and `blocked`, never why it is one; still real commands (D1). | Keeping `_late` everywhere; a hand-made ledger with `max_review_rounds: 1` (refused by D1). |
| D7 | Only the three test modules change, and this task's files under `docs/stories/`; the ledger's fixtures stay private to its module, and no shared helper (`conftest.py`, `_gitrepo.py`, `_sample.py`) changes: slice 4 owns those. The ledger module's docstring is rewritten: what the tests prove, and how the repository and the states are shared; no "coverage contract" (planner's call). | Out of scope: what the scripts do. The docstring contradicts principle 9. | — |
| D8 | The times are measured as slice 1 measured them (its inventory, "The commands"): the full run `verify.py --harness-tests`, wall-clock, before and after, on a quiet machine (no other `pytest` or `verify.py`, load average below 3); they go in this story's `Notes`. No per-module timing run: the Goal's "about a third" is an estimate, not a check. The inventory file is not updated (planner's call, after round 1). | The issue asks for the full run's time; the later slices re-measure from the written commands. | A timing run per module before and after, which doubles the measuring; updating `HAR-6.inventory.md`. |
| D9 | A test whose subject is a guard against a hand-edited or corrupt ledger stays, even when no command makes that state, and its guard stays off the D2 follow-up: a loop of superseded findings (`test_chain_cycle_without_live_head_downgrades`), a reference to a finding left open outside its round (`test_reconcile_downgrades_invalid_relation[open-*]`). A state that is no corruption and that no command makes still falls under D2 (`followups` on a ledger stopped with no round) (the user, alignment check). | The ledger is written by the script alone, but a hand edit happens; a guard removed would let such a ledger hang or corrupt the review loop. | D2 for every state no command makes, the guards included. |
| D10 | The task tree of the release step's tests, `make_tree` in `scripts/tests/_trial.py`, starts with no `SPHarness/VERSION`, whatever the repository holds; a test that needs a published version writes one (`with_version`). Outside this task's scope (D7, AC-5): the user's yes, at the finish (the user). | The first release put `SPHarness/VERSION` on the base; the tree copies the repository's harness, so `test_a_failure_leaves_no_version_when_there_was_none` and `test_the_dry_run_says_the_trial_will_run` of `scripts/tests/test_release_brick.py` failed on the merge with the base, for a reason that is not this task's; fixed in the fixture, they prove the same thing with or without a version in the repository. | Removing the file in each of the two tests; a fix in another task. |

## Contracts

None. No script, page or agent changes; tests only.

## Design

### Cheaper fixtures (D1, D6)

- **The repository.** `_repo` builds, once per run, a template repository (`git init`
  on the task branch, the sample identity, one commit of `a.py`), git isolated as
  today (`GIT_CONFIG_GLOBAL` an empty file, `GIT_CONFIG_NOSYSTEM`); each test gets a
  copy under its `tmp_path`. A copy keeps the commits' SHAs.
- **The merge base.** `Ledger`'s stand-in for `_merge_base` names the template's root
  commit (`git rev-list --max-parents=0 HEAD`), not the HEAD when the driver is built:
  on a copied state with rounds played, the HEAD is no longer where the branch left
  its base. `based` records its fork commit on disk (in the copied repository), so a
  copy recovers it.
- **`synced` and `based`** copy their origin with the repository, and point the copy's
  `origin` at the copied origin: a test never writes into the template.
- **Shared states.** A state that more than one test or row starts from is built once
  per run by the script's commands, from the template, then copied per test. A state
  built from another is built from that one's copy (the cap and its extension from
  the four accepting rounds). The states are at least: one accepted round with its
  fix committed (`_accepted_round1`), empty rounds before round 3, four accepting
  rounds (`_n_rounds(4)`), the cap answered, a candidate follow-up (D6), and the
  starting states of `_NEXT_CASES` and `_CHECK_CASES` that rows share.
- **Built inside a test.** The template and each state are built by the first test
  that needs them, through that test's own module, `monkeypatch` and `capsys` (a
  builder `Ledger` on the build directory, with the stand-ins for `_sync`,
  `_task_axes`, `_merge_base` and `gh` as today), so the per-test patches of
  `SPHarness/tests/conftest.py` (the names, the base, the paths) hold during the
  build; never from a session-scoped fixture, which runs outside them. A state carries
  only what is on disk: what a fake holds in memory (`FakeGh.comments`, `FakeIssues`,
  a patched `_task_axes`) is not copied, and a test that needs it sets it again.
- **Through the commands the agents use.** A state with an unverified round is built
  by `consolidate` then `add --fallback`; a finding rejected by default is built by
  `triage` (a nice-to-have skipped by default, a REFUTED answer dropped by the
  verifier). No kept test sends a verifier answer with `"mode": "fallback"` on stdin,
  nor `set --by default-skip` or `--by verifier` (D2): the follow-up that removes
  those inputs breaks no test.
- **Once per run.** The template and the states are shared by the pytest-xdist
  workers: built under a directory common to the run (the parent of
  `tmp_path_factory.getbasetemp()` under xdist), the first test that needs one
  builds it under an exclusive file lock (`fcntl.flock`, standard library, as
  `verify_lock.py`), the others wait and copy. A state is built in a temporary sibling
  directory and renamed into place only once complete: a build that fails leaves
  nothing, and the next test that needs the state builds it again and fails on the
  real error. A run without xdist builds them in its own base directory.
- **Hand-written ledgers kept.** A test whose subject is a ledger that the commands do
  not reach cheaply keeps writing it: an older format (a ledger without a lane), a
  head unknown after a rewritten history, ids past 999, a history read in its order,
  follow-up records, a superseder reopened, a decision on an open settled finding.
  So does a test whose subject is a guard against a hand-edited or corrupt ledger,
  even when no command makes that state: a loop of superseded findings, a reference
  to a finding left open outside its round (D9). The implementer lists them in
  `Notes for the implementer`, each with its reason.

### Classification

Protects: **C** a contract of the script (arguments, output and files, exit codes,
what it refuses), **R** a rule of the method the agents follow, **F** a past failure,
**W** a message's wording that is no contract, **L** a line kept for coverage.
"Plan" sums up the group's cuts; the table "Tests removed" names each removed test
or case, what it proved and where it is still proven.

#### `test_review_ledger.py`

| # | Group | Protects | Plan |
|---|---|---|---|
| RL-1 | Fixtures, `FakeGh` (its refusal of `gh pr diff`: GitHub refuses the diff of a large PR, HTTP 406) | F | keep; the repository and the states shared (above) |
| RL-2 | Transition table, one test per row of the state table | R, C | cases of `test_transition_open_to_rejected` other than `user` go (D2) |
| RL-3 | `set` refusals (outside the table, `--by` rules, unknown id) | C | keep |
| RL-4 | Round-state refusals (`set`/`add` outside a started round, one `add` per round) | C, R | `test_set_outside_started_round_fails` asserts `start-round` in the error; its identical twin goes |
| RL-5 | `add` refusals: the verifier's answer schema | C | `test_add_validation_rejects` cut to one case per refusal line, each asserting the `key` it names; the five tests that only named a key fold into it; fallback-stdin cases go (D2) |
| RL-6 | `add` acceptances and stored values (`graded`, `needs_user`, `settled`, effects) | C, R | fewer cases; `needs_user` after a reopening folds into the `settled` one |
| RL-7 | `add --fallback`: the round the verifier did not answer | C, R | one test takes the stored severity and effects; stdin fallback goes (D2) |
| RL-8 | A breach of a principle, refused or accepted by `add` | R, F | the cross-products of title × source × answer cut to one case per path |
| RL-9 | A breach in triage: asked, and which option first | R | fewer cases (lane and round 2 never change the bucket); the "fix brought in" test folds into a kept case |
| RL-10 | A breach at the end of the loop (`next-round` question, `cap`) | C, R | keep |
| RL-11 | `consolidate`: keys, the verifier's input files, refusals | C, F | `test_consolidate_rejects_a_bad_list_and_writes_nothing` keeps one case per refusal |
| RL-12 | Reconciliation: precedence and merging, one transition per finding | R | 4 tests that repeat another go; the double REOPENS test and scenario 2 stay |
| RL-13 | Reconciliation: DUPLICATE (escalation, graded severity, superseded) | R, F | one goes, one folds into the redirect test |
| RL-14 | Superseded findings, redirect, chains | R, W | one case each of the redirect and the either-order supersede; scenario 6 and the Markdown relation column go |
| RL-15 | Invalid relations downgraded; NEW ignores a ref; ids past 999 | R, C | `test_reconcile_downgrades_invalid_relation` keeps one case per line |
| RL-16 | `start-round`: output, discard, no-change | C, R | 3 tests that repeat another go |
| RL-17 | `start-round`: full or delta, and the reason | R | 4 tests go; their rows are proven by the check-round table (D5) |
| RL-18 | `close-round` | C | keep |
| RL-19 | `show` (the same `file_changed` feeds the verifier) | C, F | `test_show_unknown_head_exits_1` keeps the injection case |
| RL-20 | Exit codes, root resolution, `__main__` | C, L | fewer cases; `test_script_main_entry` (L) goes |
| RL-21 | A round recorded whole: every consolidated finding | C, R, F | the check-only round test goes (same input as a transition test) |
| RL-22 | A round committed unfinished, and its recovery | C, R, F | one refusal test goes, two fold into `test_committed_unfinished_reports_changed_since_round`, fewer cases |
| RL-23 | Roster and lane | R, C | fewer cases |
| RL-24 | `start-round`: the sync with origin | C | keep |
| RL-25 | The diff of the whole PR, read from git | F, C, R | one test folds, 2 go, one case goes; the ledger exclusion and the moving base stay (D4) |
| RL-26 | End-to-end scenarios 1–6 | R | 3, 4, 5, 6 go (replays of their rows); 1 and 2 stay |
| RL-27 | Triage buckets, the rule table | R | one case per bucket, boundary and outranking pair: 9 repeats go |
| RL-28 | The triage command (one pass, idempotent, refusals) | C, R | one test goes (D4) |
| RL-29 | `next-round` rule table, and that it writes nothing | R, C | 4 repeated rows go; the read-only check runs inside each row, one build per state |
| RL-30 | `next-round` payloads and refusals | C | one test folds into another, the corrupt-ledger twin goes (D5) |
| RL-31 | `cap` | C | `test_cap_requires_ask_user` keeps 2 cases; 2 tests fold, one goes |
| RL-32 | The rounds the user asked for (`--force-full`, `--fixed-no-commit`) | R, C | one test folds into another (D4) |
| RL-33 | `followups`: why a finding is a candidate | C, R, F, L | fewer cases; the state no command makes goes (D2) |
| RL-34 | `followups`: the story's discoveries, read-only, corrupt records | C, R | keep |
| RL-35 | `followup`: file or drop a group | C, R, F | fewer cases (one per branch); the candidate built from one round (D6) |
| RL-36 | The loop with follow-up records | R, F | one test goes (D4) |
| RL-37 | `finish` | C, W | the wording test of the PR comment after a stop goes (W) |
| RL-38 | Check rounds (text only, the verifier alone) | R | `test_start_round_check_mode` loses 5 repeated cases |
| RL-39 | Convergence brakes (late round, the long-loop replay) | R, F | keep |
| RL-40 | Protected branches and the settings | C, L | 2 tests go (one L, one proven in `test_project_prefix.py`) |
| RL-41 | Another prefix names the ledger and its commits | C | keep |
| RL-42 | The lane in the ledger, and the factory loop | R, C, L | fewer cases; the internal helper test (L) goes; the product refusal of `cap fixed` built from one round (D6) |
| RL-43 | The settled list: what the verifier settled, and the user's change | C, R | `test_set_changes_a_settled_finding` keeps 4 cases; fewer cases elsewhere (D4) |

#### `test_split_task.py`

| # | Group | Protects | Plan |
|---|---|---|---|
| ST-1 | `--check` output and `split_hash` | C | keep |
| ST-2 | Brief labels on two axes (`scale:task` neither required nor refused) | F | one case stays (`scale:task`) |
| ST-3 | A malformed `Split` section refused (exit 2, nothing written) | C, F | 13 repeated cases go |
| ST-4 | Fences and the brief's body | C, F | keep |
| ST-5 | The story of the issue; arguments | C | one test goes, fewer argument cases |
| ST-6 | A real run: the chain filed, then the retitle | C | the line-ending test goes (proven in `test_issue_links.py`) |
| ST-7 | Re-runs, exit codes, `started` | C, F | fewer cases |
| ST-8 | Adoption of a filed slice | C, R, F | one test goes (proven by `filed_already`), fewer cases |
| ST-9 | The follow-up pick | C, R | keep |
| ST-10 | Failures in the middle of a run | C | one test goes, fewer cases |
| ST-11 | A bug never splits | R | keep |
| ST-12 | The hand-over | C, R | one case goes |
| ST-13 | `--handover` preview | C | one test goes, one case goes |
| ST-14 | A second split | C | keep |

#### `test_issue_links.py`

| # | Group | Protects | Plan |
|---|---|---|---|
| IL-1 | `read_links`: output, null fields, errors propagated | C | 2 tests go (proven in `test_context.py`) |
| IL-2 | Unusable answers: never read as "no link" | C, R | fewer cases; 2 tests go (the same branch) |
| IL-3 | `add`: only missing links, re-read after a refusal, one parent | C, R, F | one test goes, one folds |
| IL-4 | A `gh` that vanishes in the middle of a run | C | the 3 tests go (proven in `test_create_issue.py` and IL-3) |
| IL-5 | Arguments, and links that cannot be read (CLI) | C | fewer cases; the `remove` twin of the unreadable-links test goes |
| IL-6 | Links to other repositories left out | R | keep |
| IL-7 | Blocker titles and close reasons, read strictly | C | fewer nodes and cases |
| IL-8 | `read_open_issues`: pages, other repositories, hidden links, errors | C, R | 5 repeated cases go, one test goes |
| IL-9 | `fenced_lines` | C, R, L | the test of lines with their endings goes (D2) |
| IL-10 | `retitle_and_mark` | C, R | 2 tests go (proven in `test_split_task.py`), one case goes |
| IL-11 | `remove` | C | one case goes |
| IL-12 | `filed_already`, the shared adoption rule | R | keep |

### Tests removed

Kept as planned; the implementer corrects a row that the code proves wrong, and adds
a row for any other removal. A row "fewer cases" names the cases that stay.

#### `test_review_ledger.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_transition_open_to_rejected` (`default-skip`, `verifier`) | `set --by` stores those values | D2: no agent passes them; `user` stays |
| `test_set_on_clean_finished_ledger_still_fails` | `set` on a closed round refused | identical to `test_set_outside_started_round_fails` |
| `test_add_validation_rejects` (17: `findings_not_list`, `verdict_without_evidence`, `verified_blocking_without_verdict`, `must_fix_refuted`, `promote_to_must_fix_plausible`, `promote_without_scenario`, `needs_user_not_bool`, `grave_if_true_not_bool`, `dropped_not_strings`, `refuted_flipflop`, `unknown_finding_key`, `missing_finding_key`, `dropped_non_empty`, `fallback_with_verdict`, `fallback_with_checks`, `fallback_relation_duplicate`, `fallback_graded`) | each, a refusal | the sibling case that reaches the same line (`checks_not_list`, `evidence_without_verdict`, `demoted_blocking_without_verdict`, `must_fix_plausible`, `verified_without_scenario_not_demoted`, `settled_not_bool`, `dropped_not_a_list`, `refuted_reopens`, `severity_action_is_no_longer_an_input`, `missing_graded`); `test_add_rejects_dropped`; the four fallback ones by D2 (`fallback_with_verdict` never reached its branch) |
| `test_add_duplicate_json_key_names_the_key`, `test_add_graded_missing_names_the_key`, `test_add_graded_rules_name_the_key` (5), `test_add_needs_user_on_refuted_is_rejected`, `test_add_settled_refusals_name_the_key` (2) | the refusal and the key it names | `test_add_validation_rejects`, whose cases now assert their key |
| `test_add_validation_accepts_verified` (7: `acceptance-exempt`, `regression-exempt`, `promoted`, `promoted-to-must-fix`, `promoted-plausible`, `needs-user`, `needs-user-false`) | each, an accepted answer | `fit-exempt` with `test_scenario_exempt_reviewers`; `test_add_graded_is_the_stored_severity`; `grave-if-true`; `test_add_needs_user_is_stored_with_a_false_default` |
| `test_add_graded_is_the_stored_severity` (must→nice, nice→should) | demote and promote stored | must→should, should→must, should→should |
| `test_add_needs_user_is_stored_with_a_false_default`, `test_add_settled_is_stored_with_a_false_default` (`False` each) | the flag stored | `True` and absent |
| `test_add_needs_user_follows_a_reopening` | a reopening retargets `needs_user` | folded into `test_add_settled_follows_a_reopening` (one finding carries both) |
| `test_add_fallback_accepts_unverified_and_skips_check_cover` | a stdin fallback round need not cover the checks | `test_add_fallback_records_every_consolidated_finding_unverified` (the `--fallback` route); D2 |
| `test_add_graded_fallback_stores_the_reported_severity`, `test_add_stores_mode_and_effects_fallback_and_resolved` | fallback severity, mode and effects; effect `resolved` | their asserts folded into `test_add_fallback_records_every_consolidated_finding_unverified` and `test_transition_accepted_to_resolved_on_check` |
| `test_add_accepts_a_breach_that_reaches_the_user` (24 of 28) | each answer accepted | the title and source axes never change the path (`test_add_knows_a_breach_whatever_the_case_and_spacing`); the three answers `raised`, `with-a-scenario` and `refuted-should` reach no line of `_validate_breach` or `_validate_graded` that `confirmed` and `refuted` miss; 4 cases stay: confirmed, plausible, plausible with no question, refuted — correctness hunter, `[discuss]` title |
| `test_add_refuses_a_breach_that_would_not_reach_the_user` (30 of 36) | each refusal | same axes; 6 stay, one per refusal line: confirmed should-fix, confirmed not asked, plausible not grave, no verdict, settled, refuted settled |
| `test_add_reads_a_breach_at_the_start_of_the_title_only` (`The Principle: …`) | the match is anchored | `[discuss] Altitude: Principle: x` |
| `test_add_knows_a_breach_whatever_the_case_and_spacing` (`[Discuss] …`) | case ignored | `principle:` |
| `test_add_reads_the_title_that_was_consolidated` (4 of 5) | a retyped title neither disables the guard nor reaches the ledger | `x, retyped`, the only case the restore decides |
| `test_add_refuses_a_breach_related_to_another_finding` (10 of 12) | a breach relates only to a breach | one refusal line; `[confirmed-skipped-DUPLICATE]` and `[plausible-fixed-REOPENS]` stay |
| `test_a_breach_is_asked_at_every_round` (5 of 8) | a breach is never defaulted | the lane and round 2 never change the bucket; product round 1 confirmed and plausible, round 3 plausible stay |
| `test_a_breach_the_user_kept_is_asked_with_their_decision_first` (2 of 4) | "skip" first for a kept breach | round 2 confirmed, round 3 plausible |
| `test_a_breach_that_a_fix_brought_in_is_asked_with_fix_first` (2) | a new breach after a fix is asked, "fix" first | `test_add_refuses_a_breach_related_to_another_finding[plausible-fixed-REOPENS]`, which gains the assert `recommended == "fix"` for the new breach |
| `test_consolidate_rejects_a_bad_list_and_writes_nothing` (`not-json`, `not-an-object`) | refused, nothing written | the shared stdin reader: `test_add_validation_rejects[not_json, top_level_not_object]`; not-a-list, unknown key, bad severity stay |
| `test_reconcile_preconditions_use_snapshot` | a RESOLVED check does not cancel a REOPENS | `test_transition_accepted_to_open_on_reopens` (same input) |
| `test_reconcile_precedence_reopens_over_still_present` | REOPENS beats STILL-PRESENT | `test_scenario_2_still_present_and_reopens_repeat_one_transition` |
| `test_reconcile_precedence_still_present_over_resolved_is_one_check` | the note's text | W; duplicate check refs refused in `test_add_validation_check_errors` |
| `test_reconcile_precedence_challenge_twice_merges` | the losers are merged | `test_reconcile_double_reopens_one_transition_one_merged` (the same loop) |
| `test_reconcile_duplicate_of_decided_does_not_transition` | DUPLICATE of a decision changes nothing | `test_add_stores_mode_and_effects`, `test_demoted_repeat_of_demoted_finding_stays_duplicate` |
| `test_reconcile_duplicate_of_superseded_stays_duplicate` | DUPLICATE checked before the redirect | folded into `test_reconcile_superseded_ref_redirects_to_flipflop[FLIP-FLOP]` (a second finding of the same `add`) |
| `test_reconcile_superseded_ref_redirects_to_flipflop` (`REOPENS`) | the redirect | `[FLIP-FLOP]`, `test_redirect_follows_supersede_chain` |
| `test_accepting_flipflop_supersedes_open_ref_in_either_order` (`fix-first`) | supersede | `test_transition_to_superseded_when_flipflop_accepted[accepted]`; `undo-first` stays |
| `test_scenario_3_user_reject_challenged_vs_default_skip_new`, `test_scenario_4_crash_after_add_is_finished_by_triage_not_redone`, `test_scenario_5_fallback_round_then_verified_checks_it`, `test_scenario_6_flipflop_accept_supersedes_and_repost_redirects` | replays | 3: the transition tests and `downgrades_invalid_relation[rejected-default-skip-FLIP-FLOP]`; 4: `test_start_round_refuses_to_discard_a_recorded_round`, `test_triage_decides_a_committed_unfinished_round`, the next-round table; 5: `test_add_validation_check_errors`, the transition tests; 6: the redirect and chain tests |
| `test_show_md_relation_column` | the Markdown table shows the relation | W: a table people read |
| `test_reconcile_downgrades_invalid_relation` (`open-FLIP-FLOP`, `rejected-user-REOPENS`) | downgraded | the same lines as `open-REOPENS` and the final FLIP-FLOP case |
| `test_start_round_discards_untracked_ledger` | an untracked round discarded | `test_start_round_refuses_uncommitted_work_but_not_the_ledger`, `test_an_interrupted_round_is_kept_when_the_base_cannot_be_fetched` |
| `test_start_round_no_change_after_ledger_only_commit` | a ledger-only commit is no change | `test_start_round_no_change_same_head` (its round commits the ledger) |
| `test_start_round_force_full_on_no_change` | `--force-full` passes no-change | `test_start_round_redoes_a_discarded_requested_round`, `test_start_round_check_mode[force-full]` |
| `test_start_round_git_diff_error_counts_as_changed` | a git error counts as a change | `test_start_round_base_unknown_is_full` |
| `test_start_round_round_two_full_round_three_delta`, `test_start_round_forced_full_in_delta_range` | full at 2, delta at 3; forced | `test_start_round_check_mode[round-2, nothing-accepted, text-and-code, force-full]` |
| `test_start_round_merge_commit_since_base_is_full` | a merge makes a full round | `test_start_round_check_mode_needs_a_linear_history` (D5) |
| `test_show_unknown_head_exits_1` (`False`) | an unknown head exits 1 | `True` (the injection, the same branch) |
| `test_next_round_corrupt_ledger_exits_2` | invalid JSON exits 2 | `test_corrupt_ledger_invalid_json_exits_2` (D5) |
| `test_corrupt_ledger_bad_version_or_shape_exits_2` (missing version, `[]`) | exit 2 | `version: 2` and `rounds: {}`, one per raise |
| `test_argparse_errors_exit_1_with_json` (`["bogus"]`, `["show"]`) | usage error | one case per parser level: `[]` and `["show", "--issue", "x"]` stay |
| `test_script_main_entry` | `__main__` calls `main` | L; the script runs as a process in `test_project_prefix.py` and `test_chain.py` |
| `test_empty_keys_records_a_checks_only_round` | a check-only round records its checks | `test_transition_accepted_to_resolved_on_check` (same input) |
| `test_start_round_committed_unfinished_fails` | the refusal and `open` | `test_unusable_working_copy_is_restored_not_kept`, `test_committed_unfinished_reports_changed_since_round` |
| `test_committed_unfinished_error_carries_round` (2), `test_start_round_committed_unfinished_error_keys` | `round` and the key set of the refusal | folded into `test_committed_unfinished_reports_changed_since_round` |
| `test_unusable_working_copy_is_restored_not_kept` (`no-rounds`) | restored | `deleted` (the same path), `corrupt` |
| `test_start_round_roster_follows_the_lane` (`False`) | product roster | `test_start_round_first_round_is_full`, `test_roster_table` |
| `test_start_round_fails_when_the_lane_cannot_be_read` (one case) | no default roster | unreadable labels and a bug without a target stay |
| `test_the_verifier_gets_the_old_content_of_the_deleted_files` | `deleted.patch` | folded into `test_a_full_round_reads_the_diff_of_the_whole_pr_from_git` (same setup) |
| `test_a_delta_round_gives_the_diff_of_the_whole_pr_too` | the delta brief gives the whole-PR command | `test_start_round_brief_names_the_diff_and_the_explained_files`, the full-round test |
| `test_a_delta_round_is_not_opened_either_when_the_base_cannot_be_fetched` | no delta round without the base | `test_start_round_writes_no_round_when_the_base_cannot_be_fetched` (same call), `test_an_interrupted_round…[round-1]` |
| `test_an_interrupted_round_is_kept_when_the_base_cannot_be_fetched` (`round-2`) | the redone round put back | `round-1` (the same line) |
| `test_set_keeps_the_chosen_option_in_the_note` | `user: <option>` note | `test_set_changes_a_settled_finding[another option]` |
| `test_triage_buckets` (9: `round-3-must-fix-reopened`, `round-2-needs-user-nice-to-have`, `round-3-needs-user-nice-to-have`, `challenged-nice-to-have`, `round-3-needs-user-should-fix`, `round-3-flip-flop-should-fix`, `round-3-challenged-should-fix`, `round-3-fallback-should-fix`, `grave-if-true-round-3-with-a-question`) | each, a bucket | `round-3-must-fix` with `test_check_round_reopens_a_fix_that_did_not_land`; `needs-user-nice-to-have`; `flip-flop-nice-to-have`; `test_late_round_without_must_fix_ends_the_loop` (both cases); `grave-if-true-round-1-nice-to-have-with-a-question` |
| `test_triage_accepted_flip_flop_default_cannot_happen_but_supersede_is_shared` | "fix" on a FLIP-FLOP supersedes | `test_transition_to_superseded_when_flipflop_accepted`, the `flip-flop` bucket row |
| `test_next_round_is_read_only` (22) | `next-round` writes nothing | inside each row of `test_next_round_rule_table` (one build per state) |
| `test_next_round_rule_table` (4: `r2-closed-uncommitted`, `r4-extend-uncommitted`, `r5-code-after-resolved-round-2`, `r10-below-cap`) | each, a row | `test_cap_finish_records_closed`; `r4-decided-uncommitted`, `r10-extended` and `test_cap_extend_raises_the_cap_by_one_round` (which takes its `triage` assert); `r5-code-after-clean-round`; `r8-at-cap`, `r10-extended`, `r8-extended-round-5` |
| `test_next_round_ask_user_names_its_findings` (2) | the question's findings | folded into `test_next_round_ask_user_carries_the_question` (same states) |
| `test_cap_finish_without_note` | `closed.note` null | folded into `test_followups_excludes_unverified_stop` (same build) |
| `test_cap_requires_ask_user` (6 of 8) | refused unless ask-user | one check; `no-ledger-finish`, `fix-pending-extend` |
| `test_cap_bad_decision_is_a_usage_error` | argparse choice | `test_argparse_errors_exit_1_with_json` |
| `test_start_round_refuses_to_discard_an_uncommitted_cap_answer` | a cap answer never discarded | folded into `test_cap_extend_raises_the_cap_by_one_round` (same state) |
| `test_start_round_redo_of_a_plain_round_is_unchanged` | a redo records `flags: []` | folded into `test_start_round_discards_dirty_tracked_ledger` |
| `test_followups_keeps_a_challenged_follow_up_skipped_by_default` (2 of 3) | the user's follow-up kept | one path; `round-2` |
| `test_a_default_skip_keeps_the_users_rejection` (`with-a-question`) | kept | `plain`, the bucket row `needs-user-nice-to-have` |
| `test_followups_no_rounds_closed_is_null` | `closed` with no rounds | D2: no command makes that state |
| `test_followup_needs_a_title_and_a_kind_or_a_drop` (2 of 3) | refused | one condition: `--title` without `--kind` stays |
| `test_followup_unknown_or_repeated_key_exits_1` (3 of 5) | refused | `F-999`, `F-001,F-001`: the two branches |
| `test_followup_records_after_a_stop_stay_done` | closed + dirty is done | `test_cap_finish_records_closed` |
| `test_finish_after_a_stop_says_so_and_counts_what_is_left` | the PR comment's text after a stop | W; finish after a stop: `test_a_change_after_the_user_stopped_the_loop_is_no_follow_up` |
| `test_start_round_check_mode` (5: `doc-test-is-code`, `other-test-is-code`, `fixed-no-commit-pinning-test`, `fixed-no-commit-round-2`, `round-4`) | each, check or not | `test_text_only_reads_the_changed_paths` (pins the text prefixes), `text-and-code`, `pinning-test-is-code` with `fixed-no-commit-code`, `test_start_round_fixed_no_commit_declares_a_fix_without_a_commit`, `test_check_round_reopens_a_fix_that_did_not_land` |
| `test_the_context_needs_its_protected_branches` | an internal signature | L; the protected-branch refusals stay |
| `test_a_bad_setting_stops_the_ledger` | exit 2 on bad settings | `test_project_prefix.py::test_every_base_reader_stops_before_its_first_side_effect[review_ledger.py-*]` |
| `test_factory_code_after_a_clean_round_is_done` (`2`) | code after a clean round | `1` (the branch), `test_factory_round_2_resolved_is_done` |
| `test_factory_cap_requires_its_question` (`finish`) | refused | `test_cap_requires_ask_user[fix-pending-*]` (the same line; the lane does not matter) |
| `test_accepted_must_fix_is_one_rule` | an internal helper | L; the factory tests prove the behaviour |
| `test_set_changes_a_settled_finding` (8 of 12) | a change at each moment | 4 stay, every moment and every answer: before close × another option, after close × skip, resolved × follow-up, closed loop × another option |
| `test_a_change_after_the_user_stopped_the_loop_is_no_follow_up` (`False`) | the guard | `True` (the same guard) |
| `test_a_change_on_a_closed_factory_loop_ends_with_the_same_finish` (`skip`) | the same finish | `another option` (the same path), `follow-up` |
| `test_a_change_in_a_product_loop_is_reviewed` (`rejected-user`) | code after a change is reviewed | `accepted-None` (the same rule) |
| `test_set_followup_needs_a_user_rejection` (`by-verifier`) | `--followup` refused with `--by verifier` | D2 and AC-9: no agent passes `--by verifier`; `accepted` and `with-note` stay (added by the implementer) |

#### `test_split_task.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_brief_labels_two_axes` (5 of 6) | labels in any order and spacing; `Refs #N`; a bug refused | `test_targets.py::test_validate_declaration_two_axes`, `test_run_files_the_chain_then_retitles_the_task`, `test_a_brief_keeps_fenced_headings_deeper_headings_and_other_issues`, `MALFORMED["labels-of-a-bug"]`; `kind:feature,target:factory,scale:task` stays |
| `test_check_refuses_a_malformed_section` (13: `section-only-in-a-fence`, `open-fence-in-the-prose`, `a-row-blocked-by-itself`, `empty-follow-ups-value`, `follow-ups-line-as-a-bullet`, `follow-ups-line-indented`, `follow-ups-line-inside-a-sentence`, `labels-after-two-blank-lines`, `labels-with-two-targets`, `labels-without-a-kind`, `extra-heading`, `headings-out-of-order`, `brief-of-slice-1`) | each, a refusal | the case that reaches the same check: the fenced-heading test, `open-fence-in-the-last-brief`, `a-cycle`, `bad-follow-ups-value`, `follow-ups-line-in-bold`, `no-labels`, `test_targets.py::test_validate_declaration_two_axes_refusals`, `missing-heading`, `brief-without-row` |
| `test_check_refuses_a_missing_story` | exit 2 without a story | `test_check_reads_the_story_of_the_issue_by_default` |
| `test_bad_arguments_exit_2` (`--issue 0`, `--nope`) | argparse | `test_create_issue.py::test_bad_link_flag_is_refused_before_creation`; argparse itself; `--check --handover` stays |
| `test_run_keeps_the_line_ending_of_the_task_body` | CRLF kept | `test_issue_links.py::test_retitle_and_mark_writes_title_and_marker_in_one_patch[crlf]` |
| `test_a_failed_creation_after_one_stops_before_the_retitle` (`unparseable-url`) | exit 3 | `test_a_first_creation_with_an_unparseable_url_counts_as_started` |
| `test_started_is_true_when_the_read_of_a_re_run_fails` (`explode`) | `started: true` | `refuse` (the same catch) |
| `test_a_real_run_stopped_before_github_reports_started` (`no-section`, `two-sections`) | `started: null` | `malformed` (the same path) |
| `test_a_number_that_is_not_the_slice_stops_before_any_write` (`not-a-slice`, `slice-of-another-task`) | refused | `another-slice` (the same branch); `test_a_filed_slice_that_was_itself_split_is_adopted` |
| `test_adoption_by_title_needs_the_first_line` | adoption needs title, parent and opening line | `test_issue_links.py::test_filed_already_adopts_by_title_parent_and_opening` |
| `test_a_retitle_that_raises_is_recorded` | `retitle: failed` | `test_a_refused_retitle_is_recorded_and_stops_before_the_hand_over`; `test_retitle_and_mark_never_raises_the_errors_it_expects` |
| `test_an_adopted_slice_whose_links_cannot_be_read_is_recorded` (`explode`) | recorded | `refuse` (the same catch) |
| `test_no_follow_up_is_handed_over_without_a_pick` (`no-line`) | none handed over | `test_check_prints_the_parsed_plan_without_any_gh_call` (`follow_ups == []`) |
| `test_handover_read_failure_exits_1` (`explode`) | exit 1 | `refuse` (the same catch) |
| `test_handover_reads_the_story_of_the_issue_by_default` | the default story | `test_handover_works_without_a_split[no-story]`, `test_check_reads_the_story_of_the_issue_by_default` |

#### `test_issue_links.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_read_without_links` | no links: `None`, `[]` | `test_context.py::test_issue_without_links`, `test_read_links_null_body_is_empty` |
| `test_read_links_passes_stdin_through` | stdin reaches `gh` | `test_context.py::test_parallel_gh_calls_get_devnull_stdin` |
| `test_read_links_unusable_answer_raises_link_error` (`missing-key`) | `LinkError` | `wrong-shape` (the same clause) |
| `test_a_link_github_does_not_show_makes_the_links_unreadable` (2 of 3) | `LinkError` | `test_read_links_unusable_answer_raises_link_error[errors]`, `test_context.py::test_a_link_github_does_not_show_makes_the_links_unknown`; `null-blocker-alone` stays |
| `test_an_error_elsewhere_in_the_answer_is_still_fatal`, `test_an_error_on_the_whole_blocker_list_is_fatal` (2) | fatal | `test_read_links_unusable_answer_raises_link_error[errors]` (the same branch) |
| `test_add_with_every_link_present_posts_nothing` | all `already` | `test_add_posts_only_missing_links`, `test_split_task.py::test_a_re_run_after_a_complete_run_writes_nothing` |
| `test_add_links_a_repeated_blocker_once` | one post | folded into `test_repeated_blocked_by_flags_accumulate` |
| `test_a_vanishing_gh_fails_only_its_link`, `test_a_vanishing_gh_on_the_reread_fails_only_its_link`, `test_a_vanishing_gh_on_an_id_lookup_fails_only_its_link` | an `OSError` fails one link | `test_create_issue.py::test_a_vanishing_gh_mid_linking_keeps_the_added_link`; `test_add_failed_post_whose_reread_fails_is_failed` (the same catch) |
| `test_add_refuses_bad_arguments` (`non-integer`, `zero`) | exit 2 | `test_create_issue.py::test_bad_link_flag_is_refused_before_creation` (the shared `positive`) |
| `test_remove_with_unreadable_links_writes_nothing` (2) | exit 2, nothing written | `test_add_with_unreadable_links_writes_nothing` (the same handler) |
| `test_remove_refuses_bad_arguments` (`blocker-text`, `itself`) | exit 2 | `positive` as above; add's self-blocker |
| `test_read_links_blocker_carries_title_and_state_reason` (3 of 6 nodes) | lower-cased reason | nodes 1, 3, 5 stay; `test_setup_task.py::test_abandoned_blocker_stops` |
| `test_read_links_blocker_node_is_read_strictly` (`no-title`, `no-closed-at`) | read strictly | `no-state-reason`, `reason-not-a-string` |
| `test_read_open_issues_other_error_is_fatal` (5: `non-zero-exit`, `unparseable`, `error-without-path`, `blocker-without-closedAt`, `errors-not-a-list`) | fatal | the shared GraphQL reader in `read_links`' tests; `error-elsewhere`; `test_read_links_blocker_node_is_read_strictly`; `errors-not-a-list` still ends fatal |
| `test_read_open_issues_normalises_state` | casing normalised | `test_read_links_blocker_carries_title_and_state_reason`, `test_read_open_issues_other_repo` |
| `test_fenced_lines_flags_the_delimiter_lines` | lines with their endings | D2: no caller passes them (the branch joins the follow-up); `test_fenced_lines_takes_lines_without_their_ending` |
| `test_retitle_and_mark_with_nothing_to_do_makes_no_call` | `unchanged`, no write | `test_split_task.py::test_a_re_run_after_a_complete_run_writes_nothing` |
| `test_retitle_and_mark_refuses_a_body_edited_meanwhile` | never overwrites | `test_split_task.py::test_a_refused_retitle_is_recorded_and_stops_before_the_hand_over` |
| `test_retitle_and_mark_never_raises_the_errors_it_expects` (`explode-body`) | no raise | `explode-patch` (the same clause) |
| `test_remove_failure_exits_1_and_keeps_the_link` (`explode-id`) | exit 1 | `explode-delete` (the same clause) |

## Acceptance criteria

- **AC-1** — The story's "Classification" holds every group of the three modules, and
  every test function of the base belongs to one group. Verified by: manual check.
- **AC-2** — Every test or case the PR removes from the three modules has its row in
  "Tests removed", with what it proved and the test that still proves it or why it
  no longer needs to be; no row names as "still proven by" a test the PR removes.
  No test is removed but those the table names. Verified by: manual check of the diff
  of `SPHarness/tests/` against the table.
- **AC-3** — `test_review_ledger.py` builds its git repository once per run and
  copies it for each test; the shared starting states are built once per run by the
  script's own commands, inside the first test that needs each, shared by the xdist
  workers under a file lock, renamed into place only once complete, and copied for
  each test; the merge-base stand-in names the template's root commit. Verified by:
  manual check of the fixtures.
- **AC-4** — The module passes with xdist and without it:
  `python SPHarness/scripts/verify.py --quick SPHarness/tests/test_review_ledger.py`;
  `.sph/venv/bin/python -m pytest SPHarness/tests/test_review_ledger.py -c
  SPHarness/pytest.ini --rootdir=. --confcutdir=SPHarness/tests -p no:xdist`, and the
  same with one node id alone; and the full run. Verified by: those commands, and CI.
- **AC-5** — No file changes but `SPHarness/tests/test_review_ledger.py`,
  `SPHarness/tests/test_split_task.py`, `SPHarness/tests/test_issue_links.py` and
  `docs/stories/HAR-12.*`, and `scripts/tests/_trial.py` (D10). Verified by: `git diff --stat origin/main...HEAD`.
- **AC-6** — The ledger module's docstring says what its tests prove and how the
  repository and the states are shared, and no longer calls them a coverage contract.
  Verified by: manual check.
- **AC-7** — The suite is green, and CI's measured run is at or above the 90 %
  tripwire. Verified by: CI.
- **AC-8** — The story's `Notes` give the full run's wall-clock time, before and
  after, measured as D8 says, with the conditions. Verified by: manual check.
- **AC-9** — No kept test sends a verifier answer with `"mode": "fallback"` on stdin,
  nor `set --by default-skip` or `set --by verifier`: the states that need an
  unverified round or a default rejection are built by `add --fallback` and `triage`.
  Verified by: manual check, with `grep -nE 'mode="fallback"|"default-skip"\)|"verifier"\)' SPHarness/tests/test_review_ledger.py`
  finding no such input sent.
- **AC-10** — `Notes for the implementer` lists each kept test that writes its
  starting ledger by hand, with its reason (Design, "Hand-written ledgers kept").
  Verified by: manual check.

## Task breakdown

1. **Measure "before"** on the base, machine quiet (D8). Files: none committed yet.
2. **The shared repository and states** (D1, D6). File:
   `SPHarness/tests/test_review_ledger.py` (its fixtures, `Ledger`, the builders)
   (AC-3, AC-6, AC-9, AC-10).
3. **The cuts of the ledger module**, group by group, as "Tests removed" says. File:
   `SPHarness/tests/test_review_ledger.py` (AC-2).
4. **The cuts of the split and issue-links modules**. Files:
   `SPHarness/tests/test_split_task.py`, `SPHarness/tests/test_issue_links.py` (AC-2).
5. **Keep the story true**: "Tests removed" as done. File:
   `docs/stories/HAR-12.story.md` (AC-1, AC-2).
6. **Measure "after"** and write the times (AC-8).

## Out of scope

- Changing what the scripts do, removing the inputs no real use reaches included
  (the follow-up of D2).
- The other test modules (slices 4 and 5), the selection of tests (slice 6).

## Follow-ups

- "Remove from the harness's scripts what no real use reaches" (D2) — #23, blocked
  by #14; #13 and #14 say to add their lines to it. It lists, in `review_ledger.py`: a verifier answer with
  `"mode": "fallback"` on stdin; `set --by default-skip` and `--by verifier`;
  `followups` with `closed` and no round. Not the guards against a hand-edited
  ledger (D9). In `issue_links.py`: `fenced_lines`
  on lines that keep their line ending (every caller strips it).

### Found during implementation

- D-1 — The fake gh keeps a record nobody reads — `FakeGitHub.stdins` (`SPHarness/tests/_fake_github.py`)
  is written on every fake `gh` call, and its last reader, `test_read_links_passes_stdin_through`, goes with
  this PR; the shared helper belongs to slice 4 (#13), which removes it. Blocked by #12.

## Risks

- A copied repository whose `origin` still points at the template's would let a test
  write into the shared copy, and one test's state leak into another. The copy
  re-points `origin` (Design); AC-4 runs the module with xdist and without it.
- The measures are only as true as the machine is quiet (slice 1's risk): record the
  load average, and redo a run taken under load.

## Notes for the implementer

- **Measured** (tasks 1 and 6), `time python SPHarness/scripts/verify.py --harness-tests`, 10 cores, no other
  `pytest` or `verify.py` running at the start, 2026-12-18:
  - before (the base): 7:30 wall-clock; its measured run 6:54, 4,358 passed, 19 skipped, coverage of
    `SPHarness/scripts` 98.72 %; load average 2.95 at the start.
  - after: 5:26 wall-clock; its measured run 5:06, 4,041 passed, 19 skipped, coverage 98.68 %; load average
    2.57 at the start (the 5-minute average still 10 from other sessions' runs that had just ended).
  - The ledger module alone, without xdist, after: 380 cases, 8:12 summed, the shared states built in it;
    a plain test sets up in 0.04 s (0.33 s before) and runs in about 0.2 s.
- **Hand-written ledgers kept** (AC-10): the kept tests of `test_review_ledger.py` that write their starting
  ledger, or a part of it, by hand, each because no command makes that state, or not cheaply:
  - an older format: `test_a_ledger_without_a_lane_runs_the_product_loop` (no `lane`),
    `test_add_settled_follows_a_reopening` (no `settled`);
  - a head unknown after a rewritten history: `test_start_round_base_unknown_is_full`,
    `test_start_round_base_not_ancestor_is_full`, `test_show_head_git_error_is_null`, the row
    `r6-unknown-head-is-not-a-change` of `test_next_round_rule_table`;
  - ids past 999: `test_ids_are_sequential_and_widen_past_999` (999 findings through the commands);
  - a history read in its order: `test_followups_late_should_fix_reads_the_latest_decision`;
  - follow-up records: `test_followups_survive_triage_and_cap`, and the corrupt ones of
    `test_followups_malformed_record_list_exits_2`;
  - a superseded finding whose superseder is not live: `test_reconcile_superseded_without_live_superseder_downgrades`;
  - a decision on an open settled finding: `test_a_user_decision_on_an_open_settled_finding_keeps_it_out_of_the_list`
    (the question flag cleared on the reopened finding);
  - a corrupt or unusable ledger, the subject itself: `test_corrupt_ledger_invalid_json_exits_2`,
    `test_corrupt_ledger_bad_version_or_shape_exits_2`, `test_unusable_working_copy_is_restored_not_kept[corrupt]`;
  - the guards against a hand-edited ledger (D9): a loop of superseded findings,
    `test_chain_cycle_without_live_head_downgrades`; a finding left open outside its round,
    `test_reconcile_downgrades_invalid_relation[open-DUPLICATE, open-REOPENS]`.
- **The shared states** of `test_review_ledger.py` are the `State` constants after its fixtures: each names
  its parent and its steps, real commands. A test loads one into its fresh copy (`led.load`); the first test
  of the run that needs it builds it under its lock. A test that needs a state on top of another fixture's
  (`based` with a factory round) plays the steps itself.
- The per-test durations of the ledger module on the base, measured while planning
  (no coverage, `-n auto`): 1:44 wall, 1,001 s summed, 204 s of it setup. The
  biggest: `test_triage_buckets` 73 s, `test_next_round_is_read_only` 68 s,
  `test_next_round_rule_table` 60 s, `test_start_round_check_mode` 42 s,
  `test_add_validation_rejects` 33 s, the three breach cross-products 67 s.
- Doc drift: no page under `docs/product/` covers these test files
  (`check_doc_drift.py --paths` on them prints nothing).
- `docs/stories/HAR-12.story.md` is outside the product implementer's edit scope and
  expected (task 5).
