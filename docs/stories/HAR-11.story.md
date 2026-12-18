# HAR-11 — One heavy test run at a time on a machine

Slice 2 of HAR-6 (its story, section `Split`).

## Problem

Every run of the harness's tests starts pytest with `-n auto`, one worker per core,
whatever else runs on the machine; a project's own test brick usually does the same.
Three tasks running their pre-commit checks at once took more than 14 minutes; four
restarted the maintainer's machine. Nothing makes two heavy runs take turns.

## Goal

The heavy runs of `verify.py` take turns on a machine: one lock per machine, taken at
the first test of the run and held to its verdict. A run that must wait says so in one
line and starts when the lock is free; a killed run frees it; `--quick` and the checks
before the tests never wait. The agents' pre-commit run survives the wait.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The lock covers every test run of a heavy mode, the project's test verbs (`test-impacted`, `test-all`) and the harness's tests alike. It is taken once, just before the run's first test, and held to its verdict; the checks before the tests (lane check, doc drift, `check`, ruff, mypy) never wait (the user, intake). A pre-commit run whose project and harness tests run nothing may still wait behind another run: the harness cannot tell beforehand whether a project's `test-impacted` runs anything (the user, after round 1, R1-16). Principle accepted: It is pleasant to use. | A project's own suite is as heavy as the harness's: two projects testing at once overload the machine too. One acquisition keeps a run from losing its turn between its two test parts. A failing check is known in seconds, without waiting. | The harness's tests alone; the lock from the start of the run. |
| D2 | The lock file is `~/.cache/sph/verify.lock`, its directory made when missing; the environment variable `SPH_VERIFY_LOCK`, set and not empty, replaces the path (the user, intake). | Outside every repository and worktree, the same for every project on the machine; one per user account, which is one per machine on a developer's computer. | The system's temporary directory: on Linux a `/tmp` shared by every account, where one account's file can block or refuse another's. |
| D3 | The agents' pre-commit run stays a foreground command, given a time limit of one hour (3 600 000 ms); the settings the harness writes raise Claude Code's ceiling for a command, `BASH_MAX_TIMEOUT_MS`, to that hour — the same setting as HAR-16 (#16, its PR #19): whichever of the two lands first adds it, the other reuses it (the user, intake). | The session shows as working all along, on the phone too (principle 7, the waiting rule of `SPHarness/docs/rules.md`); a run queued behind others is not killed by the default limit. | The run in the background: the session looks idle while it waits and runs. |
| D4 | The lock is the operating system's file lock (`fcntl.flock`, exclusive), as `launchers/sessions.py` already takes one (planner's call). | The kernel releases it when its holder ends, a crash or a kill included: no stale lock, no cleanup. Standard library: `verify.py` runs on a bare interpreter in CI. | A pid file (stale after a kill); the `filelock` package (a dependency for what the standard library does). |
| D5 | A run never waits for a lock that one of its ancestors holds: the holder sets `SPH_VERIFY_LOCK_HELD` to the lock's path in its environment, which its children inherit; a run whose `SPH_VERIFY_LOCK_HELD` equals its own lock path takes no lock and does not wait (planner's call). | A child of a holder (a test that starts `verify.py`, a project's test that does) would otherwise wait forever for its parent. Comparing the path keeps a child that uses another lock file locking normally. | Walking the parent processes. |
| D6 | The harness's tests never touch the machine's lock: an autouse fixture of `SPHarness/tests/conftest.py` sets `SPH_VERIFY_LOCK` to a temporary file and unsets `SPH_VERIFY_LOCK_HELD`, as it does for `SPH_SESSIONS_DIR` (planner's call). | Through the environment, so a `verify.py` a test starts inherits it; a lock file per test, so tests in parallel never wait for each other. | A test-only flag of `verify.py`. |
| D7 | The holder writes into the lock file who it is — its pid, its mode and its tree — and the waiting line names it (the user, after round 1, R1-3). | The user sees what the run waits for (principle 5), and can tell a long wait from a stuck one. | A bare "waiting" line. |
| D8 | A lock file that cannot be opened or locked (a home that cannot be written) does not stop the run: a warning line, then the run goes on without the lock; the same warning is repeated just before the run's last line, so it is not lost above the tests' output (the user, after round 1, R1-4, R1-17). | The lock spares the machine; it guards no result. Refusing would block every commit on such a machine; a warning only at the start hides in a long output (principle 2). | Exit 2, the run not made; the warning at the start only. |
| D9 | The lock lives in a module of its own, `SPHarness/scripts/verify_lock.py`, which `verify.py` uses (planner's call). | It is tested alone, and `verify.py` already holds 600 lines. | Inside `verify.py`. |
| D10 | `XDG_CACHE_HOME` is not read: the path is `~/.cache/sph/verify.lock` or `SPH_VERIFY_LOCK` (planner's call). | One rule, the one the user chose; the variable already replaces the path for whoever needs another. | Honouring `XDG_CACHE_HOME`. |
| D11 | A run that has waited 45 minutes for the lock gives up: exit 2, no test run, a line naming the holder. The limit counts the wait only, never the run's own tests. The implement agent then asks the user on a card, `Try again` or `Stop here`, and never queues the run again by itself (the user, alignment check; 45 minutes is the figure of the option chosen). | The user is told that the machine stayed busy, rather than seeing a command stopped at the hour; the wait plus a run of some minutes stays under the hour of D3. Re-queuing alone could loop for hours behind a stuck holder. | Stopped by Claude Code at the hour and rerun by the agent; a wait with no limit. |
| D12 | The 45 minutes are a constant of `verify_lock.py`, which the tests change in-process; no variable replaces it (planner's call). | The tests of the give-up need a short wait; a user needs no other. | An environment variable for the limit. |
| D13 | The implement prompts' line budget (`test_implement_prompts_fit_their_line_budget`) goes from 540 to 545 lines; the give-up of the pre-commit run points to the error rule's `Try again` / `Stop here` (point 4 of the waiting rule) rather than spelling them out again (the user, during implementation). | The time limit and the give-up add 4 lines; the prompt rendered with no lane labels was already at 540. | Trim unrelated guidance to fit 540. |

## Contracts

### New

- **C-1 — When a run takes the lock.** `verify.py --commit` once the lane check, doc
  drift and `check` passed, before `test-impacted`, and holds it through the
  harness's tests; `--full` once `check` passed, before `test-all`;
  `--harness-tests` once the harness's environment and the floor are read, before
  its first pytest run; `--harness-checks` once ruff and mypy passed and the
  environment and the floor are read, before the harness's tests. Each holds it
  until its verdict, taken once per run, at one place in its mode: a second taking in
  the same process is skipped (C-4), and a run left unlocked (C-5) counts as taken, so
  its warning is printed once at the start and once before its last line.
  `--quick`, `--lane-check`, `--doc-drift` and `--after-merge` never take it nor
  wait. A run that stops before its tests, or exits 2 because its tests cannot
  start, never waits. Exit codes and verdict lines unchanged, but for the give-up of
  C-8.
- **C-2 — The lock file.** `$SPH_VERIFY_LOCK` when set and not empty, a leading `~`
  expanded to the home, else `~/.cache/sph/verify.lock`; its directory is made when
  missing. A path still relative is no lock: the warning of C-5, `(not an absolute
  path)`. While held, the
  file holds one line naming the holder: its pid, its mode and its tree.
- **C-3 — The waiting line.** A run that finds the lock held prints, before it waits,
  one line on stderr that starts with `[verify] waiting for` and names the holder
  (from the file, or "an unknown run" when it cannot be read) and the lock file; it
  then starts once the lock is free. A run that finds it free prints nothing about
  it.
- **C-4 — The lock of an ancestor.** The holder sets `SPH_VERIFY_LOCK_HELD` to the
  lock file's path for its children. A run whose `SPH_VERIFY_LOCK_HELD` equals its
  lock file's path takes no lock and prints no waiting line.
- **C-5 — A lock that cannot be had.** When the lock file cannot be opened or locked,
  one line on stderr starting `[verify] warning: no lock`, with the reason; the run
  goes on, unlocked; the same line is printed again just before the verdict — before
  its rerun line, when a project's test failed — or at the end of `--harness-tests`.
- **C-8 — A run that gives up.** A run that has waited 45 minutes for the lock stops
  waiting: one line on stderr starting `[verify] gave up waiting for the lock`,
  giving the time waited and the run that holds it now (the lock may have changed
  hands during the wait); no test is run; the verdict of `--commit`,
  `--full` and `--harness-checks` is `[verify] FAIL (lock could not run; no test was
  run)`; `--harness-tests`, which has no verdict line, ends on the give-up line;
  exit 2 for every mode. Once the lock is taken, no limit applies to the run.

### Changed

- **C-6 — The implement agents' pre-commit run** (`_implement.md.j2`, both variants):
  right under the `verify.py --commit` block, the rendered prompt says, in these
  words, "Run it in the foreground with a time limit of 3600000 ms: it may first
  wait for another heavy run of the machine to end." — the number written as HAR-16's
  test reads it, `a time limit of (\d+) ms`. And: when the run's output holds
  `[verify] gave up waiting for the lock` (it then ends on its FAIL verdict, C-8), the
  agent asks the user, on the question card, `Try again` (the run again) or `Stop
  here`; it never starts the run again by itself (D11).
- **C-7 — `SPHarness/install/claude-settings.json`** holds
  `"env": {"BASH_MAX_TIMEOUT_MS": "3600000"}`, and `sync_project.py` writes the
  original's keys of `env` into `.claude/settings.json`, keeping the project's other
  keys of `env` — exactly as HAR-16's PR #19 does (D3). Already on the base when #19
  merged first: then this task changes neither. Either way,
  `SPHarness/docs/install.md`'s row of `.claude/settings.json` gives both reasons for
  the hour: a release step that runs long, and a pre-commit run that waits for
  another.

## Design

- **`SPHarness/scripts/verify_lock.py`** (new, standard library): the path (C-2),
  and a context manager that takes the lock — at once when it is free; else prints the
  waiting line (C-3) and waits for it, trying again at short intervals until it is
  free or the limit of C-8 has passed, — writes the holder line, sets
  `SPH_VERIFY_LOCK_HELD` (C-4) for the children, and on exit releases the lock and
  restores the variable. Skips everything when an ancestor holds it (C-4); warns and
  yields unlocked when the file cannot be had (C-5); gives up after the wait of C-8
  (D12), which `verify.py` turns into its exit 2.
- **`SPHarness/scripts/verify.py`**: the lock around the test parts of `commit()`,
  `full()`, `harness_tests()` and `harness_checks()` (C-1); its docstring and
  `--help` say which modes take it and that `--quick` never waits.
- **`SPHarness/tests/conftest.py`**: the autouse fixture of D6.
- **`SPHarness/scripts/agent_templates/_implement.md.j2`**: the time limit, the
  sentence of C-6, and what to do when the run gave up (C-6, D11).
- **The hour's setting** (C-7): `git merge origin/main` first when #19 has merged;
  else the lines of #19 as it stands then (`gh pr diff 19`) in
  `SPHarness/install/claude-settings.json`, `SPHarness/scripts/sync_project.py`,
  `SPHarness/tests/test_sync_project.py` (its `env` merge) and
  `SPHarness/tests/agents/test_claude_settings.py`, and the synced copy
  `.claude/settings.json` (`python SPHarness/scripts/sync_project.py`). In both
  cases, `SPHarness/docs/install.md`'s row gains the pre-commit reason (C-7).
- **`SPHarness/docs/project-scripts.md`**, "What the harness does around them": the
  test verbs of `--commit` and `--full` run under the machine's lock, with a link to
  `quality-gate.md`; and, beside "A test may start the project's own gate", that
  such a test keeps `SPH_VERIFY_LOCK_HELD` in the environment, or it waits for its
  own parent.
- **`SPHarness/docs/quality-gate.md`**: a section "One heavy run at a time" — which
  runs take the lock and when (C-1), where it lives and the variable that replaces it
  (C-2), the waiting line (C-3), the give-up after 45 minutes (C-8), that a killed run frees it, the children (C-4), the
  warning (C-5), and that the harness's tests use a lock of their own (D6). The
  contract table's rows of `--commit`, `--full`, `--harness-tests` and
  `--harness-checks` point to it.

## Acceptance criteria

- **AC-1** — Two heavy runs take turns: while another process holds the lock, each of
  `verify.py --commit` (its checks passing), `--full`, `--harness-tests` and
  `--harness-checks` prints the waiting line naming the holder and starts its first
  test only once the holder has released it; `--commit` still holds the lock when its
  harness tests start, after `test-impacted`. Verified by:
  `SPHarness/tests/test_verify.py::test_each_heavy_run_waits_for_the_lock_before_its_tests`
  and `::test_the_pre_commit_run_holds_the_lock_through_both_test_parts`.
- **AC-2** — A holder killed with `SIGKILL` frees the lock: the waiting run then
  starts. Verified by:
  `SPHarness/tests/test_verify_lock.py::test_a_killed_holder_frees_the_lock`.
- **AC-3** — With the lock held by another process, `verify.py --quick <path>` runs
  at once and prints no waiting line; so do a `--commit` whose checks fail and a
  `--harness-tests` with no harness environment (both stop before their tests).
  Verified by: `SPHarness/tests/test_verify.py::test_quick_and_runs_that_stop_before_their_tests_never_wait`.
- **AC-4** — A run whose `SPH_VERIFY_LOCK_HELD` equals its lock path, while that lock
  is held, does not wait; one whose variable names another path waits. Verified by:
  `SPHarness/tests/test_verify_lock.py::test_a_child_of_the_holder_does_not_wait`.
- **AC-5** — A lock file that cannot be opened gives the warning line and the run
  goes on; the warning is printed again just before the verdict (before its rerun
  line, when a project's test failed). Verified by:
  `SPHarness/tests/test_verify_lock.py::test_a_lock_that_cannot_be_had_warns_and_goes_on`
  and `SPHarness/tests/test_verify.py::test_a_run_without_the_lock_repeats_the_warning_before_its_last_line`.
- **AC-6** — The harness's tests never touch the machine's lock: in a test,
  `SPH_VERIFY_LOCK` names a file under the test's temporary directory and
  `SPH_VERIFY_LOCK_HELD` is unset. Verified by:
  `SPHarness/tests/test_verify_lock.py::test_the_tests_use_a_lock_of_their_own`; and
  no deadlock: `verify.py --harness-tests` passes, locally (the measures of AC-9)
  and in CI.
- **AC-7** — The rendered `sph-implement-task` and `sph-implement-setup-task` give
  `verify.py --commit` "a time limit of 3600000 ms", and the settings' ceiling
  `BASH_MAX_TIMEOUT_MS` is at least that limit. Verified by: this task's new test
  `SPHarness/tests/agents/test_claude_settings.py::test_a_command_may_run_as_long_as_the_pre_commit_run_may_wait`,
  beside HAR-16's release test.
- **AC-8** — `SPHarness/docs/quality-gate.md` describes the lock as Design says;
  `verify.py`'s docstring and `--help` name the modes that take it and say that
  `--quick` never waits; `project-scripts.md` and `install.md` say what Design says
  of them. Verified by: manual check (named: "the lock's docs").
- **AC-9** — The story's `Notes for the implementer` record the wall-clock time of
  `verify.py --harness-tests` before (on the slice's base) and after, on the same
  quiet machine. Verified by: manual check (named: "the measures").
- **AC-10** — A run still waiting when the limit passes (the limit shortened in the
  test) prints the give-up line, runs no test and exits 2 — `--commit` ending on its
  verdict, `--harness-tests` on the give-up line; a run
  whose holder released the lock in time runs its tests to the end, however long they
  take. Verified by:
  `SPHarness/tests/test_verify.py::test_a_run_gives_up_after_waiting_too_long_never_once_its_tests_started`.
- **AC-11** — The rendered `sph-implement-task` and `sph-implement-setup-task` say that
  a run whose output holds `[verify] gave up waiting for the lock` is put to the user as
  `Try again` / `Stop here`, never rerun by the agent alone; and the wait limit of
  `verify_lock.py` is below the agent's time limit of C-6. Verified by:
  `SPHarness/tests/agents/test_claude_settings.py::test_a_command_may_run_as_long_as_the_pre_commit_run_may_wait`
  (the limits) and
  `SPHarness/tests/agents/test_waiting_rule.py::test_the_implementer_asks_when_the_gate_gave_up_waiting`.

## Task breakdown

1. **Measure "before"**: `verify.py --harness-tests` on the base, machine quiet
   (no other `pytest` or `verify.py`: `pgrep -fl 'pytest|verify.py'`). Files: none.
2. **The lock module, tests first.** Files: `SPHarness/tests/test_verify_lock.py`,
   `SPHarness/scripts/verify_lock.py`, `SPHarness/tests/conftest.py` (AC-2, AC-4 to
   AC-6).
3. **`verify.py` takes it, tests first.** Files: `SPHarness/tests/test_verify.py`,
   `SPHarness/scripts/verify.py` (C-1, C-5's repeated warning, C-8, its docstring and `--help`; AC-1, AC-3, AC-5, AC-10).
4. **The agents' hour.** Files: `SPHarness/scripts/agent_templates/_implement.md.j2`,
   `SPHarness/tests/agents/test_claude_settings.py`,
   `SPHarness/tests/agents/test_waiting_rule.py`, `SPHarness/docs/install.md` (AC-11);
   and, when #19 has not merged, the other files of C-7 (AC-7; AC-8's `install.md` part).
5. **The docs.** Files: `SPHarness/docs/quality-gate.md`,
   `SPHarness/docs/project-scripts.md` (AC-8).
6. **Measure "after"**, write both times in the Notes (AC-9).

## Out of scope

- `scripts/try_harness.py`, this repository's own tool, which starts pytest itself,
  not through `verify.py`: it does not take the lock here (see `Follow-ups`).
- A project's brick taking the lock by itself; `--quick` waiting, even on the whole
  suite.
- Changing what the runs run, or the number of workers.

## Follow-ups

- The trial (`scripts/try_harness.py`) takes the same machine lock: no new issue. It
  goes into #18 (the trial in this repository's release step, factory), which already
  changes the trial; the maintainer adds it there, with #18 waiting for this task
  (the user, alignment check).

## Risks

- A run that waited almost 45 minutes and then runs long can still pass the hour:
  Claude Code stops it, which frees the lock, and the agent sees a timeout.
- HAR-16 and this task both add the `env` key: whichever merges second must take the
  base first (C-7), or the second merge conflicts on the same lines.
- On a machine shared by several accounts, each account has its own lock (D2).

## Notes for the implementer

- Measured (filled by tasks 1 and 6): `verify.py --harness-tests`, wall clock, before 270 s
  (on the slice's base), after 266 s, both green, on an Apple M5 with 10 cores, quiet
  (no other `pytest` or `verify.py`), 2026-12-18. A first "after" run that overlapped
  another session's pre-commit run (an older harness, without the lock) took 539 s and
  was discarded: the overload this task prevents.
- `--harness-tests` has no verdict line: its repeated warning (C-5) is printed at its
  end, after its two runs, where it is the last line on stderr.
- An in-process test that runs `verify.main` takes the lock in the test's own process:
  the conftest's fixture clears `SPH_VERIFY_LOCK_HELD` before each test, so a variable
  a test left set does not leak into the next.
- The tests of `verify.py`'s runs (AC-1, AC-3) run `verify.main` in-process with
  the fixtures of `test_verify.py` (its `vf`, `tree`, fake pytest and fake bricks),
  the holder in a subprocess on the test's lock file: never a `verify.py` of the real
  tree as a subprocess, which would start the whole suite again.
