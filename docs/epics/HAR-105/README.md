# The harness after its audit

The documents of the epic #105: what it rests on, what was decided and ruled out before its tasks were cut, and the cut itself.

| Document | Holds |
|---|---|
| `README.md` | this page: the discussion, what was ruled out and why, the cut |
| `audit.md` | the audit of 24 December 2026: every finding, with its ID, its evidence, its measure and its lead |
| `ledger.json` | the ledger, written and read by `epic_ledger.py` only |

**The epic is over.** Its 49 tasks are merged, the last one (#196, pull request #210) on 29 December 2026; none was dropped. The ledger holds no open question, order nor note. [handover.md](handover.md) is of 26 December 00:50 and is kept as it was.

## Where it comes from

The user asked for a deep review of the harness: inconsistencies, duplicates, work done for nothing, wasted tokens and context, bugs. The audit read all of `SPHarness/`, this repository's own tools, the 39 review ledgers, one led epic and 206 local Claude Code transcripts, at commit 44a2576. `audit.md` is its text; its section "Scope and method" says how each kind of finding was established and how the costs were measured.

A task of the epic cites its findings by ID: B (bugs), I (inconsistencies), D (duplicates), T (wasted tokens and context), W (excess work).

## The decisions

1. **The audit is the reference.** A task's issue cites its findings by ID (B, I, D, T, W). Its planner reads each one in `audit.md`, among the epic's documents, and checks it against the code as it stands before planning: the audit read commit 44a2576, and earlier tasks of the epic change the code.
2. **A finding is fixed where the audit places it.** What a task finds beyond its findings is a follow-up, not part of its pull request.
3. **The mechanics of a review round leave the implementation's context; the implementation session stays the one that triages and fixes.** This is the direction that the user leans to, settled in the plan of #107: one command runs a whole round and wakes the session once. Whether a fresh session should lead the review, fixes included, is open, and decided after #107 with new measures (#116). The project's history weighs against it: review and fix once ran as separate phases and converged badly; merging them into the implementation, so that the fixer has its whole context, is what made the loop converge. Compacting the implementation session is not the way.
4. **The plan review keeps its record through a script**, as the code review does (the user's decision).
5. **No agent carries the 42 artifact tools: the planners and the implementers hold the publishing tool alone** (the user's decisions). The page of an explanation is built when the user asks for it, and published so that a phone opens it, in a plan as in an implementation; the 27K tokens that the 42 definitions cost on every request of a plan go, and the one tool costs about 1.6K.
6. **Four choices stay the user's, each made in the plan of its task.** How many rounds a code review runs, and what its later rounds do (#123): decided on 25 December, see "The rounds of a code review". Whether the review gets a session of its own (#116): decided on 25 December, it stays in the session that wrote the code; #116 becomes a setting, `phase_context_limit`, that keeps a phase's whole conversation. Whether an API mode that the user ordered may end by itself (#122): decided on 25 December, it ends once the quota is back unless they ask to keep it. Where the epic's ledger lives (#119): decided on 25 December, it stays on the base branch and is pushed only at a pause, before a release and at the end of the epic.
7. **A task whose finding is a cost says which measure of the audit it moves**, so that the measure can be taken again after its merge.
8. **The order** (the user's decision). First what makes every later task faster or cheaper: the planners' tools, the one-command review round, the tests that pin wording, CI, the gate, the scripts that lead an epic. The two defects that can publish or lose work (B11, B1) start with them. The other defects come after the task that reworks their script. Pages are rewritten after the tasks that change what they describe. Shared plumbing and file splits come last: they touch every script.
9. **Whatever leads a review and fixes must remember what was done before** (the user's requirement): the findings and the decisions of the earlier rounds, the option that the user chose, and what the implementation tried and ruled out. A review that forgets does and undoes the same things. The ledger is that memory for the rounds; B17 and B18, two holes in it, are fixed in #121.

## What was discussed, and what was ruled out

### The review and the implementation's context

The audit's largest cost is T1: the review loop is led from the implementation's session, so every request that pilots or fixes reads the implementation's context again (229K tokens at the median when the pull request opens, 69 requests after it).

Three designs were weighed.

- **A fresh session that leads the review and fixes**, started at the pull request from the story, the diff and the ledger. It was the audit's lead. The user recalled the project's history: review and fix once ran as separate phases, and converged badly; they were merged into the implementation so that the fixer has its whole context. This design is not ruled out, but it is open, and decided after #107 with new measures (#116).
- **One implementation session, woken once per round.** One command runs a whole round — reviewers, consolidation, finding verifier, ledger — and its end wakes the session, which triages and fixes with its context. It is the direction that the user leans to, and the scope of #107.
- **Compacting the implementation session** when the pull request opens. Ruled out by the user: a summary is less reliable than a start from the files, and it is a manual step.

What the second design can save was measured on 33 implementation sessions, on the requests that follow the first reviewer launch (2,677 requests):

| What the request does | Requests | Cost |
|---|---|---|
| Fixes: reads, edits, tests, commits | 39% | 41% |
| Pilots: launches reviewers and the verifier, runs the ledger's commands | 29% | 33% |
| Calls no tool: an empty wake-up, or a message | 28% | 21% |
| Asks the user, then the finish | 5% | 6% |

An empty wake-up is a request that does nothing: the end of each background sub-agent wakes the session, which reads its whole context again to answer that it waits for the others.

### The rounds of a code review

The audit measured that rounds 3 and later are 38% of the rounds and brought 10 fixes out of 294 (W1). Measured again in the plan of #123 on 147 rounds: the 56 rounds from the third on had 16 serious problems corrected, 14 of them in the 33 rounds that followed a serious correction. The user decided on 25 December, in that plan: two rounds always; after that the reviewers come back only after a serious correction, one of a serious-looking problem that could not be proven, or an ordinary one of more than 100 lines, and the verifier alone checks otherwise; the cap of 4 rounds stays. Once nothing is left to fix, only what the task itself changed is read: a merge of the base without conflict, or a text alone, opens no round. Nice-to-have remarks are reported as before. A stop by the user is recorded at once, a broken principle being asked about first.

### The plan review

The same mechanism exists in a plan, at a smaller scale: 185K tokens at the first reviewer launch, 23 requests after it. A fresh context was ruled out there: what the planner read before its review is the discussion with the user, which the revision of the plan needs. The plan's levers are elsewhere: the artifact tools (#106), the empty wake-ups (#107), and a ledger kept by script (#118).

The prompt cache works: 99% of the requests after the first reviewer launch read their context from the cache. A cached read costs a tenth of a plain one, and is still the first cost. The amounts are API-equivalent; what a cached read weighs in a subscription's quota was not measured.

### The cut

- **One bug per task** was ruled out: 42 bug tasks. The defects are grouped by the script they are in, each with its own cause and its own red test; the two that can publish or lose work, and the one that makes parallel tasks wait, are alone.
- **A reviewer of the cut** read the first cut against the code. What it changed: the contradictions between a page and the code whose wrong side is code went to the task that owns that code, so that they go through the diagnosis; the pages are rewritten after every task that changes what they describe; what nothing uses is removed only when no script, prompt or page calls it; the shared plumbing and the file splits were cut into six tasks instead of two.
- **The order was changed after that review**, on the user's word: the tasks that make every later task faster come first. The changes are orders between tasks that share a file, turned so that the task that reworks a script comes before the one that fixes its remaining defects. That second order was not reviewed again.
- **#116 and #123 are open questions**, not designs: their plans ask the user.
- This repository's own tools (`scripts/`, `.github/`, `docs/project/`) are one factory task, #111: a task has one target.

Since the cut: the second measure of the quota in a review round, the last part of the audit's W5, stays, by the user's choice in the plan of #107 (25 December). No task holds it.

Set aside on 25 December: the ledger in a place of its own on GitHub, outside the branches, each entry saved at once, was planned and reviewed in #119, then set aside by the user: here a push to `main` starts no check and blocks no pull request. It remains the lead for a project whose main branch refuses direct pushes. #119 was closed with no pull request; its rule (the ledger is pushed at a pause, before a release and at the end of the epic) is in the plan of #117.

## The cut

The order is the one of the epic's issue. "After" is what a task waits for; "Same files as" names the tasks that change the same files with no order between them, which the session that leads the epic holds one behind the other.

| # | Issue | Lane | Findings | After | Same files as |
|---|---|---|---|---|---|
| 1 | #106 | feature × product | T3 | — | #118, #124 (the planners' templates) |
| 2 | #107 | feature × product | T2, W4, W5, T21, T1 (the piloting of a round), and the empty wake-ups of a plan's review (T1, plan side) | — | #121, #123, #117, #138 (`review_ledger.py`), #122 (`run_reviewers.py`), #116, #118, #124, #123 (the macro that runs reviewers and the loop's macro, rendered in the implementers and in the planners), #109 (the tests of the templates) |
| 3 | #108 | bug × product | B26 | — | #115, #125 (`tests/test_verify.py`) |
| 4 | #109 | feature × product | W13, W14, D23, D24, D26 | — | #107 (the tests of the templates), #125, #133 (the tests); every later task that changes a template or a page edits these tests today |
| 5 | #110 | feature × product | W10 (the harness's own workflow) | — | #115 (`quality-gate.md`, "CI", and the project check) |
| 6 | #111 | feature × factory | B15 (first item), T14, W10 (`checks.yml`), W15 (the brick's part) | — | none of the harness: `scripts/`, `.github/`, `docs/project/` |
| 7 | #112 | bug × product | B21, B22, B23, B25, I9, I18 | — | #116, #128, #137 (`launchers/claude.py`), #135 (`launchers/sessions.py`) |
| 8 | #143 | feature × product | none: what leading this epic cost, added on 25 December with the user | — | #109, #112, #126 to #129, #146 (`epic_watch.py`, `epic_state.py`, `launchers/claude.py`, the pages and tests) |
| 9 | #146 | feature × product | none: the second half of #143, filed on 25 December | #143 | #116, #117, #119, #120, #128, #130 (`epic_ledger.py`, `epic_watch.py`, `lead-epic.md`, `led-phase.md`) |
| 10 | #113 | bug × product | B11 | — | #127 (`release.py`) |
| 11 | #114 | bug × product | B1, and the first item of B6 (moved from #126 on 25 December, the user) | — | #126, #139 (`worktree-setup.sh`) |
| 12 | #115 | feature × product | T22, W9, W12, W15 (the harness's part) | #108 | #108 (`tests/test_verify.py`), #127 (`verify.py`), #110, #130 (`quality-gate.md`) |
| 13 | #117 | feature × product | T15, T16, T17, W7, and the rule of #119 on when the ledger is pushed | #107 | #119, #120, #128 (`epic_ledger.py`, `epic_state.py`, `epic_docs.py`), #107, #121, #123 (`review_ledger.py`, for the one-line state of a review), #116, #120 (`lead-epic.md`) |
| 14 | #118 | feature × product | W6 | #106, #107, #109 | #106, #124 (the planners' templates), #107 (the macro that runs reviewers), #116, #123 (`adversarial-review.md`, `phase-protocols.md`) |
| 15 | #119 | feature × product | W8; closed on 25 December with no pull request, its rule moved to #117 | #117 | #117, #120, #128 (`epic_ledger.py`, `epic_docs.py`), #130 (`epics.md`) |
| 16 | #120 | feature × product | T4 | #119 | #117, #119 (`epic_ledger.py`, `epic_docs.py`), #116, #130 (`lead-epic.md`, `led-phase.md`) |
| 17 | #121 | bug × product | B16, B17, B18, B19, I11 | #107 | #107, #123, #117, #138 (`review_ledger.py`) |
| 18 | #122 | bug × product | B20, B24 | #107 | #107 (`run_reviewers.py`), #129 (`run_phase.py`) |
| 19 | #123 | feature × product | W1, W2, W3, I12, I13, and five leftovers of the review ledger (F-012 to F-015 of #121, D-1 of #143) | #121 | #107, #121 (`review_ledger.py`), #116 (the loop's macro), #118, #130 (`adversarial-review.md`) |
| 20 | #116 | feature × product | T1; since 25 December: no review session of its own, a setting `phase_context_limit` instead | #107, #109, #112, #123 | #107, #123 (the implementers' templates and the loop's macro), #112 (`launchers/claude.py`), #129 (`next_step.py`, the hand-off macro), #118 (`adversarial-review.md`, `phase-protocols.md`), #120, #130 (`overview.md`, `led-phase.md`, `lead-epic.md`) |
| 21 | #124 | feature × product | T5, and the rule that an implementation writes in the story's `Progress notes` each approach it abandoned or departure from the plan, with why (added on 26 December, the user) | #118 | #106, #118 (the planners' templates), and the implementers' template for the added rule |
| 22 | #125 | bug × product | B27, B28, B29, B30 | #108, #109 | #108, #109, #133 (the tests); B28's `git init` places and B30's `test_run_phase.py` are in test files that the tasks on those scripts also change |
| 23 | #126 | bug × product | B2, B3, B4, B5, B6 less its first item (in #114), and F-006 to F-008 of the review of #110, and the two follow-ups of #114, and F-020 to F-022 of its review | #114 | #114 (`worktree-setup.sh`), #128, #129 (`setup_task.py`), #129 (`finish_task.py`) |
| 24 | #127 | bug × product | B12, B13, B14, B15 (second and third items), I7, I8, I16, and F-010 of the review of #113 | #113, #115 | #113 (`release.py`), #115 (`verify.py`) |
| 25 | #128 | bug × product | B7, B8, B9, B10, I10, and F-011 of the review of #126 (`update_harness.py` closes a stranger's pull request; added on 26 December, the user), and a discovery of the diagnosis of #167 (`_ensure` in `update_harness.py` may say that a commit is not on its origin when it is; added on 26 December, the user) | #112, #117, #126 | #126 (`setup_task.py`), #112 (`launchers/claude.py`, where the `--led` launch gives `run`), #117, #119 (`epic_ledger.py`, `epic_state.py`) |
| 26 | #129 | feature × product | T18, T19, W11, I19 | #126, #128, #122, #112 | #126 (`setup_task.py`, `finish_task.py`), #128 (`setup_task.py`, `issue_links.py`), #122 (`run_phase.py`), #116 (`next_step.py`, the hand-off macro) |
| 27 | #130 | feature × product | T6, T8, T9, T10, T11, T12, T13 | #109, #115, #116, #118, #119, #120, #123 | #131, #132 (the pages), and the pages that #116, #118, #115, #119, #120 and #123 change, which is why it comes after them |
| 28 | #131 | feature × product | I1, I2, I3, I4, I5, I6, I14, I15, I17, and the audit's two tables "Words that carry several meanings" and "Small gaps in figures and lists", and the rule that the leading session names a task by its number, its name and a few words on what it is for, and the relaxed rule of "After a plan": the leading session may start by itself an implementation beside a running one that shares a few files changed in different places, saying so each time (both added on 26 December, the user), and the prompt of `sph-review-regression-proof`, which no longer lets it run a test: the pre-commit run and CI prove that the tests pass, and it reads the recorded red output; the prompts of the other reviewers of the code say that they run no test either (added on 27 December, the user, after a round of #128 where it took 26 minutes); and the rule of `lead-epic.md` on how a yes to "Finish the task?" is passed on: the line with the user's words and nothing added, and the user types `finish the task` in the session of the task when it refuses (added on 27 December, the user, after the refusals on #133 and #180; confirmed the same day by the finish of #129) | #124, #129, #130 | #130, #132 (the pages), #124, #129 (the planners' templates and the macros) |
| 29 | #132 | feature × product | D1, D2, D3, D4, D5, D6, D7, D8, D9, D10 | #131 | #130, #131 (the pages) |
| 30 | #133 | feature × product | D25 | #109, #125 | #109, #125 (the tests), #134 (the tests' support) |
| 31 | #134 | feature × product | D11, D12, D13, W16 | #120, #123, #124, #127, #129, #133 | every task that changes a script, which is why it comes after them |
| 32 | #135 | feature × product | D14, D15 | none since 27 December (the user: the order in four stages; #134 until then) | #134 (`utils.py`, `launchers/claude.py`: one implementation is held if the plan of #134 rewrites `build_payload` or `_write_phase_agent`), #136 (the scripts), #112 (`launchers/`) |
| 33 | #136 | feature × product | D16, D17, D18, D19, D20, D21, and the copy of the lookup of the main checkout in `worktree-setup.sh`, the part of D13 that #134 leaves (added on 27 December, the user), and the lines of tests no longer counted in the threshold that brings the reviewers back, but in a task that reworks tests (added on 27 December, the user) | #131, #134, #135 (since 27 December; #132, #135 until then: it does its code and templates first, its pages last, after merging #132) | #134, #135 (the scripts), #132 (the phase tables of the pages) |
| 34 | #137 | feature × product | D22 | #132, #136 | #136 (`launchers/`), #132 (`harness.md`) |
| 35 | #138 | feature × product | T7 | #136 | #136 (`review_ledger.py`) |
| 36 | #139 | feature × product | T20, and the audit's table "What nothing uses" | #131, #137, #138 | #137, #138 (the scripts), #114, #126 (`worktree-setup.sh`) |
| 37 | #163 | feature × product | none: added on 26 December with the user, who wants a move of the harness to start by updating itself (the older version does almost all of a move today) | — | #128 (`update_harness.py`), #126 (`sph-update-harness.md.j2`) |
| 38 | #165 | bug × product | none: a defect seen on 26 December while leading this epic (a phase that asks again, under their numbers, the questions still waiting after an answer to one of them is refused whole by the reader) | — | #126, #120, #112 (`led-phase.md`, `lead-epic.md`, `launchers/`, `epic_ledger.py`) |
| 39 | #166 | bug × product | none: four findings of the review of #126 left unfixed (F-033, F-030, F-031, F-027): what the finish counts as work and says before it deletes the branches; put in the epic on 26 December, the user | #126 | #112, #129 (`finish_task.py`) |
| 40 | #167 | bug × product | none: two findings of the review of #126 left unfixed (F-028, F-029): two blocked states whose printed way out does not work; put in the epic on 26 December, the user | #126 | #139 (`worktree-setup.sh`) |
| 41 | #171 | bug × product | none: a discovery of the diagnosis of #167: the setup deletes without a word a repository cloned by hand where git lists no worktree; and F-010, F-011, F-012, F-016 and F-017 of the review of #167 (worktrees moved, copied or deleted by hand); put in the epic on 26 December, the user | #167 | #167, #139 (`worktree-setup.sh`) |
| 42 | #175 | bug × product | none: a discovery of the diagnosis of #128: a rollback of the harness is not recognised in a shallow copy, so it would start without the confirmation; put in the epic on 26 December, the user | #128 | #128 (`update_harness.py`) |
| 43 | #180 | bug × product | none: the discovery D-1 of the review of #133: a script that lacks a package starts itself again without end on the harness's interpreter, which in the tests is the Python that runs them; it cost three reviewers their time (#128, #133); put in the epic on 27 December, the user | none | #133 (`conftest.py`), #134 and #136 (`harness_env.py`), to compare at its plan |
| 44 | #184 | feature × product | none: found at the plan of #134: the finish can merge on checks made against the old base when the base of a pull request is changed on GitHub with no new commit; put in the epic on 27 December, the user | none | `finish_task.py`, `pr_ready.py`: compare at its plan |
| 45 | #189 | feature × product | none: the discovery D-1 of the review of #132 (the steps of a move of the harness tell the user to abandon it with `/sph-finish-task`, which merges an open pull request), widened by the user on 27 December: the abandon of a task gets its own command, `/sph-abandon-task`; the finish only merges and sends to it; the issue of an abandoned task is asked about each time; work that is not pushed is destroyed only on a yes | #184, #132 | #184, #166 (`finish_task.py`, the finish's prompt), #132 (the pages), `_move_steps.md.j2`, `update_harness.py`: compare at its plan with #136 |
| 46 | #191 | feature × product | none: added on 28 December by the user, for whom a pre-commit run of the harness's tests of 17 minutes, one at a time on the machine, is unacceptable: measure where the time goes, a target duration asked at the plan, then the levers (a selection by impact beside the static one, as Quiet Solar's gate has with `pytest-testmon`; the slowest tests made cheaper; two runs at once; shards in CI), with nothing dropped of what the gate guarantees | #136, #189 | `verify.py`, `harness_select.py`, the tests and their support (`conftest.py`), `requirements.txt`: compare at its plan with #137, #138 and #139 |
| 47 | #195 | feature × product | none: added on 28 December by the user, who finds principle 8 too limiting: a project may be named in an issue, in the pull request and the story of the task that fixes it, and in the ledger of an epic, when the defect or the example comes from it; never in what the projects receive, nor a path of a machine or a private detail anywhere | — | `docs/product/principles.md`, the prompts of `sph-review-correctness-hunter` and `sph-review-fit-auditor`: compare at its plan with #191, which changes a reviewer's prompt |
| 48 | #196 | feature × product | none: cut from #191 on 28 December (the user: three tasks): the harness's tests made light, about 40 test files rewritten, from 54,492 programs started to about 14,446 in the trial of the plan of #191; its plan shows the user the full list of what is no longer proven. At its plan the user kept real git everywhere, with no imitation of git, and set the target in time: at most two thirds of the time before; merged on 29 December at 48 %, 57 % and 60 % | #139, #191 | the test modules that #139 changes, which is why it comes after; `SPHarness/tests/review_loop/` |
| 49 | #197 | feature × product | none: cut from #191 on 28 December: a warning when the tests grow heavy again, the count of the programs that they start shown at each pull request and in the finish message, a page on writing a light test, the reviewer's rule; nothing blocks (the user). At its plan the user replaced the count of programs by the time of a run, remembered and compared with the time before and with a reference, with no run added on GitHub | #191, #195 | the reviewers' prompts that #195 changes |
