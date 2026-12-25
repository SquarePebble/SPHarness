# Audit of the harness, 24 December 2026

## Summary

The harness keeps its rules, but it spends most of its context on rereading. The audit reports 42 defects, 4 of them serious in their case, and one structural expense: the 123 phase sessions of one week weigh about $1,480 API-equivalent, mostly in cache reads.

| Rank | Finding | Measure |
| --- | --- | --- |
| 1 | T1 — The review is driven in the implementation's context | 229K tokens reread on each of the 69 requests that follow the PR; 69% of the main thread's cost |
| 2 | W1 — Review rounds 3 and later fix almost nothing | 38% of rounds, 10 fixes out of 294 |
| 3 | B11 — A release can publish commits that were not in the dry run | No check of the head after the trial step |
| 4 | T4 — The session that leads an epic has no context cap | 1,229 requests at 508K tokens on average for epic 47 |
| 5 | W13 — The tests freeze the text of prompts and pages | 33 template commits out of 33 had to change a test |
| 6 | T3 — The planners load 42 tools that are never called | 27K tokens per request, 0 calls in 70 sessions |
| 7 | B1 — A task cannot be resumed from another machine | The branch is recreated from the base instead of from origin |
| 8 | B16, B19 — The review ledger crashes or empties itself on an unexpected byte | Strict decoding, non-atomic write |
| 9 | T9 to T13 — Pages of 30 to 42 KB are loaded without need | `adversarial-review.md` in 41% of implementations; half of `rules.md` is aimed at whoever changes the harness |
| 10 | B26 — A test takes the machine's real lock | Up to 45 minutes of waiting |
| 11 | T2 — A review round costs the main thread 21 requests | 5 of them wake-ups with no action |
| 12 | D11 to D22 — The plumbing exists in several copies that have diverged | 5 ways to run git, 4 atomic writes |

**What is sound.** The rules of the review loop, the rosters, the round cap and the four lanes are coded as the pages describe them. No link is broken and every option cited exists. The test suite is green, stable and isolated from the network. The launcher carries no stale path, and the hooks cost no tokens. The copies installed in this repository are identical to what `sync_project.py` would write.

**Where to start.** B11, B16, B19 and B26 first, then removing `Artifact` and adding the `concurrency` group in CI, which each take a few lines.

## Scope and method

The audit covers all of `SPHarness/` (50 Python scripts, the setup shell script, 21 agent templates, 21 pages, the installation files and 100 test files), the tools specific to this repository (`scripts/`, the workflows), the 39 review ledgers, epic 47 and 206 local Claude Code transcripts.

Seven independent reviews each read one domain in full: review loop, sessions and launcher, life cycle of a task, quality gate and installation, epics, tests, pages. Each finding that was kept was then reread in the code at the line cited. A finding marked « replayed » was reproduced on imported functions or in a trial git repository; « reading » means established from the code alone; « plausible » depends on a behavior of Claude Code or of GitHub that was not tested.

Nothing was changed in the repository, no pipeline script was run for real and no call to GitHub was made. The test suite was run directly by `pytest`. Two side effects: `.pyc` files ignored by git, and the date of `~/.cache/sph/verify.lock`, touched by the test described in B26.

Three limits to keep in mind:

- The costs are API-equivalents, useful for comparing, not a subscription bill.
- Here the harness is the product. Tasks read its own pages and its large files, so T7, T9 and T10 would weigh less in a project that uses it.
- The transcripts cover one week and a single workstation.

## Bugs

The defects are sorted by domain, then by severity. Each one was reread in the code; the note in parentheses says how it is established.

### Life cycle of a task: setup and finish

**B1 — A task branch that exists only on origin, or is ahead of origin, cannot be resumed** (high in that case; git mechanics replayed in a trial repository). Without a local branch, `worktree-setup.sh` always creates the branch from `origin/<base>`, even when `origin/<branche>` exists; the divergence check then refuses (« origin/… has commits not in local »). With a local branch that is behind, the first try fails and the second answers « already set up »: the session starts on a stale worktree, without a warning. Yet `lead-epic.md` describes this case: « the task is at work on another computer ». Lead: create from `origin/<branche>` when it exists, and advance with `--ff-only` when the local branch is an ancestor of it.

**B2 — The cause of a late setup failure does not reach the user** (medium; reading). `setup_task.py` takes `stderr`, otherwise `stdout`. But 25 `Error:` messages of the script go to `stdout`, and `stderr` is never empty after `git worktree add` (« Preparing worktree… »). The `detail` shown is therefore that git line, without the error or its remedy. Lead: all `Error:` blocks on `stderr`.

**B3 — Resuming a partial worktree is refused as soon as the repository holds a stash, wherever it is** (medium; replayed). `git stash list` applies to the whole repository, and removing a worktree removes no stash: the guard protects nothing and blocks every relaunch. Lead: remove this test.

**B4 — The finish picks the PR without the fork filter** (medium on a public repository; reading). `finish_task.find_pr` runs its own `gh pr list`, whereas `utils.prs_of` excludes the PRs coming from a fork, where anyone can name a branch `<prefix>_42`. Such a PR, if newer, would be the one the finish evaluates. Lead: call `prs_of`.

**B5 — The finish never deletes the merged local branch, and a later setup reuses it** (medium; observed). This repository keeps 39 local `HAR_*` branches, all merged. A `/sph-setup-task` on a closed or reopened issue opens the worktree on that old tip, where the old story already exists, and pushes it again to origin. Lead: `git branch -d` after the merge; the setup warns on a closed issue.

**B6 — Four defects of smaller reach.**

- Rebuilding a worktree resets the local branch to the tip of origin without checking whether unpushed commits remain (`worktree-setup.sh`, lines 523 to 534).
- `git ls-remote --heads origin <branche>` also answers for `refs/heads/<x>/<branche>`: `finish_task.py` line 367 and `worktree-setup.sh` line 626. The exact form, `refs/heads/<branche>`, is already used at line 524.
- After a `gh pr merge` that exits 0, the PR is taken as merged. On a base with a merge queue, the finish would announce « merged » and then delete the branch (plausible, not replayed).
- `context.py` returns `pr_number: null` when GitHub could not answer, as it does when there is no PR; for links, the same script knows how to say `unknown`.

