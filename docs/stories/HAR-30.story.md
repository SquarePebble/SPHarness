# HAR-30 — One command moves a project to a published version of the harness

## Problem

A project moves to another version of the harness by hand today, following
`SPHarness/docs/install.md`, "Move to another version": find the tag, fetch it and check
it out in `SPHarness/`, `git add SPHarness`, rebuild the harness's environment, run
`sync_project.py`, then `check_project.py` and the project's checks, then a pull request.
The same steps at every publication, in every project: tedious, and easy to get wrong.

A version that asks something new of the projects (an upgrade note) says so only in a
story of the harness's own repository, which no project receives: a project that moves
cannot know.

## Goal

One command of the harness, shipped to every project, does the whole move:

    /sph-update-harness [release-vYYYY.MM.DD.N]

With no tag it takes the latest published version. It sets a small task of the project
up, and a session in that task's worktree moves the submodule, rebuilds, syncs, checks,
commits and opens the pull request by itself. It writes no code of the project: when an
upgrade note asks the project to adapt, or a check fails and needs a real fix, it offers
to hand the work to an issue of the project, which goes through the normal pipeline. The
user reads the result, the change of the agents' rights first, and answers "Finish the
task?".

## Decisions

| ID | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | `/sph-update-harness` runs in the session that receives it, on the main checkout, as `/sph-setup-task` does. It first checks the version asked for, read-only; only a real move sets the task up (issue, branch, worktree, lane `feature` × `factory`) and starts a session in the worktree, as a new phase `update-harness`, which does the move (user's choice, intake). | Nothing is filed when there is nothing to do; the move runs where every task runs, in its worktree, in a session the app and the phone show. | The whole move in the main session, working in the worktree by its path: one session fewer, but a finish that cannot close the session it runs in, and a main session busy for the whole move. |
| D2 | The setup asks no question: the lane and the short name are fixed (`feature` · `factory`, "harness `<YYYY.MM.DD.N>`"), and typing the command is the yes. | A question with one sensible answer is not asked (principle 1). | Setup's usual question on the lane and the short name. |
| D3 | The upgrade notes are a page shipped with the harness, `SPHarness/docs/upgrade-notes.md`: one `## <title>` section per demand, in generic words, what every project must do. The notes of a move are the sections the new version's page has and the old version's page lacks, by title (user's choice, intake). (durable → `docs/project/rules.md`: this repository's case-2 rule must write the section; a follow-up, the page being the factory's) | The page travels with the version that brings the demand, on `release`, with no stamping of the version at release time; a demand that lands in several releases is still shown once. | Notes in the release's tag or commit message (the publication workflow, the factory's, would have to carry them); no notes in this task. |
| D4 | Only a harness held as a submodule moves. A project that holds it as plain files is told so, with the way to replace the directory by the submodule (`install.md`, "Replace the directory by the submodule"), and nothing is done (user's choice, intake). | A plain-files project records nowhere the address of the harness's repository. | A new setting for that address, and a copy of `release`'s tree over the directory. |
| D5 | "Stop", at an upgrade note or a failure, ends the session's work and keeps the task as it stands: issue, branch, worktree, nothing committed. The user picks it up later by reopening the session (the move is then a no-op, and the steps run again), or abandons it with `/sph-finish-task`; `start` also offers both when it finds the open move (D17) (user's choice, intake). | Nothing is lost without the user knowing (principle 2). | A stop that abandons the task at once. |
| D6 | The move is purely mechanical: no plan, no story, no review loop, and the session changes no file of the project itself. What stands in for a review is `check_project.py`, the pre-commit run (`verify.py --commit`: the lane check, doc drift, the project's checks and impacted tests), CI on the PR, which the finish waits for, and the user's reading of the change of rights before "Finish the task?". Real work goes to an issue of the project (D18) (user's choice, alignment check). | The move's risks are a broken project, which the checks and CI catch, and new rights, which only a person can judge; an adaptation is real code, which the normal pipeline plans and reviews. | The session adapting the project or fixing a check itself, with one review round on that work (the user's first answers at the alignment check, which this choice replaced); a plan and a review on every move. |
| D7 | The two install commands, `sync_project.py` and `check_project.py`, are run by the script's verb `sync`, with the rebuild of the environment, and only when `SPHarness/` holds exactly the commit that the harness's origin publishes under the task's tag, with no local change: a commit made there, or anything `git status` reports in it — a file edited or added; what its own `.gitignore` ignores, Python's caches, does not count (R1-24); otherwise `sync` refuses and runs nothing. The agent never runs the two commands itself, so no permission prompt stops the move (user's choice, round 1, R1-22). | Principle 7: a background session's permission prompt is answered from a terminal. The reason those commands have no right — an agent could edit the original of the rights, then run the sync and widen its own rights — does not hold on files that match the published version: the rights then come from the harness's maintainer, and the user reads them before the merge (D12). | The two permission prompts kept, and the principle breached; a right for the two commands in every case. |
| D8 | A published version older than the one the base records is a rollback, not a refusal. `start` with no confirmation sets nothing up and answers `rollback`; the session asks on a card, naming it a rollback from the current version to that one; on yes it runs `start` again with `--rollback`, and the task does the same steps as a move forward. Only a tag that is not a published version is refused (user's choice, round 1, R1-1). | Going back to an older published version is the emergency move when a new version breaks a project, and it must work from the phone. | Refusing every older version, the hand steps as the way back; allowing only older versions that ship this command. |
| D9 | The version a project is "at" — `from`, for `start`, `move` and `sync` alike — is the commit that `origin/<base>` records for `SPHarness`, never the index nor the files; it is compared with the tag's commit on the harness's origin. The same commit is `current`; the tag's commit an ancestor of the recorded one is a rollback (D8); any other case moves, a recorded commit that is on no `release-v*` tag (taken from a branch of the harness) included; a commit git cannot find, once fetched, is `error`. The versions shown are the `VERSION` file of each commit, else its `release-v*` tag, else its short commit (R1-16, R1-21). (planner's call) | The base is what the task starts from; the main checkout may be behind it, and the index holds the new commit once `move` has staged it, so a rerun after a stop would lose the notes. | The main checkout's files; the index. |
| D10 | A new script, `SPHarness/scripts/update_harness.py`, does the deterministic work in four verbs: `start` (check the version asked for, then set the task up through `setup_task.py`), `move` (in the worktree: fetch, check out and stage the tag, and the new notes), `sync` (in the worktree: D7, then the PR's summary), `handoff` (in the worktree: D18). Each verb acts on the tree it is run in, wherever the script lies; the agent finds the main checkout's script (D16) through a render variable, the path of the worktree's main checkout. The agent runs the rest. (planner's call) | Scripts do the deterministic work; the agent acts on their JSON. | The steps written out in the agent's prompt; one verb per step of the agent. |
| D11 | The target version travels in the issue's body, a line `Harness version: release-vYYYY.MM.DD.N`, which `move` reads. (planner's call) | The worktree session needs it, and the issue is the task's one record. | A file in the worktree; an argument the agent copies from the issue title. |
| D12 | The PR's summary, written by `sync` at its end and passed to `create_pr.py --summary`, says the versions before and after, the upgrade notes the new version brings, which the user went on past (D19), each file outside `SPHarness/` that the task changed, and the change of `.claude/settings.json`: each right added, each right removed, and each other key changed. The session prints the same before "Finish the task?". The summary comes out of `sync`, not out of a verb run after it: after a rollback below this command's first version, `sync` rewrites the rights from that version, which has none for `update_harness.py`, and a verb run after it would wait on a permission prompt (R1-23). (planner's call) | The issue asks it; it describes the change, it proves no check ("Pull requests" of `rules.md` stays true). | The rights in the session's message only. |
| D13 | `create_pr.py` writes the `Story:` line only when the story file exists in the tree (user's choice, round 1, R1-2). | A move has no story; a link to a missing file misleads. | A link to a missing file in every move's PR; a story written by the session for each move. |
| D14 | The `update-harness` agent runs on the `fast` class, the one `models.py` gives to mechanical work (user's choice, alignment check). | It runs scripts and reads their JSON; its stops are cards; it writes no code (D6). Sub-agents and helpers make most of the cost today. | `deep`, while the session was to adapt the project itself; `light`, as setup. |
| D16 | In the worktree, the session runs every verb of `update_harness.py` (`move`, `sync`, `handoff`) from the main checkout's harness — the version that started the move —, never from the worktree's `SPHarness/`, which `move` changes. (planner's call) | A rollback's version may predate this script; the verbs' code is then always one that knows them. The two install commands that `sync` starts are the worktree's: the version moved to. | The worktree's copy, which a rollback below this command's first version removes. |
| D17 | `start` finds a move still open — an open issue labelled `kind:feature` and `target:factory` whose body holds the line `Harness version:` outside a code fence (an issue that quotes a move's body is none; review round 1) — before it sets anything up, and answers `open-move`: the session asks on a card to pick that task up (its session started again in its worktree, or its setup run again when it has none) or to abandon it and start this one (its PR closed unmerged, its worktree and branch removed with their local work, its issue closed as not planned, then the new move set up) (user's choice, alignment check). | Two moves at once would conflict at the merge; a stopped move is the usual case, and both ways forward are one tap. | A second task set up with no word; a refusal that only names the open one. |
| D18 | The hand-off. When the session stops on a note or a failure, its card offers to file an issue of the project. On yes, the verb `handoff` files it — a sub-issue of the move's issue, labels `kind:feature` and `target:factory`, title `Move the harness to <version> and adapt` (`Roll the harness back to <version> and adapt` for a rollback), its body the notes' text or the failure's, the version, and the hand steps of `install.md` —, closes the move's PR when one is open, and closes the move's issue as not planned, with a comment naming the new one. A rerun after a partial failure files nothing twice: an open sub-issue of the move's issue with that title is taken as the one filed (R1-27). The session then runs the finish, which removes the worktree and the branch with the staged move (user's choice, alignment check; the details are the planner's call). | The adaptation or the fix is planned, implemented and reviewed as any task; nothing of the move is lost that the new task cannot redo in one command. A sub-issue, as every issue filed from a task. | The move's own issue relabelled and handed to the plan phase; a new issue not linked to the move. |
| D19 | The cards of the session. On new notes: file an issue and abandon this move (D18), go on (the project needs nothing for them), or stop (D5). On a failed step of `sync` or a red pre-commit run: try again (a cause that passes, such as a lock given up or an origin that did not answer), file an issue and abandon this move (D18), or stop (D5). On a refused `sync` or a `missing:` line, which a retry cannot change: file an issue and abandon this move, or stop (R1-32). The body of the issue holds the note, or the failed step's output. (planner's call, from the user's answers) | The user decides whether the project needs work; the session never decides it, and never codes it. | A note always handed off, even one the project already satisfies. |
| D15 | One release, not split. (planner's call) | The script alone does not give the goal (a command that does the move), and no part carries a risk the others do not. | A first slice with the script and the notes page, a second with the command and the phase. |

## Contracts

### New

- **The command** `/sph-update-harness [release-vYYYY.MM.DD.N]`, written in projects by
  `sync_project.py` from `SPHarness/install/commands/sph-update-harness.md`. It runs in
  the session that receives it, on the main checkout, and runs
  `update_harness.py start`.
- **`python SPHarness/scripts/update_harness.py start [--tag release-vYYYY.MM.DD.N] [--rollback]`**, on
  the main checkout. One JSON object on stdout, always with `status` and `message`
  (the text the session prints as it is):
  - `started`, exit 0: the task is set up and its session started; the object also
    holds `from`, `to` (below), `issue`, and the JSON of `setup_task.py` under `setup`;
  - `current`, exit 0: the project's base already records that version; nothing done;
  - `unknown`, exit 1: the tag is not a `release-v*` tag of the harness's origin; nothing
    done;
  - `rollback`, exit 0: the version is older than the one recorded and `--rollback` is
    not given; nothing done; `message` names the two versions, for the card that asks.
    With `--rollback`, an older version is `started`, its issue titled `Roll the
    harness back to <version>`;
  - `not-submodule`, exit 1: the harness is plain files; nothing done;
  - `open-move`, exit 0: a move is still open (D17: the lane of a move, and the line outside
    a code fence); nothing done; it holds `issue`, and
    `answers`, a list of `{"label", "run"}`: `Pick it up` (`next_step.py … --next-cmd
    update-harness --launch` in its worktree, or `setup_task.py <N> --short-name …
    --next-cmd update-harness` when it has none) and `Abandon it and start this one`
    (`start` with the same arguments and `--replace-open <N>`). With `--replace-open <N>`,
    `start` closes N's PR unmerged when one is open, runs `finish_task.py --work-dir <its
    worktree> --discard-local-work` (with `--cleanup-closed-pr` when the branch has a PR closed
    unmerged, by it or before) when
    its worktree exists, closes N as not planned, then goes on;
  - `error`, exit 2: the harness's origin does not answer, a commit cannot be found,
    the settings cannot be used, or the setup failed (its JSON under `setup`). When
    the setup had filed the issue (`setup.filed_issue`), `message` gives the command
    that sets that issue up again, `setup_task.py <N> --short-name … --next-cmd
    update-harness`, so that no second issue is filed;
  - `wrong-place`, exit 2: run outside the main checkout; nothing done. In a worktree,
    `message` says to run it on the main checkout, and, to pick a stopped move up, to
    start `claude --agent sph-update-harness` in its worktree.

  With no `--tag`, the newest `release-v*` tag of the harness's origin, by the numbers of
  `YYYY.MM.DD.N`. `from` and `to` are `{"version", "commit"}`, `to` also `tag`. The
  issue it files: title `Move the harness to <version>`, labels `kind:feature`,
  `target:factory`, its body holding the line below. `wrong-place` and `not-submodule`
  are checked before any fetch; `open-move` after the version is known to need a move
  (never on `current` nor `unknown`) and after a rollback is confirmed: `rollback` without
  `--rollback` answers first, and `Abandon it and start this one` keeps `--rollback`
  (R1-33).
- **The issue body line** `Harness version: release-vYYYY.MM.DD.N`.
- **`python <main checkout>/SPHarness/scripts/update_harness.py move`**, in the task's worktree: reads the
  line from its issue, fetches the tag in `SPHarness/`, checks it out and stages
  `SPHarness`. JSON: `from`, `to`, `notes` (a list of `{"title", "text"}`: the sections
  of the new `upgrade-notes.md` absent from the old one), `moved` (false when the
  submodule was already at the tag: a rerun changes nothing). Exit 0 done, 1 the issue
  holds no such line or the tag is gone, 2 git or `gh` failed.
- **`python <main checkout>/SPHarness/scripts/update_harness.py sync`**, in the task's
  worktree: when `SPHarness/` is at the commit that the origin publishes under the
  issue's tag and holds no local change, runs `harness_env.py --setup`,
  `sync_project.py` and `check_project.py` of the worktree's `SPHarness/`, in that order,
  the first that fails ending the run. JSON: `steps`, one `{"name", "exit", "output"}`
  per step run, and `ok`; when every step passed, also `summary` (the Markdown for
  `create_pr.py --summary`), `from`, `to`, `notes` (computed as `move` does, between the
  commit `origin/<base>` records and the one the index records), `files` (the paths
  outside `SPHarness/` that differ from the base in the worktree, committed or not),
  `rights` (`{"added": [...], "removed": [...]}`, the entries of `permissions` of
  `.claude/settings.json`), and `settings` (the other keys of that file that changed).
  Once `sync_project.py` has run, `kept_rights`: the rights of `update_harness.py` that
  the version moved to took out, written in the worktree's `.claude/settings.local.json`.
  Exit 0 every step passed; 1 a step failed, or `SPHarness/` is not the published tag
  untouched (`refused`, with why; no step run); 2 git failed.
- **`python <main checkout>/SPHarness/scripts/update_harness.py handoff (--notes |
  --failure-file <path>|-)`**, in the task's worktree: files the issue of D18 (`--notes`:
  its body the text of the notes, computed as `move` computes them, from the base's
  commit; `--failure-file`: the file's text, or the standard input's for `-`, its start
  cut past 60000 characters), or takes the open issue that an earlier run filed
  (`issue_links.filed_already`, linked when it is not yet), then closes
  the move's PR when one is open and the move's issue as not planned, with a comment
  naming the new issue. The new issue's body never holds the line `Harness version:`.
  JSON: `issue`, `url`, and `finish`, the command that removes the worktree
  (`finish_task.py --discard-local-work`, with `--cleanup-closed-pr` when the branch has a
  PR closed unmerged: with no PR the finish only cleans up). Exit 0; 1 the tag is gone; 2
  `gh` or git failed —
  when the filing failed, nothing is closed.
- **The page** `SPHarness/docs/upgrade-notes.md`: an introduction, then one `## <title>`
  section per demand. A title is never reused for another demand.
- **The phase** `update-harness`, agent `sph-update-harness`, session word `sph-update`:
  accepted by `setup_task.py --next-cmd` and `next_step.py --next-cmd`, rendered by
  `render_agents.py` as an orchestrator that asks the user, with a model row. Started
  outside a task's worktree, the agent says so and stops, pointing to the command.
- **The rights** for `update_harness.py` in `SPHarness/install/claude-settings.json`, in
  the two forms of every script's (`SPHarness/...` and `**/SPHarness/...`).

### Changed

- **`create_pr.py`**: the `Story: <path>` line is written only when that file exists in
  the tree; `Fixes #<issue>` is unchanged.
- **The two install commands' rule** (`install.md`, "Why no right for these two
  commands"): still no right names them; `update_harness.py sync` runs them on the
  published files alone (D7).

## Design

**On the main checkout.** `/sph-update-harness [tag]` runs `update_harness.py start`.
`start` refuses a plain-files harness (`harness_submodule.is_submodule`), reads the
commit the base records (`harness_submodule.recorded` on `origin/<base>` after a fetch of
the project), fetches the tags of the harness's origin in `SPHarness/` (tags only:
nothing checked out), picks the tag asked for or the newest, and compares (D9): the same
commit → `current`; not a `release-v*` tag of the origin → `unknown`; the tag's commit an
ancestor of the recorded one → `rollback`, unless `--rollback`. Otherwise it writes the
issue's body and runs `setup_task.py --new --title … --body-file … --labels
kind:feature,target:factory --short-name "harness <version>" --next-cmd update-harness`,
and passes its JSON on. Before the setup, an open move answers `open-move` (D17). The
session prints `message`; on `rollback` it asks, on a card, "Roll the harness back from
`<from>` to `<to>`?", and on yes runs `start --tag <tag> --rollback`; on `open-move` it
asks `answers` on a card and runs the one chosen. Nothing else is asked.

**In the worktree**, the `sph-update-harness` agent, which runs each verb from the main
checkout's harness (D16):

1. `update_harness.py move`. When `notes` is not empty, it shows each note and asks the
   card of D19: file an issue and abandon this move, go on, or stop.
2. `update_harness.py sync` (D7), then `python SPHarness/scripts/verify.py --commit`,
   with no render of the agents in the worktree (the version moved to may predate this
   phase, and its render would remove the move's own agent; review round 1), with the
   time limit the implement
   agents give it (it may first wait for another heavy run). A refused or failed sync, a
   `missing:` line, or a red run: it shows what failed and asks the card of D19: try
   again (the steps again from `sync`), file an issue and abandon this move, or stop. It
   changes no file of the project itself (D6).

   **The hand-off** (D18): `update_harness.py handoff --notes`, or `--failure-file -` with
   the failed step's output on its standard input, in a heredoc: the agent has no tool to
   write a file, and a shell redirect would wait on a permission prompt (review round 1);
   its start is cut past 60000 characters, under GitHub's limit; then the finish, as
   a sub-agent, with the command of its `finish`; the session prints the new issue's link
   and how to start it (`/sph-setup-task --issue <M>` on the main checkout).
3. Commits everything (`<prefix>-<N>: move the harness to <version>`), then
   `create_pr.py --title "Move the harness to <version>" --summary <the summary of the
   last sync>`.
4. Prints the summary, the change of rights first, then asks "Finish the task? It merges
   the PR as soon as CI is green." and runs the finish as the implement agents do (the
   same macro, its variant `move`: a `blocked` finish, a red CI say, is asked on the
   failure card of D19, never fixed in the session). A session started again once the PR
   is open goes straight here, with the summary that the PR holds (user's choice, review
   round 1).

A hand-off to this phase (`next_step.py`, "Pick it up") renders the agents with the
templates of the harness that runs it when the worktree's version has no template for
the phase: after a rollback below this command's first version, the move's agent still
exists (review round 1).

The agent is rendered by the version that starts the move (the worktree's setup renders
it before the move), and so are the verbs it runs (D16). The other scripts it calls after
`move` — `verify.py --commit`, `create_pr.py`, `finish_task.py` — and
the two install commands are the version moved to, newer or older: they keep their
arguments across versions.

**The notes.** `move` reads `docs/upgrade-notes.md` at the old and the new commit (a
missing page holds no section) and keeps the new version's sections whose `## ` title the
old page lacks. `from` is always the commit the base records (D9), so a rerun of `move`
after a stop gives the same notes.

## Acceptance criteria

The tests build a sample project whose harness is a submodule with a local origin
(`SPHarness/tests/_sample.py`, `make_submodule`, `publish_harness`), with two published
versions, and fake GitHub.

- **AC-1** — `start` with no tag, on a project at the first version: `status` `started`,
  `to` the newest tag, and `setup_task.py` run with the issue's title, the labels
  `kind:feature,target:factory`, `--next-cmd update-harness` and a body holding
  `Harness version: <newest tag>`. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-2** — On a project at the first of three versions, `start --tag <the second>`:
  `started`, `to` the second tag. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-3** — `start` on a project whose base records the newest version: `current`,
  exit 0, no issue filed, no setup run. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-4** — `start --tag` with a tag the origin does not have, and with a tag that is
  not `release-v*`: `unknown`, exit 1, nothing filed. Verified by:
  `SPHarness/tests/test_update_harness.py`.
- **AC-5** — `start --tag <an older version>`: `rollback`, exit 0, its `message` naming
  both versions, nothing filed; the same with `--rollback`: `started`, the issue titled
  `Roll the harness back to <version>`. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-6** — `start` on a project whose harness is plain files: `not-submodule`, exit 1,
  its message naming `install.md`, "Replace the directory by the submodule". Verified
  by: `SPHarness/tests/test_update_harness.py`.
- **AC-7** — `move` in a worktree whose issue names the newest tag: `SPHarness` is at the
  tag's commit and staged; `from`, `to` give the two versions; `notes` holds exactly the
  section that the newest version's `upgrade-notes.md` adds; a second run gives `moved`
  false, the same `from` and the same `notes`, and changes nothing; an issue with no
  `Harness version:` line exits 1. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-8** — `sync` after a move whose new version adds one right and removes one in
  `claude-settings.json`: `rights` names both, `files` lists
  `.claude/settings.json` and no path under `SPHarness/`, `notes` holds the new
  version's note, and `summary` holds the two versions, the note's title and both
  rights. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-9** — `setup_task.py --next-cmd update-harness` and `next_step.py --next-cmd
  update-harness` are accepted, the session word `sph-update`; `render_agents.py`
  renders `sph-update-harness` with the model of the `fast` class, as an orchestrator
  that holds the question tool. Verified by: `SPHarness/tests/launchers/test_phase_mapping.py`,
  `SPHarness/tests/launchers/test_next_step_cli.py`, `SPHarness/tests/test_setup_task.py`,
  `SPHarness/tests/test_models.py`, `SPHarness/tests/agents/test_agent_tools.py`.
- **AC-10** — The rendered `sph-update-harness` states its rules: the cards of D19 on a
  new note and on a failure; a stop keeps the task; it changes no file of the project
  itself; on the hand-off it runs `handoff`, then the finish; it runs the verbs from the
  main checkout's harness and the install commands only through `sync`, never by name;
  it prints the change of rights before "Finish the task?". The command's page asks the
  rollback card on `rollback`, and `answers` on `open-move`.
  Verified by: `SPHarness/tests/agents/test_update_harness_agent.py`.
- **AC-11** — `sync_project.py` writes `.claude/commands/sph-update-harness.md` in a
  project, and the project's `.claude/settings.json` gains the two rights of
  `update_harness.py`. Verified by: `SPHarness/tests/test_sync_project.py`.
- **AC-12** — `create_pr.py` on a task with no story file writes `Fixes #<N>` and no
  `Story:` line; with the story file, both, as before. Verified by:
  `SPHarness/tests/test_create_pr.py`.
- **AC-13** — The docs say it: `install.md`, "Move to another version" and "Update",
  give the command first and keep the hand steps as the way without it, and say where a
  version's upgrade notes are; `upgrade-notes.md` says what a note is and how the command
  shows it; `phase-protocols.md` has the phase `update-harness`: its steps, its cards, the hand-off and the open move; `overview.md` lists it
  among the phases; `method.md`'s table has its row (started by `/sph-update-harness` on
  the main checkout; by hand, `claude --agent sph-update-harness` in the worktree);
  `harness.md` counts `/sph-update-harness` among the commands that run in the session
  ("Ways to start a phase", and its traps); `install.md`, "Why no right for these two
  commands", says that `sync` runs them on the published files alone, and why; `rules.md`,
  "Pull requests", writes the story link only when the task has a story; `install.md` says
  that an older version is a rollback, asked on a card. Verified by: manual check of the
  seven pages.
- **AC-14** — On a sample project whose newest version makes `check_project.py` report a
  `missing:` line, `move` then `sync` in the worktree: exit 1, its last step
  `check_project.py` with that line, the trigger on which the agent stops and asks
  (AC-10). Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-15** — `start` whose setup fails after filing the issue: `error`, exit 2, and
  `message` names `setup_task.py <N>` with `--next-cmd update-harness`; `start` run in a
  task's worktree: `wrong-place`, exit 2, nothing fetched or filed. Verified by:
  `SPHarness/tests/test_update_harness.py`.
- **AC-16** — `sync` after a clean `move`: exit 0, the three steps run, the project's
  `.claude/settings.json` synced. After a file of `SPHarness/install/` edited, and after
  a commit made inside `SPHarness/`: exit 1, `refused`, no step run, `.claude/settings.json`
  unchanged. A second `sync` after a clean one (Python's caches written in `SPHarness/`):
  exit 0. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-17** — A rollback to a version that has no `update_harness.py`: `move` and `sync`,
  run from the main checkout's harness in the worktree, both succeed, and `sync`'s
  `rights` lists the two rights of `update_harness.py` as removed. Verified by:
  `SPHarness/tests/test_update_harness.py`.

- **AC-18** — `handoff --notes` after a `move` that found a note: one new issue, a
  sub-issue of the move's issue, labels `kind:feature,target:factory`, title `Move the
  harness to <version> and adapt`, its body holding the note's text and the version and
  no `Harness version:` line; the move's issue closed as not planned, with a comment
  naming the new one; with no PR, `finish` names `--discard-local-work` and not
  `--cleanup-closed-pr`, and running it removes the worktree and the remote branch (the local
  branch, which holds no commit, is kept, as every finish without a merge keeps it).
  `--failure-file`: the body holds the file's text. A filing that fails: exit 2, the move's
  issue still open. A second run after the move's issue failed to close: no second issue
  filed, the move's issue closed. Verified by: `SPHarness/tests/test_update_harness.py`.
- **AC-19** — `start` while an open issue's body holds `Harness version:`: `open-move`,
  exit 0, its `issue` and the two `answers`, nothing filed nor set up; with
  `--replace-open <N>`: N closed as not planned, its worktree and remote branch removed, then
  `started`. Verified by: `SPHarness/tests/test_update_harness.py`.

## Task breakdown

The phase, its command, the rights and the script land in one commit: a phase with no
command, a `--next-cmd` the setup does not know, or a right whose script does not exist
(`tests/agents/test_claude_settings.py`) turns the gate red (R1-26).

1. **The phase, its agent and its command** (D1, D8, D14, D19; AC-9 to AC-11):
   `SPHarness/scripts/launchers/phases.py`, `SPHarness/scripts/models.py`,
   `SPHarness/scripts/render_agents.py` if its registry needs it,
   `SPHarness/scripts/agent_templates/sph-update-harness.md.j2`,
   `SPHarness/install/commands/sph-update-harness.md`,
   `SPHarness/install/claude-settings.json`; the tests that pin the phases, the
   orchestrators, the models, the agents' tools, the finish's offer and the rights
   (`tests/launchers/test_phase_mapping.py`, `tests/launchers/test_next_step_cli.py`,
   `tests/test_models.py`, `tests/agents/test_agent_tools.py`,
   `tests/agents/test_prompts_match_code.py`, `tests/agents/test_claude_settings.py`:
   the pre-commit run's time limit), and
   `tests/agents/test_update_harness_agent.py`. Then `python SPHarness/scripts/sync_project.py`
   in the worktree, and commit this repository's own copies, `.claude/commands/sph-update-harness.md`
   and `.claude/settings.json`: CI's `check_project.py` fails without them.
2. **The notes page and the script** (D3, D7–D12, D16–D18; AC-1 to AC-8, AC-14 to
   AC-19), tests
   first: `SPHarness/docs/upgrade-notes.md`, `SPHarness/scripts/update_harness.py`,
   `SPHarness/tests/test_update_harness.py`, and `SPHarness/tests/_sample.py`, whose
   `HarnessOrigin` gains a published version: a `release-v*` tag on `release` and its
   `VERSION` file.
3. **The PR without a story** (D13; AC-12): `SPHarness/scripts/create_pr.py`,
   `SPHarness/tests/test_create_pr.py`.
4. **The docs** (AC-13): `SPHarness/docs/install.md`, `upgrade-notes.md`,
   `phase-protocols.md`, `overview.md`, `method.md`, `harness.md`, `rules.md`.

## Out of scope

- Installing the harness in a project that has none, or in one whose version predates
  this command: the command comes with the harness, so the first move to a version that
  has it is made by hand.
- Moving several projects at once; moving a project automatically at each publication.
- An issue filed by a hand-off is not an open move for `start` (its body has no
  `Harness version:` line): a `/sph-update-harness` while it is open sets a move up.
- Adapting the project to a note, or fixing a check, inside the move (D6).

## Follow-ups

- **The harness's own case-2 rule writes the note in the page.** (#32) `docs/project/rules.md`
  ("Tests", case 2) says that the upgrade note is a row of the story's `Decisions`; it
  must also say that the task adds it as a section of `SPHarness/docs/upgrade-notes.md`,
  in its PR, so that projects receive it. That page is this repository's (factory).

## Risks

- After `move`, the agent of the version that started the move calls scripts of the
  version moved to (Design): a version that changes the arguments of one of them breaks
  the move to it, and a rollback to a version whose arguments differ breaks too. A change
  there is a change of a contract.
- After a rollback below this command's first version, `sync` has removed the right of
  `update_harness.py` from `.claude/settings.json`: it writes the two rights in the
  worktree's `.claude/settings.local.json`, which git ignores (`kept_rights`), so that a
  second `sync` or the hand-off asks no question (user's choice, review round 2).
- After a rollback below this command's first version, the finish and the sweep are that
  version's, which do not know the session word `sph-update`: the finish still removes
  the task's own sessions from its record; a session left open is removed by hand.
