# Issue links, follow-ups and discoveries

Read this when you file an issue from a task, record a discovery, need
to know what blocks an issue, or when a setup stops on a blocker.
A task too large for one pull request becomes an epic:
`SPHarness/docs/create-epic.md`, "A task that proves too large".

## The two links

The relations between issues are GitHub's own links, never a convention
in the issue's text:

- **sub-issue** — filiation: the task an issue was born from. Every
  issue the pipeline files from a task (a follow-up, a discovery, an
  Iceberg issue) is a sub-issue of that task, with one exception: the
  tasks of an epic made from a task are sub-issues of the epic, and so is
  that task, which moves under it ([create-epic.md](create-epic.md), "A task that
  proves too large"). A follow-up of a task of an epic stays the task's.
  The sub-issues of an epic are its tasks, in order ([epics.md](epics.md)).
- **blocked by** — order: the issue cannot start before the other one is
  closed. A free discovery stays unblocked, startable at once.

A parent closes when its own PR merges, while its children may still be
open.

An issue is **blocked** when at least one of its blockers is open. Read
the blockers and their states; never trust the issue's dependency
summary or the `is:blocked` search, which lag after a write.

A blocker may be in **another repository**. While it is open, it blocks as one of
this repository does: the setup stops on it, `what_next.py` leaves the issue
waiting, `epic_state.py` calls the task `blocked`, and each names it
`<owner>/<repo>#<N>`, never by its number alone. Closed, whatever the reason, it
no longer counts. The harness adds and removes no such link: that is done on
GitHub.

## Commands

- `python SPHarness/scripts/create_issue.py --title … --body-file … --labels …
  --parent <N> [--blocked-by <M>]` files an issue and links it in the same
  command. Exit 3: the issue exists but a link failed; retry with
  `issue_links.py add`.
- `python SPHarness/scripts/issue_links.py add --issue <N> [--parent <P>]
  [--blocked-by <M>]` adds links; `remove --issue <N> --blocked-by <M>`
  removes "blocked by" links. It is the only writer of links.
- `python SPHarness/scripts/context.py` reports the current task's `parent`,
  `parent_story`, `open_blockers` and `links_state` (`github`, or
  `unknown` when the links could not be read), and, when the parent is an
  epic, its `epic`: where its documents are, and whether one waits.
- `python SPHarness/scripts/issue_links.py epic --issue <N>` gives the epic
  that an issue belongs to, the nearest one above it, open or closed, or
  `null`.
- `python SPHarness/scripts/epic_state.py --issue <N>` reads the tasks of an
  epic, in its order, with what each waits for and where it stands. It answers
  in short: the finished tasks are counted, and `--task <T>` or `--full` gives
  the tasks whole.

## Follow-ups

When one is filed, and on whose word: [rules.md](rules.md), "Issues from a task".

- A follow-up's body opens with `Follow-up of <prefix>-<N>`, then
  `## Why this exists`, `## Scope`, `## Done when`: it must make sense on
  its own, months later.
- The implement agents offer their follow-ups at the end of the review
  loop, in one question: the late should-fix findings, the findings left
  unfixed when the user stopped the loop, the findings the user left for
  a follow-up (`review_ledger.py set --followup`), and the session's
  discoveries.
  `review_ledger.py followups` lists them; `review_ledger.py followup`
  files a group as one sub-issue (writing the opening line itself) or
  drops it with a reason, and records the outcome in the ledger. A
  finding is blocked by the task; a discovery only when it builds on the
  unmerged change.
- In a bug lane, work wider than the fix is a discovery titled
  `Iceberg: …`: filed alone, `kind:feature`, with the bug's own target.

## Discoveries

Work found during implementation, outside the story's scope and not done
now, is one line under `## Follow-ups` → `### Found during implementation`
in the story, committed with the code that revealed it:

```text
- D-<n> — <title> — <what was found, where>. <Blocked by #<N> | Free>.
```

A number is never reused. A discovery later absorbed into the story's
scope is struck through, never deleted.

## Planning on a blocked task

A planning session (`create-plan`, `diagnose-task`) stops before scoping
and asks the user when its task has an open blocker, or when its links
are `unknown`.

## Choosing what to start

- `python SPHarness/scripts/what_next.py` reads the whole graph: first the
  issues a closed blocker freed, most recently freed first, then the five
  most recent issues that never had a blocker. An epic is never listed:
  its tasks are. `/sph-what-next` prints that table and starts nothing.
- `setup_task.py --auto` sets up its pick: the most recently unblocked
  issue that is not in progress, has no abandoned blocker and declares
  its lane.
- `setup_task.py` stops (exit 3, before any branch or worktree) when the
  issue is an epic, with no way forward but its tasks, and when an issue
  has an open blocker, or one closed as "not planned" (abandoned;
  "duplicate" and "completed" count as done). `--despite-blockers` sets
  it up anyway. The stop's `answers` give each way forward with the
  command it runs; the setup agent asks them as "A setup stopped by a
  blocker" says. When the links cannot be read, setup goes on with a
  warning.
- After a merge, finish-task shows what the merge unblocked and the
  command to start one.

## A setup stopped by a blocker

When `setup_task.py` exits 3 with `answers`, the issue has an open or
abandoned blocker: a stop for the user's decision, not a failure. The
setup agent then:

1. prints `message` as it is;
2. asks one question whose options are the `answers`, their labels as
   written. More than 4 answers (several abandoned blockers): it groups
   the `reopen #<M> and set it up` answers into one option, "reopen a
   blocker first", followed by a question that names them;
3. runs the `run` of the answer chosen, with no second confirmation: the
   click is the user's yes, closing the task or reopening a blocker
   included; `null` stops;
4. after `set it up anyway` (a timeout of 300000 ms), reads its result
   as setup's step 4 says. After a reopen, it goes to setup's step 1 with
   `--issue <M>`: the question of step 2 is the go, with no question
   before it.
