# HAR-22 — The reviewers run on API credits first, then on the subscription

## Problem

Every reviewer the pipeline starts — the plan reviewers, the diagnosis
reviewers, the code reviewers and the finding verifier — is a sub-agent
of the session that runs the phase, started with the `Agent` tool. It
runs on that session's account, so a review spends the subscription's
quota, and reviews are most of what a task costs. API credits available
on the side cannot be used for them: a sub-agent has no credential of
its own.

## Goal

- One script of the harness, `run_reviewers.py`, chooses the account of
  the reviewers before each batch. On the subscription, the phase's agent
  spawns them as sub-agents, as today. On the API credits, the script runs
  each as a separate `claude -p --agent <reviewer>` process, in parallel
  in the worktree, and the agent reads their reports from the files it
  names.
- When the user's own local settings name a command that prints an API
  key, the reviewers run on the API credits, through Claude Code's
  `apiKeyHelper`, only when the subscription needs sparing: this week's
  use of its quota is ahead of a pace of 15 % a day, or its 5-hour
  window is at 80 % or more, or it refuses. Otherwise they run on the
  subscription, and a quiet week leaves the credits for a busy one. When
  the quota cannot be read, the credits come first. When the credits are
  refused or do not answer, the reviewers fall back on the subscription
  — all without the user doing or answering anything.
- Without that setting, the reviewers run on the subscription, as today.
- The sessions that talk to the user stay on the subscription, in the
  desktop app and on the phone.
- The harness never reads, stores or prints the key, and the agents are
  denied the command that prints it.

## Decisions

