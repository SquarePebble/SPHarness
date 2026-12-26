# Harness: Claude Code

The pipeline runs on Claude Code, CLI and desktop app, and on the phone
through Remote Control. Read this when you hand off to the next phase,
when a session started as the wrong agent, or when you touch the
launcher or the model policy.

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
   report holds something to act on ("The record, and the sessions' end"
   below).

A launched session starts its phase at once: the yes — or, for the
implem session, the alignment check — is the go, there is no message
to send from the phone. No answer, "Not now", or a request not to start
the implem session yet starts nothing; "start the next phase" (or
"finish the task") asked later does it then.

## The launch

The hand-off runs

```bash
python SPHarness/scripts/next_step.py --next-cmd <phase> --work-dir <worktree> --issue <N> --title "<title>" [--launch [--led] [--fresh | --resume <id>]]
```

It re-renders the worktree's agents and pins the next phase for the
desktop app (below). With `--launch` — the user's go — it then starts
the session; `setup_task.py` does the same after the setup, except with
`--no-worktree` or `--no-launch`. The session is started by `SPHarness/scripts/launchers/claude.py`
with

```text
claude --bg --agent sph-<phase> -n "<title>" --remote-control "<title>" "Start the <phase> phase."
```

in the worktree, `stdin` closed, 60 s at most. It runs in the
background as the phase's agent, on that agent's model, with Remote
Control on: it is in the desktop app's sidebar and on the phone, once, by
its name ("The conversations", below), and
`claude attach <id>` opens it in a terminal. The title is
`<prefix>_<N> <phase word> <short name>` — `sph-plan`, `sph-diag` or
`sph-implem` (`SPHarness/scripts/launchers/phases.py`), and the two or three
words of the short name, stored with the task. The setup session keeps the name the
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
the launch starts, with a warning. A hand-off
without `--launch`, and one that is led, also name any other
session open there, or in a directory below: whoever prepares a phase to
lead it would start it beside that one. One of another phase that is over is
not named: Claude Code lists it as `done`, or its last turn ended on its
`[phase: report]`, which Claude Code may list as `blocked`.

**The resume.** When the phase's latest recorded session is not running
any more — Claude Code stopped its process, as it does to a session left
idle for hours, the Mac restarted, the user archived it — the launch
resumes it, with its whole conversation, when
Claude Code still keeps it (its `<id>.jsonl` under `~/.claude/projects/`).
Only when it cannot does it start a new session, and the message says why,
in a `Warning:` line; it opens with `Resumed "<title>"` when it resumed.
The resumed session's first message says that it was resumed, and asks it
to read again the pages it follows and to start again the background work
that died with its process; when a setup moved its worktree forward since,
a line gives the commit left and the one reached; when its last turn did not
end, a last line says that its turn was cut, and what to do
([led-phase.md](led-phase.md), "A turn cut by a take-over"). The move is kept
in the task's record until a session or a run (`run_phase.py`) has gone on, or
started, there. The resume
starts nothing, and says why, while that conversation is open again in
another session, a run of the task works (`run_phase.py`), another session
open in the worktree may work on the phase, or `claude agents` cannot be
read, nor while `claude agents --json --all`, which chooses its form
(below), cannot be read: a wrong form could start a copy of it. Claude Code
itself answers with a copy when it still holds the session: its process
runs, or has just died and is about to be started again. The launch then
removes the copy, marks its conversation archived, leaves the record as it
was, and says to launch again in a moment; it says so too when it could not
remove the copy, or not find its conversation. A stopped session that does
not have the phase's name, made by hand from the conversation alone or
renamed, may not have its model either: the launch removes it, resumes its
conversation under the phase's name, and a `Warning:` line gives the name it
had and the model it resumes on (below). `--fresh`
starts a new session anyway, never beside a running one of the phase. Once it
has started, the phase's recorded sessions that have stopped leave the list
(`claude rm`): two entries of one name would show in the app, and opening the
old one would put two sessions in the worktree. The conversation of each is
kept, in the record too, and a `Warning:` line gives the command that resumes
it once the new one is closed; one with no conversation to come back to, or
that could not be removed, stays, and the line gives its `claude rm <id>`. A
take-over (`run_phase.py --take-over`) does the same.
`--resume <id>` resumes the recorded session of that short or full id, one
that a rebuilt worktree set aside included (below). A session resumed is
the phase's latest one, the task's current one again when it was set aside; one that the record does not hold, or of
another phase, is refused before anything is rendered (exit 1), and one
whose conversation is gone starts nothing. No launch starts, new or
resumed, while a session that an earlier setup left is open: its
`claude rm <id>` clears the way.

