# HAR-74 — TRIAL #73: a page that says what the trial is

## Problem

The trial epic #73 tries the setting `epic_phases` at `"processes"`: an orchestrator leads
two tiny tasks, each phase a `claude -p` process, from their start to their merge into the
throwaway branch `trial-har52`. It needs a first task that runs every phase (plan,
implementation with its review, finish) with almost no work of its own.

## Goal

The page `docs/project/trial.md` exists on `trial-har52`: a title and one sentence that say
the page belongs to the trial of process mode and is never merged into the default branch.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The task creates one page, `docs/project/trial.md`, which exists only on `trial-har52`; the epic's second task, #75, adds a sentence to it after this one is merged (epic #73, decision 1: "Both tasks change one page, docs/project/trial.md, which exists only on trial-har52: the second comes after the first") | The epic fixed it | Another page, or a page on the default branch |
| D2 | The page holds a title and one sentence, nothing more: the smallest change that runs every phase (epic #73, decision 2: "Each task is the smallest change that runs every phase: plan, implementation with its review, finish"; issue #74, its scope) | The trial measures the phases, not the work | A page that also describes the trial's mechanics |
| D3 | No test proves the page: nothing reads it, no script or agent relies on it (principle 9). The acceptance criteria are checked by commands (planner's call) | A test of a page's text would hold a wording, not a contract | A test that the file exists and holds its sentence |
| D4 | The task stays one task: a single page has no two parts that ship alone (planner's call) | The size criterion of an epic does not hold | — |

## Contracts

None.

## Design

`docs/project/trial.md`, in the project's pages (target `factory`, as
`python SPHarness/scripts/targets.py docs/project/trial.md` prints):

```markdown
# The trial of process mode

This page belongs to the trial of process mode (epic #73) and is never merged into the default branch.
```

The page has no frontmatter: it is tied to no source, and the doc-drift check leaves it alone.
No page of `SPHarness/` links to it, and nothing of the harness changes.

## Acceptance criteria

- AC-1: `docs/project/trial.md` exists on the task's branch and holds exactly a level-1 title
  and one sentence that says the page belongs to the trial of process mode and is never
  merged into the default branch. Verified by: `cat docs/project/trial.md`, read against
  this criterion in the code review.
- AC-2: once the task is finished, the page is on `trial-har52`. Verified by:
  `git fetch origin trial-har52 && git show origin/trial-har52:docs/project/trial.md`, after
  the merge.

## Task breakdown

1. Create `docs/project/trial.md` with the content of `Design` (AC-1).
2. Pre-commit run (`python SPHarness/scripts/verify.py --commit`), commit, pull request into
   `trial-har52`, the task's base (AC-2 at the merge).

## Out of scope

- The sentence of #75 on the removal of the trial's issues, branches and labels.
- Any change of `SPHarness/`, of `.sph/settings.json` or of the default branch.
