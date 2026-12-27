# Project settings

What is specific to this project, as opposed to the generic pipeline,
is read from a settings file. Read this when you change the
project's paths, where the task worktrees go, the prefix of the task
names or the base branch of the tasks, or add a setting. The project's checks, tests and steps
are not settings but scripts at fixed places:
[project-scripts.md](project-scripts.md).
The one reader is `SPHarness/scripts/project_settings.py`.

## The two files

- **`.sph/settings.json`** is tracked: the project's settings, changed
  by a task and a PR like any file. It is required: it holds the two
  settings a project must give, `project_prefix` and `paths`.
- **`.sph/settings.local.json`** is optional and ignored by git: one
  machine's override, changed at once, without a commit.

Each is a JSON object, read as UTF-8 (a byte order
mark is accepted). A key of the local file replaces the same key of the
tracked file — `worktrees_dir`, not `project_prefix`, `paths`,
`base_branch` nor `project_terms`, which the local file may not hold
(below). One key is the person's own, and only the local file may hold
it: `reviewer_api_key_helper`. Either file may hold the four settings of an
epic, `epic_tasks_at_once`, `epic_stronger_model`, `epic_phases` and
`epic_context_limit`, and `phase_context_limit`. A key the pipeline does not know is
ignored.

Where a setting is read depends on what the read is for. A read that
describes a tree's own files — their class (`paths`) and the check of the
project's traces (`project_terms`, `project_prefix`) — reads the files of that tree: a
PR that changes the setting is checked with its own value, locally as
in CI. Every other read — naming a task, finding
its story, its base, where its worktree goes, the gate's diff base — reads
**the main checkout**, never a worktree's copy: a worktree may be at an
older commit, and the project's settings are the main checkout's. For
these reads, to try a new value, edit the files of the main checkout.

A file that cannot be read or decoded, is not JSON or not an object, or
holds a `worktrees_dir` that is not a valid value (below; `null`
included), stops every setup that needs a worktree, before anything is
created: `setup_task.py` exits 2 with `"error": "bad project settings"`
and a `detail` that names the file to fix. A tracked file that cannot
give the prefix (`project_prefix`, below) or the paths (`paths`) stops
**every** setup, a branch-only one (`--no-worktree`) included. A bad `worktrees_dir`, or a
broken local file, still does not stop a branch-only setup: it does not
check the worktrees directory, and its sweep of ghost sessions falls
back on the default directory.

## `paths`

The project's paths by class: which files are the product's and
which are the factory's ([lane-model.md](lane-model.md)). Required.

```json
"paths": {
  "shipped": ["src/app/", "manifest.json"],
  "product": ["tests/"],
  "factory": ["scripts/", ".github/", "tests/test_build.py", "build.toml"],
  "neutral": ["README.md", "LICENSE"]
}
```

| List | Holds |
|---|---|
| `shipped` | the product's paths that a release ships: a change to one makes the finish suggest a release |
| `product` | its other paths, the tests that guarantee it |
| `factory` | what builds or operates the pipeline |
| `neutral` | what belongs to the repository, not to a target: silent in every check |

- **The value**: an object whose keys are among these four lists, each a
  list of paths relative to the repository. A list may be missing or
  empty, and all four may. A path is made of segments of ASCII letters,
  digits and `._@+-` separated by `/`, none of them `.` nor `..`, with no
  leading `/` nor `-`. A trailing `/` is for the reader and changes
  nothing. Another key, another type, a path of another form and a path
  listed twice, in one list or two, are refused.
- **How a path gets its class**: an entry covers the path itself and
  everything below it, and the entry that covers a path most closely
  decides. So `tests/test_build.py` above is the factory's, inside the
  product's `tests/`. A path that no entry covers is `unknown`, and the
  lane check lists it. `python
  SPHarness/scripts/targets.py <path>…` prints the class of any path.
- **The harness's own places** have their class in every project, and a
  setting that lists one is refused: `SPHarness/`, `.sph/`, `.claude/`,
  `docs/project/`, `AGENTS.md`, `CLAUDE.md` and `.gitmodules` (where git
  declares the submodules: the harness may be one) are factory,
  `docs/product/` is product, `docs/stories/` and `docs/epics/` are
  neutral. A path below
  one may be listed, in another class.
