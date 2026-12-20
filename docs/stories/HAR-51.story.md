# HAR-51 — A task that proves too large becomes an epic

## Problem

When a task proves too large during its plan, it is split today. The slices copy the
decisions they share into each brief, they form one chain, and nothing leads them together.
Since epics exist (#49, #50), there are two ways to cut a large task. The split also brings its
own machinery: a 756-line script, a section of the story kept until the end of the plan and
filed then, the review of that section, and a split during the implementation.

## Goal

When a task proves too large during its plan, the question becomes "make it an epic?", with
the proposed tasks. On the user's yes, the epic is created at once, with the why and the
decisions already taken. The task keeps its number, branch and worktree, and becomes one of
the epic's tasks, cut down to its part; its plan goes on. A task started by hand opens a session
on the main checkout that leads the epic. A task led by an orchestrator reports to it instead.
The split goes, with its script, its page and its tests.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | A task too large for one pull request becomes an epic, or adds tasks to its epic. There is no other way to cut it: the split, its script, its page, its tests and the split during the implementation all go (epic #47, decision 1: "today's split question becomes 'make it an epic?'") | One way to cut a large task. The epic holds the shared decisions once, and one session leads its tasks | Keeping both ways |
| D2 | A task that already belongs to an epic adds its new tasks to that same epic. There is no epic inside an epic. A task belongs to an epic when its parent is one, or when one of the issues above it is — a follow-up of a task of an epic, or a follow-up of such a follow-up: the plan walks up its parents until an epic or the top. It then moves under that epic, leaving the task it came from (the user, at intake; after round 1: "a task found on the way joins the epic of the task it came from when there is one"; and at review round 1 of the code: walk up the whole chain of parents, not one level) | Epic #47 describes one flat list of tasks, and `context.py` and `epic_state.py` read one level only | A sub-epic: two levels to lead and to read |
| D3 | The epic is created right after the user's yes, during the plan. A fresh reviewer checks the proposed cut before the question is asked. The story is then cut down to the task's part, and the other tasks may start while this plan goes on (the user, at intake) | The epic's issue holds the other tasks' briefs from the start, and nothing waits for the end of this plan | Filing at FINALIZE, as the split does: a story section to keep and review until then, and the other tasks wait for the whole plan |
| D4 | The implementation no longer cuts a story. Wider work found there becomes discoveries, offered as follow-ups, as it already does once the PR is open (the user, at intake) | Epic #47, decision 1 names only the plan. Removing code that is already written was the hardest part of the split | An implementation that can also offer "make it an epic?" |
| D5 | For a task started by hand, the user finishes the plan as now, on cards. The plan then reports to the session that leads the epic instead of starting the implementation, and that session leads the rest of the task, as it leads the epic's other tasks (the user, at intake) | One session leads every task of the epic, and the user is not interrupted in the middle of the plan they are answering | The user keeps the whole task by hand; the epic's session takes over the plan at once |
| D6 | The leading session is started the way the phases are: `claude --bg`, with Remote Control on, in the main checkout, its prompt `/sph-epic <E>`, through a new script, `epic_session.py` (planner's call; shown to the user at intake, not reopened) | Already proven by every hand-off. It shows at the top level of the sidebar and on the phone, and works after a yes given on a card | The desktop app's session tool used in the trial: the app refused it until the user typed a request, and the session showed nested under the plan's |
| D7 | `sph-plan-slice-auditor` becomes `sph-plan-cut-auditor`. Its job stays the same: whether a task is too large, and whether an epic's cut is right (planner's call; shown to the user at intake, not reopened) | "No trace of the old split" (the issue, "Done when") | Keeping the old name |
| D8 | The cut auditor runs once, alone, before the "make it an epic?" question, and when the user asks whether the task is too large. It is no longer part of the review rounds (planner's call) | Without a `Split` section in the story, a round has no cut left to audit. The epic's cut is checked before anything is created (D3) | Keeping it in each round, where it would audit nothing |
| D9 | The plan does the GitHub side itself, step by step, with the small scripts that exist, as the orchestrator already creates an epic (`SPHarness/docs/epics.md`, "Create one"). `issue_links.py` gains three subcommands: listing the issues that wait for the task, moving the task under the epic, and retitling the task with a marker line (planner's call) | The steps of "Create one" are reused as they are. No second 750-line filing script, with its own adoption and re-run rules. "After an interruption" already says how to go on without filing twice | A `make_epic.py` that files everything from a description, as `split_task.py` did |
| D10 | Each issue that waited for the task, the epic's own tasks included, waits for the task of the epic that it really needs. The plan proposes which one in the question, and the user may change it (the issue, "Scope") | "The issues that waited for it wait for the right task of the epic" | Always the last task, as the split did |
| D11 | When the task is a follow-up of a task that is in no epic, the new epic stands alone at the top level, like every other epic, and the task moves under it. The epic's body says in one line where it came from: "Born as a follow-up of #A." The task it came from, and anything above it, is neither moved nor added to the epic, and none of their links is cut (the user, after round 1: "otherwise the epic it becomes stands alone and says where it came from") | GitHub gives an issue one parent only, and the epic's tasks must be its sub-issues. Epics stay where every tool expects them, and the origin is kept in words | The epic under the earlier task; the earlier task, or the top of its chain, joining the epic |
| D12 | For a task started by hand, before starting the leading session, the plan writes in the epic's `answers.md`, under "How the user wants the epic led", that the user leads this task's plan and that its implementation is the epic's session's. When the base refuses the direct push, the plan follows "A document that waits" (`epics.md`) and starts the session only once the document is merged; until then FINALIZE tries again. When the document still waits at FINALIZE, the plan asks once more for its merge, then starts the session anyway: the plan is over, so the session can no longer take it as its own, and it settles the waiting document itself (planner's call; the FINALIZE case: the user, at review round 1 of the code) | The leading session learns it from the documents, where `/sph-epic` already looks ("Take an epic over", step 1), and nothing has to be passed in its prompt. A session started before the merge would not see the line, and would treat the plan as its own | A note added to the `/sph-epic` prompt, which the command would no longer read as a number |
| D18 | When the task joins an epic that exists and was started by hand, the "make it an epic?" question offers three yes answers: "and open a session to lead the epic", "a session already leads it" (the plan tells the user to let it know, and starts nothing), "I lead this epic by hand" (no session, no `answers.md` line, and the plan ends as today, starting its implementation itself). The story's row of step 5 records the answer (the user, after round 1) | No second leader, and an epic that the user leads by hand stays so | Always opening a session, which would notice another leader only at its start, and turn an epic led by hand into a led one |
| D13 | A session that received an orchestrator's address (`led-phase.md`) never starts a session: it creates the tasks, then tells its orchestrator in its next message, which leads them. This holds when the user took the phase or the whole task over: its FINALIZE then follows `led-phase.md`, "The end" (epic #47, decision 1; the issue, "Done when") | No second orchestrator | — |
| D14 | A bug never becomes an epic. Its wider work stays one Iceberg issue, which its own planner may make an epic. The pages and prompts that say "a bug never splits" say this instead (planner's call) | A bug is a minimal fix, as today | — |
| D15 | This task stays one task (planner's call). The perimeters considered were the epic path in the plan, and the removal of the split | Neither ships well alone: removing the split first leaves no way to cut a large task, and adding the epic path first leaves two. The removal is mostly deleted code, quick to review | Two tasks of #47 |
| D16 | The plan knows that it made its task part of an epic from its story, not from its memory: the `Decisions` row that records the epic (Design, step 5). A plan resumed in a new session reads it there (planner's call) | A plan may be resumed in another session, which would otherwise start the implementation itself | The memory of the session |
| D19 | An epic found closed, by the walk up the parents of D2, is over: the task does not join it, and becomes a new epic at the top level, whose body says where it came from: "Born as a follow-up of #A, from the closed epic #C." A new task may also come after an open task of the epic that it joins, and the cut auditor is given those tasks (the user, at review round 1 of the code) | Closing an epic is the user's decision, and a new epic keeps it. A new task that needs an existing task of the epic must wait for it | Reopening the closed epic; asking each time |
| D17 | `retitle_and_mark` loses its `replaces` argument, whose only caller was the split (planner's call) | A line that no real use reaches is deleted rather than kept untested | Keeping it untested |

## Contracts

### New

- `python SPHarness/scripts/issue_links.py dependents --issue N` — read-only. It prints
  `{"issue": N, "dependents": [{"number", "title"}]}`: the open issues blocked by `N`, its own
  sub-issues and the epic's tasks included. Exit 0; 2 when GitHub cannot be read
  (`{"error", "detail"}`).
- `python SPHarness/scripts/issue_links.py add --issue N --parent P --replace-parent` — makes `N`
  a sub-issue of `P` even when it already has another parent, which it then leaves (GitHub's
  `replace_parent`). Without the flag, `add` is unchanged. Output and exit codes as `add`.
- `python SPHarness/scripts/issue_links.py retitle --issue N --title T --mark L` — reads the
  title and body of `N` (`read_links`), then sets the title and puts the line `L` first in the
  body, through `retitle_and_mark`. It prints `{"issue": N, "retitled", "marked", "status",
  "detail"}`. Exit 0 when `status` is `unchanged` or `updated`; 1 when it is `failed`; 2 on bad
  arguments or when the issue cannot be read.
- `python SPHarness/scripts/epic_session.py --issue E --title T` — starts, in the main checkout of
  the tree that runs it, `claude --bg -n "<name>" --remote-control "<name>" "/sph-epic <E>"`,
  where `<name>` is `<prefix>_<E> epic <short name>` (`task_names.session_name`), the short name
  being the first three words of `T`, as for a phase. It records the session nowhere. It prints
  `{"session", "name", "launch_error", "message"}`; `message` is the text to show as it is.
  - started: `session` is the short id, `launch_error` is `null`;
  - a session of that name is already listed by `claude agents --json`: it starts nothing,
    `session` is that session's id, `launch_error` is `null`, and `message` says it runs;
  - the listing cannot be read: it starts nothing, `session` is `null`, `launch_error` says why,
    and `message` holds the line to start it by hand;
  - the launch failed: `session` is `null`, `launch_error` says why, and `message` holds the
    line to start it by hand.

  Exit 0 in all these cases; 2 on bad arguments or settings that cannot give the prefix.
- The section "A task that proves too large" of `SPHarness/docs/epics.md`, which the planner
  follows.

### Changed

- The agent `sph-plan-slice-auditor` is now `sph-plan-cut-auditor`: its template, its row in
  `models.py` (`deep`), and its place in `render_agents.py`'s sub-agents. The render removes the
  old rendered file, as it removes any stale agent.
- The rendered task fact `(the title can change after a split)` becomes
  `(the title can change when the task becomes an epic)`.
- `.claude/settings.json`, the harness's part (`SPHarness/install/claude-settings.json`): the
  two `split_task.py` rules go, and the two rules of `epic_session.py` come.
  `sync_project.py` removes the old ones from the projects by itself.
- `issue_links.retitle_and_mark` loses its `replaces` keyword (D17).

### Removed

- `SPHarness/scripts/split_task.py` and its CLI, `SPHarness/tests/test_split_task.py`,
  `SPHarness/docs/split.md`, `task_names.slice_opening`, and the `Split` section of a story.

## Design

### Who is led

A plan session is **led** once it has received an orchestrator's address (`led-phase.md`), even
when the user then took the phase or the whole task over. Every other plan was **started by
hand**. The two cases differ in step 6 and at FINALIZE only.

### The plan, when the task proves too large

The planner's "Size" paragraph keeps its criterion, moved from `split.md` to `epics.md`: at
least two perimeters that each ship alone, **and** one signal (too large to review as one PR,
a part that carries its own risk, later parts that would be planned better once the first has
landed). A whole that only works together is not cut. The task keeps the part that stays in its
own target. "Keep as one task" is a `Decisions` row that lists the perimeters considered, and
the question comes back only for a perimeter outside that list.

When the criterion holds, the planner follows `epics.md`, "A task that proves too large":

1. **Write the cut**: the task's own part (its new title, what it delivers alone), then each
   other task in order, with its title, its lane, what it comes after (the task, another new
   task, an open task of the epic that it joins (D19), or nothing), and a body understood without this task (`## Why this exists`,
   `## Scope`, `## Done when`). For a new epic, also its title, the goal (the issue's why) and
   the decisions that the tasks share. Also the hand-over: `issue_links.py dependents` lists the
   open issues that wait for the task; for each one, the task of the epic that it needs.
2. **Have it checked**: `sph-plan-cut-auditor`, alone, as **Running reviewers.** says, its
   prompt saying that it audits the cut of a task that becomes an epic. Correct the cut. A
   finding that is a real choice goes into the question.
3. **Ask once** (decision format): "make it an epic as proposed" (recommended), "keep as one
   task", "adjust the cut". The question shows the cut and the hand-over. It also says what the
   yes starts: for a task started by hand, a session on the main checkout that leads the epic,
   starts its other tasks as they become ready, and leads this task after its plan; for a led
   task, its orchestrator leads them. For a task started by hand that joins an epic that exists,
   the yes is three answers (D18).
4. **On the yes, create it**, in this order. A step already done is never done twice (read the
   epic's issue and its sub-issues first, as "After an interruption" says). The row of step 5,
   with the cut and the hand-over, is written in the story first, and the epic's number added to
   it as soon as the epic is filed: until the task moves under the epic, nothing else names it
   for a session that resumes the plan. Then:
   - the epic, unless the task belongs to one (D2): `create_issue.py … --labels scale:epic`,
     at the top level;
   - the task under the epic: `issue_links.py add --issue N --parent E`, with
     `--replace-parent` when it had another parent;
   - each other task, in order: `create_issue.py … --parent E --blocked-by …`;
   - for a new epic, its documents (`epic_docs.py open` / `push`): `README.md`, with what was
     ruled out and why during the plan, and `answers.md`. For a task started by hand,
     `answers.md` also records D12, in a new epic, and in a joined one unless the user leads it
     by hand (D18). On `pull-request`, "A document that waits" (D12);
   - the epic's body: for a new epic, the goal, the decisions, the list of the tasks and the link
     to the documents, and for one made from a follow-up the line "Born as a follow-up of #A."
     (D11); for a joined epic, the new lines added to its list of tasks, and the lines
     of the tasks that the hand-over moved rewritten;
   - the hand-over: `issue_links.py add --issue D --blocked-by T`, then
     `remove --issue D --blocked-by N`, for each issue that now waits for another task `T`;
   - the task: `issue_links.py retitle --issue N --title "<its part>" --mark "> Cut down to its
     part: the rest is in the epic #E."`. Then run `context.py` again and use its `title` from
     there on.
5. **The story**: cut down to the task's part. A `Decisions` row records the epic (its number,
   the tasks created, the hand-over, and for a joined epic the answer of D18), and the rows that rest on the epic say in full what they
   decide, as for any task of an epic.
6. **Who leads**: a task started by hand runs `epic_session.py --issue E --title "<the epic's
   title>"`, once its `answers.md` line is on the base, and shows its `message`; in a joined epic,
   only on the answer "open a session to lead the epic" (D18). A led task
   starts nothing, and its next message to the orchestrator names the epic and the new tasks
   (D13).

The plan then goes on with the narrowed story.

### FINALIZE of a plan that made its task part of an epic

The plan knows it from its story (D16). Started by hand, in a joined epic that the user leads
by hand (D18), it ends as today. Otherwise, started by hand:

- when the document of `answers.md` still waits, it asks once more for its merge, then goes on
  whatever the answer (D12);
- unless the user said that a session already leads the epic (D18), it runs `epic_session.py`
  again: idempotent by name, it starts the session only when none runs
  (closed since, a restart of the Mac, or never started because its document waited), and its
  `message` is shown. A non-null `launch_error` is handled as the hand-off's;
- it hands off **without** `--launch`, and tells the user that the session leading the epic
  starts the implementation;
- its last message is its report in the form of `led-phase.md` (`[phase: report]`), sent to the
  epic's session when that session sent its address meanwhile (a phase already at work with the
  user runs `lead --to user`, `led-phase.md`). Without an address, the report stays the last
  message of the session, where the epic's session reads it ("The round", step 4).

A led plan ends as `led-phase.md`, "The end", says.

### The session that leads the epic

`/sph-epic <E>` starts at "Take an epic over". `lead-epic.md` gains, in its step 4: a running
task whose phase `answers.md` says the user leads gets the orchestrator's address alone, and
nothing more until its report; the orchestrator then leads it from its next phase. In "The
round", a plan may have added tasks to the epic: the epic is read again, which `epic_state.py`
already does.

### What goes

- `split_task.py`, `test_split_task.py`, `split.md`, `task_names.slice_opening` and its tests,
  the two settings rules, `harness_select.py`'s row for `split.md`.
- In the templates: `can_split`, the `Split` heading, the slice auditor in the roster, the
  filing at FINALIZE, the fourth in-place correction (a brief), the split item of the advisory
  questions, "the split filed" among FINALIZE's own edits, the implement agents' **Split.**
  paragraph, the comment of `_macros.md.j2` that names `split.md`, and "a bug never splits"
  (`_macros.md.j2`, `sph-diagnose-task.md.j2`, `sph-create-plan.md.j2`), which becomes "a bug
  never becomes an epic" (D14).
- In the pages: `rules.md` (its table, and "Issues from a task"), `phase-protocols.md`,
  `adversarial-review.md`, `issue-links.md`, `settings.md`, `lanes/bug-product.md`,
  `epics.md` ("A slice of an earlier task"), `lead-epic.md` (the auditor's name).
- `issue_links.py`'s docstring: `remove` serves the hand-over, no longer "the cleanup of a
  split".
- In the tests: every name, string and assertion of the split and of slices.
  `retitle_and_mark` and `filed_already` stay, now used by `retitle` and by the follow-ups.

## Acceptance criteria

- **AC-1** — No trace of the split is left in the harness: `split_task.py`,
  `test_split_task.py`, `split.md` and `slice_opening` no longer exist, and the tracked files of
  `SPHarness/` hold none of `split_task`, `split.md`, `slice`, `## Split`.
  Verified by: the command `git grep -niE "split_task|split\.md|slice|## Split" -- SPHarness/; test $? -eq 1`.
- **AC-2** — `issue_links.py dependents --issue N` prints the open issues blocked by `N`, and
  leaves out closed ones; exit 2 when GitHub cannot be read.
  Verified by: tests in `SPHarness/tests/test_issue_links.py`.
- **AC-3** — `issue_links.py add --parent P --replace-parent` moves an issue that has another
  parent; without the flag, `add` behaves as before.
  Verified by: tests in `SPHarness/tests/test_issue_links.py`.
- **AC-4** — `issue_links.py retitle` retitles and marks, prints the contract's JSON, and exits
  0 on `updated` and `unchanged`, 1 on `failed` (a body edited meanwhile), 2 on an issue that
  cannot be read.
  Verified by: tests in `SPHarness/tests/test_issue_links.py`.
- **AC-5** — `epic_session.py` starts the contract's command in the main checkout, even when run
  from a worktree, with the session name built by `task_names`. Each of the contract's four cases
  gives its `session`, `launch_error` and `message`. Settings that cannot give the prefix stop it
  before anything runs.
  Verified by: tests in a new `SPHarness/tests/test_epic_session.py`, with a fake `claude`; and
  `SPHarness/tests/test_project_prefix.py`
  (`test_every_script_stops_before_its_first_side_effect[epic_session.py]`, `epic_session.py`
  taking the place of `split_task.py` in its lists).
- **AC-6** — The settings allow `epic_session.py` from any directory, and no longer
  `split_task.py`.
  Verified by: `SPHarness/tests/agents/test_claude_settings.py`
  (`test_settings_allow_every_script_a_rendered_agent_runs`, and the parametrized
  `test_settings_allow_the_script_from_any_directory` with `epic_session.py` added).
- **AC-7** — The render produces `sph-plan-cut-auditor` (model class `deep`), and no
  `sph-plan-slice-auditor`. The cut auditor's prompt audits a task that becomes an epic, and the
  cut of an epic.
  Verified by: `SPHarness/tests/test_models.py`, `SPHarness/tests/agents/test_agent_tools.py`,
  `SPHarness/tests/agents/test_finding_rule.py`, `SPHarness/tests/agents/test_prompts_match_code.py`.
- **AC-8** — The rendered planner of a feature:
  - sends a task that may be too large to `epics.md`, "A task that proves too large";
  - names neither `split.md` nor a `Split` heading;
  - its review roster no longer holds the cut auditor;
  - its intro lets it write the epic's documents, through `epic_docs.py`, when its task becomes
    part of an epic;
  - its FINALIZE says that a plan started by hand whose story records that it made its task part
    of an epic runs `epic_session.py` again and hands off without `--launch`.

  A bug's planner and the diagnosis keep the Iceberg issue, and say that a bug never becomes an
  epic.
  Verified by: tests in `SPHarness/tests/agents/test_planner_variants.py`.
- **AC-9** — The rendered implement agents hold no **Split.** paragraph, and still say that
  wider work becomes discoveries.
  Verified by: a test in `SPHarness/tests/agents/test_prompts_match_code.py`.
- **AC-10** — The rendered task fact reads `(the title can change when the task becomes an epic)`.
  Verified by: `SPHarness/tests/test_render_agents.py`.
- **AC-11** — `epics.md`, "A task that proves too large", states:
  - who is led and who was started by hand;
  - the criterion, and "keep as one task";
  - the cut, and its check by the cut auditor, run as **Running reviewers.** says, before the
    question;
  - what the question shows: the cut, the hand-over, what the yes starts;
  - when a task belongs to an epic: its parent is one, or one of the issues above it is, found by
    walking up its parents; and an epic found closed, which the task does not join (D19);
  - the steps of the creation, in the order of the Design, for a new epic and for a joined one:
    the task moved under the epic, the line "Born as a follow-up of #A." of a new epic made from
    a follow-up (with the closed epic it came from, D19), and the list lines rewritten in a
    joined epic;
  - the three yes answers for a task started by hand that joins an epic that exists, and what
    each does then, at FINALIZE included;
  - the hand-over to the right task;
  - the retitle and its marker line;
  - the story cut down, with its `Decisions` row;
  - `answers.md` for a task started by hand, and the case of a document that waits;
  - `epic_session.py` for a task started by hand, and the message with no session for a led task;
  - the FINALIZE of the Design;
  - that a bug never becomes an epic.

  Its "A task of an epic" no longer mentions slices.
  Verified by: named manual check "epics.md read against AC-11", by the acceptance auditor; and
  `SPHarness/tests/agents/test_reviewers_run_by_script.py`, its test of the split pointed at
  `epics.md`, which `harness_select.py` then lists as one of that page's readers.
- **AC-12** — `lead-epic.md` states that a task whose phase `answers.md` says the user leads
  gets the orchestrator's address alone, and is led from its report on; that a plan may add
  tasks to the epic; and names `sph-plan-cut-auditor`.
  Verified by: named manual check "lead-epic.md read against AC-12"; and
  `SPHarness/tests/docs/test_on_demand_docs.py`, its `LEAD_RULES` naming `sph-plan-cut-auditor`.
- **AC-13** — `rules.md` (its table, and "Issues from a task"), `phase-protocols.md`,
  `adversarial-review.md`, `issue-links.md`, `settings.md` and `lanes/bug-product.md` describe
  the epic path, and none of them the split. Every link of the harness's pages still resolves.
  Verified by: named manual check "pages read against AC-13"; and
  `SPHarness/tests/docs/test_doc_links_resolve.py`.
- **AC-14** — A session started by `epic_session.py` from a task's worktree shows in the desktop
  app's sidebar and on the phone, at the top level, and runs `/sph-epic <E>` as "Take an epic
  over".
  Verified by: named manual check "the epic's session opens", by the implementer, on an epic
  that the user names or allows to create for the check, then closed.

## Task breakdown

1. **issue_links.py**: the three subcommands (`dependents`, `--replace-parent`, `retitle`),
   `retitle_and_mark` without `replaces`, the docstring, and their tests (AC-2, AC-3, AC-4).
2. **epic_session.py** and its tests; `test_project_prefix.py`; the settings rules (AC-5, AC-6).
3. **The cut auditor**: rename the template and its registrations; rewrite its prompt for the
   two cases (AC-7).
4. **Templates**: `sph-create-plan.md.j2` (its intro and `description`, "Size", the roster,
   FINALIZE), `_planner.md.j2` (`can_split` and its branches; the FINALIZE rule, in prose next
   to the hand-off macro's call, the command not written twice), `_implement.md.j2`,
   `_macros.md.j2`, `sph-diagnose-task.md.j2`, `_base.md.j2`'s task fact, and their tests (AC-8,
   AC-9, AC-10).
5. **Pages**: `epics.md`'s new section, `lead-epic.md`, and the other pages; the tests that read
   them, `test_reviewers_run_by_script.py`, `test_on_demand_docs.py` (its `split.md` entry and
   test go, its `LEAD_RULES` renamed), and `harness_select.py`'s readers (AC-11, AC-12, AC-13).
6. **Removal**: `split_task.py`, `test_split_task.py`, `split.md`, `slice_opening`,
   `harness_select.py`'s row, the slice strings in the tests (AC-1).
7. **The manual check** of the epic's session (AC-14).

   Done: on the throwaway epic #69, which the user allowed (orchestrator's relay of the user's answer),
   `epic_session.py` run from this worktree started "HAR_69 epic trial: the session" in the main
   checkout; it ran `/sph-epic 69` as "Take an epic over" and started nothing. The user saw it at the
   top level of the sidebar and on the phone. The session was then removed, and #69 closed as not
   planned.

## Risks

- `claude --bg` with a slash command as its prompt is not proven: the trial used the app's
  session tool. AC-14 checks it before the merge. Should it fail, the fallback is the prompt
  "Read `SPHarness/install/commands/sph-epic.md` and apply it, with `<E>`", which is the user's
  decision then.
- The creation is several steps on GitHub, each irreversible. An interruption leaves part of it
  done: "After an interruption" (read the epic and its sub-issues first, file nothing twice)
  covers it, as for an epic created by the orchestrator.

## Notes for the implementer

- `scripts/` (the factory) has no reference to the split: nothing to change there.
- `.claude/settings.json` of this repository is written by `sync_project.py`: run it after
  changing the original.
- `epic_session.py` reuses the launcher: `launch_session`, `open_sessions`, `manual_command`,
  `_launch_message` and its `_BY_HAND` / `_MAY_HAVE_STARTED` lines, `check_cli_floor` in
  `launchers/claude.py`, and the three-words rule of `sessions.resolve_short_name`. Only its argv
  (no `--agent`, the prompt `/sph-epic <E>`) and its `cwd`, the main checkout, are new.
