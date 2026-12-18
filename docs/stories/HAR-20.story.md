# HAR-20 — The rules for writing an agent's prompt, a length tripwire, and the planners' pass

## Problem

The agents' prompts grow with each task. A test caps the implement prompts at 545 lines,
and the cap was raised twice on one day because a task really needed a few more lines.
A cap on lines is a figure: it pushes to trim or to raise a number, not to ask what an
agent needs to read at each step. Some text is said both in a prompt and in a page of
`SPHarness/docs/`, and some is read at every session for a case that rarely happens.

A planner also settles as its own call a choice that changes the user's own surface with
the project: twice, a list of the user's projects put in a local folder without asking,
and a protection of an API key that would have asked for the user's approval at every
reviewer.

Measured on the base (rendered, `feature-product` lane): `sph-diagnose-task` 699 lines,
`sph-create-plan` 638, `sph-implement-task` 538, `sph-implement-setup-task` 531; every
sub-agent is at 330 lines or less. The two planners share one body, `_planner.md.j2`.

## Goal

Each prompt says what its agent needs at every step of its phase, once. What only serves
a rare case is read when the case comes. The length follows from that, not from a cap.

This slice writes the rules, replaces the cap by a tripwire, and applies the rules to the
two planners, the largest prompts. It also writes one more kind of decision that is
always the user's, a change of their own surface, which the planners apply. Slices 2 and 3 apply them to the other agents
(`Split`).

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The rules for writing a prompt live in `SPHarness/docs/agent-templates.md`, a section "What a prompt holds" (the user, intake). | That page is read when an agent is changed. `rules.md` is read at every session by every agent of every project, and those agents never write a prompt. | `SPHarness/docs/rules.md`, beside "What deserves a test". |
| D2 | A tripwire replaces the 545-line cap: every rendered agent, in every label state the render tests use (the four lanes, the one-axis states, no labels) and in the unbound render, stays at or under 1,000 lines for a phase agent (`ORCHESTRATORS` of `render_agents.py`) and 500 for a sub-agent. A prompt that crosses it is passed through the rules; raising a figure is the maintainer's decision (the user, intake). | Well above today's sizes (699 and 330), like the coverage tripwire: it catches a runaway, and no task raises it for a few lines. | One figure for every agent; a count of words. |
| D3 | A rule that applies at every turn (waiting for the user on a question, the form of a question, the IDs) stays whole in the prompt, in one macro; `rules.md` states it briefly and names that macro as its full text. A rule that serves a rare case is applied by the prompt, which links to the page that states it (the user, intake). | The prompt stays in context for the whole session; a page read at the start can be dropped when a long session is compacted. | Every rule of `rules.md` linked, never in the prompt. |
| D4 | The task is split in three slices: the rules, the tripwire and the planners; then the implement agents; then every other agent (the user, intake). The slice auditor's proposal of a slice of the rules and the tripwire alone is answered by this choice. | Three perimeters that each ship alone; the later passes are planned better once the rules have landed. | One task, one PR; four slices. |
| D5 | The planners' rare cases go in the page they already read on demand, `SPHarness/docs/planner-issues.md`, whose opening says it now holds their uncommon steps; the page keeps its name (planner's call). | No page is removed from what the projects receive, and no link changes; the name is a little narrower than the page. | Rename it `planner-cases.md`; a second page beside it. |
| D6 | A passage moves to a page only when the pointer that replaces it is clearly shorter than it: the 4-line cases of the planners (links unknown or open blockers, a change sent while a review runs) stay. This is stated in the rules (D1) (the user, after round 2: R2-7). | A 2-line pointer for a 4-line passage saves nothing and adds a read. | Move every rare case, whatever its size. |
| D7 | The principle's definition (`principle_rule()`) is no longer rendered in the planners. They keep its application (a breach is never their call; the `Principle:` exception in TRIAGE) and link to `rules.md`, "Sources of truth", which they read at the start (planner's call, from D3). | A breach is a rare case, and `rules.md` holds everything a planner needs about it; the reviewers and the verifier keep the full rule, which they apply when they report or grade one. | Keep the definition in the planners. |
| D8 | The diagnosis keeps its finish offer (`finish_offer("cleanup")`, about 40 lines) in this slice (planner's call). | Its one home is the macro, which the implement agents run at every task; moving it here would say it twice. Slice 2 reconsiders the finish offer as a whole. | Move the cleanup finish to a page. |
| D9 | Only the planners' reference map is shortened in this slice: it lists the pages that `rules.md`'s on-demand table does not list and that the planners do not read at the start. The other phase agents keep their map; slices 2 and 3 decide for theirs (the slice boundary the user set, D4). | The map repeats the table of `rules.md`, which the planners have just read. | Shorten the implement agents' map too, in this slice. |
| D10 | `adversarial-review.md`, "What the planner does with the findings", summarises the planners' loop for people and names `_planner.md.j2` as its procedure; it no longer restates the automatic steps, the story hash or the check in full. Rule 3 of the Design states the summary rule for every page (the user, after round 2: R2-7). | The prompt needs the procedure at every step; the page restated it in about 115 lines, which tests had to keep in step. | Keep both copies; move the procedure out of the prompt. |
| D11 | The tests that pinned the page's restatement of the planners' loop are removed with it, or trimmed of their `adversarial-review.md` part where they pin other pages too; the rules they pinned stay tested on the rendered planners (planner's call). | The page's wording is no contract (`rules.md`, "Tests"). | Rewrite them to pin the summary. |
| D12 | The measure lives in `docs/stories/HAR-20.inventory.md`, taken with the renderer (`build_render_context` and `render_all`, bound to each lane); no new script (planner's call). | The precedent of the tests' inventory; slices 2 and 3 measure the same way. | A measuring script in `scripts/`. |
| D13 | **Durable decisions** stays whole in the planners: its list of the docs a decision is routed to names `docs/product/architecture.md` only when the project has it, which a static page cannot do; its routing branches on the target at render time; and its few sentences that `rules.md`, "Doc maintenance", also states are shorter than the link and the test changes that would replace them (D6) (planner's call, from review findings). | `rules.md`: "A missing optional page is never named to an agent." | Move the routing to a page, which would name the page in every project; replace the owner sentences by a link. |
| D15 | A change of the user's own surface with the project is always the user's decision, never a planner's call: it is asked at the alignment check. The surface is (1) a flow or an interface the user goes through — what they are asked, when, and how they approve or give something (how a release is approved, how a secret is given and whether it is asked each time); (2) where the things the user may touch are kept — settings, local files, lists they edit. The rule is written once in `SPHarness/docs/rules.md`, "Asking the user"; the planners apply it with a link (the maintainer, during planning). | Such a change alters what the user does or where they look, and is easy to make without their noticing. | Leave it to each planner's judgement of behaviour and scope. |
| D16 | The rule of D15 is a paragraph of "Asking the user", not a new `##` heading of `rules.md` (planner's call). | The method's headings are a fixed list that the projects' rules page mirrors and a test pins. | A heading of its own. |
| D17 | The implement agents apply the rule of D15 too, in slice 2: a change of the user's surface that the story did not plan is never theirs to make; they stop and ask, as for a principle. Slice 1 applies it in the planners only (the user, alignment check). | An implement agent can make such a change while fixing a review finding, where no planner sees it. | The planners only; the implement agents in this slice. |
| D18 | The user's "skip alignment" skips every alignment question but a change of the user's surface, which is still asked (the user, code review). | D15: such a change is asked before it is made, whatever the user skips. | "Skip alignment" counts as consent to it. |
| D14 | The hand-off's failure stays in `handoff()`: what to check before a retry is about two lines, no longer than a pointer, and it guards the one moment where a retry could start a second session on the worktree (planner's call, from review findings). | D6; a failed launch records nothing, so only that look prevents the second session. | Move it to `SPHarness/docs/harness.md`, "The launch"; a section of `planner-issues.md`. |

## Contracts

### New

- **The length tripwire** — a test over every rendered agent, bound with each label set
  of `_EVERY_LANE_LABELS` and with no labels, and in the unbound render: at most 1,000
  lines for an agent of `render_agents.ORCHESTRATORS`, 500 for any other. Its failure
  names the agent, the render, the count, the limit and
  `SPHarness/docs/agent-templates.md`.
- **`SPHarness/docs/planner-issues.md`, "Finalize before a review"** — a section that
  opens on its case; the planners name it as
  `` `SPHarness/docs/planner-issues.md`, "Finalize before a review" ``.

### Changed

- **`SPHarness/docs/planner-issues.md`** — its opening says it holds the planners'
  uncommon steps; its existing sections are unchanged.
- **The on-demand table of `SPHarness/docs/rules.md`** gains the row of
  `planner-issues.md` ("a planning session files or closes an issue, or finalizes a
  story no review has read").
- **`SPHarness/docs/rules.md`, "Asking the user"** states the rule briefly and names its
  full text in the agents: `waiting_rule()`, rendered in every phase agent that talks to
  the user, and `ask_format()`, rendered in the planners and the review loop. What
  neither macro holds stays in `rules.md` in full ("A click on an option runs it, with no
  second confirmation" among it).
- **`SPHarness/docs/rules.md`, "Asking the user"** also gains a paragraph, "The user's
  surface", that states D15: what the surface is, its two parts, and that a change of it
  is always the user's decision, asked before it is made.
- **The rendered planners, "Your own calls"** say that a change of the user's surface is
  never one of them, with a link to `rules.md`, "Asking the user"; TRIAGE's third case
  of a `discuss` does not apply to it; the alignment check's "What to ask" lists it among
  the decisions always asked, and the user's "skip alignment" still asks it (D18).
- **The rendered planners** lose the passages of the Design's table; a pointer or a link
  stands in each place it says.
- **The 545-line cap** (`test_implement_prompts_fit_their_line_budget`) is removed; the
  check that each implement prompt says raw `pytest` is for one test stays.

## Design

### The rules (`agent-templates.md`, "What a prompt holds")

1. A prompt holds what its agent needs at every step of its phase.
2. What serves a rare case lives in a page read on demand; the prompt names the page and
   its section with the case that calls for it ("when the user says to finalize before a
   review has read the story, read …"). A
   passage moves only when its pointer is clearly shorter than it (D6), and never when
   it names an optional page of the project, which only the render can test (D13).
3. Each thing is said once. A rule of `rules.md` is applied by the prompt, with a link,
   not copied; the rules that apply at every turn are the exception, whole in one macro,
   which `rules.md` names (D3). A block that several agents share is one macro. A page
   that describes a prompt's procedure for people summarises it and names the template.
4. A prompt's length is watched by a tripwire, 1,000 lines for a phase agent and 500 for
   a sub-agent: crossing it calls for the rules above; raising it is the maintainer's
   decision (D2).
5. A rule that moves to a page keeps its test: the page holds the rule, and the prompt
   names the page with its case.

### The planners' pass

| Passage (template) | Fate |
|---|---|
| `principle_rule()` (`_planner.md.j2`) | Leaves (D7). "So a choice that goes against a principle…" and the TRIAGE exception stay; the exception's "as above (**A breach of a principle.**)" becomes a link to `rules.md`, "Sources of truth". |
| **Durable decisions** (`_planner.md.j2`) | Stays whole (D13). |
| **A story no round has read** (`_planner.md.j2`) | What stays: "finalize" on such a story starts REVIEW by itself, with no question, and the case of the user's explicit word to skip it names the page. What moves to `planner-issues.md`, "Finalize before a review": the skip's procedure, its `Decisions` row and its `## Review skipped` section ending on `story_hash:`. |
| The hand-off's failure (`handoff()` of `_macros.md.j2`) | Stays (D14). |
| The `Decisions` row's definition (`sph-create-plan.md.j2`, `sph-diagnose-task.md.j2`) | Said twice: one macro. |
| Reference map (`_base.md.j2`) | Shortened for the planners only (D9). |
| `finish_offer("cleanup")` | Stays (D8). |
| Links unknown or open blockers; a change sent while a review runs | Stay (D6). |

### The user's surface

`rules.md`, "Asking the user", gains the paragraph of D15, in words that cite no task. The
planners apply it with a link, in the three places the Contracts name; the link stands
beside their own calls, which every step of the phase reads.

`adversarial-review.md` changes with them: "What the planner does with the findings"
becomes a summary (D10), and "The principles" no longer says that the planners hold
`principle_rule`.

## Acceptance criteria

- **AC-1** — `SPHarness/docs/agent-templates.md` has a section "What a prompt holds" that
  states the five rules of the Design, with the figures 1,000 and 500 and the
  maintainer's decision to raise them. Verified by: manual check "the writing rules"
  (the page read against the Design's list).
- **AC-2** — The tripwire test of the Contracts runs on every render it names, and fails
  on an agent over its figure with the message the Contracts give;
  `test_implement_prompts_fit_their_line_budget` is gone and the raw-`pytest` check of
  the implement prompts is kept. Verified by: `SPHarness/tests/test_render_agents.py`
  (the tripwire test, and a case that renders a template past the limit to see it fail).
- **AC-3** — `planner-issues.md` has its new opening and the section "Finalize before a
  review"; `rules.md`'s table lists the page. Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py`,
  `SPHarness/tests/docs/test_doc_links_resolve.py`, and manual check "the page's opening
  and the table's row".
- **AC-4** — Each rule that leaves the planners for a page is reached: a test checks that
  the page holds the rule ("Finalize before a review" in `planner-issues.md`) and that
  each planner, in every lane it renders for,
  names the page and its section with the case. Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py`.
- **AC-5** — The rendered planners hold none of the passages that the Design's table says
  leave, and hold each pointer in their place. These tests change, and only these:
  `test_finalize_reviews_a_story_no_round_has_read`
  (`SPHarness/tests/agents/test_planner_variants.py`) keeps only that "finalize" starts
  REVIEW by itself, the pointer and the rule in the page being AC-4's test (the user,
  code review); `test_every_agent_that_reads_the_principles_holds_the_rule`
  (`SPHarness/tests/agents/test_principles.py`) no longer counts the planners among the
  carriers. The other tests of the rules on the rendered agents are green unchanged.
  Verified by: those tests, and `python SPHarness/scripts/verify.py --commit`.
- **AC-6** — The planners' reference map keeps the line of `SPHarness/docs/rules.md` as
  the way to its on-demand table, and names no page of that table and no other page they
  read at the start; the other phase agents render their map
  unchanged. Verified by: a test in `SPHarness/tests/test_render_agents.py`.
- **AC-7** — `rules.md`, "Asking the user", states the rule briefly and names
  `waiting_rule()` and `ask_format()`, each with the agents it is rendered in. Verified
  by: `SPHarness/tests/agents/test_waiting_rule.py::test_rules_state_the_rule_for_people`,
  with `ask_format()` added to its fragments, and manual check "the asking rule for
  people".
- **AC-8** — `adversarial-review.md`, "What the planner does with the findings",
  summarises the loop for a person: the triage, the automatic steps, the check, the
  story hash (what a `story_hash:` line in a review record is for), the alignment check,
  each in a sentence or two, and the sentence that any question can be explained on
  request, and one clause, linked to `rules.md`, "Asking the user", that a change of the
  user's surface is never a planner's call, with no restatement of what the surface is; it names
  `_planner.md.j2` as the procedure. "The principles" names who holds
  `principle_rule`, the planners no longer among them. Verified by: manual check "the
  planner's summary", and
  `SPHarness/tests/agents/test_question_rule.py::test_the_docs_say_any_question_can_be_explained`
  unchanged.
- **AC-9** — `docs/stories/HAR-20.inventory.md` gives the lines and words of every
  rendered agent in each of the four lanes, on the base and after this slice, and a
  table of each passage that moved (from template and heading to page and section) or
  went as said twice (where its one copy lives). Verified by: manual check "the
  inventory".
- **AC-11** — `rules.md`, "Asking the user", holds the paragraph "The user's surface"
  with the two parts of D15 and their examples, and says a change of it is always the
  user's decision. Its second part is told by a test the planner can apply: a file or a
  setting that the user opens or edits by hand; one example says what is not the
  surface (a file the harness writes and reads itself, such as the rendered agents). Verified by: a test in `SPHarness/tests/agents/test_rule_files.py`,
  and manual check "the user's surface".
- **AC-12** — In every lane, each planner's "Your own calls" says a change of the user's
  surface is never its call and links `rules.md`, "Asking the user"; its TRIAGE excludes
  it from the third case of a `discuss`; its alignment check asks it, even after the
  user's "skip alignment" (D18). Verified by: a test
  in `SPHarness/tests/agents/test_planner_variants.py`.
- **AC-10** — The pre-commit run is green. Verified by:
  `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. **Measure the base.** Render every agent in the four lanes from the base and write
   the "before" columns of `docs/stories/HAR-20.inventory.md` (AC-9).
2. **The rules.** `SPHarness/docs/agent-templates.md` (AC-1); `SPHarness/docs/rules.md`,
   "Asking the user", and `test_rules_state_the_rule_for_people` (AC-7); the paragraph
   "The user's surface" and its test (AC-11).
3. **The tripwire.** `SPHarness/tests/test_render_agents.py` (AC-2).
4. **The page.** `SPHarness/docs/planner-issues.md` (its opening, "Finalize before a
   review"), the row in `rules.md` (AC-3).
5. **The planners' pass, with its tests.** `_planner.md.j2`, `_macros.md.j2`
   (`handoff()`, the new `Decisions` macro), `sph-create-plan.md.j2`,
   `sph-diagnose-task.md.j2`, `_base.md.j2`; `SPHarness/tests/docs/test_on_demand_docs.py`
   (AC-4) and the tests of AC-5 and AC-6; the user's surface in "Your own calls", TRIAGE
   and the alignment check, with its test (AC-12).
6. **The review page.** `SPHarness/docs/adversarial-review.md` (AC-8); in
   `SPHarness/tests/agents/test_finding_rule.py`,
   `test_the_review_doc_extends_the_planners_call_beyond_reviews` and
   `test_the_review_doc_lets_the_planner_judge_a_discuss` are removed, and
   `test_the_docs_state_the_automatic_steps` loses its `adversarial-review.md`
   fragments only (D11).
7. **Measure after.** The "after" columns and the table of passages (AC-9).

## Notes for the implementer

- AC-4's test also checks, in every lane, the links that stand for rules leaving the
  planners: `rules.md`, "Sources of truth", at the TRIAGE exception and in "Your own
  calls" (D7).
- "Your own calls" keeps, beside its link to `rules.md`, "Asking the user", a one-line
  gloss of the user's surface: what the user is asked and how they approve or give
  something; where the things they open or edit are kept.

## Out of scope

- Changing what the phases do: every rule keeps its effect, only its place changes —
  but for D15, the one new rule.
- The projects' own pages.
- The implement agents' and the other agents' passes, their reference maps included
  (slices 2 and 3).

## Risks

- An agent that does not read the page when its case comes would miss a rule: the
  pointer names the case, and AC-4 keeps it there.
- A case judged rare may be frequent in a project: the inventory names each move, and a
  later task can bring one back.
- A summary of the planners' loop could leave a person without what they need: AC-8
  names what it must keep.

## Split

The task holds three passes that each ship alone; the rules and the tripwire make the
later passes easier to plan. The issue was opened as "The agents' prompts say what
matters at every step; the rest is read when needed".

Follow-ups handed over: none

| Slice | Issue | Delivers | Blocked by |
|---|---|---|---|
| 1 — The rules for writing an agent's prompt, a length tripwire, and the planners' pass | #20 | the rules, the tripwire, the reached-on-demand test, the planners shortened, the rule of the user's surface | — |
| 2 — The implement prompts say what matters at every step | #24 | the two implement agents passed through the rules | #20 |
| 3 — Every other agent's prompt says what matters at every step | #25 | setup, finish, release and the plan, diagnosis and code reviewers passed through the rules | slice 2 |

### Brief of slice 2 — The implement prompts say what matters at every step

Labels: `kind:feature,target:product`

#### Why this exists

The two implement agents, `sph-implement-task` and `sph-implement-setup-task`, render at
about 530 to 540 lines in every lane. Their review loop, the macro `review_loop()` of
`SPHarness/scripts/agent_templates/_macros.md.j2`, is about 220 lines, and the finish
offer, `finish_offer()`, about 40. Their reference map, in `_base.md.j2`, repeats the
on-demand table of `SPHarness/docs/rules.md`, which they read at the start; the planners'
map was already shortened, with its test in `SPHarness/tests/test_render_agents.py`.
`SPHarness/docs/adversarial-review.md`, "The code-review loop", restates part of the
loop. The rules for writing a prompt are in `SPHarness/docs/agent-templates.md`, "What a
prompt holds"; a tripwire watches every prompt's length.

#### Scope

- Pass `_implement.md.j2`, `review_loop()` and `finish_offer()` through those rules:
  what serves a rare case moves to a page read on demand, named with its case; what is
  said twice goes; what several agents share is one macro. Candidates to weigh: the
  action `done`'s filing of follow-ups, "On the user's request", the finish's `blocked`,
  `question` and `error` statuses, `fix-then-finish`, the options of `Principle:`,
  `Pre-existing:` and `Altitude:` findings.
- Shorten the implement agents' reference map as the planners' was.
- Apply the rule of the user's surface (`SPHarness/docs/rules.md`, "Asking the user")
  in the implement agents: a change of the user's surface that the story did not plan
  is never theirs to make — they stop and ask, as for a principle, with a test that
  says so.
- The finish offer is also rendered in the diagnosis, for a bug left without a fix:
  decide its one home for both.
- A gap of the waiting rule, in the planners (`_planner.md.j2`, "Advisory questions")
  and in `SPHarness/docs/split.md`, "Review": a split whose brief changed since its last
  review only by a line that writes down the user's own answer is a step with one
  sensible answer. The planner files it without asking whether to review it again; a
  test says so.
- Summarise the code-review loop in `adversarial-review.md` where it restates the
  prompt.
- Measure every rendered agent's lines and words in each lane before and after, and
  where each moved passage lives, in the slice's inventory.

#### Done when

- Each moved rule is still reached: a test checks the page holds it and the prompt names
  the page with its case.
- The tests of the rules on the rendered agents are green, and the tripwire holds.
- The inventory gives the measures and the moves.

### Brief of slice 3 — Every other agent's prompt says what matters at every step

Labels: `kind:feature,target:product`

#### Why this exists

After the planners and the implement agents, every other agent keeps its length. The
phase agents: `sph-setup-task` (about 215 lines), `sph-finish-task` (about 155),
`sph-release` (about 110). The code reviewers: `sph-review-finding-verifier` (about 330),
`sph-review-fit-auditor` (about 250), `sph-review-correctness-hunter` (about 215),
`sph-review-acceptance-auditor`, `sph-review-regression-proof`,
`sph-review-edge-case-hunter` (about 100 to 110). The plan and diagnosis reviewers:
`sph-plan-dev-proxy`, `sph-plan-concrete-planner`, `sph-plan-slice-auditor`,
`sph-plan-scope-guardian`, `sph-plan-delta-auditor`, `sph-diag-fix-minimalist`,
`sph-diag-root-cause-skeptic` (about 90 to 125). Setup, finish and release still render
a full reference map that repeats the on-demand table of `SPHarness/docs/rules.md`. The
rules for writing a prompt are in `SPHarness/docs/agent-templates.md`, "What a prompt
holds".

#### Scope

- Pass each of those templates through the rules, the largest first.
- Decide the reference map of setup, finish and release, which do not read `rules.md`
  at the start.
- Measure every rendered agent's lines and words before and after, and where each
  moved passage lives, in the slice's inventory.

#### Done when

- Each moved rule is still reached: a test checks the page holds it and the prompt names
  the page with its case.
- The tests of the rules on the rendered agents are green, and the tripwire holds.
- The inventory gives the measures and the moves.