- **The one exception: the harness itself.** `SPHarness/` (or
  `SPHarness`) may be listed under `shipped`, and only there: the
  harness's own repository ships it, through its branch `release`, to
  every project, so there it is the product and a change of it is
  released. `SPHarness` and all below it are then product, the closest
  entry still deciding for a path below it; the other places keep their
  class. Under another list it is refused, as every other place is in
  every list. A project that uses the harness as a tool has no reason to
  list it: `check_project.py` notes it when `shipped` does.
- **What reads it**: the lane check, the doc-drift check (which tracks
  the product's files), the selection of the harness's tests, the Lane
  note of `create_pr.py`, the release suggestion of the finish, and the
  render of the agents, whose edit scopes and `git add` lines are these
  lists. A `git add` line holds the paths that exist when the agent is
  rendered, since git stages nothing when one is missing.
- **Where it is read**: in the tracked `.sph/settings.json` of the tree
  whose files are classified — the worktree's for a task, so that a PR
  that adds a directory and its class is checked with its own value. The
  finish reads the main checkout's, the worktree being about to go, and
  the setup checks the main checkout's. The key is **refused in
  `.sph/settings.local.json`**.
- **A file that cannot give it** — the key or the file missing, or a
  value that is refused — stops what needs it before its first side
  effect, as for `project_prefix` (exit 2, `bad project settings`, the
  detail naming the file): `targets.py`, `check_doc_drift.py`,
  `create_pr.py` (before the push), `render_agents.py`, and every setup
  (before an issue, a branch or a worktree; `--no-worktree` renders the
  main checkout's agents, so it needs it too). The lane check fails, its
  text starting `lane check FAILED: bad project settings`. The render
  called by `next_step.py` and `release.py` fails with its usual warning.
  The finish, whose merge is done by then, suggests no release and says
  why in a `Warning:` line. A setup whose worktree is cut from a base
  with no usable `paths`, unlike the main checkout, fails at its render
  (exit 1).

## `project_prefix`

The prefix of every task name, required: the branch and worktree
directory `<prefix>_<N>`, the story `docs/stories/<prefix>-<N>.story.md`,
the ledger, the commit subjects, the session names and records. The names
are built by `SPHarness/scripts/task_names.py` from this value.

- **The value**: 1 to 16 ASCII letters and digits, starting with a
  letter (`[A-Za-z][A-Za-z0-9]{0,15}`, matched in full: a trailing
  newline is refused). Case is kept: `zz9` gives `zz9_7`. A project
  names its prefix in the key `project_prefix` of its tracked file.
- **Absent**: with no key, or no tracked file, there is no default
  prefix: every script that needs a task name stops, as on a file that
  cannot give it (below). So does one run in a directory of no
  repository, where there are no settings to read.
- **Where it is read**: in the tracked `.sph/settings.json`, by the rule
  above. Every read that names a task reads the main checkout's — its
  copy in the main checkout's working tree, committed or not; never a
  worktree's copy. The check of the project's traces reads the copy of the
  tree that it checks.
  The key is **refused in `.sph/settings.local.json`**: the prefix is a
  fact of the project, not of a machine. Every script that needs a task name stops on it, with
  an error that names the local file.
- **A file that cannot give it** — the tracked file is missing, cannot be
  read, is not a JSON object, does not hold the key or holds a value that
  is not valid; or the key is in the local file — stops every script that needs a task name, before
  its first side effect (an issue filed, a file written, a git command
  that changes something): exit 2,
  `{"error": "bad project settings", "detail": "<the file and what is wrong>"}`
  on stdout and its line on stderr. No script
  guesses the prefix. The setup stops before an issue, a branch or a
  worktree is created, with or without `--no-worktree`. `finish_task.py`
  ends `error` with the same `error` and `detail` keys in its object, and
  touches nothing. A
  directory a script works on that no longer exists — a `--work-dir` or
  `--root` that is gone, or a current directory that was removed — stops
  it the same way with `"error": "directory not found"`, whose detail
  names the directory. Three scripts check their `--work-dir` first and
  keep their own message, exit 2 too: `run_phase.py` (`"error": "bad
  arguments"`, "no such worktree: …"), `finish_task.py` and `pr_ready.py`
  (`status` `error`, "… is not a git work tree"). The finish stops with
  `directory not found` for a current directory that is gone.
- **The main checkout** is the first worktree `git worktree list`
  gives, for every script, from any of the repository's directories. In
  a `--separate-git-dir` layout git lists the git directory there, not
  the working tree: the settings are then looked for in the git
  directory, and such a layout is not supported.
- **The exceptions**:
  - the archive guard (`session_guard.py`) reads the settings only in a
    directory named like a task worktree, and with a file that cannot
    give the prefix does nothing (exit 0): a session stays able to
    repair the file, and an archived session is not removed until it is
    fixed;
  - the quality gate fails its lane check (exit 1), with a text that
    starts `lane check FAILED: bad project settings` and names the file,
    only on a branch shaped like a task branch; on another branch it
    reads no settings and skips the lane check, as before. The doc-drift
    check reads the prefix only to find a story. The gate's base goes on
    without it, with a warning line ([quality-gate.md](quality-gate.md),
    "The gate's base and the change set").

  The sweep of ghost sessions is no exception: `sweep_sessions.py`
  stops like every script, and the setup, the hand-off and the finish
  stop before they sweep.
- **CI** has one checkout, which is its own main checkout: it reads the
  settings of the PR itself. **A PR that changes the prefix** is accepted
  as it is: its CI reads the new prefix, does not see the old-prefix
  branch as a task's, and skips the lane check. Its finish reads the
  prefix before it updates main, so a first run merges and cleans up as
  usual; but once main holds the new prefix, a **rerun** after a failed
  worktree removal no longer sees the old-prefix branch as a task's and
  stops ("not on a task branch"). Then remove the worktree
  (`git worktree remove`), its session record
  (`<git common dir>/sph-sessions/<old branch>.json`) and the task's
  sessions (`claude rm <id>`) by hand.
- **Changing it** does not rename the tasks of a project that has some:
  their branches, worktrees, stories and sessions keep their old names,
  and the scripts no longer see them as tasks. Choose the prefix once,
  before the first task.

## `base_branch`

The branch every task starts from and goes back to, by default. The
setup cuts a task's branch and worktree from `origin/<base>`, its PR
targets `<base>`, the finish fast-forwards the main checkout to it,
the agents diff against `origin/<base>`, and the quality gate measures
the change set against it.

- **The value**: a branch name of at most 45 characters (GitHub's
  50-character label limit, minus `base:`), holding no `,` (a label
  list separator), not `@` nor `HEAD` in any case (git's names for the current commit) nor a name ending in `_HEAD` (git's own pseudo-refs, `FETCH_HEAD`…), that `git check-ref-format --branch`
  accepts and prints back as it is (so `@{-1}` is refused), and that is
  not one of this project's task branches (`AB_12`; `release_2` is
  accepted): a task's finish deletes its own branch, which must never
  be a base.
- **Absent**: with no key, or no tracked file, the base is `main`.
- **Where it is read**: in the tracked `.sph/settings.json` of the main
  checkout only, as every read that names a task — its copy in the main checkout's
  working tree, whatever branch the main checkout is on. The key is
  **refused in `.sph/settings.local.json`**, with an error that names
  that file.
- **A file that cannot give it** stops every script that reads it before
  its first side effect, as for `project_prefix` (exit 2, `bad project
  settings`, the detail naming the file): the setup (with or without
  `--no-worktree`, before an issue, a branch or a worktree), `create_pr.py`
  (before the push), the finish (`error`, nothing touched),
  `before_merge.py`, the review ledger, `render_agents.py` and `release.py` (before the pull). The
  render called by `next_step.py`
  fails with its usual warning. The quality gate warns and uses `main`.

### A task's base: the `base:<branch>` label

Every task carries its base as the label `base:<branch>` of its issue,
the default base included (`base:main`). An issue with no `base:` label —
one set up before tasks had a base of their own — has the setting's base.
Any session and any clone can read it.

**Which base holds, and from when:**

- **Until the task's pull request exists**, the label, else the setting:
  the render of the agents (`base_branch`, `base_ref`), the local quality
  gate, and `create_pr.py`, which gives it to the pull request
  (`gh pr create --base`).
- **Once it exists**, the base of the pull request, as GitHub has it: the
  review, whose ledger keeps the one of each round, the readiness check
  (`pr_ready.py`) and the finish, which first compares it with the label,
  else the setting.
- **The local quality gate and the render keep the label** then: neither
  asks GitHub about the pull request.

The two differ only when the base of the pull request is changed on
GitHub, by hand or because its branch was deleted. CI does not check the
pull request again by itself then: its results are those of the former
base. So the finish refuses to merge it, "merge anyway" included, and
`before_merge.py` gives that as a reason. The message holds both bases and
the commands of each way out: take the new base, by a new commit that CI
checks and then, last, the label; or give the pull request its former base
back. The finish refuses too an issue with two `base:` labels or an invalid
one, which leaves nothing to compare with.

`/sph-setup-task --base <branch>` gives a task another base than the
setting (a bug fixed on an `integration` branch). The setup creates the label
in the repository when it is missing (green, "The task's base branch"),
and refuses a label that differs from `base:<branch>` only in case.

- **A new issue** (`--new`): the base is `--base`, else the setting; its
  label joins the issue's labels at creation.
- **An existing issue whose task branch exists** (locally or on
  origin): its base is its issue's one `base:` label, else the setting.
  A `--base` that differs is refused, and so are two `base:` labels or an
  invalid one. An issue with no label gets `base:<its base>`.
- **An existing issue with no task branch yet**: the base is `--base`,
  else the one `base:` label, else the setting; every other `base:`
  label is replaced (a label left by a setup that failed before cutting
  the branch does not block the corrected re-run). Without `--base`, two
  `base:` labels or an invalid one are refused.

Every setup checks that the base exists on `origin` — and, for an
existing issue, whether the task branch exists — before an issue is
filed or labelled and before `git fetch`. A refusal is exit 2 with
`"error": "bad base branch"`; origin that cannot be read is exit 1,
`"could not read origin"`; a label that cannot be made or set is exit 1,
`"Failed to label the task's base"`. The setup's message gains a
`Base:` line when the base is not the setting's. `create_pr.py` stops
(exit 2, `the task's base is unknown`, nothing pushed) when the issue's
labels cannot be read, or hold two `base:` labels or an invalid one.

The tasks of an epic and a task's dependents take no base from their
parent or blockers: their own setup takes the setting, or a `--base`.

**A base must already hold the change that gave tasks their base.** The
worktree runs the base's own scripts and templates: on a base that
predates this change they ignore the label and `--base`, and the
setup's render (the main checkout's renderer on the base's templates)
may fail.

### After the merge

A base changed before the merge stops the finish ("A task's base", above).
Once the PR is merged, by the finish or by hand, the finish follows the base
that received it (`baseRefName`), whatever the label says. It fast-forwards the main checkout to `origin/<base>`
only when the main checkout is on that branch, and otherwise warns and
leaves it. It makes the issue's base label `base:<base>` (creating the
label, replacing another `base:` label). When the base is not the
repository's default branch (`gh repo view --json defaultBranchRef`) —
where GitHub's `Fixes #N` does not close the issue — it closes the
issue, if it is still open, with the comment `Merged into <base> by
#<pr>.`: the issue closes before the fix reaches production, and its
label says where it went. A failure of any of these calls is a
`Warning:` line that names the command to run by hand. The release
suggestion is printed only for a merge into the setting's base, the
branch `release.py` ships, whose diff holds a path that a release ships,
as `Classes.is_shipped` of `targets.py` says: a PR that
changes only the product's tests or docs brings none. It does not depend
on the project having a `release.sh`: a project with none that follows it
gets the release's refusal, which names the file to write.

