# The quality gate in detail

Read this when a gate run fails in a way its output does not explain, or
before changing the gate or CI. This page describes the contract between
the harness and the project's checks and tests, the harness's environment, the
pre-commit run with the lane check and doc drift, and the harness's CI
workflow. The harness's own tests and checks are in
[harness-tests.md](harness-tests.md). What a project must hold for the
harness is another check, `check_project.py` ([install.md](install.md)). The
project's gate — its runs,
its own CI workflow — is described in the project's pages:
`docs/project/rules.md` "The quality gate" and, when the project has one,
`docs/project/quality-gate.md`. The rules every phase follows are in
[rules.md](rules.md) and `docs/project/rules.md` "The quality gate";
`SPHarness/sph SPHarness/scripts/verify.py --help`, the project's gate's `--help` and
their module docstrings are the reference.

## The contract

The agents, the harness's scripts and CI call one entry point,
`SPHarness/scripts/verify.py`, never the project's gate by name. It runs the
harness's own checks and the project's bricks, the scripts of
`scripts/project/` in the tree it checks; their interface is
[project-scripts.md](project-scripts.md).

| `verify.py` | Runs | Who runs it |
|---|---|---|
| `--quick <paths>` | `verify.sh test` on the project's paths, then the harness's tests on its own; a side with no path starts nothing | the agent, in the TDD loop |
| `--commit` | the checks, then the tests that the change set calls for ("The pre-commit run", below) | the agent, before every commit; `finish_task.py`, on a content that has not passed it, and in the main checkout when a commit slipped in before the merge |
| `--full` | `verify.sh check`, `verify.sh test-all`, then all the harness's tests, in their two runs. Not the lane check nor doc drift, which judge a change set | the user, or an agent on the user's request |
| `--after-merge <worktree>` | `after_merge.sh`; its output and nothing else | `finish_task.py`, in the main checkout after a merge |
| `--lane-check`, `--doc-drift` | one harness check alone, on the committed change set | CI: the `SPH Lane Check` job, and the `SPH Harness tests` job for doc drift |
| `--harness-tests` | all the harness's tests in a copy of `SPHarness/` alone, measured and held to their coverage floor, then the project checks in the tree | CI's `SPH Harness tests` job; a project's release |
| `--harness-checks` | ruff and mypy on `SPHarness/`, then `--harness-tests` ([harness-tests.md](harness-tests.md), "The harness's own checks") | the release workflow of the harness's own repository; whoever works on the harness |

Which runs take turns, on the machine's lock: "The turns of the heavy runs", below.
Where the tests of `--quick` and `--commit` run, on the machine or in Docker:
[harness-tests.md](harness-tests.md), "Where the tests run".

A path of `--quick` inside `SPHarness/tests` is the harness's. A directory
that holds it goes to the harness, and also to the project unless it is
inside `SPHarness/`: `.` goes to both, `SPHarness` to the harness. Another
spelling of these paths (a link, another letter case) is recognized.

Where each check lives:

| The harness's (`SPHarness/scripts/`) | The project's (behind its bricks) |
|---|---|
| the order of the checks, the stop before the tests and the verdict (`verify.py`); the lane check (`lane_check.py`) and doc drift (`check_doc_drift.py`); every run of the harness tests, their selection (`harness_select.py`) and their coverage; the gate's base, its fetch and the change set (`change_set.py`); the check of the project's traces and the guards, which are harness tests | lint, types, the project's tests and their coverage, its CI workflow, what it does after a merge |

The dependency goes one way: the harness calls the project. No file of the
project imports or starts a file of the harness — but for a release
workflow, which may run the harness's own tests — and no module of the
harness imports one of the project's
(`SPHarness/tests/test_verify_project.py`).

### What a run says

`--quick`, `--commit`, `--full`, `--harness-tests` and `--harness-checks`
answer in a few lines, so that nobody cuts them with a pipe, which would hide
the exit code. A *part* is a command of the project, or a run of the harness's
tests or tools; the two runs of `--full`, `--harness-tests` and
`--harness-checks` are the parts `harness tests` and `project checks`; when the
tests of `--quick` or `--commit` run in Docker, the part `harness tests` is
followed by `tests of this machine`. Once a
part has ended, on stderr:

