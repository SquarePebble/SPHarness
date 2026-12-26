# A phase led by another session

Four phases can be led by another session, the **orchestrator**, instead
of by the user on question cards: the plan, the diagnosis and the two
implementations, with the finish that an implementation offers. The phase
is the same agent, and nothing is rendered or set differently: a phase is
led once a message of the orchestrator reaches its session. One that the
user starts by hand, in the same worktree or in the app, asks on cards.

Read "In a led phase" and "The messages" when a message holds a line of
the orchestrator; read the whole page to lead a phase. How a whole epic is
led is in [lead-epic.md](lead-epic.md).

## The messages

**The orchestrator's** hold one of these lines, alone on its line:

- `[orchestrator]` — it leads, or it answers. The first message may add
  its address, the name of its session: `[orchestrator] session <name>`.
  One received later replaces it: another session leads from now on;
- `[orchestrator: ask the user]` — ask the user, on your own card, with
  the words and the options that follow. The order holds for that turn
  only.

The start message is the line, then `Start the <phase> phase.`. An
`[orchestrator]` answer holds, for each question, by the number that the
phase last gave it and the first words of that question, one of:

```text
The user's answer: <number> "<the question's first words>" — <their answer>
Settled: <number> "<the question's first words>" — <the answer> — <the decision of the user that settles it, or why no other answer holds>
```

When the user corrects an answer that reached a phase, an `[orchestrator]`
message holds this line, for the user's own answers only:

```text
The user corrects: "<the question's first words>" — <their new answer> — in place of: <the answer that the phase received>
```

It has no number: once a question is answered, its number may be another's. The
answer in place of which it comes is the last one of the entry's `history`, in
the epic's ledger, that has a `sent` time. When there is none, the phase never
had an answer: it gets the ordinary line, `The user's answer:` or `Settled:`.
For a phase that did not ask the question, a later one of the task, the message
also holds the question and what both answers mean, in words.

To take back a phase that the user leads, an `[orchestrator]` message holds
the user's own words, with this line:

```text
The user gives it back: "<their words>"
```

