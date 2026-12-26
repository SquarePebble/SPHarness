# The method's rules

The rules every phase of the pipeline follows. The project's part of
each rule, under the same heading, is in `docs/project/rules.md`.
Everything else is read on demand:

| Read | When |
|---|---|
| [overview.md](overview.md) | you need the shape of the pipeline: phases, lanes, who talks to the user |
| [phase-protocols.md](phase-protocols.md) | you need another phase's contract (inputs, outputs, hand-off) |
| [lanes/bug-product.md](lanes/bug-product.md) | the task's lane is `bug-product` |
| [lane-model.md](lane-model.md) | you must decide or question a task's `kind` or `target` |
| [adversarial-review.md](adversarial-review.md) | you run reviewers or the code-review loop |
| [quality-gate.md](quality-gate.md) | a gate run fails in a way its output does not explain, or you change the gate or CI; the project's gate has its own page, `docs/project/quality-gate.md`, when the project has one: `docs/project/rules.md` "The quality gate" links it |
| [planner-issues.md](planner-issues.md) | a planning session files or closes an issue, or finalizes a story no review has read |
| [implement-cases.md](implement-cases.md) | an implement session offers follow-ups, changes a finding already decided, stops the review on the user's word, or a finish answers `blocked` or `question` |
| [issue-links.md](issue-links.md) | you file an issue from a task, record a discovery, read what blocks an issue, or a setup stops on a blocker |
| [explaining.md](explaining.md) | the user's free answer to a question is a doubt |
| [epics.md](epics.md) | an idea is too large for one task, a task may hold several releases, an epic's documents change, or a task's parent is an epic (`context.py` gives its `epic`) |
| [lead-epic.md](lead-epic.md) | you received `/sph-epic`: you lead an epic |
| [agent-templates.md](agent-templates.md) | you change an agent, its model or the renderer |
| [led-phase.md](led-phase.md) | a message holds a line of the orchestrator, `[orchestrator]` or `[orchestrator: ask the user]`; or you lead the phases of a task from another session |
| [harness.md](harness.md) | you hand off to the next phase, or a session started as the wrong agent |
| [settings.md](settings.md) | you change the project's paths, where the task worktrees go, the prefix of the task names or the base branch of the tasks, or add a project setting (`.sph/settings.json`) |
| [install.md](install.md) | you put the harness in a project or move it to another version, set up a new machine, or change a file that the harness writes in a project; or the user asks how to run the reviewers or the phases on API credits ("how do I enable the API mode here?"): [install.md](install.md), "The reviewers on API credits", for the key, then [led-phase.md](led-phase.md), "API mode and quota mode", for the mode |
| [project-scripts.md](project-scripts.md) | you write or change what the project gives the harness, its bricks in `scripts/project/`: its checks and tests, its part of a worktree's setup, of a merge and of a release |

## Sources of truth

- `AGENTS.md`, `docs/` and `SPHarness/docs/` are the only durable
  context. Never write
  Claude Code auto-memory for this project: it lives on one machine and
  nobody reviews it.
- `AGENTS.md`, at the root, is the one entry file, for every tool: what
  the project is in a few lines, and the way to
  [method.md](method.md). Claude Code reads `CLAUDE.md`, not
  `AGENTS.md`: that file holds the line `@AGENTS.md`. One line is enough.
  What else it holds is the project's: only what is specific to Claude
  Code belongs there, and the instructions for every tool in `AGENTS.md`.
- **What goes where.** What would also be true of another project is the
  harness's, and is said in `SPHarness/docs/`; what is true of this one
  only is the project's: its paths and its prefix in
  `.sph/settings.json`, the rest in its pages. The workflow — the phases,
  the reviews, the common rules — is described in `SPHarness/docs/`
  alone. A page of `docs/project/` completes it: it may make a common
  rule more precise, never change the phases or the reviews. Each thing
  is said once, at its place; another page links to it.
