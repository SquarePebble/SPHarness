# HAR-49 — An epic has its own issue and documents

## Problem

A large idea has no home. Its reasons, its common decisions and the order of its tasks are
copied into each task's issue, or lost with the conversation. Today an issue that heads
others, such as #47, is an issue like any other: the setup would cut a branch for it once
it had a lane, `what_next.py` lists it as something to start, and a task's planner looks for
the story of its parent, which an epic never has.

## Goal

An epic is an issue with the label `scale:epic`, whose tasks are its sub-issues, and a
directory of documents on the project's base branch. Nobody sets it up as a task. A task of
the epic plans from the epic's issue and from its documents as they are on the remote.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | An epic is told by the label `scale:epic` alone; it carries no lane (the issue) | One sign that every script reads with the labels it already reads | A word in the title; "has sub-issues", which is true of any task with a follow-up |
| D2 | The epic is created by a session that follows a page, `SPHarness/docs/epics.md`, with the scripts that file and link issues today. No new command: the user asks in plain words (the user, at the alignment check), and `/sph-epic` is #50. The scripts are the planner's call | `create_issue.py` already files, links the parent and the blockers, and says what failed. Only the label and the documents lack a tool | A script that creates the whole epic from a file: a format, a resume and their tests, before the first use says what it needs |
| D3 | The issue lists its tasks in order, one line each, as #47 does: the number, then what it comes after. GitHub shows the title and the state of each number by itself (epic #47, decision 2) | The order is read in one look on the phone, and "where they are" is never copied, so never stale | The sub-issues panel alone, which does not say what waits for what; a state written by hand |
| D4 | The documents are in `docs/epics/<prefix>-<N>/` on the branch of the setting `base_branch`, whatever the base of a task (the issue says `main`, which no script may name) | One place for the whole epic | The base of each task |
| D5 | The documents are edited in a working directory of their own, a detached git worktree at `.sph/epics/<prefix>-<N>` of the main checkout, made from the remote for one edit and removed once pushed (planner's call) | The main checkout is never left dirty nor ahead, which would stop its next pull; git itself merges, and shows a conflict; the next edit starts from the remote | Editing in the main checkout; building the commit by hand from a copied directory, which would overwrite what another session pushed |
| D6 | One script, `epic_docs.py`, opens that directory and pushes it. What was changed becomes one commit on the remote's latest, and the push is refused when that commit touches any path outside `docs/epics/` (the issue). It never forces the base branch | The refusal reads what is about to be pushed, so no way of making the change escapes it; one commit, so a change undone after a refusal leaves no trace | Trusting the agent to add the right paths |
| D7 | When the remote or a hook of the project refuses the push, the script pushes the branch `<prefix>-<N>-docs` and opens a pull request, or adds to the one that is open (the issue). The session then asks the user on a card, and on their yes the script merges it once its checks pass. A document that waits is never silent: the session that leads the epic says so before it starts a task, and the plan of a task of the epic says so, with the link (the user, at the alignment check) | Nothing reaches the base without the user, and no task plans without knowing that a document is missing | An automatic merge with no yes; the link alone, which is forgotten |
| D8 | The setup stops on an epic with exit 3 and no `answers`, before the lane check and before anything is created; its agent does not ask "Set it up?" first (planner's call) | The setup's agent already prints such a stop and ends. An epic has no lane: the lane check would otherwise ask the user for one | An exit code of its own |
| D9 | `what_next.py` leaves epics out of everything it returns, the automatic pick included (the issue) | An epic is never something to start | Listing it with a mark |
| D10 | `context.py` says that the parent is an epic, where its documents are and on which ref. The two planners read the page's section "A task of an epic"; the implement agents do not (the user, after round 1) | The story is what the implementer works from: it says in full each decision it takes from the epic | Every phase reads the epic: more to read each time, and an epic that may no longer match an approved story |
| D11 | `sync_project.py`, which every installation and update runs, creates the label when the repository lacks it (the issue: the harness creates it). `gh` that cannot answer is a warning, not a failure (planner's call) | The label exists after an installation or an update with nothing to do by hand, and an update never fails for it. When it still lacks, filing the epic fails with nothing filed, and the page says to run the sync again | A `missing:` line of `check_project.py`: it would fail every project's update until someone acts, a new demand |
| D12 | `sync_project.py --files-only` leaves GitHub alone, and the trial of this repository, `scripts/try_harness.py`, uses it (planner's call) | The trial runs the sync in a worktree of a real project, whose origin is the real one: it would create the label there | Nothing: a trial would write on the GitHub of every listed project |
| D13 | A part split off from a task of an epic is linked to the epic, not to the task: it is still a piece of the epic's work, and its body names the task it comes from. A follow-up, a defect or an improvement found on the way, stays linked to the task alone, and its plan is not sent to the epic (the user, after round 1) | The plan of such a part reads the epic, and the epic's sub-issues are all its work | Climbing the links up to the epic from any issue below it |
| D14 | The first real push is the last step of this task, once its code review is clean: one document of #47, with the trials of linked sessions of 2026-12-19, what the orchestrator may answer alone, and what was ruled out and why. The session that coordinates the epic writes the text and the user pastes it. The implementer refuses a text that names a project that uses the harness, shows it, and pushes only on the user's yes (the user, at the alignment check) | A fake GitHub proves little of a real push, and only reviewed code writes on `main` | The label alone; a push before the review |
| D15 | When the base refuses the push and the branch of the documents' pull request, with none open, holds work that was never merged, `push` overwrites nothing, says what the branch holds and stops; the user decides whether it can go (the user, code review round 1) | Nothing that matters is lost without the user knowing | Replacing it and saying so afterwards; the silent replacement |
| D16 | The project's git hooks are skipped in the documents' directory: at its making, at the commit and at the push of the pull request's branch. A push to the base still runs the `pre-push` hook (the user, code review round 1; at the directory's making, implementer's call) | That directory has none of the project's tools: a hook that needs them would block every document | Preparing the project's environment there, slower at each edit; stating the limit in the page |
| D17 | The user's yes to merge the documents' pull request holds for the commit they were shown: `merge` takes it as `--head`, and when the pull request holds another one it merges nothing and the user is asked again (the user, code review round 2) | Another session may add documents between the question and the merge | A yes that covers whatever is added |

## Contracts

### New

- **C-1 — the label** `scale:epic`. An issue that has it is an epic, whatever its other labels.
- **C-2 — `python SPHarness/scripts/epic_docs.py open --issue <N>`**, from any checkout of the
  repository. JSON `issue`, `directory` (absolute, the epic's `docs/epics/<prefix>-<N>`,
  created when missing), `status`, and `changes`, the paths changed and not pushed:
  - `opened`: a new directory, as the remote has it;
  - `resumed`: the directory was there already, left by an earlier edit or in use by another
    session. It is kept as it is, even when `changes` is empty.

  When the documents' pull request is open, a new directory starts from its branch. Exit 0; 1
  the issue is not an epic; 2 bad arguments, or git, `gh` or the settings failed. Both failures
  print `{"error", "detail"}`.
- **C-3 — `python SPHarness/scripts/epic_docs.py push --issue <N> --message <text>`**. JSON
  `status` and `message`, the text to show:
  - `pushed` (exit 0), with `link`, the address of the documents on GitHub. The directory is
    removed;
  - `pull-request` (exit 0), with `url` and `head`, its last commit. The directory is removed;
  - `nothing` (exit 0): no change. The directory is removed;
  - `refused` (exit 1), with `outside`, the changed paths outside `docs/epics/`, and `ignored`,
    the files of `docs/epics/` that git ignores, which a push would lose. Nothing is pushed, the
    directory stays; undo, move, rename or delete them, then `push` again;
  - `conflict` (exit 1), with `paths`: the remote changed the same lines. Nothing is pushed.
    The directory now holds the remote's latest with the changes over it, git's markers in
    `paths`, and no git operation in progress: edit them, then `push` again. While a marker is
    left, the answer is the same;
  - `unmerged` (exit 1), with `branch` and `paths`: the base refused the push, and the branch of
    the pull request, with none open, holds in `paths` work that the base lacks (D15). Nothing is
    pushed, the directory stays;
  - `{"error", "detail"}` (exit 2): nothing was opened for this issue, or git or `gh` failed.
    The directory stays.
- **C-13 — `python SPHarness/scripts/epic_docs.py merge --issue <N> --head <sha> [--wait <seconds>]`**,
  only after the user's yes to the commit `<sha>`: waits for the checks of the documents' open
  pull request, then merges that commit, and removes its branch. JSON `status`, `message` and `url`: `merged` (exit
  0); `waiting` (exit 4), the wait ended first, its `message` telling why, and `again`: `true` when the
  same command goes on (checks still run), `false` when only its link can go further (no check at
  all, an approval missing, a branch behind its base, a place in GitHub's merge queue);
  `changed` (exit 1), with `head`, when the pull request holds another commit than `<sha>`:
  nothing is merged (D17); `blocked` (exit 1), with the reason: a failed
  check, a conflict, a draft, GitHub that refuses the merge, or no open pull request (`url` is
  then `null`); `{"error", "detail"}` (exit 2). It never merges without green checks: the link is
  then the user's way.
- **C-4 — the stop of `setup_task.py`** on an epic: exit 3, `{"stop": "epic", "issue",
  "message"}`, no `answers`, nothing created. `--new` with the label `scale:epic` is a bad
  argument: exit 2, nothing filed.
- **C-5 — `docs/epics/`** is a place of the harness, class `neutral`.
- **C-6 — `sync_project.py --files-only`**: writes the files, asks nothing of GitHub.

### Changed

- **C-7 — `context.py`** gains the key `epic`, last: `null`, or `{"issue", "documents", "ref",
  "waiting"}`, as in `{"issue": 47, "documents": "docs/epics/HAR-47", "ref": "origin/main",
  "waiting": null}`. `waiting` is the link of the documents' open pull request, `null` when there
  is none, `"unknown"` when GitHub could not say. `epic` is
  `null` too when `links_state` is `unknown`, which the planners already ask about. A setting
  `base_branch` that cannot be used stops the script, exit 2, `bad project settings`.
- **C-9 — `what_next.py`**: no epic in `unblocked`, `roots`, `still_blocked` nor `pick`, with
  or without `--unblocked-by`.
- **C-10 — `sync_project.py`**, without an option: after the files, creates the label
  `scale:epic` in the repository of the tree that holds the script, when it lacks it, and says
  `created: label scale:epic`. `nothing to change` is printed when neither a file nor the label
  changed. When the label cannot be read or created, one `warning:` line on stderr, and the exit
  code is the one of the files. `--check` asks nothing of GitHub.
- **C-12 — `split_task.py`**, when the task's parent is an epic: files the later slices as
  sub-issues of the epic, blocked along the chain as today, and takes as its own a slice already
  filed there. A slice filed earlier under the task keeps its parent. The line it puts on top of
  the task's body then says that the later slices are sub-issues of the epic. Nothing changes for
  a task with another parent, or none.

## Design

**Who holds what.** `targets.py`, which already reads the labels of an issue, holds the label
and "is it an epic"; `task_names.py` holds `docs/epics`, beside the stories' directory, and
builds the documents' directory and branch. `<prefix>-<N>-docs` is no task branch, so the lane
check skips its pull request. `epic_docs.py` holds the three verbs alone. The function that makes
a label moves from `task_base.py` to a shared one, which takes a name, a colour, a description
and the directory where `gh` runs.

`open` fetches, looks for an open pull request of the documents' branch, then adds the detached
worktree at that branch or at `origin/<base_branch>`, and records the starting commit in a ref
of that worktree (`refs/worktree/…`). A pull request that could not be read is an error, never
"none": `utils.find_pr_for_branch` does not tell the two apart. One
reader gives the three outcomes, a link, none, could not be read, to `open`, `push`, `merge` and
`context.py`. `push`:

1. answers `refused` when git ignores a file of `docs/epics/` there: removing the directory
   would delete it without a word (tried while planning);
2. makes one commit, on the starting commit, of all that changed in the worktree, the paths
   outside `docs/epics/` included, so that none is missed and then deleted with it;
3. fetches. When the target (the open pull request's branch, else the base) has moved, it puts
   that commit over it (`git cherry-pick --no-commit`) and the target becomes the starting
   commit. A conflict: the index is reset, the markers stay in the files (tried while planning,
   the second `push` included);
4. lists the paths that differ between the target and that commit, both sides of a move; one
   outside `docs/epics/` is the refusal. Each `push` makes its one commit again from the starting
   commit, so nothing of a refused one is left in the next;
5. pushes, without force. Tried while planning, with `git push --porcelain`:

   | Case | Exit | Sign |
   |---|---|---|
   | the base moved meanwhile | 1 | `[rejected]` → back to 3, three times in all, then an error |
   | GitHub refuses (a protected branch) | 1 | `[remote rejected]` → pull request |
   | a `pre-push` hook of the project refuses | 1 | no line for the ref → pull request |
   | no network, no right to connect | 128 | `fatal:` → an error |

`merge` takes its verdict from `pr_ready.py`, as the finish does, without its check of the local
work, and merges as the finish does (`gh pr merge --merge --match-head-commit`). Pull requests
with no check at all end on `waiting`, as there: the session gives the link and stops.

The documents' branch may be left from a merged pull request: with none open it is replaced
(`--force-with-lease`), the only forced push, and only when the commit to push holds all that
the branch holds (`git merge-tree`), when GitHub says that its last commit was merged, or when the branch is what this directory pushed itself (D15).

**The links.** The query of `issue_links.py` that reads one issue also reads the labels of its
parent, for `context.py` and `split_task.py`.

**The agents.** When the labels that the setup's step 1 reads hold `scale:epic`, it runs the
setup without its question, and prints the stop. The stop says that no code is written on an
epic, and that `/sph-what-next` lists the tasks that can start. The planners' "A parent task"
gains the epic's case, one line that names the page's section.

**The page `SPHarness/docs/epics.md`**, read on demand (a row of the table of `rules.md`):

- *What an epic is*: its issue and what it holds (the goal, the decisions, the tasks in
  order, the link to the documents), its documents and what they hold (the discussions, what
  was ruled out and why, the trials and measures, the answers given in the user's place), and
  which fact goes where, once. `README.md` opens the directory, and says what each document
  holds.
- *Create one*: show the epic and its tasks, ask once, and create nothing before the yes. Then
  the epic's issue, each task in order (`--parent`, `--blocked-by`; an issue that exists is
  linked with `issue_links.py add`), the documents, and last the issue's list of tasks and its
  link, with `gh issue edit --body-file`. After an interruption: read what the epic already
  has, and file nothing twice. When the label is missing: `sync_project.py`, then again.
- *Change its documents*: `open`, edit, `push`, and what to do for each status. `resumed` for
  an edit that this session did not start: another session may be at work there, so look at
  `changes`, and ask the user before pushing them.
- *A document that waits*: after `pull-request`, ask the user on a card whether to merge it, and
  on their yes run `merge`; when it does not merge, say why and give the link. The session that
  leads the epic looks for a waiting document before it starts a task, and reminds the user of
  it; #50 builds on this rule.
- *At the end*: what must last moves to the project's own pages, and the directory stays, as
  the stories do (epic #47, decision 2, which #49 does not say).
- *A task of an epic*: read the issue, then the documents on the ref that `context.py` gives
  (`git fetch`, then `git show <ref>:<directory>`, which lists it, and `git show` of each
  file), never the worktree's copy. With no directory there, the issue is the brief: say so.
  When `waiting` is a link, tell the user that a document is waiting, with the link, and write
  it in the story; when it is `unknown`, say that it could not be checked. A row of the story that rests on the
  epic cites it, and says what the decision is. Going against one of its decisions is the user's decision.
  An issue that opens on `Slice <k> of <prefix>-<N>` also reads the story of that task, which
  its parent no longer names. A task that is split adds its new slices to the epic's list.

**What an installation gets**: `.sph/epics/` in the ignored block, the rights of
`epic_docs.py` in `claude-settings.json`. Nothing to do by hand: no new demand.

## Acceptance criteria

- **AC-1** An epic, two tasks of which the second waits for the first, and one document are
  created in the sample project with the commands of the page; the tasks are the epic's
  sub-issues, in order, and the document is on the remote base branch.
  Verified by: `SPHarness/tests/test_chain.py::test_an_epic_and_its_tasks`.
- **AC-2** The setup stops on the epic as C-4 says, with no branch, worktree, label or issue
  made, whether or not the epic has a lane; it sets up the epic's first task.
  Verified by: the test of AC-1; `test_setup_task.py::test_an_epic_is_never_set_up`,
  `test_new_refuses_the_epic_label`.
- **AC-3** `context.py`, in the worktree of a task of an epic, gives C-7, and the document read
  at that ref is the remote's, newer than the worktree's copy. `waiting` tells an
  open pull request, none, and one that could not be read. For a parent that is a task, and with
  no parent, `epic` is `null`.
  Verified by: the test of AC-1; `test_context.py::test_the_parent_is_an_epic`,
  `test_a_waiting_document_is_said`.
- **AC-4** `push` refuses, pushes nothing and keeps the directory when a change touches a path
  outside `docs/epics/` (a file edited, added, moved out of or into it, or committed by hand),
  or when git ignores a document. Once that is undone, `push` publishes the rest, and no commit
  of the base ever touched the outside path.
  Verified by: `SPHarness/tests/test_epic_docs.py::test_a_path_outside_is_refused`,
  `test_an_ignored_document_is_refused`.
- **AC-5** `push` puts the documents on the base branch, over a commit pushed meanwhile by
  someone else, leaves the main checkout as it was, and removes its directory. The same lines
  changed on both sides give `conflict`; pushed again with its markers it is `conflict` again;
  once edited, the next `push` publishes both changes.
  Verified by: `test_epic_docs.py::test_a_push_lands_on_the_moved_base`,
  `test_a_conflict_is_edited_then_pushed`.
- **AC-6** A push refused by the remote, or by a `pre-push` hook, goes through a pull request;
  the next `open` starts from its branch and the next `push` adds to it. A remote that does
  not answer, or a pull request that cannot be read, is an error, and nothing is pushed.
  Verified by: `test_epic_docs.py::test_a_refused_push_goes_through_a_pull_request`,
  `test_no_answer_is_an_error`.
- **AC-7** `what_next.py` holds C-9, and `setup_task.py --auto` never picks an epic.
  Verified by: `test_what_next.py::test_an_epic_is_never_listed`, which replaces
  `test_no_issue_left_out_for_its_labels` (an issue with no label stays listed).
- **AC-8** `sync_project.py` holds C-6 and C-10, and the trial passes `--files-only`.
  Verified by: `test_sync_project.py::test_the_label_of_the_epics`,
  `scripts/tests/test_try_harness.py::test_the_sync_leaves_github_alone`.
- **AC-9** Both rendered planners name the page's section "A task of an epic" for a parent that
  is one, and the rendered setup says not to ask its question for an epic.
  Verified by: `SPHarness/tests/agents/test_planner_variants.py::test_a_task_of_an_epic_is_sent_to_its_page`,
  `SPHarness/tests/agents/test_prompts_match_code.py::test_the_setup_asks_nothing_for_an_epic`.
- **AC-10** `SPHarness/docs/epics.md` holds what "Design" says. `rules.md` lists it, and names
  `docs/epics/` among the fixed places; `issue-links.md` (the sub-issues of an epic, a
  slice's parent, what is listed), `split.md` (a slice's parent), `phase-protocols.md` (the setup's stop, what the planner reads), `install.md` (the
  label, the option, `.sph/epics/`), `settings.md` (the place) and `lane-model.md` (an epic
  has no lane) say it.
  Verified by: manual check, reading each page against the code.
- **AC-11** This repository has the label and #47 carries it. This story cites a decision that is
  only in the epic ("Design", the page, *At the end*).
  Verified by: manual check, before the pull request: `gh issue view 47`,
  `python SPHarness/scripts/context.py` in this worktree giving `epic` for #47, and the body of
  #49, which does not hold that decision.
- **AC-14** `merge` merges a pull request whose checks pass, and it alone: a failed check, a
  conflict and a refusal of GitHub are `blocked`, checks still running are `waiting`, and nothing
  is merged.
  Verified by: `test_epic_docs.py::test_merge_waits_for_the_checks`,
  `test_merge_never_merges_what_is_not_green`.
- **AC-15** The document of D14 is on `main`, pushed by the script and linked from #47.
  Verified by: manual check, **after the code review is clean and before "Finish the task?"**,
  so it is not due during the review: its absence there is no finding. Ask the user for the text;
  compare it with the names of the projects in `trial_projects` of the main checkout's
  `.sph/settings.local.json`, read it for any other sign of one, and refuse it, saying where, if
  it has one; show it, with the line that links it in #47, and push on the user's yes. Should
  the push become a pull request (`main` is not protected today), the rule of a document that
  waits applies, and the task is not finished before it is merged. Then open
  the link, and `context.py` here still gives `epic`.
- **AC-12** `docs/epics/` is neutral, and a setting that lists it is refused as the harness's
  other places are.
  Verified by: the tables of `SPHarness/tests/test_targets.py`.
- **AC-13** The slices of a task of an epic are the epic's sub-issues, their bodies naming the
  task, and the line on top of the task's body says where they are; a second run adopts them and files nothing. A follow-up of that task is the task's
  sub-issue.
  Verified by: `test_split_task.py::test_the_slices_of_a_task_of_an_epic_are_the_epics`; the
  follow-up by the existing tests of `create_issue.py --parent` and `review_ledger.py followup`,
  unchanged.

## Task breakdown

1. The label, the names and the links: `targets.py`, `task_names.py`, `task_base.py`,
   `utils.py`, `issue_links.py`, `context.py` (AC-3, AC-12).
2. `epic_docs.py`, its three verbs, `pr_ready.py` (its verdict without the local check), with
   `test_epic_docs.py` (AC-4, AC-5, AC-6, AC-14).
3. `setup_task.py`, `what_next.py`, `split_task.py` (AC-2, AC-7, AC-13).
4. `sync_project.py`, `SPHarness/install/gitignore`, `SPHarness/install/claude-settings.json`,
   the copies that `sync_project.py` writes here, `scripts/try_harness.py` (AC-8).
5. `_planner.md.j2`, `sph-setup-task.md.j2` and their tests (AC-9).
6. The pages (AC-10), then the chain's test (AC-1).
7. The label of this repository and of #47 (AC-11).
8. Last, once the code review is clean: the document of #47 (AC-15).

## Out of scope

- Leading the tasks, `/sph-epic` (the reminder of a waiting document before a task starts
  included: its rule is in the page), what happens to an epic whose last task is merged: #50.
- Turning a task into an epic, and the end of the split: #51.

## Risks

- A project that used `scale:epic` for something else: its issues with that label are no
  longer set up nor listed. The stop says why, and removing the label is the way out.
- In a project that refuses the push, the tasks see a new document only once its pull request
  is merged.
- A push to the base branch moves it. Where GitHub asks a branch to be up to date before its
  merge, each push of a document makes the open pull requests wait for an update.
- #51 removes the split and its script: C-12 and its test are then removed with them, while D13
  stays the rule.
- `scripts/try_harness.py` is factory: the lane check warns, as it may.
- #48 changes `_macros.md.j2`, `_planner.md.j2`, `rules.md` and `phase-protocols.md` too, at the
  same time: the second one merged takes the other in.

## Notes for the implementer

Existing tests that the plan breaks, by task:

- Task 1: `_fake_github.py` (`_ref()`), `test_context.py` (its parent node, and the two pins of
  the whole output), `ref()` of `test_update_harness.py` and the parent pinned in
  `test_issue_links.py` know no labels of the parent. `context.py` joins the base readers of
  `test_project_prefix.py`.
- Task 2: `epic_docs.py` joins the two lists of `test_project_prefix.py`. The command
  `pr_ready.py` and its use by the finish do not change: `test_pr_ready.py` and
  `test_finish_task.py` pass as they are.
- Task 4: `test_sync_project.py` and `test_check_project.py` run the sync in this process with
  nothing in place of `gh`: give them one, or a developer's run creates the label for real.
  `test_chain.py` compares the whole output of the sync twice. `scripts/tests/_trial.py` runs the
  sync: `--files-only`.

## Follow-ups

### Found during implementation

- D-1 — The finish says "merged" when GitHub only queued the pull request — on a base with a merge
  queue, `gh pr merge` exits 0 once the pull request is in the queue; `finish_task.py` (`merge`)
  takes it for a merge, then deletes the branch, which closes the pull request, and removes the
  worktree. Read in the code, not tried on a real queue. `pr_ready.merge`, which this task adds,
  is where both callers could read the state again. Blocked by #49.
