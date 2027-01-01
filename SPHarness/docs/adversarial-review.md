# Adversarial review — the parallel-reviewer pattern

Two phases fan out into parallel reviewers, each examining the same
input through a different lens: the **plan phase** (`create-plan`,
`diagnose-task`) on the plan, and the **implement phase**
(`implement-task`, `implement-setup-task`) on its own PR. A single
reviewer misses what its lens does not look at: a "completeness"
reviewer does not think about scope creep, a "scope" reviewer does not
enumerate edge cases.

- The **plan review** starts by itself, inside the planner's mode loop,
  once the story is stable (or on the user's "review"), and
  is **one round**: the lane's plan reviewers, then — when that round's
  correction calls for it — the diff-aware `sph-plan-delta-auditor`
  alone, the *correction check*. A later round starts by itself when an edit changed
  the story since its last round, at "finalize", or on the user's
  request.
  `sph-plan-cut-auditor` is in no round ("Plan reviewers", below).
- The **code review** is a loop the implement agent runs on its own PR,
  in the same session, right after opening it: a reviewer fan-out, one
  **finding verifier** over their consolidated output, the fixes, then
  another round — until `SPHarness/scripts/review_ledger.py` says it is over.
  There is no separate review phase. From round 3 on, reviewers read only
  a serious or a large fix, or a conflict with the base solved by hand; the
  verifier alone checks the others ("Stop rule"). A factory task's loop is short: round 1, then at most a
  `check` round on its must-fix fixes; CI judges the rest ("The factory loop").
- The **bug × product** lane has its own rosters — two diagnosis
  reviewers in `diagnose-task`, and a bug roster in the review loop; see
  [lanes/bug-product.md](lanes/bug-product.md).

## Spawning

A phase agent starts no reviewer itself. It runs one command, in the
background, and is woken once, by its end:

```bash
SPHarness/sph SPHarness/scripts/run_reviewers.py --issue <N> --round
SPHarness/sph SPHarness/scripts/run_reviewers.py --issue <N> --run <agent> <prompt file> [--run <agent> <prompt file> …]
```

- **`--round`**, for the implement agents: a whole code-review round, from
  its start to its record in the ledger ("The code-review loop", below).
- **`--run`**, for the planners: the reviewers given, each with its prompt, in
  `.sph/review/<prefix>-<N>/prompts/<agent>.md`. `plan_review.py` writes the
  prompts of a round or a correction check, and gives this command; the planner writes
  that of the cut auditor alone.

**The processes.** Several reviewers are the sub-agents of one process,
`claude -p --agent sph-review-runner` in the worktree. That helper starts them
all at once, so a round costs the time of its slowest reviewer and not the sum;
it runs once more one that fails, and for a code review merges their
findings. It judges nothing, reads no code and runs no command. A reviewer that
runs alone, as in a plan's correction check, and the code-review finding verifier are a
process each. The form is the same on both accounts, below.

None of them receives [method.md](method.md), which `AGENTS.md` imports: it is
for the session that leads a phase. The script gives each process Claude Code's
setting `claudeMdExcludes`, which holds for its sub-agents too; the rest of
`AGENTS.md` stays.

**The reports.** The script reads what each reviewer hands back in the events
of the process and writes it, word for word, to
`.sph/review/<prefix>-<N>/reports/<agent>.md`. One under the helper that ends
on something else gave no report: it failed. The text that ends one that runs
alone is its report.

**What was refused.** The processes take the user's own permission mode, and
nobody is there to approve: an action that asks for an approval is refused, and
listed in `denied`. The phase agent tells the user, for a reviewer then saw
less.

The command has 45 minutes in all; a process still going then is stopped. It
says on its error output which reviewer starts and ends: the app shows one
background command, and no reviewer. The session stays free to answer the user,
and its turn may end. The procedure the
agents hold is the macro `run_reviewers()` of
`SPHarness/scripts/agent_templates/_macros.md.j2`.

A reviewer sees only its own prompt, so what keeps the reviewers independent is
that each one gets the same input and never another reviewer's findings. The
finding verifier is the one sequential step: it runs after the fan-out, on its
output.

### The account the reviewers run on

Without the setting `reviewer_api_key_helper`
([settings.md](settings.md)), which is each person's own, every reviewer
runs on the Claude subscription. With it
([install.md](install.md), "The reviewers on API credits"), the script
chooses for each call, and asks nothing; in a code-review round, before the
reviewers and again before the finding verifier.

**In a phase that an orchestrator leads**, the reviewers follow the phase's
account, in quota mode too ([leading-a-phase.md](leading-a-phase.md), "API mode and quota
mode"), and the script measures nothing. That account changes on the user's word
only: when it refuses on the way, no other one is taken, the reports already
given stay, and the phase asks its orchestrator. A phase that the user leads, or took
over, follows the rule below:

- **The subscription, unless it needs sparing**: this week's use of its
  quota is above a pace of 15 % a day (15 % on the first day of the
  quota's week, 30 % on the second), or is spent, or its 5-hour window is
  at 80 % or more, or it refuses. The reviewers then run
  on the API credits. A quiet week so leaves the credits for a busy one,
  and the sessions that talk to the user, which stay on the subscription,
  keep room.
- **The measure** of that use (`quota.py`, which API mode shares) is
  `claude -p "/usage"`; when it gives no
  figure, which happens at times, a probe: one tiny run of the `fast`
  model on the subscription. When neither gives it, the credits come
  first.
- **When the credits refuse**, or give no first answer within
  2 minutes, what has no report yet runs again on the subscription. The
  credits then rest for 1 hour, in every checkout of the repository. They
  refuse, for a phase too (`quota.py`, `refusal`), on a key that is not
  accepted or not paid for (HTTP 401, 402, 403), on a rate limit that no retry gets past
  (429), on a balance used up, and at the spend limit that the user set on
  their Anthropic account.
- **Any other error of the API on the credits** — a prompt too long, an
  overloaded API, a server error — is a failure like the others: the
  reviewer runs once more on the credits, then has no report, and the
  credits do not rest.
- **When the subscription's limit stops a reviewer**, what has no report yet
  runs on the credits, unless they rest. The figures may not show that limit:
  one model can have its own. Usage past the limit, on an account's paid
  extra usage, is not seen by the script.
- **With no other account to go to**, a limit lets the reviewers still at
  work finish, since it may be that of one model; then the command stops
  and answers `limit`. The user says when to go on, and only what has no
  report runs again.

The script's `message` says which account ran the reviewers and why: one
information line in the round's message. It also names a key that Claude
Code took elsewhere: an `ANTHROPIC_API_KEY` of the environment comes
before the setting. The marker of the refused credits,
`sph-reviewer-credits.json`, is in the git common directory, never
committed.

## What a finding is

Every reviewer, plan, diagnosis and code alike, applies one rule to
what it reports (`finding_rule` in
`SPHarness/scripts/agent_templates/_macros.md.j2`, rendered in the same words
in each of them). A finding states its consequence: what behaviour breaks, and for whom.
Its scenario is one that a real input, file, user or run of the project
reaches, not one that can only be constructed. A finding against a
written rule, a `Contracts` entry or an acceptance criterion states
that breach as its consequence: it is not hypothetical. A case that no
real use reaches is hypothetical: at most one line, its title starting
`Hypothetical:`, in the lowest category (`clarify` in a plan review,
`nice-to-have` in a code review), or left out. The planner rejects it
(`rejected — hypothetical`); the finding verifier grades it
`nice-to-have`, which triage rejects at every round.

A plan, for its part, holds the problem, the decisions, the contracts,
the acceptance criteria with their `Verified by:`, the tasks and the
files they touch — not how each function is written (`plan_holds`,
rendered in `sph-create-plan` and `sph-plan-concrete-planner`).

## The principles

What the principles are, and who may go against one: [rules.md](rules.md),
"Sources of truth". One reviewer answers for them in each review:

| Review | Who answers for the principles |
|---|---|
| a plan, `target:product` (or a target not known at render time) | `sph-plan-dev-proxy` |
| a plan, `target:factory` | `sph-plan-concrete-planner` |
| a diagnosis | `sph-diag-fix-minimalist` |
| the code, round 1 | `sph-review-fit-auditor` |
| the code, a full or delta round from round 2 on | `sph-review-correctness-hunter` |
| the code, a `check` round | nobody |

They apply one text, `principle_rule` in
`SPHarness/scripts/agent_templates/_macros.md.j2`, which the finding
verifier holds too; the planners, which settle a breach with the user,
apply [rules.md](rules.md), "Sources of truth". The title of a breach starts with
`Principle:`, after an optional `[discuss] `; the finding quotes the
sentence of the principle and the line that breaks it. The rules that
let a planned or a minor finding through do not apply to it:

| For another finding | For a breach of a principle |
|---|---|
| a choice that the story's `Decisions` or `Contracts` state is not a finding | it is one, unless a row of `Decisions` holds `Principle accepted: <the principle's title>` |
| a finding of the fit auditor is `should-fix`, `must-fix` with a runtime scenario only, `nice-to-have` for a heavy test of the harness | `must-fix` |
| a finding with no `[discuss]` is fixed without asking | always asked, at every round; one that the user chose to fix, and that a check finds still there, is fixed again without asking |
| a finding with no runtime scenario is `nice-to-have`, but from the three exempt reviewers | exempt, whoever reports it |
| a rule that the PR changes is applied as changed | the page is applied as it was before the PR |
| the planner settles a `discuss` in three cases, and rejects a hypothetical finding or a detail of the implementation | none of them applies: the user is asked |

**A plan that changes the page.** The reviewer that answers for the principles
of the plan also checks the story's section `Impact list`, with the project's
open issues, which `plan_review.py` puts in its prompt: what already goes
against a principle added, changed or moved, and is missing from it, is an
ordinary finding, not a `Principle:` one, since adding a principle breaks none. A
diagnosis changes no principle and has no such list. How the page is revised:
[principles-interview.md](principles-interview.md).

What no reviewer sees:

- the fix that a `check` round follows, a small fix of ordinary findings
  or one that touches no code: the verifier alone runs there, and it adds
  no finding;
- what a merge of the base brought: its own pull request had it reviewed.
  A bad interaction between the two is left to the tests;
- a text committed after a round that left nothing to fix;
- a text changed in a delta round: the correctness hunter reads the
  changed texts in a full round only;
- an edit of the plan that only the delta auditor reads: the code review
  is the net there;
- in a factory task, the code committed after round 1, unless the user asks
  for a review;
- what is committed after the user stopped the loop.

The pull request's comment names what was left after the last round
("Follow-ups and the end of the loop"). The implementer reads the principles too, and asks before it writes a
breach, whatever the round.

## Plan reviewers (run by `sph-create-plan` and `sph-diagnose-task`)

Each gets the story's path, which it reads itself, plus what its row
says (from round 2 on, the path of the review record too), and returns findings
ranked most important first, in the categories `critical` / `redesign` /
`improve` / `clarify` / `discuss`. There is no quota, and "No findings."
is a valid answer. `discuss` is a proposed decision, not a defect, which
the planner judges; a reviewer never asks the user itself.

| Reviewer | Sees | Looks for |
|---|---|---|
| `sph-plan-concrete-planner` | plan + repo, read-only | vague or non-existent paths, vague test specs; every acceptance criterion has a `Verified by:`, every contract a task touches is in `Contracts`, every file that must change is assigned to a task; in a factory task, the principles |
| `sph-plan-dev-proxy` | plan + project rules and context + the code the tasks land in | what would make the implementer fail (layer boundaries, async anti-patterns, missing context, an acceptance criterion that cannot be tested), and whether the plan fits the code: a mechanism duplicating an existing one, the wrong layer, a bypassed single source of truth; in a product feature, the principles |
| `sph-plan-scope-guardian` | plan + issue body + repo | scope against the issue: over-engineering, gold-plating, silent expansion — and too little, as a `discuss`. It names each `Contracts` entry, criterion, task or extra section that no requirement and no `Decisions` row stands behind (a removal is `redesign`); a part that could leave as its own issue is `discuss` |
| `sph-plan-cut-auditor` (alone, in no round) | plan + issue body + the task's `kind` and `target` + repo, and the proposed cut; or, for an epic not created yet, its goal, decisions and tasks | whether a task is too large: a smaller perimeter that ships alone; the cut of a task that becomes an epic: its own part, each other task, their order, and the task that each waiting issue is handed over to; the cut of an epic: whether each task ships alone, the order the code imposes, two tasks that change the same files with no order between them. A missing cut or another cut is always `discuss`. It runs once, before a cut is created: `sph-create-plan` runs it before it asks whether its task becomes an epic, or when the user asks whether the task is too large ([create-epic.md](create-epic.md), "A task that proves too large"), and the session that writes an epic before it shows it ([lead-epic.md](lead-epic.md), "Start from a discussion"). A bug's plan never runs it |
| `sph-plan-delta-auditor` (the correction check; every round after round 1) | its prompt alone: the diff between the story as it was last read and the story now, and the findings marked `resolved` that no check verified (in a correction check, the `critical` and `redesign` ones alone) | whether the edits resolved each of those findings, and what they broke. It answers "No delta to review." on an empty diff |

The roster of a round follows the lane:

| Planner | Lane | Roster |
|---|---|---|
| `sph-create-plan` | `target:factory` | concrete planner, scope guardian |
| `sph-create-plan` | `target:product` (or a target not known at render time) | concrete planner, scope guardian, dev proxy |
| `sph-diagnose-task` | `bug-product` | `sph-diag-root-cause-skeptic`, `sph-diag-fix-minimalist` ([lanes/bug-product.md](lanes/bug-product.md)) |

A plan review is **one round**, which the
planner starts by itself once the story is stable ("The automatic
steps", below). A later round starts the same way, by FINALIZE or on
the user's request, whenever no round has read the story as it stands:
the same roster on the whole story plus the delta auditor, whose diff
starts from the text that the round before read. The correction check (below) runs the
delta auditor alone.

**The record, and the script that keeps it.** `docs/stories/<prefix>-<N>.plan-review.md`
is the page that people read: each round, each correction check, the alignment
check's questions and answers. `SPHarness/scripts/plan_review.py` alone writes
it, and reads from it where the review stands: its `next` tells the planner
what to do. It opens a round or a correction check, writes the reviewers' prompts,
records the findings that the planner sorted, and keeps in git's own store
the text of the story as each round read it. So a session that resumes gets
the same diff as the first one. Git may drop a text that was not committed
after two weeks: the next round then runs without the delta auditor, a due
correction check is left out, and the user is told. The user may ask for a review, or
go on with a finding left open, at any moment.

### What the planner does with the findings

This is a summary for people; the procedure, step by step, is the
planners' shared template,
`SPHarness/scripts/agent_templates/_planner.md.j2`.

**The triage.** The planner sorts the findings itself — it accepts one
and corrects the story, rejects one with a one-line reason, or defers
one to `Open questions` — and a reviewer's `discuss` goes to the user
unless the user already answered it, an option is shown broken, or it
changes neither behaviour, scope nor a contract. A choice that changes
none of them is the planner's own call at any moment, never asked; a
breach of a principle or a change of the user's surface
([rules.md](rules.md), "Asking the user") never is.

**The automatic steps.** The planner goes on by itself where nothing is
left to decide: a stable story that no round has read as it stands is
reviewed, and a clean round opens the alignment check. An open
`critical` or `discuss` finding, or a discussion in progress, stops
them until the user answers.

**The correction check.** The delta auditor alone reads the correction: a check,
recorded as `## Check after round <n>`, not a round. It is due when the
last round accepted a `critical` or `redesign` finding, or when the text of
the `Contracts` section changed since it was reviewed, whatever changed it
(in a diagnosis, `Root cause`, `Fix plan` and `Acceptance`). The corrections
made for a check's own findings open no other check, unless one comes later,
after the alignment check for example, and changes one of these sections.

**The story hash.** The record holds two kinds of lines: `story_read:`, the
hash of the story that a round or a correction check read, and `story_hash:`, that of
the story once a section's corrections were in it. The last `story_hash:` is
the story as the review knows it. When the story differs, the planner, in a
resumed session too, reads the exact change: it keeps wording, and anything
else opens a round. When the earlier text is gone, a round opens.

**The alignment check.** The last exchange before the story ships: the
planner asks the user about the approach, every durable decision and
the concrete situations that matter. The form of its questions is in the
planners' template.
In a phase that the user leads, nothing is committed before they have
answered. A led plan commits and pushes its story before it asks, so that its
question can link to it ([led-phase.md](led-phase.md), "A plan's alignment
check").

The planner asks the user closed questions only. The usual moments are the
intake (only when the request is too vague to draft), the `discuss` batch
after a review, and the alignment check. It also asks when the case comes up:
an open blocker or links that cannot be read, a task that becomes an epic, a
breach of a principle, a target that is not declared, a `critical` finding
still open. Any question can be explained on request
([explaining.md](explaining.md)).

## Code reviewers (run by the implement agents' review loop)

Each reviews the PR and returns findings as `must-fix` / `should-fix` /
`nice-to-have` — the **reviewer's** severity, which the finding verifier
may raise or lower. Each may prefix a finding with
`[discuss]` when it looks like a decision for the user rather than a fix:
a proposal that the finding verifier judges ("The finding verifier
grades"). Every
reviewer gets the same prompt, the round's `brief` printed by
`review_ledger.py start-round`: the command that prints the diff to
review, the story path, and the ledger path to ignore.

The diff of the whole PR is a local one, between the merge base of the
PR's base and the round's head: GitHub refuses a diff of more than
20,000 lines. A deleted file shows in it by its name alone
(`git diff --irreversible-delete`), and the brief gives the command that
reads its old content. A full round reviews that diff; a delta round
reviews what the task itself changed since the last head, and its brief
gives the command for the whole PR too. `start-round` opens no full or
delta round when the PR's base cannot be read or fetched.

**The task's own changes** are the commits of the branch's first-parent
line. A merge of the base counts only for what was solved by hand in it: a
conflict, or a side that was dropped. With such a merge since the last head,
the command is `git log --first-parent --sparse --remerge-diff`: git merges
the two sides again and shows the difference, so the conflict markers in it
are git's, which the brief says. Without one, it is a plain `git diff`. Each
round keeps the PR's base in the ledger (`base_branch`) to tell its merges.
Git cannot say after a rebase, a merge of another branch, or a merge on a
ledger that did not keep the base, nor when it is older than 2.35: the next
round is then full.

Each reviewer's prompt is its template, under
`SPHarness/scripts/agent_templates/`; the blocks that several of them
share — what counts as agent text, the story read for intent only, the
`[discuss]` tag — are macros of `_macros.md.j2`. In short:

- **`sph-review-edge-case-hunter`** (`sph-review-edge-case-hunter.md.j2`)
  — the boundaries that the diff leaves unhandled, in every function it
  touches: empty, zero or extreme inputs, cold start, concurrent state,
  partial failure, retry, cache miss. In a delta round it skips agent
  text: "walk every boundary" always finds one more unspecified case in
  prose.
- **`sph-review-correctness-hunter`**
  (`sph-review-correctness-hunter.md.j2`) — what only shows against the
  repo: a caller or a reader that the change breaks, a guard a deleted
  line carried, an API used against its definition or a pitfall of the
  project's stack, a wrapper that forwards less than its callers use, a
  bug in the function around a hunk. A bug already there that the whole
  PR neither adds nor re-exposes is a `[discuss] Pre-existing:`
  question. Every finding carries a `Reproduces when:` scenario, but a
  breach of a principle, which it answers for from round 2 on. It reads
  agent text in full rounds only, for a statement the code contradicts.
- **`sph-review-fit-auditor`** (`sph-review-fit-auditor.md.j2`) — round 1
  only: does the code fit the repo? Six checks, each with its evidence
  line in place of a scenario: a written rule broken (`Rule:`), a
  mechanism of the repo re-implemented (`Duplicates:`), code left without
  a user (`Leftover:`), needless complexity (`Simpler:`), wasted work
  (`Cheaper:`), and a symptom patched where the cause sits elsewhere
  (`Deeper fix:`, always a `[discuss] Altitude:` question). An added
  suppression is a question, unless the repo already carries the same
  one. A test of the harness that is heavy by the rule of
  [harness-tests.md](harness-tests.md), "A light test", is wasted work too,
  reported `nice-to-have`: it is listed in the review's comment, and nobody
  has to fix it. It reads agent text for the principles alone, which it answers
  for in round 1.
- **`sph-review-acceptance-auditor`**
  (`sph-review-acceptance-auditor.md.j2`) — a traceability matrix of the
  acceptance criteria (implemented? tested? a named manual check is done
  on the diff), and any deviation from a `Contracts` entry, a must-fix.
- **`sph-review-regression-proof`** (`sph-review-regression-proof.md.j2`,
  bug × product lane) — does the fix remove the diagnosed cause, with a
  red test whose output the story records? See
  [lanes/bug-product.md](lanes/bug-product.md).

**The progress notes.** The implementer writes in the story's
`Progress notes` each approach that it abandoned and each departure from
the plan, with the reason. A reviewer does not propose again an approach
that a note ruled out, unless the code disproves the reason; the finding
verifier refutes a finding that holds nothing else. But a note excuses
nothing: a defect, a broken contract, an unmet criterion, or a departure
from a decision of the user without their yes, stays a finding.

**The PR body is not evidence** ([rules.md](rules.md), "Pull requests"): no
reviewer reads it for proof, and what it shows or lacks is never a finding.

**No test run.** No reviewer of the code runs a test, nor any other command
of the gate: the pre-commit run has just run them, CI runs them all before the
merge, and the whole round would wait for a second run. That the tests pass is
read in `.sph/verify/commit.log`, which the pre-commit run left in the
worktree: under each `$ <command>`, the last summary shows no failure. The log
holds the project's checks and the tests that the change calls for, which start
only once the lane check and doc drift let the run go on. It holds no verdict
line, names no test that passed, and lacks the other commands of the gate: none
of that is a finding, nor is a missing log, for CI holds the merge. The red output of a
bug's test is read in the story's `Progress notes`. The five reviewers that
hold `Bash` carry the rule (`no_test_run` in
`SPHarness/scripts/agent_templates/_macros.md.j2`).

## The code-review loop

The implement agent conducts the review of its own PR; it never reviews
the code and never judges a finding. What is deterministic is a
subcommand of `SPHarness/scripts/review_ledger.py`, whose code is in the
package `SPHarness/scripts/review_loop/`, one module per step of the
loop, listed in its `__init__.py`; what needs judgment stays
with the agent — merging the reviewers' findings, fixing, wording the
follow-up issues, talking to the user. The procedure is the macro
`review_loop()` of `SPHarness/scripts/agent_templates/_macros.md.j2`, and its
uncommon steps are in [implement-cases.md](implement-cases.md); the
table below summarises it. The loop is

```text
review_ledger.py next-round   →   do its `action`   →   do the `next` of its last answer   →   …
```

`next-round` is the way in, for a session that starts or resumes. After that,
`run_reviewers.py --round`, `triage`, `close-round` and `cap` each answer with
the next action, in `next`. An `error` there is what failed once the round or
the decision was recorded, such as the commit of the ledger: it is never a
reason to record it again.

| `action` | What the agent does |
|---|---|
| `review` | `run_reviewers.py --round`, one background command. It opens the round (`start-round`: the branch is synced with origin, the `roster` chosen, each reviewer's prompt written), runs the roster, has the findings merged (`consolidate` keys them and writes the verifier's input), runs the finding verifier and records its answer (`add`); each step that fails is done once more, then `add --fallback` records the round unverified, and the answer lists in `dropped` the findings that the verifier missed in the merge: the phase agent tells the user. When a round is left open, the command that its `hint` gives goes on from there, and starts only the reviewers that gave no report; a flag of `start-round`, such as `--force-full`, given again would start another round. Its answer holds what `triage` gives |
| `triage` | for a round recorded and not closed: `triage` applies the default decisions and lists in `settled` what they settled without asking, which the agent shows without waiting. With nothing for the user, the round is closed. Else the user is asked what `user` lists (each finding shown with its title and a link to its `where`), each answer recorded with `set`, and `close-round` commits the ledger |
| `fix-then-review` | fix exactly the `findings` listed, by the option that `decision` holds when the user chose one, which `question` explains when `note` no longer does (proven by tests, the same gates) and commit; then `review` at once, whose round pushes. A merge of the base alone is not the fix |
| `fix-then-finish` | a factory task whose reviews are over: fix the `findings` listed, commit, then `cap --decision fixed --fixed <F-x,F-y>`, which names each of them; the fix is not reviewed |
| `ask-user` | show the `findings` the `question` names (ID, title, link to `where`), ask the `question` the answer carries — the round cap, or an unverified round — and do the `then` of the option chosen, then the `next` of its answer |
| `done` | `followups` lists what the loop leaves behind; the agent recommends, the user decides, `followup` files or drops each one; `finish` commits, pushes and posts the PR comment; offer the finish, run as an `sph-finish-task` sub-agent |

A fresh implement session on a branch that already has a PR resumes the
loop from the ledger: `next-round` says where it stands. An answer may
carry a `hint`: it is the next thing to do. Exit 1 is a refusal with an
`error`, exit 2 a corrupt ledger, project settings that cannot give
the prefix ([settings.md](settings.md)) or an unexpected error, whose
`detail` names it. A write that fails leaves the ledger as it was.

### Stop rule

These are the product lanes' rules; a factory task follows "The factory
loop" below.

- **Round 1** is a full review. A clean round 1 ends the loop.
- **Round 2** is a full review again, when round 1 accepted a finding.
- **From round 3 on, the fix decides who reads it.** While the previous
  round accepted a finding:

  | The fix | Round |
  |---|---|
  | touches no code | `check` |
  | one of its findings is serious | delta |
  | none is, and a conflict with the base was solved by hand in code since | delta |
  | none is, and it changes more than 100 lines of code | delta |
  | none is, and it changes 100 lines of code or less | `check` |

  *Serious*: a `must-fix`, or a finding that would be one if it were true
  and that the user chose to fix, its fix made again included. *Code*: every
  path but text, which is `docs/` and `SPHarness/docs/` (except
  `SPHarness/docs/method.md`) and `SPHarness/scripts/agent_templates/`; the
  tests are code. The lines added and the lines removed both count, but for
  those of the tests: they count in the 100 lines only when the task reworks
  tests. A fix that left no commit is declared with `--fixed-no-commit`, and follows the
  table; after round 1, the round is full all the same.
- **A test is known by its path**: one of its directories is `test`, `tests`,
  `__tests__`, `spec` or `specs`, in any case, or ends in `Tests`; or its file is
  `conftest.py`, `test_*`, `*_test.*`, `*.test.*`, `*.spec.*`, `*Test.*` or
  `*Tests.*`.
- **A task reworks tests** when its story has the line `Test-rework: <why>`, at
  the start of a line, which its planner writes; or when all the code that its
  pull request changes is tests, up to the head of the round. When git cannot
  give the paths of the pull request, the lines of the tests count too.
- **A `check` round** has no reviewer: the verifier alone checks the
  accepted findings. It counts toward the cap, and a fix that did not land
  reopens its finding.
- **Every fix is checked** — by a reviewer round or by a `check` round.
- **Once a round leaves nothing to fix**, only new code of the task opens
  another, at any round: a delta round on that part alone, a conflict with
  the base solved by hand included. A merge of the base without conflict, or
  a text alone, opens none: the loop ends, and the pull request's comment
  says so. It does not end over uncommitted work: `next-round` refuses `done`
  until the worktree is committed.
- **A full round** opens too when the user asks for it (`--force-full`), and
  when git cannot tell the task's own changes apart ("Code reviewers").
- **The user stops the loop at any moment**, whatever comes next:
  `cap --decision finish`, `--fixed` naming the fixes already committed. A
  round that runs is discarded; what waits for their answer, or is not
  fixed, becomes a follow-up candidate. One exception: while a breach of a
  principle is not fixed, the stop is refused until the user decided about it
  ([implement-cases.md](implement-cases.md), "Stopping the review").
- **From round 3 on, only must-fix findings are fixed** — or asked
  about. A should-fix found that late is skipped and offered as a
  follow-up issue; a nice-to-have is skipped. A round 3 or later that
  yields no must-fix therefore ends the loop. Two exceptions, at any
  round: a finding the verifier could not prove but calls grave if true
  is asked about, one proven since included, and a fix that the user chose and that a check finds
  missing is made again (see "Triage buckets").
- **The cap is 4 rounds.** At the cap the user is asked before any
  further fix, with the per-round tally of findings: "fix and run one
  more round" or "stop the review", which says what it leaves as a follow-up.
  The cap is reached only while an accepted finding is waiting for its fix — that late, a must-fix or a finding
  the user chose to fix — and it is extended one round at a time.
  "Stop the review" closes the loop: what is committed afterwards is reviewed
  only if the user asks to review again.

### The factory loop

`start-round` records the task's lane in the ledger (`"lane"`) when it
opens round 1, from the issue's labels; `next-round`, `triage` and `cap`
read it there. A ledger without a lane, one started before, follows the
product rules. A factory lane (`feature-factory`,
`bug-factory`):

- **Round 1** is a full review, triaged as in any lane (round ≤ 2).
- **Round 2** opens only when round 1 accepted a `must-fix`, and is a
  `check` round: the verifier alone checks round 1's accepted fixes,
  whatever paths the fix touched, with or without `--fixed-no-commit`.
- **The end of the reviews** — round 1 accepted findings, none of them a
  `must-fix`, or round 2 is recorded: `next-round` answers
  `fix-then-finish` while an accepted finding is left, but for the
  question below. Its `findings` are all those that nobody named as
  fixed, the ones of round 1 that no review checked included. The agent
  fixes, commits, and runs `cap --decision fixed --fixed <F-x,F-y>`,
  recorded in `"closed"` with `"decision": "fixed"` and the commit it ended
  on (`head`); the next answer is
  `done`. The command is refused while the worktree has uncommitted
  changes, and while an accepted finding is named neither there nor by
  an earlier `close-round --fixed` that still holds: the refusal lists
  each one. Those findings are not follow-up candidates. The PR comment
  says that the last fixes were not reviewed. However the loop ends, it
  names, as fixed at the end and not reviewed, each finding that no
  review had checked and that was named by this command alone, or by
  `close-round --fixed-late`.
- **A must-fix still to fix after round 2**, or a breach of a principle
  that no review checked and nobody named as fixed → the question "Round
  2 is the last review of a factory task: … still to fix; … fixed and
  not checked.", options `fix, no further review` (the steps of
  `fix-then-finish`) and the one that stops the loop
  (`cap --decision finish`): `leave as a follow-up`, or "keep it" for a
  breach. Any other finding that is left asks nothing: it is fixed at
  the end.
- **An unverified round-2 check** → the same rule and the same options,
  no re-run. The question opens on "The verifier did not run in round 2,
  the last review of a factory task:". `next-round` first asks, in its
  `hint`, for the names of the fixes already committed: only what is not
  named is still to fix. A fix made after the last round, which its head
  tells, is named with `close-round --fixed-late`, in place of `--fixed`:
  by a session resumed before the end, or while another finding is still
  to fix.
- **Every accepted finding named as fixed** (`close-round --fixed`) once
  the reviews are over → no question, for nothing is left to choose:
  `fix-then-finish` with no `findings`, and `cap --decision fixed` ends
  the loop. The PR comment says that the last fixes were not reviewed.
- **Code committed after a round that left nothing to fix** → `done`:
  no round opens, CI judges it.
- `start-round` refuses a round 2 when round 1 accepted no `must-fix`,
  and any round 3; `cap --decision extend` is refused.
- **A review that the user asks for** (`--force-full`) is a full round, at
  any number: the short loop limits what the agents start. What follows it is
  what follows the last round, above.

### Rosters

`start-round` picks the roster from the round's mode and number and the
task's lane — the one the ledger recorded, else the issue's labels; it
fails when they cannot be read.

| Round | Roster | `bug-product` lane |
|---|---|---|
| full, round 1 | edge-case-hunter, correctness-hunter, fit-auditor, acceptance-auditor | edge-case-hunter, correctness-hunter, fit-auditor, regression-proof |
| full, round ≥ 2 | edge-case-hunter, correctness-hunter, acceptance-auditor | edge-case-hunter, correctness-hunter, regression-proof |
| delta | edge-case-hunter, correctness-hunter | edge-case-hunter, correctness-hunter |
| check | no reviewer | no reviewer |

The fit auditor answers for the principles in round 1, the correctness
hunter in every later round that has reviewers, and nobody in a `check`
round ("The principles").

In a delta round the edge-case hunter and the correctness hunter skip
agent text: a text change in such a round is read by no reviewer, and
is left to CI and the user.

The fit auditor runs in round 1 only: its findings are `should-fix` by
design, fixed in round 1 — a confirmed fit-auditor finding is
`should-fix` unless it meets the grid's `must-fix` row, as a breach of a
principle does. A heavy test alone is `nice-to-have`, with no verdict. What a later
round no longer reports, on the fix it reviews:

- a follow-up candidate — a rule the fix breaks, a duplicate or a
  leftover it adds, a simpler or cheaper form, an altitude question;
- the rare `must-fix` — a rule breach that also fails in normal use (a
  blocking call in the event loop, a cycle that overruns). It now rests
  on the correctness hunter (API use, the pitfalls of the project's
  stack) and the edge-case hunter, neither of which looks for rule
  breaches.

### The finding verifier grades

`sph-review-finding-verifier` (read-only, no shell; its prompt is
`SPHarness/scripts/agent_templates/sph-review-finding-verifier.md.j2`)
runs once per round, after the merge of the findings. It reads the files
`consolidate` wrote for it under `.sph/review/<prefix>-<N>/` — the round,
the consolidated findings, the round's diff, the
ledger, with what changed since each rejected finding was decided, and in a
full round that deletes files their old content
(`deleted.patch`) —, the reports of the round's reviewers, whose files its
prompt names, the code and the story, and returns one JSON
object: per finding a **verdict** (`CONFIRMED` / `PLAUSIBLE` /
`REFUTED`), a `reproduces_when`, the final severity **`graded`**,
`needs_user`, `settled`, `grave_if_true` and a **relation** to the ledger
(`NEW` / `DUPLICATE` / `REOPENS` / `FLIP-FLOP`); a `RESOLVED` /
`STILL-PRESENT` check of every `accepted` finding; and `dropped`, the
reviewer findings the merge left out (`add` refuses such a
round, and the helper merges once more). In a `check` round it runs alone: its checks are the round.

`graded` is final, in both directions, by the severity grid of its
prompt (`severity_grid` in `SPHarness/scripts/agent_templates/_macros.md.j2`):
a confirmed finding of the fit auditor is `should-fix` unless it meets
the grid's `must-fix` row, a heavy test that it reports stays
`nice-to-have`, and a pre-existing bug is at most
`should-fix`. `PLAUSIBLE` — consistent with the code, not provable by
reading it — caps a finding at `should-fix`; `grave_if_true` marks one
that would be `must-fix` if it were true, and the user is asked.

The verifier judges a reviewer's `[discuss]` tag, a proposal.
`needs_user` marks a choice that is still open and is the user's. A
pre-existing bug, an `Altitude:` finding and an added suppression are
always a question, and so is a breach of a principle; any other finding
is a question only in the cases of its prompt's step 4, and else a fix.
None is one again when it reports a fix that the user chose and that is
still missing, unless it brings a new question.
`settled` marks a fix that settles a choice: the loop lists it to the
user without asking, and the user may change it until the merge.

`add` enforces what follows from the grid: `must-fix` requires the
verdict `CONFIRMED`, and a finding without a verdict or without a
scenario is `nice-to-have` (the findings of the acceptance auditor, the
regression-proof reviewer and the fit auditor need no scenario, nor does
a breach of a principle). It refuses a `settled` finding without a
`note`, which gives the choice and the alternative set aside. The source,
the reported severity, the place and the title of a finding are read from
the consolidation, not from the verifier's answer, before these rules are
applied: a bad copy neither lifts one nor reaches the ledger.

- A breach of a principle (a title that starts with `Principle:`, after
  an optional `[discuss] `) always gets a verdict. `add` refuses a
  `CONFIRMED` one that is not `must-fix` with `needs_user: true`, a
  `PLAUSIBLE` one without `grave_if_true: true`, one with no verdict and
  one marked `settled`: each of them would miss the user. Only a breach
  that the user chose to fix, reported again while the verifier finds that fix
  missing, needs no flag. It refuses a
  breach related to a finding that is not about a principle, or repeating
  one that the user never answered, for the same reason: such a breach is
  `NEW`. A breach is merged only with another finding about the same
  breach.
- The **source of a merged entry** is the first of its reviewers, in
  roster order, whose findings need no scenario; when none is, the
  first in roster order. The verifier can then confirm the rule or the
  gap while refuting another reviewer's scenario, and `add` still
  accepts the entry above `nice-to-have`. A `Pre-existing:` finding is
  never merged with one that says the change introduced the bug: both
  go to the verifier.
- **An unverified round** — the verifier gave no usable answer, twice —
  is recorded with `add --fallback`: every finding keeps its reported
  severity, none is refuted, no accepted finding is checked. Triage then
  asks the user about its must-fix findings, and its should-fix ones in
  rounds 1 and 2; the rest gets the default of its severity. The
  findings accepted earlier stay unchecked: `next-round` asks for the
  names of those that are fixed, then raises them as a question, in a
  product loop once nothing else is left to fix, in a factory loop as
  "The factory loop" says.

### Triage buckets

`review_ledger.py triage` puts each open finding in the first bucket
that matches, and applies its default. "Round" is the round being
triaged, not the one that first reported the finding.

| # | Bucket | Content | Default |
|---|---|---|---|
| 1 | `Agreed` | a fix that the user chose, that the verifier finds still missing in this round and on which no new question came, whatever its severity, at any round | accepted — made again |
| 2 | `Discuss` | `needs_user`, and `must-fix`, or `should-fix` in round ≤ 2, or a question that the round lists in `asked_again` (below) | the user decides |
| 3 | `FLIP-FLOP` | undoes an earlier fix, or re-raises what the user rejected — and `must-fix`, or `should-fix` in round ≤ 2 | the user decides |
| 4 | `Unverified` | a finding of an unverified round — and `must-fix`, or `should-fix` in round ≤ 2 | the user decides |
| 5 | `Grave if true` | verdict `PLAUSIBLE` with `grave_if_true`, at any round | the user decides |
| 6 | `Dropped by verifier` | verdict `REFUTED` | rejected |
| 7 | `Late should-fix` | `should-fix` in round ≥ 3 | rejected — a follow-up candidate |
| 8 | `Blocking` | `must-fix`, or `should-fix` in round ≤ 2 | accepted — fixed |
| 9 | `Nice-to-have` | the rest | rejected |

The user is asked only about buckets 2 to 5, in one batch of closed
questions. `Discuss`, `FLIP-FLOP` and `Unverified` never hold a
`nice-to-have`, but for one that the round lists in `asked_again`
(below): it goes to
`Nice-to-have` and is rejected without asking at every round, a
question, a flip-flop or a re-raised rejection included; a re-raised
finding the user had left for a follow-up stays a follow-up candidate.
Such a default rejection keeps the user's decision: a later re-raise of
a finding the user rejected is still a re-raised rejection.
From round 3 on they hold only `must-fix` findings, with the same
exception: a `should-fix` goes to `Late should-fix` whatever else it is.

**Several reports on one finding** in the same round give one entry: the
gravest is kept, then the one that carries a question, first one that is grave
if true, whatever their order.
A question of the others that would have been asked alone is added to the
`note`, and the finding is asked.

**A choice of the user is not asked twice, nor forgotten.** A fix that
they chose and that did not land is made again, up to the cap of the
rounds, where they are asked; `next-round` gives the option that they
took with the finding, as its `decision`. A reviewer who reports the
finding again changes nothing to that, unless the verifier brings a new
question on it: it is asked, at every round. The old answer covers the
missing fix only: another defect, found once the fix landed, follows its
severity, and so does a fix that was accepted by default. It ends when the
user stops the loop with the finding unfixed. In a review that they ask for
later, the finding follows its severity, and the question that they had
answered is open again: they are asked it once more, as `Discuss` and
`Grave if true` say. One that was grave if true, and that is proven since,
keeps its verdict `CONFIRMED` and is asked as `Discuss`, at every round.

**The text of a question stays on its finding** (`question` in the ledger),
once a later note takes its place: the question that the user answered, or
the choice that a settled finding stated and that they changed. No later
answer replaces it, and a check that finds the fix does not remove it. It
goes when the finding is reported for another defect, once the fix landed. A
newer text on the same defect takes its place: a new question, asked or skipped
by default, or a choice settled since, once the user changes it. The mark
"grave if true" stays through it, for the fix is still a serious one.
`next-round` gives it with the option
chosen. The round's `asked_again` lists what is asked whatever its severity
and the round: a new question on a chosen fix still missing, a question added
from another report, and one that comes back on a finding proven since.

**What was settled without asking.** A `settled` finding that the
default accepts is fixed like any other, and is listed for the user, in
the `settled` of `triage` for its round, in that of `finish` for the
whole loop. It is information: the loop does not wait. The user may
change one of them until the merge, as often as they want, on a closed
loop too: `set` takes it as it takes an open finding, the agent makes the
change or undoes the fix and commits it, then runs `close-round`, whose
`--fixed` names the findings whose fix is committed, and `next-round`
says what follows. While a round is being reviewed, `set`
waits for its `add`. The agent's steps are in
[implement-cases.md](implement-cases.md), "Changing a settled finding".
The user may change their own decisions the same way, a "skip" or a
follow-up turned into a fix included, and give again a "fix" that a
default skipped since; `set` refuses only a rejected finding that they
never decided. A finding the user decided leaves
the list: a later default does not bring it back.
One left unfixed when the user stopped the loop is in the list of
`finish`; the agent says that it is not fixed. One that the default
skips (a `nice-to-have`, a `should-fix` from round 3 on) is never in it:
nothing was chosen for the user.

Three kinds of question have their own options — a breach of a
principle, a pre-existing bug, an altitude finding — which
`review_loop()` lists, with what the `bug-product` lane changes. For a
breach, "keep it" is listed first when the user already kept this
breach, and is recorded with `set --to rejected --by user`: the ledger
is the record, the story is not edited. A question of `next-round` that
offers to stop the loop follows the same rule: for a breach still to fix it
offers "keep it" in place of a follow-up, and `cap --decision finish`
records it as the user's. A stop at any other moment is refused until they
answered. "Follow-up" is recorded with
`set --to rejected --by user --followup`. A flip-flop or a re-raised
rejection recommends keeping the earlier decision: "follow-up" when the
user had left the finding for a follow-up, "skip" otherwise.

### The ledger

`docs/stories/<prefix>-<N>.review_ledger.json`, written only by
`SPHarness/scripts/review_ledger.py`. Findings get stable IDs (`F-<NNN>`) and a
state history: `open` → `accepted` / `rejected` (by `user`,
`orchestrator`, in a phase that it leads, `default-skip` or `verifier`); `accepted` → `resolved` (check) or back
to `open` (still present / reopened); `accepted` / `resolved` back to
`open` when the user changes a choice settled without asking, or any
other accepted fix — accepted by default or by them, refused or given
another option —, then from any of the three states when they change it
again (a `set` that repeats the latest decision word for word changes
nothing); `rejected` by the user → `open` when a reviewer challenges it
in changed code, or when the user takes it back, as they may any finding
that they decided and a default skipped since; `accepted` / `resolved`
(or `open`, when reopened in the same round) → `superseded` when a
FLIP-FLOP that undoes it is accepted, and back to that state when the
user then refuses the FLIP-FLOP. A stop of the loop that leaves an
accepted finding unfixed is in its history: the choice of its fix ends
there. Repeats of decided findings are
suppressed as duplicates.

A stop before any round is recorded as round 0: the ledger then holds the
stop and the follow-ups alone.

The round lifecycle is git: a committed ledger is a finished round; a
dirty ledger is an unfinished round — or, once the round is recorded,
decisions or follow-up records not yet committed, which `next-round`
sends back through `triage`.

### Follow-ups and the end of the loop

`followups` lists what the loop leaves behind: the late should-fix
findings, the findings accepted and left unfixed when the user stopped
the loop, those of an earlier round that no review checked included, the
findings the user left for a follow-up or had not answered when they stopped
the loop (`set --followup`,
`why: "user-follow-up"`), and the story's discovery lines (`D-<n>` under
`### Found during implementation`; a line that does not parse is listed
in `malformed`). A finding left for a follow-up stays a candidate when a
later round re-raises it and triage rejects it by default; a later
"skip" or "fix" from the user ends it. The agent recommends what to file, group or drop; the
user decides ([implement-cases.md](implement-cases.md), "Offering the
follow-ups", holds the agent's steps).

When the loop stops, an accepted finding counts as fixed only when the
agent said so, in every lane, the loop closed or not: it was named by
`close-round --fixed` (or `--fixed-late`), by `cap --decision finish
--fixed` at a stop, or by `cap --decision fixed --fixed` at the end of a
factory loop.
It is then neither left behind nor recorded as a principle knowingly
broken. A commit alone proves nothing: it says that code changed, not
which finding it fixes. The fixes that a next round checks — those of a
product loop, and of round 1 of a factory loop — nobody names: after a
round that checked nothing, `next-round` asks for the names in its
`hint`, before the question or the last fixes. The
name holds after such a round; a finding that a check finds still
present, or that the user changes again, is to be fixed, and named,
again.

Each candidate then gets one of two outcomes:

- **`filed`** — `followup --keys … --title … --kind …`, the body on
  stdin: the issue is created as a sub-issue of the task, blocked by it
  when an item builds on the task's unmerged change (every finding
  does), labelled with the kind given and the task's own target. An open
  issue an interrupted run already filed — same title, body opening with
  `Follow-up of <prefix>-<N>` — is adopted instead of duplicated. A failure
  records nothing, so the candidate is offered again.
- **`dropped`** — `followup --keys … --drop '<reason>'`. "Not yet" is a
  drop with that reason. A dropped candidate is not offered again, but
  for a finding that the user decides again: their last decision counts,
  so a follow-up asked for after all is offered. An issue filed stays.

`finish` refuses while a candidate has no outcome. It commits the
ledger, pushes, and posts **one PR comment** — a summary line, the filed
and dropped follow-ups, what no round read after the last one (the merge of
the base, texts, code of the task when the user stopped the loop or the one of
a factory task ended by itself, and the code committed after its last fixes;
or changes that git could not tell apart), the ledger table. A PR that already carries it
keeps one: `finish` updates it in place when it no longer says what the
ledger holds, after a new round or a decision that the user changed.

## Don't confuse the patterns

The plan reviewers and the code reviewers are **disjoint sets**. The
plan reviewers never see the PR; the code reviewers never see the plan
draft (the acceptance auditor, `sph-review-regression-proof`, the
correctness hunter and the fit auditor see the *final* story file, not
the draft). This separation prevents the plan reviewers from drifting into
implementation suggestions and the code reviewers from re-litigating
design.
