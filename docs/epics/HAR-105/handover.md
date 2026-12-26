# Hand-over of 26 December

For the session that takes epic #105 over. It was written by the session that led the epic from 24 to 26 December, at 00:50 on the 26th, when nothing was running and the user was about to switch to another Claude account. Read it after `README.md` and the ledger's summary. It holds what no script gives.

## Where the epic stands

16 of its 36 tasks are over.

- **Merged (15):** #106, #107, #108, #109, #110, #111, #113, #114, #115, #121, #122, #123, #127, #143, #146.
- **Closed with no pull request (1):** #119. Its rule is in the plan of #117.
- **Planned, implementation not started (7):** #112, #116, #117, #118, #120, #125, #126. Each story is committed and pushed on its branch, in its worktree.
- **Not started (13):** #124, and #128 to #139.

Nothing runs. No question waits for the user.

## What to start, and in what order

The user asked that nothing new start until they had switched accounts (order O-19). Once they have, lift it and start the seven implementations.

Before each start: merge `origin/main` into the task's branch, render its agents (`python SPHarness/scripts/render_agents.py` in its worktree), start it with `next_step.py … --launch --led`, and send it one message that says what was merged since its plan and which files it shares with a task that runs.

What they share, by the file names of their stories, compared on 26 December:

| | #116 | #117 | #118 | #125 | #126 |
|---|---|---|---|---|---|
| **#112** | 3 files | 5 | 4 | 4 | 9 |
| **#116** | | none | none | none | 2 |
| **#117** | | | 4 | 1 page | 3 |
| **#118** | | | | 1 test file | none |
| **#125** | | | | | 2 |

- **First, together:** #116, #118 and #125. #118 and #125 share one test file, `test_markers.py`, which the order O-15 allows.
- **Then, one after the other:** #117, #126 and #112. Compare again after each merge ("After a plan").
- **#120** comes after #117, with which it shares four files, and never beside #116: both change `project_settings.py`, `check_project.py` and `settings.md`.

Notes for two of them, to send at their start:

- **#112:** on 25 December Claude Code listed the finished diagnosis of #122 as `idle/blocked`, not `done`, while seven other finished plans were `idle/done`; its report ended with the by-hand command of the next phase. The rule of #112 that leaves out a session listed as finished would still warn about that one.
- **#120:** the user answered that the ledger's writes get a `--push` option before the plan found that the gain is small: 80 of the 97 pushes of this epic were already chained with a ledger command. They were told, and may take it out (its D10, D11, C-3, AC-7, AC-8 and task 3).

What the tasks not started wait for:

| Task | Waits for |
|---|---|
| #124 | #118 |
| #133 | #125 |
| #128 | #112, #117, #126 |
| #129 | #112, #126, #128 |
| #130 | #116, #118, #120 |
| #131 | #124, #129, #130 |
| #132 | #131 |
| #134 | #120, #124, #129, #133 |
| #135 | #134 |
| #136 | #132, #135 |
| #137, #138 | #136 |
| #139 | #131, #137, #138 |

## The orders in force

- **O-4:** in every message and card, name a task by its number, its name and a few words on what it is for.
- **O-5:** no timed wake-up. The watch, `epic_watch.py`, does it since #143.
- **O-15:** a ready task that shares one test file alone with a running one is started without asking; say so each time. Beyond that, the strict rule holds.
- **O-17:** push the ledger and the documents only at a pause, before a release and at the end of the epic. The rule is in the plan of #117 for the other projects.
- **O-19:** start nothing until the account switch. Lift it once the user says that the switch is done.

## How the user wants to be asked

- In French. One card at a time. Before each card, a short message in plain words: the context, what the phase settled alone, then `My view: <answer> — <why>`. The options say whose choice each is.
- They often answer "explain", or with a question. Answer in text, repeat the whole question with its options, and ask no card until it is settled.
- They sometimes pick an option by mistake and say so at once. Tell the phase to hold before anything else.
- They decide by cost. Seven times they chose to add a late finding to a task of the epic rather than file an issue. They reduced or closed three tasks once a reason proved weak: #119, #116 and #120.
- They want your own view, and they want to hear it when a reason that you gave was wrong. On 25 December two of mine were: that a push to `main` starts CI here (it does not), and a figure of 114 lines that was 131.
- Check a fact before you recommend on it, and run `date` before you write a time: four of my messages to phases carried a wrong one.
- Relay the "to know" lines of a phase's report. Once I gave only "the diagnosis is over", and they asked for the rest.

## Quota and accounts

- On 25 December the subscription's week went from 32 % to 58 %, and the 5-hour window passed its limit three times. The user declined API mode twice. At 00:46 on the 26th the script proposed it a third time; I did not put it to them, since nothing was to start. Run `api_mode.py check` before the first start under the new account.
- The leading session was a large part of that cost: at the end each of its requests read 800,000 tokens. Past about 400,000, write a hand-over note as a to-do of the ledger, tell the user to type `/clear` then `/sph-epic 105`, and wait. #120 will make the harness say when.
- `.sph/switch-account/`, which git does not track, holds a script and a page for carrying sessions from one account to the other. Only its `list` was tried.
- The limit of tasks at once is 9, in `.sph/settings.local.json`.

## Not released

15 pull requests were merged since the release `v2026.12.24.1`. A release is the user's call. Before one: push the ledger, tell them that it can start, and push nothing until it has ended. Tell them then that a project which requires the check `SPH Lane Check` alone on GitHub must require `SPH Harness tests` too. The wait at the end of a release, from #127, has never run on a real release.

## To bring to the user when the time comes

- A follow-up that I owe them since 25 December: the page `lead-epic.md` should tell the leading session to name a task by what it does, as O-4 does for this epic. It needs their yes; #131 could take it.

## What is in no file

- The sessions of the finished plans and diagnoses of #112, #116, #117, #118, #120, #125 and #126 are still listed, idle. They are of no further use: the finish of each task removes its own. If the new account does not list them, nothing is lost.
- The local branch `HAR_119` holds the story of the closed task. Its remote branch is deleted.
