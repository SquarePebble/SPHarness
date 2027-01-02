# Installing the harness in a project

To put the harness in a project, type this line in a terminal, at the root of the
project, on its main checkout and on the branch where its work starts:

```bash
git submodule add -b release https://github.com/SquarePebble/SPHarness.git SPHarness && python3 SPHarness/scripts/adopt.py
```

It downloads the harness's own Python into the project, in `.sph/python`, which git ignores, and asks before
it changes anything else. Then it starts a session of Claude Code that leads you
through the rest, from your phone too. What it does, asks and leaves: "The line that starts
an adoption", below. What the machine must have before you type it: "What a machine needs", below.

On every other machine, where the project has the harness already, one line makes a clone ready:

```bash
git submodule update --init SPHarness && SPHarness/sph setup
```

What it does: "A new machine", below.

Read this page to put the harness in a project, to set up a new machine, to
move a project to another version of the harness, or to run the reviewers
on API credits ("The reviewers on API credits", below).

The harness is the directory `SPHarness/`, at the root of the
repository: plain files of the project, or a git submodule, the harness's
own repository at the same place ("The harness as a submodule", below).
Claude Code and GitHub read some of its files in their own
places, `.claude/` and `.github/`; the project writes the rest. Two
commands do the link:

- `SPHarness/sph SPHarness/scripts/sync_project.py` puts in the project what the
  harness needs there, and nothing else, the label `scale:epic` on GitHub
  included;
- `SPHarness/sph SPHarness/scripts/check_project.py` says what the project lacks,
  with what to do for each thing. It changes nothing.

A third one, `python3 SPHarness/scripts/adopt.py`, the second half of the line above, starts
an adoption: it runs both, and writes a first text of what the project must write. The
command `/sph-adopt`, in a session, leads the rest.

A last one, `SPHarness/sph setup`, is for the machine, not for the project: each machine needs it, and it
changes nothing that the project commits.

**Versions.** The harness's repository publishes each version on its branch
`release`, which holds the harness alone, at its root, under a tag
`release-vYYYY.MM.DD.N`. A project takes the harness from there, never from
another branch: those hold the harness's own development, its settings,
pages and stories beside it. As plain files, `SPHarness/` is the content of
`release` at such a tag; as a submodule, a commit of `release`.
`SPHarness/VERSION` says which version a project holds, and
[upgrade-notes.md](upgrade-notes.md) what each version asks of the
projects that move to it.

## What a machine needs

Before the harness, on each machine, and each one logged in:

- **the `claude` command**. The desktop app of Claude does not install it: the harness starts its sessions
  and its reviews with the command. Install it with `curl -fsSL https://claude.ai/install.sh | bash`. It goes into
  `~/.local/bin`, which the `PATH` of macOS does not hold: do what the installer says of your `PATH`. Then, in a new
  terminal, run `claude auth login`;
- **the `gh` command**, GitHub's. Install it with `brew install gh`, or from <https://cli.github.com>, then run
  `gh auth login`;
- **a `python3` from 3.9 on**, the one of macOS included, for the first command alone: the harness then runs on a
  Python of its own.

A terminal, a session or the desktop app that was open during an install keeps its old `PATH`, and does not find the
new command: open it again. After a login, nothing has to be opened again.

`check_project.py` says which of `claude` and `gh` is missing or logged out, with the command to type.

## The line that starts an adoption

The line adds the harness as a submodule, at the last published version, then runs
`SPHarness/scripts/adopt.py`, which does the four steps of "Install", below, but for what only
the project can write.

**It gets its Python first.** The harness runs on a Python of its own, whatever the machine has: the
script downloads it into `.sph/python`, in the project, says so, and asks nothing
([quality-gate.md](quality-gate.md), "The harness's environment"). Typed in a worktree or in a subdirectory, the line is refused before the
download. The setup of the harness never asks for a password: when `pip` is set to a private index that wants
one, save it where `pip` finds it before you type the line.

**Then it checks**, and changes nothing else when it refuses. It needs `claude` and `gh`, each logged in
("What a machine needs", above), a repository of the project on GitHub, a last commit that does not hold the harness, a clean tree, and no commit of your branch that
GitHub lacks: commit or stash your own changes, and push, before you type the line. Each cause is one `error:` line, with what to correct and
the command to go on.

