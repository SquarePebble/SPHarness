# HAR-13 — Share the sample repository between tests, and cut the tests of the finish

Slice 4 of HAR-6 (its story, section `Split`).

## Problem

The tests of the finish are the costliest part of the suite left after slice 3: in
slice 1's inventory (`docs/stories/HAR-6.inventory.md`), `test_finish_task.py` alone is
19.1 % of the summed test time (168 cases, 509 s), `test_pr_ready.py` 3.2 % (63 cases,
86 s). Every one of their tests builds the sample project from nothing
(`make_sample`, `SPHarness/tests/_sample.py`: a bare origin, its clone, one commit
pushed), then a task worktree and a pushed branch (`make_world`), and for 30 of them
the harness made a submodule with its own origin (`sub_env`, 2.7 s of setup each).
The same repository is rebuilt hundreds of times per run; `make_sample` is also under
most of the other git-heavy modules (the worktree script, the launcher, the
submodule, the project check, the sweep).

The four modules of the finish (`test_finish_task.py`, `test_pr_ready.py`,
`test_cleanup_worktree.py`, `test_create_pr.py`; 285 cases, ~4,000 lines) also hold
tests that another test already proves, wide parametrizations whose extra cases take
the same path, and tests of lines no real use reaches.

Measured while planning on the base, with the machine loaded by another task's run
(load average 12; relative only): the four modules sum 1,800 s over 285 cases,
`test_finish_task.py` 1,511 s of it; its slowest cases are the submodule ones, 10 to
16 s each.

## Goal

