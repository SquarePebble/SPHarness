# HAR-96 — The ledger can correct a settled answer and amend a done note

## Problem

The session that leads an epic (the orchestrator) keeps what is under way with the user in the epic's ledger, written
only by `SPHarness/scripts/epic_ledger.py`. Leading epic #47, it could not record two things that happened:

- **A settled answer that the user corrects.** The user clicked the wrong option on a card of #80, asked for the
  question again and gave another answer. `settle` refuses a question already settled, so the correction went into a
  note, and the entry's `answer` still holds the wrong one: a session that takes the epic over reads it as the user's
  answer (`Q-1` of `docs/epics/HAR-47/ledger.json`).
- **The note of a done to-do that proves wrong.** A to-do of the user was closed with a cause that the user corrected a
  minute later. `done` refuses a to-do already done, so the note stays wrong (`T-1` of the same ledger).

The correction has no form on its way to the phase either: `SPHarness/docs/led-phase.md` has a line for an answer to a
question that waits, named by its number in the phase's latest message, and says that anything else is the
orchestrator's word, never the user's.

And a phase could not always record it. The user skips a finding of the code review by mistake, then says "fix it":
`SPHarness/scripts/review_ledger.py set` takes back an accepted finding, but refuses one that the user rejected, so the
review's record, and the pull request's comment made from it, go on saying that the user refused the fix. It is so in an
implementation that the user leads by hand too.

## Goal

The ledger always reads as what holds now: a corrected answer and an amended note replace the wrong ones, which stay in
the entry's history. A correction reaches the phase as the user's decision, and the ledger says whether it did. A decision
of the user on a finding of the review can be corrected both ways.

## Out of scope

- The two entries of #47's ledger: that epic is closed, and their notes say what happened.
- The user's words of an order, a question's original text, an instruction: a wrong order is lifted and given again, a
  wrong instruction is followed by another one.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Two new commands, `correct` for a settled answer and `amend` for the note of a done to-do (planner's call for the names, as for the ledger's other commands) | replacing what is recorded is always explicit: a second `settle` or `done` run by mistake stays refused | `settle` and `done` accepted again, with a flag |
