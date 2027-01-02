# Agent templates and rendering

Read this before changing an agent, its model or the renderer.

## One template per agent

Each agent is one Jinja template, `SPHarness/scripts/agent_templates/sph-<name>.md.j2`,
that extends `_base.md.j2` and fills its `frontmatter` and `body` blocks
— except the two planners, which extend `_planner.md.j2`, and the two
implement agents, which extend `_implement.md.j2`. Shared prose lives in
macros in `_macros.md.j2`.
`SPHarness/scripts/render_agents.py` renders every template into the gitignored
`.claude/agents/`. The template is the source: an edit to a rendered file
is lost at the next render, and a doc must never link to one (a fresh
clone does not have it).

One template is no agent: `_move_steps.md.j2`, the steps of a move of the
harness. `update_harness.py steps` renders it (`render_text` of
`render_agents.py`) when the agent `sph-update-harness` asks for it, from
the version that leads the move. It has its
own four variables, and none of those below: `mover`, the script that its
commands run, `task_issue`, `task_ref` and `task_worktree`: the project may
still lack a page or a setting that a whole render reads. What the steps may
take from the prompt, which an older version may have written, is in the
docstring of `SPHarness/scripts/update_harness.py`.

The frontmatter of the agents that another session can lead — the two
planners and the two implement agents — also holds two hooks, from the
macro `led_hooks()`: at each prompt and before each question card, they
run `SPHarness/scripts/led_phase.py` ([led-phase.md](led-phase.md)). They
act in a session of that agent only, where those of
`.claude/settings.json` run in every session.

Rendering prints the task's fixed facts (issue, branch, worktree, story
path, lane) into the phase agents, so a session starts oriented and the
model never substitutes them itself. Values that change during the task
come from `SPHarness/sph SPHarness/scripts/context.py` at runtime. Outside a task branch
the facts render as placeholders (`<N>`, `<prefix>_<N>`, `<worktree>`).

## What a prompt holds

A prompt stays in the agent's context for the whole session, and a long
session may drop the pages it read at the start when it is compacted.
What it holds, and where the rest goes:

1. A prompt holds what its agent needs at every step of its phase. One
   departs from it, `sph-update-harness`: it holds one command, which
   prints its steps. The prompt is rendered from the version in place, or
   from the worktree's, while the steps are those of the version that leads
   the move. It says to run the command again whenever they are no longer
   in view.
