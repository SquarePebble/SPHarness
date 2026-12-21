# HAR-75 — TRIAL #73: the page says how the trial ends

## Problem

The trial epic #73 tries the setting `epic_phases` at `"processes"`: an orchestrator leads
two tiny tasks, each phase a `claude -p` process, from their start to their merge into the
throwaway branch `trial-har52`. The first task, #74, created `docs/project/trial.md` and is
merged on `trial-har52`. The epic needs a second task, after the first and on the same page,
that runs every phase (plan, implementation with its review, finish) with almost no work of
its own.

## Goal

`docs/project/trial.md` on `trial-har52` holds one more sentence, which says that the
trial's issues, branches and labels are removed at its end.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The task changes the page that #74 created, `docs/project/trial.md`, which exists only on `trial-har52`, and comes after #74 (epic #73, decision 1: "Both tasks change one page, docs/project/trial.md, which exists only on trial-har52: the second comes after the first") | The epic fixed it; #74 is merged, and the task's branch starts from it | Another page |
| D2 | The task adds one sentence and changes nothing else on the page: the smallest change that runs every phase (epic #73, decision 2: "Each task is the smallest change that runs every phase: plan, implementation with its review, finish"; issue #75, its scope) | The trial measures the phases, not the work | A paragraph that also says who removes them, or how |
| D3 | The sentence says what the issue asks, in its words: the trial's issues, branches and labels are removed at its end (planner's call) | It is the issue's scope, word for word; the epic's "closed as not planned" is how its issues end on GitHub, which the page need not detail | A sentence that says the issues are closed as not planned and only the branches and labels removed |
| D4 | No test proves the sentence: nothing reads the page, no script or agent relies on it (principle 9). The acceptance criteria are checked by commands (planner's call) | A test of a page's text would hold a wording, not a contract | A test that the page holds its sentence |
| D5 | The task stays one task: one sentence has no two parts that ship alone (planner's call) | The size criterion of an epic does not hold | — |

## Contracts

None.

## Design

`docs/project/trial.md`, in the project's pages (target `factory`, as
`python SPHarness/scripts/targets.py docs/project/trial.md` prints), becomes:

```markdown
# The trial of process mode

This page belongs to the trial of process mode (epic #73) and is never merged into the default branch.
The trial's issues, branches and labels are removed at its end.
```

The new sentence goes on the line after the existing one, in the same paragraph. The page
keeps no frontmatter: it is tied to no source, and the doc-drift check leaves it alone. No
page of `SPHarness/` links to it, and nothing of the harness changes.

The epic has no documents on `trial-har52` (`docs/epics/HAR-73` does not exist there): its
issue is the brief. No document waits for a merge.

## Acceptance criteria

- AC-1: `docs/project/trial.md` on the task's branch holds its title and its first sentence
  unchanged, followed by one sentence that says the trial's issues, branches and labels are
  removed at its end, and nothing else. Verified by: `git diff origin/trial-har52 --
  docs/project/trial.md`, read against this criterion in the code review.
- AC-2: once the task is finished, the sentence is on `trial-har52`. Verified by:
  `git fetch origin trial-har52 && git show origin/trial-har52:docs/project/trial.md`, after
  the merge.

## Task breakdown

1. Add the sentence of `Design` to `docs/project/trial.md` (AC-1).
2. Pre-commit run (`python SPHarness/scripts/verify.py --commit`), commit, pull request into
   `trial-har52`, the task's base (AC-2 at the merge).

## Out of scope

- Removing the trial's issues, branches and labels: the page only says that it happens.
- Any change of `SPHarness/`, of `.sph/settings.json` or of the default branch.
