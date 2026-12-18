# HAR-18 — A publication tries the harness on every listed project first

Slice 2 of HAR-16 (its story, section `Split`).

## Problem

A publication sends to every project the changes of several tasks at once.
Nothing checks that this version works on the maintainer's real projects before
it goes out: the trial, `scripts/try_harness.py`, runs during a task only when
there is a reason to (`docs/project/rules.md`, "Tests"). The release step,
`scripts/project/release.sh`, writes the version and nothing else.

HAR-16 made the release wait up to an hour for its step, and gave the dry run an
optional brick, `scripts/project/release_dry_run.sh <version>`, that says what
the step will do. HAR-11 made the heavy runs of `verify.py` take turns on a
machine, through one lock; the trial, which runs several projects' tests, does
not take it yet.

The trial's list of projects is a file of its own, `.trial/projects`, beside what
the tool makes; the machine's other local choices go to `.sph/settings.local.json`.

## Goal

- This repository's release step tries the harness of the main checkout, with the
  version it is about to publish, on every listed project. A failed trial, or no
  list, refuses the release: the version is put back, nothing is committed, tagged
  or published, and the refusal is short enough to read on a phone.
- The release's dry run says that the trial will run, on how many projects; with
  no list it refuses.
- The trial takes the machine's lock of heavy runs, so that a release and a task's
  checks never load the machine at once.
- The list moves into the machine's own settings, `.sph/settings.local.json`, under
  the key `trial_projects`; `.trial/` keeps only what the tool makes.
- The trial's throwaway copies are made in the system's temporary space, outside
  this repository's checkout (D14).
- `docs/project/rules.md` and `docs/project/context.md` say when the trial runs and
  where its list goes.

Nothing in `SPHarness/` changes.

## Decisions

| ID | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | The trial takes the machine's lock once, for the whole run, every project back to back (user's choice, intake). | As `verify.py` does: taken once, held to the verdict; the release's trial is not interrupted by a task's checks. A task's pre-commit run started meanwhile waits for the whole trial, and gives up after 45 minutes, asking the user. | The lock taken and released around each project: a task may slip in between, but the release may wait several times and pass its hour. |
| D2 | `SPHarness/` is not changed: the trial names itself through the lock's mode, `trial`, so the waiting line of another run reads `waiting for pid <N> (verify.py trial in <tree>) …` (user's choice, intake). | The lock code's holder text always starts with `verify.py`; changing it is a harness change, published to every project, for one word. | A program name given to `verify_lock.turn` (a harness change in this factory task); the same plus a follow-up issue. |
| D3 | Before the PR, the implementer runs the release step by hand from the worktree, on the real list, reports the result to the user and puts the version back. The issue's "first real release" is a risk to watch, not an acceptance criterion: it can only happen after the merge (user's choice, intake). | The step is proven on the real projects before the merge; the hour's wait is proven at the first `/sph-release`. | A criterion checked after the merge, which the code review cannot verify; tests on sample projects only. |
| D4 | No list, or a list with no project, refuses the release: there is no way to publish without the trial. | The maintainer releases from a machine that has the list (the maintainer's decision, taken while planning HAR-16; the issue). | A release that skips the trial with a warning. |
| D5 | The work of both bricks is one script of this repository, `scripts/release_trial.py`, run on `.sph/venv/bin/python`: the list, the version written and put back, the trial, the report. The bricks check their argument and the interpreter, then `exec` it. (planner's call) | It reuses the trial's own reading of the list, groups each failed step under its project, and handles the signals in one process (R1-1); mypy and ruff check it. | The count, the filter and the version in bash: another reading of the list, the failed steps printed before their project, and a bash trap that runs only once its foreground child has ended. |
| D6 | The list is read by the trial's own function: a list that the trial would refuse (D10) refuses the dry run and the release too. (planner's call) | The dry run says what the step will do; a count alone would approve a list that the trial then refuses. | Counting the entries without checking them. |
| D7 | Every way the release step does not pass — no list, a step failed (the trial's exit 1), nothing could be tried (2: the lock given up, the environment missing), the step stopped by a signal — is its exit 1, the version as it was. (planner's call) | The release is refused in every case; an exit 2 of the brick would read as "the release step could not run". | Passing the trial's exit code through. |
| D8 | The version is put back as it was before the step — its bytes, or no file when there was none — on a failure, and when the step receives SIGINT, SIGTERM or SIGHUP: the signal is passed to the trial, which removes its copies and ends; the version is put back after it, and the step exits 1 (R1-1). (planner's call) | The tree stays clean, so the next dry run does not refuse it; no trial is left running with the machine's lock and the tree's lock; the step can be stopped by the release's hour. | Putting the version back at once and leaving the trial to end alone; `git checkout -- SPHarness/VERSION`. |
| D9 | The lock is taken after the trial's argument checks, its reading of the list and its own lock of the tree, before the sweep of the leftovers and the first project. (planner's call) | A wrong call, a bad list, or a second run of the same tree is refused at once, without waiting. | The lock first, before any check. |
| D10 | The list is the key `trial_projects` of `.sph/settings.local.json` in the main checkout: a JSON list of absolute paths to each project's main checkout. `.trial/projects` is no longer read; `.trial/` keeps only what the tool makes (copies, patches, the log). With no key, the trial, the release step and its dry run name the file and the key (user's choice, during round 1). | One local settings file per machine for the user's choices (the API-credit choice of #22 goes there too); the harness ignores a key it does not know. Naming the file and the key makes a misspelled key seen at once. | The file `.trial/projects`. |
| D14 | The trial's throwaway copies go outside this repository's checkout, in the system's temporary space: `<temp>/sph-trial/<digest>/<name>`, the digest that of the tree's directory under `.trial/work/`. `.trial/` keeps the patches, each tree's lock and its log. The sweep also removes, in a tree's directory, the copies an older trial made there (user's choice, during implementation, after the hand run). | A project's tests may legitimately look for the harness's name in paths, to check that their commands leave the harness alone. This repository's main checkout carries that name, so a copy under it fails them whatever the harness: the hand run failed so, and every release would have been refused. The digest, not the tree's name: the main checkout's own tree, the one the release runs in, is named after the harness. | The copies left under `.trial/work/`, the project left to loosen its test; a place under the user's home. |
| D13 | The trial repeats the lock's warning on stderr, as `verify.py` does, just before its last `trial:` line (R1-5). (planner's call) | The warning stays where `verify_lock` prints it, and in the release step's merged stream it comes right before the `trial:` line. | On stdout through the trial's log. |