### Epics and links between issues

No serious defect in this domain: the code follows its docstrings almost everywhere.

**B7 — An open blocker in another repository is silently ignored** (medium; replayed on a fabricated node). `issue_links.py` keeps only the blockers of the same repository. `what_next.py`, `setup_task.py`, `context.py` and `epic_state.py` therefore treat the issue as free. A blocker the token cannot see is treated the opposite way: it blocks, with a warning. Lead: count it as a hidden blocker, or write in `issue-links.md` that it never blocks.

**B8 — The setting `epic_phases: "processes"` is applied by no script** (medium; reading). Only `epic_state.py` reads it, to display it. In quota mode, `setup_task.py <T> --led` starts a session; only an agent that remembers what `led-phase.md` says turns it into a process. API mode, for its part, is applied in the code (`account == "credits"`). Lead: have the `--led` launch return `run` without starting a session when the setting is `processes`.

**B9 — The free text of the ledger goes through shell arguments, and the pages contradict each other on quoting** (medium; reading and data). `planner-issues.md` requires single quotes and a heredoc; `epics.md` shows `--title "<title>" --body "<text>"`, where a backtick or a `$(…)` would be executed; `lead-epic.md` says nothing for `ask --original`. In the real ledger, 55 of the 56 `original` fit on one line, while a phase's question takes several: the field « the one question as the phase sent it » holds a rewording. Lead: `--original-file` or standard input.

**B10 — Three defects of smaller reach.**

- `epic_ledger.py next --after` never returns `null` when two questions remain `for-user`: it alternates between them (replayed).
- A repeated question is recognized only by its exact text; the same one, retyped with different line breaks, creates a second entry (replayed).
- The ledger is never reconciled with the state of the tasks: after the commit « the epic is over » of epic 47, there remain one open to-do on a merged task and five orders « in force ».

### Quality gate, installation and release

**B11 — A release can publish commits that the approved dry run did not contain** (high in that case; replayed in a trial repository). `release.py` compares the head with the dry run's before the release step, never after. Here that step is the trial on the projects, which takes a while. If a task finish merges a PR during that time, `finish_task.py` advances the main checkout by `merge --ff-only` (only `VERSION` is modified there, so git accepts), then `publish()` commits the version on top, pushes and sets the tag. The release ships a PR that was absent from the dry run and that the trial did not see. If the merge comes from another machine, the push of the base is refused and the version commit stays local. Lead: check the head again after the step, push base and tag in one `git push --atomic`.

**B12 — A failed publication does not show** (medium; reading). `checks.workflow` is read right after the tag push, when the workflow is barely starting: it is always `pending`, and the outcomes `passed` and `failed` are unreachable. The name `release.yml` is hard-coded, and `--state` cannot reread the state later. If the workflow's check fails, `main` keeps the version and the tag, the `release` branch does not move, and nothing says so.

**B13 — A badly written `covers:` entry takes the doc out of the drift check, silently** (medium; replayed). A typo, a `./` prefix or a path outside the product give a mere warning, emitted before the existence test. In `verify.py --commit`, the output of the check is thrown away when it passes: the author never sees the warning. Lead: normalize the entry, report every nonexistent path, show the warnings even on `PASS`.

**B14 — A project that has a module named like a harness script fails on every PR** (medium; reading). `tests/test_verify_project.py`, a project check, forbids the harness from importing a module name of the project. But the harness imports its own scripts by their bare name (`import utils`). A project with `scripts/utils.py`, `scripts/release.py` or a `models/` package is therefore red in CI, and neither `check_project.py` nor `install.md` says so.

**B15 — Three defects of smaller reach.**

- In this repository, `verify.sh test-impacted` runs nothing for a PR that touches only `.github/workflows/release.yml`, although `scripts/tests/test_release_workflow.py` reads that file: green locally, possibly red in CI.
- A worktree's dependencies are installed in the environment shared by the main checkout and all the other worktrees, before the merge (plausible).
- `sync_project.py` announces « Exit 2 on a stop … and nothing is written », but a failure during the writing exits with 2 after having written the first files.

### Review loop

The rules of the loop are faithfully coded: the triage table, the rosters, the cap and the state transitions match `adversarial-review.md`.

**B16 — A non-UTF-8 byte in a diff crashes `consolidate`** (high for a project that tracks a text file in Latin-1 or cp1252, no effect here; replayed). `review_ledger.py` decodes git's output as strict UTF-8, and `main` catches only `LedgerError`: the command exits with a Python traceback, without JSON. `add --fallback` requires a consolidation, so the round can no longer be recorded and « Try again » fails every time. `change_set.py` already decodes with `errors="replace"`. Lead: the same decoding, and a general safety net in `main`.

**B17 — A reopened finding is triaged as if it were new** (medium; replayed and seen in the data). When the finding verifier says `STILL-PRESENT`, the state goes back to `open` and triage ignores the decision already taken. Either the user is asked again: finding F-006 of HAR-34 went through their questions three times. Or, from round 3 on, the « fix » they had chosen is replaced by a drop by default, and `next-round` answers `done` with a fix half in place. Lead: re-accept by default a finding whose last decision is an agreement of the user.

**B18 — `next-round` does not return the option the user chose** (medium; replayed). `fix-then-review` returns the `note` of the finding verifier, with both possible fixes; the choice is written only in `history`. Out of 78 user decisions in the ledgers, 75 are an agreement that carries an option. A resumed or compacted session can apply the other fix. Lead: add the last decision to the findings returned.

**B19 — Two defects of smaller reach.**

- `save` writes the ledger without an atomic write: an encoding error in the finding verifier's answer left it at 0 bytes (replayed). `utils.atomic_write` exists, and four other scripts use it.
- `add` takes `source`, `severity` and `where` from the copy retyped by the finding verifier, not from the consolidation it holds. A badly copied `source` changes the author of the finding and lifts the guard « no scenario, therefore nice-to-have » (replayed).

