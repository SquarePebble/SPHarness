# HAR-87 — plan review

## Round 1

Reviewers: sph-plan-concrete-planner, sph-plan-dev-proxy, sph-plan-scope-guardian (on the subscription).

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian, concrete-planner, dev-proxy | improve | The reader `_warn_if_cli_below_floor` is patched by name in `tests/launchers/conftest.py` and `tests/test_setup_task.py`, missing from Files; a rename breaks them, and their docstrings speak of a stderr warning. | resolved — the reader is renamed, both files listed with their stubs and docstrings |
| R1-2 | scope-guardian | discuss | D5 (no refusal without `--launch`, a warning in `message` instead) changes behaviour and a contract: not a planner's call. | resolved — the user's answer (relayed by the orchestrator): A, prepare the phase and warn in `message` |
| R1-3 | concrete-planner, dev-proxy | improve | AC-5 cannot be written: `test_epic_session.py` runs the script as a process, and the fake `claude` of `tests/conftest.py` prints nothing for `--version`. | resolved — the fake learns `--version`; `tests/conftest.py` listed |
| R1-4 | concrete-planner, dev-proxy | improve | Through `error`, `_launch_message` says the session "may have started anyway" and offers the by-hand line, which would run degraded. | resolved — the text is `refused` too: `Not started: <text>.`; AC-3/AC-5 assert no "may have started" |
| R1-5 | concrete-planner, dev-proxy | improve | `led-phase.md` lists what `run_phase.py --start` refuses and misses the new refusal. | resolved — Design 5, AC-7 extended |
| R1-6 | concrete-planner, dev-proxy | improve | `epic_session.py`'s docstring lists its outcomes and misses the refusal. | resolved — Design 3, Contracts |
| R1-7 | dev-proxy | improve | A led launch resets `error` in its `led` block: a floor text set before it is lost, and the session starts on the old CLI. | resolved — the refusal applies where `launch_session` would be called, after the `led` block; AC-3 has a `led=True` case |
| R1-8 | dev-proxy | clarify | Whether a running session of the phase takes precedence over the refusal. | resolved — it does, in both scripts (Contracts, Design 2–3, AC-3) |
| R1-9 | concrete-planner | clarify | `test_build_payload_warns_on_old_cli` asserts the deep model in a text that no longer names it; the banner test and comment block hold the old literal. | resolved — Notes for the implementer |
| R1-10 | dev-proxy | improve | The banner test goes vacuous under the new floor (the banner's 2.1.290 is below it too). | resolved — Notes for the implementer |
| R1-11 | dev-proxy | clarify | The implement session keeps the old binary after `claude update`; its sub-agents would run the new models degraded after the render. | resolved — Risks: update before the implement session starts; Notes |

Accepted 10, rejected 0, deferred 0; 1 question to the user (R1-2).
story_hash: 9a9815b3cc6a13e8e646fcf88a37430555b49b6b

Answer to R1-2 integrated in D5; no contract changed by it (the story's provisional choice), no check due.
story_hash: f60535e57fc8e334b2d34b9d747c032c5d750717

## Alignment check

Asked through the orchestrator (led phase); answers are the user's, relayed.

1. The floor's meaning — B, 2.1.354, the first build whose catalog knows both models: plan's choice. The planner's calls D6–D9 were not reopened.
2. Only a phase's start is checked — B, only `run_phase.py --start`: plan's choice.
3. Other tasks' worktrees — A, each moves on its next merge of main: plan's choice.
4. Upgrade note for the projects — A, against the plan's choice: add the note `Claude Code 2.1.354 or later`, shown by `/sph-update-harness` before a move. The user kept the orchestrator's reason: each project would otherwise stop at its first hand-off after the move with no warning (principle 2). Integrated: D10 is a `Case 2:` row, a new contract (the note's section), Design 6, AC-9.

story_hash: 6589c5183b1e5c23288dd74a4674adf136aca5df

## Check after round 1

Reviewer: sph-plan-delta-auditor, alone (a `Contracts` entry changed at the alignment check). Every round-1 row confirmed resolved; the D10 change found consistent.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-12 | delta-auditor | improve | The D5 row has a sixth cell: the old alternatives were left beside the new ones. | resolved — the old cell removed |
| R1-13 | delta-auditor | clarify | The note on the trial says "no case 2" in a story that declares one, and reads two ways. | resolved — "no patch is written and no trial of a project's adaptation is due" |
| R1-14 | delta-auditor | clarify | The record's alignment answers lacked the fourth (D10). | resolved — item 4 above |

story_hash: 6589c5183b1e5c23288dd74a4674adf136aca5df

## Reopened before the implementation

The user changed the approach (the issue, "Changed after the plan"): aliases in `MODELS`, a full ID kept to pin a model. Tested with the real CLI (the story's Problem). Answers, the user's, relayed by the orchestrator:

1. A minimum Claude Code version with aliases — A, none: the floor and its check are removed.
2. An upgrade note — A, none; harness.md says how the aliases, a pin and the `ANTHROPIC_DEFAULT_…_MODEL` variables decide the models (the orchestrator's precision, kept by the user).

Of the first last check: answer 3 (other worktrees) stands, as D10; answers 1, 2 and 4 and the decision on a hand-off without `--launch` fall with the floor. The story is rewritten; round 2 reviews it.

## Round 2

Reviewers: sph-plan-concrete-planner, sph-plan-dev-proxy, sph-plan-scope-guardian, sph-plan-delta-auditor (on the subscription). The delta auditor found every round-1 row resolved or moot under the rewrite.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | scope-guardian | redesign | D7 rewrote `frontier`'s comment on Fable, which the issue puts out of scope; the comment stays true under D2. | resolved — D7: the comment is left as it is |
| R2-2 | scope-guardian, concrete-planner, dev-proxy, delta-auditor | improve | Floor prose survives where AC-3's grep cannot see it: `launchers/__init__.py`, `build_payload`'s docstring, the test module's docstring. | resolved — a false sentence of AC-3 ("no trace" with a grep that misses them): grep widened, Design 2 and 4 name them, `launchers/__init__.py` in Files. No other doc speaks of the floor (grep of `SPHarness/docs`, `docs/`) |
| R2-3 | concrete-planner, dev-proxy | improve | `test_every_model_is_of_a_ranked_family` crashes on an alias and is not named; "red on the full IDs" is false. | resolved — false sentences corrected: Design 4 names both tests and `_CLAUDE_ALIASES`; task 1 says green on both |
| R2-4 | dev-proxy, concrete-planner | clarify | How AC-2 proves that a bad value fails. | resolved — clarify on an AC: one predicate, applied to `MODELS` and to rejected values |
| R2-5 | concrete-planner | improve | Removing the floor's tests drops the only test that an unknown phase raises before anything runs, a contract the story keeps. | resolved — a false sentence (the note said the test goes): Design 4 and AC-3 keep it, renamed |
| R2-6 | concrete-planner, dev-proxy | improve | AC-5 runs `sph-setup-task` on free text, which may set a task up. | resolved — a false sentence (a check that depends on the agent's behaviour): `sph-plan-delta-auditor` instead |
| R2-7 | concrete-planner, dev-proxy | clarify | D5 names the opus and sonnet variables only, while `fast` runs on `haiku`. | resolved — tried: `ANTHROPIC_DEFAULT_HAIKU_MODEL` redirects `haiku` the same way; D5, AC-4 and Problem name it (a choice the user's answer implies: document the variables that redirect the pipeline's aliases) |
| R2-8 | concrete-planner, dev-proxy | clarify | `agent-templates.md`'s variables table says "the model id the policy resolves". | resolved (note) |
| R2-9 | delta-auditor | clarify | Hypothetical: how the leader reads its own full ID against a phase's alias. | rejected — hypothetical: the family rule reads both forms (D6) |

Accepted 8, rejected 1, deferred 0; no question to the user. A redesign was accepted: the check is due.

story_hash: bd8fd31c05e27a044f44841b05ea3b0191bc579a

## Check after round 2

Reviewer: sph-plan-delta-auditor, alone (R2-1, a redesign, was accepted). R2-1 to R2-8 confirmed resolved.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-10 | delta-auditor | clarify | AC-3's grep of `claude --version` over `SPHarness/docs` could hit a legitimate mention. | rejected — the only hit is `harness.md`'s floor sentence, which AC-4 removes |
| R2-11 | delta-auditor | clarify | D7 says Problem records the `fable` alias; the diff does not show it. | rejected — Problem's table has the `fable` row |

story_hash: bd8fd31c05e27a044f44841b05ea3b0191bc579a

## Alignment check after the reopening

Asked through the orchestrator (led phase); answers are the user's, relayed.

1. The emergency pin — B, a full ID in `models.py`; the variable described only as also redirecting the aliases: plan's choice (the orchestrator's view, both ways, not taken). The planner's calls D6–D9 were not reopened.
2. A newer model of the same family than the leader's — A, same family, start it: plan's choice.
3. Aliases on another provider — A, against the plan's choice (the orchestrator's view, taken by the user): one sentence in harness.md, pin a full ID there. Integrated as D12, AC-4, Design 5, Risks; no contract changed, no check due.

story_hash: 8cc56e170a86d10338c384032a3a735e52e0f6aa
