# Phase protocols

Each phase's contract: where it runs, what it takes, what it changes,
what it hands to the next phase. Every lane follows this file except
`bug-product`, whose differences are in
[lanes/bug-product.md](lanes/bug-product.md). How to launch a phase is in
[harness.md](harness.md); the pipeline's shape is in
[overview.md](overview.md).

A task runs in two sessions the pipeline starts: the planner's and the
implement agent's. Setup's hand-off is one question with a button; the
plan's has no question of its own: the alignment check is the go for the
implement session. After a setup, `SPHarness/scripts/setup_task.py` starts
the next phase's session itself; after a plan,
`SPHarness/scripts/next_step.py --launch` does. Either way it runs in the
background and starts working at once. A user who says not to start it yet
gets the command without `--launch` (with `--no-launch`, for a setup), which
starts nothing, and the `message` that says how to start it by hand. The
finish is not a session: the implement session runs it as a sub-agent ([harness.md](harness.md)).

The plan, the diagnosis and the two implementations can be led by another
session, the orchestrator: for an epic, the one that received `/sph-epic`
([lead-epic.md](lead-epic.md)). The contracts below hold, with the
differences that [led-phase.md](led-phase.md) gives. The main ones: what is
asked of the user is asked of the orchestrator, in text; the hand-off runs without `--launch`,
the phase ending on a report that names the next one, unless the user took
over the whole task; and a led implementation never runs the finish's
`close_session`: it ends on its report, which gives that command, and the
orchestrator runs it. What pays for a led phase and its reviewers is the
orchestrator's to say, by `--account` or the repository's mode
([leading-a-phase.md](leading-a-phase.md), "API mode and quota mode"); any other phase runs
on the Claude subscription.

---

## `setup-task` (`sph-setup-task`)

