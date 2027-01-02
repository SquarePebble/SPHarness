# Phase protocols

Each phase's contract: where it runs, what it takes, what it changes,
what it hands to the next phase. Every lane follows this file except
`bug-product`, whose differences are in
[lanes/bug-product.md](lanes/bug-product.md). How to launch a phase is in
[harness.md](harness.md); the pipeline's shape, and the two sessions in which
a task runs, are in [overview.md](overview.md).

When another session leads a plan, a diagnosis or an implementation, the
contracts below hold with the differences of [led-phase.md](led-phase.md).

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
`SPHarness/sph SPHarness/scripts/setup_task.py --short-name …` does the rest: files
the issue (`--new`, with the lane labels), checks its blockers, creates
and pushes the task's branch `<prefix>_<N>`, creates the worktree
`<prefix>_<N>/` in the worktrees directory of the project settings
(`<repo>-worktrees/` by default, see
[settings.md](settings.md)), fills its `SPHarness/` at the commit the
branch records when the harness is a submodule, and runs the project's
worktree step (`scripts/project/worktree.sh`,
[project-scripts.md](project-scripts.md)) in it, renders the agents, pins the next
phase and starts its session (not with `--no-worktree`, nor with
`--no-launch`, for a user who does not want the session started yet or a session
that will lead the phase itself, nor with `--led`
on the API credits or with `epic_phases` at `"processes"`, where it gives the command that runs the phase:
[leading-a-phase.md](leading-a-phase.md)).
**Refuses** (exit 2, nothing created) project settings that it cannot use
([settings.md](settings.md), "The two files") and a worktrees directory that it
cannot use ([settings.md](settings.md), "`worktrees_dir`").
**Refuses too** (exit 1, nothing created, no issue read or filed), but with `--no-worktree`, when the
`claude` command is missing or not logged in, whatever pays for the phase and whoever starts its session: the reviews of
every phase run it. `detail` is the command to type ([install.md](install.md), "What a machine needs"). An answer
of `claude` that cannot be read stops nothing.
**Fails** (exit 1) when the project's worktree step exits non-zero, or
when the submodule `SPHarness/` cannot be filled (its origin does not
answer): nothing is pushed, the worktree is removed with whatever the step left
in it (its branch kept), and the next setup creates it again and runs the step
again. A worktree
already set up whose submodule is not filled is filled where it is, and kept
if that fails: its setup was killed, or its branch merged the change that
replaces the directory by the submodule ([install.md](install.md), "Replace the
directory by the submodule"). A worktree left
half-made (its branch follows none of origin's), or whose directory was deleted
by hand, is removed and built again; not when it holds uncommitted work, or when
one of its submodules, `SPHarness/` or the project's own, or a repository cloned
there by hand, holds commits or stashes that no branch of its origin has, which
git still keeps for a submodule without the directory: the setup then stops, removes nothing, and says what is there and how
to save it or drop it. It does the same for a deleted worktree of which git still keeps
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
**A worktree deleted or moved by hand** (`rm -rf` with no `git worktree prune`,
`mv`) is still listed by git. A deleted one is rebuilt, but for the stops above:
the setup removes its registration (`git worktree remove --force`, for the
task's branch only) and builds it in the directory the settings give now; the
local branch and its unpushed commits are kept. A directory
recreated since without its `.git` is removed first when it holds only
`.DS_Store` and caches (`__pycache__`, `.pytest_cache`, `.mypy_cache`,
`.ruff_cache`, `.tox`); holding anything else (a `.envrc` included), it
stops the setup, which names the files to move out. An unreadable one
stops it on its permissions. One moved into the directory the settings give is
relinked (`git worktree repair`), not rebuilt, when it is on the task's branch, or
in a rebase or a bisect of it; else it is a directory with a git of its own, above.
When git cannot manage it there, because the harness is a submodule, or because
its paths are relative and it is not on that branch, the setup stops before it
changes anything, and names the place to move it back to. A
**locked** worktree is never removed: the setup stops and says how to
get out — mount its volume and re-run, or `git worktree unlock <path>`
and re-run, which then drops it and rebuilds it.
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
**Next phase**: the first one of the task's lane ([overview.md](overview.md),
"The phases of each lane"), or the one that `--next-cmd` names. A plan or an
implementation phase of another lane is refused (exit 1, `not a phase of the lane`), before `--new`
files the issue and before anything is created: the labels declare the lane, so
changing the phase is changing them. The phases of no lane, such as
`update-harness`, are never refused.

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
**Next phase**: the implementation phase of the task's lane, which follows from
its declared target ([overview.md](overview.md), "The phases of each lane").

The planner drives a loop the user steers:

- **DISCUSS** (default) — read the issue and the code; ask intake
  questions only when something is missing (no identifiable code area,
  no definition of done, a design fork); discuss scope, risks and
  acceptance; write the story once it converges. Check the size when the
  plan's shape is known and whenever the scope grows; a task too large
  becomes an epic, or adds tasks to its epic, on the user's yes
  ([create-epic.md](create-epic.md), "A task that proves too large"). A plan
  that comes to change `docs/product/principles.md` goes through the interview
  on the principles, whole when they are the subject of the task (set up by
  `/sph-principles`), short otherwise: its story then holds the agreed text word
  for word and an `Impact list`, and the review opens once the user said yes
  to the text ([principles-interview.md](principles-interview.md)). Stop and ask first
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
  alignment check, closed questions on the approach, on the durable decisions
  and on what the plan does in concrete cases
  ([adversarial-review.md](adversarial-review.md), "The alignment check"); if critical findings are open, the planner asks whether to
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
explanation pages under `.sph/explain/`, and the passages that the story names
after `Agreed outside the product:`
([principles-interview.md](principles-interview.md), "Where each caller keeps it");
`implement-setup-task` — the factory's paths, which hold `.sph/`, and
`docs/`, the story included. The paths are the setting `paths` and the harness's own places
([settings.md](settings.md)). The
review ledger is written only by `review_ledger.py`.
**Output**: a PR (summary, the `Fixes #` line and the story link — no
evidence: [rules.md](rules.md) "Pull requests"), reviewed and fixed,
its follow-ups offered, and one PR comment summarising the review.
**Next phase**: none — the finish runs inside this session.

Before it starts, the agent reads the project's principles; it asks before it
goes against one ([rules.md](rules.md), "Sources of truth").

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
3. `SPHarness/sph SPHarness/scripts/verify.py --commit` until green (see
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
6. Ask "Finish the task? It brings the branch up to its base if that
   moved, runs the local gate if this content has not passed it (up to an hour),
   and merges the PR as soon as CI is green." On
   yes, spawn the `sph-finish-task` sub-agent, and act on what it returns
   ("`finish-task`", below).

---

## `finish-task` (`sph-finish-task`)

**Runs on**: the worktree, which it removes — as a sub-agent of the
implement session, or by hand with `/sph-finish-task`. The finish of a led task is a
sub-agent of the session that leads it, started from the main checkout: it runs where
the user said yes ([lead-epic.md](lead-epic.md), "Before a merge"). It only merges: what
abandons a task is "Abandoning a task", below.
**Input**: the task's PR. One of a fork is the task's only when the fork
is the user's, the owner of `origin`: anyone may give a branch the task's name.
A branch may go on from the merge of its own PR: a setup started it again from
the base, the issue being reopened, or the user brought it there by hand. The
finish looks at the issue, and says which case it took: closed, the PR is the
task's; open, or closed as not planned, it is the earlier work's, and the task has
no PR until a new one.
It asks when the PR was merged into another branch than the repository's default
one, where GitHub leaves the issue open.
**Does**: a script owns the sequence. With no PR, or a PR closed unmerged, it
answers `blocked`, changes nothing and names `/sph-abandon-task`. With an open PR it makes sure that
the local gate passed what will land ("Before it waits for CI", below), waits for CI,
checks that the PR is ready (every CI run of its head ended well, every check
green or skipped, not a draft,
no conflict, nothing in the worktree that is not in the PR), merges the
head it validated and waits until GitHub says that the PR is merged. Then comes the
clean-up, which starts with the issue: its `base:` label is set to the
PR's base, and it is closed when that base is not the repository's default branch,
where GitHub leaves it open. The finish then updates the main checkout, its submodule `SPHarness/`
included ("When the harness is a submodule", below), re-renders its agents and
runs the project's after-merge step there. The removals come last, in this
order: the remote branch; the task's sessions, but the one it runs in; the
worktree, its conversations marked archived first (`--keep-worktree` keeps it);
the local branch when the merged PR holds all of it, else kept,
and the report says so; the sessions' record. What becomes of the sessions, that
last one included, is in [sessions.md](sessions.md), "The record, and the
sessions' end". On a base with a merge queue,
GitHub only queues the PR: the finish answers `waiting`, as for CI, and cleans
nothing before the merge; a PR that leaves the queue unmerged is `blocked`, and
the next run asks for the merge again.
**Output**: what the finish brought from the base, what slipped in, and what
the local gate gave each time; what was merged and removed; the issues that the merge
unblocked with the command to start one, and a reminder to release when
production code changed.
**Next phase**: none. `release` is a separate decision, from the main
checkout.

The user's yes to "Finish the task?", their later request to finish it,
or starting `finish-task` by hand, is the authorization to merge: the
agent does not ask again when CI is green. It stops and asks when CI or the local gate is red, the PR
cannot merge, the worktree holds local work, the branch on GitHub holds
commits that would be lost (below), or GitHub cannot be read;
it merges past a check, or past the local gate, only on the user's explicit words. Run as its own
session, it asks through the question tool, the script's `answers` as
the options, and runs the one chosen; `blocked` and `error` end on
`Try again` / `Stop here`. As a sub-agent it never asks: it returns the
JSON to the session that holds the user, which prints the report and closes itself, fixes
what blocks, asks the question ([implement-cases.md](implement-cases.md), "A
finish that is blocked or asks"), or ends on `Try again` / `Stop here`.

**Before it reads or waits for the checks**, the finish compares the PR's base
with the task's: the `base:` label of its issue, read from GitHub at each run,
else the setting ([settings.md](settings.md), "`base_branch`"). A base changed on
GitHub, by hand or because its branch was deleted, starts no check again: the green
ones of the old base stay on the last commit. Such a PR is `blocked`, at every
reading of the wait, and so is one whose issue has two `base:` labels or an unusable
one. "Merge anyway" was said of checks: it does not get past either. The message
names both bases and the ways out ([implement-cases.md](implement-cases.md),
"A finish that is blocked or asks"). A PR already merged or closed is not compared.

**Before it waits for CI**, the finish makes sure that the local gate, the
pre-commit run, passed what will land. It does so for an open PR that nothing
blocks and whose checks have not failed:

1. It fetches the base. When something arrived there since the branch last held
   it, it merges the base into the branch, by a real merge commit: a rebase would
   rewrite what the review read. Neutral paths alone — the stories, the epics'
   documents, the list `neutral` of the setting `paths`
   ([settings.md](settings.md)) — call for nothing. A conflict is `blocked`, and
   the worktree is left as it was. The merge asks nothing of the review: nothing in
   it was solved by hand.
2. It runs the gate in the worktree, unless this content has passed it already: a
   green pre-commit run leaves a record ([quality-gate.md](quality-gate.md),
   "The record of what passed"). So a finish right after the implementation, on a
   base that did not move, runs nothing.
3. It pushes the merge, and CI runs on it. A merge that is not pushed is undone:
   the gate is red (`blocked`), it could not run (`error`), or the run was stopped.
   One that a killed run left is undone by the next run, before anything else; a
   commit made on top of it is never dropped, and blocks as local work. When the
   gate changed a file that the merge brought, git cannot undo it without losing
   that change: the message names the file, to commit or drop. A merge whose push
   was cut counts as pushed when GitHub has it.
4. Once CI is green, it reads the base and the branch again. When one moved, it
   starts over, as often as that happens: each time is a new content. The report
   says how many times. The user may stop, or say "merge anyway".

A commit may still reach the base between that last reading and the merge. The
finish compares what landed with what the gate passed; when they differ, the
report opens on the commits that slipped in, and the gate runs on the base, in the
main checkout, once updated. A red run there, or one that could not be made, is a
`Warning:` line with its command: the session stays open, and the clean-up goes on.
It is not made when the main checkout is on another branch, nor when it holds files
that are not committed, which the gate would check too.
There is no lock between a finish and a release: each sees that the base moved.
Two finishes never run in one worktree: the second one stops at once.
A PR merged by hand on GitHub is cleaned up with no such check.

"Merge anyway" goes past the local gate too, before the merge and after it, and
past the merge of the base: the PR is merged as it is, and the report says so.

**Before the branch on GitHub is deleted**, the finish looks for commits
that would go with it, such as a push from another computer. A commit that
another branch there holds, or the PR, which GitHub keeps, is not one. It asks
about every commit of that branch that is not in the PR, with how many there are
and the first ones by name; the question says which of them the worktree does not
have, the ones that a yes loses. "No, keep the worktree" (`--keep-worktree`) then
keeps the branch on GitHub too; with no such commit, that branch is deleted all
the same.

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
- When the merge replaces the directory by the submodule, what becomes of the
  files left in the main checkout's is in [install.md](install.md), "Replace the
  directory by the submodule".
- A submodule that holds no script after the merge, because of such files or
  because git could not finish the download, has nothing to start: a
  `Warning:` line says that the agents were not rendered and that the
  project's after-merge step did not run, with the command of the render. A
  download that stopped before any file was written is finished by the next
  finish or release.
- A merge of the base moves the recorded commit, not the files. The finish
  brings the worktree's `SPHarness/` to that commit after its own merge, and back
  when it undoes it. It never touches the project's other submodules, whose folders
  hold files that only this worktree has: as soon as the base changes one of them, even
  just to a new version, the finish is `blocked` before it does anything, names the work
  that the folders hold, and gives the commands that merge the base by hand; the next
  finish goes through. It gives them when each submodule keeps its place, with all that
  it holds, for a new version or a new address. When one moves, goes or is replaced, no
  command is right in every layout: the message says what the base did, and the user
  decides. So it does when the base conflicts with the branch too, or is not the task's
  (`SPHarness/scripts/other_submodules.py`). While a version cannot be fetched, the
  message says so in place of the commands: the finish is run again once it can. One
  whose folder is not what is recorded, even when a setting hides it from git's status,
  is said so, in the same way: in the worktree and in the main checkout, the local gate
  does not run until then. For
  `SPHarness/`, the
  advice on a conflict, and on a worktree left so, names that command.

---

## Abandoning a task (`/sph-abandon-task`)

One command abandons a task and can merge nothing. It is no phase: it has no
agent, and runs in the session that receives it, for it must ask.

**Started by**: `/sph-abandon-task` in the task's worktree, or
`/sph-abandon-task <N>` on the main checkout, the way from the phone when every
session of the task is closed, and for a task that has no worktree on this
machine; a diagnosis that ends with no fix, in place of "Finish the task?"; a
move of the harness that is replaced or handed off, whose own card is the yes.
**Does**: a script, `SPHarness/scripts/abandon_task.py`, says what an abandon
destroys, asks once, then does it. The question names the PR that is closed, the
uncommitted files, the commits that nothing else keeps, those made inside
`SPHarness/` when it is a submodule included, and the phases that are stopped, with
those that work now. The local branch goes too, so a pushed commit with no PR is
one that is lost; the head of a PR, even closed, is kept by GitHub. The answers:
abandon and leave the issue open, abandon and close it as not planned, or stop,
which changes nothing.
On the yes, it first stops the phases of the task, sessions and processes, but the
one that it runs in, then reads everything again. When a file, a commit, a PR or
the issue changed since the question, it asks again, and only the phases are
stopped by then. Else: the PR closed unmerged, the issue closed when asked, the
branch on GitHub deleted at the commit that was read, the conversations archived,
the worktree and the local branch removed.
**When a step fails**, the report says what was done, and the same command, run
again, reads what is left, asks, and ends the abandon. A directory that cannot be
deleted is left to you, named in a warning. A PR of the task that is
merged is refused: the finish cleans up after it.
**Output**: what was closed and removed. The session closes itself as after a
finish.
**Next phase**: none. A task set up again starts from its base, with nothing of the
work that was refused.

---

## `release` (`sph-release`)

**Runs on**: the main checkout, independent of any task.
**Does**: `SPHarness/sph SPHarness/scripts/release.py --dry-run` prints the tag
(`vYYYY.MM.DD.N`) and the `HEAD` it would release, and, when the project
has the brick `scripts/project/release_dry_run.sh`, what its release step
will do, in the project's words (`release_step`); when that brick says
the step would refuse, or fails, the dry run is refused and no release is
offered. After the user
approves, `SPHarness/sph SPHarness/scripts/release.py --tag <tag> --head <sha>` runs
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
Then `SPHarness/sph SPHarness/scripts/release.py --wait <tag>` waits for the runs that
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

**Started by**: `/sph-update-harness [release-vYYYY.MM.DD.N]`, run on the main
checkout, in the session that receives it. It checks the version, asks about a
rollback or a move still open, sets a task up with no plan (lane `feature` ×
`factory`) and starts this phase's session.
**Runs in**: the task's worktree. Started elsewhere, the agent says that a
move starts with the command, and stops.
**Does**: moves the submodule `SPHarness/` to the version that the task's issue
names, syncs, checks, and opens the PR, with no story and no review loop. It
writes nothing of the project's own. What the user sees and is asked:
[install.md](install.md), "Move to another version". How it works, and which of
the two versions does what: the docstring of
`SPHarness/scripts/update_harness.py`, and the agent's steps,
`SPHarness/scripts/agent_templates/_move_steps.md.j2`.
**A stop** ("Stop here", at any card) keeps the task as it stands. Starting its
session again picks the move up; "abandon the move", said in its session,
abandons it ("Abandoning a task", above).
**Output**: a merged PR that moves the project's harness, or an issue of
the project that holds the work the move needs.
**Next phase**: the finish, as a sub-agent.
