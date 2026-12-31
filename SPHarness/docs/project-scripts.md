# The project's bricks

Read this to write what a project provides to the harness, or to change
it. The harness calls the project, never the other way: the project
gives what only it knows in up to five shell scripts, its *bricks*, in
`scripts/project/`. The harness runs them, and owns everything around
them: the order of the checks, its own tests, the verdict. What is behind
a brick is the project's: another environment, another language.

| Brick | Does | Run by | Without it |
|---|---|---|---|
| `verify.sh check` | lint, format, types: no test | `verify.py --commit`, `--full` | exit 2, the message names the file |
| `verify.sh test <paths>` | the named test files, directories or node ids | `verify.py --quick` | the same |
| `verify.sh test-impacted` | the tests the change set can affect; more is allowed, less is not | `verify.py --commit` | the same |
| `verify.sh test-all` | the whole suite, with the project's coverage rule | `verify.py --full` | the same |
| `worktree.sh <main checkout> <worktree>` | what a fresh worktree takes from the main checkout | the setup | nothing to do |
| `after_merge.sh <worktree>` | what the main checkout does after a merge | `verify.py --after-merge`, by the finish | nothing to do, nothing printed |
| `release.sh <version>` | writes the version (`YYYY.MM.DD.N`) in the project's files | `release.py` | the release is refused |
| `release_dry_run.sh <version>` | says, in a few lines, what `release.sh` will do with that version, and whether it would refuse (exit 1); changes nothing, and is quick | `release.py --dry-run` | the dry run says nothing of the release step |

## What every brick can count on

- **How it starts**: `bash <brick> <arguments>`. No executable bit and no
  first line are needed. It starts what it wants.
- **Its directory** is the root of the tree: the checked tree for
  `verify.sh`, the new worktree for `worktree.sh`, the main checkout for
  the three others. `verify.sh` is the checked tree's own, so that a change
  of it is checked by itself; the four others are the main checkout's.
- **Its environment** is the caller's, without the harness's: the `bin`
  of `.sph/venv` is not on `PATH`, `VIRTUAL_ENV` is not `.sph/venv`, and
  no entry of `PYTHONPATH` is inside `SPHarness/` or `.sph/venv`. A brick
  takes its own interpreter and its own packages.

## What every brick must do

- **Exit** 0 when it passed, 1 when it failed, 2 when it could not run.
  Any other code counts as failed. A test or a check that fails is
  always 1, whatever the tool's own code: 2 is for a missing tool or a
  wrong call.
- **Refuse an unknown verb** (`verify.sh`): exit 2, with nothing done. A
  later version of the harness may bring one, and `check_project.py`
  ([install.md](install.md)) starts `verify.sh` with a verb that does not
  exist: one that runs its tests then would run them all.
- **Say how to rerun** what failed, at the end of its output. That of
  `verify.sh` is shown whole in CI only. On a developer's machine, `verify.py`
  shows the last 40 lines of a verb that did not pass; of one that passed, its
  last line, and before it the first 10 lines that hold "warning", in a longer
  word too, or the word "warn", with the count of the others. So end on a line
  that sums up the run, and write "warning" in a line that must be seen. The rest is in
  `.sph/verify/<mode>.log`, which the run names ([quality-gate.md](quality-gate.md),
  "What a run says"). A program that `verify.sh` leaves running can write no
  more one second after the verb has ended: send its output elsewhere. The output of the other bricks is shown as it is, with
  three exceptions below.
- **Leave the harness's tests out**: `test` and `test-all` never run
  `SPHarness/tests`, even when given a directory that holds it.
- **Never** choose the order of the checks, commit, push, call GitHub or
  start a file of the harness. Reading git is allowed.

## What changed: `SPH_BASE` and `SPH_CHANGED_FILES`

`check` and `test-impacted` get two variables from `verify.py --commit`:

- `SPH_BASE`: the full id of the commit to compare with, the merge-base
  of `HEAD` and the task's base. When the finish runs the gate in the main checkout,
  because a commit reached the base just before the merge, it is the commit before
  that merge: the change set is then the task's, on the base;
- `SPH_CHANGED_FILES`: the path of a UTF-8 file, one path per line,
  relative to the root, sorted: the committed, staged, unstaged and
  untracked changes, deleted files and both sides of a move included. It
  is empty when nothing changed, and deleted after the run.

Both are set, or neither. Without them, treat everything as changed: the
harness cannot tell (no base can be reached, or a changed path holds a
newline), or the run is another one (`--quick`, `--full`). A project that
does not want to choose ignores them.

