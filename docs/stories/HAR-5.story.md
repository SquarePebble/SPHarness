# HAR-5 — A phase never waits for the user without a question card, nor asks what has one answer

Issue: #5 · Lane: `feature-factory`

## Problem

A phase can end a turn waiting for the user with nothing to click: plain text, a
menu of words to type back, or a command to run by hand. In the desktop app and on
a phone nothing then says that the session waits (principle 7). And it can stop on
a question whose answer is obvious (principle 1).

Seen in a plan of this repository: after a change of direction asked by the user
once round 1 had run, the planner rewrote the story and stopped on its state
block, `next: "review" (round 2, recommended) · "finalize" · …`. The story had
changed since its last round, so the only sensible step was a new review; and the
stop was text, not a question.

The templates behave as written. The gaps, found by reading every rendered
orchestrator:

| Phase | Where | What it does today |
|---|---|---|
| planners | `**Status line.**` | ends every message on a `next:` menu of words to type |
| planners | TRIAGE, "No round follows by itself" | a story changed after a round is never reviewed again by itself: the session stops |
| planners | automatic steps, open `critical` | "ask about that point, or say what is missing" |
| planners | automatic steps, discussion in progress | stops "before the user says so", on no stated question |
| planners | commit and hand off | a failed commit or push: "the user's next "finalize" runs this step again" |
| planners, setup | hand-off | a failed launch shows how to start the session by hand, and stops |
| create-plan | next phase, target unknown | "print the two commands below for the user to run one of them, and wait" |
| implement (factory) | edit scope | "stop and tell the user" when the story needs product code |
| implement | review loop | a ledger refusal with no `hint`, or exit 2: "stop and show the error" |
| implement, diagnose | finish offer | `error`, or no JSON block: print and stop |
| finish, by hand | `question` | asks in text and ends the turn; the agent has no question tool |
| finish, by hand | `blocked`, `error` | print and stop |
| release | step 1 | asks "Proceed with this release?" in text; no question tool; a dry-run `error` stops |
| setup | exit 3, blockers | prints a list of commands for the user to type |
| setup | exit 2, other failures | report and stop |

## Goal

Every phase that talks to the user ends a turn that waits for them on a question
through the question tool, with its options; and it takes, without asking, a next
step that has one sensible answer.

## Decisions

