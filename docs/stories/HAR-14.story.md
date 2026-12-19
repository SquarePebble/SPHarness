# HAR-14 — Make the harness's full test run faster

Slice 5 of HAR-6, split in two: this story is the first part (section `Split`).

## Problem

The full run of the harness's tests (`verify.py --harness-tests`) takes about 3:08 on the
maintainer's machine (pytest's time of its measured run; the copy and the second run add a
few seconds), for a goal of about two minutes. The last cuts of HAR-13's chain
removed tests without shortening it. Measured while planning, test by test, with the
worker, the start, the duration and the processor time of each:

- **The work is badly shared.** Ten workers: eight end between 2:13 and 2:34, the last one at
  3:04. xdist hands the tests out in advance, and the slowest ones, neighbours in their
  modules (`test_chain.py`, `test_update_harness.py`), fall on one or two workers.
- **Coverage costs no wall-clock time that the measure can see**: 185 s with it, 187 s
  without.
- **What costs is the processes started**: 546 s of processor time in child processes
  against 198 s in the tests themselves. The machine starts about 420 `git` processes a
  second at most, ten at a time.
- **The same thing is built again and again.** The nine tests of the
  harness's move and the seven cases of the chain each install the harness in the sample from
  nothing. About 300 cases each render every agent, 0.2 s a time, for ten sets of labels.
- **The earlier figures hold two errors.** The machine went to sleep for 77 s during one
  measured run, which the wall clock counts and pytest's clock does not; and it has no fan,
  so runs made one after the other get slower, by 10 to 20 %.

Nine modules hold nearly all the time that the earlier slices left:

| Module | Cases | Time in the full run, summed |
|---|---|---|
| `test_chain.py` | 7 | 152 s |
| `test_update_harness.py` | 9 | 126 s |
| `test_run_reviewers.py` | 51 | 50 s |
| `test_render_agents.py` | 173 | 42 s |
| `agents/test_planner_variants.py` | 150 | 31 s |
| `agents/test_principles.py` | 83 | 14 s |
| `test_harness_select.py` | 72 | 14 s |
| `test_bricks.py` | 16 | 10 s |
| `docs/test_on_demand_docs.py` | 46 | 6 s |

They sum 445 s of the 1,439 s of all the tests. The other modules of this task sum about
50 s over ten workers: cutting them makes the suite easier to read, not faster. They are
slice 2.

## Goal

