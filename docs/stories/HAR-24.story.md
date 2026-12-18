# HAR-24 — The implement prompts say what matters at every step

## Problem

The two implement agents, `sph-implement-task` and `sph-implement-setup-task`, render at
531 to 538 lines (`feature-product` lane; HAR-20's inventory gives every lane). They
read their whole review loop (`review_loop()` of `_macros.md.j2`) and their whole finish
offer (`finish_offer()`) at every step, including steps that happen only in some tasks:
filing follow-up issues at the end of the review, the user changing a fix that was
settled without asking, a finish that is blocked or asks a question. Their reference
map repeats the on-demand table of `SPHarness/docs/rules.md`, which they read at the
start. The spawn prompt of the finish sub-agent repeats what `sph-finish-task`'s own
"Run as a sub-agent" says. A factory-only action (`fix-then-finish`) is rendered in the
product agent too.

The implement agents do not apply the rule of the user's surface
(`SPHarness/docs/rules.md`, "Asking the user"): one could change it while fixing a
review finding, where no planner sees it.

A planner asks "the split changed since the last review — run one more?" when the
brief changed only by a line that writes down the user's own answer: a question with
one sensible answer.

`SPHarness/docs/adversarial-review.md`, "The code-review loop", restates part of the
prompt's procedure.

## Goal

The implement prompts hold what their agents need at every step, once, and name a page
with its case for the rest (`SPHarness/docs/agent-templates.md`, "What a prompt
holds"). They stop and ask before an unplanned change of the user's surface. A planner
files a split whose only change is the user's own answer without asking.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The implement agents' uncommon steps go to one new page, `SPHarness/docs/implement-cases.md`, "The uncommon steps of an implement session", listed in the on-demand table of `rules.md` (the user, intake). | One place to read, as the planners have `planner-issues.md`. | Spread them over existing pages by subject (`issue-links.md`, `adversarial-review.md`, `harness.md`). |
| D2 | The finish offer keeps its one home, the macro `finish_offer()`, rendered in the implement agents and in the diagnosis, slimmed: the spawn prompt keeps only the command, `sph-finish-task`'s "Run as a sub-agent" being its one home; the `blocked` and `question` answers move to the page (the user, intake; the one-line spawn prompt confirmed at the alignment check). | One copy that both prompts render; what the finish agent already says is not said again. | A page for the diagnosis's cleanup finish (the offer then written twice); no change. |
| D3 | The filing of follow-ups at the end of the loop (the action `done`, steps 1 to 3) moves to the page, named with its case: `followups` lists `candidates` or `malformed` lines. The opening of the action `done` and its `followups` call stay in the prompt, before the pointer (the user, intake; the case widened after review: a malformed discovery line is still shown to the user). | About a third of the tasks so far had follow-ups; about 40 lines read by every task. | Keep it in the prompt. |
| D4 | "On the user's request": "Review again" stays (one line); the change of a finding listed as settled moves to the page (planner's call). | About 8 lines for a rare case, against a 2-line pointer (`agent-templates.md`, rule 2). | Move both; keep both. |
| D5 | The finish's `done` and `error` answers stay in the prompt; `blocked` and `question` move (planner's call). | `done` comes at every task's end; `error` is two lines, no longer than its pointer, and carries the waiting rule's point 4. | Move the three rare statuses. |
| D6 | The options of `Principle:`, `Pre-existing:` and `Altitude:` findings stay in the prompt (planner's call). | A breach is the user's, applied where it is asked (HAR-20 kept the planners' application); the other two are about 5 lines, against a 2-line pointer. | Move them to the page, or link `adversarial-review.md`, "Triage buckets". |
| D7 | What applies to one agent or lane only is rendered only there: `fix-then-finish` in `sph-implement-setup-task`; the sentence on the `bug-product` lane's options in `sph-implement-task`, in a lane whose kind is not `feature` (planner's call). | The product agent never gets a factory action — `review_ledger.py` answers `fix-then-finish` only when `_factory()` holds, a ledger whose recorded lane ends in `-factory`, and its factory `ask-user` carries its own `then` — and the factory agent never runs the `bug-product` lane. | A page; keep them in both agents. |
| D8 | The implement agents' reference map is the planners' short map: the line of `SPHarness/docs/rules.md`, `docs/product/index.md` when the project has it, `docs/stories/`. One block serves both families of agents (planner's call). | They read `rules.md` and the project's pages at the start, as the planners do. | Keep their whole map until slice 3. |
| D9 | The implement agents apply the rule of the user's surface: a change of it that the story did not plan and the user did not choose — in the agent's own code, or in a fix that the ledger accepted by default or `settled` — is never theirs; they stop and ask, as for a principle. The user's pick of a fix option whose `note` names the change is the yes. On a yes, a row of the story's `Decisions` records the user's choice, in the commit of the code concerned; a no to a fix already accepted is recorded with `set`, as in "Changing a settled finding" (from HAR-20's D17; the two cases confirmed by the user, alignment check). | `rules.md`, "Asking the user": such a change is always the user's decision, asked before it is made; asking again after the user picked it would be a question with one sensible answer. | A ledger record of the yes. |
| D10 | A split whose `Split` section changed since its last review only by lines that record the user's own answers (the pick of `Follow-ups handed over:`, a line or row that writes an alignment or `discuss` answer down) is filed at FINALIZE without the question "run one more review?"; the planner says so. Only when this session wrote those lines since the last review and holds the reviewed text: a session that resumes asks as before, and so does a brief whose scope changed to carry an answer (scope moved between slices, a rewritten `Scope`). The rule lives in `split.md`, "Review"; `sph-create-plan`'s "Advisory questions" state the exception in one clause, inside the condition that renders the split there and never in the diagnosis (the issue's scope; its limits confirmed by the user, alignment check). | The question has one sensible answer when the reviewers would read only the user's own words; a session that cannot see the diff, or a brief that changed in the planner's words, still needs the reviewers. | Ask every time the hash differs. |
| D11 | `adversarial-review.md`, "The code-review loop", names `review_loop()` of `_macros.md.j2` and `implement-cases.md` as the procedure; its table of actions stays as the summary. In "Triage buckets", only the list of the three kinds' options (fix / keep it / follow-up / fix here / skip, and the `bug-product` restriction) becomes one sentence that names `review_loop()`; the script's sentences stay ("keep it" listed first when the user already kept the breach, the stop question and `cap --decision finish`, the flip-flop's recommendation). "What was settled without asking" and "Follow-ups and the end of the loop" keep their text, which describes the script, and name `implement-cases.md`'s section for the agent's steps (planner's call, from `agent-templates.md`, rule 3, and review). | The page summarises the prompt's procedure for people; the rules of the script (stop rule, rosters, buckets, ledger) are not the prompt's and stay. | Leave the page as it is; cut the script's rules with the options. |
| D12 | The measure lives in `docs/stories/HAR-24.inventory.md`, taken as HAR-20's (planner's call). | The same method in every slice. | A script. |
| D13 | The passages of `_implement.md.j2`'s own body that serve one case stay: the factory edit scope's story that needs product code (4 lines), the line that no real use reaches (3 lines), the `Split` paragraph (already a pointer), and step 6's report of the `settled` of `finish` (5 lines, the promise that the user may change a settled fix, at every task that has one) (planner's call, from review). | Each is no longer than about twice its pointer (`agent-templates.md`, rule 2). | Move them to the page. |

## Contracts

### New

- **`SPHarness/docs/implement-cases.md`** — opens by saying that it holds the
  implement agents' uncommon steps, and the finish's for the diagnosis. Its sections,
  each opening on its case:
  - "Offering the follow-ups" — the action `done`'s steps 1 to 3 (sort the
    `candidates`, show the drafts and ask once, record every candidate), unchanged in
    effect;
  - "Changing a settled finding" — the change of a finding listed as settled, until the
    merge: `set`, the change or the undone fix committed like a review fix,
    `close-round`, `next-round`; while a round is being reviewed, `add` first;
  - "A finish that is blocked or asks" — the `blocked` and `question` answers of the
    finish sub-agent, as the implement agents and the diagnosis act on them today.
  The prompts name each as `` `SPHarness/docs/implement-cases.md`, "<section>" ``.

### Changed

- **The on-demand table of `SPHarness/docs/rules.md`** gains the page's row ("an
  implement session offers follow-ups, changes a settled finding, or a finish answers
  `blocked` or `question`").
- **The spawn prompt of the finish sub-agent** is `Run the finish of this task:
  <command>`; the loop, the stop statuses, the answer format and "never ask, edit,
  commit or push" are `sph-finish-task`'s "Run as a sub-agent", unchanged.
- **The rendered implement agents** — the passages that D3 to D5 move are replaced by
  their pointer; D7's passages are rendered only where they apply; the reference map is
  the short one (D8); the opening holds the rule of the user's surface (D9).
- **The rendered diagnosis** — its finish offer is the slimmed macro (D2).
- **`SPHarness/docs/split.md`, "Review"**, and the planners' "Advisory questions" —
  D10's exception.

## Design

| Passage (template) | Fate | Where it lives |
|---|---|---|
| Action `done`, steps 1–3 (`review_loop()`) | moves (D3) | `implement-cases.md`, "Offering the follow-ups"; the action's opening, its `followups` call and step 4 (`finish`) stay, the pointer between them |
| "On the user's request", the change of a settled finding (`review_loop()`) | moves (D4) | `implement-cases.md`, "Changing a settled finding" |
| Finish answers `blocked`, `question` (`finish_offer()`) | move (D5) | `implement-cases.md`, "A finish that is blocked or asks" |
| The spawn prompt's instructions (`finish_offer()`) | said twice (D2) | `sph-finish-task.md.j2`, "Run as a sub-agent" |
| `fix-then-finish`; the `bug-product` options sentence (`review_loop()`) | rendered only where they apply (D7) | the same macro |
| Reference map (`_base.md.j2`) | shortened (D8) | one block for the planners and the implement agents |
| `Principle:`, `Pre-existing:`, `Altitude:` options | stay (D6) | — |
| Finish answers `done`, `error` | stay (D5) | — |
| `_implement.md.j2`: the factory edit scope's case, the line no real use reaches, `Split`, step 6's `settled` report | stay (D13) | — |

The pointer of each move names its case first, then the page and its section ("When
`followups` lists `candidates` or `malformed` lines, read `SPHarness/docs/implement-cases.md`, "Offering the
follow-ups""). The rule of the user's surface stands beside the principles' paragraph
of the opening, with a link to `rules.md`, "Asking the user", and a one-line gloss of
the surface (what the user is asked and how they approve or give something; where the
things they open or edit are kept).

## Acceptance criteria

- **AC-1** — `implement-cases.md` holds the three sections of the Contracts, each with
  the steps of the passage it receives, and its opening; `rules.md`'s table lists it.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py` (the page holds each
  rule, in order; its paths and flags exist), `SPHarness/tests/docs/test_doc_links_resolve.py`,
  and manual check "the page's opening and the table's row".
