# HAR-34 — Cut the tests of the setup of a task

Slice 2 of HAR-13 (its story, section `Split`).

## Problem

The tests of the setup of a task hold 458 cases in four modules (~5,760 lines):
`test_setup_task.py` (207 cases), `test_worktree_setup.py` (78), `test_context.py` (32),
`test_change_set.py` (141). They hold tests that another test already proves, wide
parametrizations whose extra cases take the same path (`test_setup_task.py`'s three
settings tables alone are 46 cases over three code paths), tests of a message's wording
that nobody reads, and tests of lines no real use reaches.

`test_worktree_setup.py` is the costly one: every test runs the real
`worktree-setup.sh`, and 13 cases first build the harness as a submodule with its own
origin (`make_submodule`, 2.2 to 2.8 s each), 10 of them after a setup and a merge
(`_merged_the_move`, about 3.5 s of shared work each). Measured while planning on the
base, serially, with the machine loaded by other runs (load average 11; relative only):
the four modules sum 231 s, `test_worktree_setup.py` 158 s of it, `test_change_set.py`
6 s, the two others a few seconds.

## Goal

The four modules keep one test for each contract of their scripts, each rule of the
method and each past failure, and nothing else; `test_worktree_setup.py`'s submodule
worlds are built once per run and copied for each test. The scripts do not change.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The perimeter is the four modules and their fixtures, plus the docstrings that name a removed test: `SPHarness/tests/test_fetch_issue.py` (its "Twin of" line) (planner's call). | A docstring that names a test the PR removes would point nowhere. | Leaving the stale docstring. |
| D2 | In `test_worktree_setup.py`, two worlds become shared states, built once per run and copied for each test through `built_state` and `copy_state` of `SPHarness/tests/_sample.py`: the sample with the harness as a submodule (the `harness` fixture) and the worktree that merged the move to the submodule (`_merged_the_move`). A third, "a task's worktree already set up", is not made (planner's call). | The two submodule worlds are most of the module's setup time (about 38 s of 185 s summed, loaded); the mechanism exists since HAR-13 and its copy of a worktree with a submodule is proven by `test_sample.py`. The third would save about 9 s, and would be built by the script under test in whichever test runs first. | The third state; a state of the module's own outside `_sample.py`'s mechanism. |
| D3 | `worktree-setup.sh` stays a real `bash` process in every test of its module, and no test of the four modules starts another process where one is used today, but for two: `test_setup_task.py` answers `claude` in-process for every test, and `test_change_set.py` drops its real 0.5 s timeout child. The answer is one autouse fixture of `test_setup_task.py`, installed before any patch a test makes: it wraps `subprocess.run`, answers `claude agents` with an empty listing and `claude --version` with nothing (the launcher asks it in the five setups that run the real `build_payload`; the plan had missed it, the fixture's check found it), passes every other command to the real one, and fails the test when the fake `claude` on `PATH` logged a call; a test that patches `subprocess.run` itself (`_worktree_setup`, `_nothing_runs`, the sweep's own tests of ST-9) replaces it with its own answers (planner's call, after round 1). | The script under test is a process; the fake `claude` on `PATH` is a Python child started by every branch-only setup and proves nothing there that the sweep's own tests do not (ST-9 keeps them); the timeout's 124 is proven by `test_run_keeps_a_timeouts_partial_stderr`. `setup_task.py`'s command line as a process is proven by `test_chain.py` and `test_project_prefix.py::test_the_help_works_with_a_broken_settings_file[setup_task.py]`. | Running `setup_task.py` as a process here; answering the worktree script in-process. |
| D4 | A line no real use reaches loses its test and is added to #23, one entry per script (the issue, scope): `worktree-setup.sh` — the loop that strips a trailing `/` from the worktrees directory (its one caller passes a path that never ends in `/`), and the branch that says the harness's environment is missing (`setup_task.py` builds it, or stops, before it runs the script); `change_set.py` — `or not merge_base` in `_changes_since`, `or not raw` in `_fetch_head_age`, `if not origin_url` in `_fetch_head_records_origin_base`, and the `and tracked` / `and sha` of `base_ladder` (git answers none of them with exit 0 and an empty output). `setup_task.py` and `context.py`: none. | The rule of `SPHarness/docs/rules.md` "Tests"; this slice may not change the scripts. | A follow-up of this task's own. |
| D5 | The divergence warning of `worktree-setup.sh` loses its three tests, and is added to #23's `worktree-setup.sh` entry as a warning no caller shows: it is printed on stdout, which `setup_task.py` reads only for the lines it parses, and on a failure the `detail` is stderr, never empty there. | A message nobody reads is no contract (`SPHarness/docs/rules.md`, "Tests"); its past failure (the reversed ancestry) never reached a user. Whether the warning goes or is shown is #23's decision, not this slice's (the user, after round 1). | Keeping one of its tests; cutting them with no #23 entry; filing a bug of its own. |
| D6 | Kept, though no ordinary use reaches them: the guards against a corrupt, hand-edited, interrupted or unreadable state — `setup_task.py`'s `except ImportError` around the render (a harness file that cannot be imported, after a partial or hand-edited update), the unreadable worktree directory, the forged commit subjects in `worktree-setup.sh`'s parsed lines, a `claude agents` listing that is not JSON, `gh` answers of an unusable shape, the label cache's bad entries, the marker of a fetch that is a directory or from the future, every guard the `worktree-setup.sh` tests list under WS-4, WS-5, WS-8 and WS-11 (planner's call). | The issue keeps the guards against a hand-edited or corrupt state. | Listing the `ImportError` on #23 (its test is also the trigger of five remedy tests). |
| D7 | The four tests that HAR-12's story names as "still proven by" stay: `test_context.py::test_issue_without_links`, `::test_parallel_gh_calls_get_devnull_stdin`, `::test_a_link_github_does_not_show_makes_the_links_unknown`, `test_setup_task.py::test_abandoned_blocker_stops` (planner's call). | The issue says HAR-13's story names none in these modules; HAR-12's names these four, which no other test replaces. | — |
| D8 | `test_context.py::test_base_exception_in_worker_still_drains_sibling` goes: no worker of `context.py` raises a `BaseException` that is not an `Exception`, and the clause that catches it is still run by every worker failure (planner's call). | A test of an input no real use gives; no line loses its last test, so nothing goes on #23. | Keeping it; listing the clause on #23. |
| D9 | The classification of every group of the four modules, and the planned fate of each test, are in this story; the implementer keeps the tables true to the PR, correcting a row the code proves wrong (planner's call). | As HAR-13 (D10): the plan is where the user sees what goes. | — |
| D10 | The times are measured as HAR-13 measured them (its D11): `verify.py --harness-tests`, wall-clock, before and after, on a quiet machine (no other `pytest` or `verify.py`, load average below 3), in this story's `Notes` (planner's call). | The issue asks for the full run's time. | A per-module timing run. |
| D11 | Once the PR's cuts are final, the implementer posts, on the user's yes, one comment on #23 with the entries of D4 and D5 as the PR made them, one per script, and one comment on #14 that lists the "still proven by" tests of this story in modules no slice of the chain owns, which #14 must not remove without a new proof. The briefs of #35 and #36 already send their planners to this story (planner's call). | As HAR-13 (D12): #14's planner never reads this story. | The planner at FINALIZE (the rows may still change). |

## Contracts

None. No script, page or agent changes: tests, their fixtures, and one test docstring of
`test_fetch_issue.py`.

## Design

### The shared states (D2)

- **The harness as a submodule** (the fixture `submodule`, once `harness`) is a state built once per run: the
  `make_repo` repository, `SPHarness/version` written, `make_submodule`. One fixture
  copies it into the test's `tmp_path` (`copy_state`) and gives both the `Repo` over the
  copy (with the environment `copy_state` returns and the sample's settings) and
  `HarnessOrigin.at` the copy; the submodule tests take that fixture and no longer take
  `repo`. `gone()` and `back()` rename the copy's origin only.
- **The worktree that merged the move** (the fixture `merged`, once `_merged_the_move`) is a state built the same way: `make_repo`, the `version`
  commit pushed, one `setup(BRANCH)`, `make_submodule`, the merge of the base in the
  worktree; it is copied by a fixture of the same shape. Each test writes its leftovers
  into the copy's worktree.
- `test_a_worktree_left_empty_is_filled_where_it_is` empties `SPHarness/` itself instead of
  running `git submodule deinit`: that command also drops the submodule's registration from
  the main checkout's configuration, which a killed setup keeps, and git then reads the
  address again from the committed `.gitmodules`, which a copied state cannot re-point for a
  clone (D-1).
- `make_repo` and `_gitrepo.py` are unchanged; no state holds an absolute path outside
  git's files (`SPHarness/docs/quality-gate.md`, "The sample project", already says
  so, and that a module builds its own states this way).

### Classification

Protects: **C** a contract of the script (arguments, output and files, exit codes,
what it refuses), **R** a rule of the method the agents follow, **F** a past failure,
**W** a message's wording that is no contract, **L** a line kept for coverage. The
history of these modules is squashed: F rests on the tests' docstrings and the
scripts' comments.

#### `test_setup_task.py`

What is parsed from `setup_task.py`: the agent (`sph-setup-task.md.j2`) reads the exit
code, `message`, `launch_error`, `answers[].answer` and `.run`, `missing`, `error`
(`agent render failed` exactly) with `detail` and its two remedy commands, and
`filed_issue`; `update_harness.py` runs it as a child and reads the exit code, `error`,
`stop`, `detail`, `message`, `filed_issue` and `issue_number`; `harness.md`,
`settings.md` and `issue-links.md` document the launcher's keys, exit 2 on bad settings,
exit 3 and `--despite-blockers`.

| # | Group | Protects | Plan |
|---|---|---|---|
| ST-1 | Fixtures: `_records`, `BaseWorld`, `_RealRefFormat`, `_make_fake_run`, `_fake_run_success`, `_composite_run`, `_run_setup`, `github`, `_fake_world`, `_main`, `_worktree_setup`, `_old_session`, `_claude_listing`, `_nothing_runs`, `_with_worktree_list`, `_listing`, `_listed_elsewhere`, `_recording_world`, `_base_main`, `_refused`, `assert_no_create` | — | `claude` answered in-process by one autouse fixture, `_claude_lists_nothing` (D3) |
| ST-2 | The lane declaration; refusal before any git command | C, R, F, L | 6 tests go |
| ST-3 | A failed render and its remedy in `detail` | C, F | 3 tests go |
| ST-4 | The next phase: the lane, unknown phases, `update-harness` | C, R | 1 case goes |
| ST-5 | Blockers: the stops, `answers`, `--despite-blockers`, unreadable links | C, R | 1 case goes; `test_abandoned_blocker_stops` stays (D7) |
| ST-6 | Arguments and issue sources: usage errors, `--new`, `filed_issue`, `--auto` | C, F | 2 cases go |
| ST-7 | Starting the next phase's session | C, F, W | keep |
| ST-8 | The sessions of an earlier setup; the parsers of `worktree-setup.sh`'s lines | C, R, F | 6 cases go |
| ST-9 | The sweep | R, C | 1 test goes |
| ST-10 | The worktrees directory from the settings | C, F | 12 cases and 1 test go |
| ST-11 | Settings that stop every setup: prefix, `paths`, `base_branch`; another prefix | C | 37 cases go; one case per code path stays |
| ST-12 | The task's base: `--base`, labels, origin, order before the fetch | C, R | 4 tests and 17 cases go |
| ST-13 | The project's worktree brick: its environment, its failure in `detail` | C | keep |

Test functions by group:

- ST-2: `test_complete_task_declaration_passes`, `test_check_declaration_returns_the_labels`, `test_undeclared_issue_refuses_with_backfill_command`, `test_conflicting_declaration_refuses`, `test_null_labels_reports_the_declaration_error_not_invalid_json`, `test_non_dict_json_refuses_with_the_structured_error`, `test_gh_failure_refuses`, `test_main_refuses_before_any_git_work`, `test_two_label_declaration_is_enough`
- ST-3: `test_render_import_error_fails_loudly`, `test_render_render_error_fails_loudly`, `test_a_missing_required_page_stops_the_setup`, `test_fail_render_remedy_carries_the_real_next_cmd`, `test_render_failure_remedy_uses_the_passed_next_cmd`
- ST-4: `test_setup_task_passes_labels_lane`, `test_unknown_phase_is_refused_before_any_call`, `test_the_move_of_the_harness_is_a_phase_the_setup_accepts`, `test_next_phase_follows_the_lane`
- ST-5: `test_open_blocker_stops_before_git`, `test_open_blocker_stop_lists_abandoned`, `test_abandoned_blocker_stops`, `test_open_blocker_stop_answers_every_way_forward`, `test_despite_blockers_goes_on`, `test_closed_blockers_go_on`, `test_links_unread`
- ST-6: `test_usage_errors_exit_2_before_any_call`, `test_new_refuses_an_incomplete_lane_before_gh`, `test_new_files_the_issue_then_sets_it_up`, `test_a_failure_after_the_issue_is_filed_names_it`, `test_auto_with_nothing_to_start_stops`, `test_auto_sets_up_the_pick`
- ST-7: `test_setup_starts_the_next_session`, `test_no_worktree_starts_nothing`, `test_a_failed_launch_does_not_fail_the_setup`, `test_setup_prints_no_hand_off_text`, `test_the_render_remedy_launches`
- ST-8: `test_a_new_worktree_forgets_the_sessions_of_an_earlier_setup`, `test_a_branch_only_setup_keeps_the_record`, `test_a_setup_rerun_on_an_existing_worktree_keeps_its_sessions`, `test_a_rebuilt_worktree_forgets_the_sessions_of_an_earlier_setup`, `test_a_failed_worktree_setup_forgets_the_sessions_only_when_the_worktree_was_absent`, `test_a_failed_setup_that_rebuilt_an_existing_worktree_forgets_the_sessions`, `test_a_failed_worktree_setup_with_no_record_writes_none`, `test_worktree_kept_reads_whole_newline_separated_lines`, `test_the_stale_sessions_are_named_when_the_render_fails`
- ST-9: `test_setup_sweeps_before_the_worktree_is_created`, `test_a_branch_only_setup_sweeps_too`, `test_an_earlier_session_is_removed_and_not_warned_about`, `test_a_failed_render_still_shows_the_sweep_lines`, `test_the_other_failures_show_the_sweep_lines`, `test_a_sweep_that_cannot_list_does_not_fail_the_setup`
- ST-10: `test_bad_settings_stop_before_anything_is_created`, `test_unusable_directory_stops_the_setup`, `test_the_ignore_check_asks_about_a_task_worktree`, `test_a_directory_that_cannot_be_created_stops_the_setup`, `test_a_kept_worktree_is_checked_in_its_own_directory`, `test_a_settings_directory_that_would_be_used_is_checked`, `test_a_listed_worktree_whose_parent_cannot_be_created_is_checked`, `test_setup_uses_the_configured_worktrees_dir`, `test_bad_settings_never_stop_a_branch_only_setup`, `test_existing_worktree_wins_over_the_settings`, `test_the_unlock_hint_reaches_the_detail`
- ST-11: `test_another_prefix_names_every_part_of_the_setup`, `test_a_prefix_the_settings_cannot_give_stops_every_setup`, `test_paths_that_cannot_be_used_stop_every_setup`, `test_a_bad_base_setting_stops_every_setup`
- ST-12: `test_the_default_base_labels_the_issue_and_cuts_from_origin_main`, `test_the_checks_come_before_the_fetch`, `test_a_labelled_issue_is_not_edited`, `test_the_base_option`, `test_the_base_option_replaces_two_labels_without_a_branch`, `test_a_label_without_a_branch_gives_the_base`, `test_the_worktree_script_gets_the_base`, `test_the_setting_is_the_default_base`, `test_new_labels_the_issue_at_creation`, `test_a_bad_base_option_is_refused`, `test_release_2_is_a_base`, `test_an_existing_branch_keeps_its_base`, `test_an_existing_branch_with_its_base_goes_on`, `test_an_existing_branch_with_no_label_gets_the_setting`, `test_bad_labels_are_refused`, `test_a_base_label_missing_on_origin_names_the_remedy`, `test_origin_that_cannot_be_read_stops`, `test_new_with_a_base_origin_cannot_read`, `test_a_label_that_cannot_be_made_stops`, `test_new_checks_the_lane_and_the_body_before_the_base`, `test_new_keeps_one_base_label`, `test_a_branch_on_origin_only_keeps_its_base`, `test_new_drops_a_base_label_of_any_case`
- ST-13: `test_the_script_runs_without_the_harness_environment`, `test_a_failed_step_is_in_the_detail`

#### `test_worktree_setup.py`

`setup_task.py` is the script's one caller: it reads the exit code, the line
`Worktree <dir> already set up on <branch> tracking origin/<branch>.` on exit 0, the
recovery lines (`Removing tracked worktree to recover...`, `Removing stale directory to
recover...`) and `Error: 'git worktree remove --force' failed on <dir>.` on any exit, and
shows stderr (else stdout) as `detail` on a failure. `project-scripts.md`,
`quality-gate.md`, `install.md` and `settings.md` describe the brick, the environment's
link, the submodule's fill and the worktrees directory.

| # | Group | Protects | Plan |
|---|---|---|---|
| WS-1 | Fixtures and helpers (`repo`, `harness`, `_merged_the_move`, `_recording_step`, `_seen_by_the_brick`, `_listed`, `_commit`, `upstream`, `origin_heads`, `assert_not_seeded`); a test of the fixture | — | two shared states (D2); the fixture's test goes |
| WS-2 | A new worktree; the re-run lines `setup_task.py` parses | C, F | 1 test folds |
| WS-3 | Arguments; the given directory | C, F, L | 8 cases and 1 test go; the trailing `/` goes to #23 (D4) |
| WS-4 | A listed worktree whose directory or `.git` is gone | C, F | 4 cases go; the guards stay (D6) |
| WS-5 | A worktree moved by hand | C, F | keep |
| WS-6 | A new branch starts from `origin/<base>` | C | keep |
| WS-7 | The divergence warning | W, F | 3 tests go (D5) |
| WS-8 | The project's brick | C, R, F | 1 test folds, 1 case goes |
| WS-9 | The harness's environment | C, R, L | 1 test goes (D4) |
| WS-10 | The submodule in a new or rebuilt worktree | C, F | 1 case goes |
| WS-11 | A worktree already set up whose `SPHarness/` is not filled | C, F | 3 cases go |

Test functions by group:

- WS-1: `test_the_repository_is_the_sample`
- WS-2: `test_task_mode`, `test_no_step_links_no_untracked_package`, `test_a_partial_worktree_is_reported_rebuilt`, `test_a_locked_partial_worktree_is_not_reported_rebuilt`, `test_a_stale_directory_is_reported_rebuilt`
- WS-3: `test_usage_errors`, `test_a_fourth_argument_is_a_usage_error`, `test_worktree_in_a_given_directory`
- WS-4: `test_a_deleted_worktree_is_rebuilt`, `test_a_deleted_worktree_is_rebuilt_elsewhere`, `test_a_deleted_locked_worktree_is_refused`, `test_a_deleted_worktree_keeps_local_commits`, `test_every_deleted_registration_of_the_branch_is_removed`, `test_a_recreated_directory_holding_only_clutter_is_rebuilt`, `test_a_recreated_directory_holding_files_is_refused`, `test_an_unreadable_worktree_is_not_taken_for_a_deleted_one`, `test_a_failed_content_check_removes_nothing`
- WS-5: `test_a_moved_worktree_is_repaired_not_rebuilt`, `test_a_moved_worktree_with_relative_paths_is_repaired`, `test_a_moved_worktree_that_holds_the_submodule_stops_the_setup`
- WS-6: `test_a_new_branch_starts_from_the_base`
- WS-7: `test_the_divergence_warning_names_the_base`, `test_no_warning_on_a_branch_that_holds_its_base`, `test_no_warning_on_a_branch_with_work_on_an_up_to_date_base`
- WS-8: `test_the_step_runs_once_in_the_worktree_before_the_push`, `test_the_step_does_not_run_on_a_worktree_already_set_up`, `test_a_failing_step_fails_the_setup_and_the_next_one_runs_it_again`, `test_a_worktree_the_failed_step_cannot_remove_is_said`, `test_a_brick_that_is_no_file_fails_the_setup`, `test_a_failed_step_in_a_rebuilt_worktree_lets_the_next_setup_succeed`
- WS-9: `test_the_harness_environment_is_linked_before_the_step`, `test_without_the_harness_environment_the_setup_says_so_and_succeeds`
- WS-10: `test_a_submodule_is_filled_before_the_step`, `test_a_rebuilt_worktree_reset_to_its_origin_branch_has_its_version`, `test_a_submodule_that_cannot_be_filled_leaves_no_worktree`
- WS-11: `test_a_worktree_left_empty_is_filled_where_it_is`, `test_a_worktree_that_merged_the_move_is_filled`, `test_another_file_there_stops_the_setup`, `test_the_setup_says_when_it_does_not_name_every_file`, `test_a_directory_there_that_cannot_be_read_stops_the_setup`, `test_a_fill_killed_after_its_git_file_is_finished`

#### `test_context.py`

The agents read `issue`, `title`, `story_exists`, `pr_number`, `pr_url`, `target`,
`lane`, `parent`, `parent_story`, `open_blockers` and `links_state`
(`_planner.md.j2`, `_implement.md.j2`, `_macros.md.j2`, `sph-create-plan.md.j2`,
`sph-update-harness.md.j2`, `planner-issues.md`, `split.md`, `issue-links.md`);
`render_agents.py` imports `fetch_issue_fields`. The byte form and the key order of the
JSON are no contract (W).

| # | Group | Protects | Plan |
|---|---|---|---|
| CX-1 | Helpers (`_Interrupt`, `_Call`, `_completed`, `_make_fake_run`, `_json_field`, `_select`, `_select_fallback`, `_notes`, `_run_main`, `_context`) | — | keep, but the options of `_make_fake_run` that only removed tests used |
| CX-2 | The JSON output, every key | C | 1 case goes |
| CX-3 | The body names no link | R, F | 2 tests go |
| CX-4 | The two `gh` calls overlap; stdin is `DEVNULL` | C, F | keep (D7) |
| CX-5 | The guard combinations | C | keep |
| CX-6 | A `gh` call that fails or raises | C | 1 case goes |
| CX-7 | No failure is discarded | F | 1 test goes (D8) |
| CX-8 | The native links | C, R | 1 test goes; `test_issue_without_links` stays (D7) |
| CX-9 | Links that cannot be read | C, F, R | 2 cases go; `test_a_link_github_does_not_show_makes_the_links_unknown` stays (D7) |
| CX-10 | Another prefix finds its story | C | keep |

Test functions by group:

- CX-2: `test_stdout_is_byte_identical`, `test_stdout_is_byte_identical_labelled_task`
- CX-3: `test_refs_in_body_sets_no_parent`, `test_null_body_from_the_api_does_not_crash`
- CX-4: `test_gh_calls_run_concurrently`, `test_parallel_gh_calls_get_devnull_stdin`
- CX-5: `test_guard_combinations`
- CX-6: `test_gh_failure_paths`, `test_pr_only_failure_propagates_without_a_note`
- CX-7: `test_both_gh_calls_raising_surfaces_both`, `test_local_git_failure_surfaces_sibling_gh_error`, `test_base_exception_in_worker_still_drains_sibling`, `test_caller_side_interrupt_is_not_settled_as_a_worker_outcome`
- CX-8: `test_native_links_are_emitted`, `test_parent_without_story_gives_empty_parent_story`, `test_open_blockers_are_sorted_and_closed_ones_dropped`, `test_issue_without_links`, `test_a_blocker_in_another_repository_does_not_block`
- CX-9: `test_unreadable_links_fall_back_to_issue_view`, `test_a_link_github_does_not_show_makes_the_links_unknown`
- CX-10: `test_another_prefix_finds_its_story`

#### `test_change_set.py`

`change_set.py` is a module: `verify.py` (`fetched_changes`, `Changes`, `paths`, `emit`),
`bricks.py` (`Changes`) and `lane_check.py` (`is_ci`, `task_issue`, `paths`,
`issue_labels`, `REPO_ROOT`) use it; it writes `.lane_check_cache`; `quality-gate.md`,
"The gate's base", names the line `[base] diff base: origin/<base>` and the warning on a
fallback or a failed fetch. The skip line (`fetch skipped (… ago)`) is W.

| # | Group | Protects | Plan |
|---|---|---|---|
| CS-1 | Fixtures and helpers (`cs`, `repo`, `setting`, `on_trunk`, `_cp`, `_git`, `_changed`, `_has_py`, `_ladder`, `_task`, `_branch`, `_ci_branch`, `_gh`, the routers and markers of the two classes) | — | keep, but `_has_py` and the router's options that only removed tests used |
| CS-2 | `is_ci` | C | 7 cases and 1 test go |
| CS-3 | `run`: a timeout is 124, a missing executable 127 | C, F | the real timeout child goes (D3) |
| CS-4 | What the change set lists, on real git | C, F, R | 12 tests go into the scenario test |
| CS-5 | Path spellings on real git | F | 2 tests go, 1 folds |
| CS-6 | Fail-closed; the listings' flags | C, L | 2 cases go, 1 test folds, 3 tests go (one by D4) |
| CS-7 | The base the change set is taken against | C | 1 test goes |
| CS-8 | The ladder and its warning | C, F | keep |
| CS-9 | The gate's base (`TestGateBase`) | C, R | 2 cases go |
| CS-10 | The task's issue | C, F | 3 cases go |
| CS-11 | The labels and their cache | C, R, F | 1 test and 3 cases go |
| CS-12 | `fetched_base` (`TestFetchedBase`) | C, F | 6 tests go (the ladder's own cases prove them) |
| CS-13 | The fetch's TTL: what counts as a fetch of origin's base | F, C | 4 tests and 1 case go, 1 test folds |
| CS-14 | The fetch's TTL: timing, skip line, retry | C, R, F, W | 4 tests go (one W, one by D4), 2 fold |

Test functions by group:

- CS-2: `test_ci_env`, `test_ci_unset_is_false`, `test_github_actions_provider_var_honored`
- CS-3: `test_run_maps_a_timeout_and_a_missing_executable_to_exit_codes`, `test_run_keeps_a_timeouts_partial_stderr`
- CS-4: `test_doc_only_change_has_no_python`, `test_an_untracked_py_is_listed`, `test_a_staged_only_py_is_listed`, `test_an_unstaged_only_py_is_listed`, `test_a_committed_only_py_is_listed`, `test_a_deleted_py_is_listed`, `test_a_py_matching_the_bases_content_is_listed`, `test_a_branch_behind_the_base_keeps_its_own_change_set`, `test_a_py_restored_in_the_working_tree_is_listed`, `test_a_staged_py_restored_in_the_working_tree_is_listed`, `test_untracked_files_are_the_pre_commit_runs_only`, `test_the_committed_range_is_unioned_not_substituted`, `test_a_staged_rename_lists_the_source_path`, `test_a_committed_rename_lists_the_source_path`, `test_the_changes_are_the_merge_base_and_every_path`
- CS-5: `test_a_non_ascii_tracked_py_is_listed_unquoted`, `test_a_non_ascii_untracked_py_is_listed_unquoted`, `test_quote_path_is_on_in_this_repository`, `test_a_path_with_a_newline_is_listed`
- CS-6: `test_any_git_failure_fails_closed`, `test_each_diff_rung_fails_closed_on_its_own`, `test_every_listing_is_nul_delimited_and_without_renames`, `test_an_empty_merge_base_fails_closed`, `test_no_base_gives_no_changes`, `test_a_git_failure_gives_no_changes`
- CS-7: `test_origin_base_is_preferred_over_the_local_base`, `test_the_change_set_is_scoped_to_the_base`
- CS-8: `test_the_ladder_walks_the_base`, `test_an_unreachable_ref_warns_unless_silenced`
- CS-9: `TestGateBase::*` (`test_the_pr_base_in_ci_wins`, `test_an_empty_pr_base_is_ignored`, `test_the_label_of_a_task_branch`, `test_no_label_gives_the_setting`, `test_a_branch_that_is_no_task_gives_the_setting`, `test_unusable_labels_give_the_setting_with_a_warning`, `test_names_that_cannot_be_read_give_the_setting_with_a_warning`, `test_an_unreadable_setting_gives_the_default_with_a_warning`, `test_a_label_wins_over_an_unreadable_setting`, `test_the_base_is_resolved_once`), `test_the_base_in_no_repository_is_the_default_one`
- CS-10: `test_a_task_branch_resolves`, `test_a_branch_that_is_no_task_resolves_to_none`, `test_a_detached_head_takes_the_override_in_ci_only`, `test_a_suffix_that_is_not_plain_digits_names_no_issue`, `test_the_prefix_is_the_settings_one`
- CS-11: `test_a_complete_declaration_is_cached_and_reused`, `test_an_incomplete_declaration_is_never_cached`, `test_the_cache_is_keyed_on_issue_and_branch`, `test_an_unusable_cache_entry_is_read_again`, `test_an_unreadable_cache_is_read_again`, `test_ci_bypasses_the_cache`, `test_a_cache_that_cannot_be_written_is_no_failure`, `test_what_gh_answers`, `test_gh_that_cannot_run_reads_no_labels`, `test_the_gh_call_is_bounded`, `test_the_labels_are_read_once_per_process`
- CS-12: `TestFetchedBase::*` (`test_origin_main_wins`, `test_fetches_origin_main_before_resolving_refs`, `test_falls_back_to_local_main`, `test_falls_back_to_upstream_merge_base`, `test_none_when_no_upstream`, `test_none_when_merge_base_fails`, `test_fetch_is_bounded_by_timeout`, `test_fetch_failure_emits_warning`, `test_skips_origin_main_without_merge_base`, `test_none_when_no_ref_is_reachable`)
- CS-13: `TestFetchTtl::` `test_marker_recording_another_remotes_main_still_fetches`, `test_marker_recording_origins_main_skips`, `test_dot_git_suffix_does_not_break_the_match`, `test_the_user_of_the_url_does_not_break_the_match`, `test_unresolvable_origin_url_still_fetches`, `test_empty_origin_url_still_fetches`, `test_marker_recording_another_branch_still_fetches`, `test_marker_recording_main_among_several_refs_skips`, `test_main_only_as_not_for_merge_still_counts`, `test_unreadable_marker_still_fetches`, `test_zero_byte_marker_still_fetches`, `test_failed_fetch_warning_is_not_suppressed_on_the_next_run`, `test_future_mtime_still_fetches`
- CS-14: `TestFetchTtl::` `test_marker_path_comes_from_git_rev_parse_git_path`, `test_inside_ttl_skips_fetch_and_emits_skip_line`, `test_skip_line_renders_seconds_under_a_minute`, `test_outside_ttl_fetches`, `test_missing_marker_fetches`, `test_rev_parse_failure_fetches`, `test_empty_git_path_stdout_fetches`, `test_fetch_failure_warning_survives_the_ttl_path`, `test_unresolvable_base_after_a_skip_retries_with_the_fetch`, `test_no_infinite_retry_when_the_fetch_cannot_help`, `test_shallow_clone_warning_is_not_duplicated_by_the_retry`

The scenario test, `test_the_changes_are_the_merge_base_and_every_path`, which CS-4's
rows rely on: a fork; the base then commits `theirs.md` and `gone.md`; it asserts
`changes.base == fork` and exactly `committed.md` (committed, then deleted from the
working tree), `docs/a.md` (edited, never staged), `mod.py` and `moved.py` (`git mv`,
committed), `new.md` (untracked), `staged.md` (staged). Git renames by default, so it
fails if `--no-renames` is dropped, and if a diff is taken against the base's tip.

### Tests removed

Kept as planned; the implementer corrects a row that the code proves wrong, and adds a
row for any other removal. A removed case is named by its id on the base; a kept case by
its id in the PR (cutting cases renumbers the ids, and a test left with one case is no
longer parametrized: that case is named by its id on the base). Line numbers are those of the scripts on the base.

#### `test_setup_task.py`

The early read (lines 635–640: `if not args.no_worktree or args.new:` reads the prefix,
the base setting and the paths, then checks `--base`) and the late read (685–691: the
same for a branch-only setup of an existing issue).

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_complete_task_declaration_passes` | a complete declaration passes | every successful setup: `test_new_files_the_issue_then_sets_it_up`, `test_setup_task_passes_labels_lane`; the truth table in `test_targets.py` |
| `test_check_declaration_returns_the_labels` | the labels returned; one `gh` call | the labels reach the render (`test_the_default_base_labels_the_issue_and_cuts_from_origin_main`) and the launcher (`test_setup_task_passes_labels_lane`); the single call is L |
| `test_conflicting_declaration_refuses` | two `target:` labels refused | `test_undeclared_issue_refuses_with_backfill_command` (same `not ok` branch); `test_targets.py::test_validate_declaration_two_axes_refusals[labels3-expected_missing3]` |
| `test_null_labels_reports_the_declaration_error_not_invalid_json` | `"labels": null` gives the refusal | `test_utils.py::test_read_issue_defaults_to_the_labels_and_takes_null_labels`; `test_main_refuses_before_any_git_work` (`[]` → the refusal) |
| `test_non_dict_json_refuses_with_the_structured_error` (3) | a JSON error, no traceback | `test_utils.py::test_read_issue_raises_on_an_unusable_answer[not-an-object]`; `test_gh_failure_refuses` (the same `except IssueReadError`) |
| `test_two_label_declaration_is_enough` | `kind` and `target` alone suffice | every success test (`_TASK` has no `scale:*`) |
| `test_a_missing_required_page_stops_the_setup` | a missing page → `agent render failed` | `test_render_render_error_fails_loudly` (the same `except`); `test_render_agents.py::test_a_missing_required_page_stops_the_render[absent-rules]` |
| `test_fail_render_remedy_carries_the_real_next_cmd` (2) | the remedy carries the phase, slash stripped | `test_render_import_error_fails_loudly` (`/create-plan` → `--next-cmd create-plan`); `test_the_move_of_the_harness_is_a_phase_the_setup_accepts` |
| `test_render_failure_remedy_uses_the_passed_next_cmd` | the passed `--next-cmd` in the remedy | `test_the_move_of_the_harness_is_a_phase_the_setup_accepts` (a passed phase other than the lane's) |
| `test_unknown_phase_is_refused_before_any_call` (`//create-plan`) | refused before any call | `[made-up-phase]`, no longer parametrized; `launchers/test_phase_mapping.py::test_resolve_strips_only_leading_slash` |
| `test_despite_blockers_goes_on` (`abandoned`) | both stops skipped | `[open]`, no longer parametrized: one `if not despite` holds both stops |
| `test_a_failure_after_the_issue_is_filed_names_it` (`new-branch`, `existing-branch`) | `Failed to create branch`, with or without `filed_issue` | `[new]`, `[existing]`, a failed fetch (`output_json` adds `filed_issue` to any error); `test_the_other_failures_show_the_sweep_lines[branch]` |
| `test_a_failed_setup_that_rebuilt_an_existing_worktree_forgets_the_sessions` (`stdout1-True`) | the stale-directory line → sessions forgotten | the partial-state case (the same `_RECOVERY_LINES`); `test_worktree_setup.py::test_a_stale_directory_is_reported_rebuilt` |
| same (`Error: /w/SMP_42 has uncommitted changes…-False`) | a refusal keeps the sessions | `test_a_failed_worktree_setup_forgets_the_sessions_only_when_the_worktree_was_absent[worktree]` |
| same (`stdout4-False`) | a failed remove keeps the sessions | `test_worktree_setup.py::test_a_locked_partial_worktree_is_not_reported_rebuilt`; `[worktree]` above; the commit-subject case stays (F) |
| `test_worktree_kept_reads_whole_newline_separated_lines` (the plain `…\n-True`) | the early-return line read | `test_worktree_setup.py::test_task_mode`; `test_a_setup_rerun_on_an_existing_worktree_keeps_its_sessions`; `[…\r\n-True]` stays |
| same (`…x\x0bWorktree…-False`) | `\x0b` ends no line | `[…x\u2028Worktree…-False]` (the same `split("\n")`, F) |
| same (`-False`, empty) | empty output | L |
| `test_a_branch_only_setup_sweeps_too` | a branch-only setup sweeps | `test_the_other_failures_show_the_sweep_lines[branch]` (a `--no-worktree` setup with the `Sessions:` line); `test_setup_sweeps_before_the_worktree_is_created` |
| `test_bad_settings_stop_before_anything_is_created` (`settings.json-argv1`, `settings.json-argv2`, `settings.local.json-argv0`, `-argv1`, `-argv2`) | exit 2 naming the file | `[settings.json-argv0]`, no longer parametrized (one `check_worktrees_dir` before the `--auto` and `--new` branches); `test_project_settings.py::test_bad_settings_name_the_file[content4-worktrees_dir-settings.local.json]` |
| `test_unusable_directory_stops_the_setup` (`False`) | an unignored directory stops | `[True]`, no longer parametrized |
| `test_a_directory_that_cannot_be_created_stops_the_setup` (`name-too-long`) | stops before the issue is filed | `[file]`, no longer parametrized; `test_project_settings.py::test_a_name_too_long_cannot_be_looked_at` |
| `test_a_kept_worktree_is_checked_in_its_own_directory` (`argv1`) | the kept worktree's parent checked under `--auto` | `[argv0]`, no longer parametrized (the same lines once the issue is known); `test_auto_sets_up_the_pick` |
| `test_a_settings_directory_that_would_be_used_is_checked` (`name-too-long`) | stops | `[file-not-listed]`; `test_project_settings.py::test_a_name_too_long_cannot_be_looked_at` |
| `test_bad_settings_never_stop_a_branch_only_setup` (`null-dir`, `too-deep`) | a branch-only setup not stopped | `[not-json]`, no longer parametrized; `launchers/test_sweep.py::test_unreadable_settings_keep_the_default_dir` |
| `test_existing_worktree_wins_over_the_settings` (`SMP_42-gone-False`) | a listed worktree whose folder is gone follows the settings | `test_a_listed_worktree_whose_parent_cannot_be_created_is_checked[folder-gone-under-a-file]` |
| `test_the_unlock_hint_reaches_the_detail` | the script's stderr is the `detail` | `test_a_failed_step_is_in_the_detail` (the same `result.stderr.strip()`); the hint in `test_worktree_setup.py::test_a_deleted_locked_worktree_is_refused` |
| `test_a_prefix_the_settings_cannot_give_stops_every_setup` (16: `issue-tracked-bad-value`, `issue-tracked-no-key`, `issue-branch-only-tracked-bad-value`, `issue-branch-only-tracked-no-key`, `issue-branch-only-local-key`, `new-tracked-not-json`, `new-tracked-bad-value`, `new-tracked-no-key`, `new-local-key`, `new-branch-only-tracked-bad-value`, `new-branch-only-tracked-no-key`, `new-branch-only-local-key`, `auto-tracked-not-json`, `auto-tracked-bad-value`, `auto-tracked-no-key`, `auto-local-key`) | exit 2, nothing filed, no git command | kept: `[issue-tracked-not-json]` (early read), `[issue-branch-only-tracked-not-json]` (late read), `[new-branch-only-tracked-not-json]` (the `or args.new` clause), `[issue-local-key]`; `new-*` and `auto-*` take the early read before their branches; the contents by `test_project_settings.py::test_a_bad_prefix_names_the_tracked_file[7x]`, `test_task_names.py::test_no_file_or_no_key_stops[content1-main]`, `test_project_settings.py::test_the_key_in_the_local_file_names_it[None-ZZ]` |
| `test_paths_that_cannot_be_used_stop_every_setup` (12: the `trunk` and `/src` cases of `issue-`, `issue-branch-only-`, `new-`, `new-branch-only-`, `auto-`, and `new-None`, `auto-None`) | exit 2 naming the tracked file | kept: `[issue]`, `[issue-branch-only]`, `[new-branch-only]`, with no settings file; the contents by `test_project_settings.py::test_missing_paths_are_an_error[content1]`, `::test_bad_paths_name_the_tracked_file_and_the_entry[form-7]` |
| `test_a_bad_base_setting_stops_every_setup` (9: `issue-tracked-head`, `issue-local-key`, `issue-branch-only-tracked-head`, `issue-branch-only-local-key`, `new-tracked-null`, `new-tracked-head`, `new-local-key`, `new-branch-only-tracked-head`, `new-branch-only-local-key`) | exit 2 naming the file, no base call | kept: `[issue]`, `[issue-branch-only]`, `[new-branch-only]`, with a tracked `null`; the contents by `test_project_settings.py::test_a_bad_base_names_the_tracked_file[HEAD]`, `test_task_base.py::test_require_setting_names_the_local_file`, `test_project_settings.py::test_the_base_in_the_local_file_names_it` |
| `test_a_labelled_issue_is_not_edited` | a labelled issue is not edited | `test_task_base.py::test_set_label_does_nothing_when_the_label_is_there`; `test_an_existing_branch_with_its_base_goes_on` (`label_calls() == []` through `main()`) |
| `test_the_setting_is_the_default_base` | the setting is the base | `test_the_default_base_labels_the_issue_and_cuts_from_origin_main` (its setting is the sample's `trunk`) |
| `test_release_2_is_a_base` | `release_2` accepted | `test_task_base.py::test_a_good_base_has_no_problem[release_2]`; `test_the_base_option` |
| `test_a_bad_base_option_is_refused` (13: `HEAD`, `-x`, `@{-1}`, `a,b`, the 46 `a`, `SMP_12`, each with `False-` and `True-`, and `False-`, the empty one) | refused, nothing filed or cut | kept: `[False-beta-x]` (missing on origin), `[True-beta-x]` (`check_on_origin`), `[False-a..b]` (late name check), `[True-a..b]` (early), `[True-]` (an empty base is no default one: `is not None`, the one line of both reads); the names by `test_task_base.py::test_a_bad_base_has_a_problem` |
| `test_an_existing_branch_keeps_its_base` (`labels0-trunk`) | a branch with no label refuses another `--base` | `[labels1-beta-test]`, no longer parametrized; `test_a_branch_on_origin_only_keeps_its_base` |
| `test_bad_labels_are_refused` (`labels1-True`, `labels1-False`) | `base:a..b` refused | `[True]`, `[False]`, two labels (the same `label_error`); `test_task_base.py::test_an_invalid_base_label_is_refused` |
| `test_new_keeps_one_base_label` | `--new` keeps one base label | `test_new_drops_a_base_label_of_any_case[base:y]` |
| `test_new_drops_a_base_label_of_any_case` (`BASE:x`) | an upper-case base label dropped | `[Base:integration]` (the same `is_base_label`) |

#### `test_worktree_setup.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_the_repository_is_the_sample` | the fixture's files and state | not a contract of the script; `test_sample.py` proves the sample; every test uses the fixture |
| `test_no_step_links_no_untracked_package` | without a brick, no untracked package is linked | folded into `test_task_mode` (the package written before its first setup; `not exists`, `not is_symlink`) |
| `test_usage_errors` (`args0`, `args1`, `args2`) | a wrong count refused | `[args0]`, `[args1]` (the same `$# -ne 3`) |
| `test_usage_errors` (`args5`, `args7`, `args10`, `args13`) | a bad branch refused | `[args3]`, `[args4]`, `[args5]`, `[args6]`: one case per clause of the branch pattern |
| `test_usage_errors` (`args15`) | an invalid base refused | `[args7]` (the same `check-ref-format --branch` failure); `[args8]`, `[args9]` stay |
| `test_a_fourth_argument_is_a_usage_error` | four arguments refused, nothing created | `test_usage_errors[args1]` (the same call: rc 1, `Usage:`, `<base>`, no worktrees directory); the rest of the usage line is W |
| `test_a_deleted_worktree_is_rebuilt` (`SMP_42`) | rebuilt | `[XY_42]`, no longer parametrized (the same path, and the module's run with another prefix) |
| `test_a_deleted_locked_worktree_is_refused` (`None`) | refused with the unlock hint | `[on an external volume]`, no longer parametrized (the lock flag is not read on this branch); the lock without a reason by `test_a_recreated_directory_holding_files_is_refused[locked]` |
| `test_a_deleted_worktree_keeps_local_commits` (`ahead`) | local commits kept and pushed | `[stale-directory]` (the same removal, reuse and push, same asserts) |
| `test_a_recreated_directory_holding_only_clutter_is_rebuilt` (`False`) | rebuilt in the same directory | `[True]`, no longer parametrized (the directory removed is the listed one, not the one given); `test_a_deleted_worktree_is_rebuilt` |
| `test_a_failing_step_fails_the_setup_and_the_next_one_runs_it_again` (`new-branch`) | a failed brick on a new branch | `[unignored-file]` (the same branch, failure and asserts) |
| `test_the_step_does_not_run_on_a_worktree_already_set_up` | no brick on a re-run | folded into `test_the_step_runs_once_in_the_worktree_before_the_push` (a second setup: "already set up", one run) |
| `test_the_divergence_warning_names_the_base` | the warning, against `origin/<base>` | D5: a warning no caller shows; #23 |
| `test_no_warning_on_a_branch_that_holds_its_base` | no warning | D5 |
| `test_no_warning_on_a_branch_with_work_on_an_up_to_date_base` | no warning on the reversed ancestry | D5 |
| `test_without_the_harness_environment_the_setup_says_so_and_succeeds` | no `.sph/venv`: the message, success | D4, #23 (`setup_task.py` builds the environment or stops first); success without a link is run by every other test (`make_repo` makes no `.sph/venv`) |
| `test_a_submodule_that_cannot_be_filled_leaves_no_worktree` (`rebuilt`) | a failed fill in a rebuilt worktree | `test_a_failed_step_in_a_rebuilt_worktree_lets_the_next_setup_succeed` (the same reset and drop); `test_a_rebuilt_worktree_reset_to_its_origin_branch_has_its_version`; `[new]` stays, no longer parametrized |
| `test_a_worktree_that_merged_the_move_is_filled` (`nothing`) | an empty `SPHarness/` after the merge filled | `[caches]`, no longer parametrized; `test_a_worktree_left_empty_is_filled_where_it_is` |
| `test_another_file_there_stops_the_setup` (`mine.log`) | a file outside `__pycache__/` stops the setup | `[a.pyc]` (the same clause, stricter); `[scripts/__pycache__/mine.md]`, `[scripts/__pycache__/sub/a.pyc]` stay |
| `test_the_setup_says_when_it_does_not_name_every_file` (`6`) | five named, "and more" | `[3000]` (the same lines, and SIGPIPE, F); `[5]` keeps the boundary |

`test_worktree_in_a_given_directory` keeps its case; its re-run passes the plain
directory instead of `<dir>//` (D4).

#### `test_context.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_stdout_is_byte_identical` (`no-story`) | the JSON with no story and no labels | `test_stdout_is_byte_identical_labelled_task` (no story); `[with-story]` (no labels), no longer parametrized |
| `test_refs_in_body_sets_no_parent` | a `Refs #N` sets no parent | `context.py` reads no body; `test_stdout_is_byte_identical_labelled_task` (body `Refs #321`, `parent: null`) |
| `test_null_body_from_the_api_does_not_crash` | `"body": null` does not crash | `test_issue_links.py::test_read_links_null_body_is_empty` (the only reader of the body); `test_fetch_issue.py`'s "Twin of" points there (D1) |
| `test_gh_failure_paths` (`both-fail`) | both reads fail, each degrades | `[title-fails]`, `[pr-fails]` (independent futures) |
| `test_base_exception_in_worker_still_drains_sibling` | a worker's non-`Exception` drained | D8 |
| `test_unreadable_links_fall_back_to_issue_view` (`unparseable`, `graphql-errors`) | the fallback on `LinkError` | `[non-zero-exit]`, no longer parametrized (the same `except LinkError`); `test_issue_links.py::test_read_links_unusable_answer_raises_link_error[unparseable]`; `test_a_link_github_does_not_show_makes_the_links_unknown` (an answer with `errors`) |
| `test_a_blocker_in_another_repository_does_not_block` | a blocker elsewhere left out | `test_issue_links.py::test_links_to_other_repositories_are_left_out` (the filter, in the group of its subject); `test_open_blockers_are_sorted_and_closed_ones_dropped` |

The module docstring and `test_caller_side_interrupt_is_not_settled_as_a_worker_outcome`'s
docstring stop naming the removed tests; the module docstring says what the module
proves (the JSON the agents read, the overlap of the two calls, no failure discarded),
not the history of a refactor.

#### `test_change_set.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_ci_env` (`yes-True`, `on-True`, `y-True`, `t-True`, `T-True`, `0-False`, `n-False`) | each spelling | the same membership line; kept: `true`, `1`, `TRUE`, `  true `, `false`, `""` |
| `test_ci_unset_is_false` | unset is false | `test_ci_env[-False]` (the same `""`) |
| `test_run_maps_a_timeout_and_a_missing_executable_to_exit_codes` (its timeout half) | 124, with the note | `test_run_keeps_a_timeouts_partial_stderr`; the test keeps its 127 half, renamed `test_a_missing_executable_is_exit_127` |
| `test_doc_only_change_has_no_python` | an unstaged edit | the scenario (`docs/a.md`) |
| `test_an_untracked_py_is_listed` | untracked listed | the scenario (`new.md`) |
| `test_a_staged_only_py_is_listed` | staged listed | the scenario (`staged.md`) |
| `test_an_unstaged_only_py_is_listed` | unstaged listed | the scenario (`docs/a.md`) |
| `test_a_committed_only_py_is_listed` | committed listed | the scenario (`committed.md`, `moved.py`) |
| `test_a_deleted_py_is_listed` | a deletion listed | the scenario (`mod.py`) |
| `test_a_py_matching_the_bases_content_is_listed` | scoped to the merge-base | the scenario (`base == fork`; `theirs.md`, `gone.md` out) |
| `test_a_branch_behind_the_base_keeps_its_own_change_set` | the base's commits stay out | the scenario (`theirs.md`, `gone.md`) |
| `test_a_py_restored_in_the_working_tree_is_listed` | committed then restored, listed | the scenario (`committed.md`) |
| `test_the_committed_range_is_unioned_not_substituted` | a staged file with commits | the scenario (`staged.md`) |
| `test_a_staged_rename_lists_the_source_path` | both sides of a move | the scenario (`mod.py`, `moved.py`); `test_any_git_failure_fails_closed` (each listing by its exact command) |
| `test_a_committed_rename_lists_the_source_path` | the same, committed | the scenario |
| `test_a_non_ascii_untracked_py_is_listed_unquoted` | untracked non-ASCII, unquoted | `test_a_non_ascii_tracked_py_is_listed_unquoted`; `test_any_git_failure_fails_closed[ls-files]` (its exact command, `-z` included); `test_verify.py::test_the_bricks_get_the_merge_base_and_the_real_change_set` |
| `test_quote_path_is_on_in_this_repository` | plain git quotes the path | folded into `test_a_non_ascii_tracked_py_is_listed_unquoted` |
| `test_a_path_with_a_newline_is_listed` | a newline survives | the same `-z` and `split("\0")`: the non-ASCII test; `test_the_change_set_is_scoped_to_the_base` |
| `test_any_git_failure_fails_closed` (`base`, `merge-base`) | no base → `None` | reached only by an empty exit-0 answer git never gives (D4); `test_no_base_gives_no_changes`; `test_the_ladder_walks_the_base[none, nothing-reachable]` |
| `test_each_diff_rung_fails_closed_on_its_own` (2) | each diff fails closed | folded into `test_any_git_failure_fails_closed` (`[committed]`, `[index]`; its `[diff]` now fails the working tree's listing alone, so each of the four listings is proven by itself) |
| `test_a_git_failure_gives_no_changes` | an `ls-files` failure → `None` | `test_any_git_failure_fails_closed[ls-files]` |
| `test_every_listing_is_nul_delimited_and_without_renames` | `-z` on the four listings, `--no-renames` on the three diffs | `test_any_git_failure_fails_closed`, which now matches each listing by its exact command |
| `test_an_empty_merge_base_fails_closed` | an empty merge-base → `None` | D4, #23 |
| `test_origin_base_is_preferred_over_the_local_base` | `origin/<base>` first | `test_the_ladder_walks_the_base[origin]`; `TestFetchedBase::test_origin_main_wins` |
| `TestGateBase::test_no_label_gives_the_setting` (`labels1`) | `[]` gives the setting | `[labels0]`, no longer parametrized |
| `TestGateBase::test_unusable_labels_give_the_setting_with_a_warning` (`labels2-base:a..b`) | an invalid label warns | `[labels1-base:a]` (the same `except`); `test_task_base.py::test_an_invalid_base_label_is_refused` |
| `test_a_suffix_that_is_not_plain_digits_names_no_issue` (`1_000`, `""`, `x2`) | no issue | `[332_2]` (F), no longer parametrized; `test_task_names.py::test_other_names_are_no_task_dir_shape`, `::test_a_name_that_is_not_a_task_gives_none` |
| `test_the_cache_is_keyed_on_issue_and_branch` | another issue reads again | `test_an_unusable_cache_entry_is_read_again[another-issue]`, whose entry is now fresh (on the base its time was in the future, which alone refused it, as for `[no-list]` and `[no-strings]`) |
| `test_what_gh_answers` (`timeout`, `null`, `number`) | `None` | `[gh-failure]` (the same `returncode`), `[list]` (the same `AttributeError`) |
| `TestFetchedBase::test_falls_back_to_local_main` | the ladder after the fetch | `test_the_ladder_walks_the_base[local]` |
| `TestFetchedBase::test_falls_back_to_upstream_merge_base` | upstream; `diff base:` | `[upstream]`; the line by `test_origin_main_wins` |
| `TestFetchedBase::test_none_when_no_upstream` | `None` | `[none]`; `test_no_base_gives_no_changes` |
| `TestFetchedBase::test_none_when_merge_base_fails` | `None` | `[no-merge-base]` |
| `TestFetchedBase::test_skips_origin_main_without_merge_base` | skipped, with a warning | `[unreachable-origin]`; `test_an_unreachable_ref_warns_unless_silenced` |
| `TestFetchedBase::test_none_when_no_ref_is_reachable` | `None` | `[nothing-reachable]` |
| `TestFetchTtl::test_marker_recording_origins_main_skips` | origin's record skips | `test_inside_ttl_skips_fetch_and_emits_skip_line`; `test_the_user_of_the_url_does_not_break_the_match[https…]` |
| `TestFetchTtl::test_dot_git_suffix_does_not_break_the_match` | a trailing `.git` matches | each kept case of `test_the_user_of_the_url_does_not_break_the_match` |
| `TestFetchTtl::test_the_user_of_the_url_does_not_break_the_match` (`ssh://git@host/o/repo.git-ssh://host/o/repo`) | the user dropped | the `https` case (the same `re.sub`) |
| `TestFetchTtl::test_empty_origin_url_still_fetches` | an empty URL fetches | D4, #23 |
| `TestFetchTtl::test_marker_recording_main_among_several_refs_skips` | the base among several refs | folded into `test_main_only_as_not_for_merge_still_counts` (its marker gains a first line for another branch) |
| `TestFetchTtl::test_zero_byte_marker_still_fetches` | a zero-byte marker fetches | `test_failed_fetch_warning_is_not_suppressed_on_the_next_run` (the same marker) |
| `TestFetchTtl::test_marker_path_comes_from_git_rev_parse_git_path` | the marker's path from git | folded into `test_inside_ttl_skips_fetch_and_emits_skip_line` |
| `TestFetchTtl::test_skip_line_renders_seconds_under_a_minute` | `12s ago` | W: no page or script reads the skip line |
| `TestFetchTtl::test_rev_parse_failure_fetches` | a failed probe fetches | `TestFetchedBase::test_fetch_is_bounded_by_timeout`, `::test_fetches_origin_main_before_resolving_refs` (their probe fails; one fetch) |
| `TestFetchTtl::test_empty_git_path_stdout_fetches` | an empty probe fetches | D4, #23 |
| `TestFetchTtl::test_fetch_failure_warning_survives_the_ttl_path` | a failed fetch warns | `TestFetchedBase::test_fetch_failure_emits_warning` (identical) |
| `TestFetchTtl::test_no_infinite_retry_when_the_fetch_cannot_help` | one retry, then `None` | folded into `test_shallow_clone_warning_is_not_duplicated_by_the_retry` (one fetch) |

## Acceptance criteria

- **AC-1** — The story's "Classification" holds every group of the four modules, and
  every test function of the base belongs to one group. Verified by: manual check.
- **AC-2** — Every test or case the PR removes from the four modules has its row in
  "Tests removed", with what it proved and the test that still proves it or why it no
  longer needs to be; no row names as "still proven by" a test the PR removes, and the
  four tests of D7 are still in the tree. No test is removed but those the tables name.
  Verified by: manual check of the diff of `SPHarness/tests/` against the tables.
- **AC-3** — `test_worktree_setup.py`'s `harness` world and the worktree that merged the
  move are built once per run through `built_state` and `copy_state` of `_sample.py`, and
  `worktree-setup.sh` still runs as a `bash` process in every test of the module.
  Verified by: manual check of the fixtures.
- **AC-4** — No test of `test_setup_task.py` starts the fake `claude` as a process: the
  module's autouse fixture (D3) reads the fake's log when each test ends, those that
  patch `subprocess.run` themselves included, and fails the test if the fake logged a
  call.
  Verified by: the fixture's assert, in every test of the module; manual check that the
  fixture is autouse and that its assert reads the fake's log.
- **AC-5** — The four modules pass with xdist and without it:
  `python SPHarness/scripts/verify.py --quick` on them, and
  `.sph/venv/bin/python -m pytest SPHarness/tests/test_worktree_setup.py -c
  SPHarness/pytest.ini --rootdir=. --confcutdir=SPHarness/tests -p no:xdist`, and the
  same with one node id alone; and the full run, in CI. Verified by: those commands, and
  CI.
- **AC-6** — No file changes but the four modules, `SPHarness/tests/test_fetch_issue.py`
  (its docstring) and `docs/stories/HAR-34.*`. Verified by: `git diff --stat
  origin/main...HEAD`.
- **AC-7** — The suite is green, and CI's measured run is at or above the 90 % tripwire;
  or below it on the user's yes, asked by the implementer when the cuts cross it only by
  removing tests of lines no real use reaches (D4), before putting back any test, the
  answer recorded in `Notes`. Verified by: CI; manual check of `Notes`.
- **AC-8** — The story's `Notes` give the full run's wall-clock time, before and after,
  measured as D10 says, with the conditions. Verified by: manual check.
- **AC-9** — #23 holds a comment with the entries of D4 and D5, one per script, as the
  PR made them; #14 holds a comment that lists the "still proven by" tests of this story
  in modules no slice of the chain owns (D11). Verified by: `gh issue view 23 --comments`
  and `gh issue view 14 --comments`.

## Task breakdown

1. **Measure "before"** on the base, machine quiet (D10).
2. **The shared states and the cuts of the worktree script's tests** (D2, D4, D5).
   File: `SPHarness/tests/test_worktree_setup.py` (AC-2, AC-3).
3. **The cuts of the setup's tests, and the sweep in-process** (D3): the autouse
   fixture first, then the cuts. File: `SPHarness/tests/test_setup_task.py` (AC-2,
   AC-4).
4. **The cuts of `test_context.py` and `test_change_set.py`** (D3, D4, D8), and the
   docstring of `SPHarness/tests/test_fetch_issue.py` (D1) (AC-2).
5. **Keep the story true**, then **measure "after"**; if the coverage falls below the
   tripwire, ask the user (AC-7) (AC-1, AC-2, AC-7, AC-8).
6. **The comments on #23 and #14**, on the user's yes (D11): `gh issue comment 23
   --body-file <file>` and `gh issue comment 14 --body-file <file>` (AC-9).

## Out of scope

- Changing what the scripts do, the lines of #23 and the divergence warning included.
- The modules of the later slices (#35, #36) and of #14.

## Follow-ups

- #23, "Remove from the harness's scripts what no real use reaches": the entries of D4
  and D5, one per script, posted as a comment (D11).
- #14, "Cut the rest of the harness's tests": the tests of the "still proven by" column
  in modules no slice of the chain owns (`test_targets.py`, `test_utils.py`,
  `test_render_agents.py`, `launchers/test_phase_mapping.py`, `test_project_settings.py`,
  `test_task_base.py`, `test_task_names.py`, `test_issue_links.py`, and
  `test_sample.py::test_a_copy_pushes_into_its_own_origins_and_leaves_the_state_alone`,
  the proof of D2's copies), posted as a comment (D11).

### Found during implementation

- D-1 — A copied test state cannot clone a submodule from its `.gitmodules` — `copy_state` of
  `SPHarness/tests/_sample.py` says that the copy's `gitconfig` maps the address the committed
  `.gitmodules` holds; git applies that mapping (`insteadOf`) to a fetch, but `git clone` first
  looks for the local path and fails, so a test that registers the submodule again in a copy
  cannot fill it. Either the docstring says so, or the states use an address that can be mapped
  (`file://`). Free.

## Risks

- A "still proven by" in a module of a later slice — `launchers/test_sweep.py::test_unreadable_settings_keep_the_default_dir`
  (#35), `test_verify.py::test_the_bricks_get_the_merge_base_and_the_real_change_set`
  (#36) — could be cut there: both briefs send their planner to this story's column.
- A copied submodule world that still points at its template would let one test write
  into every other's state; the copy is the one HAR-13 proved (`test_sample.py`), and
  AC-5 runs the module with and without xdist.
- The measures are only as true as the machine is quiet: record the load average, and
  redo a run taken under load.

## Notes

The full run, measured as D10 says: `python SPHarness/scripts/verify.py --harness-tests`,
wall-clock (`/usr/bin/time -p`), one run each, on the same machine (10 xdist workers), no
other `pytest` or `verify.py` running, the one-minute load average below 3 at the start of
each.

| Tree | Load at start | Tests | pytest's time | Wall-clock |
|---|---|---|---|---|
| Before: the base, with the story | 2.86 | 4,051 passed, 19 skipped | 241.6 s | 247.4 s |
| After: this branch, before the review | 2.81 | 3,867 passed, 19 skipped | 202.5 s | 209.4 s |

The full run takes 15 % less time (38 s). The four modules go from 458 cases to 275. The
measured coverage of `SPHarness/scripts` goes from 93.70 % to 93.68 %, above the 90 %
tripwire; the two lines that lost it are D4's, in `change_set.py` (an empty origin URL, an
empty merge-base).

The comments of D11, posted on the user's yes once the review had settled the cuts:

- on #23, the entries of D4 and D5: <https://github.com/SquarePebble/SPHarness/issues/23#issuecomment-7850500236>
- on #14, the tests that this story relies on: <https://github.com/SquarePebble/SPHarness/issues/14#issuecomment-7850500709>

## Notes for the implementer

- Doc drift: no page under `docs/product/` covers these files (`check_doc_drift.py
  --paths` on them prints nothing); `SPHarness/docs/quality-gate.md`, "The sample
  project", already describes a module's own states.
- The merged-the-move state: a test writes its leftovers into the copy's worktree after
  the merge. If the end state differs from a merge made with them (the index, `git
  status`), key the state by its leftovers instead.
- `test_worktree_setup.py`'s module docstring still says the brick is "given as its fourth
  argument"; the script finds it itself.
- `test_project_prefix.py` leaves `setup_task.py` to this module ("checked in-process"):
  the kept cases of ST-11 are that check.
- The per-test timings measured while planning (loaded machine, relative only): the
  costliest cases are those of WS-10 and WS-11, 3 to 6.4 s each.
