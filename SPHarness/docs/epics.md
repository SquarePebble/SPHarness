# Epics

Read this to create an epic, to change its documents, to plan a task of
one, or when a task proves too large during its plan. `/sph-epic`, in a session on the main checkout, creates an epic from a
discussion and leads it, or takes over one that exists
([lead-epic.md](lead-epic.md)). An epic may also be led by hand, each task
started by the user.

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

## Create one

1. **Show it, and ask once.** Show the epic — its title, the goal, the
   decisions — and its tasks in order, each with its title, its lane and
   what it comes after. Ask one question: create it, or change something.
   Create nothing before the yes. When one task is enough, say so instead.
2. **The epic's issue**, its body the goal and the decisions:

   ```bash
   python SPHarness/scripts/create_issue.py --title "<title>" --body "<text>" --labels "scale:epic"
   ```

   When it fails because the label is missing, nothing was filed: run
   `python SPHarness/scripts/sync_project.py`, which makes it, then this
   command again.
3. **Each task, in order**, so that the epic's sub-issues are in that order
   too. Its body says why it exists, its scope and when it is done:

   ```bash
   python SPHarness/scripts/create_issue.py --title "<title>" --body "<text>" --labels "kind:<kind>,target:<target>" --parent <N> --blocked-by <M>
   ```

   Leave `--blocked-by` out for a task that waits for nothing. An issue that
   exists already is linked instead:
   `python SPHarness/scripts/issue_links.py add --issue <T> --parent <N> --blocked-by <M>`.
4. **The documents**, as "Change its documents" says. The first one is
   `README.md`; before the push, the ledger, empty, so that the epic has it
   from its creation: `python SPHarness/scripts/epic_ledger.py init --issue <N>`.
5. **The list of the tasks and the link to the documents**, last, in the
   epic's issue. The link is the one that `push` gives. Write the whole new
   body in a file, then `gh issue edit <N> --body-file <file>`.

**After an interruption**, read first what the epic already has: its body
(`gh issue view <N>`), its sub-issues
(`gh api repos/{owner}/{repo}/issues/<N>/sub_issues`) and its documents.
Then go on from there, and file nothing twice.

## Change its documents

Never in the main checkout nor in the worktree of a task: one script gives
a directory of their own, made from the remote for one edit, and pushes it.

```bash
python SPHarness/scripts/epic_docs.py open --issue <N>
# edit the files of the `directory` it prints, then:
python SPHarness/scripts/epic_docs.py push --issue <N> --message "<what changed>"
```

**What `open` answers**, in `status`:

- `opened`: the documents as the remote has them;
- `resumed`: the directory was there already, kept as it is. When this
  session did not open it, another session may be at work there: look at
  `changes`, the paths changed and not pushed, and ask the user before you
  push them. But a `ledger.json` among the `changes` is the ledger of the
  session that leads the epic, written by `epic_ledger.py`: push it with the
  rest, without asking. A led planner that writes the documents of an epic,
  as when its task joins it, finds it there.

**What `push` answers.** Show its `message`:

- `pushed`: they are on the base branch, at `link`.
- `pull-request`: the base refuses a direct push, so they wait in a pull
  request, at `url`, and `ledger_only` says whether it changes the ledger and
  nothing else: "A document that waits", below.
- `nothing`: nothing had changed.
- `refused`: something outside `docs/epics/` was changed (`outside`), or git
  ignores a document (`ignored`), which would be lost. Undo, move, rename or
  delete each path in that directory, then `push` again.
- `conflict`: someone changed the same lines meanwhile. Edit each of
  `paths`, where git's markers show the two versions, then `push` again. A
  real choice between the two is the user's.
- `unmerged`: the base refused the push, and the branch of the pull request
  (`branch`) still holds work that was never merged (`paths`): its pull
  request was closed, or the branch changed after its merge. Nothing is
  overwritten. Ask the user on a card whether that work can go. On their yes
  only, `git push origin --delete <branch>`, then `push` again.
- `error`: nothing is lost, the directory is still there. Run the same
  command again once the cause is fixed.