- **AC-2** — In every lane and unbound, each implement agent names the page and its
  section with the case, for the three moves; the diagnosis names "A finish that is
  blocked or asks" with its case; none holds the moved passages. The case of
  "Offering the follow-ups" names `candidates` and `malformed`. Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py` (the page holds each section's steps in
  order, and each prompt names it with its case), and
  `SPHarness/tests/agents/test_id_rule.py::test_the_settled_findings_are_shown_and_can_be_changed`
  (adapted: it keeps the offer of the settled findings, the change's steps being
  `test_on_demand_docs.py`'s).
- **AC-3** — The finish callers act on every final status of `finish_task.py`: `done`
  and `error` in the prompt, `blocked` and `question` in the page named with its case;
  the spawn prompt is the one line of the Contracts, and `sph-finish-task`'s "Run as a
  sub-agent" keeps what it held. Verified by:
  `SPHarness/tests/agents/test_prompts_match_code.py::test_the_finish_statuses_are_known_to_its_callers`
  (adapted: `done`, `error` and the one-line spawn prompt; `blocked` and `question` in
  `test_on_demand_docs.py`), `test_the_finish_agent_never_closes_a_session` and
  `SPHarness/tests/agents/test_waiting_rule.py::test_the_finish_offer_follows_the_error_rule`.
- **AC-4** — `fix-then-finish` is rendered in `sph-implement-setup-task` and not in
  `sph-implement-task`; the `bug-product` options sentence is rendered in
  `sph-implement-task` in every render whose kind is not `feature` (no labels and
  unbound included), in no `feature` lane, and never in `sph-implement-setup-task`.
  Verified by: `test_fix_then_finish_never_opens_a_round` (adapted),
  `SPHarness/tests/agents/test_prompts_match_code.py::test_implement_agents_name_every_action_of_the_review_loop`
  (adapted: the product agent knows every action but `fix-then-finish`, which the
  ledger answers only in a factory lane; the factory agent knows them all) and
  `SPHarness/tests/agents/test_principles.py::test_the_question_of_a_breach_has_two_options`
  (adapted).
- **AC-5** — The implement agents' reference map is the planners' short map, in every
  lane and unbound; setup, finish and release keep the whole map. Verified by:
  `SPHarness/tests/test_render_agents.py::test_the_planners_map_names_only_what_they_do_not_read_otherwise`
  (extended to the implement agents).
- **AC-6** — In every lane and unbound, each implement agent's opening says that a
  change of the user's surface that the story did not plan and the user did not choose,
  in its code or a review fix, is never its call: it stops and asks, links `rules.md`,
  "Asking the user"; the user's pick of a fix option that names the change is the yes;
  on a yes it records the choice in a `Decisions` row, and a no to a fix already
  accepted goes through `set`. Verified by: a test in
  `SPHarness/tests/agents/test_principles.py`.
- **AC-7** — `split.md`, "Review", states D10's exception with its limits (this
  session wrote the lines and holds the reviewed text; a resumed session, or a brief
  whose scope changed, asks as before), and `sph-create-plan`'s "Advisory questions",
  in every render whose kind is not `bug` (no labels and unbound included), states it
  in one clause: such a split is filed without asking, and the planner says so;
  `sph-diagnose-task` never renders it. Verified by: a test in
  `SPHarness/tests/docs/test_on_demand_docs.py` (the page) and one in
  `SPHarness/tests/agents/test_planner_variants.py` (the planners).
- **AC-8** — `adversarial-review.md`, "The code-review loop", names `review_loop()` and
  `implement-cases.md` as the procedure and keeps its table of actions as the summary;
  "Triage buckets" says the list of the three kinds' options in one sentence that names
  `review_loop()` and keeps the script's sentences D11 lists; "What was settled without
  asking" and "Follow-ups and the end of the loop" name the page's section. Verified
  by: manual check "the loop's summary", and
  `SPHarness/tests/agents/test_finding_rule.py::test_the_review_doc_asks_the_user_only_real_decisions`
  unchanged.
- **AC-9** — `docs/stories/HAR-24.inventory.md` gives the lines and words of every
  rendered agent in each of the four lanes, base and after, and the table of passages
  (moved, said twice, rendered only where they apply, or staying, each with where it
  lives), the passages of `_implement.md.j2`'s own body included (D13). Verified by: manual check "the inventory".
- **AC-10** — The other tests of the rules on the rendered agents are green unchanged
  but for the tests the ACs above name; the tripwire holds; the pre-commit run is
  green. Verified by: `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. **Measure the base.** The "before" columns of the inventory (AC-9).