A session counts as running, or open, when it has a process: a `pid` in
`claude agents --json`. That list also holds, with no `pid`, the sessions
that wait for the user, or have work under way, and whose process has
stopped: they are resumed as above, and hold nothing back. One in the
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

## The record, and the sessions' end

Every session started is recorded in
`<git common dir>/sph-sessions/<prefix>_<N>.json`
(`SPHarness/scripts/launchers/sessions.py`, never committed): the short name,
and per session its phase, its short id, its full session id and its
title. Its `runs` hold the phases run as `claude -p` processes
(`run_phase.py`, [led-phase.md](led-phase.md), "Leading a phase"): per run
its phase, its session id, the process of the turn that works and when it
started (both `null` once the turn has ended), its model, its permission mode,
and the session that a take-over started from it. A run's events and the
outcome of its last turn are files beside the record, in
`<prefix>_<N>.runs/`. A run's conversation is never removed: the finish
deletes the record and those files, and `claude --resume <session id>`
opens the conversation again. What pays for a run, and what it cost, is not in
the record: two files of the git common directory, never committed, written by
`api_mode.py`, hold it and outlive the record. `sph-api-mode.json` holds the
mode of the repository ([led-phase.md](led-phase.md), "API mode and quota
mode"), and `sph-api-runs.json` each run's task, epic, account and cost, and the
last alert of each total. While a turn works on the credits, a third one,
`sph-run-settings/<session id>.json`, names the command of the key to Claude
Code; it is gone at the end of the turn. When a task's worktree is built again, the
runs of the setup before it go to the record's `earlier_runs`, and its
sessions to `earlier_sessions`, kept with their ids and conversations and
never read as the task's current ones: only a command that names one
resumes it (`next_step.py --launch --resume <id>`, `run_phase.py --resume
<session id>`), and brings it back.

The record is never lost. What a newer harness wrote in it, from another
worktree, and this one does not know is kept as it was found. A record that
cannot be used — it is not JSON, or something that the scripts need is
missing — is never written over: it may name sessions that still work. A
launch then starts nothing, `run_phase.py` refuses, and a setup or a hand-off
without `--launch` says so in a `Warning:` line, each with the path, the reason
and the way out: merge the task's base when a newer harness wrote the record,
else move the file away, once no session of the task runs.

The same directory holds the archive guard's files (below). The
variable that `SESSIONS_DIR_ENV` of `SPHarness/scripts/launchers/sessions.py`
names, when set, replaces that directory: it exists for the tests,
which must never touch the real one. `claude agents` lists the running
sessions, and some whose process has stopped (above). The launch resumes a stopped session (above) in one of two
forms, chosen by `claude agents --json --all`, which lists the stopped
jobs. Its job still listed, it is woken with `claude --bg --resume
<session id>` and no other flag, the session id that its job was started
with, as the listing gives it: the job keeps its agent, its name, Remote
Control and its model, and continues the conversation of its last `/clear`
(with flags, it starts a copy; by the id of that conversation, another job
with no name). When a job was started with that very conversation under
another id than the recorded one — a resume that timed out but started all
the same, or one done by hand —, that job is the one woken, and the record
takes its id. The recorded job, when it is still listed, would continue the
same conversation beside it: it is removed once the resume succeeded, and a
`Warning:` line says so; when it cannot be, or has a process, the line gives
its `claude rm <id>` and says not to open it.
A job is woken only under the phase's name. One of another name, or of none,
is removed first, its conversation kept in the record, and resumed as one
whose job was removed (next). When it cannot be removed, or has a process,
nothing is resumed, and the message gives its name and its `claude rm <id>`.
A `/clear` made in such a job of another id than the recorded one is not
followed: neither the record nor the listing tells it. One of the recorded
id, after a `/clear`, may have been made by hand from the conversation before
it, which the listing does not tell from a phase only renamed: the
conversation of the `/clear` is resumed, and the line gives the other one,
with its `claude --resume <session id>`; so does the line on the recorded job
removed after the resume, when it does not have the phase's name.
Its job removed (`claude rm`, by the sweep or the archive guard), only its
conversation is left: it is resumed as a take-over is, with the phase's
agent, its title as name, Remote Control, and the model of its first launch
when the one who led it recorded one, else its agent's; a session resumed
under a new id keeps the model and the leader recorded for it, and the sweep keeps
that model while the task's record holds the session. The conversation is the one of its
last `/clear`, which the guard recorded, else the record's: once resumed,
the entry holds the id printed and that conversation. A hand-off holds
the record's lock (`flock` on `<prefix>_<N>.json.lock`) from its load
to its save, so two hand-offs of one task run one after the other. The
lock is best-effort: on a filesystem without `flock` (some SMB, NFS or
FUSE mounts) the hand-off runs unlocked, and two hand-offs of one task are
not serialised. A setup first sweeps (below): the sessions of an
earlier setup of the issue, whose worktree was removed without the
finish, are removed then, and set aside. Those the sweep could not remove
are set aside by a setup that creates a fresh worktree, each named with its
`claude rm <id>` in a warning; each run it sets aside is named too, with its
session id, and whether its process still works: `run_phase.py --start`
refuses beside one that works. On a worktree that was kept, the setup's
launch resumes the phase's stopped session, as a hand-off does.

When the finish ends `done`, it has removed every recorded session but
the one it runs in (`claude rm <id>`, which never touches the worktree)
and deleted the record: it removes the sessions before the
worktree, then deletes the record, then sweeps. A removal that fails is
a warning in the report, with its `claude rm <id>`; a record that cannot
be read is kept, and the report says that no session was removed. When
the worktree cannot be removed, the run ends `error` with the other
sessions already removed and the record kept, holding only the sessions
not removed: the rerun removes no session twice and still finds the one
it runs in. The JSON of a `done` run carries `close_session`, the
command that removes that last session, which runs it after printing the
report: the session closes itself, without asking.
`close_session` is `null`, and the session stays open, with no question,
when the report holds a warning: the next setup, hand-off or finish of any
task sweeps it. The notice of an archived session is no reason to stay: it is
shown again (below). The session also stays
open when the user wrote to it while the finish ran: it answers them,
and goes with the same sweep. And when the finish kept the worktree
(`--keep-worktree`), the report ends with the `claude rm <id>` that
removes it. The release and the
unblocked issues are no reason to stay: `/sph-release` and
`/sph-what-next` give them. A session started by hand with the manual
line is not recorded: the sweep removes it once its worktree is gone,
and the archive guard does not cover it.

**An agent closes a session with a script,** which checks that it is one of
the task's, and which the project's settings allow without a prompt:

```bash
python <main checkout>/SPHarness/scripts/close_session.py --issue <N> <id>
```

It closes the session `<id>` when the task's record holds it, or when it is
listed in the task's worktree or below it, there or gone, and refuses any
other: nothing else is closed by a wrong id. It works from any directory, on the
harness's own Python when the `python` found there is too old, and
closes the session that it runs in too. It is the `close_session` of a finish,
but when the main checkout, which could not be updated, does not have the script
yet, or when the settings no longer give the task's worktree: then `claude rm <id>`,
which asks. That command runs in the home directory: on a machine with no `python`
at all there, it does not start, and the session stays listed until a later
setup, hand-off or finish sweeps it. Nothing is lost.
`claude rm <id>`, which the messages give, is for the user to type: it closes any session,
and takes an option that drops unpushed work, so no rule allows it to an agent.

**The sweep.** At every setup (after the fetch, before the worktree),
every hand-off (`next_step.py`, with or without `--launch`) and every
finish that ends `done`, the pipeline removes the background sessions
it started whose worktree is gone, and says which ones. On demand:

```bash
python SPHarness/scripts/sweep_sessions.py
```

A session is a ghost when, in `claude agents --json --all` (stopped
sessions included), it is a background session named
`<prefix>_<N> <phase word> …`, its directory is named `<prefix>_<N>`,
no longer exists, and sits in one of this repository's worktrees
directories — the default `<main>-worktrees/` or the one the project
settings give now ([settings.md](settings.md)) — and it
is not the session the sweep runs in. Settings whose `worktrees_dir` cannot be
read leave the default directory alone in that list; the sweep still
never raises. A tracked settings file that cannot give the prefix
(`project_prefix`, [settings.md](settings.md)) stops the
script before it sweeps: `sweep_sessions.py`, the setup, the hand-off
and the finish exit with `bad project settings`. Each ghost is removed with
`claude rm <id>` and is set aside in its task's record, with its
conversation, read before its guard's files are deleted. A session of another
kind, another name or another directory is never touched; a session the
user renamed no longer matches. Nor is a session that another one leads
([led-phase.md](led-phase.md)), recorded in `sph-sessions/led/` at its
launch: it may still have its report to send, and the one who leads closes
it. One that has stopped is named, with its `claude rm <id>`. A listing that cannot be read removes nothing (a warning). The sweep also prints the notices of the
archive guard, each until it is settled (below, "Archiving a session").

**The conversations.** The desktop app lists every conversation that
Claude Code keeps on the Mac, beside the named entry of a session: one of
a phase shows as "Untitled", under its worktree's folder, on the desktop
only, and outlives `claude rm`. The app hides a conversation that is marked
archived, so the pipeline marks them:

- while a phase runs, the archive guard marks its conversation at each of
  its hooks, when it is not marked: the phase is listed once, by its name.
  Its Remote Control stays connected. A phase just started or resumed, or
  to which a message was just sent, may show its "Untitled" entry until its
  next shell command, or the end of its turn;
- a finish that ends `done`, `--keep-worktree` included, marks every
  conversation started in the worktree or beneath it, one opened by hand
  included, and says how many;
- the sweep marks those of every task worktree that is gone, in the two
  directories where it looks for ghosts.

A marked conversation is kept: `claude --resume <session id>` opens it, its
worktree removed or not. Claude Code removes the mark by itself when a
conversation is resumed, or a message is sent in it. So when a finish kept
the worktree, a message written in one of its sessions afterwards lists the
conversation again, until the worktree is removed or the user archives the
entry from its menu in the app: nothing marks it meanwhile, for the task is
over and a kept worktree is the user's. The mark is Claude Code's own
file, `<session id>/archived.json` beside the conversation, that no command
writes and whose format Claude Code does not promise. So the pipeline
writes it only where there is none, or one of the form it knows, and leaves
any other as it is. A conversation that it cannot mark never fails a
finish, a sweep or a session: the finish warns, with its id, the sweep
says it in one line, which keeps no session open, and the guard says
nothing. If a version of Claude Code changes that format, the "Untitled"
entries come back, and these lines say so; archiving one from its menu in
the app hides it.

**Archiving a session** from the phone or the desktop app hides it — it
leaves the phone and the app's sidebar, and its Remote Control is cut
("Remote Control disconnected … code 4090") — but its process keeps
running. The archive guard stops it: `SPHarness/scripts/session_guard.py`, run
by the hooks of `.claude/settings.json` when a session starts, before
each shell command and at the end of each turn. Its one signal is
`CLAUDE_CODE_BRIDGE_SESSION_ID`, set while Remote Control is connected
and gone after an archive (a 3-minute network cut kept it). A recorded
session that had it and lost it removes itself (`claude rm`, detached)
before its next shell command — which is blocked — or at the end of its
turn; until then it may still edit files, never commit or push. Its
commits, its worktree and its conversation stay. Every pipeline
message (setup, hand-off, finish, or `sweep_sessions.py`), of any task, says which
session was stopped, when, and the `next_step.py … --launch` command
that resumes its phase while the phase is not over — its conversation, with
its name, agent and model, or a new session when the conversation is gone —
with `--led` and the name of the session that led it when there was one. This
notice stays until it is settled: the phase is resumed, by the launch or by hand, or over;
or a phase of the task is run as a process. One of a phase that is over — a later session of the task was
launched, its implementation runs as a process, the task is finished, the worktree is gone — is said once,
with no command. A record that cannot be used does not tell: the notice stays. Limits:

- Without the harness's environment (`.sph/venv`,
  [quality-gate.md](quality-gate.md), "The harness's environment") the
  guard does not run: each hook says the environment is missing, with
  the setup command, an error that blocks nothing. A session whose
  worktree the finish removed has nothing left to guard: its hooks say
  nothing.