- **it passed** — `[verify] <part>: passed — <the last line it printed>`.
  Before it, its lines that hold "warning", in a longer word too
  (`DeprecationWarning`), or the word "warn", in any letter case, coloured or
  not, as they are: the first 10, then
  `[verify] <part>: and <n> more warnings`. The line that is quoted is not
  among them;
- **it did not** — `[verify] <part>: FAILED, the last 40 of its <m> lines:`
  (`could not run` in place of `FAILED`), then these lines; `its output:`,
  and all of it, when it has 40 lines or fewer. A measured run below its
  coverage floor is a part that failed.

The whole output of the parts is in `.sph/verify/<mode>.log` of the checked
tree (`quick`, `commit`, `full`, `harness-tests`, `harness-checks`): stdout and
stderr in the order they came, each part under the line `$ <its command>`. It
is written as the run goes: `tail -f` follows it. The next run of the mode puts
a new file in its place. Git ignores `.sph/verify/`, and the file goes with its
worktree. When it cannot be made, nothing starts: one `error:` line, exit 2.
One that cannot be written any more, on a full disk, stops nothing: a
`warning:` line says so at the end. `verify.py` writes it itself, from a pipe
that it gives to each part: a script that writes to `/dev/stderr` would empty a
file on Linux. It reads the pipe until all have closed it, for one second at
most after the part's command has ended: a script that sends what it prints
through another program (`exec > >(tee log)`) is whole, and a program left
running delays its part by that second only.

The lines of `verify.py` itself — the lane check, doc drift, the wait for the
lock, where the tests run, the temporary directory of a red run, which of the harness's tests run and why, the coverage figure, how to
rerun — are shown as they come. The run ends on these lines, each when there is
one: `[verify] whole output: .sph/verify/<mode>.log`, once a part has run; the
warnings of a run without the lock, or without the Docker that it was to use; the
rerun line; the verdict.

**A run that is stopped**, by Ctrl-C or by a signal that asks it to end
(`SIGINT`, `SIGTERM`, `SIGHUP`), passes the signal on to the part that runs and to all that this part
started, waits 8 seconds at most for their end, then kills what is left. Its last line
is `[verify] stopped by <signal>`, and it exits with 128 and the signal's number.
The temporary files of the harness's tests are deleted, those of a red run alone being
kept, for the tests that failed in their own body ([harness-tests.md](harness-tests.md),
"Where the tests run"): a run that was stopped has no result to read. The deletion may go on for a few
seconds after the last line.
A `SIGKILL` cannot be passed on: a part then goes on to its own end.

**In CI** (`CI` or `GITHUB_ACTIONS` is set to a true value), all the output is
shown as it comes and no file is written: the job's log is the only place where
it is read.

**The times.** A green `--commit` that ran all of the harness's tests adds one JSON
line to `.sph/verify/times.jsonl` of the main checkout, which stays when the worktree
goes: `at`, its end, in UTC; `branch`; `where`, `docker` or `machine`, where the tests
really ran; `alone`, whether no other heavy run of the machine had a turn when they
started nor when they ended; `seconds`, what they took, the part `tests of this
machine` included and the wait for a turn left out. Two times are compared only when
both runs were alone, in the same place. Nothing is kept in CI, in a project that holds
the harness as a submodule, nor in a tree with no main checkout. A line that cannot be
written changes neither the verdict nor the exit code.

### The record of what passed

A green `--commit` replaces `.sph/verify/passed.json` in the checked tree
(`SPHarness/scripts/gate_record.py`): `content`, a hash of the files without the
neutral ones ([settings.md](settings.md), "`paths`"), and `base`, the name of the
branch that the change set was compared with. The hash is of the files, not of the
commit: the commit made from the checked files has the same one, and so has a later
commit that touches neutral files alone, such as the review ledger. The finish
merges a content with a record, and runs `--commit` itself on another one
([phase-protocols.md](phase-protocols.md), "`finish-task`").