| ID | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | Every phase that talks to the user is fixed in this task: the two planners, the two implement agents and their review loop, the finish run by hand, setup and release. | The user's intake answer ("apply every recommended"). The rule holds for every phase; leaving three phases out would leave the same gap where it was found. | Planners and implement now, setup/release/finish as a follow-up. |
| D2 | After a round, a story that changed by an edit in DISCUSS that changes behaviour, scope or a `Contracts` entry (in a diagnosis: the `Root cause`, the `Fix plan` or an `Acceptance` entry) is reviewed again by itself, through automatic step 1: a full round, with the delta auditor. A wording edit is not a change for this purpose. A change the user sends while a review runs counts as such an edit, once the round is triaged. | The user's intake answer. It reuses the test the planner already applies to its own calls, and is what the issue asks: a rewritten story is reviewed, an unchanged one goes to the alignment check. | Any edit starts a round (a full review for a typo); only the check, the delta auditor alone, by itself (too weak for a change of direction). |
| D3 | An error the phase cannot get past, where a rerun is safe once the cause is fixed, ends on a question: `Try again` / `Stop here`. An error that the template says not to rerun (a release that failed half-way) ends the phase: report and stop. | The user's intake answer: the phone then shows the session waiting, with something to click. A rerun the template forbids is not an option to offer. | Error stops stay a printed error and a stop. |
| D4 | The planners' state block stays, as information only: its `next:` menu line goes. The plain-words steering ("review", "finalize", "show plan"…) stays described in the loop's opening, and the question tool's free answer accepts it. | (planner's call) The block is useful to read where the session stands; the menu is the way of asking that the issue forbids. | Drop the whole block; keep a `next:` line that names the step under way. |
| D5 | A turn may end without a question only when the phase is over (handed off — the next session started —, finished, the wrong agent for the lane, `--auto` with nothing to start), when the user asked to pause ("not now", "don't start the session yet"), or when the agent runs as a sub-agent, which never asks. | (planner's call) A question after the user's own pause would ask again what they just answered. | Ask "start it now?" after every pause. |
| D6 | The rule is written once for people, as a section "Asking the user" of `SPHarness/docs/rules.md`, and applied by one macro rendered in each of the seven orchestrators that talk to the user. (durable → SPHarness/docs/rules.md) | The user's choice at the alignment check ("rules + agents"). The agents read their prompt, people read the rules; one macro keeps the seven prompts identical. | Only in the agents; a new principle of the harness; fold it into `ask_format()`, which setup, release and finish do not render. |
| D7 | `sph-finish-task` and `sph-release` hold the question tool, and a click on an option runs it, with no second confirmation: in release, the click on "release it" is the approval. As a sub-agent, finish still never asks. | The user's choice at the alignment check. They ask the user when run as their own session (`claude --agent …`); without the tool they can only ask in text. | Keep them without it and ask in the numbered text form; a second confirmation after the click. |
| D8 | Setup's blocker stop (exit 3) gives its ways forward as `answers` in its JSON, each with the shell command to run, as `finish_task.py` does; setup asks them as one question and runs the command chosen, with no second confirmation — closing the task and reopening a blocker included. | The user's choice at the alignment check ("a card that runs everything"). Deterministic work belongs to the script; parsing `message` lines in the prompt would be fragile. | Keep the text; a card that leaves closing and reopening to the user. |
| D9 | The check (the delta auditor alone) is no longer due after an edit in DISCUSS: such an edit that matters starts a round (D2), which holds the delta auditor. Its other causes stay: a round's accepted `critical`/`redesign`, a `discuss` answer, an answer of the alignment check. | (planner's call) Two reviews of the same edit would be a needless wait (principle 4). | Keep the check and run the round after it. |
| D10 | At FINALIZE, a story that no round has read as it stands (never reviewed, or changed since its last round, as the session knows or as the story hash of D14 shows) starts a round by itself: the advisory "run a review before shipping?" goes. The one way out: the user says explicitly to finalize without a review, in any words; the planner then goes on, and writes a `Decisions` row that the user skipped the review. | The user's choice at the alignment check. A "finalize" typed right after a change would otherwise ship an unreviewed change; the explicit way out keeps the user's last word. | Ask "run a review before shipping?" (the question had one sensible answer once the story changed); start a round only for a changed story and keep the question for a story never reviewed. |
| D11 | When the next phase is unknown, the planner asks the target in a question (`factory` / `product`): no `target:*` label → it adds the label chosen; two labels → it removes the one not chosen. A failed lookup follows the error rule (D3). | The user's choice at the alignment check. The answer is the user's declaration of the target, which the rule requires. | Print the two commands and wait, as today; a card that leaves the label to the user. |
| D12 | When a factory story turns out to need product code, the implement agent asks: go on without that part, recorded as a discovery (a follow-up product task), or stop here. | The user's choice at the alignment check. Both are real choices; today the session stops on text. | Stop and tell the user, as today. |
| D13 | A failed launch at a hand-off (the planners' `next_step.py`, setup's `launch_error`) follows the error rule: `Try again` reruns the launch, `Stop here` leaves the command to start it by hand. | The user's choice at the alignment check. Nothing was handed off: the user would otherwise have a command to type at the computer (principle 7). | Count a failed launch as the end of the phase. |
| D14 | Each section of the review record (a round, a check, the alignment answers) ends with a line `story_hash: <h>`, the hash of the story as that section leaves it, its corrections included. A session that resumes compares the story with the last such line: the same → it goes on, with no review and no question; different, or no such line → it starts a round by itself (without the delta auditor, which needs the reviewed text). The state line's "changed since last review" follows the same comparison. | The user's choice at the alignment check: a resumed session can then tell, and asks nothing. Any difference starts a round, a wording fix included: simpler, sometimes a review for nothing. | No hash, the resumed session starts no round and the advisory asks (the planner's first proposal); a hash plus the reviewed text, to diff and judge the change. |
| D15 | The hash is `git hash-object <story>`'s output. | (planner's call) An existing tool gives a stable hash of the file's bytes; no new script (principle 3). | A new subcommand in a pipeline script. |
| D16 | The implement prompts' line budget (`test_implement_prompts_fit_their_line_budget`) goes from 520 to 540 lines. | The user's choice during implementation: the rule adds about 20 lines, and the product implement agent reached 538 with no labels once the rest was trimmed. | Cut unrelated guidance to fit 520; a shorter rule in the implement prompts only. |
| D17 | Right before a question card, the agent writes a short message that lists each ID the card mentions, each as the Markdown link the IDs rule of `ask_format()` defines; the card keeps its plain-text phrase for each ID. | The user's choice during the review: questions moved to cards, which show no links, so the IDs had lost theirs. | Links in the chat message only when no card follows (today's text). |