### Sessions, launcher and API mode

No serious defect in this domain. Every option the launcher passes to `claude` exists in the installed version (2.1.357), and no stale launch path is lying around.

**B20 — An API mode that the user ordered stops on its own** (medium; replayed). `api_mode.py` does not remember who set the mode. After a `set credits` with a healthy quota, it is enough for the quota to go into strain and then come back for `check` to answer `mode: subscription`. `led-phase.md` says this mode « lasts until they say otherwise », and a test of the repository asserts the code's behavior. One of the two is wrong.

**B21 — An unrecognized session ledger is replaced by an empty ledger at the next handoff** (medium; mechanism replayed). `sessions.py` requires exact key sets; otherwise `load` warns on `stderr`, returns an empty ledger, and the caller saves it. Each worktree runs its own copy of the scripts: the day a merged task adds a key, the first handoff of an older worktree erases sessions and runs. `api_mode.py` and the finish, for their part, refuse and keep the file.

**B22 — A launch that takes more than 60 seconds but has started is followed by a second session** (medium; plausible). A plain `--launch`, with no session recorded for the phase, does not read the list of sessions. The « Try again » takes the same path and starts a second session in the worktree, the case `harness.md` dreads (« both commit »). Only an instruction in the prompt prevents it.

**B23 — A leading session that has done `/clear` can no longer lead** (medium; plausible). `leader_address` recognizes itself by `sessionId` alone, whereas the two other « is it me » tests of the same file add the job's directory, precisely because of `/clear`. Every `--led` launch is then refused by « this session has no name ».

**B24 — Two different rules decide that credits are refused** (medium; reading). For a phase, `run_phase.py` relies on the statuses of `quota.py`. For a reviewer, `run_reviewers.py` takes any error status as a refusal: a 400 (prompt too long) or a 529 sends the reviewer back to the subscription and puts the credits to rest for one hour for all tasks.

**B25 — Two defects of smaller reach.**

- `--fresh` leaves the stopped job of the phase listed under the same name; an answer sent by name can wake the old one (plausible).
- An archiving notice is shown only once, to the first session that sweeps, which may be that of another task (plausible).

### Tests

The suite is green and stable: 3,633 tests, five full runs with no failure or flakiness, 191 seconds in parallel on 10 cores. Nothing reaches the network, a real `claude` or `~/.claude`.

**B26 — A test undoes all the guards and takes the machine's real lock** (high for whoever runs this file alone; replayed). In `test_verify.py`, `test_the_bricks_get_the_merge_base_and_the_real_change_set` calls `monkeypatch.undo()`, which removes what the ten autouse fixtures had set (lock path, fake `claude`, sessions directory, `HOME`), then runs `verify.main(["--commit"])`. With `verify.py --quick` on this file, the test waits for any heavy run of another worktree, up to 45 minutes, and registers itself as holder in `~/.cache/sph/verify.lock`. Lead: the markers `real_task_names`, `real_task_base` and `real_paths`, provided for this.

**B27 — The « no past task » guard rejects common technical words** (medium; replayed). `SHA-256`, `ISO-8601`, `HTTP-2`, `S3`, `PEP8`, `CVE-2024-1234` or `#1` in a page or a comment are taken for the citation of a past task. The exception list has six words. Lead: target only the forms the method produces (`F-`, `AC`, `D<n>`, `<PREFIX>-<n>`, `PR #n`).

**B28 — A test commits under the developer's global git configuration** (medium; replayed). With `commit.gpgsign = true` and a gpg that cannot sign, `test_check_doc_drift.py` fails; with a valid key it signs on every run. 13 other places do `git init` without isolation. `scripts/tests/conftest.py` already isolates every test.

**B29 — The coverage figure does not see `update_harness.py`** (medium; replayed). It shows 21.7% for this script, although 8 tests exercise it for 35 seconds: they run the trial project's copy, under another path. This script accounts for 64% of the uncovered statements; the measured total is 94.3% (floor 90), and would be 97.9%. The floor would not see these tests being deleted.

**B30 — Four defects of smaller reach.**

- `test_base_branch_guard.py` rejects any `"main"` between quotes in a script, including `{"main": str(main_dir)}`.
- `test_harness_env.py` runs the machine's real `gh` (`gh label list`).
- An interrupted run of `test_run_phase.py` leaves detached `run_phase.py` processes.
- `launchers/conftest.py` redefines the root's autouse fixture with an older copy.

## Inconsistencies

The names are right everywhere: 0 broken links, 137 section references out of 137, every option, macro and test file cited exists. The contradictions are about behavior: who asks what, when, and under which word.

### Between pages, or between a page and a prompt

**I1 — The red test of the bug lane is run by a command that does not exist here.** `lanes/bug-product.md` asks « Run each one red with `pytest <file>::<test> -v` », and `sph-review-regression-proof` checks this form. But `rules.md` makes the quality gate the only way to run tests, and `pytest` is not on the PATH of this repository. The implementation prompt, for its part, gives the form that works (`.sph/venv/bin/python -m pytest … --confcutdir=SPHarness/tests`). Lead: `verify.py --quick <id du test>` in the page and in the reviewer.

**I2 — Missing lane label: stop, or carry on and set the label.** `rules.md`, « Lanes »: the agent stops and asks the user to set the label. `phase-protocols.md`: the planner asks, then sets the label itself. The prompt: « This phase can go on without them », followed by `gh issue edit`. Lead: `rules.md` says what the prompts do.

**I3 — « Nothing is committed before the user has answered » is false for a led plan.** `adversarial-review.md` asserts it for the alignment check; `led-phase.md` has the story committed and pushed before asking that same check. `phase-protocols.md` announces « three differences » for a led phase, whereas `led-phase.md` carries more.

**I4 — Finish of a task whose PR is closed without a merge.** `phase-protocols.md`: « with a closed one, it only cleans up ». The command `/sph-finish-task` and `finish_task.py` first ask a question, except with `--cleanup-closed-pr`.