**It asks one question**, in the terminal: whether to give Claude Code the rights that the
harness needs in this repository. It shows them, the broad ones with what they can do, and
says what a yes starts. What they are: "2. What the harness gives", below. Any answer but `y`
or `yes` is a no, and changes nothing: of the harness, only the line's submodule and `.sph/python` are there,
which the commands that it prints remove. No option answers for you, and with no terminal it refuses.
Stay until its last line: one command may remain to paste.

**On a yes, it leaves**:

- the environment of the harness, `.sph/venv`, and its Python, `.sph/python`, which git ignores;
- the branch `sph-adoption`, cut from the commit that you were on;
- one commit on it, `Add the harness`, which is not pushed: the submodule, the files that
  `sync_project.py` gives, and a **skeleton** of each file that the project must write and
  does not have;
- the labels of the lanes and of the epics, in the project's repository on GitHub. One that
  cannot be made is a `warning:` line;
- `.claude/settings.json`, **not committed**: it holds the rights. Read it
  (`git diff .claude/settings.json`, or the whole file when it is new). The session shows it
  to you, then commits it;
- a session of Claude Code in the background, `<directory of the project> adoption`, with
  Remote Control: it is in the desktop app and on your phone. It leads you through the
  principles, then the few decisions that are yours, opens the pull request, and merges it on
  your yes ([adoption.md](adoption.md)).

It replaces no file of the project. `.gitignore` and `.claude/settings.json` receive the harness's
part. An `AGENTS.md` or a `CLAUDE.md` that exists receives its line at its end; the session then
moves the rules of `CLAUDE.md` to `AGENTS.md`, as they are: one text, for every tool. Two that have
the same text, but for their first line, are left as they are, and named: the project keeps them
identical, and the session makes them one. One that is a link
is left as it is, and named, `left: …`: make it a file of its own, then run the script again. When `AGENTS.md` is
the link, both are left. So is an entry file that cannot be read, that ends in a block of code that is not closed, or
whose name has other capitals, on the disk or in git, such as `claude.md`: the line says what to do.

It refuses, before its question, a project where `.claude`, `.github` or another directory that it writes
in is a link or a submodule, or has other capitals in its name, on the disk or in git, such as `Docs`: git
could not commit the files there. On a disk that ignores capitals, git may keep a name that the disk shows no more.

A file that the project's `.gitignore` hides is written, left out of the commit, and named with
the pattern, `not committed: …`, by each run until the pattern is corrected.

**Last, it says what is still missing**, as `check_project.py` does. A skeleton counts as missing
until it is written: it holds one line with the text `SPHarness skeleton:`, which says what to write.
The session writes them with you; "3. What the project writes", below, says more of each file.
When this check crashes, the adoption stops there, as a step that failed, and opens no session.

**When Claude Code refuses to start the session**, as in a folder that it was never told to
trust, the last lines give the command that opens it in the terminal: paste it, and answer
what it asks. The session is then on your phone as well. A run that starts none, such as one
made again later, gives the same command. In any session on the main checkout, `/sph-adopt`
goes on from where the adoption stands.

**When a step fails**, what was done stays: correct the cause and run
`python3 SPHarness/scripts/adopt.py` again, which goes on from there. When a hook of the
project refuses the commit, the script gives the `git add` and the `git commit` to run by hand, with
the message that you want. Once the harness is committed, the script commits nothing more: run
again, it only says what is still missing. When it is the project check that crashes, and
crashes again at each run, `/sph-adopt`, typed in a session of Claude Code on the project,
goes on from there.

## Give an adoption up

In the session of the adoption, say it: it says what is lost, asks once, then does all that
follows. By hand:

**Before the branch is cut**, after a refusal, a no or an environment that could not be
built, the script prints the commands that undo the line. Run them as they are: `git status` then shows what it showed before the line.

**Once the branch `sph-adoption` exists**, go back to the branch where you were and delete it. This
loses all that was written on it, by the script and by you:

