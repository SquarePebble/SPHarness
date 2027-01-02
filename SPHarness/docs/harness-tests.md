# The harness's tests and its own checks

Read this when you change the harness's tests, or when one of them fails. How
the gate runs them, its verdict, the machine's lock and the harness's
environment are in [quality-gate.md](quality-gate.md); what deserves a test is
in [rules.md](rules.md), "Tests", and [harness-files.md](harness-files.md).

## The harness tests

The harness's tests, the package `SPHarness.tests`, test the pipeline's
code (`SPHarness/scripts/`), the same in every project. They run in
their own pytest invocation, which names `SPHarness/tests` with
`--confcutdir=SPHarness/tests`: pytest loads a conftest only from there
down, so never the project's, which would import the product. It names the
harness's own settings too, `-c SPHarness/pytest.ini` (its markers, and
only options its environment knows), and keeps the root of the tree as
pytest's root directory (`--rootdir=.`), so that no option of the
project's `pytest.ini` applies and a node id reads `SPHarness/tests/…`. A
project leaves them out of its own runs
([project-scripts.md](project-scripts.md)). The plugins of the
interpreter's environment (their entry points) still load in the harness
run: `--confcutdir` removes the conftest only. Every harness run is on
the harness's environment, so those are the harness's own plugins. A run
on another Python stops at once, exit 2, when the scripts that the tests start
would lack the harness's packages there, as when it has them in the home
directory only: the message names that Python, the one to use and the
command that builds it.

- **Their runs** — `verify.py` makes every run of them, from
  the root of the tree or of a copy ("The two runs" below), on the tree's
  harness interpreter, with the environment variables it received but for the project's
  `PYTHONPATH` and `PYTHONHOME`, which the workers and the scripts that the tests start would read:
  `<python> -E -s -m pytest <paths>
  -c SPHarness/pytest.ini --rootdir=. --confcutdir=SPHarness/tests
  -n auto`. One worker per core, half of them on macOS (below): one that has no
  test left takes some from
  another (`--dist worksteal`, in `SPHarness/pytest.ini`), since the tests'
  times differ a hundredfold. A failed run ends on the line that says how to
  rerun the failing ones
  (`verify.py --quick <their node ids>`) and debug one ("Raw `pytest`",
  below). Three selections:
  - all of `SPHarness/tests`, in two runs (below): `--harness-tests`,
    whose exit code is pytest's, and `--full`;
  - the named paths, not measured: `--quick`;
  - the tests the change set calls for (below), not measured: `--commit`.
    The first line says what runs and why: `[harness] SKIP (…)` on a change
    set the tests do not read; `[harness] running all of SPHarness/tests (…)`;
    or `[harness] running <n> of <total> test modules (…)`, whose names are
    in the command that the run's file holds.
- **The two runs** of `--harness-tests` and `--full` prove that the
  harness's tests need no project:
  1. all of `SPHarness/tests`, measured ("The measured run" below), in a
     fresh temporary directory that holds a copy of the tree's
     `SPHarness/` and nothing else. The project checks are skipped there.
     The directory is removed when the run passed, its coverage floor
     included. Otherwise it is kept, and the last line says how to rerun a
     failed test there, since it may pass in the tree:
     `[harness] run in a copy of SPHarness/ alone; rerun one there: cd <directory> && <the tree's .sph/venv/bin/python> -m pytest <node id> --confcutdir=SPHarness/tests`;
  2. the project checks alone, `-m project_check`, in the tree, not
     measured. The run names the modules that hold them, not `SPHarness/tests`:
     each worker collects all that it is given.

  The second runs whatever the first gave; the exit code is the first one
  that is not 0.
- **When the harness is a submodule** ([install.md](install.md)), its own
  tests are its repository's business. `--harness-tests` and `--full`
  make the second run alone, with no copy and no floor; `--commit` makes
  it too, for a change set that calls for a harness test, and still runs
  nothing for another. Each says it:
  `[harness] running the project checks only (SPHarness/ is a submodule: its own tests run in its repository)`.
  `--quick` runs the tests it is given. In the project's change set, the
  submodule is one path, `SPHarness`, a factory path that is not Python: it
  calls for the project checks.
