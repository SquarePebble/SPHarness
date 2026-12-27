# Harness: Claude Code

The pipeline runs on Claude Code, CLI and desktop app, and on the phone
through Remote Control. Read this when a session started as the wrong
agent, when a launch failed in a way its message does not explain, or when
you change the launch or the model policy. What becomes of a session once
started — its resume, its record, its end — is in
[sessions.md](sessions.md).

- Agents are in `.claude/agents/` (rendered, see
  [agent-templates.md](agent-templates.md)), slash commands in
  `.claude/commands/`. An agent's tools are the `tools:` line of its
  frontmatter. The commands, and the permissions and the hooks of
  `.claude/settings.json`, come from `SPHarness/install/`, through
  `sync_project.py` ([install.md](install.md)).
- What is deterministic is a Python script with JSON output; what is
  specific to Claude Code is in `SPHarness/scripts/launchers/claude.py` and in
  the hook scripts `SPHarness/scripts/session_guard.py` and
  `SPHarness/scripts/led_phase.py`; prompts keep only judgment.

## A task in two sessions

The pipeline starts the sessions of a task, and the user drives it with
buttons:

1. In a session on the main checkout, the user types `/sph-setup-task …`.
   The command runs in that session (it does not spawn a sub-agent), so
   setup can ask: it proposes the lane and a short name in one question
   — "Set up as `<kind>` · `<target>`, sessions named "`<short name>`",
   and start the `<phase word>` session?". The yes covers both the setup
   and the launch; "Change something" asks what to change, then goes on.
   To set a task up from the phone, keep a session on the main checkout
   open: the phone reaches running sessions, it cannot browse to a
   directory.
2. At the end of the plan (or of a diagnosis that leads to a fix): no
   button — the plan reviews itself, then asks the alignment check, and
   its answers start the implem session.
3. At the end of the implementation: "Finish the task? It merges the PR
   as soon as CI is green." The finish runs inside the implement session,
   as an `sph-finish-task` sub-agent ("The finish" below).
4. After the finish: no button — the session closes itself, unless its
   report holds something to act on ([sessions.md](sessions.md),
   "The record, and the sessions' end").

A launched session starts its phase at once: the yes — or, for the
implem session, the alignment check — is the go, there is no message
to send from the phone. No answer, "Not now", or a request not to start
the implem session yet starts nothing; "start the next phase" (or
"finish the task") asked later does it then.

## The launch

The hand-off runs

```bash
python SPHarness/scripts/next_step.py --next-cmd <phase> --work-dir <worktree> --issue <N> [--launch [--led] [--fresh | --resume <id>]]
```

It re-renders the worktree's agents and pins the next phase for the
desktop app (below). With `--launch` — the user's go — it then starts
the session; `setup_task.py` does the same after the setup, except with
`--no-worktree` or `--no-launch`. The session is started by `SPHarness/scripts/launchers/claude.py`
with

```text
claude --bg --agent sph-<phase> -n '<title>' --remote-control '<title>' 'Start the <phase> phase.'
```

in the worktree, `stdin` closed, 60 s at most. It runs in the
background as the phase's agent, on that agent's model, with Remote
Control on: it is in the desktop app's sidebar and on the phone, once, by
its name ([sessions.md](sessions.md), "The conversations"), and
`claude attach <id>` opens it in a terminal. The title is
`<prefix>_<N> <phase word> <short name>` — `sph-plan`, `sph-diag`,
`sph-implem` or `sph-update` (`SPHarness/scripts/launchers/phases.py`), and the two or three
words of the short name, stored with the task: without one, the first three
words of the issue's title. The setup session keeps the name the
user or the app gave it.

The JSON of both scripts carries `agent`, `phase_model`,
`phase_agent_pinned`, `launch_error` (why the launch failed, else
`null`) and `message`, the text to print as it is: the session started,
is already running, or the one shell line that starts it by hand. A
failed launch is not a failed script: exit 0, and the manual line —
after `claude agents`, since a launch that failed late may still have
started the session. A launch cut at 60 s that had printed the id of its
session did start it, and is recorded as any other. When
the session of that phase is already running, no second one starts: two
implement sessions on one worktree would both commit. In a worktree, every
hand-off reads `claude agents --json` for it, so it also finds a session
of the phase that the record does not hold: one started with the manual line,
or by a launch that passed its 60 s without a word. The two implement
phases count as one (`sph-implem`), and when the record holds such a session
but `claude agents` cannot be read, nothing starts either; when it holds none,
the launch starts, with a warning. Nor does a session start, resumed or new,
`--fresh` included, beside a run of the task that works (`run_phase.py`), one
that a rebuilt worktree set aside included: `launch_error` says which, and the
way out, to wait for its end or, for a current run, to take it over. A hand-off
without `--launch`, and one that is led, also name any other
session open there, or in a directory below: whoever prepares a phase to
lead it would start it beside that one. One of another phase that is over is
not named: Claude Code lists it as `done`, or its last turn ended on its
`[phase: report]`, which Claude Code may list as `blocked`.