| ID | Decision | Why | Alternative rejected |
|---|---|---|---|
| D1 | Reviewers only: the plan, diagnosis and code reviewers and the finding verifier. The phase sessions, the finish sub-agent and the orchestrator are untouched; every agent keeps its tools (maintainer, issue). | The first part of the need; reviews are most of the cost. | The main agents too. |
| D2 | The choice is the person's, in the main checkout's `.sph/settings.local.json`, never tracked: the key `reviewer_api_key_helper`, a shell command that prints the key. Present → the credits when D15 says so; absent → subscription. The tracked `.sph/settings.json` may not hold it (maintainer, issue; the user chose a command, intake). | A command works with any secret store (macOS Keychain, 1Password, Linux), and is exactly what `apiKeyHelper` takes. | The name of a Keychain entry, from which the harness builds a macOS-only command. |
| D3 | The key reaches a reviewer only through Claude Code: when the first keyed run of a call starts, `run_reviewers.py` writes a settings file outside the repository (the system's temporary directory, mode `0600`) holding `apiKeyHelper` (the command) and the deny rules of D6, passes it with `--settings` to the keyed runs only, and removes it at the end of the call. The harness never runs the command, never reads, stores, logs or prints the key; what it learns is the run's `apiKeySource` and its error, never the key (maintainer, issue). | Claude Code fetches the key itself when the run starts; the file holds the command, never the key. | An inline JSON string for `--settings`. |
| D15 | **The pace rule.** With the setting, a batch runs on the credits only when the subscription needs sparing: the week's use is above `min(100 %, 15 % × K)`, `K` the day of the quota's week (1 to 7), or at 100 % on any day (user, code review); or the 5-hour window is at 80 % or more; or the subscription refuses (the probe of D16). Otherwise it runs on the subscription. When no measure is there (D16), the simple rule applies: credits first, then the subscription on a refusal (D4), and the round's message says so; the review never fails for it. This brings in a strategy that reads the quota's state, which the issue left out of scope (user, after rounds 1, 2 and 3: 15 % a day, 80 % of the 5-hour window, the simple rule without a measure). | Credits first would spend them all in the first week; a quiet week now leaves them for a busy one. A 5-hour window close to its limit would stop the interactive sessions, which stay on the subscription. | Credits first always (the issue's rule), with or without a weekly dollar cap; two deliveries; the subscription when the measure is missing. |
| D16 | **The measure**, before each batch when the setting is there and the credits do not rest, from two sources in this order. (1) `claude -p --strict-mcp-config "/usage"`, in a temporary directory, 30 s at most: no model call; its two lines `Current session: <n>% used …` (the 5-hour window) and `Current week (all models): <n>% used · day <K> of 7 …` give the measure when both are there. (2) Else a probe: one tiny subscription run (`claude -p` on the `fast` model of `models.py`, prompt "ok", with `--system-prompt` of one line, `--tools ""`, `--strict-mcp-config` and `--setting-sources ""`, in a temporary directory, 60 s at most, stream-json), whose `rate_limit_event` holds both windows (utilization, stored ×100, and reset): `K` is then `floor((now − (seven_day.resets_at − 7 days)) / 24 h) + 1`, clamped to 1..7, and a 5-hour window whose reset has passed reads as 0 %. A probe refused for the subscription's limit (`rate_limit_event` status `rejected`, or `api_error_status` 429) means the subscription refuses (D15). (3) Else no measure (D15's simple rule). Each source is read defensively: a missing, reworded or malformed line or field is "no measure", never an error (user, after round 3). The plan had a third source, the last reading of a subscription run, kept for 1 hour: no reviewer runs on the subscription through the script any more (D7), so nothing would feed it. | `/usage` is fresh and free where it gives the quota, which it does at times only (T1); the probe costs under a thousand tokens of the cheapest model and 3 s. | `/usage` alone; keeping the probe's reading for an hour, a stale figure to save a few hundred tokens. |
| D17 | **A spawned reviewer that the subscription's limit stops** is a failed reviewer: it is run once more through the script, told so by `--limit-reached`, which takes the credits with no measure (user, code review: the figures may not show the limit, one model can have its own). A keyed run that falls back on the subscription (D4) is never moved again. The script does not see a sub-agent that goes on past the limit on an account's paid extra usage: the 80 % of D15 makes it rare (follows from D7; the user had asked, during T1, that a run be moved at that signal, which holds only where the script runs it). | A round is not lost for the limit, with no second mechanism. | Watching the sub-agents, which the harness cannot. |
| D4 | Fallback: a keyed run that ends on an API error, that the API refuses (a retry on 401, 402 or 403, stopped at its first retry), or that gets no first answer from the API within 2 minutes, is stopped and run again on the subscription; the key is then not tried for 1 hour, recorded in a marker shared by the repository's checkouts (maintainer, issue; the user chose 1 hour and the 2-minute net, intake). | Measured: the CLI retries a refused key up to 10 times, more than 2 minutes per reviewer. A key whose secret store waited for an approval would stall the review when the user follows it from the phone. | Waiting through the CLI's retries; waiting for the Mac (breaks principle 7). |
| D5 | Using the credits never asks the user anything: no question, no confirmation, no approval prompt, and no step on the Mac. The secret store is set to give the entry without asking (`install.md` says how). The only trace is one information line in the round's message, saying which account ran the reviewers and why (user, intake). | The mode must be transparent; principle 7: the credits work from the phone too. | A question when the credits are refused; the secret store's approval kept on the entry. |
| D6 | **(durable → `SPHarness/docs/rules.md`)** An agent never runs the command of `reviewer_api_key_helper`, nor reads or prints the key. Enforced, as far as Claude Code can: no permission the harness writes allows it, and the settings the harness writes deny it — `Bash(<command>)` and `Bash(<command>:*)` in `permissions.deny`, built from the setting, in the worktree's and the main checkout's `.claude/settings.local.json` (in the main checkout's file only `permissions.deny` changes, and no pin is ever written there) at every pin write and every review call, and in the keyed runs' settings file. Claude Code's own `apiKeyHelper` call is outside the agents' permissions. The limit is stated plainly: a deny rule stops an accidental read, not a determined one (a variant of the command passes) (user, intake; the main checkout too, alignment check). | The secret store no longer asks, so the protection moves into Claude Code's permissions, the one place the agents go through; the main checkout's sessions (setup, release) are covered too, once a hand-off or a review has run with the setting. | The secret store's approval on each read: it needs the Mac's screen; the task worktrees only, leaving the main checkout's sessions uncovered. |
| D7 | **The script chooses the account first, every time; it runs the reviewers only when the API credits pay for them.** Otherwise — no setting, or a subscription that needs no sparing — it starts nothing, and the phase's agent spawns them with the `Agent` tool, as before (user, after the measures of AC-20; the issue and the first plan had every reviewer go through the script). | Measured: for the same review a run of its own takes about 30 % more time and 17 % more tokens than a sub-agent, for a reason not found (the reviewer thinks longer). Only the credits, which a sub-agent cannot use, are worth that. It also leaves to Claude Code what it does already. | The script always, key or no key: one way to start them, its extra cost paid by everyone. |
| D8 | A run is read from its own output: `claude -p --output-format stream-json --verbose --include-partial-messages`, whose `system/init` event carries `apiKeySource`, whose `system/api_retry` events carry `error_status`, whose `rate_limit_event` carries the subscription's `status`, and whose `result` carries `is_error`, `api_error_status` and the report in `result`. (planner's call) | Measured on 2.1.352: `apiKeySource` is `apiKeyHelper` for a keyed run and `none` on the subscription; a failing helper ends with `is_error: true`, `api_error_status: 401`; a refused key shows `api_retry` events with `error_status: 401`. Partial messages make the first token visible, so a stall is told from a long think. | `--output-format json`: one object at the end, so no early stop on a refusal and no stall detection. |
| D9 | Each run gets the agent's model from its frontmatter (`--agent`) and its effort as `--effort`, from `models.py` (the agent's class); no `--bare`, no permission flag, and `--strict-mcp-config`: a reviewer uses no MCP server (user, after T1). (planner's call) | Frontmatter `effort:` reaches sub-agents only, not a session started with `--agent`; `models.py` stays the one source. `--bare` never reads the subscription login, so the fallback could not use it, and it drops `CLAUDE.md`. No permission flag, as for the launches (`harness.md`, "Permissions"). | Reading the effort from the rendered frontmatter; `--bare` for keyed runs only. |
| D10 | Prompts and reports are files, in the task's review folder (`task_names.review_dir`): the phase's agent writes each reviewer's prompt to `prompts/<agent>.md` (the code review's `brief`, as `start-round` prints it, is that prompt for every reviewer of the round), which the script gives a run on its standard input, and a sub-agent is told to read; the script writes each report to `reports/<agent>.md`, after removing the report files of the agents it is about to run (those of the other agents stay, for a retry and for the verifier). Its JSON carries no report text. The verifier's prompt names the report files of the round, or holds the sub-agents' reports, verbatim. (planner's call) | The plan reviewers each get a different prompt (a diff, an issue body); a file keeps it verbatim, and a prompt on standard input is neither parsed as an option (a diff starts with `---`) nor bound by the size of one argument. The reports of a round can pass Claude Code's limit on a command's output, which would cut the JSON. | A JSON list on stdin; the prompt as the last argument; the reports inline in the JSON; `start-round` writing the brief file. |
| D11 | The call has one deadline, 45 minutes from its start, the measure included: a run, fallback included, still going then is stopped, `ok: false`. The phase's agent runs the script in the background and is told when it ends; meanwhile its turn may end without a question (D18) (user, after round 1). The deadline is the planner's call. | The session stays free to answer the user while the reviewers run, as with today's sub-agents. A hung reviewer must not hold the round for ever; a fallback after a late API error must not double the time. | One foreground command, the session busy until the last report; 45 minutes per run, each fallback getting its own. |
| D18 | The waiting rule gains a case: a turn may end without a question while the reviewers that the phase started run; the phase goes on when told they have ended. For the reviewers only, the script included (user, after AC-20's measures: a release or a finish must never stop in silence). Written in the rule's one home, `waiting_rule()` of `_macros.md.j2`, and in `rules.md`, "Asking the user". | Without it, an agent that follows the rule ends each round on a needless question, which pings the phone, or waits in the foreground, which D11 rules out. | Any command a phase started in the background, the planner's first wording; a question card at each round. |
| D19 | A session asked how to turn on the API mode for a project — "how do I enable the API credits here?" — answers from one section of `install.md`, "The reviewers on API credits", which `rules.md`'s table of on-demand pages names for that case: the setting, its file (the main checkout's `.sph/settings.local.json`) and its line, and on a Mac the procedure the user follows by hand — the Keychain command typed in their own Terminal, which asks for the key without showing it, the entry set to give it without asking. The session tells; it never asks for the key in the chat, and the user does both steps by hand — the Keychain command in their Terminal, and the setting's line in the file. Principle accepted: Everything can be followed and decided from a phone — storing the key is a one-time step at the Mac's Terminal, like setting up a new machine; using the credits afterwards needs nothing, from the phone too (user, after round 6). (User, after round 5: "the procedure to enter it where it must go, by hand"; "it should work by default"). | The person who wants the credits asks a session, not the docs; a session finds the page through the table, as for any case. | A line in `method.md`, loaded by every session, and a test of the routing (the user: it should work by default); the session taking the key in the chat. |
| D12 | What is specific to Claude Code — the command lines of a reviewer run, of `/usage` and of the probe, the reading of a run's stream-json events and of `/usage`'s text — lives in `SPHarness/scripts/launchers/claude.py`; `run_reviewers.py` drives the batch (arguments, setting, rule, marker, files, JSON). (planner's call) | `harness.md`: what is specific to Claude Code is in the launcher module, where a CLI's output is read "here only". | Everything in `run_reviewers.py`, and `harness.md` naming one more place. |
| D13 | A successful keyed run does not clear the marker; a marker past its time is ignored, and the next keyed run that is refused writes a new one. (planner's call) | Runs of one batch run at once; the simplest rule. | Clearing it on success. |
| D14 | The implementation starts once #20, #24 and #25 (the rewrite of the agents' prompts) are merged — all three are, and round 5 reviewed the plan against the code they changed; no other task gates it; the alignment check is asked only when the user asks for it (maintainer, issue; user, after round 4, and after #25's merge: "go ahead with what you are missing"). | Two tasks rewriting the same prompts at once would conflict. | Implementing now and rebasing over #20. |

## Contracts

### New

- **`SPHarness/scripts/run_reviewers.py --issue <N> [--limit-reached] --run <agent> <prompt file> [--run <agent> <prompt file> …]`**
  - Run from the task's worktree. `<agent>` is a stem whose rendered
    file `.claude/agents/<agent>.md` exists and that `models.py` knows;
    `<prompt file>` is a readable UTF-8 file, its whole text the
    reviewer's prompt. An agent may appear once per call.
  - Removes `<review dir>/reports/<agent>.md` of each agent it is given.
  - **The account.** Without `reviewer_api_key_helper`, or while the
    marker (below) is before its `retry_after`: the subscription, no
    measure. Else, with `--limit-reached` (a usage limit stopped a
    sub-agent), the credits, no measure. Else the measure (D16) decides: a
    probe refused for the subscription's limit → the credits; the week's
    percentage above `min(100, 15 × K)` or at 100, or the 5-hour window's
    at 80 or more → the credits; both below → the subscription; no measure → the credits (the
    simple rule).
  - **On the subscription** it starts no reviewer: `spawn` lists the
    agents, in the order of the arguments, and `runs` is empty.
  - **On the credits** `spawn` is empty and every run starts at once, each
    `claude -p --no-session-persistence --agent <agent> [--effort <e>] --strict-mcp-config --output-format stream-json --verbose --include-partial-messages --settings <file>`,
    in the worktree, its standard input the prompt file.
  - **A run's first answer** is its first `stream_event`, `assistant`,
    `rate_limit_event` or `result` event; `init`, `api_retry` (its own
    rule) and any other `system` event are not.
  - A keyed run is stopped and started again on the subscription, the same
    command without `--settings`, when: its `result` has `is_error: true`
    and a non-null `api_error_status`; an `api_retry` event has
    `error_status` 401, 402 or 403; or it gave no first answer within 120
    seconds of its start. The marker is then written. Any other failure of
    a keyed run is not a refusal: no second run, no marker. A run falls
    back once at most.
  - A run still going 45 minutes after the call started (the measure
    included) is stopped, `ok: false`; a run does not fall back past that
    time.
  - Each successful run's report (the `result` text, not empty) is written
    to `<review dir>/reports/<agent>.md`.
  - Prints one JSON object:

    ```json
    {
      "spawn": [],
      "runs": [
        {"agent": "<stem>", "ok": true,
         "report_file": "<path relative to the worktree>",
         "auth": "credits", "fell_back": false, "error": null}
      ],
      "message": "<one line for the user>"
    }
    ```

    `runs` in the order of the `--run` arguments. `auth`: `credits` when
    the run's `apiKeySource` was `apiKeyHelper`, `subscription` when it
    was `none`, else that value as it is; `null` when no `init` came.
    `ok: false` → `report_file` null and no file for that agent, `error`
    the reason (the run's `result` text or the script's own words), never
    the key. `message` says which account the reviewers run on and why:
    the week's percentage, its day and the pace line, and the 5-hour
    window's percentage, when the measure gave them; that the quota could
    not be read and the credits came first; a refusal and the runs that
    fell back; when the key rests, until when (the marker's
    `retry_after`); and, when Claude Code took a key from elsewhere
    (`ANTHROPIC_API_KEY` in the environment comes before the setting),
    "Paid by <its source>", with the runs it paid for.
  - Exit 0 when `spawn` is given or every run was attempted, whatever
    their `ok`; exit 2, with `{"error": …, "detail": …}` and nothing
    started, on a bad argument, an unknown or unrendered agent, an agent
    given twice, or an unreadable prompt file; and with `"error": "bad
    project settings"` and a `detail` naming the file on a
    `reviewer_api_key_helper` refused (below) or project settings that
    cannot give the prefix, as for every script that names a task.
- **The setting `reviewer_api_key_helper`**, read by
  `project_settings.py` from the main checkout's
  `.sph/settings.local.json` only: a non-empty string, the shell command
  that prints the key. In `.sph/settings.json` it is refused; a value
  that is not a non-empty string is refused; a local file that exists
  but cannot be read or is not valid JSON is refused (a hand edit's
  stray comma stops the review with the file named, rather than running
  it on the subscription unsaid). A refusal names the file.
- **The marker** `<git common dir>/sph-reviewer-credits.json`, never
  committed: `{"refused_at": "<ISO 8601 UTC>", "retry_after": "<ISO 8601 UTC>", "reason": "<api error status, or stalled>"}`,
  `retry_after` one hour after `refused_at`. A marker that cannot be
  read counts as absent.
- **The deny rules.** When `reviewer_api_key_helper` is set, every pin
  write of `launchers/claude.py` (hand-off and setup) adds to
  `permissions.deny` of the worktree's `.claude/settings.local.json`, and
  of the main checkout's, the
  rules `Bash(<command>)` and `Bash(<command>:*)` that are not there yet,
  keeping every other key and every other rule of each file; the main
  checkout's file gains no other key (never a pin), and is created with
  `permissions.deny` alone when it does not exist. Without the
  setting, it adds none and removes none. A refused setting adds none,
  warns on stderr naming the file, and the pin is still written.
  One function of `launchers/claude.py` writes them, touching only
  `permissions.deny` and keeping the pin writer's guards (no write
  through a symlink, an unreadable file left as it is, the late re-read);
  the pin write and `run_reviewers.py` both call it, the latter at each
  call that has the setting, for both files, so a worktree
  pinned before the setting was added, and the main checkout, hold them
  from its next review.
- **The allow rules** `Bash(python SPHarness/scripts/run_reviewers.py:*)`
  and `Bash(python **/SPHarness/scripts/run_reviewers.py:*)` in
  `SPHarness/install/claude-settings.json`. No rule the harness writes
  allows the command of `reviewer_api_key_helper`.

### Changed

- **The prompts**: `sph-create-plan` and `sph-diagnose-task` (REVIEW and
  the check), the review loop of both implement agents (the reviewers
  and the finding verifier, its retry included), and the slice audit of
  a split made by an implement agent (`split.md`) call
  `run_reviewers.py` before they start any reviewer, in the background —
  the Bash tool's `run_in_background`, never a shell `&` or `nohup` — and
  relay its `message` in the round's message. The agents of `spawn` they
  spawn with the `Agent` tool, all in one message, each told that its
  whole prompt is its prompt file; the reports of `runs` they read from
  `report_file`. A reviewer that fails (`ok: false`, a failed sub-agent,
  nothing usable) is run once more through the script, which chooses
  again (with `--limit-reached` when a usage limit stopped a sub-agent),
  then the user is asked whether to go on without it; the verifier
  is run once more, then the round is recorded unverified with
  `add --fallback`, as today. Exit 2 is an error (the waiting rule's
  point 4): its `detail` is shown, with `Try again` and `Stop here`. When
  `add` refuses a round for findings in `dropped`, the agent consolidates
  again with them and runs the verifier on the new folder; when it refuses
  the answer for another reason, the re-ask is a second run of the
  verifier, whose prompt file holds the first prompt, the earlier answer
  and `add`'s error. The planners and the product implement agent may
  write their reviewers' prompt files (their edit scope covers `prompts/`
  of the review folder).
- **The finding verifier's input**: its prompt names the
  `verifier_input` folder and gives the reports of the round: their
  files, or a sub-agent's text. It reads
  the folder's own files (as today: not `deleted.patch` whole), never
  its subfolders, and the report files its prompt names, for its check
  of the findings the consolidation dropped.
- **The waiting rule** (D18): `waiting_rule()` and `rules.md`, "Asking
  the user", allow a turn to end without a question while the reviewers
  the phase started run.

## Design

**The script.** `run_reviewers.py` reads the setting and the marker;
when the setting is there and the credits do not rest, it runs the
measure (D16) and applies D15. On the subscription it answers at once,
with the agents to spawn. On the credits it starts one process per
`--run` and reads their stream-json lines, one reader per run, through
the launcher's functions (D12), and watches three signals (D4, D8): the
`api_retry` events, the first answer, and the `result`. On a refusal it
kills the run, writes the marker, and starts the same run on the
subscription; the other runs go on. It never runs the helper command,
never reads the environment of a run, and keeps from each run only
`apiKeySource`, `api_error_status`, `error_status`, `is_error` and
`result`.

**Where the setting is read.** In the main checkout, like every setting
that is not about a tree's own files (`settings.md`, "The two files"):
one per machine and checkout, the person's.

**The deny rules** are the protection that replaces the secret store's
approval (D5, D6). They are written where the harness already writes the
pin, and again by each review call, so every session that the pipeline
starts in a worktree, and every reviewer run in it, holds them once a
hand-off or a review has run with the setting. The main checkout's
`.claude/settings.local.json` gets the same two rules, and nothing else
(user, alignment check), so its sessions (setup, release) are covered
too; a session started before the first hand-off or review with the
setting is not — a limit stated in `install.md`.

**The phase's agent** writes each reviewer's prompt file, starts the
script in the background, spawns the reviewers it is left with, ends its
turn if nothing else is left to do, and goes on when told they have
ended; it consolidates their reports, and for the verifier writes a
prompt that names the `verifier_input` folder and gives those reports.

**Hooks.** A reviewer run is a nested `claude`: the archive guard's
hooks run in it and do not take it for the session (`harness.md`).

## Acceptance criteria

- **AC-1** — Without `reviewer_api_key_helper`, no reviewer is started and
  nothing is measured: `spawn` lists the agents, `runs` is empty, no
  settings file is written, no marker is read or written. Verified by: `SPHarness/tests/test_run_reviewers.py::test_no_setting_leaves_the_reviewers_to_the_session`.
- **AC-2** — Each keyed run is started with `--settings` naming a file
  outside the worktree, mode `0600`, that holds exactly `apiKeyHelper`
  (the command) and `permissions.deny` (the two rules), written the
  first time the call needs a keyed run and gone when the call ends; the
  script never executes the command, and the command's output never
  appears in its stdout, its stderr, a report file or the marker. Verified by: `SPHarness/tests/test_run_reviewers.py::test_keyed_run_passes_the_command_and_never_runs_it`.
- **AC-3** — A keyed run whose `result` is an API error, one with an
  `api_retry` on 401, 402 or 403 (stopped at that event, not at its
  end), and one with no first answer in the 120 s after its start (with
  and without an `init`, and with other `system` events before), are
  each run again without `--settings`, `fell_back: true`, and the marker
  is written with `retry_after` one hour later; a keyed run silent for
  120 s after its first answer is not stopped. Verified by: `SPHarness/tests/test_run_reviewers.py::test_refused_key_falls_back` (parametrized on the cases, the clock and the delays injected).
- **AC-4** — A marker before its `retry_after` leaves the reviewers to
  `spawn`, with no measure, and the `message` says until
  when; past it, or unreadable, the measure decides again. Verified by: `SPHarness/tests/test_run_reviewers.py::test_marker_holds_the_key_back`.
- **AC-5** — A keyed run's failure that is not a refusal (no `result`,
  a crash) is `ok: false` with no second run and no marker; a run still
  going at the call's deadline, counted from the call's start, is
  stopped, `ok: false`, with no fallback. Verified by: `SPHarness/tests/test_run_reviewers.py::test_other_failures_are_not_refusals` and `::test_the_deadline_counts_from_the_start_of_the_call`.
