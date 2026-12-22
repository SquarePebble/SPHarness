# HAR-87 — Move the models to Opus 5.6 and Sonnet 5.6

## Problem

Claude Opus 5.6 and Claude Sonnet 5.6 are out. The harness sets its models
in `SPHarness/scripts/models.py` alone: `deep` and `frontier` run on
`claude-opus-5-5`, `light` on `claude-sonnet-5-5`. The phases and the
reviewers should run on the new ones.

A Claude Code too old for a model does not fail on it. Tried with the real
CLI while planning (`claude -p --model <id> "Reply with the single word ok"`):

| Claude Code | `claude-opus-5-6` | `claude-sonnet-5-6` |
|---|---|---|
| 2.1.280 | answers; "isn't described by this version's model catalog", context capped at 200k, `unrecognized_model` | — |
| 2.1.352 (this machine) | answers; `unrecognized_model` | answers; `unrecognized_model` |
| 2.1.353 | answers; `unrecognized_model` | answers; `unrecognized_model` |
| 2.1.354 | answers, nothing flagged | answers, nothing flagged |
| 2.1.355 | answers, nothing flagged | answers, nothing flagged |

So an older build runs the phase in a degraded mode: it treats the model as
unknown, caps its context window at 200k tokens and auto-compacts, with no
sign of it that the user sees. Today the harness only warns, on stderr, at
each hand-off and at the start of an epic session (`_warn_if_cli_below_floor`
in `SPHarness/scripts/launchers/claude.py`). The agents show only the
script's `message`, so nobody reads that warning, and its text speaks of a
400 that no longer happens.

## Goal