- The docs of a project have fixed places, the same in every project:
  `docs/product/` says what the product is and how it works,
  `docs/project/` says how work is done here, `docs/stories/` holds the
  tasks' stories, `docs/epics/` the documents of the epics
  ([epics.md](epics.md)). `SPHarness/scripts/targets.py` is the one script that
  holds the pages the harness names:

  | Page | | Holds |
  |---|---|---|
  | `docs/project/context.md` | required | what the project is, and its code rules |
  | `docs/project/rules.md` | required | the project's part of the method's rules |
  | `docs/product/principles.md` | required | the principles of the project: the few decisions that every task respects |
  | `docs/project/quality-gate.md` | optional | the project's gate |
  | `docs/product/index.md` | optional | the docs of the product's code, by source file |
  | `docs/product/architecture.md` | optional | the architectural decisions |

  A missing required page stops the render of the agents, and so the
  setup of a task, with an error that names it. A missing optional page
  is never named to an agent. The project organizes the rest of the two
  directories as it wants.
- The principles are the numbered list of `docs/product/principles.md`,
  each opening with its title in bold. Going against one is the user's
  decision, never an agent's: an agent that sees it stops and asks, in a
  question that names the principle. The user's yes is one line in a row
  of the story's `Decisions`, `Principle accepted: <the principle's
  title>`; a breach that a reviewer of the code found is recorded in the
  review ledger instead. Nothing else allows a breach, a decision or a
  contract of the story included. Removing, weakening or reordering a
  principle is a breach of it, which a row with its old title covers;
  adding one is not. One reviewer answers
  for the principles in each review, and the others do not report on
  them ([adversarial-review.md](adversarial-review.md), "The
  principles"). A decision on how the product works goes to that page
  only when every task must respect it, else to the page under
  `docs/product/` that describes its subject.
- A task is GitHub issue `#<N>`, branch `<prefix>_<N>`, worktree
  `<prefix>_<N>/` in the worktrees directory of the project settings —
  `<repo>-worktrees/` by default
  ([settings.md](settings.md)). Its story is
  `docs/stories/<prefix>-<N>.story.md`; the record of its plan's review is
  `docs/stories/<prefix>-<N>.plan-review.md`, written only by
  `SPHarness/scripts/plan_review.py`; its review ledger is
  `docs/stories/<prefix>-<N>.review_ledger.json`, written only by
  `SPHarness/scripts/review_ledger.py`.
- Every task name — branch, worktree directory, session name, story,
  ledger and plan-review paths, commit subject — is built by
  `SPHarness/scripts/task_names.py` from the project's prefix, the setting
  `project_prefix` of `.sph/settings.json`
  ([settings.md](settings.md)). No other script, no
  agent template and no shell script writes the prefix: they take their
  names from that module, or from the render variables
  ([agent-templates.md](agent-templates.md)). The gate enforces it twice.
  The prefix written in any file of the harness — code, strings,
  docstrings and comments alike — is a trace of the project (below). A
  script that reads a `.prefix` attribute fails
  `SPHarness/tests/test_task_names.py`: only `task_names.py`, which builds the
  names, and `render_agents.py`, which hands the prefix to the templates,
  may, and any script may read `sys.prefix`.

  `SPHarness/tests/test_render_agents.py` renders the agents with another
  prefix and checks them with no exception, which proves that the
  renderer uses the names it is given. (The prefix in lower case is no
  trace: the match is case-sensitive.)
- No script under `SPHarness/scripts/` (but `project_settings.py`, its one
  home), no agent template and not `SPHarness/scripts/worktree-setup.sh` names the
  base branch:
  `main` and `master` are the constants `DEFAULT_BASE_BRANCH` and
  `ALWAYS_PROTECTED` of `project_settings.py`. A task's base is its
  issue's `base:<branch>` label, else the setting `base_branch`
  ([settings.md](settings.md)), read through
  `SPHarness/scripts/task_base.py` or the render variables `base_branch` and
  `base_ref`. The gate enforces it on every line, comments included
  (`SPHarness/tests/test_base_branch_guard.py`): no `origin/main`, no quoted
  `"main"`, no range `main..` or `...main`, no `origin main`, and in the
  shell script and the templates no line that holds `git` or `gh` and
  the word `main` ("the main checkout" stays allowed). A quoted key,
  `{"main": …}` or `places["main"]`, is no base and passes.