- **AC-6** — The runs of one call start at once, each with its prompt
  file on its standard input and no prompt argument; `runs` follows the
  order of `--run`, each successful report is in its `report_file`, a
  failed run has none (an earlier file of that agent is removed), the
  report files of agents the call does not run are left as they are, and
  `auth` maps `apiKeySource` as the contract says, and the `message` names
  a key that Claude Code took from elsewhere. Verified by: `SPHarness/tests/test_run_reviewers.py::test_batch_runs_in_parallel_and_reports`.
- **AC-7** — Exit 2, nothing started, on an unknown or unrendered
  agent, an agent given twice or an unreadable prompt file; exit 2 with
  `bad project settings` and the file named on the setting in the
  tracked file, a value that is not a non-empty string, a local file
  that is not valid JSON, or bad project settings. Verified by: `SPHarness/tests/test_run_reviewers.py::test_refusals`, `SPHarness/tests/test_project_settings.py::test_reviewer_api_key_helper` and `SPHarness/tests/test_project_prefix.py` (`run_reviewers.py` in its registry).
- **AC-8** — Each run gets `--agent <stem>` and `--effort` from
  `models.py` (none for a class without effort), and
  `--strict-mcp-config`. Verified by: `SPHarness/tests/test_run_reviewers.py::test_effort_from_the_model_policy`.
