# Epics

Read this to create an epic, to change its documents, or to plan a task of
one. `/sph-epic`, in a session on the main checkout, creates an epic from a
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
| its documents, `docs/epics/<prefix>-<N>/` on the branch of the setting `base_branch` | the discussions, what was ruled out and why, the trials and their measures, the answers given in the user's place |

- The list of the tasks has one line for each: its number, then what it
  comes after, as in `3. #<C>, after #<A> and #<B>`. GitHub shows the title
  and the state of each number by itself: neither is copied.
- `README.md` opens the documents, and says in one line what each of them
  holds.
- `answers.md` holds the answers that the session leading the epic gave in
  the user's place, with what each rests on, and how the user wants the epic
  led ([lead-epic.md](lead-epic.md), "Answer or ask").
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
   `README.md`.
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
  push them.

**What `push` answers.** Show its `message`:

- `pushed`: they are on the base branch, at `link`.
- `pull-request`: the base refuses a direct push, so they wait in a pull
  request, at `url`: "A document that waits", below.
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
in the message before the card. On their yes only, with a timeout of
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
`python SPHarness/scripts/epic_state.py --issue <N>` gives its `url` and its
`head`.

## A task of an epic

For a planner, when `context.py` gives an `epic` that is not `null`:
`{"issue", "documents", "ref", "waiting"}`.

1. **Read the epic's issue**: `gh issue view <issue>`.
2. **Read its documents as the remote has them**, never the worktree's copy,
   which may be older: `git fetch origin`, then
   `git show <ref>:<documents>`, which lists them, and
   `git show <ref>:<documents>/<file>` for each. With no directory there, the
   issue is the brief: say so.
3. **Look at `waiting`.** A link: tell the user that a document waits for its
   merge, with the link, and write it in the story. `unknown`: say that it
   could not be checked.
4. **A slice of an earlier task**, an issue whose body opens on
   `Slice <k> of <prefix>-<N>`: read the story of that task too, as you would
   a parent's, on the base of the task that you plan, which may not be `ref`:
   `git show origin/<this task's base>:docs/stories/<prefix>-<N>.story.md`.
   Its parent, the epic, does not name it.

In the story:

- A row of the `Decisions` that rests on the epic cites it, and says in full
  what the decision is: the implementer reads the story, not the epic.
- Going against a decision of the epic is the user's decision: ask.
- When the task is split ([split.md](split.md)), its later slices are
  sub-issues of the epic: add them to the epic's list of tasks.

Work found on the way, a defect or an improvement, stays a follow-up of the
task alone ([issue-links.md](issue-links.md)).

## At the end

What must last goes to the project's own pages, through a task as any other
change. The directory stays, as the stories do.
