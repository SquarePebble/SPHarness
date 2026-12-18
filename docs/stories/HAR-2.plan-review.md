# HAR-2 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | discuss | The dry-run allow rule (D11) changes what runs without a prompt in the repository: a user decision, not a planner's call. | rejected — obsolete: the user replaced the publish command by the release flow |
| R1-2 | scope-guardian | discuss | The issue asks for the first real publication "written in the story"; AC-14 writes it in a comment on the issue, and it can only happen after the merge. | resolved — the user's choice: a comment on issue #2 (D12) |
| R1-3 | concrete-planner | improve | `SPHarness/docs/quality-gate.md` and a line of `SPHarness/README.md` say the harness's own CI runs on a push to `main`: the trigger change makes them wrong, and no task updates them. | resolved |
| R1-4 | concrete-planner | improve | The `published` output gives no URL of the checks, so the slash command cannot show where they are without building one. | rejected — obsolete: the user replaced the publish command by the release flow |
| R1-5 | concrete-planner | improve | `--config SPHarness/ruff.toml` puts ruff's cache outside the repository (`cache-dir = "../.ruff_cache"`). | resolved |
| R1-6 | concrete-planner | clarify | Task order: the permissions test passes only after task 5; mypy on a `scripts/` with no `.py` file exits 2 after task 1. | resolved |
| R1-7 | concrete-planner | clarify | The coverage rule of the new test verbs is not stated. | resolved |
| R1-8 | concrete-planner | discuss | Principle: It is pleasant to use. — "Forbids: needless steps, needless waits, needless reading." against "Only a clear yes in a later message runs the real run …; Claude Code asks for the permission too (D11)": each publication confirms the same act twice. | rejected — obsolete: the user replaced the publish command by the release flow |

### After round 1: the user's change of direction

The user replaced their answers on "CI is green" and on the publish command:
publishing is this repository's release, through `/sph-release` unchanged; the
brick `release.sh` writes the version into `SPHarness/VERSION`; a workflow started
by the tag checks the tree to publish alone, then writes it on `release`. No pull
request's CI is read. The `LICENSE` copy and its check stay. The story was
rewritten around it.

Answers to the questions this left open:

- How a project names a version: a tag `release-vYYYY.MM.DD.N` on the release
  commit (D5).
- When the workflow's checks fail: the tag stays on `main`, nothing is published,
  a new release follows the fix (D9).
- The first real publication: its result in a comment on issue #2 (D12).

## Round 2

The story as rewritten after the change of direction, reviewed whole (no delta
audit: there was no diff to read, the file being new).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | concrete-planner | critical | The `check` job runs `harness_env.py --setup` on a plain copy of `SPHarness/`: the harness's environment refuses a `SPHarness/` with no `.git` and no repository around it, so every tag fails. | resolved — the copy is made a repository (`git init`, one commit), as a clone of `release` |
| R2-2 | concrete-planner | critical | The publish job pushes with `GITHUB_TOKEN`, which GitHub forbids to create, change or delete a file under `.github/workflows/`; `release` holds `.github/workflows/checks.yml` (from `SPHarness/.github/workflows/`), which changes with the harness's actions. | resolved — the user's choice: `SPHarness/.github/` removed (D13) |
| R2-3 | concrete-planner | critical | The tests of `scripts/tests/` write `__pycache__/` that nothing ignores; the finish counts it as local work and merges nothing. | resolved — `.gitignore` |
| R2-4 | concrete-planner | improve | Neither job names its Python: the runner's is older than the harness's minimum, which `harness_env.py` refuses. | resolved — `actions/setup-python` in both jobs (the contract was false) |
| R2-5 | concrete-planner | improve | D9 says `release.py` shows the workflow `failed`; it pushes the tag just before reading, so it reports `pending`. | resolved — D9 corrected |
| R2-6 | concrete-planner | improve | No criterion checks that the test verbs leave `SPHarness/tests` out when given `.`. | resolved (note) |
| R2-7 | concrete-planner | clarify | The publish job's history is vague; a shallow clone breaks the ancestry check. | resolved — `fetch-depth: 0` in the contract |
| R2-8 | concrete-planner | clarify | D8: GitHub keeps one waiting run per group; a third release cancels the waiting second. | resolved — D8's sentence corrected; whether to keep it is R2-12 |
| R2-9 | concrete-planner | clarify | No real release reaches `unchanged` (every release changes `VERSION`), and the re-run of a published tag exits 1. | resolved — the user's choice (D7) |
| R2-10 | concrete-planner | clarify | Task order: no green commit between tasks 2 and 4. | resolved (note) |
| R2-11 | scope-guardian | discuss | The `unchanged` path is unreachable; a release that changes nothing in the harness publishes a commit that changes `VERSION` alone. | resolved — the user's choice (D7) |
| R2-12 | scope-guardian | discuss | The `VERSION` refusal, the ancestry refusal, its `Published-from` line and the queue are behaviour, not planner's calls. | resolved — the user's choice (D7, D8) |
| R2-13 | scope-guardian | clarify | D7 says the issue asks the last refusal; it asks the "writes nothing" case, a success. | resolved — the attribution corrected |
| R2-14 | concrete-planner | clarify | Two stale lines: the CI line of `docs/project/rules.md`, the header and job name of `.github/workflows/checks.yml`. | resolved (note) |

### Answers to round 2

- R2-2: the user chose to remove `SPHarness/.github/` (D13): no secret; the first
  publication, which deletes the file from `release`, may be refused to the
  workflow's token, and is then run once by hand with the same script (AC-12).
  After the explanation of why `GITHUB_TOKEN` with `contents: write` is not enough.
- R2-9, R2-11: recommended option — a release that changes `VERSION` alone is
  published; the `unchanged` path is gone; a run started again on a published tag
  answers `already published`, exit 0 (D7, AC-5, AC-6).
- R2-12: recommended option — the refusals are "on origin's `main`" and "`VERSION`
  is the tag's"; the ancestry refusal is dropped; `Published-from` stays, as
  provenance and to tell a run started again; the queue stays (D7, D8).

## Check after round 2

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-15 | delta-auditor | — | R2-1, R2-2, R2-3 verified: resolved; the user's answers on R2-9, R2-11, R2-12 carried consistently (D7, D8, AC-5 to AC-7). | resolved |
| R2-16 | delta-auditor | clarify | The check job's contract does not say that the tag is checked out before `git archive`, nor that the commit of `git init` gets a git identity. | resolved — the contract says both |
| R2-17 | delta-auditor | clarify | Task order: AC-13 is verified by a test that task 5 edits, outside "tests first". | resolved (note) |

## Alignment check

- The approach (a workflow started by the tag checks the tree alone, then writes
  `release`), with the planner's calls D2, D4, D6, D11 listed: the user chose the
  workflow on the tag — matches the story; no call reopened.
- The version commit pushed by `/sph-release` straight onto `main`, with no pull
  request: the user chose the direct push — matches the story.
- What the workflow checks before publishing: the harness alone, not this
  repository's own checks — matches the story.

No durable decision: every rule the story changes is recorded by a doc update it
plans (`docs/project/context.md`, `docs/project/rules.md`, `SPHarness/docs/install.md`,
`SPHarness/docs/quality-gate.md`). No follow-up.
