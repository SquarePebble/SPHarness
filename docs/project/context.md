# SPHarness — project context

What this repository is, and the code rules of its code. The pipeline's own rules
are in [SPHarness/docs/rules.md](../../SPHarness/docs/rules.md); this project's
part of them is in [rules.md](rules.md).

## What it is

SPHarness is a development harness for Claude Code: the method, the agents and the
scripts by which a task goes from its GitHub issue to its merged pull request. Here
it is developed with itself: `SPHarness/` is both the code that the tasks change and
the harness that runs them, from each task's worktree.

## Two branches

| Branch | Holds | Written by |
|---|---|---|
| `main`, the default | this project: `SPHarness/`, its settings, its pages, its stories | the pipeline, by pull requests |
| `release` | the content of `SPHarness/` alone, at the root: what the projects take as their submodule | the release workflow only, never by hand |

A project never takes `main`: it would receive this project's `AGENTS.md`,
`CLAUDE.md`, settings and stories.

**Publishing** is this repository's release, `/sph-release` on the main checkout: it
tries the harness on every listed project, then tags `main`. The tag starts the
workflow that checks the harness and writes it on `release`. Read
[trial-and-release.md](trial-and-release.md) before you touch a release.

## Technology

- Python (its minimum in `SPHarness/scripts/.python-version`), the standard library
  first; `SPHarness/scripts/requirements.txt` for the rest, and
  `requirements-lint.txt` for ruff and mypy.
- The agents are Jinja templates, rendered per worktree.
- Ruff and mypy, with the settings of `SPHarness/ruff.toml` and
  `SPHarness/mypy.ini`.

## Code rules

The harness's own: [SPHarness/docs/rules.md](../../SPHarness/docs/rules.md), and
[SPHarness/docs/harness-files.md](../../SPHarness/docs/harness-files.md) for how its
files are written. Nothing of any project that uses it enters its files
(principle 8).
