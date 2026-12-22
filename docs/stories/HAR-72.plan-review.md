# HAR-72 — plan review record

## Size check (before round 1)

`sph-plan-cut-auditor`, alone, on the cut of #72 into #72 and a new task of #47. Criterion met, order grounded in the
shared files, no hand-over. Its improve and clarify findings were applied to the new task's body before the question
(the #70 account clause, set-aside runs and forgotten sessions resumable, "not cut short" extended). The user's
answer, through the orchestrator: "A: split as proposed"; #80 filed (D3).

## Round 1

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | concrete-planner | critical | No allow rule for `epic_questions.py`: every call would stop on a permission prompt, a discussion included | resolved (C-4, AC-7, task 1 and 6) |
| R1-2 | concrete-planner | critical | Where the base refuses a direct push, reads fall back to the base, older than the ledger pushed into the documents' pull request | resolved (D7, C-1, AC-5) |
| R1-3 | dev-proxy | critical | A question repeated by a phase, as led phases do by design, is added twice | resolved (D23: `known` on same task, phase and original text; `--number` kept for the answer) |
| R1-4 | dev-proxy | critical | A question no phase waits on any more cannot leave the ledger but by an invented answer | resolved (D5, `withdraw`) |
| R1-5 | dev-proxy | critical | Reads from the base give an out-of-date ledger (same as R1-2) | resolved (as R1-2) |
| R1-6 | dev-proxy | critical | The trial of AC-12 cannot run as written on #80, blocked by #72, with the base's planner template | resolved (the user's answer through the orchestrator: A, a throwaway epic before the merge; D29, AC-15) |
| R1-7 | scope-guardian | improve | `--always-user merge` and `--blocks merge` mark the same question two ways, one outside D8's order | resolved (`merge` dropped from `--always-user`) |
| R1-8 | concrete-planner | improve | `LED_RULES` pins text that the plan changes, assigned to no task | resolved (tasks 3 and 4, AC-10) |
| R1-9 | dev-proxy | improve | `LED_RULES` is changed by task 3 but updated in task 4 | resolved (task 3) |
| R1-10 | concrete-planner | improve | A led planner finds the documents' directory `resumed`, holding the orchestrator's ledger, and would ask the user | resolved (Design `epics.md`, AC-12) |
| R1-11 | concrete-planner | improve | `review_ledger.py show` without `--root`, from the main checkout | resolved (D14) |
| R1-12 | dev-proxy | improve | D14's base check has no fetch and no source for the base | resolved (D14) |
| R1-13 | dev-proxy | improve | The plain-sentence notice contradicts `rules.md` "Asking the user" unless the exception is written | resolved (D25, AC-13) |
| R1-14 | dev-proxy | improve | `lead-epic.md` "The tools" does not list the push tool | resolved (Design, "The tools", optional) |
| R1-15 | concrete-planner | improve | The trial's setup stops on #80's blocker (same as R1-6) | resolved (the user's answer through the orchestrator: A, a throwaway epic before the merge; D29, AC-15) |
| R1-16 | scope-guardian | clarify | The story never says that no script names `answers.md` | resolved (Design) |
| R1-17 | scope-guardian | clarify | The out-of-scope line on #47's documents cites D6, which does not say it | resolved (D6, out of scope) |
| R1-18 | scope-guardian | clarify | Hypothetical: `surface` has no meaning given | resolved (C-1 maps each mark to a "Whose" case) |
| R1-19 | concrete-planner | clarify | The marks and `--blocks pull-request` undefined | resolved (C-1) |
| R1-20 | concrete-planner | clarify | `--phase` values and their rank not given | resolved (C-1, D8, phase `epic`) |
| R1-21 | dev-proxy | clarify | `--phase` free text (same as R1-20) | resolved (as R1-20) |
| R1-22 | concrete-planner | clarify | "The last line of a message" has no line left for an ordinary message | resolved (Design) |
| R1-23 | concrete-planner | clarify | `PushNotification` and "The tools" (same as R1-14) | resolved (as R1-14) |
| R1-24 | concrete-planner | clarify | `answers.md` places in `lead-epic.md` missing from the Design | resolved (task 4) |
| R1-25 | concrete-planner | clarify | AC-8's search of `SPHarness/` would find the tests | resolved (AC-9 scope) |
| R1-26 | dev-proxy | clarify | AC-8's search scope (same as R1-25) | resolved (as R1-25) |
| R1-27 | dev-proxy | clarify | The orchestrator's view on an alignment question said two ways | resolved (D10: the user's rule 8, "for each question": the view in the text before the card, no label) |
| R1-28 | dev-proxy | clarify | Exit code of a missing `--original` (1 or 2) | resolved (C-1: text arguments checked by the script, exit 1) |
| R1-29 | dev-proxy | clarify | Whether the notice and its push fire for the user's own answers and during a discussion | resolved (D16) |
| R1-30 | scope-guardian | discuss | The issue asks for the ledger "from its creation"; the plan made it with the first question | resolved (case 1, the issue's words: D24, `init`) |
| R1-31 | scope-guardian | discuss | AC-12's trial on #80 brings #80 into this task's acceptance (same as R1-6) | resolved (the user's answer through the orchestrator: A, a throwaway epic before the merge; D29, AC-15) |
| R1-32 | dev-proxy | discuss | When to run the trial (same as R1-6) | resolved (the user's answer through the orchestrator: A, a throwaway epic before the merge; D29, AC-15) |
| R1-33 | dev-proxy | discuss | "English" in every project is a planner's call from one user's rule | resolved (case 1: the issue says the rules hold "in every project": D18 rewritten as the user's choice) |

Debatable calls: R1-27 (the orchestrator's signed view also before an alignment card: rule 8's "for each question",
against a card with no recommendation at all); R1-30 (an `init` command, against an absent ledger read as empty);
the place of the orchestrator's own questions last in D8. Counts: 33 findings; 29 accepted, 0 rejected, 1 asked
(R1-6, with R1-15, R1-31 and R1-32).
story_hash: a6913bd5801f5efc6ec31d0a67fe542e84fe582b

## After round 1: the ledger of four kinds (a change in DISCUSS)

The user's decision, relayed by the orchestrator (outside the answer form, to be confirmed at the alignment check):
one ledger per epic, `ledger.json`, of four kinds of entries (the phases' questions, the user's orders, the
orchestrator's to-dos and promises, the user's to-dos); no `answers.md` nor `leading.md`; #47's old pages moved
once or read. The story was rewritten for it (D4 to D7, D17, D20 to D22, D24, D26 to D28, C-1 to C-6, the Design, the
criteria). It changes contracts: no round has read the story as it stands, so round 2 runs once the trial's question
(R1-6) is answered.
story_hash: f14564f62e928b1917a5897a2ec1c0fb43b474d6

R1-6's question answered by the user (A), with two precisions of the orchestrator, kept: the push seen while the user
is away, and the trial's session checked to run the branch's agents and command (D29).
story_hash: 4a81d5cae3a8fa15e2dfda7e13a3def6ef5cb222

## Round 2

Roster: `sph-plan-concrete-planner`, `sph-plan-dev-proxy`, `sph-plan-scope-guardian`, `sph-plan-delta-auditor`, and
five points on the ledger from the orchestrator (sent on the user's yes, weighed as findings). The delta auditor
found every round-1 finding resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | delta-auditor | clarify | No trigger of the notice for a new user to-do | resolved (D16) |
| R2-2 | delta-auditor | clarify | D25 listed after D29 | resolved |
| R2-3 | delta-auditor | clarify | Whether a repeat of a settled question is matched | resolved (D23: not matched) |
| R2-4 | scope-guardian | discuss | The user's to-dos counted in the notice and "Waiting for you." but unreachable by `next`, against D19 | resolved (case 1: the user kept the planner's call that counts them; D27 makes them reachable, D8, D19) |
| R2-5 | scope-guardian | clarify | `epic_state.py`'s `ledger`: counts or entries | resolved (C-4, D22) |
| R2-6 | concrete-planner | improve | `test_project_prefix.py`'s lists, `BASE_READERS` included | resolved (note) |
| R2-7 | concrete-planner | critical (raised from improve) | The trial's branch is not its own `base_branch`: the throwaway epic would push into the real base | resolved (D29) |
| R2-8 | concrete-planner | improve | `epic_state.py`'s `ledger` has no reader in the pages | resolved ("Where the epic stands", with R2-5) |
| R2-9 | concrete-planner | clarify | C-4's shape (same as R2-5) | resolved (as R2-5) |
| R2-10 | concrete-planner | clarify | A plan started by hand: does it still wait for the documents' merge before `epic_session.py` | resolved (note) |
| R2-11 | concrete-planner | clarify | `--number` for phase `epic` | resolved (C-1) |
| R2-12 | dev-proxy | improve | The trial's `base_branch` (same as R2-7) | resolved (as R2-7) |
| R2-13 | dev-proxy | improve | D14's `git -C …` matches no allow rule | resolved (a false sentence: D14 runs from the main checkout) |
| R2-14 | dev-proxy | redesign (raised from improve) | No step performs D6's move of an old epic's orders and to-dos, while the round reads orders only | resolved (D6, "Take an epic over" step 1) |
| R2-15 | dev-proxy | improve | The ledger's reads would copy `epic_docs.py`'s private start logic | resolved (note) |
| R2-16 | dev-proxy | improve | The wait for the documents' merge is needless for an order | resolved (note, with R2-10) |
| R2-17 | dev-proxy | improve | AC-14's test is in `test_waiting_rule.py` | resolved (AC-14) |
| R2-18 | dev-proxy | clarify | D19 and the Design disagree on "Waiting for you." | resolved (D19, with R2-4) |
| R2-19 | dev-proxy | clarify | The language of the ledger's free texts | resolved (note) |
| R2-20 | dev-proxy | clarify | `--number` for `epic` (same as R2-11) | resolved (as R2-11) |
| R2-21 | dev-proxy | clarify | Hypothetical: a push removing a ledger write | resolved (the lock of R2-24) |
| R2-22 | dev-proxy | discuss | Where the base refuses direct pushes, the ledger keeps the documents' pull request changing: a merge card before every task, a yes gone stale at the next phase end | resolved (the user's answer through the orchestrator: A; D33, with the orchestrator's precision, kept: the planner reads the ledger through the script) |
| R2-23 | orchestrator | critical | Settled is not delivered: an orchestrator stopping between `settle` and its message leaves the phase waiting for ever | resolved (D30, `sent`, `unsent`) |
| R2-24 | orchestrator | redesign | Two writers in the edit directory, no lock | resolved (D7, C-7: one lock, atomic write) |
| R2-25 | orchestrator | redesign | The "always the user's" guard rests on the caller's marks alone | resolved (D32: a checkable basis) |
| R2-26 | orchestrator | redesign | A repeat in other words is not matched | resolved (D23, `--same-as`) |
| R2-27 | orchestrator | redesign | A discussion leaves no trace | resolved (D31, `state --note`) |

Debatable calls: R2-7 and R2-14 raised to critical and redesign (a push into the real base, and #47's orders invisible
after the merge); R2-4 settled as the user's choice, from the call they kept; `--only-answer` refused on a question
whose phase said `Whose: the user's` (D32, the orchestrator's reading of decision 6). Counts: 27 findings; 26
accepted (5 as notes), 0 rejected, 1 asked (R2-22).
story_hash: dbecffb945ccb4a866543e3d8b18326650bac841
R2-22 answered by the user (A); D33 written, the Design and AC-13 follow.
story_hash: cac4c8e73257a44a82d5fb953d9ea8320c7996ae

## Check after round 2

`sph-plan-delta-auditor`, alone, on the diff since round 2. R2-7, R2-14, R2-23 to R2-27 and D33 verified resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-28 | delta-auditor | clarify | D7 and C-7 disagree on whether `epic_docs.py push` already has a lock | resolved (it has none: the lock is new and shared, D7, C-7; AC-6 names `test_epic_docs.py`) |
| R2-29 | delta-auditor | clarify | `state` with neither `--to` nor `--note`, and on a closed question | resolved (C-1, AC-3) |
| R2-30 | delta-auditor | clarify | `ask --same-as` has no guards: a wrong id would hide a question | resolved (C-1, AC-1) |
| R2-31 | delta-auditor | clarify | `next` and a to-do answered "not yet": an unstacking could loop | resolved (`next --after`, C-1, AC-5) |

story_hash: 033be68d6579518ed868f128ace43e07dd2f93aa

## Alignment check

Asked through the orchestrator, one card per question, the plan's choice marked; the orchestrator gave its view beside
each. Every answer is the user's, and each matches the story.

1. The approach (one `ledger.json` written by `epic_ledger.py`, the user asking the orchestrator; no `answers.md` nor
   `leading.md`): A, the plan's choice. It confirms D4, D21, D26 and D27, relayed earlier outside the answer form. No
   planner's call reopened (D5, D6, D7, D8, D9, D14, D27, D28).
2. [Durable decision] The notice's exception in `rules.md` (D25, durable → `SPHarness/docs/rules.md`, owner
   product, this task: AC-14): B, the plan's choice.
3. A checkable basis for an answer in the user's place (D32): C, the plan's choice.
4. English for documents, issues and messages to the phases, in every project (D18): A, the plan's choice.

No contract changed: no check is due. No follow-up to offer.
story_hash: 538c7c37355ac4e8340f1d4cce77914a3f732459