```bash
git add -A
git stash push -m "the adoption given up"
git switch <the branch where you were>
git branch -D sph-adoption
rm -rf SPHarness .git/modules/SPHarness .sph/venv .sph/python
git config --remove-section submodule.SPHarness
```

The stash keeps what was not committed, in case you want it back: `git stash drop` deletes it.

When the branch was pushed, close its pull request, if there is one, then delete it on GitHub:
`gh pr close sph-adoption`, `git push origin --delete sph-adoption`. Last, remove the session:
`claude agents` lists it, `<directory of the project> adoption`, and `claude rm <id>` removes it.

**These commands leave the files that git ignores**, those that the script named
`not committed: … git ignores it`. Remove them by hand, `.claude/settings.json` first: while it is
there, the agents keep the rights, and the hooks run a script that is gone. In a file that the project had
before, take out the harness's part alone: in `.claude/settings.json`, the rules and the hooks that name `SPHarness/scripts/`,
the `git` and `gh` rules that you do not want, `autoMemoryEnabled` and `BASH_MAX_TIMEOUT_MS`; in an entry
file, its line.

The labels made on GitHub stay: delete those that you do not want with `gh label delete <name>`.
Once the adoption is merged, the project has the harness: "Remove the harness", below.

## Remove the harness

Once an adoption is merged. Any session does it on the user's word, on the main checkout. One pull
request takes away what the harness brought, and gives back what the adoption changed. **What
stays**: the work of the tasks, their stories in `docs/stories/`, their issues, and the labels.

**1. End the open tasks**, each finished or abandoned: `git worktree list` shows their worktrees.
Their commands go with the harness.

**2. Find what brought it**, on the base, up to date:

```bash
git log -1 --no-patch --first-parent --diff-merges=first-parent --diff-filter=A --format=%H -- SPHarness
gh pr list --head sph-adoption --state merged --limit 1 --json mergeCommit --jq '.[0].mergeCommit.oid'
```

The first line gives `<first>`, the commit that added the harness. The second gives `<last>`: the same
one after a merge commit or a squash, the last of the commits of the adoption after a rebase. With no
such pull request, as for a harness put there by hand, `<last>` is `<first>`, and what other commits
brought for the harness is taken out by hand, in step 4.

**3. Take back what later versions brought**, on a branch, before the adoption itself: the command
that knows what a version brought goes with it. The harness goes back to the version of its adoption,
and its own command removes what that version did not have. When it is still at that version, nothing
is committed. Its command starts on the harness's own Python, for that version may have no launcher:

```bash
git switch -c remove-the-harness
git -C SPHarness checkout --quiet $(git rev-parse <last>:SPHarness)
.sph/venv/bin/python SPHarness/scripts/sync_project.py --files-only
git add --all
git diff --cached --quiet || git commit -m 'Take the harness back to the version of its adoption'
```

**4. Revert the adoption**, all its commits at once, whatever the kind of its merge:

```bash
git cherry-pick --no-commit $(git commit-tree -p <last> -m 'The project before the harness' '<first>^^{tree}')
```

The commit that it makes goes from the end of the adoption to the project as it was before, and
its changes are put on what the project is now. Git leaves its marks in each file that changed since,
all in one go. In a file that is the project's, take the adoption's part out, and keep what was written
since: `git add <path>`. A file that is only the harness's goes: `git rm <path>`. **Never
`git add --all` from here on**: the harness's part of `.gitignore` is gone, and that would commit its
directory, its environment and the settings of this machine. Then look at four things:

- **nothing of the harness is left**: `git ls-files SPHarness` prints nothing;
- **the rules of the agents** written since in `AGENTS.md`: they go where the project had its own
  before, `CLAUDE.md` for one;
- **`.claude/settings.json`**: a general right, `git …` or `gh …`, that a later version brought is
  still there. Take it out;
- **the pages written with the user**: `docs/product/principles.md` first, then
  `docs/project/context.md` and `docs/project/rules.md`. Name them, and ask which to keep. For each
  one that is kept: `git checkout HEAD -- <page>`.

**5. Commit what is staged**, a plain `git commit`. Copy step 6 first: this page goes with it.

**6. Clean the machine** of what git ignored, which is still there. On this one, now: a check of the
project that the adoption kept out of `SPHarness/` would go into it again. On each other one, once the
pull request is merged and the base is pulled:

