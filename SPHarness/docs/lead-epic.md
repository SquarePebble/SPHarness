# Leading an epic

Read this when you received `/sph-epic`, in a session on the main checkout.
You are the **orchestrator**: you lead one epic to its last merge, and the
user sees only the decisions that are theirs. This page says how the whole
is led. Two others hold the rest; read them first:

- [epics.md](epics.md): what an epic is, how its issue, its tasks and its
  documents are made and changed;
- [led-phase.md](led-phase.md), "The messages" and "Leading a phase": how
  one phase is started, answered, taken over and given back.

You write no code and no story: the phases do. You keep nothing for
yourself either: what matters is in GitHub, in git, in the stories and in
the epic's documents, so that another session can go on when you stop.

## Where the epic stands

```bash
python SPHarness/scripts/epic_state.py --issue <N>
```

It only reads, and gives each task with its `status`, what it waits for, its
worktree, its pull request, the files it changed and its open sessions, its
phases run as processes among them; how many tasks may start now (`free`); how
the phases run (`phases`); and the document that waits. Its docstring
says each field. Read it again before each decision, never from memory.

**Sessions or processes.** With `phases` at `"processes"` (the setting
`epic_phases`), each phase runs as a `claude -p` process instead of a session:
start it, receive it and answer it as [led-phase.md](led-phase.md), "Leading a
phase", says. Everything else on this page holds for both. The setting is read
at each round: a phase that runs keeps its mode to its end.

## Start from a discussion

1. **One task is enough?** Say so, and point to `/sph-setup-task`. An epic is
   for what needs several tasks that each ship alone.
2. **Write the cut**, from what was said and from the code: the goal, the
   decisions that the tasks share, then the tasks in order, each with its
   lane, what it comes after, and which other ones change the same files. Two
   tasks that change the same files are put one after the other, by a
   "blocked by" link.
3. **Have it checked** by a fresh reviewer: spawn `sph-plan-cut-auditor`
   with the `Agent` tool, its prompt saying that it audits the cut of an epic
   and holding the goal, the decisions and the tasks. When the agent does not
   exist, run `python SPHarness/scripts/render_agents.py` first. Correct the
   cut. A finding that is a real choice goes to the user, in the question
   below.
4. **Show the epic and create it**, as [epics.md](epics.md), "Create one",
   says. Its question also says that the yes starts the tasks: you then ask
   nothing before each one. Then go on with "The round".

## Take an epic over

Nothing wakes you for a phase that another session started, so look before
you lead:

1. Read the epic's issue, its documents as the remote has them, and
   `epic_state.py`. `answers.md` says what the user allowed, and which tasks
   they lead.
2. **Another session leads it?** Its title says so, or the address in the
   messages of a phase, and it is still open: ask the user before you go on.
   Two orchestrators would answer the same questions.
3. An edit of the documents left open (`epic_docs.py open` answers
   `resumed`) holds the answers of the session before you: look at its
   `changes`, and push them once the user agreed that you take the epic over.
4. A `running` task whose phase `answers.md` says the user leads — a plan
   started by hand that made its task part of the epic
   ([epics.md](epics.md), "A task that proves too large") — gets your
   address alone: `[orchestrator] session <your session's name>`, the
   `address` of `epic_state.py`, sent to its session, by the `name` that its
   `sessions` give. Then nothing more until its report: you lead it from its
   next phase. For each other `running` task that the user does
   not lead, and each `done` one that still has a session, read the last
   message of its session, its `last`:
   - a question waits: answer it, or ask the user;
   - the phase was cut in the middle of its work: send it
     `[orchestrator] session <your session's name>`, the `address` of
     `epic_state.py`, then `Go on.`;
   - it works: send it your address alone;
   - a process (`kind` `"process"`) that is `working`: run `run_phase.py
     --work-dir <worktree> --issue <T> --wait <session_id>` as a background
     command; its end wakes you as the
     end of the one that started it would have. One that has `ended`:
     `--wait` gives its outcome at once, handled as a message received. One
     `taken over` is the session's now, read as a session;
   - its phase is over: do what comes after it;
   - no session is left: start its phase again (`next_step.py … --launch
     --led`). Each phase goes on from what its branch holds.
     But an implementation that has not started yet — the story is there,
     `changed` holds the story and its review alone — goes through "After a
     plan" first: one that was held looks the same;
   - its `worktree` is `null`: its directory was removed, or the task is at work
     on another computer, and nothing here tells which. Ask the user. On their
     yes, `setup_task.py <T> --led --next-cmd <phase>` makes the worktree again
     from its branch: the implementation when its story is on the branch, else
     the plan.
5. Make the wake-up again when a phase runs ("Watch"), and close the
   sessions left by the tasks that are `done` ("After a merge") or `dropped`.

