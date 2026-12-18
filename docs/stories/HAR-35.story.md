# HAR-35 — Cut the tests of the launcher and the sessions

Slice 3 of HAR-13 (its story, section `Split`).

## Problem

The tests of the launcher, of the sweep and of the hand-off's command line hold 241
cases in three modules (~3,670 lines): `launchers/test_claude_launcher.py` (135 cases),
`launchers/test_sweep.py` (78), `launchers/test_next_step_cli.py` (28). They hold tests
that another test already proves (four tests of an unparseable settings file beside the
parametrized one), wide parametrizations whose extra cases take the same path, tests of
the order of two guards or of a file's exact bytes, and tests of lines no real use
reaches.

They cost little time: measured while planning on the base, serially, on a quiet machine
(load average 2.3), the three sum 15.5 s — 3.8 s, 5.5 s and 6.3 s, the last one mostly
12 runs of `next_step.py` as a process, 0.25 to 0.8 s each. The full run sums many
hundreds of seconds over 10 workers, so this slice gains about a second of it. What it
gains is tests to read and to keep true: about half of them.

## Goal

The three modules keep one test for each contract of their scripts, each rule of the
method and each past failure, and nothing else. The scripts do not change.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The perimeter is the three modules, plus the docstrings the cuts make false: in `launchers/conftest.py` (the number of launcher tests, the list of the floor's tests) and in `launchers/test_next_step_unit.py` (its sentence on the subprocess tests of `test_next_step_cli.py`), and the docstring of D8 (planner's call). | The issue's scope, and a docstring that points to proofs that are gone misleads. The tests of `test_next_step_unit.py`, `test_sessions.py` and `test_phase_mapping.py`, in the same directory, belong to #14. | Cutting the whole directory; leaving the false docstrings. |
| D2 | No new shared state and no new fixture. The sample is already built once per run and copied (slice 1), about 45 ms a test; the sweep's tests keep the fake `claude` as a process (planner's call). | The three modules sum 15.5 s; the cuts alone remove more than half of it. The sweep's tests prove the real command lines (`agents --json --all`, `rm <id>`) through a real process. | A shared read-only sample for `in_sample`; `claude` answered in-process, as slice 2 did for a module where it proved nothing. |
| D3 | `next_step.py` runs as a process in two tests of its module, one for each kind of start: `release` with the main checkout as its work directory (exit 0, the JSON, no pin there), and `implement-task` in a task's worktree, whose launch fails (exit 0, the fake `claude` on `PATH`). Both start from outside any repository. The refusals of an empty `--next-cmd` and an empty `--work-dir` call `main()` in-process (the user, alignment check). | The two starts differ: the main checkout is on no task branch and is never pinned. `release` rather than `update-harness`, whose session starts in a worktree. `test_chain.py` adds a launch that succeeds; the mapping of the eight phases is held by `test_phase_mapping.py`. | A process for each phase; two runs that both start in a worktree; no process. |
| D4 | A line no real use reaches loses its test and is added to #23, under one entry for `launchers/claude.py`: the `floor` parameter of `check_cli_floor` (no caller passes it) and the bound of nine digits in its patterns; the `ValueError` of `_warn_if_cli_below_floor` (the output is decoded with `errors="replace"`, and nine digits never overflow); in `_late_render`, the second read that gives JSON that is no object (the first read refused such a file an instant before); in `_sweep`, the two `directory is not None` (every caller passes the main checkout of a repository, or `None`, which returns earlier). `next_step.py`: none (planner's call). | The rule of `SPHarness/docs/rules.md` "Tests"; this slice may not change the scripts. | A follow-up of this task's own; counting the `_late_render` case as a guard against a corrupt state. |
| D5 | Kept, though no ordinary use reaches them: the guards against a corrupt, hand-edited or unreadable state — a settings file that cannot be read or parsed, a byte-order mark, the three symlinks the pin refuses, a mode that cannot be set, a listing that is not JSON or not a list, an entry of the listing that is malformed, a notice with a date out of range or a missing key, settings the sweep cannot read, a worktree that cannot be looked at (planner's call). | The issue keeps them; `SPHarness/docs/harness.md`, "Traps" and "The sweep", promises most of them. | — |
| D6 | The tests that earlier stories name as "still proven by" stay: HAR-13's `launchers/test_sweep.py::test_is_current_session`, `::test_only_a_pipeline_session_whose_worktree_is_gone_is_removed` (its cases `own session-False` and `own session after /clear-False`), `::test_a_ghost_without_a_record_is_removed_and_creates_no_file` and `launchers/test_claude_launcher.py::test_remove_session` (a session already gone); and HAR-34's `launchers/test_sweep.py::test_unreadable_settings_keep_the_default_dir`, with its cases for a `null` directory and for a file nested too deep (planner's call). | No earlier row loses its proof. | — |
| D7 | `test_claude_launcher.py::test_is_worktree_semantics_are_not_containment` and `test_sweep.py::test_worktree_of_branch` stay where they are, though they test `utils.py` (planner's call). | Each is the only test of its function on a real repository; moving them gains nothing. | Moving them to `test_utils.py`; cutting them. |
| D8 | D-1 of HAR-34 is corrected here: the docstring of `copy_state` (`SPHarness/tests/_sample.py`) says that the mapping of the address a committed `.gitmodules` holds serves a fetch, not a `git clone`, so that a copy cannot clone its submodule a second time. The code does not change (the user, alignment check). | One sentence; nobody is misled any more, and nothing is left to remember. | Handing it to #36 by a comment; an issue of its own; making the clone work. |
| D9 | The classification of every group and the planned fate of each test are in this story; the implementer keeps the tables true to the PR, correcting a row the code proves wrong (planner's call). | As HAR-13 (D10) and HAR-34 (D9). | — |
| D10 | The times are measured as HAR-13 measured them (its D11): `verify.py --harness-tests`, wall-clock, before and after, on a quiet machine (no other `pytest` or `verify.py`, load average below 3), in this story's `Notes` (planner's call). | The issue asks for the full run's time. The difference may be within the noise of one run: the notes say so if it is. | A per-module timing run. |
| D11 | Once the PR's cuts are final, the implementer posts, on the user's yes, one comment on #23 (the entry of D4) and one on #14 (the "still proven by" tests of this story in modules no slice of the chain owns) (planner's call). | As HAR-13 (D12) and HAR-34 (D11): their planners never read this story's rows otherwise. | The planner at FINALIZE (the rows may still change). |

## Contracts

None. No script, page or agent changes: tests and their helpers' docstrings only.

## Design

### Classification

Protects: **C** a contract of the script (arguments, output and files, exit codes,
what it refuses), **R** a rule of the method the agents follow, **F** a past failure,
**W** a message's wording that is no contract, **L** a line kept for coverage. The
history of these modules is squashed: F rests on the tests' docstrings and the
scripts' comments.

#### `launchers/test_claude_launcher.py`

What is relied on from `launchers/claude.py` here: the JSON that `next_step.py` and
`setup_task.py` print (`agent`, `phase_agent_pinned`, `phase_model`, `launch_error`,
`message`, which the agents print as it is); the pin, `.claude/settings.local.json`
(`SPHarness/docs/harness.md`, "GUI launch surface" and "Traps"); the command that starts
a session, and its record.

| # | Group | Protects | Plan |
|---|---|---|---|
| CL-1 | Fixtures and helpers: `in_sample`, `_fake_worktree`, `_tmp_siblings`, `_settings`, `_model`, `_one_below`, `_FakeProc`, `_patch_claude_version`, `_Claude`, `_proc`, `_record` | — | keep, but what only removed tests used |
| CL-2 | The phase given to `build_payload`; the launch command | C, R | 5 tests go; the manual command's quoting stays |
| CL-3 | The pin: what it writes and keeps | C, F | 2 tests go, 2 fold |
| CL-4 | The pin: where it is never written (the main checkout, a second clone, no agent file) | C, R | 3 tests go, 2 fold |
| CL-5 | A settings file that cannot be used is left alone | C, F | 4 tests go (one by D4), 5 cases go, 1 folds |
| CL-6 | The pin never breaks a hand-off; symlinks; modes | C, F | 1 test goes, 2 fold |
| CL-7 | The phase's effort and model | C, R | 3 tests and 4 cases go, 1 folds |
| CL-8 | The floor of the `claude` CLI | C, F, L | 7 tests and 11 cases go (two tests and a case by D4); 2 tests join parametrized ones |
| CL-9 | The launch, its message and its record | C, R, F | 2 tests and 1 case go, 1 folds |
| CL-10 | `listed_sessions`, `remove_session` | C | 1 case goes |
| CL-11 | `utils.is_worktree` | C | keep (D7) |

Test functions by group:

- CL-2: `test_build_payload_resolves_bare_and_slash_phase_to_the_same_agent`, `test_build_payload_unknown_phase_raises`, `test_session_title`, `test_launch_argv_has_no_model_and_no_permission_flag`, `test_manual_command_quotes_every_part`, `test_claude_build_payload_rejects_invalid_next_cmd`
- CL-3: `test_writes_agent_key_into_new_settings_file`, `test_merges_and_preserves_existing_keys`, `test_replaces_pre_existing_agent_value`, `test_second_write_is_byte_identical`, `test_payload_reports_pin_true_on_success`, `test_fresh_settings_file_is_created_private`, `test_reread_before_replace_preserves_late_key`
- CL-4: `test_skips_when_destination_is_main_checkout`, `test_skips_when_agent_file_absent`, `test_skips_without_invoking_git_when_agent_file_absent`, `test_no_write_for_non_worktree_path`, `test_payload_reports_pin_false_when_skipped`, `test_warns_on_stderr_when_agent_file_absent`, `test_second_clone_is_not_pinned`, `test_guard_two_rejects_when_agent_file_present_but_no_git`
- CL-5: `test_unparseable_settings_are_left_untouched_and_pin_skipped`, `test_bom_prefixed_settings_are_parsed_and_merged`, `test_corrupt_json_is_left_untouched_and_pin_skipped`, `test_non_object_json_is_left_untouched_and_pin_skipped`, `test_null_json_is_left_untouched_and_pin_skipped`, `test_warns_on_stderr_not_stdout`, `test_read_oserror_does_not_write`, `test_late_non_object_keeps_the_first_render`
- CL-6: `test_unlink_failure_does_not_break_handoff`, `test_write_failure_reports_unpinned_and_survives`, `test_temp_sibling_name_carries_the_pid`, `test_file_mode_is_preserved_across_replace`, `test_symlinked_target_is_refused_not_followed`, `test_symlinked_temp_is_refused`, `test_symlinked_claude_dir_is_refused`, `test_published_pin_carries_the_target_mode`, `test_mode_failure_still_publishes_the_pin`
- CL-7: `test_pin_carries_effort_level_for_create_plan`, `test_fast_phase_drops_stale_effort_level`, `test_fast_phase_without_prior_effort_level`, `test_payload_names_phase_model`, `test_payload_phase_model_follows_lane_class_even_when_rows_coincide`, `test_phase_model_emitted_when_pin_succeeds`, `test_phase_model_emitted_when_pin_skipped`
- CL-8: `test_check_cli_floor`, `test_check_cli_floor_tolerates_prefixed_and_banner_output`, `test_check_cli_floor_prefers_claude_code_tagged_triple`, `test_check_cli_floor_message_follows_deep_row`, `test_check_cli_floor_respects_custom_floor`, `test_check_cli_floor_default_is_models_constant`, `test_build_payload_warns_on_old_cli`, `test_build_payload_silent_when_cli_missing`, `test_build_payload_silent_on_cli_timeout`, `test_build_payload_silent_on_unicode_decode_error`, `test_build_payload_silent_on_unhelpful_cli`, `test_build_payload_reads_stderr_version`, `test_build_payload_scans_stderr_behind_nonempty_stdout`, `test_unknown_next_cmd_raises_before_floor_guard`, `test_old_cli_payload_equals_stubbed_payload`, `test_autouse_guard_prevents_claude_subprocess`
- CL-9: `test_launch_runs_the_background_command_in_the_work_dir`, `test_a_launch_is_recorded`, `test_a_session_not_listed_is_recorded_without_its_full_id`, `test_a_failed_launch_gives_the_manual_command`, `test_without_launch_nothing_is_started`, `test_the_pin_is_written_before_the_launch`, `test_the_payload_has_no_hand_off_text`, `test_a_phase_already_running_is_not_started_twice`, `test_a_recorded_session_no_longer_listed_is_started_again`, `test_a_session_started_but_not_recorded_says_so`, `test_a_phase_whose_listing_cannot_be_read_is_not_started`, `test_an_unreadable_listing_after_the_launch_records_no_full_id`, `test_the_other_implement_phase_counts_as_running`, `test_the_record_is_locked_during_the_launch`, `test_a_launch_runs_unlocked_when_flock_fails`
- CL-10: `test_listed_sessions_is_none_on_any_failure`, `test_listed_sessions_keeps_the_background_ones`, `test_remove_session`
- CL-11: `test_is_worktree_semantics_are_not_containment`

#### `launchers/test_sweep.py`

`sweep_sessions.py`, the setup, the hand-off and the finish print the sweep's lines; the
finish reads the restart hint in them; `SPHarness/docs/harness.md`, "The sweep", says what
a ghost is. `session_guard.py` uses `is_guarded_session`, `is_clearing_session` and
`remove_session_detached`.

| # | Group | Protects | Plan |
|---|---|---|---|
| SW-1 | Fixtures and helpers: `main`, `_worktree`, `_entry`, `_removed`, `_ghost_case`, `paris`, `_record_ids`, `_launcher`, `_sessions` | — | keep, but the branches of `_ghost_case` that only removed cases used |
| SW-2 | What a ghost is | R, C, F | 1 test and 5 cases go, 1 folds |
| SW-3 | A listing that cannot be read; no main checkout; the sweep never raises | C | 1 test goes (D4) |
| SW-4 | The removal, its lines, the record and the guard's state | C | 1 test folds |
| SW-5 | The notices | C | 1 test and 3 cases go |
| SW-6 | The pieces: `background_sessions`, `remove_sessions`, `remove_session_detached` | C, R | 1 test folds |
| SW-7 | Whose session this is | R, F | 3 cases go |
| SW-8 | The worktrees directories of the settings | C | 1 case goes; D6 |
| SW-9 | `utils.worktree_of_branch` | C | keep (D7) |

Test functions by group:

- SW-2: `test_only_a_pipeline_session_whose_worktree_is_gone_is_removed`, `test_the_name_may_end_after_the_phase_word`, `test_an_entry_that_does_not_match_is_left`, `test_a_stopped_ghost_is_removed`, `test_a_malformed_listing_entry_is_skipped`, `test_only_a_worktree_that_does_not_exist_is_gone`
- SW-3: `test_an_unreadable_listing_removes_nothing`, `test_without_a_main_checkout_nothing_runs`, `test_a_main_checkout_outside_a_repository_still_sweeps`, `test_the_sweep_never_raises`
- SW-4: `test_a_failed_removal_is_a_warning_line`, `test_a_removed_session_leaves_the_record`, `test_a_ghost_without_a_record_is_removed_and_creates_no_file`, `test_the_lines_come_in_order`
- SW-5: `test_a_notice_is_printed_once`, `test_a_notice_without_a_short_name_uses_the_title`, `test_a_notice_of_a_session_no_longer_recorded_has_no_command`, `test_a_notice_whose_date_cannot_be_shown_is_skipped`, `test_a_notice_of_a_task_that_is_gone_has_no_command`, `test_a_notice_of_a_phase_that_is_over_has_no_command`, `test_a_notice_without_a_short_name_key_is_skipped`, `test_a_notice_that_breaks_its_line_is_skipped`
- SW-6: `test_background_sessions_keeps_the_background_ones_with_an_id`, `test_remove_sessions_runs_at_most_a_few_at_once`, `test_remove_sessions_runs_in_parallel_and_keeps_the_order`, `test_remove_session_detached`, `test_remove_session_detached_never_raises`, `test_remove_session_detached_really_runs`
- SW-7: `test_is_current_session`, `test_is_guarded_session`, `test_is_clearing_session`
- SW-8: `test_ghosts_in_the_known_worktrees_dirs`, `test_unreadable_settings_keep_the_default_dir`
- SW-9: `test_worktree_of_branch`

#### `launchers/test_next_step_cli.py`

The planners run `next_step.py` and read its exit code, its JSON, `message` and
`launch_error`; its docstring lists its exits.

| # | Group | Protects | Plan |
|---|---|---|---|
| NS-1 | Helpers: `_work_dir`, `work_dir`, `_title_in`, `_run`, `_fake_claude`, `_handoff_argv`, `_capturing_build_payload` | — | keep, but `_work_dir`, which nothing uses, and `_fake_claude`, which the shared fake `claude` of the tests replaces |
| NS-2 | The command line, as a process | C | 4 tests go (the one of every phase holds 8 cases); two runs stay (D3); `test_valid_phase_emits_payload_and_exits_zero` runs `release` from the main checkout, and asserts that nothing is pinned there |
| NS-3 | Empty arguments | C | 3 cases go; in-process |
| NS-4 | A render that fails never breaks the hand-off | R, C | 2 tests go |
| NS-5 | What reaches the launcher: the lane, `--launch` | C | 1 test folds |

Test functions by group:

- NS-2: `test_valid_phase_emits_payload_and_exits_zero`, `test_a_failed_launch_exits_zero`, `test_without_launch_the_cli_starts_nothing`, `test_slash_form_accepted_for_back_compat`, `test_unknown_phase_emits_error_json_and_exits_nonzero`, `test_every_known_phase_resolves`
- NS-3: `test_next_step_rejects_empty_work_dir`, `test_empty_or_whitespace_next_cmd_rejected`
- NS-4: `test_render_import_error_warns_and_still_emits_payload`, `test_render_render_error_warns_and_still_emits_payload`, `test_render_warns_on_unbound_facts`, `test_handoff_survives_load_time_template_error`, `test_handoff_survives_non_utf8_template`
- NS-5: `test_handoff_passes_render_context_lane`, `test_handoff_passes_no_lane_after_render_error`, `test_launch_flag_is_passed_to_the_launcher`

### Tests removed

241 cases become 125: 135 → 61, 78 → 53, 28 → 11. Kept as planned; the implementer
corrects a row that the code proves wrong, and adds a row for any other removal. A removed
case is named by its id on the base; a kept case by its id in the PR (cutting cases
renumbers the ids, and a test left with one case is no longer parametrized). A bare test
name is in the same module; the other modules of `SPHarness/tests/launchers/` are named
without their directory.

#### `launchers/test_claude_launcher.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_build_payload_resolves_bare_and_slash_phase_to_the_same_agent` | both forms of a phase give its agent and its prompt | `test_phase_mapping.py::test_resolve_bare_phase_name`, `::test_resolve_slash_phase_name`; `test_launch_runs_the_background_command_in_the_work_dir` (the slash form gives `Start the create-plan phase.`) |
| `test_build_payload_unknown_phase_raises`, `test_claude_build_payload_rejects_invalid_next_cmd` (5) | an unknown phase raises | `test_unknown_next_cmd_raises_before_floor_guard`; the values in `test_phase_mapping.py::test_resolve_unknown_phase_raises`, `::test_resolve_strips_only_leading_slash`; the empty one by `test_next_step_cli.py::test_empty_or_whitespace_next_cmd_rejected[]` |
| `test_session_title` | `<prefix>_<N> <phase word> <short name>` | `test_launch_runs_the_background_command_in_the_work_dir` (`sph-plan`), `test_a_launch_is_recorded` (`sph-implem`); the words in `test_phase_mapping.py::test_every_phase_has_a_word` |
| `test_launch_argv_has_no_model_and_no_permission_flag` | the exact command, no model, no permission flag | `test_launch_runs_the_background_command_in_the_work_dir` (the whole list) |
| `test_replaces_pre_existing_agent_value` | the previous phase's pin is replaced | `test_fast_phase_drops_stale_effort_level` (same stale `agent`) |
| `test_second_write_is_byte_identical` | the file's exact bytes, unchanged by a second write | W: no reader relies on the indent; the content by `test_merges_and_preserves_existing_keys` |
| `test_payload_reports_pin_true_on_success` | `phase_agent_pinned: true` | folded into `test_writes_agent_key_into_new_settings_file` |
| `test_fresh_settings_file_is_created_private` | a new file is `0600` | folded into `test_writes_agent_key_into_new_settings_file` |
| `test_skips_without_invoking_git_when_agent_file_absent` | the first guard runs before git | L: the order of two guards; the skip by `test_skips_when_agent_file_absent` |
| `test_no_write_for_non_worktree_path` | nothing written in a bare directory | `test_skips_when_agent_file_absent` (the same directory, the same guard) |
| `test_payload_reports_pin_false_when_skipped`, `test_warns_on_stderr_when_agent_file_absent` | the skip is reported, on stderr and not on stdout | folded into `test_skips_when_agent_file_absent`: `phase_agent_pinned` false, stdout empty, the warning names the agent |
| `test_guard_two_rejects_when_agent_file_present_but_no_git` | no `.git`, no pin | `test_second_clone_is_not_pinned` (the same `is_file` check) |
| `test_unparseable_settings_are_left_untouched_and_pin_skipped` (`truncated_with_token`, `non_object_string`, `null`, `empty`, `nul_bytes`) | each body left alone | `corrupt` (does not parse), `non_object_list` (parses, no object): the two branches |
| `test_corrupt_json_is_left_untouched_and_pin_skipped`, `test_non_object_json_is_left_untouched_and_pin_skipped`, `test_null_json_is_left_untouched_and_pin_skipped` | the same, one body each | `test_unparseable_settings_are_left_untouched_and_pin_skipped` |
| `test_warns_on_stderr_not_stdout` | stdout, which carries the JSON, stays clean | folded into `test_unparseable_settings_are_left_untouched_and_pin_skipped`: stdout empty |
| `test_late_non_object_keeps_the_first_render` | the second read gives no object | D4, #23 |
| `test_unlink_failure_does_not_break_handoff` | a temporary file that cannot be deleted breaks nothing | folded into `test_write_failure_reports_unpinned_and_survives`: the deletion fails too |
| `test_temp_sibling_name_carries_the_pid` | two hand-offs do not share a temporary file | `test_symlinked_temp_is_refused`: the link is planted at the name with the process's id, and is refused only if the writer uses that name |
| `test_published_pin_carries_the_target_mode` | a mode wider than the default is kept | folded into `test_file_mode_is_preserved_across_replace`, whose mode becomes `0640` under a umask of `022`: neither a new file's `0600` nor the default `0644` |
| `test_pin_carries_effort_level_for_create_plan` (4) | `create-plan` pins `high` | `test_writes_agent_key_into_new_settings_file`; the classes and efforts in `test_models.py::test_planning_kind_gate`, `::test_class_effort_literals` |
| `test_fast_phase_drops_stale_effort_level` (`feature-factory`, `bug-product`) | the same for each lane | the kept case, no lane, no longer parametrized; `test_models.py::test_flat_rows_are_lane_invariant` |
| `test_payload_names_phase_model` (8) | each phase's model | `test_payload_phase_model_follows_lane_class_even_when_rows_coincide`; `test_models.py::test_flat_table_literal`, `::test_planning_kind_gate` |
| `test_payload_phase_model_follows_lane_class_even_when_rows_coincide` (`feature-factory-frontier`, `bug-product-deep`) | each lane's class | `feature-product-frontier`, `None-deep`; `test_models.py::test_planning_kind_gate` |
| `test_phase_model_emitted_when_pin_succeeds` | the model beside a pin | `test_build_payload_warns_on_old_cli` (both asserted) |
| `test_phase_model_emitted_when_pin_skipped` | the model without a pin | folded into `test_skips_when_agent_file_absent`: `phase_model` |
| `test_check_cli_floor` (all but `not a version`) | versions below, at and above the floor; an empty text; 5,000 digits | `test_check_cli_floor_default_is_models_constant` (one below, and at); a comparison of tuples; the empty text as `not a version`, the kept case, no longer parametrized; 5,000 digits: D4, #23 |
| `test_check_cli_floor_tolerates_prefixed_and_banner_output` (`v2.1.279`, `Update available\n2.1.278 (Claude Code)`, `Claude Code 2.1.278`) | a version found after a prefix or a banner | the kept case, a banner with a higher version before `Claude Code 2.1.278`; the case below; the leading `v` folded into `test_check_cli_floor_default_is_models_constant` |
| `test_check_cli_floor_prefers_claude_code_tagged_triple` | the tagged version wins over a banner's | the second case of `test_check_cli_floor_tolerates_prefixed_and_banner_output` (`Update available: 2.1.290\n2.1.278 (Claude Code)`) |
| `test_check_cli_floor_message_follows_deep_row` | the warning names the `deep` model | `test_build_payload_warns_on_old_cli` (`models.model_for("deep")` in the warning) |
| `test_check_cli_floor_respects_custom_floor`, and the signature asserts of `test_check_cli_floor_default_is_models_constant` | the `floor` parameter and its default | D4, #23; the versions one below and at `models.CLAUDE_CLI_FLOOR` stay in the second test, which catch a drift |
| `test_build_payload_silent_on_cli_timeout`, `test_build_payload_silent_on_unhelpful_cli` (3) | a `claude` that answers nothing useful is silent | `test_build_payload_silent_when_cli_missing`, which takes a second case, the timeout (the two classes of the `except`); an empty or unreadable version in `test_check_cli_floor` |
| `test_build_payload_silent_on_unicode_decode_error` | a `ValueError` is swallowed | D4, #23 |
| `test_build_payload_reads_stderr_version` | the version read on stderr | `test_build_payload_scans_stderr_behind_nonempty_stdout` |
| `test_old_cli_payload_equals_stubbed_payload` | the warning leaves the JSON alone | `test_build_payload_warns_on_old_cli` |
| `test_autouse_guard_prevents_claude_subprocess` | the conftest's fixture | a test of a fixture; the byte-order mark by `test_bom_prefixed_settings_are_parsed_and_merged` |
| `test_the_payload_has_no_hand_off_text` | the JSON's five keys; no launcher script left | the keys folded into `test_launch_runs_the_background_command_in_the_work_dir`; the script belonged to a launcher that no longer exists |
| `test_a_session_not_listed_is_recorded_without_its_full_id` | no full id when the listing lacks the session | `test_an_unreadable_listing_after_the_launch_records_no_full_id` (the same lookup) |
| `test_a_failed_launch_gives_the_manual_command` (`bg8-unexpected output: (none)`) | an empty output | `bg7`, an output that names no session; the word `(none)` is W |
| `test_a_launch_runs_unlocked_when_flock_fails` | a file system with no lock does not fail the launch | `test_sessions.py::test_locked_runs_unlocked_when_flock_fails` |
| `test_remove_session` (`answer5-timed out after 30 s`) | a timeout is a failure | `answer4`, `claude` not found (the same branch); the timeout's text in `test_a_failed_launch_gives_the_manual_command[bg5-…]` |

#### `launchers/test_sweep.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_only_a_pipeline_session_whose_worktree_is_gone_is_removed` (`interactive-False`) | an interactive session is left | `test_background_sessions_keeps_the_background_ones_with_an_id` |
| `test_only_a_pipeline_session_whose_worktree_is_gone_is_removed` (`a zero-padded directory-False`, `a zero-padded name and directory-False`) | `SMP_07` is not issue 7's directory | `another number-False` (the same comparison of the directory's name) |
| `test_the_name_may_end_after_the_phase_word` (3) | a name with or without a short name; each phase word | `test_task_names.py::test_a_session_name_gives_its_issue_and_phase_word`; `test_phase_mapping.py::test_every_phase_has_a_word` |
| `test_an_entry_that_does_not_match_is_left` (6) | another name, no name, no directory, no id | `another name-False`; `test_task_names.py::test_a_session_name_that_is_not_a_tasks_gives_none`; no name, no directory and an empty id folded into `test_a_malformed_listing_entry_is_skipped`, beside a real ghost |
| `test_only_a_worktree_that_does_not_exist_is_gone` (`FileNotFoundError-True`, `OSError-False`) | gone, or not | `test_only_a_pipeline_session_whose_worktree_is_gone_is_removed[ghost-True]`; `PermissionError-False` (the same `except OSError`) |
| `test_a_main_checkout_outside_a_repository_still_sweeps` | no sessions directory | D4, #23 |
| `test_the_lines_come_in_order` | removed, not removed, notices | folded into `test_a_failed_removal_is_a_warning_line`, which takes a notice |
| `test_a_notice_of_a_session_no_longer_recorded_has_no_command` (`unreadable`, `without the session`) | no command once the record lacks the session | `gone`, no longer parametrized, and `test_a_notice_of_a_phase_that_is_over_has_no_command` (the two halves of the condition); `test_sessions.py::test_an_unreadable_record_counts_as_empty` |
| `test_a_notice_whose_date_cannot_be_shown_is_skipped` (`Asia/Tokyo-…`) | a date out of range, at the other end | `America/New_York-…`, no longer parametrized |
| `test_a_notice_that_breaks_its_line_is_skipped` | any exception of a notice is skipped | `test_a_notice_whose_date_cannot_be_shown_is_skipped` (the same `except`) |
| `test_remove_sessions_runs_in_parallel_and_keeps_the_order` | parallel, in order, the timeout passed, no id | folded into `test_remove_sessions_runs_at_most_a_few_at_once`: each id's own answer, in order, and the timeout each call got; no id by every sweep with no ghost |
| `test_unreadable_settings_keep_the_default_dir` (`{"worktrees_dir": "../wt\ud800"}`) | a lone surrogate | the kept cases (the same `SettingsError`); `test_project_settings.py::test_bad_settings_name_the_file` |
| `test_is_guarded_session` (`--None-False`, `…-8106c72e-x-<dir>-False`) | neither variable; a `.cleared` file that cannot be read | `/u/.claude/jobs/aaaa1111-8106c72e-x-None-False` (no match on the id, nothing registered); `test_sessions.py::test_a_cleared_id_that_cannot_be_written_or_read_is_silent` |
| `test_is_clearing_session` (`-64004-64004-False`) | no job | `/u/.claude/jobs/bbbb2222-64004-64004-False` (the same test of the job) |

#### `launchers/test_next_step_cli.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_without_launch_the_cli_starts_nothing` | no `claude --bg` without `--launch` | `test_launch_flag_is_passed_to_the_launcher[flag0-False]`; `test_claude_launcher.py::test_without_launch_nothing_is_started` |
| `test_slash_form_accepted_for_back_compat` | `/create-plan` accepted | `test_phase_mapping.py::test_resolve_slash_phase_name`; `test_claude_launcher.py::test_launch_runs_the_background_command_in_the_work_dir` |
| `test_unknown_phase_emits_error_json_and_exits_nonzero` | exit 1, the JSON error with the known phases | `test_next_step_unit.py::test_next_step_catches_unknown_phase_error`, `::test_an_unknown_phase_runs_no_sweep` (a real unknown phase); `test_phase_mapping.py::test_resolve_raises_unknown_phase_error_specifically` |
| `test_every_known_phase_resolves` (8) | each phase gives its agent | `test_phase_mapping.py::test_resolve_bare_phase_name` (the same eight), `::test_every_phase_has_a_word`; `release` and `implement-task` by the two runs kept, `create-plan` by the in-process tests of the render |
| `test_next_step_rejects_empty_work_dir` (`""`, `\t`) | refused, exit 2 | the kept case, spaces, no longer parametrized (the same `strip`) |
| `test_empty_or_whitespace_next_cmd_rejected` (`\t`) | refused, exit 1 | `[]` and `[   ]` |
| `test_handoff_survives_load_time_template_error`, `test_handoff_survives_non_utf8_template` | a broken template does not stop the hand-off | `test_render_render_error_warns_and_still_emits_payload`; `test_render_agents.py::test_render_load_time_template_error_wrapped`, `::test_render_non_utf8_template_wrapped`. Both also reached, by accident, the fallback of `render_agents.templates_for` to this harness's templates: `test_update_harness.py::test_a_rollback_below_this_command_runs_from_the_main_checkouts_harness` |
| `test_handoff_passes_no_lane_after_render_error` | a render that fails before the lane is known hands off with none | folded into `test_render_render_error_warns_and_still_emits_payload`, where `build_render_context` is what raises, and which wraps the real `build_payload` to record the lane it gets; its three asserts (exit 0, the warning, the agent) stay |

## Acceptance criteria

- **AC-1** — The story's "Classification" holds every group of the three modules, and
  every test function of the base belongs to one group. Verified by: manual check.
- **AC-2** — Every test or case the PR removes from the three modules has its row in
  "Tests removed", with what it proved and the test that still proves it or why it no
  longer needs to be; no row names as "still proven by" a test the PR removes, each fold
  is in the test the row names, and the tests of D6 are still in the tree. No test is
  removed but those the tables name. Verified by: manual check of the diff of
  `SPHarness/tests/` against the tables.
- **AC-3** — `next_step.py` runs as a process in two tests of `test_next_step_cli.py` and
  no more (D3): `release` from the main checkout, which stays without a pin, and
  `implement-task` in a worktree. Verified by:
  `test_valid_phase_emits_payload_and_exits_zero`, `test_a_failed_launch_exits_zero`;
  manual check that no other test of the module starts the script.
- **AC-4** — The three modules pass with xdist and without it:
  `python SPHarness/scripts/verify.py --quick` on them, and
  `.sph/venv/bin/python -m pytest SPHarness/tests/launchers -c SPHarness/pytest.ini
  --rootdir=. --confcutdir=SPHarness/tests -p no:xdist`; and the full run, in CI.
  Verified by: those commands, and CI.
- **AC-5** — No file changes but the three modules, `SPHarness/tests/launchers/conftest.py`
  and `SPHarness/tests/launchers/test_next_step_unit.py` (the docstrings of D1 only),
  `SPHarness/tests/_sample.py` (the docstring of D8 only) and `docs/stories/HAR-35.*`. Verified by: `git diff --stat
  origin/main...HEAD`.
- **AC-6** — The suite is green, and CI's measured run is at or above the 90 % tripwire;
  or below it on the user's yes, asked by the implementer when the cuts cross it only by
  removing tests of lines no real use reaches (D4), before putting back any test, the
  answer recorded in `Notes`. Verified by: CI; manual check of `Notes`.
- **AC-7** — The story's `Notes` give the full run's wall-clock time, before and after,
  measured as D10 says, with the conditions. Verified by: manual check.
- **AC-8** — The comments of D11 are posted: #23 (the entry of D4, as the PR made it) and
  #14 (the tests this story relies on that no slice of the chain owns).
  Verified by: `gh issue view <N> --comments` on each.
- **AC-9** — The docstring of `copy_state` says what D8 says. Verified by: manual check.

## Task breakdown

1. **Measure "before"** on the base, machine quiet (D10).
2. **The launcher's tests**: the folds first, then the cuts, then the helpers nothing uses.
   Files: `SPHarness/tests/launchers/test_claude_launcher.py`, and the docstrings of
   `SPHarness/tests/launchers/conftest.py` (D1) (AC-2).
3. **The sweep's tests**, the same way. File: `SPHarness/tests/launchers/test_sweep.py`
   (AC-2).
4. **The command line's tests**, the two refusals in-process (D3). Files:
   `SPHarness/tests/launchers/test_next_step_cli.py`, its module docstring included, and
   the docstring of `SPHarness/tests/launchers/test_next_step_unit.py` (D1) (AC-2, AC-3).
5. **The helper's docstring** (D8). File: `SPHarness/tests/_sample.py` (AC-9).
6. **Keep the story true**, then **measure "after"**; if the coverage falls below the
   tripwire, ask the user (AC-6) (AC-1, AC-2, AC-6, AC-7).
7. **The comments on #23 and #14**, on the user's yes (D11): `gh issue comment <N>
   --body-file <file>` (AC-8).

## Out of scope

- Changing what the scripts do, the lines of #23 included.
- The other modules of `SPHarness/tests/launchers/` and those of #36 and #14.

## Follow-ups

- #23, "Remove from the harness's scripts what no real use reaches": the entry of D4,
  posted as a comment (D11).
- #14, "Cut the rest of the harness's tests": the tests of the "still proven by" column in
  modules no slice of the chain owns (`launchers/test_phase_mapping.py`,
  `launchers/test_next_step_unit.py`, `launchers/test_sessions.py`, `test_models.py`,
  `test_task_names.py`, `test_project_settings.py`, `test_render_agents.py`), posted as a
  comment (D11).

## Risks

- A "still proven by" in a module that #14 owns could be cut there: the comment on #14
  names each one (D11).
- The gain in time is about a second of the full run, less than two runs of the same tree
  may differ by: the measure can show nothing, or a loss, without the cuts being wrong.

## Notes

The full run, measured as D10 says: `python SPHarness/scripts/verify.py --harness-tests`,
wall-clock (`/usr/bin/time -p`), one run each, on the same machine (10 xdist workers), no
other `pytest` or `verify.py` running, the one-minute load average below 3 at the start of
each.

| Tree | Load at start | Tests | pytest's time | Wall-clock |
|---|---|---|---|---|
| Before: the base, with the story | 2.62 | 3,882 passed, 19 skipped | 195.8 s | 216.8 s |
| After: this branch, before the review | 2.97 | 3,766 passed, 19 skipped | 212.5 s | 217.7 s |

The difference (0.9 s more) is within the noise of one run, as the risks foresaw: the cuts
gain no time that this measure can show. The three modules go from 241 cases to 125. The
measured coverage of `SPHarness/scripts` goes from 93.69 % to 93.66 %, above the 90 %
tripwire. Two lines lost it: D4's in `_late_render` (`launchers/claude.py`), and the
fallback of `templates_for` (`render_agents.py`), still proven by a test that runs it as a
process (its row in "Tests removed").

Each fold was checked with mutants of the two scripts (a mode not copied, a warning on
stdout, answers out of order, a lane after a failed render…), 25 in all: the test that
the row names fails on each.

The comments of D11, posted on the user's yes once the first review round had settled the
cuts:

- on #23, the entry of D4: <https://github.com/SquarePebble/SPHarness/issues/23#issuecomment-7855084927>
- on #14, the tests that this story relies on: <https://github.com/SquarePebble/SPHarness/issues/14#issuecomment-7855085333>

## Notes for the implementer

- Doc drift: no page under `docs/product/` covers these files (`check_doc_drift.py --paths`
  on them prints nothing).
- `release` from the main checkout: tried while planning on a sample, it exits 0 with
  `agent: sph-release` and `phase_agent_pinned: false`, writes no
  `.claude/settings.local.json`, and warns on stderr that the render is task-agnostic.
  The test needs the `sample` fixture's `main`, with no worktree.
- `test_fast_phase_without_prior_effort_level` stays: the move of the harness is a `fast`
  phase handed to a new worktree, which has no settings file.
- `test_phase_mapping.py`'s docstring names `test_empty_or_whitespace_next_cmd_rejected`:
  the name stays.
- The long docstrings of the kept tests tell the history of removed code: shorten the ones
  a cut makes false, leave the others.
