# HAR-36 — Cut the tests of the installation, the gate and the release

Slice 4 of HAR-13 (its story, section `Split`), the last one of the chain.

## Problem

The tests of the installation, the gate and the release hold 444 cases in six modules
(~4,180 lines): `test_verify.py` (157 cases), `test_check_project.py` (68),
`test_release.py` (62), `test_harness_env.py` (55), `test_harness_submodule.py` (52),
`test_project_prefix.py` (50). They hold tests that another test already proves, and wide
parametrizations whose extra cases take the same path: the release's bad settings are 12
cases for two places that read them, the usage errors of `verify.py` 14 cases for four
rules.

Measured while planning on the base, serially, on a quiet machine (load average 2.6), the
six sum 120 s:

| Module | Cases | Time | What costs |
|---|---|---|---|
| `test_harness_submodule.py` | 52 | 51.8 s | each test makes the harness a submodule: 0.65 s, where a copy of one costs 0.12 s |
| `test_check_project.py` | 68 | 22.8 s | a whole check, about 0.17 s, for each state a test reads of the same tree |
| `test_verify.py` | 157 | 14.5 s | 6.1 s of it in four cases that sleep |
| `test_project_prefix.py` | 50 | 13.3 s | a script as a process for each case |
| `test_release.py` | 62 | 12.2 s | 10.7 s of it in six submodule cases |
| `test_harness_env.py` | 55 | 5.0 s | one real `venv` and `pip` |

## Goal

