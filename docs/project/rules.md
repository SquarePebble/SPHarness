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

## The quality gate

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "The quality gate".

- `scripts/project/verify.sh check` runs ruff (lint and format) and mypy on
  `SPHarness/` and `scripts/`, on the harness's environment built with `--lint`,
  and fails when `LICENSE` and `SPHarness/LICENSE` differ.
- The brick's test verbs run this repository's own tests, `scripts/tests/`, with
  no coverage floor; never `SPHarness/tests`, which `verify.py` runs.
- So the pre-commit run measures no coverage of the changed product lines: the
  product's coverage is held by the full run, in CI, which holds `SPHarness/scripts`
  to its floor (`SPHarness/scripts/coverage.ini`).
- CI runs the harness's workflow, `sph-harness.yml`, and this project's,
  `checks.yml`, which runs `verify.sh check` and `verify.sh test-all`.

## Doc maintenance

The method's rule:
[SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "Doc maintenance".

- The harness's docs are its pages, `SPHarness/docs/`: a change of behaviour updates
  the page that describes it, in the same task.