A phase whose recorded session has stopped is resumed, not started anew:
[sessions.md](sessions.md), "The resume".

A session counts as running, or open, when it has a process: a `pid` in
`claude agents --json`. That list also holds, with no `pid`, the sessions
that wait for the user, or have work under way, and whose process has
stopped: they are resumed, and hold nothing back. One in the
worktree that the record does not hold may wait on a question all the same,
so it is named, with its id and its folder: by every hand-off, in a
`Warning:` line, and by `run_phase.py`, in
its `warnings`, both unless its name says another phase; and by
`epic_state.py`, in its `warnings`. What would start the phase anew beside
its own recorded session, stopped, its conversation kept, names that one
too, with the `next_step.py … --launch` command that resumes it: `message`
without `--launch`, which says that a session that leads the phase adds
`--led` to it, and the `warnings` of `run_phase.py --start`. When the phase
already runs in another session, `message` names the stopped one with no
command: the launch would refuse to resume it beside that one. The session that leads an epic is the exception: `epic_session.py`
names one listed with no process too, and starts nothing beside it, since
opening that session wakes it, and two would lead the epic.

**Permissions.** The launch passes no permission flag: the session takes
the user's own default mode (`permissions.defaultMode`). If that mode blocks a phase, the remedy is first an
allow rule in the project's `.claude/settings.json` (a rule that every
project needs goes in its original, `SPHarness/install/claude-settings.json`);
`--dangerously-skip-permissions` only as a last resort, on the user's
decision.

**Keeping the Mac awake** is the user's setting: the launcher does not
do it, and a sleeping Mac is unreachable from the phone.

**Remote Control never enabled.** On a machine where the CLI never asked
about Remote Control, the first `--remote-control` launch may wait for
an answer that a closed `stdin` cannot give: the launch then fails after
60 s with the manual line. Answer the CLI's question once by hand (run
the manual line in a terminal). This case was not tested.

## The finish

The finish is not a session of its own. On the yes to "Finish the
task?", the implement session spawns `sph-finish-task` with the `Agent`
tool: the sub-agent runs `finish_task.py` until it answers `done`,
`question`, `blocked` or `error`, and returns that JSON object. The
session that spawned it prints the report and closes itself, fixes what
blocks in its own context, asks the question, or stops. A diagnosis that
leaves a bug without a fix offers the finish the same way.
`/sph-finish-task` typed by hand runs the same sub-agent.

## Ways to start a phase

1. **The hand-off** — setup's button or the plan's finalize, above. One
   phase, one session: an agent's system prompt cannot change
   mid-session.
2. **By hand in a terminal** — `claude --agent sph-<phase>` in the
   worktree, or the manual line a hand-off prints.
3. **Slash command** — `/sph-<phase>` in any session spawns the phase agent
   through the `Agent` tool, as a sub-agent, which cannot ask: it stops at
   its first question. A plan or a diagnosis then does not reach its commit,
   for its alignment check asks, unless the request says to skip the
   alignment: go on with
   `claude --agent sph-<phase>` in the worktree. Five commands run inline instead, in the main
   session: `/sph-setup-task`, because setup asks one question first;
   `/sph-release`, because the push needs the user's approval in the session
   that runs it; `/sph-update-harness`, which may ask about a rollback or
   an open move before it sets its task up, and then starts the move's
   session; `/sph-epic`, because the session that holds the discussion
   writes the epic, then leads it ([lead-epic.md](lead-epic.md)); and
   `/sph-what-next`, a read-only list with no agent.
4. **Desktop app, through the pin** — "GUI launch surface" below.
5. **By another session, which leads it** — a plan, a diagnosis or an
   implementation then asks that session, and its hand-off runs without
   `--launch` ([led-phase.md](led-phase.md)). The session that leads starts
   each one with `--led` ([leading-a-phase.md](leading-a-phase.md)): the same launch, whose first message gives the
   phase the name of that session, which gets its questions: by a message, or,
   in an epic, by the watch that reads what the phase ended its turn on
   ([lead-epic.md](lead-epic.md), "Watch"). The user's
   yes to the epic is the go for all of them. It is not the desktop app that
   starts them: the app lets a session start one in another folder only on
   the user's own message, each time, and never on a stronger model.

## GUI launch surface (Claude Code Desktop)

The desktop app has no `--agent` flag, but a session started without
`--agent` in a directory whose `.claude/settings.local.json` carries an
`agent` key runs as that agent. At every handoff the launcher writes into
the worktree's `.claude/settings.local.json`:

- `agent` — the next phase's agent;
- `effortLevel` — the phase's thinking effort, removed for a phase with
  none;
- `autoCompactWindow` — the size, in tokens, near which Claude Code may
  summarise the conversation: the setting `phase_context_limit`
  ([settings.md](settings.md)), for a plan, a diagnosis and an
  implementation;