The six modules keep one test for each contract of their scripts, each rule of the method
and each past failure, and nothing else; the harness made a submodule is built once per
run and copied. The scripts do not change.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The perimeter is the six modules and their own fixtures, and the rule of D13 in `SPHarness/docs/rules.md`. `_sample.py`, `conftest.py` and the other modules do not change (planner's call). | The shared states of slice 1 are enough as they are; no other file names a test of these modules but past stories, which stay as they were written. | Moving helpers to `_sample.py`. |
| D2 | In `test_harness_submodule.py`, the sample with the harness as a submodule is one shared state, built once per run and copied for each test (`built_state`, `copy_state`). Three places keep building theirs: `test_a_fill_that_failed_after_the_clone_is_finished_by_the_next_one`, `test_a_recorded_commit_that_is_not_here_counts`, and the tests of a directory that became a submodule (`_replaced`) (planner's call). | Tried while planning on a throwaway copy: 50 of the 52 cases pass on a copied state, and the two named tests fail. They clone the submodule again, which a copy cannot do (the docstring of `copy_state`); `_replaced` ends on such a clone too. | Registering the submodule in the state so that `_replaced` can be copied: the test would no longer start from what a pull leaves. |
| D3 | No shared state for the submodule tests of `test_check_project.py` and `test_release.py`, whose cases are cut from 10 to 6, nor for the synced project of `test_check_project.py` (planner's call). | A state would save about 0.6 s for each of the 6 submodule tests, spread over 10 workers. Since the sample is a copy, the fixture `project`, its sync included, costs 0.05 s a test: what costs there is the check itself (D4). | Three more states. |
| D4 | A test of `test_check_project.py` that reads several states of the same tree runs the check once: `Checked` gives every state of one run. A test that changes the tree checks again (planner's call). | The check renders every agent and starts `bash` and `git`; running it again on an unchanged tree proves nothing. | Replacing the render by a fake: the tests would no longer run the script as it is. |
| D5 | The give-up of a run that waits for the machine's lock stays proven for the four heavy runs; that the limit never stops tests already started is proven for `--commit` alone, in a test of its own (planner's call). | Each run has its own line that stops on a give-up; the limit is counted by `verify_lock.py`, the same for all. The half that sleeps runs once instead of four times. | Cutting the give-up to two runs. |
| D6 | In `test_project_prefix.py`, each script runs once as a process on settings that cannot give the prefix, with the key in the local file; the file that is not JSON is left to the tests of the settings. Each reader of the base runs once, but `finish_task.py`, which runs on its three inputs (planner's call). | What each script owes is to stop before its first side effect; which settings are bad is decided in one place, `task_names.require_names` and `task_base.require_setting`, which have their own tests. `finish_task.py` calls neither. | One process for each script and each bad content. |
| D7 | The tests that earlier stories name as "still proven by" stay: HAR-13's `test_project_prefix.py::test_every_script_stops_before_its_first_side_effect` (`finish_task.py`, the local key), `::test_every_base_reader_stops_before_its_first_side_effect` (`finish_task.py` on its three inputs, `create_pr.py` on a bad value), `test_harness_submodule.py::test_work_is_left_as_it_is` (`commit`), `::test_another_published_commit_is_moved`, `::test_an_empty_directory_is_filled` (`True`), `::test_the_commits_made_inside_are_counted` (its stashes), and the run of `cleanup_worktree.py` as a process; HAR-34's `test_verify.py::test_the_bricks_get_the_merge_base_and_the_real_change_set` and `test_project_prefix.py::test_the_help_works_with_a_broken_settings_file` (`setup_task.py`). HAR-12's `review_ledger.py` on the three bad bases keeps one, the bad value; the two others get a new proof, in their row (planner's call). | No earlier row loses its proof. | — |
| D8 | Kept, though no ordinary use reaches them: the guards against a corrupt, hand-edited or unreadable state, and against a tool that is not there (`git`, `bash`, `gh`, a package, the harness's environment) (planner's call). | The issue keeps them; to say what a machine or a project lacks is what `check_project.py` and `harness_env.py` are for. | Listing the missing `bash` on #23. |
| D9 | No line of the six scripts is known, at the plan, to be reached by no real use: nothing goes to #23. If the implementer finds one, its test goes, its row says so, and the line is posted on #23, on the user's yes (planner's call). | Every removed test is one that another test proves, or wording. | Looking for an entry to file. |
| D10 | The classification of every group and the planned fate of each test are in this story; the implementer keeps the tables true to the PR, correcting a row the code proves wrong (planner's call). | As the three slices before. | — |
| D11 | The times are measured as HAR-13 measured them (its D11): `verify.py --harness-tests`, wall-clock, before and after, on a quiet machine (no other `pytest` or `verify.py`, load average below 3), in this story's `Notes`; beside them, the serial time of the six modules, in one run of AC-5's command without xdist. Its "before" is the table of `Problem`, taken with that command: only the "after" is run again (planner's call). | The issue asks for the full run's time. Slice 3 showed that a gain of this size can be lost in the noise of one full run: the serial time shows it, for one more run of two minutes at most. | The full run alone. |
| D12 | Once the PR's cuts are final, the implementer posts, on the user's yes, one comment on #14 that says two things: the "still proven by" tests of this story in modules that no slice of the chain owns (planner's call); and that cutting tests no longer shortens the full run much — HAR-35 removed 116 tests and the wall-clock time did not move, about 3:37 for a goal of about 2:00 —, so that #14 first measures what sets the wall-clock time with 10 workers (the longest single tests, the start-up, the coverage of child processes), before it chooses what to cut (the user, alignment check). | As the three slices before: #14's planner never reads this story otherwise; and its goal is a time that cuts alone no longer bring. | The planner at FINALIZE (the rows may still change). |
| D13 | One test is enough for a code that two commands share, with one exception: an action that cannot be undone keeps its own refusal tests on the real command. Here the real release keeps one test for each thing it refuses before it commits, tags or pushes, even where the dry run shares the code: off the base, no release step, bad settings, a pull that fails, an unclean tree, commits that origin does not have, a base or a tag that changed since the dry run, no approved dry run, a release step that fails or cannot start. Elsewhere the shared code's one test is enough (the user, alignment check) (durable → SPHarness/docs/rules.md). | If the real release is given its own code one day, a refusal it lost would publish something that cannot be taken back, and the dry run's test would stay green. | One test for the shared code everywhere; one test for each command everywhere. |
| D14 | The task ships whatever time it gains, reported as measured (the user, alignment check). | It is worth its shorter suite; the time of the full run is #14's. | Looking here for what slows the full run. |

## Contracts

None. No script and no agent changes: tests, their fixtures, and one rule of a page (D13).

## Design

### The shared state (D2)

In `test_harness_submodule.py`, one state holds the sample of the fixture `plain` with its
`SPHarness/` made a submodule (`make_submodule`). A fixture copies it into the test's
`tmp_path` and gives the `Sample` and its `HarnessOrigin` (`HarnessOrigin.at`), as
`test_worktree_setup.py`'s `submodule` does. `plain` alone stays the sample with a plain
directory, for the tests that start from one and for the three places of D2.

### Classification

Protects: **C** a contract of the script (arguments, output and files, exit codes,
what it refuses), **R** a rule of the method the agents follow, **F** a past failure,
**W** a message's wording that is no contract, **L** a line kept for coverage. The
history of these modules is squashed: F rests on the tests' docstrings and the
scripts' comments.

#### `test_harness_submodule.py`

The finish, the readiness check, the project check, the release and the move of the harness
ask `harness_submodule.py` what `SPHarness/` is, what it holds, and to bring it up to date;
`SPHarness/docs/phase-protocols.md` and `install.md` say what the user is told.

| # | Group | Protects | Plan |
|---|---|---|---|
| HS-1 | Fixtures and helpers: `hs`, `plain`, `harness`, `_recorded`, `_record`, `_behind`, `_unfilled`, `_replaced`, `_files` | — | the shared state (D2) |
| HS-2 | What `SPHarness/` is | C | 1 test goes, 1 folds |
| HS-3 | The commits on no branch of its origin | C, R | 1 test and 3 cases go |
| HS-4 | Bringing it to the recorded commit | C, F | 1 test and 1 case go, 1 case folds |
| HS-5 | A directory that became a submodule | C, F | 8 cases go, 1 test folds |
| HS-6 | Off the record | C | 1 test goes |
| HS-7 | The fetches of the project | C, F | 2 cases go |

Test functions by group:

- HS-2: `test_a_directory_is_no_submodule`, `test_the_index_and_a_commit_say_which_commit_is_recorded`, `test_an_empty_directory_has_no_commit`, `test_an_empty_directory_cannot_tell_where_another_commit_is`, `test_a_tree_git_cannot_read`, `test_without_git_it_is_a_directory`, `test_a_submodule_git_cannot_read`
- HS-3: `test_the_commits_made_inside_are_counted`, `test_a_commit_pushed_from_elsewhere_is_found_by_a_fetch`, `test_nothing_to_doubt_fetches_nothing`, `test_what_the_base_records_is_no_work_of_the_task`, `test_a_recorded_commit_that_is_not_here_counts`, `test_an_unknown_base_excludes_nothing`
- HS-4: `test_the_files_follow_the_recorded_commit`, `test_an_empty_directory_is_filled`, `test_another_published_commit_is_moved`, `test_a_fill_that_failed_after_the_clone_is_finished_by_the_next_one`, `test_a_clone_already_at_the_recorded_commit_gets_its_files`, `test_a_commit_made_inside_still_stops_an_unfilled_submodule`, `test_work_is_left_as_it_is`, `test_what_the_project_recorded_once_is_no_work`, `test_a_failed_update_says_what_git_said_and_the_command`
- HS-5: `test_the_caches_of_the_directory_do_not_stop_the_submodule`, `test_another_file_is_kept_with_all_there_is_and_named`, `test_a_link_to_a_directory_is_another_file`, `test_the_first_files_are_named`, `test_a_directory_that_cannot_be_read_is_left`
- HS-6: `test_the_two_ways_out_of_another_commit`
- HS-7: `test_the_project_fetches_without_its_submodule`, `test_a_project_without_the_line_is_told_the_command`, `test_a_project_without_the_file_is_told_to_write_it`

#### `test_check_project.py`

The user, the agent that moves the harness and CI run `check_project.py`:
`SPHarness/docs/install.md` documents its lines (`ok`, `missing`, `skipped`, `note`), its
last line and its exit code, and tells the reader to do what a `missing` line says.

| # | Group | Protects | Plan |
|---|---|---|---|
| CK-1 | Fixtures and helpers: `Checked`, `project`, `harness`, `_opening`, `_no_gh` | — | one run gives every state (D4) |
| CK-2 | A complete project | C | keep |
| CK-3 | The settings and the pages | C | 6 cases go |
| CK-4 | The entry files | C | 4 cases go |
| CK-5 | The bricks | C | 3 cases go |
| CK-6 | What `sync_project.py` writes, and what git ignores | C | keep |
| CK-7 | The issue forms and the blank issues | C, R | 4 cases go |
| CK-8 | The environment and the agents | C | keep |
| CK-9 | The labels on GitHub | C | 1 case goes |
| CK-10 | The harness as a submodule | C | 1 test goes |

Test functions by group:

- CK-2: `test_a_complete_project_lacks_nothing_and_stays_as_it_was`
- CK-3: `test_missing_settings`, `test_each_bad_setting_is_said`, `test_settings_that_ship_the_harness_are_a_note`, `test_settings_that_are_no_json_are_said_once`, `test_a_key_that_the_local_settings_may_not_hold_is_said`, `test_a_missing_page`, `test_the_sections_of_the_projects_rules`, `test_the_product_rules_are_the_projects_alone`
- CK-4: `test_an_entry_file_without_its_line`, `test_more_than_its_line_in_claude_md_is_a_note`
- CK-5: `test_a_missing_verify`, `test_a_verify_that_takes_an_unknown_verb`, `test_a_brick_that_bash_cannot_read`, `test_an_absent_optional_brick_is_ok_and_says_what_it_means`, `test_without_bash_no_brick_can_be_read`
- CK-6: `test_each_difference_and_each_error_of_the_sync_is_a_thing`, `test_a_file_to_commit_that_git_ignores`, `test_git_that_cannot_answer_is_said`
- CK-7: `test_a_form_with_wrong_labels`, `test_a_form_of_the_project_may_share_a_lane_and_hold_other_labels`, `test_blank_issues_are_a_note`, `test_a_missing_config_is_said_once`
- CK-8: `test_without_the_environment_the_list_is_whole`, `test_an_environment_without_a_package_is_missing`, `test_agents_that_cannot_be_rendered`
- CK-9: `test_a_missing_label_is_said_with_its_command`, `test_labels_are_skipped_with_the_reason_of_gh`
- CK-10: `test_a_submodule_at_the_recorded_commit_is_ok`, `test_a_submodule_at_another_commit_is_said_with_the_two_ways_out`, `test_a_submodule_fetched_with_the_project_is_said`, `test_a_submodule_git_cannot_read_is_missing`

#### `test_harness_env.py`

The user and CI run `harness_env.py --setup [--lint]`; every script that needs a package
re-runs itself through `reach` or `require`; the missing-environment message is quoted in
`SPHarness/docs/quality-gate.md`, which tells its reader to run the command it holds.

| # | Group | Protects | Plan |
|---|---|---|---|
| HE-1 | Fixtures and helpers: `he`, `Fakes`, `fakes`, `execs`, `Exec`, `bare_python`, `_requirements`, `_requirements_file`, `_harness_copy`, `_reach`, `_without_jinja2`, `_next_step_argv` | — | `execs` goes: the one test left that used it patches `execv` itself |
| HE-2 | The dependencies and the minimum Python | C, R | 1 test goes, 1 folds |
| HE-3 | The rule, and the missing-environment message | C, R | 1 test goes |
| HE-4 | The setup | C, F | 1 test and 2 cases go |
| HE-5 | The re-run on the harness's interpreter | C, F | 5 tests and 2 cases go |
| HE-6 | The scripts that need a package | C, R | keep |

Test functions by group:

- HE-2: `test_the_requirements_pin_the_harness_packages`, `test_the_lint_requirements_are_a_file_of_their_own`, `test_the_minimum_python_is_one_line`, `test_no_harness_script_writes_the_version_again`, `test_any_python3_parses_the_module`
- HE-3: `test_the_rule_is_the_trees_sph_venv`, `test_a_missing_interpreter_raises_the_message`, `test_a_present_interpreter_is_returned`, `test_a_dangling_link_is_missing`
- HE-4: `test_the_setup_builds_the_main_checkouts_environment`, `test_a_rerun_updates_without_building_again`, `test_in_a_worktree_the_setup_links_the_main_checkouts`, `test_a_foreign_environment_in_the_worktree_is_refused`, `test_an_environment_without_its_interpreter_is_built_again`, `test_the_build_says_its_steps_on_stderr_only`, `test_ensure_builds_only_a_missing_environment`, `test_ensure_returns_the_cause_of_a_failed_build`, `test_an_older_interpreter_is_refused`, `test_lint_adds_the_second_file`, `test_the_harness_alone_gets_its_environment_beside_it`, `test_a_lost_repository_around_the_submodule_is_refused`, `test_an_unknown_main_checkout_is_refused`, `test_a_failed_step_is_refused`, `test_the_cli_sets_up_the_tree_it_belongs_to`, `test_the_cli_needs_a_mode`, `test_a_real_build`
- HE-5: `test_a_package_that_imports_needs_no_rerun`, `test_a_missing_package_reruns_on_the_trees_interpreter`, `test_with_no_interpreter_the_message_is_returned`, `test_on_the_trees_interpreter_already_the_message_is_returned`, `test_require_returns_when_the_package_imports`, `test_require_without_the_environment_says_it_and_exits_2`, `test_explain_names_the_environment_for_the_package_only`, `test_a_real_rerun_lands_on_the_environment_and_stops_there`
- HE-6: `test_run_without_the_package_or_the_environment_the_script_says_it`, `test_run_without_the_packages_or_the_environment_the_check_of_the_project_goes_on`, `test_run_without_the_package_the_script_reruns_on_the_environment`, `test_imported_without_the_package_nothing_changes`, `test_next_step_reruns_before_anything`, `test_next_step_without_the_environment_warns_with_the_message_and_hands_off`, `test_setup_task_builds_a_missing_environment_before_anything`, `test_setup_task_help_builds_nothing`, `test_setup_task_reruns_before_anything`, `test_setup_task_without_the_environment_stops_before_anything`

#### `test_release.py`

The release agent runs the dry run, the real run and `--state`, and reads `error`,
`detail`, `tag`, `head`, `release_step`, `status`, `checks` and `state`;
`SPHarness/docs/project-scripts.md` tells the project what its two release bricks must do.

| # | Group | Protects | Plan |
|---|---|---|---|
| RE-1 | Fixtures and helpers: `FakeRepo`, `_no_real_repository`, `_next_tag`, `_project`, `_step_runs`, `_run`, `_out`, `harness`, `_render`, `_pulled`, `_dry_run_brick` | — | keep |
| RE-2 | The dry run and the approval | C, R | 1 test folds, 2 cases go; `test_unsafe_tree_is_refused` runs the real release, and gains a pull that fails, which no test proved (D13); `test_a_changed_head_releases_nothing` gains a tag that changed, which no test proved either |
| RE-3 | The real run, its checks and its state | C | 1 test folds |
| RE-4 | The render after the pull | C, F | keep |
| RE-5 | The harness as a submodule | C | 1 test and 2 cases go |
| RE-6 | The base, the release step and the settings | C | 12 cases go |
| RE-7 | The release step's dry run | C | 3 cases go |
| RE-8 | `--state` | C, F | 1 case goes |

Test functions by group:

- RE-2: `test_dry_run_pulls_renders_and_names_tag_and_head`, `test_unsafe_tree_is_refused`, `test_the_real_run_needs_the_approved_dry_run`, `test_a_changed_head_releases_nothing`, `test_the_dry_run_does_not_run_the_step`
- RE-3: `test_release_publishes_and_checks_the_remote`, `test_a_second_release_of_the_day_gets_the_next_index`, `test_a_failed_push_reports_the_state`, `test_workflow_state`, `test_the_step_changing_nothing_commits_nothing`, `test_the_output_is_one_json_object_whatever_the_step_prints`
- RE-4: `test_a_failed_render_warns_and_the_release_goes_on`, `test_the_render_runs_the_pulled_scripts`, `test_without_the_harness_environment_the_render_warns`
- RE-5: `test_the_pulled_version_of_the_submodule_renders_the_agents`, `test_the_work_in_the_submodule_is_left_and_refuses_the_release`, `test_a_submodule_that_cannot_be_updated_is_said_after_the_pull`, `test_a_submodule_that_is_not_filled_lets_the_release_go_on`
- RE-6: `test_the_release_is_refused_off_the_base`, `test_no_release_step_is_refused_before_the_pull`, `test_a_failed_step_commits_and_tags_nothing`, `test_a_step_that_cannot_start_is_a_failed_step`, `test_bad_settings_stop_the_release_with_exit_2`
- RE-7: `test_the_dry_run_shows_what_the_release_step_will_do`, `test_a_dry_run_with_nothing_to_say_has_no_release_step`, `test_a_release_step_that_would_refuse_stops_the_dry_run`, `test_the_dry_run_brick_s_exit_code_says_which_error`, `test_a_silent_refusal_names_the_brick_and_its_exit_code`, `test_a_dry_run_brick_that_cannot_start_fails_the_dry_run`, `test_the_real_run_never_starts_the_dry_run_brick`
- RE-8: `test_the_state_of_a_stopped_release_is_read_without_changing_anything`, `test_a_tag_that_origin_cannot_be_asked_about_is_unknown_never_unpushed`

#### `test_verify.py`

The agents, the harness's scripts and CI run `verify.py`; `SPHarness/docs/quality-gate.md`
documents its modes, its order, its verdict line, its exit codes and the machine's lock.

| # | Group | Protects | Plan |
|---|---|---|---|
| VE-1 | Fixtures and helpers: `Tree`, `vf`, `tree`, `_Pytest`, `fake_pytest`, `_changes`, `_last`, `sides`, `_docs`, `_floor`, `_python`, `_copy_rerun`, `_runs`, `lock`, `_release_when_waiting`, `_busy`, `submodule` | — | keep |
| VE-2 | `--quick` | C | 3 cases go |
| VE-3 | `--full`, and a failed check | C, R | 6 cases go |
| VE-4 | No `verify.sh`, `--after-merge`, the usage | C | 15 cases go |
| VE-5 | Which side a path goes to | C, F | 8 cases go |
| VE-6 | `--commit` | C, R | 1 test goes |
| VE-7 | The lane check and doc drift alone | C | keep |
| VE-8 | `--harness-tests`: the two runs, the floor | C | 10 cases go |
| VE-9 | `--harness-checks` | C | 5 cases go |
| VE-10 | The machine's lock | C, R | 2 cases go, 1 test splits (D5) |
| VE-11 | The coverage settings, the manual, one definition | C, W, L | 2 tests go |
| VE-12 | The harness as a submodule | C | 4 cases go |

Test functions by group:

- VE-2: `test_quick_runs_each_side_then_gives_the_verdict`, `test_quick_starts_nothing_for_a_side_with_no_path`, `test_quick_says_what_failed`, `test_quick_without_the_harness_environment_could_not_run`
- VE-3: `test_full_runs_everything_in_order`, `test_full_fails_when_one_of_the_two_harness_runs_does`, `test_full_hands_no_change_set`, `test_a_failed_test_run_does_not_stop_the_harness_tests`, `test_a_failed_check_stops_before_any_test`
- VE-4: `test_without_the_brick_the_error_names_it`, `test_a_shell_that_cannot_start_could_not_run`, `test_after_merge_runs_the_brick_with_the_worktree`, `test_an_absent_after_merge_prints_nothing`, `test_usage_errors_exit_2`, `test_quick_refuses_a_path_outside_the_tree`, `test_the_brick_is_the_checked_trees_own`, `test_verify_loads_on_a_bare_interpreter`
- VE-5: `test_the_split`, `test_absolute_paths_split_alike`, `test_a_link_goes_where_it_leads`, `test_another_letter_case_is_the_same_path`
- VE-6: `test_commit_runs_everything_in_order_on_one_change_set`, `test_a_failed_lane_check_stops_before_the_checks`, `test_a_stale_doc_stops_before_the_checks`, `test_an_unknown_change_set_runs_everything`, `test_a_change_set_the_harness_tests_do_not_read_runs_none`, `test_the_selected_harness_modules_run`, `test_the_bricks_get_the_merge_base_and_the_real_change_set`, `test_the_checker_runs_on_the_trees_harness_interpreter`, `test_commit_fails_on_doc_drift_without_the_harness_environment`, `test_the_checker_is_given_the_tree_and_the_branch`
- VE-7: `test_lane_check_forwards_the_branch_and_runs_no_command`, `test_doc_drift_checks_the_tracked_change_set_with_the_branch`, `test_doc_drift_passes_a_clean_change_set`, `test_doc_drift_fails_closed_when_git_cannot_give_the_change_set`, `test_doc_drift_without_the_harness_environment_exits_2`
- VE-8: `test_the_first_run_is_in_a_copy_of_the_harness_alone`, `test_the_second_run_is_the_project_checks_in_the_tree_whatever_the_first_gave`, `test_a_red_measured_run_keeps_its_code_and_checks_no_floor`, `test_a_green_measured_run_checks_the_floor`, `test_an_unreadable_total_fails`, `test_a_bad_floor_exits_2_before_any_run`, `test_harness_tests_without_the_harness_environment_exit_2`
- VE-9: `test_the_harness_checks_run_then_its_tests`, `test_a_red_harness_check_stops_before_its_tests`, `test_a_red_harness_test_run_fails_the_harness_checks`, `test_a_missing_tool_stops_the_harness_checks_with_the_command`, `test_the_harness_checks_without_the_environment_exit_2`, `test_the_harness_checks_with_a_bad_floor_exit_2`
- VE-10: `test_each_heavy_run_waits_for_the_lock_before_its_tests`, `test_the_pre_commit_run_holds_the_lock_through_both_test_parts`, `test_quick_and_runs_that_stop_before_their_tests_never_wait`, `test_a_run_without_the_lock_repeats_the_warning_before_its_last_line`, `test_without_the_lock_the_warning_comes_before_the_verdict_and_its_rerun_line`, `test_a_run_gives_up_after_waiting_too_long_never_once_its_tests_started`
- VE-11: `test_the_coverage_settings_measure_the_harness_with_its_children`, `test_the_harness_modes_are_in_the_manual`, `test_the_harness_tests_path_and_flag_have_one_definition`
- VE-12: `test_with_a_submodule_the_harness_tests_are_the_project_checks`, `test_with_a_submodule_the_harness_checks_say_the_tests_they_do_not_run`, `test_without_a_submodule_the_harness_checks_say_nothing_more`, `test_with_a_submodule_the_full_run_ends_on_the_project_checks`, `test_with_a_submodule_the_pre_commit_run_starts_the_project_checks_the_change_set_calls_for`, `test_with_a_submodule_the_quick_run_takes_the_tests_it_is_given`

#### `test_project_prefix.py`

Every script stops on settings it cannot use, exit 2, before its first side effect
(`SPHarness/docs/settings.md`).

| # | Group | Protects | Plan |
|---|---|---|---|
| PP-1 | Fixtures and helpers: `Repo`, `repo`, `_source`, `_scripts`, `_gone_cwd` | — | keep |
| PP-2 | Settings that cannot give the prefix | C, R | 14 cases go |
| PP-3 | A directory that does not exist, or is gone | C, F | 1 case goes |
| PP-4 | The order of two refusals; the helps | C, L | 1 test goes |
| PP-5 | Settings that cannot give the base | C, R | 6 cases go; `test_the_render_of_next_step_warns_on_a_bad_base` stays, the one proof that the hand-off says why a render failed |

Test functions by group:

- PP-2: `test_every_script_stops_before_its_first_side_effect`, `test_every_script_of_the_contract_is_run`
- PP-3: `test_a_directory_that_does_not_exist_stops_the_script`, `test_a_gone_current_directory_stops_the_script`, `test_a_gone_current_directory_stops_the_finish`
- PP-4: `test_an_empty_next_cmd_keeps_its_exit_1`, `test_the_help_works_with_a_broken_settings_file`
- PP-5: `test_every_base_reader_stops_before_its_first_side_effect`, `test_every_base_reader_of_the_contract_is_run`, `test_the_render_of_next_step_warns_on_a_bad_base`

### Tests removed

447 cases become 295, two of them new (D13: a pull that fails, a tag that changed). The base
is `main` with HAR-22, merged during the review, which added 3 cases to the 444 of the plan:
`test_verify.py` 157 → 101, `test_check_project.py` 69 → 50, `test_release.py` 62 → 41,
`test_harness_env.py` 55 → 42, `test_harness_submodule.py` 52 → 31,
`test_project_prefix.py` 52 → 30. Kept as planned; the implementer corrects a
row that the code proves wrong, and adds a row for any other removal. A removed case is
named by its values or its id on the base; a kept case by its id in the PR (cutting cases
renumbers the ids, and a test left with one case is no longer parametrized). A bare test
name is in the same module.

#### `test_harness_submodule.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_an_empty_directory_cannot_tell_where_another_commit_is` | an empty directory counts, and its words | `test_finish_task.py::test_an_empty_submodule_is_said_with_the_command` (both its cases); the words for a commit in `test_finish_task.py::test_work_inside_the_submodule_is_asked_before_the_removal` |
| `test_without_git_it_is_a_directory` | no `git`, no submodule | folded into `test_a_tree_git_cannot_read` |
| `test_the_commits_made_inside_are_counted` (`none`, `stash`, `edited`) | 0, 2 and 0 commits | `test_nothing_to_doubt_fetches_nothing` (0); `two stashes`, which needs the list of the stashes and not their reference alone; an edited file is the status's: `test_work_is_left_as_it_is[edited]` |
| `test_an_unknown_base_excludes_nothing` | no known base, nothing excluded | `test_pr_ready.py::test_a_merged_pr_still_shows_the_commit_it_brought` (the merge not fetched) |
| `test_work_is_left_as_it_is` (`new file`) | a new file stops the update | folded into `edited`, which leaves an edited file and a new one, and expects `2 file(s) not committed` |
| `test_what_the_project_recorded_once_is_no_work` (`1`) | recorded just before | the kept test, recorded two moves earlier, no longer parametrized |
| `test_a_failed_update_says_what_git_said_and_the_command` | a failed update leaves the files and gives the command | `test_finish_task.py::test_the_main_checkouts_submodule_keeps_its_work[unreachable]`; the next one repairs it: `test_a_fill_that_failed_after_the_clone_is_finished_by_the_next_one` |
| `test_the_caches_of_the_directory_do_not_stop_the_submodule` (all but `caches-True`) | caches git does not ignore; empty directories; nothing left | the kept test, no longer parametrized: the code never asks git what it ignores, and the caches' own directories are emptied, then removed; nothing left: `test_an_empty_directory_is_filled[False]` |
| `test_another_file_is_kept_with_all_there_is_and_named` (`scripts/notes.md`, `scripts/__pycache__/sub/tool.pyc`, `.DS_Store`) | another file stops the fill | `run.log` (ignored by git), `scripts/__pycache__/notes.md` (in a cache, no `.pyc`), `tool.pyc` (a `.pyc`, in no cache): the two halves of the condition |
| `test_the_first_files_are_named` | three names, then how many more | folded into `test_a_link_to_a_directory_is_another_file`, which leaves other files beside the link |
| `test_the_two_ways_out_of_another_commit` | the two commands; nothing once staged | `test_check_project.py::test_a_submodule_at_another_commit_is_said_with_the_two_ways_out` |
| `test_a_project_without_the_line_is_told_the_command` (`None`, `true`) | no line; another value | the kept test, `on-demand`, no longer parametrized (the same comparison); no line: `test_check_project.py::test_a_submodule_fetched_with_the_project_is_said` |

#### `test_check_project.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_each_bad_setting_is_said` (`paths: factory`) | a harness place listed under `factory` | `test_targets.py::test_the_harness_is_listed_under_shipped_only`; a bad `paths` is said in the case where it is missing |
| `test_settings_that_ship_the_harness_are_a_note` (`SPHarness`) | the place without its `/` | `test_targets.py::test_a_setting_that_ships_the_harness_makes_it_product` (both forms) |
| `test_a_missing_page` (`docs/project/context.md`, `docs/product/principles.md`) | each page | `docs/project/rules.md`, the one with a line of its own, no longer parametrized (one loop over `targets.REQUIRED_PAGES`); `test_chain.py` (the three missing pages of an empty project) |
| `test_the_sections_of_the_projects_rules` (`absent`, `another-link`) | a section not there; a link to another rule | `in-a-fence`, which takes the full text of `absent`; `late-link` (the same line) |
| `test_an_entry_file_without_its_line` (`absent` for both, `agents-inside-a-line`, `claude-in-a-fence`) | each form for each file | `agents-in-a-fence`, `claude-inside-a-line` (one loop over the two files); absent: `test_chain.py` (an empty project) |
| `test_a_verify_that_takes_an_unknown_verb` (`1`) | any code but 2 | `0`, no longer parametrized |
| `test_a_brick_that_bash_cannot_read` (`worktree`, `after_merge`) | each optional brick | `release`, and `verify`, which has its own branch |
| `test_a_form_with_wrong_labels` (two `kind:` labels, no labels, `labels: 3`) | refused | two kinds: `test_targets.py::test_validate_declaration_two_kinds_is_invalid`; no usable label: the form that is a list (the same empty answer) |
| `test_blank_issues_are_a_note` (`on`) | on, as a note | `by-default` (the same comparison) |
| `test_labels_are_skipped_with_the_reason_of_gh` (`no-json`) | an answer that is no JSON | `no-gh` (the same `except`) |
| `test_a_submodule_at_the_recorded_commit_is_ok` | the line `ok`; nothing missing | `test_a_submodule_at_another_commit_is_said_with_the_two_ways_out` (its last step); nothing missing: `test_chain.py` in its submodule case |

#### `test_harness_env.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_the_lint_requirements_are_a_file_of_their_own` | the second file holds ruff and mypy only | folded into `test_the_requirements_pin_the_harness_packages` |
| `test_the_minimum_python_is_one_line` | `3.14`, read as `(3, 14)` | `test_an_older_interpreter_is_refused` (the minimum read and shown); the number itself is the file's, written again in the test |
| `test_the_rule_is_the_trees_sph_venv` | the path | `test_a_missing_interpreter_raises_the_message` (the path written out in the message), `test_a_present_interpreter_is_returned` |
| `test_a_rerun_updates_without_building_again` | a second setup runs `pip` only | `test_in_a_worktree_the_setup_links_the_main_checkouts` (its second setup) |
| `test_a_failed_step_is_refused` (`pip`) | the one `error:` line | `venv`, no longer parametrized (the same `_step`); `test_ensure_returns_the_cause_of_a_failed_build` (`pip`) |
| `test_the_cli_needs_a_mode` (no argument) | `--setup` is required | `--lint` alone, no longer parametrized |
| `test_a_missing_package_reruns_on_the_trees_interpreter` | the re-run, with its arguments | `test_run_without_the_package_the_script_reruns_on_the_environment` (real processes) |
| `test_with_no_interpreter_the_message_is_returned`, `test_require_without_the_environment_says_it_and_exits_2` | no environment: the message, exit 2 | `test_run_without_the_package_or_the_environment_the_script_says_it` (real processes: the code, stdout and stderr whole) |
| `test_on_the_trees_interpreter_already_the_message_is_returned` | no loop | `test_a_real_rerun_lands_on_the_environment_and_stops_there` |
| `test_require_returns_when_the_package_imports` | nothing done | `test_a_package_that_imports_needs_no_rerun`; `test_render_agents.py::test_main_subprocess` |
| `test_explain_names_the_environment_for_the_package_only` (`none`) | an `ImportError` with no name | `other` (the same comparison) |
| `test_a_real_rerun_lands_on_the_environment_and_stops_there` (`False`) | a tree whose environment is no link | the kept test, through a worktree's link, no longer parametrized: both paths are resolved, a link is the harder case |

#### `test_release.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_the_dry_run_does_not_run_the_step` | `release.sh` not started | `test_the_dry_run_shows_what_the_release_step_will_do` |
| `test_the_real_run_needs_the_approved_dry_run` (no argument; `--state` with `--tag` and `--head`) | exit 2, nothing called | `--tag` alone; the dry run with both values; `--state` with `--dry-run`. Nothing proves any more that `--state` refuses `--tag` and `--head`: no real use gives them together, and the state it would print changes nothing |
| `test_the_output_is_one_json_object_whatever_the_step_prints` | the step's output stays out of stdout | folded into `test_release_publishes_and_checks_the_remote`, which reads the process's own stdout (`capfd`) |
| `test_the_work_in_the_submodule_is_left_and_refuses_the_release` (`commit`, `another version`) | a commit made inside; another published version moved | `edited`, no longer parametrized (the release only reads that the update was not done); `test_harness_submodule.py::test_work_is_left_as_it_is[commit]`, `::test_another_published_commit_is_moved` |
| `test_a_submodule_that_cannot_be_updated_is_said_after_the_pull` | its origin out of reach: pulled, said, refused | the kept case above (the same warning, the same unclean tree); `test_harness_submodule.py::test_the_project_fetches_without_its_submodule` (the pull); `test_finish_task.py::test_the_main_checkouts_submodule_keeps_its_work[unreachable]` (the words) |
| `test_the_release_is_refused_off_the_base` (the dry run) | refused | the real run (D13), no longer parametrized (both go through `prepare`) |
| `test_no_release_step_is_refused_before_the_pull` (the dry run) | refused | the real run (D13), no longer parametrized (both go through `read_project`) |
| `test_bad_settings_stop_the_release_with_exit_2` (all but the base shaped like a task branch, for the real run and for `--state`) | each bad content, for each run | the two kept cases, the two places that read the settings; the dry run reads them where the real run does (D13); the contents: `test_project_settings.py::test_an_unusable_tracked_file_names_it`, `::test_a_bad_base_names_the_tracked_file`, `::test_a_bad_prefix_names_the_tracked_file` |
| `test_a_dry_run_with_nothing_to_say_has_no_release_step` (`true`) | a brick that prints nothing | the one that prints blanks |
| `test_the_dry_run_brick_s_exit_code_says_which_error` (`127`) | any other code is a refusal | `3` |
| `test_a_silent_refusal_names_the_brick_and_its_exit_code` (`3`) | the brick is named | `1`, no longer parametrized |
| `test_a_tag_that_origin_cannot_be_asked_about_is_unknown_never_unpushed` (on origin, out of reach) | unknown | not on origin, out of reach: the one that could read as "not pushed" |

#### `test_verify.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_quick_says_what_failed` (`1, 0`, `0, 2`, `1, 5`) | one side red, the other green; both red | `3, 0`, `2, 0`, `2, 1`; both red with the rerun line: `test_the_selected_harness_modules_run` |
| `test_full_fails_when_one_of_the_two_harness_runs_does` (`1, 0`, `0, 1`) | exit 1 for either run | `2, 5`, no longer parametrized (1, whatever pytest's code); either run: `test_the_second_run_is_the_project_checks_in_the_tree_whatever_the_first_gave` |
| `test_a_failed_check_stops_before_any_test` (all but `--commit` with 1 and `--full` with 2) | each code for each run | the two kept cases; the codes in `test_quick_says_what_failed` (the same `_project`) |
| `test_without_the_brick_the_error_names_it` (`quick`, `full`) | exit 2, the file named | `commit`, no longer parametrized (the same `_project`) |
| `test_after_merge_runs_the_brick_with_the_worktree` (`0`, `1`) | the brick's code as it is | `7`, no longer parametrized |
| `test_usage_errors_exit_2` (all but the four kept) | exit 2 | no mode, two modes, `--commit` with `--branch`, `--harness-tests` with a path: the four rules; the rest is `argparse`'s |
| `test_quick_refuses_a_path_outside_the_tree` (`/etc/passwd`) | refused | `../outside` (the same resolution), the empty path |
| `test_the_harness_modes_are_in_the_manual` (2) | the two modes in `--help` and the docstring | W; `test_verify_loads_on_a_bare_interpreter` (the help as a process) |
| `test_the_split` (a project file, a harness file, `SPHarness/tests`, `SPHarness/tests/`, `tests`, `.`) | the side of each | the case that mixes files of both sides; the case of `.` and `SPHarness` together, with repeats; `test_quick_starts_nothing_for_a_side_with_no_path` (`SPHarness/tests`) |
| `test_a_link_goes_where_it_leads` (a file below a link to `SPHarness`, the tests below a link to the root) | the side of each | a file below a link to the tests (the same loop over the parents); a link to the tests, to `SPHarness`, to the root, to the project's tests |
| `test_the_checker_is_given_the_tree_and_the_branch` | the checker's command | `test_doc_drift_checks_the_tracked_change_set_with_the_branch` (the command printed, and a stale doc found in the tree) |
| `test_the_second_run_is_the_project_checks_in_the_tree_whatever_the_first_gave` (`1, 0`, `0, 1`, `5, 5`) | the first code that is not 0 | `0, 0`, `2, 1`, `0, 5` |
| `test_a_red_measured_run_keeps_its_code_and_checks_no_floor` (`1`, `5`) | pytest's code | `2`, no longer parametrized |
| `test_a_green_measured_run_checks_the_floor` (`98.6789`, `99.0099`, `100.0000`) | rounded down; above passes | `98.5000` (equal), `98.4999` (rounded down, below), `99.0100` with the floor `90.00` (far above) |
| `test_an_unreadable_total_fails` (an empty total) | fails | `not a number` (the same `except`) |
| `test_a_bad_floor_exits_2_before_any_run` (`high`) | refused | `98.5` (the same shape) |
| `test_a_red_harness_check_stops_before_its_tests` (lint alone, types alone) | each named, the three run | lint and types together, format alone |
| `test_a_red_harness_test_run_fails_the_harness_checks` (`1, 0`, `0, 1`) | exit 1 | `5, 0`, no longer parametrized |
| `test_a_missing_tool_stops_the_harness_checks_with_the_command` (`ruff`) | named, with the command | `mypy`; both together |
| `test_a_run_without_the_lock_repeats_the_warning_before_its_last_line` (`--full`, `--harness-checks`) | the warning twice | `--commit`, `--harness-tests` (the run with a verdict, the run with none); `--full` in `test_without_the_lock_the_warning_comes_before_the_verdict_and_its_rerun_line` |
| `test_a_run_gives_up_after_waiting_too_long_never_once_its_tests_started` | two things, for four runs | split (D5): `test_a_run_gives_up_after_waiting_too_long` (the four runs) and `test_the_limit_never_stops_tests_already_started` (`--commit`) |
| `test_the_harness_tests_path_and_flag_have_one_definition` | two constants come from `gate_helpers` | L: where a constant is defined; their values by `test_quick_runs_each_side_then_gives_the_verdict` |
| `test_with_a_submodule_the_harness_tests_are_the_project_checks` (`0`) | exit 0 | `1`, no longer parametrized; `test_with_a_submodule_the_full_run_ends_on_the_project_checks` (green) |
| `test_with_a_submodule_the_harness_checks_say_the_tests_they_do_not_run` (the project checks red) | the last line, red | green; a red check |
| `test_without_a_submodule_the_harness_checks_say_nothing_more` (`alone`) | nothing said with no repository around | the kept test, no longer parametrized; `test_the_harness_checks_run_then_its_tests` (no repository around, the verdict last) |
| `test_with_a_submodule_the_pre_commit_run_starts_the_project_checks_the_change_set_calls_for` (`SPHarness`) | a moved harness starts them | `test_chain.py::test_a_task_that_moves_the_harness_goes_from_setup_to_finish` |

#### `test_project_prefix.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_every_script_stops_before_its_first_side_effect` (`tracked-not-json`, 14) | each script stops on a file that is not JSON | the kept cases, one for each script, on the key in the local file (D6); the content: `test_task_names.py::test_require_names_stops_on_bad_settings`, `test_project_settings.py::test_an_unusable_tracked_file_names_it`; for the finish, `test_finish_task.py::test_bad_settings_stop_the_finish_before_anything` |
| `test_a_gone_current_directory_stops_the_script` (`render_agents`) | the stop, no traceback | `sweep_sessions`, no longer parametrized; `test_task_names.py::test_a_first_call_from_a_gone_directory_is_refused` |
| `test_an_empty_next_cmd_keeps_its_exit_1` | an empty phase is refused before bad settings | L: the order of two refusals; the refusal by `launchers/test_next_step_cli.py::test_empty_or_whitespace_next_cmd_rejected` |
| `test_every_base_reader_stops_before_its_first_side_effect` (`tracked-task-branch` and `local-key` for `create_pr.py`, `review_ledger.py` and `render_agents.py`) | each reader on each bad base | `tracked-bad-value` for each, and `finish_task.py` on the three (D6); the two other inputs, for the three scripts and so for HAR-12's row: `test_task_base.py::test_require_setting_stops_on_a_bad_setting`, `::test_require_setting_names_the_local_file` |

## Acceptance criteria

- **AC-1** — The story's "Classification" holds every group of the six modules, and every
  test function of the base belongs to one group. Verified by: manual check.
- **AC-2** — Every test or case the PR removes from the six modules has its row in "Tests
  removed", with what it proved and the test that still proves it or why it no longer needs
  to be; no row names as "still proven by" a test the PR removes, each fold is in the test
  the row names, and the tests of D7 are still in the tree. No test is removed but those
  the tables name. Verified by: manual check of the diff of `SPHarness/tests/` against the
  tables.
- **AC-3** — In `test_harness_submodule.py`, the harness made a submodule is a shared state
  built once per run and copied for each test; only the three places of D2 call
  `make_submodule`, beside the build of the state. Verified by: manual check of the module.
- **AC-4** — In `test_check_project.py`, no test runs the check twice on the same unchanged
  tree (D4). Verified by: manual check of the module.
- **AC-5** — The six modules pass with xdist and without it:
  `python SPHarness/scripts/verify.py --quick` on them, and
  `.sph/venv/bin/python -m pytest` on them with `-c SPHarness/pytest.ini --rootdir=.
  --confcutdir=SPHarness/tests -p no:xdist`; and the full run, in CI. Verified by: those
  commands, and CI.
- **AC-6** — No file changes but the six modules, `SPHarness/docs/rules.md` and
  `docs/stories/HAR-36.*`. Verified by:
  `git diff --stat origin/main...HEAD`.
- **AC-7** — The suite is green, and CI's measured run is at or above the 90 % tripwire; or
  below it on the user's yes, asked by the implementer when the cuts cross it only by
  removing tests of lines and no real use, before putting back any test, the answer
  recorded in `Notes`. Verified by: CI; manual check of `Notes`.
- **AC-8** — The story's `Notes` give the full run's wall-clock time and the serial time of
  the six modules, before and after, measured as D11 says, with the conditions. Verified
  by: manual check.
- **AC-9** — #14 holds the comment of D12, its two points; #23 holds one only if the implementer found a
  line of D9. Verified by: `gh issue view 14 --comments`, `gh issue view 23 --comments`.
- **AC-10** — Each refusal of the real release that D13 lists has a test that runs
  `release.py --tag <tag> --head <sha>` (or an incomplete approval) and proves that nothing
  was committed, tagged or pushed. Verified by: `test_release.py`'s
  `test_the_release_is_refused_off_the_base`,
  `test_no_release_step_is_refused_before_the_pull`,
  `test_bad_settings_stop_the_release_with_exit_2`, `test_unsafe_tree_is_refused` (three
  cases: the pull, the tree, the commits), `test_a_changed_head_releases_nothing` (two
  cases: the head, the tag),
  `test_the_real_run_needs_the_approved_dry_run`,
  `test_a_failed_step_commits_and_tags_nothing`,
  `test_a_step_that_cannot_start_is_a_failed_step`.
- **AC-11** — `SPHarness/docs/rules.md`, "Tests", says that one test is enough for a code that
  several commands share, but that an action that cannot be undone keeps its own refusal
  tests on the real command. Verified by: manual check.

## Task breakdown

1. **Measure "before"** on the base, machine quiet (D11) (AC-8).
2. **The submodule's tests**: the shared state, then the folds, then the cuts. File:
   `SPHarness/tests/test_harness_submodule.py` (AC-2, AC-3).
3. **The project check's tests**: one run for every state, then the cuts. File:
   `SPHarness/tests/test_check_project.py` (AC-2, AC-4).
4. **The environment's and the release's tests.** Files:
   `SPHarness/tests/test_harness_env.py`, `SPHarness/tests/test_release.py` (AC-2, AC-10).
5. **The gate's tests**, the give-up split (D5). File: `SPHarness/tests/test_verify.py`
   (AC-2).
6. **The scripts' stops** (D6), the module's docstring included. File:
   `SPHarness/tests/test_project_prefix.py` (AC-2).
7. **The rule** (D13). File: `SPHarness/docs/rules.md` (AC-11).
8. **Keep the story true**, then **measure "after"**; if the coverage falls below the
   tripwire, ask the user (AC-1, AC-2, AC-7, AC-8).
9. **The comment on #14**, on the user's yes (D12): `gh issue comment 14 --body-file
   <file>` (AC-9).

## Out of scope

- Changing what the scripts do, the lines of #23 included.
- The modules of #14; the chain test, which is kept.

## Follow-ups

- #14, "Cut the rest of the harness's tests": the tests of the "still proven by" column in
  modules that no slice of the chain owns (`test_targets.py`, `test_task_base.py`,
  `test_task_names.py`, `test_project_settings.py`, `test_render_agents.py`,
  `test_chain.py`), and what its planner should measure first, posted as a comment (D12).

## Risks

- A copied state that a test then asks to clone its submodule fails, or reads the address of
  the build (D2): the two tests that do were found by running the module on copied states.
- A "still proven by" in a module that #14 owns could be cut there: the comment on #14 names
  each one (D12).
- The gain of the full run may be within the noise of one run: the six modules are about 120 s
  of summed time over 10 workers. The serial time is measured beside it (D11).

## Notes for the implementer

- Doc drift: no page under `docs/product/` covers these files (`check_doc_drift.py --paths`
  on them prints nothing).
- The finish's `test_the_main_checkouts_submodule_keeps_its_work[unreachable]` carries two of
  the rows above: check with a mutant of `update` that it fails when the command or the
  untouched commit is lost.
- The run without xdist (AC-5, D11) calls `pytest` directly on whole modules: a deliberate
  exception to "raw `pytest` takes one node id only" (`SPHarness/docs/quality-gate.md`), since
  `verify.py` always passes `-n auto`. It takes no lock of the machine: start it only when no
  other `pytest` or `verify.py` runs.
- `WAIT_LIMIT` at 0.3 s stays in the lock's tests: shorter, a loaded machine could give up
  before the holder is released.

## Notes

**The times** (D11). Full run: `python SPHarness/scripts/verify.py --harness-tests`,
wall-clock (`/usr/bin/time -p`), one run each, on the same machine (10 xdist workers), no
other `pytest` or `verify.py` at the start, the one-minute load average below 3. "Before" ran
in a clone of the base with the story, "after" in the worktree, before the review.

| Tree | Load at start | Tests | pytest's time | Wall-clock |
|---|---|---|---|---|
| Before | 2.90 | 3,766 passed, 19 skipped | 257.6 s | 267.0 s |
| After | 2.87 | 3,613 passed, 19 skipped | 198.7 s | 206.0 s |

The gain of the full run is not known from these two runs: HAR-35 measured the same tests as
"before" at 217.7 s, so one run varies by about 50 s, as much as the difference read here.

The serial time of the six modules, in one run without xdist (load 2.96 at the start), shows
it: 120 s before (the table of `Problem`), 72.5 s after.

| Module | Cases | Before | After |
|---|---|---|---|
| `test_harness_submodule.py` | 52 → 31 | 51.8 s | 19.1 s |
| `test_check_project.py` | 68 → 49 | 22.8 s | 12.9 s |
| `test_verify.py` | 157 → 100 | 14.5 s | 9.2 s |
| `test_project_prefix.py` | 50 → 29 | 13.3 s | 7.2 s |
| `test_release.py` | 62 → 40 | 12.2 s | 5.7 s |
| `test_harness_env.py` | 55 → 42 | 5.0 s | 4.7 s |

These runs hold the 444 and 291 cases of the branch before the review; the cases of the PR as
it stands are in "Tests removed".

**The coverage** of `SPHarness/scripts` goes from 93.66 % to 93.50 %, above the 90 % tripwire:
nothing to ask (AC-7).

**The folds and the less direct "still proven by" rows** were checked with 31 mutants of
`harness_submodule.py`, `release.py`, `verify.py` and `harness_env.py`, each in a throwaway
copy: the test that the row names failed on every one, the two of the finish's
`test_the_main_checkouts_submodule_keeps_its_work[unreachable]` included.

No line of D9 was found: nothing goes to #23.