`open` itself is refused, `the ledger's pull request was closed unmerged`,
when the documents' pull request was closed unmerged and its branch holds
changes of the ledger: made from the base, the directory would hold an older
ledger. Ask the user whether that work can go, as for `unmerged`.

The directory is removed after the first three. The script never forces the
base branch, and pushes nothing there but `docs/epics/`. The directory holds
none of the project's tools, so the project's git hooks are skipped there:
only a push to the base runs its `pre-push` hook. A push moves the
base: where GitHub asks a branch to be up to date before its merge, the open
pull requests wait for an update.

## A document that waits

The tasks read the documents on the base branch, so none of them sees one
that is still in an open pull request. It is never left there in silence.

After a `pull-request`, ask the user on a card whether to merge it, its link
in the message before the card. One whose `ledger_only` is true, beside its link
in the same answer, is asked about at the end of the epic alone: everything reads
the ledger through `epic_ledger.py`, which reads that pull request. On their yes only, with a timeout of
300000 ms:

```bash
python SPHarness/scripts/epic_docs.py merge --issue <N> --head <sha>
```

`<sha>` is the pull request's last commit when you asked: the `head` that
`push` gave. The yes holds for that commit alone. It waits for the checks of the pull request, merges it, and removes its
branch. Show its `message`:

- `merged`: done;
- `changed`: something was added to the pull request since, and nothing was
  merged. It is said at once, with no wait for the checks. Say so, and ask
  again, with its new `head`;
- `waiting` with `again` true: checks still run. Run it again, the yes still
  holds;
- `waiting` with `again` false: only the link goes further. The project runs
  no check on it, it needs an approval, its branch is behind the base, or
  GitHub has it in its merge queue. Give the link and stop there. Updating a
  branch that is behind makes a new last commit, which the yes does not
  cover: ask again, with the new `head`;
- `blocked`: say why, and give the link.

**Before it starts a task, the session that leads the epic looks for a
waiting document**: the `waiting` of
`python SPHarness/scripts/epic_state.py --issue <N>` gives its `url`, its
`head` and its `ledger_only`.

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
   `python SPHarness/scripts/epic_ledger.py`, never from its file on the base,
   which may be older:
   - `summary --issue <issue> --task <N>`: what waits for it, and the orders in
     force, those that hold for every task included;
   - `show --issue <issue> --task <N>`: all that was asked and answered on it;
   - `show --issue <issue> --task <issue>`: the user's answers on the epic
     itself, recorded under its own number.
3. **Look at `waiting`.** With `ledger_only` false: tell the user that a document
   waits for its merge, with its `url`, and write it in the story. With
   `ledger_only` true, there is nothing to say. `unknown`:
   say that it could not be checked.

In the story:

- A row of the `Decisions` that rests on the epic cites it, and says in full
  what the decision is: the implementer reads the story, not the epic.
- Going against a decision of the epic is the user's decision: ask.
- When the task proves too large, its new tasks join this same epic: "A task
  that proves too large", below.

Work found on the way, a defect or an improvement, stays a follow-up of the
task alone ([issue-links.md](issue-links.md)).

## A task that proves too large

For a planner, when its task may be too large for one pull request, or when
the user asks whether it is. A task too large becomes an epic, or adds tasks
to the epic it belongs to: there is no other way to cut it. Nothing is
created without the user's yes.

A **bug never becomes an epic**: it is a minimal fix, and its wider work
leaves as one Iceberg issue, whose own planner may make it an epic.

**Who is led.** A plan is **led** once it has received the address of an
orchestrator ([led-phase.md](led-phase.md)), even when the user then took
the phase or the whole task over. Every other plan was **started by hand**.
The two differ in who leads the epic (step 6) and at FINALIZE only.

**The criterion.** A task is cut when it holds at least two perimeters that
each ship alone, **and** one signal applies: it is too large to review as
one pull request; a part carries a risk the others do not; the later parts
would be planned better once the first has landed. This is a judgement:
there is no numeric threshold. A whole that only works together is not cut:
a write side that nothing reads yet is not a task. The task keeps the part
that stays in its own target (`product` or `factory`): when nothing there
stands alone, say so and cut nothing.