- `idleCompaction` — `false` beside that size, so that a conversation left
  idle is not summarised either. Both are removed for another phase, and when
  the setting gives no number.

Every other key in the file is kept: Claude Code stores the user's
permissions, `model` and `env` there. When the person's settings name the
command that prints the reviewers' API key, the same write adds to
`permissions.deny` the two rules that deny it to the agents, here and in
the main checkout's file, which gets nothing else ([rules.md](rules.md),
"The reviewers' API key"). The pin is written only when the
agent file exists in the worktree and the directory is a linked git
worktree, so the main checkout is never pinned. The file is gitignored.

A session the pipeline launched already runs as its agent, but takes its
effort and its context limit from this file. The `agent` key is for a
session opened by hand in the app on the
worktree — a **new** session (a restored one keeps the agent it started
with): it runs as the phase's agent, on the model the user picks in the
model picker. Pick the agent's model, the `model:` line of
`.claude/agents/sph-<phase>.md` (`phase_model` in the hand-off's JSON).

### Traps

- **The app and the phone show the active agent nowhere**, nor the
  session's directory: a launched session's phase is in its title
  (`<prefix>_<N> sph-implem …`). A pin naming a missing
  agent silently falls back to the default one. A reopened session can
  be the previous phase, and phase agents commit and push: confirm the
  phase before working. When in doubt, use `claude --agent sph-<phase>`:
  `--agent` always overrides the pin.
- **Any session started in a pinned worktree without `--agent` is
  pinned**: `claude -p …`, an SDK run, a script. Such a session runs as
  the pinned phase, which commits and pushes. Pass `--agent` in any
  automation.
- **The main checkout is never pinned.** Reach `setup-task` and
  `release` there with `/sph-setup-task` and `/sph-release`, and the move
  of the harness with `/sph-update-harness`. `setup-task
  --no-worktree` has no pin either.
- **A worktree the app creates for its own isolation has no pin**: the
  file is gitignored, so it does not follow `HEAD`. Turn isolation off
  for pipeline worktrees, or use the pipeline's hand-off.
- **`phase_agent_pinned: false`** means the worktree may still carry the
  previous phase's pin: the context limit is then missing, or an old one, for
  a launched session too, and the hand-off's `message` says so when the setting
  gives a number. The writer refuses, with a warning on stderr, a
  file it cannot read or parse as a JSON object, and a symlink at
  `.claude` or at the file (the write would leave the worktree). That refusal repeats at every handoff until you
  fix it: `rm .claude/settings.local.json` (the next handoff recreates it,
  mode `0600`) or remove the link. A write that loses a race with the app
  (both write the file, without a lock) is rare; re-run the handoff.

### From the CLI to the app: `/desktop`

In a running CLI session, `/desktop` (alias `/app`) moves the session to
the desktop app on the same directory, agent included, and ends the CLI
session. It fails on a session with no exchange yet. It is undocumented
and may disappear; nothing in the pipeline depends on it.

## Model policy

`SPHarness/scripts/models.py` is the only place that names the models: four
classes, each with one model and one effort, and each agent's class
(see [agent-templates.md](agent-templates.md) "Models"). The renderer
writes the model and the effort into every agent's frontmatter. That
frontmatter decides the model of every sub-agent and of every CLI session
started with `--agent`; `claude --model <id>` overrides it for one
session. In the desktop app the model picker decides the main session's
model of a session opened there by hand, whatever the frontmatter or a
settings `model` key say: that is why the hand-off names `phase_model`
for the user to pick. A launched session runs with `--agent`, on the
frontmatter's model. The main
session's effort comes from the pin's `effortLevel`, since frontmatter
`effort:` only reaches sub-agents. A reviewer is one, of the process that
`run_reviewers.py` runs. The agent of that process, `claude -p --agent <agent>` —
the helper `sph-review-runner`, or a reviewer that runs alone — has its model
from the frontmatter, and its effort from `--effort`, which the script reads in
`models.py`.

Each class names a Claude Code alias, `opus`, `sonnet` or `haiku`, which
follows the installed Claude Code: a machine runs the newest model of the
family that its build knows, at full context, so two machines with different
builds may run different models, and `claude update` brings the newest. A
new model needs no change of the harness. To hold a class back on a model,
when a newer one turns out worse, write its full id in its cell of
`models.py` instead of the alias: that pins it. The variables
`ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL` and
`ANTHROPIC_DEFAULT_HAIKU_MODEL`, in the `env` of a settings file or exported
in the shell, redirect their alias to another model, and so change the
pipeline's models, sub-agents included, without a word from the harness. On
another provider than Anthropic's API, such as Bedrock or Vertex, an alias
may give that provider's default model: pin a full id there.
An `ANTHROPIC_MODEL` exported in the shell beats every settings `model`;
the pipeline never sets it.
