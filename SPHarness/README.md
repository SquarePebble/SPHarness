# SPHarness

A development harness for Claude Code. You say what you want changed in your project, and it takes
it from a GitHub issue to a merged pull request: a plan that you approve, the code with its tests, a
review, then the merge, on your yes. You decide what matters, from your phone too.

## What you need first

Once on each machine:

- **Git, and a `python3`**, 3.9 or newer. The one of macOS is enough.
- **`gh`**, the command of GitHub, logged in. Install it with `brew install gh`, or from
  <https://cli.github.com>, then run `gh auth login`.
- **`claude`**, the command of Claude Code, logged in. Install it with
  `curl -fsSL https://claude.ai/install.sh | bash`, then, in a new terminal, run `claude auth login`. The
  desktop app does not install it.

Then take the case that is yours: [a project that does not have the harness](#add-it-to-a-project), or
[a project that has it, on a new machine](#set-up-a-new-machine).

## Add it to a project

The project is on GitHub, and your work is committed and pushed. In a terminal, at the root of the
project, paste this line:

```bash
git submodule add -b release https://github.com/SquarePebble/SPHarness.git SPHarness && python3 SPHarness/scripts/adopt.py
```

**What happens next**

1. It downloads a Python of its own into the project, shows you the rights that Claude Code needs
   there, and asks you one question. Type `y` to go on. Any other answer stops there.
2. A session of Claude Code opens by itself, `<your project> adoption`. It is in the desktop app and
   on your phone.
3. That session asks you what it must know about your project, opens a pull request, and merges it
   when you say yes.

**What is left to you**: answer the session. You have no other command to type.

`/sph-adopt` is the command that runs in that session: the line has already started it. You type it
yourself, in a session of Claude Code on the project, only to go on later. When the session could
not open, the last lines in the terminal give the command to paste.

To undo it:
[Give an adoption up](https://github.com/SquarePebble/SPHarness/blob/release/docs/install.md#give-an-adoption-up).

## Set up a new machine

The project already has the harness, and you have just cloned it. In a terminal, at the root of the
project, paste this line:

```bash
git submodule update --init SPHarness && SPHarness/sph setup
```

**What happens next**: it fetches the harness, downloads its Python, prepares its agents, then checks
the project and the machine. It asks you nothing.

**What is left to you** is in its last line:

- `nothing is missing`: the machine is ready.
- `3 missing`, or another number: as many lines above start with `missing:`, and each says what to do. Do
  it, then run `SPHarness/sph setup`.
- `failed: …`: it stopped there, and the line says what to do.

It installs nothing of your project: its own tools are yours to install, as on any machine.

Later, after a `git pull` or when something no longer works, run `SPHarness/sph setup` again. When it
answers that it cannot open `setup`, paste the whole line above. If you made a commit inside `SPHarness/`,
push it first: that line would leave it behind without telling you. When that changes nothing, the project
has an older version of the harness: its own page `SPHarness/docs/install.md`, "A new machine", says what
to run.

## Your first task

Open a session of Claude Code on the project, and type `/sph-setup-task`, then what you want. It asks
you one question, then plans the work with you.

## To know more

- [Install, update, remove](https://github.com/SquarePebble/SPHarness/blob/release/docs/install.md): all that the two
  lines do, and how to undo them.
- [How a task goes](https://github.com/SquarePebble/SPHarness/blob/release/docs/overview.md): its steps, who decides what,
  and every command.
- [The method](https://github.com/SquarePebble/SPHarness/blob/release/docs/method.md): the page that the agents read first.

## Check the harness alone

Its scripts name `SPHarness/` as a directory of the tree. Clone it under that
name, in a directory that is no git repository, and run the commands from
that directory, with any `python3` from 3.9 on:

```bash
git clone -b release <this repository's URL> SPHarness
python3 SPHarness/scripts/harness_env.py --setup --lint
SPHarness/sph SPHarness/scripts/verify.py --harness-checks
```

The first command after the clone downloads the harness's own Python and builds `.sph/venv/`
on it, in `.sph/`, beside `SPHarness/`. The
second one runs ruff and mypy with the settings that are here (`ruff.toml`,
`mypy.ini`), then all the tests. In the harness's own repository, its release
workflow runs the same two on the tree to publish, alone, before each
publication.

While you work on a test, run it alone:

```bash
SPHarness/sph SPHarness/scripts/verify.py --quick SPHarness/tests/<file>
```

More: [docs/harness-tests.md](docs/harness-tests.md).