## Contracts

### New

- **The trial's list** (D10): the key `trial_projects` of
  `<main checkout>/.sph/settings.local.json`, a JSON list of strings, each an
  absolute path to a project's main checkout; a project's name is the last
  component of its path.
  - No key, or an empty list: no project. The message starts with
    `no project to try:` and names the file's absolute path and the key
    `"trial_projects"`, and what the value holds.
  - Refused, with a message that starts with the path of the file to fix: a local
    file that cannot be read, decoded or parsed, or is not a JSON object; a value
    that is not a list, or an entry that is not a string or not an absolute path;
    two projects of one name. The tracked `.sph/settings.json` is not read.
- **`scripts/project/release_dry_run.sh <version>`** — run from the main checkout
  by `release.py --dry-run`. It changes nothing and runs no project.
  - Exit 0: one line on stdout saying that the release step will first try the
    harness on the `<N>` projects of the list (the file and the key named), that it
    may run long, and that a failure refuses the release.
  - Exit 1 (the release step would refuse): no project, or a list refused (D6); the
    message of the list's contract.
  - Exit 2: `.sph/venv/bin/python` is missing (with the command that builds it), or
    no version given (usage on stderr).

### Changed

- **`scripts/project/release.sh <version>`** — run from the main checkout by
  `release.py`:
  1. reads the list; no project, or a list refused: the list's message, exit 1,
     nothing written, no trial started;
  2. writes `<version>` into `SPHarness/VERSION`;
  3. runs `scripts/try_harness.py` on every listed project, with the harness of the
     tree the brick is in;
  4. prints the report: in the order of the trial's merged output, for each project
     its result line (`<name>: ok` or `<name>: <K> failed`) followed, for a failed
     one, by its `  FAIL <step> — <reason>` lines; the trial's `trial: …` lines
     (they hold the log's path); the trial's lines that start with `error:` or
     `[verify] `. Nothing else: no step that passed or was skipped, no note, no
     indented output tail (those stay in the trial's log).
  - Exit 0: every project passed; `SPHarness/VERSION` is the only file that git sees
    changed.
  - Exit 1: step 1 refused, or the trial exited non-zero (D7); `SPHarness/VERSION`
    is as it was before the step (D8).
  - Exit 2: no version given, or `.sph/venv/bin/python` missing; nothing written.
  - SIGINT, SIGTERM or SIGHUP during the trial: passed to the trial, waited for;
    then `SPHarness/VERSION` is put back, exit 1 (D8).
- **`scripts/try_harness.py`**:
  - **The list** is read from `.sph/settings.local.json` (the list's contract), no
    longer from `.trial/projects`. No project: the message of the list's contract,
    on stdout, exit 2, nothing created under `.trial/`. A list refused: `error:` and
    the message on stderr, exit 2. `--project` reads no list. Its docstring and
    `--help` say where the list goes.
  - **The lock**: every run that reaches its projects (`--project` and `--patch`
    runs included) takes the machine's lock of heavy runs,
    `verify_lock.turn("trial", <its tree>)`, once, after its argument checks, its
    reading of the list and its own lock of the tree (D9), and holds it until its
    last line (D1). Its children inherit `SPH_VERIFY_LOCK_HELD`, as those of
    `verify.py` do.
    - Held by another run: `verify_lock`'s waiting line on stderr, then the trial
      starts once the lock is free.
    - The wait given up (`verify_lock.GaveUp`, its line already printed): exit 2,
      no project tried.
    - A lock that cannot be had: `verify_lock`'s warning line on stderr at the
      start, and the same line again on stderr just before the last `trial:` line,
      so that it is the last line on stderr (D13).
  - **The copies** (D14): each project's copy is `<temp>/sph-trial/<digest>/<name>`,
    `<temp>` the system's temporary space (`tempfile.gettempdir()`), `<digest>` the
    first 16 hex digits of the SHA-256 of the tree's directory under `.trial/work/`.
    The tree's lock and `last.log` stay in that directory. The sweep removes the
    copies of its own tree and of every tree whose lock is free, in both places.
    The `worktree` step adds the copy with `--force`: a registration of that path
    whose directory the temporary space lost is replaced, and no other.
  - **An unforeseen error** (an exception that the trial does not handle): one line
    `error: <type>: <message>` on stderr, the traceback in `last.log`, then the last
    `trial:` line; exit 1.
  - Its other output and exit codes are unchanged; its docstring says when it takes
    the lock and where the copies go.

## Design

- **`scripts/try_harness.py`**: `listed()` reads the key (D10) instead of the
  file; the constant `PROJECTS` gives way to the key's name and the local file's
  path. `import verify_lock`; the lock around the sweep and the projects (D1, D9);
  `GaveUp` → exit 2; a `Turn.warning` repeated before the last `trial:` line (D13).
  `copies(directory)` gives the copies' place (D14), used by the run and the sweep.
- **`scripts/release_trial.py`** (new, standard library and the trial's module):
  two verbs, the dry run's line and the run.
  - The list: `try_harness.main_checkout()` and `try_harness.listed()` (D6).
  - The run: the list checked first; the previous `SPHarness/VERSION` kept (its
    bytes, or that it did not exist), the new one written; `scripts/try_harness.py`
    started as a child on the same interpreter, stdout and stderr merged, its lines
    read in order and filtered into the report; exit 0 when the trial exited 0,
    else the version put back and exit 1 (D7). On SIGINT, SIGTERM or SIGHUP it
    passes the signal to the child, waits for it, puts the version back and exits 1
    (D8).
- **`scripts/project/release.sh`** and **`scripts/project/release_dry_run.sh`**:
  check the version argument and `.sph/venv/bin/python` (exit 2, as `verify.sh`
  does), then `exec` the verb, so that a signal sent to the brick reaches the
  script. Their header comments say what they do and their exit codes.
- **Tests.**
  - `scripts/tests/_trial.py`: `Tree.list_projects` writes the key into
    `<main>/.sph/settings.local.json`; `make_tree` also copies
    `release_trial.py` and both bricks, and its `.gitignore` holds `.trial/`,
    `__pycache__/`, `.sph/venv` and `.sph/settings.local.json`.
  - The release step's tests that reach the trial start the brick in the test's
    isolated `os.environ`, as `Tree.start` does, never through `conftest.run`, whose
    environment keeps the real `HOME` (R1-2).
  - `scripts/tests/conftest.py`, `_isolated`: removes `SPH_VERIFY_LOCK` and
    `SPH_VERIFY_LOCK_HELD` from the environment (its `HOME` is the test's), so that
    no trial of a test takes, or skips, the lock of the run that started the tests.
  - `test_a_live_run_is_left_alone` gives the second tree a lock file of its own:
    it stays about the tree's lock and the copies (R1-3).
  - `conftest.py`, `_isolated`: the system's temporary space is the test's own
    (`TMPDIR`), so that the copies of a test stay in its directory; `Tree.copies`
    asks the trial's `copies()`.
- **Docs.** `docs/project/rules.md`, "Tests": every publication runs the trial on
  all the listed projects through the release step, which refuses without the list;
  during a task, only in the three cases already listed; the trial takes the
  machine's lock of heavy runs. "The list": the key `trial_projects` of
  `.sph/settings.local.json` in the main checkout, its value, and that a machine
  with no list cannot release; `.trial/` holds the patches, the lock and the log, the
  copies are in the system's temporary space (D14).
  `docs/project/context.md`, "Publishing": the release step writes the version,
  tries the harness on every listed project and puts the version back on a failure;
  the dry-run brick says it first.

## Acceptance criteria

- **AC-1** — On a tree whose list holds one sample project that passes, the release
  step exits 0, `SPHarness/VERSION` holds the new version, `git status --porcelain`
  shows only `SPHarness/VERSION`, and the output holds `<name>: ok` and the
  `trial:` line, with no `ok`, `skipped` or `note:` line of a step. Verified by: a
  new test in `scripts/tests/test_release_brick.py`.
- **AC-2** — On a tree whose harness fails a step of the sample project, the release
  step exits 1, `SPHarness/VERSION` is as it was (and absent when it was absent),
  and the output holds `<name>: 1 failed`, then the `  FAIL <step> — ` line, the
  `trial:` line with the log's path, and none of the indented output tail. Verified
  by: new tests in `scripts/tests/test_release_brick.py`.
- **AC-3** — With no key, and with an empty list, the release step exits 1, its
  output names the local file and `"trial_projects"`, it starts no trial and leaves
  `SPHarness/VERSION` as it was; with no version given it exits 2 and writes
  nothing. Verified by: `scripts/tests/test_release_brick.py`, the current tests
  rewritten and new ones.
- **AC-4** — The release step sent SIGTERM while the trial runs exits 1 once the
  trial has ended, with `SPHarness/VERSION` put back, no trial process left, the
  project's copy removed, and a new trial of the same tree runs at once. Verified
  by: a new test in `scripts/tests/test_release_brick.py`.
- **AC-5** — The dry-run brick, with a list of two projects, exits 0 and its line
  names 2 projects and the local file, and runs no project; with no key, or a list
  the trial refuses, it exits 1 and names the local file. Verified by: new tests in
  `scripts/tests/test_release_brick.py`.
- **AC-6** — While another process holds the machine's lock, the trial prints the
  waiting line on stderr and tries its first project only once the lock is free.
  Verified by: a new test in `scripts/tests/test_try_harness.py`.
- **AC-7** — A trial whose wait is given up (the limit shortened in the test)
  exits 2 and tries no project; a trial with a lock that cannot be had (a relative
  `SPH_VERIFY_LOCK`) prints the warning line on stderr at the start and again as its
  last stderr line, and runs. Verified by: new tests in
  `scripts/tests/test_try_harness.py`.
- **AC-8** — The trial reads its projects from `trial_projects` of
  `.sph/settings.local.json`: with no key, or an empty list, it exits 2 with the
  message of the list's contract (naming the file and the key); a value that is not
  a list, a relative path, two projects of one name, and a broken local file are
  each refused, exit 2, naming the file. Verified by: `scripts/tests/test_try_harness.py`,
  `test_nothing_to_try` and the tests of the list rewritten, and new ones.
- **AC-9** — `docs/project/rules.md` and `docs/project/context.md` say when the
  trial runs (at each publication, through the release step, which refuses without
  the list; during a task, in the three cases), where its list goes (the key, the
  file) and that it takes the machine's lock; `try_harness.py`'s docstring and
  `--help` say where the list goes and when it takes the lock. Verified by: manual
  check (named: "the docs").
- **AC-11** — A trial made from a main checkout named after the harness passes on a
  project whose checks fail when their working directory's path holds the harness's
  name: its copies are made in the system's temporary space, in no path that holds
  that name, and removed after the run; a copy that a killed run left there is swept
  by the next run of another tree (D14). Verified by:
  `scripts/tests/test_try_harness.py`, a new test, and
  `test_a_leftover_of_a_killed_run_is_removed` with the copies' new place.
- **AC-10** — Before the PR, the implementer runs `bash scripts/project/release.sh
  <a version>` from the worktree on the real list, reports its output to the user,
  and puts `SPHarness/VERSION` back (D3); nothing of a project is written into the
  story, a commit or the PR. With no list on the machine, the line `Trial: not run —
  <why>` goes under `Risks`. Verified by: manual check (named: "the hand run").

## Task breakdown

1. **The trial: its list and the lock, tests first.** Files:
   `scripts/tests/conftest.py`, `scripts/tests/_trial.py` (`list_projects`),
   `scripts/tests/test_try_harness.py` (`test_nothing_to_try`, the tests of the
   list, `test_a_live_run_is_left_alone`, new tests), `scripts/try_harness.py`
   (AC-6 to AC-8; AC-9's docstring and `--help`).
2. **The release step and its dry run, tests first.** Files:
   `scripts/tests/_trial.py` (`make_tree`), `scripts/tests/test_release_brick.py`,
   `scripts/release_trial.py`, `scripts/project/release.sh`,
   `scripts/project/release_dry_run.sh` (AC-1 to AC-5).
3. **The docs.** Files: `docs/project/rules.md`, `docs/project/context.md` (AC-9).
4. **The copies outside the checkout** (D14, AC-11), tests first. Files:
   `scripts/tests/conftest.py`, `scripts/tests/_trial.py` (`Tree.copies`),
   `scripts/tests/test_try_harness.py`, `scripts/tests/test_release_brick.py`,
   `scripts/try_harness.py`, `docs/project/rules.md`, `.gitignore`.
5. **The hand run** (AC-10), on the list the maintainer's machine already holds as
   the key `trial_projects` of the main checkout's `.sph/settings.local.json`.
   Files: none tracked.

## Out of scope

- Changing the trial, but for its list, the lock and the place of its copies (D14);
  changing `SPHarness/`, the lock's holder text or its 45-minute limit included (D2).
- Running the trial in CI (CI does not have the projects).
- Moving each project to the published version.
- Moving an existing `.trial/projects` into the key by a script: the message says
  where the list goes (D10).

## Risks

- The release session waits an hour. A trial that waited for the lock (up to 45
  minutes) and then runs long can pass it: Claude Code stops the release while its
  step runs, so nothing is committed, tagged or published; the step passes the
  signal to the trial and puts the version back (D8), unless it is killed outright,
  and then the next dry run refuses the tree as unclean until it is put back.
- While the trial runs, every task's pre-commit run on the machine waits; one that
  waits 45 minutes gives up and asks the user (D1).
- Another run waiting for the trial reads `verify.py trial in <tree>` as the holder
  (D2).
- The first real release is the first release step long enough to need the hour's
  wait, which until then is proven by the agent's text and its tests only (D3).

## Notes for the implementer

- `.gitignore`: the comment above `.trial/` still says it holds this machine's
  projects; after D10 it holds the trial's patches, copies and log, and the list is
  the key `trial_projects` of `.sph/settings.local.json` (already ignored). Change
  the comment, outside the harness's generated block.
- `SPHarness/VERSION` is put back whatever happens to the step's stdout: when the
  release's hour kills `release.py`, the step's reader, writing the report raises
  `BrokenPipeError`, which must stop neither the wait for the trial nor the
  restore (D8).
- The hand run (AC-10) runs in the foreground with a time limit of 3600000 ms, as
  the release agent runs its step; a run stopped by the limit is reported as such,
  and `SPHarness/VERSION` is checked afterwards.

## Follow-ups

### Found during implementation

- D-1 — The interruption test checks the step's child after killing it —
  `test_an_interruption_leaves_nothing` in `scripts/tests/test_try_harness.py` kills
  the child's group in its `finally` before `assert gone(child)`, so that check
  cannot fail: a trial that leaves a step's child running on SIGINT or SIGTERM
  would pass it. Free.
