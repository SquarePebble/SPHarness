# HAR-32 — The case-2 rule writes the upgrade note in the harness's notes page

## Problem

HAR-30 shipped `SPHarness/docs/upgrade-notes.md` with the harness: each demand that a
version makes of the projects is one `## <title>` section, and `/sph-update-harness`
shows a project the sections that the version it moves to adds, by title.

This repository's rule for such a demand, `docs/project/rules.md`, "Tests", case 2, puts
the upgrade note only in a row of the story's `Decisions`. No project receives the
stories: the page stays empty, and the command never stops on a note, even when a
version asks something new of the projects.

## Goal

The case-2 rule says that the task that declares a case 2 also adds its upgrade note, in
generic words, as a new section of `SPHarness/docs/upgrade-notes.md`, in the same PR as
the change, under a title that no other demand ever used. A version that asks something new of the projects
then carries the note to them.

## Decisions

| ID | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | The `Case 2:` row of the story keeps the note's text, and gives its title as well; the task's PR adds a section `## <title>` with that text to `SPHarness/docs/upgrade-notes.md` (user's choice, plan review round 1). | The row is what the user reads and accepts at the alignment check, before the page is written; the section is what the projects receive. The story is the task's record, not a page of the harness, so the two say the same thing at two different places for two readers. Projects find a move's notes by title, so the user accepts the title with the text. | The row names only the section's title, the text written in the page alone: the user would accept at the plan a note that is not written yet. |
| D2 | The title is new: not one that `SPHarness/docs/upgrade-notes.md` holds at the task's base, and never used again for another demand. The rule says it; nothing checks it automatically. (planner's call) | The issue asks the rule only; `/sph-update-harness` finds a move's notes by title, so a reused title would hide a demand from a project that saw the older one. A check is a task of its own, if a real slip ever calls for it. | A gate check that fails a PR whose story has a `Case 2:` row and adds no section to the page. |
| D3 | A case 2 found during the implementation, once the user said yes, gets its section in the same PR, as one the plan declared. (planner's call) | The current rule already has the implementer write the row, the note and the patch after the user's yes; the section is part of the note now. | A late case 2 shipped without its section, added by a follow-up. |
| D4 | One release, not split. (planner's call) | One paragraph of one page. | — |

## Contracts

### Changed

- `docs/project/rules.md`, "Tests", case 2: a case 2 is declared by a `Decisions` row that
  starts with `Case 2:` and holds the upgrade note's title and text, in generic words;
  the task that declares it adds, in the same PR as the change (never a PR of its own), the
  section `## <title>` with that text
  to `SPHarness/docs/upgrade-notes.md`. The title is not one the page already holds and is
  never reused for another demand. An unforeseen case 2 accepted by the user gets the
  same row and section, written only after the user's yes.

The page's own format, one `## <title>` section per demand, is HAR-30's and does not
change.

## Design

Only `docs/project/rules.md` changes, in "Tests", under "**A failure is one of two
cases.**":

- the *Case 2, a new demand* bullet: the row holds the note's title and text (D1); the
  task adds the section to `SPHarness/docs/upgrade-notes.md` in the same PR as the change,
  so that no release can publish the demand without its note; the title is
  new and never reused (D2);
- the paragraph on a failure the plan did not foresee: the implementer writes the
  `Case 2:` row, the page's section and the patch only after the user's yes (D3).

A case 2 changes what the harness asks of the projects, so it is always a product task
here (`SPHarness/`): the page, `SPHarness/docs/upgrade-notes.md`, is in the same target
as the change, and the task writes it in the same PR. The page's text stays generic: it
cites no task (the harness's rule "A file of the harness says why, never a number"),
and it names no project (principle 8).

## Acceptance criteria

- **AC-1**: `docs/project/rules.md`, "Tests", case 2, says that the `Case 2:` row holds
  the upgrade note's title and text in generic words, and that the task that declares a
  case 2 adds that note, in the same PR as the change, as a new section `## <title>` of
  `SPHarness/docs/upgrade-notes.md`, under a title the page does not hold, never reused
  for another demand. Verified by: reading the page in the PR.
- **AC-2**: the same part says that, for a case 2 the plan did not foresee, the
  implementer writes the `Case 2:` row, the page's section and the patch only after the
  user's yes. Verified by: reading the page in the PR.

## Task breakdown

1. Edit `docs/project/rules.md`, "Tests", the case-2 bullet and the paragraph after it
   (AC-1, AC-2).

## Out of scope

- An automated check that a story with a `Case 2:` row adds a section to the page (D2).
- Removing or rewording a section once published.
- Any change of `SPHarness/docs/upgrade-notes.md` or of `/sph-update-harness`.
