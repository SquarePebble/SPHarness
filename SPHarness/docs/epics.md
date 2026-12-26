# Epics

Read this when the task's parent is an epic. How an epic is created and its
documents changed, and what becomes of a task too large for one pull request,
are in [create-epic.md](create-epic.md). `/sph-epic`, in a session on the main
checkout, creates an epic from a discussion and leads it, or takes over one
that exists ([lead-epic.md](lead-epic.md)). An epic may also be led by hand,
each task started by the user.

## What an epic is

An idea too large for one task: its reasons, the decisions that its tasks
share, and their order. No code is written on it. It is told by the label
`scale:epic` alone, whatever its other labels, and it has no lane.

- **The setup never sets it up**: `setup_task.py` stops on it, and
  `/sph-what-next` and `--auto` leave it out. Its tasks are what starts.
- **Its tasks are its sub-issues**, each an issue like any other, with its
  own lane, story and pull request.

It is in two places, and each fact is in one of them only:

| Place | Holds |
|---|---|
| its issue, short, read on a phone | the goal, the decisions, the list of the tasks in order, the link to the documents |
| its documents, `docs/epics/<prefix>-<N>/` on the branch of the setting `base_branch` | the discussions, what was ruled out and why, the trials and their measures; and its ledger: the phases' questions and their answers, those given in the user's place included, their reports until they are handled, the user's orders, the to-dos |

- The list of the tasks has one line for each: its number, then what it
  comes after, as in `3. #<C>, after #<A> and #<B>`. GitHub shows the title
  and the state of each number by itself: neither is copied.
- The documents are `README.md` and `ledger.json`. `README.md` opens them,
  and says in one line what each of them holds.
- `ledger.json` is the ledger: what is under way between the user and the
  session that leads the epic — the phases' questions and every answer, with
  what an answer given in the user's place rests on; the phases' reports, whose
  text goes once they are handled; the user's orders; the
  to-dos of each ([lead-epic.md](lead-epic.md), "The ledger"). It is written
  only by `python SPHarness/scripts/epic_ledger.py`, and read through it.
- An epic made before the ledger has an `answers.md`, and may have a
  hand-written `questions.md`, and no `ledger.json`: it is read with them
  until its orchestrator moves what is still in force into the ledger, once
  ([lead-epic.md](lead-epic.md), "Take an epic over", step 1).
- Whatever the base of a task, the documents are on that one branch.

## A task of an epic

For a planner, when `context.py` gives an `epic` that is not `null`:
`{"issue", "documents", "ref", "waiting"}`, `waiting` being `null`, `"unknown"`
or `{"url", "head", "ledger_only"}`.

1. **Read the epic's issue**: `gh issue view <issue>`.
2. **Read its documents as the remote has them**, never the worktree's copy,
   which may be older: `git fetch origin`, then
   `git show <ref>:<documents>`, which lists them, and
   `git show <ref>:<documents>/<file>` for each. With no directory there, the
   issue is the brief: say so. What the ledger holds for the task is read with
   its script, never from its file on the base,
   which may be older:
   - `python SPHarness/scripts/epic_ledger.py summary --issue <issue> --task <N>`:
     what waits for it, and the orders in force, those that hold for every task
     included;
   - the same, with `show --issue <issue> --task <N>`: all that was asked and answered on it;
   - with `show --issue <issue> --task <issue>`: the user's answers on the epic
     itself, recorded under its own number.
3. **Look at `waiting`.** With `ledger_only` false: tell the user that a document
   waits for its merge, with its `url`, and write it in the story. With
   `ledger_only` true, there is nothing to say. `unknown`:
   say that it could not be checked.

In the story:

- A row of the `Decisions` that rests on the epic cites it, and says in full
  what the decision is: the implementer reads the story, not the epic.
- Going against a decision of the epic is the user's decision: ask.
- When the task proves too large, its new tasks join this same epic: [create-epic.md](create-epic.md),
  "A task that proves too large".

Work found on the way, a defect or an improvement, stays a follow-up of the
task alone ([issue-links.md](issue-links.md)).