- **The selection** — `SPHarness/scripts/harness_select.py`, static: it reads
  `SPHarness/scripts` and `SPHarness/tests` with `ast`.
  - nothing — a known change set with no factory, harness or `unknown` path, no
    code doc and no `SPHarness/__init__.py`, or whose selection is empty (a
    factory Python file outside `SPHarness/scripts` and `SPHarness/tests`, or an
    `unknown` non-Python path, selects no module);
  - all of `SPHarness/tests` — an unknown change set; a path of the harness
    that is not Python and whose readers are not known: in no place of the
    list `READERS` (below), deleted, or `SPHarness` itself, a submodule; a changed
    `SPHarness/__init__.py`, which every harness run imports; a selection
    that holds at least half of the `test_*.py` modules;
  - else the modules: for any other file of the harness that is not Python —
    a page, an agent template, what is in `SPHarness/install/` —, whatever its
    class, since the setting may ship the harness, the modules that read it, the
    list `READERS`; for a factory file outside `SPHarness/` that is not Python, the
    modules marked `project_check` (below), the only ones that may read the
    project; for a changed `SPHarness/scripts` module, the guards that
    read every script as text and the closure — the scripts the module
    reaches (the ones that import it or run it, directly or not: a script
    runs another one when one of its strings is the other's path and nothing
    else, since a message may name a script too), then
    each test module that names one in a string, whatever the string holds, imports one in code a
    child process runs, or imports one in its own code; for a changed
    `SPHarness/tests` module, itself when it is a test module, and the guards
    that read every test module as text; for any changed `.py` of
    either, the check of the project's traces (below); for a changed code doc, the modules that
    read the code docs, the list `CODE_DOC_TESTS`. Each module so reached passes the
    selection on: a `conftest.py` or a package `__init__.py` to the test
    modules below its directory, any other module — a helper or a test
    module — to the test modules that import it, and on through them. A
    module the change set deletes counts as imported by the modules that
    still import it.

  `SPHarness/tests/test_project_check_guard.py` keeps `CODE_DOC_TESTS` right: it
  fails when the list lacks a `project_check` module that names the
  code-docs root (`CODE_DOCS_ROOT` of `targets.py`) in a string, or a test
  module that imports one, and names it. A module that reads the code docs
  without naming their root is added by hand.

  `READERS` goes from a place — a file, or a directory with a trailing `/` —
  to the test modules that read it as text; a file's readers are those of
  every place that covers it. It is written by hand, and a check holds it to
  the truth: in every run of the harness's tests, one node id included, a
  test that reads a file which a place covers, while no such place lists its
  module, ends in an error that names the module, the file and the list.

  A module that reads a file whose change is not to select it is on a second
  list, `LEFT_TO_CI`, of the same form, which that check accepts too. It holds
  the six modules that install the harness in a sample, for the agent
  templates: they render the agents on their way and take a minute, while the
  readers test what a template says. What they alone would catch, such as a
  broken `git add` line of an implement agent, which `test_chain.py` runs, is
  red in CI and not before the commit.

  To list a new reader, add its module to the place that covers what it reads:
  the directory when it reads all of it, else the file, a place of its own
  when it has none yet. A module that no longer reads a file is not found
  out: it only runs for nothing. That check records
  (`SPHarness/tests/_reads.py`) what the test opens itself, what a Python
  script it starts opens, and what the build of a shared state that it takes
  opened, in the harness and in its copies. It does not see:
  - a shell or `git` that reads a file;
  - a Python started without its site (`-S`), or without the test's `PYTHONPATH` (`-I`, `-E`) on
    another interpreter than the stand-in below;
  - a test that only lists a directory, or checks that a file exists: such a
    module is listed by hand, as `test_models.py` is;
  - a test that copies a part of the harness out of a `SPHarness/` directory
    and reads the copy: its module is listed by hand too;
  - what module code reads, or a fixture wider than a function.

  A script of the harness starts another one with `-E -s`, which ignore the `PYTHONPATH` of the test. So the stand-in
  for the harness's interpreter that a test gives a tree (`write_harness_python` of the conftest) ends on
  an environment made once for the run (`harness_python`), where each process records what it reads, those
  options or not. A stand-in of your own ends on it too.

  A script loaded by a name built at run time, by `python -m`, or by another
  script through a whole command line in one string, is not
  seen, nor is a reader of the code docs that nobody listed: CI runs every harness test on every PR, and the finish merges
  only on a green run.