- **AC-9** — With the setting, a pin write adds the two deny rules to
  the worktree's `.claude/settings.local.json` once, keeping the user's
  keys and rules; without it, the file's `permissions` are untouched; a
  refused setting (a local file that is not valid JSON included) adds
  none, warns naming the file, and the pin is written. The main
  checkout's `.claude/settings.local.json` gets the same two rules, once,
  every other key and rule kept, no other key added (no `agent`), created
  with `permissions.deny` alone when absent; and each `run_reviewers.py`
  call with the setting does the same for both files. Verified by: `SPHarness/tests/launchers/test_claude_launcher.py::test_pin_write_denies_the_key_command` and `SPHarness/tests/test_run_reviewers.py::test_call_denies_the_key_command`.
- **AC-10** — The rendered planners and implement agents call
  `run_reviewers.py` in the background before they start any reviewer or
  the verifier, spawn with the `Agent` tool those of `spawn` only, all in
  one message, read the others' reports from `report_file`, relay the
  script's `message`, run a failed one once more through the script, treat
  exit 2 as an error with `Try again` and `Stop here`, and ask nothing
  about the credits; the verifier's rendered input takes the reports its
  prompt gives or names and never the folder's subfolders; the rendered
  waiting rule holds the reviewers' case. Verified by: `SPHarness/tests/agents/test_reviewers_run_by_script.py` (new) and `SPHarness/tests/agents/test_waiting_rule.py`.
