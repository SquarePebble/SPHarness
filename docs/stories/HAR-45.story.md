# HAR-45 — Cut the harness's fast tests that prove nothing relied on

Slice 2 of HAR-14.

## Problem

The harness's suite holds 3,672 cases. 1,196 of them are in the 27 fast modules of this
task and 289 in the guards. They cost about 20 seconds together: the trouble is reading and
changing them, not waiting for them. Read one by one while planning, they show the same
causes everywhere:

- **One rule, tested in every place that uses it.** The settings file has one reader
  (`project_settings._read_object`) and one check of where a key may be
  (`_tracked_only`); a file that is no JSON is refused in 5 tests, and a key put in the
  local file in 21 cases.
- **Tables that outlived their rule.** The prefix guard once had exceptions; it is now one
  pattern per line. Its tables still hold 101 cases of them.
- **Lines, not uses.** `test_check_doc_drift.py` says that it aims at 100 % of its script.
  Some of its tests pass without the code that they name.

## Goal

Each of these modules keeps one test for each contract of a script, each rule of the method
and each past failure: about 635 cases in the 27 modules and 241 in the guards. No script
changes. The full run's time is not a goal.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | One PR (planner's call, which the issue gives to the planner). | 417 of the 609 removed cases are rows of a table that stays, read at a glance; the modules lean on each other's proofs (`test_targets.py` on `test_project_settings.py`), so that two PRs would each need the other's list. | Two PRs: the four large modules, then the others. |
| D2 | What several callers share is tested once, where it lives, and its callers keep one case each (the rule of "Tests"). A table keeps one row for each check of the code, and the rows that a wrong but plausible version of the code would let through. | It is the rule; the second half keeps the traps found in the past (`\udc80`, a name that ends with a line break, `@{-1}`). | One row per table, which would lose the traps; removing exact repeats only. The user confirmed the depth at the alignment check. |
| D3 | A path that no real use reaches loses its test and goes to #23 (the issue, scope). `git` missing from the machine is one of them, as in HAR-14, D9: the setup cannot have run without it. | The rule of "Tests"; the list is in `Added to #23`. | Keeping these tests until #23 is done (the user, alignment check). |
| D4 | The default mode of `check_doc_drift.py`, which reads the staged files when `--paths` is not given, keeps one test, `test_staged_diff_default_path_invokes_git`; the tests of its failures go, and the mode is added to #23 (planner's call). | The gate and the planners, its only callers, always pass `--paths`, but the mode is documented: no contract loses its last test before #23 decides. | Removing all its tests; keeping them all. |
| D5 | Of the tests of the tests' own sample project, those stay that keep a test from reading the developer's machine, or from passing on an invented answer (planner's call). | If the sample is built wrong, hundreds of tests fail; if the isolation is lost, nothing does. | Removing them all; keeping them all. |
| D6 | A test named in the comments of #14, or in "Tests removed" of an earlier story, stays under its name. Where its cases are reduced, the content that the earlier story relied on keeps a case, named in `Earlier proofs`, and an id that a story cites keeps its meaning (the issue, scope). | The earlier stories stay true. | Moving the proofs. |
| D7 | In the guards (`test_project_check_guard.py`, `test_base_branch_guard.py`, `test_project_traces.py`, `test_no_past_task.py`, `docs/test_doc_links_resolve.py`), every test stays; only repeated examples of their tables go (the issue, scope). A row goes only when no small change of the pattern is caught by it alone: the same for the prefix guard of `test_task_names.py` and for the patterns of the names, the paths and the terms (the user, alignment check). | The issue keeps the guards, "their cases reduced at most". A pattern is one line, which neither coverage nor the first trial reads; breaking the patterns on purpose put 14 rows back (`Notes for the implementer`). | Leaving the guards whole; trusting the reading of the rows. |

## Contracts

None. No script, page nor agent changes.

## Design

### Classification

Protects: **C** a contract of a script, **R** a rule of the method, **F** a past failure,
**W** a message's wording that is no contract, **L** a line kept for coverage. The counts
are the cases, before → after.

| Module | Cases | Groups, and what each protects |
|---|---|---|
| `test_project_settings.py` | 255 → 118 | forms and files of `worktrees_dir` (C, F); a directory that cannot hold the worktrees (C, F); the prefix, the terms, the base, the paths, the API key command (C, F); the reader and the place of a key repeated for each (L); constants, re-exports, class relations (L) |
| `test_task_names.py` | 224 → 84 | names built and read back (C); the project of a process (C, F); the stops (C); the prefix guard and the guard of `require_names` (R), their tables (L) |
| `test_targets.py` | 155 → 71 | the classes of paths, what ships (C, R); the declaration of a lane and its remedy (C, R); the same on every list and form (L) |
| `test_task_base.py` | 62 → 37 | a task's base, its label, the branches on origin (C, F); `git` or `gh` that vanish (L) |
| `test_check_doc_drift.py` | 77 → 46 | drift, `Doc-OK`, the story, the settings (C, R); a page written wrong by hand (C); the staged mode, the normalizer's odd forms, the entry point (L) |
| `test_lane_check.py` | 24 → 19 | the check and its verdict (C, R); repeated cases (L) |
| `test_models.py` | 45 → 10 | the policy of models and efforts (C, R); restatements of its tables (L) |
| `test_sync_project.py` | 60 → 51 | what is written in a project, and all that is left alone (C, F) |
| `test_what_next.py` | 31 → 21 | the ranking, the JSON, the table that the user reads (C); escapes and orders proven elsewhere (L) |
| `test_create_issue.py`, `test_fetch_issue.py` | 20 → 13, 13 → 3 | arguments, JSON, exit codes (C); what `issue_links.py` and `utils.read_issue` prove (L) |
| `test_utils.py`, `test_sph_utils.py`, `test_gate_helpers.py` | 20 → 12, 10 → 6, 4 → 2 | the shared helpers (C); their plain cases again (L) |
| `test_session_guard.py`, `test_sweep_sessions.py`, `launchers/test_sessions.py` | 43 → 38, 6 → 5, 48 → 39 | which session is removed, and which never is (C, F); a corrupt record (C) |
| `launchers/test_next_step_unit.py`, `launchers/test_phase_mapping.py` | 10 → 6, 31 → 10 | the hand-off's errors and sweep, the phases and their words (C); attributes that nobody reads (L) |
| `test_sample.py`, `test_working_directory.py`, `test_harness_run.py` | 15 → 6, 4 → 3, 3 → 2 | the isolation of the tests (F, D5); how the sample is built (L) |
| `test_gitignore_claude_local_settings.py` | 12 → 9 | what git must ignore in a project (C) |
| `test_no_real_sessions.py`, `test_verify_lock.py`, `test_github_workflows.py`, `test_issue_templates.py` | 3, 7, 11, 3 | real sessions, the machine's lock, the workflow's rights and the forms given to every project (C, F): every test stays |
| The guards (D7) | 289 → 241 | `test_project_check_guard.py` 51 → 47, `test_base_branch_guard.py` 24 → 20, `test_project_traces.py` 54 → 41, `test_no_past_task.py` 130 → 105, `docs/test_doc_links_resolve.py` 29 → 27 (R). `docs/test_agent_dir_links.py` and the `*_project.py` modules are not touched |

### Tests removed

The implementer checks each row against the code, corrects one that the code proves wrong,
and adds a row for any other removal. A bare test name is in the same module; "keeps" lists
the cases that stay, by their value, and every other case of that test goes.

#### `test_project_settings.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_bad_settings_name_the_file`, keeps 11: for the tracked file bytes that are no UTF-8, `not json`, `[]`, `worktrees_dir` as `null`, `""`, `3`, with a NUL, with `\udc80`, and the nesting that exhausts the parser; for the local file `not json` and the `null` | each bad content, in each of the two files | one function reads both files; `"x"` is `[]`'s check, `["/a"]` is `3`'s, `\ud800` is `\udc80`'s |
| `test_an_unusable_tracked_file_names_it`, keeps `not json`; `test_an_unusable_tracked_file_stops_the_base`; `test_a_tracked_path_that_cannot_be_read_names_it` | the same contents, for the prefix and the base | `test_bad_settings_name_the_file`, `test_a_settings_path_that_cannot_be_read_names_the_file`: one reader, `_read_object` |
| `test_the_prefix_reads_a_byte_order_mark`, `test_read_object_reads_a_json_object` | a byte order mark; a missing file holds nothing | `test_a_byte_order_mark_is_read`; `test_no_settings_file_gives_the_default` |
| `test_the_key_in_the_local_file_names_it`, keeps `ZZ` alone, and `null` beside a tracked prefix; `test_the_base_in_the_local_file_names_it`, keeps `main` beside a tracked base; `test_the_terms_in_the_local_file_name_it`, keeps `["acme"]`; `test_the_paths_in_the_local_file_name_it`, keeps the one beside tracked paths | a key refused in the local file, whatever its value | one check, `_tracked_only`: one case per key, and the `null` that shows the value is not read |
| `test_an_unusable_local_file_does_not_stop_the_prefix`, keeps `not json` and a `null` `worktrees_dir`; `test_a_local_path_that_cannot_be_read_does_not_stop_the_prefix`; `test_an_unusable_local_file_does_not_stop_the_base` | a bad local file does not stop what only the tracked one gives | the two kept cases: the one `except` of `_tracked_only`, and the key that is not looked at |
| `test_a_bad_tracked_base_is_named_before_the_local_file` | the tracked file is named first | `test_the_tracked_file_is_named_first` (the same function) |
| `test_a_missing_prefix_is_an_error` (2) | the prefix is required | `test_task_names.py::test_no_file_or_no_key_stops`, the same two contents and the whole message |
| `test_a_good_prefix_is_returned_as_it_is`, keeps `A`, 16 characters, `x1Y2`; `test_a_bad_prefix_names_the_tracked_file`, keeps `null`, `3`, `""`, `7x`, `a_b`, `SMP\n`, 17 characters, `é`, `Qé` | the shape of a prefix | a row per check of the pattern; the lists `GOOD_PREFIXES` and `BAD_PREFIXES` shrink, which `test_task_names.py` reads |
| `test_a_bad_term_list_names_the_tracked_file`, keeps `null`, `"acme"`, `[3]`, `["acme", "ACME"]`, `["Widget", "widget"]` | no list, a list of something else, a term twice; bad terms | the bad terms: `test_a_refused_term_is_named` |
| `test_a_refused_term_is_named`, loses `newline`, `digits`, `leading-punctuation`, `leading-space` | the shape of a term | `tab`, `leading-digits`, `non-ascii`, `empty`: the same parts of one pattern |
| `test_a_term_the_caller_calls_the_prefix_is_refused`; `test_a_term_holding_the_explicit_prefix_is_refused`, keeps `ZZ_SESSIONS_DIR` | a term that holds the prefix | the kept case; the forms: `test_task_names.py::test_prefix_in_finds_the_standalone_prefix_in_any_case` |
| `test_a_good_base_is_returned_as_it_is`, keeps `release_2`, `feature/x`, 45 characters; `test_a_bad_base_names_the_tracked_file`, loses `["main"]`, `@{-1}`, `a b`, `x.lock`, `a~1`, `\ud800`; `test_names_git_reads_as_special_refs_are_refused`, keeps `head` and `fetch_head`; `test_names_that_only_hold_head_stay_valid`, keeps `ahead` and `my_head_branch` | the shape of a base | a row per check; `a b`, `x.lock` and `a~1` are git's own rules, which `a..b` shows we ask; `@{-1}`: `test_the_problem_refuses_what_git_rewrites` |
| `test_what_git_cannot_take_is_refused_without_git` (3), `test_the_problem_runs_git_only_on_a_plausible_string` | no traceback on a NUL; no git for nothing | `test_a_bad_base_names_the_tracked_file` (the NUL and `\udc80` reach git as an exception if unchecked); the second saves a process |
| `test_a_task_shaped_setting_is_left_to_task_base`, `test_an_extra_check_names_the_tracked_file`, `test_the_extra_check_is_not_run_on_the_default` | the caller's own check | `test_task_base.py::test_a_task_shaped_setting_names_the_tracked_file`, `::test_the_setting` |
| `test_the_problem_when_git_cannot_run`, `test_a_name_limit_the_filesystem_does_not_give`; the last part of `test_a_check_git_cannot_answer_says_it_failed`, where `git` is missing | — | D3, #23 |
| `test_bad_paths_name_the_tracked_file_and_the_entry`, loses `string`, `list-is-null`, and the entries `/`, `.`, `src/./x`, `a b`, `a\b` | the shape of `paths` | `null`, `list`, `list-is-string`; `""`, `./src`, `src/..`, `src//x`, `src/*` |
| `test_every_list_may_be_missing`, `test_a_shippable_place_is_listed_under_shipped_only` (2) | a missing list is empty; the harness under `shipped` only | `test_the_paths_are_returned_as_written` (two lists missing); `test_targets.py::test_the_harness_is_listed_under_shipped_only`, `::test_a_setting_that_lists_a_harness_place_is_refused` |
| `test_a_refused_key_command_names_the_file`, keeps `tracked`, `blank`, `null`, `stray-comma` | a refused key command | `""` is `blank`'s check, a list is `null`'s; no object: `test_bad_settings_name_the_file` |
| `test_worktrees_dir_forms`, loses `../{project}-worktrees`, `/any/where`, `~` | the documented forms | `test_no_settings_file_gives_the_default`; `/any/{project}/x/../y`; `~/wt/{project}` |
| `test_a_local_file_alone_is_read`, `test_a_local_file_without_the_key_keeps_the_tracked_value`, `test_the_local_file_still_replaces_worktrees_dir`, `test_load_neither_checks_nor_refuses_the_prefix`, `test_a_file_that_still_holds_a_replaced_key_is_accepted` | the two files are merged, an unknown key ignored | `test_local_file_overrides_the_tracked_one` (a key of each, one of both, two unknown ones) |
| `test_the_default_reads_no_file` | the default directory survives bad settings | `launchers/test_sweep.py::test_unreadable_settings_keep_the_default_dir` |
| `test_a_relative_main_gives_the_prefix` | a relative checkout | `test_a_relative_main_is_made_absolute` |
| `test_the_global_excludes_count` | git's own list of ignore files | `test_directory_inside_the_repository` shows that git is asked |
| `test_the_prefix_runs_no_git_command` | no git command | `test_task_names.py::test_main_runs_no_git_command` |
| `test_utils_reexports_the_lookup`, `test_main_checkout_of_a_repository`, `test_directory_not_found_is_a_settings_error`, `test_the_base_constants` | where a function lives, a class relation, two constants | what they serve: `test_task_names.py` (`test_a_worktree_reads_its_main_checkout`, `test_a_directory_in_no_repository_stops`, `test_require_names_stops_on_a_missing_directory`), `test_no_file_or_no_key_gives_main_with_no_git`, `test_task_base.py::test_protected` |

#### `test_task_names.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_the_script_guard_sees_what_it_must`, keeps 7: a string, a docstring, a comment, `SMPDataHandler`, a read of `names.prefix`, of `sys.prefix`, and `review_SMP-17` | the guard of the scripts | 29 rows test exceptions that the guard no longer has: it is one pattern per line |
| `test_the_template_guard_sees_what_it_must`, keeps plain text, a Jinja comment on several lines, `SMPDataHandler`, `[[ project_prefix ]]`; `test_the_shell_guard_sees_what_it_must`, keeps a comment and `branch="SMP_$1"` | the same on templates and on the shell script | the same function, `_offending_lines` |
| `test_the_script_guard_exempts_the_session_variable`, loses the comment; `test_the_template_guard_exempts_the_session_variable`, `test_the_shell_guard_exempts_the_session_variable` | the one exemption, whole identifier | the four kept cases, the same function; `test_the_session_variable_is_exempt_by_its_name` |
| `test_the_guard_sees_another_prefix` (10), `test_the_guard_refuses_settings_that_cannot_give_the_prefix` (2) | the guard follows the project's prefix | `test_the_guard_flags_the_prefix_of_its_project`, `test_the_guard_checks_take_the_names`; the settings: `test_project_settings.py` |
| `test_standalone_prefix_is_this_prefix_only`, keeps `ZZ_17 and ZZ-17.story.md` and `ZZTop zz aZZ ZZ9`; `test_prefix_in_finds_the_standalone_prefix_in_any_case`, keeps `zZ`, `ZZ_SESSIONS_DIR`, `a.ZZ/b`, `ZZTop`, `aZZ` | where a prefix stands alone | a row per side of the pattern |
| `test_the_prefix_is_escaped_in_the_patterns`, `test_the_prefix_is_escaped_in_its_pattern`, `test_task_names_is_immutable` | — | D3, #23: a prefix holds letters and digits only |
| `test_the_main_guard_sees_what_it_must`, keeps `main`, a helper, the module, a nested function, `names()` in a helper, and a helper's `require_setting` and `require_classes` | the guard of the three stoppers | the same test on the name of the function |
| `test_a_branch_gives_its_issue`, loses `SMP_0`; `test_a_name_that_is_not_a_task_gives_none`, loses `SMP_²`, `""`, ` SMP_7`, `SMP_+7`; `test_a_session_name_gives_its_issue_and_phase_word`, keeps the name with and without a short name; `test_a_session_name_that_is_not_a_tasks_gives_none`, keeps `SMP_466`, `SMP_466x sph-plan`, `my SMP_466 sph-plan`; `test_a_session_name_with_too_many_digits_gives_none` | names read back | `SMP_٣`, `trunk`, `SMP_7 `, `smp_7`; the digits: `test_a_name_that_is_not_a_task_gives_none`, which reads a session name too |
| `test_every_valid_prefix_is_a_task_dir_shape`, `test_every_rejected_prefix_is_no_task_dir_shape` | the two shapes stay in step | they read the two shorter lists of `test_project_settings.py` |
| `test_other_names_are_no_task_dir_shape`, loses `trunk` and `SMP_7 ` | a name of another shape | `sample-project`, and the four others |
| `test_no_file_or_no_key_stops`, keeps `main` | the prefix is required | `test_require_names_stops_on_a_missing_directory` gives a directory to look from |
| `test_the_current_directory_in_no_repository_is_named`, `test_a_directory_that_does_not_exist_is_refused` (2), `test_an_existing_file_is_not_a_directory_not_found` | the stops, again | `test_sweep_sessions.py::test_outside_a_repository_is_exit_two`; `test_require_names_stops_on_a_missing_directory`; a file given as a directory stops all the same |
| `test_git_that_cannot_run_stops` | — | D3, #23 |
| `test_the_first_call_sets_the_processs_project`, `test_a_first_call_without_argument_reads_the_current_directory`, `test_a_call_that_raised_sets_nothing` | the process keeps its first project | `test_the_processs_project_survives_a_gone_directory`, `test_the_processs_project_stays_the_first_one`, `test_an_empty_path_is_the_current_directory` |
| `test_stop_fields_label_the_two_errors`, `test_stop_prints_the_stop_and_exits`, `test_stop_with_prints_any_stop` | the shape of a stop | `test_require_names_stops_on_bad_settings`, `test_require_names_stops_on_a_missing_directory`; a script's own error: `test_project_traces.py` (`_assert_stop`) |
| `test_a_placeholder_is_an_issue_too`, `test_require_names_answers_the_names`, `test_the_fixture_answers_the_sample_without_reads`, `test_the_guard_module_collects_on_its_own` | a text in place of a number; the return value; the fixture; the module alone | `test_every_name_is_built_from_the_prefix`; `test_main_runs_no_git_command`; `test_sample.py::test_the_conftest_reads_nothing`; a run of the module alone shows it by itself |

#### `test_targets.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_classify_the_samples_paths`, loses the 17 rows of the harness's places and of the unknown paths, `src/other/…`, `build.cfg`, `sub/build.cfg` | the same classes with a setting beside them | `test_the_harness_places_need_no_setting`; `src/sample2/…`, `scripts/build.sh`, `sub/README.md` |
| `test_the_harness_places_need_no_setting`, loses two files below `SPHarness/`, `docs/a-page.md`, `README.md` | the same entry | `SPHarness/scripts/verify.py`, `some/random/path.txt` |
| `test_a_setting_that_lists_a_harness_place_is_refused`, keeps `shipped` for each of the 8 places | each place, in each list | the list's name is not read for these; the other lists: `test_the_harness_is_listed_under_shipped_only` |
| `test_the_harness_is_listed_under_shipped_only`, keeps `SPHarness/` in the 3 lists; `test_a_setting_that_ships_the_harness_makes_it_product`, keeps, for the entry `SPHarness/`, the paths `SPHarness`, `SPHarness/scripts/verify.py`, `.sph/settings.json`, `docs/product/principles.md`, the story, `SPHarness-notes.md`, `SPHarness/tests/test_targets.py` and `SPHarness/install/x.yml`, and for the entry `SPHarness`, `SPHarness/scripts/verify.py` | both forms of the place, on every path | a trailing `/` is dropped in one place, which the kept case of the second form reaches; the places that keep their class share one table |
| `test_the_query_stops_on_a_setting_it_cannot_use`, keeps the unknown key `lists` | exit 2 | one stop; the missing key: `test_project_settings.py::test_missing_paths_are_an_error` |
| `test_each_tree_is_classified_with_its_own_setting`, `test_the_setting_is_read_once_for_a_list` | each tree's own setting; a read saved | `test_lane_check.py::test_the_check_reads_the_paths_of_the_checked_tree`, `test_check_doc_drift.py::test_the_paths_of_the_checked_tree_say_what_is_tracked` |
| `test_parse_axes_ignores_scale_labels` (4); `test_validate_declaration_two_axes`, keeps the bare lane, and `kind:bug, target:product, scale:epic, area:engine` | other labels are not read | `test_parse_axes_unlabelled_is_empty` |
| `test_validate_declaration_two_axes_refusals`, loses two `kind:` and no axis; `test_validate_declaration_two_targets_is_invalid`; `test_validate_declaration_non_canonical_value_remediation_converges`, keeps `kind:chore` | each refusal and its remedy | `test_validate_declaration_two_kinds_is_invalid`, `test_validate_declaration_empty_labels`; one function checks both axes |

#### `test_task_base.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_a_good_base_has_no_problem`, keeps `release_2`; `test_a_bad_base_has_a_problem`, keeps `SMP_12`, `SMP_0`, `a..b`; `test_an_invalid_base_label_is_refused`, loses `base:HEAD` | the shape of a base, again | `test_project_settings.py::test_a_good_base_is_returned_as_it_is`, `::test_a_bad_base_names_the_tracked_file`, `::test_the_problem_refuses_what_git_rewrites`: the rule is theirs, and the kept rows show that it is asked |
| `test_a_task_branch_of_issue_0_is_no_setting`; `test_require_setting_stops_on_a_bad_setting`, loses `null`; `test_require_setting_answers_the_setting` | the setting | `test_a_bad_base_has_a_problem` and `test_a_task_shaped_setting_names_the_tracked_file` (one function); `test_the_setting` |
| `test_the_label`, `test_set_label_adds_when_there_is_none`; `test_a_base_label_of_another_case_is_refused`, keeps `Base:integration` | the label | `test_set_label_adds_and_removes`, `test_ensure_label_creates_a_missing_label` |
| `test_ensure_label_reports_a_failure`, loses `[{}]` and `gone`; `test_set_label_reports_a_failure`, keeps the failed edit; `test_git_that_cannot_run` | `gh` or `git` that vanish between two calls | the answer that cannot be read keeps `not json`; D3, #23 |
| `test_the_fixture_answers_main_without_reads` | the fixture | `test_sample.py::test_the_conftest_reads_nothing` |

#### `test_check_doc_drift.py`

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_staged_diff_git_failure_handled`, `test_git_not_on_path_returns_empty`, `test_git_timeout_handled`, `test_git_invocation_passes_timeout_and_check_false`, `test_git_invocation_disables_quotepath`; `test_paths_flag_overrides_staged` | the failures of the staged mode, and that `--paths` does not use it | D4, #23; the form of the git command: `test_staged_diff_default_path_invokes_git` |
| `test_drift_when_source_modified_alone`, `test_handles_added_source`, `test_silent_when_doc_co_modified` | drift, and a doc changed with its source | `test_text_output_for_stale`, `test_without_a_story_only_a_modified_doc_satisfies` |
| `test_handles_renamed_source_exits_2`, `test_handles_deleted_source_exits_2`, `test_missing_covers_path_exits_2` | a covered path that is gone | `test_text_output_for_missing_covers`: the same input in the four |
| `test_malformed_frontmatter_exits_2`, keeps `trailing-space`; `test_a_page_with_no_header_is_left_alone`, keeps `prose`, `empty`, `prose-dashes` | a header never closed; a page with none | `test_text_output_for_malformed`; one test on the first line |
| `test_paths_flag_accepts_backslashes`, `test_paths_flag_strips_trailing_slash`, `test_frontmatter_with_bare_cr_lineendings_is_normalized` | — | D3, #23. An absolute path and a `./` keep their tests |
| `test_rglob_skips_symlinks` | nothing: it passes without the code it names | D3, #23 |
| `test_duplicate_covers_entries_dedup_in_json_output`, `test_the_code_docs_root_is_read_from_targets`, `test_works_in_arbitrary_cwd`, `test_script_main_entry_invokes_sys_exit` | a source named once; where a constant is read; the current directory; the last line | a repeated name changes no verdict; every test runs in another directory; `test_verify.py::test_doc_drift_checks_the_tracked_change_set_with_the_branch` runs the script |
| `test_doc_ok_line_tolerates_markdown_dressing`, loses `./`; `test_a_line_that_declares_nothing_leaves_the_doc_stale`, keeps no reason and another doc | the `Doc-OK` line | `test_paths_flag_accepts_dot_prefix` (the same normalizer); one pattern |
| `test_a_zero_padded_branch_is_read_as_its_number`, `test_bad_settings_stop_the_story_lookup`; `test_paths_that_cannot_be_used_stop_the_check`, keeps `paths` as a list | the names and the settings | `test_task_names.py::test_a_branch_gives_its_issue[SMP_007]`; `test_project_prefix.py::test_every_script_stops_before_its_first_side_effect[check_doc_drift.py]`; one stop |

#### The other scripts

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_lane_check.py`: `test_two_labels_are_a_complete_declaration`, `test_null_labels_fail_the_declaration_rather_than_the_read`, `test_run_fails_closed_on_a_git_failure_in_ci`; `test_paths_that_cannot_be_used_fail_the_check`, keeps the path listed twice | the check, again | `test_a_cross_target_diff_warns_and_lists_every_crossing_file`; `test_change_set.py::test_what_gh_answers` with `test_a_missing_declaration_fails_with_the_backfill`; `test_an_unreadable_input_skips_locally_and_fails_in_ci` with `test_a_missing_declaration_is_a_failure` |
| `test_lane_check.py::test_a_step_summary_that_cannot_be_written_is_no_failure` | — | D3, #23 |
| `test_models.py`: `test_flat_table_literal` (19) and `test_flat_table_covers_every_non_planning_stem` become one test that compares the whole table, with a lane and without; `test_every_stem_resolves_to_a_class` (8), `test_classes_exact`, `test_every_class_has_a_model`, `test_model_for_rejects_an_unknown_class`, `test_class_effort_complete_and_valid`, `test_planning_classes_share_effort`, `test_frontier_names_a_model`, `test_lanes_derivation_and_lane_files`, `test_class_of` | the table; its restatements | that test, `test_planning_kind_gate`, `test_class_effort_literals`; a class with no model stops every render (`test_render_agents.py`); the version floor: `launchers/test_claude_launcher.py::test_check_cli_floor_tolerates_prefixed_and_banner_output`; a model that is no class: `test_render_agents.py::test_render_custom_delimiters_and_macro` |
| `test_sync_project.py`: `test_a_number_of_the_harness_s_env_is_a_floor`, keeps `"7200000"`, `7200000`, `"60000"`, `"soon"`; `test_settings_of_another_shape_stop_before_anything`, loses the deep nesting; `test_the_block_is_added_at_the_end`, keeps `""`, `a/`, `a/\n\n` | each value, each shape | the same checks: `_at_least`, `{` for a text that is no JSON, the last line of the file |
| `test_sync_project.py`: `test_a_command_with_no_frontmatter_bears_its_mark_first`, `test_a_project_gets_the_command_that_moves_its_harness_and_its_rights` | a command without a header; one command among all | every command has one (`agents/test_slash_commands.py::test_command_shape`); `test_an_empty_project_gets_every_original` |
| `test_what_next.py`: `test_pick_null_when_branches_unread`, `test_table_leaves_out_an_empty_section`, `test_table_why_cell_is_escaped`, `test_table_cell_escapes_a_backslash_before_a_pipe`, `test_why_parts_order_with_every_marker`; `test_read_failures`, loses `explode`; `test_bad_arguments`, loses `zero` | the pick, the table, the failures | `test_branch_read_failure_only_warns`; `test_text_flag` (the roots alone, the whole text); a "why" is built of numbers, dates and a branch, with no pipe, and every cell goes through the same function; `test_utils.py::test_table_cell_escapes_the_backslash_before_the_pipe`; the order of the marks is wording; one tuple of errors; `test_create_issue.py::test_bad_link_flag_is_refused_before_creation` (the shared `positive`) |
| `test_what_next.py`: `test_in_progress_branches_skips_malformed_lines`, `test_a_blocker_without_a_close_time`; `test_branch_read_failure_only_warns`, keeps `refuse` | — | D3, #23 |
| `test_create_issue.py`: `test_no_labels_means_no_label_flag`, `test_blocked_by_alone_is_linked`, `test_create_linked_creates_labels_and_links`, `test_create_linked_without_labels_emits_no_label_flag`, `test_create_linked_returns_the_error_of_a_refused_create`; `test_linking_that_cannot_run_exits_3`, keeps `link-error`; `test_bad_link_flag_is_refused_before_creation`, loses `blocker-text` | labels, links, errors | `main` calls `create_linked`: `test_labels_passthrough_reaches_gh`, `test_parent_and_blocked_by_are_linked`, `test_repeated_blocked_by_flags_accumulate`, `test_output_without_link_flags_is_byte_identical`, `test_main_error_output_and_exit_code_are_unchanged` |
| `test_fetch_issue.py`: `test_labelled_issue_reports_axes`, `test_null_body_and_labels_degrade_instead_of_crashing`, `test_malformed_label_entries_degrade_to_structured_error` (3), `test_incomplete_or_non_dict_json_degrades_to_structured_error` (5) | the fields; an answer that cannot be used | `test_output_keys`, which gains `kind`, `target` and `branch`; `test_utils.py` (`test_read_issue_…`), with `test_gh_failure_exits_nonzero` (the one `except`) |
| `test_utils.py`: `test_get_issue_from_branch_accepts_only_pure_digits`, keeps `SMP_369` and `trunk`; `test_run_without_env_passes_none`, `test_git_common_dir_of_a_repository` | the branch's number; a default; the git directory | `test_task_names.py::test_a_name_that_is_not_a_task_gives_none`; every other call of `run`; `launchers/test_sessions.py::test_record_path_is_under_the_git_common_dir` |
| `test_utils.py::test_git_common_dir_is_none_when_git_cannot_run` | — | D3, #23 |
| `test_sph_utils.py`: `test_find_pr_for_branch_not_found`, `test_get_changed_files_success`, `test_get_changed_files_empty`, `test_atomic_write_raises_on_a_lone_surrogate` | the plain cases | `test_context.py` and `test_create_pr.py` (a task with no PR); `test_get_changed_files_diffs_against_the_base_on_origin`; `test_render_agents.py::test_atomic_write_surrogate_wrapped` |
| `test_gate_helpers.py`: `test_module_files` | the files of a module | `test_harness_select.py` and `test_project_check_guard.py`, which resolve packages and modules with it |
| `test_gate_helpers.py::test_import_base_of_a_relative_import_without_a_module_outside_a_package` | — | D3, #23: no Python source gives that import |
| `test_session_guard.py`: `test_a_connected_session_is_marked`, keeps `PreToolUse`; `test_a_hook_input_that_is_not_an_object_is_ignored`, keeps `[]`; `test_a_resumed_session_is_not_taken_for_archived` and `test_a_session_start_never_loses_the_process`, lose `resume`; `test_a_session_start_keeps_the_cleared_id`, keeps `resume` | the same on another event | the state does not depend on the event; `startup` and `resume` take one path |
| `test_sweep_sessions.py::test_an_argument_is_refused` | argparse | argparse itself |
| `launchers/test_sessions.py`: `test_record_path_is_none_outside_a_repository`, `test_forget_guard_state_keeps_the_cleared_id_on_request`, `test_a_move_that_cannot_be_recorded_is_still_made`, `test_a_notice_that_cannot_be_written`, `test_a_notice_file_that_cannot_be_taken`; `test_locked_runs_unlocked_when_flock_fails`, keeps `ENOLCK`; `test_the_sessions_directory_is_under_the_git_common_dir`, keeps the empty variable | the record, the notices, the lock | `test_the_sessions_directory_can_be_set`; `test_the_session_process_round_trips`; `test_session_guard.py::test_the_removal_needs_neither_the_state_nor_the_notice`; one `except OSError`; `test_record_path_is_under_the_git_common_dir` |
| `launchers/test_sessions.py::test_short_name_of_an_empty_title` | — | D3, #23: GitHub refuses an empty title |
| `launchers/test_next_step_unit.py`: `test_next_step_exits_zero_on_happy_path`, `test_no_sweep_line_leaves_the_message_as_it_is`, `test_next_step_propagates_non_phase_value_error`; `test_the_sweep_lines_follow_the_launch_text`, keeps the run without `--launch` | the hand-off | `launchers/test_next_step_cli.py::test_valid_phase_emits_payload_and_exits_zero`; `test_a_sweep_that_cannot_list_does_not_fail_the_hand_off` (the message unchanged); an error that nothing catches; the sweep does not read the flag |
| `launchers/test_phase_mapping.py`: `test_resolve_bare_phase_name` (8) and `test_resolve_slash_phase_name` (8) each become one test over the eight phases; `test_resolve_unknown_phase_raises`, loses the blank and `create plan`; `test_phase_to_agent_covers_every_known_phase`, `test_unknown_phase_error_is_a_value_error`, `test_unknown_phase_error_carries_value_and_known_attrs`, `test_unknown_phase_error_accepts_tuple_for_known` | the phases; the parts of an exception | `launchers/test_next_step_cli.py::test_empty_or_whitespace_next_cmd_rejected`; `test_every_phase_has_a_word`; `test_resolve_raises_unknown_phase_error_specifically` |
| `launchers/test_phase_mapping.py::test_unknown_phase_error_phase_strips_leading_slash` | — | D3, #23: no script reads `.phase`. `test_phase_word_refuses_an_unknown_phase`, which stays, checks `.value` instead |

#### The tests of the tests, and what git ignores

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_sample.py`: `test_the_constants_are_the_samples`, `test_the_origin_is_bare_on_the_base`, `test_the_main_checkout_tracks_the_base_and_is_clean`, `test_project_settings_reads_the_sample`, `test_project_settings_reads_the_samples_paths`, `test_the_sample_gives_its_names`, `test_files_and_settings_are_merged`, `test_a_commit_after_the_build_succeeds_both_ways`, `test_the_conftest_answers_the_sample` | how the sample is built | D5: every test that uses it; `test_the_conftest_reads_nothing`, `test_real_task_names_reads_the_tracked_prefix`, `test_real_task_base_reads_the_tracked_base` |
| `test_harness_run.py::test_the_harness_run_collects_its_tests_from_the_root` | the run's node ids | `test_the_harness_run_reads_no_option_of_the_projects`, the same run on a harder tree |
| `test_working_directory.py::test_a_repository_relative_path_does_not_reach_the_harness` | a relative path finds no checkout | `test_each_test_gets_a_fresh_empty_directory` |
| `test_gitignore_claude_local_settings.py`: `test_gitignore_ignores_claude_local_settings`, `test_gitignore_ignores_explain_pages`; `test_gitignore_pattern_covers_the_writer_siblings`, loses `.bak` | the patterns | the kept siblings, the file itself and the `.tmp`, which show the same final `*`; `test_what_the_harness_writes_is_ignored` |

#### The guards (D7)

| Test | Proved | Still proven by / why no longer |
|---|---|---|
| `test_project_check_guard.py::test_the_guard_sees_what_it_must`, loses the mark on a class and `parent`; `::test_the_guard_lets_through_what_it_must`, loses the attribute and the string `__file__` | the mark, whatever it is put on; a name and its plural | `the mark as a decorator`; `parents`, `Path(...).parent` |
| `test_base_branch_guard.py::test_the_guard_flags_a_literal`, loses `"origin/main"`; `::test_the_guard_lets_through_what_is_no_base`, loses `main_dir = …`, `def main()`, `a remain..der` | each form | one row per form stays, with both branch names |
| `test_project_traces.py::test_what_counts`, loses `x.acme`, `ZZ-17.story.md`, `ZZ_7 and ZZ-17`; `::test_a_term_holding_the_prefix_stops`, keeps `ZZ_SESSIONS_DIR`; `::test_a_term_outside_the_rule_stops`, keeps `tab`; `::test_terms_in_the_local_file_stop` and `::test_an_unreadable_file_stops`, keep the run as text | what a trace is; the stops | `acme/x`, `_acme`, `acmes`, `acme9`, `bigacme`, `see ZZ-17`; the terms: `test_project_settings.py::test_a_refused_term_is_named`; the stop is printed before the output's form is chosen |
| `test_no_past_task.py::test_a_line_break_does_not_hide_a_number`, keeps `PR 456` in the 7 kinds of text, and the three other words in a page; `::test_an_escape_before_an_id_does_not_hide_it`, keeps `\n` in the 6 kinds of file and `\t` in Python; `::test_what_is_no_citation_passes`, loses `a-5` and `CamelCase7` | every word in every kind of text | the words and the kinds are read by different parts of the check |
| `docs/test_doc_links_resolve.py::test_the_target_is_stripped_to_its_file`, loses `mailto:` and `d.md` | a scheme; a plain name | `https:`; `../c.md#x` |

### Earlier proofs

The tests that the comments of #14 and "Tests removed" of HAR-14 ask to keep, when this task
reduces their cases. The others on those lists are not touched. HAR-34 cites five cases by their id:
each gets that id by hand (`id=`), so that it still names the same case.

| Test | What an earlier story relies on | Kept as |
|---|---|---|
| `test_project_settings.py::test_bad_settings_name_the_file` | a `null` directory in the local file (HAR-34); a lone surrogate (HAR-35); no JSON (HAR-14) | the three are kept; the first is `[content4-worktrees_dir-settings.local.json]` |
| `::test_an_unusable_tracked_file_names_it` | the bad contents of the tracked file (HAR-36) | `not json`; the other contents, read by the same function, in `test_bad_settings_name_the_file` |
| `::test_a_bad_prefix_names_the_tracked_file`, `::test_a_bad_base_names_the_tracked_file`, `::test_bad_paths_name_the_tracked_file_and_the_entry` | `7x`; `HEAD`; `/src` (HAR-13, HAR-34, HAR-36) | the three are kept; `/src` is `[form-7]` |
| `::test_the_key_in_the_local_file_names_it`, `::test_the_base_in_the_local_file_names_it` | a key refused in the local file (HAR-34) | one case or two each; `ZZ` alone is `[None-ZZ]` |
| `test_targets.py::test_the_harness_is_listed_under_shipped_only`, `::test_a_setting_that_ships_the_harness_makes_it_product` | a harness's place under `factory`; both forms of the place; an unshipped harness (HAR-13, HAR-14, HAR-36) | `factory`; a case of each form; the other files: `::test_a_setting_that_does_not_ship_the_harness` |
| `::test_validate_declaration_two_axes`, `::test_validate_declaration_two_axes_refusals` | labels of a lane among others (HAR-12); two `target:` labels (HAR-34) | both are kept; the second is `[labels3-expected_missing3]` |
| `test_task_base.py::test_a_bad_base_has_a_problem` | `SMP_12` (HAR-14); `HEAD`, `-x`, `@{-1}`, `a,b`, 46 characters (HAR-34) | `SMP_12`, and `a..b`, which shows that the shared check is called; the five others by `test_project_settings.py` (`test_a_bad_base_names_the_tracked_file`, `test_the_problem_refuses_what_git_rewrites`) |
| `::test_an_invalid_base_label_is_refused`, `::test_a_good_base_has_no_problem`, `::test_require_setting_stops_on_a_bad_setting`, `::test_set_label_reports_a_failure` | `base:a..b`; `release_2`; a task's branch as the base; a failed `gh issue edit` | the four are kept; the second is `[release_2]`, which HAR-34 cites too: its table keeps its one row |
| `test_task_names.py::test_no_file_or_no_key_stops`, `::test_other_names_are_no_task_dir_shape`, `::test_a_name_that_is_not_a_task_gives_none` | the two contents; a suffix that is not plain digits (HAR-34) | both contents, the missing key as `[content1-main]`; `SMP_7_1`, `SMP_369_1`, `SMP_٣` |
| `::test_a_session_name_gives_its_issue_and_phase_word`, `::test_a_session_name_that_is_not_a_tasks_gives_none` | with and without a short name; another name (HAR-35) | kept |
| `test_models.py::test_flat_table_literal` | the class of each agent (HAR-35) | one test, the whole table |
| `launchers/test_phase_mapping.py::test_resolve_bare_phase_name`, `::test_resolve_slash_phase_name`, `::test_resolve_unknown_phase_raises` | all eight phases; an unknown one (HAR-35) | the eight, in one test each; `foo`, `/nope`, `/` |
| `launchers/test_sessions.py::test_locked_runs_unlocked_when_flock_fails` | a file system with no lock (HAR-35) | `ENOLCK` |
| `test_sample.py` | the files and the state of the sample (HAR-34) | the files by `test_the_tracked_files_are_there`; the state by D5: every test that uses the sample |
| `test_create_issue.py::test_bad_link_flag_is_refused_before_creation` | a number that is none, zero (HAR-12) | `parent-text`, `parent-zero`, `blocker-negative` |

### Added to #23

One entry per script, in a comment posted by the implementer, with the removed tests:

- `check_doc_drift.py`: the staged mode (`_git_staged_paths`, and `--paths` optional), which
  keeps one test (D4); in `_normalize_path`, backslashes and a trailing `/`; a bare `\r` in
  `_parse_frontmatter`; the links skipped by `_scan_docs`.
- `project_settings.py`: the `except OSError` of `base_problem`, `git_common_dir`,
  `main_checkout_of` and `unignored_problem` (no `git`), and the one of `_name_max`.
- `task_names.py`: `TaskNames.__setattr__`; the prefix escaped in the patterns.
- `task_base.py`: the `except OSError` of `_git`, and of the second call of `gh` in
  `ensure_label` and `set_label`.
- `what_next.py`: a branch read that raises; a line of `ls-remote` with no tab; a closed
  blocker with no date.
- `lane_check.py`: a step summary that cannot be written.
- `gate_helpers.py`: in `import_base`, an absolute import with no module.
- `launchers/sessions.py`: the short name `task`, for an empty title.
- `launchers/phases.py`: `UnknownPhaseError.phase`, its parameter and its part of the message.

## Acceptance criteria

- **AC-1** — The tests and cases of `Tests removed` are gone, and no others; each test that
  the table names as still proving something exists. Verified by: manual check of the diff
  against the tables, and the cases collected per module, set against `Classification`.
- **AC-2** — Each row of `Earlier proofs` holds, and no other test that the comments of #14
  name loses a case. Verified by: manual check.
- **AC-3** — `test_no_real_sessions.py`, `test_verify_lock.py`, `test_github_workflows.py`,
  `test_issue_templates.py`, `docs/test_agent_dir_links.py`, the project checks (the
  `*_project.py` modules but `test_sync_project.py`, which tests a script) and
  `SPHarness/tests/agents/` do not change. Verified by: `git diff --stat
  origin/main...HEAD -- <those paths>` is empty.
- **AC-4** — No script and no page changes. Verified by: `git diff --stat
  origin/main...HEAD -- SPHarness/scripts SPHarness/docs SPHarness/install` is empty.
- **AC-5** — Every line of `SPHarness/scripts/` that loses its last test is in `Added to
  #23`, whose entries are in a comment of that issue. Verified by: manual check, the lines
  covered on the base and on the branch compared (`Notes for the implementer`).
- **AC-6** — The suite is green, and CI's measured run is at or above the 90 % tripwire. Below
  it, when only these cuts are the cause, the maintainer is asked whether to lower it, and no
  test comes back for its lines. Verified by: CI.

## Task breakdown

1. **The settings and the names**: `test_project_settings.py`, `test_task_names.py`,
   `test_targets.py`, `test_task_base.py`, with `test_project_traces.py`, which reads
   `ISSUE_TERMS` (AC-1, AC-2).
2. **The checks**: `test_check_doc_drift.py`, its docstring included (it aims at 100 %),
   `test_lane_check.py`, `test_models.py` (AC-1, AC-2).
3. **The issue scripts and the helpers**: `test_what_next.py`, `test_create_issue.py`,
   `test_fetch_issue.py`, `test_utils.py`, `test_sph_utils.py`, `test_gate_helpers.py`,
   `test_sync_project.py` (AC-1, AC-2).
4. **The sessions and the hand-off**: `test_session_guard.py`, `test_sweep_sessions.py`,
   `launchers/test_sessions.py`, `launchers/test_next_step_unit.py`,
   `launchers/test_phase_mapping.py` (AC-1, AC-2).
5. **The tests of the tests, and the guards**: `test_sample.py`, `test_harness_run.py`,
   `test_working_directory.py`, `test_gitignore_claude_local_settings.py`,
   `test_project_check_guard.py`, `test_base_branch_guard.py`, `test_no_past_task.py`,
   `docs/test_doc_links_resolve.py` (AC-1, AC-3).
6. **#23** (AC-5), and the counts after, in `Classification` when they differ (AC-1).

All of these files are under `SPHarness/tests/`.

## Out of scope

- Changing what the scripts do, and deciding the entries of #23.
- The time of the full run; the modules of the earlier slices; `SPHarness/tests/agents/`.

## Risks

- A removed case may have been the only one that a wrong change would fail. The coverage
  of lines does not show it. `Notes for the implementer` says what was tried against it; the
  trials make small changes only, one at a time.

## Notes for the implementer

- **Tried while planning**, in a throwaway copy of `SPHarness/`, by leaving the removed
  cases out of the run: the suite goes from 3,672 cases to 3,053, the kept tests of these
  modules pass, and the statements that lose their last test are those of `Added to #23`.
  The run held these modules and thirteen neighbours, not the whole suite.
- **The scripts were broken on purpose**, in such copies: 997 small changes, one at a time, to
  the 19 scripts of these modules (a comparison turned round, half of a condition dropped, a
  branch never taken, a number off by one). After the corrections that it led to, what only a
  removed test catches is in the lines of `Added to #23`.
- **So were the patterns**, the user's condition for D7: those of the guards, the names, the
  paths, the terms, the `Doc-OK` line and the sync, and the code and the lists of names of the
  guards. 796 changes: a boundary or an alternative dropped, the case ignored or not, a
  quantifier or a class changed, a name taken out of a list.

  | Caught by | Changes |
  |---|---|
  | a case that stays | 507 |
  | no case, with the full tables either | 273 |
  | a removed row alone | 12 |
  | a removed row, and the scan of the harness's own files | 4 |

  The rows behind the last 16 are back, 14 of them, and the 16 changes are caught by tables
  that stay: five of `test_project_check_guard.py` (`from _paths`, `request.fspath`,
  `invocation_dir`, `rootdir`, `invocation_params`), three of `test_no_past_task.py` (`AB-17`,
  `ZZ-7`, `AC-<n>`), `acme9` of `test_project_traces.py`, three of `test_task_names.py`
  (`test_the_session_variable_is_exempt_by_its_name`, `test_prefix_in_is_ascii_case_only`, and
  `os.environ["SPH_SESSIONS_DIR"]`), the path `src//` and the indentation of four spaces. Two
  patterns of `docs/test_doc_links_resolve.py`, written in several strings, were changed in
  part only; the two rows removed there do not use them.
- **The code review put 10 more cases back**, so that the suite holds 3,063: `hooks` and `env`
  as lists (`test_sync_project.py`), `test_a_skip_is_silent`, and seven cases from six rows of
  patterns:
  `self.acme_widget`, `del`, the path `é`, the prefix `é` (which the two shapes of
  `test_task_names.py` share), `the git main_dir` and `xorigin/main`. The trial of the patterns had
  missed them. It was made again with 543 changes, among them an ASCII class widened to every
  letter and a named boundary dropped: none is caught by a removed row alone any more.
- A removal that is not in the tables has been through neither trial.
- The comparison of AC-5, in such a copy (`gate_helpers.copy_harness`), is raw `pytest` on
  whole modules, an exception to "One test, to debug it" of
  `SPHarness/docs/quality-gate.md`: `--cov=SPHarness/scripts
  --cov-config=SPHarness/scripts/coverage.ini --cov-report=json:<file>`, on the base and on
  the branch, then the two files' `executed_lines`.
- Remove what a cut leaves unused: helpers, fixtures, imports, section titles of a module. So
  for the docstrings and comments that it makes false, among them those of
  `test_gitignore_claude_local_settings.py` (the `.bak`), `launchers/test_next_step_unit.py`
  (the happy path, the `except`) and `launchers/test_phase_mapping.py` (the exception).
- A test whose table shrinks to one row loses its `parametrize`, but for the ids of
  `Earlier proofs`.