- **The measured run** — it measures `SPHarness/scripts`,
  child processes included (coverage's `[run] patch = subprocess`), with
  the settings of `SPHarness/scripts/coverage.ini`. Two kinds of processes are not
  measured, which coverage would slow down several times: the fake programs of the tests,
  and what a test that takes the fixture `unmeasured` starts ("A light test", below). `update_harness.py`, which
  its tests run from the harness of a sample project, is measured there by its
  name and counted as the script here (`source_pkgs`, `[paths]`). Its data goes under
  `.sph/coverage/` of the copy. After a green run, `verify.py` reads the
  total there at four decimals, rounds it down to two, and holds it to the
  floor `[harness] floor` of the tree's file, which neither coverage nor pytest-cov
  reads (no `fail_under` is set): below the floor, the run fails,
  `[harness] FAIL (coverage of SPHarness/scripts <figure> % is below the floor <floor> %)`;
  at or above it, however far, one line
  `[harness] coverage of SPHarness/scripts: <figure> % (floor <floor> %)`. A
  red pytest run keeps its code and checks no floor; outside CI, it prints no
  coverage table either (`--no-cov-on-fail`), which would hide the failures. A floor that cannot
  be read is a usage error, exit 2, before any run.
- **The floor** — a tripwire, well below the figure: it catches a script
  left untested, and pays for no test per line
  ([rules.md](rules.md), "Tests"). It does not follow the figure up, and
  100 % is no goal. A change that would cross it only by removing tests
  that proved no real use asks the user whether to lower it, rather than
  keeping those tests; the floor is lowered only on their yes, its reason
  in the commit message.

**The limit of a test.** A test may take 5 minutes, its setup and its end included, wherever
it runs: on the machine, in Docker and in CI. No setting nor marker changes it
(`SPHarness/tests/_time_limit.py`). A test that reaches it is a failure, or an error when its
setup or its end hung, which says `stopped after 300 s, the limit of a test` and shows where it
waited; the run goes on with the other tests, and ends red. Its name and that message are also
written as soon as it reaches the limit: in Docker, where a whole run may take 10 minutes, two
hangs one after the other end the run before pytest's summary. The processes that the test
started are killed with it, and so are the others of their groups. Two things to know when you
read such a run:

- a process whose parent had already ended when the limit was reached may stay, since nothing
  ties it to the test any more: look for it with `ps`;
- several tests may be named for one hang: those that waited for a shared state (below) that the
  hung test was building reach their own limit, and their traceback shows the lock of
  `SPHarness/tests/_sample.py`. The one to repair is the one whose traceback does not.

**`project_check`.** A test that checks the project the harness is
installed in — a file around `SPHarness/`: `.claude/`, `docs/`,
`.github/`, `AGENTS.md`, `CLAUDE.md`, the tracked `.sph/settings.json` —
carries the marker `project_check`, as a module-level `pytestmark`. It
holds in every project: what is true of one project only is tested by
that project. There are few: what a project can lack is in
`check_project.py`, which says what to do, and one project check,
`test_installation_project.py`, calls it; what `sync_project.py` writes is
tested on its originals, `SPHarness/install/`, which are the harness's own
files. The others look for a word of the project in the harness, an import
of one of its modules, or a broken link. With no project around the harness (no `.sph/settings.json`
at the root of the tree), such a test is skipped, with the reason
`no project here: <root>/.sph/settings.json does not exist`; its module
still collects, so no module code reads the project. A test that reads
only files of `SPHarness/`, its docs and its `pytest.ini` included, is a
harness test and stays unmarked. A module that mixes both is split: its
project checks live in a `<module>_project.py` sibling, which may import
from its unmarked twin, never the reverse.

`SPHarness/tests/_paths.py` is the one module under `SPHarness/tests` that computes
the repository root: `HARNESS_DIR` (`SPHarness/` itself),
`HARNESS_SCRIPTS`, `AGENT_TEMPLATES`, `WORKTREE_SETUP`, `HARNESS_INSTALL`, `HARNESS_TESTS`,
`HARNESS_DOCS` and `HARNESS_PYTEST_INI` (its files),
`harness_relative()`, `no_project()`, and `PROJECT_ROOT` (the project
around it). A test that needs the directory which holds `SPHarness/`
takes the fixture `harness_alone` of the conftest: a copy of `SPHarness/`
alone in a temporary directory. The guard
`SPHarness/tests/test_project_check_guard.py` reads every other module with
`ast` and fails on a bare `__file__`; an import of `_paths` in another
form than `from SPHarness.tests._paths import <names>` (a `*` included);
`PROJECT_ROOT` in a
helper or in an unmarked module, or `project_check` set anywhere but as a
module-level `pytestmark`; in an unmarked module, a `_paths` name under a
`cwd=` or after `"-C"`, a `.parent`/`.parents`, a `/ ".."`, a
`dirname()` or a `Path(…).parent` on a `_paths` name, and a read of
`rootpath`, `rootdir`, `invocation_params`, `inipath`, `invocation_dir`,
or the test's own file (`.path` or `.fspath` on `request`, `node` or
`item`); a `_paths` name taken from
another `SPHarness/tests` module; and an unmarked module importing from a marked
one.

