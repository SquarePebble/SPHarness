# HAR-6 — The measured inventory of the harness's tests

The cost of the harness's tests, module by module, measured before and after slice 1
of [HAR-6](HAR-6.story.md). It says what each module costs, not what its tests
protect: each cut slice classifies its own modules before it cuts them (D10 of the
story).

## The conditions

- **Machine**: Mac17,4, Apple M5, 10 cores; macOS. Local runs, not CI's.
- **Before**: 2026-12-18. The full run started at 07:43:11, with a load average of
  2.72 (1 min); the timing run started at 07:53:20, at 2.79. The harness under test
  is the one of `origin/main` at `6333191`. The full run was taken at `4bd354b`, just
  before HAR-3 landed. The merge `012ffc5` changed nothing under `SPHarness/` or
  `.github/`, so the harness under test is the same.
- **After**: 2026-12-18. The full run started at 08:04:51, with a load
  average of 2.66 (1 min); the timing run started at 08:09:31, at
  9.35, the trailing average of the full run that had just ended, with no other process running. The harness under test is the one of this slice's branch,
  with every change of the slice.
- **No other run**: before each run, the wait went on until the 1-minute load
  average was below 3 and `pgrep -f 'pytest|verify.py'` found nothing. During the run,
  a watcher logged every `pytest` or `verify.py` process that was not a child of the
  measurement. It logged none for any of the four runs. An earlier "before" run,
  5:57, overlapped another task's test run for its last 100 seconds and was
  discarded.
- The load average during a run is the run's own (10 workers): it is not a sign of
  another load.

## The full run

`python SPHarness/scripts/verify.py --harness-tests`, wall-clock (D6): its two runs,
the measured one in a copy of `SPHarness/` alone and the project checks in the tree.

| | Wall-clock | pytest's time, measured run | Tests | Coverage of `SPHarness/scripts` |
|---|---:|---:|---:|---:|
| Before | **4:40** (279.7 s) | 276.6 s | 4,299 passed, 19 skipped (the project checks) | 98.72 % (floor 98.63 %) |
| After | **4:40** (279.9 s) | 276.0 s | 4,300 passed, 19 skipped (the project checks) | 98.72 % (floor 90.00 %) |

The project checks' run, in the tree, takes about 2 s of each.

The slice changes no test's cost: the one test case it changed passes instead of
failing, and the test it adds reads the rendered agents. The two runs give the same
time; the gap between them is the measure's noise. The timing run "after" summed
2,782 s over 4,319 tests, for 303 s of pytest's time, against 2,660 s and 313 s before:
a 5 % spread on unchanged tests, which bounds what one measure can tell.


## Per module

From the timing run "before" (D7). The columns:

- **Tests**: the tests collected, each parametrized case counted.
- **Time**: the sum of its tests' durations, setup, call and teardown included, from
  the junit XML. With `-n auto`, these sums exceed the wall-clock time. All modules
  together come to 2,660 s summed, for a run of 313 s.
- **Share**: the module's part of that sum.
- **Git**: the tests that start `git` themselves, then the `git` commands they start
  and how many of those make a repository (`git init` or `git clone`).