It is not written, and the former record stays: in CI; when no base resolves; when
the content changed during the run; when a submodule holds files that are not
committed. A shell where `CI` or `GITHUB_ACTIONS` is set counts as CI: unset it there, or each
finish runs the gate and stops for want of a record. `--full` writes none: it checks neither the lane nor doc drift. No record
means one more run, never a merge that nobody checked.

**On the base, after a merge**, the finish runs
`GITHUB_BASE_REF=<the commit before the merge> SPHarness/sph SPHarness/scripts/verify.py --commit --branch <the task's branch>`
in the main checkout: the commit gives the change set, and `--branch` the task whose
story may hold the `Doc-OK` lines. The lane check does not read it, and passes on a
branch that is no task's. What the gate says there, and in the worktree, is in
`.sph/verify/finish.log` of the tree.

### The verdict

Of `--quick`, `--commit`, `--full` and `--harness-checks`:

- A check that fails, or could not run — the lane check, doc drift, `check`, or
  one of the harness's code — stops the run before any test. From the tests
  on, nothing stops the rest.
- The last line, on stderr, is `[verify] PASS` or
  `[verify] FAIL (<what failed>)`: each of `lane check`, `doc drift`,
  `check`, `test`, `test-impacted`, `test-all`, `lint`, `format`, `types`,
  `harness tests`, `tests of this machine` and `lock` (a wait that gave up) that did not pass, followed by ` could not run` when
  it could not. A run that stopped early adds `; no test was run`.
- When a project's test run failed, the line before says how to rerun:
  `SPHarness/sph SPHarness/scripts/verify.py --quick <paths>`.
- The exit code is 0 when all passed, 1 when something failed, 2 when
  something could not run and nothing failed. The harness's tests could
  not run only without the harness's environment or with a floor that
  cannot be read; any other red run is a failure.
- Settings that cannot be used, a wrong `tests_in` or `gate_runs_at_once` among them,
  stop the run before anything starts: one `error:` line, exit 2.

## The turns of the heavy runs

Every test run starts about as many workers as there are cores: too many runs at once
overload the machine. So the heavy runs of `verify.py` take turns, on one lock per
machine (`SPHarness/scripts/verify_lock.py`).

- **How many at once.** One, unless the setting `gate_runs_at_once` says more
  ([settings.md](settings.md), "`tests_in` and `gate_runs_at_once`"). The number counts every heavy run, wherever
  its tests go. The lock is shared by all the projects of the machine, and each
  run brings the number of its own project: a run whose number is 1 is always
  alone; where two numbers above 1 meet, the higher holds. A trial of the
  harness on real projects, and a release that takes the lock, are alone.
- **In turn.** Those that share the lock do not pass a run that waits to be
  alone. A project whose harness is older than this setting is alone once it
  holds the lock, but the others may pass it while it waits.

- **Which runs, and when.** Each takes the lock once, just before its
  first test, and holds it to its verdict: `--commit` and `--full` once their
  checks passed, before the project's tests, and through the harness's;
  `--harness-tests` once the harness's environment and the floor are read;
  `--harness-checks` once ruff and mypy passed and the floor is read. The
  checks before the tests never wait: a failing one is known at once.
  `--quick`, `--lane-check`, `--doc-drift`, `--after-merge`, and a run that
  stops before its tests, never take it nor wait.
- **Where.** `~/.cache/sph/verify.lock`, its directory made when missing:
  one per user account, the same for every project of the machine. The
  variable `SPH_VERIFY_LOCK`, set and not empty, names another file, a
  leading `~` being the home; a relative path, which would give each
  worktree its own lock, is no lock (the warning below). Beside it,
  `verify.lock.next` is held by the run whose turn is next,
  `verify.lock.alone` by those that wait to be alone, and
  `verify.lock.1`, `.2`, … by the runs that share. The
  lock is the operating system's (`flock`): the kernel frees it when its
  holder ends, killed included, so no lock is ever left behind.
- **Waiting.** While it holds the lock, a run writes who it
  is: its pid, its mode and its tree. A run that finds no turn free
  prints one line on stderr,
  `[verify] waiting for <a holder> to free the lock <file>: …`
  (`an unknown run` when the file cannot be read), and starts as soon as
  its turn comes. It names one holder, even when several share. One that finds a turn free says nothing.
