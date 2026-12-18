# HAR-25 — Every other agent's prompt says what matters at every step

## Problem

Slices 1 and 2 of HAR-20 passed the planners and the implement agents through the rules
for writing a prompt (`SPHarness/docs/agent-templates.md`, "What a prompt holds"). The
other agents were not passed. Rendered sizes (`feature-product` lane, base):

- the phase agents `sph-update-harness` (234 lines), `sph-setup-task` (216),
  `sph-finish-task` (155) and `sph-release` (109);
- the code reviewers `sph-review-finding-verifier` (330), `sph-review-fit-auditor`
  (247), `sph-review-correctness-hunter` (213), `sph-review-acceptance-auditor` (111),
  `sph-review-regression-proof` (108) and `sph-review-edge-case-hunter` (100);
- the plan and diagnosis reviewers, 88 to 124 lines each.

Those four phase agents still render the whole reference map of `_base.md.j2` (22
lines), which repeats the on-demand table of `SPHarness/docs/rules.md`. Setup reads at
every task the steps that follow a stop on a blocker. The code reviewers repeat the same
blocks in slightly different words. `SPHarness/docs/adversarial-review.md`, "Code
reviewers" and "The finding verifier grades", restate a large part of those prompts.

## Goal

Every agent not yet passed holds what it needs at every step, once, and names a page
with its case for the rest. The whole reference map is gone. The review page summarises
the reviewers' prompts and names their templates.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | `sph-update-harness` is passed in this slice too (the user, intake). | It is a phase agent that renders the whole map, merged after the brief was written; the issue's title covers every other agent. | Leave it out, the one agent never passed. |
| D2 | Setup, finish, release and the move of the harness render the short map, `short_map()`: the line of `SPHarness/docs/rules.md` and its on-demand table, `docs/product/index.md` when the project has it, `docs/stories/`. `_base.md.j2`'s map block renders that macro for every phase agent, and the whole map leaves the templates (the user, intake). | One map for every phase agent; the table of `rules.md` is the one list of the pages read on demand. | No map at all for those four; a map of its own for each. |
| D3 | `adversarial-review.md`, "Code reviewers" and "The finding verifier grades", summarise the prompts for a person and name each template; what describes the scripts stays as it is: the brief of `start-round` and the diffs it gives, what `add` enforces and refuses, the source of a merged entry, the unverified round, and "The PR body is not evidence". What other pages cite the section for stays, a sentence each: the verifier judges a reviewer's `[discuss]` and decides when it is a question, and what it settles is listed and can be changed until the merge (the user, intake; HAR-24 left this to slice 3; the cited sentences from review). | `agent-templates.md`, rule 3: a page that describes a prompt's procedure summarises it and names the template. | Leave the restatement. |
| D4 | Setup's stop on a blocker (`setup_task.py` exits 3 with `answers`) moves to a new section of `SPHarness/docs/issue-links.md`, "A setup stopped by a blocker"; setup keeps a pointer with its case. The other exits of step 4 stay (planner's call). | About 15 lines read at every setup for a stop that comes only when the issue has an open or abandoned blocker; `issue-links.md` already describes that stop ("Choosing what to start"), whose bullet then names the section instead of saying how the answers are asked, and is in the on-demand table. | A new page for the phase agents' uncommon steps; keep it in the prompt. |
| D5 | What stays in the phase agents: finish's statuses and "Merge anyway" (its own loop when started by hand, and short); release's steps whole (each runs at every release, and the stop after a failed release is a safety rule); the move's hand-off (reached from three cards and the finish's `blocked`, its commands written with the rendered path of the main checkout's script and the project's prefix); setup's retry of a failed launch and its other exits. Each stays word for word (planner's call). | `agent-templates.md`, rule 2: a passage moves only when its pointer is clearly shorter than it, and a static page cannot hold a rendered value; the retry guards a second launch, the "any other failure" exit a second filing. | Move the finish's `blocked` and `question`; move the move's hand-off. |
| D6 | The blocks that several code reviewers say become macros of `_macros.md.j2`, each rendered in the reviewers that held it: the list of what counts as agent text, and the sentence of what counts as code (two macros: the edge-case hunter renders the list alone); the story read for intent only; "Report what you half believe", its line as a parameter; "One mistake, one finding"; the `[discuss]` paragraph, its placement and its reason as parameters; "Do not re-litigate the design"; the exclusion of what the quality gate reports. A macro holds only the words its copies share: a clause that one copy has and the others lack (the correctness hunter's "another reviewer's job", the fit auditor's sentence on altitude, the fit auditor's fixed `[discuss]` cases with no "Keep it in its severity section") is a parameter or stays outside the macro, so each reviewer keeps what it does and where it puts its tags (planner's call, refined after review). | `agent-templates.md`, rule 3: a block that several agents share is one macro; each rule keeps its effect. | Leave the copies; one wording chosen for all. |
| D7 | The finding verifier and the plan and diagnosis reviewers keep their text, and the acceptance auditor, the regression-proof reviewer and the edge-case hunter keep theirs but for D6's macros: each passage serves every run (planner's call). | A sub-agent runs once per round; the verifier's `deleted.patch` paragraph carries "never read it whole", which guards every round that has the file, and every finding needs a relation. | Move the verifier's `deleted.patch` paragraph or its relations to a page. |
| D8 | The tests that pin `adversarial-review.md`'s restatement of a reviewer's or the verifier's prompt lose the fragments the summary drops, when the rendered agent's own tests hold that rule; the fragments about the loop and the script stay. `test_the_method_page_is_code_for_the_reviewers` keeps its counts on the rendered reviewers (the exception of `method.md` twice in the correctness hunter, once in the fit auditor and the edge-case hunter; the code sentence in the first two only) and counts on the page what the summary keeps (planner's call, as HAR-20's D11; the test named after review). | The page's wording is no contract (`rules.md`, "Tests"); the rule stays tested on the agent. | Rewrite them to pin the summary. |
| D9 | The measure lives in `docs/stories/HAR-25.inventory.md`, taken as HAR-20's and HAR-24's (planner's call). | The same method in every slice. | A script. |

## Contracts

### New

- **`SPHarness/docs/issue-links.md`, "A setup stopped by a blocker"** — a section that
  opens on its case, `setup_task.py` exiting 3 with `answers`, and holds the steps that
  leave setup's step 4, unchanged in effect: print `message`; ask one question whose
  options are the `answers`, their labels as written; group more than 4 answers into
  "reopen a blocker first" and a second question that names them; run the `run` of the
  answer chosen with no second confirmation, `null` stopping; after `set it up anyway`
  (a timeout of 300000 ms), read its result as step 4 says; after a reopen, go to step 1
  with `--issue <M>`, with no question before step 2's. The section says "setup's step
  4" and "setup's step 1". Setup names it as
  `` `SPHarness/docs/issue-links.md`, "A setup stopped by a blocker" ``.

### Changed

- **The on-demand table of `SPHarness/docs/rules.md`** — the row of `issue-links.md`
  also names the case "a setup stops on a blocker".
- **`SPHarness/docs/issue-links.md`** — its opening names the case too; the bullet of
  "Choosing what to start" on setup's stop names the new section in place of how the
  agent asks the answers.
- **The rendered setup, finish, release and move of the harness** — their reference map
  is the short one (D2).
- **The rendered setup** — step 4's "Exit 3 with `answers`" is the pointer of the New
  section, with its case.
- **`SPHarness/docs/adversarial-review.md`, "Code reviewers" and "The finding verifier
  grades"** — summaries that name `sph-review-<name>.md.j2` for each reviewer and
  `sph-review-finding-verifier.md.j2`; the script's rules of D3 stay, and the sentences
  other pages cite the section for (`phase-protocols.md`, the page's own "Code
  reviewers").

## Design

| Passage (template) | Fate | Where it lives |
|---|---|---|
| Whole reference map (`_base.md.j2`) | goes (D2) | `short_map()`, rendered by `_base.md.j2` for every phase agent; the planners' and implement agents' overrides of the block go with it |
| Setup's "Exit 3 with `answers`" (`sph-setup-task.md.j2`, step 4) | moves (D4) | `issue-links.md`, "A setup stopped by a blocker" |
| Setup's retry of a failed launch, its other exits | stay (D5) | — |
| Finish's statuses, "Merge anyway" | stay (D5) | — |
| Release's steps | stay (D5) | — |
| The move's hand-off (`sph-update-harness.md.j2`) | stays (D5) | — |
| The code reviewers' shared blocks (fit auditor, correctness hunter, edge-case hunter, acceptance auditor, regression-proof) | said once (D6) | macros of `_macros.md.j2` |
| The verifier, the plan and diagnosis reviewers | stay (D7) | — |
| `adversarial-review.md`'s restatement of the code reviewers and the verifier | summarised (D3) | the templates it names |

The pointer of D4 names its case first ("Exit 3 with `answers`: a stop on a blocker, not
a failure; read …").

Doc drift: `check_doc_drift.py` names no stale doc under `docs/product/` for the files
this plan touches.

## Acceptance criteria

- **AC-1** — `issue-links.md` holds "A setup stopped by a blocker" with the steps of the
  Contracts, in order, opening on its case; `rules.md`'s table row names the case.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py` (the page holds the steps in
  order; the paths and flags it names exist),
  `SPHarness/tests/docs/test_doc_links_resolve.py`, and manual check "the blocker
  section and the table's row".
- **AC-2** — In every lane and unbound, `sph-setup-task` names the section with its case
  and no longer holds the moved steps; its other exits keep their order.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py` (the prompt names the
  page with its case, and holds neither "More than 4 answers" nor "reopen a blocker
  first"), and
  `SPHarness/tests/agents/test_waiting_rule.py::test_setup_asks_the_answers_of_a_blocker_stop_and_runs_the_one_chosen`
  (adapted: the launch's retry, the pointer, the exit 3 without `answers`, exit 2 and
  any other failure, in order).
- **AC-3** — In every lane and unbound, every phase agent renders the short map, and no
  rendered agent names a page of `rules.md`'s on-demand table in its map.
  Verified by: `SPHarness/tests/test_render_agents.py::test_every_phase_agents_map_names_only_what_the_on_demand_table_does_not`
  (the planners' test, extended to every phase agent and renamed, `_FULL_MAP` gone).
- **AC-4** — Each block of D6 is one macro, rendered in each code reviewer that held it,
  and no reviewer template holds a copy of it; each reviewer keeps its own clauses and
  the placement of its `[discuss]` tag. Verified by: manual check "the shared blocks",
  the tests of the rules on the rendered reviewers green, and
  `SPHarness/tests/agents/test_rule_files.py::test_the_method_page_is_code_for_the_reviewers`
  (adapted on the page's side only, D8).
- **AC-5** — `adversarial-review.md`, "Code reviewers" and "The finding verifier
  grades", summarise each reviewer and the verifier in a few sentences, name their
  templates, and keep the script's rules D3 lists and the sentences other pages cite
  the section for; `phase-protocols.md`'s citation of "The finding verifier grades"
  still finds what it cites. Verified by: manual check "the
  reviewers' summary", and
  `SPHarness/tests/agents/test_finding_rule.py::test_the_review_doc_asks_the_user_only_real_decisions`
  (trimmed as D8 says) and `test_the_review_doc_states_the_rules_once`.
- **AC-6** — `docs/stories/HAR-25.inventory.md` gives the lines and words of every
  rendered agent in each of the four lanes, base and after, and the table of passages of
  every agent this slice passes (moved, said once, or staying, each with where it lives
  and why). Verified by: manual check "the inventory".
- **AC-7** — The other tests of the rules on the rendered agents are green, unchanged
  but for those the criteria above name; the tripwire holds; the pre-commit run is
  green. Verified by: `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. **Measure the base.** The "before" columns of the inventory (AC-6).
2. **The page.** `SPHarness/docs/issue-links.md` (the section, its opening, the bullet
   of "Choosing what to start"), the row in `SPHarness/docs/rules.md`;
   `sph-setup-task.md.j2`'s pointer; their tests (AC-1, AC-2).
3. **The map.** `_base.md.j2`, `_planner.md.j2`, `_implement.md.j2`, the comment of
   `short_map()` (it no longer serves only the agents that read `rules.md` at the
   start); the test of AC-3, its name and docstring for every phase agent.
4. **The code reviewers.** `_macros.md.j2` and the five reviewer templates (AC-4).
5. **The review page.** `SPHarness/docs/adversarial-review.md`; the tests of D8,
   `test_the_method_page_is_code_for_the_reviewers` among them (AC-4, AC-5).
6. **Measure after.** The "after" columns and the table of passages (AC-6).

## Out of scope

- Changing what any agent does: every rule keeps its effect, only its place changes.
- `adversarial-review.md`'s plan reviewers section, already a table that summarises them.
- The task facts that agents running on the main checkout render.

## Risks

- Setup on a blocked issue — a later slice set up before its blocker merged — must
  read the page: the pointer names the case, and the script's `message` and `answers`
  still give every way forward.
- A macro could change a reviewer's words: D6 puts only the shared words in it, and
  the tests of the rules on the rendered reviewers stay green.
