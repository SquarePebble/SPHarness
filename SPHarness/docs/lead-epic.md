# Leading an epic

Read this when you received `/sph-epic`, in a session on the main checkout.
You are the **orchestrator**: you lead one epic to its last merge, and the
user sees only the decisions that are theirs. This page says how the whole
is led. Four others hold the rest; read them first:

- [epics.md](epics.md), "What an epic is": where each thing about it is kept;
- [create-epic.md](create-epic.md): how its issue, its tasks and its
  documents are made and changed;
- [led-phase.md](led-phase.md), "The messages": the lines that you and a
  phase write to each other;
- [leading-a-phase.md](leading-a-phase.md): how one phase is started,
  answered, taken over and given back, and what pays for it.

You write no code and no story: the phases do. You keep nothing for
yourself either: what matters is in GitHub, in git, in the stories and in
the epic's documents, so that another session can go on when you stop.
What is under way between the user and you — the phases' questions and
reports, the user's orders, your to-dos and theirs — is in the epic's ledger ("The
ledger"), never in your memory.

## Where the epic stands

```bash
SPHarness/sph SPHarness/scripts/epic_state.py --issue <N>
```

It only reads. It has three forms:

- **by default, the short one**, for each step of "The round": every task that
  is not finished, and a finished one while its worktree or a session of it is
  still there, each with its `status`, what it waits for, its phase, its pull
  request, its worktree when it runs, and its sessions, its phases run as
  processes among them, with the first 200 characters of what each said last;
  `finished` counts the others too. What is empty is left out;
- **`--task <T>`**, repeatable, gives the tasks that it names whole: the files
  that they changed (`changed`), a last message that the short form cut, which
  ends on `…`, a finished task;
- **`--full`** gives every task whole: read it once, when you take the epic
  over.

All three say how many tasks may start now (`free`); how
the phases run (`phases`); what pays for those that start now (`account`); the
document that waits (`waiting`); the counts of the ledger (`ledger`): what waits for the user, what waits for you, the orders in
force and the notice's counts; the size of your own conversation (`context`, "When
your conversation grows too large"); and whether a watch runs (`watch`). Its docstring says each field. Read it again before each decision, never from memory.

**Sessions or processes.** With `phases` at `"processes"` (the setting
`epic_phases`), each phase runs as a `claude -p` process instead of a session:
start it, receive it and answer it as [leading-a-phase.md](leading-a-phase.md), "Leading a
phase", says. With `account` at `"credits"`, API mode, every phase that starts
is a process on the user's API credits, whatever `phases` says
([leading-a-phase.md](leading-a-phase.md), "API mode and quota mode"). Everything else on
this page holds for both. The setting is read at each round: a phase that runs keeps its mode to its end.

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
   exist, run `SPHarness/sph SPHarness/scripts/render_agents.py` first. Correct the
   cut. A finding that is a real choice goes to the user, in the question
   below.
4. **Show the epic and create it**, as [create-epic.md](create-epic.md), "Create one",
   says. Its question also says that the yes starts the tasks: you then ask
   nothing before each one. Then go on with "The round".

## Take an epic over

Nothing wakes you for a phase that another session started, so look before
you lead:

1. Read the ledger first, `epic_ledger.py summary --issue <N>`, and in it the
   hand-over note, the open to-do of `for_orchestrator` that opens with
   `HAND-OVER`: what only the session before you knew. What the ledger says
   since then wins over it, and it stays open ("When your conversation grows too
   large"). Then the epic's issue; its `README.md`, as the remote has it, whole,
   with each document that it says holds decisions, the others only when a task
   needs them; and `epic_state.py --issue <N> --full`. When no documents' directory is open here
   (`.sph/epics/`) and tasks run whose `worktree` is `null`, the session before
   you may have been on another computer, whose ledger is newer than the one you
   read: tell the user so before you do anything on its orders. In the ledger,
   the orders in force say what the user allowed and which tasks they lead;
   the open entries say what waits; `to_explain` names the questions that have no
   explanation yet, and the others keep the one recorded before you, which `next`
   shows as it is ("Unstacking"); its `unsent`, answers and instructions
   settled and never sent, are sent first, each marked `sent` once its
   message reached the phase. One is never sent: the user's yes to "Finish the
   task?", the trace of a merge that the session before you had started ("Before a
   merge"). Do step 2 before you do anything about it, then look for that finish, which
   may still run: `pgrep -fl '[f]inish_task.py.*<worktree>( |$)'` prints a line when its
   script does. That script ends and starts again while it waits for CI: only six looks
   in a row, 20 seconds apart, that print nothing say that no finish runs. While one
   does, wait for its end, and show no card: a "no" would not stop it. Then look at the
   pull request. When it is not merged, show the card again, and
   record the new answer with `correct`. When it is merged and the worktree of the task
   is still there, ask the user on a card whether to clean up, then start the finish
   again: it merges nothing more. When nothing is left, `withdraw` it.
   A question of `unsent` whose `history` holds an answer already sent is sent as
   a correction: with the line `The user corrects:` when its answer is the user's, else in your own words,
   with what it rests on ("The ledger"). **An epic made before the ledger**, whose
   documents hold an `answers.md` or a hand-written `questions.md` and no
   `ledger.json`, is read with them, then what is still in force is moved
   into the ledger once, now: each order in force with `order`, each open
   to-do with `todo`, each question still open with `ask`.
   The settled questions stay in the old page, as its history.
2. **Another session leads it?** Its title says so, or the address in the
   messages of a phase, and it is still open: ask the user before you go on.
   Two orchestrators would answer the same questions. The session before a
   `/clear` is no other one: a `/clear` gives a session another id, and another
   name when the user never named it, so the address of the note, or of the
   phases' messages, may be of no open session. The user's command is then their
   agreement: ask nothing about it.
3. The documents' directory left open (`epic_docs.py open` answers `resumed`)
   with `ledger.json` alone among its `changes` is the normal case: that ledger
   is the one you read, and waits for the next push ("The ledger", "When it is
   pushed"). Any other path there is an edit that the session before you did not
   finish: look at it, with what the hand-over note says of it, and push it once
   the user agreed that you take the epic over. After a `/clear`, they did: ask
   nothing, but tell them, before you push it, which document was left
   unfinished and what you do with it.
4. Run `epic_watch.py look` before you write to any phase: what the phases
   asked and reported until now is then in the ledger ("The round", step 4). A
   report that already waits is not recorded once you wrote to its phase: it
   then counts as handled.
5. A `running` task whose phase an order in force says the user leads — a plan
   started by hand that made its task part of the epic
   ([create-epic.md](create-epic.md), "A task that proves too large") — gets your
   address alone: `[orchestrator] session <your session's name>`, the
   `address` of `epic_state.py`, sent to its session, by the `name` that its
   `sessions` give, or nothing when the note says that the phases have this
   address already. Then nothing more until its report: you lead it from its
   next phase. For each other `running` task that the user does
   not lead, and each `done` one that still has a session, read the last
   message of its session, its `last`. A question that waits is answered in the
   ledger:
   - an entry that is `set_aside` is an earlier setup's, left by a worktree
     built again: never answer it, wait for it or resume it as the task's
     current one. One with a `resume` is offered to the user, who may want its
     conversation back; on their yes, run its `resume`;
   - a session that is `stopped`, its process gone (the night, a restart of
     the Mac), is resumed first, by its `resume`: the launch, `next_step.py …
     --launch --led`, resumes it with its whole conversation. Never answer it
     while it is stopped: once resumed, it reads its pages again, asks its
     waiting question again, and starts again the background work that died
     with it. A `stopped` session with no `resume` whose phase is not the one
     the worktree is pinned to is of an earlier phase, which is over: leave it;
   - a line of `warnings` that names a stopped session, which no record holds,
     is told to the user: it may wait on a question of theirs;
   - a question waits: answer it, or ask the user;
   - the phase was cut in the middle of its work: send it
     `[orchestrator] session <your session's name>`, the `address` of
     `epic_state.py`, then `Go on.`;
   - it works: send it your address alone, or nothing when the note says that
     the phases have this address already;
   - a process (`kind` `"process"`) that is `working`: run `run_phase.py
     --work-dir <worktree> --issue <T> --wait <session_id>` as a background
     command; its end wakes you as the
     end of the one that started it would have. One that has `ended`:
     `--wait` gives its outcome at once, handled as a message received. One
     `taken over` is the session's now, read as a session;
   - its phase is over: do what comes after it;
   - no session is left: the launch (`next_step.py … --launch --led`)
     resumes the phase's session when its conversation is kept, else starts
     its phase again, and its message says which. Each phase goes on from what
     its branch holds.
     But an implementation that has not started yet — the story is there,
     `changed` holds the story and its review alone — goes through "After a
     plan" first: one that was held looks the same;
   - its `worktree` is `null`: its directory was removed, or the task is at work
     on another computer, and nothing here tells which. Ask the user. On their
     yes, `setup_task.py <T> --led --next-cmd <phase>` makes the worktree again
     from its branch: the implementation when its story is on the branch, else
     the plan. When a session or a run of the task has a `resume`, its
     conversation is kept: the question also offers to resume it,
     `setup_task.py <T> --no-launch --next-cmd <phase>` then its `resume`. The
     rebuilt worktree set it aside, and its `resume` brings it back.
6. Start the watch when a phase runs ("Watch"), whatever `watch` says: one
   started before a `/clear` may still run, for a conversation that is gone.
   Yours replaces it, and its end, `replaced`, asks for nothing. Yours gives
   first what the session before you did not handle. Close the sessions left by the tasks that are
   `done` ("After a merge") or `dropped`.

## The round

Do it after each report, each answer and each end of the watch, in this order. Ask
the user last: while a card is open you can do nothing else, and a phase
that ends then waits for the answer.

1. Run `SPHarness/sph SPHarness/scripts/epic_watch.py look --issue <N>` and
   `epic_state.py`, side by side. `look` gives every event not handled yet, and
   what it gives no longer wakes you while you do the rest, even when a card
   stays open for hours. It also records in the ledger what the phases asked and
   reported, and its events name the entries. They also say when to propose API mode, that the
   phases are back on the subscription, and each step of the cost
   ([leading-a-phase.md](leading-a-phase.md), "API mode and quota mode"). A plan may have
   added tasks to the epic, its own task cut down to its part
   ([create-epic.md](create-epic.md), "A task that proves too large"): they are in the
   answer of `epic_state.py`, and are started as the others. A `last` that it
   cut short, and that you need whole, is given by `--task <T>`. Look at
   `context`: it says whether it is time to start afresh ("When your conversation
   grows too large").
2. **Push the ledger** at one of its moments only ("The ledger", "When it is
   pushed").
3. **Look at `waiting`**, a document in an open pull request:
   [create-epic.md](create-epic.md), "A document that waits", says when to tell the
   user, when to ask, and how it is merged.
4. **Take what the phases sent**, from the ledger, never typed again:
   - *a new question*: read its entry (`epic_ledger.py show --id Q-<n>`), whose
     `context` is what its message said before its questions. A mark that the
     phase forgot, a question that blocks a merge for instance, is added now:
     `state --id Q-<n> --blocks merge`. It is explained in step 5;
   - *a question asked again*: read the last of its `notes`, what the phase
     said with it, a correction for instance. When it says something else beside
     its words and its options, its recommendation or its reason for instance, its
     entry holds the new text, the old one in its `repeats`, and lost its
     explanation: one that waits for the user is in `to_explain` again. When the
     option that it recommends is another one, or cannot be read, it also lost an
     answer not sent yet, which its `notes` keep: the question is asked again.
     An explanation that you recorded after the new text came may still rest on
     the old one, and `to_explain` does not name it: compare them, and record a new
     one when the reason changed. What only ends the message, after its last question, takes neither
     away;
   - *a new entry with the words of a question answered already* is a new
     question, asked as any other: "Finish the task?" after a finish that was
     blocked, for instance, where the old yes, withdrawn since, does not cover what
     was committed after it. Two cases differ, when that answer was sent, and only
     when you see that the phase asked without having read it: the two messages
     crossed, and you `withdraw` the entry; or the answer never reached the phase, stopped before it read it
     for instance, and you `withdraw` the entry and send the recorded answer
     again;
   - *a question that the ledger already holds in other words*, one typed by
     hand included: when its options and its recommendation are the same, carry
     over to the new entry the explanation and an answer not sent yet;
     else neither of them, for the answer was given on what the phase no longer
     says: the question is asked again. Then `withdraw` the older one;
   - *a message that could not be read*, whose entry holds it whole, with no
     `number`: read it, record its questions with `ask`, then `withdraw` it;
   - *a report*: do what it asks, then `done --id R-<n>`, with a `--note` of
     what you did. Its text is then dropped.

   A phase that an order in force says the user leads is left alone until its
   report, but for the two messages of "After a plan": its questions are the
   user's, on their cards.
5. **Answer the questions** that you may answer alone (below), **then explain
   those that go to the user**: when `for_orchestrator.to_explain`, in `summary`,
   names some, run `epic_ledger.py explain --issue <N> --guide` once, then record
   the explanation of each ("The ledger", "How a question is explained"). It is
   done when the question arrives, not when its card is shown: you then know
   what happened. "Finish the task?" is checked first ("Before a merge").
6. **Do your to-dos that are due now**, the open ones of `summary`'s
   `for_orchestrator`, and close each with `done`; never the hand-over note,
   which only the next one closes.
7. **Start what is `ready`**, in the epic's order, while `free` allows:
   `SPHarness/sph SPHarness/scripts/setup_task.py <T> --led`, whatever `phases` and
   `account` say. When its `run` is not `null`, the phase is a process: run that
   command in the background ([leading-a-phase.md](leading-a-phase.md), "Leading a
   phase"). Say in one line which account
   pays for it. The user's yes to the
   epic is the yes to each of these sessions. An `unready` task
   lacks a label of its lane: the cut said which, add it. A task blocked by an
   abandoned one is the user's decision. When the setup stops on a blocker that
   `epic_state.py --issue <N> --task <blocker>` calls `done` (merged, its issue not closed yet), run the
   command of its answer `set it up anyway`, without asking.
8. **Tell the user what waits for them**: the notice ("The ledger"), or,
   while the user unstacks, the next card. Never while a discussion is
   open: what arrived then waits ("Answer or ask"). When it is time to start
   afresh, no card: write the note, and end the round on the warning.
9. **Settle the watch**: `epic_watch.py handled --issue <N> --through <id>`, the
   last event you acted on, then start `wait` when none runs, `"watch": false` in
   its answer, and a phase does ("Watch"). Nothing else tells you what a phase
   asks: with no watch, a question waits until your next round. After you
   changed the mode of the account, `look` first: what you did yourself is then
   handled too.
10. End your message as "The last line of a message" says.

**The model of a phase** is the one of its agent, the `model:` line of
`.claude/agents/sph-<phase>.md`. Compare its family with yours, in the order of
`models`. The same or a weaker one: start it. A stronger one, when
`stronger_model` is false and no order in force allows it: ask the user before
the first phase, once for the whole epic, and say in the question that the
reviewers keep their own models either way. On their no, the phase runs on your
model: `--model <yours>`.

## Answer or ask

What you may answer alone is in [leading-a-phase.md](leading-a-phase.md), "Leading a
phase": a decision that the user already took settles the question, or only
one answer is sensible. Everything else, and every doubt, is the user's. Each
merge is always theirs.

- **The user's questions** are asked on cards, in this session, **one card,
  one question**. The message before the card and the card itself come from
  `epic_ledger.py`, made from the explanation that you recorded: show both as
  they are ("Unstacking"). A card has four options at most, so "explain" is typed
  in its free text. No new card while one is open or its
  discussion goes on: the others wait in the ledger. When the user prefers
  to answer in the session of the phase, order it to ask.
- **What the user reads to decide** is said in one page,
  [explained-cards.md](explained-cards.md): each part of an explanation, and
  your own view. `explain --guide` gives it again: run it right before you write
  an explanation, in the round, in a discussion, for a correction or before a
  merge.
- **A card that is in no ledger**, such as the one of API mode or of the creation
  of an epic, is written by hand, its message first, with the same parts as that
  page. Its options carry the same marks, and its question ends on the line of
  your view, then on `Not clear? Answer "explain".`.
- **A task is named in full**, in every message and card to the user, the
  notice, its push to the phone and the reminder of the watch included: its
  number, its name — the `title` that `epic_state.py` gives — and a few words
  on what it is for, never its number alone: "#<N>, Export the report, so that
  it can be sent by mail". The user does not know the tasks by their numbers.
- **The alignment check** of a plan or a diagnosis: the story's option comes on
  the phase's line `Story's choice: <option>`. The `question` of its explanation
  keeps the words that open it, `Last check before…` and its number, however you
  say the rest: they tell the user what comes after it, and how far it goes.
- **Judgment with the whole epic in view**, which no phase has. Every
  proposal of a phase that reaches beyond its task — a finish, a cut of a
  task, new tasks or an epic, a follow-up, a change of scope, a release — is
  checked against the epic: its goal and decisions, and the other tasks,
  done, running or to come (an overlap, the order, a duplicate, a file
  another task changes). Tell the user whether it is useful, and why. A
  finish is checked as "Before a merge" says.
- **The question of an abandon**, of `/sph-abandon-task` or of a diagnosis with no
  fix, is always the user's. It lists what is lost: its explanation keeps the
  whole list, in the `does` of the option that abandons, so that the message and
  the card both show it. Abandon a task of the epic yourself only on their word, with
  `/sph-abandon-task <T>` here, whose card asks them.
- **A free answer on a card opens a discussion**: answer it in text, a doubt
  as [explaining.md](explaining.md) says, move the question
  `in-discussion`, and pass nothing on to the phase before the user
  settles. Note where the discussion stands with `state --note`: a session
  that takes the epic over then knows what was said. When the talk changed the
  question, its options or your view, record a new explanation.
- **A discussion is never interrupted.** While one is open, the phases'
  questions and reports wait silently, in the ledger, where the watch records
  them: answer alone what you may. An end of the watch says at most one line, what arrived,
  without its content. What waits is shown once the discussion is settled.
- **Each message that waits for an answer** holds the whole open question
  again, with its options, even when it was asked before: `epic_ledger.py card
  --id Q-<n>` gives it for a question in discussion, which `next` does not give.
- **Each answer that you gave alone** is recorded with
  `settle --by orchestrator` and what it rests on, and is in your next
  message, with what it rests on: the user can disagree while it is easy to
  change.
- **Every instruction of your own** to a phase — a constraint, "fix it if
  small", a choice left to the phase — is an answer given in the user's
  place: record it with `instruct` before you send it, with what it rests on.
- **The user's language**: answer the user in the language they write in.
  Write the epic's documents, the issues and your messages to the phases in
  English.

## The ledger

One per epic, `ledger.json` among its documents, written only by
`SPHarness/sph SPHarness/scripts/epic_ledger.py`; its docstring says each command and
field. The user does not read it: they ask you, and you answer from
`summary` and `show`.

**How a text is given.** The words of a phase or of the user, and the hand-over
note, on the standard input, where they stay as they are: the option is `-`, for
one text of a command.

```bash
SPHarness/sph SPHarness/scripts/epic_ledger.py settle --issue <N> --id Q-<n> --by user --answer - <<'SPH_TEXT'
<their answer>
SPH_TEXT
```

Any other text goes in single quotes, a `'` in it written `'\''`. Never in double
quotes: a backtick or `$(…)` in it would run.

**The words of the cards** are in the user's language. Record them once per epic,
before its first card, whole: the same keys, each text translated. For a user who
writes in English, `words --issue <N> --english` is enough. With none, `next`
gives no card, and says so.

```bash
SPHarness/sph SPHarness/scripts/epic_ledger.py words --issue <N> <<'SPH_WORDS'
{
  "view": "My view:",
  "explain": "Not clear? Answer \"explain\".",
  "my_mark": "(my view)",
  "phase_mark": "(the phase's choice)",
  "plan_mark": "(plan's choice)",
  "example": "Example:",
  "settled": "Settled by the phase itself:",
  "links": "Links:",
  "done": "Done",
  "not_yet": "Not yet"
}
SPH_WORDS
```

**How a question is explained.** `explain` reads one JSON object, whose keys and
an example are in [explained-cards.md](explained-cards.md), which `explain --guide`
gives. It is recorded whole or refused, with each key at fault, and takes the
place of the one before:

```bash
SPHarness/sph SPHarness/scripts/epic_ledger.py explain --issue <N> --id Q-<n> <<'SPH_EXPLAINED'
<the JSON object>
SPH_EXPLAINED
```

What the user is shown is what is recorded, never a text changed on the way: to
say it otherwise, record a new explanation, then take the question again with
`card --id Q-<n>`.

The ledger holds five kinds of entries:

- **Questions**, every question of a phase, those that you answer alone
  included. The watch records them, each as its phase sent it, with its
  number, its `Whose:` line and its marks. You add its explanation with
  `explain`, when it goes to the user, and with `state` a mark that the phase
  forgot. `--blocks` says what waits for the answer: `merge`, or `pull-request` for an implementation that
  waits on it before its pull request. Who answers is said by the `Whose:` line
  and by `--always-user`: an issue to file, a publication, a breach of a
  principle, a change of the user's surface, and `merge` for "Finish the task?",
  which has `--blocks merge` too. So a review question that blocks a merge and
  whose `Whose:` is yours is settled on the grounds of any other. A mark is never
  taken away. A question that a phase asks again keeps
  its entry, with the number that the phase last gave it and any mark it
  carries that the entry lacked; what that message said before its questions is
  in the `notes`. A repeat of a question settled and not sent yet stays
  `settled`: send its answer, never ask it again, though the reason of
  its recommendation changed. The yes to "Finish the task?" is never sent: the finish
  that you run answers it ("Before a merge"). When the phase now recommends another option, or its
  recommendation cannot be read, the question is asked again: the answer, given on
  what the phase said before, is dropped, and kept in the `notes`. Other answers
  and instructions may rest on it: `show --rests-on Q-<n>` lists them. Hold back
  each one that is not sent until the question is answered again; then send it,
  or change it as after a correction (below), one already sent included. When `sent` is then refused, the answer left
  just before the repeat was recorded: the phase has it for the old version, and
  the question is asked again all the same.
  `ask` is for what the watch does not record: your own questions about the
  epic, and those of a message that could not be read, each with the phase's
  whole question and its options (`--original`); one that repeats another in
  other words is linked with `--same-as`, which keeps an answer not sent yet: use
  it only when its options and its recommendation are the same; else `withdraw`
  the older one. A question that only the user may
  answer stays theirs: `state` does not move it to you. Then `state` (to the
  user, to you, `in-discussion`, and `--note`), `settle` (`--by user` with their
  answer; `--by orchestrator` with `--rests-on` an order in force or a
  question that the user settled, or `--only-answer`, and `--why`), `sent`
  once the message reached the phase, and `withdraw --why` when no phase
  waits on it any more: the user took the phase over, the phase was started
  again, the user answered in the phase's session, the phase replaced it.
  An answer settled and not sent yet that no phase waits for any more is
  withdrawn too, never marked `sent`. Each answer to a phase names the
  question by the number that the phase last gave it and its first
  words ([led-phase.md](led-phase.md), "The messages"), so that a wrong
  number is caught.

  **When the user corrects an answer**, or disagrees with one that you gave in
  their place, ask the question again on a card if they want it — `card --id
  Q-<n>`, after a new explanation when something changed since —, then record
  the new answer with `correct --reason`, why it changed; the old one stays in
  the entry's `history`. Send it with the line `The user corrects:`
  ([led-phase.md](led-phase.md), "The messages"), then `sent`. A yes to "Finish the
  task?" that they take back goes to no phase: you stop the finish ("Before a merge").
  - it goes to the phase of the task that is at work now, a later one than the
    one that asked included; to a process that works, at the end of its turn,
    and the user is told so;
  - between two phases, it goes to the phase that ended, resumed, which
    corrects its story before the next one starts: a phase starts from the
    story, with no word of a correction;
  - when no phase will come, the task merged: `withdraw --why`, and tell the
    user what the correction then needs, a new task for instance. The entry
    stays settled, with the corrected answer;
  - a question of your own about the epic goes to no phase: what its
    correction changes for a task goes there with `instruct --rests-on` that
    question.

  Then look at what rests on the corrected answer, which
  `epic_ledger.py show --issue <N> --rests-on Q-<n>` gives: an answer of yours is corrected the same way, `--by
  orchestrator`, and told to the phase in your own words, with what it rests
  on; an instruction not sent is withdrawn, and one already sent is followed
  by another. You never correct an answer of the user's on your own.
- **Reports**, `R-<n>`, the last message of a phase that is over, recorded by the
  watch: the open ones are in `summary`'s `for_orchestrator`, until
  `done --id R-<n>`, which drops the text. The conversation of the phase and
  its story keep the rest.
- **Instructions** that you give a phase on your own: `instruct`, then
  `sent`, or `withdraw --why` when no phase waits for it any more.
- **Orders**, what the user decides on their own and holds until they lift
  it: a pause, "I lead this task", a task that is not cut short, a task
  that waits for the end of the epic, a stronger model for the phases.
  `order`, in the user's own words, and only from them; `lift`.
- **To-dos**: yours, the promises included (a check before a merge, a task
  to propose once another is done, the sessions to close after a finish, a
  phase to resume) and the hand-over note, and the user's, what only they can do (open a link on
  the phone, approve a permission prompt, try something). `todo --for
  orchestrator|user`, then `done`. The text of one of the user's is its message
  and its card: write it in their language, so that it stands alone — the task
  in full, what to do and where, what you wait for. When the note of a done one
  proves wrong or incomplete, `amend --note` replaces it, and keeps the old one.

**The notice.** When a question or a to-do for the user arrives, tell them in
one plain sentence, never a card, whatever runs: the count per task and
phase, from `summary`'s `notice`, each task named in full ("Answer or ask"),
then "answer" or "ignore for now", in their language. Not for the user's own
answers, nor between the cards of an unstacking, nor during a discussion. The same line goes to the phone as a
push, so that the user knows what waits without opening the app. A card
would block you while it is open, and on the phone it never times out: a
notice left open would hold the whole epic.

**Unstacking.** On "answer", or whenever the user says so: one card per
entry, the first one `next` gives, then `next` with one `--after <id>` for each
card shown, answered or not, until it gives `null`. A question that its phase
asks again after its card, saying something else, leaves that list, to be shown
again. `next` gives the `message`, which you write in the conversation before
the question tool is called, and the `card`, the one question that you give to
the tool: both as they are, nothing added, left out or reworded. When it says
that something is `missing`, record it ("The words of the cards", "How a question
is explained"), then ask for the entry again. The order is a question that blocks
a merge, then one that blocks a pull request, the implementations', the plans' and diagnoses',
your own about the epic, then the user's to-dos, the oldest first in each.
Each card is answered before the next one is asked, and each answer goes to
its phase at once, but for the yes to "Finish the task?" ("Before a merge").
A question that arrives meanwhile and comes before the current one in that order —
a "Finish the task?" while the user answers plans — is the next card of that round: `next --after` gives it first. A
to-do has its card too, done or not yet: "not yet" leaves it open.

**When it is pushed**, with `epic_docs.py push`: at a pause — the user asks for
one, announces that they stop, or no phase runs and none can start without
them —, before a release, and at the end of the epic. Never at each question,
each order nor each end of a phase: each push moves the base. A push of the
other documents takes the ledger with it. Before a release, push, tell the user
that it can start, then push nothing, the other documents included, until it has
ended: a commit that reaches the base meanwhile refuses the release. Between two
pushes, the ledger is in the documents' directory of this computer: a session
closed or a restart loses nothing, a lost disk or a take-over from another
computer misses it, the user's orders included. When the push answers
`nothing was opened for this issue`, nothing waits. A write after a push opens
the directory again. Where the base refuses the push, the ledger
gathers in one pull request ([create-epic.md](create-epic.md), "A document that
waits"). When that pull request is
closed unmerged, every command of the ledger stops, `the ledger's pull
request was closed unmerged`, and `epic_state.py` gives no `ledger`, with a
warning: the base's ledger is older. Ask the user whether that work can go;
on their yes only, delete the branch, as the error says.

## When your conversation grows too large

Each of your requests reads your whole conversation again: the larger it is, the
more each one costs. A session started afresh goes on from the ledger, GitHub and
git. In `epic_state.py`'s answer, `context` gives the size of your conversation,
`tokens`, and the one from which you say so, `limit` (the setting
`epic_context_limit`, [settings.md](settings.md); `null`: never).

**It is time** when `tokens` is at `limit` or above and you have not said so yet
in this conversation, or when 100,000 more were added since you last did. After a
summary of your conversation, `/compact` included, it is the first time again.

While a discussion is open, or a finish that you started runs, wait for its end.
Else go through the round, but put up no card, even while the user answers the waiting questions one after the
other: an open card leaves no place to type `/clear`, and the questions stay in
the ledger. Then:

1. **Write the hand-over note**, a text that opens with `HAND-OVER`, on the
   standard input of `epic_ledger.py todo --issue <N> --for orchestrator --text -`
   ("The ledger", "How a text is given"), then close the one before it, `done --id
   T-<m> --note 'replaced by T-<n>'`. It takes over what still holds in that one,
   which nobody reads once it is closed, and adds what only your conversation
   holds; nothing that the rest of the ledger, GitHub or the stories say: how the
   user wants to be spoken to; what they were told or promised; where a talk
   stopped; each edit of the epic's documents that is not pushed yet, finished or
   not; a path, or a copy of a script, used for now; a trap met; your own address,
   as the phases have it.
2. **Settle the watch**, as in any round: it goes on until the `/clear`.
3. **End your turn on the warning**, a plain sentence in the user's language,
   sent to the phone too, as the notice is: the size; to type `/clear`, then
   `/sph-epic <N>`; that nothing is lost; that "answer" goes on without it. "The
   last line of a message" holds for it.

When the user says that they are about to type `/clear`, or to stop, write the
note at once, whatever the size. Write it at no other time. Neither the note nor
a `/clear` is a reason to push the ledger: it stays in its directory on this
computer.

## Before a merge

"Finish the task?" is checked before it is explained, and its explanation says
what was found. The user may read it hours later: check again when `next` gives
the question, before you show it. When the answer is no longer the same, record a
new explanation, then take the question with `card --id Q-<n>`. The merge stays the
user's.

```bash
SPHarness/sph SPHarness/scripts/before_merge.py --issue <T>
```

It reads CI and whether GitHub can merge, what the base changed since the branch
left it, and how the review ended, and fetches the base alone. `clear` says that
nothing holds the merge; `why` gives each reason that does, for the explanation. A
base that moved elsewhere is none: the finish brings the branch up to it by itself,
and runs the local gate on the result before it merges, which may take up to an hour.
A pull request
that no longer goes to its task's base is one, and the finish refuses it: its phase
settles it first ([implement-cases.md](implement-cases.md), "A finish that is
blocked or asks"). When
`review` says `unreviewed`, code was committed after the last round: tell the
user in the explanation, also when `clear` is true.

Then check what no script reads: that the story's manual checks are done and
their trials cleaned up, from the phase's report and its story.

**The card says what the yes does.** In the explanation, `question` names the pull
request and the branch that it goes to. The `does` of "Finish it" says what is
removed, the worktree, the branch and the sessions of the task, that of its
implementation included; and the one step to do if Claude Code refuses the merge:
type here `merge pull request <P>`, `<P>` being the number of the pull request.

**On their yes, you run the finish yourself**, here, where they gave it. Claude
Code's own check (auto mode) looks for the user's words in the conversation that
starts a merge, and a message from another session is not the user's approval for
it: it has refused finishes that the phase started on a yes passed on. So never
pass that yes on to the phase. Start the sub-agent `sph-finish-task` with the
`Agent` tool, from the main checkout, in the background, with this prompt:

```text
Run the finish of this task: SPHarness/sph SPHarness/scripts/finish_task.py --work-dir "<worktree>"
The user answered in the session that starts you: "<their words>". This authorizes the merge of
pull request #<P> into <base>, then the removal of the worktree, the branch and the sessions of #<T>.
```

The command keeps this short form, the one that the project's rights allow. While the
finish runs, write nothing to the phase of that task. It stops with your session, and
nothing is lost: run again, it goes on from where it was. It ends on one JSON object;
act on its `status`:

- **`done`**: show its `message`, then "After a merge";
- **`question`**: ask the user its `message` on a card, with its `answers` as the
  options, then start `sph-finish-task` again with the `run` of their answer as the
  command, and their words. A `run` that is `null` stops, and leaves everything as it is;
- **`blocked`**: send the phase the JSON object, unchanged, in an `[orchestrator]`
  message. It fixes what blocks, then asks "Finish the task?" again: a new question,
  which needs a new yes;
- **`error`**, or an answer with no JSON object: show it on a card, `Try again`, which
  starts the same finish again, or `Stop here`. When it says that another finish is
  running in the worktree, offer neither: wait for the end of that one. When the same
  error comes back, name the two ways left, below, on the card.

**When the user takes their yes back** while the finish runs, stop it first: your
sub-agent, then its `finish_task.py` if one is left ("Take an epic over", step 1, gives
the command that shows it). Then read whether the pull request was merged meanwhile, and
tell them; when it was, ask whether to clean up. Nothing else is to undo: the next finish undoes a merge of the base
that was left half done.

**When Claude Code refuses the start**, do not get the merge done another way. Tell the
user, with the one step: type here `merge pull request <P>`. These words start the
finish again. Refused again, try nothing more, and name the two ways left:

- type `finish the task` in the session of the task, which you name; a phase run as a
  process has none;
- merge the pull request on GitHub, then type here `clean up after the merge of #<P>`.
  These words start the finish again, which then merges nothing. If that fails too, the
  user types `finish the task` in the session of the task. When it has none, the clean-up
  stays in your to-dos, with the worktree and the branch, and you start it again when
  they say so: tell them.

**In the ledger** of an epic, the yes is recorded with `settle --by user` before the
start, and never marked `sent`. `withdraw` it, for no phase waits for it, once the finish
is over: `done`, `blocked`, stopped or taken back by the user, or refused twice; and
before any message to the phase. Until then it is in `unsent`, the trace of a merge
under way.

**A finish that ends with the task not merged**, and not `blocked`, leaves nothing for the
phase to do. Keep an open to-do of your own that names the task left to merge, and tell
the user; do not ask "Finish the task?" again by yourself. Their later word to merge it is
a new yes: record it on a new entry, the phase's question given again to `ask`, then
`settle`, before you start the finish. Close the to-do once the task is merged.

**A yes given in advance**, "merge it when it is ready" for instance, is recorded as an
order, in the user's words, with one `--task` for each task that they cover. Once the
phase asks, it is their answer, with no card, when these four things hold:

- the state meets each limit that their words set;
- their words are still in your conversation;
- `before_merge.py` answers `clear`;
- its `review` does not say `unreviewed`.

Else, as after a `/clear`, show the card. That yes counts for one finish of each
task. Once the finish of a task has ended with the task not merged, `blocked` or
not, it is used up for that task alone: `lift` the order, then record the same words
again for the other tasks that they cover, if any. The card is shown when the phase asks
again, for the user has not seen what was corrected since.

## After a plan

Two implementations run together when they share few files and change
different parts of them. Else the second one would be reviewed against code
that is about to change: it is held until the first one is merged. You decide
which, and never ask the user. A plan changes no code, so it is never held.

When a plan or a diagnosis is over, take the finished ones one at a time, in
the epic's order:

1. **What it will change**: the files that its story names and, in each, the
   functions or the sections.
2. **What the running implementations change**: the files and the parts that
   their stories name, since an implementation commits its code at its end
   only, and the `changed` of every running task, which
   `epic_state.py --issue <N> --task <T>` gives, one `--task` for each. For each
   shared file, read also what the running task has changed there until now,
   committed or not:
   `git -C <worktree> diff $(git -C <worktree> merge-base origin/<base> HEAD) -- <file>`.
   Leave out `docs/stories/`.

   **A story does not say which part of a shared file it changes**: ask before
   you apply the rule, by an `[orchestrator]` message that asks for the answer
   at once, with `SendMessage` ([led-phase.md](led-phase.md), "Sending"):
   - *the finished plan*, in its own session, which its launch resumes when it
     has stopped (`next_step.py --next-cmd <its phase> … --launch --led`; a
     process, `run_phase.py --resume <session_id>`);
   - *a task being implemented*, in the session of its implementation, which
     holds its story: its plan is not resumed beside it. A process in the
     middle of a turn receives nothing: the question goes at the end of that
     turn, with its next `--resume`. One that the user leads is asked too, and
     may answer late.

   The finished task is held until the answer; tell the user when it does not
   come at once.
   An answer that does not name the part leaves it unknown. Only then is the
   task held until the first one is merged; tell the user so.
3. **Then**:
   - *nothing in common*: start the implementation;
   - *few shared files, and different parts of them*: start it too, by
     yourself. Tell the user each time, with the shared files, and send each of
     the two phases an `[orchestrator]` message that names the other task and
     these files: the second one to merge merges its base first. A process in
     the middle of a turn gets it with its next `--resume`;
   - *the same functions or sections, or many of the running one's files, or a
     task planned to come after it*: hold it, say so to the user with the files
     and the task it waits for, and compare again after each merge.

An implementation counts as soon as it is started. A held one does not count.

**A held implementation that is released** was planned on a base without the
merged task: its branch lacks that code, and its story may say to create a file
that exists now. Right after its start, send it an `[orchestrator]` message: to
merge its base and to correct its story before it writes anything, with what
changed for it.

## After a merge

1. **Close the sessions** of the task that are left, not before its finish
   is over: the pull request is merged before the clean-up, which may still ask whether
   work left in the worktree can go. The finish that you ran is over when its sub-agent
   answers `done`, and it has removed the sessions of the task. One may be left, which
   its `message` names, or the one that ran the finish itself, when the user said yes there:
   that finish is over when the `last` of its session is its report. Then
   `SPHarness/sph SPHarness/scripts/close_session.py --issue <N> <id>`, the task's
   number and the `id` that
   `epic_state.py` gives: it closes a session of that task only, and
   `claude rm <id>`, which closes any, is for the user to type. The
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
4. **Close what the ledger keeps for it**: `warnings` names the orders in force
   and the open to-dos whose tasks are all over. `lift` each order that no longer
   holds, and close each to-do that is done with; the others stay.
5. Compare the held implementations again ("After a plan"), and go on with
   "The round".

## Watch

Nothing else wakes you when a phase asks or reports, when it is stuck, when a
pull request is merged or the quota runs short. So, while at least one phase runs, a script watches for you, with no
call of a model: a background command of your session (the Bash tool's
`run_in_background`), whose end wakes you.

```bash
SPHarness/sph SPHarness/scripts/epic_watch.py wait --issue <N>
```

It ends when there is something to act on, and gives every event that you have
not handled: its docstring lists what wakes you, and what is only told with the
next wake-up. Then do "The round", whose first step is `look`, and whose last
ones are `handled` and a new `wait`. An event is given again until it is
handled: one that you did not act on is never lost.

**What the phases ask and report** is recorded in the ledger by `wait` and
`look`, which read their conversations: a phase of an epic ends its turn on its
questions or its report, and sends you nothing. `wait` sees it within seconds,
then gathers what comes within 4 minutes: phases that end together wake you
once. Two messages end it at once: a question that blocks a merge, and a message
that could not be read, for nobody knows what it blocks.

- **One that is not in the ledger yet**, GitHub out of reach for instance, is
  told at once too, whole, with why: act on that text. `look` fails while GitHub
  cannot be reached. The first look that can records it, with an event that
  wakes nobody: write there what you did with it.
- **One that a phase sent you all the same**, with `SendMessage`: `look`, again
  when its turn had not ended yet, and find it in the ledger. Never type it
  there.

**Start it** when the first phase starts, and again at the end of each round,
when none runs and a phase does: `watch`, in the answers of `handled` and of
`epic_state.py`, says whether one runs on this machine. **Stop it** when no phase runs, for a pause, or
at the end, by Claude Code's own means for a background command. It lives in
your session, and stops with it.

**`replaced`**: another `wait` of the epic was started. Never start one again on
that answer. When your own newer one runs, there is nothing to do; else another
session leads the epic now: say so, and lead no more.

**An end of the watch is silent.** With nothing to tell the user and nothing
that waits for them, it writes only `·`. While a question or a to-do waits for
the user, it recalls them in one line: the notice's count per task and phase,
each task named in full ("Answer or ask"), then "answer" or "ignore for now".
That is the only reminder: none comes on a timer. During a discussion, one line at most, what arrived, without its content.
It writes more only for something new: a question, a phase that stopped or fell
silent in the middle of its work, a merge, a proposal of API mode, the return to
quota mode, an alert of the cost, a watch that can no longer read the state, the
warning of "When your conversation grows too large".

**A phase that stopped, or said nothing for one hour, in the middle of its work**
is an event, once: report it to the user, with the likely cause and what they
can do. Its reviewers run as one command, silent for up to 45 minutes: less than
an hour is no sign. When its session then dies, that is one more event: it can be
resumed at once. A phase that asked or reported waits until you write to it,
even when it talks with the user meanwhile (one that they take over, then give
back with no question left, is at work again), and one that the user leads is
theirs: neither wakes you, and Claude Code itself stops a session left idle for
8 hours, which is resumed when its answer goes. One answered in part waits too,
but the watch takes it for silent: there is nothing to report when a question of
it is open in the ledger and its last message ended a turn by saying that it
waits for that answer. In any other case, a phase cut while it recorded the first
answer for instance, the table applies. The `at` of its `last` says since
when, in UTC, and its `text` what it said:

| What they show | The likely cause | What to do |
|---|---|---|
| a tool call that waits for an approval | a permission | the user approves it, in the session of the phase |
| a usage limit | the quota | propose API mode, or to continue this phase on the credits, as [leading-a-phase.md](leading-a-phase.md), "API mode and quota mode", says; else it goes on when the limit resets: say when; then send `Go on.` |
| a run that waits for the lock | another heavy run of the machine | wait: it starts by itself |
| a command that still runs | a long command, or one that hangs | say which, since when; the user decides whether to stop it |
| an error, and the turn is over | the error | send `Go on.` once; if it comes back, the user decides |
| no session, a `stopped` one, or no `worktree` | it was closed, or the Mac restarted | "Take an epic over", step 5: it is resumed, or started again |
| nothing of that | unknown | say that you do not know, with the last thing it said |

Name a cause only when you see it: a guess sends the user looking for something
that is not there.

**A process** wakes you by an event for a silent turn only: the end of the
command that runs it wakes you by itself, and the `look` of the round records
what its turn ended on. One that ended with `ok: false` is resumed with `Go on.`, as the
table says: after the reset time for a usage limit, once for an error. When its
`error` opens with `the API credits were refused`, the user is asked first. One
whose last turn did not end, its process stopped, is resumed with `Go on.`
too: `run_phase.py` adds the two lines that tell it it was resumed, and that
its turn was cut. One `taken over` is the user's session now, and is never
resumed.

## What the user can do

At any moment, in plain words, to you or in the session of a phase: talk to a
phase, take it over, for that phase or for the whole task, and give it back
([led-phase.md](led-phase.md)). A task that they lead stays in the
count of `free`, and you ask nothing about it. They may also pause the epic,
an order like any other: you then start nothing more, let the phases that run
reach their report, stop the watch once none runs, and push the ledger, as at
any pause. And they may say "API mode", which you confirm on a card, or "quota mode", set at once
([leading-a-phase.md](leading-a-phase.md), "API mode and quota mode").

## When something stops

Nothing is lost: the state is not in your session. To go on, open the app,
then type `/sph-epic <N>` in a session on the main checkout. This needs the
computer: the phone reaches the sessions that run, and opens none.

- **You stop**, whatever the cause: your session shows offline in the app
  and on the phone. That is how the user knows it. The phases go on until
  their next question, which waits for the session that takes the epic
  over.
- **The user starts you afresh**, at any moment, warned or not: they type
  `/clear` in your session, then `/sph-epic <N>` in the same one. The phases do
  not notice it.
- **The desktop app is closed**: you stop, when you are one of its sessions, and
  they leave the phone too. The phases run outside it, and stay there. When it opens again, the app makes a session that
  it cut in the middle of a turn go on by itself: the user looks at yours before
  typing the command in a new one.
- **The Mac sleeps**: everything waits for it to wake up. Keeping it awake is
  the user's setting. After a restart of the Mac, no phase runs: "Take an epic
  over" resumes each one, with its conversation, and starts again only one
  whose conversation is gone.

## The last line of a message

A message that ends your turn ends with one of these lines when one applies:

- `Waiting for you.` — a question or a to-do waits for the user;
- `Paused: tell me to go on.` — the user asked to stop for now, and no phase
  runs;
- `The epic is over.`

Otherwise it ends on its last sentence: no line says when you will write
next, since the app shows whether your session lives. An end of the watch with
nothing to tell and nothing waiting for the user is the single `·`.

## The end

After the last merge:

1. close what the ledger still holds, the orders and the hand-over note included:
   `warnings` names the orders and the to-dos, and `epic_ledger.py summary` then
   holds nothing, no question nor instruction either. Then push it, and settle the
   document that waits;
2. say what was done, what the epic leaves to write in the project's own
   pages ([create-epic.md](create-epic.md), "At the end"), and the follow-ups that its
   tasks filed;
3. offer to close the epic's issue, and close it on the user's yes:
   `gh issue close <N>`;
4. stop the watch, and end on `The epic is over.`

## The tools

They are Claude Code's, not the harness's: a name may change, what it is for
does not. A session that lacks one of them, such as a `claude -p` run, can
create an epic, not lead it: say so, and to type `/sph-epic <N>` in a session
on the main checkout.

| For | Tool |
|---|---|
| writing to a phase, and hearing that the user takes it over or gives it back, or the answer that you asked for at once | `SendMessage` |
| hearing what a phase asks and reports | the watch |
| running a phase as a process, and hearing from it | a background command (the Bash tool's `run_in_background`) |
| the watch, and stopping it | a background command, and Claude Code's own way to stop one |
| the notice on the phone, optional: without it, the notice is the sentence alone | `PushNotification` |