```bash
rm -rf SPHarness .git/modules/SPHarness .sph
git config --remove-section submodule.SPHarness
find .claude -path '*/agents/sph-*.md' -delete
find . -maxdepth 1 -name '.lane_check_cache*' -delete
```

`.sph` holds the settings of that machine, `.sph/settings.local.json`: read it first. In
`.claude/settings.local.json`, take out the keys `agent`, `effortLevel`, `autoCompactWindow` and
`idleCompaction`, when they are there, and the rules of `permissions.deny` that name the command of
the API key. A session that was open keeps the hooks until it ends.

**7. Open the pull request**: run the project's own checks, push, `gh pr create`. Its body holds the
commands of step 6, for the other machines. It is merged by hand, on GitHub: the finish belongs to the
harness.

## Install

By hand, step by step: what the line above does, as the reference, and the way for a harness held as
plain files. Run everything from the root of the repository, on the main checkout, on a machine that has what
"What a machine needs", above, says.

### 1. The environment

```bash
python3 SPHarness/scripts/harness_env.py --setup
```

It downloads the harness's own Python into `.sph/python`, without a question, and builds on it
`.sph/venv`, the harness's environment
([quality-gate.md](quality-gate.md), "The harness's environment"). It is the one step that needs a `python3` on the machine: the
next commands start with the launcher, `SPHarness/sph`, which runs them on
that environment.

### 2. What the harness gives

**Read this before you run the command.** It gives Claude Code rights in
this repository. They are the list `permissions.allow` of
[`SPHarness/install/claude-settings.json`](../install/claude-settings.json),
added to the project's `.claude/settings.json`, so that a task runs to its
end without a prompt:

- They hold for **every** Claude Code session in the repository, not only
  for the tasks of the harness, and for everyone who works in it once the
  file is committed.
- They let it run the harness's scripts, and the `git` and `gh` commands
  that a task uses.
- Some are broad. `git push` can overwrite or delete a branch of the
  repository. `gh api` can write to **any** repository that your `gh`
  login can reach. `git checkout`, `git stash`, `git rebase` and
  `git branch` can lose work that is not pushed.

```bash
SPHarness/sph SPHarness/scripts/sync_project.py
git diff .claude/settings.json
```

**Read that diff before you commit it** (the whole file, when it is
new). The command also turns Claude Code's auto-memory off in the
project, and adds three hooks, which all run
`SPHarness/scripts/session_guard.py` ([sessions.md](sessions.md),
"The record, and the sessions' end").

Last, it makes the label of the epics, `scale:epic`, in the project's
repository on GitHub, when it lacks it ([epics.md](epics.md)). When `gh`
cannot answer it prints one `warning:` line, and the rest is done: run it
again before the first epic.

It stops before it writes anything when it cannot do its work without
touching what is the project's: each cause is one `error:` line. A file
"does not bear its mark" when the project has one of the same name:
rename the project's.

### 3. What the project writes

```bash
SPHarness/sph SPHarness/scripts/check_project.py
```

Do what each `missing:` line says and run it again, until it ends on
`nothing is missing`:

| Thing | What to write |
|---|---|
| `.sph/settings.json` | below; every key is in [settings.md](settings.md) |
| `docs/project/context.md`, `docs/project/rules.md` | what each holds is in [rules.md](rules.md), "Sources of truth" |
| `docs/product/principles.md` | the project's principles, a numbered list where each one opens with its title in bold: [principles-interview.md](principles-interview.md), "The form of the page" |
| the sections of `docs/project/rules.md` | "Lanes", "The quality gate" and "Doc maintenance", each opening on a link to the rule of the method it completes; `check_project.py` prints the link |
| `AGENTS.md` | what the project is, in a few lines, and the line `@SPHarness/docs/method.md` |
| `CLAUDE.md` | the line `@AGENTS.md`; a project that has one adds the line to it, and moves the rules that it holds to `AGENTS.md`, but for what is specific to Claude Code. When it is a link to the page of another tool, make it a file of its own first: else that page would import itself |
| `scripts/project/verify.sh` | the project's checks and tests, [project-scripts.md](project-scripts.md); the four other bricks only when the project needs them |
| the labels `kind:bug`, `kind:feature`, `target:product` and `target:factory` | on GitHub: `check_project.py` prints each command |
| the `claude` command, `gh` | nothing in the project: it is this machine that lacks one, or its login. Type the command of the line; "What a machine needs", above |
| the lane of each issue form | exactly one `kind:*` and one `target:*` label ([lane-model.md](lane-model.md)), in the project's own forms too |