| D2 | `correct` takes the guards of `settle`, by the same code, and one more: an answer of the orchestrator never replaces the user's. The user's answer may replace the orchestrator's | the issue's scope; the user may disagree with an answer given in their place (`lead-epic.md`, "Answer or ask") | — |
| D3 | `correct` needs `--reason`, why the answer changed, kept in the history. It is apart from `--why`, which says what an answer in the user's place rests on (planner's call) | the issue asks for "when and why it changed"; one flag with two meanings would be misread | `--why` for both |
| D4 | A correction puts the entry's `sent` back to `null`, the old time kept in the history with the old answer. The entry is then in `summary`'s `unsent` until `sent` is run again, as any answer not sent; a question of the orchestrator's own about the epic goes to no phase, and is never there (planner's call) | "whether the corrected answer was sent to the phase again is recorded, as `sent` is" (the issue); a session that takes the epic over sends `unsent` first, so a correction is never lost. `summary` keeps its lists and its rules: its entries, printed whole, show `history` as any field, which the take-over reads | a second field, `resent`, that `summary` would have to learn |
| D5 | A correction has its own line in a message to a phase, in `led-phase.md`: it names the question by its first words, with no number, and says what it replaces. The phase that receives it, a later one than the one that asked included, changes what the old answer decided | without a line, the phase takes the correction as the orchestrator's word, not the user's; with today's line, its number is one of the phase's latest message, where the question no longer is, and the phase asks again | free text; today's line with an old number; a second line for an answer that the orchestrator corrects itself, which is its own word already |
| D6 | `amend` is for a to-do only, not for the reason of a lifted order, which the issue leaves open ("if useful") | no lifted order's reason ever proved wrong, and nothing reads it: an order lifted says nothing to the next session | `amend` for both |
| D7 | The ledger stays at version 1: an entry written before has no `history` and reads as one never corrected (planner's call) | the ledgers that exist stay readable, as they did when an instruction got its `withdrawn` | a version 2 and a migration |
| D8 | A corrected answer that no phase will ever receive, its task merged, stays `settled`: `withdraw` then only takes it out of `unsent` | it is still what the user decided: withdrawn, it could no longer be what a later answer rests on, nor be corrected again | the state `withdrawn`, as for an answer that never reached its phase |
| D9 | After a correction, the orchestrator looks at what rests on the corrected answer (`rests_on`): its own answers and instructions (planner's call) | an answer given in the user's place because of a wrong answer is wrong too, and nobody else sees it | leaving it out, as the issue does not name it |
| D10 | The review ledger is widened in this task: `set` takes back a rejection that the user made, a "skip" or a follow-up; one made by a default or by the verifier stays refused (the user's answer, through the orchestrator, at round 1 of the review: "A: in this task") | without it the correction of a "skip", one of the likeliest, reaches a phase that cannot record it; the script already has the path that takes a decision back | a follow-up issue, the record staying wrong until it ships |
| D11 | The implement agents' prompt sends to "Changing a settled finding" for an answer that the user gave on a finding too, not only for a settled one (implementer's call) | without it, an agent that the user leads by hand never learns that a "skip" may be changed | the two pages alone |
| D12 | When a decision changes after the review's comment was posted, `finish` updates that comment in place (the user's answer, through the orchestrator, at round 1 of the code review: "A: update the existing comment in place (still one comment per review)"). It does so after a new round too, where a second comment was posted until now (implementer's call, from "still one comment per review") | the pull request never says that the user refused a fix that they asked for | a second comment; the old comment kept, with a word to the user |
| D13 | A decision changed after the last allowed round, its change committed: one more round is offered, and stopping there records the change as done (the user's answer, through the orchestrator, at round 2 of the code review: "A") | the record is true, a breach that was fixed included, and the user keeps the choice of a check | no question about one more round; the wrong offer left as it is |
| D14 | A follow-up that the user declined, then asks for, is offered again: their last decision counts, and an issue already filed stays (the user's answer, through the orchestrator, at round 2 of the code review: "A") | a request must not be accepted, then lost | refusing it, the first outcome being final |

## Contracts

### New

- **C-1 `epic_ledger.py correct`** `--issue <E> --id Q-<n> --by user|orchestrator --answer <text> --reason <text>
  [--rests-on <id>] [--only-answer] [--why <text>]` → the entry. The new answer becomes `answer`, of the shape that
  `settle` writes; the old one goes to the end of `history` with its `sent` and its `withdrawn`, and both become `null`. Refused (exit 1,
  the ledger unchanged): a question that is not settled; an empty or missing `--answer` or `--reason`; `--by
  orchestrator` when the current answer is the user's; every refusal of `settle` on `--rests-on`, `--only-answer`,
  `--why`, `whose` and the marks. An answer not sent yet may be corrected.
- **C-2 `epic_ledger.py amend`** `--issue <E> --id T-<n> --note <text>` → the entry. The new note replaces the one of
  `done`, absent or not, whose `at` stays the time the to-do was done; the old `done` goes to the end of `history`.
  Refused: a to-do still open, another kind of entry, an empty or missing `--note`.
- **C-3 The field `history`** of an entry, the oldest first:
  - a question: `[{"answer": <the old answer>, "sent": <its time or null>, "withdrawn": <as it was, or null>, "reason",
    "at"}]`;
  - a to-do: `[{"done": <the old done>, "at"}]`;
  - `at` is when it was replaced. A new question and a new to-do have `[]`; an entry written before may lack the field.
- **C-4 The line of a correction**, in `led-phase.md` "The messages", for an `[orchestrator]` message, when the
  current answer is the user's, and only then:

  ```text
  The user corrects: "<the question's first words>" — <their new answer> — in place of: <the answer that the phase received>
  ```

  "In place of" gives the last answer of `history` that has a `sent` time. When there is none, the phase never had an
  answer: it gets the ordinary `The user's answer:` or `Settled:`. For a phase that did not ask the question, the message
  also holds the question and what both answers mean, in words.

### Changed

- **C-5 `sent`** is once per answer: a corrected answer is sent again. `summary`, `next`, `show` and `epic_state.py`'s
  `ledger` keep their shape; the entries that they give hold `history`.
- **C-6 `withdraw`** on a settled question whose `history` holds an answer that was sent sets `withdrawn` and keeps the
  state `settled`: the entry leaves `unsent`, `sent` and a second `withdraw` are refused, a repeat of its text is a new
  question, `--rests-on` still takes it when its answer is the user's, and `correct` still corrects it. Every other
  question is withdrawn as today.
- **C-7 `review_ledger.py set`** also decides again a `rejected` finding that the user decided, `--followup` and a "fix"
  that a triage default skipped since included: it goes back to `open` in its history, then takes the
  decision, as an accepted finding does today. A finding rejected by a default or by the verifier, that the user
  never decided, stays refused (exit code and JSON unchanged). A change on a closed loop says so in the history: it is not
  `unfixed-at-stop`, nor is, in a product loop, a change made once the last round was closed, not in its triage, when code was committed since: the stop
  lists it in the `done` of `closed`. A finding decided again leaves its `dropped` follow-up record; a `filed` one stays.
- **C-8 `review_ledger.py finish`** keeps one comment on the pull request: posted, then updated in place when it no longer
  says what the ledger holds. Its `comment` is `posted`, `updated` or `already there`.

## Design

**`epic_ledger.py`.** `correct` and `settle` share the guards and the answer that they write; `correct` differs by the
state it wants, its own guard (D2) and the history. All guards run before anything changes. The rest follows from
`sent` being `null` again: the question is in `unsent`, and a phase that repeats it gets `known` with the answer to send.
For C-6, what tells whether a phase still waits on a question, and `sent`, read `withdrawn` too. The docstring, the manual of the script, gets the two
commands, the field, and the exit codes' list.

**`review_ledger.py`.** `cmd_set` already takes back a finding that the user changed once; the condition is widened to a
rejection that the user made (C-7), which the script already recognizes for the re-raises. Its docstring and its refusal's
message follow, and so do the two pages that say what may be changed: `implement-cases.md`, "Changing a settled finding"
(its opening, and its last paragraph), and `adversarial-review.md`, which describes `set`.

**`lead-epic.md`, "The ledger"**, in the entries of the questions and of the to-dos:

- the user corrects an answer, or disagrees with one that you gave in their place: ask the question again on a card if
  they want it, then `correct`, then send the correction with its line (C-4), then `sent`. It goes to the phase of the
  task at work now, a later one included; to a process that works, at the end of its turn, and the user is told so;
- between two phases, it goes to the phase that ended, resumed, which corrects its story before the next one starts: a
  phase starts from the story, with no word of a correction;
- when no phase will come, the task merged: `withdraw --why`, and tell the user what the correction then needs, a new
  task for instance;
- a correction of a question of your own about the epic goes to no phase: what it changes for a task goes there with
  `instruct --rests-on` that question;
- then look at what rests on the corrected answer (`rests_on`): an answer of yours is corrected the same way, told to the
  phase in your own words, with what it rests on; an instruction not sent is withdrawn, one already sent is followed by
  another;
- a done to-do whose note proves wrong or incomplete: `amend`.

"Take an epic over", step 1: an entry of `unsent` whose `history` holds an answer already sent is sent as a correction: with
the line of C-4 when its current answer is the user's, else in the orchestrator's own words, with what it rests on.

**`led-phase.md`.** "The messages" gets C-4. "In a led phase", "An answer", says what a phase does with it. The
correction is the user's decision, whatever phase asked the question. The phase changes what the old answer decided where
it is recorded, then what was built on it, and says in its next message what changed:

- the row of the story's `Decisions`, and the line of an alignment answer in the review record; the mark
  `(orchestrator's answer)` goes;
- a review finding: as `implement-cases.md`, "Changing a settled finding", says.

An answer that the orchestrator corrects itself comes in its own words, with what it rests on: the phase changes the same
things, and the mark `(orchestrator's answer)` stays.

What cannot be undone, an issue filed or a merge, it reports instead. A phase that cannot tell what the old answer decided
asks, and changes nothing meanwhile.

## Acceptance criteria

- **AC-1** A settled answer corrected by the user reads as the corrected one; the old answer, its `sent`, the reason and
  the time are in `history`, and a second correction adds to it. Verified by:
  `SPHarness/tests/test_epic_ledger.py::test_a_corrected_answer_replaces_the_old_one_kept_in_history`
- **AC-2** A corrected answer that had been sent is in `summary`'s `unsent` until `sent` is run again, and a phase that
  repeats the question gets `known`, `settled`. Verified by:
  `SPHarness/tests/test_epic_ledger.py::test_a_corrected_answer_is_sent_again`
- **AC-3** Each refusal of C-1 leaves the ledger unchanged: the orchestrator's answer in place of the user's, a question
  not settled or withdrawn, a missing or empty text, and each ground that `settle` asks of an answer in the user's
  place. The user's answer replaces the orchestrator's. Verified by:
  `SPHarness/tests/test_epic_ledger.py::test_a_correction_is_refused_without_its_ground`, and for the grounds, by the code
  shared with `settle`, `::test_an_answer_in_the_users_place_is_refused_without_its_ground`
- **AC-4** The note of a done to-do is amended, the old one in `history` and the time it was done kept; the refusals of
  C-2 leave the ledger unchanged. Verified by:
  `SPHarness/tests/test_epic_ledger.py::test_the_note_of_a_done_todo_is_amended`
- **AC-5** An entry with no `history`, written before, is corrected and amended. Verified by:
  `SPHarness/tests/test_epic_ledger.py::test_an_entry_from_before_the_history_is_corrected`
- **AC-6** `lead-epic.md` says when to correct, send and amend, and `led-phase.md` holds the line of C-4 and what a phase
  does with it. Verified by: `SPHarness/tests/docs/test_on_demand_docs.py` (`LEAD_RULES`, `LED_RULES`)
- **AC-7** A corrected answer that no phase will receive is withdrawn as C-6 says: out of `unsent`, still settled, still a
  basis, still corrected. Verified by:
  `SPHarness/tests/test_epic_ledger.py::test_a_correction_that_no_phase_waits_for_stays_settled`
- **AC-8** `review_ledger.py set` changes a finding that the user skipped, or sent to a follow-up, to "fix", which is then
  fixed and checked as any other, and no longer a candidate for a follow-up; a rejection by a default or by the verifier
  stays refused. Verified by: `SPHarness/tests/test_review_ledger.py::test_set_takes_back_the_users_own_rejection` and
  `::test_set_still_refuses_a_rejection_the_user_did_not_make`
- **AC-9** `implement-cases.md` and `adversarial-review.md` say that a rejection of the user's may be changed too. Verified
  by: a manual check, `review of the two pages against C-7`
- **AC-10** A decision changed after `finish` corrects the pull request's one comment. Verified by:
  `SPHarness/tests/test_review_ledger.py::test_a_skip_corrected_after_finish_corrects_the_comment`
- **AC-11** A change committed after the last allowed round is done at a stop, and a follow-up asked for again is offered
  again. Verified by:
  `SPHarness/tests/test_review_ledger.py::test_a_change_committed_after_the_last_round_is_done_at_the_stop` and
  `::test_a_follow_up_asked_for_again_is_offered_again`

## Task breakdown

1. `SPHarness/tests/test_epic_ledger.py`: the tests of AC-1 to AC-5 and AC-7, red.
2. `SPHarness/scripts/epic_ledger.py`: `correct`, `amend`, `history`, `withdraw`, the docstring.
3. `SPHarness/docs/led-phase.md`, `SPHarness/docs/lead-epic.md`, and their rules in
   `SPHarness/tests/docs/test_on_demand_docs.py`.
4. `SPHarness/tests/test_review_ledger.py`: the test of AC-8, red (`test_set_from_non_open_fails` pins today's refusal and
   changes); then `SPHarness/scripts/review_ledger.py`, `SPHarness/docs/implement-cases.md`,
   `SPHarness/docs/adversarial-review.md`.