- Without the guard's own file, the guard does not run either:
  `SPHarness/` is empty, as a clone leaves it when the harness is a
  submodule ([install.md](install.md)), or holds only what git does not
  track, after a merge that replaced the directory by the submodule. Each
  hook says so, with the command that fills it and the one for a directory
  that git finds not empty, an error that blocks nothing: the hooks' command
  is in the project's `.claude/settings.json`, so it is there when the
  harness is not.
- A session archived while idle runs no hook: it stays listed, idle,
  until it works again, its task is finished, or its worktree is gone.
  While its process runs, a new launch of its phase answers "already
  running", with the `claude rm <id>` that clears the way; once Claude Code
  has stopped it, the launch resumes it.
- Turning Remote Control off by hand in a pipeline session counts as an
  archive: the session removes itself the same way.
- A session that is not recorded (started by hand with the manual line,
  or started but not recorded) is not guarded.
- `/clear` gives a session a new session id but keeps its job
  (`$CLAUDE_JOB_DIR`, `~/.claude/jobs/<id>`) and its process
  (`CLAUDE_PID`). The guard knows a session by its session id. Each of
  the session's hooks records its process in `guard/<id>.pid`; at a
  `/clear` (`SessionStart` with `source: clear`) in the session's job and
  from that process, the guard records the new id in
  `guard/<id>.cleared`, and from then on knows the session by that id. A
  session `/clear`ed before its worktree had this rule, or before any of
  its hooks ran with it, recorded nothing: it is unguarded until it ends
  — a later `/clear` does not bring the guard back.