- **AC-11** — `SPHarness/install/claude-settings.json` holds the two
  allow rules of `run_reviewers.py`. Verified by: `SPHarness/tests/agents/test_claude_settings.py`.
- **AC-12** — The docs say it, each thing once: `overview.md`
  ("Orchestrators and sub-agents") says only that the reviewers are
  sub-agents, or runs of `run_reviewers.py` on the API credits, and links
  to `adversarial-review.md`, "Spawning", the one home of the account
  rule; `adversarial-review.md` ("Spawning", the intro, the loop's action
  table and "The finding verifier grades") — the script asked first, the
  sub-agents on the subscription, the runs on the credits, the measure by
  `/usage`, then a probe, the pace rule (15 % a day) and the 5-hour window
  (80 %), the credits first when the measure cannot be read, the fallback
  on the subscription, the 2-minute net, the 1-hour rest, a sub-agent
  stopped by the limit, the information line; `settings.md` — the key
  `reviewer_api_key_helper`, local only; `install.md` (its own section,
  "The reviewers on API credits", D19, and its opening line naming that
  reason to read the page) — how to set it up: the setting, its file and
  its line; on macOS the procedure the user follows by hand, the Keychain
  command typed in their own Terminal that asks for the key without
  showing it and sets the entry to give it to that command without asking,
  then the setting's line that reads it; never the key in a session's
  chat; and the limits (a deny rule stops an accidental read, not a
  determined one; a session started before the first hand-off or review
  with the setting is not covered; the probe spends a little of the
  subscription when `/usage` gives no figure; an `ANTHROPIC_API_KEY` of
  the environment comes before the setting); `harness.md` ("Model policy")
  — a run's model from the frontmatter and its effort from `--effort`;
  ("GUI launch surface") — the pin write also adds the deny rules;
  `phase-protocols.md` — the planner's and the implement agents' edit
  scopes cover the reviewers' prompt files. Verified by: a manual check, reading each page against this criterion.
- **AC-13** — `SPHarness/docs/rules.md` states the rule of D6 (an agent
  never runs the key command, nor reads or prints the key, and the
  harness denies it the command); in "Asking the user", the
  reviewers' case of D18; and, in its table of on-demand pages,
  `install.md` for the case of the user asking how to run the reviewers
  on the API credits (D19). Verified by: a manual check of the page.
