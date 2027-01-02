# Workflow overview

A project that uses the method is developed through a pipeline of
phases. Each phase is an agent, rendered for the task's worktree from a
template (see [agent-templates.md](agent-templates.md)). What each phase does
in detail is in [phase-protocols.md](phase-protocols.md); how a session is
started is in [harness.md](harness.md).

## A task in two sessions

The pipeline starts two sessions for a task, the planner's and the implement
agent's, and the user drives them with buttons:

1. **The setup.** In a session on the main checkout, the user types
   `/sph-setup-task …`. It proposes the lane and a short name in one question,
   whose yes also starts the plan or the diagnosis. To do it from the phone, keep a
   session on the main checkout open: the phone reaches running sessions, it
   cannot browse to a directory.
2. **The plan**, or the diagnosis of a bug, reviews itself, then asks its
   alignment check. No button: the answers start the implement session. A
   diagnosis that leads to no fix abandons its task instead, on one question.
3. **The implementation**, its pull request reviewed, ends on "Finish the
   task? It brings the branch up to its base if that moved, runs the local gate if
   this content has not passed it (up to an hour), and merges the PR as soon as CI
   is green." The finish runs inside that
   session, as a sub-agent; for a task led by another session, inside that other
   one, where the user says yes.
4. **The end**: the session closes itself, unless the report holds something to
   act on ([sessions.md](sessions.md), "The record, and the sessions' end").

A started session works at once, with no message to send. It runs in the
background with Remote Control on: it is in the desktop app's sidebar and on the
phone. No answer, "Not now" or a request not to start it yet starts nothing;
"start the next phase" or "finish the task", asked later, does it then.

## The phases

```mermaid
flowchart TB
    setup["setup-task · main checkout<br/>issue · lane · branch · worktree · plan session<br/>stops on an open or abandoned blocker<br/>✋ lane and short name, one question"]

    subgraph STD["feature × product/factory · bug × factory"]
        plan["create-plan<br/>story file · adversarial plan review<br/>✋ intake · decisions · alignment check"]
    end

    subgraph BUG["bug × product"]
        diag["diagnose-task<br/>root cause · red-test spec<br/>✋ evidence · decisions · alignment check"]
    end

    impl["implement-task / implement-setup-task<br/>tests · pre-commit run · PR · review loop<br/>✋ review decisions · round cap · follow-up offer"]
    fin["finish-task · sub-agent of the implement session, or of the one that leads the task<br/>base merged in · local gate on what will land<br/>waits for CI · merges when green · worktree and sessions cleanup<br/>what this merge unblocked<br/>✋ the yes to Finish the task? authorizes the merge"]
    drop["/sph-abandon-task · worktree or main checkout<br/>closes the PR unmerged · removes the worktree and the branches<br/>✋ what is lost, and what becomes of the issue"]
    rel["release · main checkout<br/>✋ confirm the dry run"]
    upd["update-harness · set up by /sph-update-harness on the main checkout<br/>moves the harness's submodule · sync · checks · PR<br/>✋ a rollback · an open move · a note or a failure · Finish the task?"]

    epic["/sph-epic · main checkout<br/>creates an epic, starts its tasks, leads their phases<br/>✋ the epic · the questions that are the user's · each merge"]

    epic -.->|"each task"| setup
    setup --> plan
    setup --> diag
    plan -->|"story committed"| impl
    diag -->|"diagnosis committed"| impl
    impl -->|"review loop"| impl
    impl -->|"review loop done"| fin
    diag -->|"superseded / no defect"| drop
    fin -.->|"separate decision"| rel
    upd -->|"PR open"| fin

    classDef phase fill:#EDF2FF,stroke:#3B5BDB,color:#212529
    class setup,plan,diag,impl,fin,drop,rel,upd,epic phase
    style STD fill:#F8F9FA,stroke:#868E96,color:#212529
    style BUG fill:#F8F9FA,stroke:#868E96,color:#212529
```

✋ marks where the user decides. `setup-task` and `release` run on the
main checkout; the other phases run in the task's worktree. `release` is
independent of any task, and `/sph-what-next` (which issues are worth
starting) only reads, from any checkout. `update-harness` moves the
project to a published version of the harness, with no plan and no review loop
([install.md](install.md), "Move to another version").

- An **epic** is an idea too large for one task. `/sph-epic`, in a session
  on the main checkout, turns a discussion into an epic
  and leads it to its last merge: that session starts the tasks that are
  ready, several at once, answers their phases or asks the user, and goes on
  after each merge. Each task goes through the phases above, unchanged
  ([lead-epic.md](lead-epic.md)).
- There is no review phase: the implement agent reviews its own PR in
  the same session — parallel reviewers, a finding verifier, the fixes,
  another round — then offers the finish, which it runs as a
  `sph-finish-task` sub-agent. See
  [adversarial-review.md](adversarial-review.md) "The code-review loop".
- The finish merges only what the local gate passed, on a branch brought up to its
  base ([phase-protocols.md](phase-protocols.md), "`finish-task`").