2. What serves a rare case lives in a page read on demand. The prompt
   names the page and its section with the case that calls for it
   ("when the user says to finalize before a review has read the story,
   read …"). A passage moves only when the pointer that replaces it is
   clearly shorter than it: a pointer of two lines for a passage of four
   saves nothing and adds a read. A passage that names an optional page
   of the project never moves: only the render knows whether the page
   exists, and a static page would name it in every project.
3. Each thing is said once. A rule of [rules.md](rules.md) is applied by
   the prompt, with a link, not copied. The exception is a rule that
   applies at every turn — waiting for the user on a question, the form
   of a question, the IDs: it is whole in one macro of `_macros.md.j2`,
   and `rules.md` states it briefly and names that macro. A block that
   several agents share is one macro. A page that describes a prompt's
   procedure for people summarises it and names the template that holds
   it.
4. A tripwire watches the length of every rendered agent, in every lane
   and unbound: 1,000 lines for a phase agent (`ORCHESTRATORS` of
   `render_agents.py`), 500 for a sub-agent
   (`SPHarness/tests/test_render_agents.py`). A prompt that crosses it is
   passed through the rules above; raising a figure is the maintainer's
   decision.
5. A test holds what is read back or named, never the sentences
   ([harness-files.md](harness-files.md), "What deserves a test in a prompt
   or a page"): a rule that agents share is found by
   its title, a marker is in the table of
   `SPHarness/tests/agents/test_markers.py`, and a page read on demand is
   named by a prompt (`SPHarness/tests/docs/test_on_demand_docs.py`). That
   last module also checks that every section cited as `<page>`,
   "<section>" exists: renaming a heading or a bold label fails it until
   the citations follow.

## Render variables

Every template can use these variables. `build_render_context` resolves
them once per render, except the last four rows, which `render_all` sets
for each agent. A "placeholder" is what an unbound render prints.

| Variable | Holds |
|---|---|
| `branch` | the worktree's current branch, or `None` |
| `issue`, `title`, `labels` | the bound task's issue number, title and labels, or `None` |
| `lane`, `kind`, `target` | the lane and its two axes, from the labels, or `None` |
| `worktree` | the absolute path of the worktree rendered for |
| `main_checkout` | the absolute path of the main checkout of the worktree's repository (the worktree itself outside a repository): where an agent runs a script of the harness that a task may change in its worktree |
| `story_file` | the bound task's story path, or `None` |
| `facts_state` | `bound`, `unbound`, or `lookup_failed` (the issue's labels could not be read) |
| `phase_words` | the word of each phase in session titles and setup's question, by phase name |
| `first_phases` | the first phase after the setup, by lane (`bug-product`): from `LANE_PHASES` of `SPHarness/scripts/launchers/phases.py`, as the next one. A template never writes by itself which phase a lane has |
| `implement_phases` | the implementation phase, by target (`product`, `factory`) |
| `task_issue` | the issue number; placeholder `<N>` |
| `task_branch` | the task branch, `AB_519`; placeholder `<prefix>_<N>` |
| `task_worktree` | the worktree path; placeholder `<worktree>` |
| `task_story` | the story path, `docs/stories/AB-519.story.md`; placeholder with `<N>` |
| `task_ref` | the task's reference, `AB-519`, as in commit subjects and PR titles; placeholder `<prefix>-<N>` |
| `task_ledger` | the review ledger path, `docs/stories/AB-519.review_ledger.json`; placeholder with `<N>` |
| `task_review_record` | the plan-review record path, `docs/stories/AB-519.plan-review.md`; placeholder with `<N>` |
| `task_review_dir` | the task's review folder, `.sph/review/AB-519`, ignored by git: the reviewers' prompts and reports, the finding verifier's input; placeholder with `<N>` |
| `project_prefix` | the project's prefix (`project_prefix` of `.sph/settings.json`, `AB` in these examples), for the name of the pipeline |
| `branch_form`, `ref_form` | the placeholders `<prefix>_<N>` and `<prefix>-<N>` built from the project's prefix (`AB_<N>`, `AB-<N>` in these examples), for prose about any task |
| `parent_story_form` | `docs/stories/<prefix>-<parent>.story.md`, from the project's prefix |
| `base_branch` | the task's base branch: the bound task's `base:<branch>` label, else the project's setting `base_branch`; the setting when the render is unbound or the labels could not be read. A template never writes `main` itself ([settings.md](settings.md)) |
| `base_ref` | `origin/<base_branch>`, for the diffs and the reads of the base |
| `product_paths` | the product's paths, files included: `shipped` of the setting `paths` ([settings.md](settings.md)) of the worktree, `docs/product/`, then its `product`, as written. The product implement agent's edit scope |
| `factory_paths` | the factory's paths: the harness's own places (`FACTORY_PLACES` of `SPHarness/scripts/targets.py`), minus `SPHarness/` when the setting ships it ([settings.md](settings.md), "The one exception"), then `factory` of the setting. With `docs/`, the factory implement agent's edit scope |
| `product_staged`, `factory_staged` | the paths of `product_paths` and of `factory_paths` that exist in the worktree at the render, with no trailing `/`: the implement agents' `git add` lines, since git stages nothing when one path it is given is missing |
| `optional_pages` | the optional pages of the project that exist in the worktree: the paths of `OPTIONAL_PAGES` of `SPHarness/scripts/targets.py` that are files, in its order. A template names one only under a test on it, `[% if "docs/product/index.md" in optional_pages %]`; the required pages need none, a render stops without them |
| `model` | per agent, the model the policy resolves: an alias, or a full id that pins it |
| `effort` | per agent, the thinking effort of its model class, or `None` |
| `stem`, `template` | the agent's name (`sph-<name>`) and its template's file name |
| `orchestrator`, `lane_aware` | whether the agent is a phase agent, and not a sub-agent, and whether its protocol varies by lane |

A template never writes the project's prefix: every task name comes
from `SPHarness/scripts/task_names.py` through these variables (the examples
above take the prefix `AB`). The rule and what enforces it are those of
[harness-files.md](harness-files.md), "Task names and the prefix", which also
says how the rendered agents are checked. Every line of a template is
read, Jinja comments included.

Nor does a template write the project itself. No product
path, nor a path of the project's factory: it uses the variables above. No domain knowledge of the project —
its framework, its layers, its diagnostics, its hot paths, its
examples: it names the page that states it,
`docs/project/context.md` (what the product is and how it runs) or
`docs/project/rules.md` (the project's part of the rules), and the agent
reads that page. A neutral example (a
`parser.py`, a `tests/test_parser.py`) stands in for one of the
project's files. A word of the setting `project_terms` in a template
fails the gate ([harness-tests.md](harness-tests.md), "The project's
traces").

## Delimiters

The renderer uses `[[ ]]` for variables and `[% %]` for blocks, so the
prose's `{{pr_number}}`-style runtime placeholders stay inert; comments
keep `{# #}`. Never write a literal `[[` or `[%` in a template (a Markdown
reference link such as `[[x]](…)` included): it is a template syntax
error.

## When rendering runs

- at worktree birth (`setup_task.py`; a failure stops the setup);
- at every phase handoff (`next_step.py`; a failure warns and the
  handoff continues). When the worktree's version has no template for
  the phase handed to (a task that moved its harness to a version older
  than that phase), the templates of the harness that runs the hand-off
  render it;
- on the main checkout after a merge (finish-task) and after the pull of
  a release (`release.py`);
- on a fresh clone, by `SPHarness/sph setup` ([install.md](install.md), "A new machine");
- by hand: `SPHarness/sph SPHarness/scripts/render_agents.py [--work-dir <dir>]`, after editing a template to check
  that it renders.

Claude Code picks up a re-rendered `.claude/agents/` within seconds.

## Models

Each agent's model and thinking effort come from `SPHarness/scripts/models.py`
and are rendered into its frontmatter; no template sets a model. The
policy has four classes (`deep`, `frontier`, `light`, `fast`), each
mapped to one model in `MODELS`, an alias or a full id that pins it, and
one effort in `CLASS_EFFORT`.
`_FLAT` gives each agent its class; only the two planners
depend on the lane. A template without a policy row fails the render.

- Move an agent to another class: edit its `_FLAT` row.
- Change a class's model: edit its `MODELS` cell; a full id there pins it.
- Change a class's effort: edit `CLASS_EFFORT`.
- See the resolved table: `grep -h '^model:' .claude/agents/*.md`.

How the model reaches each kind of session is in
[harness.md](harness.md) "Model policy".