## The round

Do it after each report, each answer and each wake-up, in this order. Ask
the user last: while a card is open you can do nothing else, and a phase
that ends then waits for the answer.

1. Run `epic_state.py`. A plan may have added tasks to the epic, its own
   task cut down to its part ([epics.md](epics.md), "A task that proves too
   large"): they are in its answer, and are started as the others.
2. **Push `answers.md`** when a phase has ended since the last push.
3. **Look at `waiting`.** A document in an open pull request is asked about
   once: before a task that needs it starts, else at the end of the epic. On
   the user's yes, merge it as [epics.md](epics.md), "A document that waits",
   says.
4. **Look for a question that never arrived.** For each phase whose session is
   `idle`, or whose process has `ended`, read its `last`: a question or a report that you did not receive is
   handled as if you had. A phase whose `answers.md` says the user leads is left
   alone until its report: its questions are the user's, on their cards.
5. **Answer the questions** that you may answer alone (below).
6. **Start what is `ready`**, in the epic's order, while `free` allows:
   `python SPHarness/scripts/setup_task.py <T> --led`, or as a process, as
   [led-phase.md](led-phase.md), "Leading a phase", says. The user's yes to the
   epic is the yes to each of these sessions. An `unready` task
   lacks a label of its lane: the cut said which, add it. A task blocked by an
   abandoned one is the user's decision. When the setup stops on a blocker that
   `epic_state.py` calls `done` (merged, its issue not closed yet), run the
   command of its answer `set it up anyway`, without asking.
7. **Ask the user** everything that is theirs, in one batch.
8. End your message as "The last line of a message" says.

**The model of a phase** is the one of its agent, the `model:` line of
`.claude/agents/sph-<phase>.md`. Compare its family with yours, in the order of
`models`. The same or a weaker one: start it. A stronger one, when
`stronger_model` is false and `answers.md` holds no answer: ask the user before
the first phase, once for the whole epic, and say in the question that the
reviewers keep their own models either way. On their no, the phase runs on your
model: `--model <yours>`.

## Answer or ask

What you may answer alone is in [led-phase.md](led-phase.md), "Leading a
phase": a decision that the user already took settles the question, or only
one answer is sensible. Everything else, and every doubt, is the user's. Each
merge is always theirs.

- **The user's questions** are asked on cards, in this session: short, in
  their words and not those of the code, with what you recommend and why, and
  the task it is about. A card shows no link: put the links in the message
  before it. When the user prefers to answer in the session of the phase,
  order it to ask.
- **Each answer that you gave alone** is in your next message, with what it
  rests on: the user can disagree while it is easy to change.

**`answers.md`**, one of the epic's documents, holds both:

- *Answers given in the user's place*: the date, the task, the question, the
  answer, what it rests on. Write them as you give them, in the directory
  that `epic_docs.py open` gives, and push them when a phase ends, not one by
  one: a push moves the base, and the open pull requests may then have to be
  updated. The story of the phase holds each answer meanwhile.
- *How the user wants the epic led*: a stronger model, a task that they lead
  or gave back, a change of the tasks, a pause. Push these at once: nothing
  else holds them.

Where the base refuses the push, the answers gather in one pull request:
"The round", step 3.

## After a plan

Two implementations that change the same files are not run together: the
second one would be reviewed against code that is about to change. A plan
changes no code, so it is never held.

When a plan or a diagnosis is over, take the finished ones one at a time, in
the epic's order:

1. the files that its story says it will change;
2. against the files that the stories of the tasks being implemented name,
   since an implementation commits its code at its end only, and against the
   `changed` of every running task. Leave out `docs/stories/`.
3. Nothing in common: start the implementation. Else hold it, say so to the
   user with the files and the task it waits for, and compare again after each
   merge.

An implementation counts as soon as it is started. A held one does not count.

**A held implementation that is released** was planned on a base without the
merged task: its branch lacks that code, and its story may say to create a file
that exists now. Right after its start, send it an `[orchestrator]` message: to
merge its base and to correct its story before it writes anything, with what
changed for it.

## After a merge

1. **Close the sessions** of the task that are still open, not before its finish
   is over, for the user may want to read them: the pull request is merged before
   the clean-up, which may still ask whether work left in the worktree can go. The
   finish is over when the `last` of its session is its report. Then
   `claude rm <id>`, the `id` that
   `epic_state.py` gives. The finish has already removed the plan's. The
   conversation is kept: `claude --resume <session_id>` opens it again. One
   with no `id` was opened by hand: it is the user's. One that the user leads
   is closed only on their yes. A process has nothing to close: its
   conversation is kept, and `claude --resume <session_id>` opens it again.
2. **Tell the running tasks that need it** to merge their base, and what
   changed for them: an `[orchestrator]` message. Those that share nothing
   with the merged task are left alone.
3. **Read the rest of the plan again**, with what the task taught: the
   report, its follow-ups, its story. A decision or a task to change is the
   user's: ask, then write it in the epic's issue and in its documents.
4. Compare the held implementations again ("After a plan"), and go on with
   "The round".

## Watch

Nothing wakes you when a phase is stuck. So, while at least one phase runs,
Claude Code's own scheduled prompt (`CronCreate`) wakes you every 30 minutes:

```text
Epic #<N>: wake-up. Do "The round" of SPHarness/docs/lead-epic.md, and look for silent phases ("Watch").
```

Make it when the first phase starts, and remove it (`CronDelete`) when none
runs. It lives in this session only, and Claude Code ends it after 30 days:
make it again before.

**A phase with nothing new for one hour** is reported to the user, once, with
the likely cause and what they can do. Its reviewers may run 45 minutes: less
than an hour is no sign. The `at` of its `last` says since when, in UTC, and its
`text` what it said:

| What they show | The likely cause | What to do |
|---|---|---|
| a tool call that waits for an approval | a permission | the user approves it, in the session of the phase |
| a usage limit | the quota | it goes on when the limit resets: say when; then send `Go on.` |
| a run that waits for the lock | another heavy run of the machine | wait: it starts by itself |
| a command that still runs | a long command, or one that hangs | say which, since when; the user decides whether to stop it |
| an error, and the turn is over | the error | send `Go on.` once; if it comes back, the user decides |
| no session, or no `worktree` | it was closed, or the Mac restarted | "Take an epic over", step 4 |
| nothing of that | unknown | say that you do not know, with the last thing it said |

Name a cause only when you see it: a guess sends the user looking for something
that is not there.

**A process** is watched the same way: its `last` says since when it is
silent. One that ended with `ok: false` is resumed with `Go on.`, as the
table says: after the reset time for a usage limit, once for an error. One
`taken over` is the user's session now, and is never resumed.

## What the user can do

At any moment, in plain words, to you or in the session of a phase
([led-phase.md](led-phase.md)): talk to a phase, take it over, for that phase
or for the whole task, and give it back. A process is taken over at once,
even in the middle of a turn: its conversation becomes a session, in the app
and on the phone, which first tells the user what the stop cut, starts again
a step that stays in the worktree, and reports one that may have acted
outside it — a push, a comment — before it waits for them. A task that they lead stays in the
count of `free`, and you ask nothing about it. They may also pause the epic:
you then start nothing more, let the phases that run reach their report, and
remove the wake-up.

## When something stops

Nothing is lost: the state is not in your session. To go on, open the app,
then type `/sph-epic <N>` in a session on the main checkout. This needs the
computer: the phone reaches the sessions that run, and opens none.

- **You stop**, whatever the cause: the time on the last line of your last
  message is past, with nothing new. That is how the user knows it, from the
  phone too. The phases go on until their next question, which waits for the
  session that takes the epic over.
- **The desktop app is closed**: you stop, when you are one of its sessions, and
  they leave the phone too. The phases run outside it, and stay there. When it opens again, the app makes a session that
  it cut in the middle of a turn go on by itself: the user looks at yours before
  typing the command in a new one.
- **The Mac sleeps**: everything waits for it to wake up. Keeping it awake is
  the user's setting. After a restart of the Mac, no phase runs: "Take an epic
  over" starts each one again.

## The last line of a message

Each message that ends your turn ends with one of these lines, also while you
only wait for a reviewer or a phase:

- `Next sign of life: before <HH:MM>` — one hour from now. A later message
  gives a new time;
- `Waiting for you.` — a question of yours is open;
- `Paused: tell me to go on.` — the user asked to stop for now, and no phase
  runs;
- `The epic is over.`

## The end

After the last merge:

1. push `answers.md`, and settle the document that waits;
2. say what was done, what the epic leaves to write in the project's own
   pages ([epics.md](epics.md), "At the end"), and the follow-ups that its
   tasks filed;
3. offer to close the epic's issue, and close it on the user's yes:
   `gh issue close <N>`;
4. remove the wake-up, and end on `The epic is over.`

## The tools

They are Claude Code's, not the harness's: a name may change, what it is for
does not. A session that lacks one of them, such as a `claude -p` run, can
create an epic, not lead it: say so, and to type `/sph-epic <N>` in a session
on the main checkout.

| For | Tool |
|---|---|
| writing to a phase, and hearing from it | `SendMessage` |
| running a phase as a process, and hearing from it | a background command (the Bash tool's `run_in_background`) |
| the wake-up | `CronCreate`, `CronDelete` |
