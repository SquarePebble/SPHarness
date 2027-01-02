# The sessions of a task

Read this when you change `SPHarness/scripts/launchers/`, the sweep or the
archive guard, or when a session is missing, listed twice or not resumed. How a
session is started is in [harness.md](harness.md), "The launch".

## The resume

When the phase's latest recorded session is not running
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
starts a new session instead, never beside a running one of the phase, nor
beside a run of the task that works. Once it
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
`claude rm <id>` clears the way. Nor does one start while a run of the task
works, current or set aside: wait for its end, or take over a current one.

One function says what is in the way of a phase, whatever starts it:
`in_the_way` of `launchers/phase_launch.py`, for a run, its resume and its take-over
(`run_phase.py`) as for a launch. A run of the task that works, for a take-over
another one than its own, a session that an earlier setup left, and a session of
the same phase open in the worktree hold back all of them. A session open there
whose phase is unknown, or a listing that cannot be read, holds back a resume and
a run, not a new session nor a take-over: the user who starts one knows what they
opened. When the task's record holds a session, a launch does not start on a
listing that cannot be read.

## The record, and the sessions' end

Every session started is recorded in
`<git common dir>/sph-sessions/<prefix>_<N>.json`
(`SPHarness/scripts/launchers/sessions.py`, never committed): the short name,
and per session its phase, its short id, its full session id and its
title. Its `runs` hold the phases run as `claude -p` processes
(`run_phase.py`, [leading-a-phase.md](leading-a-phase.md), "Leading a phase"): per run
its phase, its session id, the process of the turn that works and when it
started (both `null` once the turn has ended), its model, its permission mode,
and the session that a take-over started from it. A run's events and the
outcome of its last turn are files beside the record, in
`<prefix>_<N>.runs/`. A run's conversation is never removed: the finish, or the
abandon of the task, deletes the record and those files, and `claude --resume <session id>`
opens the conversation again. What pays for a run, and what it cost, is not in
the record: two files of the git common directory, never committed, written by
`api_mode.py`, hold it and outlive the record. `sph-api-mode.json` holds the
mode of the repository ([leading-a-phase.md](leading-a-phase.md), "API mode and quota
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
sessions, and some whose process has stopped
([harness.md](harness.md), "The launch"). The launch resumes a stopped session (above) in one of two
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
session id, and whether its process still works: no phase starts beside one
that works, by a launch or by `run_phase.py`. On a worktree that was kept, the setup's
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
report: the session closes itself, without asking. The finish of a led task runs in
the session that leads it, which is not in the record: it removes the session of the
implementation too, and `close_session` is `null`. What the user types there during
the finish may get no answer; its conversation is kept, `claude --resume <session id>`.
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

**An abandon** (`abandon_task.py`) ends the sessions the same way, with three
differences. It stops the phases before anything else, the processes too: a session
that cannot be removed then stops the run, for it would write in a removed
worktree. It sets each one aside in the record, so that a "stop" at its second
question leaves it to resume (`next_step.py --launch --resume <id>`). And it
refuses to start on a record that cannot be used, which may name phases at work.

**An agent closes a session with a script,** which checks that it is one of
the task's. Typed from the root of a tree, as the session that leads an epic
does, the project's settings allow it without a prompt:

```bash
SPHarness/sph SPHarness/scripts/close_session.py --issue <N> <id>
```

It closes the session `<id>` when the task's record holds it, or when it is
listed in the task's worktree or below it, there or gone, and refuses any
other: nothing else is closed by a wrong id. It closes the session that it runs
in too, and works from any directory.

It is the `close_session` of a finish and of an abandon, where the launcher and
the script are the main checkout's, by their whole paths: the worktree is gone,
and the session's shell with it. It needs no `python` there, but no right allows a
command that names a script by its whole path ([harness-files.md](harness-files.md),
"A command of the harness"): auto mode judges it, and another mode asks. When the main
checkout, which could not be updated, lacks the script or the launcher, or when the
settings no longer give the task's worktree, it is `claude rm <id>` in its place.
A command that is refused loses nothing: the session stays listed until a later
setup, hand-off or finish sweeps it.

`claude rm <id>`, which the messages give, is for the user to type: it closes any session,
and takes an option that drops unpushed work, so no rule allows it to an agent.

**The sweep.** At every setup (after the fetch, before the worktree),
every hand-off (`next_step.py`, with or without `--launch`) and every
finish that ends `done`, the pipeline removes the background sessions
it started whose worktree is gone, and says which ones. On demand:

```bash
SPHarness/sph SPHarness/scripts/sweep_sessions.py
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
- a finish that ends `done`, `--keep-worktree` included, and an abandon mark every
  conversation started in the worktree or beneath it, one opened by hand
  included, and say how many;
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
- Without the launcher by which the hooks start, `SPHarness/sph`, the guard does
  not run: the settings are newer than the files of `SPHarness/`, after a `git pull` that
  did not update the submodule. Each hook says so, with the command that brings the
  files, `git submodule update --init SPHarness`, an error that blocks nothing.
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