- **Giving up.** A run that has waited 45 minutes stops waiting:
  `[verify] gave up waiting for the lock <file>: busy for <time>, now held by <the holder>`
  (the lock may have changed hands during the wait),
  no test is run, and it exits 2; the verdict of `--commit`, `--full` and
  `--harness-checks` is `[verify] FAIL (lock could not run; no test was run)`,
  and `--harness-tests` ends on the give-up line. The limit counts the
  wait only: once the lock is taken, the run's tests take the time they
  need. The implement agents give their pre-commit run an hour, and ask
  the user before running it again after a give-up.
- **The children.** The holder sets `SPH_VERIFY_LOCK_HELD` to the lock's
  path for the processes it starts. A run whose variable names its own
  lock file — a test that starts `verify.py`, a project's test that starts
  its gate — takes no lock and does not wait: it would wait for its own
  parent. A test that clears its environment keeps that variable.
- **A lock that cannot be had** — a file that cannot be opened or locked,
  a home that cannot be written — does not stop the run: one line on
  stderr, `[verify] warning: no lock <file> (<why>): …`, and the run goes
  on without it. The same line is printed again just before the
  verdict — before its rerun line, when a project's test failed — and at
  the end of `--harness-tests`, so that it is not lost above the rest.
- **The harness's tests** never touch the machine's lock: each test has a
  lock file of its own, through `SPH_VERIFY_LOCK`, and no ancestor's
  `SPH_VERIFY_LOCK_HELD` (`SPHarness/tests/conftest.py`).

## The harness's environment

The harness declares its own dependencies and its own Python;
the project's environment is the project's.

- **Its dependencies** — `SPHarness/scripts/requirements.txt`, each pinned:
  `jinja2` and `pyyaml`, which its scripts import; `pytest`,
  `pytest-xdist` and `pytest-cov`, which its tests need
  (`SPHarness/pytest.ini` passes `--cov-report`, which pytest refuses
  without `pytest-cov`). The tools that check the harness's own code, `ruff`
  and `mypy`, are pinned in a file of their own,
  `SPHarness/scripts/requirements-lint.txt`: a project that only uses the
  harness never runs them, and does not download them.
- **Its own Python** — the harness always runs on a Python of its own, in `.sph/python` of the
  main checkout, whatever the machine has: what becomes of the machine's Python never stops it.
  The setup downloads it there when it is not there yet, 50 MB or so, with a line that says it and no
  question. Any `python3` from 3.9 on starts the setup, macOS's own included; an older one is refused.
  The download is made by `uv`, which the `pip` of that `python3` fetches for the time of the
  command: nothing is installed outside `.sph/`, and a `uv` of the machine is not used.
  The harness takes the oldest Python of `.sph/python` that suffices. Git ignores the
  folder; one is about 70 MB.
- **Its minimum** is written once, `SPHarness/scripts/.python-version`: the setup reads it, and CI
  passes it to `actions/setup-python`. With two numbers, `3.14`, the newest 3.14 of the day is
  downloaded, and any 3.14 suffices. With three, `3.14.12`, that version is, and an older patch does
  not suffice: it is how a fix of Python reaches every project, at its next move. Such a version
  must be one that `actions/setup-python` and the image `python` of Docker, whose tag it is for the
  tests, already have. A project whose version is from before the harness had its own Python moves by
  hand, once ([install.md](install.md), "Move to another version"): it is then the new version that checks the Python.
- **To update that Python by hand, or to remove one that a newer minimum replaced** — nothing does it by
  itself, for a process at work may use it. When no task runs, delete `.sph/python` in the main checkout, then run the setup:
  the newest one comes back, and the environment is kept, or built again when it must be.