**The working directory.** The guard sees paths, not the working
directory: an autouse fixture of `SPHarness/tests/conftest.py` closes that
route. Every test, a project check included, runs with its working
directory set to a fresh empty directory from `tmp_path_factory` (not
`tmp_path`), in no git repository, restored after the test.
So a test with no explicit `cwd` (a subprocess, `git` without `-C`)
reads no checkout: a test whose code finds its repository from the
process's working directory moves into a sample first. The fixture has
function scope: module code, collection, and fixtures of session,
package, module or class scope run before it, in the invocation's
working directory: the root of the tree in `--quick`, in `--commit` and
in the second run of `--harness-tests` and `--full`, but the copy of
`SPHarness/` alone, in no git repository, in their first run.

Its limits:

- A script run as a subprocess may find the repository from its own
  location: that is the harness's own behaviour.
- A longer expression built from a `_paths` name
  (`HARNESS_SCRIPTS.resolve().parent`, `HARNESS_SCRIPTS / "a" / ".."`,
  `(HARNESS_SCRIPTS / "x").parent.parent`), a reassignment
  (`root = HARNESS_SCRIPTS`), `joinpath("..")`, `os.path.join(X, "..")`
  or `Path(X, "..")`, a relative path read through the working
  directory in module code or in a fixture wider than a function (in a
  test it reads the fixture's empty directory), a `"-C"` passed as plain arguments to a wrapper, a root taken
  from a harness module's `__file__` (`Path(task_names.__file__)`) or a
  root a script exports (`verify.REPO_ROOT`).

**The sample project.** What the harness code run in the pytest process
sees by default is a sample project, `SPHarness/tests/_sample.py`: prefix
`SMP`, base `trunk`, its own paths (`SAMPLE_PATHS`), its product in
`src/sample/`. The conftest makes the
in-process `task_names.names` answer the sample's names,
`task_base.setting` answer `trunk` and `project_settings.paths` answer
the sample's paths for every tree, with no file read and no git
command; a test marked `real_task_names`, `real_task_base` or
`real_paths` reads the settings of the repository it is given instead. A test whose code needs
a real repository builds one with `make_sample` or the `sample` fixture:
a bare origin on `trunk`, its clone (the main checkout), the sample's
settings tracked, and git isolated from the developer's configuration
in the process environment too. The sample is built once per run for
each set of its arguments, inside the first test that needs it, and
copied for each test, git's own files and configuration re-pointed to
the copy; a test module builds its own starting states on it the same
way (`built_state` and `copy_state`), and such a state holds an absolute
path nowhere but in git's files. The tests that only read their repository share
one, with no copy (`read_only_state`, and the fixture `still_sample`; "A light test",
below). The agents rendered for the sample with a
given set of labels are shared too (`agents_for`,
`SPHarness/tests/agents/_rendered.py`), but read and never copied, so they
alone may hold the path where they were built: a test that reads that path,
or needs another prefix, base, page or template, renders its own.
`make_repo` (`SPHarness/tests/_gitrepo.py`), the repository of the
worktree-script tests, builds on the sample. Its bricks,
`SAMPLE_BRICKS`, are plain `sh`. A harness
script a test runs as a subprocess reads the settings of the repository
it runs in, so it runs in a sample (or a worktree of one), unless its
subject is the settings themselves or it reads no project. Expected names come from `SAMPLE_NAMES`,
so a script that writes another prefix or `main` where it should read the
settings fails a test. The leak checks look for the
sample's prefix, through `leaked_prefixes` of
`SPHarness/tests/test_task_names.py`.

**The fake GitHub.** A test that needs GitHub uses the one fake of
`SPHarness/tests/_fake_github.py`, in the process or as a `gh` program first on
`PATH`. A command that the fake does not know fails the test: teach it there,
rather than in a stand-in of the test.

**What is played in the process.** Starting a program costs more than all that most
tests do. A test that takes the fixture `machine` of the conftest starts none for the
fake `claude`, nor for the `ps` that looks at it: `SPHarness/tests/_in_process.py`
plays them in the process of the test, with the very steps of the program that is on
`PATH` (`SPHarness/tests/_fake_claude.py`), on a clock of the test's own,
`machine.clock`, where a pause takes no time and what happens meanwhile is done at its
second. The tests of the watch, of the phases, of the reviewers, of the sweep, of the
finish and of the abandon run that way. One whose subject is a process, its signals or
its output as it comes sets `machine.real`, and has the real program;
`SPHarness/tests/test_in_process.py` holds the two to the same answers. **No new helper
answers in the place of git**, nor keeps an answer of it to give it again: a test asks
the real one, or asks it nothing. Two exceptions are accepted: the fixture `ledger` of
`SPHarness/tests/test_epic_ledger.py`, whose subject is the content of a file, says
where the main checkout is and that the documents' directory is open, with no
repository, and any command of git fails its test; `_hangs` of
`SPHarness/tests/test_epic_watch.py` makes a command of git reach its time limit at
once. Older helpers do it too, such as `FakeRepo` of `SPHarness/tests/test_release.py`,
`_composite_run` of `SPHarness/tests/test_setup_task.py` and `fail_git` of
`SPHarness/tests/test_finish_task.py`: they stay, and what they show is no proof of what
git does, nor of a refusal that must hold on the real one.

**The project's values.** The harness names no path, prefix nor
word of a project, and its tests take those of the sample. A word of the
project in a test module, marked or not, fails the check of the project's
traces (below).

**The chain.** `SPHarness/tests/test_chain.py` runs the scripts one after
the other, with GitHub and `claude` replaced by fakes. It starts from an
empty repository that holds this harness and nothing else: `check_project.py`
says what is missing, the sync runs, the test writes what it asks for,
then a task goes from setup to finish.

## A light test

Each test is paid at every run, before every commit and on every pull request. What
makes one slow is the programs that it starts, git first of all, and its waits; what it
computes costs next to nothing.

- **Test a rule on the function that decides it**, called in the process: its cases
  cost nothing there. One test of the whole command then proves that the command calls
  it, not one for each case.
- **No repository without a need of git.** A step or a message is tested on the data that
  it is given. What a script says of what git answered is tested so too: the reader, the
  function of the harness that asks git, is replaced, and tested apart on a real
  repository. The whole command keeps one test of each of its ends, and of each of its
  refusals.
- **Build a state once, and copy it**: a repository, a story or a ledger that several
  tests start from is made by `built_state` and copied by `copy_state` ("The sample
  project", above), never made again by the same commands in each test.
- **A test that only reads its repository shares it**, with no copy: `read_only_state`
  gives one for the whole run, whose files cannot be written, so that a write fails the test
  that makes it, and the next one finds the repository as it was. In a module where most
  tests read, the one that writes takes the fixture `writes`, and has a copy.
- **A repository is small.** Git's sample hooks and its logs are off, the objects of a
  shared state are packed, and the harness in it is a stand-in of a few files, but where
  its scripts are what is tested.
- **At most 300 files and directories** are left in the `tmp_path` of a test when it ends:
  beyond, a test that passed ends in an error, which gives the count and names the
  directories that hold the most. A count, for a time depends on the machine. A test that
  needs more says why, `@pytest.mark.many_files("<why>")`; without a reason, the marker is
  an error. A repository that a test writes in goes under its `tmp_path`, where the limit
  sees it.
- **Nothing waits for real**: the clock and the pause of the code are replaced, and a
  test that needs another process waits for what it says, not for a time.
- **A program is started for what only a program shows**: its exit code, its output, its
  signals, what git itself does. The refusals of an action that cannot be undone stay
  on the real command ([rules.md](rules.md), "Tests").
- **A process that proves no line of a script is not measured.** In CI, coverage starts in
  each Python process, and costs more than most of them do. A fake that is a Python program
  starts with `python -S`, which reads no package; a test of a shell script, or of scripts
  that follow one another, takes the fixture `unmeasured`, when their lines are measured in
  tests of their own.

What all the tests take is kept at each pre-commit run that runs them all
([quality-gate.md](quality-gate.md), "What a run says").

## Where the tests run

The tests that run before a commit, those of `--commit` and `--quick`, run on the
machine or in a Linux container. macOS starts a program several times more slowly
than Linux does, and the harness's tests start tens of thousands: in a container,
the same tests may take a few times less. Each run says it once,
`[verify] tests in Docker` or `[verify] tests on this machine`.

**To switch.**

- For a machine: the setting `tests_in`, `"machine"` (the default) or `"docker"`,
  in the main checkout's `.sph/settings.local.json`
  ([settings.md](settings.md), "`tests_in` and `gate_runs_at_once`").
- For one run: `--tests-in docker` or `--tests-in machine`, with `--commit` or
  `--quick`.

**What never goes there.** `--full`, `--harness-tests` and `--harness-checks` run on
the machine, whatever the setting: that is how all the tests are run on macOS. So
does every run in CI, in a tree with no main checkout, and in a project that holds
the harness as a submodule, whose own tests run in its repository.

**What still runs on macOS.** The harness serves Macs, whose shell is bash 3.2, whose
tools are BSD's, and whose file system ignores the case of the letters; CI, which is
Linux, sees none of it. So a run in Docker has a second part, `tests of this
machine`: of the modules that it selected, the tests marked `on_machine` and the
project checks, which need the project. There is no such part when none is selected.

- **Mark a test `on_machine`** when what it proves may differ from one system to the
  other: a shell script, `ps`, a lock, the case of a path. It runs in both places.
  Choose the fewest tests that cover what differs, since each one is paid at every
  commit. Those of the worktree's setup are not marked, though it is a shell script: they are
  many, start many programs, and run on macOS before each publication and with `--full`.
- A defect of macOS alone that no marked test sees is found by the next `--full` run
  there.

**The container** (`SPHarness/scripts/tests_place.py`).

- Its image, `sph-tests:<digest>`, is described by `SPHarness/scripts/tests.Dockerfile`:
  the harness's Python and packages, a recent git, `bash`, `ps`, and a user who is not
  root. The first run that needs it builds it, says so, and needs the network. A change
  of one of the three files that it is made of gives another image; the older ones
  stay: `docker image ls sph-tests` lists them.
- It receives the files of `SPHarness/` that git holds or would take, and nothing else:
  a file that git ignores, such as the local settings, never enters it. Nothing of the
  machine is mounted, and it has no network. The project checks are skipped there.
- It is removed when its run ends in any way. After a `SIGKILL`, which lets nothing be
  done, what it runs stops by itself 10 minutes after its start: that is also the longest
  that a run there may take.

**When Docker cannot serve** — there is no `docker` command, no answer in 10 seconds, the image cannot
be built or no container starts —, the tests run on the machine, and a warning says why,
again just before the verdict.

**To read what a test wrote** in Docker, run it again with `--tests-in machine`: its
temporary files go with the container.

**What a test wrote is deleted when it ends.** Only a test that failed in its own body keeps
its files: not one that passed, nor one that ended in an error of its setup or of its end,
the limit on its files included. To read those of any test, run it alone with raw `pytest` and
`-o tmp_path_retention_policy=all` ("Raw `pytest`", below).

**On the machine**, each run has a temporary directory of its own, `sph-tests-…` in the
system's temporary space. It is removed when the run is green, and when it is stopped. A red run keeps its own,
with the files of the tests that failed, and names it, `[harness] the temporary files of this run are in <directory>`, to be
read; macOS empties that space by itself of what nobody opened for a few days. In
pytest's shared place, each run would first delete what the runs before it left. On
macOS, `-n auto` starts half as many workers as there are cores, since more of them only
wait for the system to start their programs; the variable
`PYTEST_XDIST_AUTO_NUM_WORKERS`, when it is set, chooses another number.

## The harness's own checks

`SPHarness/sph SPHarness/scripts/verify.py --harness-checks` is all that checks the
harness's own code, in its repository as in a project:

1. ruff (lint), ruff (format, which changes nothing) and mypy, on
   `SPHarness/`, the three whatever the first gives. Their settings are the
   harness's, `SPHarness/ruff.toml` and `SPHarness/mypy.ini`. Ruff takes the
   settings closest to a file: a project whose own checks run ruff on
   `SPHarness/` gets these too. Ruff's cache is beside `SPHarness/`, never
   inside;
2. when the three pass, what `--harness-tests` does.

It needs the two tools in the harness's environment. Without one, it runs
nothing and exits 2, with the command that installs them:
`python3 SPHarness/scripts/harness_env.py --setup --lint`. It exits 0 when all
passed, 1 when something failed, 2 when it could not run.

When the harness is a submodule, the project checks are its only tests here:
the last line, after the verdict, says that the harness's own tests were not
run, and gives the command that runs them there,
`SPHarness/sph SPHarness/scripts/verify.py --quick SPHarness/tests`.

In the repository where the harness is developed, its release workflow runs
it on the tree to publish, alone, before each publication: `SPHarness/` of the
tagged commit, extracted and made a repository of its own, as a clone of the
published branch is, then the setup with `--lint`, then this command. Nothing
is published when it fails.

## The project's traces

The pipeline holds nothing that is true of one project only.
`SPHarness/scripts/project_traces.py` keeps it so: it looks for the
project's traces in the pipeline's files, the terms of the setting
`project_terms` and the prefix of the task names
([settings.md](settings.md)), a task's number `<prefix>-<digits>`
included. Any trace fails: nothing tolerates one. The pipeline's files
are six parts, found on disk, untracked files included:
`SPHarness/**/*.py`, `SPHarness/**/*.j2`, `SPHarness/**/*.sh`,
`SPHarness/**/*.md`, `SPHarness/sph`, the launcher, and `SPHarness/install/**`, every file of it: the
originals of what the harness writes in a project. Below a part's
directory, a name that starts with `.` is skipped. The
project's pages, `docs/project/`, are outside them.

`SPHarness/sph SPHarness/scripts/project_traces.py` (`--json` for one object)
exits 0 when no file holds a trace, 1 when one does, each such file
printed with its count and its lines. Exit 2 is a stop,
`{"error", "detail"}`: settings or a `--root` that cannot be used, a
pipeline file or directory that cannot be read. It reads the settings
from the tree it checks (`--root`, by default its own repository), so a
change that adds a term is checked with its own files.

It runs as the project check
`SPHarness/tests/test_project_traces_project.py`: in CI's
`SPH Harness tests` job, which blocks through the finish, and in the
harness's change-set run whenever a Python file of `SPHarness/scripts`
or `SPHarness/tests` changes, or a file of the
harness that is not Python, whose reader it is.

## No past task

No file of the harness cites a task, or a finding, a decision or a
criterion of one ([harness-files.md](harness-files.md), "No past task").
`SPHarness/tests/test_no_past_task.py` keeps it so. It knows the ids that the
method writes, with no setting of a project, so it runs in the harness alone, on
the originals of what it writes in a project too. A failure names each citation,
`<path>:<line>: <what was found>`: say why, in words, instead.

- **In prose** — comments, docstrings, pages, templates — any of these ids is
  refused, an example too: `AC`, or one letter of `B C D F I K O Q R T W`, and a
  number, with or without a `-`; `R<n>-<k>`; `<prefix>-` and a number; `#` and a
  number; "fix", "PR" or "§" and a number, on the next line too. Prose writes the placeholder (`F-<NNN>`, `AC-<n>`,
  `<prefix>-<N>`) or says it in words ("the second finding"). A tool's
  directive (`noqa: …`) is not read.
- **In code** — the other strings, JSON, and the names of functions,
  classes and constants — only what is certainly a citation is: `AC` and a
  number, with or without a `-`; `R<n>-<k>`; "fix", `#` and a number; in the
  name of a function or a class, `fix` and two digits, or one or two
  letters and a number between underscores; a constant that starts with
  two capitals or more and a number, leading underscores aside. The ids of a test's data (`F-<NNN>`, `C-<n>`,
  `#<N>`) pass.
- **What passes** — any other capitals and a number, a norm, a model's name or
  the task of another project (`SHA-256`, `S3`); the ids that an agent shows as
  examples, by file (`EXAMPLES`: an entry that its file no longer holds fails);
  the words that have the form of an id and are none, `TECHNICAL_WORDS`: one
  refused by mistake is added to that set, in one line. The letters of a new
  series of ids that the method writes are added to the pattern `PROSE`.

## No copied wording

A sentence can be reworded with nothing broken: no test of the harness holds
one word for word ([harness-files.md](harness-files.md), "What
deserves a test in a prompt or a page").
`SPHarness/tests/test_no_copied_wording.py` keeps it so. It reads each test
module that takes the harness's prose — it names `HARNESS_DOCS`,
`AGENT_TEMPLATES`, `HARNESS_INSTALL` or `harness_alone`, or imports
`agents._rendered` — and refuses a string, docstrings aside, that holds six
words in a row, in any case, of a page of `SPHarness/docs/`, an agent template
or a command.

- **What is no prose**, in the page as in the string: a code block, a code
  span, a heading, a bold label, a label between quotes, Jinja. They are taken
  out first, and a run of words goes on across the place they leave. A path or
  a name of the code is one word.
- **An exception** is a comment on a line of the string, `# wording: <why>`:
  a message that a script writes and a page quotes, for one. A mark with no
  reason is refused.
- **What it does not see**: a copy shorter than six words, or one in a module
  that takes no prose. The rule covers them, and the review looks for them.

A failure names the string, the words and the file that they come from, and
says what to do.

## Raw `pytest`

A harness test is debugged with raw `pytest`, on one node id only and on the
harness's interpreter,
`.sph/venv/bin/python -m pytest <file>::<test>
--confcutdir=SPHarness/tests`: it shows the whole traceback.
Without `-c`, pytest finds `SPHarness/pytest.ini` by itself, the closest
one above the test. On the project's environment the test would fail at
its setup: that environment's plugins need options of the project's
`pytest.ini`, which is not read. Anything
wider goes through `verify.py` (`--quick`, or
`--harness-tests` for all of `SPHarness/tests`). The project's rule for
its own tests is in its page.