The full run takes about 2:35, measured as D8 says: the tests are shared between the
workers as they go, what many tests need is built once per run, and the nine modules above
keep one test for each contract, each rule of the method and each past failure. The scripts
do not change.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The task is split in two: this slice makes the run faster, slice 2 cuts the fast modules (the user, intake). | Two perimeters that each ship alone; 2,307 cases are too many for one review, and the second part gains no time. | One task. |
| D2 | Only the modules that no earlier slice owns are touched; the ledger's and the finish's tests, over 40 % of the time, are not reopened. About 2:35 is enough: the goal of two minutes is dropped, and no follow-up is filed for it (the user, intake, then after round 1 with the measured figure). | They were cut and reviewed already. The user was first told to expect 2:15; the prototype then measured 2:35 (`Notes`). | Reopening them to aim at 2:00, here or in a follow-up. |
| D3 | The tests are handed out with xdist's `--dist worksteal`, set in `SPHarness/pytest.ini` (the user, intake: the better sharing of the tests is part of the slice they chose). | A worker that has nothing left takes tests from another. It is a setting of the tests, so no script changes; a run without `-n` accepts it, tried while planning. It reaches the projects too, whose runs of the harness's tests read the same file. | The option in `verify.py`, a script; ordering or grouping the tests by hand, which must be kept up. |
| D4 | The sample with the harness installed is a shared state, built once per run for each of its two forms (a directory, a submodule) and copied for each test: the three chain tests that start from an installed submodule, the two cases that replace the directory, and the tests of the harness's move. `test_the_chain_runs_on_a_project_that_holds_this_harness_alone` still installs it by itself, in both its cases (planner's call). | 14 installations become 2. Tried while planning: all 16 tests pass on the copies. The chain's main test is the proof of the installation itself. | Keeping each installation; a state for the chain's main test too, which would no longer prove it. |
| D5 | The submodule of a sample is added by a `file://` address, and a copied state maps that address too; the limit that `copy_state` documents, a copy that cannot clone its submodule again, goes (planner's call). | `git clone` takes a plain path as it is written, and applies `insteadOf` to an address: tried while planning, this repository's own tests (`scripts/tests/`) included. D4 needs it: a setup clones the submodule in the new worktree. | Rewriting the committed `.gitmodules`, which changes the commits of the copy. |
| D6 | The agents rendered for the sample with a given set of labels are rendered once per run, and read by every test that only reads them. The render with no task bound stays as it is, once per worker (`rendered_root`, `agents_dir`), and the tests that only read one take it there. A test that needs another prefix, base, page, template or work directory still renders its own (planner's call). | About 300 renders become nine for the run and one per worker, and no test of a rule on the rendered agents goes. `rendered_root` is a tree that other tests use, and whose path one of them finds in an agent: it cannot be a shared state, which is built under another name. | Every render once per worker: ten workers would each make ten; moving `rendered_root` to the shared states. |
| D7 | In the nine modules, the tests and cases of the table "Tests removed" go; a test of a rule on the rendered agents (`SPHarness/tests/agents/`, `docs/test_on_demand_docs.py`) never does (the issue, scope). | The rule of `SPHarness/docs/rules.md`, "Tests". | — |
| D8 | The time is the one of `verify.py --harness-tests`, its two runs and its copy included, before and after on one machine: plugged in, prevented from sleeping, with no other `pytest` or `verify.py`, the load below 3, and after a pause that lets it cool. `Notes for the implementer` gives the commands. The wall clock and pytest's time of the measured run are both recorded; the second is the one to set against 3:08 and 2:35 (planner's call). | Sleep and heat explain differences as large as the gain. | The earlier slices' conditions, the load alone. |
| D9 | A line that no real use reaches loses its test and is added to #23, one entry per script (the issue, scope). In `render_agents.py`: the `OSError` of `_current_branch` (a machine without git); `render_all` with no `context`, or with one that holds no `model`; the `model` override of `build_render_context`, which no caller passes; the `OSError` of `_discover_stems`; the `OSError` of a template that cannot be read. | The rule of "Tests". The synthetic tests still pass a model by hand: #23 decides. | — |
| D10 | The gain of a shared executable for the fakes written by each test is left out (planner's call). | The first start of a new script costs 85 ms, against 13 ms afterwards, but ten workers pay it side by side: 1 or 2 s of the run at most. | Sharing them through links. |

## Contracts

### Changed

- **C-1 — `SPHarness/pytest.ini`**: `addopts` gains `--dist worksteal`. Every run of the
  harness's tests by `verify.py`, and any run that reads this file, hands out its tests that
  way; a run without `-n` stays in one process.

## Design

### The sharing (`SPHarness/pytest.ini`)

One line of `addopts`, with a comment that says why. `SPHarness/docs/quality-gate.md`, where
it describes the run (`-n auto`), says that an idle worker takes tests from the others.

### The shared states

- `SPHarness/tests/_sample.py`: `make_submodule` adds the submodule by `file://`, and
  `copy_state` writes the mapping for that address beside the one for the path. The
  docstrings of `copy_state` and of `test_harness_submodule.py`'s `harness` fixture no longer
  say that a copy cannot clone again. The tests of that module that build their own submodule
  for this reason stay as they are.
- `SPHarness/tests/test_chain.py`: a helper gives a copy of the installed sample, with its
  fake GitHub, which already holds the labels that the installation made. The state holds the
  sample alone: the files of the fakes are beside it, made for each test. It holds no absolute
  path outside git's own files, and no link (the rule of `built_state`).
- `SPHarness/tests/test_update_harness.py` starts from the same helper, then puts its own
  `gh`, its own GitHub state and its own interpreter in place. That state starts with the four
  labels that the installation made, which `check_project.py` looks for.
- `SPHarness/tests/agents/_rendered.py`: a function gives the agents' directory of the sample
  rendered for a set of labels, built once per run under the same lock as the shared states; for
  no task bound, it gives `agents_dir()`. It is read, never written to or copied. The agents name
  the directory where they were rendered, which is renamed once built: a test that reads that
  path renders its own (`test_bound_render_prints_the_task_values`). The directory's name is a
  hash of the labels (`state_key`), since the prompts print it and some tests refuse a label in
  them.

### Classification

Protects: **C** a contract of the script, **R** a rule of the method that the agents follow,
**F** a past failure, **W** a message's wording that is no contract, **L** a line kept for
coverage.

| # | Group | Protects | Plan |
|---|---|---|---|
| CH-1 | `test_chain.py`: the whole chain, the versions of a submodule, the replacement of the directory | C, R, F | every test stays; D4 |
| UH-1 | `test_update_harness.py`: `start` (four tests) | C, R | stay; D4 |
| UH-2 | `move`, `sync`, `handoff`, the rollback (five tests) | C, R, F | `move` and `sync` become one test; D4 |
| RR-1 | `test_run_reviewers.py`: the account, the pace rule, the messages | C, R | 5 cases go |
| RR-2 | The refused credits and the marker | C, R, F | 1 case goes; 3 of the 6 unreadable markers go |
| RR-3 | The batch, its reports, its deadline, its end | C | stay |
| RR-4 | The refusals, the settings, the denied command | C, R | 2 cases go |
| RA-1 | `test_render_agents.py`: the context (names, paths, base, lookups) | C | 7 tests and 6 cases go |
| RA-2 | The current branch | C, L | 4 tests go |
| RA-3 | The mechanics of a render on synthetic templates | C, L | 11 tests and 5 cases go |
| RA-4 | The command | C | 2 tests go |
| RA-5 | The real templates: the rules on every rendered agent | R | all stay, 1 case folds; D6 |
| HS-1 | `test_harness_select.py`: the import closure, the selection, on sample trees | C | stay |
| HS-2 | The same on the harness's own tree | C | 3 tests go |
| BR-1 | `test_bricks.py`: where a brick is, how it starts, its environment, the changes it is handed | C, R | stay |
| BR-2 | A brick runs on the project's environment | C, F | 3 cases go |
| AG-1 | `agents/test_planner_variants.py`, `agents/test_principles.py`, `docs/test_on_demand_docs.py` | R | all stay; D6 |

### Tests removed

About 610 cases become about 555. The implementer checks each row against the code, corrects
one that the code proves wrong, and adds a row for any other removal. A removed case is named
by its id or its values on the base. A bare test name is in the same module.

#### `test_update_harness.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_the_move_stages_the_version_and_its_new_notes` | `move`: the version staged, its notes, run again, no version line | folded into `test_sync_runs_on_the_published_files_alone_and_sums_the_move_up`, which makes the same move first |

#### `test_run_reviewers.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_pace_rule_picks_the_account` (`day-1-on-its-line`, `day-1-above`) | the line of day 1 | `day-2-on-its-line`, `day-2-above`: the same comparison, which shows the multiplication too |
| same (`five-hour-used-up`) | 100 % of the window | `five-hour-at-the-limit` (the same comparison) |
| same (`probe-within`) | the probe on its line, its day read from the week's reset | folded into `usage-failed`, whose probe answers `limits(0.30)` |
| same (`probe-failed`) | no measure: the credits | `no-event`; `test_the_message_gives_the_measure_or_says_there_is_none` |
| `test_refused_key_falls_back` (`silent-after-init`) | a run that stalls after its first event | `system-events`, which holds that event and others |
| `test_marker_holds_the_key_back` (the contents `[]`, `{"retry_after": 3}`, `{"retry_after": "soon"}`) | an unreadable marker rests nothing | `not json`, `{}` and the date with no time zone: one `except` |
| `test_a_refused_setting_starts_nothing` (the value `3`, the trailing comma) | a bad value; a file that is no JSON | the key in the tracked file, no longer parametrized; the contents: `test_project_settings.py` (`reviewer_api_key_helper`, `test_bad_settings_name_the_file`) |

#### `test_render_agents.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_current_branch_ok` | the branch is read | `test_the_render_reads_the_prefix_of_the_work_dirs_project` (a real branch) |
| `test_current_branch_nonzero`, `test_current_branch_empty` | outside a repository, or on a detached head: no branch | every unbound render of this module, in a directory that is no repository; a detached head gives the same `None` |
| `test_current_branch_oserror` | no `git` on the machine | D9, #23 |
| `test_context_default_model_is_policy`, `test_render_model_scalar_and_mapping`, `test_render_mapping_leaves_an_unnamed_stem_on_the_policy` | the `model` override | D9, #23; the policy: `test_claude_frontmatter_contract` |
| `test_context_branch_main_is_unbound` | a branch that is no task's | `test_context_names_read_their_own_branches` (its second half) |
| `test_context_labels_none_lane_none` | no labels, no lane | `test_context_lookup_failed_nonzero` |
| `test_the_default_base_is_main`, `test_the_label_gives_the_base` | the base from the setting; from the label | `test_the_real_templates_name_main_by_default`; `test_the_setting_gives_the_base` (its labelled context) |
| `test_bad_settings_are_a_render_error` | settings that are no JSON | `test_a_bad_setting_is_a_render_error` (one `except`) |
| `test_render_context_carries_the_phase_words` | the phases' words reach the templates | every render of the real templates: an undefined name stops it |
| `test_a_setting_that_ships_the_harness_moves_it_to_the_product` (`SPHarness`) | the place without its `/` | `test_targets.py::test_a_setting_that_ships_the_harness_makes_it_product` (both forms) |
| `test_paths_that_cannot_be_used_stop_the_render` (no file; a place of the harness listed) | each bad content | the unknown target, no longer parametrized; the contents: `test_project_settings.py::test_missing_paths_are_an_error`, `test_targets.py::test_the_harness_is_listed_under_shipped_only` |
| `test_bad_base_labels_are_a_render_error` (two labels; a task's branch) | each bad label | `base:a..b`, no longer parametrized; the contents: `test_task_base.py` (`from_labels`) |
| `test_a_bad_setting_is_a_render_error` (`SMP_12`) | a task's branch as the base | `a..b`, no longer parametrized; `test_task_base.py::test_a_bad_base_has_a_problem` |
| `test_render_deterministic` | two renders give the same bytes | nothing in a render is random or dated |
| `test_render_underscore_files_skipped` | a file that starts with `_` is no agent | `test_render_custom_delimiters_and_macro` (the exact list written) |
| `test_render_writes_nothing_to_stdout` | the output stays the caller's | `test_chain.py`: the JSON of `next_step.py` and `setup_task.py`, which render |
| `test_render_context_none_defaults`, `test_render_context_missing_model_key_applies_policy` | a context not given, or without a model | D9, #23; a stem with no policy row: `test_policy_error_precedes_any_write` |
| `test_render_unreadable_template_wrapped` | a template that cannot be read | D9, #23; the same `except`: `test_render_load_time_template_error_wrapped`, `test_render_non_utf8_template_wrapped` |
| `test_render_parent_load_error_wrapped` | an error while rendering is a `RenderError` | `test_render_strict_undefined` (the same `except`) |
| `test_render_discover_oserror_wrapped` | a directory that cannot be listed | D9, #23 |
| `test_atomic_write_parent_is_file_wrapped` | a file that cannot be written | `test_render_atomic_write_failure_leaves_no_temp` (the same `except`) |
| `test_a_missing_required_page_stops_the_render` (five of its eight cases) | each page, absent or a directory | `absent-rules`, `absent-all`, `a-directory-all`: one loop over the pages |
| `test_main_render_error` | exit 1 and the error on stderr | `test_the_command_names_the_missing_page` |
| `test_the_cli_stops_on_a_bad_setting` | exit 2 on a bad base | `test_project_prefix.py::test_every_base_reader_stops_before_its_first_side_effect[render_agents.py-tracked-bad-value]` |
| `test_the_tripwire_names_an_agent_past_its_limit` (one of two) | the limit of a phase agent; of a sub-agent | one test that pads both templates and reads both messages |

#### `test_harness_select.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_a_child_import_of_sessions_is_selected` | an import in a child's code, on the real tree | `TestClosure::test_a_child_process_that_imports_the_module_by_name` |
| `test_a_module_imported_in_process_selects_its_tests` | an import in a test's own code, on the real tree | `TestClosure::test_a_test_module_that_imports_the_script_in_its_own_code` |
| `test_a_script_change_selects_every_script_guard` | a script selects the guards, on the real tree | `test_below_half_gives_the_modules`; the list itself: `test_the_guard_lists_name_the_modules_that_scan_the_files` |

#### `test_bricks.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_a_brick_uses_a_package_the_harness_does_not_have` (`quick`, `full`, `after-merge`) | the project's environment in each mode of `verify.py` | `commit`, which starts the brick twice, no longer parametrized: one function starts them all (`bricks.run`); which verb each mode runs: `test_verify.py` |

## Acceptance criteria

- **AC-1** — A run of the harness's tests with several workers uses work stealing, and a run
  without `-n` still passes. Verified by: manual check: `verify.py --harness-tests`'s command
  with `-v` prints `WorkStealingScheduling`, and one test run by the direct command of
  `SPHarness/docs/quality-gate.md`, "One test, to debug it", passes
  (`.sph/venv/bin/python -m pytest <node id> --confcutdir=SPHarness/tests`).
- **AC-2** — A copied state clones its submodule again, from its own origin. Verified by:
  `SPHarness/tests/test_sample.py::test_a_copy_pushes_into_its_own_origins_and_leaves_the_state_alone`,
  which gains that clone.
- **AC-3** — The harness is installed at most four times in a run: once per form for the shared
  state, and once in each case of the chain's main test. The sample's agents are rendered once
  per run for each set of labels, and once per worker with no task bound. Verified by: manual check of the code, and the green suite.
- **AC-4** — Every test of `agents/test_planner_variants.py`, `agents/test_principles.py` and
  `docs/test_on_demand_docs.py` is there, with its cases and its asserts; in `test_chain.py`
  only how a test gets its installed sample changes, no case and no assert. Verified by: manual check of the diff, and the number of cases
  collected in these four modules, equal on the base and on the branch.
- **AC-5** — The table "Tests removed" holds every test and case that the branch removes, and
  each test that it names as still proving something exists. None of the tests that the four
  comments of #14 ask to keep is removed. Verified by: manual check.
- **AC-6** — No script of `SPHarness/scripts/` changes. Verified by: `git diff --stat
  origin/main...HEAD -- SPHarness/scripts` is empty.
- **AC-7** — `SPHarness/docs/quality-gate.md` says how the tests are handed out, and, in "The
  sample project", that the agents rendered for the sample are shared too, read and never
  copied, so that they alone may hold the path where they were built. Verified by: manual check.
- **AC-8** — The lines of D9 are added to #23. Verified by: manual check of the issue.
- **AC-9** — `Notes` gives the full run's time before and after, pytest's and the wall clock's,
  measured as D8 says, against the 2:35 of D2, and against the two minutes that the issue named, which D2 drops.
  Verified by: manual check.
- **AC-10** — The suite is green, and CI's measured run is at or above the 90 % tripwire.
  Verified by: CI.

## Task breakdown

1. **Measure "before"** (D8), on the base. File: this story's `Notes`.
2. **The sharing** (D3): `SPHarness/pytest.ini`, `SPHarness/docs/quality-gate.md` (AC-1, AC-7).
3. **The `file://` address** (D5): `SPHarness/tests/_sample.py`, `SPHarness/tests/test_sample.py`,
   the docstring of `SPHarness/tests/test_harness_submodule.py` (AC-2). The test first.
4. **The installed state** (D4): `SPHarness/tests/test_chain.py`,
   `SPHarness/tests/test_update_harness.py` (AC-3, AC-4).
5. **The shared renders** (D6): `SPHarness/tests/agents/_rendered.py`,
   `SPHarness/tests/agents/test_planner_variants.py`, `SPHarness/tests/agents/test_principles.py`,
   `SPHarness/tests/test_render_agents.py`, `SPHarness/docs/quality-gate.md`;
   `docs/test_on_demand_docs.py` follows through `agents/test_principles.py` (AC-3, AC-4, AC-7).
6. **The cuts** (D7): `SPHarness/tests/test_run_reviewers.py`,
   `SPHarness/tests/test_render_agents.py`, `SPHarness/tests/test_harness_select.py`,
   `SPHarness/tests/test_bricks.py`, `SPHarness/tests/test_update_harness.py` (AC-5).
7. **#23** (D9, AC-8), then **measure "after"** (AC-9).

## Split

This task holds two perimeters that each ship alone: the time of the full run, which nine
modules and the sharing of the tests decide, and the cuts of the fast modules, which make the
suite easier to read and save almost no time. One PR over 2,307 cases cannot be reviewed. The
issue was opened as "Cut the rest of the harness's tests".

Follow-ups handed over: none

| Slice | Issue | Delivers | Blocked by |
|---|---|---|---|
| 1 — Make the harness's full test run faster | #14 | the full run at about 2:35 instead of 3:08: tests shared between the workers as they go, the installed sample and the rendered agents built once per run, the nine slow modules cut | — |
| 2 — Cut the harness's fast tests that prove nothing relied on | #45 | the other modules that no earlier slice owns, cut to what is relied on | #14 |

### Brief of slice 2 — Cut the harness's fast tests that prove nothing relied on

Labels: `kind:feature,target:product`

#### Why this exists

The harness's tests are cut, module after module, to what users and projects rely on:
principle 9 of `docs/product/principles.md`, and the rule of `SPHarness/docs/rules.md`,
"Tests". The modules left are the fast ones: about 1,200 cases in 27 modules, and about 290 in the
guards, which take about 50 s in all, shared between ten workers. Many prove a message's wording, a line of coverage, or what
another test already proves. Cutting them makes the suite easier to read and to change; the
full run gets almost no faster, and that is not the goal here.

#### Scope

- In `SPHarness/tests/`: `test_project_settings.py`, `test_task_names.py`, `test_targets.py`,
  `test_task_base.py`, `test_check_doc_drift.py`, `test_lane_check.py`, `test_models.py`,
  `test_sync_project.py`, `test_what_next.py`, `test_create_issue.py`, `test_fetch_issue.py`,
  `test_utils.py`, `test_sph_utils.py`, `test_gate_helpers.py`, `test_session_guard.py`,
  `test_sweep_sessions.py`, `test_no_real_sessions.py`, `test_verify_lock.py`,
  `test_harness_run.py`, `test_working_directory.py`, `test_sample.py`,
  `test_github_workflows.py`, `test_issue_templates.py`,
  `test_gitignore_claude_local_settings.py`, `launchers/test_sessions.py`,
  `launchers/test_next_step_unit.py`, `launchers/test_phase_mapping.py`. Four of them hold
  about 700 of the cases (settings, task names, targets, base): whoever plans this decides
  whether it is one PR or two.
- Kept, their cases reduced at most: the guards that enforce a rule of the method
  (`test_project_check_guard.py`, `test_base_branch_guard.py`, `test_project_traces.py`,
  `test_no_past_task.py`, `docs/test_doc_links_resolve.py`, `docs/test_agent_dir_links.py`, and the `*_project.py` modules).
  The tests of the rules on the rendered agents (`agents/`) are not touched.
- First, in the story, the groups of these modules classified by what each protects: a
  contract of a script, a rule of the method, a past failure, a message's wording, a line of
  coverage. Then the tests merged or deleted under the rule.
- The story lists each removed group: what it proved, and where it is still proven or why it
  no longer needs to be. No contract of a script and no rule of the method loses its last
  test.
- Earlier slices rely on tests of these modules as the last proof of what they removed: the
  comments of #14 list them, one comment per slice. None is removed without a new proof. The
  table "Tests removed" of `docs/stories/HAR-14.story.md` adds some, mostly in
  `test_project_settings.py`, `test_targets.py` and `test_task_base.py`.
- A line that no real use reaches loses its test and is added to #23, one entry per script;
  the guards against a hand-edited or corrupt state keep their tests.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests that
  covered lines and no real use, the maintainer is asked whether to lower it.
- Out of scope: changing what the scripts do; the time of the full run.

#### Done when

- The classification and the list of removed groups are in the story.
- The guards and the tests of the rendered agents are kept.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.

## Out of scope

- The fast modules (slice 2); the modules of the earlier slices (D2).
- Changing what the scripts do, and the entries of #23.

## Risks

- A shared state that a test changes would break its neighbours. A test writes to its copy of
  the installed sample only, and never to a shared render.
- The time depends on the machine's heat and sleep: without D8's conditions the figures
  cannot be compared.

## Notes

**The measure of D8**, before and after, on a Mac17,4 (Apple M5, 10 cores), plugged in, each run started with the load
below 3 and the fixed calculation within 3 % of its best. The base is `e01c114`.

| Pair | Tree | pytest's time, measured run | pytest's time, second run | Wall clock | Processor time (user) | Coverage |
|---|---|---|---|---|---|---|
| 1 | before | 179.1 s | 4.6 s | 184.7 s | 423 s | 93.73 % |
| 1 | after | 164.3 s | 16.5 s | 181.6 s | 377 s | 93.67 % |
| 2 | before | 196.7 s | 16.9 s | 214.5 s | 448 s | 93.73 % |
| 2 | after | 162.5 s | 16.2 s | 179.6 s | 389 s | 93.67 % |

- **Pair 2 is the one to read.** In pair 1 the two sides were not alike: pytest keeps the directories of its last three
  runs and deletes an older one inside its own time, and the "after" run was the one that deleted a full run's. In pair 2
  each tree was a fresh clone, with an empty temporary directory.
- **The result**: 2:42 instead of 3:17, a ratio of 0.83, the prototype's being 0.82. It is 7 s above the 2:35 of D2, and
  42 s above the two minutes that the issue named, which D2 drops. One run of the base varies by 18 s between the pairs,
  so a figure of one run is good to about 10 %.
- **The second run** (the project checks, 19 tests) takes 5 s alone, and took 16 s after a full run in three cases of
  four, on the base as on the branch. No test of it is longer then; the cause was not found.

**What the code proved wrong in the plan.** D5 says that D4 needs the `file://` address for the setup's clone. A copy's
setup already worked without it: it clones by the address in the main checkout's `.git/config`, which `copy_state`
re-points. A new clone of the project, which reads the committed `.gitmodules`, did not: this is what the test of AC-2
checks. The decision stands, since the limit is gone.

**The cases**: the nine modules went from 607 to 556, the suite from 3,723 to 3,672. `test_render_agents_project.py`,
outside the nine, reads the shared renders too, as D6 says of every test that only reads them.

**The prototype**, measured while planning in a throwaway copy, both runs one after the other
in the conditions of D8, on a Mac17,4 (Apple M5, 10 cores):

| Tree | Tests | pytest's time | Wall clock | Coverage |
|---|---|---|---|---|
| The base | 3,704 passed, 19 skipped | 188.8 s | 189.1 s | 94 % |
| The prototype | 3,689 passed, 19 skipped | 155.1 s | 155.3 s | 94 % |

These runs are pytest's measured run alone, in a copy of `SPHarness/`, without the copy's time
nor the second run. The prototype held D3, D4, D5, D6 for the three agent modules and nine tests
of `test_render_agents.py`, and 15 removed cases, three of which the review put back. The processor time of the tests fell by 88 s, but the modules that it
does not touch then waited longer for one another, so the sum of the durations fell by 102 s
only. The cuts left to make are mostly in tests that cost little: they should change the time by
a few seconds at most.

## Notes for the implementer

- Serve the shared render's directory through one function, and let `_render` of the two agent
  modules and the reading tests of `test_render_agents.py` call it; the helper of the bound
  render in `test_render_agents.py` stays for the tests that render their own.
- `test_an_optional_page_is_named_only_when_it_exists` renders the same agents several times for
  one state of the pages: one render per state is enough, and the first state is the shared one.
- The id `absent-rules` of `test_a_missing_required_page_stops_the_render` is named by an earlier
  story: keep it.
- `test_sync_runs_on_the_published_files_alone_and_sums_the_move_up` publishes its first version
  without a notes page; the folded test needs the one that `move`'s test gave it.
- The measure of D8, for "before" and "after" alike. The pause ends when the load is below 3 and
  this fixed calculation is within 3 % of the best time it gave (about 63 ms on the Mac17,4 of
  the prototype):

  ```bash
  .sph/venv/bin/python -m timeit -n 1 -r 5 'sum(i * i for i in range(3_000_000))'
  caffeinate -i /usr/bin/time -p python SPHarness/scripts/verify.py --harness-tests
  ```

## Follow-ups

### Found during implementation

- D-1 — A test run deletes the directories of earlier runs in its own time — pytest keeps the directories of the last
  three runs and deletes the older ones when it ends. A run of the project checks that deleted one of 100,000 files took
  8.7 s instead of 4.9 s. A setting of `SPHarness/pytest.ini` (`tmp_path_retention_policy`) could keep the failed tests'
  directories only. Free.
