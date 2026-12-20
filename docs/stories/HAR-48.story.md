# HAR-48 — A phase can be led by another session

## Problem

A phase (plan, diagnosis, implementation and its finish) asks the user on a question
card, in its own session: only a person can answer it. An orchestrator, the session
that will lead an epic (#47), cannot start a phase, receive its question and answer it.

## Goal

A session can lead a phase: start it, receive its question or its report as text in a
fixed form, answer it. The phase is the same agent, run as a linked session of the
desktop app or as `claude -p`. A phase started by hand asks on cards, as today.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | A message that holds the line `[orchestrator]` makes the phase led. Nothing is rendered differently and no setting changes: the mode belongs to the session (planner's call) | A phase started by hand in the same worktree, or opened there in the app, keeps its cards | A render by mode, or a second set of agents: the worktree's pin would then lead a session opened by hand |
| D2 | What a led phase does differently is in one page, `SPHarness/docs/led-phase.md`, which the shared block on waiting for the user names with its case. The page holds the three actions too (planner's call) | The method's rule: a rare case lives in a page read on demand. "One place" of the issue | The whole text in each prompt, read in every session that is not led |
| D3 | A hook refuses a card in a led phase, unless the orchestrator ordered it or the user took over. Its refusal names the page, so a session that lost the page after a compaction finds it again | The user's choice. Tried: the refused phase ends its turn on the question in text; an ordered card shows | The prompt alone: a forgotten rule leaves a card that nobody sees |
| D4 | The hook is in the frontmatter of the four phase agents, not in the project's `.claude/settings.json` (planner's call) | Tried in both places, both work. The agent file changes nothing in a project's settings | The project's settings: one more hook run in every session |
| D5 | When the user writes in a led session, the phase answers in text and takes it into account; its questions still go to the orchestrator | The user's choice | Cards for the user from the first message on; no way to take over |
| D6 | What the user says in a led session is never lost for the orchestrator: the next question or report repeats it, with what it changed | The user's addition | — |
| D7 | "I take over", in any words, gives the user the cards and tells the orchestrator, which stops waiting. A plain sentence gives the phase back, and tells it too | The user's addition | — |
| D8 | The orchestrator answers alone in two cases only: a decision that the user already took (the epic, the issue, an answer) settles the question, and it names that decision; or only one answer is sensible, and it says why the others do not hold. Everything else, and any doubt, is the user's: their answer is passed on as theirs, or the phase asks on an ordered card. An answer that gives neither a basis nor the user's words settles nothing: the phase asks again | The user's choice: a real choice stays theirs, which is the first principle | The orchestrator settles all but a list of kinds of questions: it could choose an approach or a scope without the user |
| D9 | A led phase starts no other session: it ends on a report that names the next phase, and the orchestrator starts it | Starting a phase is the orchestrator's action (decisions 3 and 4 of the epic) | The plan starts the implementation by itself: the orchestrator would not lead that one |
| D10 | `setup_task.py` gains `--no-launch` | The issue asks that an orchestrator can start a phase, and the setup starts the first phase's session by itself: without the option, nobody can lead a plan | Stopping the session after its start |
| D11 | Only the plan, the diagnosis and the two implementations can be led. The finish stays a sub-agent of the implementation, whose offer takes the fixed form | The user's choice. The finish as a sub-agent asks nobody already | Setup, release and the move of the harness led: an orchestrator runs on the main checkout, where they run |
| D12 | The linked exchange is proven before the pull request by a prompt that the user pastes, from the phone, in a session of the desktop app. The trial waits until one can be reached so; if none can, the pull request waits | The user's choice: only such a session can start a linked one, and a step must not need the computer (the principle on the phone) | Pasting it at the computer, or proving it in #50 only |
| D13 | An answer of the orchestrator is recorded as such, with the decision or the reason it rests on, never as the user's: a row of `Decisions` is marked `(orchestrator's answer)`, a ledger note starts with `orchestrator's answer:` | The user's addition: after a first real epic, they can widen from facts what the orchestrator answers alone | A new value of `--by` in the ledger: the note is enough |
| D14 | The orchestrator is told of a turn that the user started by `SendMessage` too, not only by the end of the turn (planner's call): at once for a take-over, a give-back and the report of a phase that the user led; for a remark, when a question waits, else the next message repeats it | It is not known whether the end of such a turn wakes the orchestrator; a take-over it never hears of leaves it waiting. A message received twice costs nothing | Building it only if the trial shows the need: the contract would change at the end of the implementation |
| D15 | A question that goes to the user is reworded by the orchestrator: short, with its own recommendation and why | The user's addition | The phase's text passed on as it is |
| D16 | When the linked trial shows that a session ignores the pinned effort, the page says so and the user is offered a follow-up issue | The user's choice | Blocking this task on it |
| D17 | A take-over is for one phase: at its end the orchestrator starts the next one, leads it, and tells the user so in one line. When the user says that they take over the whole task, it starts no further phase of it: they start as if by hand, with cards, until the user gives the task back | The user's choice | A take-over of one phase lasts for the rest of the task |
| D18 | The four agents also have the desktop app's message tool, `mcp__ccd_session_mgmt__send_message` | The user asked for the fix: in the linked trial, `SendMessage` failed without it, and the orchestrator did not hear of a take-over while it lasted | Addressing the orchestrator by its session's name: a name can change, or be held by two sessions |
| D19 | The user always gives a task back by telling the orchestrator, while the phase that they took over still runs too. The orchestrator takes a phase back only when the user said so, and its message quotes their words; without them, the phase stays the user's. Saying it in the phase's session works too | The user's choice, in the code review: one gesture at any moment, and no phase taken from them without their word | Giving it back only in the session of the running phase: the user must know which one to open |
| D20 | A led phase never closes its session at the finish: it ends on its report, and the orchestrator closes it (code review) | A session started with `--launch`, then given back, is in the task's record: it would remove itself before its report | Sending the report, then closing: lost when no address was given |
| D21 | To give a task back while the phase shows a card, the user still tells the orchestrator, which asks them to close that card first | The user's choice, in the code review: the gesture stays the same. An open card keeps the turn open, and the message waits | Saying it on the card, as its free answer: the rule would depend on whether a card is open |
| D22 | A phase prepared without being launched says which session of it already runs, one started by hand included, and names any other session open in the worktree | The user's choice, in the code review: two sessions of one phase would commit in the same worktree, and the orchestrator cannot forget what the tool says | The page alone asking the orchestrator to look |

## Contracts

### New

**The orchestrator's messages.** A message of the orchestrator holds one of these
lines, alone on its line:

- `[orchestrator]` — it leads, or it answers. The first message may add its address:
  `[orchestrator] session <id>`;
- `[orchestrator: ask the user]` — the phase asks, on its own card, with the words and
  the options that follow. The order holds for that turn only. It is for a linked session:
  a `claude -p` phase has no card, and answers it with the question in its form.

An `[orchestrator]` answer holds, for each question, by its number, one of these lines:

- `The user's answer: <number> — <their answer>`;
- `Settled: <number> — <the answer> — <the decision of the user that settles it, or why no
  other answer holds>`.

To take back a phase that the user leads, an `[orchestrator]` message holds the line
`The user gives it back: "<their words>"`. Without it, the phase stays the user's.

The start message is the line, then `Start the <phase> phase.`. A message with none of
these lines is the user's, but for the notices of Claude Code itself, such as the end of
a reviewer or of a background command. The phase never reports a notice as the user's
words. A notice may end an order to ask, as any new prompt does: the card is then refused,
and the phase ends its turn on the question in its form.

**The phase's messages.** A led phase that needs an answer, or is over, ends its turn on:

```text
[phase: question] <phase> · #<N>
From the user: <what they said in this session since the last message, and what it changed>
1. <the question, as the user would read it>
   A. <option> — <its effect>
   B. <option> — <its effect>
   Recommended: A — <why>
   Whose: <the user's | the orchestrator's> — <why>
```

- `From the user:` is left out when they said nothing.
- The first line is one of `[phase: question]`, `[phase: report]` (the phase is over:
  what was done, what to know, the next phase or "none"), `[phase: user leads]` and
  `[phase: given back]`. The line of `[phase: user leads]` ends with ` · this phase` or
  ` · the whole task`.
- Several questions are numbered.
- In the alignment check, `Story's choice: <option>` stands in place of `Recommended:`. The
  page says that the orchestrator does not show that line to the user: the check asks with
  no recommended label.
- A last message whose first line is none of these four means that the phase still works,
  its reviewers for instance: the orchestrator waits and answers nothing. A `claude -p` run
  that ended so is resumed with `[orchestrator]` and `Go on.`.
- `Whose:` says `the orchestrator's` only when the phase sees the decision of the user that
  settles the question, which it names, or a single sensible answer. It says `the user's`
  otherwise, and always for a change of their flows or of where their settings and files
  live, a breach of a principle, and anything visible or that cannot be undone (a merge, a
  publication, an issue filed).

**`SPHarness/scripts/led_phase.py`**

- The two hooks of the agents run `led_phase.py hook`: `UserPromptSubmit`, and `PreToolUse`
  with the matcher `AskUserQuestion`. Their command has the guards of the archive guard's
  (`SPHarness/install/claude-settings.json`) and runs on `.sph/venv`: a project directory
  that is gone is exit 0; a missing script or environment is its message and exit 1, which
  blocks nothing.
- `led_phase.py hook` — the hook's JSON on stdin. On `UserPromptSubmit`, it records the
  state of the session when the prompt holds a line of the orchestrator, and ends an
  order to ask when a new prompt comes. On `PreToolUse` of `AskUserQuestion`, exit 2 with
  a message on stderr that names the page, when the session is led by the orchestrator
  and has no order to ask; exit 0 otherwise. Anything it cannot read is exit 0. Once the
  user leads, a line of the orchestrator does not change who leads: only `lead --to
  orchestrator` does.
  A line inside a notice of Claude Code or the report of a sub-agent counts for nothing; such a
  prompt still ends an order to ask.
- `led_phase.py lead --to user|orchestrator` — run by the phase when the user takes over
  or gives back. Prints JSON `{"lead": …}`; exit 1 with `{"error": …}` in a session that
  nobody leads.
- The state is `.sph/led/<session id>.json` under the worktree's root, ignored by git. No
  file: not led. The hook takes the session from its JSON, `lead` from
  `CLAUDE_CODE_SESSION_ID`. A `/clear` gives the session a new id: it is not led until the
  next line of the orchestrator.

**`setup_task.py --no-launch`** — the whole setup, and no session started. The command that
a blocker stop gives to set the task up anyway keeps the option, and the remedy of a
failed render has no `--launch`. With `--no-worktree`, which starts nothing, it changes
nothing.

### Changed

- The frontmatter of `sph-create-plan`, `sph-diagnose-task`, `sph-implement-task` and
  `sph-implement-setup-task`: the two hooks, and the tools `SendMessage` and
  `mcp__ccd_session_mgmt__send_message`, by which the first reaches a session of the desktop
  app.
- `SPHarness/install/claude-settings.json`: the two permissions of `led_phase.py`.
- `SPHarness/install/gitignore`: `.sph/led/`.
- `review_ledger.py set --followup` takes a `--note` that starts with `orchestrator's answer:`,
  and the finding is still offered as a follow-up. Any other note is refused, as before.
  `cap --decision finish` takes such a note too: the comment on the pull request then says that
  the orchestrator stopped the loop. `cap --decision extend` and `fixed` keep theirs, and the
  comment says whose answer it was. `finish` is refused when the stop would keep a breach of a
  principle, which is the user's decision alone.
- `setup_task.py --no-launch` and `next_step.py` without `--launch`: in a task's worktree,
  `message` says that a session of the phase is already running, or names any other session
  open there, with its phase when it is known.

## Design

**Start.** The orchestrator prepares the phase with `next_step.py` without `--launch`
(or `setup_task.py --no-launch`): the agents are rendered, the agent and its effort are
pinned. Then, by mode:

| Action | Linked session | `claude -p` |
|---|---|---|
| Start | `start_session` in the worktree, with no worktree of its own, waking the orchestrator at the end of a turn; the agent comes from the pin, the model is `phase_model` | `claude -p --agent sph-<phase> --output-format json "<start message>"` in the worktree, with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS` set above the time limit of the reviewers' script; keep its `session_id` |
| Receive | the last message of the turn that ended | the field `result` |
| Answer | `SendMessage` to the session | the same command, the variable included, with `--resume <session_id>` and the answer |

A `claude -p` run waits for the reviewers that the phase started, at most 10 idle minutes
by default, when the script of the reviewers may run 45: hence the variable.

**In the phase.** The shared block on waiting for the user gains one paragraph, in the
four agents that can be led: a message with a line of the orchestrator → read the page
and apply it, in place of the cards. The page says how to ask, what a message of the
user does, how the user takes over and gives back, how an answer is recorded, and that the
phase hands off without `--launch`. While the user leads, the phase asks on cards as one
started by hand, and it reports to the orchestrator at its end. Its hand-off depends on
what the user took over: this phase → without `--launch`, the orchestrator starts the next
one; the whole task → with `--launch`, as by hand. To give a task back, the user tells the
orchestrator, which sends the phase that runs, the same or a later one, a message that
quotes their words: the phase runs `lead --to orchestrator`, says so, and hands off without
`--launch`. A phase that the orchestrator did not start sends it every question and its report,
since nothing else wakes it. When none runs, the orchestrator leads from the next one. When the user takes
over the whole task, the phase tells them in
one line that they give it back by telling the orchestrator.

**Telling the orchestrator** about a turn that the user started (a take-over, a give-back,
the report of a phase that the user led, a remark made while a question waits): the phase
sends the form with `SendMessage` at once, before any card, when the first message gave an
address, and ends its turn on it too, since the end of such a turn may not wake the
orchestrator, and a card keeps the turn open. A remark made while no question waits is
repeated by the next message. A `claude -p` phase has no such turn.

## Acceptance criteria

- **AC-1** — In a led session, a card that nobody ordered is refused, with a message that
  names `SPHarness/docs/led-phase.md`. Verified by: `SPHarness/tests/test_led_phase.py`.
- **AC-2** — The card shows in a session that nobody leads, after `[orchestrator: ask the
  user]` during that turn and not in the next one, and once the user leads; it is refused
  again once the phase is given back. After a take-over, a line of the orchestrator takes no
  card from the user. A line quoted in a notice or in a sub-agent's report makes no session
  led and orders no card. A state written by the hook is the one `lead` reads. Verified by:
  `SPHarness/tests/test_led_phase.py`.
- **AC-3** — The hook blocks nothing when it cannot work: an event or a state that cannot be
  read; a missing script, a missing environment or a removed worktree, with the command
  taken from a rendered agent. Verified by: `SPHarness/tests/test_led_phase.py`,
  `SPHarness/tests/agents/test_led_phase_agents.py`.
- **AC-4** — The four agents that can be led render the hooks, the two message tools and the
  paragraph that names the page with its case; no other agent renders any of them.
  Verified by: `SPHarness/tests/agents/test_led_phase_agents.py`.
- **AC-5** — The page holds the three actions in both modes, the forms, D5 to D9, D13, D15, D17,
  D19 and D20,
  what a turn with no form means, what a `claude -p` run waits for, and that the launcher
  does not see a led session (Risks); `rules.md` lists it, and "Asking the user" names the
  led phase. Verified by: `SPHarness/tests/docs/test_on_demand_docs.py`.
- **AC-6** — `setup_task.py --no-launch` sets the task up, pins the phase and starts no
  session; the command after a blocker stop keeps the option, and the remedy of a failed
  render starts nothing. Verified by: `SPHarness/tests/test_setup_task.py`.
- **AC-7** — A real plan phase, run as `claude -p`, is started, asks in the form, receives
  an answer with an added point, goes on with it and reports. Verified by: manual check
  "the print trial", its result under `Trials`.
- **AC-8** — The same with a linked session, and also: an ordered card shows; a remark of
  the user comes back in the next message; a take-over and a give-back reach the
  orchestrator; an answer with no basis is asked again; it is recorded whether the end of a turn that the
  user started wakes the orchestrator by itself, and whether a notice runs the hook; the effort that
  the session ran with is compared with the pinned one. The prompt is pasted from the phone.
  Verified by: manual check "the linked trial", its result under `Trials`.
- **AC-9** — A plan phase started by hand on the changed harness asks on a card. Verified
  by: manual check "the hand trial", its result under `Trials`.
- **AC-10** — `overview.md`, `harness.md` and `phase-protocols.md` say that a phase can be led
  and what its hand-off then does, and link to the page for the rest: the commands are only
  there. `phase-protocols.md` names `--no-launch`, `agent-templates.md` the hooks of an agent
  file, `quality-gate.md` the new hooks among what runs on the harness's environment.
  Verified by: manual check, reading the five pages against this story.
- **AC-11** — A project gets the two permissions and the ignored `.sph/led/`. Verified by:
  `SPHarness/tests/agents/test_claude_settings.py`,
  `SPHarness/tests/test_gitignore_claude_local_settings.py`.

## Task breakdown

1. `led_phase.py` and its tests; its permissions and `.sph/led/` in `SPHarness/install/`,
   then `sync_project.py` for this repository's copies (AC-1 to AC-3, AC-11).
2. `setup_task.py --no-launch` (AC-6).
3. `SPHarness/docs/led-phase.md`, `rules.md`, `overview.md`, `harness.md`,
   `phase-protocols.md`, `agent-templates.md`, `quality-gate.md` (AC-5, AC-10).
4. The frontmatter and the shared paragraph: `_macros.md.j2`, `_planner.md.j2`,
   `_implement.md.j2` and the four agents' templates (AC-4).
5. The trials, before the pull request (AC-7 to AC-9), on two throwaway issues that each
   hold a choice to ask about, set up with this worktree's scripts on a throwaway base
   branch that holds this change. The implementer asks the user before it creates them. On
   the first: the hand trial, stopped at its first card, then the print trial. On the
   second: the linked trial, with the prompt given to the user. It writes the results under
   `Trials` and removes the issues, the branches, the label and the worktrees.

## Out of scope

- The orchestrator, its choices and its record of answers (#50); epics (#49).
- A setting that runs every phase as `claude -p`, and what it must allow in advance (#52).
- Removing a led session at the finish: it is not in the task's session record, and the
  orchestrator that started it closes it.

## Risks

- How a linked session's hook sees a message of another session is not known: the line is
  looked for on any line of the prompt, and the linked trial shows it. If the hook does not
  run or does not see it, the paragraph of the prompt still applies, with no refusal.
- The effort of a linked session may not follow the pin. The trial records it (D16).

- The launcher starts no second session of a phase that is in the task's session record. A
  led session is not in it: a `--launch` by hand on its worktree would start a second one.
  The page and `harness.md` say it.

## Trials

Made while planning, on throwaway sessions (2026-12-19):

- A hook on `AskUserQuestion` refused the card of a background session, from the folder's
  settings and from the agent's file alike. The session ended its turn on the question in
  text, received an answer with an added point, and went on with its context. A card that
  was ordered showed.
- A session started with `--bg` took its agent and its effort from the worktree's
  `.claude/settings.local.json`.
- In a folder that was never trusted, no hook ran.
- A `claude -p` session was not offered the question card: it ended on the question.

Made before the pull request, on two throwaway issues whose base held this change
(2026-12-19, Claude Code 2.1.352):

- **The hand trial** — passed. A plan started by hand with `claude --bg --agent` asked on a
  card, which waited for the user; nothing was refused, and no state was written.
- **The linked trial** — a session of the desktop app, started by another one on a prompt that
  the user pasted from their phone, led a plan to its report. The first question came in the
  form. An answer with no basis was asked again, with what was missing. An ordered card
  showed, and the user answered it. A remark of the user came back under `From the user:`
  with the next question. A point that the orchestrator added is in the story, as its own.
  - The hook sees the message of another session inside the text that Claude Code puts around
    it, and the start message inside the text of `start_session`: the line is recognised.
  - A notice runs the hook, and ends an order to ask.
  - The session ran at the pinned effort, `high`, as the pinned agent: no follow-up (D16).
  - The end of a turn that the user started woke the orchestrator for the give-back. For the
    remark, it is not clear: the direct reply never reached it.
  - `SendMessage` failed, for the take-over and for the give-back: the agent did not have the
    desktop app's message tool. The take-over's turn stayed open on its card, so the
    orchestrator heard of it only with the give-back. Hence D18, and the second try below.
- **The print trial** — passed. A plan run as `claude -p`, with the commands of the page, asked
  in the form, took the user's answer with a point that the orchestrator added, and went on
  with it. The run waited for its three reviewers. The review then asked about that point,
  given with no reason, as the user's choice; the orchestrator withdrew it, naming the issue,
  and the row is marked as its answer. The alignment check came with no recommendation shown.
  It ended on `[phase: report]`, the next phase pinned and not started. The desktop app's
  message tool, added before its last turn, changes nothing in a session without the app.
- **The message trial** — passed. A new linked session, with the fix (D18): `SendMessage`
  reached the orchestrator each time. A remark made while a question waited came at once, with
  the question again; `[phase: user leads]` came before the card was shown, so while the user
  led; `[phase: given back]` came with the questions that still waited.
- **The name trial** — passed, during the code review. A phase started with `--launch` runs
  outside the desktop app: it has `SendMessage` but not the app's message tool, so it cannot
  reach the orchestrator by its id. One message sent from such a session to the name of a
  session of the app arrived, woke it and was read. Not tried live: a whole give-back to a
  phase that the orchestrator did not start, and one sent while a card is open.
