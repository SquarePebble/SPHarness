# HAR-50 — /sph-epic: one session leads an epic and its tasks

## Problem

An epic has its issue and its documents (#49), and a phase can be led by another session
(#48), but no session does it. The user still opens each task's session, answers every
question, remembers what waits for what, and decides what to start next.

## Goal

`/sph-epic`, in a session of the desktop app on the main checkout, turns a discussion into an
epic, or takes over one that exists, and leads it to its last merge. The user sees only the
decisions that are theirs.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The orchestrator is the session that received `/sph-epic`, which follows one page, `SPHarness/docs/lead-epic.md` (planner's call) | It holds the discussion (epic #47, "What was ruled out": no agent writes the epic). A command that runs in its session is how the setup and the release already work | An agent of its own: a new session would lose the discussion |
| D2 | One read-only script, `epic_state.py`, says where an epic stands: its tasks, what is ready, what runs, what waits. Nothing stores that state (planner's call) | The method gives deterministic work to a script, and a new session finds the same answer: nothing to lose when one stops | A state file, which goes stale and must be repaired |
| D3 | The harness starts each phase that the orchestrator leads: `claude --bg`, as after a plan today, its first message giving the name of the orchestrator's session, where the phase sends its questions and its report. The user's yes to the epic allows all these sessions (the user, during the implementation, after the first trial; it replaces "linked sessions of the desktop app") | The trial showed that the app lets a session start one in another folder only in a turn begun by the user's own message, each time; that it never applies a stronger model; and that it asks to trust each new worktree. A phase out of the app should also outlive it | Linked sessions of the app: a message to type at almost each start of a phase. The full `claude -p` mode is #52 |
| D4 | The orchestrator answers alone in two cases only: a decision that the user already took settles the question, or only one answer is sensible. Every other question, and every doubt, is the user's, reworded short, with its recommendation and why (epic #47, decision 6) | A real choice stays the user's | — |
| D5 | The user's questions are asked on cards in the orchestrator's session. It first does everything else that is ready, since it can do nothing while a card is open: a phase that ends meanwhile waits for the answer. The user may ask that a phase asks them in its own session | One place to look at is the epic's aim | Each phase asks on its own card: the orchestrator stays free, but the user goes from session to session, as today |
| D6 | Each message of the orchestrator ends with the time of its next sign of life; when that time is past with nothing new, it has stopped (the user, at intake) | It covers every cause: a Mac asleep, the app closed, a usage limit. Nothing that runs on the Mac can | An hourly task of the app, blind in those cases; an hourly cloud task, more to build and to set up in each project |
| D7 | Claude Code's own scheduled prompt (`CronCreate`) wakes the orchestrator every 30 minutes while a phase runs. A phase with nothing new for one hour is reported, with a likely cause (planner's call for the tool) | The third principle: it exists. Reviewers may run 45 minutes, so less than an hour would warn for nothing | A watcher of our own |
| D8 | Before the merge, a throwaway epic of three tiny tasks, two at once, is led from a discussion to its last merge, into a throwaway branch, with a stop and a take-over in the middle. The first real epic comes after, and what it shows becomes new tasks (the user, at intake). This replaces the first "Done when" of the issue | The orchestrator runs on the main checkout: a real epic can use it only once merged | The pull request open for days, with #51 and #52 waiting; no trial at all |
| D9 | Tasks that change the same files wait: at the cut, by a "blocked by" link; after a plan, by comparing the files it names with those that the stories of the tasks being implemented name, and with those that the running tasks have changed. A plan may run beside an implementation; only the implementation is held (planner's call) | The files are known only once planned, and a plan changes none. An implementation commits its code at its end only: its story says earlier what it will change | Holding the plan too: slower, with no conflict avoided |
| D10 | Two settings, `epic_tasks_at_once` (3) and `epic_stronger_model` (false), read in either settings file | The issue asks for a setting; how much runs at once, and on what model, depends on each person's quota as well as on the project | The tracked file only |
| D11 | When a phase's model is stronger than the orchestrator's and nothing allows it, the user is asked once for the epic; on their no, the phase runs on the orchestrator's model. The question says that the reviewers keep their own models either way (epic #47, decision 8) | Asked once, and never a stronger model unsaid | Asking at each phase |
| D12 | The answers given in the user's place are in `answers.md`, one of the epic's documents, pushed at the end of each phase; where the base refuses the push, they gather in one pull request, and the user is asked once, before a task that needs a waiting document starts, else at the end. The next message of the orchestrator also lists each answer it gave alone, with what it rests on. What the user decided about how the epic is led (a stronger model, a task taken over, a change of the tasks) is there too, pushed at once (planner's call) | A push moves the base, and where GitHub asks for an up-to-date branch, every open pull request then waits. The phase's story already holds each answer, so a session that stops loses none | A push, or a card to merge, for each answer; answers that the user learns only by opening the file |
| D13 | The cut of an epic is checked by `sph-plan-slice-auditor`, which gains that case, spawned as a sub-agent (planner's call) | It already judges whether parts ship alone and in which order | A new reviewer that does the same; `run_reviewers.py`, which needs an issue that does not exist yet |
| D14 | After a merge, and not before, the orchestrator closes the sessions it started for the task, with `claude rm`, which keeps the conversation; the finish already removes the plan's. One that the user opened by hand is theirs; one that the user leads is closed only on their yes (changed with D3) | It can be undone: `claude --resume` opens the conversation again | Archiving in the app, which holds none of these sessions any more |
| D15 | A led phase takes the address of the last orchestrator that wrote to it, and sends every question there (planner's call) | After a take-over of the epic, nothing wakes the new session by itself | Starting the phases again: their work in progress would be lost |
| D16 | The four fixes left by the reviews of #48 and #49 are part of this task (the issue lists them in its scope), which is not split (planner's call) | They are small, the first real epic comes after this task, and the whole is reviewable as one pull request | A first slice with the fixes alone |
| D17 | After the desktop app has closed, going on needs the computer: open the app, then `/sph-epic <N>`. Principle accepted: Everything can be followed and decided from a phone (the user, after round 1) | Nothing is lost meanwhile, and while the app is open everything works from the phone | A second way in, kept running outside the app on each machine, which does not help when the Mac sleeps |
| D18 | At the end of an epic, the orchestrator offers to close its issue, and closes it on the user's yes (the user, after round 1) | A finished epic does not stay open by oversight | Leaving it to the user |

## Contracts

### New

- **C-1 — `/sph-epic [<N> | <text>]`**, `SPHarness/install/commands/sph-epic.md`: run in the
  session that receives it, on the main checkout, without a sub-agent. A number (`47`, `#47`)
  takes the epic over; anything else, or nothing, starts from the discussion. Elsewhere than on
  the main checkout, it says where to run it, and stops.
- **C-2 — `python SPHarness/scripts/epic_state.py --issue <N>`**, read-only, from any checkout.
  JSON:
  - `issue`, `title`, `documents`, `at_once`, `stronger_model` (the two settings), and `models`,
    the families of models from the weakest to the strongest, whose one home is `models.py`;
  - `waiting`: the documents' open pull request, `{"url", "head"}`, `null` when there is none,
    `"unknown"` when GitHub could not say;
  - `address`: the name of the session that runs it, which it gives to the phases it leads, `null`
    and a warning when that name would not do;
  - `tasks`, in the epic's order of sub-issues, each `number`, `title`, `lane`, `status`,
    `open_blockers`, `abandoned_blockers`, `branch`, `worktree`, `phase`, `story`, `pr`,
    `changed`, `sessions`. `status` is the first that applies of `dropped` (closed as
    not planned); `done` (closed, or its pull request is merged, even while GitHub still shows the
    issue open, unless it was reopened: it then blocks no other task); `running` (its branch or its worktree exists); `blocked` (a blocker open, abandoned or
    hidden); `unready` (no complete lane); `ready`. `phase` is the one pinned in the worktree,
    `story` tells whether the story is there, `pr` is `{"number", "url", "state"}` or `null`,
    `changed` the paths changed since its base, those of the worktree not committed or not tracked
    included, `sessions` the sessions open in the worktree, or where it was once it is removed, each `id` (the short one, for `claude
    rm`, or `null`), `session_id` (the full one), `name`, `status`, and
    `last`, the last text of its agent and the time of its last event, `{"at", "text"}`, `text`
    `null` while it has said nothing, and `last` `null` when Claude Code's own file of the
    conversation cannot be read. What does not apply is `null`, or an empty list;
  - `free`: how many tasks may start now, `at_once` less the running ones, never below 0;
  - `warnings`: a blocker that the token cannot see, or the sessions that could not be read. Every
    `sessions` is then `null`, never an empty list. Branches that cannot be read are exit 2: a running task would look ready.

  Exit 0; 1 the issue is not an epic; 2 bad arguments, or git, `gh` or the settings failed.
  Both failures print `{"error", "detail"}`.
- **C-3 — the settings** `epic_tasks_at_once`, a whole number from 1, 3 by default, and
  `epic_stronger_model`, `true` or `false`, `false` by default. Either settings file may hold
  them, the local one first. Another value: `bad project settings`, exit 2, naming the file.
- **C-4 — the last line of each message of the orchestrator**: `Next sign of life: before
  <HH:MM>`, one hour ahead; or `Waiting for you.` when a question of its own is open; or
  `Paused: tell me to go on.`, when the user asked to stop for now and no phase runs; or `The epic
  is over.`

### Changed

- **C-5 — `epic_docs.py merge`**: when the pull request holds another commit than `--head`, the
  answer `changed` comes at the first reading that shows it, with no wait for its checks. On a
  branch behind its base, the `message` of `waiting` says that updating it makes a new last
  commit, so that the user is asked again, with the new `head`; it no longer says to run the
  same command again. `pr_ready.py`, its command and what the finish gets from it do not change.
- **C-6 — `review_ledger.py set --to rejected`** on a breach of a principle refuses a `--note`
  that starts with `orchestrator's answer:`, with or without `--followup`: exit 1, with `error`
  and the finding's `keys`, nothing written.
- **C-7 — a phase prepared without being launched** (`next_step.py` without `--launch`,
  `setup_task.py --no-launch`) sees a session opened in a subdirectory of the worktree as one
  opened at its root.
- **C-8 — the messages of a led phase** (`SPHarness/docs/led-phase.md`): an `[orchestrator]
  session <name>` received later replaces the address, and the phase then sends its questions and
  its report there. An `[orchestrator]` message may tell the phase to merge the base, and what
  changed for it: the phase does it at its next stopping point, then goes on.

- **C-9 — a led launch**: `next_step.py --launch --led [--model <id>]` and `setup_task.py --led
  [--model <id>]`. The session that runs the command leads the phase: the first message is
  `[orchestrator] session <its name>`, then `Start the <phase> phase.`. Nothing starts, and
  `launch_error` says why, when that session has no name in `claude agents`, or shares it with
  another open one; nor beside a session of the phase opened by hand, with a short id or not.
  Another session open in the worktree is named. The sweep leaves a led session to the one who
  leads it, and names one that has stopped, and the notice of one that was archived starts it again led. `--model` replaces the
  agent's model. Both flags are refused for a hand-off that starts no session. The hook of a led
  phase accepts an address with spaces.

## Design

**The page, `SPHarness/docs/lead-epic.md`**, holds how to lead; `epics.md` keeps what an epic is,
and `led-phase.md` how one phase is led. Each links to the others, and repeats nothing.

- *Start from a discussion*: when one task is enough, say so and point to `/sph-setup-task`.
  Else write the goal, the decisions, the tasks in order, with their lanes, what each comes
  after, and which change the same files. Have the cut checked by `sph-plan-slice-auditor`,
  correct it, then show the epic and create it as `epics.md` says. The user's yes covers
  starting its tasks.
- *Take an epic over*: read the issue, the documents and `epic_state.py`. Another session that
  seems to lead it (its title, or the address in a phase's messages): ask the user before going
  on. `answers.md` says what the user allowed and which tasks they lead. Then for each running task, read the last message of its session: a question that waits is
  answered or asked; a phase cut in the middle is told the new address and `Go on.`; a task with
  no session left gets its phase started again, since each phase resumes from what its branch
  holds; but an implementation first goes through *After a plan*, for one that was held looks the
  same. Make the scheduled prompt again when a phase runs. Close the sessions left by merged tasks.
- *The round*, after each report, answer or wake-up: `epic_state.py`; push `answers.md` as D12
  says; for a document that waits, ask the user when D12 says, and on their yes merge it as
  `epics.md` says ("A document that waits"); start what is ready while `free` allows, with `setup_task.py <N>
  --led`, the model of its agent once compared with the orchestrator's own in the order of
  `models` (D11); answer the questions; ask the user last
  (D5).
- *After a plan*: compare the files that the story names with those that the stories of the tasks
  being implemented name, and with `changed` of the running tasks, stories and review records
  aside; hold the implementation when they meet, and say so. Finished plans are taken
  one at a time, in the epic's order: an implementation counts from its start, a held one does not.
  A held one is compared again after each merge; once released, it first merges its base and
  corrects its story.
- *After a merge*: close the task's sessions; tell the running tasks that need it to merge
  their base, and what changed for them; read the rest of the plan again with what the task
  taught. A change of a decision or of the tasks is the user's yes, then is written in the issue
  and the documents.
- *Watch*: the scheduled prompt (D7), made when the first phase starts and removed when none
  runs. Claude Code ends such a prompt after 30 days: it is made again before. On a silent phase: read its last events, and report the likely cause: a permission that
  waits, a usage limit, a run that waits for the machine's lock, an error, a lost session. Reported
  once, with what the user can do.
- *What the user can do*: talk to a phase, take it over, give it back (`led-phase.md`).
- *When something stops*: what the trial shows of a phase that was running when the app stopped,
  and how to go on: open the app, then `/sph-epic <N>`.
- *The end*: after the last merge, say what was done and what the epic leaves to write in the
  project's own pages (`epics.md`, "At the end"), and close the epic's issue on the user's yes.

**`epic_state.py`** reads the sub-issues with their labels, blockers and states in one GraphQL
query of `issue_links.py`; the branches with `what_next.in_progress_branches`; the worktrees and
their pin from git and the worktree's settings; the sessions with the launcher's reader of
`claude agents --json`, through the same test of "open in this worktree" as C-7.

**The fixes.** `pr_ready.evaluate` takes an optional expected commit and returns the first reading
whose head is another one; only `merge` gives it. `_beside` compares the session's directory with
the worktree as a path below it, links resolved, so that `<prefix>_5` is not taken for
`<prefix>_50`.

## Acceptance criteria

- **AC-1** `epic_state.py` gives C-2 for an epic whose tasks are done, dropped, running, blocked,
  without a lane and ready; a closed task whose worktree is still there is done, and so is one
  merged whose issue is still open, with the task it blocked ready; `changed` holds a file not
  committed; branches that cannot be read are exit 2; `free` follows the setting; a listing of sessions that cannot be read
  gives `null` and a warning; an issue that is not an epic is exit 1.
  Verified by: `SPHarness/tests/test_epic_state.py`.
- **AC-2** In the sample project, the state of an epic goes from its first task ready, to running
  once set up, to the second one ready once the first is merged.
  Verified by: `SPHarness/tests/test_chain.py::test_an_epic_and_its_tasks`.
- **AC-3** The two settings hold C-3, the local file first, and a bad value names its file.
  Verified by: `SPHarness/tests/test_project_settings.py`.
- **AC-4** `merge` answers `changed` with one reading of a pull request whose new commit has
  checks that still run, and its message on a branch behind its base asks for a new yes. The
  finish's verdicts do not change.
  Verified by: `SPHarness/tests/test_epic_docs.py`; `test_pr_ready.py` and `test_finish_task.py`
  pass unchanged.
- **AC-5** The ledger holds C-6, and still takes the user's own answer.
  Verified by: `SPHarness/tests/test_review_ledger.py`.
- **AC-6** A session in a subdirectory of the worktree is reported as C-7 says; one in a worktree
  whose name only starts the same is not.
  Verified by: `SPHarness/tests/launchers/test_claude_launcher.py`.
- **AC-13** A led launch holds C-9, from the hand-off and from the setup.
  Verified by: `test_claude_launcher.py`, `test_next_step_cli.py`, `test_setup_task.py`,
  `test_led_phase.py`.
- **AC-7** `sync_project.py` writes the command, and a project gets the rights of
  `epic_state.py`.
  Verified by: `SPHarness/tests/test_sync_project.py`,
  `SPHarness/tests/agents/test_claude_settings.py`.
- **AC-8** `lead-epic.md` holds what "Design" says, D11, D12 and C-4; the command names it; `led-phase.md`
  holds C-8, and no longer closes a session at its report (D14); `rules.md` lists the page with its case.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py`.
- **AC-9** The rendered `sph-plan-slice-auditor` holds the case of an epic.
  Verified by: `SPHarness/tests/agents/test_prompts_match_code.py`.
- **AC-10** `epics.md` (the command, `answers.md`, and a new `head` after an update of the
  branch), `method.md`,
  `overview.md`, `harness.md` (the commands that run inline, the led sessions),
  `settings.md` (the two settings), `issue-links.md`, `phase-protocols.md` and
  `adversarial-review.md` (the auditor's new case) say what changed.
  Verified by: manual check, reading each page against the code.
- **AC-11** The trial epic of D8 goes from a discussion to its last merge in one orchestrator, but
  for the take-over: two tasks at once, one that waits for another, an implementation held because
  another one changes the same file, a question answered alone, told to the user and written in
  `answers.md`, a question brought to the user, a task told to merge its base, the sessions
  closed. The scheduled prompt wakes the orchestrator, and a phase left silent on purpose is
  reported, with its cause when it shows, else as unknown (the user, after review round 1).
  Verified by: manual check "the trial epic", before the pull request, its result under `Trials`.
- **AC-12** In that trial, the app is quit while a phase works, then the orchestrator is stopped
  while a phase works and another waits for an answer; each time, a new session takes the epic
  over with `/sph-epic <N>` and nothing is lost (two stops in place of one: the user, after review
  round 1). What happened to the
  running phase, and what the phone showed, are in the page.
  Verified by: manual check "the stop", its result under `Trials`.

## Task breakdown

1. The four fixes: `epic_docs.py`, `pr_ready.py`, `review_ledger.py`, `launchers/claude.py`
   (AC-4 to AC-6).
2. `project_settings.py`, `issue_links.py`, `epic_state.py`, their tests (AC-1 to AC-3).
3. The command, the rights, the copies that `sync_project.py` writes here (AC-7).
4. `sph-plan-slice-auditor.md.j2` (AC-9).
5. `lead-epic.md`, `led-phase.md`, `epics.md` and the other pages (AC-8, AC-10).
6. The trial, then what it corrects (AC-11, AC-12). It runs in a throwaway clone, its main
   checkout on a throwaway branch that holds this change and names itself as `base_branch`, so
   that tasks, merges and documents all go there. The user pastes the first prompt from the phone
   and quits the app when asked. The implementer asks before it creates the issues, and removes
   the issues, branches, labels, worktrees and the clone at the end.

## Out of scope

- The full `claude -p` mode (#52); turning a task into an epic during its plan (#51).
- A notification when the orchestrator stops (D6).
- Releasing what an epic merged: the user's, as today.

## Risks

- The tools that the orchestrator uses are not this repository's: the trial shows what they do
  today, and the page names each with what it is for, so that a renamed one can be found.
- A session renamed while its phases run no longer has the address that they were given: they
  then use the one of its last message, and the wake-up finds what never arrived.
- A Mac that sleeps stops everything. Keeping it awake stays the user's setting.

## Notes for the implementer

- A script that calls `require_names` is listed in `SPHarness/tests/test_project_prefix.py`
  (`SCRIPT_NAMES` and `_scripts`): `epic_state.py` joins it.
- `SIDE_FILES` of `SPHarness/tests/docs/test_on_demand_docs.py` wants each page named by a rendered
  agent. `lead-epic.md` is named by a command only: it needs the check of its paths and flags
  without that one.

## Trials

Made before the pull request (2026-12-20), in a throwaway clone, on a throwaway branch that held
this change: one epic of three tiny tasks, created from a pasted discussion, led to its last
merge. The first two changed the same file on purpose, with no link between them; the third came
after the first.

**The trial epic**, with the sessions of the desktop app first:

- The cut was checked, shown, then created on one yes. The auditor found a hole in the page: a
  held implementation, once released, was not told to merge its base. Corrected.
- The two plans ran at once. A question that the epic's decision settled was answered alone, told
  to the user and written in `answers.md`; the others came on cards. When the first plan's answer
  changed what the second one rested on, the orchestrator had the second story corrected.
- The second implementation was held, with the files and the task it waited for.
- The app refused to start a session from a turn that the user had not begun, a card's answer
  included: the user had to type a message for each start. It did not apply the stronger model
  that the user had allowed, and it registered each worktree as a folder to trust. Hence D3 as it
  is now.

With the phases that the harness starts:

- A report started the next phases with nothing to type, two at once, on their agents' model.
- A phase reaches its orchestrator by the name of its session, not by its id, and the
  orchestrator answers it the same way, whether it runs in the app or outside it.
- The first question of a phase whose worktree still held the older page never reached the
  orchestrator. The scheduled prompt, 13 minutes later, made it look, and it asked the user. It
  had to read the conversation by hand: `claude logs` gives a screen, not a message. Hence `last`.
- The released implementation merged its base before it wrote anything.
- A phase whose process was paused on purpose was reported 1 h 23 after its last event, with what
  it did last, a likely cause and what to do. The wake-up before, at 55 minutes, had seen it and
  waited: with one look each half hour, the report comes between one hour and one hour and a half.
  The cause it named, an approval that waited, was not the real one, which nothing showed: the page
  now says to name one only when it shows. Woken up, the phase went on.
- The epic went to its last merge: the sessions were closed after each merge, `answers.md` holds
  the three answers given in the user's place, with what each rests on, and the epic's issue was
  closed on the user's yes.
- An open card held the orchestrator for an hour: the report of a finished task waited behind it.
- The app shows a session started by the harness on two lines of its list, for one process.

**The stop**:

- *The app quit while an implementation that it held was at work*: all its sessions ended, and
  the tests that ran were killed. The phone no longer showed them. The files written and not
  committed were still in the worktree. The sessions started by the harness went on. A new
  orchestrator, started outside the app, saw that the phase had been cut and started it again;
  it finished the work and merged it.
- *The app opened again*: it made the phase that it had cut go on by itself, beside the one that
  had replaced it. The user stopped it before it did any harm. With D3, only the session that
  leads can be in that case, and the page says so.
- *The orchestrator stopped while a phase worked and another waited for an answer*: the phase
  went on. A new session, in the app, took the epic over with `/sph-epic <N>`: it gave its address
  to the phases, asked the question that waited, and started nothing twice. The next question of
  the phase that had gone on came to the new address.