- The finish only merges. `/sph-abandon-task` abandons a task, at any moment: it
  says what is lost, asks once, and merges nothing
  ([phase-protocols.md](phase-protocols.md), "Abandoning a task").

**The phases of each lane.** The lane, which the labels of the issue declare,
decides the first phase after the setup and the implementation phase:

| Lane | After the setup | Implementation |
|---|---|---|
| `feature-product` | `create-plan` | `implement-task` |
| `feature-factory` | `create-plan` | `implement-setup-task` |
| `bug-product` | `diagnose-task` | `implement-task` |
| `bug-factory` | `create-plan` | `implement-setup-task` |

`SPHarness/scripts/launchers/phases.py` holds this table for the scripts and the
agents. The setup and the hand-off refuse to start a plan or an implementation
phase of another lane. `bug-product` diagnoses before it fixes, and its review
loop runs a bug roster; a diagnosis with no fix ends by abandoning the task
([lanes/bug-product.md](lanes/bug-product.md)). The three others share the default flow. Lane rules: [rules.md](rules.md)
"Lanes"; their reasons: [lane-model.md](lane-model.md).

## Commands

How each phase starts. The commands `/sph-<phase>` that this table does not give
run a phase as a sub-agent, which cannot ask ([harness.md](harness.md), "Ways to
start a phase").

| Phase               | Started by                              | By hand                                        | Where         |
| ------------------- | --------------------------------------- | ---------------------------------------------- | ------------- |
| Setup task          | `/sph-setup-task` (runs in the session) | `claude --agent sph-setup-task`                | main checkout |
| Create plan         | setup's question                        | `claude --agent sph-create-plan`               | worktree      |
| Diagnose task       | setup's question                        | `claude --agent sph-diagnose-task`             | worktree      |
| Implement (product) | the plan's finalize                     | `claude --agent sph-implement-task`            | worktree      |
| Implement (factory) | the plan's finalize                     | `claude --agent sph-implement-setup-task`      | worktree      |
| Finish task         | "Finish the task?" (a sub-agent)        | `/sph-finish-task`                             | worktree      |
| Abandon a task      | `/sph-abandon-task` (runs in the session) | `/sph-abandon-task <N>` on the main checkout | both          |
| Release             | `/sph-release` (runs in the session)    | `claude --agent sph-release`                   | main checkout |
| Move the harness    | `/sph-update-harness` (main checkout)   | `claude --agent sph-update-harness`            | worktree      |
| Lead an epic        | `/sph-epic` (runs in the session)       | —                                              | main checkout |
| Revise the principles | `/sph-principles` (runs in the session; starts a plan) | —                             | main checkout |
| Adopt the harness   | `python3 SPHarness/scripts/adopt.py`, at its end | `/sph-adopt` (runs in the session) | main checkout |
| What next           | `/sph-what-next`                        | `SPHarness/sph SPHarness/scripts/what_next.py --text` | any checkout  |
| Report on the harness | `/sph-harness-issue` (runs in the session; files an issue on your yes) | —           | any checkout  |

The implement agent, reopened on a branch that has a PR, resumes the review
loop.

## Phase agents and sub-agents

The pipeline runs two kinds of agent.

**Phase agents** — `sph-setup-task`, `sph-create-plan`,
`sph-diagnose-task`, `sph-implement-task`, `sph-implement-setup-task`,
`sph-finish-task`, `sph-release`, `sph-update-harness` — talk with the user: intake questions,
decisions on findings, the alignment check, the round cap — and a turn
that waits for the user ends on a question ([rules.md](rules.md),
"Asking the user"). Each runs as its own session, so that the user can answer
it mid-flight ([harness.md](harness.md), "Ways to start a phase"). Three are
exceptions: `sph-setup-task` and `sph-release` usually run inside the session
that received `/sph-setup-task` or `/sph-release`, and `sph-finish-task`
usually runs as a sub-agent of the implement session, or of the session that
leads the task: the one which holds the user and acts on its answer.
Another session can lead the planners and the implement agents
([led-phase.md](led-phase.md)).

**Sub-agents** — the plan reviewers, the diagnosis reviewers, the code
reviewers and the finding verifier — never talk to the user. The phase
agent runs them by one command, `run_reviewers.py`: a process of
their own, whose agent, the helper `sph-review-runner`, starts them and
merges their findings ([adversarial-review.md](adversarial-review.md),
"Spawning"). They return a report and end.

**Two accounts** can pay for this work: the person's Claude subscription, and,
once they have set a key up, their API credits. The reviewers of a task that
they lead go to the credits by themselves when the subscription needs sparing; a
phase goes there only when an orchestrator leads it and the user chose API mode,
with its reviewers ([leading-a-phase.md](leading-a-phase.md), "API mode and quota mode").

## What each agent reads

The prompt of a phase names the pages that it reads at its start; the rest is
read on demand, listed in the table at the top of [rules.md](rules.md). The
session also receives [method.md](method.md), which the project's `AGENTS.md`
imports: the reviewers that `run_reviewers.py` starts do not
([adversarial-review.md](adversarial-review.md), "Spawning"), and the finish,
run as a sub-agent, receives no `AGENTS.md` at all.