**I5 — Epic document waiting in a PR: two moments to ask.** `epics.md`: ask on a card right after the `pull-request`. `lead-epic.md`: only once, before the task that needs it, otherwise at the end of the epic. The leading session reads both pages.

**I6 — What a phase launched by slash command does.** `overview.md`: « it runs to the end without the user being able to answer it ». The commands say it stops at the first question. A plan always has an alignment check: by this path it never reaches its commit.

### Words that carry several meanings

| Word | Meanings found | Risk |
| --- | --- | --- |
| « orchestrator » | The phase agent (`overview.md`, `adversarial-review.md`) and the session that leads a phase (`led-phase.md`), 13 lines apart in `overview.md` | A led planner reads both, and its messages carry `[orchestrator]` |
| « finish » | The phase that merges; `review_ledger.py finish`, which posts the PR comment; the « finish » option of the round-cap question, which stops the review; FINALIZE | On a phone, the « finish » option sits next to « Finish the task? », which merges |
| « check » | The delta auditor's check; the finding verifier's `check` round; the alignment check (« the last check »); the lane check; the project's checks | « the check » does not say which |
| `--led` | Starts a led session; not to be passed for a process in quota mode; in API mode starts nothing and returns `run` | Three effects for one option |
| « you » in `led-phase.md` | The led phase in the first half, the leading session in the second | The led phase is sent to read the whole page |

### Small gaps in figures and lists

| Where | The page says | The rest says |
| --- | --- | --- |
| `method.md` | 3 pages to read at the start | The prompts name 4, with `principles.md`; those of setup, finish, release and update-harness name none |
| `overview.md` | « One phase, one session. Two are exceptions » | Release also runs in the session that receives the command |
| `adversarial-review.md` | The planner asks « at three moments » | At least five other cases: blockers, epic, principle, undeclared target, open criticals |
| `install.md` | « the three other bricks » | Four others: `worktree.sh`, `after_merge.sh`, `release.sh`, `release_dry_run.sh` |
| `settings.md` | « the two of an epic » | Three settings: `epic_tasks_at_once`, `epic_stronger_model`, `epic_phases` |
| `implement-cases.md` | A finding of the fit auditor « found from round 3 on » | The fit auditor runs only in round 1 (`review_ledger.py`, `_roster`) |
| `harness.md` | Phase words: `sph-plan`, `sph-diag`, `sph-implem` | `phases.py` also has `sph-update` |
| `phase-protocols.md` | « test-first where the project’s rules ask for it » | The prompt says « tests first », without condition |

### Between a page and the code

| # | Where | The page or the prompt says | The code does |
| --- | --- | --- | --- |
| I7 | `rules.md`, « The quality gate » | `--full` runs « everything the gate checks » and « passes before a merge » | `--full` runs neither the lane check nor the doc drift check, and nothing runs `--full` before a merge |
| I8 | `quality-gate.md`, `project-scripts.md`, docstring of `verify.py` | « One base and one change set for all of them » | The lane check recomputes its own, limited to tracked files: a new file of the other target triggers no warning before the first commit |
| I9 | `harness.md`, `install.md`, finish macros | The agent runs `claude rm` and `claude agents` « without asking » | No `Bash(claude …)` rule in `claude-settings.json`: outside auto mode, the last step of every finish stops on a permission request |
| I10 | `lead-epic.md`, « The ledger » | `--blocks pull-request` marks a question that only the user decides | `_users()` retains only `--blocks merge` and `--always-user`; the leading session can answer alone (replayed) |
| I11 | `led-phase.md` | « An answer of the orchestrator is never written as the user’s » | `set --by user --note "orchestrator's answer: …"` records `rejected_by: user`, and the PR comment shows `user` |
| I12 | `rules.md` and `adversarial-review.md` | « The PR body is not evidence » | The finding verifier receives `pr_body.md` with « A fix may live there » |
| I13 | Macro of the loop, for the factory agent | « Review again » runs `start-round --force-full` | `review_ledger.py` refuses any reviewer round in the factory lane |
| I14 | `issue-links.md`, `phase-protocols.md` | The finish shows `what_next.py --unblocked-by <N>` | The finish calls `rank()`; the option has no caller |
| I15 | `phase-protocols.md` | `next_step.py --launch` starts the next session « either way »; the finish begins with the merge | After a setup, `setup_task.py` starts it itself; the finish first sets the `base:` label and closes the issue when the base is not the default branch |
| I16 | `check_project.py` | Checks « every key the harness reads » | Never reads the three epic settings: a wrong value passes the check and stops `epic_state.py` later |
| I17 | `settings.md` | For `project_terms`: « No other script reads the key » | `check_project.py` reads it |
| I18 | `launchers/claude.py`, `_beside` | The led launch of the implementation warns: « both would commit here » | The warning targets the plan's session, already finished; the two neighboring refusal rules, for their part, ignore a session of another phase (replayed) |
| I19 | Life cycle scripts | An error has one shape | `next_step.py` returns `{error, value}`, the others `{error, detail}`; a bad argument exits with 1, 2 or 3 depending on the script; `cleanup_worktree.py` shows `status: error` and exits with 0 |

## Duplicates

There are few word-for-word copies: the longest common run between two pages is 37 words. The typical duplicate is the same rule reworded in three to six pages, although `rules.md` states « Each thing is said once, at its place; another page links to it ».

### In the pages

