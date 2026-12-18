# HAR-4 — SPHarness/ is the product of the harness's own repository

Issue: #4 · Lane: `feature-factory` · Base: `main`

## Problem

`SPHarness/` is one of the harness's own places (`FACTORY_PLACES` of
`SPHarness/scripts/targets.py`): it is classed `factory` in every
project, and the setting `paths` may not list it. That is right in a
project that uses the harness as a tool. In the harness's own
repository it is wrong: `SPHarness/` is what is delivered, through the
branch `release`, to every project. Today every task here is a factory
task, so a bug of the harness skips the diagnosis and the failing test
of the `bug-product` lane, a change of `SPHarness/` never counts as
shipped (the finish never suggests a release), and the labels
`target:product` / `target:factory` mean nothing here.

## Goal

A project can say in its settings that `SPHarness/` is its product: it
lists `SPHarness/` under `paths.shipped`. This repository does.
`SPHarness/` then classes `product` and shipped, every reader of the
classes follows, and the harness's other places (`.sph/`, `.claude/`,
`docs/project/`, `AGENTS.md`, `CLAUDE.md`, `.gitmodules`) keep their
class. Nothing changes for a project that does not list it.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | It is said by listing `SPHarness/` (or `SPHarness`) under `paths.shipped`; no new setting key. | The issue asks for the smallest form; a new key would add a reader, a default and a doc section for one boolean that the list already expresses. | A setting of its own (`"harness_is_product": true`). Listing each directory and file below `SPHarness/` under `shipped`, which the rule allows today with no code change: a new one would stay `factory` in silence, `factory_paths` would still hold `SPHarness/` (the two implement agents' scopes would overlap), and nothing would trigger the `check_project.py` note. |
| D2 | `SPHarness/` may be listed under `shipped` only; under `product`, `factory` or `neutral` it stays refused, with a message that says it may be listed only under `shipped`. Every other harness place stays refused in every list, `shipped` included. (planner's call) | What `release` delivers is all of `SPHarness/`: it is shipped, not only product; one allowed form keeps the rule one sentence. | Allowing it under `product` too. |
| D3 | The release that the finish will now suggest here, and the publication to `release`, are not built by this task: HAR-2 (#2, running) writes them. No new issue. | The user's answer: #2 already covers this repository's release step and the publication. Until it lands, the suggested `/sph-release` is refused with a message that names the missing brick. | Building them here; silencing the suggestion meanwhile. |
| D4 | The harness tests' selection treats a non-Python path of the harness (`SPHarness` or below `SPHarness/`) as calling for all of `SPHarness/tests`, whatever its class. (planner's call) | Today it relies on the path being `factory`; once `SPHarness/` is product here, a change of a page or a template would run no harness test, though the tests read them as text. | Keeping the class-based rule, and losing those runs in this repository. |
| D5 | `check_project.py` prints the note whenever `shipped` lists `SPHarness/`, this repository included; it does not try to tell the harness's own repository from a project. (planner's call) | A project may hold the harness as a plain directory, not a submodule: no test tells the two apart reliably. A note costs one line and fails nothing. | Detecting "the harness's own repository" (no submodule, a remote name) to stay silent here. |
| D6 | The setup's lane wording, in every project, describes both targets by their paths (`product` under `product_paths`, `factory` under `factory_paths`), and names the four lanes "product bug, product feature, factory bug, factory feature" — no "harness" for `factory`. The user's choice (round 1). | In this repository the harness is the product: "the development harness" and "harness bug" steer the setup's guess to `factory`. Paths are right in every project; elsewhere the guess stays what it is. | Changing the wording only where `shipped` lists `SPHarness/` (a render variable and a branch in the template); leaving it, with only `docs/project/rules.md` saying so. |
| D8 | The two factory issue forms describe `factory` as the tools the project is developed with (its scripts, checks and workflows), no longer "the development pipeline (its agents, …)": in the originals, `SPHarness/install/issue-forms/`, for new projects, and by hand in this repository's copies, `.github/ISSUE_TEMPLATE/`. Existing projects keep their forms: the sync writes a form only when it is missing. The user's choice (round 1). | A harness bug filed from a form, from the phone for instance, would otherwise still land in `factory` here. | Leaving the forms, with `docs/project/rules.md` saying to use the product forms here; a follow-up. |
| D7 | Readers that only call `Classes.classify` / `Classes.is_shipped` (lane check, `create_pr.py`'s Lane note, doc drift, the finish) get no code change; the split reads labels, not classes, and is untouched. The finish gets one test, since the release suggestion is the issue's purpose. (planner's call) | They follow the classifier by construction; a test per reader would repeat the classifier's tests. | A new test in each reader's module. |

## Contracts

### New

- **Setting `paths.shipped` may hold `SPHarness/`** (or `SPHarness`,
  the trailing `/` meaning nothing). Then `SPHarness` and every path
  below it classify `product`, and `Classes.is_shipped` is true for
  them, unless a closer entry below it says otherwise (the existing
  "closest entry decides" rule).
- **The refusal of `SPHarness/` outside `shipped`**: listed under
  `product`, `factory` or `neutral`, it raises `SettingsError` (exit 2,
  `bad project settings` where the scripts already stop) with the text
  `paths: <list>: "<entry>" is one of the harness's own places, which a setting lists only under shipped`.
  Every other harness place keeps today's message
  (`… is one of the harness's own places, which no setting lists`), in
  every list.
- **`check_project.py` note**: when `shipped` lists `SPHarness/`, one
  line of kind `note` whose thing is `.sph/settings.json` and whose text
  says that `SPHarness/` is then the project's product, which only the
  harness's own repository has a reason to say. It changes neither the
  count of missing items nor the exit status.

### Changed

- **Render variables `factory_paths` / `factory_staged`**: when
  `shipped` lists `SPHarness/`, they no longer hold `SPHarness/`
  (`product_paths` / `product_staged` hold it, through `shipped`).
  Unchanged otherwise.
- **Harness test selection (`harness_select.select`)**: a non-Python
  path that is `SPHarness` or below `SPHarness/` selects all of
  `SPHarness/tests` whatever its class (D4). Every other rule unchanged.

## Design

1. **`project_settings.paths` / `targets.paths`.** The reserved places
   stay as they are; `SPHarness/` is accepted in the `shipped` list
   only, and refused in the others with the message of Contracts. The
   check stays in `project_settings.paths`, which already names the
   file in its errors; `targets.paths` tells it which place `shipped`
   may hold (the module imports no sibling). The stub of that function
   in `SPHarness/tests/conftest.py` follows its signature.
   `targets.Classes` needs no new rule: the listed entry is as close as
   the harness's place and the setting's entry replaces it (today the
   setting's entries are applied after the places).
2. **`render_agents.py`.** `factory` = the harness's places, minus
   `SPHarness/` when `shipped` lists it, then `factory` of the setting.
3. **`harness_select.py`.** The "non-Python factory path → all" rule
   becomes "non-Python factory path, or non-Python path of the harness
   (`SPHarness`, `SPHarness/…`) → all". Its docstring says so.
4. **`check_project.py`.** `_settings` adds the note of Contracts after
   reading `paths`.
5. **Unchanged readers** (D7): `lane_check.py`, `create_pr.py`,
   `check_doc_drift.py`, `finish_task.py`, `split_task.py`.
6. **This repository.** `.sph/settings.json`: `"shipped": ["SPHarness/"]`,
   the rest as today. `python SPHarness/scripts/targets.py` then gives
   `product` for `SPHarness/…` and `factory` for `scripts/`, `.github/`,
   `docs/project/`, `.sph/`, `.claude/`, `AGENTS.md`, `CLAUDE.md`.
7. **Docs.**
   - `SPHarness/docs/rules.md`, "Lanes": where the harness completes
     the setting with its own places, a pointer to the one exception
     that `settings.md` states.
   - `SPHarness/docs/settings.md`, `paths`, "The harness's own places":
     the one exception and its reason (the harness's own repository ships
     `SPHarness/`; only under `shipped`) and that `check_project.py`
     notes it; "What reads it" unchanged.
   - `SPHarness/docs/agent-templates.md`, row `factory_paths`: minus
     `SPHarness/` when the setting ships it.
   - `SPHarness/docs/lane-model.md`, "`SPHarness/tests/` is factory":
     except where the project lists `SPHarness/` as shipped.
   - `SPHarness/docs/quality-gate.md`, "The selection": D4's rule.
   - `SPHarness/scripts/agent_templates/sph-setup-task.md.j2`: D6, in
     its three places (the description of the two targets, the example
     of a request that names its lane, the four lanes offered when the
     user changes the lane).
   - `SPHarness/install/issue-forms/bug-factory.yml`,
     `feature-factory.yml`, and this repository's copies in
     `.github/ISSUE_TEMPLATE/`: D8 (their `name` and `description`).
   - `docs/project/rules.md`, "Lanes": replaces the line "here every task
     is a factory task" with what each lane means here — `product` is
     all of `SPHarness/`, the agent prompts included (a harness bug goes
     through diagnosis — a bug in a prompt that no test can reproduce
     takes the diagnosis's accepted fallback; a merge of it suggests a
     release), `factory` is this repository's own tools
     (`scripts/`, `.github/`, `docs/project/`, `.sph/`).
   - `docs/project/rules.md`, "The quality gate": the product's tests
     here are the harness's own, so the pre-commit run measures no
     coverage of the changed lines; the full run, in CI, holds
     `SPHarness/scripts` to its floor. (The product implement agent is
     told that the gate covers every changed product line; here that is
     the floor.)

## Acceptance criteria

- **AC-1** A tree whose `shipped` lists `SPHarness/` (or `SPHarness`)
  classifies `SPHarness`, `SPHarness/scripts/verify.py` and
  `SPHarness/docs/rules.md` as `product`, shipped; `.sph/`, `.claude/`,
  `docs/project/`, `AGENTS.md`, `CLAUDE.md`, `.gitmodules` keep
  `factory`, `docs/product/` `product` (not shipped), `docs/stories/`
  `neutral`; an entry below `SPHarness/` in another list still wins for
  its paths. Verified by: `SPHarness/tests/test_targets.py`.
- **AC-2** A tree that does not list it classifies every harness place
  as today. Verified by: the existing classification tests of
  `SPHarness/tests/test_targets.py` (`test_classify_the_samples_paths`,
  `test_the_harness_places_need_no_setting`,
  `test_a_release_ships_the_listed_paths_only`), unchanged and passing.
- **AC-3** `SPHarness/` listed under `product`, `factory` or `neutral` is
  refused with the message of Contracts; every other harness place,
  listed under any of the four lists, `shipped` included, is refused
  with today's message. Verified by: `SPHarness/tests/test_targets.py`.
- **AC-4** With the entry, the render's `product_paths` holds
  `SPHarness/` and `factory_paths` does not; without it both are as
  today. Verified by: `SPHarness/tests/test_render_agents.py`.
- **AC-5** A change set holding a non-Python path below `SPHarness/`
  selects all of `SPHarness/tests`, with and without the entry. Verified
  by: `SPHarness/tests/test_harness_select.py`.
- **AC-6** The finish suggests a release after a merge whose diff holds
  a path below `SPHarness/` when the main checkout's `shipped` lists it,
  and not when it does not. Verified by:
  `SPHarness/tests/test_finish_task.py`.
- **AC-7** `check_project.py` prints the note when `shipped` lists
  `SPHarness/`, none otherwise, and its exit status does not change
  with it. Verified by: `SPHarness/tests/test_check_project.py`.
- **AC-8** This repository's `.sph/settings.json` lists `SPHarness/`
  under `shipped`;
  `python SPHarness/scripts/targets.py SPHarness/scripts/verify.py scripts/project/verify.sh docs/project/rules.md .sph/settings.json`
  prints `product`, `factory`, `factory`, `factory`. Verified by: that
  command.
- **AC-9** The docs of Design item 7 say the rule: `settings.md` states
  the exception and its reason, `rules.md` points to it, `agent-templates.md`, `lane-model.md`,
  `quality-gate.md` and the setup template match the code, the factory
  issue forms (originals and this repository's copies) say D8's words,
  and
  `docs/project/rules.md` "Lanes" says what each lane means here and
  "The quality gate" how the product's coverage is held here.
  Verified by: manual read in the code review, and
  `SPHarness/tests/docs/test_doc_links_resolve.py`.
- **AC-10** The pre-commit run is green. Verified by:
  `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. `SPHarness/scripts/project_settings.py`, `SPHarness/scripts/targets.py`,
   the stub in `SPHarness/tests/conftest.py`, and their tests (AC-1,
   AC-2, AC-3). In the refusal test of `test_targets.py`, the cases
   `SPHarness/` and `SPHarness` move to the new message; the other places
   keep theirs.
2. `SPHarness/scripts/render_agents.py` and its test (AC-4).
3. `SPHarness/scripts/harness_select.py` and its test (AC-5).
4. `SPHarness/tests/test_finish_task.py` (AC-6).
5. `SPHarness/scripts/check_project.py` and its test (AC-7).
6. The docs, the setup template and the factory issue forms (AC-9).
7. Last: `.sph/settings.json` and `docs/project/rules.md` (AC-8).
8. The pre-commit run (AC-10).

## Out of scope

- Moving an open task from one lane to the other (this task stays
  `feature-factory`).
- Changing what the lanes do.
- This repository's release step and the publication to `release`: #2.

## Follow-ups

- HAR-2 (#2, already filed and running): this repository's release
  step and the publication of `SPHarness/` to `release`. Once this task
  lands, the finish suggests `/sph-release` after every merge that
  changes `SPHarness/`; if #2 publishes by a command of its own rather
  than `/sph-release`, it should make the suggestion point to it.

## Risks

- This task's own PR touches `SPHarness/` and, with its last step,
  classes it `product`: the lane check and the PR's Lane note report a
  crossing for this `factory` task. Expected; it warns only.

## Notes for the implementer

- Change `.sph/settings.json` last (Task 7): a render of the agents in
  this worktree after it takes `SPHarness/` out of the factory implement
  agent's edit scope and `git add` line.