- A `claude` started from a pipeline session's shell (`claude -p …`, or
  an interactive `claude`) inherits that session's job directory, but
  has its own session id and its own process: the guard does not take
  it for that session, even when it is `/clear`ed. Limit: a nested
  `claude --resume <the session's id>` or `claude --continue` (without
  `--fork-session`) resumes the session's own conversation and is
  expected to keep its id (not checked): the guard takes it for the
  session — it can reset the session's guard state, write `connected`
  over `archived`, or remove the session when it lacks Remote Control.
  Its hooks also record its own process in `guard/<id>.pid`: a `/clear`
  of the session made before one of the session's own hooks records its
  process again registers nothing, and the session is then unguarded
  until it ends.
- The sweep and the finish know a session by its job: a cleared session
  stays the finish's own and is not swept. A finish or a sweep run from
  a nested `claude` takes its parent for its own session and spares it;
  a later sweep removes it.
- The hooks are in the worktree's `.claude/settings.json`: a worktree
  set up before the guard existed has no guard until its branch takes
  `main`. Its running sessions then pick the hooks up without a restart
  (seen on 2.1.335).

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
   through the `Agent` tool: it runs to the end without the user being
   able to answer its questions, so the interactive loops (plan, review)
   lose their point. Five commands run inline instead, in the main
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
   each one with `--led`: the same launch, whose first message gives the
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
  be the previous phase, and orchestrators commit and push: confirm the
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
  `.claude`, at the file or at its temporary sibling (the write would
  leave the worktree). That refusal repeats at every handoff until you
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