- **AC-19** — On a Mac, a plain session (no phase agent) of a project
  that holds the harness with this branch's docs, asked "how do I enable
  the API mode on this project?", answers with the setting
  `reviewer_api_key_helper`, its file — the main checkout's
  `.sph/settings.local.json`, whichever checkout the session runs in —
  and its line, and the Keychain procedure to follow by hand, and asks
  for no key in the chat. Verified by: a manual check, once T7 is
  committed, in a detached checkout of the branch outside the repository
  (`git worktree add --detach` under the system's temporary directory:
  no pin, so no phase agent), with `claude -p "<the question>"`; the
  answer read and recorded under "Notes for the implementer", then the
  checkout removed. The main checkout holds the base's docs until the
  merge, and a session in the task's worktree runs as the pinned
  phase.
- **AC-20** — Without a key, a review round is neither slower nor costlier
  than before: the reviewers are the same sub-agents, which the script
  leaves to the phase's agent. The plan had them go through the script on
  that condition; measured, it did not hold (the figures are under "Notes
  for the implementer"), and the user changed D7. Verified by: AC-1 and AC-10.
- **AC-14** — The try first (T1) is recorded under "Notes for the
  implementer" before any other code: a keyed run, started from a
  pipeline session's Bash tool in the worktree with `--agent`,
  `--effort` and its prompt on standard input, returns its report in
  `result` and is billed to the credits, not to the subscription: the user
  sees the credits go down in the Anthropic Console, and the run's
  `apiKeySource` is `apiKeyHelper`, with no `rate_limit_event`; the events
  a keyed run emits between `init` and its first token, hooks included;
  `claude -p "/usage"` in a temporary directory prints the two lines
  D16 reads, or none, which happens at times; a reviewer
  run and a probe on the subscription each give a `rate_limit_event`
  with both windows; a helper that waits (`sleep`) gives no first answer; an
  agent's Bash call of the command is denied while the keyed run still
  gets its key; whether the runs show in `claude --resume`'s list and
  the desktop app's. Verified by: a manual check (the recorded results,
  and the user's confirmation of the billing).
- **AC-15** — The repository's `.claude/settings.json` is synced from
  `SPHarness/install/claude-settings.json`. Verified by: a manual check —
  running `python SPHarness/scripts/sync_project.py` on the branch
  changes nothing.
- **AC-16** — With the setting and no marker, the measure decides: the
  week above `min(100, 15 × K)`, or at 100 on any day → the credits; the
  5-hour window at 80 or more → the credits; both below → `spawn`; no measure → the credits, and
  the `message` says the quota could not be read. The line at the
  boundaries: 15 on day 1, 30 on day 2; a week equal to its line stays on
  the subscription, but at 100. The sources: `/usage` with
  both lines is used, with no probe; `/usage` without them (or failing, or
  past 30 s) → the probe, `K` from its week's reset; a probe refused for
  the limit → the credits; a probe that fails otherwise, or gives no
  readable event → no measure. Verified by: `SPHarness/tests/test_run_reviewers.py::test_pace_rule_picks_the_account` (parametrized on those cases, the clock injected) and `SPHarness/tests/launchers/test_claude_launcher.py::test_quota_sources_are_read` (the two `/usage` lines found; missing, reworded or malformed lines and `rate_limit_event` fields read as no measure, never an error).
- **AC-17** — A reviewer that fails is run once more through the script,
  which chooses its account again (the rendered prompts); with
  `--limit-reached` it takes the credits with no measure, unless there is
  no setting or the credits rest; a run that fell
  back and that the subscription refuses too is `ok: false` with its
  reason, and is not moved again. Verified by: `SPHarness/tests/agents/test_reviewers_run_by_script.py` and `SPHarness/tests/test_run_reviewers.py::test_a_run_falls_back_once` and `::test_a_limit_the_caller_saw_takes_the_credits`.

## Task breakdown

- **T0 — The prompt rewrites first.** `gh issue view <n> --json state`
  for #20, #24 and #25: when one is not closed, stop and ask the user.
  Then bring the branch up to date with the base, where their prompts
  are.
- **T1 — Try first.** Reproduce the points of AC-14 with the user's real
  setting, and record the observed fields and the result; measure the
  "before" round of AC-20. If a point
  fails, stop and ask the user before writing code.
- **T2 — The setting.** `SPHarness/scripts/project_settings.py`: a
  local-only reader of `reviewer_api_key_helper`, which
  `SPHarness/scripts/check_project.py` calls too, as for every key;
  `SPHarness/tests/test_project_settings.py`,
  `SPHarness/tests/test_check_project.py`.
- **T3 — The launcher's part.** `SPHarness/scripts/launchers/claude.py`:
  the command lines of a reviewer run and of the measure, the reading of
  a run's events, of its `rate_limit_event` and of `/usage`'s two lines
  (D12), and the deny rules
  in the pin writer; `SPHarness/tests/launchers/test_claude_launcher.py`.
- **T4 — The script.** `SPHarness/scripts/run_reviewers.py`, with the
  rule, the two sources of D16 (`/usage`, the probe), the fallback, the marker and the
  settings file;
  `SPHarness/tests/test_run_reviewers.py`, with a fake `claude` on
  `PATH` that prints scripted stream-json lines or a scripted `/usage`
  text and records its arguments and its standard input;
  `SPHarness/tests/test_project_prefix.py` (`SCRIPT_NAMES`, `_scripts`);
  then the "after" round of AC-20.
- **T5 — The allow rules.** `SPHarness/install/claude-settings.json`,
  then `python SPHarness/scripts/sync_project.py`;
  `SPHarness/tests/agents/test_claude_settings.py`. Before T6: the
  rendered agents will name the script.
- **T6 — The prompts.** `SPHarness/scripts/agent_templates/_planner.md.j2`
  (REVIEW, the check), `sph-create-plan.md.j2` and
  `sph-diagnose-task.md.j2` (rosters, and the files they may write),
  `_macros.md.j2` (`review_loop`, steps 1, 2, 4 and 5; `waiting_rule()`),
  `sph-review-finding-verifier.md.j2` (Input, step 6 "Dropped
  findings", and the closing paragraph of its Output on a re-ask),
  `_implement.md.j2` (the product **Edit scope**);
  `SPHarness/docs/split.md` (the slice audit);
  `SPHarness/tests/agents/test_reviewers_run_by_script.py`,
  `SPHarness/tests/agents/test_waiting_rule.py`.
- **T7 — The docs.** `SPHarness/docs/adversarial-review.md`,
  `overview.md`, `settings.md`, `install.md` (the section of D19),
  `harness.md`, `rules.md` (D6, D18, and the on-demand row of D19),
  `phase-protocols.md` (the planner's and the implement agents' edit
  scopes); then the check of AC-19.

## Out of scope

- The main agents' sessions, the finish sub-agent and the orchestrator.
- Any other use of the quota's state: the main agents' sessions; a
  setting for the thresholds (15 % a day and 80 % are fixed).
- Codex as a reviewer.
- Protecting the key from a determined agent (D6 states the limit).

## Risks

- A reviewer that runs a Bash command outside the allow list was asked
  about it as a sub-agent; as a `-p` run it is refused without asking
  (Claude Code's `permission_denials`). The reviewers' commands
  (`git diff`, `git show`, `git log`) are in the allow list.
- Claude Code's stream-json fields and `/usage`'s text are read in the
  launcher only, as observed on 2.1.352; neither is a documented
  contract. `/usage` gives no quota lines at times; a source
  whose wording changes counts as no measure, and when both are missing
  the credits come first until the reader is fixed, which the round's
  message says. A renamed `result` makes every keyed run
  `ok: false`, and the user is asked whether to go on; renamed answer
  events make the keyed runs look stalled, and they fall back.
- The reviewers have two ways to start, which the prompts and the tests
  both hold (D7).
- Runs of one batch that are all refused each pay one failed attempt,
  stopped at the first refusal.
- The interactive sessions keep using the subscription between two
  measures: a week can pass its limit while the reviewers are on the
  credits, which only spares it as much as reviews weigh.

## Notes for the implementer

- Observed during planning, on Claude Code 2.1.352 (to confirm in T1):
  `--settings` with `apiKeyHelper` takes precedence over the claude.ai
  login (`apiKeySource: apiKeyHelper`, and a warning that the claude.ai
  connectors are disabled); a helper that exits 1 ends the run at once
  with `is_error: true`, `api_error_status: 401`, `terminal_reason:
  api_error`; a refused key retries with `api_retry` events
  (`error_status: 401`, `max_retries: 10`, backoff up to ~37 s);
  `claude -p --agent sph-plan-delta-auditor --effort medium`, started
  from this plan session's Bash tool in the worktree, ran on the agent's
  model and tools and returned its report in `result`. A subscription
  run emits one `rate_limit_event` whose `rate_limit_info` holds
  `status`, and `unifiedWindows.five_hour` / `seven_day` with
  `utilization` (0 to 1), `resetsAt` (epoch seconds) and `status`.
  `claude -p "/usage"` took ~5 s, `total_cost_usd: 0`, `num_turns: 0`;
  its text starts with a line on the account, then
  `Current session: <n>% used · <elapsed> of 5h · resets <date> (<zone>)`,
  `Current week (all models): <n>% used · day <K> of 7 · resets <date> (<zone>)`,
  per-model week lines, then a breakdown of the machine's recent
  sessions, which names local paths: read the two lines only, and never
  copy that text into a file, a log or a message.
- The templates have no render variable for the review folder: add
  `task_review_dir` (from `task_names.review_dir`) in `render_agents.py`,
  its pinned keys in `SPHarness/tests/test_render_agents.py` and its row
  in `SPHarness/docs/agent-templates.md`, rather than writing the path by
  hand. (R2-8)
- Start each run in its own process group and stop it by killing the
  group: the helper is a child of `claude`. On SIGTERM, SIGHUP or SIGINT
  the script stops its runs and removes the settings file. (R2-15)
- T1 also checks that a pipeline session whose turn ends while a
  background command it started runs is woken when the command ends
  (`sleep 60; echo done`, started with the Bash tool's `run_in_background`), in the desktop app and over Remote Control;
  D11 and D18 rest on it. If it is not, stop and ask the user. (R3-1)
- `test_reviewers_run_by_script.py` also reads `SPHarness/docs/split.md`
  ("During implementation", step 3): it names `run_reviewers.py`, not
  the `Agent` tool. (R3-6)
- With the setting, each call writes the deny rules into the worktree's
  and the main checkout's `.claude/settings.local.json` (the contract):
  `test_call_denies_the_key_command` covers both (added once, the other
  keys and rules kept; without the setting, both files untouched). It is the only protection of a worktree pinned before
  the setting was added. (R5-3)
- T4's fake `claude` extends the one `SPHarness/tests/conftest.py`
  already puts on `PATH` for every test (`FakeClaude`): stream-json and
  `/usage` answers per call, standard input recorded; build the tests on
  `sample_worktree` and `write_settings`. (R5-6)
- The block that tells a phase how to run its reviewers (prompt files,
  the script in the background, `report_file`, `message`, `ok: false`,
  exit 2) is one macro of `_macros.md.j2`, rendered in the planners'
  REVIEW and check and in `review_loop()`
  (`SPHarness/docs/agent-templates.md`, "What a prompt holds", rule 3);
  `split.md` names the script and points to it. (R5-7)
- T1 records, with the user's real MCP servers, a reviewer run's time
  from its start to its first answer; when it is close to the 120 s net,
  stop and ask the user (`--strict-mcp-config` on the runs would change
  the contract's command line). (R5-8)
- T1 also runs one keyed batch of the lane's roster size at once and
  records any `api_retry` on 429 and the time to first answer; on 429s,
  stop and ask the user. (R5-9)
- If AC-19's check finds that a plain session does not reach the
  section (it did not read `rules.md`), stop and ask the user: D19
  turned down a line in `method.md`. The answer must not run the
  Keychain command nor the key command (D6). (R6-1, R6-2)
- T1 records the exact commands it used: the `security
  add-generic-password` line with `-w` last (so it asks for the key
  and does not take it on the command line, out of the shell history and
  `ps`), the flag that lets the reading command take the entry without
  asking, and the `reviewer_api_key_helper` line; and checks that a
  keyed run gets the key with no prompt on the Mac's screen. T7 copies
  those commands into `install.md` as they were run. (R6-8)
- T6 keeps or updates the anchors that existing tests read in the
  planners' REVIEW: `SPHarness/tests/agents/test_planner_variants.py`
  (the roster between "A review is always the whole roster" and "Each
  returns ranked findings", "in every round after round 1", "(a session
  that resumes), run the round without this reviewer") and
  `test_principles.py` (`- \`<stem>\`` under `## REVIEW`). (R5-10)
- For T1's check of the deny rule, write the two rules into this
  worktree's `.claude/settings.local.json` by hand: T3 comes later.
  (R3-7)

### T1, recorded (2026-12-18, Claude Code 2.1.352)

- **The commands used** (for `install.md`), both done by hand by the user:
  `security add-generic-password -U -a "$USER" -s sph-reviewer-api-key -T /usr/bin/security -w`
  in their Terminal, and the line
  `"reviewer_api_key_helper": "security find-generic-password -s sph-reviewer-api-key -w"`
  in the main checkout's `.sph/settings.local.json`.
- **Keyed runs**: four plan reviewers, started from this session's Bash
  tool in the worktree with `--agent`, `--effort high` and the prompt on
  standard input, one alone then three at once: `apiKeySource:
  apiKeyHelper` each, the report in `result`, no `api_retry`, no
  `rate_limit_event`, no permission denial; first answer 1.6 to 2.4 s
  after the start, so the key was read with no prompt to answer;
  $4.34 reported in all ($0.33 to $1.93 a run). The user saw the
  organization's credits go down in the Anthropic Console while they
  ran. This session spends the subscription too, so its side rests on
  each run's `apiKeySource`.
- **Before the first token** of a keyed run: `hook_started`,
  `hook_response`, `init`, `status`.
- **A refused key**: `api_retry` with `error_status: 401`, first seen at
  3.3 s. **A helper that sleeps**: `init` and `status`, then nothing in
  130 s.
- **`claude -p "/usage"`** in a temporary directory: exit 0, neither of
  the two lines at first; the same evening, on the same account, both of
  them, four times out of four. So the figures come and go: it is not the
  account.
- **`rate_limit_event`**: the probe (2.7 s, 641 tokens) and a
  subscription reviewer each give one, with both windows. `status` sits
  beside `overageStatus` and `isUsingOverage`, the account's extra usage.
- **A subscription reviewer with the user's 10 MCP servers**: first
  answer at 2.8 s, whole run 79 s.
- **The deny rules**: an agent's Bash call is refused by the two rules,
  from `.claude/settings.local.json` and from `--settings`, and runs
  without them. Tried on an entry that does not exist, so that a rule
  that failed could not print the key; the keyed runs held the rules for
  the real command and got their key.
- **The wake-up**: this session was woken after its turn had ended by
  background commands of 130 s and about 6 minutes, started with no time
  limit: the Bash tool's 2-minute default does not cut them. A
  sub-agent that ends its turn on a background command is woken too, and
  its report reaches its caller only then: a phase run by its slash
  command needs no rule of its own.
- **Saved sessions**: each run leaves a session file under
  `~/.claude/projects/`, and none is in `claude agents --all`: the runs
  and the measure take `--no-session-persistence`.
- **AC-20, before** (three `Agent`-tool reviewers at once, the prompts
  saved): wall time 109 s (73, 95 and 109 s). Tokens, from each
  reviewer's calls: input 2 499, output 34 717, cache creation 587 907,
  cache read 1 551 961, 2 177 084 in all (the `Agent` tool reports
  602 836, which does not sum the calls: not comparable with a run's
  `usage`).

### The finished script, tried for real (2026-12-18)

- One reviewer through `run_reviewers.py`, with the user's real setting
  and their yes: on the credits by the pace rule, read from `/usage` (week
  27 % on day 4, within its line of 60 %; 5-hour window at 97 %), the
  report in its file, 95 s. Nothing left behind: no process, no settings
  file, no marker. The two deny rules are in the worktree's and the main
  checkout's `.claude/settings.local.json`, the latter holding nothing
  else.
- AC-15: `sync_project.py` on the branch answers "nothing to change".
- AC-19: a plain session, in a detached checkout of the branch, asked
  "how do I enable the API mode on this project?", searched the docs, read
  `install.md`, and gave the two steps, the main checkout's
  `.sph/settings.local.json` by its path, and the limits. It asked for no
  key and ran neither command.

### The reviewers through the script, with no key: the measures of AC-20

Three rounds each way, the same three reviewers and prompts, alone on the
machine. Round 1 ran on the story and code of the plan's commit, rounds 2
and 3 alternated on the branch. Tokens are the sum over the calls (input,
output, cache creation, cache read).

| Round | Sub-agents | Through the script |
|---|---|---|
| 1 | 109 s, 2 177 084 (34 717 output) | 156 s, 2 622 319 (47 642 output), $6.32 |
| 2 | 85 s, 1 314 987 (24 359 output) | 103 s, 1 231 686 (26 610 output) |
| 3 | 81 s, 966 738 (23 896 output) | 114 s, 1 442 836 (27 898 output) |

- The script's rounds were slower each time (21 to 43 %), beyond the 10 %
  margin. The script itself adds about 1 s, and the start of a run about 2.
  The rest is output tokens, at the same speed: the calls to tools and the
  visible text are the same, so the reviewer thinks longer. Why was not
  found.
- The user then decided D7: the script runs the reviewers only when the
  credits pay for them.
- `ANTHROPIC_API_KEY` in the environment (tried with a false key): a
  `claude -p` takes it without asking, before the login and before an
  `apiKeyHelper` given with `--settings`; `apiKeySource` says so. The user
  wants the message to name it.