- No pipeline file holds a trace of the project: a term of the setting
  `project_terms` or the prefix, in the five parts that
  `SPHarness/scripts/project_traces.py` reads
  ([quality-gate.md](quality-gate.md), "The project's traces"). Any trace
  fails the gate. The project's pages, all of `docs/project/`, are the
  project's, outside those parts. The rule is the method's; only the word
  list is the project's.
- How such a file writes about a task name, from now on (no existing
  message changes): a docstring, a comment, a message or a `--help`
  text that describes the shape of a task name writes the placeholder
  `<prefix>` — `<prefix>_<N>`, `<prefix>-<N>`, and in an example
  `<prefix>_17`; a message that shows a real task's name builds it
  through `task_names.py`. Prose that names the pipeline names it without
  the prefix ("the pipeline's scripts").
- **A file of the harness says why, never a number.** It cites no task,
  and no finding, decision or criterion of one, its own future tasks
  included: the harness is read in projects that never had them. A
  comment, a docstring or a page gives the reason in words; the number is
  in the commit and the story. `SPHarness/tests/test_no_past_task.py` fails on
  a citation ([quality-gate.md](quality-gate.md), "No past task"). The rule
  holds for the harness's files: a project's own files follow the
  project's rules.
- **A page of the harness links to pages of the harness only.** It names a
  page of the project by its path, as code: `docs/project/rules.md`. The
  harness is also a repository of its own, where a link out of `SPHarness/`
  leads nowhere. `SPHarness/tests/docs/test_doc_links_resolve.py` reads every
  page with the harness alone, and fails on such a link.
- The task's fixed facts (issue, branch, worktree, story path, lane) are
  printed into your prompt. What changes during the task (PR number,
  story existence, issue links) comes from `python SPHarness/scripts/context.py`.
- Deterministic work is done by the scripts in `SPHarness/scripts/`, which print
  JSON. Run the script and act on its answer; do not redo its work by
  hand. A script's `--help` and docstring are its manual.
- Agent files in `.claude/agents/` are rendered from
  `SPHarness/scripts/agent_templates/`. Edit the template, never the rendered
  file.
- The slash commands, the harness's workflow and the harness's part of
  `.claude/settings.json` and `.gitignore` are written by
  `python SPHarness/scripts/sync_project.py` from `SPHarness/install/`.
  Change the original, then run it; never the copy
  ([install.md](install.md)).

## Lanes

Every task is in one of four lanes, {bug, feature} × {product, factory},
declared by exactly one `kind:*` and one `target:*` label on its issue.

- `target:product` is the product: the project's code and the tests and
  docs that guarantee or describe it; it is implemented by
  `implement-task`. `target:factory` is the pipeline itself; it is
  implemented by `implement-setup-task`. The project lists the paths of
  each target in its setting `paths` ([settings.md](settings.md)), which
  the harness completes with its own places — factory, but where the
  setting ships the harness itself ([settings.md](settings.md), "The one exception");
  `SPHarness/scripts/targets.py` applies them.
- The target is declared, never inferred from the files a diff touches.
  An issue with a missing or ambiguous label stops the agent, which asks
  the user to label it.
- `bug-product` is diagnosed before it is fixed
  ([lanes/bug-product.md](lanes/bug-product.md)); the three other lanes
  follow [phase-protocols.md](phase-protocols.md).
- The gate fails on a missing lane declaration. A diff that crosses the
  declared target only warns: purpose, not path, decides the target.

## Tests

- Every change is proven by tests. A bug fix starts with a test that
  reproduces the bug.
