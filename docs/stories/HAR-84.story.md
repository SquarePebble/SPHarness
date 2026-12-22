# HAR-84 — Throwaway: a farewell line in docs/project/trial.md

A throwaway task of the epic #82, the trial of #72: closed and removed at the end of the trial.

## Problem

The trial of #72 leads a tiny epic under `/sph-epic`, so that the user checks on the phone how the orchestrator leads
them. This is its second task: #83 created `docs/project/trial.md` with one greeting line, merged into `trial-har72`;
this task adds a farewell line after it. The issue leaves the farewell's wording to the plan.

## Goal

`docs/project/trial.md` holds the greeting, then the farewell, merged into `trial-har72`.

## Out of scope

- Any change to the greeting line of #83.
- Any link to the page from another page: a throwaway page, removed at the end of the trial.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Everything lands on the throwaway branch `trial-har72`, never on `main`: the task's base is `trial-har72` (its `base:trial-har72` label), and its pull request targets it. From the epic #82's decisions | the trial is removed at its end, with its branch | — |
| D2 | This task changes the file that #83 created, after #83's merge: the epic #82's decision "two tasks, one after the other: they change the same file". #83 is merged into `trial-har72` (PR #85), so nothing blocks this task | two tasks on one file in parallel would conflict | — |
| D3 | The farewell is `Goodbye from the trial of #72.`, in English, the plan's proposal, asked at the alignment check with this option marked as the plan's choice, as the issue #84 says: "its wording is the plan's to propose" | it mirrors the greeting `Hello from the trial of #72.`, in the same language as the greeting and every page of the project, and says what it belongs to | `Farewell from the trial of #72.`, the issue's own word, more formal; French (`Au revoir depuis l'essai de #72.`) |
| D4 | The farewell is the second line, right after the greeting, with no blank line between them, ended by a newline; the greeting is left as it is (planner's call) | the issue asks for one line after the greeting; the page stays two plain lines | a blank line between the two, which makes it three lines |

## Contracts

None.

## Design

One file changes, `docs/project/trial.md`: today the line `Hello from the trial of #72.` and a newline; after, that
line, then the line of D3 and a newline. Nothing reads the file: no script, no test, no other page.
`python SPHarness/scripts/targets.py docs/project/trial.md` classifies it `factory`, this task's target.

Doc-OK: `docs/project/rules.md`, `docs/project/context.md` — the new line changes no rule and no fact they state.

## Acceptance criteria

- AC-1 — `docs/project/trial.md` holds exactly two lines: `Hello from the trial of #72.`, then the farewell of D3,
  each ended by a newline.
  Verified by: `cat docs/project/trial.md` shows the two lines in that order, and `wc -l < docs/project/trial.md`
  prints `2`.
- AC-2 — The pre-commit run passes on the change.
  Verified by: `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. Append the farewell of D3 to `docs/project/trial.md`, after the greeting (AC-1).
2. Run the pre-commit run (AC-2), commit, open the pull request against `trial-har72`.