2. **The page.** `SPHarness/docs/implement-cases.md`, the row in `rules.md` (AC-1).
3. **The implement agents' pass.** `_macros.md.j2` (`review_loop()`,
   `finish_offer()`), `_implement.md.j2`, `_base.md.j2` / `_planner.md.j2` (the shared
   short map); the tests of AC-1 to AC-5 (`test_on_demand_docs.py`,
   `test_prompts_match_code.py`, `test_id_rule.py` — its check of the settled-change
   procedure moves to the page —, `test_principles.py`, `test_render_agents.py`).
4. **The user's surface.** The opening of `_implement.md.j2`, its test (AC-6).
5. **The split gap.** (D10) `split.md`, "Review"; `_planner.md.j2`, "Advisory questions", inside its `can_split` condition;
   their tests (AC-7).
6. **The review page.** `adversarial-review.md` (AC-8).
7. **Measure after.** The "after" columns and the table of passages (AC-9).

## Out of scope

- Changing what the review loop or the finish does: every rule keeps its effect, only
  its place changes — but for D9 and D10.
- The other agents' passes and the reference map of setup, finish and release
  (slice 3, #25).
- `adversarial-review.md`'s restatement of the reviewers' and the verifier's prompts
  (slice 3).

## Risks

- An agent that does not read the page when its case comes would miss a step: each
  pointer names its case, and AC-2 keeps it there.
- A finish sub-agent spawned with a one-line prompt relies on its own "Run as a
  sub-agent": AC-3 keeps that section whole.
