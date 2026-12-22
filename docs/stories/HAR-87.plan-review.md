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