### The protected branches

`main`, `master` and the setting's base — plus, in the finish once a PR
exists, the PR's base — are never taken for a task branch (the finish,
the review loop) and never deleted on origin (the finish).

### Changing it

Changing the setting of a project with tasks in flight is not
supported: a task set up before the change keeps its `base:` label, and
one with no label takes the new setting. Nor is changing a task's label
once its branch exists. A pull request whose base was changed on GitHub
is another case, settled as the finish says: see "A task's base", above.

## `project_terms`

The words that name the project in the pipeline's files: its
names, its package path, its platform, its domain words.
`SPHarness/scripts/project_traces.py` fails when a file of the pipeline
holds one of them, or the prefix of the task names
([harness-tests.md](harness-tests.md), "The project's traces"). The list itself is the project's: read it in
`.sph/settings.json`.

- **The value**: a JSON array of strings. Each is printable ASCII
  words (`!` to `~`) separated by single spaces, the first character an
  ASCII letter (`[A-Za-z][!-~]*(?: [!-~]+)*`, matched in full): the
  only terms that are found as written — it folds ASCII case only, a
  space in a term matches any run of ASCII whitespace but another
  whitespace character matches only itself, and a term of digits, or one that
  starts with digits, would count on every ordinary occurrence of that
  number. A term outside this rule is refused with an error that names
  the term, escaped as JSON writes it (`"Big\tCorp"`,
  `"\u00e9nergie"`), and the file. Each also does not hold the prefix of
  the task names, in any case, where no ASCII letter or digit touches it (the check of the
  traces counts the prefix already: such a term would count it twice; a word that only
  contains its letters is fine); no two are equal ignoring case. The
  error names the term, the prefix it holds and the file.
