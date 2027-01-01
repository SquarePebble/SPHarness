# SPHarness

A development harness for Claude Code: the method, the agents and the
scripts by which a task goes from its GitHub issue to its merged pull
request. Each phase is an agent — the setup, the plan, the implementation
with its adversarial review, the finish — and the scripts do the
deterministic work: branches, worktrees, checks, CI, merges, releases.

A project holds it in `SPHarness/`, at its root, as plain files or as a git
submodule, taken from the branch `release` at a tag `release-vYYYY.MM.DD.N`;
`VERSION` says which version it is.

## Put it in a project

Type this in a terminal, at the root of the project:

```bash
git submodule add -b release https://github.com/SquarePebble/SPHarness.git SPHarness && python3 SPHarness/scripts/adopt.py
```

It downloads the harness's own Python into the project, in `.sph/python`, and asks before it changes
anything else. Then it leaves a branch, `sph-adoption`, that holds the
harness and a skeleton of each file that the project must write, and starts a session of
Claude Code that leads you through the rest, from your phone too, to the merged pull
request. `/sph-adopt` goes on with it in any session of the project.
[docs/install.md](docs/install.md) says what it asks, what it leaves and how to undo it.

## Its pages

- [docs/install.md](docs/install.md): put it in a project, set up a machine,
  move to another version.
- [docs/overview.md](docs/overview.md): the phases, and who decides what.
- [docs/method.md](docs/method.md): the page that a project's `AGENTS.md` imports.

## Check the harness alone

Its scripts name `SPHarness/` as a directory of the tree. Clone it under that
name, in a directory that is no git repository, and run the commands from
that directory, with any `python3` from 3.9 on:

```bash
git clone -b release <this repository's URL> SPHarness
python3 SPHarness/scripts/harness_env.py --setup --lint
.sph/venv/bin/python SPHarness/scripts/verify.py --harness-checks
```

The first command after the clone downloads the harness's own Python and builds `.sph/venv/`
on it, in `.sph/`, beside `SPHarness/`. The
second one runs ruff and mypy with the settings that are here (`ruff.toml`,
`mypy.ini`), then all the tests. In the harness's own repository, its release
workflow runs the same two on the tree to publish, alone, before each
publication.

While you work on a test, run it alone:

```bash
.sph/venv/bin/python SPHarness/scripts/verify.py --quick SPHarness/tests/<file>
```

More: [docs/harness-tests.md](docs/harness-tests.md).