## Contracts

### New

- **The waiting rule**, rendered under the bold heading `**Waiting for the user.**`
  in `sph-create-plan`, `sph-diagnose-task`, `sph-implement-task`,
  `sph-implement-setup-task`, `sph-setup-task`, `sph-release` and
  `sph-finish-task`, from one macro of `_macros.md.j2`, and in no sub-agent. It
  states:
  1. a turn that ends while the phase still needs the user ends on a question
     through the question tool, its options what the user can do next — in a
     session without the tool, numbered questions with lettered options; never
     on a menu, a list of words or commands to type back, or a question in
     plain text;
  2. a next step with one sensible answer is not asked: take it, and say so;
  3. the exceptions of D5;
  4. the error rule of D3, with the options `Try again` and `Stop here`.
- **`setup_task.py`, exit 3 on a blocker stop** (`stop` is `open_blockers` or
  `abandoned_blockers`): the JSON gains `answers`, a list of
  `{"answer": <label>, "run": <shell command or null>}`, one per way forward that
  `message` lists today:
  - set it up anyway — `run`: `python SPHarness/scripts/setup_task.py` with the
    refused call's own arguments (the issue or `--new …`, `--short-name`, and
    `--base`, `--no-worktree` when given) plus `--despite-blockers`;
  - close this task — `run`: `gh issue close <N> --reason "not planned"` (when
    `message` offers it);
  - reopen #M and set it up — `run`: `gh issue reopen <M>`, one per abandoned
    blocker;
  - wait — `run`: `null`.

  `message` is kept as it is. The `nothing_to_start` stop gets no `answers`. The
  script's docstring describes the key.
- **`setup_task.py`, a failure once `--new` has filed its issue**: every error
  JSON from then on carries `filed_issue`, the issue's number, and a failed
  `git fetch origin` is the error `could not fetch origin` (exit 1); the setup
  agent's `Try again` reruns on that number, never `--new` again.
- **The story hash in the review record** (`docs/stories/<prefix>-<N>.plan-review.md`):
  each `## Round <n>` and `## Check after round <n>` section, and the section of
  the alignment answers, ends with one line `story_hash: <h>`, `<h>` being the
  output of `git hash-object <story>` once that section's corrections are in the
  story (D14, D15). A record with no such line — one written before this change —
  counts as different: a resumed session starts a round. An edit that starts no
  round — a wording edit, FINALIZE's own edits (the split filed, a follow-up's
  issue number) — appends a new `story_hash:` line to the record's last section,
  when the record exists. When the user finalizes
  without a review (D10), the planner writes the `Decisions` row first, then a
  section `## Review skipped` in the record, with its `story_hash:` line, so that
  a resumed session does not start the review the user skipped.

### Changed

- **Planners' state block**: the `next: …` line is removed; the state line
  (`[<MODE>] story · changed since last review: … · last review: … · open
  criticals: …`) stays.
- **Planners' automatic step 1**: "the story looks stable and no round has run"
  becomes "the story looks stable and no round has read it as it stands" —
  never reviewed, or changed since its last round as D2 defines, or — in a
  session that resumes — a story whose hash differs from the record's last
  `story_hash:` (D14). "No round follows by itself: a later round is on the
  user's request" is removed; a later round starts by step 1, by FINALIZE (D10)
  or on the user's request.
- **Planners' advisory questions**: "run a review before shipping?" is removed;
  FINALIZE on a story no round has read as it stands starts a round, unless the
  user said to finalize without a review (D10). The question on open `critical`
  findings stays.
- **`ask_format()`'s list of routine questions**: "run a review before
  shipping?" leaves it; "Finish the task?" and the opener stay.
