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

**Publishing** is this repository's release, `/sph-release` on the main checkout,
as in any project. Its release step, `scripts/project/release.sh`, writes the
version into `SPHarness/VERSION`, then tries that harness on every project of the
trial's list ([rules.md](rules.md), "Tests"); a failure, or no list, refuses the
release, the version put back. Its dry-run brick,
`scripts/project/release_dry_run.sh`, says it first, with the number of projects.
Once the step passes, `release.py` commits the version on `main` and pushes the
tag `vYYYY.MM.DD.N`. That tag starts `.github/workflows/release.yml`: its first
job checks `SPHarness/` of the tagged commit alone (`verify.py --harness-checks`,
as a clone of `release` would run it); only when it passes
does the second job run `scripts/publish_release.py`, which writes that tree on
`release`, one commit `Published-from` the tagged commit, with the tag
`release-vYYYY.MM.DD.N` that a project names, in one atomic push. A failed check
leaves the tag on `main` and publishes nothing: the fix goes through a pull
request, then a new release. `SPHarness/LICENSE` is a copy of `LICENSE`, so that
`release` holds it.

## Technology

- Python (its minimum in `SPHarness/scripts/.python-version`), the standard library
  first; `SPHarness/scripts/requirements.txt` for the rest, and
  `requirements-lint.txt` for ruff and mypy.
- The agents are Jinja templates, rendered per worktree.
- Ruff and mypy, with the settings of `SPHarness/ruff.toml` and
  `SPHarness/mypy.ini`.

## Code rules

The harness's own: [SPHarness/docs/rules.md](../../SPHarness/docs/rules.md). Nothing
of any project that uses it enters its files (principle 8).