| # | Repeated rule | Where | Proposed single place |
| --- | --- | --- | --- |
| D1 | The flow in two sessions and the ways to launch a phase | `method.md`, `overview.md` (2 passages), `phase-protocols.md`, `harness.md` (2 passages): 8.4 KB to tell what takes 1 KB | `harness.md`, « A task in two sessions » |
| D2 | The finish sequence and `close_session` | `phase-protocols.md`, `harness.md`, `implement-cases.md`, `led-phase.md`, plus the `sph-finish-task` prompt and the `finish_offer` macro | `phase-protocols.md` |
| D3 | « Asking the user » and the form of the alignment check | `rules.md` redescribes over 2.3 KB the macros `waiting_rule()` and `led_phase()`, right after saying « its full text is in the agents, not here »; the « (plan’s choice) » form is in 5 pages | The macros |
| D4 | A led phase and how to answer it | Summaries in `rules.md`, `overview.md`, `phase-protocols.md`, `harness.md`; the « My view » rule and the takeover twice, in `lead-epic.md` and `led-phase.md` | `led-phase.md` |
| D5 | The principles, and « the PR body is not evidence » | `rules.md`, `adversarial-review.md` (2.6 KB), `phase-protocols.md` | `rules.md` |
| D6 | The three runs of the quality gate and their order | `rules.md` (1.5 KB), `quality-gate.md` (4.9 KB), `project-scripts.md` (1 KB); the direct `pytest` recipe three times in `quality-gate.md` | `quality-gate.md`, « The contract » |
| D7 | What stops a setup, and the submodule cases | `phase-protocols.md` (3.8 KB), `settings.md` (the same sentence 4 times), `harness.md`, `install.md` | `settings.md` and `install.md` |
| D8 | Moving the harness | `phase-protocols.md` paraphrases over 5.4 KB the agent's prompt (6.5 KB); also `install.md`, `overview.md` | The agent's template |
| D9 | Epics: ledger, waiting document, cut auditor | An identical passage in `epics.md` and `lead-epic.md`; « in no round » three times in `adversarial-review.md` | `epics.md` for the documents, `lead-epic.md` for the moment |
| D10 | Issues born from a task | « nothing filed without the user’s yes », « a bug never becomes an epic » and the issue body template, each in 3 pages | `rules.md` for the rule, `issue-links.md` for the mechanics |

### In the code

The scripts share little: each large script has redone its own plumbing, and the copies have already diverged.

| # | Mechanism | Copies | Consequence already visible |
| --- | --- | --- | --- |
| D11 | Running a git subprocess | `review_ledger._git`, `change_set.run`, `utils.run`, `pr_ready.py`, `project_settings.py` | Only `change_set.run` has a timeout and a tolerant decoding: that is bug B16 |
| D12 | Finding a task's base | `review_ledger.py` (the PR's base, reread on every call), `change_set.py` (`GITHUB_BASE_REF`, label, setting), `pr_ready.py` | Three sources for a single fact |
| D13 | Finding the main checkout and reading `git worktree list` | 5 implementations, one of them in shell; the list is parsed in 3 places | A setup runs `git worktree list` 7 times, a handoff 6 times |
| D14 | Writing a file atomically | 4 writers (`claude.py`, `sessions.py` twice, `utils.py`), plus 3 non-atomic writes in `run_phase.py` and that of `review_ledger.save` | That is bug B19 |
| D15 | « Do not run next to another session » | `claude.py` and `run_phase.py`, plus a third variant in `_beside` | That is inconsistency I18 |
| D16 | Deciding the next phase | `next_phase(lane)` in the code, a Jinja dictionary in a template, two prose wordings in the setup prompt, three phase tables | `next_step.py` does not check `--next-cmd` against the lane |
| D17 | Reading, ranking and displaying « what next » | `what_next.py`, `setup_task.py`, `finish_task.py`, with two calls to the private function `what_next._now()` | — |
| D18 | Reading the same fact on GitHub through two APIs | « is it an epic » in REST and in GraphQL; an issue's labels by `gh issue view` with cache and by GraphQL without cache | Duplicate network calls |
| D19 | Argument parser and `main` block | Identical in `epic_docs.py`, `epic_ledger.py`, `epic_state.py` | — |
| D20 | Python rules copied into shell | `worktree-setup.sh` redoes the submodule detection, the cache cleaning, the `.sph/venv` rule, the shape of a branch name | The shell copy does not have the 16-character limit of `task_names` |
| D21 | Commands written twice | The three lint commands in `verify.sh` and `verify.py`; the 700-character hook command three times in `claude-settings.json`; the form `vYYYY.MM.DD.N` parsed in 3 places | — |

**D22 — `launchers/claude.py` gathers five modules in a 103 KB file, 39% of which is docstrings and comments that repeat `harness.md`.** The five roles: phase pinning and settings writing, the reviewers' command lines and the reading of `/usage`, the Claude Code transcripts, launch and resume, the sweep. The repetitions have already drifted on six points (for example `sweep_sessions.py` says that a ghost session « leaves its task’s record », whereas there it is set aside).

### In the tests

No test body is copy-pasted (0 exact duplicates out of 2,063 functions). The duplication is in what is proven.

| # | Repeated proof | Measure |
| --- | --- | --- |
| D23 | The same assertion replayed for the five lanes | 42 functions take `labels` without ever looking at it: 254 cases. 202 of the 221 fragments checked by `test_planner_variants.py` are identical in the five lanes |
| D24 | A shared stop (« bad project settings ») proven command by command | 28 subprocess runs in `test_project_prefix.py`, read-only commands included, although `rules.md` says « one test is enough for code that several commands share » |
| D25 | Twelve fake GitHubs | `FakeGitHub` (19 KB), three executable `gh` scripts, four `FakeGh` classes, four ad hoc runners; two of the scripts share 32 lines |
| D26 | Two sweeps of the prefix | The guard of `test_task_names_project.py` walks a subset of what `project_traces.py` already walks |

## Wasted tokens and context

The cost of a task comes from rereading the context, not from the size of the prompts: in an implementation session, 71% of the main thread's cost is cache reads, and 69% is spent after the PR is opened. Measures: 206 local transcripts, of which 123 phase sessions from 17 to 24 December 2026. The costs are API-equivalent ($3 per million input tokens, $15 for output, $0.30 for cache reads, $3.75 for cache writes), the rate that reproduces the cost Claude Code records per session.

| Phase | Sessions | Median cost, sub-agents included | Requests (median) | Context at start | Maximum context (median) |
| --- | --- | --- | --- | --- | --- |
| `sph-implement-task` | 37 | $19.90 | 97 | 25K | 330K |
| `sph-create-plan` | 61 | $5.51 | 35 | 53K | 206K |
| `sph-diagnose-task` | 9 | $4.66 | 20 | 56K | 233K |
| `sph-implement-setup-task` | 16 | $2.41 | 34 | 25K | 89K |
| Session that leads an epic (epic 47) | 1 | $150 | 1,229 | 97K | 966K |

