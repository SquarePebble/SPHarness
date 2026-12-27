# Workflow overview

A project that uses the method is developed through a pipeline of
phases. Each phase is an agent, rendered for the task's worktree from a
template (see [agent-templates.md](agent-templates.md)). A task runs in
two sessions the pipeline starts, the planner's and the implement
agent's, and the user drives it with buttons: setup proposes the lane
and a short name and, on yes, starts the plan session; the plan reviews
itself and ends on its alignment check, whose answers start the implem
session; the implementation ends on "Finish the task?", and the finish
runs inside the implement session, which then closes itself. A started
session runs in the background with Remote Control on: it is in the
desktop app's sidebar and on the phone. What each phase does in detail
is in [phase-protocols.md](phase-protocols.md); how a session is started
is in [harness.md](harness.md).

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
    fin["finish-task · sub-agent of the implement session<br/>waits for CI · merges when green (if a PR is open) · worktree and sessions cleanup<br/>what this merge unblocked<br/>✋ the yes to Finish the task? authorizes the merge"]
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
    diag -->|"superseded / no defect"| fin
    fin -.->|"separate decision"| rel
    upd -->|"PR open"| fin

    classDef phase fill:#EDF2FF,stroke:#3B5BDB,color:#212529
    class setup,plan,diag,impl,fin,rel,upd,epic phase
    style STD fill:#F8F9FA,stroke:#868E96,color:#212529
    style BUG fill:#F8F9FA,stroke:#868E96,color:#212529
```

✋ marks where the user decides. `setup-task` and `release` run on the
main checkout; the other phases run in the task's worktree. `release` is
independent of any task, and `/sph-what-next` (which issues are worth
starting) only reads, from any checkout. `update-harness` moves the
project to a published version of the harness: `/sph-update-harness`, on
the main checkout, sets its task up with no plan, and its session does the
move in the worktree, with no review loop: the checks, CI and the user's
reading of the change of rights stand for it. Work the move needs is
handed to an issue of the project
([phase-protocols.md](phase-protocols.md), "`update-harness`").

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
- The implement variant follows the task's declared target:
  `implement-task` for `target:product`, `implement-setup-task` for
  `target:factory`.
- The `bug-product` lane diagnoses before it fixes: `diagnose-task`
  replaces `create-plan`, and the review loop runs a bug roster. See
  [lanes/bug-product.md](lanes/bug-product.md). The other three lanes
  share the default flow. Lane rules: [rules.md](rules.md)
  "Lanes"; their reasons: [lane-model.md](lane-model.md).

## Commands

A task starts with `/sph-setup-task …`, in a session on the main checkout;
from there, buttons drive it. By hand, run `claude --agent sph-<phase>` in the
right directory. The other slash forms run the phase as a one-shot sub-agent,
which cannot ask and stops at its first question ([harness.md](harness.md), "Ways to
start a phase").

| Phase               | Started by                              | By hand                                        | Where         |
| ------------------- | --------------------------------------- | ---------------------------------------------- | ------------- |
| Setup task          | `/sph-setup-task` (runs in the session) | `claude --agent sph-setup-task`                | main checkout |
| Create plan         | setup's question                        | `claude --agent sph-create-plan`               | worktree      |
| Diagnose task       | setup's question                        | `claude --agent sph-diagnose-task`             | worktree      |
| Implement (product) | the plan's finalize                     | `claude --agent sph-implement-task`            | worktree      |
| Implement (factory) | the plan's finalize                     | `claude --agent sph-implement-setup-task`      | worktree      |
| Finish task         | "Finish the task?" (a sub-agent)        | `/sph-finish-task`                             | worktree      |
| Release             | `/sph-release` (runs in the session)    | `claude --agent sph-release`                   | main checkout |
| Move the harness    | `/sph-update-harness` (main checkout)   | `claude --agent sph-update-harness`            | worktree      |
| Lead an epic        | `/sph-epic` (runs in the session)       | —                                              | main checkout |
| What next           | `/sph-what-next`                        | `python SPHarness/scripts/what_next.py --text` | any checkout  |

The implement agent, reopened on a branch that has a PR, resumes the review
loop.

## Phase agents and sub-agents

The pipeline runs two kinds of agent.

**Phase agents** — `sph-setup-task`, `sph-create-plan`,
`sph-diagnose-task`, `sph-implement-task`, `sph-implement-setup-task`,
`sph-finish-task`, `sph-release`, `sph-update-harness` — talk with the user: intake questions,
decisions on findings, the alignment check, the round cap — and a turn
that waits for the user ends on a question ([rules.md](rules.md),
"Asking the user"). Each runs as
its own session, started by the previous phase's hand-off
(`claude --bg --agent sph-<phase> …`) or by hand with
`claude --agent sph-<phase>`, so the agent's body is the system prompt
and the user can answer it mid-flight. One phase, one session. Three are
exceptions: `sph-setup-task` and `sph-release` usually run inside the session
that received `/sph-setup-task` or `/sph-release`, and `sph-finish-task`
usually runs as a sub-agent of the implement session, which holds the user
and acts on its answer.
The planners and the implement agents can also be led by another session,
the orchestrator: they then ask that session, in text, and start no next
phase ([led-phase.md](led-phase.md)). The session that received `/sph-epic`
is one; it is no agent of its own, for it holds the discussion the epic came
from.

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

A slash command (`/sph-create-plan`, …) also starts a phase, but as a
sub-agent, which cannot ask: it stops at its first question. A plan or a
diagnosis then does not reach its commit, for its alignment check asks, unless
the request says to skip the alignment: go on with `claude --agent sph-<phase>` in the worktree. Use a command only
where the pipeline's hand-off is not available. In the desktop app, a
session opened by hand on the worktree runs as the pinned phase. Both
are in [harness.md](harness.md).

## What each agent reads

The prompt of a phase names the pages that it reads at its start; the rest is
read on demand, listed in the table at the top of [rules.md](rules.md). The
session also receives [method.md](method.md), which the project's `AGENTS.md`
imports: the reviewers that `run_reviewers.py` starts do not
([adversarial-review.md](adversarial-review.md), "Spawning"), and the finish,
run as a sub-agent, receives no `AGENTS.md` at all.
