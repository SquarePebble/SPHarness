# HAR-6 — The rule of what deserves a test, a coverage tripwire, and the measured inventory of the harness's tests

## Problem

The harness's tests have grown out of proportion with what they protect: about
15,300 lines of scripts against about 40,900 lines of tests, 2,008 test functions
(4,157 once parametrized), 98.7 % line coverage against a floor of 98.63 %. A full
run takes 7 to 9 minutes alone on the maintainer's machine; three tasks checking at
once took more than 14 minutes, four restarted the machine. The floor pays for a test
per line, wording of messages included, rather than for what users and projects rely
on.

Two mechanisms hold the suite where it is:

- the coverage check fails below its floor **and** more than 0.5 point above it
  (`verify.py`, `FLOOR_BAND`), so the floor can only follow the figure up;
- no written rule says what deserves a test: `SPHarness/docs/rules.md` "Tests" says
  only that every change is proven by tests.

And nobody knows, measured, where the 7 to 9 minutes go.

## Goal

This slice sets the ground for the cuts: the principle and the rule that decide
which tests stay, a coverage floor that no longer pushes tests in, and a measured
inventory of the suite, module by module, that the later slices cut from. No test
is cut here beyond the one case whose contract goes (the upper band).

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The task is split into six slices, filed as the `Split` section says (the user, intake). | Six perimeters that each ship alone; one PR over ~40k lines of tests cannot be reviewed, and the cuts are planned better once the inventory exists. | One task. |
| D2 | The coverage check becomes a **tripwire**: floor `90.00`, the upper band removed. A later slice that would go below 90 % only by removing tests that covered lines and no real use case asks the user whether to lower the tripwire, rather than keeping those tests to satisfy it (the user, intake). | Catches a whole script left untested, without paying for a test per line. | No floor, printed only; no coverage measured at all. |
| D3 | The measurements are taken when no other task of this repository is running its checks on the machine (the user, intake). | The times must be true; the machine is often loaded by parallel tasks. | Measuring whenever. |
| D4 | The new principle is number 9, at the end of the list (planner's call). | The rules allow adding a principle; inserting it earlier would reorder the others, which is a breach. | Inserting it higher. |
| D5 | The inventory is a sibling file of the story, `docs/stories/HAR-6.inventory.md`, linked from it (planner's call). | 76 modules and their groups are hundreds of rows: inside the story they would bury the plan, and the later slices' planners read the inventory alone. | A section of the story. |
| D6 | "The full run" measured is `verify.py --harness-tests`, wall-clock (planner's call). | It is the harness's whole suite in its two runs, coverage included; `--full` adds this project's ruff and mypy, which are not the tests. | `verify.py --full`. |
| D7 | Per-test durations come from one extra pytest run made as `verify.py`'s measured run makes it — in a copy of `SPHarness/` alone, with its coverage options — plus `--junitxml` and `--durations=0 --durations-min=0`, aggregated by module with a throw-away snippet; the commands are written in the inventory file, no script is added (planner's call). | The same conditions as the full run, so a subprocess-heavy module carries its coverage cost; `--durations` gives setup, call and teardown apart, which the junit total does not. A one-off measure; later slices repeat it from the written commands. | A committed measuring script; a run in the tree without coverage, which understates the subprocess-heavy modules. |
| D8 | The first bullet of `rules.md` "Tests", "Every change is proven by tests", stays as it is; the new bullets say what a test proves (planner's call). | It stays true under the rule (a change keeps the suite green and adds a test where something relied on changed), and its wording is repeated in `phase-protocols.md` and the two implement commands, which then need no change. | Rewording it to "every change that a user or a project relies on". |
| D9 | The rule of `rules.md` "Tests" holds for every test written under the method, in every project. The two agent lines that push line coverage are reconciled with it: the product implementer's ("The gate also requires a test to cover every product line you changed…") and the plan reviewer `sph-plan-dev-proxy`'s ("The gate demands 100% on changed lines"). A changed line that no real use reaches gets no test written only to cover it; deleting it or leaving it untested (a `# pragma: no cover` included) is the user's decision. The projects' existing tests and gates are untouched (the user, after round 1). | The method speaks with one voice; an agent that asks for line tests would push back on the rule, the cuts of slices 3 to 5 included. | The harness's own tests only, in `docs/project/rules.md`; every project with the agents fixed by a follow-up. |
| D10 | Slice 1's inventory is per module only: run time, test count, git and subprocess use, the costly fixtures. The classification of each group of tests (what it protects) moves to each cut slice, on its own modules, before it cuts them (the user, alignment check). | A smaller slice 1; each cut slice classifies what it is about to cut, with what the earlier cuts taught. | Every group of every module classified in slice 1; first cuts in slice 1 too. |
| D11 | The task and its slices are `target:product`, relabelled from `target:factory` (the user, alignment check). | Since HAR-4, `.sph/settings.json` ships `SPHarness/`, so every harness file here is product; the product implementer is the one whose edit scope holds them. | Keeping `target:factory`, whose implementer's scope no longer holds `SPHarness/`. |

## Contracts

### Changed

- **C-1 — `verify.py --harness-tests` and `--full`, the measured run's verdict.** A
  green run whose figure is at or above the floor passes, however far above:
  the line `[harness] FAIL (coverage of SPHarness/scripts <figure> % is more than 0.5 point above the floor <floor> %: set floor = <figure> in SPHarness/scripts/coverage.ini)`
  no longer exists. Unchanged: the pass line
  `[harness] coverage of SPHarness/scripts: <figure> % (floor <floor> %)`, the line
  `[harness] FAIL (coverage of SPHarness/scripts <figure> % is below the floor <floor> %)`,
  the rounding (four decimals read, rounded down to two), the exit codes (1 below
  the floor, 2 for a floor that cannot be read).
- **C-2 — `SPHarness/scripts/coverage.ini`**: `[harness] floor = 90.00`. Format
  unchanged (a percentage with two decimals). The comment above it describes the
  tripwire: below the floor fails, above passes.

## Design

### The principle (`docs/product/principles.md`)

Appended as item 9, in the page's form (bold title, one sentence, a `Forbids:` line):

> 9. **Its tests prove what is relied on, not lines.** A test exists because a user
>    or a project relies on what it proves: a contract, a rule of the method, a
>    failure that happened.
>    - Forbids: a test written to cover a line or to hold a coverage figure.

The eight others are unchanged, in text and order.

### The rule (`SPHarness/docs/rules.md`, "Tests")

The detail of the principle, which it applies and never contradicts. Proposed
content of the section (the implementer may polish the wording, not the meaning):

- Every change is proven by tests. A bug fix starts with a test that reproduces the
  bug. (unchanged, D8)
- **What deserves a test**: a contract — a script's arguments, output (its files
  included), exit codes, and what it refuses; a rule that the agents must follow; a
  failure that once happened. A message is a contract when a script or an agent
  parses it, or when a page tells its reader to act on it (a verdict line, a JSON
  field, a line "the same from every caller"); a page that only quotes it as an
  example does not make it one, and its other wording is not.
- **What does not**: the wording of a message that is no contract; a line, for the
  sake of a coverage figure; a behaviour another test already proves. A line that no
  real use reaches is the user's decision (delete it, or keep it untested), never a
  test written only to cover it.
- Fix the cause before silencing a check. The project names the silencings that need
  the user's explicit yes. (unchanged)

The rule holds for every test written under the method, in every project (D9). Two
agent lines are reconciled with it: the product implementer's
(`_implement.md.j2`, product variant: "The gate also requires a test to cover every
product line you changed…") and the plan reviewer's (`sph-plan-dev-proxy.md.j2`:
"can every acceptance criterion be tested, and every new code path covered? The gate
demands 100% on changed lines."). They say instead: every acceptance criterion can be
tested and what is relied on is proven; a changed line that no real use reaches gets
no test written only to cover it, and deleting it or leaving it untested (a
`# pragma: no cover` included) is the user's decision.

### The tripwire (`verify.py`, `coverage.ini`, `quality-gate.md`, the CI workflow)

`verify.py` loses the upper band (C-1); the floor goes to 90.00 (C-2). Its module
docstring and `--help` say "held to their floor" in the tripwire's sense: below fails,
above passes. `SPHarness/docs/quality-gate.md` "The measured run" drops the band, and
"Raising the floor" becomes "The floor": a tripwire, well below the figure, that does
not follow it up; it is lowered only by the user's decision, when a cut would cross
it only by removing tests that proved no real use (D2). The comment of the harness's
CI workflow that describes the band is updated in the original,
`SPHarness/install/workflows/sph-harness.yml`, then copied by
`python SPHarness/scripts/sync_project.py` into `.github/workflows/sph-harness.yml`;
its "About 6 minutes" (the CI job's time, not a local one) stays as it is.

### The inventory (`docs/stories/HAR-6.inventory.md`)

Measured on the slice's base commit ("before") and once the slice is done ("after"),
when no other task of this repository runs its checks on the machine (D3) — the
extra timing run of D7 included. Per module only (D10): what each group of tests
protects is classified by the cut slices, on their own modules.

- **The conditions**: date, machine (model, cores), load average when the run starts,
  that no other `pytest` or `verify.py` process ran (a `pgrep` before and after).
- **The full run**: the wall-clock time of `verify.py --harness-tests` (D6), before
  and after, and its coverage figure.
- **Per module** (every `test_*.py` under `SPHarness/tests`, one row each): tests
  collected (parametrized cases counted), total duration (sum of its tests'
  durations, setup and teardown included, from the junit XML of D7) and its share of
  the total, and whether it builds git repositories or starts subprocesses.
- **The costly fixtures**: the ten slowest setups (from `--durations`, D7), and what
  they build.
- **The commands** used, so a later slice repeats the measure (D7).

### Tests removed in this slice

| Test | Proved | Still proven / why no longer |
|---|---|---|
| `test_verify.py::test_a_green_measured_run_checks_the_floor`, the case `99.0100` / floor `98.50` → FAIL | the upper band | the band no longer exists (C-1); the case becomes a figure far above the floor that passes |

## Acceptance criteria

- **AC-1** — `docs/product/principles.md` ends with principle 9 as Design states it;
  principles 1 to 8 are unchanged in text and order. Verified by: manual check, `git
  diff` of the page shows only added lines.
- **AC-2** — `SPHarness/docs/rules.md` "Tests" says what deserves a test (contracts,
  rules the agents follow, failures that happened; a message that a script or an
  agent parses, or that a page tells its reader to act on, is a contract, and a page
  quoting it as an example does not make it one) and what does not (other wording, a line for a coverage figure, the same
  behaviour twice), and that a line no real use reaches is the user's decision; the
  section contradicts neither principle 9 nor any other line of the page. Verified
  by: manual check.
- **AC-3** — The rendered `sph-implement-task` says that a changed product line no
  real use reaches gets no test written only to cover it, and that deleting it or
  leaving it untested (a `# pragma: no cover` included) is the user's decision; no
  rendered agent says that the gate requires every changed line covered, nor "100% on
  changed lines" (today only the two templates of task 5 say so). Verified by:
  `SPHarness/tests/agents/test_prompts_match_code.py::test_no_agent_asks_for_a_test_only_to_cover_a_line`
  (on the rendered agents).
- **AC-4** — A green measured run whose figure is above the floor by more than 0.5
  point passes with the pass line; one below the floor fails with the below-floor
  line. Verified by:
  `SPHarness/tests/test_verify.py::test_a_green_measured_run_checks_the_floor`.
  `coverage.ini` holds `floor = 90.00` and its comment describes the tripwire.
  Verified by: manual check of the diff, and CI's measured run passing.
- **AC-5** — `quality-gate.md`, `verify.py`'s docstring and `--help`, the comment of
  `coverage.ini`, and the CI
  workflow's comment (original and synced copy) describe the tripwire and no longer
  the band; `grep -n "0.5 point" SPHarness/ .github/` finds nothing about the floor.
  Verified by: manual check, and the gate's run of `test_sync_project.py` /
  `test_github_workflows.py`.
- **AC-6** — `docs/stories/HAR-6.inventory.md` holds the conditions, the before and
  after full-run times on the same machine, one row per test module (its count
  equals `find SPHarness/tests -name 'test_*.py' | wc -l`) with its time, test count
  and git or subprocess use, the costly fixtures and the commands; no classification
  of groups (D10). The story's `Notes` (below,
  "Measured") gives the two times. Verified by: manual check.
- **AC-7** — No test is removed but the one the table "Tests removed" names; no
  existing test of the rules on the rendered agents (`SPHarness/tests/agents/`) is
  removed or weakened — the one AC-3 names is added there — and the chain test
  (`SPHarness/tests/test_chain.py`) is untouched. Verified by: manual check of
  the diff of `SPHarness/tests/`, and CI green.

## Task breakdown

1. **Measure "before"** on the slice's base, machine quiet (D3): the full-run time,
   then the junit run (D7). Files: none committed yet.
2. **Write the inventory** from the measures, per module (D10). File:
   `docs/stories/HAR-6.inventory.md`.
3. **The principle**. File: `docs/product/principles.md` (AC-1).
4. **The rule**. File: `SPHarness/docs/rules.md` (AC-2).
5. **The agents' coverage lines** (D9). Files:
   `SPHarness/scripts/agent_templates/_implement.md.j2`,
   `SPHarness/scripts/agent_templates/sph-plan-dev-proxy.md.j2`,
   `SPHarness/tests/agents/test_prompts_match_code.py` (AC-3).
6. **The tripwire**. Files: `SPHarness/scripts/verify.py`,
   `SPHarness/scripts/coverage.ini` (value and comment), `SPHarness/tests/test_verify.py`
   (AC-4).
7. **The docs of the tripwire**. Files: `SPHarness/docs/quality-gate.md`,
   `SPHarness/install/workflows/sph-harness.yml`, then `sync_project.py` for
   `.github/workflows/sph-harness.yml` (AC-5).
8. **Measure "after"**, write both times in the inventory and in this story (AC-6).

## Out of scope

- Cutting tests (slices 3 to 5), the lock (slice 2), the selection (slice 6).
- Changing what the scripts do, beyond the coverage verdict (C-1).
- The projects' own tests.

## Risks

- The measures are only as true as the machine is quiet: a loaded run makes "before"
  and "after" incomparable. Record the load average, and redo a run taken under load.

## Notes for the implementer

- **Measured** (filled by task 8): before `4:40`, after `4:40`, on a Mac17,4 (Apple M5,
  10 cores), 2026-12-18; the figure stays at 98.72 %. The slice changes no test's cost.
  The measures, module by module: [HAR-6.inventory.md](HAR-6.inventory.md).
- Quiet machine: `pgrep -fl 'pytest|verify.py'` prints nothing of another tree, and
  the load average is low, before each measured run; else wait.
- The junit run is the measured run's command (`verify.py`, `_measured`), in a copy
  of `SPHarness/` alone: `<python> -m pytest SPHarness/tests -c SPHarness/pytest.ini
  --rootdir=. --confcutdir=SPHarness/tests -n auto --cov=SPHarness/scripts
  --cov-config=SPHarness/scripts/coverage.ini --junitxml=<file> --durations=0
  --durations-min=0`; with `-n auto` the sum of durations exceeds the wall time:
  record both.

- The parentheses in Design's proposed rule ("(unchanged, D8)", "(unchanged)") are
  for the story, not the page. "Proven by tests" means the suite stays green and a
  test is added where something relied on changed (D8).
- The 7 `project_check` modules are skipped in the copy: time them from a second run
  in the tree, `-m project_check`, without coverage, as `verify.py`'s second run does;
  write that command in the inventory too.
- With the dev-proxy line (task 5), the dev-proxy row of
  `SPHarness/docs/adversarial-review.md` ("coverage infeasibility") says testability
  of the acceptance criteria instead.
- Two files are outside the product implementer's edit scope and expected: the
  inventory, `docs/stories/HAR-6.inventory.md`, and the synced copy
  `.github/workflows/sph-harness.yml` (factory). Ask once, up front; `git add` names
  them.

## Split

The work holds six perimeters that each ship alone, and one PR over ~40k lines of
tests cannot be reviewed; the cuts are planned better once the inventory exists.
The issue was opened as "The harness's tests prove what matters, and run in about two minutes".

Follow-ups handed over: none

| Slice | Issue | Delivers | Blocked by |
|---|---|---|---|
| 1 — The rule of what deserves a test, a coverage tripwire, and the measured inventory of the harness's tests | #6 | principle 9, the rule in `rules.md`, the floor at 90 % with no upper band, the inventory | — |
| 2 — One heavy test run at a time on a machine | #11 | parallel pre-commit runs queue on one lock per machine instead of each taking every core | #6 |
| 3 — Cut the review-ledger, split and issue-links tests | #12 | the suite's largest module and its two GitHub-side neighbours cut to what is relied on, their fixtures included | slice 2 |
| 4 — Cut the other harness tests that build git repositories and start processes | #13 | the other git- and subprocess-heavy modules cut and given cheaper shared fixtures | slice 3 |
| 5 — Cut the rest of the harness's tests | #14 | the remaining modules cut; the full run near two minutes | slice 4 |
| 6 — A page or workflow change selects only the tests that read it | #15 | the pre-commit run of a page change no longer runs every harness test | slice 5 |

### Brief of slice 2 — One heavy test run at a time on a machine

Labels: `kind:feature,target:product`

#### Why this exists

Every run of the harness's tests starts pytest with `-n auto`, one worker per core,
whatever else runs on the machine. Three tasks running their pre-commit checks at once
took more than 14 minutes; four restarted the maintainer's machine. Nothing makes two
heavy runs take turns.

#### Scope

- `SPHarness/scripts/verify.py` takes **one lock per machine** — not per repository
  or worktree: the runs of every project that uses the harness, and a harness change
  tried on a project, take the same one (the maintainer's decision) — around its heavy
  runs: `--commit` when it runs tests, `--full`, `--harness-tests`,
  `--harness-checks`. `--quick` never waits.
- A run that must wait says so in one line, and starts when the lock is free. The lock
  is released when its holder ends, a crash or a kill included: no stale lock to clean.
- To settle when planning: whether the lock covers the project's test brick
  (`verify.sh test-impacted`, `test-all`) too, or the harness's tests alone; where the
  lock file lives, outside every repository.
- Pitfall: the harness's own tests start `verify.py` as a child process. A child run
  must never wait for a lock its parent holds, and the tests must never take the
  machine's real lock.
- `SPHarness/docs/quality-gate.md` describes it.

#### Done when

- Two pre-commit runs started at once on one machine run one after the other, the
  second saying that it waits; a killed run frees the lock; `--quick` never waits.
- The harness's tests pass with no deadlock and never touch the real lock.
- The story records the full run's time (`verify.py --harness-tests`), before and
  after, on the same quiet machine.

### Brief of slice 3 — Cut the review-ledger, split and issue-links tests

Labels: `kind:feature,target:product`

#### Why this exists

The harness's tests are 2.7 times larger than its scripts, and a full run takes 7 to
9 minutes. Slice 1 wrote the rule of what deserves a test (`SPHarness/docs/rules.md`,
"Tests", applying principle 9 of `docs/product/principles.md`), made the coverage
floor a 90 % tripwire, and measured an inventory of the suite in
`docs/stories/HAR-6.inventory.md`. The largest module comes first:
`test_review_ledger.py` alone is 4,809 lines and 280 tests, and most of them build a
git repository of their own (its `_repo`, `synced` and `based` fixtures).

#### Scope

- `SPHarness/tests/test_review_ledger.py`, `test_split_task.py` and
  `test_issue_links.py`, all their costs included: this slice owns their fixtures (the
  git repository `test_review_ledger.py` builds per test), not slice 4.
- First, in the story, the groups of these modules classified by what each protects —
  a contract of a script, a rule of the method, a past failure, a message's wording, a
  line of coverage — the inventory being per module only.
- Tests merged, deleted or made cheaper (fewer parametrized cases, shared fixtures, a
  repository built once and copied), following the rule: what stays proves a
  contract, a rule of the method or a past failure.
- The story lists each removed group: what it proved, and where it is still proven or
  why it no longer needs to be. No contract of a script and no rule of the method
  loses its last test.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests
  that covered lines and no real use, the maintainer is asked whether to lower it,
  rather than keeping those tests.
- Out of scope: changing what the scripts do.

#### Done when

- The classification of the slice's groups, and the list of removed groups, each with
  where it is still proven or why not, are in the story.
- The full run's time (`verify.py --harness-tests`), before and after, on the same
  quiet machine, is in the story.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.

### Brief of slice 4 — Cut the other harness tests that build git repositories and start processes

Labels: `kind:feature,target:product`

#### Why this exists

The slowest harness tests build real git repositories (the sample project of
`SPHarness/tests/_sample.py`, `make_sample`, `make_repo`) and start subprocesses, test
after test. Slice 1's inventory (`docs/stories/HAR-6.inventory.md`) ranks them and
names the costly fixtures; the rule of what deserves a test is in
`SPHarness/docs/rules.md`, "Tests"; the coverage floor is a 90 % tripwire.

#### Scope

- The modules the inventory ranks as git- or subprocess-heavy, but the three of
  slice 3 (`test_review_ledger.py`, `test_split_task.py`, `test_issue_links.py`) —
  among them
  `test_setup_task.py`, `launchers/test_claude_launcher.py`, `test_finish_task.py`,
  `test_change_set.py`, `test_harness_env.py`, `test_release.py`, `test_create_pr.py`,
  `test_cleanup_worktree.py`, `test_context.py`, `test_pr_ready.py`,
  `test_worktree_setup.py`, `test_verify.py` — as far as one reviewable PR goes.
- First, in the story, the groups of these modules classified by what each protects:
  a contract of a script, a rule of the method, a past failure, a message's wording, a line of coverage (the inventory is per module only).
- Cheaper fixtures: a sample repository built once per session and copied per test,
  in-process calls where a child process proves nothing more, fewer parametrized
  cases; tests merged or deleted under the rule.
- The chain test from setup to finish (`SPHarness/tests/test_chain.py`) is kept.
- The story lists each removed group: what it proved, and where it is still proven or
  why it no longer needs to be. No contract of a script and no rule of the method
  loses its last test.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests
  that covered lines and no real use, the maintainer is asked whether to lower it,
  rather than keeping those tests.
- Out of scope: changing what the scripts do.

#### Done when

- The list of removed groups is in the story; the chain test is kept.
- The full run's time, before and after, on the same quiet machine, is in the story.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.

### Brief of slice 5 — Cut the rest of the harness's tests

Labels: `kind:feature,target:product`

#### Why this exists

After the largest pure-logic modules and the git-heavy ones, the remaining harness
tests — the renderer, doc drift, task names, settings, the guards, the agent and doc
tests — still hold tests that prove a message's wording or a line of coverage (slice
1's inventory, `docs/stories/HAR-6.inventory.md`, gives their cost). The goal of the whole work is a full
run of about two minutes on one machine.

#### Scope

- Every module the earlier slices left: first its groups classified in the story by
  what each protects — a contract of a script, a rule of the method, a past failure, a message's wording, a line of coverage (the inventory is per module only) — then cut
  under the rule of `SPHarness/docs/rules.md`, "Tests".
- The tests of the rules on the rendered agents (`SPHarness/tests/agents/`) are kept,
  as are the guards that enforce a rule of the method (prefix, base branch, project
  traces, past-task citations, doc links).
- The story lists each removed group: what it proved, and where it is still proven or
  why it no longer needs to be. No contract of a script and no rule of the method
  loses its last test.
- The coverage tripwire is 90 %: if the cuts would cross it only by removing tests
  that covered lines and no real use, the maintainer is asked whether to lower it,
  rather than keeping those tests.
- Out of scope: changing what the scripts do.

#### Done when

- The list of removed groups is in the story; the agent rule tests are kept.
- The full run's time, before and after, on the same quiet machine, is in the story,
  set against the goal of about two minutes.
- The suite is green, at or above the tripwire, or below it on the maintainer's yes.

### Brief of slice 6 — A page or workflow change selects only the tests that read it

Labels: `kind:feature,target:product`

#### Why this exists

Before a commit, `verify.py --commit` runs the harness tests that the change set calls
for (`SPHarness/scripts/harness_select.py`). A non-Python path of the harness — a
page, an agent template, a workflow — selects all of `SPHarness/tests`, because the
tests read such files as text. So a one-line doc change pays the whole suite.

#### Scope

- Planning starts with a question to the maintainer, with slice 1's measures and the
  suite as the cuts left it: keep the harness's own static selection
  (`harness_select.py`), extended so a non-Python path selects the modules that read
  it, or move to a maintained tool such as pytest-testmon (principle 3: it does not
  reinvent the wheel), weighing that testmon does not see the files the tests read as
  text (pages, agent templates) and that a project using it has open issues about its
  misses.
- Then the chosen way: a change of a page or a workflow selects the tests that read
  it, not all of them. An unknown change set still selects everything; CI still runs
  every harness test on every PR.
- `SPHarness/docs/quality-gate.md`, "The selection", describes it.

#### Done when

- A change of one page under `SPHarness/docs/`, or of one workflow, makes the
  pre-commit run select only the modules that read it, proven by tests of the
  selection.
- An unknown change set still selects all of `SPHarness/tests`.
- No contract of a script and no rule of the method loses its last test.
- The pre-commit time of a one-page change, and the full run's time
  (`verify.py --harness-tests`), before and after, on the same quiet machine, are in
  the story.
- If test modules are removed or rewritten (the tool's way would replace the tests of
  `harness_select.py`), the story lists each removed group: what it proved, and where
  it is still proven or why it no longer needs to be.