In one session, the median one by number of requests (the implementation session of task HAR-23, 94 requests, from local Claude Code transcripts), the context was 318K tokens at the PR, and each review request then reread all of it. Over the 32 sessions that open their PR, the median context at the PR is 229K tokens, and 69 requests follow.

**T1 — The review loop runs in the implementation's context.** Everything the implementer read in order to code stays loaded while it launches the reviewers, consolidates and records: each driving request rereads 229K tokens and more. That is 69% of the main thread's cost. Lead: drive the review from a fresh context, which receives only the story, the diff and the ledger. It is a design choice: `overview.md` says today that there is no review phase.

**T1, plan side — The same mechanism exists, on a smaller scale.** Measured on 42 plan or diagnosis sessions that have a review, cutting at the first launch of reviewers. The context starts at 54K tokens, reaches 185K (median) at that launch and 253K at the end. 23 requests follow the launch, against 67 for the implementation with the same cut. They cost 2.32 USD out of the 4.53 USD of the main thread, against 7.90 USD out of 10.00 USD for the implementation. Here the context from before the review is the discussion with the user, which the revision of the plan needs: a fresh context brings less there and costs more. The levers of the plan are elsewhere: T3 (27K tokens on each request), the empty wake-ups (4 per session in median) and W6.

**T1, the cache's share — The cache works, and rereading remains the largest item.** After the reviewers are launched, 99% of requests reread their context from the cache: 23 misses out of 2,677 requests in implementation, 15 out of 1,216 in plan, after a median pause of 88 and 169 minutes. A cache read costs a tenth of a normal input. It nevertheless makes up 76% of the post-launch cost in implementation (264 USD out of 347 USD) and 62% in plan (79 USD out of 129 USD). The amounts are API-equivalent; the weight of a cache read in a subscription's quota was not measured.

**T2 — A review round costs the main thread 21 requests, 5 of them wake-ups with no action** (medians over 69 rounds, fixes included; $2.62 per round). Two causes. `run_reviewers.py` is launched in the background even on the subscription, where it answers at once « launch them yourself »: three requests instead of one, twice per round (reviewers, then finding verifier). And every sub-agent that finishes wakes the session, which answers that it is waiting for the others. Lead: a foreground answer when the script launches nothing itself; `add`, `close-round` and `next-round` in one command.

**T3 — The planners load 42 artifact tools that no session has called.** `Artifact`, in the `tools:` line of `sph-create-plan` and `sph-diagnose-task`, adds the `mcp__claude-artifacts__*` definitions: 27K more tokens on every request, over 2,451 requests, for 0 calls in 70 sessions. The only intended use is the explanation page (`explaining.md`, point 3). Lead: name only the publishing tool, as the line already does for `mcp__ccd_session_mgmt__send_message`.

**T4 — The session that leads an epic has no context cap.** Epic 47: 1,229 requests in 4 days, 508K tokens read on average per request, 4 compactions. It starts at 97K tokens, because it is the app's session with all its connectors. Each small gesture is a request at that price: `epic_docs.py open` 78 times, `push` 54 times, `epic_state.py` 71 times, `epic_ledger.py` 59 times. Lead: the durable state is already in the ledger and `questions.md`; restart from a fresh context at a fixed threshold, and fold `open` and `push` into the ledger commands.

**T5 — A story weighs 27K characters in median, 52K at the ninth decile.** `Design` and `Decisions` make up 51% of it. It is reread in full by each plan reviewer at each round, by the implementer, then by each code reviewer. Yet the planner's prompt says that a plan does not describe « how each function is written ». Lead: a target size per section, and a `Design` that points to the code instead of describing it.

**T6 — `rules.md` (22K characters) is loaded about ten times per task.** Measured: 33 implementation sessions out of 33, 100% of the runs of `sph-plan-dev-proxy`, 85% of those of `sph-review-fit-auditor`, 72% of those of `sph-plan-concrete-planner`, at every round.

**T7 — The very large files of this repository make every read pay.** `review_ledger.py` is 111K characters (28K tokens), `launchers/claude.py` 103K, `test_review_ledger.py` 220K (55K tokens). A task that touches them loads these volumes before writing a line. This finding is specific to this repository, where the harness is the product.

**T8 — Every phase session receives connector instructions unrelated to the task.** 18K characters of MCP instructions, from five connectors of the user's account that no phase uses, and 15K of agent list, with the long description of the 21 `sph-*` agents. The reviewers launched as processes already have `--strict-mcp-config`; the phases keep the MCP servers on purpose. Small gain: to be dealt with last.

### Pages loaded without need

The rates below are observed in the transcripts. Here the harness is the product: part of these reads comes from the subject of the task, not from the table of `rules.md`.

**T9 — `adversarial-review.md` (42 KB, 10.5K tokens) is called up by a line that is too broad.** The table of `rules.md` says « you run reviewers or the code-review loop », which every planner and every implementer does. The page itself says three times that it summarizes the macros that the prompts already contain. Loaded by 41% of implementation sessions and 34% of plans. Lead: « you change the reviewers, the rosters or `review_ledger.py` ».

**T10 — `harness.md` (32.5 KB) is called up at every handoff.** The `handoff` macro already gives the command and the error path, and 15.5 KB of the page describe the session ledger, which only the scripts handle. Loaded by 35% of implementation sessions and 30% of plans. Lead: a short page on launching (6 KB), another on sessions for whoever changes `launchers/`.

**T11 — `method.md` is injected into every sub-agent and tells it to read 33 KB of rules.** It arrives through `CLAUDE.md`, `AGENTS.md` then `@method.md`, in the reviewers, the finding verifier and the finish sub-agent. The delta auditor receives at the same time « Read no other file ». Its table of commands (3 KB) is a manual for a human. Lead: address the reading to the planners and the implementers, and move the table out to the README.

