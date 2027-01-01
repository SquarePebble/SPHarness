# SPHarness — trying the harness, and releasing it

How a change of the harness is tried on real projects, and how a release is
published. Read it before running a trial, when one fails, before writing a `Case 2:`
row, or before touching a release.

## The trial

- **Try the change on real projects, when there is a reason to.** In a throwaway
  copy of each project's base, `SPHarness/sph scripts/try_harness.py` does the upgrade,
  then runs `check_project.py`, the harness's project checks and the project's own
  checks and tests; its `--help` says more. The tool is this repository's, never
  published with the harness. A run takes the machine's lock of heavy runs, the one
  of `verify.py`, for all its projects: a task's pre-commit run waits for it, and it
  waits for them.
- **Every publication runs it on all the listed projects**: the release step,
  `scripts/project/release.sh`, tries the harness it is about to publish, once all the
  tests have passed on the machine, and a
  failure refuses the release, the version put back. A machine with no list cannot
  release; the release's dry run says how many projects will be tried, and refuses
  without a list.
- **During a task**, the implementer runs it before the PR only:
  - when the need came from a given project, which the user names: on that one
    (`--project <path>`);
  - when the task declares a case 2: on each project it adapts, with its patch;
  - when the user asks.

  It reports the result to the user.
- **The list** is the key `trial_projects` of `.sph/settings.local.json` in the main
  checkout, the machine's own settings, which git ignores: a JSON list of absolute
  paths, each to a project's main checkout, as in
  `{"trial_projects": ["/path/to/a-project"]}`. `.trial/`, which git ignores too,
  holds only what the tool keeps: the patches, and each tree's lock and log. The
  throwaway copies are made in the system's temporary space, outside this
  repository: a project's checks may look for the harness's name in their paths,
  and the main checkout may carry it. When a trial that is due during a task cannot
  run (no list on the machine), the implementer says so and goes on. The skipped trial is made visible: the line
  `Trial: not run — <why>` under the story's `Risks`, repeated in the implementer's
  message just before "Finish the task?".
- **A failure is one of two cases.**
  - *Case 1, a defect*: the change breaks something in the project that it should
    not. The implementer fixes the harness and tries again, without asking. Nothing
    in the project changes.
  - *Case 2, a new demand*: the change asks something new of the projects. It is
    declared in the plan, as a row of the story's `Decisions` that starts with
    `Case 2:` and holds the upgrade note's title and its text, in generic words:
    what every project must do. A story with no such row asks nothing new of the
    projects. A case 2 that the plan declared and that the user accepted is not
    asked again.

    The projects never receive the stories: they receive the note from
    `SPHarness/docs/upgrade-notes.md`. So the task that declares a case 2 adds the
    note there, as a new section `## <title>` with the row's text, in the same PR
    as the change — never a PR of its own, so that no release publishes the demand
    without its note. The title is not one that the page holds at the task's base,
    and it is never used again for another demand: a project finds the notes of a
    move by their titles, and a reused title would hide the new demand from a
    project that saw the old one.

  When a failure the plan did not foresee may be a new demand, the implementer asks
  the user whether to fix the harness (case 1) or to ask the projects to adapt
  (case 2). It writes the `Case 2:` row, the page's section and the patch only
  after the user's yes.
- **The patch of a case 2** is the project's adaptation, tried with
  `--patch <file>` on that one project, so that the changed harness and the adapted
  project are proven together. It is written in a detached worktree of the project
  at the base the trial uses, never in its main checkout:

  ```bash
  git -C <project> fetch origin <base>
  git -C <project> worktree add --detach <main checkout>/.trial/edit/<name> origin/<base>
  # adapt the project there, then:
  mkdir -p <main checkout>/.trial/patches
  git -C <main checkout>/.trial/edit/<name> add -A
  git -C <main checkout>/.trial/edit/<name> diff --cached --binary --no-color --no-ext-diff \
      --src-prefix=a/ --dst-prefix=b/ > <main checkout>/.trial/patches/<name>.patch
  git -C <project> worktree remove --force <main checkout>/.trial/edit/<name>
  ```

  The flags of `git diff` keep the patch one that `git apply` reads, whatever the
  user's git configuration and binary files included. Check that the patch is there
  before the worktree is removed: the adaptation is lost with it.
- **Neither a patch nor the output of a trial is ever copied** into a tracked file, an
  issue, a commit or a PR: they hold a project's code and paths. The patches stay in
  `.trial/patches/`. The story describes the adaptation of a case 2 in generic words
  only, for its text becomes the upgrade note that every project receives. Where a
  project may be named: principle 8 of [principles.md](../product/principles.md).

## The release

**Publishing** is this repository's release, `/sph-release` on the main checkout,
as in any project. Its release step, `scripts/project/release.sh`:

1. takes the machine's lock of heavy runs, alone, and holds it to its end. It waits
   15 minutes for it at most, then refuses the release: the session gives the whole step
   an hour, and a step cut off partway would be worse;
2. runs all the tests on this machine, `verify.py --full`. Before a commit, most of them
   may run in a Linux container, and CI is Linux: a defect of macOS alone, which the short
   part run on macOS at each commit does not see, is found here, before a project
   receives it. A failure refuses the release, with nothing written;
3. writes the version into `SPHarness/VERSION`, then tries that harness on every project
   of the trial's list (above); a failure refuses the release, the version put back.

With no list, it refuses before it starts. Its dry-run brick,
`scripts/project/release_dry_run.sh`, says all this first, with the number of projects.
Once the step passes, `release.py` checks that `main` is still at the approved
commit, here and on GitHub: a pull request merged during the trial refuses the
release, and the version file is set aside in the stash. Then it commits the
version on `main` and pushes it together with the tag `vYYYY.MM.DD.N`. That tag starts `.github/workflows/release.yml`: its first
job checks `SPHarness/` of the tagged commit alone (`verify.py --harness-checks`,
as a clone of `release` would run it); only when it passes
does the second job run `scripts/publish_release.py`, which writes that tree on
`release`, one commit `Published-from` the tagged commit, with the tag
`release-vYYYY.MM.DD.N` that a project names, in one atomic push. A failed check
leaves the tag on `main` and publishes nothing: the fix goes through a pull
request, then a new release. `SPHarness/LICENSE` is a copy of `LICENSE`, so that
`release` holds it.