- **How a term matches**: in any ASCII case, where no ASCII letter or
  digit touches it on either side — `_`, `-`, `.` and `/` delimit it, so
  a term counts in a path or an identifier, not inside a longer word nor
  in its plural. A space inside a term matches any run of ASCII
  whitespace, line breaks included; a non-breaking space or another
  Unicode space in the text does not match it. An inflected form that should count is a term of
  its own.
- **Absent**: with no key, or no tracked file, there is no term: only
  the prefix is counted.
- **Where it is read**: in the tracked `.sph/settings.json` only; the key
  is **refused in `.sph/settings.local.json`**, with an error that names
  that file. The check of the traces, a check of a tree's own files, reads it,
  with `project_prefix`, **from the tree it checks**
  (`--root`, by default the repository of the script), by the rule of
  [the two files](#the-two-files): a PR that adds a term is checked with
  its own files, locally as in CI.
- **A file that cannot give it** stops the check of the traces: exit 2,
  `"error": "bad project settings"`, the detail naming the file. One other
  script reads the key: `check_project.py`, which says whether its value can
  be used.
- **Adding a term** fails the check of the traces on each file of the pipeline that
  holds it: the same PR removes the word there.

## `reviewer_api_key_helper`

The shell command that prints an API key, so that the reviewers, and in API mode
the phases that an orchestrator leads, can run on API credits. It is each
person's choice, not the project's: one may use credits, another not. How to set it up is in
[install.md](install.md), "The reviewers on API credits"; when the
reviewers use it, in [adversarial-review.md](adversarial-review.md),
"The account the reviewers run on"; what API mode is, in
[leading-a-phase.md](leading-a-phase.md), "API mode and quota mode". The mode is no setting:
the session that leads the phases keeps it, on the user's word
(`api_mode.py`).

- **The value**: a non-empty string, as Claude Code's own setting
  `apiKeyHelper` takes it. Any secret store with a command works. It is a
  command, never the key.
- **Absent**: the reviewers and the phases run on the subscription, and API mode is
  refused.
- **Where it is read**: in `.sph/settings.local.json` of the main
  checkout, for all its worktrees. The key is **refused in
  `.sph/settings.json`**, with an error that names that file.
- **Who runs the command**: Claude Code, when a reviewer or a phase starts on the
  credits. The harness never runs it and never sees the key, and denies
  the command to the agents ([rules.md](rules.md), "The reviewers' API
  key").
- **A file that cannot give it** — the key in the tracked file, a value
  that is not a non-empty string, a local file that cannot be read or is
  not a JSON object — stops, before anything starts, what needs the key or the
  mode: `run_reviewers.py`; `epic_state.py`; `epic_watch.py`; `api_mode.py
  state`, `check` and `set`; a `--led` launch and a turn of `run_phase.py`, when
  the mode chooses their account or when they run on the credits. Exit 2, `bad
  project settings`, the detail naming the file. A stray
  comma so never turns the credits off unsaid. Another hand-off only warns.
  So does a setup, but for a local file that cannot be read or is not a
  JSON object: a setup that needs a worktree stops on it ("The two files",
  above). `check_project.py` says it too.

## `epic_tasks_at_once`, `epic_stronger_model`, `epic_phases` and `epic_context_limit`

How the session that received `/sph-epic` leads an epic
([lead-epic.md](lead-epic.md)). How much runs at once, on what model and how,
depends on each person's quota and account as well as on the project: either
file may hold them, and the local one wins.

| Key | Value | Default | Says |
|---|---|---|---|
| `epic_tasks_at_once` | a whole number from 1 | 3 | how many tasks of an epic run at once |
| `epic_stronger_model` | `true` or `false` | `false` | whether a phase may run on a stronger model than the one of the session that leads the epic. With `false`, the user is asked once for each epic |
| `epic_phases` | `"sessions"` or `"processes"` | `"sessions"` | how each phase runs: a background session, in the desktop app and on the phone; or a `claude -p` process, which the user follows from the session that leads the epic and can turn into a session ([leading-a-phase.md](leading-a-phase.md), "Leading a phase"). Despite its name, it holds for a task that a session leads alone too. In API mode, each phase is a process, whatever this says |
| `epic_context_limit` | a whole number from 100000, or `false` | 400000 | the size, in tokens, from which the session that leads the epic tells the user that its conversation has grown too large, and how to start it afresh. With `false`, it never does |

**Past `epic_context_limit`**, the session writes in the epic's ledger what only it
knows, then says, once, to type `/clear` then `/sph-epic <N>`; it says it again at
each further 100000 tokens ([lead-epic.md](lead-epic.md), "When your conversation
grows too large"). Nothing is emptied without the user. Each request reads the
whole conversation again, so a lower figure costs less for each request, and asks
for more fresh starts. A fresh start has a weight of its own, which may pass
150000 tokens once the session has read what it needs to lead the epic: a figure
near that warns at once, each time.

Another value, or a file that cannot be read, stops `epic_state.py`, which
applies them, `epic_watch.py`, which takes the state from it, and, for
`epic_phases`, the launch of a led phase: exit 2, `bad project
settings`, the detail naming the file. They are read in the main checkout, at
each look: a change counts at once. `check_project.py` says a wrong one too,
before an epic needs it.

## `phase_context_limit`

The size, in tokens, near which Claude Code may summarise the conversation of a
phase. A summary replaces the older part of a long conversation, and the phase
then no longer knows what was said or tried there. This setting is for the
phases that a summary harms: the plan, the diagnosis and the two
implementations. Either file may hold it, and the local one wins.

| Value | Says |
|---|---|
| a whole number from 100000 | Claude Code summarises the conversation when it nears that size, a little before it. A number larger than what the model can hold is taken as that maximum. Any number also switches off the summary of a conversation left idle, which Claude Code may otherwise make well below it |
| `false` | the harness sets no limit. In the local file, it switches off the project's number |

- **No key, or a value that cannot be used**, does what `false` does: the
  person's own Claude Code setting decides, else Claude Code's default, which
  depends on the model and may change from one version to the next. A long phase
  may then be summarised. Only a value that cannot be used is told: the start
  of the phase goes on, with a `Warning:` line that names the file, and
  `check_project.py` reports it. The same line names the worktree's file when
  a number could not be written there.
- **What it costs.** Each request reads the whole conversation again, so a
  phase that grows long costs more with a high limit, on the subscription's
  quota as on API credits: a request at 800K tokens costs about twice one at
  400K. After an hour idle, the whole conversation is paid in full once, at the
  next request. A lower number is the way to spend less.
- **When a change counts**: when `setup_task.py` or `next_step.py` next runs on
  the task's worktree, with or without a launch. They read the main checkout's
  files and write the limit in the worktree's `.claude/settings.local.json`
  ([harness.md](harness.md), "GUI launch surface"). A turn of `run_phase.py`
  does not write it. To give a session at work another limit, edit
  `autoCompactWindow` in that file: Claude Code reads it again by itself.
- **What wins**: a number wins over the person's own size, in
  `~/.claude/settings.json`, where `/autocompact` saves it; `false` gives that
  one back. The environment variable `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, when the
  person sets it, wins over every file, this setting included.
- **Who else gets it**: the reviewers and the other sub-agents that the phase
  starts in the worktree, since they read the same file. The session that leads
  an epic does not: it runs in the main checkout, and has `epic_context_limit`,
  which warns and summarises nothing.

## `worktrees_dir`

The directory in which the worktree of issue `<N>` is `<prefix>_<N>`: a
non-empty string that a path can hold — no NUL character, no lone
surrogate (a JSON `\ud800` escape alone).

- Every `{project}` in the value is replaced by **the project's name**:
  the name of the directory that holds `.sph/`, in the main checkout — the
  main checkout's directory name (`my-project`). `{project}` is
  optional, and no other brace form is special.
- Then the value is an absolute path; a path that starts with `~`,
  expanded to the home directory; or a path relative to the main
  checkout. The result is normalized (`..` removed); symlinks are not
  resolved.
- Absent from both files, it is `../{project}-worktrees`.

Examples, for a project `my-project` whose prefix is `AB`:

| Value | Worktree of issue 7, main checkout `~/dev/my-project` |
|---|---|
| `../{project}-worktrees` (the default) | `~/dev/my-project-worktrees/AB_7` |
| `../worktrees/{project}` | `~/dev/worktrees/my-project/AB_7` |
| `~/worktrees/{project}` | `~/worktrees/my-project/AB_7` |
| `/Volumes/fast/wt` | `/Volumes/fast/wt/AB_7` |

A directory that does not exist is created, with its parents, by
`SPHarness/scripts/worktree-setup.sh`, which receives the resolved directory from
`setup_task.py` (the script does not read the settings). The directory
the task's worktree is in, or will be created in, is checked first: one
that cannot be created — a volume that is not mounted, a read-only
parent, a file on the way, a name too long for the filesystem — stops
the setup before anything is created: exit 2,
`"error": "worktrees directory not usable"`. That directory is the one
the settings give, or the parent of a worktree git already lists for the
task (below), where the script may have to rebuild it.

### Changing it

The new value applies to the worktrees created afterwards. **A worktree
that exists stays where it is** until its task is finished: nothing
moves it, and a session running in it is tied to its directory. A
setup re-run on a task whose worktree git already lists, under the name
`<prefix>_<N>`, keeps that worktree wherever it is — **while it holds its
`.git`**; whether the settings directory can be created is then not
checked, since the re-run does not use it. A worktree so kept is moved
forward when its branch is behind origin's
([phase-protocols.md](phase-protocols.md), "setup-task").

A worktree whose directory was deleted by hand (`rm -rf`, no
`git worktree prune`) is still listed by git. A setup re-run of its
task removes that registration (`git worktree remove --force`, for the
task's branch only) and rebuilds the worktree in the directory the
settings give now. When git still keeps work of it that is nowhere else, what
was staged included, the setup stops instead, and gives the commands that save it or
drop it ([phase-protocols.md](phase-protocols.md), "setup-task"). A directory
recreated since without its `.git` is removed first when it holds only
`.DS_Store` and caches (`__pycache__`, `.pytest_cache`, `.mypy_cache`,
`.ruff_cache`, `.tox`); holding anything else (a `.envrc` included), it
stops the setup, which names the files to move out. An unreadable one
stops it on its permissions. A worktree moved by hand into the
directory the settings give is relinked (`git worktree repair`), not
rebuilt, when it is on the task's branch, or in a rebase or a bisect of it. On no
branch or on another one, it stops the setup, as a directory with a git of its own
does ([phase-protocols.md](phase-protocols.md), "setup-task"). When git
cannot manage it there, because the harness is a submodule, or because its paths
are relative and it is not on that branch, the setup stops before it changes
anything, and names the place to move it back to. The local branch and its unpushed commits are kept. A
**locked** worktree is never removed: the setup stops and says how to
get out — mount its volume and re-run, or `git worktree unlock <path>`
and re-run, which then drops it and rebuilds it.

**A worktree directory that still exists elsewhere is cross-linked.**
When the setup drops a registration whose directory is only out of
sight — a worktree moved by hand anywhere but the directory the
settings give, or one on an unmounted volume that is not locked — the
rebuilt worktree takes the same administrative entry in git. The old
directory's `.git` file then points at the new worktree: `git status`,
`git add` or `git commit` run there read and change the new worktree's
index and HEAD. Copy the uncommitted files out of the old directory,
then delete it; do not run git in it. To avoid it, move a worktree only
into the directory the settings give (none when the harness is a
submodule), and lock a worktree that lives on
a removable volume (`git worktree lock <path>`).

The finish, the cleanup
and the hand-offs start from the worktree's own path or from git, so
they work wherever the worktree is.

The sweep of ghost sessions ([sessions.md](sessions.md), "The sweep") looks in
two directories:
the default one, `../{project}-worktrees`, and the one the settings give
now. **After a change from one non-default directory to another**, the
sessions of a task whose worktree was in the previous one and was
removed by hand, rather than by the finish, are not swept: remove them
with `claude rm <id>`. The finish removes its own task's sessions
wherever the worktree is.

### A directory shared by several projects

Write `{project}` in the value — `../worktrees/{project}` — so that each
project has its own folder. **Without it**, projects whose prefix is
the same mix their `<prefix>_<N>` folders — on a case-insensitive volume,
so do prefixes that differ only in case: the
setup of issue `<N>` in one project finds the other project's
`<prefix>_<N>` in its place, and stops at every run, also when git still lists there
a worktree of the first one that was deleted by hand. It removes nothing, but the
command that it gives, `rm -rf`, would delete the other project's working
directory, its caches and the directory of its running session: do not run it
there, change the value instead.

### A directory inside the repository

Accepted once git ignores it. The directories are compared by
identity, not by spelling: on a case-insensitive volume (macOS),
`.GIT/wt` is inside `.git`. The setup checks it with `git
check-ignore`, so any ignore source git reads counts: `.gitignore`,
`.git/info/exclude`, the user's global excludes. When git does not
ignore it, the setup exits 2 with `"error": "worktrees directory not
usable"` and the line to add, `/<path from the repository root>/`, to
`.gitignore` or `.git/info/exclude`; it never writes an ignore rule
itself. The main checkout itself and a directory inside its `.git` are
refused.

Checked for that layout (2026-12-09, Claude Code 2.1.335, throwaway
repositories):

- a session started in a nested worktree loads that worktree's own
  `CLAUDE.md` (and the `AGENTS.md` it imports), hooks and agents, as a sibling worktree does; it also
  loads the main checkout's `CLAUDE.local.md`, which a sibling does not;
- on main, with the ignore line: `git status` is clean, `git clean -fdx`
  skips the worktree (`-ff` removes it), and so do the tools that follow
  git's ignore rules (ripgrep); without the line, they descend into it;
- inside the nested worktree, git and those tools see its files.

Not checked: how an IDE indexes a nested directory, and how the project's
own tools do.

**`.claude/worktrees/` is a poor choice.** Claude Code's periodic
cleanup removes the worktrees it created for subagents and background
sessions there once older than `cleanupPeriodDays` (30 days by
default), and exempts hand-made worktrees only outside
`.claude/worktrees/` (<https://code.claude.com/docs/en/worktrees>);
its changelog (2.1.246) fixed that sweep removing hand-made worktrees
there that a background-session record pointed at — and the pipeline
runs each phase as a background session in its worktree. Not probed:
reported from the documentation and the changelog.

A directory on a volume that is not mounted makes every worktree under
it look gone to the sweep, which then removes their sessions.

## Adding a setting

Add the key to `project_settings.py` with its own check, so that the
error names the file — `worktrees_dir` is checked in `load`,
`project_prefix` in `project_prefix()`, `paths` in `paths()`,
`base_branch` in `base_branch()`, `project_terms` in `project_terms()`,
the four of an epic and `phase_context_limit` in the functions of their names —
and say which file may hold it: both by default, the tracked one only for
a fact of the project (`project_prefix`, `paths`, `base_branch`,
`project_terms`). Add it to this doc. Give it a default unless a project
must state it: only `project_prefix` and `paths` are required. A key every
reader ignores today is ignored, not refused: a newer key in a file does
not break an older checkout. The one exception is inside `paths`, where an
unknown key is refused: a misspelled list would turn its paths `unknown`
in silence, and the tree that holds the setting holds the harness that
reads it.