- **The rule** — the harness's interpreter of a tree, a worktree or the
  main checkout, is `<tree>/.sph/venv/bin/python`; no setting names another. Two
  files build the path: `SPHarness/scripts/harness_env.py`, for the scripts, and the
  launcher, below, for a shell. One environment per repository: the main
  checkout's `.sph/venv` is a directory, a worktree's a link to it, which
  `SPHarness/scripts/worktree-setup.sh` makes in every new worktree, by
  `harness_env.py --link <worktree>`, before the
  project's brick ([project-scripts.md](project-scripts.md)). Git ignores
  `.sph/venv`, and what a build sets aside beside it.
- **The setup** — `python3 SPHarness/scripts/harness_env.py --setup` builds the
  main checkout's `.sph/venv` on the harness's own Python, when it has
  none, then installs the requirements of the tree it runs in into it;
  run in a worktree, it then links the worktree's `.sph/venv` to it.
  Rerun, it updates: after a change of the requirements, run it again (it
  does not tell a stale environment from a fresh one). `--setup --lint`
  also installs the tools of `requirements-lint.txt`; `--setup` alone does
  not, and removes nothing. It refuses, exit 1
  and one `error:` line, a `python3` older than 3.9, a
  tree whose main checkout git cannot name, a worktree whose `.sph/venv`
  is not that link, and a failed or interrupted download, `venv` or `pip`: it can be run again. The harness alone is no
  such tree: with its own repository in `SPHarness/` and no `.git` in the
  directory around it or above, the environment is that directory's. On a new machine, and in a worktree made before
  the environment existed, `SPHarness/sph setup`, below, runs it with what comes next.
- **An environment of before** — one built on a Python of the machine, on one older than the minimum or
  on one that is gone is built again by the next setup, with a line that says why, and not before:
  until then it works as it did. The former one is set aside meanwhile, and put back when the build fails; the
  tools of `--lint` are kept. While it is built, a few seconds, a script of any worktree that
  starts then fails; another setup waits for its end. A move to another version runs the setup, so each project changes once,
  by itself.
- **On the CI of GitHub**, told by `GITHUB_ACTIONS=true`, the setup builds the environment on the Python that
  runs it, which the workflow has just installed: nothing is downloaded, and one older than the
  minimum is refused.
- **A setup in a worktree reaches every tree at once.** The environment is
  shared: what a task's own requirements ask is installed in the one that the
  main checkout and the other worktrees use, before the task is merged. After
  the merge, the main checkout so has what it needs. A task that is abandoned
  leaves the environment as it made it: `--setup` run in the main checkout
  puts back the versions that it pins there, and removes nothing.
- **Isolated from the project** — every start of the harness's Python has the options
  `-E -s`: no `PYTHON*` variable and no package of the home directory reaches it, so that
  a `yaml.py` on the project's `PYTHONPATH` breaks nothing. A start by module (`-m`) has
  `-P` too, which leaves out the current directory, often the project's root; pytest alone
  has not, since the tests that it runs are imported from there. The environment itself is
  not changed: what belongs to the project receives its own variables as they were.
- **The launcher** — `SPHarness/sph <script> [<arguments>…]`, a shell file, starts a script
  on the interpreter of the tree that holds it, whatever directory it is called from, with
  any `python` on the machine or none. The script takes its place: same directory, standard
  streams, environment and exit code. It is called by its own path: through a link made to the
  file itself, it says so and starts nothing. It has three codes of its own: 2 with no script;
  127 without the environment, whose line it says (below), or through such a link; and, for `setup_task.py` alone, for which
  it builds the missing environment first, by `python3`, 1 when it cannot.
- **The command of a machine** — `SPHarness/sph setup`, the one short form of the launcher, makes a checkout ready: the
  environment, the files of the submodule, the agents, then the project check
  ([install.md](install.md), "A new machine"). It is `SPHarness/scripts/setup_checkout.py`, which needs no environment: it starts
  on the tree's when its Python starts, else on a `python3` from 3.9 on. Exit 0 or 1 is the verdict of the project check;
  2 says that a step failed, or that no Python could start it, in a last line on stderr, `failed: <step> — <what to do>`.
  A script whose path is `setup` is started as `./setup`.
