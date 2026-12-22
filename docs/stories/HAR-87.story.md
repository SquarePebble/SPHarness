# HAR-87 — Move the models to Opus 5.6 and Sonnet 5.6

## Problem

Claude Opus 5.6 and Claude Sonnet 5.6 are out. The harness sets its models
in `SPHarness/scripts/models.py` alone, as full IDs: `deep` and `frontier`
run on `claude-opus-5-5`, `light` on `claude-sonnet-5-5`, `fast` on
`claude-haiku-5-5`. Each new model asks for a change of the harness, and a
Claude Code too old for a pinned ID runs it in a degraded mode (the model
unknown to that build, its context capped at 200k), which is why the harness
carries a minimum Claude Code version, `CLAUDE_CLI_FLOOR`, checked at each
hand-off and at the start of an epic session by a warning on stderr that
nobody sees.

After a first plan built on that (a new floor and refusals), the user changed
the approach (the issue, "Changed after the plan"): the table names the
models by Claude Code's aliases, which take the newest model of the family
that the installed Claude Code knows, and a full ID stays possible to pin a
model in an emergency (once, Opus 5 was worse and the user kept 4.8).

Tried with the real CLI while planning, in a throwaway project, on 2.1.352
(this machine) and on 2.1.354 and 2.1.355 (the model and context window are
those that Claude Code's JSON output reports):

| alias | 2.1.352 | 2.1.354, 2.1.355 |
|---|---|---|
| `opus` | `claude-opus-5-5`, 1M | `claude-opus-5-6`, 1M |
| `sonnet` | `claude-sonnet-5-5`, 1M | `claude-sonnet-5-6`, 1M |
| `haiku` | `claude-haiku-5-5`, 1M | `claude-haiku-5-5`, 1M |
| `fable` | `claude-fable-5-2`, 1M | `claude-fable-5-2`, 1M |

- The same with `claude -p --model <alias>`, with `claude -p --agent <x>`
  whose frontmatter says `model: <alias>`, and in the sub-agents that an
  agent spawns: the reviewers run as such sub-agents, or as `claude -p
  --agent` on API credits. No `unrecognized_model` anywhere: an alias always
  gives a model that the build knows, at full context. So the floor has no
  case left to guard.
- `ANTHROPIC_DEFAULT_OPUS_MODEL` and `ANTHROPIC_DEFAULT_SONNET_MODEL`, in the
  project's `.claude/settings.json` `env` or exported in the shell, redirect
  the alias in all three places (set to the 5.5 IDs, 2.1.355 ran opus and
  sonnet on 5.5, sub-agents included); `ANTHROPIC_DEFAULT_HAIKU_MODEL` does
  the same for `haiku`. The harness's docs say the opposite today ("the
  settings `env` pins … are not applied").

## Goal

The agents name the models by alias, so that they run on the newest models
of the installed Claude Code (Opus 5.6 and Sonnet 5.6 from 2.1.354 on) with
no change of the harness when a model comes out; a full ID in the table
still pins a model; the minimum Claude Code version and its check are gone.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | `MODELS` names aliases: `deep` and `frontier` → `opus`, `light` → `sonnet`, `fast` → `haiku`. The user's choice (the issue, "Changed after the plan"). | A new model needs no change of the harness; the tests show each alias gives the newest model of its family that the build knows, at full context. | Full IDs moved to 5.6 (the first plan). |
| D2 | A cell of `MODELS` may hold a full ID instead, to pin a model; `models.py` says how, beside the table. The user's choice (the issue). | The emergency pin: a new model that is worse is held back. | Aliases only. |
| D3 | No minimum Claude Code version: `CLAUDE_CLI_FLOOR`, `check_cli_floor`, the reader of `claude --version` and its two calls (a hand-off, the start of an epic session) are removed, with their tests and fixtures. The user's answer, relayed by the orchestrator. | An old Claude Code runs the newest models it knows, at full context: nothing degraded is left to refuse. A pin is a deliberate choice of a model, the likely one older, which every build knows. | A floor only while a class is pinned (code idle most of the time); the floor 2.1.354 with a refusal at every phase start (it refuses a Claude Code that works). |
| D4 | No upgrade note. The user's answer, relayed by the orchestrator. | The note's reason, a stop with no warning, is gone with the refusal; the notes page lists what a project must change. | A note of advice ("run `claude update` for the newest models"). |
| D5 | `SPHarness/docs/harness.md` says that the aliases follow the installed Claude Code (a machine runs the newest models that its build knows; `claude update` for the newest), that a full ID in `models.py` pins a model, and that `ANTHROPIC_DEFAULT_OPUS_MODEL` / `ANTHROPIC_DEFAULT_SONNET_MODEL` / `ANTHROPIC_DEFAULT_HAIKU_MODEL`, in settings `env` or exported, redirect the aliases and so change the pipeline's models. The user's answer, with the orchestrator's precision that the user kept; the haiku variable, which the answer did not name, is added because `fast` runs on `haiku` and the same redirect was tried on it. | The user keeps understanding which model runs, and why (principle 5). | Saying nothing of the env pins. |
| D6 | A value of `MODELS` is an alias of a family of `FAMILIES`, or a full ID that holds `claude-<family>-` of one, at its start or after a provider's prefix ending in a dot (Bedrock's `us.anthropic.`); the test that forbids an alias becomes that test. (planner's call; the provider's prefix added at the review, F-001: orchestrator's answer — rests on the user's D12, which tells a Bedrock project to pin a full ID, so a Bedrock ID must pass the gate) | The epic's leader compares a phase's family with its own in the order of `FAMILIES`: an alias is its family's name, a full ID names it after `claude-`. | Accept any string (the comparison could no longer read it). |
| D7 | `frontier`'s comment on Fable is left as it is. (planner's call) | The issue puts it out of scope, and it stays true: a full ID is still a valid value (D2). That a `fable` alias exists is recorded in Problem. | Rewrite it to name the `fable` alias. |
| D8 | `SPHarness/docs/lead-epic.md` ("The model of a phase") is unchanged. (planner's call) | It compares families, and an alias is one; nothing there names an ID. | A sentence on how an alias reads. |
| D9 | No new test pins the values of `MODELS`; the table is proven by the rendered frontmatter (AC-1) and by a live run (AC-5). (planner's call) | A test that restates a constant proves nothing a user relies on (principle 9). | A test asserting each alias. |
| D10 | The other tasks' worktrees move to the aliases when they merge their base; nothing renders them again. The user's answer at the first last check, which stands. | Nothing is forced on work in flight. | A re-render of every open worktree at the merge. |
| D11 | The implementation waits for #80 to merge, then merges its base. (orchestrator's answer — it leads the epic's tasks) Under D3 the overlap shrinks to `launchers/claude.py` (`build_payload`) and `SPHarness/tests/test_setup_task.py`; the orchestrator may lift the wait. | Two tasks changing the same files at once conflict. | Implement in parallel and resolve at merge. |
| D12 | `SPHarness/docs/harness.md` says, where it speaks of the aliases, that on another provider (Bedrock, Vertex) an alias may give that provider's default model, and to pin a full ID there. The user's answer at the last check, relayed by the orchestrator, against the plan's choice. | A project on such a provider is warned where it reads about the models; the aliases were tried on the Anthropic API only. | The risk kept in the story alone (the plan's first choice). |

## Contracts

### Changed

- `models.MODELS`: `{"deep": "opus", "frontier": "opus", "light": "sonnet",
  "fast": "haiku"}`. Each value is an alias of `FAMILIES` or a full ID
  holding `claude-<family>-` of one, after a provider's prefix ending in a
  dot when it has one (D6).
- The rendered agents' frontmatter: `model: opus`, `model: sonnet`,
  `model: haiku`, as `models.resolve` gives each agent's class.
- `launchers.claude.build_payload`'s `phase_model`: the class's value, now an
  alias (`opus` for the implement phases).

### Removed

- `models.CLAUDE_CLI_FLOOR`; `launchers.claude.check_cli_floor`;
  `launchers.claude._warn_if_cli_below_floor`.
- The run of `claude --version` and the stderr warning `warning: the
  \`claude\` on PATH is Claude Code …`, at a hand-off (`build_payload`, shared
  by `next_step.py` and `setup_task.py`) and at the start of an epic session
  (`epic_session.py`). An unknown phase still raises before anything runs.

## Design

1. `models.py`: the table (D1), the comment that says how to pin a model
   (D2) in place of the comment on full IDs and the floor, the module
   docstring ("an exact Claude model id — no alias
   floats anywhere in the policy" becomes D1–D2), and the floor's block
   removed (D3).
2. `launchers/claude.py`: `check_cli_floor`, `_warn_if_cli_below_floor`, the
   call in `build_payload` and its comment removed, and "the CLI floor
   warning" out of the "Order:" sentence of `build_payload`'s docstring; the
   imports that only they used go with them. `launchers/__init__.py`: "the
   CLI floor check" out of its docstring.
3. `epic_session.py`: the call before the launch removed.
4. Tests: in `SPHarness/tests/launchers/test_claude_launcher.py` the floor's
   tests and their helpers go, and the module docstring drops "the CLI floor
   warning"; the test that an unknown phase raises before anything runs is
   kept, renamed, asserting `ValueError` and that no pin is written; in `SPHarness/tests/launchers/conftest.py`
   the two fixtures (`_neutralize_cli_floor_guard`, `real_cli_floor_guard`);
   in `SPHarness/tests/test_setup_task.py` the two stubs of the reader and
   the fake answer to `claude --version` (its fixture's docstring follows);
   in `SPHarness/tests/test_models.py` the two tests on the values
   (`test_models_have_no_bare_alias`, `test_every_model_is_of_a_ranked_family`,
   which splits on `-` and crashes on an alias) and `_CLAUDE_ALIASES` are
   replaced by D6's test, its families read from `models.FAMILIES`.
5. Docs: `SPHarness/docs/harness.md`, "Model policy" (D5, D12, and "one exact
   id" per class becomes an alias or a pinned full ID); `SPHarness/docs/
   agent-templates.md`, "Models" ("one exact model id" becomes the same).
6. Render the agents again and check the frontmatter.

## Acceptance criteria

- **AC-1** — The rendered agents name `opus` for every `deep` and `frontier`
  agent, `sonnet` for every `light` one and `haiku` for every `fast` one.
  Verified by: `grep -h '^model:' .claude/agents/*.md | sort | uniq -c` after
  the render, against `models.resolve`; the frontmatter tests of
  `SPHarness/tests/test_render_agents.py` (model = `models.model_for` of the
  agent's class) run green.
- **AC-2** — Every value of `MODELS` is an alias of `FAMILIES` or a full ID
  holding `claude-<family>-` of one, after a provider's prefix ending in a
  dot when it has one. Verified by: `SPHarness/tests/test_models.py`, one
  predicate applied to every value of `MODELS`, to values it must accept (a
  Vertex ID, a Bedrock ID with and without its region) and to values it must
  reject (an unknown family such as `claude-nope-1`, a bare word such as
  `gpt`, a near miss such as `opusx`).
- **AC-3** — No trace of the floor is left, and a hand-off and the start of
  an epic session run no `claude --version`; an unknown phase still raises
  before anything runs. Verified by:

  ```bash
  grep -rniE "cli.floor|floor guard|_warn_if_cli|claude --version" SPHarness/scripts SPHarness/tests SPHarness/docs
  ```

  prints nothing; the launcher, setup and epic-session tests
  run green with the stubs gone, the kept unknown-phase test among them.
- **AC-4** — `SPHarness/docs/harness.md` states D5: the aliases follow the
  installed Claude Code (the newest models its build knows, `claude update`
  for the newest), a full ID in `models.py` pins a model, and the three
  `ANTHROPIC_DEFAULT_…_MODEL` variables (opus, sonnet, haiku), in settings `env` or exported,
  redirect the aliases and so the pipeline's models, and (D12) that on
  another provider (Bedrock, Vertex) an alias may give that provider's
  default model, to pin a full ID there; it no longer says
  "full ids, never aliases", that the env pins are not applied, nor anything
  of a minimum Claude Code version. `SPHarness/docs/agent-templates.md`,
  "Models", and the docstring and comments of `models.py` say that a class
  maps to an alias, or to a full ID that pins it. Verified by: named manual
  check, "the docs state the aliases".
- **AC-5** — A phase's agents run on the newest models of the installed
  Claude Code: `claude -p --agent sph-plan-scope-guardian --output-format
  json "Reply with the single word ok"` and the same with
  `sph-plan-delta-auditor` (a `light` reviewer, with no side effect) name an Opus and a Sonnet model in their `modelUsage` (on 2.1.354 or later
  `claude-opus-5-6` and `claude-sonnet-5-6`), with no `unrecognized_model`
  line. Verified by: named manual check, "live run on the aliases", the
  Claude Code version and the models seen in the implementer's report.

## Task breakdown

1. Tests first: D6's test in `test_models.py` (green on today's full IDs,
   and still green once task 2 puts aliases, where the old family test
   crashes); the floor's tests, fixtures and stubs removed.
2. `models.py` (Design 1).
3. `launchers/claude.py`, `epic_session.py` (Design 2–3) — green.
4. `SPHarness/docs/harness.md`, `SPHarness/docs/agent-templates.md` (AC-4).
5. Render the agents, AC-1; the live run, AC-5.

Files: `SPHarness/scripts/models.py`, `SPHarness/scripts/launchers/claude.py`,
`SPHarness/scripts/launchers/__init__.py`,
`SPHarness/scripts/epic_session.py`, `SPHarness/docs/harness.md`,
`SPHarness/docs/agent-templates.md`, `SPHarness/tests/test_models.py`,
`SPHarness/tests/launchers/test_claude_launcher.py`,
`SPHarness/tests/launchers/conftest.py`, `SPHarness/tests/test_setup_task.py`.

## Out of scope

- The reviewers' mix of models (`frontier` on Fable), the effort per class.
- A way to pin a model other than a full ID in `models.py`, such as the
  settings `env` pins, which D5 only documents.

## Risks

- Two machines with different Claude Code builds run different models (5.5
  on 2.1.352, 5.6 from 2.1.354), and a model that comes out changes the
  pipeline's models with no change of the harness. That is the intent; the
  remedy for a worse model is the pin (D2), and harness.md says it (D5).
- An `ANTHROPIC_DEFAULT_OPUS_MODEL` or `_SONNET_MODEL` exported in the shell,
  or set in the project's settings, changes the pipeline's models without a
  word from the harness; harness.md says it (D5).
- The aliases were tried on the first-party API only (this account). On
  another provider an alias may resolve to that provider's default;
  harness.md says it, with the remedy (D12).
- This machine runs 2.1.352: until `claude update`, its phases run on the
  5.5 models, as they do today. Nothing requires the update.
- A resumed phase runs on the model recorded at its first launch (#80, merged
  after this plan): that record holds only the `--model` the leading session
  passed, else nothing, and the phase then runs on its agent's frontmatter,
  now an alias. Nothing follows from the aliases: a phase first launched with
  an explicit full ID resumes on it, as its leader chose.

## Notes for the implementer

- Wait for #80 to merge, then `git fetch origin` and merge the base before
  writing code (D11), unless the orchestrator lifts the wait.
- `test_unknown_next_cmd_raises_before_floor_guard` is the only test of
  `build_payload` with an unknown phase: keep it, renamed, without the
  floor's rigging (Design 4).
- `SPHarness/docs/agent-templates.md`, its table of render variables: the
  `model` row says "the model id the policy resolves"; make it an alias or
  a full ID, in the same edit as "Models".
</content>
