# HAR-72 — How the orchestrator leads the user, and the plan's choice in every last check

A task of the epic #47, cut down to its part: the resume of a lost phase went to #80 (D3).

## Problem

Leading epic #47, the session that leads an epic (the orchestrator, `SPHarness/docs/lead-epic.md`) led the user
badly. It put new question cards up while one was open. It sent the phase, as the user's answer, a remark typed on a
card. It recalled a question by its number alone. It broke into the user's discussions with the phases' news. It kept
the queue of questions in its head. It relayed the phases' recommendations instead of judging them with the whole
epic in view, and asked for a merge without checking the pull request. It wrote "Next sign of life" every half hour,
and slipped into English with a user who writes French.

The user set rules for #47, in its documents on the base: `docs/epics/HAR-47/answers.md`, rules 1 to 12 under
"How the orchestrator leads the user"; `questions.md`, the ledger as it was used; `README.md`, "How the orchestrator
asks the user", which says what happened and why each rule. They hold for #47 alone.

In every alignment check, led or by hand, the user cannot see which option the plan chose. In #51's, they asked three
times out of five, and the option "Don't care, follow the plan" meant nothing without it.

## Goal

Every session under `/sph-epic`, on any epic, leads the user by these rules without the user having to give them.
What is under way between the user and the orchestrator — the phases' questions, the user's orders, and the to-dos of each — lives in one ledger per epic, kept by one script. Every alignment check, of a plan or a diagnosis, led or by hand,
shows the plan's choice on its option and has no "don't care" option.

## Out of scope

