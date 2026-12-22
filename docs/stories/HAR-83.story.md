# HAR-83 — Throwaway: a greeting line in docs/project/trial.md

A throwaway task of the epic #82, the trial of #72: closed and removed at the end of the trial.

## Problem

The trial of #72 leads a tiny epic under `/sph-epic`, so that the user checks on the phone how the orchestrator leads
them. It needs a task whose plan holds a real choice, so that the user sees the plan's choice marked on the last check.
This is that task: the issue leaves the greeting's wording and its language to the plan.

## Goal

`docs/project/trial.md` exists and holds one greeting line, merged into `trial-har72`.

## Out of scope

- The second greeting line: #84, after this task, in the same file (the epic #82).
- Any link to the page from another page: a throwaway page, removed at the end of the trial.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Everything lands on the throwaway branch `trial-har72`, never on `main`: the task's base is `trial-har72` (its `base:trial-har72` label), and its pull request targets it. From the epic #82's decisions | the trial is removed at its end, with its branch | — |
| D2 | This task creates the file; #84, after it, adds the second line to the same file. From the epic #82's decisions: "two tasks, one after the other: they change the same file" | two tasks on one file in parallel would conflict | — |
| D3 | The greeting is in English: `Hello from the trial of #72.` The plan's proposal, asked at the alignment check with this option marked as the plan's choice, as the issue #83 says: "its wording and its language are the plan's to propose", for "the user sees the plan's choice marked on the last check" | every page of the project is in English; the line says what it belongs to, so that nobody takes it for a real page | French (`Bonjour depuis l'essai de #72.`), the language the user writes in; both languages on the one line |
| D4 | The file holds the greeting alone, on one line ended by a newline: no heading, no front matter (planner's call) | the issue asks for one greeting line; with no front matter the doc-drift check leaves the page alone | a `# Trial` heading above it, which makes it two lines |

## Contracts

None.

## Design

One new file, `docs/project/trial.md`, whose whole content is the line of D3 followed by a newline. Nothing reads it:
no script, no test, no other page. `python SPHarness/scripts/targets.py docs/project/trial.md` classifies it `factory`,
this task's target.

Doc-OK: `docs/project/rules.md`, `docs/project/context.md` — the new page changes no rule and no fact they state.

## Acceptance criteria

- AC-1 — `docs/project/trial.md` holds exactly one line, the greeting of D3, ended by a newline.
  Verified by: `cat docs/project/trial.md` shows the line, and `wc -l < docs/project/trial.md` prints `1`.
- AC-2 — The pre-commit run passes on the change.
  Verified by: `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. Create `docs/project/trial.md` with the greeting of D3 (AC-1).
2. Run the pre-commit run (AC-2), commit, open the pull request against `trial-har72`.