The sample project and the worlds built on it are built once per run and copied for
each test, which every module that uses `make_sample` gains at once; the four modules
of the finish keep one test for each contract of their scripts, each rule of the
method and each past failure, and nothing else. The scripts do not change.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The task is split into four slices, the chain of the `Split` section: this one (the shared sample and the finish's tests), then the tests of the setup, of the launcher and sessions, of the installation, the gate and the release (the user, intake). | ~14,900 lines of tests in 12 named modules, plus the five other git-heavy modules of the inventory, cannot be reviewed as one PR; the shared sample lands first and the later slices build on it. | One task. |
| D2 | The chain covers the modules the issue names and the five other modules that the inventory ranks git- or subprocess-heavy: `test_harness_submodule.py`, `test_check_project.py`, `launchers/test_sweep.py`, `test_project_prefix.py`, `launchers/test_next_step_cli.py` (planner's call). | The issue's scope is "the modules the inventory ranks as git- or subprocess-heavy… among them"; they are the next costs after the named ones. | Leaving them to #14. |
| D3 | `make_sample` builds a template once per run for each distinct set of its arguments and returns a copy of it under the test's `root`; the worlds of the finish's tests (`make_world`, with and without the submodule, the other base, the other prefix) and `test_pr_ready.py`'s `repo` and `harness` are shared states built the same way. A state is built inside the first test that needs it, under a file lock shared by the xdist workers, in a temporary sibling renamed into place once complete — the mechanism of `test_review_ledger.py`, whose helpers (`_locked`, `_built`, and the run's directory its `_states` fixture computes) move into `SPHarness/tests/_sample.py`, which both use; the ledger module changes nothing else (planner's call, after round 1). | The same repository is rebuilt for hundreds of tests; inside a test, the conftest's per-test patches hold during the build; one mechanism, not two copies. In `_sample.py`, not a new module: the small harness that `test_project_check_guard.py` copies holds `_sample.py` and not another helper. | A session-scoped fixture (runs outside the per-test patches); a second private copy of the mechanism, left to #14; a new helper module. |
| D4 | One function of `_sample.py` copies a state and re-points it, for every state (the sample, the finish's worlds, `test_pr_ready.py`'s): every absolute path that the build wrote — under the build's own directory, the `.building` sibling, recorded with the state — is rewritten to the copy's in git's own files and the copy's `gitconfig`: the remotes, the worktree links (`.git/worktrees/*/gitdir` and the worktree's `.git` file), the submodules' remotes and `submodule.*.url`; a build writes an absolute path in no other file, and makes no symlink (review round 2). The committed `.gitmodules` URL, which cannot change without new SHAs, is mapped by a `url.<copy>/.insteadOf <build>/` in the copy's own `gitconfig`, the file `GIT_CONFIG_GLOBAL` names, so that every repository of the copy reads it. `Sample.env` is the current test's `os.environ`, taken once the copy's isolation is set (`GIT_CONFIG_GLOBAL`, `HOME`, `XDG_CONFIG_HOME` under the copy), never stored with a state. No step of a copy runs git on the template, and a test never writes into one (planner's call, after round 1). | A copy that still points at the build's paths would fetch from a directory that no longer exists, or write into the state of every other test; another test's per-test variables (its lock, its sessions directory) would leak through a stored environment. | Reading the template's origins in place (a test that pushes would write into it); `git worktree repair` without a path, which follows the stale link and rewrites the template. |
| D5 | The child processes of the four modules stay as they are: main's render and after-merge step, the sessions' listing and git in the finish, the run of `cleanup_worktree.py` from inside its worktree (planner's call, after round 1). | The gain is in the shared states: a world costs about a second to build, a Python start about 50 ms; answering the stubs in-process would have the fakes re-enact what the stubs write, for a few seconds over the run. The run from inside is `test_cleanup_worktree.py`'s one run of its command line as a user runs it (D8). | The render and the step answered in-process by `FakeGh` outside the tests of their contract; the run from inside as an in-process `main()`. |
| D6 | A line that no real use reaches loses its test and is added to #23, one entry per script: `finish_task.py` (the clause `branch in task_base.protected(setting)` of the task's resolution), `pr_ready.py` (a `git rev-list --count` answer that is no integer), `cleanup_worktree.py` (`_abandoned_gitdir` with no common directory; the swallowed exception of the prune in `main()`), `create_pr.py` (a run without `--issue`) (the issue, scope). | The rule of `SPHarness/docs/rules.md` "Tests"; this slice may not change the scripts. | A follow-up of this task's own. |
| D7 | Kept, though no ordinary use reaches them: the guards against a corrupt or unreadable state (an unreadable worktree listing, an unreadable, empty or line-less `.git` file, a `git status` or `merge-base` failure, the failed reads of `gh` that `pr_ready.py`'s docstring lists, a PR without `headRefOid`, an unusable session record), and the refusal of `_delete_remote_branch` to delete a protected branch, which `SPHarness/docs/settings.md` "The protected branches" promises ("never deleted on origin") (planner's call). | The issue keeps the guards against a hand-edited or corrupt state; a documented promise against an irreversible deletion is a contract. | Listing the protected refusal on #23. |
| D8 | The command lines of `pr_ready.py` and `cleanup_worktree.py`, which no agent runs (the finish imports their functions), stay contracts: one test each of their output and exit codes is kept (planner's call). | Each is documented (the script's docstring and `--help`; `settings.md` quotes `cleanup_worktree.py`'s message) and runs by hand. | Listing them on #23. |
| D9 | The record `FakeGitHub.stdins` of `SPHarness/tests/_fake_github.py` is removed: no test reads it since #12 (D-1 of HAR-12) (the issue). | A fake's record nobody reads. | — |
| D10 | The classification of every group of the four modules, and the planned fate of each test, are in this story; the implementer keeps the tables true to the PR, correcting a row the code proves wrong (planner's call). | As slice 3: the plan is where the user sees what goes. | — |
| D11 | The times are measured as slice 3 measured them (D8 of HAR-12): `verify.py --harness-tests`, wall-clock, before and after, on a quiet machine (no other `pytest` or `verify.py`, load average below 3), in this story's `Notes`; the inventory file is not updated (planner's call). | The issue asks for the full run's time. | A per-module timing run. |
| D12 | Once the PR's cuts are final, the implementer posts, on the user's yes, one comment on #23 with the entries of D6 as the PR made them, one per script, and one comment on #14 that lists the tests of HAR-13's "still proven by" column in modules no slice of this chain owns, which #14 must not remove without a new proof (planner's call, after round 1). | The issue asks that the lines be added to #23; #14's planner never reads this story. The implementer knows the final rows; a comment is posted with the user's yes, as every write to an issue from a task. | The planner at FINALIZE (the rows may still change); an issue of this task's own. |

## Contracts

None. No script, page of the method or agent changes: tests, their helpers, and one
sentence of `SPHarness/docs/quality-gate.md` that describes them.

## Design

### The shared sample (D3, D4)

- **`_sample.py`** holds `_locked` and `_built` (today private to
  `test_review_ledger.py`), the directory of the run's shared states (the parent of
  `tmp_path_factory.getbasetemp()` under xdist, else the base itself), and the one
  function that copies a state and re-points it (D4); `test_review_ledger.py` imports
  the two helpers and takes its `_states` directory from there (its `review-ledger`
  subdirectory kept), and changes nothing else. `make_sample` is given no pytest
  fixture, so a session fixture of `SPHarness/tests/conftest.py` names the run's
  directory to `_sample.py` when the run starts; it builds nothing (implementation).
- **`make_sample`** keeps its signature and its result. The template for its arguments
  (`settings`, `files`, `empty`) is built once per run under the shared directory,
  keyed by those arguments; the test gets a copy under its `root`, re-pointed (D4),
  with git isolated in the process environment as today. `make_submodule` and
  `publish_harness` keep their signatures. `make_repo` (`_gitrepo.py`) builds on the
  copy and adds its untracked seeds to it.
- **The worlds of the finish** (`make_world` and its fixtures `env`, `integration_env`,
  `sub_env`, `zz_env`) and `test_pr_ready.py`'s `repo` and `harness` are shared states:
  built once, copied per test, with what a fake holds in memory set again per test.
  `release_env`, the same world as `env`, goes.
- **`test_cleanup_worktree.py`'s `main_and_worktree`** is built on the copied sample (a
  worktree of it): its git is then isolated as the others' (today it leaves `HOME` and
  `XDG_CONFIG_HOME` to the developer's).
- **`test_sample.py`** gains a test that a copy is independent of its template. It
  builds, through the shared function, a state that holds a linked worktree and the
  harness as a submodule, copies it, then commits and pushes from the copied worktree
  and from the copied harness clone: the template's origin, its harness's origin, its
  worktree's `.git` file and its `.git/worktrees/*/gitdir` are unchanged, and the copy's
  pushes are in the copy's origins.

### Classification

Protects: **C** a contract of the script (arguments, output and files, exit codes,
what it refuses), **R** a rule of the method the agents follow, **F** a past failure,
**W** a message's wording that is no contract, **L** a line kept for coverage.

#### `test_finish_task.py`

What the agents parse from `finish_task.py` (`sph-finish-task.md.j2`, the macro
`finish_offer`, `phase-protocols.md`): `status` and the exit code, `run`, `question`,
`answers[].run`, `failed[].link`, `close_session`, the `done` line
`Worktree removed: …`, the `Warning:` prefix and the restart hint. `message` is
printed as it is.

| # | Group | Protects | Plan |
|---|---|---|---|
| FT-1 | Fixtures: `World`, `make_world`, `FakeGh` (its refusal of `gh pr diff`: GitHub refuses the diff of a large PR), `Env`, the assert helpers | F | shared states (above); `release_env` goes |
| FT-2 | A green PR merged, and everything after | C, R | keep; the green test takes the after-merge step's assert |
| FT-3 | Main's render and after-merge step | C | 2 fold, 2 go |
| FT-4 | What the merge unblocked | C | 1 folds, 1 goes |
| FT-5 | The release hint (paging; the diff GitHub refuses) | C, F | 6 cases go |
| FT-6 | An open PR not ready: wait, question, block, merge anyway | C, R | 4 cases go |
| FT-7 | GitHub refuses the merge | C, F | keep |
| FT-8 | A PR merged before the run; local work | C, R | 1 case goes, 1 test folds |
| FT-9 | No PR, or a PR closed unmerged | C, R | keep |
| FT-10 | Doubts, refusals, failures | C, R, F | 2 cases go, 1 test folds |
| FT-11 | The task's recorded sessions removed | C, R, F | 2 tests go, 1 case goes, 1 test folds |
| FT-12 | The sweep and the guard states (`/clear`) | R, C, F | 2 tests go, 2 fold |
| FT-13 | `close_session` | C, R | 1 case goes, 1 test goes, 1 folds |
| FT-14 | Another prefix, the clean-up's order, bad settings | R, C, F | 1 test and 2 cases go; folded asserts land here |
| FT-15 | The PR's base: label, close, retarget | C, R, F | 1 case goes |
| FT-16 | Protected branches; the base setting | C, L | 2 tests go; the protected refusal stays (D7) |
| FT-17 | The submodule: the merge and the main checkout | C, R | 4 cases go |
| FT-18 | The submodule: local work | R, F, C | 8 cases go |
| FT-19 | The submodule's advice | C | keep |

#### `test_pr_ready.py`

`finish_task.py` imports `pr_ready.evaluate` and `harness_unpushed` and parses the
`blockers` codes; no agent runs the command line (D8).

| # | Group | Protects | Plan |
|---|---|---|---|
| PR-1 | Fixtures: `repo`, `Clock`, `FakeGh`, `env`, `run_main` | C | shared states |
| PR-2 | Ready | C, F | 1 test goes |
| PR-3 | A failed check | C | `weird` stays |
| PR-4 | Pending, and the timing of `--wait` | C, R | 1 test folds, 3 cases go, 1 test goes |
| PR-5 | Blocked: the `blockers` codes | C, R | 1 case goes, 1 test goes |
| PR-6 | The harness as a submodule | C, R | 1 test and 2 cases go |
| PR-7 | Failed reads from `gh` | C | 2 cases go, 1 test goes |
| PR-8 | The local check and git failures | C, L | 1 test goes, 1 case goes (D6) |
| PR-9 | The command line: arguments, exit codes, unexpected exception | C, L | 2 cases go, 2 tests go |

#### `test_cleanup_worktree.py`

`finish_task.py` calls `cleanup_worktree.remove_worktree`; `settings.md` documents the
command line's message for a missing directory (D8).

| # | Group | Protects | Plan |
|---|---|---|---|
| CW-1 | Fixture `main_and_worktree`, `_run_main` | — | on the copied sample (above) |
| CW-2 | The command line: removal, branch kept, run from inside, missing directory | C, F | keep; the run from inside stays a process (D5) |
| CW-3 | The command line's refusals | C, R | `test_refuses_an_unrelated_clone` stays; 3 go |
| CW-4 | `remove_worktree`'s refusals | C, R | keep |
| CW-5 | The main worktree's fallback | F, C, L | 1 test goes (L) |
| CW-6 | `_registered_branch` (`/var` and `/private/var`) | F, C | keep |
| CW-7 | The leftover of a remove that failed half-way | F, R | 2 tests go |
| CW-8 | Defensive branches | C, L | the corrupt `.git` guards and the `rmtree` failure stay (D7); 3 tests and one block go (D6) |
| CW-9 | Remove failures; the directory already gone | C | keep |

#### `test_create_pr.py`

The agents run `create_pr.py --issue <N>` and parse `pr_number` and `url`; GitHub reads
the `Fixes #` line.

| # | Group | Protects | Plan |
|---|---|---|---|
| CP-1 | `_make_fake_run`, `_run_main`, `_expected_plain_body`, `_stories` (the tree that holds the stories; from HAR-30, merged during this task) | — | keep |
| CP-2 | The body: summary, `Fixes #`, story (`test_a_task_with_no_story_links_to_none`, from HAR-30: no story file, no story line), no `Refs`, flags | C, R, F | 1 test and 2 cases go; HAR-30's test stays, the one proof of a body without a story line |
| CP-3 | The lane note | C, F | keep |
| CP-4 | An unreadable issue stops before the push | C, F | 1 test goes |
| CP-5 | The PR's base | C | 3 tests and 1 case go (one by D6) |
| CP-6 | The worktree's paths | C, F | 1 case goes |

### Tests removed

Kept as planned; the implementer corrects a row that the code proves wrong, and adds a
row for any other removal. A row "fewer cases" names the cases that stay. A removed case is
named by its id on the base; a kept case by its id in the PR (cutting cases renumbers the
ids, and a test left with one case is no longer parametrized). A "still
proven by" in another module names a test that the later slices must not remove
without a new proof (their briefs say so).

#### `test_finish_task.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_the_after_merge_step_runs_in_main_with_the_worktree` | main's `verify.py --after-merge <work>` runs; only its last line reported | folded into `test_green_pr_is_merged_and_everything_follows` (gate calls, `AFTER_MERGE_LINE`), which gains `"a first line" not in message` |
| `test_the_render_and_the_step_run_on_the_main_checkouts_harness_interpreter` | both run on main's `.sph/venv/bin/python` | `FakeGh` refuses any other interpreter in every merge test; the green test (`.rendered`, gate calls) |
| `test_a_main_checkout_without_verify_runs_no_step` | no `verify.py` in main, no step | `test_the_main_checkout_whose_directory_became_a_submodule[another file]`, the real case of a missing script |
| `test_a_main_checkout_on_another_branch_is_left_alone` | main off the base: warning, no render, no step | folded into `test_a_merge_into_another_branch_closes_the_issue` (same branch of `_update_main`), which gains no `.rendered` and no gate call |
| `test_unreadable_issues_do_not_stop_the_clean_up` | unreadable issues stop nothing | `test_what_the_report_names_next_does_not_keep_the_session[False]` (same `refuse={"bulk"}`), which gains `status == "done"` |
| `test_the_report_lists_what_the_merge_unblocked` | the table, `/sph-setup-task --issue <N>` | folded into `test_what_the_report_names_next_does_not_keep_the_session[True]` (same issues) |
| `test_release_is_suggested_when_product_code_was_merged` (`files0-True`, `files1-True`, `files3-False`, `files4-False`, `files6-False`) | each path's class | `test_targets.py::test_a_release_ships_the_listed_paths_only`; the product's code with its tests and docs (`[files0-True]`) and the harness alone (`[files1-False]`) stay |
| `test_a_merge_of_the_harness_is_released_where_the_setting_ships_it` (`shipped1-False`) | unshipped harness, no hint | `test_release_is_suggested_when_product_code_was_merged[files1-False]`; `test_targets.py::test_a_setting_that_ships_the_harness_makes_it_product`; the shipped case stays, no longer parametrized |
| `test_what_merge_anyway_cannot_get_past` (`plain-draft`, `plain-conflict`, `plain-uncommitted`, `plain-unpushed`) | a blocker blocks | the kept cases, each run with `--merge-anyway` (`[draft]`, `[conflict]`, `[uncommitted]`, `[unpushed]`): the blocker check comes before the flag |
| `test_local_work_after_the_merge_is_a_question` (`unpushed`) | asks | the kept test, uncommitted work, no longer parametrized (same `holds_work` line); `test_pr_ready.py::test_merged_with_local_work_reports_both` |
| `test_discard_local_work_removes_the_worktree` | `--discard-local-work` after a merge | folded into `test_local_work_after_the_merge_is_a_question` (runs the answer, then `assert_cleaned`) |
| `test_bad_arguments_are_an_error_object` (`argv0`, `argv2`) | a usage error as a JSON error | the kept test, `--wait -1`, no longer parametrized (the same `_Parser.error`) |
| `test_a_worktree_that_cannot_be_removed_is_an_error` | `error`; the worktree stays | folded into `test_a_failed_worktree_removal_keeps_the_record_for_the_rerun` (same patch), which gains the message and `work.is_dir()` |
| `test_the_own_session_is_left_to_close_itself` (`merge`, `abandon`) | own session kept; `close_session` | `test_the_sessions_go_before_the_worktree_and_the_record_after_it[merge, abandon]`, which gains the two "not in message" asserts |
| `test_without_an_own_session_everything_is_removed` | an id that does not match is not own | `test_done_removes_the_task_sessions[merge]`; `launchers/test_sweep.py::test_is_current_session` |
| `test_a_session_already_gone_is_fine` | "No session matching" counts as removed | `launchers/test_claude_launcher.py::test_remove_session`; the `None` line of `test_done_removes_the_task_sessions` |
| `test_an_unusable_record_is_kept_with_a_warning` (the record of a phase without its fields) | kept, warning | the truncated record (the same branch); `launchers/test_sessions.py` |
| `test_a_done_finish_sweeps_the_sessions_left` (`merge`, `abandon`) | the sweep after `done` | folded into `test_the_sessions_go_before_the_worktree_and_the_record_after_it` (its ghost swept last) |
| `test_the_finish_never_sweeps_its_own_session` | the sweep skips the current session | `launchers/test_sweep.py::test_only_a_pipeline_session_whose_worktree_is_gone_is_removed[own session-False]` |
| `test_the_finish_never_sweeps_its_own_cleared_session` | the same after `/clear` | `…[own session after /clear-False]`; `test_a_cleared_session_is_still_the_own_one` stays (F) |
| `test_no_sweep_before_the_finish_is_done` (4) | no listing before `done` | folded into `test_an_unfinished_run_removes_no_session` (same 4 states), which asserts no `claude` call |
| `test_a_warning_keeps_the_session` (`abandon`) | a warning keeps the session | the kept test, the merge, no longer parametrized (the same `_close_command`) |
| `test_a_kept_worktree_without_an_own_session_says_nothing_of_it` | no "stays listed" line | folded into `test_done_removes_the_task_sessions[keep-worktree]` |
| `test_a_session_left_open_goes_with_the_next_sweep` | swept later | `test_a_warning_keeps_the_session`; `launchers/test_sweep.py::test_a_ghost_without_a_record_is_removed_and_creates_no_file` |
| `test_the_finish_reads_the_issue_with_the_main_checkouts_prefix` | the `ZZ` prefix read for real | `test_the_sessions_go_before_the_worktree_and_the_record_after_it[abandon]` (same `zz_env`, record `ZZ_7.json`) |
| `test_bad_settings_stop_the_finish_before_anything` (`settings.json-{"project_prefix": "7x"}`, `settings.local.json-…`) | `SettingsStop` | the kept test, `.sph/settings.json` not JSON, no longer parametrized (the same `SettingsStop` branch), whose in-process check stays; the invalid prefix in `test_project_settings.py` (`"7x"`); the local file in `test_project_prefix.py::test_every_script_stops_before_its_first_side_effect[finish_task.py-local-key]` |
| `test_a_bad_base_setting_stops_the_finish_before_anything` (3) | the base's `SettingsStop` | `test_project_prefix.py::test_every_base_reader_stops_before_its_first_side_effect[finish_task.py-*]` (the same three inputs) |
| `test_the_setting_is_protected` | a worktree on the setting's base refused | `test_a_worktree_that_is_not_on_a_task_branch_is_refused` (the case fails on `issue is None`); the protected clause goes to #23 (D6) |
| `test_a_failed_label_or_close_is_a_warning` (`issue edit-…`) | warning naming the command | `label list-…` (the same line); `test_task_base.py::test_set_label_reports_a_failure` |
| `test_the_main_checkouts_submodule_keeps_its_work` (`commit`, `another version`) | work left alone; another version moved | `edited`, `unreachable`; `test_harness_submodule.py::test_work_is_left_as_it_is[commit]`, `::test_another_published_commit_is_moved` |
| `test_the_main_checkout_whose_directory_became_a_submodule` (`unreachable`, `half filled`) | warning, "not rendered" | `another file` (same branch), `caches`; `test_harness_submodule.py::test_an_empty_directory_is_filled[True]` |
| `test_work_inside_the_submodule_blocks_the_merge` (`plain-edited file`, `plain-new file`, `plain-recorded commit`, `plain-stash`) | blocked | the kept cases, each run with `--merge-anyway` (`[edited file]`, `[new file]`, `[recorded commit]`, `[stash]`): the blocker check first |
| `test_work_inside_the_submodule_is_asked_before_the_removal` (`no PR-new file`, `merged-new file`, `no PR-stash`, `merged-stash`) | asked, then discarded | `…-edited file`, `…-recorded commit`; stashes in `test_work_inside_the_submodule_blocks_the_merge[stash]` and `test_harness_submodule.py::test_the_commits_made_inside_are_counted` |

#### `test_pr_ready.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_ready_when_local_head_is_behind_pr_head` | a HEAD behind the PR's is fine | `test_finish_task.py::test_a_merge_refused_for_a_new_commit_waits_for_its_ci`, `::test_the_wait_starts_again_for_a_new_commit_and_after_a_pause` |
| `test_failed_check_stops_at_once` (`fail`, `cancel`) | `failed` | the kept test, the bucket `weird`, no longer parametrized (the allow-list line); `test_conflict_comes_after_a_failed_check`; `test_finish_task.py::test_a_failed_check_blocks` |
| `test_pending_until_wait_elapses` | readings, the pending JSON | folded into `test_last_reading_at_wait_deadline` |
| `test_merge_state_not_clean_is_pending` (`UNSTABLE`, `UNKNOWN`, `BEHIND`) | pending | `BLOCKED` (the same line; they differ by wording, W); `SOMETHING_NEW` keeps the allow-list |
| `test_turns_ready_during_wait` | returns at the first non-pending reading | `test_finish_task.py::test_ci_that_finishes_during_the_wait_is_merged_in_the_same_run` |
| `test_pr_side_blockers` (`merged`) | `merged`, rc 2, checks not read | `test_merged_with_local_work_reports_both`; `closed`; `test_finish_task.py::test_an_already_merged_pr_is_cleaned_up_without_a_merge` |
| `test_modified_file_blocks` | `uncommitted` | `test_untracked_file_blocks` (the same porcelain line); `test_blockers_list_every_code` |
| `test_a_submodule_with_nothing_of_its_own_blocks_nothing` | a clean submodule is ready | `test_finish_task.py::test_a_task_that_leaves_the_submodule_alone_finishes_as_with_a_directory` |
| `test_an_unpublished_commit_of_the_submodule_blocks` (`False`) | blocks | `test_finish_task.py::test_work_inside_the_submodule_blocks_the_merge[recorded commit]`; the worktree behind its PR's head stays, no longer parametrized |
| `test_a_merged_pr_still_shows_the_commit_it_brought` (`True`) | a known merge commit still counts | `test_finish_task.py::test_work_inside_the_submodule_is_asked_before_the_removal[merged-recorded commit]`; the merge not fetched stays, no longer parametrized |
| `test_checks_unreadable_is_a_failed_read` (`empty`, `not-a-check`) | refused | `gh-error`, `not-a-list` (the same lines) |
| `test_transient_failure_is_retried` | retried | `test_gh_view_unreadable_is_error[exit-1]`; `test_late_failure_keeps_last_verdict` |
| `test_missing_head_is_fetched` | `git fetch origin <sha>` | `test_finish_task.py::test_a_merge_refused_for_a_new_commit_waits_for_its_ci` (the head pushed from another clone) |
| `test_ancestry_failure_is_a_failed_read` (`rev-list-garbage`) | a count that is no integer | D6, #23 |
| `test_bad_arguments_are_errors` (`bad-pr`, `missing-work-dir`) | refused | `zero-pr`, `missing-pr` (the same lines) |
| `test_exit_codes` | the `EXIT_CODES` table | each code through `main()`: rc 0 to 4 in the kept tests |
| `test_script_runs_as_a_command` | `__main__` prints JSON | `test_chain.py` runs `pr_ready.py` as a process |

#### `test_cleanup_worktree.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_refuses_a_subdirectory_of_a_linked_worktree` | refused | `test_remove_worktree_refuses_an_unregistered_path` (same input, same line) |
| `test_refuses_when_main_worktree_undeterminable` | refused | `test_remove_worktree_refuses_when_main_undeterminable`; the command line's error JSON by `test_refuses_an_unrelated_clone` |
| `test_plain_removal_refuses_the_main_checkout` | refused | `test_remove_worktree_refuses_the_main_checkout` |
| `test_abandoned_gitdir_rejects_a_missing_and_a_directory_dotgit` | missing or directory `.git` rejected | `test_remove_worktree_refuses_an_unregistered_path`, `test_refuses_an_unrelated_clone`; accepted by `test_leftover_dir_after_failed_remove_is_cleaned_on_retry` |
| `test_abandoned_gitdir_rejects_a_live_admin_dir` | rejected | `test_mvd_worktree_with_live_admin_dir_is_refused` (end to end) |
| `test_remove_worktree_resolves_main_via_fallback` | calls the fallback | L; `test_remove_worktree_refuses_when_main_undeterminable` |
| `test_git_common_dir_is_none_on_failure` | `None` | `test_utils.py::test_git_common_dir_is_none_for_a_missing_dir_or_outside_a_repo` (the same function) |
| `test_abandoned_gitdir_false_when_common_dir_is_none` | `False` | D6, #23 |
| `test_task_path_prune_exception_is_swallowed` | swallowed | D6, #23 |
| `test_abandoned_gitdir_rejects_missing_empty_and_relative_gitdir` (the relative block) | a relative foreign gitdir rejected | `test_absent_leftover_with_foreign_gitdir_is_refused` (the same line); the missing and empty blocks stay (D7), in the test renamed `test_abandoned_gitdir_rejects_missing_and_empty_gitdir` |

#### `test_create_pr.py`

| Test (cases removed) | Proved | Still proven by / why no longer |
|---|---|---|
| `test_risk_is_no_longer_a_flag` | `--risk` refused | argparse; `agents/test_prompts_match_code.py::test_implement_agents_pass_create_pr_only_the_flags_it_accepts` |
| `test_body_never_adds_refs` (`two-labels`, `with-scale-task`) | no `Refs` | the kept test, the labels `target:factory` and `scale:epic`, no longer parametrized (create_pr reads no `scale:*`) |
| `test_non_dict_issue_json_stops_before_the_push` (3) | stops before the push | `test_utils.py::test_read_issue_raises_on_an_unusable_answer[not-an-object]`; `test_issue_view_failure_stops_before_the_push` |
| `test_the_setting_is_the_base_of_an_unlabelled_task` | the setting is `--base` | `test_the_pr_goes_to_main_by_default` |
| `test_bad_base_labels_stop_before_the_push` (`labels1`) | refused | the kept test, two `base:` labels, no longer parametrized; `test_task_base.py::test_an_invalid_base_label_is_refused` |
| `test_no_issue_takes_the_setting` | a run without `--issue` | D6, #23: the agents always pass `--issue` |
| `test_a_bad_setting_stops_before_any_call` | exit 2, no call | `test_project_prefix.py::test_every_base_reader_stops_before_its_first_side_effect[create_pr.py-tracked-bad-value]` |
| `test_paths_that_cannot_be_used_stop_before_the_push` (`content0`) | stops | the kept test, an unusable `paths`, no longer parametrized (the same line); `test_project_settings.py::test_missing_paths_are_an_error` |

## Acceptance criteria

- **AC-1** — The story's "Classification" holds every group of the four modules, and
  every test function of the base belongs to one group. Verified by: manual check.
- **AC-2** — Every test or case the PR removes from the four modules has its row in
  "Tests removed", with what it proved and the test that still proves it or why it no
  longer needs to be; no row names as "still proven by" a test the PR removes. No test
  is removed but those the tables name. Verified by: manual check of the diff of
  `SPHarness/tests/` against the tables.
- **AC-3** — `make_sample` returns a copy of a template built once per run for its
  arguments; the finish's worlds and `test_pr_ready.py`'s states are built once per
  run and copied, all through the one copy function of `_sample.py`; the build is
  inside the first test that needs it, under the shared lock, renamed into place once
  complete; `test_review_ledger.py` uses the shared `_locked`, `_built` and run
  directory and has no copy of its own. Verified by: manual check of the fixtures.
- **AC-4** — A copied state is independent of its template: a state holding a linked
  worktree and the harness as a submodule, once copied, pushes from its worktree and
  from its harness clone into its own origins, and leaves the template's origins, its
  worktree's `.git` file and its `.git/worktrees/*/gitdir` unchanged. Verified by: the
  test `test_sample.py` gains for it.
- **AC-5** — The modules that use `make_sample` pass with xdist and without it:
  `python SPHarness/scripts/verify.py --quick` on the four modules and
  `test_sample.py`; `.sph/venv/bin/python -m pytest SPHarness/tests/test_finish_task.py
  -c SPHarness/pytest.ini --rootdir=. --confcutdir=SPHarness/tests -p no:xdist`, and
  the same with one node id alone; and the full run. Verified by: those commands, and
  CI.
- **AC-6** — No file changes but the four modules, `SPHarness/tests/_sample.py`,
  `_gitrepo.py`, `_fake_github.py`, `test_sample.py`, `test_review_ledger.py` (its two
  helpers and its `_states` directory only), `conftest.py` (the session fixture that
  names the run's directory), `SPHarness/docs/quality-gate.md` and
  `docs/stories/HAR-13.*`. Verified by: `git diff --stat origin/main...HEAD`.
- **AC-7** — `FakeGitHub` has no `stdins` record. Verified by: `grep -rn stdins
  SPHarness/tests` finds nothing.
- **AC-8** — `SPHarness/docs/quality-gate.md`, "The sample project", says that the
  sample is built once per run and copied for each test. Verified by: manual check.
- **AC-9** — The suite is green, and CI's measured run is at or above the 90 %
  tripwire. Verified by: CI.
- **AC-10** — The story's `Notes` give the full run's wall-clock time, before and
  after, measured as D11 says, with the conditions. Verified by: manual check.
- **AC-11** — #23 holds a comment with the entries of D6, one per script, as the PR
  made them; #14 holds a comment that lists the "still proven by" tests outside the
  chain's modules (D12). Verified by: `gh issue view 23 --comments` and
  `gh issue view 14 --comments`.

## Task breakdown

1. **Measure "before"** on the base, machine quiet (D11).
2. **The shared mechanism and the copied sample** (D3, D4). Files:
   `SPHarness/tests/_sample.py`, `_gitrepo.py` (its `Repo` over the copy),
   `test_review_ledger.py` (its helpers), `test_sample.py` (AC-3, AC-4).
3. **The finish's shared worlds and the cuts**. File:
   `SPHarness/tests/test_finish_task.py` (AC-2, AC-3).
4. **The cuts of the three other modules.** Files: `test_pr_ready.py`,
   `test_cleanup_worktree.py`, `test_create_pr.py` (AC-2).
5. **The fake's record** (D9). File: `SPHarness/tests/_fake_github.py` (AC-7).
6. **The page.** File: `SPHarness/docs/quality-gate.md` (AC-8).
7. **Keep the story true**, then **measure "after"** (AC-1, AC-2, AC-10).
8. **The comments on #23 and #14**, on the user's yes (D12): `gh issue comment 23
   --body-file <file>` and `gh issue comment 14 --body-file <file>` (AC-11).

## Out of scope

- Changing what the scripts do, the lines of #23 included.
- The modules of the later slices and of #14.

## Follow-ups

- #23, "Remove from the harness's scripts what no real use reaches": the entries of D6,
  one per script, posted as a comment (D12).
- #14, "Cut the rest of the harness's tests": the tests of the "still proven by"
  column in modules no slice of this chain owns (`test_targets.py`, `test_task_base.py`,
  `test_utils.py`, `test_project_settings.py`, `launchers/test_sessions.py`,
  `agents/test_prompts_match_code.py`), posted as a comment (D12).

## Risks

- A copy that still points at its template (an origin, a worktree link, the
  submodule's committed URL) lets one test write into the state of every other. AC-4
  proves the copy independent; AC-5 runs with and without xdist.
- A "still proven by" in a module of a later slice (`test_project_prefix.py`,
  `launchers/test_sweep.py`, `test_harness_submodule.py`…) could be cut there; the
  briefs name each such test. One in a module #14 owns could be cut there; the comment
  on #14 names them (D12).
- The measures are only as true as the machine is quiet: record the load average, and
  redo a run taken under load.

## Notes

The full run, measured as D11 says: `python SPHarness/scripts/verify.py --harness-tests`,
wall-clock (`/usr/bin/time -p`), one run each, on the same machine (10 xdist workers), no
other `pytest` or `verify.py` running, the one-minute load average below 3 at the start of
each.

| Tree | Load at start | Tests | pytest's time | Wall-clock |
|---|---|---|---|---|
| Before: the base, `dfc84a8` | 2.61 | 4,081 passed, 19 skipped | 275.2 s | 296.9 s |
| After: this branch, round 1's fixes | 2.36 | 3,983 passed, 19 skipped | 180.4 s | 212.8 s |

The full run takes 28 % less time (84 s); the measured coverage of `SPHarness/scripts`
stays at 99 %, above the 90 % tripwire.

## Notes for the implementer

- The template's key is its arguments' content (for instance a hash of
  `settings`, `files` and `empty` as JSON): two tests with the same arguments share it.
- The worktree links: a textual rewrite of the build's directory in the copied git
  metadata, or `git worktree repair <the copied worktree's path>` run from the copied
  main checkout — never `repair` without a path, which follows the stale link and
  rewrites the template's worktree (D4). A state built from another's copy records
  its own build directory; the copy rewrites each level's.
- The per-test timings measured while planning (loaded machine, relative only): the
  costliest calls are the submodule cases of FT-17, FT-18 and FT-19, 10 to 16 s each.
- `_sample.py` imports nothing but the standard library, pytest and the modules the small
  harness of `test_project_check_guard.py` copies with it (`_paths.py`); the helpers moved
  there from `test_review_ledger.py` keep their standard-library imports (D3).
- Doc drift: no page under `docs/product/` covers these files (`check_doc_drift.py
  --paths` on them prints nothing).

## Split

The issue's 12 named modules hold ~14,900 lines of tests; with the five other
git-heavy modules of the inventory (D2) the work holds four perimeters that each ship
alone, and one PR over all of them cannot be reviewed. The issue was opened as "Cut
the other harness tests that build git repositories and start processes".

Follow-ups handed over: none

| Slice | Issue | Delivers | Blocked by |
|---|---|---|---|
| 1 — Share the sample repository between tests, and cut the tests of the finish | #13 | the sample built once per run and copied; the finish's four modules cut | — |
| 2 — Cut the tests of the setup of a task | #34 | `test_setup_task.py`, `test_worktree_setup.py`, `test_context.py`, `test_change_set.py` cut | #13 |
| 3 — Cut the tests of the launcher and the sessions | #35 | `launchers/test_claude_launcher.py`, `launchers/test_sweep.py`, `launchers/test_next_step_cli.py` cut | slice 2 |
| 4 — Cut the tests of the installation, the gate and the release | #36 | `test_harness_submodule.py`, `test_check_project.py`, `test_harness_env.py`, `test_release.py`, `test_verify.py`, `test_project_prefix.py` cut | slice 3 |

### Brief of slice 2 — Cut the tests of the setup of a task

Labels: `kind:feature,target:product`

#### Why this exists

The harness's tests are cut to what users and projects rely on (principle 9 of
`docs/product/principles.md`; the rule of `SPHarness/docs/rules.md`, "Tests"; the
coverage floor a 90 % tripwire). Slice 1 of HAR-13 made the sample project
(`SPHarness/tests/_sample.py`, `make_sample`) built once per run and copied for each
test, and cut the tests of the finish. The tests of the setup of a task come next:
`test_setup_task.py` (2,616 lines, 206 cases), `test_worktree_setup.py` (78 cases, each
building a repository with `make_repo`, 6.9 % of the summed time in the inventory,
`docs/stories/HAR-6.inventory.md`), `test_context.py` and `test_change_set.py`.

#### Scope

- `SPHarness/tests/test_setup_task.py`, `test_worktree_setup.py`, `test_context.py`,
  `test_change_set.py`, and their own fixtures.
- First, in the story, the groups of these modules classified by what each protects:
  a contract of a script, a rule of the method, a past failure, a message's wording, a
  line of coverage.
- Cheaper fixtures: the shared states of slice 1 (a state built once per run, copied
  per test), in-process calls where a child process proves nothing more, fewer
  parametrized cases; tests merged or deleted under the rule.
- The story lists each removed group: what it proved, and where it is still proven or
  why it no longer needs to be. No contract of a script and no rule of the method
  loses its last test. A test that HAR-13's story names as "still proven by" is not
  removed without a new proof; in these modules there is none.
- A line no real use reaches loses its test and is added to #23, one entry per script;
  the guards against a hand-edited or corrupt state keep their tests.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests
  that covered lines and no real use, the maintainer is asked whether to lower it.
- The chain test (`SPHarness/tests/test_chain.py`) is kept. Out of scope: changing what
  the scripts do.

#### Done when

- The classification and the list of removed groups are in the story.
- The full run's time (`verify.py --harness-tests`), before and after, on the same
  quiet machine, is in the story.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.

### Brief of slice 3 — Cut the tests of the launcher and the sessions

Labels: `kind:feature,target:product`

#### Why this exists

The harness's tests are cut to what users and projects rely on (principle 9 of
`docs/product/principles.md`; the rule of `SPHarness/docs/rules.md`, "Tests"; the
coverage floor a 90 % tripwire). The sample project is built once per run and copied
(slice 1 of HAR-13). The tests of the launcher and the sessions build the sample and
start processes test after test: `launchers/test_claude_launcher.py` (2,483 lines,
135 cases), `launchers/test_sweep.py` (78 cases, 1.6 % of the summed time in the
inventory, `docs/stories/HAR-6.inventory.md`), `launchers/test_next_step_cli.py`
(27 cases, a process each).

#### Scope

- `SPHarness/tests/launchers/test_claude_launcher.py`, `launchers/test_sweep.py`,
  `launchers/test_next_step_cli.py`, and their fixtures (`launchers/conftest.py`).
- First, in the story, the groups of these modules classified by what each protects:
  a contract of a script, a rule of the method, a past failure, a message's wording, a
  line of coverage.
- Cheaper fixtures (the shared states of slice 1, in-process calls where a child
  process proves nothing more, fewer parametrized cases); tests merged or deleted
  under the rule.
- The story lists each removed group: what it proved, and where it is still proven or
  why it no longer needs to be. No contract of a script and no rule of the method
  loses its last test. A test that HAR-13's story or an earlier slice's (slice 2's)
  names as "still proven by" is not removed without a new proof. HAR-13's, in these
  modules: `launchers/test_sweep.py::test_is_current_session`,
  `launchers/test_sweep.py::test_only_a_pipeline_session_whose_worktree_is_gone_is_removed`
  (its cases `own session-False` and `own session after /clear-False`),
  `launchers/test_sweep.py::test_a_ghost_without_a_record_is_removed_and_creates_no_file`,
  `launchers/test_claude_launcher.py::test_remove_session` (a session already gone
  counts as removed).
- A line no real use reaches loses its test and is added to #23, one entry per script;
  the guards against a hand-edited or corrupt state keep their tests.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests
  that covered lines and no real use, the maintainer is asked whether to lower it.
- The chain test is kept. Out of scope: changing what the scripts do.

#### Done when

- The classification and the list of removed groups are in the story.
- The full run's time (`verify.py --harness-tests`), before and after, on the same
  quiet machine, is in the story.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.

### Brief of slice 4 — Cut the tests of the installation, the gate and the release

Labels: `kind:feature,target:product`

#### Why this exists

The harness's tests are cut to what users and projects rely on (principle 9 of
`docs/product/principles.md`; the rule of `SPHarness/docs/rules.md`, "Tests"; the
coverage floor a 90 % tripwire). The sample project is built once per run and copied
(slice 1 of HAR-13). The last git- and process-heavy modules are those of the
installation, the gate and the release: `test_harness_submodule.py` (5.5 % of the
summed time in the inventory, `docs/stories/HAR-6.inventory.md`, a submodule per
test), `test_check_project.py` (3.3 %, a synced project and processes per test),
`test_project_prefix.py` (a script as a process per case), `test_harness_env.py`,
`test_release.py`, `test_verify.py`.

#### Scope

- `SPHarness/tests/test_harness_submodule.py`, `test_check_project.py`,
  `test_harness_env.py`, `test_release.py`, `test_verify.py`, `test_project_prefix.py`,
  and their fixtures.
- First, in the story, the groups of these modules classified by what each protects:
  a contract of a script, a rule of the method, a past failure, a message's wording, a
  line of coverage.
- Cheaper fixtures (the shared states of slice 1, in-process calls where a child
  process proves nothing more, fewer parametrized cases); tests merged or deleted
  under the rule.
- The story lists each removed group: what it proved, and where it is still proven or
  why it no longer needs to be. No contract of a script and no rule of the method
  loses its last test. A test that an earlier slice's story names as "still proven by"
  is not removed without a new proof. HAR-13's, in these modules:
  `test_project_prefix.py::test_every_script_stops_before_its_first_side_effect`
  (its `finish_task.py-local-key` case), `test_project_prefix.py::test_every_base_reader_stops_before_its_first_side_effect`
  (its `finish_task.py-*` cases and `create_pr.py-tracked-bad-value`),
  `test_harness_submodule.py::test_work_is_left_as_it_is` (`commit`),
  `test_harness_submodule.py::test_another_published_commit_is_moved`,
  `test_harness_submodule.py::test_an_empty_directory_is_filled` (`True`),
  `test_harness_submodule.py::test_the_commits_made_inside_are_counted`. HAR-13 also
  relies on `test_project_prefix.py` running `cleanup_worktree.py` as a process: one
  such run stays.
- A line no real use reaches loses its test and is added to #23, one entry per script;
  the guards against a hand-edited or corrupt state keep their tests.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests
  that covered lines and no real use, the maintainer is asked whether to lower it.
- The chain test is kept. Out of scope: changing what the scripts do.

#### Done when

- The classification and the list of removed groups are in the story.
- The full run's time (`verify.py --harness-tests`), before and after, on the same
  quiet machine, is in the story.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.
