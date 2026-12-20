# HAR-23 — Remove from the harness's scripts what no real use reaches

Follow-up of HAR-12. The entries come from the issue and from its comments (HAR-13,
HAR-14, HAR-34, HAR-35, HAR-45).

## Problem

The tasks that cut the harness's tests found, in 19 scripts, lines that no real use
reaches: a flag no caller passes, an answer git never gives, a message for a machine
without git. They removed the tests of these lines, not the lines, which are now code
with no test and no use, that each reader must still understand.

Two other things were left to this issue:

- **A bug.** In `check_doc_drift.py`, a `covers:` entry that YAML reads as a mapping or
  a list (`- src/pkg/x.py: the parser`) ends the check on a `TypeError` traceback, exit
  1, and the page to correct is not named. Reproduced on this base.
- **A card that does not say what it is.** The last questions of a plan, the alignment
  check, look like any other question. Twice the user answered them all, then believed
  that the implementation had started without the check.

## Goal

Each listed entry is gone from its script, with its docstring, its `--help` and the page
that describes it, but for one kept on purpose. The doc-drift check names the page it
cannot read. Each question of the alignment check says that it is the last check, and how
far it goes.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | Every listed entry is removed, the messages for a machine without `git` or `gh` included, but for D2 and D9. The user's choice. | No real use reaches them. The harness is installed with git; such a machine gets a raw Python error instead of a sentence. | Keep the "no git" messages; decide entry by entry. |
| D2 | An entry whose removal would let a merge or a deletion go on where it stops today is kept, untested. Only one is: the clause `branch in task_base.protected(setting)` of `finish_task.py`, with a comment that says why it stays. The user's choice. | That script merges and deletes: a second guard costs nothing there. Every other entry was checked against this rule (`Design`, "Checked against D2"). | Remove it: the other half of the line refuses the same branches today. |
| D3 | The warning `Branch … has diverged from origin/<base>` of `worktree-setup.sh` is removed. The user's choice, asked on its own: it is printed, but where nobody sees it. | A branch behind its base is normal here, and GitHub reports a real conflict on the PR before the merge. | Show it in the setup's answer: it would come nearly every time, often with nothing to do. |
| D4 | Every question of the alignment check opens with `Last check before the implementation, question <k> of <n>`, in the plan and in the diagnosis; in a diagnosis that proposes no fix, with `Last check before closing the diagnosis, question <k> of <n>`. The user's request, in the issue, and their answer for the diagnosis with no fix. | Each question may be read alone, on a phone; with no fix to come, the first words would announce an implementation that never starts. | Say it in the message before the card: the card hides it. The same words everywhere: they are false when no fix is proposed. Neutral words (`Last check, question <k> of <n>`): they do not say that the implementation is still to come. |
| D5 | The words of D4 are written once, in `_planner.md.j2`, "The question", which both planners render (planner's call). A durable decision keeps its mark `**[Durable decision]**`, right after them. | The issue asks for one place. Both "starts with" rules would contradict each other without an order. | A macro in `_macros.md.j2`: it has one use today. |
| D6 | `set --by` stays, with `user` as its one value (planner's call). | The agents pass `--by user`, and it says whose decision is recorded. | Drop the flag: every prompt and page that writes it changes, for nothing. |
| D7 | One PR (planner's call). | Each removal is a few lines, read at a glance, and none depends on another. | A split by script: several PRs of the same kind of change, none riskier than the others. |
| D8 | In a phase led by another session, the orchestrator keeps the opening words of D4 when it rewords a question of the alignment check for the user. The user's choice, after the merge of the led phases. | The orchestrator rewords each question, short: the words could be lost on the way, for the user they were written for. | A follow-up issue; leave it as it is. |
| D9 | The `except OSError` around `gh label create` stays. Listed in `ensure_label`, it moved to `utils.make_label` on main while this task ran; that function is left as it is. The user's choice, when they asked for the merge of main. | `sync_project.py` calls it too, and it belongs to another task's change. | Remove it there: the second caller would lose it too. |

## Contracts

### New

- Alignment question: its text starts with
  `Last check before the implementation, question <k> of <n>`, `<k>` counting from 1 and
  `<n>` the number of questions of the check. In a diagnosis that proposes no fix (its
  exits "Superseded" and "No defect, or cannot diagnose"), it starts with
  `Last check before closing the diagnosis, question <k> of <n>`. `**[Durable decision]**`, when due, comes
  right after. A question asked again keeps its number. A check taken up again after a
  later round numbers its own questions, from 1. The offer of a follow-up issue and the
  advisory questions are not questions of the check: they neither carry the words nor
  count in `<n>`.

### Changed

- `review_ledger.py add`: an answer on stdin whose `mode` is not `verified` is refused,
  exit 1, its `key` being `mode`. `add --fallback` records the same ledger as today.
- `review_ledger.py set --by`: accepts `user` only; another value is a usage error, exit 1.
- `create_pr.py --issue`: required; without it, a usage error, exit 2.
- `check_doc_drift.py --paths`: required, else a usage error, exit 2; with no value after
  it, it still means "nothing changed". The staged diff is never read. A path, there and in
  a `Doc-OK:` line, is written with `/` and no `/` at its end; a leading `./` and an
  absolute path inside the repository are still accepted.
- `check_doc_drift.py`: a page with a `covers:` entry that is no string, a mapping or a
  list included, is in `malformed_frontmatter` (`malformed: <page>` in the text output),
  exit 2.
- `render_agents.build_render_context`: no `model` parameter, and no `model` key in what
  it returns. `render_agents.render_all`: `context` is required, and each agent's model
  always comes from `models.py`. The templates read `model` and `effort` as today.
- `launchers.claude.check_cli_floor(version_text)`: no `floor` parameter.
- `launchers.phases.UnknownPhaseError(value, known)`: no `phase` parameter nor attribute;
  its message no longer says the lookup key.

## Design

### What goes, by script

| Script | Goes |
|---|---|
| `review_ledger.py` | `_validate`: every branch on `mode == "fallback"`, since `cmd_add` validates only an answer read on stdin, never the object it builds itself. `default-skip` and `verifier` as values of `set --by`. The test for "no round" of a closed ledger (`bool(rounds) and`), in the two places that serve `followups` (`_left_behind`, `cmd_followups`); `start-round` keeps its own. |
| `issue_links.py` | `fenced_lines`: the `rstrip("\r\n")` of each line. |
| `pr_ready.py` | `_read_local`: the `except ValueError` on the count of `git rev-list`. |
| `cleanup_worktree.py` | `_abandoned_worktree_gitdir`: the `None` of `_git_common_dir`. `main`: the `except` around the prune. |
| `create_pr.py` | The run without `--issue`, and each test of `issue` that it needed. |
| `worktree-setup.sh` | The loop on the trailing `/`; the message of a missing environment; the divergence warning (D3). |
| `change_set.py` | The five clauses on an empty output of a git command that succeeded: `_changes_since`, `_fetch_head_age`, `_fetch_head_records_origin_base`, two in `base_ladder`. |
| `launchers/claude.py` | `check_cli_floor`: the parameter `floor`, the bound of nine digits; with it, the `ValueError` of `_warn_if_cli_below_floor`. `_late_render`: the JSON that is no object. `_sweep`: the two `directory is not None`. |
| `launchers/sessions.py` | `resolve_short_name`: the name `task` of an empty title. |
| `launchers/phases.py` | `UnknownPhaseError.phase`. |
| `render_agents.py` | `_current_branch`: the `except OSError`. `build_render_context`: `model`. `render_all`: no `context`, a context with no `model`, an override by value or by agent, the `except OSError` around `_discover_stems`, `OSError` in `_load_errors`. `models.class_of`, which nothing else calls, goes with them. |
| `check_doc_drift.py` | `_git_staged_paths`. `_normalize_path`: the backslashes, the trailing `/`. `_parse_frontmatter`: the line that normalizes the line ends. `_scan_docs`: the skip of the links. |
| `project_settings.py` | The `except OSError` of `base_problem`, `git_common_dir`, `main_checkout_of`, `unignored_problem` and `_name_max`. |
| `task_names.py` | `TaskNames.__setattr__`; the four `re.escape` of the prefix. |
| `task_base.py` | The `except OSError` of `_git`, with the two returns that pass its text on; the one of `gh issue edit` in `set_label`. The one of `gh label create` stays, in `utils.make_label` (D9). |
| `what_next.py` | `in_progress_branches`: the read that raises, the line with no tab. The closed blocker with no date: `an unknown date` and each `closed_at or ""`. |
| `lane_check.py` | `run`: the `except OSError` on the step summary. |
| `gate_helpers.py` | `import_base`: the absolute import with no module. |

`finish_task.py` keeps its clause (D2) and gains the comment.

A removed line takes with it what only it used: an import, a constant, a sentence of a
docstring. The lines that are not listed stay, also when they look alike (the message of
`check_project.py` when git cannot be started, the first `gh` call of `ensure_label`).

### Checked against D2

For each entry near a merge, a deletion or the gate, what happens without it:

- `pr_ready.py`: the error leaves `evaluate`, and `finish_task.py` answers `error`; no merge.
- `cleanup_worktree.py`, the common dir: the error is raised before the `rmtree`. The
  prune runs after the removal, and its error only stops more.
- `worktree-setup.sh`, the trailing `/`: the path is compared to git's list before a
  `rm -rf`. Run with and without the loop, on a plain directory and through a link, with 0
  to 3 trailing `/`: the worktree is found "already set up" each time.
- `change_set.py`: with an empty merge-base, `git diff` and `git merge-base` both fail
  (exit 128), so the answer stays `None`, which fails closed.
- `check_doc_drift.py`, the line ends: `read_text` already turns `\r\n` and `\r` into
  `\n`, so a page is read as today.
- `launchers/claude.py`, `_sweep`: the directory is never `None` for the main checkout of
  a repository; an error there is the sweep's warning line.

### The doc-drift bug

The duplicates of `covers:` are removed with `dict.fromkeys`, before the type of each
entry is checked: a mapping has no hash. The check of the types comes first.

### The alignment check

`_planner.md.j2`, "The question", gives the opening words of D4 and their order with the
mark of a durable decision; the words of a diagnosis with no fix are rendered in the
diagnosis's agent alone. `<n>` counts the questions of the whole check, not of one
card, which holds four at most.

## Acceptance criteria

- **AC-1** Every entry of the table "What goes, by script" is gone, and nothing that only
  it used is left. Verified by: manual check "entries", each row of the table read against
  the diff.
- **AC-2** `finish_task.py` still refuses a protected branch in `resolve_task`, with a
  comment that says why the clause stays. Verified by: manual check "kept clause".
- **AC-3** `add` refuses an answer whose `mode` is `fallback`, and writes nothing.
  Verified by: the case `bad_mode` of `_VALIDATION_CASES` in
  `SPHarness/tests/test_review_ledger.py`, its value now `fallback`.
- **AC-4** `add --fallback` records the round as before. Verified by: the existing tests
  of `add --fallback` in `SPHarness/tests/test_review_ledger.py`, unchanged.
- **AC-5** A `covers:` entry that is a mapping, or a list, makes the page malformed, named,
  exit 2. Verified by: `SPHarness/tests/test_check_doc_drift.py::test_malformed_covers_item_not_string`,
  with the two cases added, which fail on the base; it also asserts the line
  `malformed: <page>` on stdout.
- **AC-6** `create_pr.py` without `--issue`, `check_doc_drift.py` without `--paths` and
  `review_ledger.py set --by default-skip` are refused as usage errors. Verified by: one test
  each, in `test_create_pr.py` and `test_check_doc_drift.py` (exit 2) and in
  `test_review_ledger.py` (exit 1, the finding still open).
- **AC-7** Every question of the alignment check opens with the words of D4, in the plan
  and in the diagnosis, and a durable decision's mark follows them. Verified by:
  `SPHarness/tests/agents/test_planner_variants.py::test_every_alignment_question_says_it_is_the_last_check`,
  which reads the part "The question" of both rendered planners: the words, then the mark; the words for
  no fix in the diagnosis alone.
- **AC-8** No agent, page or test uses a removed input. `SPHarness/docs/agent-templates.md`
  no longer speaks of a context's or a caller's override of `model`. Verified by: manual
  check "no reader left", a search for each removed name in `SPHarness/`, `scripts/` and
  `docs/project/`.
- **AC-9** The rendered agents differ from the base by the alignment check alone. Verified
  by: manual check "same agents", a render on each side compared.
- **AC-10** `SPHarness/docs/adversarial-review.md`, "The alignment check", and
  `SPHarness/docs/phase-protocols.md`, "FINALIZE", say that each question of the check
  opens by saying that it is the last check and its number, without the exact words.
  Verified by: manual check "pages of the check".
- **AC-11** The pre-commit run is green. Verified by: `python SPHarness/scripts/verify.py --commit`.
- **AC-12** `SPHarness/docs/led-phase.md`, "Leading a phase", tells the orchestrator to keep the
  words that open a question of the alignment check (D8). Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py::test_the_led_phase_page_holds_its_contract`.

## Task breakdown

1. The bug: the two cases of AC-5, red, then the order of the checks in `_scan_docs`.
2. The alignment check: the test of AC-7, red, then `_planner.md.j2` and
   the two pages of AC-10.
3. The review ledger and `issue_links.py`, with the refusal of `set --by`.
4. The gate's scripts: `check_doc_drift.py`, `change_set.py`, `lane_check.py`,
   `gate_helpers.py`. `test_staged_diff_default_path_invokes_git` goes; a test of the
   refusal without `--paths` comes.
5. The names, the settings and the base: `task_names.py`, `project_settings.py`,
   `task_base.py`. In `test_task_names.py::test_prefix_in_is_ascii_case_only`, the two
   assertions on the prefix `A.B`, which no project can have, go with the `re.escape`.
6. The setup and the finish: `worktree-setup.sh`, `create_pr.py`, `pr_ready.py`,
   `cleanup_worktree.py`, the comment of `finish_task.py`, `what_next.py`. `_run_main`
   of `test_create_pr.py` passes `--issue 42` by default, and a test of the refusal comes.
7. The launchers: `claude.py`, `sessions.py`, `phases.py`.
8. The renderer: `render_agents.py`, `models.class_of`, `docs/agent-templates.md`, and the
   tests that pass a model by hand (see the notes: three of them would pass for the wrong
   reason).
9. The manual checks of AC-1, AC-2, AC-8, AC-9 and AC-10.

## Out of scope

- A line that looks like a listed one and is not listed.
- The guards against a ledger edited by hand or corrupt, which keep their tests.
- The form of the written question of a phase led by another session (#48), which carries
  the words of D4 as the question's own text.

## Risks

- No project is asked for anything new: the projects do not call these scripts, the agents
  do, and they already pass every flag that becomes required. So no `Case 2:` row.

## Notes for the implementer

- `fenced_lines` without its `rstrip`: 600,000 random lists of lines ending in `\r`, `\n`
  or `\r\n` gave the same flags. `without_fences` passes it the body of a GitHub issue,
  whose lines may end in `\r`: that use must keep working, and does.
- Mypy asks for none of the removed `None` guards: `union-attr`, `operator` and `arg-type`
  are off in `SPHarness/mypy.ini`.
- In `test_render_agents.py`, a synthetic template named after no real agent has no row in
  `models.py`, and its render now fails on that: `sph-synthetic`, `sph-x`, `sph-bad`,
  `sph-zz-broken`, `sph-outside`, `sph-inside`, `sph-sample`. Give each a real agent's name,
  or a row for its test. `test_render_strict_undefined`,
  `test_render_load_time_template_error_wrapped` and `test_render_non_utf8_template_wrapped`
  expect any `RenderError`: they would stay green on the missing row and prove nothing, so
  they must match their own message too. `test_policy_error_precedes_any_write` keeps one
  template with no row.
- A page is no longer skipped for being a link: `rglob` does not enter a linked directory.
  What is not a file is skipped: a link that leads nowhere, such as an editor's lock file
  beside an open page, would end the check on an error.
- `get_issue_from_branch` stays in `utils.py`: `context.py` uses it.
