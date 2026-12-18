# HAR-2 — Publish the harness: one command writes SPHarness/ to the release branch

Issue: #2 · Lane: `feature-factory`

## Problem

The projects take the harness from the branch `release`, which holds the content
of `SPHarness/` alone, at its root. Nothing writes that branch: today it holds one
commit, made by hand (`c928ae8`), and no tag. `SPHarness/docs/install.md` tells a
project to add the repository as a submodule without naming a branch, so a new
project receives `main`, which holds this repository's own settings, pages and
stories.

Two more facts found while planning:

- `release` has a `LICENSE` at its root that `main`'s `SPHarness/` lacks: publishing
  `SPHarness/` as it is would drop the licence from what the projects receive.
- This repository has no release step (`scripts/project/release.sh`): `/sph-release`
  refuses here today.

## Goal

Publishing is this repository's release, through `/sph-release`, as in any
project: a dry run, the maintainer's yes, a version tag on `main`. That tag starts
a workflow that checks the tree to publish, `SPHarness/` of the tagged commit, alone,
and only when it passes writes it on `release` under a tag a project can name.
`install.md` leads a project to `release`.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Publishing is this repository's release: `/sph-release` and `release.py`, unchanged, as in any project (dry run, the user's yes, the version commit and the tag `vYYYY.MM.DD.N` on `main`). | The user's choice: no new command; the harness's own release flow is used, and so tried, here. | A command of its own (`/publish-harness`), first planned, then dropped by the user. |
| D2 | The release step, `scripts/project/release.sh <version>`, writes `<version>` and a newline into `SPHarness/VERSION`, and nothing else; it never commits nor pushes. | The user's choice: each published version knows its own. The file's name and place: (planner's call) a plain file at the harness's root, readable from a project as `SPHarness/VERSION`. | A version inside a Python module (it would need code to read it). |
| D3 | The publication is a workflow of this repository, `.github/workflows/release.yml`, started by the push of a tag `v*`. A first job runs all the harness's checks (`verify.py --harness-checks`: ruff, mypy, all its tests) on `SPHarness/` of the tagged commit alone, made a repository of its own, as a clone of `release` would be; only when it passes does a second job write the release commit and push it. | The user's choice: the published tree itself is tested before it is written, so no pull request's CI is read. The file's name is the one `release.py` reads to report the workflow's state. | Reading the CI of the pull request that brought the commit; a workflow on every push to `main`. |
| D4 | The second job runs `scripts/publish_release.py --tag <tag>`, a script of this repository (standard library, `git` only), which the tests run on a local origin. The first job holds a read-only token and installs packages; only the second holds `contents: write`, and installs nothing. (planner's call) | The workflow stays a few lines; what can go wrong is in a script that is tested with no network. Least privilege: the token that can push never runs third-party code. | All the git work inline in the workflow, which no test reaches. |
| D5 | A project names a version by the tag `release-vYYYY.MM.DD.N`, pushed with the release commit in one atomic push; `SPHarness/VERSION` says the version once in the project. | The user's choice: the tag `vYYYY.MM.DD.N` is on a commit of `main`, which holds all this repository, so a submodule cannot point at it. Atomic: a tag never exists without its commit on `release`. | The release commit's message alone (a `git log --grep` for each move). |
| D6 | The release commit: tree `<tag>:SPHarness`, one parent, the head of `release` before it, message `Publish <tag>`, a blank line, `Published-from: <tagged commit, full id>`. (planner's call) | Every commit of `release` says which commit of `main` it holds; D7 reads it to tell a run started again. | A message with no source. |
| D7 | The script refuses (nothing written): a tag whose commit is not on origin's `main`; a `SPHarness/VERSION` of that commit other than the tag's version; a `release-<tag>` that already exists on origin, unless it is on a commit `Published-from` that same tagged commit, which answers `already published`, exit 0 (a run started again); a tagged commit older than (an ancestor of) the one that the head of `release` was `Published-from` (review: a re-run of an older release's run on GitHub reaches it, with no tag pushed by hand; the user's choice). Every other tag publishes, even when only `VERSION` changed: the issue's "writes nothing when the tree is the same" cannot happen, since each release writes a new `VERSION`. | The user's choices (round 2): the issue's refusal of a commit not on origin; `VERSION` always the tag's on `release`; a run started again is green, not red. | Refusing only a tagged commit that does not descend from the last one published (stricter than needed); not publishing a release that changes `VERSION` alone (a tag on `main` with no `release-` tag). |
| D8 | The workflow's runs are queued, one at a time (`concurrency`, no cancel). | Two releases close together publish in order, each on the head the other left. GitHub keeps one waiting run per group: a third release replaces the second while it waits, and the second's tag stays on `main` with no `release-` tag, and the third, which holds it, is published. The user's choice (round 2). | Parallel runs, refused at the push. |
| D9 | When the checks fail, the tag stays on `main` and nothing is published. The result is the run of `release.yml` for the tag, on GitHub (its failure notification, or `gh run watch`): `release.py` pushes the tag just before it reads the workflow, so it reports `pending`. The fix goes through a pull request, then a new release, with a new `N`. | The user's choice. | The workflow deleting the tag on failure. |
| D10 | `SPHarness/LICENSE`, the same text as the root `LICENSE`; `verify.sh check` fails when the two differ. | The user's choice: `release` stays exactly `SPHarness/`, and the two copies cannot drift. | The workflow adding the root `LICENSE`; moving the file. |
| D11 | This repository's tests are in `scripts/tests/`, run by the brick's test verbs (today they run nothing) and by the project's CI workflow, `checks.yml`; `verify.sh check` also lints and type-checks `scripts/`. They have no coverage floor. (planner's call) | The script's and the brick's tests must run in the gate and in CI; `SPHarness/tests` ships to projects and runs in a copy of `SPHarness/` alone, where these files do not exist. One small script, tested path by path through its criteria: a floor would add a setting for little. | Tests under `SPHarness/tests`; a coverage floor. |
| D12 | The result of the first real publication is written in a comment on issue #2. | The user's choice: it can only happen after the merge, when the story on `main` is final. | A follow-up task that writes it into the story. |
| D13 | `SPHarness/.github/` is removed from the harness, with the tests that read its workflow. | The user's choice (round 2): a workflow's own token cannot push a commit that creates, changes or deletes a file under `.github/workflows/`, and `release` held that file, which changes with the actions the harness uses; it runs nowhere now (under `SPHarness/` on `main`; on `release`, a push made by a workflow starts none), and the tree is checked before it is published (D3). With it gone, the publish job needs no secret. | A personal token stored as a secret (to create, keep and renew); keeping the file and publishing by hand each release that changes it. |

## Contracts

### New

- **`scripts/project/release.sh <version>`** — the brick of
  `SPHarness/docs/project-scripts.md`: writes `<version>\n` into
  `SPHarness/VERSION`; exit 0; 2 with no argument. Nothing else is written; it
  never commits nor pushes.
- **`SPHarness/VERSION`** — one line, `YYYY.MM.DD.N`, the version of the release
  that published it. Committed on `main` by `release.py` ("bump version to …").
- **`.github/workflows/release.yml`** — `on: push: tags: ['v*']`;
  `concurrency` on one group, `cancel-in-progress: false`. Job `check`
  (`permissions: contents: read`): `actions/checkout` of the tag into one
  directory; from it, the tagged commit's `SPHarness/` extracted alone
  (`git archive <tag>:SPHarness`) into `SPHarness/` of a second, empty directory,
  made a repository there (`git init`, one commit of its content, with a git
  identity given to that commit: the harness's environment refuses a `SPHarness/`
  with no repository), `actions/setup-python`
  with `python-version-file: SPHarness/scripts/.python-version`, then from that
  directory `python SPHarness/scripts/harness_env.py --setup --lint` and
  `.sph/venv/bin/python SPHarness/scripts/verify.py --harness-checks`. Job
  `publish` (`needs: check`, `permissions: contents: write`, no package
  installed): `actions/checkout` with `fetch-depth: 0`, `actions/setup-python`
  with the same file, then `python scripts/publish_release.py --tag <the tag>`.
- **`python scripts/publish_release.py --tag vYYYY.MM.DD.N`** — run in a clone
  whose `origin` is this repository. Fetches origin's `main`, `release` and the
  tag, applies D7, then writes the commit of D6 with `git commit-tree` (no local
  branch, no working tree touched) and runs
  `git push --atomic origin <commit>:refs/heads/release <commit>:refs/tags/release-<tag>`.
  Output, one JSON object: `{"status": "published", "tag", "release_tag",
  "commit", "main", "release"}` (`release`: the former head), `{"status":
  "already published", "tag", "release_tag", "commit"}`, or `{"error",
  "detail"}`. Exit 0 = published or already published; 1 = refused or failed; 2 = bad arguments (no `--tag`,
  or not shaped `vYYYY.MM.DD.N`).
- **The tag `release-vYYYY.MM.DD.N`** — lightweight, on the release commit.
- **`SPHarness/LICENSE`** — byte for byte the root `LICENSE`.

### Changed

- **`scripts/project/verify.sh`**: `test <paths>` runs the given paths of this
  repository's tests; `test-impacted` and `test-all` run `scripts/tests/`; none
  ever runs `SPHarness/tests`: `test` refuses a path inside `SPHarness/`, a node id's
  included (exit 2, naming it and `verify.py --quick`), and ignores it inside a
  directory given; no coverage is measured. `check` also runs ruff and
  mypy on `scripts/`, and fails (exit 1) when `LICENSE` and `SPHarness/LICENSE`
  differ, naming both.
- **`.github/workflows/checks.yml`** (this repository's CI on pull requests):
  also runs `bash scripts/project/verify.sh test-all`.
- **`SPHarness/.github/`** — removed (D13); `SPHarness/tests/test_github_workflows.py`
  loses its fixture of that workflow and the three tests that read it, and its
  docstring the line that names it.
- **`.gitignore`** (outside the harness's block): `__pycache__/` and
  `.pytest_cache/`, which the tests of `scripts/tests/` write; else the finish
  would see them as local work and merge nothing.
- **`/sph-release` in this repository**: works (it refused, for want of a release
  step).
- **`SPHarness/docs/install.md`**: adding the submodule names the branch
  (`git submodule add -b release <URL> SPHarness`); moving to another version
  checks out a tag `release-vYYYY.MM.DD.N` or `origin/release`; plain files are
  the content of `release` at such a tag; `SPHarness/VERSION` says which version a
  project holds.

## Design

**A publication, end to end.** On the main checkout, the maintainer types
`/sph-release`. `release.py --dry-run` shows the tag `vYYYY.MM.DD.N` and the head;
on the maintainer's yes, the real run runs `release.sh`, which writes the version
into `SPHarness/VERSION`, commits "bump version to …" on `main`, pushes it, tags
and pushes the tag, and reports the release workflow's state (`pending` at first).
The tag starts `release.yml`: `check` tests the tree to publish alone; `publish`
writes it on `release` with its tag `release-<tag>`. A failure leaves `release` as
it was (D9).

**The script**, `scripts/publish_release.py`: `git fetch origin main release
refs/tags/<tag>:refs/tags/<tag>`; resolve the tag's commit; D7, in the order it
gives; `git commit-tree`, then the atomic push. It imports nothing from `SPHarness/`
(no file of the project calls the harness, but a release workflow may run its
tests: `SPHarness/docs/quality-gate.md`). The publish job sets a git identity for
the commit (the Actions bot) and checks out with the history it needs.

**The tests**, in `scripts/tests/`:

- `test_publish_release.py` builds, in a temporary directory, a bare origin, and
  a clone with a `main` that holds `SPHarness/` (with its `VERSION`), a `release`
  branch and tags, and runs the script there. No network.
- `test_release_brick.py` runs `bash scripts/project/release.sh` in a temporary
  copy of a tree.
- `test_release_workflow.py` reads `.github/workflows/release.yml` (PyYAML, in
  the harness's environment) and checks its trigger, its concurrency, each job's
  permissions, the order of the jobs and the commands they run.

**The docs.** `docs/project/context.md`, "Two branches": `release` is written by
the release workflow only, started by `/sph-release`; a version is the tag
`release-vYYYY.MM.DD.N`; a failed check leaves the tag on `main` and publishes
nothing. `docs/project/rules.md`, "The quality gate": the brick's tests are
`scripts/tests/`, with no coverage floor, and `check` covers `scripts/` and the two
licences. `SPHarness/docs/quality-gate.md`, "The harness's own checks": in the
repository where the harness is developed, its release workflow runs
`--harness-checks` on the tree to publish, alone, before each publication (the
page says "on a push to its `main`" today). The root `README.md` and
`SPHarness/README.md`: a project takes `release` at a tag `release-v…`;
`SPHarness/README.md`'s "Check the harness alone" clones `-b release`, and says
where these checks run (it names the removed workflow today);
`SPHarness/docs/quality-gate.md` loses its other mentions of that workflow (the
table of `verify.py`'s runs names "the CI of the harness's own repository").

## Acceptance criteria

- **AC-1** `release.sh <version>` writes `<version>` into `SPHarness/VERSION` and
  changes nothing else; with no argument it exits 2. Verified by:
  `scripts/tests/test_release_brick.py`.
- **AC-2** For a tag on origin's `main` whose `SPHarness/VERSION` is its version,
  the script writes on `release` one commit whose tree is `SPHarness/` of the
  tagged commit, whose only parent is the former `release` head and whose message
  is D6's, with the tag `release-<tag>` on it; both are on the origin after the
  run. Verified by: `scripts/tests/test_publish_release.py` (publish).
- **AC-3** A tag whose commit is not on origin's `main` is refused, and nothing is
  written. Verified by: `scripts/tests/test_publish_release.py` (not on main).
- **AC-4** A tagged commit whose `SPHarness/VERSION` is not the tag's version is
  refused, and nothing is written. Verified by:
  `scripts/tests/test_publish_release.py` (version).
- **AC-5** A tag whose `release-<tag>` is already on origin, on a commit
  `Published-from` that tagged commit, answers `already published`, exits 0, and
  writes nothing; on any other commit, it is refused. Verified by:
  `scripts/tests/test_publish_release.py` (run again, existing tag).
- **AC-6** A release whose `SPHarness/` differs from `release`'s head by `VERSION`
  alone is published. Verified by: `scripts/tests/test_publish_release.py`
  (version alone).
- **AC-7** No `--tag`, or a tag not shaped `vYYYY.MM.DD.N`, exits 2. Verified by:
  `scripts/tests/test_publish_release.py` (arguments).
- **AC-8** `release.yml` starts on a push of a `v*` tag, queues its runs, checks
  the tree alone with a read-only token, and publishes only after the check, with
  the one write token, through the script. Verified by:
  `scripts/tests/test_release_workflow.py`.
- **AC-9** `SPHarness/LICENSE` is the root `LICENSE`; `verify.sh check` exits 1
  naming both files when they differ. Verified by: manual check — append a line to
  `SPHarness/LICENSE`, run `bash scripts/project/verify.sh check`: exit 1 with the
  message; restore it: exit 0.
- **AC-10** The brick's test verbs run `scripts/tests/` and never `SPHarness/tests`
  (a path inside `SPHarness/` given to `test` is refused, exit 2);
  `check` covers `scripts/`; the project's CI runs `test-all`. Verified by:
  `python SPHarness/scripts/verify.py --quick scripts/tests` runs the new tests;
  the PR's `checks.yml` run shows the tests step.
- **AC-11** `SPHarness/docs/install.md` adds the submodule on `release`, moves to a
  tag `release-v…` or `origin/release`, takes plain files from `release`, and
  names `SPHarness/VERSION`; the root `README.md` and `SPHarness/README.md` say
  the same; `SPHarness/docs/quality-gate.md` and `SPHarness/README.md` say where
  the harness's own checks run; `docs/project/context.md` and
  `docs/project/rules.md` describe the publication and the brick's tests.
  Verified by: manual reading; `SPHarness/tests/docs/test_doc_links_resolve.py`.
- **AC-12** The first real publication, after the merge: `/sph-release` on the
  main checkout tags `main`; `release.yml`'s check passes; `release` holds one new
  commit, parent `c928ae8`, tagged `release-v<version>`, whose `VERSION` is that
  version, whose tree has `LICENSE` and no `.github/`. That publication deletes
  `.github/workflows/checks.yml` from `release`: if GitHub refuses it to the
  workflow's token, the maintainer runs, once, `python scripts/publish_release.py
  --tag <tag>` from a clone with their own rights, and says so in the result. Verified by: manual check, by the maintainer
  after the merge; its result is written in a comment on issue #2 (D12).
- **AC-13** `SPHarness/.github/` no longer exists, and the harness's tests pass
  without it. Verified by: `python SPHarness/scripts/verify.py --quick
  SPHarness/tests/test_github_workflows.py`.
- **AC-14** A tag whose commit is older than the one the head of `release` was
  `Published-from` is refused, and nothing is written; a head with no
  `Published-from` (made by hand) refuses nothing. Verified by:
  `scripts/tests/test_publish_release.py` (older than the last published; publish).

## Task breakdown

1. `SPHarness/LICENSE` (copy of `LICENSE`); `verify.sh check`: the licence
   comparison.
2. `verify.sh` test verbs on `scripts/tests/`; `.github/workflows/checks.yml`
   runs `test-all`; `.gitignore`.
3. Tests first: `scripts/tests/` (AC-1 to AC-8), red.
4. `scripts/project/release.sh`, `scripts/publish_release.py`,
   `.github/workflows/release.yml`, until the tests pass; with the first `.py`
   file in `scripts/`, `check` runs ruff and mypy on `scripts/` too (mypy refuses
   a directory with none).
5. Remove `SPHarness/.github/`; `SPHarness/tests/test_github_workflows.py`.
6. Docs: `SPHarness/docs/install.md`, `SPHarness/README.md`, `README.md`,
   `SPHarness/docs/quality-gate.md`, `docs/project/context.md`,
   `docs/project/rules.md`.

## Out of scope

- Trying a change in a project before publishing; checking every project before
  publishing; moving any project to the new version; automatic publication.
- Tagging the existing `release` commit `c928ae8`.
- A secret or a personal token for the publication (D13).
- Any change to `release.py`, `/sph-release` or the other files of the harness's
  release flow.

## Risks

- `release.py` pushes its version commit straight onto `main`, with no pull
  request: that commit changes `SPHarness/VERSION` alone, and the tree it holds is
  checked before it is published (D3).
- The repository's default token is read-only; the publish job asks for
  `contents: write` for itself. An organization policy that capped the token at
  read would make the push fail: the job's error says so, and nothing is half
  written (atomic push).

## Notes for the implementer

- ruff and mypy on `scripts/` with the harness's settings:
  `--config SPHarness/ruff.toml`, `--config-file SPHarness/mypy.ini`. Its
  `cache-dir = "../.ruff_cache"` would put the cache outside the repository when
  given by `--config`: give ruff `--cache-dir .ruff_cache` there.
- `scripts/` and `.github/` are outside the harness's guards on the prefix and the
  base branch (they read `SPHarness/` only): these files may name `main` and
  `release`.
- Round 2: a test in `scripts/tests/` runs `bash scripts/project/verify.sh test .`
  and checks that no test of `SPHarness/tests` runs (`project-scripts.md`: "even
  when given a directory that holds it").
- Round 2: tasks 2 to 4 land in one commit: the test verbs point at
  `scripts/tests/`, which the tests of task 3 create, red until task 4.
- Round 2: also update the CI line of `docs/project/rules.md` (`checks.yml` runs
  `check` and `test-all`), and the header comment and job name of
  `.github/workflows/checks.yml` ("Ruff and mypy").
- Check after round 2: task 5 makes AC-13 pass; the edit of
  `SPHarness/tests/test_github_workflows.py` goes with the removal, in one commit.