- **What deserves a test**: what a user or a project relies on. A
  contract — a script's arguments, its output (the files it writes
  included), its exit codes and what it refuses; a rule that several
  agents share; a failure that once happened. A message is a contract when
  a script or an agent parses it, or when a page tells its reader to act
  on it (a verdict line, a JSON field, a line "the same from every
  caller"); a page that only quotes it as an example does not make it
  one, and the rest of its wording is not.
- **In a prompt or a page**, what deserves a test is what something reads
  back or names: a marker that a script or another agent looks for, a
  command and its options, a path, a heading or a bold label that is
  cited, the label of an option, the names in the frontmatter, a number
  that the code holds too. A rule that agents share is tested by its
  title: the agents concerned hold it. One with no title gets a title
  first.
- **What does not**: the sentences of a rule, in a prompt or a page. They
  are checked by reading, in a story by a named manual check, never by a
  test that copies them, nor by one that says that a former sentence is
  gone ([quality-gate.md](quality-gate.md), "No copied wording"). Nor
  does the wording of a message that is no contract; a
  line, for the sake of a coverage figure; a behaviour that another test
  already proves. A line that no real use reaches is the user's decision
  — delete it, or keep it untested — never a test written only to cover
  it.
- **One test is enough for code that several commands share**, with one
  exception: an action that cannot be undone, such as a release, keeps
  its own refusal tests on the real command. A refusal that it lost would
  let through something that cannot be taken back, while the test of the
  other command stayed green.
- Fix the cause before silencing a check. The project names the
  silencings that need the user's explicit yes.

## The quality gate

The project's gate is the only way to run tests, lint, type checks and
coverage. The project may name one direct way to run a single test, to
debug it.

The gate has three runs, all through the harness's one entry point,
`SPHarness/scripts/verify.py`; no agent, script or workflow of the harness
names the project's gate:

- the quick run, on named tests, while iterating on them
  (`verify.py --quick <paths>`);
- the pre-commit run, before every commit (`verify.py --commit`). Never
  commit on a red run. The lane check, doc drift and the project's
  checks come first, and a failed one stops the run before any test;
- the full run, every check and every test on the whole tree
  (`verify.py --full`), without the lane check and doc drift, which judge a
  change set. Run it only when the user asks.

Before a merge, CI runs the harness's checks on the pull request, the lane
check and doc drift with them, and the project's own workflow runs the
project's checks and tests; the finish waits for all of them. In a project
with no such workflow, only the pre-commit run has checked the project's code.

The harness owns what is common to every project: the order of the
checks, the lane check, doc drift, its own tests and the verdict. The
project gives its checks and its tests in one script,
`scripts/project/verify.sh`, which the harness calls; no file of the
project calls the harness
([project-scripts.md](project-scripts.md)). Everything behind that
script — lint, types, the project's tests and their coverage — is the
project's ([quality-gate.md](quality-gate.md), "The contract").

When a run fails, fix the code or the tests; do not run the full gate
to investigate. After two or three failed attempts on the same failure,
stop and ask the user.

## Doc maintenance

The project's code docs are short docs under `docs/product/`, tied to the
source they describe by a `covers:` frontmatter list. A page there that
does not start with a `---` frontmatter is tied to no source, and the
doc-drift check leaves it alone; a frontmatter that is opened and broken
is an error. The planner decides, for each doc the
plan makes stale: an acceptance criterion to update it, or a story line
`Doc-OK: <doc path> — <why the doc stays true>`. The implementer does
the same for a stale doc the plan did not foresee. The doc-drift check,
in the pre-commit run and in CI, fails a change that leaves one
unsettled. A doc is checked against its `covers:` entries that
`targets.py` classifies as product (the product's code and the tests
that guarantee it), outside the code-docs root (`CODE_DOCS_ROOT` of
`targets.py`). Any other entry that exists only warns. Each entry is the
path of a file of the repository, from its root: one that leads nowhere fails
the check, wherever it points.

A doc belongs to the target that `python SPHarness/scripts/targets.py <path>`
prints in its first column for its repo-relative path: `product` is the
product, anything else counts as the factory. A product task updates a
product doc in its own PR. A durable decision is recorded by a task of
its doc's target: the task that takes it when it has that target, else
a follow-up labelled with that target (`target:product` or
`target:factory`). A `bug-product` task always uses a follow-up: its
fix stays minimal.

## Issues from a task

- File nothing without the user's yes. Every issue filed from a task (a
  follow-up, a discovery, an Iceberg issue) is a sub-issue of that task,
  made with `create_issue.py --parent` or `review_ledger.py followup`.
