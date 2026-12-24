# HAR-70 — The phases that an orchestrator leads, on API credits

A follow-up of #52, out of the epic #47, run after it.

## Problem

Every phase runs on the user's Claude subscription. In a busy week its quota runs out: phases stop until the reset, and
so do the user's own sessions. The reviewers already move to the user's API credits when the subscription needs sparing
(`SPHarness/docs/adversarial-review.md`, "The account the reviewers run on"), but the phases cannot, although a phase run
as a `claude -p` process (#52) can be given a credential of its own.

Whole phases on credits are real money. The 72 past phases of this repository, priced from their kept conversations at
the public API prices of 2026-12-24, reviewers included: a plan about $11 (9 in 10 under $21, the dearest $45), an
implementation of the product about $22 (9 in 10 under $47, the dearest $57), the epic #47 about $510 for 11 tasks.
These are estimates. So nothing may move to the credits without the user's word, and they must see what it costs.

## Goal

The user tells their orchestrator "API mode", and from then on every phase that it starts, in an epic or not, runs on
their API credits, its reviewers included; "quota mode" goes back. The orchestrator proposes API mode when the
subscription needs sparing, and switches only on their yes; it comes back to quota mode by itself, and says so, when the
quota has recovered. The user knows which account pays for each phase, what
it cost and the total so far, and is alerted at every $30. With no key command set, nothing changes.

## Out of scope

- A task that the user leads by hand, with no orchestrator: it stays on the subscription (D6).
- A phase on the credits as a session: Remote Control refuses an API key, so it could not be followed from the phone.
- A session of a phase moved to the credits: only a run (`claude -p`) can change account.
- A cap on what a phase or an epic spends (D7). The user's own limit is on their Anthropic account.
- The orchestrator's own session: it stays on the subscription.
- The real bill: the amounts are Claude Code's own estimate; the Anthropic Console has the bill.

## Decisions

"The user" below: their answer at intake, through the orchestrator, 2026-12-24.

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | **Two modes, "API mode" and "quota mode", commanded in plain words** to the orchestrator, which asks to confirm API mode and switches on the yes, and sets quota mode at once (the user, during the review: it spends nothing; their first word was a confirmation both ways). Every phase that it then starts, of every task it leads, in an epic or not, runs on the account of the mode (the user) | One order covers everything the orchestrator does; the user never types an option | The reviewers' automatic rule for phases; always the credits once a key is set; a question at each epic |
| D2 | **A phase on the credits has its reviewers on the credits, always** (the user: "important"). They run inside it, as its sub-agents, so by construction; `run_reviewers.py` measures nothing there and says so (planner's call for the means) | A sub-agent runs on its process's account, and costs less than a reviewer's process of its own (17 % fewer tokens, measured by #22) | A `claude -p` process for each reviewer of such a phase |
| D3 | **To the credits, on the user's yes only; back to the subscription, by itself.** When the reviewers' rule says that the subscription needs sparing (the week ahead of 15 % a day, the 5-hour window at 80 %, or a limit reached), the orchestrator proposes API mode, and switches on the yes. It looks again at that yes: when the quota has recovered meanwhile, it says that the need is gone and stays in quota mode (the user, during the review). A reason counts "simply until the quotas are back" (the user, during the review): the figures alone tell, for the yes and for the return. A limit that they do not show, for one model can have its own, changes no mode: it concerns the phase that it stops (D5); an API mode that they order always switches. After a "no", not again before the 5-hour window resets when that window alone was the reason, else the next day. When the quota has recovered, it switches back to quota mode without asking, and says so. "Recovered" is a change that it sees while in API mode, from "needs sparing" to "no longer needs it": an API mode that the user asked for while the quota was fine lasts until they say otherwise, or until such a change (the user; "a change seen in API mode" is the orchestrator's reading, told to them). It looks when it starts a phase and at its periodic wake-up, which an orchestrator of a task outside an epic has too, while a phase of it runs (planner's call). The user switches either way at any time | Going to the credits spends money, so it needs a yes; coming back spends none. A mode forgotten costs about $33 a task | Switching to the credits by itself; asking before coming back, their first answer; coming back whenever the quota is fine, which would undo at once an API mode asked for in a quiet week |
| D18 | **No mechanism against a back-and-forth** (the user: "c'est de mon fait"): a return can only follow an API mode that they asked for or agreed to. "No longer needs it" means both windows, and a use that cannot be read changes nothing (planner's call) | Each move to the credits is a question that they can refuse, once for each window or day after a "no" | A lower threshold for the return; a minimum time in each mode |
| D4 | The rule and the measure are one piece of code, shared with the reviewers (the user) | Two rules would drift apart | A copy |
| D5 | **A switch holds for the phases started after it; a phase that runs keeps its account**, on every resume, by any orchestrator. When API mode ends, at the user's word or by itself, the message names the phases still on the credits, and offers to continue them on the subscription at their next turn (the user). A run that the subscription's limit stops may go on on the credits, on a yes that names it (shown to the user); when the figures do not show that limit, it is first sent on once on the subscription, for the quota may be back (the orchestrator's answer, on the user's rule in D3). A phase that has given its report is over: resumed later, for a correction, it takes the account of the mode (planner's call) | "Stop" must really stop the spending; changing account in the middle of a turn would cut it | Moving running phases by itself |
| D6 | **A task that no orchestrator leads stays on the subscription**; its reviewers keep today's rule. Asked for the API at its setup, the setup says to have an orchestrator lead it (the user) | A phase on the credits has no session, so someone must pass on its questions | The setup's session leading the task; its reviewers alone on the credits |
| D7 | **No cap. An alert at every $30 step** of the total spent in API mode by the epic, or by the task outside an epic (the user; the total rather than each phase: the orchestrator's reading, shown to them). One line in the orchestrator's session, which is enough (the user's correction, after the trial: a push to the phone is no part of it); nothing is stopped | They want to know, not to be stopped | A cap of $60 or $30 a phase; a cap for the epic |
| D8 | The cost is the one that Claude Code gives at each `result` of a run: each time the agent pauses, to wait for its reviewers for instance, and at the end of the turn. So an alert comes at the next wake-up after a pause, 30 minutes at most, or at the end of the turn, and may cover several steps (planner's call, shown to the user) | Checked on 2.1.357: no event holds a cost while the agent works | A price list in the harness, wrong at the next price; a server that collects Claude Code's metrics |
| D9 | **Credits refused or used up: the user is asked, and the phase waits**, keeping its account until they say so: go on on the subscription, or add credits and try again (the user) | They chose API mode for a reason, and only they know whether to add credits | Going on on the subscription by itself, as the reviewers do |
| D10 | **At each phase, one line when it starts, the account that pays; one when it ends, its cost and the total so far** (the user) | They see which phase was dear before the next one starts | One summary at the end of the epic |
| D11 | A phase on the credits runs as a process, whatever `epic_phases` says; the confirmation of API mode says so. Taken over by the user, it goes on as a session, on the subscription (the user); when its quota is used up, that session waits for the reset, and the orchestrator says so before the take-over | Remote Control, and so the phone, refuses an API key | A session on the credits, unseen from the phone |
| D12 | The mode is one file for the repository, on this Mac, in its git common directory: every orchestrator of the repository reads it and follows it, one that takes over included; the confirmation says so, and another orchestrator tells its user by the line of D10. Never in the project's shared settings (the user, for the file on this Mac and, at the alignment check, for every orchestrator of the repository) | Their money, their machine | `.sph/settings.json`; a file for each orchestrator, that a new one would not find |
| D13 | In the scripts, the account is one option, `--account credits\|subscription`, on the setup, the hand-off and the run (the user asked for the option at each; its name and default: planner's call, shown to them). Without it, a led phase takes the account of the mode | The user asked for one option from the setup to the reviewers; the default means that an orchestrator cannot forget it | An option that the orchestrator must pass each time |
| D14 | **The reviewers of a led phase follow its account, in quota mode too**; a task that the user leads keeps today's rule for its reviewers (the user: "et c'est tout") | "Stop using the API" would be untrue if a led phase's reviews still spent credits | Today's rule for every phase on the subscription |
| D15 | A phase that Claude Code pays with another key than asked (an `ANTHROPIC_API_KEY` in the environment) is a warning, on either account, once a key command is set (planner's call): the issue asks that the user know which account each phase ran on, and that nothing change with no key command | Claude Code takes that key first and says nothing; it is money the user did not choose to spend | — |
| D16 | The key's command reaches a run by a settings file in the git common directory, outside the task's record and its runs' files, mode 0600, removed at the end of the turn; it holds the command, never the key (planner's call) | The process outlives the script that started it, so a temporary file removed by that script, as for the reviewers, could go too early or stay for ever; the finish deletes the runs' files while its own turn still works | The settings inline on the command line, that `ps` shows; beside the run's events |
| D19 | The account of a run is in a file of its own (C-2), not in the run's entry of the task's record as the issue says (planner's call) | An older harness, in a worktree made before this change, does not know a new key of a run: it reads the record as unusable, starts an empty one and saves it, so the task's sessions and runs are lost at its next hand-off | The entry of the record; refusing the credits in such a worktree |
| D17 | Not made an epic (planner's call) | The mode without the alerts, or the alerts without the mode, is no use alone | A first task with the switch only |
| D20 | A trial on real credits before the merge: one tiny task led from start to finish, its review and its finish included (the user, at the alignment check), **with the fewest exchanges, review rounds and reviewers that prove that it works** (the user's correction: $15 to $35 was too much; no effort on the estimate either). The user's yes is asked right before anything is spent. Its alert step is lowered, so that an alert is seen. The lighter review is asked for in the trial task's own issue, no file changed, and the pull request says so; what costs nothing is checked first (implementer's calls) | A key that works, what it bills and a reviewer paid by it show only there | No paid trial; tiny runs only, under $1; a trial of $15 to $35 with the whole review |
| D21 | The phases use the key command that the reviewers already have, `reviewer_api_key_helper`: no key is added to the harness's settings (the user, during the implementation) | One key to set up, one place | A setting of its own for the phases |

## Contracts

### New

- **C-1 `SPHarness/scripts/api_mode.py`**, from any checkout of the repository; JSON on standard output. Exit 1,
  `{"error", "detail"}`, nothing changed; exit 2, bad arguments or project settings.
  - `state` → `{"mode": "credits"|"subscription", "key": true|false, "on_credits": [{"task", "phase", "session_id",
    "status"}]}`. It measures nothing. `mode` is `"subscription"` with no file, or with no key command set.
    `on_credits`: the current runs of every task of the repository on the credits, the latest of each phase, not taken
    over nor cut by a take-over, whose last message is not a `[phase: report]`.
  - `check` → the object of `state`, with `use` (the measure in words, or `null` when it cannot be
    read), `sparing` (whether the subscription needs it, or `null` when nothing says it), `propose`
    (`true` when API mode is to be proposed), `returned` (`true` when this call has just switched back to quota mode)
    and `why` (the reason of either, or `null`). It applies D3: `propose` is `false` in API mode, with no use read, and
    after a "no" that still holds. With no key command it measures nothing, and ends an API mode that was on, so
    that a key set again for the reviewers alone does not bring it back (the user, during the review).
  - `set credits|subscription` → the object of `state`. `set credits` reads the use first, so that the next `check` can
    tell a change; with no key command: exit 1, `no key`, the detail naming `SPHarness/docs/install.md`, "The reviewers
    on API credits".
  - `decline` → `{"until": "<time>"}`: the user's "no" to a proposal, until the time of D3.
  - `spent --issue <N>`, an epic or a task → `{"issue", "total", "phases": [{"task", "phase", "session_id", "cost"}],
    "alert"}`, in dollars. `alert` is the highest multiple of 30 that the total has reached and that no call has given
    yet, else `null`; giving it marks it as told. A task of an epic has none of its own: its epic's total has it (D7).
- **C-2 two files in the git common directory**, never committed, written under a lock: `sph-api-mode.json` (the mode,
  whether the subscription needed sparing at the last `set` or `check`, the "no" that holds) and `sph-api-runs.json`
  (for each run of `run_phase.py`: its task, its phase, its epic or `null`, its account, its cost on the credits, the
  last total of its conversation; and the last alert of each epic or task). They outlive the tasks' records, which the
  finish deletes. A run that is not in the second one is on the subscription. When the mode cannot be read, every
  script but `api_mode.py` takes the subscription, with a warning. When the runs cannot be read, `--resume` runs
  nothing, exit 1: the account could not be kept. `api_mode.py` exits 1 on either.
- **C-3 `--account credits|subscription`**:
  - `run_phase.py --start <phase>`: the account of the run; by default, the mode's.
  - `run_phase.py --resume <id>`: changes the account of the run, from this turn on; by default, the run keeps its own,
    or takes the mode's when its last message is a `[phase: report]` (D5). A turn that changes the account asks for
    auto mode again, with the fall-back of `--start`.
  - `setup_task.py` and `next_step.py --launch`, with `--led` only (else exit 2): on the credits, by the option or by
    the mode, a phase that would start a new session starts none. The worktree is prepared all the same, `message` says
    so, and the JSON holds `run`, the whole command to run as a background command: `run_phase.py --work-dir <worktree>
    --issue <N> --start <phase> --account credits`, with `--model <id>` when it was given; `null` otherwise. The
    commands that the setup gives to run it again keep `--account`. A stopped session that the launch can resume is
    resumed, on the subscription, as today (D5). It is the one way to start a phase in API mode; in quota mode, a phase
    as a process is prepared as today, without `--led`.
  - Credits with no key command set: exit 1, `no key`, nothing run.
- **C-4 `SPH_PHASE_ACCOUNT`**, `credits` or `subscription`, in the environment of every run of `run_phase.py`.

### Changed

- **C-5 the outcome of `run_phase.py --start`, `--resume` and `--wait`** gains `account`, and for a run on the credits
  `cost` (the phase's, all its turns), `total` (the epic's, or the task's outside an epic) and `alert` (as C-1); the
  three are `null` on the subscription. `error` opens with `the API credits were refused` when they were (D9): an API
  status 401, 402 or 403, at Claude Code's first retry; a turn that ends on an error 429, its retries spent, or on one
  that names the credit balance; or no first answer in 2 minutes from the start of the process. A 429 that a retry gets
  past is the API's ordinary rate limit: the turn goes on. The run is stopped, its account kept, and `--resume` starts
  it again, with the lines of a cut turn; when Claude Code kept no conversation of it, `error` says to use `--start`.
  `warnings` gains D15's, and a cost that could not be counted in its epic.
- **C-6 `run_phase.py --take-over`** always starts the session on the subscription.
- **C-7 `epic_state.py`** gains `account`, the mode's: `"credits"` wins over `phases`, the setting; each process
  entry of `sessions` gains `account`.
- **C-8 `run_reviewers.py`**: in a run of `run_phase.py`, it follows C-4, measures nothing, and answers `spawn` for
  all, its `message` naming the account and that it is the phase's. The same holds, on the subscription, in a session
  that an orchestrator leads (D14), as `led_phase.py` holds it: one that the user took over keeps today's rule. In
  both, with `--limit-reached`, it starts nothing: `spawn` and `runs` are empty, and `message` says which account has
  reached its limit; the phase then ends its turn on a question to its orchestrator, which asks the user as the last two
  points of "The orchestrator" (Design) say. With no key command set, `--limit-reached` is unchanged there too: there is
  no other account to ask for. Anywhere else, unchanged.
- **C-9 the project's rights** (`SPHarness/install/claude-settings.json`): `api_mode.py`, from any checkout.

## Design

**The shared rule.** `quota.py` takes from `run_reviewers.py` the measure, the pace rule and the marker of the refused
credits, unchanged; `run_reviewers.py` and `api_mode.py` import it. The end of the 5-hour window comes from the time
elapsed that `/usage` gives, `3h 25m of 5h` (the minutes may be missing), or from the probe's reset time; when neither
is there, 5 hours from now.

**A run on the credits.** `run_phase.py` denies the key's command to the agents of both checkouts, as the reviewers'
script does, writes the settings file of D16 (`launcher.keyed_run_settings`, the `--allow` rules of the turn merged
into it, since `--settings` is given once), and runs the same command line with it. The harness never runs the command
nor sees the key. It adds `--include-partial-messages`, as for a reviewer, so that a phase that thinks for long is not
taken for one with no answer. A refusal that no retry gets past ends the process at the first one. The first `init`
event says what key pays (D15).

**The cost.** `launchers/claude.py` reads `total_cost_usd` of a `result`. Checked on 2.1.357: it is the conversation's
total, the earlier turns included. At each `result`, on either account, `run_phase.py` compares it with the last total
of C-2, and only a higher one counts: it is written there, under the lock, and on the credits the difference adds to the
run's cost. So a turn cut before its first `result`, a second process that follows the same turn, and a finish that
deletes the task's record count nothing twice. A resume goes on from the total that Claude Code kept in the
conversation, which it writes when its process ends: checked on 2.1.357, a process killed after a result leaves a lower
one than was counted, so the last total of C-2 is set to it before each resume (0 when a killed one kept none). The epic of a run is the parent of its task when that is an epic, read
once when its first turn on the credits starts, as `context.py` reads it.

**The orchestrator** (`led-phase.md`, "Leading a phase", for every orchestrator; `lead-epic.md` for the moments of an
epic):

- *"API mode", "quota mode", in any words*: API mode is confirmed on a card, then `api_mode.py set`. Its confirmation
  says: the phases started from now on by any orchestrator of the repository run on the credits, reviewers included; as
  processes, followed by links; without the claude.ai connectors, which an API key does not load; back on the
  subscription when the user takes one over; about what a task costs; an alert every $30, no cap: the only hard limit
  is the one of their Anthropic account. Quota mode is set at once, and said; a card only when `on_credits` names phases, to
  offer to continue them on the subscription at their next turn (`--resume … --account subscription`). With no key, the orchestrator
  gives the two steps of `install.md`, and never asks for the key.
- *Starting a phase in API mode*, whatever `epic_phases` says: the `--led` launch of C-3, then its `run`, as a
  background command.
- *Looking*: before it starts a phase and at each wake-up, `api_mode.py check`. `propose`: one card, with `why`; on the
  yes, `check` again, then `set credits` unless API mode is on already or `sparing` is `false`, the need gone (D3); a
  "no" is recorded with `decline`. `returned`: it tells the user at once that the phases are back on the subscription,
  and why, with the phases of `on_credits` and the same offer, when there are any. Neither leaves a wake-up silent.
  `led-phase.md` gives the orchestrator of a task outside an epic the wake-up of `lead-epic.md`, "Watch", its prompt
  naming the task.
- *Telling*: at a phase's start, the account that pays; at its end, `cost` and `total`; an `alert` at once, one line.
  At a wake-up while a run is on the credits, `api_mode.py spent` gives the alert of a turn that still
  works.
- *Refused credits*: the question of D9, on a card. Go on on the subscription: `--resume … --account subscription`. Try
  again: `--resume` alone.
- *The subscription's limit in the middle of a phase*: it runs `check`. With no key command, the phase waits for
  the reset. `propose`: the card of API mode, which names this phase too. `sparing`, with API mode on already or a "no"
  that holds: it proposes to continue this phase alone on the credits. Else it sends `Go on.` once on the subscription,
  and proposes the same when the limit stops the phase again. On the yes, after the second look of D3, a run goes on on
  the credits (`--resume … --account credits`), and the mode does not change for one phase; a session waits for the
  reset.

## Acceptance criteria

- **AC-1** The rule and the measure are the same for the reviewers and for the proposals: `run_reviewers.py` behaves as
  before the move, its tests unchanged but for where they patch.
  Verified by: `SPHarness/tests/test_run_reviewers.py`.
- **AC-2** `api_mode.py check` and `decline` do what D3 and C-1 say: API mode proposed when the subscription needs
  sparing, and in none of the cases that C-1 lists; a "no" holds until the window's reset or the next day, and no
  longer; the return on a change from "needs sparing" to "no longer needs it" seen in API mode, once, and none for an
  API mode set while the quota was fine, for one window that recovers while the other does not, nor on a use not read. Each
  reason of D3 is tested by the yes, the "no", on time and late, and the return.
  Verified by: `SPHarness/tests/test_api_mode.py`.
- **AC-3** `api_mode.py set` writes the mode, read from another checkout of the repository; with no key command it
  refuses and names the page, and the mode reads `"subscription"`. `on_credits` lists what C-1 says.
  Verified by: `SPHarness/tests/test_api_mode.py`.
- **AC-4** A run started in API mode, or with `--account credits`, gets the key's command through its settings file
  only, with the `--allow` rules of its turn; the file is mode 0600, still there when the turn runs the finish, and
  gone at the end of the turn; the command is denied in both checkouts, and no output holds it. A resume, a set-aside
  run's included, keeps the account unless `--account` changes it, which asks for auto mode again; one after a report
  takes the mode's. The task's record has the same keys as before.
  Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-5** Refused credits, at the first answer and in the middle of a turn, end the turn as C-5 says, without the ten
  retries; the resume tells the phase that its turn was cut. A 429 retry followed by an answer, and a phase that thinks
  for more than 2 minutes, are no refusal.
  Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-6** The cost of a phase counts its turns on the credits only, over several turns, a change of account, a turn
  cut before its first `result` and a `--wait` beside the script that started the turn; the total adds the phases of
  the epic, or of the task outside an epic, and outlives the finish; each $30 step is given once, several crossed at
  once as one.
  Verified by: `SPHarness/tests/test_run_phase.py`, `SPHarness/tests/test_api_mode.py`.
- **AC-7** With `--led`, the setup and the hand-off start no session on the credits and give the command to run; a
  stopped session is resumed as today. The command holds the account and the model, and so do the commands that the
  setup gives to run it again. `--account` without `--led` is refused.
  Verified by: `SPHarness/tests/test_setup_task.py`, `SPHarness/tests/launchers/test_next_step_cli.py`.
- **AC-8** `run_reviewers.py` answers `spawn` with no measure in a run of either account and in a session that an
  orchestrator leads; in a session that the user leads, or took over, today's rule. `--limit-reached` starts nothing in
  the first two.
  Verified by: `SPHarness/tests/test_run_reviewers.py`.
- **AC-9** A take-over of a run on the credits starts a session with no key.
  Verified by: `SPHarness/tests/test_run_phase.py`.
- **AC-10** With no key command, nothing changes: the tests of the launch, the hand-off, the setup, the runs and the
  epic's state pass with no change to what they expect, but for the new fields.
  Verified by: `SPHarness/tests/launchers/test_claude_launcher.py`, `SPHarness/tests/launchers/test_next_step_cli.py`,
  `SPHarness/tests/test_setup_task.py`, `SPHarness/tests/test_run_phase.py`, `SPHarness/tests/test_epic_state.py`.
- **AC-11** `epic_state.py` gives C-7; a project gets the right of C-9.
  Verified by: `SPHarness/tests/test_epic_state.py`, `SPHarness/tests/agents/test_claude_settings.py`.
- **AC-12** `led-phase.md` and `lead-epic.md` hold the rules of "The orchestrator" above: no switch to the credits
  without the user's yes, and the return told to them.
  Verified by: `SPHarness/tests/docs/test_on_demand_docs.py` (`LED_RULES`, `LEAD_RULES`).
- **AC-13** The other pages say what holds now: `install.md` (the key pays for phases too, only in API mode, about what
  they cost, no connector), `settings.md` (`reviewer_api_key_helper`, `epic_phases`), `rules.md` ("The reviewers' API
  key" covers the phases; its table answers "how do I enable the API mode here?" with the key and the mode),
  `phase-protocols.md` (when the setup starts no session), `adversarial-review.md` (the account of a led phase's
  reviewers), `harness.md` (the two files), `overview.md` (the two accounts); the setup's agent says D6, and the
  reviewers' text of the phases (the macro `run_reviewers`) what to do when both lists are empty.
  Verified by: manual check, reading each page against the code.
- **AC-14** A trial on real credits, before the pull request, as short as it can be, with the user's yes asked right
  before it (D20). One task of one line led in API mode from its setup to its finish, one reviewer in one round, into a
  temporary base branch, never `main`; one run shows together all that only real money shows: its runs paid by the key
  (`apiKeySource`), at the first answer, before anything else is spent; its cost against the Console's; a reviewer paid
  by the key; an alert told in the orchestrator's session, its step lowered in the worktree for the trial only, never committed; the way
  back to quota mode with a phase still on the credits; a take-over seen on the phone. What no key is needed for is
  checked before, on no credit: a refused key, from a command that fails, and the account and the permission mode of a
  run that changes account. Its results go under `Trials`.
  Verified by: manual check "the trial in API mode".

## Task breakdown

1. `SPHarness/scripts/quota.py`, out of `run_reviewers.py` (AC-1).
2. `SPHarness/scripts/launchers/claude.py` (the cost of a `result`, the settings of a phase's turn) and its test.
3. `SPHarness/scripts/api_mode.py`, `SPHarness/tests/test_api_mode.py`; `SPHarness/tests/test_project_prefix.py` lists
   it (AC-2, AC-3, AC-6).
4. `SPHarness/scripts/run_phase.py` and its test (AC-4 to AC-6, AC-9).
5. `SPHarness/scripts/setup_task.py`, `next_step.py`, the launch in `launchers/claude.py` (AC-7, AC-10).
6. `run_reviewers.py`, `led_phase.py` (who leads the session), the macro `run_reviewers` of
   `SPHarness/scripts/agent_templates/_macros.md.j2` and `SPHarness/tests/agents/test_reviewers_run_by_script.py`
   (AC-8, AC-13); `epic_state.py` (AC-11).
7. `SPHarness/install/claude-settings.json`, `SPHarness/tests/agents/test_claude_settings.py`, then `sync_project.py`
   for the copy here (AC-11).
8. The pages: `led-phase.md`, `lead-epic.md`, `install.md`, `settings.md`, `rules.md`, `adversarial-review.md`,
   `harness.md`, `overview.md`, `phase-protocols.md`; `SPHarness/scripts/agent_templates/sph-setup-task.md.j2`;
   `test_on_demand_docs.py` (AC-12, AC-13).
9. The trial (AC-14).

#96 changed `led-phase.md`, `lead-epic.md`, `adversarial-review.md` and `test_on_demand_docs.py`: it is merged, and this
branch holds it.

## Risks

- The credits were not tried for this plan: the cost, its total over a resume and the resume after a stop were checked
  on the subscription only. The trial shows the real thing.
- A turn killed hard between two pauses may have spent money that Claude Code never reported: the total is then too low.
- An older harness, in a worktree made before this change, does not know C-4: its reviewers follow today's rule, so in
  quota mode they may still go on the credits by themselves. This lasts until that task ends.
- Auto mode's own checks are billed on an API account: a phase may cost a little more than the estimates.

## Notes for the implementer

- `total_cost_usd` was checked on the subscription with the Haiku model: turns of $0.0031, then $0.0034 and $0.0037 in
  the resumed conversation, the totals: a conversation's total never went down.

## Trials

**With no credit** (2026-12-24, Claude Code 2.1.357, in a throwaway copy of the repository, the key's command being
`false`, the Haiku model):

- A phase started on the credits: refused in 4 seconds, `ok` false, `error` opening with `the API credits were refused
  (error 401: Your apiKeyHelper script is failing …`, cost 0. Claude Code does not fall back on the subscription.
- The same run resumed with `--account subscription`: it goes on, in auto mode again, and its cost ($0.006) is not
  counted among the credits. Resumed with `--account credits`: refused again, the cost on the credits still 0.
- `apiKeySource` is `apiKeyHelper` on the credits. The settings file of each turn was gone at its end.
- `api_mode.py check` read the real quota: week 11 % on day 3, 5-hour window 7 %, nothing proposed.

**On real credits** (2026-12-24, with the user's yes; the Sonnet model; the task #101, one comment line in `.gitignore`,
its pull request #102 into the temporary branch `trial-api-mode`). A review lighter than the method's, for this task
only: one round and one reviewer in each phase, no finding verifier, asked for in the task's issue; no file changed.

- The setup and the hand-off, with `--led` in API mode, started no session and gave the command to run. The hand-off
  had no `--account`: the mode decided.
- Both phases: `apiKeySource` `apiKeyHelper`, auto mode, no action refused, the settings file gone at the end of each
  turn.
- Cost: the plan $0.42, the implementation $0.48, the total $0.90. The plan's reviewer, a sub-agent on another model
  than the phase, was in the plan's cost ($0.07).
- Back to quota mode while the implementation worked: it stayed in `on_credits`, and its next turn, with no
  `--account`, was still paid by the credits.
- The alert: the total stayed under the $1 step, which was lowered to $0.50 in the worktree, never committed. `spent`
  gave it once, then no more.
- The take-over: the session `HAR_101 sph-implem api trial` started, with the conversation, and asked its question on a
  card.
- The commands of `led-phase.md`, each run alone (`api_mode.py` `set`, `check` and `spent`, `setup_task.py … --led`,
  `next_step.py … --launch --led`, `run_phase.py` `--start`, `--resume` and `--take-over`): auto mode let every one
  through with no prompt.
- The finish, answered "Finish it" on that card, merged #102 into `trial-api-mode`, closed #101 and removed the
  worktree. The temporary branch and its label were then deleted.
- The user found that session on their phone, and answered its card there. They compared the $0.90 with the Console: it
  agrees.
- The alert's line was given in the orchestrator's session, as soon as `spent` gave it. The push asked for with it did
  not arrive on the phone, nor did two test pushes after it: that is on the side of the app or of the phone, and the
  user needs the line alone.
