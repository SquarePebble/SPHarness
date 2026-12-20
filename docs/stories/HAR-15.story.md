# HAR-15 — A page or workflow change selects only the tests that read it

## Problem

Before a commit, `verify.py --commit` runs the harness tests that the change set calls
for (`SPHarness/scripts/harness_select.py`). One changed file of the harness that is
not Python — a page, an agent template, a workflow — selects all 79 test modules,
because some tests read such files as text. So a one-line page change pays the whole
suite, about three minutes on the maintainer's machine, where the modules that read an
ordinary page take about 2 s (measured on a loaded machine: `Notes`). It also weighs on tasks that mix code and pages: the
change set is the whole branch's, so one page in it is enough.

This repository's own tests, `scripts/tests`, add about 78 s to any change under
`SPHarness/`, pages included.

## Goal

A changed page, agent template or installed file (workflow, command, issue form)
selects the test modules that read it, and those only. The list that says who reads
what cannot go stale in silence: a test that reads a file which the list does not give
it fails, and names itself and the file. An unknown change set, and a file that the
list does not know, still select everything. CI still runs every harness test on every
PR.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The harness keeps its own static selection, extended (the user, intake). | pytest-testmon does not track static files (its documentation, "What testmon tracks"); its maintainer says that a test's data files must be declared by hand (its issue 178), and code run in child processes, which is how many of these tests run the scripts, is an open issue (192). The hand-written list would be needed on top of it. | pytest-testmon; leaving the selection as it is. |
| D2 | The list must not go stale in silence: a test that reads a page, a template or a workflow that the list does not give it fails, naming the test and the file (the user, intake). | A forgotten reader would show only in CI, or never be noticed. | A list kept by hand with no check. |
| D3 | The check records what each test really opens, child processes and shared states included (planner's call). | It is the simplest form that meets D2: a simpler one misses readers in silence. A prototype on the whole suite works, and found a reader that a separate measure had missed (`test_harness_env.py`, through a bare interpreter). Its cost, and a cheaper way, are under `Risks`, as the user asked. | A check of the names written in the test modules: measured, it misses the readers that go through a script, and `rules.md` would match all 79 modules. |
| D4 | The list gives plain test modules per place, with no propagation through imports (planner's call). | D2's check holds each module to it, so nothing needs to be derived; the check of a test is then one lookup. The prototype that derived the list took more than ten minutes on a run that takes 20 s. | Listing helpers and following the imports. |
| D5 | All the modules that read a file are selected, the three slow ones that install the harness in a sample included (planner's call). | It is the issue's rule, "the modules that read it"; a miss costs a red CI. | Leaving the slow ones to CI: a change of `rules.md` would take about 5 s instead of 58 s. |
| D6 | A factory file outside `SPHarness/` that is not Python (`.github/`, `.claude/`, `docs/project/`, the entry files…) selects the test modules marked `project_check` (the user, after round 1). | A workflow, a command or an issue form always changes with its copy in the project, which `sync_project.py` writes: were the copy to select everything, the issue's workflow case would gain nothing. Only marked modules may read the project: `test_project_check_guard.py` enforces it, and CI runs all the others in a copy that holds no project. | Selecting everything for a factory file, as today; the copies alone. |
| D7 | A deleted file of the harness that is not Python selects everything (planner's call). | Tests also check that a named file exists, which is no read; a deletion is rare. | Recording the checks of existence too. |
| D8 | This repository's own brick, `scripts/project/verify.sh test-impacted`, no longer runs `scripts/tests` when the change set holds, under `SPHarness/`, only pages that these tests do not read (the user, intake). Measured, they read one page, `rules.md`. | Without it a one-page commit still waits about 80 s. | A separate follow-up; leaving it. |
| D9 | The check of D2 covers the harness's list only; the one page that the brick names has no check of its own (planner's call). | One name, for which a second recorder is more than it is worth; CI runs `scripts/tests` whole on every PR. | The same recording again in `scripts/tests/conftest.py`. |
| D10 | The final times, before and after, are measured once, at the end of the implementation (the user). | The figures of the planning are enough for the plan. | A measure before the first change, and another after. |

## Contracts

### New

- **C-1 — a test that reads an unlisted file fails.** Any run of `SPHarness/tests`
  (`--quick`, `--commit`, `--harness-tests`, `--full`, one node id): a test that opens
  a file covered by the list, itself, through a script it starts, or through a shared
  state, while its module is not among that file's readers, ends in an error that
  holds the module's path, each file's path, and the name of the list to change.

### Changed

- **C-2 — `harness_select.select`, what a path that is not Python selects.**
  - A file of `SPHarness/` that exists and that the list covers: its readers.
  - A file of `SPHarness/` that the list does not cover, or that no longer exists, and
    the path `SPHarness` itself (a submodule): all of `SPHarness/tests`, as today.
  - A factory file outside `SPHarness/`: the test modules marked `project_check`, by a
    module-level `pytestmark`, the one form that the guard allows.
  - These join, in one change set, the modules that its Python files select. A
    selection of half the modules or more is still all of them. Unchanged: an unknown
    change set, `SPHarness/__init__.py`, the Python files, the code docs
    (`docs/product/`), the paths that select nothing.
- **C-3 — `scripts/project/verify.sh test-impacted`**: it runs nothing, exit 0 and a
  line that says why, when every changed path under `scripts/` or `SPHarness/` is a
  file of `SPHarness/docs/` other than `SPHarness/docs/rules.md`, the one page that
  `scripts/tests` reads. Any other change under these two runs `scripts/tests`, as
  today. The path alone decides, whether the page was changed, added or deleted.

## Design

### The list (`SPHarness/scripts/harness_select.py`)

`READERS`, from a place — a file, or a directory with a trailing `/` — to the test
modules that read it as text. A file's readers are the union of the places that cover
it. The places cover `SPHarness/README.md`, `SPHarness/docs/`,
`SPHarness/install/` and `SPHarness/scripts/agent_templates/`, then the pages and
directories with readers of their own. Everything else of the harness that is not
Python (`pytest.ini`, `coverage.ini`, the requirements, `worktree-setup.sh`, the test
data…) is in no place: it selects everything, the safe default.

The prototype's content, which the check of D2 accepts on the whole suite, is under
`Notes for the implementer`.

### The check (`SPHarness/tests/_reads.py`, `conftest.py`, `_sample.py`)

- **Recording.** `_reads.py`, standard library only, installs a Python audit hook on
  `open`: a file that is not Python, opened to be read inside a harness, is added to the
  file that the variable `SPH_TEST_READS` names. A harness is a directory `SPHarness/`
  that holds `scripts/harness_select.py`, the real one or a copy in a sample: the name
  alone is not enough, since this repository's own checkout is named `SPHarness` in CI.
  An open made by `shutil`, seen in the call stack, is a copy and no read.
- **Child processes.** The same module, put as `sitecustomize.py` in a temporary
  directory first on `PYTHONPATH`, records in every Python that a test starts.
- **Shared states.** A state is built once per run, in the first test that needs it:
  its reads are kept beside it, and given to each test that takes it. So the verdict
  does not depend on the order of the tests.
- **Verdict.** An autouse fixture of the conftest gives each test its own file, and
  fails the test, at its end, for a file of the list's places that its module is not
  listed for. The recorder knows no list: the conftest alone reads it.

What it does not see, written in `quality-gate.md`: a shell or `git` that reads a file;
a Python started without `PYTHONPATH` or its site (`-I`, `-S`, `-E`); a test that only
lists a directory or checks that a file exists (`test_models.py` lists the templates and
the lane pages: it is in the list by hand); a test that copies a part of the harness out
of a `SPHarness/` directory and reads the copy (listed by hand too). No test reads a
covered file in module code today; one that did would not be seen.

### This repository's brick (`scripts/project/verify.sh`)

The brick names the pages that `scripts/tests` reads, `SPHarness/docs/rules.md` alone
today; the others under `SPHarness/docs/` no longer run these tests. The harness's project checks,
which a trial runs on its copy, do read every page, and the pre-commit run makes the
same checks on the tree for the same page. No check holds this one name to the truth
(D9): CI runs `scripts/tests` whole on every PR.

### The docs

- `SPHarness/docs/quality-gate.md`, "The selection": C-2, the list, the check and what
  it does not see; and the sentence of "The project's traces" that says that a file which
  is not Python runs all the tests.
- `docs/project/rules.md`, "The quality gate": C-3.

### Tests removed or rewritten

| Test | Proved | Still proven / why no longer |
|---|---|---|
| `test_harness_select.py::test_a_harness_file_read_as_text_selects_all_whatever_its_class` | a page or a template selects everything, whatever its class | rewritten: its readers, whatever its class; `SPHarness` itself still selects everything |
| `test_harness_select.py::test_a_file_read_as_text_selects_all` | a template, `CLAUDE.md`, the settings, a project's page or script each select everything | rewritten: the factory files in `test_a_project_file_selects_the_project_checks`, the files of the harness in `test_what_the_list_does_not_know_selects_all` |
| `test_harness_select.py::test_a_code_doc_and_a_factory_file_read_as_text_select_all` | the two together select everything | rewritten: the readers of the code docs and the marked modules |
| `test_harness_select.py::test_the_paths_of_the_tree_decide_what_is_factory` | the setting decides what is factory | rewritten: the factory file selects the marked modules, the product one nothing |
| `test_chain.py::test_the_chain_runs_on_a_project_that_holds_this_harness_alone` | in a project, a factory file changed starts the harness's tests | its stand-in module takes the mark at module level; a directory starts the project checks, and no longer its other tests |

## Acceptance criteria

- **AC-1** — On the harness's own tree, a change of `SPHarness/docs/quality-gate.md`
  alone, and one of `SPHarness/install/workflows/sph-harness.yml` alone, select exactly
  the modules that `READERS` gives each. Verified by:
  `SPHarness/tests/test_harness_select.py::test_a_listed_file_selects_its_readers_only`.
- **AC-2** — An unknown change set, a file of the harness that no place covers, a
  deleted page, and the path `SPHarness` each select all of `SPHarness/tests`. Verified
  by: `test_harness_select.py::test_what_the_list_does_not_know_selects_all` and
  `::test_an_unknown_change_set_selects_all`.
- **AC-3** — A page and a script changed together select the union of their modules.
  Verified by: `test_harness_select.py::test_a_page_and_a_script_select_both`.
- **AC-4** — A factory file outside `SPHarness/` selects the modules marked
  `project_check` and no other; a workflow changed with its copy in `.github/workflows/`
  selects its readers and these. Verified by:
  `test_harness_select.py::test_a_project_file_selects_the_project_checks` and
  `::test_a_workflow_and_its_copy_select_its_readers_and_the_project_checks`.
- **AC-5** — A test whose module is not listed fails, with the module and the file in
  its message, when it reads a page itself, when a script it starts reads it, and when
  a shared state that another test built has read it; a listed one passes, and so does a
  read of a project's `docs/` page in a checkout that is itself named `SPHarness`.
  Verified by: `SPHarness/tests/test_reads.py::test_an_unlisted_reader_fails` (three
  cases), `::test_a_listed_reader_passes` and
  `::test_a_checkout_named_like_the_harness_is_not_one`.
- **AC-6** — Every place and every module that `READERS` names exists. Verified by:
  `test_harness_select.py::test_the_list_names_files_that_exist`.
- **AC-7** — `verify.sh test-impacted` runs nothing for a change set whose only path
  under `scripts/` and `SPHarness/` is a page that `scripts/tests` does not read, and
  runs `scripts/tests` for each page that it reads, for a script and for a template.
  Verified by: `scripts/tests/test_verify_brick.py::test_the_impacted_tests_follow_the_change_set`.
- **AC-8** — `quality-gate.md`, "The selection", says what C-2 says, how to list a new
  reader, and what the check does not see; its passage on the project's
  traces agrees.
  `docs/project/rules.md` says what C-3 says. Verified by: manual check.
- **AC-9** — No contract of a script and no rule of the method loses its last test: no
  test is removed but those of the table above. Verified by: manual check of the diff.
- **AC-10** — `Notes for the implementer` gives, before (the base) and after, measured
  once at the end (D10), on one machine with no other heavy run: the time of `verify.py --commit` on a one-page change, and of
  `verify.py --harness-tests`; and whether the check of C-1
  slows the full run.
  Verified by: manual check.

## Task breakdown

1. **The list and the selection.** Files: `SPHarness/scripts/harness_select.py`,
   `SPHarness/scripts/gate_helpers.py` (the
   reading of the mark, moved there from the guard, which imports it),
   `SPHarness/tests/test_harness_select.py`, `SPHarness/tests/test_project_check_guard.py`,
   `SPHarness/tests/test_chain.py` (AC-1 to AC-4, AC-6).
2. **The check.** Files: `SPHarness/tests/_reads.py`, `conftest.py`, `_sample.py`,
   `agents/_rendered.py`, `test_reads.py`, `test_project_check_guard.py` (its small
   harness takes `_reads.py`) (AC-5).
3. **This repository's brick.** Files: `scripts/project/verify.sh`,
   `scripts/tests/test_verify_brick.py` (AC-7).
4. **The docs.** Files: `SPHarness/docs/quality-gate.md`, the docstrings of
   `harness_select.py` and of `verify.sh`, `docs/project/rules.md` (AC-8).
5. **Measure**, the base and the branch one after the other, and write the figures here
   (AC-10).

## Out of scope

- The selection for a Python change: its rule is unchanged, so a task that touches a
  widely used script still runs everything.
- Making the slow modules faster; what CI runs.

## Risks

- The check slows the full run: in two pairs of runs on a loaded machine, 190 s became
  193 s, and 192 s became 214 s, so between 1 % and 11 %. If the final measure (AC-10)
  shows more than 5 %, the implementer proposes the cheaper way to the user: the check
  on in CI's full run only, switched by a variable that `verify.py --harness-tests`
  sets. A forgotten reader would then show on the PR, not at the test's first run.
- A new test that reads a page needs one line in the list: the failure says so, at its
  first run.

## Notes for the implementer

- **A prototype** of the list and of the check ran the whole suite in a throwaway clone:
  3,063 tests pass. The list it was accepted with, each name under `SPHarness/tests/`:

  ```python
  EVERY = test_no_past_task, test_project_traces_project
  LINKS = docs/test_doc_links_resolve
  INSTALLERS = test_chain, test_check_project, test_harness_env, test_installation_project, test_update_harness

  SPHarness/README.md                        EVERY, LINKS
  SPHarness/docs/                            EVERY, LINKS, agents/test_finding_rule, docs/test_agent_dir_links, docs/test_doc_links_resolve_project
  SPHarness/docs/adversarial-review.md       agents/test_question_rule, agents/test_rule_files
  SPHarness/docs/explaining.md               agents/test_question_rule
  SPHarness/docs/implement-cases.md          docs/test_on_demand_docs
  SPHarness/docs/install.md                  test_chain
  SPHarness/docs/issue-links.md              docs/test_on_demand_docs
  SPHarness/docs/lanes/                      test_models, test_render_agents
  SPHarness/docs/method.md                   agents/test_rule_files
  SPHarness/docs/phase-protocols.md          agents/test_question_rule
  SPHarness/docs/planner-issues.md           docs/test_on_demand_docs
  SPHarness/docs/rules.md                    INSTALLERS, agents/test_{principles,prompts_match_code,question_rule,rule_files,waiting_rule}, docs/test_on_demand_docs, test_render_agents
  SPHarness/docs/split.md                    agents/test_reviewers_run_by_script, docs/test_on_demand_docs
  SPHarness/install/                         EVERY, INSTALLERS, test_sync_project
  SPHarness/install/claude-settings.json     agents/test_claude_settings
  SPHarness/install/commands/                LINKS, agents/test_prompts_match_code, agents/test_slash_commands
  SPHarness/install/commands/sph-update-harness.md   agents/test_update_harness_agent
  SPHarness/install/gitignore                test_gitignore_claude_local_settings
  SPHarness/install/issue-forms/             test_issue_templates
  SPHarness/install/workflows/               test_github_workflows
  SPHarness/scripts/agent_templates/         EVERY, INSTALLERS, every module of agents/ but test_slash_commands, docs/test_on_demand_docs, launchers/test_next_step_cli, test_base_branch_guard, test_models, test_render_agents, test_render_agents_project, test_task_names_project
  ```

  `test_models` was not in it: it lists two directories. `test_project_traces` was, for
  files of its own samples, which are no harness any more (Design). A module merged on
  `main` meanwhile may miss: the check names it.
- **The check's own pitfalls.** The test's module is `request.module.__name__`: a node id
  has no `SPHarness/` in the debugging command, and the guard refuses `node.path` in the
  conftest. The two variables are set by a `MonkeyPatch` of the fixture's own: three tests
  undo `monkeypatch` midway. The conftest imports `harness_select`, so a change of that
  file now selects every test: the list decides the verdict of each.
- `test_verify.py` pins the reason given for a page that does not exist in its tree
  (`… changed: the harness tests read it as text`).
- **Pitfalls the prototype met.** `harness_select` is imported again for each test (the
  conftest purges the scripts' modules): a cache there does not last. `rendered_root()`
  of `agents/_rendered.py` stays once per worker, since a test reads its path: it keeps
  and gives back its reads without `built_state`.
- **The times of the planning were all taken on a loaded machine**: 10 cores, a load
  average of 9 to 15 before each run, other tasks at work, though under the machine's
  lock. They are orders of magnitude; AC-10 gives the final ones. With the prototype:

  | Run of the harness's tests | Time |
  |---|---|
  | everything, without the check | 165 s, 190 s, 192 s |
  | everything, with the check | 179 s, 193 s, 214 s |
  | an ordinary page (6 modules) | 2.5 s, with two runs out of eight near 15 s, one of them without the check |
  | `rules.md` (18 modules) | 58 s |
  | the workflow (9 modules) | 73 s |
  | a template (25 modules) | 58 s |
  | this repository's `scripts/tests` | 78 s, 100 s |

- **The gain on past tasks**: the whole change set of each task merged since the
  harness's adoption, the adoption included (24), put through the prototype with
  today's tests. 20 ran everything; 8 of them would have run a part: HAR-3, HAR-18 and
  HAR-32 (7 modules), HAR-36 (24), HAR-20 and HAR-25 (30), HAR-24 (34), HAR-5 (35). The
  12 others still run everything: 8 for their Python files or a selection of half the
  modules or more, 3 for a file that no place covers, 1 for a deleted file. The 4 that
  ran less than everything do not change. In time, one of the 8 was
  run: HAR-36's 24 modules took 67 s, where everything took 179 s just before. The
  three of 7 modules should take a few seconds; that, and the four others, were not
  timed.

### The final times (AC-10)

Taken once, one after the other, under the machine's lock, on 10 cores whose load average
was 12 to 16 throughout (other tasks' sessions, no other heavy run). The base is `main`
at `dd0b7e8`, the branch holds it.

| Run | Before | After |
|---|---|---|
| `verify.py --commit`, one line added to `quality-gate.md` | 255 s: all 82 modules, and `scripts/tests` (75 s) | 6 s: 6 modules, and no test of `scripts/tests` |
| `verify.py --harness-tests` | 240 s | 224 s; 218 s with the check of C-1 taken out |

The check adds about 3 % to the full run (4 % on its pytest part, 206 s against 199 s):
below the 5 % of `Risks`, so it stays in every run. One run of each: the base being slower
than the branch says that the machine's noise is larger than that difference.

In each full run, and in the page run of the base, one test failed, the same one before
and after: it does not stand the variable `GH_REPO`, which the measuring script set (D-1).

## Follow-ups

### Found during implementation

- D-1 — A test of the harness fails when `GH_REPO` is set — `test_harness_env.py::test_run_without_the_packages_or_the_environment_the_check_of_the_project_goes_on`
  hands the caller's environment to `check_project.py`, which then asks GitHub for the labels:
  another line is skipped than the one it expects. Free.