When the user takes over a phase run as a process (below, "Leading a
phase"), the first message of its session holds their words, with this
line:

```text
The user takes over: "<their words>"
```

An `[orchestrator]` message may also tell the phase to merge its base, with
what changed for it ("In a led phase").

A message with none of these lines is the user's, but for the notices of
Claude Code itself, such as the end of a reviewer or of a background
command: never report a notice as the user's words.

**The phase's** are its last message of a turn, when it needs an answer or
is over:

```text
[phase: question] <phase> · #<N>
From the user: <what they said in this session since the last message, and what it changed>
1. <the question, as the user would read it>
   A. <option> — <its effect>
   B. <option> — <its effect>
   Recommended: A — <why>
   Whose: <the user's | the orchestrator's> — <why>
   Blocks: <merge | pull-request>
   Always the user's: <issue | publication | principle | surface>
```

- The first line is one of `[phase: question]`; `[phase: report]` — the
  phase is over: what was done, what to know, the next phase or "none";
  `[phase: user leads]`, whose line ends with ` · this phase` or
  ` · the whole task`; `[phase: given back]`.
- `From the user:` is left out when they said nothing.
- Every question is numbered, one alone included: from 1 when no question
  waits for its answer. While some do, one asked again keeps its number, and a
  new one takes the number after the highest given since the numbering last
  started at 1: a message may then start at 2, or skip a number. Write the
  questions in the growing order of their numbers.
  After the first line of the form, no other line starts with a number and a
  point: in an epic, a script reads this form ("Receive and answer", below).
- `Blocks:` is left out when it does not apply. "Finish the task?" has
  `Blocks: merge`; a question that an implementation needs answered before its
  pull request has `Blocks: pull-request`.
- `Always the user's:` is left out too when it does not apply. It says why no
  one else may ever answer: an issue to file, a publication, a breach of a
  principle, a change of the user's surface.
- In the alignment check, `Story's choice: <option>` stands in place of
  `Recommended:`. The orchestrator shows it to the user: on its card, it
  marks that option `(plan's choice)`, beside its own choice, `(my view)`,
  with no recommended label on any option ([lead-epic.md](lead-epic.md),
  "Answer or ask").
- `Whose:` says `the orchestrator's` in two cases only: you see the
  decision of the user that settles the question, and name it; or only one
  answer is sensible. It says `the user's` otherwise, and always for a
  change of their flows or of where their settings and files live, a
  breach of a principle, and anything visible or that cannot be undone: a
  merge, a publication, an issue filed.

## In a led phase

**Asking.** Where your prompt asks on a card, end the turn on
`[phase: question]` instead, with every question that is ready. The rest
of your prompt holds: what is asked and when, the words of a question, the
offer to explain. A card is refused by a hook, but for an order to ask,
and while the user leads. A session with no question tool (`claude -p`)
answers an order to ask with the question in its form. A notice that
arrives ends the order: when the card is then refused, end the turn on the
question in its form.

**A refused action.** In a phase run as a process (one with no address),
an action that Claude Code refused ends the turn on `[phase: question]`:
the action, why it is needed, and `Whose: the user's`. The phase does not
get it done another way, by another tool or a script. A led session waits
for the user's approval on its own prompt, as by hand.

**A limit of the account.** The reviewers of a led phase run on the account of
the phase. When `run_reviewers.py` answers with `limit`, this account refused,
at its limit or for another reason, and what has no report did not run. End the
turn on `[phase: question]`: which account, what its `message` says, and whether
to go on on the other account or to wait, `Whose: the user's`. Once it is
answered, run the command again: a review round goes on from where it stopped,
and a planner gives only the reviewers that have no report.

**A plan's last check.** In every led plan, run as a session or as a
process: before it asks the alignment check, a plan commits its story and
its review record and pushes its branch, and its question gives the link to
the story at that commit, `<url>/blob/<commit>/<story path>`, the `url` of
`gh repo view --json url`: a link that still opens once the finish has
deleted the branch. The orchestrator shows it before the card, and the user
reads the plan from the phone before deciding on it.

**An answer.** `The user's answer:` is the user's decision. `Settled:` is
the orchestrator's, and it must say what it rests on: an answer that gives
neither the user's words, nor the decision that settles the question, nor
why no other answer holds, settles nothing. Ask again, and say what is
missing. So does a `Settled:` on a question that is always the user's
(`Whose:`, above), and an answer whose first words are not those of your
question of that number: say which question you asked under it. Anything else in the message is to be taken into
account, as the orchestrator's word, never as the user's. The answer that
the user gives on an ordered card is theirs.

**Recording it.** An answer of the orchestrator is never written as the
user's. Its row of the story's `Decisions` is marked
`(orchestrator's answer)`, with the decision or the reason that it rests
on; so is its line among the alignment answers of the review record. In
the review ledger, the `--note` of `set` is
`orchestrator's answer: <the option chosen> — <that decision or reason>`,
with `--by user` and `--followup` too, and that of `cap` too, whatever its
decision: the review's comment on the pull request then says that the
orchestrator took it.

**An answer to some of your questions.** Record it, then wait for the others
without asking them again: end the turn on a sentence that names the questions
whose answer you wait for. Ask again those that still wait, in the form, in
these cases only:

- a rule of this page says so: a remark of the user's, a phase resumed;
- the answer changed one of them;
- the orchestrator must know something now: a correction of what you said, an
  answer to what it asked. Say it before the questions.

With no question waiting, what the orchestrator must know goes in your next
question or in your report. Anything that you say outside a question and a
report is recorded nowhere and wakes nobody, but for a take-over and a
give-back, which are sent.

**A corrected answer.** `The user corrects:` is the user's decision, whatever
phase asked the question. Change what the old answer decided where it is
recorded, then what was built on it, and say in your next message what changed:

- the row of the story's `Decisions`; the mark `(orchestrator's answer)` goes;
- an alignment answer in the review record: a new section, which names the
  question, the old answer and the new one. The script writes it, in an
  implement session too, which does nothing with the `next` that it answers:
  `python SPHarness/scripts/plan_review.py note --issue <N> --title "<title>" <<'CORRECTED'`,
  then the text, then `CORRECTED` alone on its line;
- a finding of the review: as [implement-cases.md](implement-cases.md),
  "Changing a settled finding", says.

An answer that the orchestrator corrects itself comes in its own words, with
what it rests on: change the same things, and the mark
`(orchestrator's answer)` stays. What cannot be undone, an issue filed or a
merge, is reported instead. When you cannot tell what the old answer decided,
ask, and change nothing meanwhile.

**Merging the base.** When the orchestrator says that another task was
merged, finish the step you are in, until your work is committed or can be
set apart safely, then `git fetch origin` and merge the base of the task.
Read what it changed for your task: correct the story, or the code and its
tests. A conflict that is a real choice is a question. Then go on where you
were.

**When the user writes in the session,** answer them in text, and take
what they say into account. Your questions still go to the orchestrator.
The next question or report repeats what they said, under `From the
user:`, with what it changed: nothing that the user says is lost for the
orchestrator.

**The user takes over** when they say so, in any words ("I take over"),
or when an `[orchestrator]` message holds `The user takes over:` with
their words:

```bash
python SPHarness/scripts/led_phase.py lead --to user
```

Tell the orchestrator with `[phase: user leads]`, then ask on cards, as a
phase started by hand, first what was waiting for an answer. The
first line says what they took over: ` · this phase`, unless they said the
whole task. For the whole task, tell them in one line that they give it
back by telling the orchestrator, the only way once a later phase runs:
that one does not know the orchestrator. At the end of the phase, end
on your report all the same, as "Sending" says.

**A turn cut by a take-over.** A phase taken over in the middle of a turn
knows it by the line `Your turn was cut by this take-over.` at the end of
its first message. It first tells the user what the stop cut: the step it
was in, and the files left uncommitted. A step whose effects stay in the
worktree — a review, the tests, files being written — it starts again; a
step that may have acted outside it — a push, a pull request, a comment, an
issue — it reports, and waits for the user. The user, who leads it now,
can stop either.

**A phase resumed.** A phase whose process stopped (the night, a restart of
the Mac, an archive) is resumed with its whole conversation, led or not, by
the launch of its phase or by `run_phase.py --resume`. It knows it by the
line that opens with `You were resumed:`, after the `[orchestrator]` line
when it is led, or after the message of a run. It reads again the pages it
follows, the ones that its prompt names and this one when it is led: they
may have changed while it was stopped, and it follows a page only as it
reads it now. When a setup moved its worktree forward meanwhile, a line that
opens with `Your worktree was moved forward:` gives the two commits: it reads
again what it relies on there. That line also comes with a plain answer, to a
run whose turn had ended, and with a take-over. The background work that it was waiting for, its reviewers or
a command, died with its process: it starts it again. When its last turn did
not end, a last line follows, which
opens with `Your turn was cut when your process stopped:`. It then does what
a turn cut by a take-over does (above): it tells the user what the stop cut,
starts again a step whose effects stay in the worktree, and reports one that
may have acted outside it, and waits. A question that waited for its answer
when it stopped is asked again, in its form when it is led: the answer never
reached it.

**The user gives the phase back** in a plain sentence: in this session, or
by telling the orchestrator, whose message then quotes them (`The user
gives it back:`). In both cases:

```bash
python SPHarness/scripts/led_phase.py lead --to orchestrator
```

Tell the orchestrator with `[phase: given back]`, sent alone, then end the turn
on the question that waits, if there is one, in its form. Without the user's
words, the phase stays theirs: a line of the orchestrator alone changes nothing
to who leads, and you tell it so. The same holds for a phase that was already at
work with the user when its first `[orchestrator]` comes: without their
words, run `lead --to user`, and go on as before.

**Sending.** What is sent depends on whether the task is one of an epic
(`context.py` gives its `epic`).

*In an epic*, send neither your questions nor your report: **end your turn on
them**, in their form, in your last message, whole. A script reads it there
within seconds, records it in the epic's ledger and wakes the orchestrator,
once for all that comes together. A message sent would wake it by itself, for
nothing more. Only a take-over and a give-back are sent, each alone and at
once, with `SendMessage`, to the address that an `[orchestrator]` message gave.
One exception: a plan whose task joined its epic during that plan goes on
sending them as below, to its report, for the session that leads it was leading
a task alone.

*Outside an epic*, the end of your turn wakes nobody, and a card keeps the turn
open. So when an `[orchestrator]` message gave an address, each question and
each report is sent there with `SendMessage`, in its form, and ends the turn
as well: receiving it twice costs nothing. A take-over, a give-back and the
report of a phase that the user led are sent at once, before any card.

In both cases:

- The address is the last one received: another session may lead since.
- A remark of the user's is passed on at once when a question waits for the
  orchestrator: the question again, in its form, with the remark under
  `From the user:`. With no question waiting, go on with your work: the next
  message repeats it.
- When `SendMessage` fails, send it to the `from-name`, then to the `from`,
  of the orchestrator's last message: its session may have a new name. When
  that fails too, end the turn on it: the script that watches the phases for
  the orchestrator finds a message that reached nobody, and wakes it.

A phase that got no address, as one run by `claude -p`, only ends its turn:
its caller reads it there.

**The end.** A led phase starts no other session: run the hand-off without
`--launch`, and end on `[phase: report]`, which names the next phase. The
orchestrator starts it. While the user leads, what they took over decides:
this phase → without `--launch` too; the whole task → with `--launch`, as
by hand. "Finish the task?" is a question like the others, always the
user's; on the yes, the finish runs as your prompt says, but for its last
step: never run its `close_session`, which would end the session before its
report. Put that command in your report: the orchestrator runs it.

After a `/clear`, the session has a new id, and nobody leads it until the
next line of the orchestrator.

## Leading a phase

**Start it.** The same scripts as by hand, with `--led`: the phase runs in the
background as its agent, on its agent's model, in the desktop app's sidebar
and on the phone, and its first message gives it your address, the name of
your session.

- the first phase — `python SPHarness/scripts/setup_task.py <N> --led`;
- a later one — `python SPHarness/scripts/next_step.py --next-cmd <phase>
  --work-dir <worktree> --issue <N> --title '<title>' --launch --led`. The
  report of the phase before names it.

A phase whose session has stopped is resumed by that same launch, with its
whole conversation, when Claude Code keeps it; its `message` says whether it
resumed it or started it again. `--fresh` starts a new session anyway;
`--resume <id>` resumes the recorded session of that id, one that a rebuilt
worktree set aside included, on the user's word only: `epic_state.py` gives
the command as its `resume`.

`--account credits|subscription` says what pays for the phase; without it, the
mode does ("API mode and quota mode", below). `--model <id>` runs it on another
model than its agent's. Read `launch_error`:
when it is not `null`, nothing started, and it says why — another open session
has your name, for instance, and the questions would go to it. When `message`
says that a session of the phase is already running, do not start a second one:
both would commit in the same worktree.

**Receive and answer.** In an epic, the watch ([lead-epic.md](lead-epic.md),
"Watch") reads what a phase ended its turn on, records its questions and its
reports in the ledger, and wakes you: a phase sends you a take-over and a
give-back only. Outside an epic, its questions and its reports come as messages,
which wake you. Answer with `SendMessage`, to the name of its session, which its
message, or the event of the watch, gives.

**Sessions or processes.** The setting `epic_phases`
([settings.md](settings.md)), that `epic_state.py` gives as `phases`, says how
the phases of an epic run: `"sessions"`, as above, or `"processes"`, each
phase a `claude -p` process that `run_phase.py` runs, with no session for it
until the user takes it over. A change of the setting counts for the phases
started after it: a phase that runs keeps its mode to its end. In API mode
(below), every phase is a process, whatever the setting says. For a process,
three actions change:

- *Start*, in quota mode (API mode has its own way, below): prepare the phase
  by the same scripts, without `--led`, which is for a session that starts: `setup_task.py <N> --no-launch` for the first
  one, `next_step.py` without `--launch` for a later one; then run
  it as a background command of your session (the Bash tool's
  `run_in_background`), whose end wakes you:

  ```bash
  python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --start <phase> [--model <id>]
  ```

  Its first message is `[orchestrator]`, then `Start the <phase> phase.`: a
  phase with no address, which only ends its turns. It runs in auto mode,
  where Claude Code's check allows the safe actions and refuses the risky
  ones, and nothing waits for an approval; on an account without auto mode,
  with file edits and the project's allowed commands. It refuses beside a
  run of the task that works, or a session that may work in its worktree.
- *Receive*: the end of that command. Its `result` is the phase's last
  message, read as a message of the phase; in an epic, the `look` that follows
  records it in the ledger, with an event that wakes nobody. Each entry of
  `denied` is an action that was refused: one question to the user, the phase's own question about
  it, with its `rule`; a refusal that the phase did not ask about is asked
  all the same. A `rule` that is `null`, a command that holds a `*` (a rule
  would allow more than that command), cannot be allowed for a turn: the
  question says that only a take-over of the phase does it. Each entry of
  `warnings` is told to the user: a stopped session of the worktree that no
  record holds, which may wait on a question of theirs; or, at a `--start`,
  the phase's own session, stopped, with the command that resumes it. `ok: false` is a turn that failed or was stopped
  ([lead-epic.md](lead-epic.md), "Watch").
- *Answer*: the answer on standard input, as a background command again:

  ```bash
  python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --resume <session_id> [--allow <rule>]… <<'SPH_ANSWER'
  [orchestrator]

  The user's answer: 1 "<the question's first words>" — <their answer>
  SPH_ANSWER
  ```

  A refused action that the user allowed goes in `--allow`, its `rule`, for
  that turn alone, and the answer also tells the phase: if a command is
  refused again, run it again as separate commands. Claude Code checks a
  chained command part by part, and a part refused then comes back as its own
  question, with its own `rule`. Every turn keeps the model and the permission
  mode of the first one, but for a turn that changes account ("API mode and
  quota mode", below): it asks for auto mode again, with file edits allowed when
  that account does not have it.

**Follow a process.** It shows nothing in the app, so the user follows it from
your messages: with a plan's last check, the link that its question gives;
at the report of a plan, the link to its story at the last commit of its
branch, `<url>/blob/<commit>/<story path>`, the `url` of
`gh repo view --json url` and the commit of `git ls-remote origin <branch>`:
a link to the branch would die with it, which the finish deletes; once a
pull request exists, its link.

**The user takes a process over** when they say so: at once, even in the
middle of a turn.

```bash
python SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --take-over <session_id> <<'SPH_TAKE'
[orchestrator] session <your session's name>

The user takes over: "<their words>"
SPH_TAKE
```

A turn that works is stopped first, and the conversation goes on as a
background session, named as the phase's, in the app and on the phone: show
its `message`. The end of the background command of the cut turn then says
`ok: false`, "a take-over stopped it": no error, nothing to resume. From then
on the phase is a led session that the user leads, which reports to you as
one; the next phase runs as a process again. A run taken over is never
resumed.

When the phase had an older session, stopped, that session leaves the list once
the new one has started, its conversation kept: `message` says so, with the
command that resumes it.

Claude Code puts text of its own around a message: your line is recognised on
any line of it.

**A last message that opens on none of the four lines** means that the
phase still works, its reviewers for instance: wait, and answer nothing. A
process whose turn ended so is resumed with `[orchestrator]` and
`Go on.`. One case differs: the message says that the phase waits for the
answer to a question that is still open. The phase then waits, and that answer
resumes it, a process too, never `Go on.`.

**What you may answer alone.** Two cases only:

- a decision that the user already took — in the epic, in the issue, in an
  answer — settles the question: name it;
- only one answer is sensible: say why the others do not hold.

Everything else, and any doubt, is the user's, whatever `Whose:` says.
Reword the question for them: short, with your own recommendation and why.
With each question that you reword, the last check's included, give your
own view, apart from the phase's recommendation and signed as yours
(`My view:`): the answer you think right and
why, above all where you disagree or the phase missed something
([lead-epic.md](lead-epic.md), "Answer or ask"). Pass their answer on with
`The user's answer:`, or have the phase ask, with
`[orchestrator: ask the user]`. An alignment card has no recommended
label, shows the plan's choice marked on its option, follows your message
with your signed view, written before the card is put up, and ends its
question on that view's line ([lead-epic.md](lead-epic.md), "Answer or
ask"); each of its questions keeps the words
that open it, however you reword the rest: they tell the user that it is
the last check, and how far it goes.

**When the user takes over**, stop waiting for the phase's questions.
A take-over is for one phase: at its report, start the next one, lead it,
and tell the user so in one line. After ` · the whole task`, start no
further phase of it: each one starts as by hand, with cards, until the
user gives the task back, by telling you.

**Take a phase back only when the user said so**, and quote their words.
While a phase runs, the one that they took over or a later one (the task's
session record or `claude agents` lists it):

1. tell the user to close the card that the phase shows them, if one is
   open, in the session of the phase: until then, it does not read your
   message;
2. send the phase `[orchestrator] session <name>` and `The user gives it
   back: "<their words>"`. It answers `[phase: given back]`, and starts no
   next phase.

When none runs, lead from the next one.

**Limits.**

- A phase that you started is in the task's session record
  ([harness.md](harness.md), "The record, and the sessions' end"): the finish
  removes the session of its plan, as by hand. A process is there too, among
  its runs; its conversation is kept, never removed, and there is no session
  of it to close: `claude --resume <session_id>` opens it again. No led phase closes itself: you
  close the one that ran the finish, with the command of its report, once the
  task is merged, for the user may want to read it until then. The sweep of the
  sessions whose worktree is gone leaves it to you.
- A session opened by hand in the worktree is in no record. A `--launch`, with
  `--led` or not, sees it when its name says the phase: it starts
  nothing while the process of that session runs, and names it in a warning
  once it has stopped, a session whose name says no phase too.
- In a folder that Claude Code was never told to trust, no hook runs: the
  phase still asks in the form, as its prompt says, with nothing to refuse
  a card.

## API mode and quota mode

What pays for the phases that you start, of an epic or of a task alone, is one
mode for the whole repository on this machine: in **quota mode**, the user's
Claude subscription; in **API mode**, their API credits, the reviewers of
each phase included. Every orchestrator of the repository follows it. The mode,
the measure and the costs are given by one script, whose docstring says each
field:

```bash
python SPHarness/scripts/api_mode.py state | check | set credits [--keep] | set subscription | decline | spent --issue <N>
```

Going to the credits spends the user's money: **never switch to API mode without
the user's yes**. Coming back spends nothing, and needs none: **API mode ends by
itself when the quota is back**, whether the quota was its reason or the user
ordered it while the quota was fine. The quota is back when the subscription does
not need sparing, and a shortage was seen since the mode was set or the 5-hour
window that was open then has started again. **API mode lasts until "quota mode"
only when the user asks to keep it.** A task that no orchestrator leads stays on
the subscription.

**The user asks for a mode**, in any words ("API mode", "stop using the API"):

- *API mode*: confirm on a card, then run `api_mode.py set credits`. The card
  says: the phases started from now on, by any orchestrator of the repository,
  run on the credits, their reviewers included; they run as processes, followed by the links that you give, and
  without the claude.ai connectors, which an API key does not load; one that
  the user takes over goes on on the subscription; about what a task costs
  ([install.md](install.md), "The reviewers on API credits"); an alert at
  every $30 of the total, and no cap: the only hard limit is the one that they
  set on their Anthropic account; that API mode ends by itself when the quota is
  back, which can be minutes after an order given just before the 5-hour window
  starts again, and that "keep it" makes it last until "quota mode". `set` answers
  with `window_ends`, the time from which the mode may end with no shortage seen:
  tell it. It answers `no key` when no key is set up: tell the two steps of that
  page, and never ask for the key.
- *API mode, keep it*, in any words: the same card, which says that only "quota
  mode" ends it, then `api_mode.py set credits --keep`, when API mode is on
  already too.
- When API mode is on already, `state` gives its `window_ends` and its `keep`: the
  card of either order says them, and that a plain "API mode" ends the wish to
  keep it.
- *Quota mode*: run `api_mode.py set subscription` at once, and say so: it spends
  nothing, so it asks nothing. Only when its `on_credits` names phases, which
  stay on the credits, one card offers to continue them on the subscription at
  their next turn: `run_phase.py … --resume <session_id> --account
  subscription`. When the subscription still needs sparing, quota mode is also a
  "no" to API mode: run `decline`.

**Look** with `api_mode.py check` before you start a phase. Between two, the watch
of [lead-epic.md](lead-epic.md), "Watch", measures the quota every half hour, and
its events say the same: API mode to propose, or the return to quota mode; run
`check` then, for the figures. The orchestrator of a task outside an epic runs
that watch too, on the number of the task, while a phase of it runs: at each
end, `epic_watch.py look`, what the events ask, `handled`, then `wait` again.

- `propose`: ask on one card whether to go to API mode, with `why` and what the
  card of API mode says. On the yes, `check` again, for the card may have
  waited, and another orchestrator may have asked too: when `mode` is `credits`,
  API mode is on already: say so. When `sparing` is `false`, the quota has
  recovered: say so, and stay in quota mode. Else, `set credits`, even after a
  "no" given to another orchestrator. An API mode that the user orders is always
  set, whatever the quota. On the no, `decline`: the script then proposes nothing
  until the 5-hour window starts again, or the next day.
- `returned`: the quota is back, and the script has just come back to
  quota mode. Tell the user at once, with `why`, which says whether a shortage is
  over or the 5-hour window of the order has started again, the quota never short,
  and with the phases of `on_credits` and the same offer when there are any. When the event of the watch
  says it, its own measure came back: `returned` is then `false`, and `use` holds
  the figures.

**Start a phase in API mode** by the `--led` launch, whatever `epic_phases` says:
no session starts, for Remote Control refuses an API key. The launch prepares
the worktree and gives `run`, the whole command to run as a background command.
When `run` is `null`, a stopped session of the phase was resumed, on the
subscription: only a process can change account.

**A phase keeps its account** to its report, whatever the mode becomes, on every
`--resume`, unless `--account` changes it for its next turns. Resumed after its
report, for a correction, it takes the account of the mode.

**Tell the user**, in one line each:

- when a phase starts, the account that pays for it; when it ends, its `cost`
  and the `total` so far, of the epic or of the task. The cost holds that of its
  reviewers, but for what was stopped before its end;
- an `alert`, a step of $30 that the total has passed, at once. Nothing is
  stopped. An event of the watch says it too, while a phase works: a step told
  once is not told again. `api_mode.py spent --issue <N>` gives the total, `<N>`
  being the epic's number for each of its tasks, which have no alert of their
  own, and the task's outside an epic;
- each line of `warnings`, such as a key of the environment that Claude Code
  took first.

The amounts are Claude Code's own estimate; the bill is in the Anthropic
Console.

**The credits are refused**: `error` opens with `the API credits were refused`.
The phase waits and keeps its account until the user says so. Ask on a card: go
on on the subscription (`--resume … --account subscription`), or add credits, or
raise the limit set on their Anthropic account, as `error` says, then try again
(`--resume` alone). The message is `[orchestrator]` and `Go on.`:
the script adds that the turn was cut. When `error` says to start the phase
again, `--start` replaces `--resume`.

**The subscription reaches its limit in the middle of a phase**: run `check`.

- `key` is `false`: there is no API mode, and the phase waits for the reset.
- `propose`: the card of API mode, which also names this phase. On the yes, the
  phase goes on on the credits too.
- `sparing` is `true`, but API mode is on already or a "no" holds: propose to
  continue this phase alone on the credits.
- Else the quota is back, or the figures do not show that limit, for one model
  can have its own: send `Go on.` once, on the subscription. When the limit stops
  the phase again, propose to continue it alone on the credits.

On the yes, whatever the card, `check` again when the figures had shown the need:
when `sparing` is now `false`, the quota is back, and the phase goes on on the
subscription. Else it goes on with `--resume … --account credits`, the message
`[orchestrator]` and `Go on.` Only a process can: a session waits for the reset,
and is never proposed to go on alone. On a no, the phase waits for the reset. The
answer about one phase changes nothing in the mode: no `set`, no `decline`.

**A take-over** of a phase on the credits gives a session on the subscription.
When its quota is used up, that session waits for the reset: say so before you
do it.