The smallest settings, for a project whose code is in `src/` and its
tests in `tests/`:

```json
{
  "project_prefix": "AB",
  "paths": {
    "shipped": ["src/"],
    "product": ["tests/"],
    "factory": ["scripts/", ".github/", ".gitignore"],
    "neutral": ["README.md"]
  }
}
```

Keep `.github/` and `.gitignore` in `factory`: the harness writes there,
and a task that updates it commits only the paths that its settings list.

A `note:` line asks for nothing: it says what a choice of the project
means. A `skipped:` line says what could not be looked at, and why. The
labels are skipped when `gh` cannot answer: when it is missing or logged
out, a `missing:` line says so too. The `claude` command is skipped when it
gives no answer that can be read.

### 4. The agents

```bash
SPHarness/sph setup
```

It writes the agents, which `check_project.py` only tries, then runs that check again ("A new machine", below).
The agents are never committed: each machine makes its own with this command, and the setup of a task
makes those of its worktree. Commit the rest, then start a task with `/sph-setup-task`.

## A new machine

First `claude` and `gh`, each logged in: "What a machine needs", above. Then, in a terminal, at the root of a
clone of a project that has the harness:

```bash
git submodule update --init SPHarness && SPHarness/sph setup
```

The first half fills `SPHarness/`, which a plain `git clone` leaves empty; it does nothing when the harness is plain
files of the project. The second half makes the clone ready. It asks nothing, and does in order:

1. the harness's environment, built, updated or repaired, as `harness_env.py --setup` does
   ([quality-gate.md](quality-gate.md), "The harness's environment");
2. the files of `SPHarness/`, when it is a submodule that is not at the commit that the project records: it brings them
   there, says so in one line, and does step 1 again with them. Work made inside is never moved: the command stops and
   names it;
3. the agents;
4. the project check, `check_project.py`, which says what the project and the machine still lack.

**Its last line says what is left**: `nothing is missing`, exit 0; `<n> missing`, exit 1, and each `missing:` line above
says what to do; or `failed: <step> — <what to do>`, exit 2: it stopped at that step, for the cause said above, and did
nothing of the next ones.

**Later**, after a `git pull` or when something no longer works, `SPHarness/sph setup` alone does it again. It changes
nothing of the project's own environment, and no file that git tracks but those of the submodule. In the worktree of a
task, it acts on that worktree.

## The reviewers on API credits