**T12 — Half of `rules.md` is addressed to whoever changes the harness.** Out of 22.4 KB read at every start, about 11 KB serve a product task. 6 KB (prefix guard, base-branch guard, traces, « why, never a number ») concern only the harness's files, and tests already enforce them; 2.1 KB repeat the prompt or `method.md`. Lead: a page « rules for the harness's files », called up when editing under `SPHarness/`.

**T13 — Three pages serve two readers at once.** `led-phase.md`: 13 KB for the led phase, 15.8 KB for the leading session, and the macro tells the led phase to read the page; loaded by 50% of implementation sessions. `epics.md`: the planner of an epic task needs 1.5 KB out of 20.4. `quality-gate.md`: 21 KB out of 38.5 describe the harness's test infrastructure, which does not run in a project. Lead: split each one by reader.

**T14 — `docs/project/rules.md`, read at every start, carries 5 KB of trial procedure.** The recipe for the patch of a « case 2 » is used only before the PR, in three cases. `docs/project/context.md` likewise carries 1.2 KB of release mechanics. Lead: a page on demand.

### Script outputs and arguments poorly sized for an agent

**T15 — `epic_state.py` has no short form, so the agent builds one every time.** In the session of epic 47, 71 calls out of 77 pipe the output into a `python -c` filter retyped by hand (a 514-character command on average); likewise 88 of the 107 calls to `epic_docs.py`. The script also runs one `gh pr list` per sub-issue, closed ones included. Lead: a brief form (finished tasks as a count, last message cut) and a single reading of the PRs.

**T16 — `epic_ledger.py show` filters neither by task nor by `rests_on`, and the write commands return the whole entry.** On the real ledger, `show` prints 86.5 KB to find a few entries, and `epics.md` sends every planner of an epic task there. `settle` then `sent` return twice a 1.15 KB entry that the session has just typed: 137 KB of echo over 56 questions. Lead: `--task`, `--rests-on`, and an answer `{id, state}` like that of `ask`.

**T17 — « Before a merge » reads the whole review ledger in JSON for a yes-or-no answer.** `lead-epic.md` prescribes `review_ledger.py show`: from 6.7 to 75 KB per task, 225 KB for the seven tasks of epic 47, where every finding was already closed. `--format md` gives 26.8 KB for the same files. Lead: a one-line state, with the counts and the identifiers still open.

**T18 — `next_step.py --title` is mandatory, almost never used, and it is the only argument the agent has to escape by hand.** The title serves only as a fallback when the session ledger is missing; the render rereads the real title on GitHub. The handoff macro devotes four lines to the apostrophe (`'\''`), and 3 of the last 13 PR titles contain one. Lead: an optional argument, removed from the macro.

**T19 — Three outputs carry more than what their reader uses.** `fetch_issue.py` gives the setup the whole body of the issue, logs included, when it needs the lane and the title. The finish's JSON repeats in `done` the lines of `message`, and the sub-agent has to copy it « unchanged ». `run_phase.py` returns to the leading session the full entry of each refused tool call, file content included.

**T20 — Half of `worktree-setup.sh` is comment that tells of old bugs.** 285 lines out of 734, that is 19 KB out of 37 (« Previously `2>/dev/null` suppressed… »). An agent that opens the script pays for them, and `rules.md` asks that a harness file say why, not its history.

**T21 — The `ledger.json` handed to the finding verifier weighs 3 to 5 times the ledger.** Reconstructed over the 79 rounds of rank 2 and later: 8.2 MB against 1.8 MB of ledger, 67 KB in median, 13 rounds above 200 KB. Round 8 of HAR-70 hands over 300 KB for a diff of 8 files. Three quarters are `diff_since_decision`: 64% repeat the same diff on another finding of the same file, and the only rule that reads them concerns rejected findings. Lead: one diff per pair of file and decision round, for rejected findings only.

**T22 — `verify.py` does not bound its output, so the agents cut it themselves.** Out of 647 calls in implementation sessions, 545 go through `| tail`, `grep` or `head`. The real cost therefore stays low (607 characters in median, 10 calls above 10K), but each agent reinvents the cut, and a pipe hides the exit code. Lead: a summary and the end of the output by default, the rest in a file, as `try_harness.py` already does.

**Measured and without stakes.** The hooks cost no tokens: `session_guard.py` runs on every Bash call in 29 to 88 ms and writes nothing into the context. The sub-agents start light (7 to 14K tokens). The copying of reports by the main thread stays small: 5K tokens per session in median.

## Excess work

Review rounds from the third on make up 38% of rounds and 3% of fixes: this is the least profitable work of the pipeline. The other excesses are smaller and come from chains of steps that the agent runs by hand.

### In the review loop

**W1 — After the second round, the review finds almost nothing left to fix.** Over the 39 review ledgers of the repository (118 rounds, 496 findings):

| Round where the finding appears | Findings | Fixed | Dropped by default |
| --- | --- | --- | --- |
| 1 | 309 | 212 | 88 |
| 2 | 115 | 72 | 41 |
| 3 | 47 | 5 | 41 |
| 4 and later | 25 | 5 | 20 |

The 45 rounds of rank 3 and later also verified fixes: 299 checks in all, of which 2 « STILL-PRESENT ». 33 of these rounds accepted nothing, and 27 tasks out of 39 go at least as far as round 3. Lead: from round 3 on, a `check` round (the finding verifier alone) unless a must-fix has just been accepted.

**W2 — A third of the recorded findings are « nice-to-have », and none is ever fixed as such.** 164 out of 496, all rejected by default. Each one is written by a reviewer, consolidated, copied by the finding verifier, stored with its history, sent back to every following finding verifier and listed in the PR comment. In rounds 1 and 2, 12 of the 133 were raised to should-fix then fixed; from round 3 on, none. Lead: the brief of round 3 asks to leave them aside.

**W3 — A text commit after a clean round opens a delta round that nobody reads.** The reviewers are instructed to ignore agent text in a delta round, and `adversarial-review.md` says both things 90 lines apart. Two real cases, each with two reviewers and a finding verifier for zero findings: round 6 of HAR-52 (4 lines added to the story, opened beyond the extended cap) and round 4 of HAR-22.