- **Who goes through it** — what a shell starts: every command that an agent or a person types
  ([harness-files.md](harness-files.md), "A command of the harness"), the doc drift and the harness's tests of
  the CI, the hooks of `.claude/settings.json` (the archive
  guard, [sessions.md](sessions.md)) and those of the agents that can be led
  (`led_phase.py`, [led-phase.md](led-phase.md)).
- **Who starts directly** — a script of the harness that starts another one, by
  `command` of `harness_env.py`: the doc-drift checker and the
  harness tests' runs that `verify.py` starts; the gate that the finish starts; the finish's and the
  release's render of main's agents, and the finish's `verify.py --after-merge`, on the main checkout's
  environment. `setup_task.py` gives the main checkout's interpreter to
  `worktree-setup.sh`, which adds the options. A move starts each script, of either version, on the main
  checkout's interpreter: the version moved to may have no environment beside it. With none there, both take the Python
  that runs them. When that one is too old for the version moved to, the environment is first built again, for that version.
- **What does not run on it** — a brick: it starts in the caller's environment
  without the harness's (`SPHarness/scripts/bricks.py`). Nor do the setup, above, `setup_checkout.py` and
  `adopt.py`, which build it and may start without it, nor `verify.py --lane-check` in CI, which needs no package.
- **A start outside it is said** — a script started by another Python, as by the former command
  `python SPHarness/scripts/…`, says it in one `warning:` line on stderr, with the command to use, and goes on
  (`warn_outside` of `harness_env.py`): its output, its arguments and its exit code are the same. "Outside" is any
  environment but a `.sph/venv`, whichever tree's. On a Python older than the minimum, most scripts stop on a
  syntax error before they can say it. What builds the environment, the lane check and the archive guard say nothing.
- **The re-run** — a start outside it may lack what the script needs. The scripts that import a package (`check_doc_drift.py`
  needs `yaml`; `render_agents.py`, and `next_step.py` and
  `setup_task.py`, which render in-process, need `jinja2`;
  `check_project.py` needs both; `release.py --wait` alone, `yaml`), started directly on an
  interpreter that cannot import it, re-run themselves on their tree's
  harness interpreter, isolated, with the same arguments, before anything else. A
  script is re-run once: when the package is not there either, it says the
  missing environment, as below.
- **A missing environment is said**, never skipped in silence: one line,
  the same from every caller,
  `the harness's environment is missing: <path> — run: python3 SPHarness/scripts/harness_env.py --setup`.
  The launcher prints it on stderr and exits 127, and so do the hooks: an error that blocks nothing
  (in a session whose worktree is gone, they say nothing). So a command that goes through it stops
  there, before its script says anything. Started directly, a script says it its own way:
  `verify.py --doc-drift`, `--harness-tests` and `--harness-checks` print it
  and exit 2, and
  the pre-commit run's doc drift fails with it; the finish skips its two
  steps, a `Warning:` line each; `render_agents.py` and
  `check_doc_drift.py` print it and exit 2, `next_step.py` and
  `release.py` put it in their render warning and go on;
  `release.py --wait` puts it in its answer, `unread`, and waits all the same;
  `check_project.py` lists the environment among what is missing, skips
  what needs it, and gives the rest of its list. `setup_task.py`, for which the launcher builds
  the environment first, builds it too when its tree has none, after its argument
  checks and before it creates anything, and stops with its JSON error
  when the build fails.
  `verify.py --lane-check` needs no package and runs on any interpreter.

## The pre-commit run

`verify.py --commit` fetches the base and computes the change set, once,
untracked files included; then it runs, in this order:

1. **Lane check** — the issue must carry one `kind:*` and one `target:*`
   label (else it fails); files outside the declared target are listed as
   a warning, new files that git does not hold yet included.
2. **Doc drift** — `check_doc_drift.py` on the change set (see
   [rules.md](rules.md) "Doc maintenance"), its warnings shown when it
   passes too; skipped, with a `SKIP` line,
   when the change set cannot be computed; failed, with the
   missing-environment message, without the harness's environment.
3. **`verify.sh check`**, the project's checks.
4. **`verify.sh test-impacted`**, the project's tests.
5. **The harness's tests** for the change set
   ([harness-tests.md](harness-tests.md), "The harness tests").

