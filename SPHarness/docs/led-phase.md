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
`[orchestrator]` answer holds, for each question, by its number, one of:

```text
The user's answer: <number> — <their answer>
Settled: <number> — <the answer> — <the decision of the user that settles it, or why no other answer holds>
```

To take back a phase that the user leads, an `[orchestrator]` message holds
the user's own words, with this line:

```text
The user gives it back: "<their words>"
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
```

- The first line is one of `[phase: question]`; `[phase: report]` — the
  phase is over: what was done, what to know, the next phase or "none";
  `[phase: user leads]`, whose line ends with ` · this phase` or
  ` · the whole task`; `[phase: given back]`.
- `From the user:` is left out when they said nothing. Several questions
  are numbered.
- In the alignment check, `Story's choice: <option>` stands in place of
  `Recommended:`. The orchestrator does not show that line to the user:
  the check asks with no recommended label.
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

**An answer.** `The user's answer:` is the user's decision. `Settled:` is
the orchestrator's, and it must say what it rests on: an answer that gives
neither the user's words, nor the decision that settles the question, nor
why no other answer holds, settles nothing. Ask again, and say what is
missing. So does a `Settled:` on a question that is always the user's
(`Whose:`, above). Anything else in the message is to be taken into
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

**The user takes over** when they say so, in any words ("I take over"):

```bash
python SPHarness/scripts/led_phase.py lead --to user
```

Tell the orchestrator with `[phase: user leads]`, then ask on cards, as a
phase started by hand, first what was waiting for an answer. The
first line says what they took over: ` · this phase`, unless they said the
whole task. For the whole task, tell them in one line that they give it
back by telling the orchestrator, the only way once a later phase runs:
that one does not know the orchestrator. At the end of the phase, send the
report all the same.

**The user gives the phase back** in a plain sentence: in this session, or
by telling the orchestrator, whose message then quotes them (`The user
gives it back:`). In both cases:

```bash
python SPHarness/scripts/led_phase.py lead --to orchestrator
```

Tell the orchestrator with `[phase: given back]`, then the question that
waits, if there is one, in its form. Without the user's words, the phase
stays theirs: a line of the orchestrator alone changes nothing to who
leads, and you tell it so. The same holds for a phase that was already at
work with the user when its first `[orchestrator]` comes: without their
words, run `lead --to user`, and go on as before.

**Sending.** The end of your turn wakes nobody, and a card keeps the turn
open. So when an `[orchestrator]` message gave an address, each question and
each report is sent there with `SendMessage`, in its form, and ends the turn
as well: receiving it twice costs nothing. The address is the last one
received: another session may lead since.

- A take-over, a give-back and the report of a phase that the user led
  are sent at once, before any card.
- A remark is sent at once when a question waits for the orchestrator: the
  question again, in its form, with the remark under `From the user:`.
  With no question waiting, go on with your work: the next message repeats
  it.
- When `SendMessage` fails, send it to the `from-name`, then to the `from`,
  of the orchestrator's last message: its session may have a new name. When
  that fails too, end the turn on it: the orchestrator looks at its phases
  from time to time.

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

`--model <id>` runs it on another model than its agent's. Read `launch_error`:
when it is not `null`, nothing started, and it says why — another open session
has your name, for instance, and the questions would go to it. When `message`
says that a session of the phase is already running, do not start a second one:
both would commit in the same worktree.

**Receive and answer.** Its questions and its reports come as messages, which
wake you. Answer with `SendMessage`, to the name of its session, which its
message gives.

**As `claude -p`**, with no session to see nor to join: prepare the phase by
the same scripts, with `--no-launch` for the first one and without `--launch`
for a later one, then run it in the task's worktree:

```bash
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=3600000 \
    claude -p --agent sph-<phase> --output-format json '<message>'
```

Its first message is `[orchestrator]`, then `Start the <phase> phase.`. The
field `result` of its JSON is the last message of its turn; keep its
`session_id`, and answer with the same command, `--resume <session_id>` and
the answer. The message goes in single quotes, a `'` in it written `'\''`: in
double quotes, the shell would run what it holds in backticks. The variable
counts in the answers too: such a run waits for the reviewers that the phase
started, 10 idle minutes by default, when their script may run 45
(`SPHarness/scripts/run_reviewers.py`).

Claude Code puts text of its own around a message: your line is recognised on
any line of it.

**A last message that opens on none of the four lines** means that the
phase still works, its reviewers for instance: wait, and answer nothing. A
`claude -p` run that ended so is resumed with `[orchestrator]` and
`Go on.`.

**What you may answer alone.** Two cases only:

- a decision that the user already took — in the epic, in the issue, in an
  answer — settles the question: name it;
- only one answer is sensible: say why the others do not hold.

Everything else, and any doubt, is the user's, whatever `Whose:` says.
Reword the question for them: short, with your own recommendation and why.
Pass their answer on with `The user's answer:`, or have the phase ask, with
`[orchestrator: ask the user]`. The alignment check is asked with no
recommendation, and each of its questions keeps the words that open it,
however you reword the rest: they tell the user that it is the last check,
and how far it goes.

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
  removes the session of its plan, as by hand. No led phase closes itself: you
  close the one that ran the finish, with the command of its report, once the
  task is merged, for the user may want to read it until then. The sweep of the
  sessions whose worktree is gone leaves it to you.
- A session opened by hand in the worktree is in no record, and a `--launch`
  does not see it. `--led` does, when its name says the phase.
- In a folder that Claude Code was never told to trust, no hook runs: the
  phase still asks in the form, as its prompt says, with nothing to refuse
  a card.