- Work found during implementation that is outside the story's scope is
  a discovery line in the story, offered as a follow-up at the end of
  the review loop. Format and link rules: [issue-links.md](issue-links.md).
- A bug never becomes an epic: its wider work is one Iceberg issue. A
  feature too large for one PR becomes an epic, or adds tasks to the
  epic it belongs to, on the user's yes: [epics.md](epics.md) ("A task
  that proves too large"). A story is never cut during its
  implementation: what is left becomes discoveries.

## Pull requests

- The PR body is the summary, the `Fixes #` line, the story link when
  the task has a story, and what `SPHarness/scripts/create_pr.py` writes. It is not evidence: no rule,
  prompt or acceptance criterion asks it to show a check, a count, an
  output or a reason. A check is proven by the gate and CI, a reason
  lives in the story or the commit message.
- A proof missing from the PR body is never a review finding.

## Commits

Each phase commits and pushes as its protocol says (the implement phase
commits and opens the PR once the gate is green, without asking).
Outside a phase's protocol, ask the user before committing.

## The reviewers' API key

A person may give the reviewers an API key, which also pays for the phases in API
mode ([led-phase.md](led-phase.md)), through a command that prints
it (the setting `reviewer_api_key_helper`, [settings.md](settings.md)).
**An agent never runs that command, and never reads nor prints the key**,
in any way, nor asks for it in the chat. Claude Code alone runs the
command, when it starts a reviewer or a phase. The harness allows the command nowhere
and denies it to the agents, in the `.claude/settings.local.json` of the
worktree and of the main checkout; that denial stops an accidental read,
not a determined one, so the rule holds for every other way to get the
key.

## Asking the user

The desktop app and the phone show that a session waits for the user
only when it waits on a question. So every phase that talks to the user
ends a turn that still needs the user on a question through the
question tool, its options what the user can do next — in a session
without the tool, numbered questions with lettered options; never on a
menu, a list of words to type back, or a question in plain text. It
does not ask a next step with one sensible answer; ends a turn without
a question only when the phase is over, when the user asked to pause,
while the reviewers that it started run (it goes on when told that they
have ended), or as a sub-agent, which never asks; and ends on an error it cannot get
past, where a rerun is safe once the cause is fixed, with the options
`Try again` and `Stop here` — an error that the phase must not rerun (a
release that failed half-way) ends the phase. A state line that says
where the session stands is information, not a question. One exception:
the notice of the session that leads an epic, which tells the user what
waits for them, is a plain sentence and a push to the phone, never a
card, so that it never blocks that session; the questions themselves are
asked on cards ([lead-epic.md](lead-epic.md), "The ledger"). So is its
warning that its conversation has grown too large, since a card would leave
no place to type `/clear` ("When your conversation grows too large", there).

The rule applies at every turn, so its full text is in the agents, not
here. Its one home is the macro `waiting_rule()` of
`SPHarness/scripts/agent_templates/_macros.md.j2`, rendered in every
phase agent that talks to the user (setup, the planners, the implement
agents, finish, release, the move of the harness) and in no sub-agent. The form of a question —
the question tool, the decision format, a question that stands back
from the code, the offer to explain, the IDs and their links — is the
macro `ask_format()` of the same file, rendered in the planners and in
the implement agents' review loop.

A click on an option runs it, with no second confirmation.

**A led phase.** A planner or an implement agent may be led by another
session, the orchestrator. It then asks that session, in text in a fixed
form, and a question card is refused; a choice that is the user's stays
theirs ([led-phase.md](led-phase.md)). The macro `led_phase()` sends the
agent to that page.

**The user's surface.** A change of the user's own surface with the
project is always the user's decision, never an agent's call: it is
asked before it is made, even when it looks small. The surface has two
parts:

1. a flow or an interface the user goes through: what they are asked,
   when, and how they approve or give something — how a release is
   approved, how a secret is given and whether it is asked each time;
2. where the things the user may touch are kept: a file or a setting
   that the user opens or edits by hand — the project's settings, a
   local file, a list they keep. A file that the harness writes and
   reads itself, such as the rendered agents, is not the surface.

Such a change alters what the user does or where they look, and is easy
to make without their noticing.
