# One session leads a large idea

The documents of the epic #47. Its issue holds the goal, the decisions and the list of the
tasks; this directory holds what explains them.

- `README.md`, this page: what the orchestrator may answer alone, the trials, what was ruled
  out and why.
- `answers.md`: how the user wants the epic led.
- `questions.md`: every question of the phases, who must answer it, and who answered what.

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

## How the orchestrator asks the user: the first real run (2026-12-20 and 21)

The first session that led this epic, for #51 and #52, asked the user as `lead-epic.md` said: in
one batch, on cards, the alignment check with no recommendation. It went badly, and the user set
the rules that `answers.md` holds; #72 writes them in the harness. What happened, and why each rule:

- **Questions stacked.** Two phases asked within minutes. The orchestrator put #51's five alignment
  questions on cards while #52's question was still open, then told the user only "3 waiting".
  The user could neither tell which questions waited nor finish the one in front of them.
  → One question at a time; the others wait in a ledger (`questions.md`), and the user decides when
  to be interrupted.
- **A remark taken for an answer.** The user wrote on a card a doubt about where an epic born from a
  follow-up goes, to discuss it; the orchestrator sent it to the phase as their answer, and the
  phase wrote it in its story. → A free answer on a card opens a discussion; nothing goes to the
  phase before the user settles.
- **Over-corrected, then put back.** The orchestrator then dropped the cards for plain text, and
  with them the "explain" offer. The user wanted the cards back: the cards were not the problem,
  the stacking was. A card has four options at most, so "explain" stays an answer typed in its free
  text, which each question recalls.
- **The question named, not asked.** A reminder said "question 1 of 3 is still open (A, B or C)" with
  no text: the user could not answer it. → Each message that waits for an answer holds the whole
  question again.
- **The plan's choice hidden.** In the alignment check, the user asked three times out of five what
  the plan had chosen, and the option "don't care, follow the plan" meant nothing without it.
  → The plan's choice is marked on its option, and the "don't care" option goes, in every
  alignment check, led or by hand.
- **Discussions interrupted.** The half-hourly wake-up and the phases' questions broke into a
  discussion with the user. → A discussion is never interrupted: what arrives waits silently.
- **The notice of a new question is not a card.** A card blocks the orchestrator while it is open:
  it can neither hear the phases nor start one. The notice is one plain sentence, "answer" or
  "ignore for now".
- **When the ledger is pushed.** Each push to the base moves it, and open pull requests may then have
  to be updated. Ruled out: a push at each change. Kept: at chosen moments (the end of a phase,
  "ignore", before the orchestrator stops); a question is not lost meanwhile, since its phase keeps it.
- **One ledger for every answer.** `answers.md` held both the answers given in the user's place and
  how the epic is led. The user asked for one place where each question lives, with who answered it:
  `questions.md` holds them all, and `answers.md` keeps only how the epic is led (to be renamed).
- **The merge checked before it is asked.** On #51's "Finish the task?", the user had to ask whether
  the pull request had been checked. → The orchestrator checks CI, conflicts, what the base holds
  more, the review and the trials, and says what it found in the question.
- **Where these rules live.** Written for this epic only, they would be lost for the next one; the user
  asked that every `/sph-epic` session follow them: task #72.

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