The agents run on `claude-opus-5-6` and `claude-sonnet-5-6`, and a Claude
Code older than 2.1.354, the first build that knows both, is refused before a
phase starts, with a message that says what to do.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | A Claude Code below the floor is **refused** at three places: a hand-off that launches a session (`build_payload` with `launch`, which `next_step.py --launch` and `setup_task.py` share), the start of an epic session (`epic_session.py`) and the start of a phase run as a process (`run_phase.py --start`). The user's answer, relayed by the orchestrator. | A degraded phase gives no visible sign; the issue's "Done when" asks for the refusal. | Flag it in the `message` and go on; keep the stderr warning alone. |
| D2 | A version that cannot be read (no `claude` on `PATH`, a timeout, no `MAJOR.MINOR.PATCH` in the output) refuses nothing, as today. The user's answer, relayed by the orchestrator. | The check is best-effort; it must never block on its own failure. | Refuse when the version is unknown. |
| D3 | The floor is **2.1.354**. | Bracketed with the real CLI (table in Problem): 2.1.353 flags both IDs `unrecognized_model`, 2.1.354 flags neither. | 2.1.355 (the latest): needlessly high. |
| D4 | The refusal's text, built from `CLAUDE_CLI_FLOOR` and the version read: `Claude Code <X> is older than <floor>, which the models need: run \`claude update\``. The user's answer, relayed by the orchestrator. | It says what is wrong and what to do, from a phone. | The old text, which speaks of a 400. |
| D5 | Without `--launch`, `build_payload` refuses nothing: the refusal's text is one more warning in its `message`, and the pin is written as before. The user's answer, relayed by the orchestrator. | Nothing starts there; the user who starts the phase by hand reads why it would run degraded. | Refuse without `--launch` too (the prepared phase lost, the hand-off run again); say nothing (a silent path to a degraded phase). |
| D6 | In `run_phase.py`, only `--start` checks the floor; `--resume`, `--wait` and `--take-over` go on a run whose start was checked. (planner's call) | The refusal is "before a phase starts"; a phase that already runs must stay reachable. | Check every mode. |
| D7 | `run_reviewers.py` does not check the floor. (planner's call) | The reviewers run inside a phase whose start was checked. | A check per reviewer run. |
| D8 | The floor holds whatever `--model` a led phase is given. (planner's call) | The rendered agents and the sub-agents still pin the table's models. | Skip the check when `--model` names an older model. |
| D9 | No new test pins the values of `MODELS`; the table is proven by the rendered frontmatter (AC-1) and by a live run (AC-8). The tests that write the old floor's literal take it from `models.CLAUDE_CLI_FLOOR`. (planner's call) | A test that restates a constant proves nothing a user relies on (principle 9). | A test asserting each model ID. |
| D10 | Case 2: the note `Claude Code 2.1.354 or later`, its text: "The agents run on models that Claude Code builds before 2.1.354 do not know: such a build runs them with a reduced context window, without saying so. From this version on, a hand-off that starts a session, the start of an epic session and the start of a phase run as a process refuse an older Claude Code. On every machine that runs the pipeline for the project, run `claude update`. Done when `claude --version` prints 2.1.354 or later on each of them." The user's answer at the alignment check, relayed by the orchestrator, against the plan's choice. | Without it, each project that moves stops at its first hand-off after the move with no warning; a note shown before the move costs one section (principle 2). | No note, the refusal alone saying what to do (the plan's first choice). |
| D11 | The implementation waits for #80 to merge, then merges its base: #80 changes `next_step.py`, `setup_task.py` and `run_phase.py` too. (orchestrator's answer — the orchestrator leads the epic's tasks and sees #80 starting its implementation) | Two tasks changing the same files at once conflict. | Implement in parallel and resolve at merge. |

## Contracts

### Changed

- `models.MODELS`: `deep` → `claude-opus-5-6`, `frontier` →
  `claude-opus-5-6`, `light` → `claude-sonnet-5-6`; `fast` stays
  `claude-haiku-5-5`.
- `models.CLAUDE_CLI_FLOOR`: `(2, 1, 354)`.
- `launchers.claude.check_cli_floor(version_text) -> str | None`: still pure
  and total, same parsing; below the floor it returns the refusal's text of
  D4, else `None`.
- `launchers.claude.build_payload(…, launch=True)` with a readable `claude
  --version` below the floor, where it would start a session (no session of
  the phase recorded and still listed, no other refusal before it, `led` or
  not): `launch_error` is the refusal's text, no session is started, and
  `message` is `Not started: <the refusal's text>.`, with no "may have
  started" line and no line to start it by hand. A session of the phase that
  runs is still reported as running. The pin is written as before. Without
  `launch`: no `launch_error` from the floor, the refusal's text is a
  warning of `message`. Shared by `next_step.py` and `setup_task.py`, whose
  JSON carries the payload's keys.
- `epic_session.py`, a new session to start, CLI below the floor:
  `session` is `null`, `launch_error` is the refusal's text, no session is
  started, `message` is `Not started: <the refusal's text>.`; exit 0 as for
  any `launch_error`. Added to its docstring's list of outcomes.
- `run_phase.py --start`, CLI below the floor: exit 1,
  `{"error": "claude too old", "detail": "<the refusal's text>"}`, no process
  spawned, the record unchanged. Added to its docstring's exit-code list.
- The stderr warning `warning: the \`claude\` on PATH is Claude Code …` is
  removed: the refusal replaces it.

### New

- `SPHarness/docs/upgrade-notes.md`: the section `## Claude Code 2.1.354 or
  later`, D10's text. `update_harness.py` finds a move's notes by their
  titles: the title is new at the task's base (the page holds no section
  there) and is never used again for another demand.

## Design

1. `models.py`: the table, the floor and the two comments that name
   `claude-opus-5-5` and the 2.1.280 floor; the comments give the reason
   (the first build whose model catalog describes both IDs), no task number.
2. `launchers/claude.py`: `check_cli_floor` returns the refusal's text; the
   best-effort reader of `claude --version`, `_warn_if_cli_below_floor`, is
   renamed for what it now does (it returns the text, it prints nothing),
   and the stubs that patch it by name follow:
   `SPHarness/tests/launchers/conftest.py` (its two fixtures and their
   docstrings, which speak of a stderr warning) and
   `SPHarness/tests/test_setup_task.py`. `build_payload` reads the text once,
   after the agent is resolved (an unknown phase still raises before
   `claude` is spawned). With `launch`, it applies only where
   `launch_session` would be called, after the `led` block and the lookup
   of a running session, so neither resets it: the text is then both
   `refused` and `error`, the launch is skipped. Without `launch`, it joins
   `warnings`. The comment at the call names the floor, not a model ID.
3. `epic_session.py` `start`: after the "already listed" return, the text,
   when not `None`, is the `launch_error` and the `refused` of the message,
   in place of the launch; its docstring gets the fifth outcome.
4. `run_phase.py` `start`: the text, when not `None`, raises
   `_Refused("claude too old", <text>)` before any spawn.
5. `SPHarness/docs/harness.md`, the paragraph on full IDs and the floor, and
   `SPHarness/docs/led-phase.md`, the sentence that lists what
   `run_phase.py --start` refuses: say the refusal (AC-7).
6. `SPHarness/docs/upgrade-notes.md`: the section of D10; the page's opening
   sentence, which lists what a note may ask ("a page the project must
   write, a brick it must give, a setting it must change"), adds a tool that
   the machines that run the pipeline must have (AC-9).
7. Render the agents again (`render_agents.py`) and check the frontmatter.

## Acceptance criteria

- **AC-1** — The rendered agents name `claude-opus-5-6` for every `deep` and
  `frontier` agent, `claude-sonnet-5-6` for every `light` one and
  `claude-haiku-5-5` for every `fast` one, and no other ID. Verified by:
  `grep -h '^model:' .claude/agents/*.md | sort | uniq -c` after the render,
  against `models.resolve`; the existing frontmatter tests of
  `SPHarness/tests/test_render_agents.py` (model = `models.model_for` of the
  agent's class) run green.
- **AC-2** — `CLAUDE_CLI_FLOOR` is `(2, 1, 354)`; a version one below gets the refusal's text
  through `check_cli_floor`, the floor itself does not, and the text names
  the version read, the floor and `claude update`. Verified by:
  `SPHarness/tests/launchers/test_claude_launcher.py` (the floor tests,
  their literals taken from `models.CLAUDE_CLI_FLOOR`).
- **AC-3** — `build_payload(launch=True)` with `claude --version` below the
  floor: `launch_error` is the refusal's text, `launch_session` is not called,
  `message` is `Not started: <the text>.` and holds no "may have started"
  line; the same with `led=True` and a valid leader address; with a session
  of the phase recorded and listed, it is reported as running, not refused;
  at the floor, the launch goes on. Verified by: tests in
  `test_claude_launcher.py`.
- **AC-4** — `build_payload` without `launch`, below the floor: `launch_error`
  is `None`, `message` holds the refusal's text as a warning, the pin is
  written; with `claude` missing, timing out or unparseable (with or without
  `launch`): nothing refused, no warning. Verified by: tests in
  `test_claude_launcher.py` (the existing "missing CLI" and "stderr behind
  stdout" tests adapted).
- **AC-5** — `epic_session.py` below the floor: `launch_error` is the
  refusal's text, `message` holds no "may have started" line, and no session
  is launched. Verified by: a test in `SPHarness/tests/test_epic_session.py`,
  which runs the script as a process: the fake `claude` of
  `SPHarness/tests/conftest.py` learns to print a version for `--version`
  (today it prints nothing there, which reads as unreadable).
- **AC-6** — `run_phase.py --start` below the floor: exit 1 with
  `{"error": "claude too old", "detail": <the text>}`, no process spawned, the
  task's record unchanged; `--resume` on a recorded run is not refused by it.
  Verified by: tests in `SPHarness/tests/test_run_phase.py`.
- **AC-7** — `SPHarness/docs/harness.md` states that a Claude Code below
  `CLAUDE_CLI_FLOOR` is refused at a launching hand-off, at the start of an
  epic session and at `run_phase.py --start`, with what the message says;
  that an unreadable version refuses nothing; and that a hand-off without
  `--launch` only warns in its `message`. It no longer says that the check
  warns on stderr. `SPHarness/docs/led-phase.md`, where it lists what
  `run_phase.py --start` refuses, adds a Claude Code below the floor
  (`"claude too old"`), and that its `detail` says to run `claude update`.
  Verified by: named manual check, "the docs state the refusal".
- **AC-8** — With Claude Code ≥ 2.1.354, a phase's agent runs on the new
  models: `claude -p --agent sph-plan-scope-guardian --output-format json
  "Reply with the single word ok"` and the same with `sph-setup-task` name
  `claude-opus-5-6` and `claude-sonnet-5-6` in their `modelUsage`, with no
  `unrecognized_model` line. Verified by: named manual check, "live run on
  the new models", its result in the implementer's report.
- **AC-9** — `SPHarness/docs/upgrade-notes.md` holds the section
  `## Claude Code 2.1.354 or later` with D10's text, and its opening sentence
  names a tool the machines must have among what a note may ask. Verified by:
  named manual check, "the upgrade note"; and `update_harness.py`'s
  `new_notes` between the task's base and its head lists that one title (a
  command run by the implementer, its output in the report).

## Task breakdown

1. Tests first: the floor tests (AC-2), the hand-off (AC-3, AC-4), the epic
   session (AC-5, with the fake's `--version`), `run_phase.py --start`
   (AC-6) — red.
2. `models.py` (Design 1).
3. `launchers/claude.py`, `epic_session.py`, `run_phase.py` (Design 2–4) —
   green.
4. `SPHarness/docs/harness.md` and `SPHarness/docs/led-phase.md` (AC-7);
   `SPHarness/docs/upgrade-notes.md` (AC-9).
5. Render the agents, AC-1; the live run, AC-8.

Files: `SPHarness/scripts/models.py`, `SPHarness/scripts/launchers/claude.py`,
`SPHarness/scripts/epic_session.py`, `SPHarness/scripts/run_phase.py`,
`SPHarness/docs/harness.md`, `SPHarness/docs/led-phase.md`,
`SPHarness/docs/upgrade-notes.md`,
`SPHarness/tests/launchers/test_claude_launcher.py`,
`SPHarness/tests/launchers/conftest.py`, `SPHarness/tests/conftest.py`,
`SPHarness/tests/test_setup_task.py`, `SPHarness/tests/test_epic_session.py`,
`SPHarness/tests/test_run_phase.py`.
`SPHarness/scripts/next_step.py` and `SPHarness/scripts/setup_task.py` get the
refusal through `build_payload`, unchanged unless the merge of #80 calls for
it.

## Out of scope

- The reviewers' mix of models (the `frontier` comment on Fable), the haiku
  class.
- A floor check in `run_reviewers.py` (D7), or in `run_phase.py` modes other
  than `--start` (D6).

## Risks

- **This machine runs Claude Code 2.1.352**, below the new floor. Once this
  task merges, every launching hand-off, epic session start and process
  start from `main` is refused here until `claude update`. The update must
  happen **before the implement session starts**: a running session keeps
  the binary it started with, and once task 5 renders the agents, the
  sub-agents it runs (its reviewers among them) would run the new models
  degraded on 2.1.352. In any case before the merge. The orchestrator asks
  the user for it after #80 merges, with no phase running, before it starts
  this implementation (orchestrator's answer).
- Other tasks' worktrees keep their own `SPHarness/` until they merge their
  base: they launch without the refusal, and render the old models, until
  then.
- #80 changes `next_step.py`, `setup_task.py` and `run_phase.py` (D11):
  merging its base may move the call sites of the check.

## Notes for the implementer

- Wait for #80 to merge, then `git fetch origin` and merge the base before
  writing code (D11).
- Check `claude --version` ≥ 2.1.354 at the start; if not, ask for
  `claude update` (through the orchestrator) and a restart of the session
  before task 5.
- `test_build_payload_warns_on_old_cli` becomes the "without `launch`" test
  of AC-4: the text is in `message`, and it names no model, so its
  assertion on `models.model_for("deep")` goes.
- The banner test of `check_cli_floor` must keep proving that the tagged
  version wins: build the banner's version above the floor and the tagged
  one below it, both from `models.CLAUDE_CLI_FLOOR`.
- The case 2 (D10) asks nothing of a project's files, only of its machines:
  no patch is written and no trial of a project's adaptation is due
  (`docs/project/rules.md`, "Tests").
- `next_step.py`'s and `setup_task.py`'s paths go through `build_payload`:
  one test of it is enough (method's rules, "Tests"), no test per command.
</content>