A test may start the project's own gate: take the two variables out of
the environment once read, but keep `SPH_VERIFY_LOCK_HELD`, which tells
the gate that its parent holds the machine's lock: without it, the gate
waits for its own parent ([quality-gate.md](quality-gate.md), "The turns of
the heavy runs").

## Where the tests run: `SPH_TESTS_IN`

`test`, `test-impacted` and `test-all` get `SPH_TESTS_IN` from `verify.py`: `machine`,
or `docker` when the user chose a container for the tests that run before a commit
([harness-tests.md](harness-tests.md), "Where the tests run") and Docker answers. It
is always `machine` for `test-all`, and in a project that holds the harness as a
submodule. A project that has no container for its tests ignores it.

A signal that stops `verify.py` reaches `verify.sh` and all that it started, which then
have 8 seconds to end. A container is no child of the script that started it: a script
that starts one removes it when it is stopped.

## What the harness does around them

- **The gate** starts them from `verify.py`: which one in each run, in what order,
  under which lock, what stops the run and what gives the verdict are in
  [quality-gate.md](quality-gate.md), "The contract".
- **The setup** runs `worktree.sh` once, in a new or rebuilt worktree,
  after it has linked `.sph/venv` and before it pushes the branch; not in
  a worktree already set up. Its output goes to the setup's stderr. What a
  failure leaves: [phase-protocols.md](phase-protocols.md), "setup-task".
- **The finish** starts `verify.sh` too, by `verify.py --commit`, on a content that has
  not passed it: in the worktree before the merge, and in the main checkout after it
  when a commit slipped in ([phase-protocols.md](phase-protocols.md),
  "`finish-task`"). It reports the last line of `after_merge.sh`'s output; a
  failure is a warning. The brick prints one line that stands alone, and
  starts anything long in the background.
- **The dry run of a release** runs `release_dry_run.sh` after its own
  checks (on the base, pulled, a clean tree, nothing unpushed). Its
  output, stdout then stderr, is shown to the user before the approval,
  as `release_step` in the dry run's JSON. Its exit 1 refuses the dry run
  (`the release step would refuse`, its output as the `detail`, or the
  brick and its exit code when it printed nothing), and so
  does its exit 2 (`the release step's dry run failed`): no release is
  offered. The real run does not run it again. It runs inside the dry
  run, an ordinary command of the session: it starts nothing long.
- **The release** runs `release.sh` on a clean tree, then compares the base
  with the approved commit again, here and on origin: a commit that reached
  it during the step refuses the release, and so do a checkout that left the
  base and an origin that cannot be asked. What the step wrote is then set aside in one entry of
  `git stash`, which names the tag. Else it commits whatever the step
  changed, and pushes that commit on the base and under the tag together:
  origin takes both or neither. A commit that slipped in before it, in the
  checkout, publishes nothing. The session waits for it up to an hour: a
  step may run long; a step longer than that is stopped, and nothing is
  then committed or tagged (a run stopped after its step may have been:
  `release.py --state <tag>` reads what it left, and says when GitHub
  could not be reached to know whether the tag is there). Its output is shown only when it fails, in
  the `detail` of the release's JSON; nothing is then committed or tagged.
  What a failed or stopped step wrote stays in the tree: the next dry run
  refuses the tree as unclean until it is put back.
- **The publication** is what the project's workflows do on the tag. Once the
  release is sent, the session runs `release.py --wait <tag>`, which finds
  their runs by the tag: the workflow file has the name that the project
  wants. The release then ends on what became of it, with the link of a run
  that did not pass and the name of each workflow file that should have started
  and has no run. A project where no workflow starts on a tag waits
  2 minutes, then is told that nothing was expected
  ([phase-protocols.md](phase-protocols.md), "`release`").

The module that starts the bricks is `SPHarness/scripts/bricks.py`; the
setup's is `SPHarness/scripts/worktree-setup.sh`.

## An example

A project in Go, whose tests are fast enough to always run whole:

```sh
# scripts/project/verify.sh
verb="$1"
shift
case "$verb" in
    check)
        command -v golangci-lint >/dev/null || { echo "install golangci-lint"; exit 2; }
        golangci-lint run || { echo "rerun: golangci-lint run"; exit 1; }
        ;;
    test) go test "$@" || { echo "rerun: go test $*"; exit 1; } ;;
    test-impacted | test-all) go test -cover ./... || { echo "rerun: go test ./..."; exit 1; } ;;
    *) exit 2 ;;
esac
```

```sh
# scripts/project/release.sh
echo "$1" >VERSION
```

It has no `worktree.sh`, no `after_merge.sh` and no `release_dry_run.sh`:
there is nothing to do, and nothing to say before a release.