"Keep as one task", the user's answer, is a `Decisions` row that lists the
perimeters considered. Ask again only for a perimeter outside that list.

**The epic it belongs to.** A task belongs to an epic when its parent is one
(`context.py` gives its `epic`), or when one of the issues above it is: a
follow-up of a task of an epic, or a follow-up of such a follow-up.
`python SPHarness/scripts/issue_links.py epic --issue <N>` gives it, with its
`state`: the nearest epic above the task, `null` when there is none. A task that belongs to an open epic adds its new tasks
to that epic, and moves under it when that epic is not its parent: there is
no epic inside an epic. An epic found **closed** is over: the task does not
join it, and becomes a new epic that says where it came from. Any other task
becomes a new epic, at the top level, as every epic is.

When the user asks whether the task is too large, run `sph-plan-cut-auditor`
once, alone, as **Running reviewers.** in your own prompt says, its prompt
saying that it audits whether the task is too large. When the criterion
holds:

1. **Write the cut**: the task's own part, its new title and what it
   delivers alone; then each other task in order, with its title, its lane,
   what it comes after (the task, another new task, an open task of the
   epic that it joins, or nothing) and a body
   understood without this task (`## Why this exists`, `## Scope`,
   `## Done when`). For a new epic, also its title, the goal (the issue's
   why) and the decisions that the tasks share. Then the **hand-over**: the
   open issues that wait for the task, its own sub-issues and the epic's
   tasks included,

   ```bash
   python SPHarness/scripts/issue_links.py dependents --issue <N>
   ```

   and for each one, the task of the epic that it really needs: the task
   itself, or one of the new ones.
2. **Have it checked**: run `sph-plan-cut-auditor` once, alone, as
   **Running reviewers.** in your own prompt says, its prompt saying that it
   audits the cut of a task that becomes an epic, and holding the story, the
   issue body, the task's `kind` and `target`, and the cut; for an epic that
   the task joins, also its open tasks, each with what it comes after.
   Correct the cut.
   A finding that is a real choice goes into the question.
3. **Ask once** (decision format): "make it an epic as proposed"
   (recommended), "keep as one task", "adjust the cut". The question shows
   the cut and the hand-over, which the user may change, and what the yes
   starts. Started by hand: a session on the main checkout that leads the
   epic, starts its other tasks as they become ready, and leads this task
   once its plan is over. Led: the orchestrator leads them.

   **A task started by hand that joins an epic that exists** has three yes
   answers in the place of the first one, for its epic may already have a
   leader:

   - "and open a session to lead the epic": as for a new epic;
   - "a session already leads it": the plan starts no session, and tells the
     user to let that session know;
   - "I lead this epic by hand": no session, and no order in the ledger;
     the plan ends as any other, starting its implementation itself.