**Runs on**: the main checkout.
**Input**: free text, a plan file (`--plan <path>`), an existing issue
(`--issue N`), or `--auto` (the issue `what_next.py` picks).
**Does**: `/sph-setup-task` runs in the session that receives it, not as a
sub-agent, so that setup can ask. Before anything is created the agent
proposes the lane (from the request, or from the issue's labels) and a
short name of two or three words, in one question: "Set up as `<kind>` ·
`<target>`, sessions named "`<short name>`", and start the `<phase
word>` session?". The yes covers the setup and the launch; "Change
something" asks what to change, then goes on. Then
`python SPHarness/scripts/setup_task.py --short-name …` does the rest: files
the issue (`--new`, with the lane labels), checks its blockers, creates
and pushes the task's branch `<prefix>_<N>`, creates the worktree
`<prefix>_<N>/` in the worktrees directory of the project settings
(`<repo>-worktrees/` by default, see
[settings.md](settings.md)), fills its `SPHarness/` at the commit the
branch records when the harness is a submodule, and runs the project's
worktree step (`scripts/project/worktree.sh`,
[project-scripts.md](project-scripts.md)) in it, renders the agents, pins the next
phase and starts its session (not with `--no-worktree`, nor with
`--no-launch`, for a session that will lead the phase itself, nor with `--led`
on the API credits or with `epic_phases` at `"processes"`, where it gives the command that runs the phase:
[leading-a-phase.md](leading-a-phase.md)).
**Refuses** (exit 2, nothing created) project settings that cannot be
used, a worktrees directory inside the repository that git does not
ignore, or a directory the task's worktree cannot be created in: the
settings directory, or the parent of a worktree git already lists for
the task, which a re-run keeps (the settings directory is then not
checked). A tracked settings file that cannot give the prefix
(`project_prefix`) or the paths (`paths`) stops every setup, a
branch-only one (`--no-worktree`) included; a bad `worktrees_dir` or a broken local file
never stops a branch-only setup.
**Fails** (exit 1) when the project's worktree step exits non-zero, or
when the submodule `SPHarness/` cannot be filled (its origin does not
answer): nothing is pushed, the worktree is removed (its branch kept),
and the next setup creates it again and runs the step again. A worktree
already set up whose submodule is not filled is filled where it is, and kept
if that fails: its setup was killed, or its branch merged the change that
replaces the directory by the submodule. The caches of Python that the
directory left are removed first; with any other file there, the setup stops,
removes nothing, and names the first files and what to do. A worktree left
half-made (its branch follows none of origin's), or whose directory was deleted
by hand, is removed and built again; not when it holds uncommitted work, or when
one of its submodules, `SPHarness/` or the project's own, or a repository cloned
there by hand, holds commits or stashes that no branch of its origin has, which
git still keeps for a submodule without the directory: the setup then stops, removes nothing, and says what is there and how
to save it. It does the same for a deleted worktree of which git still keeps
something that no branch has: a commit made on no branch, the changes that a
rebase or a merge set apart, or what was staged, in it or in a submodule whose
files are gone, which the setup offers to save as a commit. One deleted in the middle
of a rebase or a bisect of the task's branch is rebuilt with the same checks. A
directory with a git of its own, which is not the one of a worktree that git lists
there, also stops the setup, whatever its branch: a repository cloned by hand, a
worktree copied or moved by hand that could not be relinked, another project's.
The setup removes nothing, and gives the command that removes it, not to be run on
another project's. On a worktree
that is there but on no branch, it stops too: it says how to finish or leave what is
in progress there, a rebase, a merge or a bisect for instance, or how to go back to the task's branch, and names
a commit that no branch has; in a rebase, it says instead that leaving it drops what
was committed there. The error of a setup that fails is
always the script's own, with its remedy, after what git wrote.
**A branch that origin already has**: the worktree of a successful setup
holds every commit of it. A branch that origin alone has is taken from there,
and one that is behind is moved forward, in a worktree already set up too,
with its submodules that are filled, `SPHarness/` or the project's own; the
message says so on a line `From origin:`. A local branch that origin has not, and
whose commits are all in the base, is what a finished task left: it starts again
from the base, and the same line says so. With `--no-worktree`, the branch starts
at the same places; a local one that holds a commit of its own is left as it is,
which a `Warning:` line says. A session resumed in a worktree that was moved
forward, or a phase run as a process there, is told the two commits ([led-phase.md](led-phase.md), "A phase resumed").
The setup stops (exit 1), at every
run and with no commit nor file lost, in three cases: the local branch and
origin's each have commits that the other has not, those of the base aside; a
worktree already set up is behind, and holds an uncommitted change of a
tracked file, or an untracked file that origin's commits would overwrite,
its submodules included; or one of its submodules cannot be downloaded, and
the worktree is put back as it was. The error says what to do; for a submodule
whose address changed, it gives the command that tells the worktree's copy. A
move that a killed setup left unfinished is finished by the next one, unless a
commit was made inside a submodule since: it stops, and names that commit. A git
repository committed by accident, which `.gitmodules` does not name, is no
submodule: nothing touches it.
**A closed issue** is set up all the same: the message says that it is closed, on
a `Warning:` line.
**Stops** (exit 3, nothing created) on an epic ([epics.md](epics.md)): the
agent asks nothing and prints the stop, which says to start one of its
tasks; on an open blocker or one closed as
"not planned", unless `--despite-blockers`; or when `--auto` finds
nothing to start. See [issue-links.md](issue-links.md). A blocker stop
gives its ways forward as `answers`, each with the command it runs (set
it up anyway, close the task, reopen a blocker and set it up, wait): the
agent asks them in one question and runs the one chosen, with no second
confirmation. A failed launch, and any failure a rerun can get past,
end on `Try again` / `Stop here`.
**Next phase**: from the lane — `diagnose-task` for `bug-product`,
`create-plan` for the other lanes.

The agent does not analyse the request: the user's text goes into the
issue as it is, and the planner studies it with the full context. It
commits nothing and never switches the main checkout's branch.

---

## `create-plan` (`sph-create-plan`)

**Runs on**: the worktree.
**Input**: the issue (from the task facts), and its parent's story; when
the parent is an epic, its issue and its documents as they are on the
remote ([epics.md](epics.md), "A task of an epic").
**Writes**: the story, `docs/stories/<prefix>-<N>.story.md` — written
as soon as the first discussion converges, rewritten on every change,
committed at FINALIZE; the review record,
`docs/stories/<prefix>-<N>.plan-review.md`, when a review or the
alignment check ran (findings, their state, the alignment answers),
through `plan_review.py`. May
write explanation pages under `.sph/explain/` (gitignored). On the user's
yes: follow-up issues, and an epic made from the task
([create-epic.md](create-epic.md), "A task that proves too large").
**Output**: a story with `Problem`, `Goal`, `Decisions`, `Contracts`,
`Design`, `Acceptance criteria` (each `AC-<n>` with a `Verified by:`;
in a product story, a criterion about a doc or an agent's prompt is a
named manual check),
`Task breakdown`, and `Notes for the implementer` when a review left
any. Each `docs/product/` doc the plan makes stale gets an acceptance
criterion to update it or a `Doc-OK: <doc> — <reason>` line. Each section
of a story, a diagnosis's too, has a target size, a guide and not a limit:
the planners' prompts give it.
**Next phase**: from the declared target — `implement-task` for
`target:product`, `implement-setup-task` for `target:factory`.

The planner drives a loop the user steers:

- **DISCUSS** (default) — read the issue and the code; ask intake
  questions only when something is missing (no identifiable code area,
  no definition of done, a design fork); discuss scope, risks and
  acceptance; write the story once it converges. Check the size when the
  plan's shape is known and whenever the scope grows; a task too large
  becomes an epic, or adds tasks to its epic, on the user's yes
  ([create-epic.md](create-epic.md), "A task that proves too large"). Stop and ask first
  when the task has an open blocker or unknown links.
- **REVIEW** (by itself, once the story is stable and no discussion is
  in progress; or on the user's "review") — the plan reviewers
  in parallel, the lane's roster, by one background command; see
  [adversarial-review.md](adversarial-review.md). A plan review is one
  round: after it, a correction is read by the correction check, the delta
  auditor alone ([adversarial-review.md](adversarial-review.md), "What the
  planner does with the findings"); a later round starts by itself when
  an edit changed the story since its last round, at "finalize", or on
  the user's request, with the delta auditor.
- **TRIAGE** — the planner accepts, rejects (with a reason) or defers
  each finding itself; only the `discuss` findings that change
  behaviour, scope or a contract go to the user, in one batch (the
  filter and the two rejection reasons:
  [adversarial-review.md](adversarial-review.md)), and every breach of a
  principle that no `Principle accepted:` line covers; `plan_review.py`
  writes the findings and their state in the review record, and says what
  comes next.
- **FINALIZE** (by itself, after a clean round; or on the user's
  "finalize") — first a round, by itself, when no round has read the
  story as it stands, unless the user says explicitly to finalize
  without a review, which the story's `Decisions` records; then the
  alignment check (closed questions: the principle first, then the
  durable decisions and what the plan does in concrete cases; every
  question opens with `Last check before the implementation` and its number,
  and marks the story's option `(plan's choice)`, with no recommended
  label); if critical findings are open, the planner asks whether to
  proceed; commit and push the story; start the implement session
  without asking — but for a plan started by hand that made its task
  part of an epic, which hands off without starting it: the session that
  leads the epic does ([create-epic.md](create-epic.md), "A task that proves too
  large"). When the target is not declared,
  the planner asks it, and sets the label.

Every message ends with a state line, information only; a turn that
waits for the user ends on a question ([rules.md](rules.md), "Asking
the user").

The planner writes no code. Its edit scope is the story and
`.sph/explain/`. `plan_review.py` writes the review record, and the
reviewers' prompts in `prompts/` of the task's review folder,
`.sph/review/<prefix>-<N>/`; `create-plan` writes one there itself, that of
the cut auditor ([create-epic.md](create-epic.md), "A task that proves too large").

---

## `implement-task` / `implement-setup-task` (`sph-implement-task`, `sph-implement-setup-task`)

**Runs on**: the worktree.
**Input**: the story.
**Edit scope**: `implement-task` — the product's paths, the story and
explanation pages under `.sph/explain/`;
`implement-setup-task` — the factory's paths, which hold `.sph/`, and
`docs/`, the story included. The paths are the setting `paths` and the harness's own places
([settings.md](settings.md)). The
review ledger is written only by `review_ledger.py`.
**Output**: a PR (summary, the `Fixes #` line and the story link — no
evidence: [rules.md](rules.md) "Pull requests"), reviewed and fixed,
its follow-ups offered, and one PR comment summarising the review.
**Next phase**: none — the finish runs inside this session.

Before it starts, the agent reads the project's principles
(`docs/product/principles.md`). When the story, the code it is about to
write or a review fix goes against one that no `Principle accepted:` line
of the story covers, it stops and asks; on a yes it writes that line, in
the commit of the code concerned ([rules.md](rules.md), "Sources of
truth").

1. Read the story. When the branch already has an open PR, go straight
   to the review loop (step 5): it resumes from the ledger.
2. Task by task, tests first, every change proven by them. Record
   discoveries in the story ([issue-links.md](issue-links.md)). Write in its `Progress notes` one
   line for each approach abandoned and each departure from the plan: what,
   and why. When the gate reports a stale
   `docs/product/` doc the plan did not foresee, update the doc or add a
   `Doc-OK` line to the story. A story that
   turns out to hold several releases is not cut here: what is left
   becomes discoveries.
3. `python SPHarness/scripts/verify.py --commit` until green (see
   [rules.md](rules.md) "The quality gate").
4. Commit, push, open the PR with `SPHarness/scripts/create_pr.py`, without
   asking.
5. The review loop: `review_ledger.py next-round`, its action, then the
   `next` of each answer, as [adversarial-review.md](adversarial-review.md) "The
   code-review loop" describes; a round is one background command — for a factory task, round 1 and at
   most a `check` round on its must-fix fixes ([adversarial-review.md](adversarial-review.md), "The factory loop"). From
   round 3 on, reviewers read only a serious or a large fix, or a conflict solved by hand; the user stops the review, or asks for a full round, at
   any moment, in every lane ([adversarial-review.md](adversarial-review.md), "Stop rule"). The agent conducts: it never reviews the
   code or judges a finding itself; the reviewers report, the finding
   verifier grades, the script decides, the user settles what is theirs.
   The user is asked only a choice that is still open and theirs; what the
   review settles without them is listed, and they may change it until the
   merge ([adversarial-review.md](adversarial-review.md), "The finding
   verifier grades"). The loop ends with the follow-up offer and
   `review_ledger.py finish`.
6. Ask "Finish the task? It merges the PR as soon as CI is green." On
   yes, spawn the `sph-finish-task` sub-agent; it returns the JSON of
   `finish_task.py`'s last run. On `done` print the report and, when
   `close_session` is set, run it: the session closes; on `blocked` fix
   what blocks here and ask again; on `question` ask it and spawn the
   sub-agent again with the chosen `run` command; on `error`, and on an
   answer with no JSON, `Try again` / `Stop here`.

---

## `finish-task` (`sph-finish-task`)

**Runs on**: the worktree, which it removes — as a sub-agent of the
implement session (or of a diagnosis that leaves the bug without a fix),
or by hand with `/sph-finish-task`.
**Input**: the task's PR, if any. One of a fork is the task's only when the fork
is the user's, the owner of `origin`: anyone may give a branch the task's name.
A branch may go on from the merge of its own PR: a setup started it again from
the base, the issue being reopened, or the user brought it there by hand. The
finish looks at the issue, and says which case it took: closed, the PR is the
task's; open, it is the earlier work's, and the task has no PR until a new one.
It asks when the PR was merged into another branch than the repository's default
one, where GitHub leaves the issue open.
**Does**: a script owns the sequence. With an open PR it waits for CI,
checks that the PR is ready (every CI run of its head ended well, every check
green or skipped, not a draft,
no conflict, nothing in the worktree that is not in the PR), merges the
head it validated and waits until GitHub says that the PR is merged. Then comes the
clean-up, which after a merge starts with the issue: its `base:` label is set to the
PR's base, and it is closed when that base is not the repository's default branch,
where GitHub leaves it open. The finish then updates the main checkout, its submodule `SPHarness/`
included ("When the harness is a submodule", below), re-renders its agents and
runs the project's after-merge step there; last, it deletes the remote branch,
removes the worktree and deletes the local branch. Without a PR, it only cleans up,
and keeps the local branch. With a PR closed unmerged, it does the same once the user
has said yes to a question, or at once with `--cleanup-closed-pr`. On a base with a merge queue,
GitHub only queues the PR: the finish answers `waiting`, as for CI, and cleans
nothing before the merge; a PR that leaves the queue unmerged is `blocked`, and
the next run asks for the merge again. The removals run in this order: the remote branch is deleted; the
sessions the pipeline started for the task, but the one it runs in, are
removed; the conversations of the worktree are marked archived, which the
desktop app then no longer lists; the worktree is removed (or kept,
`--keep-worktree`); after a merge, the local branch is deleted when the merged PR
holds all of it, else kept, and the report says so; the sessions' record is deleted; then the sweep. A run that ends `done`, with the
worktree removed and nothing to act on in its report, has a
`close_session`, the command that removes that last session: the session
that holds the user runs it, without asking. When the worktree cannot be
removed the run ends `error` with the record kept: the rerun removes no
session twice and still finds its own. The sweep removes the sessions
whose worktree is gone, this task's started by hand included, and a
session an earlier finish left open (see [sessions.md](sessions.md) "The
record, and the sessions' end").
**Output**: what was merged and removed; after a merge, the issues it
unblocked with the command to start one, and a reminder to release when
production code changed.
**Next phase**: none. `release` is a separate decision, from the main
checkout.

The user's yes to "Finish the task?", their later request to finish it,
or starting `finish-task` by hand, is the authorization to merge: the
agent does not ask again when CI is green. It stops and asks when CI is red, the PR
cannot merge, the worktree holds local work, the branch on GitHub holds
commits that would be lost (below), or GitHub cannot be read;
it merges past a check only on the user's explicit words. Run as its own
session, it asks through the question tool, the script's `answers` as
the options, and runs the one chosen; `blocked` and `error` end on
`Try again` / `Stop here`. As a sub-agent it never asks: it returns the
JSON to the session that holds the user.

**Before it reads or waits for the checks**, the finish compares the PR's base
with the task's: the `base:` label of its issue, read from GitHub at each run,
else the setting ([settings.md](settings.md), "`base_branch`"). A base changed on
GitHub, by hand or because its branch was deleted, starts no check again: the green
ones of the old base stay on the last commit. Such a PR is `blocked`, at every
reading of the wait, and so is one whose issue has two `base:` labels or an unusable
one. "Merge anyway" was said of checks: it does not get past either. The message
names both bases and the ways out ([implement-cases.md](implement-cases.md),
"A finish that is blocked or asks"). A PR already merged or closed is not compared.

**Before the branch on GitHub is deleted**, the finish looks for commits
that would go with it, such as a push from another computer. A commit that
another branch there holds, or the PR, which GitHub keeps, is not one. It asks,
with how many there are and the first ones by name:

- after a merge, about every commit of that branch that is not in the PR; the
  question says which of them the worktree does not have, the ones that a yes
  loses. "No, keep the worktree" (`--keep-worktree`) then keeps the branch on
  GitHub too; with no such commit, that branch is deleted all the same;
- with no PR, or a closed one, about those that the worktree does not have: the
  local branch, which is kept, holds the others.

The yes (`--delete-pushed <commit>`) covers the commits that the question
showed, and not the worktree's local work, whose yes is its own
(`--discard-local-work`). One more commit pushed since is asked about again,
and one pushed while the finish runs stops it: the branch is deleted only at the
commit that was read.

**When the harness is a submodule** (`SPHarness/scripts/harness_submodule.py`):

- The worktree's local work holds also the commits inside `SPHarness/`,
  stashes included, that are on no branch of its origin, and such a
  commit that the PR records. They block the merge, "merge anyway"
  included, and the removal asks first. Push them to a branch of the
  harness's origin, or move `SPHarness/` to a commit that is on one. A
  commit that the PR's base already records never counts: what the task
  did not bring does not block it. An empty `SPHarness/` cannot tell where
  the commit that the PR brings is: it blocks too, and the advice is the
  command that fills it.
- After the merge, the main checkout's `SPHarness/` is brought to the
  recorded commit, before the render. It is left as it is, with a
  `Warning:` line, when it holds work: files not committed, or commits on
  no branch of its origin that the project never recorded. Save the work first, then run
  `git submodule update --init SPHarness`, which takes an unpublished
  commit out of sight. The finish goes on either way.
- When the merge replaces the directory by the submodule
  ([install.md](install.md), "Replace the directory by the submodule"), what
  Python alone wrote in the main checkout's `SPHarness/` is removed, then it
  is filled. With any other file there, nothing is removed, and the
  `Warning:` line names the first files and what to do.
- A submodule that holds no script after the merge, for that reason or
  because git could not finish the download, has nothing to start: the same
  `Warning:` line says that the agents were not rendered and that the
  project's after-merge step did not run, with the command of the render. A
  download that stopped before any file was written is finished by the next
  finish or release.
- A merge of the base moves the recorded commit, not the files: the
  advice on a conflict, and on a worktree left so, names that command.

---

## `release` (`sph-release`)

**Runs on**: the main checkout, independent of any task.
**Does**: `python SPHarness/scripts/release.py --dry-run` prints the tag
(`vYYYY.MM.DD.N`) and the `HEAD` it would release, and, when the project
has the brick `scripts/project/release_dry_run.sh`, what its release step
will do, in the project's words (`release_step`); when that brick says
the step would refuse, or fails, the dry run is refused and no release is
offered. After the user
approves, `python SPHarness/scripts/release.py --tag <tag> --head <sha>` runs
the project's release step (`scripts/project/release.sh`), which writes
the project's version, commits what it changed, and pushes the base and the
tag together. It refuses if the pull moved `HEAD`, and compares the base
again, here and on origin, once the step has run: when it moved meanwhile,
nothing is released, and what the step wrote is set aside in the stash. The script refuses a branch other than the project's
base (`base_branch`), a dirty tree, and local commits `origin` does not
have. When the harness is a submodule, its files are brought to the
pulled commit, as after a merge; left as they are for their work, they
make the tree dirty. One that could not be filled does not: the release goes
on, with a warning on stderr, and the agents are not rendered. Settings that cannot give the base (exit 2) and a project with no
release step (exit 1) stop it before the pull. See
[project-scripts.md](project-scripts.md).
Then `python SPHarness/scripts/release.py --wait <tag>` waits for the runs that
the tag started on GitHub, whatever the project names its workflow, and says
what became of the publication; it changes nothing.
**Output**: the tag, what was checked on origin, and what became of the
publication, in one final answer. What the tag starts (a release workflow,
say) is the project's.
**Next phase**: none.

Always dry-run first, and release only what the user approved: the
agent asks "Proceed with this release?" through the question tool, and
the option that names the tag is the approval. A failed dry run ends on
`Try again` / `Stop here`; a release that fails after its dry run is
reported and never rerun by the agent. The agent waits for the real
run up to an hour, a foreground command with that time limit (the
release step may run long; the settings the harness writes raise
Claude Code's ceiling to match, [install.md](install.md)). A run stopped
by it is never rerun: `release.py --state <tag>` reads what it left without
changing anything. No tag on origin: a failed release, reported with that
state. The tag on origin: it was sent, and the wait says what became of it.

A release that origin took is not a failed one: what could not be read back is
"sent, not verified", and after a push that ended on an error, origin is asked
whether the tag is there. When origin cannot be asked then, the error stands; its
state, read just after, may show the tag at the commit that was pushed: it was
sent, and the wait goes on; or that this is not known. The wait is a command of its own, because the
release step may already take most of the hour. It ends once every run of the
tag has, or gives up: after 2 minutes with no run, or with no answer of
GitHub, and after 50 minutes. Then it reads the project's workflow files in the
tagged commit, to say which ones should have started and have no run: a failure
to look at, even beside another one that passed. When no run was seen and none
starts on a tag, nothing was expected. Whatever it
finds, nothing is rerun, pushed or tagged again. When the base moved since the approved dry
run, before or during the release step, nothing is released: the agent gives
the user the `error` and the `detail`, then goes back to the dry run, shown
again, and asked again. `/sph-release`
runs in the main session (not a sub-agent), because the push needs the
user's approval in the session that does it.

## `update-harness` (`sph-update-harness`)

**Started by**: `/sph-update-harness [release-vYYYY.MM.DD.N]`, run in the
session that receives it, on the main checkout. It runs
`python SPHarness/scripts/update_harness.py start` and asks no question
before it: typing the command is the yes to the setup. `start` checks the
version first, read-only: the project's base already at that version
(`current`), a tag that is not a published version (`unknown`), a
harness of plain files (`not-submodule`, with the way to replace the
directory by the submodule) or a run outside the main checkout
(`wrong-place`) set nothing up. A version older than the one the base
records is a rollback: `start` answers `rollback`, the session asks on a
card, naming the two versions, whether to roll back, and on yes runs
`start --rollback`. A move still open — an open issue labelled
`kind:feature` and `target:factory` whose body holds the line
`Harness version:` outside a code fence — answers `open-move`: the session asks on a card
whether to pick it up (its session started again, or its setup run again
when it has no worktree) or to abandon it and start this one (its PR
closed unmerged, its worktree removed with its local work, its issue
closed as not planned). When the finish of the abandoned move asks about
commits that only its branch on GitHub holds, `start` ends `error` with that
question in its JSON: the same session asks it, runs the answer, then the same
`start` again. On a no, the move stays open, its PR already closed.
Otherwise `start` sets a task up as setup does,
with no question: lane `feature` × `factory`, short name
`harness <YYYY.MM.DD.N>`, its issue titled `Move the harness to
<version>` (`Roll the harness back to <version>`), its body holding the
line `Harness version: release-vYYYY.MM.DD.N`; and it starts this
phase's session in the worktree.
**Runs in**: the task's worktree. Started elsewhere, the agent says that a
move starts with the command, and stops.
**Which version runs what.** The newer of the two leads the move: the
version in place in the main checkout, or the one asked for. The project
is where the harness is the older one, so a defect fixed in the move
serves the very move that brings the fix, and a version can add a step to
its own move. The main checkout's `update_harness.py` is the only script
called. At each call it finds the version asked for and, when that one is
the newer, passes the call on to the script of that version: extracted
from the commit that the harness's origin publishes, never read from the
files of a checkout, which an agent could have edited, in a temporary
directory that the call removes. So the rest of this section is what the
version that leads does.

- *A rollback* is led by the version in place: the older one may have a
  defect that was fixed since, or lack this command.
- *The task is set up*, and the worktree of a move abandoned for a new one
  or by the hand-off removed, by the `setup_task.py` and the
  `finish_task.py` of the version in place, whichever leads. The version
  asked for could refuse a project that lacks what its own upgrade notes
  ask for, before the user reads them. `/sph-finish-task`, typed in the
  worktree, runs that worktree's own script, as in every task: the version
  moved to's, once `move` has run.
- *A failure to pass the call on* (the origin or GitHub does not answer,
  the version cannot be extracted, or it needs a newer Python than the
  running one or than the one of the harness's environment) is an error,
  and nothing is filed, set up or changed. The version in place never leads
  instead.
- *A version that predates this* leads its own next move, the old way. When
  that move is picked up after its step 1, its agent takes the steps from
  the worktree's script, which is the new version's by then.

What each version keeps for the older ones that call it is in the
docstring of `SPHarness/scripts/update_harness.py`.

**Does**: nothing of the project's own; the work is mechanical. The prompt
of the agent is short: it runs `update_harness.py steps`, which prints the
steps of the version that leads, and follows them; it runs it again when
they are no longer in view. Each verb is run through the main checkout's
script, since `move` changes the worktree's:

1. `move` checks the version out in `SPHarness/` and stages it, and
   lists its new [upgrade notes](upgrade-notes.md): the sections of the
   new version's page whose title the old one lacks, the old one being
   the commit that `origin/<base>` records. With notes, the agent shows
   them and asks: file an issue and abandon this move, go on (the project
   needs nothing for them), or stop.
2. `sync` runs, on the published files alone, the rebuild of the
   harness's environment and the two install commands
   ([install.md](install.md), "Why no right for these two commands");
   then the pre-commit run checks the project. A version moved to that
   has no right for `update_harness.py` (a rollback below this command)
   takes it out of `.claude/settings.json`: `sync` writes it in the
   worktree's `.claude/settings.local.json`, which git ignores, so that a
   new `sync` or the hand-off asks no question. No agent is rendered in
   the worktree: the version moved to may predate this phase, and its
   render would remove the move's own agent. A failed step or a red run: the agent shows what failed and
   asks: try again (a cause that passes, such as a lock given up), file
   an issue and abandon this move, or stop. A refused `sync` or a
   `missing:` line, which a new run cannot change, offers the last two
   only.
3. A commit, then `create_pr.py` with the summary that `sync` wrote: the
   two versions, the change of `.claude/settings.json` (each right added
   and removed, each other key changed), the notes the user went on past,
   and the files changed outside `SPHarness/`. The PR has no story link:
   the task has no story.
4. The agent prints that summary, the change of rights first, and asks
   "Finish the task?", then runs the finish as the implement agents do.
   A finish that answers `blocked` (a red CI, say) is shown and asked on
   the failure card; the agent fixes nothing itself.

**The hand-off.** "File an issue and abandon this move" runs
`update_harness.py handoff`: a sub-issue of the move's issue, labelled
`kind:feature` and `target:factory`, titled `Move the harness to
<version> and adapt` (`Roll the harness back to <version> and adapt`),
its body the notes or the failed step's output (given on the standard
input, so the agent writes no file; its start cut past what GitHub
takes), the version and the way
to make the move by hand; the move's PR closed when there is one, and the
move's issue closed as not planned, with a comment that names the new
one. A new run after a partial failure files nothing twice. Then the
finish removes the worktree and the remote branch, the staged move with
them. The new issue goes through the normal pipeline
(`/sph-setup-task --issue <N>`); its body holds no `Harness version:`
line, so it is no open move.
**A stop** ("Stop here", at any card) keeps the task as it stands: its
issue, its branch, its worktree, nothing committed. Starting the session
again picks it up (`move` then changes nothing, and the steps run again);
`/sph-finish-task` abandons it. A session started again once the PR is
open goes straight to step 4, with the summary the PR holds. The
hand-off that starts it renders its agent with the launching harness's
templates when the worktree's version has none for this phase.
**Output**: a merged PR that moves the project's harness, or an issue of
the project that holds the work the move needs.
**Next phase**: the finish, as a sub-agent.