- Resuming a phase whose process is gone, and the runs that a rebuilt worktree sets aside (#52's F-029): #80, after
  this task (D3).
- #47's own documents: the harness moves no epic's documents; its orchestrator moves what is still in force into the ledger once (D6).
- The rest of #47's `answers.md` ("Decisions on this epic"): that epic's own decisions.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The rules come from the user's own rules, in #47's documents: rules 1 to 12 of `answers.md` "How the orchestrator leads the user", the ledger as it was used, and `README.md` "How the orchestrator asks the user". They are written in the harness, for every epic. The rest of `answers.md` is #47's own and stays out | the issue's scope, and the orchestrator's brief | — |
| D2 | No cap on the review below the method's, no shortcut (the user, #47's `answers.md`, 2026-12-21: "#72 is not cut short"). Nothing of the issue's scope is dropped: its third perimeter moved to #80 (D3) | the user calls the task difficult and very important | — |
| D3 | **This plan made its task part of an epic.** It joined #47, the epic it already belonged to (a led plan; the user's answer through the orchestrator: "A: split as proposed"). #72 keeps two perimeters: how the orchestrator leads the user, and the alignment check. It is retitled "How the orchestrator leads the user, and the plan's choice in every last check". The new task is #80, "A lost phase is resumed with its conversation, and a rebuilt worktree sets nothing aside in silence" (`kind:feature,target:product`), a sub-issue of #47 blocked by #72. It holds the third perimeter, with #52's F-029, and the user's "not cut short" holds for it too. Hand-over: none, since no open issue waited for #72 | the third perimeter is the only code that starts, resumes and refuses processes, a risk the rest does not carry; the whole was one very large pull request. The cut auditor found the criterion met, and the order grounded in the files both tasks change (`lead-epic.md` "Watch" and "Take an epic over", `epic_state.py`) | keep as one task; three tasks, the alignment check its own; #80 before #72 |
| D4 | **One ledger per epic, a script and its JSON.** `SPHarness/scripts/epic_ledger.py` is the single writer of `docs/epics/<prefix>-<N>/ledger.json`. The ledger holds what is under way between the user and the orchestrator, in four kinds of entries: the phases' questions (for the user, for the orchestrator, in discussion, settled, withdrawn; the phase's original text, the rewording, the orchestrator's view, who answered and what it rests on); the user's orders (D26); the orchestrator's own to-dos and promises, and the user's to-dos (D27). The instructions the orchestrator gives a phase on its own are entries too (D17). The epic's tasks are not entries: they stay GitHub issues, which an entry may name. The guards: a question is refused without the phase's original text; `settle --by orchestrator` is refused without what it rests on, and always refused for a question that is always the user's. No hand-written page beside it: the user does not read the ledger, they ask the orchestrator, which answers from the script (`summary`, `show`). The JSON is pushed by `epic_docs.py push` (D20) (the user, relayed by the orchestrator outside the answer form, 2026-12-21, in two messages: the ledger of questions, then the ledger of four kinds that replaces it; confirmed at the alignment check, question 1) | the review ledger's model: one writer, guards a hand edit cannot skip, a state that `epic_state.py` and the wake-up read; one place for everything under way, instead of the orchestrator's memory and two pages | `questions.json` with questions only, beside `answers.md` or `leading.md`; the ledger kept in the orchestrator's memory |
| D5 | The commands, named by the planner (planner's call): `init`; for questions `ask`, `state`, `settle`, `withdraw`; `instruct`; for orders `order`, `lift`; for to-dos `todo`, `done`; to read, `summary` (what is left for the user, what the orchestrator must do, the orders in force, the notice's counts), `next` and `show`. `withdraw` closes a question that no phase waits on any more (the user took the phase over, the phase was started again, the user answered in the phase's session, the phase replaced it), with why, never written as an answer. The name `epic_ledger.py`, for a ledger that holds more than questions | the user's list of what the script answers; without `withdraw`, an obsolete question stays counted and unstacked forever, or is closed with an invented answer of the user | `epic_questions.py`; reading the JSON by hand; `settle` with a made-up answer |
| D6 | An epic whose documents hold an `answers.md` or a hand-written `questions.md` from before the ledger (#47) is read with them until its orchestrator moves what is still in force into the ledger, once, when it takes the epic over (`lead-epic.md`, "Take an epic over", step 1): each order in force with `order`, each open to-do with `todo`, each question still open with `ask`, then pushed at once. Settled questions stay in the old page as history. The harness has no import command (planner's call; the user allowed "moved into the ledger once, or read") | #47 is the only such epic; parsing free-form pages for one epic is fragile code that would run once, and only the entries still in force matter to the next round | an `import` command parsing the hand-written pages |
| D7 | `epic_ledger.py` writes in the edit directory of the documents, `.sph/epics/<prefix>-<N>` of the main checkout. It opens that directory itself, with `epic_docs.py`'s own function, as `open` does. Every write holds one lock, new (`epic_docs.py` has none today) and shared with `epic_docs.py push`, a file lock beside the edit directory, and replaces the file atomically (a temporary file, then a rename): a plan started by hand that writes its order beside the orchestrator, or a push during a write, loses nothing. It reads from where that function would start the directory: the directory itself when it is there; else the branch of the documents' open pull request, when the base refused a direct push; else the base on the remote (planner's call) | the ledger changes between pushes; where the base refuses direct pushes, the latest pushed copy is on the documents' pull request, not on the base | a file outside `docs/epics/`, which `epic_docs.py push` refuses; reading the base only, which would bring settled questions back |
| D8 | **The order of unstacking** (`next`): a question that blocks a merge, then one that blocks a pull request, then the implementations' (`implement-task`, `implement-setup-task`), then the plans' and diagnoses' (`create-plan`, `diagnose-task`), then the orchestrator's own questions about the epic (phase `epic`: a release, a change of the tasks), then the user's to-dos (D27), and the oldest first within each (#47's `answers.md`, rule 7; the place of the orchestrator's own questions is the planner's call) | the user's rule | — |
| D9 | **The alignment check, everywhere.** The story's option is marked on its label "(plan's choice)". There is no "Don't care, follow the plan" option and no recommended label. Picking the plan's choice matches the story: no follow-up question, the story unchanged, the answer noted "plan's choice" in the review record. A durable decision is still marked and routed, and the `Follow-ups` entries are still offered. 2 to 3 options as now (#47's `answers.md`, rule 5, and the issue's scope, "everywhere, not only under an orchestrator") | the user asked three times out of five what the plan chose; with the plan's choice shown, "don't care" adds nothing | keeping "don't care" beside the mark; using the freed slot for a fourth option (planner's call: the rule "the story's choice and what a reasonable person could expect" asks for 2 to 3) |
| D10 | A led alignment question keeps its form's line `Story's choice: <option>`. The orchestrator now shows it: on its card, it marks that option "(plan's choice)", with no recommended label on any option. Its own view, signed (D12), goes in the text before the card, as for any question: the user's rule 8 says "for each question" | one contract less to change in the phases' form; the orchestrator, not the phase, writes the card | a new line `Plan's choice:` in the form; no view of the orchestrator on an alignment question, against rule 8 |
| D11 | **How a question reaches the user** (#47's `answers.md`, rules 1 to 4 and 11): one card, one question. A card holds the whole question and its options, with the recommendation, or the plan's choice, marked on its option. It ends with `Not clear? Answer "explain".`, since a card has four options at most and "explain" is typed in its free text. Before the card come a few lines of text: the links, and what the phase settled by itself. A free answer on a card opens a discussion: answer it in text, and pass nothing on to the phase before the user settles. Each message that waits for an answer holds the whole open question again, with its options | the user's rules | — |
| D12 | **The orchestrator's own view** (rule 8): for each question, apart from the phase's recommendation and signed as its own, the answer it thinks right and why, above all where it disagrees or the phase missed something. It also offers precisions for the agent, as such ("A, telling it also to …"), which the user keeps or drops. The user always decides | the user's rule | relaying the phase's recommendation with "I agree" |
| D39 | **The orchestrator reviews the question itself, not only its options** (D12): it may propose an answer the phase did not offer, say that a question is badly framed or needs none, and add what the phase missed, in its task or against the epic (`lead-epic.md`, "Your own view"; the user, through the orchestrator, at the trial: "j'espère qu'on garde bien le fait que l'orchestrateur revoit les questions et ajoute si besoin des précisions aux réponses"; the cases are the orchestrator's, from leading #47) | the user found it useful each time the orchestrator did it while leading #47 | the view on the offered options only |
| D13 | **Judgment with the whole epic in view** (rule 9): every proposal of a phase that reaches beyond its task (a finish, a cut of a task, new tasks or an epic, a follow-up, a change of scope, a release) is checked against the epic: its goal and decisions, and the other tasks, done, running or to come (an overlap, the order, a duplicate, a file another task changes). The orchestrator tells the user whether it is useful, and why | the user's rule | — |
| D14 | **"Finish the task?" is checked before it is asked**, with the commands that exist, and the question says what was found: CI's checks and whether GitHub can merge with no conflict (`pr_ready.py --pr <P> --work-dir <worktree>`); the pull request's base and merge state (`gh pr view <P> --json baseRefName,mergeStateStatus`), then what the base holds that the branch lacks, only the epic's documents or code, and whether the branch must be brought up to date (from the main checkout, whose refs the worktrees share: `git fetch origin <base>`, then `git log --name-only origin/<branch>..origin/<base>`, which the allow rules let run); that the review ended clean with nothing left (`review_ledger.py show --issue <T> --root <worktree>`); that the story's manual checks are done and their trials cleaned up (the phase's report and story). The merge stays the user's. No new script (planner's call) | each fact already has its command; the issue asks for a check the user can read, not a new verdict | a merge-check script; asking without checking, as before |
| D15 | **A discussion is never interrupted** (rule 6): while one is open, the phases' questions and reports wait silently. They go to the ledger, and the orchestrator answers alone what it may. A wake-up says at most one line, what arrived, without its content. What waits is shown once the discussion is settled | the user's rule | — |
| D16 | **The notice of the ledger** (rule 7): when a question or a to-do for the user arrives — not for the user's own answers, nor between the cards of an unstacking, nor during a discussion (D15), the push included — one plain sentence, never a card, whatever runs: the count per task and phase, then "answer" or "ignore for now". The same line goes to the phone as a push (the `PushNotification` tool; a session without it gives the sentence alone), so that the user knows what waits without opening the app. The cards are for the questions themselves, once the user says "answer". At any moment the user may say to unstack: one card per question, in the order of D8, and each answer goes to its phase at once (the user's answer, through the orchestrator, 2026-12-21: "B", "au moins on a aucun risque de blocage"; the push carrying the same line is the orchestrator's precision, which the user heard and kept) | a card blocks the orchestrator while it is open, and on Remote Control it never times out: a notice left open would hold the whole epic | a card only when nothing can arrive while it is open; always a card |
| D17 | **Visible changes** (the issue's scope): the ledger keeps each question's original text, as the phase sent it, beside the orchestrator's rewording. Every instruction the orchestrator adds to a phase on its own (a constraint, "fix it if small", a choice left to the phase) is recorded with `instruct`, as an answer given in the user's place, with what it rests on | the user found that one such instruction became a decision of #52's story without their seeing it | — |
| D18 | **The user's language** (rule 10): the orchestrator answers the user in the language the user writes in. It writes the epic's documents, the issues and its messages to the phases in English, in every project (the user: alignment check, question 4; rule 10, and the issue's "every session under `/sph-epic`, in every project, must follow them by default") | the user's rule, for every epic | "the language of the project's pages", which no setting gives |
| D19 | **No "Next sign of life", a silent wake-up** (rule 12). A message no longer ends on "Next sign of life: before <HH:MM>". A wake-up with nothing new and nothing waiting for the user writes only `·`. While a question waits, it recalls it in one line: the count per task and phase, then "answer" or "ignore for now". It writes more only for something new: a question, a phase with nothing new for over an hour ("Watch"), a merge. "Waiting for you." ends a message only when a question or a to-do waits for the user (D27), and a normal stop is said as such ("Paused: tell me to go on.", "The epic is over.") | the user's rule; the app already shows whether the session lives | — |
| D20 | **When the ledger is pushed** (rule 7): at the end of a phase, when the user says "ignore for now", and before the orchestrator stops (a pause, the end of the epic, a stop the user announces); at once when an order is given or lifted, since nothing else holds it. Never at each question | each push moves the base, and the open pull requests may then have to be updated; a question is not lost meanwhile, since its phase keeps it | a push at each change |
| D21 | **`answers.md` goes, and no `leading.md` replaces it.** The rules of how the orchestrator leads the user are the harness's (`lead-epic.md`); an epic's own decisions that came from questions are settled questions in its ledger; the rest are the user's orders (D26). An epic's documents are `README.md` and `ledger.json` (the user, relayed by the orchestrator, 2026-12-21; confirmed at the alignment check, question 1) | one place for what the user decided | `answers.md` renamed `leading.md` |
| D22 | `epic_state.py` gives `ledger`, the counts of `epic_ledger.py summary`: `{"for_user": {"questions", "in_discussion", "todos"}, "for_orchestrator": {"questions", "todos", "unsent"}, "orders", "notice"}`, each a number but `notice`, `summary`'s own. The round and the wake-up take their counts from it; `summary` and `show` give the entries | the round and the wake-up read one state (issue's scope) | a second reading of the JSON in `epic_state.py`; the whole `summary` in `epic_state.py` |
| D23 | Every question of a phase goes through the ledger, including the ones the orchestrator answers alone (`ask`, then `settle --by orchestrator`). A question received again, as the phases repeat a waiting question by design, is not added twice: `ask` gives back the entry of the same task, phase and original text that a phase still waits on: open, or settled with its answer not sent yet, which is then sent, never asked again (a withdrawn one, or one settled and sent, is not matched; the user's answer to the code review, F-005). The entry takes the number of the phase's latest message (F-009) and the marks it lacked (F-007): a mark is never taken away. A repeat whose words changed ("question 1 still waits" around it, or reworded) is linked by the orchestrator, `ask --same-as Q-<n>`: no new entry, the new text kept in the entry's `repeats` (the orchestrator's finding from leading #47) | the ledger holds every question with who answered it (#47's `README.md`, "One ledger for every answer"); a phase sends a waiting question again with every remark, and a repeat counted twice would make the notice wrong and the user answer twice | only the user's questions in the ledger; a key made of the phase's question number, which restarts in each message; a text comparison alone |
| D24 | **A new epic has its ledger from its creation**: "Create one" runs `epic_ledger.py init` with `README.md` (the issue's "Done when": a new epic has the ledger "from its creation") | the user's words | an absent ledger read as empty, with no file at creation |
| D25 | **The notice is plain text, by exception to the method's rule** (the user, alignment check, question 2) that a turn needing the user ends on the question tool (`SPHarness/docs/rules.md`, "Asking the user"), which this task says in one line there (durable → `SPHarness/docs/rules.md`) | the user chose a notice that never blocks (D16); without the line, the page and the rule contradict each other | — |
| D26 | **The user's orders**: what the user decides on their own, with no question asked, and that holds until they lift it ("#72 and #80 are not cut short", a pause, "I lead this task", "#70 after the epic", a stronger model allowed for the phases). Each with its date, the user's own words, the tasks it names, and its state, in force or lifted. `lead-epic.md` reads the orders in force where it read `answers.md`: what the user allowed, which tasks they lead, the model of a phase. A plan started by hand that makes its task part of an epic writes its order "the user leads this task's plan" with `order` (`epics.md`), where it wrote a line of `answers.md` (the user, relayed by the orchestrator, 2026-12-21; confirmed at the alignment check, question 1) | the user's own decisions, kept where the orchestrator looks at each round | lines of a page |
| D27 | **The to-dos**: the orchestrator's own to-dos and promises ("check the pull request before asking the merge", "propose a task for X once Y is done", "close the sessions after the finish", "resume that phase"), and the user's (what only the user can do: open a link on the phone, approve a permission prompt, try something). Each open or done. The user's open to-dos count in what is left for the user and in the notice; a new one fires the notice (D16), and `next` gives them after the questions, each asked on a card "done" / "not yet" (the user, relayed by the orchestrator, 2026-12-21; the notice's count is the planner's call that the user saw and kept, which makes them reachable) | a promise kept in the orchestrator's head is lost with its session; what the user must do is a wait like a question, and one counted must be reachable | to-dos outside the ledger; to-dos counted but never asked |
| D28 | `summary` gives the notice's counts, not a sentence: the orchestrator writes the notice in the user's language (D18) from them (planner's call) | a sentence written by the script would be in one language, against rule 10 | a ready-made English line |
| D29 | **The trial, before the merge** (AC-15), as #52's: a throwaway clone of the repository, on a throwaway branch made from `HAR_72`, a new session under `/sph-epic` leading a throwaway epic of two tiny tasks, the user on the phone. The throwaway branch holds this change and names itself as `base_branch` in the clone's `.sph/settings.json`, pushed, so that the epic's documents, its ledger and the merges of its tasks land on it, never on the real base, and each phase's worktree renders the branch's agents; the implementer asks before filing the throwaway issues. Before it starts, the trial checks that the clone's session runs the branch's rendered agents and its `/sph-epic` command, and that a phase's worktree renders the branch's planner. It holds a moment with the user away from the computer, so that the notice's phone push is seen to arrive (Claude Code sends no push while the terminal is active). At the end the issues, branches, labels, sessions and clone are removed (the user's answer through the orchestrator: "A"; the two precisions are the orchestrator's, which the user heard and kept) | only a trial before the merge tests the rules before they ship without bending #80's order (D3) | after the merge on #80; on #80 before the merge despite its blocker |
| D30 | **Settled is not delivered.** An answer or an instruction is marked sent once its message reached the phase (`sent`); `summary` lists, for the orchestrator, the settled questions and the instructions not sent yet, which a session that takes the epic over sends first (the orchestrator's finding from leading #47, where answers held for a batch could be lost) | an orchestrator that stops between `settle` and its message would leave the phase waiting for ever, the ledger saying "settled" | `settle` taken for delivered |
| D31 | **A discussion leaves a trace**: `state --note <text>` appends a note to a question (where a discussion stands, what was said), shown by `show` (the orchestrator's finding) | a session that takes the epic over mid-discussion knows what was said | `in-discussion` with no trace |
| D32 | **The basis of an answer in the user's place is checkable** (the user, alignment check, question 3): `settle --by orchestrator` names it, `--rests-on <id>` (an order in force, or a question that the user settled) with `--why`, or `--only-answer --why <text>` for the case of one sensible answer. A question whose phase said `Whose: the user's` (`--whose user`) is answered by the orchestrator only with `--rests-on` an entry. The marks (`--always-user`, `--blocks merge`) still refuse it in every case (the orchestrator's finding; it enforces the epic's decision 6 and `led-phase.md`'s two cases) | a guard that depends only on the caller's marks lets a forgotten mark answer in the user's place | a free-text `--rests-on` |
| D33 | **A documents pull request that changes only the ledger is asked about at the end of the epic alone**, where the base refuses direct pushes. One that holds other documents (a new epic's `README.md`) is still asked about before a task that needs it. Whether it changes only the ledger is read from its files (`gh pr view <url> --json files`). Everything that reads the ledger goes through `epic_ledger.py`, which reads that pull request's branch (D7): the orchestrator, and a task's planner, which reads the epic's documents with `git show` but what the ledger holds (the orders in force, the questions of its task) with `epic_ledger.py summary` or `show` (`epics.md`, "A task of an epic", step 2); step 3 there tells of a waiting document only when it holds more than the ledger (the user's answer through the orchestrator: "A"; the planner's reading through the script is the orchestrator's precision, which the user heard and kept) | the ledger changes at every phase end: a merge card before each task, and a yes gone stale at the next phase end, for a file that only the script reads | a merge card before each task; pushing the ledger only at a pause and at the end |
| D34 | **A question that arrives during an unstacking and comes before the rest in the order is the next card of that round** (`next --after`): the user is already answering, so it cuts nothing, and the order puts a merge first. Each card is answered before the next one is asked (the user's choice, through the orchestrator, at the code review, F-008: "B", on the orchestrator's view, against the implementer's recommendation of a notice at the end of the round) | a "Finish the task?" that arrived meanwhile would otherwise wait for the next wake-up | one notice at the end of the round; waiting for the next wake-up |
| D35 | **An answer to a phase names its question by number and first words**: `The user's answer: <number> "<the question's first words>" — …`, and `Settled:` the same (`led-phase.md`, "The messages"); a phase that sees first words of another question asks again. The ledger keeps the number of the phase's latest message (the user's answer, through the orchestrator, at the code review, F-009: "A", with the orchestrator's precision of the first words, which the user kept) | the phases renumber their questions in each message: a number alone can land on another question | the number alone, refreshed by the ledger |
| D36 | **Before every card, a message, and the view in the card too.** The orchestrator writes a message to the user before it calls the question tool, never left to its thinking: the question's context in plain words (what happened, what each option does, an example when it helps), the links, what the phase settled by itself, and `My view: <the answer> — <why>`, with the precisions for the agent offered as such; every card has it, the last check's and an unstacking's included. The card holds the view too: its question ends on the same line, or the recommended option carries it in its label; an alignment card, with no recommended label, ends its question on the line (`lead-epic.md`, "Answer or ask"). This replaces D10's "its own view goes in the text before the card" (the user's answer through the orchestrator, at the trial: "C", "je veux les deux : texte avant et aussi […] dans la card") | at the trial the orchestrator wrote no message before either card, only its thinking, which the app showed: its view never reached the user | the view in the card only; in the message only |
| D37 | **Every led plan pushes its story before its last check**, run as a session or as a process: it commits its story and its review record, pushes its branch, and its question gives the link to the story at that commit, `<url>/blob/<commit>/<story path>`, which still opens once the finish has deleted the branch (`led-phase.md`, "A plan's last check"). It was so for a process only (the user's answer through the orchestrator, at the trial: "A", with the orchestrator's precision of the link at the commit, which the user kept) | at the trial, in sessions mode, the orchestrator had no link to give before the last check's card, and the user could not read the plan from the phone | every plan, led or by hand; a process only |
| D38 | **The card's options say who chose them**, in their labels and in the user's language: the orchestrator's own `(my view)`; the phase's recommendation `(the phase's choice)`, or in an alignment check the story's `(plan's choice)`. Both marks show when they differ, so that the user sees at a glance where the orchestrator departs from the phase; one option carries both when they agree; no other recommended label (`lead-epic.md`, "Answer or ask"). The `My view:` line of the message is that line itself with its why, never a paraphrase such as "I recommend it" (the user, through the orchestrator, at the trial: "ce que j'aime bien aussi c'est que tu indiques dans les choix en dessous ton choix (surtout si différent de ton choix)"; the paraphrase is the trial's finding on #84's last card) | the user reads on the card alone where the orchestrator and the phase part | a recommended label only |

## Contracts

### New

- **C-1 `SPHarness/scripts/epic_ledger.py`**, run from any checkout of the repository. Every command takes
  `--issue <E>`, the epic, and prints one JSON object. Its text arguments are checked by the script, not by the
  argument parser: one that is missing or empty, where it is required, is a refusal (exit 1).
  - `init` → `{"status": "created" | "exists"}`: writes an empty ledger when there is none.
  - **Questions.** `ask --task <T> --phase create-plan|diagnose-task|implement-task|implement-setup-task|epic
    [--number <k>] --whose user|orchestrator --original <text> [--rewording <text>] [--view <text>]
    [--blocks merge|pull-request] [--always-user issue|publication|principle|surface] [--same-as Q-<n>]` →
    `{"id": "Q-<n>", "state", "status": "added" | "known"}`. `--original` is required: the one question as the
    phase sent it, its options included. `--number` is its number in the phase's message, which the answer names:
    required but for phase `epic`, where it is `null`. `--whose` is the phase's own `Whose:` line, and gives the
    first state, `for-user` or `for-orchestrator`; a question marked `--always-user` or `--blocks merge` is
    `for-user` whatever it says, since only the user may answer it. `known`: a question of the same task, phase and
    original text that a phase still waits on is already there — open, or settled with its answer not sent yet;
    its entry is given back, taking the `--number` given (the phase's latest) and the marks given that it lacks (a
    mark is never taken away, and a marked question goes `for-user`: an answer of the orchestrator's, not sent, is
    then dropped, kept in `notes`), and nothing else is written. `--same-as`
    names such a question that this one repeats in other words: nothing new is added, the text is appended to
    that entry's `repeats`, the number and the marks as above, and the answer is `known`. It is refused for an
    unknown id, a question withdrawn or settled and sent, or one of another task or phase. Phase `epic` is the orchestrator's own question about the
    epic, `--task` then the task it is about, or the epic's number.
  - The marks, each one case of `led-phase.md`'s "Whose": `--blocks merge`, a question whose answer a merge waits
    on ("Finish the task?"); `--blocks pull-request`, a question of an implementation that waits on it before it
    opens its pull request; `--always-user issue`, an issue to file; `publication`, a release or anything else
    published; `principle`, a breach of a principle; `surface`, a change of the user's flows or of where their
    settings and files live.
  - `state --id Q-<n> [--to for-user|for-orchestrator|in-discussion] [--note <text>]` → the entry; `--note` is
    appended to its `notes`, with its time. Refused with neither option, `--to` refused on a settled or
    withdrawn question, and `--to for-orchestrator` on a question marked `--always-user` or `--blocks merge`; a
    note on one is kept.
  - `settle --id Q-<n> --by user|orchestrator --answer <text> [--rests-on <id>] [--only-answer] [--why <text>]` →
    the entry. `--by orchestrator` needs `--why` and one basis: `--rests-on`, an order in force or a question that
    the user settled, which must exist in that state; or `--only-answer`, the case of one sensible answer. It is
    refused for a question whose `whose` is `user` unless `--rests-on` is given, and always refused for a question
    marked `--always-user` or `--blocks merge`.
  - `sent --id Q-<n>|I-<n>` → the entry: its answer, or the instruction, reached its phase; refused for a question
    not settled, for one of phase `epic` (no phase waits on it, and `unsent` leaves it out), and once sent.
  - `withdraw --id Q-<n>|I-<n> --why <text>` → the entry, its `withdrawn` set: a question that no phase waits on any
    more, open or settled with its answer not sent (state `withdrawn`, its answer kept); or an instruction not
    sent. Either leaves `unsent`, never marked sent; refused once sent or withdrawn.
  - **Instructions.** `instruct --task <T> --phase <phase> --text <text> --why <text> [--rests-on <id>]` →
    `{"id": "I-<n>"}`: an instruction the orchestrator gives a phase on its own, an answer given in the user's place,
    recorded before it is sent.
  - **Orders.** `order --words <text> [--task <T>]…` → `{"id": "O-<n>"}`, in force: the user's own words.
    `lift --id O-<n> --why <text>` → the entry, lifted.
  - **To-dos.** `todo --for orchestrator|user --text <text> [--task <T>]…` → `{"id": "T-<n>"}`, open.
    `done --id T-<n> [--note <text>]` → the entry, done.
  - **Reads.** `summary` → `{"for_user": {"questions", "in_discussion", "todos"}, "for_orchestrator":
    {"questions", "todos", "unsent"}, "orders": [<order in force>…], "notice": {"count", "by_task": [{"task",
    "phase", "count"}]}}`: the lists hold entries; `unsent` the settled questions and the instructions not sent;
    `notice` counts the questions for the user and the user's open to-dos, a to-do counted under its first task,
    phase `null`. `next [--after <id>]` → `{"entry": <entry> | null}`: the first `for-user` question in the order
    of D8, else the user's oldest open to-do; with `--after`, the entry of the card just answered: a question
    still `for-user` before it in that order, which arrived during the unstacking, else the first one after it, so
    that one unstacking gives each entry once and a question that arrives meanwhile, a merge first, comes next
    (D34). A to-do answered "not yet" stays open. `show [--id <id>] [--kind question|instruction|order|todo] [--state
    <state>]` → `{"entries": [<entry>…]}`.
  - An entry: `id`, `kind`, `received` (UTC, ISO 8601), `tasks` (the issues it names), and by kind:
    - a question: `phase`, `number`, `original`, `repeats` (`[{"text", "at"}]`), `rewording`, `view`, `whose`,
      `blocks`, `always_user`, `state` (`for-user`, `for-orchestrator`, `in-discussion`, `settled`, `withdrawn`),
      `notes` (`[{"text", "at"}]`), `answer` (`null`, or `{"by", "text", "rests_on", "only_answer", "why", "at"}`),
      `sent` (`null`, or its time), `withdrawn` (`null`, or `{"why", "at"}`);
    - an instruction: `phase`, `text`, `rests_on`, `why`, `sent`, `withdrawn` (`null`, or `{"why", "at"}`);
    - an order: `words`, `state` (`in-force`, `lifted`), `lifted` (`null`, or `{"why", "at"}`);
    - a to-do: `for` (`orchestrator`, `user`), `text`, `state` (`open`, `done`), `done` (`null`, or `{"note", "at"}`).
  - Writes go to the documents' edit directory (D7), under the lock that `epic_docs.py push` takes too, each one an
    atomic replacement of the file. Reads take the directory, else the documents' open pull
    request's branch, else `origin/<base>`. A ledger that does not exist reads as empty. When the branch of a
    documents' pull request closed unmerged holds changes of the ledger, every command is refused, `the ledger's
    pull request was closed unmerged`, as `epic_docs.py open` is, so that no directory made from the base holds
    the older ledger, and `epic_state.py` gives `null` with a warning: the base's ledger is
    older (the user's answer to the code review, F-012).
  - Exit codes: 0 done; 1 refused, `{"error", "detail"}` (a guard, a missing or empty text, an unknown id, a
    question already settled or withdrawn, an answer already sent, a basis that is not an order in force or a
    question the user settled, an order already lifted, a to-do already done, an issue that is not an epic, a
    ledger left in a pull request closed unmerged); 2 bad arguments, or git, `gh` or the project's settings failed.
- **C-2 `docs/epics/<prefix>-<N>/ledger.json`**, written only by C-1: `{"version": 1, "epic": <N>,
  "entries": [<entry>…]}`.
- **C-3 The allow rules of `epic_ledger.py`** in `SPHarness/install/claude-settings.json`, in the two forms its
  sibling epic scripts have (`python SPHarness/scripts/epic_ledger.py:*`, `python
  **/SPHarness/scripts/epic_ledger.py:*`): the orchestrator runs it at every round, a discussion included.

### Changed

- **C-4 `epic_state.py`'s JSON** gains `ledger`: `{"for_user": {"questions", "in_discussion", "todos"},
  "for_orchestrator": {"questions", "todos", "unsent"}, "orders", "notice"}`, the length of each list of C-1's
  `summary`, and its `notice` as it is; or `null` with a warning when the ledger cannot be read.
- **C-7 `epic_docs.py push`** takes the new lock of the edit directory (D7) while it commits and removes the directory; `epic_ledger.py`'s writes take the same one.
- **C-5 The alignment check** (`SPHarness/scripts/agent_templates/_planner.md.j2`): the option
  `Don't care, follow the plan` is gone; the story's option carries `(plan's choice)` on its label.
- **C-6 The documents of an epic** (`SPHarness/docs/epics.md`): `README.md` and `ledger.json`; no `answers.md`. An
  epic made before the ledger is read with its `answers.md` and `questions.md` until they are moved (D6).

## Design

### The ledger (`epic_ledger.py`)

The script follows the review ledger's model: one writer, JSON out, guards that the caller cannot skip by editing the
file. It writes through the edit directory of the documents (D7), which `epic_docs.py`'s open function gives, made
from the remote or resumed. It neither commits nor pushes: `epic_docs.py push` does, at the moments of D20, and the
next write opens the directory again. Its reads follow D7's order, so that a ledger pushed into the documents' pull
request, where the base refuses direct pushes, is the one read.

The guards answer the user's rule "always the user's" (`led-phase.md`, "Whose"). The orchestrator marks such a
question at `ask`, and no `settle --by orchestrator` passes on it afterwards. Every settlement by the orchestrator,
and every instruction, carries what it rests on. A repeat of a waiting question is recognized by its task, phase and
original text (D23). An order is the user's own words: the orchestrator writes it only from them.

No script names `answers.md` today: neither `epic_state.py` nor `epic_docs.py`. The planner reads an epic through
`epics.md` ("A task of an epic", "A task that proves too large"). The issue's line "the tools that name it … and their
tests follow" is met by `epics.md`, `lead-epic.md` and `SPHarness/tests/docs/test_on_demand_docs.py`.

### `lead-epic.md`, section by section

- **"Where the epic stands"**: `epic_state.py`'s `ledger` (C-4), whose counts the round and the wake-up use.
- **"Take an epic over"**: step 1 reads the ledger (`epic_ledger.py summary`): the orders in force say what the user
  allowed and which tasks they lead; the open entries say what waits; `unsent` is sent first (D30). An epic made
  before the ledger, with `answers.md` or a hand-written `questions.md` and no `ledger.json`, has what is still in
  force moved once, then pushed (D6). Step 4 reads "a phase whose order in force says the user leads it".
- **"The round"**: step 2 pushes the ledger at the end of a phase (D20). Step 3 asks about a waiting documents
  pull request before a task that needs it only when it holds more than the ledger, else at the end (D33). Step 4 reads "a phase that an order says
  the user leads". Step 5 records each question received with `ask`, the orchestrator's own included (D23); a repeat
  gives back its entry. Step 7 is no longer "Ask the user everything that is theirs, in one batch": it becomes the
  notice (D16), or the next card when the user is unstacking, never while a discussion is open (D15). A new step,
  before the notice: the orchestrator's open to-dos that are due now. "The model of a phase": "no order allows a
  stronger model".
- **"Answer or ask"**, rewritten: one card, one question (D11); the orchestrator's view and precisions (D12), also
  on an alignment question, in the text before its card (D10); the judgment with the whole epic (D13); a free
  answer opens a discussion (D11, state `in-discussion`); each answer given alone is recorded with
  `settle --by orchestrator` and said in the next message; every instruction of its own with `instruct` (D17); the
  user's language (D18). The part on `answers.md` goes.
- **A new section, "The ledger"**: the four kinds of entries and when each is written. Questions: `ask`, `state`,
  `settle`, `sent` once the message reached the phase, `state --note` during a discussion, `ask --same-as` for a
  repeat in other words, and `withdraw` on a take-over, a phase started again, an answer given in the phase's
  session, a question the phase replaced. Instructions: `instruct`. Orders: from the user's own words, `order` and `lift`, pushed at
  once. To-dos: `todo` for a promise of the orchestrator or what only the user can do, `done`. The section also
  says how the orchestrator answers the user from `summary` and `show`, the notice (D16, D28), the unstacking order
  (D8), when the ledger is pushed (D20), and that a write after a push opens the directory again.
- **A new section, "Before a merge"**: the checks of D14, said in the question.
- **"Watch"**: the wake-up is silent (D19), one line during a discussion (D15).
- **"When something stops"**: "the time on the last line is past" goes. The user sees that the orchestrator stopped
  because its session shows offline in the app and on the phone.
- **"The last line of a message"**: `Next sign of life` goes (D19). A message ends on a last line only when one
  applies (`Waiting for you.` when a question or a to-do waits for the user (D19, D27), `Paused: tell me to go on.`, `The epic
  is over.`), and a wake-up with nothing new and nothing waiting is the single `·`.
- **"What the user can do"**: a pause is an order.
- **"The end"**: push the ledger.
- **"The tools"**: the phone push (`PushNotification`), marked optional: without it, the notice is the sentence
  alone.

### `led-phase.md`

- "The messages": `Story's choice: <option>` stays in place of `Recommended:`, and the orchestrator now shows it,
  marked on its option (D10).
- "Leading a phase", "What you may answer alone": the user's questions are reworded with the orchestrator's own view,
  signed (D12). The alignment card has no recommended label, shows the plan's choice, keeps the words that open each
  of its questions, and is preceded by the orchestrator's signed view.

### `epics.md`

- "What an epic is": the documents are `README.md` and `ledger.json`, written only by `epic_ledger.py` (C-6), and
  the table's line "the answers given in the user's place" points to the ledger. An older epic's `answers.md` and
  hand-written `questions.md` are read as D6 says.
- "Create one", step 4: `README.md`, then `epic_ledger.py init` (D24).
- "A task of an epic": step 2 reads the documents with `git show`, and the ledger with `epic_ledger.py summary`
  or `show`, never its file on the base; step 3 tells of a waiting document only when its pull request holds more
  than the ledger (D33).
- "A document that waits": a pull request that changes only `ledger.json` is asked about at the end of the epic
  (D33).
- "What `open` answers": a change of `ledger.json` among the `changes` is the orchestrator's ledger, pushed with the
  rest without asking. A led planner that writes the documents of an epic, as when its task joins it, finds it
  there.
- "A task that proves too large": the line of `answers.md` becomes an order (D26). Started by hand, the plan
  records with `epic_ledger.py order` that the user leads this task's plan and that its implementation is the
  epic's session's. "I lead this epic by hand" writes no order. Its wait for the merge, and FINALIZE, speak of the
  ledger.

### `rules.md`, "Asking the user"

One line (D25): the orchestrator's notice of what waits is a plain sentence and a phone push, never a card, so that it
never blocks the session that leads an epic; the questions themselves are asked on cards.

### The alignment check (`_planner.md.j2`)

The paragraph "The question." keeps its opening words, its numbering and its 2 to 3 options with the same care, and
the rule that orders the options while ignoring the story's choice. "with no recommended label and no shortcut,
except the fixed last option below" becomes "with no recommended label", and the story's option carries
`(plan's choice)` at the end of its label. The fixed `Don't care, follow the plan` option and its description go. Its
effects move to the plan's choice: picking it matches the story. An explained question is asked again in the same
form, with the plan's choice marked and no recommended label. `explaining.md`, step 4, `phase-protocols.md`
(FINALIZE) and `adversarial-review.md` ("The alignment check") say the same in one line each.

## Acceptance criteria

- **AC-1** `epic_ledger.py ask` records a question with its number, original text, rewording, the orchestrator's
  view and whose it is, and gives its id and state. It refuses a missing or empty `--original`, with exit 1 and
  nothing written. A repeat of an open question (same task, phase and original text) answers `known` with the
  existing entry, and writes nothing; `--same-as` appends a reworded repeat to `repeats`, refused for an unknown or
  closed target or one of another task or phase; `--number` is required but for phase `epic`. Verified by: `SPHarness/tests/test_epic_ledger.py`.
- **AC-2** `settle --by orchestrator` is refused without `--why`, without a basis, with a `--rests-on` that is
  neither an order in force nor a question the user settled, with `--only-answer` on a question whose `whose` is
  `user`, and for a question marked `--always-user` (each value) or `--blocks merge`; each with exit 1 and nothing
  written. `settle --by user` passes on all of them, and a settled or withdrawn question cannot be settled again.
  `sent` marks a settled question or an instruction once, and `summary`'s `unsent` lists those not marked. Verified by: `SPHarness/tests/test_epic_ledger.py`.
- **AC-3** `instruct` records an instruction, refused without `--why`; `withdraw` closes a question with its
  reason, refused without it; `state --note` appends a note, and `state` with neither `--to` nor `--note` is
  refused. Verified by: `SPHarness/tests/test_epic_ledger.py`.
- **AC-4** `order` records the user's words in force, refused without them; `lift` lifts it with why, once. `todo`
  records an open to-do for the orchestrator or the user; `done` closes it, once. Verified by:
  `SPHarness/tests/test_epic_ledger.py`.
- **AC-5** `summary` gives what is left for the user (questions for the user, in discussion, the user's open to-dos),
  what the orchestrator must do (its questions, its open to-dos), the orders in force, and the notice's counts per
  task and phase. `next` gives the first `for-user` question in the order of D8, or `null`: blocks a merge, blocks a
  pull request, an implementation, a plan or a diagnosis, the orchestrator's own, the oldest first; then the user's
  oldest open to-do; `next --after <id>` gives the following one, so that an unstacking asks each once. Verified by:
  `SPHarness/tests/test_epic_ledger.py`.
- **AC-6** The script writes `ledger.json` in the documents' edit directory, opened as `epic_docs.py open` opens it,
  and only there, never committing nor pushing; `epic_docs.py push` then pushes it like any document. Its reads take
  the edit directory, else the documents' open pull request's branch, else the base on the remote, and an absent
  ledger reads as empty. `init` writes an empty ledger once. Writes hold the lock that `epic_docs.py push` takes,
  and replace the file atomically: two writers in turn lose nothing. Verified by: `SPHarness/tests/test_epic_ledger.py`,
  `SPHarness/tests/test_epic_docs.py` (push takes the lock), on a
  throwaway repository, as `test_epic_docs.py` does, the pull request's case included.
- **AC-7** `epic_state.py` gives `ledger`, the counts of `summary`, or `null` and a warning when it cannot be read.
  Verified by: `SPHarness/tests/test_epic_state.py`.
- **AC-8** `SPHarness/install/claude-settings.json` allows `epic_ledger.py` in both forms, as its sibling epic
  scripts. Verified by: `SPHarness/tests/agents/test_claude_settings.py` (`SCRIPTS`).
- **AC-9** The alignment check of a rendered plan and diagnosis agent marks the story's option `(plan's choice)`,
  and holds no `Don't care, follow the plan` and no recommended label. Picking the plan's choice still routes a
  durable decision and offers the follow-ups. Verified by: `SPHarness/tests/agents/test_planner_variants.py`,
  `SPHarness/tests/agents/test_question_rule.py`.
- **AC-10** `explaining.md`, `phase-protocols.md` and `adversarial-review.md` describe the alignment check with the
  plan's choice and no "don't care" option. No file under `SPHarness/docs/` or `SPHarness/scripts/agent_templates/`
  names `Don't care, follow the plan`. Verified by: `SPHarness/tests/docs/test_on_demand_docs.py`.
- **AC-11** `led-phase.md` says that the orchestrator marks the `Story's choice` on its option, that its own view
  goes with each question it rewords, and that an alignment card has no recommended label and follows that view.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py`, `test_the_led_phase_page_holds_its_contract`
  (`LED_RULES`, "The messages" and "Leading a phase").
- **AC-12** `lead-epic.md` holds, in its sections, the rules of D8, D10 to D20, D23, D25 to D28, and no line
  `Next sign of life`. `LEAD_RULES` pins each rule, by section, as it does today. Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py`, `test_the_lead_epic_page_holds_its_rules`, and a named manual check:
  the acceptance auditor reads `lead-epic.md` against D8, D10 to D20, D23 and D25 to D28.
- **AC-13** `epics.md` names the documents `README.md` and `ledger.json`, and "Create one" runs `epic_ledger.py
  init`. It says that an epic made before the ledger is read with its `answers.md` and `questions.md` until its
  orchestrator moves what is in force (and `lead-epic.md`, "Take an epic over", step 1, says when and how), that a plan started by hand records its order with `epic_ledger.py order`,
  and that a `ledger.json` among `open`'s `changes` is pushed without asking. `lead-epic.md` and `epics.md` name
  `answers.md` only for the older epic. "A task of an epic" reads the ledger through `epic_ledger.py`, and a
  documents pull request that changes only the ledger is asked about at the end of the epic (D33). Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py`.
- **AC-14** `rules.md`, "Asking the user", holds the line of D25. Verified by:
  `SPHarness/tests/agents/test_waiting_rule.py`, `test_rules_state_the_rule_for_people`.
- **AC-15** A session under `/sph-epic` asks by these rules with no rule given by the user. Verified by: a named
  manual check, the trial of D29, before the merge. The user checks:
  - one card per question;
  - the notice as one sentence, and its phone push arriving while they are away from the computer;
  - the plan's choice marked, with no "don't care" option;
  - the orchestrator's own view on each question;
  - the ledger written by `epic_ledger.py`: questions, an order, a to-do;
  - a silent wake-up.

## Task breakdown

1. **The ledger script** — `SPHarness/scripts/epic_ledger.py`, `SPHarness/tests/test_epic_ledger.py` (AC-1 to
   AC-6), tests first; its allow rules in `SPHarness/install/claude-settings.json` and `SCRIPTS` of
   `SPHarness/tests/agents/test_claude_settings.py` (AC-8); the script among the epic scripts of
   `SPHarness/tests/test_project_prefix.py`, as its siblings are.
2. **`epic_state.py`** — `ledger` (AC-7), its docstring, `SPHarness/tests/test_epic_state.py`.
3. **The alignment check** — `SPHarness/scripts/agent_templates/_planner.md.j2`, `SPHarness/docs/explaining.md`,
   `phase-protocols.md`, `adversarial-review.md`, `led-phase.md` ("The messages"); the tests of AC-9 and AC-10, and
   `LED_RULES["The messages"]` in the same step (AC-11).
4. **`lead-epic.md`** — the sections of the Design, every `answers.md` in it (steps 1 and 4 of "Take an epic over",
   steps 2 and 4 of "The round", "The model of a phase", "Answer or ask", "The end"); `led-phase.md` ("Leading a
   phase"); `LEAD_RULES` and `LED_RULES["Leading a phase"]` (AC-11, AC-12).
5. **`epics.md`** (AC-13) and **`rules.md`**, "Asking the user" (AC-14).
6. Re-render the agents, run `python SPHarness/scripts/sync_project.py` (this repository's `.claude/settings.json`
   gets the allow rules), the pre-commit run, the pull request; after its review, the trial of AC-15.

## Notes for the implementer

- `epic_ledger.py` goes into `_scripts()` (with arguments that work, such as `["summary", "--issue", "7"]`),
  `SCRIPT_NAMES` and, as it reads the base setting, `BASE_READERS` of `SPHarness/tests/test_project_prefix.py` (R2-6).
- The ledger's reads and `open_documents` take where the documents start from one public function of `epic_docs.py`,
  not a copy of its private helpers (R2-15).
- The ledger's free texts: `--original`, `--words` and `--answer` are kept verbatim, as the phase or the user wrote
  them; the orchestrator's own texts (`--rewording`, `--view`, `--why`, `--note`, a to-do) are in English, as the
  epic's documents (D18) (R2-19).
- A plan started by hand that joins an existing epic records its order and starts `epic_session.py` once `push`
  answers `pushed` or `pull-request`: `summary` reads the documents' pull request (D7). The wait for the merge stays
  for a new epic's `README.md`, which the tasks read on the base (R2-10, R2-16).

## Risks

- The trial of AC-15 needs a live epic led by the branch's pages, before the merge, and about an hour of the user's
  attention on the phone.

## Trials

Made before the merge (2026-12-21 and 22), as D29 says: a throwaway clone of the repository on a throwaway branch,
`trial-har72`, made from `HAR_72` and naming itself as `base_branch`; a throwaway epic, #82, of two tiny tasks of the
factory lane, #83 then #84 (one line each in the same page), led to its last merge into that branch by a session of the
app started in the clone with `/sph-epic 82`, the phases run as sessions. Before it started, the clone's planner was
checked to mark `(plan's choice)` with no "don't care" option, and its `/sph-epic` to follow the branch's
`lead-epic.md`. The user followed and answered from the phone. At the end the session, the branch, the label
`base:trial-har72`, the clone and its worktrees were removed; the three issues were closed by the trial itself.

**What held:**

- One card per question, each with its whole question and options, ending on `Not clear? Answer "explain".`.
- The notice: one plain sentence, never a card ("Epic #82: 1 question waits for you, from the plan of #83 — "answer"
  or "ignore for now"?"), and on "answer" the card. A wake-up while it waited recalled it in one line.
- The last checks: the plan's choice marked `(plan's choice)`, no "don't care" option, no recommended label.
- "Finish the task?" checked before it was asked, and what was found said: CI, the review, the conflicts, a base that
  moved since the branch was cut.
- The ledger, written by `epic_ledger.py` alone: the five questions with the phase's text, the view and the user's
  answer, the two "Finish the task?" marked `--blocks merge`, every answer marked sent but the epic's own question,
  which goes to no phase, and one to-do of the orchestrator's, closed. It was pushed at the end of each phase.
- Once the page was read again, the view was judged with the whole epic in view: #84's rested on the user's answer
  in #83, and added a point that the plan had missed, offered as such.

**What the trial corrected:**

- *The view never reached the user.* The orchestrator wrote its view in the ledger, then put up its cards with no
  message before them: the text the user saw above each card was its thinking, which the app shows. A message is now
  written before every card, before the question tool is called, ending on `My view: <the answer> — <why>`, and the
  card holds the view too (D36). The line is that line with its why, never "I recommend it", as the last card wrote it;
  and the options say who chose them, `(my view)` beside the phase's or the plan's choice (D38).
- *No link before the last check.* In sessions mode the plan's story was not pushed at its last check, so the
  orchestrator had no link to give: every led plan now pushes it first, in both modes, its link at the commit (D37).
- *The user's wish, kept:* the orchestrator reviews the question itself, not only its options (D39).

**Seen, not changed:**

- *The phone push.* The orchestrator called `PushNotification` with each notice, twice, and Claude Code answered
  "Terminal notification sent. Mobile push requested." both times; the second time the user was away from the Mac,
  the phone locked. Nothing reached the phone. The harness's part holds; the cause is outside it (the Claude app's
  notification settings, the account, or Remote Control), left to the user to look at. The rule keeps the push: a
  session without it gives the sentence alone.
- *A fix of the page reaches a running orchestrator only once it reads the page again.* The session read the commit of
  the first fix and still followed the page as it had read it at its start; it followed the fix after the user told
  it to read `lead-epic.md` again. A leading session that the harness moves under it, or that is resumed, may need to
  read its pages again: for #80, which resumes lost phases, to weigh.