4. **On the yes, create it**, in this order. First write the row of step 5
   in the story's `Decisions`, with the cut and the hand-over, and add the
   epic's number there as soon as it is filed: the story is what a session
   that resumes the plan reads, and until the task moves under the epic
   nothing else names it. Read first what is already done, as "After an
   interruption" says, and do no step twice:
   - **the epic**, unless the task belongs to one:
     `create_issue.py … --labels "scale:epic"`, at the top level ("Create
     one", step 2);
   - **the task under the epic**:
     `python SPHarness/scripts/issue_links.py add --issue <N> --parent <E>`,
     with `--replace-parent` when the task has another parent, which it then
     leaves. The task it came from, and anything above it, is neither moved
     nor added to the epic, and none of their links is cut;
   - **each other task, in order**: `create_issue.py … --parent <E>
     --blocked-by …` ("Create one", step 3);
   - **the documents of a new epic**, as "Change its documents" says:
     `README.md`, with what was ruled out and why during the plan, and the
     ledger (`epic_ledger.py init`). Started by hand, the plan records the
     user's order that they lead this task's plan and that its
     implementation is the epic's session's, in a new epic, and in a joined
     one, unless the user leads that epic by hand:
     `python SPHarness/scripts/epic_ledger.py order --issue <E> --words "<the user's yes>: I lead the plan of #<N>; its implementation is the epic's session's" --task <N>`.
     Then `epic_docs.py push` for a new epic: the order goes with its
     `README.md`. When `push` answers `pull-request`, follow "A document that
     waits". In a joined epic, push nothing: the order waits for the next push
     of the ledger, and the epic's session, on this computer, reads it from the
     documents' directory;
   - **the epic's body**. A new epic: the goal, the decisions, the list of the
     tasks and the link to the documents, and for an epic made from a
     follow-up of a task `A` in no open epic, the line "Born as a follow-up
     of #A." — "Born as a follow-up of #A, from the closed epic #C." when the
     epic found above it is the closed epic `C`.
     A joined epic: the lines of the new tasks added to its list, and the
     lines of the tasks that the hand-over moved rewritten;
   - **the hand-over**, for each issue that now waits for another task `T`:
     `python SPHarness/scripts/issue_links.py add --issue <D> --blocked-by <T>`,
     then `python SPHarness/scripts/issue_links.py remove --issue <D> --blocked-by <N>`;
   - **the task**, retitled to its part, its body opened by a marker line:

     ```bash
     python SPHarness/scripts/issue_links.py retitle --issue <N> --title "<its part>" --mark "> Cut down to its part: the rest is in the epic #<E>."
     ```

     Then run `context.py` again, and use its `title` from there on.
5. **The story**, cut down to the task's part. A row of its `Decisions`
   records the epic: its number, the tasks created, the hand-over, and for a
   joined epic the yes answer. The rows that rest on the epic say in full
   what they decide, as for any task of an epic. That row is how the plan
   knows, at FINALIZE and in a session that resumes it, that it made its task
   part of an epic.
6. **Who leads.** Started by hand, once the order is recorded — the session
   reads the ledger through `epic_ledger.py`, pushed or not — and, for a new
   epic, once its `README.md` is on the base, which the tasks read there,
   run, and show its `message`:

   ```bash
   python SPHarness/scripts/epic_session.py --issue <E> --title "<the epic's title>"
   ```

   It starts `/sph-epic <E>` in a session on the main checkout, shown in the
   desktop app's sidebar and on the phone, unless one of its name runs. In a
   joined epic, only on the answer "open a session to lead the epic". While
   a new epic's `README.md` waits, start nothing: the tasks that the session
   would start could not read it. FINALIZE tries again. Led: start
   nothing; the next message to the orchestrator names the epic and its new
   tasks, and the orchestrator leads them. This plan goes on sending its
   questions and its report with `SendMessage`, though its task is one of an
   epic now: the orchestrator was leading a task alone
   ([led-phase.md](led-phase.md), "Sending").

The plan then goes on with the story cut down.

**FINALIZE of a plan that made its task part of an epic.** Led, it ends as
[led-phase.md](led-phase.md), "The end", says. A plan started by hand that
received the address of the epic's session meanwhile is led from then on.
Started by hand, in a joined epic that the user leads by hand, it ends as
any other. Otherwise, started by hand:

- when a new epic's `README.md` still waits, it asks once more for its
  merge ("A document that waits"). Merged or not, it goes on: the plan is
  over, so the session can no longer take it as its own, and a document still
  waiting is the session's to settle ([lead-epic.md](lead-epic.md), "The
  round", step 3);
- unless the user said that a session already leads the epic, it runs
  `epic_session.py` again, and shows its `message`: the session starts only
  when none runs — closed since, the Mac restarted, or never started because
  its document waited. A `launch_error` that is not `null` is handled as the
  hand-off's;
- it hands off **without** `--launch`, and tells the user that the session
  that leads the epic starts the implementation;
- its last message is its report, in the form of
  [led-phase.md](led-phase.md) (`[phase: report]`). The watch of the epic's
  session reads it there, and records it ([lead-epic.md](lead-epic.md),
  "Watch").

## At the end

What must last goes to the project's own pages, through a task as any other
change. The directory stays, as the stories do.
