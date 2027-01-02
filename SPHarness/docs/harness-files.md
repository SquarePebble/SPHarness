# How a file of the harness is written

Read this when you plan, change or review a file of `SPHarness/`: its
scripts, its tests, its agent templates, its pages, and what it installs in
a project. The rules that every phase follows are in [rules.md](rules.md).

## Task names and the prefix

Every task name — branch, worktree directory, session name, story,
ledger and plan-review paths, commit subject — is built by
`SPHarness/scripts/task_names.py` from the project's prefix, the setting
`project_prefix` of `.sph/settings.json`
([settings.md](settings.md)). No other script, no
agent template and no shell script writes the prefix: they take their
names from that module, or from the render variables
([agent-templates.md](agent-templates.md)). The gate enforces it twice.
The prefix written in any file of the harness — code, strings,
docstrings and comments alike — is a trace of the project (below). A
script that reads a `.prefix` attribute fails
`SPHarness/tests/test_task_names.py`: only `task_names.py`, which builds the
names, and `render_agents.py`, which hands the prefix to the templates,
may, and any script may read `sys.prefix`.

`SPHarness/tests/test_render_agents.py` renders the agents with another
prefix and checks them with no exception, which proves that the
renderer uses the names it is given. (The prefix in lower case is no
trace: the match is case-sensitive.)

How a file of the harness writes about a task name, from now on (no
existing message changes): a docstring, a comment, a message or a `--help`
text that describes the shape of a task name writes the placeholder
`<prefix>` — `<prefix>_<N>`, `<prefix>-<N>`, and in an example
`<prefix>_17`; a message that shows a real task's name builds it
through `task_names.py`. Prose that names the pipeline names it without
the prefix ("the pipeline's scripts").

## The base branch

No script under `SPHarness/scripts/` (but `project_settings.py`, its one
home), no agent template and not `SPHarness/scripts/worktree-setup.sh` names the
base branch:
`main` and `master` are the constants `DEFAULT_BASE_BRANCH` and
`ALWAYS_PROTECTED` of `project_settings.py`. A script reads a task's base
through `SPHarness/scripts/task_base.py`, an agent through the render
variables `base_branch` and `base_ref`; which base holds, and from when,
is in [settings.md](settings.md), "A task's base". The gate enforces the
rule of the names on every line, comments included
(`SPHarness/tests/test_base_branch_guard.py`): no `origin/main`, no quoted
`"main"`, no range `main..` or `...main`, no `origin main`, and in the
shell script and the templates no line that holds `git` or `gh` and
the word `main` ("the main checkout" stays allowed). A quoted key,
`{"main": …}` or `places["main"]`, is no base and passes.

## Running git

A Python script of `SPHarness/scripts/` starts git through
`SPHarness/scripts/processes.py`, never by `subprocess`: its `run` reads a
byte that is not UTF-8, which git may print, and obeys the time limit of
the caller. Take the form that fits:

- `utils.git_in(<directory>, …)`: git in a directory, its exit code read by
  the caller;
- `utils.run_git([…])`: the same with the options of `run`, and an error
  raised when git fails;
- `change_set.run([…])`: an exit code for everything, 124 for a time limit
  and 127 for a program that is missing.

Where a directory is in git is asked of `project_settings.py`:
`main_checkout_of`, `toplevel_of` and `git_common_dir`, which remember their
answer for the run. `listed_worktrees` gives the worktrees, asked again at
each call, for they change during a setup and a finish: no other script
reads `git worktree list`.

Five files are read by Python 3.9, the one of macOS, which gets the harness its own:
`harness_env.py`, `processes.py`, `project_settings.py`, `adopt.py` and `setup_checkout.py`. They hold no newer syntax,
and load nothing else of the harness there (`SPHarness/tests/test_adopt.py`).

`SPHarness/tests/test_processes.py` fails on a script that does either by
itself. It sees a command as a list that starts with `"git"`: write that
list in the call of the shared function, not in a variable first.

## Running Python

