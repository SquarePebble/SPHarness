# HAR-16 — A release waits for a long release step, and its dry run says what the step will do

## Problem

A project's release step (`scripts/project/release.sh`) is run by
`release.py` inside the release session, which starts the real run as an
ordinary command: it is stopped after Claude Code's default limit, two
minutes. A step that does real work before it writes the version (this
repository's own is to try the harness on the maintainer's projects, a
run of several projects' tests) cannot finish; the release then fails
with nothing published, every time.

The dry run, which the user approves, says the tag and the commit, and
nothing of what the release step will do: a step that will run for
minutes, or that will refuse on this machine, is only discovered after
the approval.

## Goal

- The release session waits for the real run up to an hour.
- The dry run shows what the release step will do, in the project's own
  words, from an optional brick of the project; when that brick says the
  step would refuse, the dry run says so and no release is offered.

Nothing in the harness names a project, nor what a project's step does.

## Decisions

| ID | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | The task is split; this slice is the harness's part, and this repository's trial in its release step is slice 2. The issue is relabelled `target:product` (user's choice). | The trial in the release step would stop every release until the harness waits longer; the method keeps slice 1 in the task's own target. | A separate harness issue that blocks this one; a split that breaks the slice-1 rule. |
| D2 | The dry run's text comes from a new optional brick, `scripts/project/release_dry_run.sh <version>`, not from `release.sh` itself. | A brick written before this change (`echo "$1" >VERSION`) would write a flag or a verb into its version file and dirty the tree. A brick of its own is ignored where it does not exist. | A `--dry-run` argument or a verb of `release.sh`; a variable in its environment. |
| D3 | The dry-run brick's failure stops the dry run: exit 1, or any code but 0 and 2, as the common brick rule counts it, is the error `the release step would refuse`, with its output; exit 2, or a brick that cannot start, is `the release step's dry run failed`. No release is offered. | A step that will refuse on this machine is said before the approval, not after. | An informational line only, the release offered anyway. |
| D4 | The real run stays a foreground command, given a time limit of one hour (3 600 000 ms); the settings the harness writes into a project raise Claude Code's ceiling for a command's limit, `BASH_MAX_TIMEOUT_MS`, to that hour (user's choice, R1-15). | The session shows as working all along, the agent needs no new tool, and the settings are checked by tests. | The real run in the background: no limit, but a tool to read it, and a turn that ends with no question while it runs, which the waiting rule forbids. |
| D5 | The real run does not run the dry-run brick again. (planner's call) | The user approved what the dry run showed; the real run's step is the one that decides. | Running it again before the step. |
| D6 | The brick's text is passed whole, stdout then stderr, stripped; the contract asks for a few lines, readable on a phone. (planner's call) | The harness cannot know what is too long for the project's message; the brick owns its words. | A cap on the number of lines in `release.py`. |
| D7 | `release_step` is in the dry run's JSON only when the brick exists and printed something. (planner's call) | A project without the brick sees the dry run it had. | The key always there, `null` without the brick. |
| D8 | Slice 1 keeps both of its parts, the wait for a long step and the dry-run brick. (planner's call) | Both are small and edit the same steps of the same agent and the same section of `phase-protocols.md`; a third slice would cost a PR and a review for a few lines. | Three slices: the wait, the dry-run brick, the trial. |
| D9 | When the base moved since the approved dry run, step 3 goes back to step 1: a new dry run, its `release_step` shown, the question asked again. (planner's call) | The user never approves a commit whose release step they were not shown. | Asking again with the values of the error's detail, as today. |
| D11 | Nothing checks, before the real run, that the project's settings hold the hour. (planner's call) | A project receives the new agent by moving its harness, which runs the sync that writes the setting; `check_project.py` already reports a project whose sync is behind. | A settings check in step 3 or in `check_project.py`. |
| D10 | The sample project of the harness's tests keeps its bricks; the tests of `check_project.py` gain the new brick's `absent` line. (planner's call) | The sample is shared by the chain test and this repository's trial tests, which have nothing to do with the dry run. | Adding the brick to the sample. |

## Contracts

### New

- **Brick `scripts/project/release_dry_run.sh <version>`** (`bricks.RELEASE_DRY_RUN = "release_dry_run.sh"`):
  optional. Run by `release.py --dry-run` only, after the checks of the
  dry run (on the base, pulled, clean tree, nothing unpushed), from the
  main checkout, in the brick environment (`bricks.environment`), output
  captured, with the version the dry run would release. It says what the
  release step will do, in a few lines, changes nothing, and is quick:
  it runs inside the dry run, an ordinary command of the session, and
  starts nothing long. Exit 0: it has said it; 1: the release step would
  refuse, its output says why; 2: it could not run; any other code
  counts as 1, as for every brick.
- **The dry run's JSON** gains `release_step`, a string: the brick's
  output, stdout then stderr, each stripped, the empty ones dropped,
  joined by a newline; present only when the brick exists, exited 0 and
  printed something.
  `{"dry_run": true, "tag", "version", "head", "release_step"?}`.
- **Two dry-run errors** (exit 1, stdout one JSON object):
  - brick exit 1, or any code but 0 and 2 → `{"error": "the release step would refuse", "detail": <its output, joined as above>}`,
    or, when it printed nothing, `"<brick> failed (exit N)"`: the user is always told which file refused;
  - brick exit 2, or `OSError` when it starts →
    `{"error": "the release step's dry run failed", "detail": "<brick> failed (exit N)[: <output>]"}`
    or `"<brick> could not run: <exc>"`.

### Changed

- **`sph-release` agent**: step 1 shows `release_step`, when there is
  one, with the tag and the head, before it asks "Proceed with this
  release?". The two dry-run errors are errors of step 1, reported with
  their `detail`; `Try again` runs the dry run again once their cause is
  fixed, `Stop here` ends the release. Step 3 runs the real run with a
  time limit of 3 600 000 ms (D4), and, when the base moved since the
  approved dry run, goes back to step 1 (D9). A real run stopped by its
  limit is reported by step 4 as a failed release, with what it left
  (it may have committed, pushed or tagged already): the `state` of
  `release.py --state <tag>`; never rerun.
- **`release.py --state <tag>`**: alone (with another argument: `bad
  arguments`, exit 2), reads on the base of the settings, and changing
  nothing, what the release of `<tag>` left: `{"tag", "state"}`, the
  `state` of a failed release; exit 0. Bad settings: exit 2, as the
  other runs. When origin cannot be asked, `state.remote_tag` says that
  the tag's presence on GitHub is unknown
  (`"unknown: GitHub could not be reached"`), never that it was not
  pushed.
- **`SPHarness/install/claude-settings.json`** gains
  `"env": {"BASH_MAX_TIMEOUT_MS": "3600000"}`.
- **`sync_project.py`**, `.claude/settings.json`: the harness's keys of
  `env` are written as the original says, but a number there is a floor:
  a project's higher number stays (a longer limit it chose), written as a
  string, the type Claude Code reads; every other
  key of the project's `env` keeps its value and its place.
- **`check_project.py`**: `OPTIONAL_BRICKS` gains
  `release_dry_run.sh` → "the dry run of a release says nothing of the release step".

## Design

- `bricks.py`: the constant, and the brick in its docstring's list.
- `release.py`: after `prepare(base)` and only with `--dry-run`, find
  the brick (`bricks.find`); when it exists, run it with `version`
  through `bricks.run(..., tree=main_dir, capture=True)` and map its exit
  code as in the contracts. `read_project` is unchanged: the dry-run
  brick is optional. The join of the output and the failure's detail
  are `run_step`'s, shared by both bricks, not a second copy. The
  docstring states the brick, the key and the two errors.
- `sph-release.md.j2`: the changes of step 1 and step 3. The words
  stay generic: "the release step may run long".
- `check_project.py`: the entry of `OPTIONAL_BRICKS`.
- `claude-settings.json` and `sync_project.py` (`_settings`): the `env`
  key, merged as above, beside `autoMemoryEnabled`.
- Docs: `SPHarness/docs/install.md`, the row of `.claude/settings.json`
  in the table of what the sync writes: the harness's keys of `env`. `SPHarness/docs/project-scripts.md` — the count of bricks
  ("up to four"), the table row, "What every brick can count on" (the
  dry-run brick also runs from the main checkout: the counts of
  "the two others" and "the three others"), "What every brick must do"
  (its output is shown in the dry run's JSON: the count of exceptions),
  "What the harness does around them" (the dry run; a release step of
  any length; the clean tree), and the example's closing sentence (it
  has no dry-run brick either). `SPHarness/docs/phase-protocols.md`,
  `release`: what the dry run shows, that it may refuse, that the real
  run is waited for, and step 3's return to the dry run.

## Acceptance criteria

- **AC-1** A dry run on a project whose `release_dry_run.sh` exits 0 and
  prints text returns exit 0 and the usual JSON plus `release_step`
  holding that text; the brick was given the version; nothing is
  committed, tagged or pushed. Verified by: a new test in
  `SPHarness/tests/test_release.py`.
- **AC-2** A dry run on a project without the brick, or whose brick
  prints nothing, has no `release_step` key; its JSON is otherwise as
  before. Verified by: a new test in `SPHarness/tests/test_release.py`,
  and the existing dry-run tests still green.
- **AC-3** The brick's exit 1 makes the dry run exit 1 with
  `the release step would refuse` and its output in `detail`; stdout is
  one JSON object whatever the brick printed. Verified by: a new test in
  `SPHarness/tests/test_release.py`.
- **AC-4** The brick's exit 2, or a brick that cannot start, makes the
  dry run exit 1 with `the release step's dry run failed`; an exit code
  other than 0, 1 and 2 is `the release step would refuse`. Verified by:
  a new parametrized test in `SPHarness/tests/test_release.py`.
- **AC-5** The real run never starts the dry-run brick. Verified by: a
  new test in `SPHarness/tests/test_release.py`.
- **AC-6** The rendered `sph-release` agent tells, in step 1, to show
  `release_step` with the tag and the head, and to report the two
  dry-run errors with `Try again` / `Stop here`; in step 3, to run the
  real run with a time limit of 3 600 000 ms (D4), and to go back to step 1 when
  the base moved since the approved dry run; in step 4, to report a run
  stopped by its limit as a failed release, with the `state` of
  `release.py --state <tag>`, never rerun. Verified by:
  `test_release_asks_its_approval_through_the_tool` in
  `SPHarness/tests/agents/test_waiting_rule.py`, its fragments updated
  ("ask again, the same way" gives way to the return to step 1).
- **AC-7** `check_project.py` reports a missing `release_dry_run.sh` as
  `ok`, absent, "the dry run of a release says nothing of the release
  step". Verified by: `test_an_absent_optional_brick_is_ok_and_says_what_it_means`
  and `test_a_complete_project_lacks_nothing_and_stays_as_it_was` in
  `SPHarness/tests/test_check_project.py`, whose expected lines gain it
  (D10).
- **AC-8** `project-scripts.md` and `phase-protocols.md` describe the
  brick, the dry run's text and errors, and the real run's hour;
  `install.md` the harness's key of `env`. Verified by: the pre-commit
  run (doc links) and the review.
- **AC-9** The sync writes `env.BASH_MAX_TIMEOUT_MS = "3600000"` into
  `.claude/settings.json`, keeps every other key of the project's `env`
  and a higher value of that key, written as a string,
  and finds nothing more to write on its next run; the original holds
  the key. Verified by: `SPHarness/tests/test_sync_project.py`, the test
  that merges a project's own `env` (its expected `env` gains the key),
  and a test in `SPHarness/tests/agents/test_claude_settings.py` that the
  original's ceiling is at least the limit the release agent gives its
  real run.

- **AC-10** `release.py --state <tag>` prints the tag and the `state`
  of what the release left (tree, unpushed commits, local and remote
  tag), exit 0, and neither pulls, renders, runs a brick, commits, tags
  nor pushes; with another argument it is `bad arguments`, exit 2. When
  origin cannot be asked, its `remote_tag` is unknown, never empty.
  Verified by: `test_the_state_of_a_stopped_release_is_read_without_changing_anything`,
  `test_a_tag_that_origin_cannot_be_asked_about_is_unknown_never_unpushed`
  and `test_the_real_run_needs_the_approved_dry_run` in
  `SPHarness/tests/test_release.py`.

## Task breakdown

1. `SPHarness/scripts/bricks.py` — the constant and the docstring.
2. `SPHarness/scripts/release.py` — the dry-run brick, its mapping, the
   docstring. Tests first: `SPHarness/tests/test_release.py` (AC-1 to AC-5).
3. `SPHarness/scripts/check_project.py` and
   `SPHarness/tests/test_check_project.py`: the two tests of AC-7;
  `SPHarness/tests/_sample.py` unchanged (D10).
4. `SPHarness/scripts/agent_templates/sph-release.md.j2` and
   `SPHarness/tests/agents/test_waiting_rule.py` (AC-6).
5. `SPHarness/install/claude-settings.json`,
   `SPHarness/scripts/sync_project.py`, their tests (AC-9).
6. `SPHarness/docs/project-scripts.md`,
   `SPHarness/docs/phase-protocols.md`, `SPHarness/docs/install.md`
   (AC-8).

## Out of scope

- What a project's release step does: this repository's trial is
  slice 2.
- A progress report for the release step; a limit of the project's
  own choosing.
- The release workflow, the tag, the publication.

## Risks

- A long step widens the window in which `origin` may move between the
  pull and the push of the base: the push is then refused and reported
  with `state`, as any failed push is today.
- The hour is proven by the settings and the agent's text only; slice
  2's first real release is the first run of a long step. A release
  step longer than an hour is stopped while it runs: `release.py` runs
  the step before it commits, tags or pushes, so nothing is published;
  what the step wrote stays in the tree, and the next dry run refuses
  it as unclean until it is put back.
- Claude Code applies a project's `env` once the user trusts the
  folder, and reads `.claude/settings.json` from the session's
  directory: the release runs on the main checkout, which holds it.

## Split

The harness has to wait for a long release step before this
repository's release step can run the trial, else every release would
stop; the method keeps slice 1 in the task's own target, so the issue
was relabelled `target:product` and the trial is slice 2. The issue was
opened as "A publication tries the harness on every listed project first".

Follow-ups handed over: none

| Slice | Issue | Delivers | Blocked by |
|---|---|---|---|
| 1 — A release waits for a long release step, and its dry run says what the step will do | #16 | the harness waits up to an hour for the real run; an optional dry-run brick says what the step will do | — |
| 2 — A publication tries the harness on every listed project first | #18 | this repository's release step tries the harness on every listed project | #16 |

### Brief of slice 2 — A publication tries the harness on every listed project first

Labels: `kind:feature,target:factory`

#### Why this exists

A publication sends to every project the changes of several tasks at
once. Nothing checks that this version works on the maintainer's real
projects before it goes out: the trial of a change on projects,
`scripts/try_harness.py`, runs during a task only when there is a reason
to (`docs/project/rules.md`, "Tests"). Running it in every task would
repeat the projects' tests for changes that leave together anyway. The
harness now waits up to an hour for a release step, and its dry run
shows what an optional brick, `scripts/project/release_dry_run.sh
<version>`, says the step will do (exit 1 there: the release step would
refuse, and no release is offered).

#### Scope

- `scripts/project/release.sh` writes the version into
  `SPHarness/VERSION`, then runs `try_harness.py` on every project of the
  list, `.trial/projects` of the main checkout, with the main checkout's
  harness: the tree tried is exactly the one published. On a failure it
  puts the previous version back, so the tree stays clean, and exits 1
  with each project and the steps that failed, plus the path of the
  whole log: short enough to read on a phone. The trial itself is not
  changed: the release step keeps only the lines of its output that name
  a project's result and a failed step, and leaves out the indented
  output tails, which stay in the trial's log.
  Nothing is then committed, tagged or published.
- No list, or a list with no project, refuses too (exit 1), with a
  message that says why and where the list goes. There is no way to
  publish without the trial: the maintainer releases from a machine that
  has the list (the maintainer's decision, taken while planning the
  harness's part).
- `scripts/project/release_dry_run.sh` says that the trial will run, on
  how many projects, without running it; exit 1 when there is no list.
- The brick's rules hold (`SPHarness/docs/project-scripts.md`): it starts
  a script of this repository on its own interpreter
  (`.sph/venv/bin/python`, as `verify.sh` does), never commits nor
  pushes.
- `docs/project/rules.md`, "Tests", and `docs/project/context.md`,
  "Publishing", say when the trial runs: at each publication, and during
  a task only when the need came from a project, when the task declares
  a case 2, or when the maintainer asks.
- Out of scope: changing the trial itself; running it in CI (CI does not
  have the projects); moving each project to the published version.

#### Done when

- Tested on sample projects, as the trial's own tests are
  (`scripts/tests/_trial.py`): a release step refused on a failing
  project, with the version put back; one refused with no list; one that
  passes and leaves only the version changed; the dry-run brick's line
  with and without a list.
- The first real release with the trial ends in the release session's
  report, released or refused: it is the first release step long enough
  to need the harness's longer wait, which until then has been proven
  by the agent's text and its tests only.
- `docs/project/rules.md` and `docs/project/context.md` say when the
  trial runs.