The three first take seconds, and so does their fix: running the tests
first would only delay the verdict of a run that has to start over
anyway. The cost: a doc-drift failure hides a lint failure until the
next run.

## The gate's base and the change set

**The gate's base** is the harness's
(`SPHarness/scripts/change_set.py`), which the lane check, doc drift, the
bricks and the selection of the harness's tests share; it is resolved
once per process: `$GITHUB_BASE_REF` when it is set and not empty (CI, on
a PR: the PR's base); else, on a task branch, the `base:<branch>` label of
its issue (read once per process, shared with the lane check); else the
project's setting `base_branch` ([settings.md](settings.md)) — on a branch
that is no task's, for an issue with no `base:` label, or, with a
warning line, when the issue's labels cannot be read or hold two or an
invalid `base:` label; else, with a warning line, when the setting
cannot be read, or in no repository, `main`.

The change set is taken against the merge-base of `HEAD` and the first of
`origin/<base>`, `<base>` and the upstream's merge-base that shares
history with `HEAD`. The pre-commit run fetches `origin/<base>` first and
names what it uses (`[base] diff base: origin/<base>`):

- a fetch is not made again for 10 minutes after a successful one (a
  `FETCH_HEAD` record of that branch from `origin`), unless no base
  resolves. An older base only adds changes: it can turn a pass into a
  fail, never the reverse;
- a fetch takes 15 seconds at most. One that fails warns, is not
  remembered, and leaves the base as it was;
- with no base that resolves, everything counts as changed: the bricks get
  no change set, doc drift is skipped, all the harness's tests run.

## CI

`.github/workflows/sph-harness.yml` is the harness's workflow in a
project. It runs on every PR, whatever its base (a task may be based on another
branch than `main`), with no `branches` or path filter and no `if:` on a
job, since a skipped check would read as passing. A push to a PR whose run
is in progress cancels that run, and the new one checks the whole change:
the cancelled run belongs to a commit that is no longer the head, so the
finish does not read it. Until the cancelled run has ended, the new one lists
no check, not even a pending one: so the finish also waits for every workflow
run of the head to end (`pr_ready.py`). A run may also end with no job, and so no
check: GitHub failed to start it, someone cancelled it early, or it waits for an
approval. The latest run of each workflow must therefore have ended `success`,
`skipped` or `neutral`: any other end blocks the merge as a failed check does,
until it is run again from its link or a commit is pushed. A run with no name,
as GitHub leaves one that it could not start, belongs to no workflow that a newer
run could replace: only a new commit gets past it. Every line of the workflow's
`run:` steps is the harness's setup (`harness_env.py --setup`) or a call
of `verify.py`: it calls no script of the project's and
installs none of the project's requirements. Both jobs set up the
harness's Python from `SPHarness/scripts/.python-version`. Both checkouts ask
for the submodules, since the harness may be one, and for the full history,
from which the lane check and doc drift read the change set; these two get
`--branch`, for CI's checkout is detached.

- `SPH Lane Check`: `verify.py --lane-check` alone, on the bare
  interpreter. It is the one job that holds `issues: read`, and it installs
  nothing: no package has that token in reach;
- `SPH Harness tests`: the setup, the one build of `.sph/venv` of a run, with
  the same command as a developer and a pip cache keyed on
  `SPHarness/scripts/requirements.txt`; then `verify.py --doc-drift`; then,
  whatever doc drift gave, `verify.py --harness-tests`, the
  two runs: the harness's tests alone, held to their coverage floor, then
  the project checks (the second alone for a submodule). What the project
  lacks for the harness is one of these project checks,
  `SPHarness/tests/test_installation_project.py`: a forgotten
  `sync_project.py` fails there ([install.md](install.md)). It leaves out the
  labels on GitHub, which a test does not reach.

Its checks are not required by branch protection: they block through
the finish, which merges a PR only once every CI run of its head has ended
well and every check of the PR passed. A merge by hand on GitHub can merge a PR whose harness
checks fail.

The project's checks are its own workflow's, described with the required
status check in `docs/project/quality-gate.md`, when the project has one.
