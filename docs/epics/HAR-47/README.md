# One session leads a large idea

The documents of the epic #47. Its issue holds the goal, the decisions and the list of the
tasks; this directory holds what explains them.

- `README.md`, this page: what the orchestrator may answer alone, the trials, what was ruled
  out and why.
- `answers.md`: the answers given in the user's place, and how the user wants the epic led.
- `questions.md`: the questions of the phases that wait for the user, and those settled.

## What the orchestrator may answer alone

Decision 6 of the issue is the rule. It was narrowed on 2026-12-19, while #48 was planned.

- **Before**: a short list of what is always the user's, and the orchestrator answered the rest.
- **Why it changed**: that list alone let the orchestrator make real choices, against the first
  principle, "The user decides what matters, and only
  that": a real choice is theirs.
- **Now**: it answers alone only when a decision the user already took settles the question, or
  when there is only one sensible answer. A doubt about which case it is goes to the user.
- **What comes next**: each answer given in the user's place is written here with the decision
  or the reason it rests on. After the first real epic, the user reads them and may widen the
  rule.

No answer has been given in the user's place yet: the first tasks are led by hand.

## The trials

### An agent run as a process (2026-12-16)

- An agent started with `claude -p --agent` has no question tool. Told so, it ended its turn on
  the question, and `--resume` with the answer continued it with its context.
- It can start its own reviewers. Its process ends while it waits, so the wait costs nothing.
- A message sent while it worked was read at its next step and followed.

### A plan opens the session that leads the epic (2026-12-19)

- A plan session, in its worktree, started a session on the main checkout with a one-line
  command. The new session ran it, and the two wrote to each other.
- The desktop app refused this at first: a session working on another session's request can
  start one only in its own folder. It accepted once the user asked in the plan session itself.
  So a task led by hand can open the epic's session; a led task cannot, and reports to its
  orchestrator instead.
- The new session showed nested under the plan's. It moved itself to the top level.
- Not tried: whether a yes given on a question card is enough, instead of a typed message.

### A phase led by another session (2026-12-19 and 2026-12-20)

Made by #48, whose story, `docs/stories/HAR-48.story.md`, holds the details.

- **Linked sessions**: passed. The phase asked in the fixed form, asked again after an answer
  with no basis, showed a card only when ordered to, and ended on its report. It ran at the
  effort set for its phase.
- **Messages**: the first try failed, because the phase did not have the desktop app's message
  tool. With it, a remark, a take-over and a give-back all arrived at once.
- **A phase outside the desktop app** reached a session of the app by its name.
- **As `claude -p`**: the same exchange passed.
- Not tried: a whole give-back to a phase that the orchestrator did not start, and one sent
  while a question card is open.

## What was ruled out, and why

- **Everything as `claude -p` by default.** It works, but the user can neither see nor join
  such a phase as they do a session. It comes last, as a setting (#52).
- **The epic in its issue alone.** An issue is limited in size, and a long one is hard to read
  and to edit. The issue stays short, and the discussions and trials are here.
- **The documents in each task's worktree.** Each task would read an older copy. They are read
  as they are on the remote base branch.
- **A pull request for each change of the documents.** Too slow for pages that change often. A
  script pushes them directly and refuses anything outside `docs/epics/`; a pull request is
  used only where the direct push is refused.
- **An agent that writes the epic.** The orchestrator writes it, because it holds the
  discussion. A fresh reviewer checks the cut.
- **Planning all the tasks at the start.** Each is planned when it starts, and the rest is
  looked at again after each merge.
- **One task at a time in the first version.** Several run at once; those that depend on each
  other or change the same files wait.
- **The common decisions copied into each task**, as today's split does. They are in the epic,
  and each task reads it (#51 replaces the split).
