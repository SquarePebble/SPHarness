# HAR-28 — The trial's tests check a step's child only after killing it

Lane: `bug-factory`. Follow-up of HAR-18 (its discovery D-1).

## Problem

Two tests of `scripts/tests/test_try_harness.py` check that the trial stops the
processes a step leaves behind, but each kills that process itself, in a `finally`
block, before it checks that the process is gone. The check cannot fail: a trial that
left a step's process running would still pass.

- `test_an_interruption_leaves_nothing` (both its `INT` and `TERM` cases) stops a
  running trial with SIGINT or SIGTERM, then runs `kill_group(child)` in its
  `finally` before `assert gone(child)`. The promise it should prove: an interrupted
  trial stops the step it was running, with its whole process group (`stop()` in
  `scripts/try_harness.py`).
- `test_a_process_a_step_leaves_running_does_not_hold_the_trial` lets a step
  (`worktree.sh`) end while a `sleep 300` it started still runs, then runs
  `kill_group(...)` on that process in its `finally` before `assert gone(...)`. The
  promise it should prove: once a step ends, what it left running in its group is
  killed (`Runner.run` in `scripts/try_harness.py`, its `kill_group(process.pid)`
  after the step).

`test_a_stopped_release_puts_the_version_back` in `scripts/tests/test_release_brick.py`
already does it right: it reads `gone(child)` inside the `try`, before the `finally`
kill, and asserts the reading afterwards.

## Goal

Each of the two checks reads whether the process is gone before the test's own
clean-up kills it, so that it fails when the trial leaves the process running. The
clean-up in `finally` stays, so that a failing run leaves no process behind.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The fix covers both tests: the one the issue names and `test_a_process_a_step_leaves_running_does_not_hold_the_trial`, which has the same defect (the user's choice, intake). | Same defect, same file, same fix; each of the trial's two clean-up promises then has a test that can fail. | Only the named test, the other one as a follow-up issue. |
| D2 | That each check can now fail is shown by a manual check during the implementation, the trial's clean-up broken on purpose then restored, not by a permanent test (planner's call). The same check run first on the unchanged tests, which pass on the broken trial, is the reproduction of the bug that `SPHarness/docs/rules.md`, "Tests", asks a fix to start with: the bug lives in the tests themselves. | The defect is in the tests; a permanent proof would need a way to break the trial from a test, code that serves no user. The release test, fixed the same way in HAR-18, has no such test either. | A test that runs the trial with its group kill switched off. |

## Contracts

None. Only test code changes: no script, flag, output or exit code.

## Design

In each test, the `try` block that waits for the trial ends by reading
`gone(<pid>)` into a local variable; the `finally` block keeps its `kill_group(...)`;
the assertion after the block asserts that variable, with its current message. Every
assertion keeps its place: the exit code and the step checks still come before the
one on the process, which stays where it is. This is the shape of `test_a_stopped_release_puts_the_version_back`.

- `test_an_interruption_leaves_nothing`: the reading comes after
  `process.communicate(timeout=60)`.
- `test_a_process_a_step_leaves_running_does_not_hold_the_trial`: the reading comes
  after `process.communicate(timeout=120)`, on the pid the step wrote in its file.

A run that times out still raises in the `try`, and the `finally` still cleans up: no
assertion runs on a reading that was never taken.

## Acceptance criteria

- AC-1 — `test_an_interruption_leaves_nothing` reads whether the step's child is gone
  before its `finally` kills it, and asserts that reading; both its cases pass on the
  current trial. Verified by: `python SPHarness/scripts/verify.py --quick scripts/tests/test_try_harness.py`.
- AC-2 — `test_a_process_a_step_leaves_running_does_not_hold_the_trial` reads whether
  the process the step left is gone before its `finally` kills it, and asserts that
  reading; it passes on the current trial. Verified by: `python SPHarness/scripts/verify.py --quick scripts/tests/test_try_harness.py`.
- AC-3 — Each check fails when the trial leaves the process running. Verified by: a
  named manual check, its result reported to the user. Each sabotage below is run
  twice and undone after each run: first on the unchanged tests, where the tests
  **pass** (the bug reproduced), then on the fixed tests, where they fail as named:
  1. in `stop()` of `scripts/try_harness.py`, the group signals replaced by a signal to
     the step's own process only → both cases of `test_an_interruption_leaves_nothing`
     fail on "the step's child still runs";
  2. in `Runner.run`, the `kill_group(process.pid)` after the step removed →
     `test_a_process_a_step_leaves_running_does_not_hold_the_trial` fails on "the child
     the step left still runs".

## Task breakdown

1. Run the two sabotages of AC-3 on the unchanged tests: they pass (the bug
   reproduced); undo them.
2. `scripts/tests/test_try_harness.py`: move the reading of `gone(...)` before the
   `finally` kill in the two tests (AC-1, AC-2).
3. Run the two sabotages again on the fixed tests: they fail as AC-3 names; undo them,
   and report both runs.
4. The pre-commit run.

## Out of scope

- Any change of `scripts/try_harness.py` itself: the trial's behaviour is right; only
  its tests were blind.
- The release test, `test_a_stopped_release_puts_the_version_back`, already fixed in
  HAR-18.