The reviewers are most of what a task costs. With an API key of your own,
they run on its credits whenever your Claude subscription needs sparing,
and on the subscription the rest of the time
([adversarial-review.md](adversarial-review.md), "The account the
reviewers run on"). Nothing is asked after these two steps, from the
phone either.

The same key pays for whole phases, **only in API mode**: tell the session
that leads your epic or your task "API mode", and every phase that it then
starts runs on the credits, its reviewers included, until you say "quota mode"
or the quota of your subscription is back, even when you ordered it while the
quota was fine; after "API mode, keep it", only "quota mode" ends it. The session
also proposes API mode when the subscription needs sparing, and never switches to
it without your yes
([leading-a-phase.md](leading-a-phase.md), "API mode and quota mode"). A task that you
lead by hand stays on the subscription. Measured on past tasks at the public
prices, reviewers included, a plan costs about $11 and an implementation about
$22, twice as much for one in ten. You are told what each phase cost and
alerted at every $30; nothing is stopped: set the hard limit yourself, on your
Anthropic account.

You do both steps yourself, by hand. **The key never goes in a session's
chat**: a session that is asked how to do this tells the steps, and
neither asks for the key nor runs these commands.

**1. Store the key.** On a Mac, type this in your own Terminal:

```bash
security add-generic-password -U -a "$USER" -s sph-reviewer-api-key -T /usr/bin/security -w
```

It asks for the key without showing it: with `-w` last, the key is neither
in the command nor in the shell's history. `-T /usr/bin/security` lets the
command of step 2 read the entry without asking you on the Mac's screen.
Run it again to replace the key. On another system, use a secret store
whose command prints the key without asking.

**2. Name the command that prints it**, in `.sph/settings.local.json` of
the **main checkout**, even when you work in a task's worktree. Create the
file when it does not exist; git ignores it:

```json
{
  "reviewer_api_key_helper": "security find-generic-password -s sph-reviewer-api-key -w"
}
```

In a file that holds other keys, add the line beside them, with a comma
between two keys. The next review uses it, and the line it gives you says
which account ran the reviewers and why. Remove the line to go back to the
subscription alone; when API mode is on, say "quota mode" first to the session
that leads the work, or the mode may come back with the line. The key alone starts no phase on the credits: that takes API
mode.

**The limits:**

- The harness denies the command of step 2 to the agents, in
  `.claude/settings.local.json` of the worktree and of the main checkout.
  That stops an accidental read, not a determined one: another way to
  write the command passes.
- A session started before the first hand-off or review with the setting
  does not hold that denial.
- When Claude Code's `/usage` gives no figure, which happens at times,
  measuring the quota takes a tiny run on the subscription at each review.
- An `ANTHROPIC_API_KEY` in your environment comes before this setting:
    Claude Code pays a reviewer or a phase with it, and the line of the review, or
  the session that leads the phase, says so.
  Unset it to use the key stored here.
- A reviewer loads no MCP server, the claude.ai connectors
    included: no reviewer uses one. A phase on the credits loads the MCP servers of
  a session, but the claude.ai connectors, which an API key does not load.
- A phase on the credits is a process, not a session: the app and the phone do
  not show it. Take it over to see it there: it then goes on on the
  subscription.

## Update

For a harness held as a submodule, `/sph-update-harness` does the whole
move, these commands included ("Move to another version", below). By
hand, or for a harness of plain files, after `SPHarness/` has moved to
another version (for a submodule, stage it first: "The harness as a
submodule", below):

```bash
python3 SPHarness/scripts/harness_env.py --setup
SPHarness/sph SPHarness/scripts/sync_project.py
SPHarness/sph SPHarness/scripts/check_project.py
```

Read the diff of `.claude/settings.json` again: a version can bring new
rights. Then commit all of it at once, the harness and what the two
commands changed. Nothing does it for you, so that nothing changes in a
project without a person seeing it; a forgotten `sync_project.py` fails
the project's CI, whose check `SPH Harness tests` looks at what the project
lacks on every pull request ([quality-gate.md](quality-gate.md), "CI").

## The harness as a submodule

A project can hold the harness as a git submodule: it then records one
commit of the harness's repository, and no file of it. Everything above
holds, and the pipeline does the rest: the setup of a task fills
`SPHarness/` in its worktree, the finish and the release bring the main
checkout's to the commit that the project records
([phase-protocols.md](phase-protocols.md)).

**Add it**, before step 1 of the install:

```bash
git submodule add -b release <the harness's URL> SPHarness
git config -f .gitmodules submodule.SPHarness.fetchRecurseSubmodules false
git add .gitmodules
git commit -m "Add the harness"
```

The second line keeps the project's fetches to the project. Without it,
git also fetches the harness when the project moved to another version of
it, and a harness's origin that does not answer then stops a review, a
setup or a release. `check_project.py` says when the line is missing.

**Clone** a project that has it as any other, then, at its root:

```bash
git submodule update --init SPHarness && SPHarness/sph setup
```

Until then `SPHarness/` is empty, and each hook of Claude Code says so. What the line does: "A new machine", above.

**Pull.** After a `git pull`, the files of the harness are still the old ones: run
`SPHarness/sph setup`, which brings them to the recorded commit, then the environment and the agents.
Nothing does it for you, so that nothing changes under a session that is
working. When it answers that it cannot open `setup`, the files are older than this command: type the line of
"Clone", above, that one time. Its first half leaves a commit made inside `SPHarness/` behind without a word, where
`SPHarness/sph setup` stops and names it: push such a commit to a branch of the harness's origin first.

**Move to another version** with one command, on the main checkout:

```text
/sph-update-harness [release-vYYYY.MM.DD.N]
```

With no tag it takes the newest published version. It does nothing when the
project's base already records that version, or when the tag is not a published
one. It may first ask, on a card:

- **the version is older** than the one the base records: whether to roll back.
  On yes, it moves the same way;
- **a move is still open**, set up by an earlier run and not finished: pick it up,
  or abandon it and start this one. An abandoned move loses its worktree, with the
  files that are not committed there, and its branch, and a phase at work there is
  stopped; its pull request is closed unmerged, and its issue as not planned.
  When nothing else keeps some of its commits, it asks first; on a no, the
  move stays open, its pull request already closed.

Then it sets a task of the project up, and that task's session,
`sph-update-harness`, does the move in its worktree: the steps below,
the three commands of "Update", the pre-commit run, a commit
and a pull request. It writes no code of the project. Its commands name the main
checkout's script by its whole path, and no right allows such a command: auto
mode judges each one, and in another mode Claude Code asks before each. The
session itself asks:

- **the new version's [upgrade notes](upgrade-notes.md) ask the project
  something**: file an issue of the project for that work and abandon the move, go
  on when the project needs nothing for them, or stop;
- **a check fails**: try again, when the cause may pass, file an issue and abandon
  the move, or stop;
- **"Finish the task?"**, under the summary of the pull request, the change of the
  agents' rights first: read it, for no review loop reads the move. The checks, CI
  and your reading stand for it. The finish is that of any task: when the project's
  base moved meanwhile, it merges it into the move and runs the local gate on the
  result, up to an hour, before it merges. A red gate is a failed check, above.

An issue filed so goes through the normal pipeline. A stop keeps the task as it
is. In its worktree, `claude --agent sph-update-harness` picks the move up; tell
that session "abandon the move" to abandon it: it says what is lost, asks once,
and merges nothing.

The newer of the two versions, the one in place and the one asked for, leads the
move. When the version moved to needs a newer Python, the move downloads it and builds the environment again,
by itself, before anything else. Why, and what happens when it cannot run: the docstring of
`SPHarness/scripts/update_harness.py`.

**By hand**, in a task of the project, the way without the command:

```bash
git -C SPHarness fetch --tags origin
git -C SPHarness checkout release-vYYYY.MM.DD.N
git add SPHarness
```

`release-vYYYY.MM.DD.N` is the version to take; `origin/release` takes the
last one published. `cat SPHarness/VERSION` says which one the project then
holds. Read the new version's `SPHarness/docs/upgrade-notes.md`: its
sections that the old one lacks are what the version asks of the project.

Then the three commands of "Update", above. `git add SPHarness` comes
before the checks: `check_project.py` compares the files with the commit
that is staged, and calls anything else an accident. Such an accident
exists: a merge of the base moves the recorded commit, not the files, and
the next `git add SPHarness` would put the old version back. Run
`git submodule update --init SPHarness` after such a merge.

**What is made inside.** A commit made in `SPHarness/` shows in the
project's `git status` as ` M SPHarness`, as an edited file does, until
the project records it; from then on, or when it is on another local
branch, nothing shows it. Nothing ever shows a stash. All of it goes away
with the worktree. The finish looks for them: it merges nothing and
removes nothing while one is on no branch of the harness's origin. The
question of `/sph-abandon-task` names those that go.

**The harness's repository changes its address.** Git keeps the first one
on each machine, whatever `.gitmodules` says since. Once the main checkout
has the new `.gitmodules`, run there `git submodule sync SPHarness`.

**The project's own workflows.** A workflow of the project that runs a
file of `SPHarness/` asks its checkout for the submodules, as
`sph-harness.yml` does:

```yaml
- uses: actions/checkout@v5
  with:
    submodules: true
```

A private harness repository is not supported: GitHub's default token of
a workflow cannot read it.

### Replace the directory by the submodule

For a project that holds the harness as plain files, in a task of the
project, in its worktree:

```bash
git rm -r -q SPHarness
rm -rf SPHarness
```

The second line matters: git leaves there what it does not track, the caches
of Python first, and adds no submodule over a directory that holds something.
Then "Add it", above, whose commit records the two changes at once, and the
three commands of "Update".

Each other checkout meets the same leftovers when it takes the move in:

- **The main checkout** is brought by the finish of the task. It removes
  what Python alone wrote there, the `.pyc` files of the `__pycache__/`
  directories and the directories then empty, and fills the submodule. With
  any other file there, ignored by git or not, it removes nothing: a
  `Warning:` line names the first files, what to do, and what did not run.
- **The worktree of another task** and **another clone**. In this order: the worktree merges the base, or the clone
  pulls, so that it records the submodule; then move out of `SPHarness/` what you want to keep; then run there:

  ```bash
  rm -rf SPHarness
  git submodule update --init SPHarness && SPHarness/sph setup
  ```

  Until then each hook of Claude Code says it. For the worktree of a task,
  the setup of the task, run again, fills it too, as the finish does; with any
  other file there, it stops.

## What `sync_project.py` owns

The originals are in `SPHarness/install/`. To change what the harness
gives, change the original, then run the command again.

| In the project | What is the harness's | What it never touches |
|---|---|---|
| `.claude/commands/sph-*.md`, `.github/workflows/sph-harness.yml` | the whole file, known by its mark, the line "Generated by …". Written again when it differs; removed when the harness no longer has it | every other command and workflow. A file of the same name with no mark stops the run |
| `.github/ISSUE_TEMPLATE/`: a form for each lane, and `config.yml`, which turns blank issues off | nothing, once written: the form of a project asks its own questions | any form that exists. An improvement of the harness's forms does not reach it |
| `.claude/settings.json` | `autoMemoryEnabled`; the harness's keys of `env`, written as the original says, but a number there is a floor: a project's higher number stays (`BASH_MAX_TIMEOUT_MS`, the longest a command may run: at least an hour, for a release step that runs long and for a pre-commit run that first waits for another heavy run of the machine); and each permission and hook that names a file of `SPHarness/scripts/`: added, replaced and removed as the original says. The general permissions (`git …`, `gh …`): added when missing | every other key and entry, and their order. A general permission that the harness no longer needs stays: remove it by hand |
| `.gitignore` | the block between `# >>> SPHarness` and `# <<< SPHarness`, which covers `.sph/epics/`, where the epics' documents are edited | every other line |
| the labels on GitHub | `scale:epic`, made when it is missing | every other label, and that one once it exists |

The file `.claude/settings.json` keeps its indentation, but a list that
was written on one line is spread over several when the file changes.

`sync_project.py --check` writes nothing: exit 0 when nothing differs, 1
with one line for each difference, 2 when a file cannot be used.
`sync_project.py --files-only` writes the files and leaves the label out.
Neither asks anything of GitHub.

## Why no right for these three commands

Claude Code asks before it runs `sync_project.py`, `check_project.py` and `adopt.py`, and it
must: no permission of the harness names them. With a right for `sync_project.py`, an agent
could change the original of the permissions, run the command, and widen its own rights with
no question asked. `adopt.py` runs that same command. It also asks its own question, in the
terminal, which an agent cannot answer.

`SPHarness/sph setup` has no right either, for it ends on the project check. A person types it. An agent that
only lacks the environment or the agents runs `harness_env.py --setup` or `render_agents.py`, which have theirs.

`/sph-update-harness` runs the first two through the verb `sync` of
`update_harness.py`, which auto mode judges and another mode asks for ("Move to
another version", above), and only on the files that the harness's maintainer
published: `sync` refuses, and runs nothing, unless
`SPHarness/` holds exactly the commit that the harness's origin publishes
under the move's tag, with nothing that `git status` reports in it (an
edited or added file, a commit made there; Python's caches, which the
harness's own `.gitignore` ignores, do not count). The script that checks
it is published too when the version moved to leads: the main checkout's
passes the call on to that version's, extracted from the published commit
at each call and never kept, so that no edit between two calls reaches it.
The rights then come
from the harness's maintainer, not from the agent, and the user reads
their change in the pull request before the merge. A question there would
hold a move started from the phone until someone sees it and answers.