- **`sph-plan-delta-auditor` in a round**: joins every round after round 1,
  not only a round the user asked for — except the round a resumed session
  starts (D14), which no longer holds the reviewed text.
- **Frontmatter `tools`** of `sph-finish-task` and `sph-release`: add
  `AskUserQuestion`.
- **`ask_format()`'s IDs rule** (D17): a question card is preceded by a short
  message that lists each ID the card mentions as its Markdown link; the card
  keeps its plain-text phrase.

## Design

**One rule, one macro.** A new macro in `_macros.md.j2` renders the waiting
rule (Contracts, New). It is rendered near the top of each user-facing
orchestrator's body, before its protocol, so it governs every step: in
`_planner.md.j2` next to `ask_format()`, in `_implement.md.j2` before "Phase
protocol", and in the bodies of `sph-setup-task`, `sph-release` and
`sph-finish-task`. `ask_format()` does not restate the rule: the macro is its one
home. Its list of routine questions loses "run a review before shipping?" (D10).

**Planners.** In `_planner.md.j2`:

- the state block loses its `next:` line; its text says the block informs and
  never asks;
- automatic step 1 covers a story no round has read as it stands (D2, D14); the
  round it starts has the delta auditor (the roster's line for it no longer says
  "a round the user asked for"). A session that resumes compares the story with
  the record's last `story_hash:` line: the same → no round, no question;
  different → a round, without the delta auditor (D14). The state line's
  "changed since last review" follows what step 1 knows;
- every section the planner writes in the review record — a round, a check,
  the alignment answers — ends with its `story_hash:` line, written once that
  section's corrections and answers are in the story;
- "A change the user sends while a review runs" counts, once the round is
  triaged, as an edit in DISCUSS (D2): it can start the next round, not the
  check;
- the stop "a discussion in progress" ends its turn on a question that holds
  the open point, with an option to go on that names the next step (review, or
  the alignment check);
- the open-`critical` stop asks about that point (no more "or say what is
  missing");
- TRIAGE: "No round follows by itself …" goes; the check's causes lose "an edit
  in DISCUSS" (D9); the triage corrections and `discuss` answers still do not
  count as a change for step 1;
- FINALIZE: a story no round has read as it stands starts a round by itself
  before the alignment check, unless the user said to finalize without a review
  (then a `Decisions` row records it); the advisory "run a review before
  shipping?" goes (D10);
- commit and hand off: a failed commit or push ends on `Try again` /
  `Stop here`; `Try again` runs this step again;
- `handoff()` in `_macros.md.j2`: a failed command, a JSON with no `message`, or
  a `message` that says the session did not start follow the error rule (D13);
- `sph-create-plan`, next phase with no known target: the question of D11.

`sph-plan-delta-auditor.md.j2`: its description says it joins every round after
round 1.

**Implement.** In `_implement.md.j2`: the factory edit-scope stop asks D12's
question. In `review_loop()`: a refusal with no `hint` and exit 2 follow the
error rule. In `finish_offer()`: `error` and an answer with no JSON block
follow the error rule; `Not now` stays a stop (D5).

**Finish.** `sph-finish-task.md.j2`: `AskUserQuestion` in its tools; as its
own session, `question` is asked through the question tool with the `answers`
as options; `blocked` and `error` follow the error rule. As a sub-agent,
nothing changes: it returns the JSON and never asks.

**Release.** `sph-release.md.j2`: `AskUserQuestion` in its tools; step 1 asks
"Proceed with this release?" through the tool, its options naming the tag
(release it / don't release). The selected option is the later message that
approves. Step 3's changed values are asked the same way. Step 1's dry-run
`error` follows the error rule; step 4's `error` stays report and stop (D3: no
rerun).

**Setup.** `setup_task.py` adds `answers` to the blocker stop (Contracts), and
its docstring says so. `sph-setup-task.md.j2`:

- exit 3 with `answers`: ask them as one question and run the `run` of the
  answer chosen; `null` stops. After a reopen, go to step 1 with `--issue <M>`:
  its question is the go, with no question of its own before it;
- exit 3 without `answers` (`nothing_to_start`): print `message` and stop — the
  phase is over;
- exit 0 with a non-null `launch_error`: the error rule (D13);
- exit 2 (bad arguments or base): the error rule, where `Try again` goes back
  to step 2 to change the request;
- exit 1 and any other failure: the error rule.

**Tests.** Through the render, as the harness's other template rules.

A new `SPHarness/tests/agents/test_waiting_rule.py` checks:

- the rule's four points rendered in each of the seven orchestrators, and absent
  from every sub-agent;
- a scan of every rendered agent for the text forms of asking — a line that
  starts with `next:`, and two or more double-quoted words joined by ` · ` —
  that fails on any;
- one check per place:
  - D12's two options in `sph-implement-setup-task`'s `**Edit scope.**`;
  - `Try again` / `Stop here` for a refusal with no `hint` and for exit 2 in the
    review loop;
  - the same for `error` and for no JSON block in the finish offer;
  - the same for a failed launch in the planners' hand-off;
  - `question` asked through the question tool in `sph-finish-task`'s "## The
    loop", and never in "## Run as a sub-agent";
  - release step 1 asked through the tool;
  - setup's exit 3 asking `answers` and running `run`, and its `launch_error`
    following the error rule.

`test_planner_variants.py`, under every label set: the state block without
`next:`, step 1's new condition (and the resumed session's comparison with
`story_hash:`), the `story_hash:` line in each section of the record, the
mid-review change, the absence of "No round
follows by itself", the open-`critical` stop, the discussion stop, the
FINALIZE's round and its explicit way out, with no "run a review before
shipping?" left, the push failure's question, and D11's question in
`sph-create-plan`. These existing tests pin the old text and are updated:
`test_what_stops_the_automatic_steps`, `test_the_status_line_keeps_its_state`,
`test_triage_ends_on_the_second_step`, `test_the_advisory_questions_stand_alone`,
`test_a_failed_commit_or_push_stops_before_the_launch`,
`test_the_round_1_roster_follows_the_lane` and `test_the_planner_goes_on_by_itself`.