**W4 — When there is nothing to ask, the agent still chains four commands.** `add`, `triage`, `close-round`, `next-round`: four requests in 73 rounds out of 118. `cap --decision extend` adds an empty `triage` and `close-round`; HAR-70 has two commits « review round N » for each of its rounds 4 to 7.

**W5 — The same brief is written by the agent once per reviewer.** 334 files for 111 rounds, with identical text. `start-round` could write them and return the arguments of `run_reviewers.py`. With an API key configured, each call also measures the quota again (`claude -p "/usage"`, up to 30 seconds), twice per round.

### What the agent does by hand and a script would do

`rules.md` states that « deterministic work is done by the scripts ». Three places escape it.

**W6 — The plan review has no script.** The planner keeps by hand the table of `plan-review.md`, the `story_hash` lines (by `git hash-object`), the rule that says whether a check is due, and it writes from memory the unified diff handed to the delta auditor. A resumed session no longer has the old text and launches the round without this reviewer. The code review, for its part, has `review_ledger.py`. Lead: a small script that keeps a copy of the story per round, computes the diff and says the next action.

**W7 — Before each merge of an epic, four commands by hand.** `pr_ready.py`, `gh pr view`, `git fetch` then `git log --name-only`, `review_ledger.py show`. Likewise, knowing whether a document PR touches only the ledger takes a `gh pr view --json files` every time, and finding the epic of an issue is a loop of `gh api` calls. Lead: `epic_state.py` carries these verdicts.

**W8 — The epic's ledger lives on the base branch.** Since 22 December, 18 of the 20 commits that arrived on `main` touch only `docs/epics/`. Each push moves the base of the open PRs, and the file only grows: 70 of its 78 entries are closed and weigh 97% of the bytes. Lead: keep `ledger.json` on the documents branch.

### Duplicate calls and runs

**W9 — Three help messages make the whole suite run for six scripts of the quality gate.** The selection of harness tests follows any character string that names a script. Three of these strings are mere messages (a help of `--lint`, a relaunch hint, the text of the lock). Measured: 22 scripts out of 50 trigger the 87 modules; without these three edges, 16. Each full run holds the machine's lock, which queues the parallel tasks of an epic.

**W10 — CI replays everything on every push of a review round.** No `concurrency` group on the PR workflows: three jobs, one of them of about six minutes, run to the end even when a more recent push makes them obsolete. The last push of a task contains only the review ledger, and the merge waits for a full CI on it. Added to this are three builds of the same environment, two jobs without a pip cache, and `check_project.installation()` run twice per PR.

**W11 — The setup reads the same issue three times.** `fetch_issue.py`, then `gh issue view` for the labels, then the GraphQL query of the links, which already returned everything. With `--new`, it rereads twice the issue it has just created. `git fetch origin` runs twice in a row, and origin is queried five times.

**W12 — The project check collects 3,633 tests in order to run 19.** With `-n auto`, each worker pays for the full collection, although `harness_select` already knows the 7 modules concerned.

### In the tests

The repository has two lines of test for one line of script (2.0 MB of tests for 1.0 MB of Python).

**W13 — A tenth of the suite freezes text, and every prompt edit costs a test edit.** `tests/docs/test_on_demand_docs.py` copies sentence by sentence 40% of `led-phase.md` and 41% of `lead-epic.md`. In total, 627 strings of 40 characters and more are taken word for word from the pages and the templates, in 388 test cases (10.8% of the suite). In the history, 33 commits out of 33 that touch a template also change a test, and 36 out of 42 for these two pages. Yet `rules.md` writes that the wording of a message that is not a contract is not tested. Lead: keep the formats that a script or a session parses (tags, verdict lines) and the check of paths and options; remove the tables of sentences.

**W14 — At least 51 assertions check that an old sentence is absent.** They can fail only if someone retypes the deleted sentence. They keep the trace of a history that the method forbids citing.

**W15 — Changing a prompt runs 45 seconds of tests, 39 of them for the installers.** The selection retains 27 modules for any template; without the five end-to-end installation modules, 6 seconds. They are retained because they render the agents in a trial project, where they only check that the files exist. Added to this are the 56 seconds of `scripts/tests`, run for almost any change under `SPHarness/`.

**W16 — The git launches make up 93% of the time of the slowest test file.** `test_review_ledger.py`: 434 tests, 11,196 git processes, 147 seconds out of 157. 39% of these processes look for the repository (`rev-parse --show-toplevel`, `worktree list`), which each `main()` locates again: that is duplicate D13, paid at every commit. The whole suite takes 692 seconds serially and speeds up only 3.6 times on 10 cores.

### What nothing uses

| Script | Option, command or field with no caller outside the tests |
| --- | --- |
| `cleanup_worktree.py` | The whole command line, although authorized in advance in `claude-settings.json` |
| `finish_task.py` | `--wait`; the constant `SHELL_RESET`, kept for a test |
| `review_ledger.py` | `show --format md`, `show --head`, `start-round --bug-product`; the fields `severity_action` and `reported_severity`, written on every finding; `--force-full`, `--fixed-no-commit` and `add --fallback`, never used in 118 real rounds |
| `pr_ready.py`, `epic_docs.py merge` | `--wait` |
| `what_next.py` | `--unblocked-by`, which two pages cite |
| `check_doc_drift.py` | `--story`, `--json`; the key `last_verified`, documented nowhere |
| `project_traces.py` | Four authorization rules, no prompt or workflow runs it |
| `epic_ledger.py` | `instruct`: 0 entries out of 78, although `lead-epic.md` requires it « for every instruction of your own » |
| `models.py` | `deep` and `frontier` give the same model and the same effort: the choice by lane changes nothing today |
| `worktree-setup.sh` | Two unreachable blocks (lines 590 to 602 and 647 to 661) |
| `.git/sph-sessions/` | 41 `.lock` files without a ledger, never cleaned up |
