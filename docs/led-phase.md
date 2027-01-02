# A phase led by another session

Four phases can be led by another session, the **orchestrator**, instead
of by the user on question cards: the plan, the diagnosis and the two
implementations. The finish that an implementation offers is then run by the
orchestrator, where the user says yes ("The end", below). The phase
is the same agent, and nothing is rendered or set differently: a phase is
led once a message of the orchestrator reaches its session. One that the
user starts by hand, in the same worktree or in the app, asks on cards.

Read this when a message holds a line of the orchestrator, `[orchestrator]`
or `[orchestrator: ask the user]`. To lead a phase from another session, read
[leading-a-phase.md](leading-a-phase.md); how a whole epic is led is in
[lead-epic.md](lead-epic.md).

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

When the user takes over a phase run as a process
([leading-a-phase.md](leading-a-phase.md), "The user takes a process over"),
the first message of its session holds their words, with this line:

```text
The user takes over: "<their words>"
```

An `[orchestrator]` message may also tell the phase to merge its base, with
what changed for it ("In a led phase"), or give it the JSON object of a finish that
is blocked ("The end").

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
   Why asked: <what happened, and why the question exists>
   Recommended: A — <why>
   Whose: <the user's | the orchestrator's> — <why>
   Blocks: <merge | pull-request>
   Always the user's: <issue | publication | principle | surface | merge>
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
  point: in an epic, a script reads this form
  ([leading-a-phase.md](leading-a-phase.md), "Receive and answer").
- `Why asked:` is one line for each question, its own, in a turn that asks
  several too: what happened, and what makes it a choice, for someone who has read
  neither the story nor the code. The orchestrator explains the question to the
  user from it.
- `Blocks:` is left out when it does not apply. It says what waits for the
  answer, never who gives it: a question that holds the merge has
  `Blocks: merge`; one that an implementation needs answered before its
  pull request has `Blocks: pull-request`.
- `Always the user's:` is left out too when it does not apply. It says why no
  one else may ever answer: an issue to file, a publication, a breach of a
  principle, a change of the user's surface, a merge.
- "Finish the task?" always has the three lines: `Whose: the user's`,
  `Blocks: merge` and `Always the user's: merge`.
- The question of an abandon (`/sph-abandon-task`, and the end of a diagnosis with
  no fix) is always the user's too: it destroys a branch and closes a pull
  request. It has `Whose: the user's` and `Always the user's: publication`, for
  others see what it closes.
- In the alignment check, `Story's choice: <option>` stands in place of
  `Recommended:`. How the orchestrator shows it:
  [explained-cards.md](explained-cards.md).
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

**A plan's alignment check.** In every led plan, run as a session or as a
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
question or in your report, unless its message asks for the answer at once
("Sending", below). Anything that you say outside a question and a
report is recorded nowhere and wakes nobody, but for a take-over, a
give-back and such an answer, which are sent.

**A corrected answer.** `The user corrects:` is the user's decision, whatever
phase asked the question. Change what the old answer decided where it is
recorded, then what was built on it, and say in your next message what changed:

- the row of the story's `Decisions`; the mark `(orchestrator's answer)` goes;
- an alignment answer in the review record: a new section, which names the
  question, the old answer and the new one. The script writes it, in an
  implement session too, which does nothing with the `next` that it answers:
  `SPHarness/sph SPHarness/scripts/plan_review.py note --issue <N> --title '<title>' <<'CORRECTED'`,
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
SPHarness/sph SPHarness/scripts/led_phase.py lead --to user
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
SPHarness/sph SPHarness/scripts/led_phase.py lead --to orchestrator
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
nothing more. Only three things are sent, each alone and at once, with
`SendMessage`, to the address that an `[orchestrator]` message gave: a take-over,
a give-back, and the answer to an `[orchestrator]` message that asks for it at
once, such as which part of a file your task changes. After that answer, go on
with your work; a phase that waited on a question ends its turn on that
question again, in its form, and one that was over, on its report again. So it
does after a message that asks nothing, such as one that names another task and
the files that it shares with yours. A process, which has no address, gives the answer in its last message, before its
question or its report.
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
by hand.

"Finish the task?" is a question like the others, always the user's, but the
orchestrator runs the finish on their yes:

- **You start the finish only on the user's own yes in this session**, typed, or given
  on a card of yours. It then runs as your prompt says, but for its last step: never run
  its `close_session`, which would end the session before its report. Put that command in
  your report: the orchestrator runs it. The `close_session` of an abandon goes in the
  report the same way.
- **A yes that the orchestrator passes on starts nothing**, `The user's answer:`
  included: Claude Code may refuse a merge whose yes was not given in the session that
  starts it. Ask the question again, in its form, and say before it that the orchestrator
  runs the finish ([lead-epic.md](lead-epic.md), "Before a merge").
- **An `[orchestrator]` message that holds the JSON object of a blocked finish** says what
  blocks: do [implement-cases.md](implement-cases.md), "A finish that is blocked or asks",
  down to the same question again.

After a `/clear`, the session has a new id, and nobody leads it until the
next line of the orchestrator.