`test_question_rule.py`: the routine questions are "Finish the task?" and the
opener; `test_every_asking_agent_carries_the_fixed_line` is updated.

`test_agent_tools.py`: the interactive agents now include `sph-finish-task` and
`sph-release`.

`test_setup_task.py`: the `answers` of each blocker stop, and none on the
`nothing_to_start` stop. `test_open_blocker_stops_before_git` and
`test_abandoned_blocker_stops` are updated for the new key.

**Docs.** `SPHarness/docs/rules.md` gets a short section, "Asking the user",
that states the rule and names the macro as its one home in the agents.
`adversarial-review.md`: the opening list, the roster table, "The roster of a
round follows the lane", "The automatic steps" (with FINALIZE's round and the story hash),
"The check", and the paragraph on rounds after round 1. `split.md`, "3. Review": a later round starts by
itself too, and "a round the user asked for after round 1" becomes "a round
after round 1". `phase-protocols.md`: the planner loop, setup's stops, finish,
release.

## Acceptance criteria

- AC-1 — Each of the seven user-facing orchestrators renders the waiting rule:
  the four points of Contracts, New; no sub-agent renders it.
  Verified by: `SPHarness/tests/agents/test_waiting_rule.py`.
- AC-2 — No rendered agent holds a `next:` menu line or a list of double-quoted
  words joined by ` · `. Verified by: `SPHarness/tests/agents/test_waiting_rule.py`.
- AC-3 — The planners' state block keeps its state line and has no `next:`
  line. Verified by: `SPHarness/tests/agents/test_planner_variants.py`.
- AC-4 — Automatic step 1 starts a round for a stable story that no round has
  read as it stands, D2's change and a change sent during a review included; a
  resumed session compares the story with the record's last `story_hash:` and
  starts a round only when it differs; each section of the record ends with its
  `story_hash:` line; "No round follows by itself" is gone; the delta auditor joins every round after round 1 but the one a resumed
  session starts; a record with no `story_hash:` line counts as different; the check no longer
  lists an edit in DISCUSS among its causes.
  Verified by: `SPHarness/tests/agents/test_planner_variants.py`.
- AC-5 — At FINALIZE, a story no round has read as it stands starts a round,
  unless the user said to finalize without a review, which a `Decisions` row
  records; no planner asks "run a review before shipping?", and `ask_format()`
  no longer lists it among the routine questions.
  Verified by: `SPHarness/tests/agents/test_planner_variants.py`,
  `SPHarness/tests/agents/test_question_rule.py`.
