# HAR-3 — Try a change of the harness on a real project before its pull request

Issue: #3 · Lane: feature-factory

## Problem

A change to the harness is proven by its own tests and by the sample projects
they build. No real project that uses the harness is tried before the change is
merged and published. Whatever breaks there is found afterwards, in that project,
by someone who no longer has the harness task in front of them.

## Goal

From the worktree of a task in this repository, one command tries that
worktree's harness on the maintainer's real projects and says what fails. The
agent that changes the harness sees the failure and acts on it in the same task.
The trial tells two cases apart:

- **Case 1, a defect.** The change breaks something in the project that it should
  not break. The agent fixes the harness and tries again. Nothing in the project
  changes.
- **Case 2, a new demand.** The change asks something new of the projects. The
  task writes the project's adaptation as a patch, and the trial applies it, so
  that the changed harness and the adapted project are proven together. The story
  of the task declares the case and its upgrade note.

The command is this repository's own tool, outside `SPHarness/`. It is never
published, and a project that only uses the harness never needs it.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The command is `scripts/try_harness.py`, in this repository's `scripts/`, never in `SPHarness/`. | Only the harness's own repository needs it (issue). | A script of the harness: every project would receive it. |
| D2 | The sync step does what an upgrade does: `sync_project.py` writes in the throwaway copy, the files it rewrote are listed as a note, then `sync_project.py --check` runs. Only a sync that stops (exit 2) or still differs after the write is a failure. | A change to a file the harness generates calls for a re-sync in every project. That is the normal upgrade (`SPHarness/docs/install.md`, "Update"), not a defect or a new demand (user's answer at intake). | `--check` alone, as the issue said: every such change would fail every project. |
| D3 | Patches are files in the git-ignored local folder (`.trial/patches/` by convention), passed by path. The story describes the adaptation in generic words (the upgrade note), never the patch content. The trial's output is never copied into a tracked file, an issue, a commit or a PR. | A patch of a real project, and the trial's output, name that project. Principle 8 forbids that in this repository's history (user's answer at intake). | Patches anywhere, with no rule: one could end up committed. |
| D4 | The throwaway copy's harness environment (`.sph/venv`) is a link to the environment of the task tree that runs the command, not to the project's. (planner's call) | That environment is built from the requirements of the harness being tried, so a new requirement does not look like a project failure. | The project's own `.sph/venv`: it holds the requirements of the harness the project records. |
| D5 | When the project holds the harness as a submodule, the copied `SPHarness/` becomes a scratch git repository with one commit, and the throwaway copy stages it (`git add SPHarness`) without committing. That is what a task that moves the harness does. (planner's call) | `check_project.py` compares the submodule's files with the commit in the index. Plain files there would be reported in every submodule project as "not at the recorded commit". | Turning the submodule into a plain directory in the throwaway copy: the submodule checks would not run. |
| D6 | In the throwaway copy the trial runs the project's bricks (`verify.sh check`, then `verify.sh test-all`) and the harness's project checks: the tests of `SPHarness/tests` marked `project_check`, run as `verify.py --harness-tests` runs them in its second run. The rest of the harness's tests do not run there. (planner's call) | The project checks are the harness's tests that read the project (its terms, its names, its install, its links). Every project's CI runs them, so a change can pass here and fail there. The other harness tests need no project and already run in the task. | `verify.py --full`: in a project with a plain harness directory it reruns all the harness's tests for nothing. The bricks alone: a change that clashes with a project's `project_terms` would pass the trial and fail that project's CI. |
| D7 | The throwaway copy runs its own `scripts/project/worktree.sh` before the checks, with two arguments: the project's main checkout and the throwaway copy's absolute path, which is also its working directory. (planner's call) | The project's tests may need what that brick provides, as in a task's worktree. Running the throwaway copy's version lets a patch reach it. | Skipping the brick: tests that depend on it would fail for nothing. The main checkout's version: a patch to it would never be tried. |
| D8 | The local folder is `.trial/` in this repository's main checkout, found from any worktree through git's common directory. It holds the list `projects`, the patches under `patches/`, and one directory per running tree under `work/<running tree's directory name>/`. That directory holds the throwaway copies, a lock held for the whole run, and `last.log`, the log of that tree's last run. (planner's call; `last.log` kept by the user's choice, plan review round 1) | The list is one machine's, shared by every task worktree. The throwaway copy is gone after the run, and a 15-line tail can cut off the cause: the log holds the rest. Two tasks can run the trial at the same time without touching each other's copies or log. Leftovers of a killed run are found by the next run, from any tree, because their lock is free. | One folder per worktree: the list would have to be rewritten in each. A system temporary directory: a killed run's leftovers would never be found. One shared `work/` with no lock: a second run would remove a live run's copies. |
| D9 | The setup steps (`worktree`, `harness`, `patch`, `worktree.sh`) stop the project when they fail. The five checks (`sync`, `check_project`, `harness checks`, `check`, `tests`) all run, whatever the earlier ones gave. (planner's call) | Nothing can be checked in a copy that was not set up. Once it is, the agent needs every failure in one run. | Stopping at the first failure: one more run per failure. |
| D10 | This repository's gate runs the tool's tests: `verify.sh test` and `test-all` run `scripts/tests/`, `check` also lints `scripts/`, and `checks.yml` runs `test-all`. `test-impacted` runs all of `scripts/tests/` when the change set holds a path under `scripts/` or `SPHarness/`, or when the harness gives no change set; otherwise it runs nothing. (user's choice, plan review round 1) | Every change is proven by tests, through the gate only. The tool depends on the whole harness it runs, so a change to either can affect it. A commit that touches neither (a story, a page of `docs/`) does not pay for the samples (principle 4). | Always run them: every commit waits for them, docs-only ones too. Only when `scripts/` changed: a harness change that breaks the trial would pass the gate. |
| D11 | The rule about when to run the trial, and the case-2 declaration, go in `docs/project/rules.md` under "Tests". A case 2 is declared as one row of the story's `Decisions` that starts with `Case 2:` and holds the upgrade note. A story with no such row asks nothing new of the projects. (planner's call) | The trial is a proof of the change, and a `Decisions` row is what the alignment check shows the user. | A new heading in the story: the story's headings are the harness's, not the project's. A row for case 1 too: it would say nothing a missing row does not. |
| D12 | `--patch` needs exactly one project: either `--project`, or a list that names only one. (planner's call) | A patch is a diff of one project. | `--patch NAME=FILE`, repeatable: more surface for a case the rule does not need yet (trying every project before a release is out of scope). |
| D13 | The copy starts from `origin/<base>`, after a `git fetch origin <base>` in the project. When the fetch fails, the last fetched `origin/<base>` is used, with a note. That fetch, which only moves the project's remote-tracking ref, is the one thing the trial changes in the project's repository besides its own registered worktree. That worktree is detached (no branch is created in the project) and lives under this repository's `.trial/`, never in the project's worktrees directory. (user's choice, alignment check) | The base as published is what a merge of the upgrade would meet. The main checkout's local branch can lag behind or hold unpushed commits. Outside the project's worktrees directory and with no branch, the project's own pipeline (its setup, its finish, its sweep of sessions) never takes the copy for one of its tasks. | The local `<base>`: a different content would be tried. No fetch at all: an old remote-tracking ref would be tried. |
| D14 | A case-2 patch is written in a worktree of the project that the implementer adds detached at `origin/<base>` under `.trial/edit/`. The implementer writes the patch with `git diff` into `.trial/patches/` and then removes the worktree with `git worktree remove --force`. `docs/project/rules.md` gives this recipe; the command has no option for it. (planner's call) | The patch must apply on the base the trial uses. The project's main checkout must not change. | A `--keep` option of the command: the kept copy also holds the copied harness and the sync's writes, which the patch must not contain. |
| D15 | Whether a failure of the trial is a case 2 is the user's decision, asked only when it is open. A case 2 that the plan declared, and that the user accepted at the alignment check, is not asked again. A failure that is plainly a defect of the harness (case 1) is fixed without asking. When an unplanned failure may be a new demand on the projects, the implementer asks the user whether to fix the harness (case 1) or to ask the projects to adapt (case 2). It writes the `Case 2:` row, the upgrade note and the patch only after the user's yes. (user's choice, plan review round 1) | Asking every project to change is a real choice (principle 1). | The implementer decides alone. Only a case 2 the plan foresaw: a real new demand found late would have no way forward. |
| D16 | A trial that is due (D17) and did not run is visible before the merge. The implementer adds the line `Trial: not run — <why>` under the story's `Risks` and repeats it in its message just before "Finish the task?". (user's choice, alignment check) | The maintainer must know before merging that no real project was tried (principle 2). | Also in the PR body: the method's rule "Pull requests" forbids a rule that makes the PR body show a check. Also in the finish's report: a change of the harness, for a tool that exists only in this repository. |
| D17 | During a task, the trial runs before the PR only when the need came from a given project (on that one), when the task declares a case 2 (on each project it adapts, with its patch), or when the user asks. Every publication will run it on all the listed projects: a task of its own, outside this one. (user's choice, before the merge) | The user's rule: in a task, the trial answers a need known there; every project meets the change when it is published. | Before the PR of every task that changes how the harness behaves, as this story first said. |

## Contracts

### New

- **Command**:
  `python scripts/try_harness.py [--project PATH] [--patch FILE]`, run from a
  task worktree (or the main checkout) of this repository. Its `--help` says
  where the list is and its format.
  - No option: every project in `.trial/projects`.
  - `--project PATH`: only that project, whatever the list says.
  - `--patch FILE`: applied with `git apply` in the throwaway copy, after the
    harness copy. Refused (exit 2, nothing tried) unless exactly one project is
    tried, or when the file does not exist.
- **The list** `<main checkout>/.trial/projects`: UTF-8 text, one absolute path
  to a project's main checkout per line. Blank lines and lines starting with `#`
  are ignored. A project's name is the last component of its path. Two entries
  with the same name are refused (exit 2). A missing or empty list with no
  `--project` gives the line `no project to try: list them in <path>` and exit 2.
- **The steps**, in order, each under this exact name in the output:
  1. `worktree`: the base as D13 says (the `base_branch` of the project's
     `.sph/settings.json`, else the harness's default), then a detached
     `git worktree add` at `origin/<base>` under
     `.trial/work/<running tree>/<name>`. A listed path that is not a git
     checkout, or a project with no `origin/<base>`, gives
     `FAIL worktree — <reason>`.
  2. `harness`: `SPHarness/` replaced by a copy of the running tree's
     `SPHarness/`, without Python and tool caches, as in D5 for a submodule.
     `.sph/venv` linked as in D4.
  3. `patch`: only with `--patch`. Without it, no `patch` line is printed.
  4. `worktree.sh`: as in D7. `  ok   worktree.sh (none)` when the project has no
     such brick.
  5. `sync`: as in D2.
  6. `check_project`: `python SPHarness/scripts/check_project.py`.
  7. `harness checks`: the tests of `SPHarness/tests` marked `project_check`, as
     in D6, with the arguments that `verify.py` gives that run.
  8. `check`: the `verify.sh check` brick.
  9. `tests`: the `verify.sh test-all` brick.

  A step's verdict is `ok`, `FAIL` or `skipped` (the project stopped at an earlier
  setup step, D9). A brick's exit code reads as the bricks page says (0 ok,
  anything else `FAIL`).
- **Output** on stdout, for each project in order:
  - a line with the project's name;
  - one line per step, `  ok   <step>`, `  FAIL <step> — <exit code or reason>`,
    `  skipped <step>` or `  note: <text>`;
  - under a `FAIL`, the last 15 lines of that step's output, indented by 6 spaces;
  - after a failed step that a patch touched, the line
    `      the patch changes what this step reads: <paths>`;
  - a closing line, `<name>: ok` or `<name>: <n> failed`.

  The last line of the run is `trial: <n> of <m> projects passed — log: <path of
  last.log>`, where `m` counts every project tried, a `FAIL worktree` included.
  `last.log` holds the full output of every step of the run, and the running
  tree's next run overwrites it.
- **"The patch touched a step"**: the patch changes at least one path that the
  step reads, according to this table:

  | Step | Paths |
  |---|---|
  | `worktree.sh` | `scripts/project/worktree.sh` |
  | `sync` | `.claude/`, `.github/`, `.gitignore` |
  | `check_project` | `.sph/`, `docs/`, `AGENTS.md`, `CLAUDE.md`, `scripts/project/`, `.claude/`, `.github/`, `.gitignore`, `.gitmodules` |
  | `harness checks`, `check`, `tests` | any path |
- **Exit codes**: 0 every tried project passed. 1 a step failed in at least one
  project. 2 nothing could be tried (no project, a refused option, a `--project`
  path that is not a git checkout, or another run of the same tree holds its
  lock) and nothing failed. 130 on SIGINT, 143 on SIGTERM, 129 on SIGHUP.
- **What it leaves**: in each project, nothing but the fetch of D13. No commit,
  local branch, push, stash, change to the main checkout or registered worktree
  survives the run. That holds after a failure, an exception or one of the three
  signals: the step running at the time is stopped (its whole process group),
  then the throwaway copy is removed. Only its own registration is removed from
  the project's worktrees, never another's: no `git worktree prune`.
- **Leftovers**: at its start, a run looks at every tree directory under
  `.trial/work/` whose lock is free, and removes the throwaway copies left
  there (a run that was killed), each with its own registration in its project
  (found through the copy's `.git` file). It keeps the tree directory, its lock
  file and its `last.log`, and never touches a tree directory whose lock is
  held. A run creates its copies only once it holds its lock, so no sweep can
  remove a live run's copy.

### Changed

- `scripts/project/verify.sh`: `test <paths>` runs those paths with pytest on the
  harness's environment, leaving `SPHarness/tests` out even when given a directory
  that holds it. `test-impacted` and `test-all` run `scripts/tests/`. `check` also
  runs ruff (lint and format) and mypy on `scripts/`, with the settings of
  `SPHarness/ruff.toml` and `SPHarness/mypy.ini`. The exit codes and the "rerun"
  lines are unchanged.
- `scripts/project/verify.sh test-impacted`: runs `scripts/tests/` when the file
  named by `SPH_CHANGED_FILES` holds a path under `scripts/` or `SPHarness/`, or
  when the variables are absent; otherwise it runs nothing and exits 0.
- `.github/workflows/checks.yml`: one more step after "Ruff and mypy":
  `bash scripts/project/verify.sh test-all`.
- `.gitignore`: the project's part (above the harness's block) ignores `.trial/`.

## Design

`scripts/try_harness.py` uses the standard library only. It is started with any
Python at or above the harness's minimum. The running tree is the root of the
checkout that holds the script, and the main checkout is found as the harness
finds it (`project_settings.main_checkout_of`).

1. Take the lock of `.trial/work/<running tree>/` (`fcntl.flock`, not
   blocking: held → exit 2). Sweep the leftovers (Contracts).
2. For each project, in a `try`/`finally` that the signal handlers also reach:
   1. Run steps 1–4. The first failure marks the remaining steps `skipped` and
      goes to the cleanup.
   2. Run steps 5–9. Each step's output is captured, written to `last.log` and
      kept for the tail. Steps 5, 6 and 7 run on the throwaway copy's
      `.sph/venv/bin/python`. For steps 4, 8 and 9 the tool imports `bricks` from
      the running tree's `SPHarness/scripts`, which the copy holds unchanged,
      takes the brick from
      `bricks.find` and its environment from `bricks.environment`, and starts
      `bash <brick> <args>` itself, so that the brick runs in the project's own
      environment, without the harness's.
   3. Cleanup: read the copy's admin directory from the `gitdir:` line of its
      `.git` file, remove the copy's directory, then remove that admin directory
      under the project's git common directory. This also works with the nested
      repository of D5, where `git worktree remove` refuses.

Each step runs in a session of its own (`start_new_session`), so that a signal
stops the whole step, not only `bash`. The handlers kill the current group, run
the cleanup, and exit with 128 plus the signal number.

`check_project.py` reads the project's labels from GitHub (`gh`). In a real run
that is the project's own repository. In the tests, a fake `gh` comes first on
`PATH`.

## Acceptance criteria

- **AC-1**: A trial of a complete sample project, with the harness as a plain
  directory, prints every step `ok`, ends with `trial: 1 of 1 projects passed`,
  and exits 0. Afterwards the project's main checkout, local branches,
  `git stash list` and its origin are as before. Its registered worktrees are as
  before too, including a stale registration of another worktree whose directory
  is gone. `.trial/work/` holds no copy. Verified by:
  `scripts/tests/test_try_harness.py::test_a_passing_trial_leaves_nothing`
- **AC-2**: The same trial on a sample project that holds the harness as a
  submodule passes: `check_project` is `ok`, including the line about the
  recorded commit, and `harness checks` is `ok`. The project's recorded commit and
  `.gitmodules` are unchanged afterwards. Verified by:
  `scripts/tests/test_try_harness.py::test_a_passing_trial_with_the_harness_as_a_submodule`
- **AC-3** (case 1): A tried harness that breaks a step of a complete project (for
  example a brick started wrongly) gives `FAIL` on that step with the tail of its
  output, still runs the later checks, and exits 1. Verified by:
  `scripts/tests/test_try_harness.py::test_a_defect_of_the_harness_fails_its_step`
- **AC-4** (case 2): A tried harness that asks something new of the projects (for
  example a new required page) fails `check_project` without a patch. With the
  patch that adds what it asks, it passes and exits 0. When the patch is given but
  a check it touches fails, the output says that the patch changes what the step
  reads. Verified by:
  `scripts/tests/test_try_harness.py::test_a_new_demand_fails_without_its_patch_and_passes_with_it`
- **AC-5**: A patch that does not apply gives `FAIL patch`, every later step
  `skipped`, exit 1, and nothing left behind (as in AC-1). Verified by:
  `scripts/tests/test_try_harness.py::test_a_patch_that_does_not_apply`
- **AC-6**: SIGINT or SIGTERM sent while a step runs (a brick that waits) stops
  that step and its children, removes the throwaway copy, leaves nothing behind
  (as in AC-1), and exits 130 or 143. A leftover copy from a killed run is removed
  at the next start, with its registration. A run from another tree, while one
  is live, leaves the live run's copy and log as they were. Verified by:
  `scripts/tests/test_try_harness.py::test_an_interruption_leaves_nothing`,
  `::test_a_leftover_of_a_killed_run_is_removed` and
  `::test_a_live_run_is_left_alone`
- **AC-7**: With no list and no `--project`, the command prints
  `no project to try: …`, tries nothing and exits 2. `--patch` with two listed
  projects, or with a missing file, exits 2 and tries nothing. A listed path that
  is not a git checkout, beside a good one, gives `FAIL worktree`, is counted in
  the last line, and the good one is still tried. Verified by:
  `scripts/tests/test_try_harness.py::test_nothing_to_try`,
  `::test_a_patch_needs_one_project` and `::test_a_stale_entry_of_the_list`
- **AC-8**: A change of an original that `sync_project.py` installs (for example a
  slash command) is not a failure: `sync` is `ok`, with a `note:` that names the
  rewritten file. Verified by:
  `scripts/tests/test_try_harness.py::test_a_resync_is_a_note`
- **AC-9**: No test uses the network or a real project. The samples are built in
  a temporary directory, with local origins and a fake `gh`. Verified by: code
  review of `scripts/tests/`.
- **AC-10**: This repository's gate runs these tests and lints `scripts/`:
  `python SPHarness/scripts/verify.py --commit` runs `scripts/tests/` through
  `verify.sh test-impacted` when the change set touches `scripts/` or
  `SPHarness/`, and runs none of them for a change set of `docs/` alone;
  `checks.yml` runs `verify.sh test-all`. Verified by:
  `python SPHarness/scripts/verify.py --quick scripts/tests` passes;
  `SPH_BASE=HEAD SPH_CHANGED_FILES=<a file listing docs/x.md> bash scripts/project/verify.sh test-impacted`
  runs no test, and with `scripts/try_harness.py` in the file it runs them;
  `bash scripts/project/verify.sh check` passes and its ruff and mypy commands
  name `scripts`; the PR's CI shows the new step.
- **AC-11**: `docs/project/rules.md` says, under "Tests":
  - when the implementer runs `python scripts/try_harness.py` before the PR, as
    D17 says (the need came from a given project, the task declares a case 2, or
    the user asks), and that it reports the result to the user; every
    publication runs it on all the listed projects, which a task of its own adds;
  - where the list is (`.trial/projects` in the main checkout) and its format;
    when a trial that is due cannot run (no list on the machine), the implementer
    says so and goes on, and the skipped trial is made visible as D16 says;
  - a case 2 is declared in the plan, as a `Decisions` row that starts with
    `Case 2:` and holds the upgrade note in generic words; a story with no such
    row asks nothing new of the projects;
  - a case 2 the plan declared and the user accepted is not asked again; a
    failure that is plainly a defect of the harness is fixed without asking;
    when an unplanned failure may be a new demand on the projects, the
    implementer asks the user whether it is a case 1 or a case 2, and writes the
    `Case 2:` row only after the user's yes (D15);
  - how a case-2 patch is written (D14). It lives in `.trial/patches/`, and
    neither the patch nor the trial's output is ever copied into a tracked file,
    an issue, a commit or a PR.

  Its "The quality gate" part says what `verify.sh` now runs, and that CI runs the
  tests. Verified by: reading the page in the PR.

## Task breakdown

1. `scripts/tests/test_try_harness.py` and its helpers: the sample projects
   (complete, plain or submodule), the tried-harness variants, the fake `gh`, the
   tests of AC-1 to AC-8. Write them first, red.
2. `scripts/try_harness.py`: the command, as in Contracts and Design.
3. `scripts/project/verify.sh`: the test verbs and `check` on `scripts/`
   (AC-10).
4. `.github/workflows/checks.yml`: the `test-all` step (AC-10).
5. `.gitignore`: `.trial/`.
6. `docs/project/rules.md`: "Tests" and "The quality gate" (AC-11).

## Out of scope

- Running the trial in CI: CI does not have the maintainer's projects.
- Running it on every project before a publication: a later task, once this
  command exists.
- Opening an issue in each project that a case 2 touches, after a publication: a
  later task.
- The harness's page of upgrade notes, and the checks a case 2 adds to
  `check_project.py`: they come with the first real case 2.
- Changing the harness itself (`SPHarness/`).

## Risks

- **Test time.** Each test builds git repositories and runs `check_project.py`,
  which renders the agents. `test-impacted` runs them all on every commit of this
  repository. Keep the samples minimal and let pytest-xdist share the load.
- **A real project's tests can be slow or need a service.** The trial runs them
  as the project's `verify.sh test-all` does. A failure caused by the machine,
  not the harness, is still reported. Reading it is the agent's job, with the
  user.

## Notes for the implementer

- The samples can reuse `SPHarness/tests/_sample.py` (`make_sample`,
  `make_submodule`, `SAMPLE_BRICKS`) and the way `SPHarness/tests/test_check_project.py`
  builds a complete project. Check that the test run's `--confcutdir` lets these
  imports work from `scripts/tests/`.
- The tests need a "task tree" whose `SPHarness/` is the tried harness: copy the
  script and the harness into a temporary directory and change the copy for
  cases 1 and 2. Do not add a test-only option to the command.

## Follow-ups

### Found during implementation

- D-1 — main_checkout_of gives the git directory in a separate-git-dir layout —
  `SPHarness/scripts/project_settings.py` `main_checkout_of` takes the first
  `worktree` line of `git worktree list --porcelain`, and says that it holds in a
  `--separate-git-dir` layout; there git names the git directory itself
  (`<repo>.git`), not the checkout, so the setup, the finish and the trial would
  look for the main checkout's files there. Free.
