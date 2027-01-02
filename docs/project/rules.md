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

- **A change is tried on real projects, when there is a reason to**, with
  `SPHarness/sph scripts/try_harness.py`. The implementer runs it before the PR in three
  cases only: the need came from a given project, which the user names; the task
  declares a case 2; the user asks. Every publication runs it on all the listed
  projects. Read [trial-and-release.md](trial-and-release.md) before running a trial,
  or when one fails.
- **A change that asks something new of the projects is a case 2.** The plan declares
  it, as a row of the story's `Decisions` that starts with `Case 2:`; read
  [trial-and-release.md](trial-and-release.md) before writing it. A story with no such
  row asks nothing new of the projects.
- **Neither a patch nor the output of a trial is ever copied** into a tracked file, an
  issue, a commit or a PR: they hold a project's code and paths. Where a project may be
  named: principle 8 of [principles.md](../product/principles.md).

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
  change set touches `scripts/`, a workflow of this repository, or a Python file of
  the harness that `scripts/` uses, directly or not (`scripts/impacted_tests.py`
  reads them from the code), and nothing otherwise.
- That is less than [project-scripts.md](../../SPHarness/docs/project-scripts.md) asks
  of `test-impacted`, an exception of this repository alone: `scripts/tests/` also
  runs the agent prompts, `SPHarness/install/` and the harness's project checks. The
  harness's own tests read each of them before the commit, and CI runs everything.
- None of them measures coverage, so the pre-commit run measures no coverage of the
  changed product lines: the product's coverage is held by the full run, in CI,
  which holds `SPHarness/scripts` to its floor (`SPHarness/scripts/coverage.ini`).
- Each test of `scripts/tests/` has the same limit of time as the harness's
  ([harness-tests.md](../../SPHarness/docs/harness-tests.md), "The harness tests").
- **Where they run.** The test verbs start pytest by the harness's
  `SPHarness/scripts/tests_place.py`: on the machine, or in a container that receives
  the whole tree, as `SPH_TESTS_IN` says, else the setting `tests_in`
  ([harness-tests.md](../../SPHarness/docs/harness-tests.md), "Where the tests run").
  No brick of a project calls a script of the harness
  ([quality-gate.md](../../SPHarness/docs/quality-gate.md), "The contract"); this one
  does, since the harness is developed here.
- **What stays on macOS.** `scripts/tests` keeps nothing there: what it would prove,
  bash 3.2 above all, `verify.sh` proves by running at each commit. All the tests run on
  macOS before each publication ([trial-and-release.md](trial-and-release.md), "The
  release"), and on demand with `verify.py --full`.
- The shared settings keep the two defaults, `tests_in` on `"machine"` and
  `gate_runs_at_once` on 1. A Mac with Docker says `"docker"` and 2 in its
  `.sph/settings.local.json`.
- CI runs the harness's workflow, `sph-harness.yml`, and this project's,
  `checks.yml`, which runs `verify.sh check` and `verify.sh test-all`.

## Doc maintenance

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Doc maintenance".

- The harness's docs are its pages, `SPHarness/docs/`: a change of behaviour updates
  the page that describes it, in the same task.

## Pull requests

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Pull requests".

- **The time of the harness's tests is shown before each merge.** Right before the
  question "Finish the task?", in a led phase too, run
  `SPHarness/sph scripts/tests_time.py --pr <N>`, and put the text that it prints in the
  question itself, whole. It writes the same text on the pull request, in one comment
  that it keeps up to date. It waits for nothing, and nothing fails because of the
  time. When the command fails, say in the question that the time is not known, and ask
  it all the same.
- When the text says that the tests have grown heavy, add no question: the user starts
  a clean-up when they want one. The references are in the tool, `REFERENCE`, changed
  by hand by a task that makes the tests lighter.