- AC-6 — The planners' open-`critical` stop, discussion stop and failed
  commit/push end on a question; a failed launch at the hand-off follows the
  error rule; `sph-create-plan` asks the unknown target as a question and sets
  the labels as D11 says.
  Verified by: `SPHarness/tests/agents/test_planner_variants.py`,
  `SPHarness/tests/agents/test_waiting_rule.py`.
- AC-7 — The factory implement agent asks D12's question; the review loop's
  refusals and the finish offer's `error` and no-JSON answer follow the error
  rule. Verified by: `SPHarness/tests/agents/test_waiting_rule.py`.
- AC-8 — `sph-finish-task` and `sph-release` hold `AskUserQuestion`; finish asks
  `question` through it as its own session and never as a sub-agent; release
  asks its approval through it.
  Verified by: `SPHarness/tests/agents/test_agent_tools.py`, `SPHarness/tests/agents/test_waiting_rule.py`.
- AC-9 — `setup_task.py`'s blocker stop prints `answers` as Contracts says, for
  each of its cases; the `nothing_to_start` stop prints none; the setup agent
  asks them, runs the chosen `run`, and handles `launch_error` with the error
  rule. Verified by: `SPHarness/tests/test_setup_task.py`,
  `SPHarness/tests/agents/test_waiting_rule.py`.
- AC-10 — `SPHarness/docs/rules.md` states the rule (D6); `adversarial-review.md`,
  `split.md`, `phase-protocols.md` and the delta auditor's description say that
  a round after round 1 starts by step 1 or on request, with the delta auditor,
  and describe the check's causes, setup's question, finish's and release's
  questions. Verified by: named manual check, "docs match the templates", read
  in the code review.
- AC-11 — Each agent that renders `ask_format()` says that a question card
  is preceded by a short message listing each ID the card mentions as its
  Markdown link, the card keeping its plain-text phrase (D17).
  Verified by: `SPHarness/tests/agents/test_id_rule.py`.

## Task breakdown

1. The macro and its rendering in the seven orchestrators; `ask_format()`'s
   routine list — `_macros.md.j2`,
   `_planner.md.j2`, `_implement.md.j2`, `sph-setup-task.md.j2`,
   `sph-release.md.j2`, `sph-finish-task.md.j2`.
2. The planners' changes (the story hash, FINALIZE's round), the hand-off's failed launch, the delta auditor's
   description — `_planner.md.j2`, `sph-create-plan.md.j2`, `_macros.md.j2`
   (`handoff()`), `sph-plan-delta-auditor.md.j2`.
3. Implement and its review loop, the finish offer — `_implement.md.j2`,
   `_macros.md.j2`.
4. Finish and release: tools and questions — `sph-finish-task.md.j2`,
   `sph-release.md.j2`.
5. Setup's `answers`, its docstring and its question — `SPHarness/scripts/setup_task.py`,
   `sph-setup-task.md.j2`.
6. Tests — `SPHarness/tests/agents/test_waiting_rule.py` (new),
   `test_agent_tools.py`, `test_planner_variants.py`, `test_question_rule.py`,
   `SPHarness/tests/test_setup_task.py`.
7. Docs — `SPHarness/docs/rules.md`, `adversarial-review.md`, `split.md`,
   `phase-protocols.md`.

## Out of scope

- The wording of the questions themselves (`ask_format` covers it).
- Notifications outside Claude Code.
- The one-shot slash forms (`/sph-create-plan`, `/sph-finish-task`…): a
  sub-agent cannot ask, and their pages already say so.

## Risks

- A round after every change that matters costs a review each time the user
  steers after round 1. Bounded by D2's test (a wording edit does not count) and
  by step 1's "looks stable" condition (no question waiting, no discussion in
  progress).
- A resumed session starts a full round on any difference of the story's bytes,
  a wording fix included (D14, the user's choice).
- The scan of AC-2 is a guard on two known forms, not a proof that no prompt
  asks in text; the macro and the per-place tests carry the rest.

## Notes for the implementer

- Setup's `answers` can exceed the question tool's 4 options when several
  blockers were abandoned: then group the reopen answers into one option
  "reopen a blocker first", followed by a question that names them.
