# Questions

Every question that the phases of the epic sent, as the orchestrator keeps them
(`answers.md`, 7), in four parts: for the user, for the orchestrator, in discussion, settled.
A settled question says who answered and the answer; an answer given in the user's place
also says what it rests on: the user's decision that settles it, or why only one answer holds.

## For the user

None.

## The orchestrator's to-dos (kept by hand until #72's ledger exists)

- The user asked (2026-12-22): tell them, with the notice and its push, as soon as #80 has questions.
- The user's own to-do (2026-12-22): check why the phone gets no push (the phone's notification
  settings for Claude, the app's own settings, the same account), outside the trial.
- After #72's merge: move #47's orders in force, open to-dos and open questions into `ledger.json`
  once (#72, D6), "#72 and #80 are not cut short" included.
- #72's trial (D29): about an hour of the user on the phone, with a moment away from the computer for
  the push; ask the user for a time before it starts. The user was told, with a push, when it was ready (2026-12-22): done.
- Before each "Finish the task?": check the PR (CI, conflicts, what the base holds more, the review,
  the trials) and say it in the question.
- At the end of the epic: one release (the user's decision), offer to close #47, settle any waiting
  document.

## For the orchestrator

None.

## In discussion

None.

## Settled

### #72 · implement-task · finish the task? (received 2026-12-22 02:40)

PR #81: 5 review rounds (12, 5, 3, 0, 2), nothing left, no follow-up; the trial done and cleaned up.
Settled by default, open to change: F-006, F-007, F-012; skipped: F-021, F-022. A. Finish it
(recommended). B. Not now. Checked by the orchestrator: base main, mergeable; CI's 3 checks pending at
02:40; main ahead of the branch only by the epic's documents; trial issues #82–#84 closed, branches,
clone removed.

  **Settled 2026-12-22 by the user**: A, finish it (CI green at the time of the card).

### #72 · implement-task · the plan's story on GitHub before its last check (received 2026-12-22 01:20)

The trial showed "The HAR-83 page is not on GitHub yet": in sessions mode a led plan pushes its story
only at its finalize. A. Every led plan pushes its story before its last check, in both modes, with the
link (recommended). B. Every plan, led or by hand. C. Keep it to the processes.

  **Settled 2026-12-22 by the user**: A, with the orchestrator's precision (a permalink to the commit).

### #72 · implement-task · where the orchestrator's view goes (received 2026-12-22 01:35)

The trial showed that the text above both cards was the trial session's thinking, not a message: it
wrote no text before the cards. A. The view in the card itself, its question ending on "My view: <the
answer> — <why>" (recommended). B. Kept in a message before the card, the page saying it must be
written. C. Both.

  **Settled 2026-12-22 by the user**: C, both: a written message before the card (context, options,
  links, what the phase settled, the view) and the view in the card itself.

### #72 · implement-task · bring the view fix into the trial? (received 2026-12-22 01:20)

**Answered in the user's place, by the orchestrator**: A, merge HAR_72 into trial-har72 now. Rests on the
user's orders: the trial run now and in full ("A — maintenant"), and #72 not cut short. The phase had
marked it the orchestrator's.

### #72 · implement-task · end of the review, and the trial (received 2026-12-22 00:20)

The review of PR #81 is over: 3 rounds (12, 5, 3 findings), every accepted fix checked. Settled in round
2, open to change: F-012 (`epic_docs.py open` refuses when the ledger's PR was closed unmerged), F-007 (a
repeat that marks a question the user's drops the orchestrator's unsent answer). Skipped: F-013 to F-017,
F-019, F-020.
1. F-018: `epic_docs.py`'s docstring misses the new refusal of `open`. A. File a follow-up (recommended by
   the phase; it adds that the user may say to fix it in this PR). B. Drop it.
2. The trial (AC-15, D29), about an hour of the user on the phone with a moment away from the computer.
   A. Now. B. Later, at a time the user names. C. Another way.

  **Settled 2026-12-22 by the user**: the trial now (A); F-018 fixed in this PR (C, the orchestrator's
  view, against the phase's A). F-012 and F-007 not reopened.

### #72 · implement-task · review round 1 of PR #81, six questions (received 2026-12-21 22:20)

Fixed by default: F-001, F-002, F-003, F-004; settled, open to change: F-006 (the script refuses moving a
user-only question to the orchestrator); skipped: F-011. Six for the user, the phase recommending A for
each: F-005 (a repeat of a settled, unsent question is the same question), F-007 (a repeat adds the
marks it carries), F-009 must-fix (a repeat updates the question's number to the latest), F-010
(`withdraw` also takes a settled answer or instruction not yet sent), F-012 (reads stop with an error
when the ledger's PR was closed unmerged), F-008 (a question that arrives during an unstacking: A, one
notice at the end; B, the next card; C, the next wake-up). The whole text is in the phase's message of
22:20, in #72's implementation session.

  **Settled 2026-12-21 by the user**, on the orchestrator's view: F-005 A, F-007 A, F-009 A with the
  orchestrator's precision (the answer names the question's first words too), F-010 A, F-012 A, F-008 B
  (against the phase's A). The defaults not reopened.

### #72 · create-plan · the last check, 4 questions (received 2026-12-21 20:30)

Story's choice: 1 A, 2 B, 3 C, 4 A. The orchestrator re-read the ledger part first (D7 lock, D23
--same-as, D30 sent, D31 note, D32 checkable basis): its five points are in.
1. The approach: one ledger.json written by the script, read only through the orchestrator (A, plan's
   choice); B, plus a ledger.md rewritten at each write; C, the orders in a page edited by hand. The
   plan's own calls open to reopening: D5, D6, D7, D8, D9, D14, D27, D28.
2. rules.md "Asking the user" vs the notice in plain text: A, the exception in lead-epic.md only; B, one
   line in rules.md (plan's choice); C, a broader rule for any session that leads others.
3. When the orchestrator answers in the user's place: A, never on a question the phase said is the
   user's; B, only the marks refuse; C, a checkable basis (plan's choice).
4. Language: A, English for documents, issues and messages to phases in every project, the user's
   language in the chat (plan's choice); B, the project's language for documents; C, the user's language
   everywhere.

  **Settled 2026-12-21 by the user**: 1 A, 2 B, 3 C, 4 A, each the plan's choice; none of the plan's
  calls reopened.

### #72 · create-plan · the documents' pull request where the base refuses pushes (received 2026-12-21 19:45)

Round 2: 27 findings, 26 accepted, the orchestrator's five points all in (D30, D7, D32, D23, D31).
Calls of the phase: two findings raised in severity; the user's to-dos reachable as cards "done / not
yet"; --only-answer refused on a question the phase said is the user's. The question: in a project whose
base refuses direct pushes, the ledger changes the documents' PR at every phase end. A. A PR changing only
the ledger is asked about at the end of the epic alone; all reads go through epic_ledger.py, which reads
that PR's branch (recommended). B. A merge card before each task, again after each phase end. C. Push the
ledger less often (pause, end); between them it lives only on the Mac's disk.

  **Settled 2026-12-21 by the user**: A, with the orchestrator's precision (a task's planner reads the
  ledger through epic_ledger.py, not git show). The phase's three calls not reopened.

### #72 · create-plan · five points on the ledger (an instruction of the orchestrator, 2026-12-21 19:05)

**Given by the orchestrator, on the user's yes** (the user had asked it to check the ledger closely): five
findings sent to #72's plan for its review round 2, as the orchestrator's, not the user's decisions:
settled is not delivered (a "sent" state); two writers at once (a lock, an atomic write); the
"always the user's" guard rests on the caller's marks (a checkable basis naming a ledger entry); a
repeat with changed words (an explicit link); a discussion leaves no trace (a note). Rests on: the
orchestrator's reading of the story against what happened leading #47.

### #72 · create-plan · the story's final trial (received 2026-12-21 17:40)

Round 1 of the plan review: 33 findings, 29 accepted, 1 question (four findings). Calls the phase made:
the orchestrator's view also before an alignment card, in text; `init` rather than an absent ledger
read as empty; the orchestrator's own questions last when unstacking; English in every project.
The question: how to run the trial that checks a `/sph-epic` session follows the rules untold? (As
written it led #80's plan, which cannot work.) A. A throwaway epic before the merge, as #52's trial,
about an hour of the user on the phone (recommended). B. After the merge, on #80. C. Before the merge,
on #80 set up despite its blocker.

  **Settled 2026-12-21 by the user**: A, with the orchestrator's two precisions (a moment away from the
  computer for the phone push; the trial runs HAR_72's agents and /sph-epic).

### #72 · create-plan · how the notice reaches the phone (received 2026-12-21 16:55)

In short: only a card gives buttons, and it blocks the orchestrator while open (never times out on
Remote Control); a phone push (PushNotification) has no buttons and does not block; external channels
are a research preview. A. A card only when nothing can arrive while it is open (no phase working, or all
waiting for the user), else a sentence and a phone push (recommended). B. Never a card: a sentence and a
push. C. Always a card.

  **Settled 2026-12-21 by the user**: B, never a card; a sentence and a phone push carrying the count
  (the orchestrator's precision, kept), after asking for an explanation.

### #72 · create-plan · split #72 in two? (received 2026-12-21 16:45)

The phase's text, in short (the whole message is in #72's plan session): #72 holds three parts that
each work alone: (a) how the orchestrator asks and judges (pages, the ledger read by epic_state.py);
(b) the plan's choice in every last check, no "don't care" option; (c) a lost phase resumed from its
conversation, and a rebuilt worktree that sets nothing aside in silence (run_phase.py, setup_task.py,
the session record). A cut reviewer checked it.
A. Split: #72 keeps (a) and (b), retitled "How the orchestrator leads the user, and the plan's choice
in every last check"; a new task after it, "A lost phase is resumed with its conversation, and a rebuilt
worktree sets nothing aside in silence" (sub-issue of #47, blocked by #72), not cut short either
(recommended). B. Keep one task, one very large PR. C. Another cut: three tasks (the last-check change
first), or the resume task before #72.

  **Settled 2026-12-21 by the user**: A, after a discussion; with it, the ledger gets a script,
  `epic_questions.py`, single writer of `questions.json`, with guards; no `questions.md`.

### #52 · implement-task · finish the task? (received 2026-12-21 16:05)

PR #78: six review rounds (16, 9, 7, 3, 2, 0 findings), follow-up #79 filed, F-029 moved to #72, F-028
dropped. Settled by default, open to change until the merge: F-001, F-016, F-020 (void now).
A. Finish it: wait for CI, merge PR #78 into main, clean up (recommended). B. Not now.
Checked by the orchestrator before asking: base main, mergeable; CI's 3 checks still running at 16:05, green at 16:15 (merge state clean);
main ahead of the branch only by the epic's documents (`docs/epics/HAR-47/`); the trial cleaned up
(#73, #74, #75 closed as not planned, trial-har52 gone, the clone removed).

  **Settled 2026-12-21 by the user**: A, finish it.

### #52 · implement-task · follow-ups of the review (received 2026-12-21 15:45)

Round 5 confirmed F-033's fix; the review loop is over. The phase proposes to file two follow-up
sub-issues of #52 and to drop F-028:
1. "A refused search of a single file gets a directory's rule" (F-027): a refused Grep of one file gets
   `Read(//<file>/**)`, which does not cover the file, so the user's yes does nothing. Fix: a file gets
   `Read(//<file>)`.
2. "A worktree built again sets the earlier setup's runs aside in silence" (F-029): `setup_task.py`
   warns of no run it sets aside, a working one included, and `run_phase.py --start` no longer refuses
   beside a working earlier run.
- F-028 dropped: the code it describes is gone (D25).
A. File the 2 and drop F-028 (recommended by the phase). B. Not yet.

  **Settled 2026-12-21 by the user**, on the orchestrator's view (neither A nor B as put): F-027 filed as a
  follow-up of #52; F-029 added to #72's scope (it resumes lost phases from `earlier_runs` and changes
  the same files); F-028 dropped.

### #52 · implement-task · one more review round past the limit? (received 2026-12-21 15:15)

The phase's text, as sent:

> The review reached its limit of 4 rounds with F-033's fix not yet reviewed. Run one more round on it, or finish the review?
> A. Fix and run one more round — the fix is in place; a short review of the last change only, two reviewers, about 10 minutes, then the follow-ups and "Finish the task?".
> B. Finish the review now — the fix stays unreviewed; the follow-ups and "Finish the task?" come at once.
> Recommended: A — the fix changes how the user's yes works, and rounds 3 and 4 each found a flaw in the previous fix of that same spot.

  **Settled 2026-12-21 by the user**: A, one more round.

### #52 · implement-task · review round 4 of PR #78: F-033 (received 2026-12-21 14:20)

The phase's text, as sent:

> F-033 (single commands taken for chained ones): to tell a chained command from a single one without a parser, I checked the text for `;`, `|`, `&&` or a new line anywhere. But many single commands hold these inside quotes or in a multi-line argument: `git commit -m "fix; typo"`, `grep -E 'a|b' f`, `gh pr create --body "…multi-line…"`, which the harness writes itself. Such a command gets no rule, so the user's yes tells the phase to split a command that can't be split. The same refusal comes back, again and again, until a take-over. Option C wanted no parsing, and any accurate chain check is parsing again.
> A. Drop the chain check: every refused command without a `*` gets its exact rule, as before option C. The yes allows it for the next turn, and the answer also tells the phase: if it is refused again, run it again as separate commands. A part refused then comes back as its own question, with its exact rule. No parsing at all.
> B. Check for separators only outside quotes, with Python's own `shlex` — no new dependency, but some parsing comes back, and a here-document is still taken for a chain.
> C. Keep the check, have each refusal say why it has no rule ("chained" or "*"), and offer a take-over when the phase sends the same command back.
> Recommended: A.

  **Settled 2026-12-21 by the user**: A, the orchestrator's view and the phase's alike.

### #52 · implement-task · review round 3 of PR #78: F-032, principle 3 (received 2026-12-21 13:00)

Round 3 confirmed round 2's 7 fixes; F-026 fixed (a here-document swallowed the commands after it);
five should-fix or minor findings left for follow-ups. One for the user: F-032.

The phase's text, as sent:

> F-032 (principle 3, "It does not reinvent the wheel"): when the user allows a refused chained command, the harness cuts it into its parts, so that each part gets its own exact rule (D19). That cutting is a small shell parser written by hand: quotes, `$(…)`, groups, here-documents, new lines. Each review round has found another kind of command it cuts wrong (this round: commands after a here-document, a quote inside a `#` comment, `<(…)`). A cut that is wrong only makes the user's yes do nothing, so the same question comes back; it never allows more than asked. A maintained parsing library would do most of it: tree-sitter-bash, MIT licensed like the harness, gives each part's exact place in the command. It would be one more dependency of the harness, with compiled parts, installed in every project's harness environment.
> A. Fix: cut the commands with tree-sitter-bash; when it can't parse a command, only the whole command gets a rule, as today. The remaining cutting bugs go with it.
> B. Keep the hand-written parser: the principle is knowingly broken here, recorded in the review ledger. Its known bugs then go to a follow-up issue.
> Recommended: A.

  **Settled 2026-12-21 by the user**: option C, offered by the orchestrator (neither A nor B), after
  asking twice for an explanation: no splitting; a refused chained command gets no rule, and the phase
  runs it again as separate commands, each with its own exact rule if refused. The orchestrator also asked
  #52 to check whether Claude Code names the refused part.

### #52 · implement-task · review round 2 of PR #78 (received 2026-12-21 12:05)

Fixed by default, open to change until the merge: F-020 (the parts of a chained command: a newline
separates commands, a subshell's parts are given without its parentheses). Five findings for the user,
with the phase's recommendation A for each: F-017 (open the story's commit link on the phone, now),
F-018 (a turn ending on a phase line counts as ended even when the lead had stopped), F-021 (a
take-over of a run that died also says the turn was cut), F-022 (a rebuilt worktree forgets its old
runs), F-025 (`*`, `?`, `[` escaped in a file's rule; a command holding `*` gets no rule, only a
take-over).

The phase's text, as sent:

> Round 2 of PR #78's review is verified. All 13 of round 1's fixes are confirmed. 2 fixes were accepted by default and 2 hypotheticals skipped. One accepted fix settles a choice, and the user may change it until the merge: F-020 — the parts of a chained command miss newlines and break inside parentheses. Fix: a newline outside quotes separates commands too, and a subshell's parts are given without its parentheses (`(cd sub && git push)` → `cd sub`, `git push`), each still exact. Set aside: the separators as the contract listed them.
> 1. Five decisions; take them all as recommended (2A, 3A, 4A, 5A, 6A), or one by one?
> 2. F-017 — A. Check it now: open https://github.com/SquarePebble/SPHarness/blob/093e96ea90f85c4f90d9812a16551740c4af868d/docs/stories/HAR-52.story.md on the phone. B. Accept the record as it is.
> 3. F-018 — when the process is gone, A. a turn whose last answer holds a phase line ended well and its question is asked; any other turn did not end, and is resumed with "Go on.". B. Keep "did not end", give the question as its message, the lead asks it.
> 4. F-021 — A. the take-over adds "Your turn was cut" also when the run's last turn did not end. B. Only for a turn the take-over itself stops.
> 5. F-022 — A. a worktree built again forgets the old runs and their files, with the old sessions. B. Keep them; the lead ignores ended runs of an earlier setup.
> 6. F-025 — A. escape these characters in a file's rule; a command holding `*` gets no rule, only a take-over. B. Escape the files' rules; a command with `*` keeps its rule, and its question says the yes covers every command that starts the same.

  **Settled 2026-12-21 by the user**: every recommendation (F-017 to F-025 A), with a precision on
  F-022 offered by the orchestrator and kept by the user: the old runs of a rebuilt worktree are kept as
  an earlier setup, ids and conversations intact, so that #72 can resume one. F-017 checked: the commit
  link opened on the phone. F-020 not reopened.

### #52 · D-1, the follow-up it meant to offer (raised by the orchestrator, 2026-12-21 11:40)

D-1 ("a plan's story can't be read from the phone at its last check") duplicates F-012, which the user
chose. The orchestrator advised not to offer it as a follow-up. **Settled by the user**: tell #52 to
record D-1 as fixed by F-012, no follow-up.

### #52 · implement-task · the story's link (an instruction of the orchestrator, 2026-12-21 10:40)

**Answered in the user's place, by the orchestrator** (found when the user asked, 2026-12-21): after the
404 of #74's story link, the orchestrator told #52 to fix the link "if small, inside #52's scope" and to
say what it chose. #52 chose a link to the branch's last commit (`<url>/blob/<commit>/<story path>`),
over a link to the base branch after the merge, and recorded it in its story's D3 as the orchestrator's
answer. Rests on: nothing the user had decided; the user may change it until #52's merge.

### #52 · implement-task · review round 1 of PR #78 (received 2026-12-21 11:00)

Fixed by default, open to change until the merge: F-001 (a turn stopped after an intermediate answer
counts as stopped), F-016 (AC-11 points to D17). The phase asks first: apply every recommendation, or
one by one?
- **F-002** — a late notice's reply replaces the phase's question. A. The turn's message is its last
  answer that opens on a phase line, else its last answer (recommended). B. Keep the last answer.
- **F-006** — a refused chained command: the allow rule may not cover it. A. Allow the whole command
  and each of its parts, for that turn only (recommended). B. Keep it until a real refusal shows it.
- **F-007** — a refused file action: rule form. A. Claude Code's own forms, `Edit(//abs/path)`,
  `Read(//abs/path)`; contract C-2 changes (recommended). B. Keep `<Tool>(<path>)`.
- **F-012** — principle 7: in process mode the story cannot be read on the phone before the last
  check. A. Push the story's commit before the last check, with its link in the question
  (recommended). B. Keep it, knowingly breaking the principle; D-1 as a follow-up.

  **Settled 2026-12-21 by the user**: apply every recommendation — F-002 A, F-006 A, F-007 A,
  F-012 A. F-001 and F-016 not reopened.

### #52 · implement-task · trial step 3: open #74's story from its link on the phone (received 2026-12-21 10:25)

The lead's last message in "TRIAL 73 lead (process mode)" gives the story's link,
https://github.com/SquarePebble/SPHarness/blob/HAR_74/docs/stories/HAR-74.story.md. A. It opened and
reads well. B. It did not, or reads badly (say what was seen).

### #52 · implement-task · trial step 5: finish #74, merge PR #76 into trial-har52 (received 2026-12-21 10:35)

Step 4 (a take-over mid-turn) came too late: #74's review ended in two minutes; it moves to #75's plan.
On a card in "TRIAL 73 lead (process mode)": finish #74? It merges PR #76 into the throwaway branch
trial-har52 only, never main, and lets #75 start. A. "Finish it" (recommended). B. "Not now".

  **Settled 2026-12-21 by the user**, with the rest of the trial: step 3, the link opened but gave a
  404 (the finish had deleted the branch; #52 now links the commit); step 5, "Finish it". Later steps,
  answered the same way: the take-over mid-turn on #75's plan and its give-back, "Try once more" on
  #75's implementation that quit (a defect of #52, fixed), "Finish it" on #75, #73 closed as not
  planned, and the refused-action path left to the tests (A).

### #52 · implement-task · trial step 2: answer #74's last check on the phone (received 2026-12-21 10:00)

In "TRIAL 73 lead (process mode)", a card: "What should the new page docs/project/trial.md say?"
(1. the issue's words; 2. the same, pointing to epic #73 — the plan's choice; 3. a short paragraph;
4. follow the plan). Any answer serves the trial. A. Answer "follow the plan" (recommended).
B. Another option. Noted for the trial: at the last check the story was not pushed yet, so the lead
gave a path on the Mac, not a link that opens on a phone.

  **Settled 2026-12-21 by the user**: A, "Follow the plan" on the phone.

### #52 · implement-task · trial step: allow a read command on the phone (received 2026-12-21 09:50)

Trial clone `SPHarness-trial` (branch trial-har52), throwaway epic #73 with tasks #74 and #75, led by
"TRIAL 73 lead (process mode)". #74's plan ended on its last check; the lead is held by a permission
prompt for `gh repo view --json url -q .url; git ls-remote origin HAR_74` (read only, to build the
story's link). A. Allow it once, on the phone, in that session; don't answer the card that follows
yet (recommended). B. Deny it.

  **Settled 2026-12-21 by the user**: A, allowed once on the phone.

### #52 · implement-task · the real trial before the pull request? (received 2026-12-21 01:05)

Code done and committed (not pushed), main merged in, agents re-rendered, gate green, a smoke run
with the real CLI worked. The story asks for one real trial before the PR (D5, AC-11): a throwaway
epic of two tiny tasks led in process mode to its last merge, the user on the phone opening a
story from its link, answering a question, allowing one refused action, taking a phase over
mid-turn and giving it back; then the leading session stopped while a phase runs, and a new one
picking the epic up. It creates real issues (one epic, two tasks), branches and labels in this
repository, all removed at the end.
A. Run it now, in a throwaway clone on a throwaway branch with `epic_phases: "processes"`
(recommended: the take-over of a `claude -p` conversation and a cut turn are untested).
B. Open the PR first, trial during the review (against AC-11). C. Not now.

  **Settled 2026-12-21 by the user**: A, run it now.

### #51 · after its merge · a release? (from the orchestrator, 2026-12-21 01:00)

#51 changed the harness (a task too large becomes an epic, the split removed). The projects get it
only from a release (`/sph-release` on the main checkout, then `/sph-update-harness` in each project).
A. Cut a release now: the projects can get #51 at once. B. Wait for the end of the epic (#52, #72):
one release for the whole epic (recommended: #52 and #72 change the same pages again, and the projects
would move twice).

  **Settled 2026-12-21 by the user**: B, one release at the end of the epic.

### #51 · implement-task · finish the task? (received 2026-12-21 00:40)

PR #71: gate passed (3226 tests), three review rounds, the last one clean; nothing left for a
follow-up. Settled by the phase, open to change until the merge: F-002 (phase-protocols.md now says
that a plan made part of an epic leaves the implementation to the epic's session), F-009 (the epic's
session never answers a plan that the user leads).

- **Finish the task?** A. Finish it: wait for CI, merge PR #71 once green, remove the worktree and
  the branch (recommended: the review is clean and the gate green). B. Not now.
- After the merge, the harness changed: a release may be due (`/sph-release`).

  **Settled 2026-12-21 by the user**: A, finish it. Before asking, the orchestrator checked PR #71:
  CI green (3 checks), mergeable with no conflict, the base ahead only by the epic's documents,
  review clean, the trial epic #69 closed and its session removed. F-002 and F-009 not reopened.

### #51 · implement-task · review round 1 of PR #71 (received 2026-12-20 23:14)

The phase asks first whether to apply every recommended option (2A, 3A, 4B) or decide one by one.

- **F-005 — the note "the user leads this plan" still waits for its merge when the plan ends.**
  A plan started by hand that makes its task part of an epic opens the epic's session only once
  that note is on `main`; where `main` refuses a direct push, the note waits in a pull request.
  If it is still not merged at the plan's end, nothing says what happens.
  A. Ask once more for the merge, then open the epic's session anyway (recommended: the plan is
  over, so there is nothing left to take over). B. Ask once more, then end as any plan, starting
  its own implementation. C. Start nothing, and tell the user. D. Leave it unwritten.
- **F-006 — a follow-up of a follow-up of an epic's task proves too large.** The rule looks one
  level up only. A. Walk up the chain of parents until an epic or the top is found (recommended:
  what the user said in round 1 of the plan). B. Keep one level: the deeper one becomes its own
  epic. C. Leave it as written.
- **F-007 — the epic found may be closed.** A. Reopen it and add the tasks. B. Make a new epic at
  the top level that says which closed epic it came from (recommended: closing was the user's
  decision). C. Ask the user each time. D. Leave it unwritten.

Settled by the phase without asking, open to change until the merge: F-002 (phase-protocols.md
still says "file the split"), F-009 (the epic's session could answer a question of a plan that the
user leads).

  **Settled 2026-12-21 by the user**, after asking for an explanation of each: apply every
  recommendation — F-005 A, F-006 A, F-007 B. F-002 and F-009 not reopened.

The questions settled before this page existed are in the stories of #51 and #52: every one was
answered by the user, none in their place.
