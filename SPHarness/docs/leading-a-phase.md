# Leading a phase from another session

Read this when you lead a phase from another session: a plan, a diagnosis or
an implementation, of a task alone or of an epic. You are its
**orchestrator**. Read [led-phase.md](led-phase.md), "The messages", first:
the lines that you write, and those that the phase answers. How a whole epic
is led is in [lead-epic.md](lead-epic.md).

## Leading a phase

**Start it.** The same scripts as by hand, with `--led`, always: it says that
your session leads the phase, and nothing else. Whether a session then starts,
or the answer gives a `run` command for you to run, follows `epic_phases` and
the mode ("Sessions or processes", below). A session runs in the background as
its agent, on its agent's model, in the desktop app's sidebar and on the phone,
and its first message gives it your address, the name of your session. The
desktop app cannot start it in your place: it lets a session start one in
another folder only on the user's own message, each time, and never on a
stronger model.

- the first phase — `SPHarness/sph SPHarness/scripts/setup_task.py <N> --led`;
- a later one — `SPHarness/sph SPHarness/scripts/next_step.py --next-cmd <phase>
  --work-dir <worktree> --issue <N> --launch --led`. The
  report of the phase before names it.

A phase whose session has stopped is resumed by that same launch, with its
whole conversation, when Claude Code keeps it; its `message` says whether it
resumed it or started it again. `--fresh` starts a new session instead, never
beside a run of the task that works; `--resume <id>` resumes the recorded
session of that id, one that a rebuilt worktree set aside included, on the
user's word only: `epic_state.py` gives the command as its `resume`.

`--account credits|subscription` says what pays for the phase; without it, the
mode does ("API mode and quota mode", below). `--model <id>` runs it on another
model than its agent's. Read `launch_error`:
when it is not `null`, nothing started, and it says why — another open session
has your name, for instance, and the questions would go to it. When `message`
says that a session of the phase is already running, do not start a second one:
both would commit in the same worktree.

**Receive and answer.** In an epic, the watch ([lead-epic.md](lead-epic.md),
"Watch") reads what a phase ended its turn on, records its questions and its
reports in the ledger, and wakes you: a phase sends you only a take-over, a
give-back, and the answer that you asked for at once. Outside an epic, its
questions and its reports come as messages, which wake you. Answer with `SendMessage`, to the name of its session, which its
message, or the event of the watch, gives.

**Sessions or processes.** The setting `epic_phases`
([settings.md](settings.md)), that `epic_state.py` gives as `phases`, says how
the phases that you lead run, of an epic or of a task alone: `"sessions"`, as
above, or `"processes"`, each phase a `claude -p` process that `run_phase.py` runs, with no session for it
until the user takes it over. A change of the setting counts for the phases
started after it: a phase that runs keeps its mode to its end. In API mode
(below), every phase is a process, whatever the setting says. For a process,
three actions change:

- *Start*: the same `--led` launch, which then prepares the worktree, starts no
  session and gives `run`, the whole command that starts the phase. Run it as
  it is, as a background command of your session (the Bash tool's
  `run_in_background`), whose end wakes you. When `run` is `null`, read
  `message`: a stopped session of the phase was resumed, as a session, or
  nothing started.

  Its first message is `[orchestrator]`, then `Start the <phase> phase.`: a
  phase with no address, which only ends its turns. It runs in auto mode,
  where Claude Code's check allows the safe actions and refuses the risky
  ones, and nothing waits for an approval; on an account without auto mode,
  with file edits and the project's allowed commands. It refuses beside a
  run of the task that works, a session that an earlier setup left open, or one
  that may work on its phase in its worktree. So does a resume. A take-over
  stops the turn of its own run, and refuses, before it stops anything, beside
  another run that works, a session that an earlier setup left open, or one of
  the same phase open in the worktree, such as that of an earlier take-over
  that was said to have failed.
- *Receive*: the end of that command. Its `result` is the phase's last
  message, read as a message of the phase; in an epic, the `look` that follows
  records it in the ledger, with an event that wakes nobody. Each entry of
  `denied` is an action that was refused, a change of a file by its path
  alone: one question to the user, the phase's own question about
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
  SPHarness/sph SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --resume <session_id> [--allow <rule>]… <<'SPH_ANSWER'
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
your messages: with a plan's alignment check, the link that its question gives;
at the report of a plan, the link to its story at the last commit of its
branch, `<url>/blob/<commit>/<story path>`, the `url` of
`gh repo view --json url` and the commit of `git ls-remote origin <branch>`:
a link to the branch would die with it, which the finish deletes; once a
pull request exists, its link.

**The user takes a process over** when they say so: at once, even in the
middle of a turn.

```bash
SPHarness/sph SPHarness/scripts/run_phase.py --work-dir <worktree> --issue <N> --take-over <session_id> <<'SPH_TAKE'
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

**A last message that holds none of the four lines** means that the
phase still works, its reviewers for instance: wait, and answer nothing. A
process whose turn ended so is resumed with `[orchestrator]` and
`Go on.`. One case differs: the message says that the phase waits for the
answer to a question that is still open. The phase then waits, and that answer
resumes it, a process too, never `Go on.`.

**What you may answer alone.** Two cases only:

- a decision that the user already took — in the epic, in the issue, in an
  answer — settles the question: name it;
- only one answer is sensible: say why the others do not hold.

Everything else, and any doubt, is the user's, whatever `Whose:` says. Explain
the question to them, with your own view: read
[explained-cards.md](explained-cards.md) right before you write, each time. In an
epic, the ledger then gives the message and the card
([lead-epic.md](lead-epic.md), "Unstacking"). Outside an epic there is no ledger:
write both by hand, the message first, with the same parts. The card's question
ends on a line `My view: <the answer> — <why>`, then on `Not clear? Answer
"explain".`, and its options say who chose them, `(my view)` and `(the phase's
choice)`, or `(plan's choice)` in an alignment check, all in the user's language.
Pass their answer on with
`The user's answer:`, or have the phase ask, with
`[orchestrator: ask the user]`.

"Finish the task?" is always the user's. On their yes, you run the finish
yourself, and never pass the yes on: [lead-epic.md](lead-epic.md), "Before a
merge", says how, for a task outside an epic too. The question of an abandon is
always the user's as well: its words, the script's, say what is lost. Never
answer it yourself.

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
  ([sessions.md](sessions.md), "The record, and the sessions' end"): the finish
  that you run removes its sessions, that of its implementation included. A
  process is there too, among its runs; its conversation is kept, never removed, and there is no session
  of it to close: `claude --resume <session_id>` opens it again. No led phase closes itself: you
  close one that ran the abandon, or the finish when the user said yes there, with the command
  of its report, once the task is abandoned or merged, for the user may want to read it until then. The sweep of the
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
SPHarness/sph SPHarness/scripts/api_mode.py state | check | set credits [--keep] | set subscription | decline | spent --issue <N>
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
no session starts, for Remote Control refuses an API key, and the launch gives
`run`, as for any process ("Sessions or processes", above). When `run` is `null`, a stopped session of the phase was resumed, on the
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