- **Other processes**: the tests that start another program themselves (a script, a
  shell, `claude`'s stand-in), then how many processes. Only the test process's own
  children are counted: what a script started as a child runs in turn is not seen.
  A test that starts a script whose own git work matters shows that script here, not
  its git work.
- ¹ A `project_check` module: skipped in the copy, so it was timed in the tree's
  second run, without coverage, as `verify.py` runs it.

| Module | Tests | Time (s) | Share | Tests running git (git commands; repositories made) | Tests starting other processes (count) |
|---|---:|---:|---:|---|---|
| `test_review_ledger.py` | 631 | 1113.5 | 41.9 % | 620 (27676; 636) | 1 (1) |
| `test_finish_task.py` | 168 | 508.9 | 19.1 % | 168 (6872; 413) | 114 (279) |
| `test_worktree_setup.py` | 78 | 184.7 | 6.9 % | 78 (939; 194) | 77 (138) |
| `test_chain.py` | 7 | 161.3 | 6.1 % | 7 (226; 27) | 7 (129) |
| `test_harness_submodule.py` | 52 | 147.3 | 5.5 % | 52 (1543; 216) | 6 (6) |
| `test_check_project.py` | 68 | 87.5 | 3.3 % | 68 (1148; 144) | 67 (526) |
| `test_pr_ready.py` | 63 | 85.9 | 3.2 % | 62 (1173; 137) | 1 (1) |
| `launchers/test_sweep.py` | 78 | 43.0 | 1.6 % | 53 (393; 104) | 51 (74) |
| `test_project_prefix.py` | 50 | 38.2 | 1.4 % | 45 (484; 45) | 45 (45) |
| `launchers/test_claude_launcher.py` | 135 | 36.3 | 1.4 % | 69 (479; 136) | — |
| `test_release.py` | 40 | 28.0 | 1.1 % | 23 (295; 29) | 14 (14) |
| `test_render_agents.py` | 151 | 27.6 | 1.0 % | 113 (371; 10) | 1 (1) |
| `agents/test_planner_variants.py` | 139 | 20.4 | 0.8 % | 139 (278; 0) | — |
| `launchers/test_next_step_cli.py` | 27 | 19.8 | 0.7 % | 21 (99; 24) | 18 (18) |
| `test_change_set.py` | 141 | 16.4 | 0.6 % | 34 (392; 23) | 1 (2) |
| `test_setup_task.py` | 206 | 16.1 | 0.6 % | 79 (130; 6) | 38 (46) |
| `test_harness_env.py` | 55 | 16.1 | 0.6 % | 19 (125; 33) | 10 (15) |
| `test_verify.py` | 142 | 13.1 | 0.5 % | 60 (129; 6) | 41 (67) |
| `test_harness_select.py` | 72 | 12.8 | 0.5 % | — | — |
| `test_sample.py` | 14 | 12.2 | 0.5 % | 12 (109; 28) | — |
| `test_bricks.py` | 16 | 10.1 | 0.4 % | 4 (36; 8) | 8 (13) |
| `agents/test_principles.py` | 72 | 8.7 | 0.3 % | 56 (112; 0) | — |
| `test_cleanup_worktree.py` | 29 | 8.2 | 0.3 % | 28 (161; 29) | 1 (1) |
| `test_session_guard.py` | 43 | 6.7 | 0.3 % | 42 (137; 43) | 1 (1) |
| `test_project_check_guard.py` | 51 | 4.6 | 0.2 % | — | 2 (2) |
| `test_task_base.py` | 62 | 4.2 | 0.2 % | 25 (56; 6) | — |
| `test_project_settings.py` | 247 | 3.6 | 0.1 % | 34 (67; 7) | — |
| `test_task_names.py` | 224 | 3.5 | 0.1 % | 19 (42; 18) | 2 (2) |
| `test_sweep_sessions.py` | 6 | 2.1 | 0.1 % | 6 (13; 5) | 5 (5) |
| `test_no_real_sessions.py` | 3 | 1.9 | 0.1 % | 1 (6; 2) | 3 (5) |
| `test_no_past_task.py` | 129 | 1.7 | 0.1 % | — | — |
| `test_check_doc_drift.py` | 77 | 1.5 | 0.1 % | 28 (35; 8) | — |
| `test_create_pr.py` | 25 | 1.5 | 0.1 % | 24 (35; 3) | — |
| `launchers/test_next_step_unit.py` | 10 | 1.5 | 0.1 % | 10 (36; 6) | 1 (1) |
| `test_render_agents_project.py` ¹ | 11 | 1.4 | 0.1 % | 10 (20; 0) | — |
| `test_harness_run.py` | 3 | 1.2 | 0.0 % | — | 3 (3) |
| `test_sync_project.py` | 50 | 1.1 | 0.0 % | — | — |
| `agents/test_claude_settings.py` | 26 | 0.9 | 0.0 % | — | 5 (15) |
| `test_lane_check.py` | 24 | 0.9 | 0.0 % | 2 (9; 3) | — |
| `launchers/test_sessions.py` | 48 | 0.6 | 0.0 % | 5 (12; 4) | — |
| `test_split_task.py` | 121 | 0.6 | 0.0 % | — | — |
| `test_verify_project.py` ¹ | 2 | 0.5 | 0.0 % | — | — |
| `test_targets.py` | 155 | 0.4 | 0.0 % | — | — |
| `test_utils.py` | 20 | 0.4 | 0.0 % | 2 (4; 1) | 1 (1) |
| `agents/test_prompts_match_code.py` | 35 | 0.2 | 0.0 % | — | — |
| `test_project_traces.py` | 54 | 0.2 | 0.0 % | — | — |
| `test_installation_project.py` ¹ | 1 | 0.2 | 0.0 % | 1 (7; 0) | 1 (3) |
| `agents/test_question_rule.py` | 18 | 0.2 | 0.0 % | 1 (2; 0) | — |
| `test_task_names_project.py` ¹ | 2 | 0.2 | 0.0 % | — | — |
| `agents/test_agent_tools.py` | 11 | 0.2 | 0.0 % | 1 (2; 0) | — |
| `test_issue_links.py` | 83 | 0.2 | 0.0 % | — | — |
| `docs/test_doc_links_resolve.py` | 29 | 0.2 | 0.0 % | — | — |
| `test_context.py` | 32 | 0.2 | 0.0 % | 1 (2; 1) | — |
| `test_base_branch_guard.py` | 24 | 0.2 | 0.0 % | — | — |
| `test_what_next.py` | 31 | 0.1 | 0.0 % | — | — |
| `test_project_traces_project.py` ¹ | 1 | 0.1 | 0.0 % | — | — |
| `agents/test_waiting_rule.py` | 40 | 0.1 | 0.0 % | — | — |
| `test_models.py` | 44 | 0.1 | 0.0 % | — | — |
| `launchers/test_phase_mapping.py` | 29 | 0.1 | 0.0 % | — | — |
| `test_create_issue.py` | 20 | 0.1 | 0.0 % | — | — |
| `agents/test_finding_rule.py` | 11 | 0.1 | 0.0 % | — | — |
| `test_working_directory.py` | 4 | 0.0 | 0.0 % | 1 (1; 0) | — |
| `agents/test_id_rule.py` | 12 | 0.0 | 0.0 % | — | — |
| `agents/test_rule_files.py` | 4 | 0.0 | 0.0 % | — | — |
| `test_fetch_issue.py` | 13 | 0.0 | 0.0 % | — | — |
| `test_github_workflows.py` | 11 | 0.0 | 0.0 % | — | — |
| `test_sph_utils.py` | 10 | 0.0 | 0.0 % | — | — |
| `docs/test_doc_links_resolve_project.py` ¹ | 1 | 0.0 | 0.0 % | — | — |
| `test_issue_templates.py` | 3 | 0.0 | 0.0 % | — | — |
| `test_gitignore_claude_local_settings.py` | 12 | 0.0 | 0.0 % | — | — |
| `docs/test_agent_dir_links.py` ¹ | 1 | 0.0 | 0.0 % | — | — |
| `docs/test_on_demand_docs.py` | 4 | 0.0 | 0.0 % | — | — |
| `agents/test_slash_commands.py` | 3 | 0.0 | 0.0 % | — | — |
| `test_gate_helpers.py` | 4 | 0.0 | 0.0 % | — | — |

Total: 4318 tests, 2660.1 s summed; 74 modules.

## The costly fixtures

### The ten slowest setups

From `--durations=0`, before. The setup of a test is the time its fixtures take to
build.

| Setup (s) | Test | Fixtures that build | What they build |
|---:|---|---|---|
| 7.45 | `test_chain.py::test_a_task_that_moves_the_harness_goes_from_setup_to_finish` | `installed`, `fake_claude` | the sample project with a copy of the harness's scripts, docs and install files, made a submodule with its own origin, then installed as `install.md` says (`check_project.py`, the sync, the labels) |
| 6.73 | `test_chain.py::test_two_worktrees_run_the_version_that_each_branch_records` | `installed`, `fake_claude` | the same |
| 6.71 | `test_chain.py::test_a_setup_whose_harness_cannot_be_reached_says_it` | `installed`, `fake_claude` | the same |
| 4.04 | `test_finish_task.py::test_work_inside_the_submodule_is_asked_before_the_removal[merged-edited file]` | `sub_env` | `make_world(submodule=True)`: the sample (origin and main checkout), its `SPHarness/` made a submodule with its own origin, a task worktree, the fake GitHub |
| 3.87 | `test_finish_task.py::test_a_task_that_leaves_the_submodule_alone_finishes_as_with_a_directory` | `sub_env` | the same |
| 3.68 | `test_finish_task.py::test_work_inside_the_submodule_is_asked_before_the_removal[merged-recorded commit]` | `sub_env` | the same |
| 3.65 | `test_finish_task.py::test_work_inside_the_submodule_is_asked_before_the_removal[merged-stash]` | `sub_env` | the same |
| 3.61 | `test_finish_task.py::test_a_commit_pushed_from_another_clone_blocks_nothing` | `sub_env` | the same |
| 3.50 | `test_finish_task.py::test_work_inside_the_submodule_is_asked_before_the_removal[merged-new file]` | `sub_env` | the same |
| 3.17 | `test_finish_task.py::test_the_merged_version_reaches_the_main_checkout_before_the_render` | `sub_env` | the same |

### The fixtures that cost most in all

The setup time of the tests that use a fixture, summed. A test that uses several
fixtures counts for each of them, so the sums overlap.

| Fixture | Module | Tests | Setup summed (s) | Per test (s) | What it builds |
|---|---|---:|---:|---:|---|
| `led` (over `_repo`) | `test_review_ledger.py` | 616 | 204.2 | 0.33 | a git repository per test (`git init`, an identity, one commit) and the ledger helper over it |
| `env` | `test_finish_task.py` | 96 | 94.8 | 0.99 | `make_world`: the sample's origin and main checkout, a task worktree, the stubs of the gate and the render, the fake GitHub |
| `sub_env` | `test_finish_task.py` | 30 | 80.7 | 2.69 | the same, its `SPHarness/` a submodule with its own origin |
| `plain`, `harness` | `test_harness_submodule.py` | 50 | 76.0 | 1.52 | the sample (`make_sample`); `harness` also makes its `SPHarness/` a submodule (`make_submodule`) |
| `repo` | `test_worktree_setup.py` | 78 | 63.9 | 0.82 | `make_repo`: the sample, plus the setup script and untracked seed files |
| `repo`, `env` | `test_pr_ready.py` | 62 | 63.4 | 1.02 | the sample, on a task branch pushed to its origin; the fake GitHub and clock |
| `project` | `test_check_project.py` | 68 | 44.2 | 0.65 | the sample with its bricks and entry files, synced (`sync_project.py`) |
| `in_sample` | `launchers/test_claude_launcher.py` | 67 | 33.0 | 0.49 | the sample, the test running in its main checkout |
| `sample`, `main` | `launchers/test_sweep.py` | 52 | 26.5 | 0.51 | the sample (`conftest.py`) |
| `installed` | `test_chain.py` | 3 | 20.9 | 6.96 | see above |
| `synced`, `based` | `test_review_ledger.py` | 17, 14 | 22.3, 20.5 | 1.31, 1.47 | over `led`: an origin, the branch pushed, then a base branch |

`make_sample` (`SPHarness/tests/_sample.py`) is under most of them: a bare origin,
its clone, one commit pushed, each time.

## The commands

The four runs, from the root of the tree, on the harness's environment
(`.sph/venv/bin/python`), with nothing else running on the machine (D3).

1. The full run, timed:

   ```bash
   time python SPHarness/scripts/verify.py --harness-tests
   ```

2. The timing run, as `verify.py`'s measured run makes it (D7): in a copy of
   `SPHarness/` alone, made as `gate_helpers.copy_harness` makes it, plus the junit
   XML and every duration:

   ```bash
   copy=$(mktemp -d)
   .sph/venv/bin/python -c "import shutil, sys; shutil.copytree(sys.argv[1], sys.argv[2], symlinks=True, ignore=shutil.ignore_patterns('__pycache__', '.pytest_cache', '.git'))" SPHarness "$copy/SPHarness"
   cd "$copy" && "$OLDPWD/.sph/venv/bin/python" -m pytest SPHarness/tests -c SPHarness/pytest.ini --rootdir=. \
       --confcutdir=SPHarness/tests -n auto --cov=SPHarness/scripts --cov-config=SPHarness/scripts/coverage.ini \
       --junitxml=/tmp/alone.xml --durations=0 --durations-min=0 > /tmp/alone.log
   ```

3. The project checks, in the tree, without coverage, as `verify.py`'s second run
   makes it:

   ```bash
   .sph/venv/bin/python -m pytest SPHarness/tests -c SPHarness/pytest.ini --confcutdir=SPHarness/tests -n auto \
       -m project_check --junitxml=/tmp/pc.xml --durations=0 --durations-min=0 > /tmp/pc.log
   ```

4. The fixtures of each test, for the costly fixtures (collection only):
   a plugin given with `-p` writes `item.fixturenames` of every collected item at
   `pytest_collection_finish`.

The git and process counts come from a plugin given with `-p` to runs 2 and 3. It
wraps `subprocess.Popen._execute_child` and counts, per test (setup included), the
processes started: `git` apart, `git init` and `git clone` apart again. Its overhead
is a counter per process.

The per-module sums group the junit `testcase` entries by the module file that their
`classname` names. The setups are the `setup` lines of `--durations`.