A script of `SPHarness/scripts/` starts Python by `harness_env.command(<tree>, …)`, never by
`sys.executable` nor by a path of its own: on the harness's interpreter, isolated from the
project ([quality-gate.md](quality-gate.md), "The harness's environment"). A script of another
version, or of a tree that may have no environment yet, is started on `harness_env.running(<main checkout>)`,
with `harness_env.OPTIONS`. `SPHarness/tests/test_processes.py` fails on any other way.

## A command of the harness

Every command that a file of the harness writes, shows or allows starts with the
launcher, `SPHarness/sph` ([quality-gate.md](quality-gate.md), "The harness's
environment"), then the script, by its path in full:

```text
SPHarness/sph SPHarness/scripts/<name>.py …
```

It needs no `python` on the machine, and it is the form that the rights know. A
script that builds a command takes its words from `harness_env.launched(<script>, …)`, which
also gives the launcher of a script named by its whole path; a template takes them
from the macro `launched(<path>)`. A new script that can be started calls
`harness_env.warn_outside()` first, under its `__main__`; what builds the environment does not.

**One short form exists**, `SPHarness/sph setup`, which a person types to make a checkout ready
([install.md](install.md), "A new machine"). No other one is added: a right knows a script by its path, and this
command has none on purpose.

**Its right** is one line of `SPHarness/install/claude-settings.json`, for that
script alone, by its path from the root:
`Bash(SPHarness/sph SPHarness/scripts/<name>.py:*)`. **No right holds a `*` before its
end**: one for any path, `SPHarness/sph **/SPHarness/scripts/<name>.py *`, would also let
any other script run that is given before that path, those that have no right on purpose
included. So a command that must name its script by its whole path, such as those of a
move to another version, or the one that closes a session once its worktree is gone, has no right: auto mode judges
it, and another mode asks.

**The exceptions** keep a Python of their own:

- `python3`, for what builds the environment, `harness_env.py` and `adopt.py`; the launcher also starts
  `setup_checkout.py` on it, when there is no environment that starts;
- the workflow's `python`, for the same setup, and for the lane check, which
  installs nothing on purpose;
- `.sph/venv/bin/python`, for the sync of a removal of the harness, run by a version that may
  have no launcher;
- the upgrade notes that were written for an older version, and those that have the former command
  replaced.

`SPHarness/tests/test_launched_commands.py` reads every file of the harness but its
tests, and fails on a bare command that is not one of these, which it lists. It sees `python`, `python3`, or a path to
one, before a script of `SPHarness/scripts/`; it does not see a name that a variable
holds. `SPHarness/tests/agents/test_claude_settings.py` holds the rights.

## A command in a message

A message that stops on a problem is read by the user, who pastes the command
that it holds as it is. So **a message gives facts where no command is right for
every project**: what was found, and what must be true to go on, the way there
left to the user. A message is what a script prints, and what a prompt or a page
has an agent tell the user; a command that an agent runs itself is none.

It prints a command in two cases:

- **the command is the harness's own**: a command of the harness, the line that
  installs it included; one that undoes only what the harness, or that line, put
  there; or the merge of a task's base into its branch, which the method itself
  makes. No other merge is;
- **it is right everywhere**: in every project that can meet the message, it does
  what the message says, leaves nothing that the project may refuse later, such
  as a merge commit, and loses no commit, file or change, unless losing them is
  what the message offers, as to give up a rebase. A command that may be refused
  is right too, when the refusal changes nothing and gives its reason.

So `git push` is printed for a branch that is only ahead of GitHub, though a
protected branch refuses it. For a branch that has diverged, neither a merge nor a
rebase is: the first adds a commit that a linear history refuses, the second
rewrites commits. A warning beside a command does not make it right.

This is decided for each case that the message meets: it may print a command in
the ordinary one, and give facts in the others.

An example is the adoption that stops on a branch that has diverged from GitHub
(`_once_together` in `SPHarness/scripts/adopt.py`). It gives the commits that each
side has and the other lacks, prints the command that undoes what the line of the
adoption added, says in words to bring the two sides together the way the project
does, then prints that line, to type again.

The rule holds for a message when it is written or changed.

## Reading an issue

What is read of an issue decides how a script of `SPHarness/scripts/` reads it:

- **its links**, its parent or its blockers: `SPHarness/scripts/issue_links.py`,
  whose answer also holds the title, the state and the labels;
- **its fields alone**, the labels included: `utils.read_issue`, never the query
  of the links. That query fails when the token cannot see one blocker, and a
  read of the labels must not.

No other function runs `gh issue view`.

## The project's traces

No pipeline file holds a trace of the project: a term of the setting
`project_terms` or the prefix, in the six parts that
`SPHarness/scripts/project_traces.py` reads
([harness-tests.md](harness-tests.md), "The project's traces"). Any trace
fails the gate. The project's pages, all of `docs/project/`, are the
project's, outside those parts. The rule is the method's; only the word
list is the project's.

## The models

Models are set in `SPHarness/scripts/models.py` only: no other
script and no agent template names one ([harness.md](harness.md), "Model policy").

## Writing a file

A script of `SPHarness/scripts/` writes a state file with
`utils.atomic_write`, never with `write_text` or `write_bytes`. A state file
is one that another process, or a later run, reads back: a record, a ledger,
a cache, a prompt. Written in place, it stays cut when the script is killed
in the middle, and the next reader takes it so. A file that may hold a token
is given its mode there too (`mode`, `utils.private_mode`).
`SPHarness/tests/test_state_files.py` fails on a script that uses one of those
two, and sees no other way to write in place, such as `open(path, "w")`: a review
looks for it. One exception: `bricks.py`, whose list of the changed files lives in a temporary
directory for the command that it starts. A log that grows, a lock and a file
created to be claimed (`O_EXCL`) are no state files.

## The errors of a script

A script of a task's life cycle — `setup_task.py`, `next_step.py`,
`run_phase.py`, `led_phase.py`, `fetch_issue.py`, `create_pr.py` — says a failure in one way, on stdout:
`{"error": <what failed>, "detail": <why, or what to do>}`, both always
there. It may add keys, such as `missing` or `filed_issue`.

- **Exit 2: a bad argument**, a value that no state of the task could make
  right, such as an unknown phase or an empty text. An option that
  `argparse` refuses keeps its usage text on stderr, exit 2 too.
- **Exit 1: a refusal that depends on the state**: no such session, a run
  that works, no key command.
- A failed call to GitHub or to git exits with the code that the docstring
  of the script gives.

**A script that gives every outcome in one form keeps it for its errors**:
`finish_task.py` and `abandon_task.py` with their `status`, `close_session.py`
with `closed` and `message`. Its reader acts on that form, whatever the
outcome. A bad argument exits with 2 there too.

The scripts of the review records and of the epics are not concerned: their
error holds a `hint`, which their loops act on.

## No past task

**A file of the harness says why, never a number.** It cites no task,
and no finding, decision or criterion of one, its own future tasks
included: the harness is read in projects that never had them. A
comment, a docstring or a page gives the reason in words; the number is
in the commit and the story. `SPHarness/tests/test_no_past_task.py` fails on
a citation ([harness-tests.md](harness-tests.md), "No past task"). The rule
holds for the harness's files: a project's own files follow the
project's rules.

## Links

**A page of the harness links to pages of the harness only.** It names a
page of the project by its path, as code: `docs/project/rules.md`. The
harness is also a repository of its own, where a link out of `SPHarness/`
leads nowhere. `SPHarness/tests/docs/test_doc_links_resolve.py` reads every
page with the harness alone, and fails on such a link.

## What deserves a test in a prompt or a page

What deserves a test anywhere is in [rules.md](rules.md), "Tests".

- **What does**: what something reads back or names: a marker that a script
  or another agent looks for, a command and its options, a path, a heading or
  a bold label that is cited, the label of an option, the names in the
  frontmatter, a number that the code holds too. A rule that agents share is tested by its
  title: the agents concerned hold it. One with no title gets a title
  first.
- **What does not**: the sentences of a rule. They are checked by reading,
  in a story by a named manual check, never by a test that copies them, nor
  by one that says that a former sentence is gone
  ([harness-tests.md](harness-tests.md), "No copied wording").
