# SPHarness — project rules

This project's part of the rules of
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md), under the same headings.
Each part adds to the method's rule under its heading and never relaxes it.

## Sources of truth

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Sources of truth".

- The prefix, the setting `project_prefix` of `.sph/settings.json`
  ([settings.md](../../SPHarness/docs/settings.md)), is `HAR`: a task is branch
  `HAR_<N>`, story `docs/stories/HAR-<N>.story.md`.
- Every change of the harness is a task of this repository. A project only moves the
  version that it records.

## Lanes

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Lanes".

- Here the harness is the product: `.sph/settings.json` lists `SPHarness/` under
  `shipped`, the one exception of
  [settings.md](../../SPHarness/docs/settings.md) "The one exception".
- `product` is all of `SPHarness/`, the agent prompts included. A harness bug goes
  through the diagnosis; a bug in a prompt that no test can reproduce takes the
  diagnosis's accepted fallback. A merge that changes `SPHarness/` suggests a release.
- `factory` is this repository's own tools: `scripts/`, `.github/`,
  `docs/project/`, `.sph/`.

## Tests

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Tests".

- **Try the change on real projects, when there is a reason to.** In a throwaway
  copy of each project's base, `python scripts/try_harness.py` does the upgrade,
  then runs `check_project.py`, the harness's project checks and the project's own
  checks and tests; its `--help` says more. The tool is this repository's, never
  published with the harness. A run takes the machine's lock of heavy runs, the one
  of `verify.py`, for all its projects: a task's pre-commit run waits for it, and it
  waits for them.
- **Every publication runs it on all the listed projects**: the release step,
  `scripts/project/release.sh`, tries the harness it is about to publish, and a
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
- **Nothing of a project enters this repository's history** (principle 8). The
  patches stay in `.trial/patches/`; neither a patch nor the trial's output is ever
  copied into a tracked file, an issue, a commit or a PR. The story describes the
  adaptation in generic words only.

## The quality gate

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "The quality gate".

- `scripts/project/verify.sh check` runs ruff (lint and format) and mypy on
  `SPHarness/` and `scripts/`, with the harness's settings, on the harness's
  environment built with `--lint`, and fails when `LICENSE` and `SPHarness/LICENSE`
  differ.
- The brick's test verbs run this repository's own tests, `scripts/tests/`, which
  use the whole harness; never `SPHarness/tests`, which `verify.py` runs. `test
  <paths>` runs the paths it is given and refuses a path of the harness or one that
  does not exist; `test-all` runs `scripts/tests/`; `test-impacted` runs it when the
  change set touches `scripts/` or `SPHarness/`, and nothing otherwise. A page of
  `SPHarness/docs/` does not count, but for `SPHarness/docs/rules.md`, the one page
  that `scripts/tests/` reads: a test there that comes to read another one adds it to
  the brick's list, which nothing checks but CI's run of all of them.
- None of them measures coverage, so the pre-commit run measures no coverage of the
  changed product lines: the product's coverage is held by the full run, in CI,
  which holds `SPHarness/scripts` to its floor (`SPHarness/scripts/coverage.ini`).
- CI runs the harness's workflow, `sph-harness.yml`, and this project's,
  `checks.yml`, which runs `verify.sh check` and `verify.sh test-all`.

## Doc maintenance

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Doc maintenance".

- The harness's docs are its pages, `SPHarness/docs/`: a change of behaviour updates
  the page that describes it, in the same task.
