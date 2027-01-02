"""The fake ``claude`` of the harness's tests: what it answers, step by step.

It logs its call, answers ``agents``, ``rm``, ``--bg`` and ``auth status``, plays the scripted ``-p`` runs, and does nothing else. The
conftest puts this file first on ``PATH`` under the name ``claude``: a program, whose steps :func:`main` does. It also
plays them with no process (``SPHarness/tests/_in_process.py``): the same :func:`steps`, whatever does them. Standard
library only, with no other module of the harness: the program holds this file alone.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Generator, Mapping

MARK = "the fake claude of the harness's tests"


class Process:
    """What a process knows of itself, real or played; ``group`` is its process session. No ``dataclass``: the program
    is started often, and that module is slow to import."""

    def __init__(
        self, args: list[str], cwd: str, env: Mapping[str, str], pid: int, group: int, stdin: Callable[[], str]
    ) -> None:
        self.args, self.cwd, self.env, self.pid, self.group, self.stdin = args, cwd, env, pid, group, stdin


# A step: ``("out", line)``, ``("err", line)`` or ``("sleep", seconds)``; the exit
# code at the end.
Steps = Generator[tuple[str, object], None, int]


def steps(me: Process) -> Steps:
    args, env = me.args, me.env
    log = env.get("SPH_FAKE_CLAUDE_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(args) + "\n")
        with open(log + ".cwd", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(me.cwd) + "\n")
    if args[:1] == ["-p"] and env.get("SPH_FAKE_CLAUDE_RUNS"):
        return (yield from _play(me, env["SPH_FAKE_CLAUDE_RUNS"]))
    if args[:1] == ["agents"]:
        answer = env.get("SPH_FAKE_CLAUDE_AGENTS")
        if not answer:
            yield "out", "[]"
        else:
            with open(answer, encoding="utf-8") as fh:
                yield "out", fh.read()
    elif args[:2] == ["auth", "status"]:  # logged out, the real one prints its JSON too, and exits 1
        yield "out", env.get("SPH_FAKE_CLAUDE_AUTH") or json.dumps({"loggedIn": True, "email": "someone@example.com"})
        return 1 if env.get("SPH_FAKE_CLAUDE_AUTH") else 0
    elif args[:1] == ["--bg"] and env.get("SPH_FAKE_CLAUDE_BG"):
        yield "out", "backgrounded · " + env["SPH_FAKE_CLAUDE_BG"] + " · " + args[args.index("-n") + 1]
    elif args[:1] == ["rm"] and args[1:2] and args[1] in env.get("SPH_FAKE_CLAUDE_RM_FAIL", "").split(","):
        yield "err", "error: the removal failed"
        return 1
    return 0


def _play(me: Process, directory: str) -> Steps:
    """One ``claude -p`` run: record it, then do the steps its script holds."""
    args = me.args
    settings = args[args.index("--settings") + 1] if "--settings" in args else None
    given = None
    if settings and settings.startswith("{"):  # settings given as JSON
        given = {"path": None, "mode": None, "data": json.loads(settings)}
    elif settings:
        with open(settings, encoding="utf-8") as fh:
            given = {"path": settings, "mode": os.stat(settings).st_mode & 0o777, "data": json.load(fh)}
    if "/usage" in args:
        name = "usage"
    elif "--permission-mode" in args:  # a phase's turn: "phase:<mode>", or "resume:<mode>"
        name = ("resume" if "--resume" in args else "phase") + ":" + args[args.index("--permission-mode") + 1]
    elif "--agent" in args:
        account = "keyed" if given and "apiKeyHelper" in given["data"] else "subscription"
        name = account + ":" + args[args.index("--agent") + 1]
    else:
        name = "probe"
    run = {"name": name, "args": args, "cwd": me.cwd, "pid": me.pid, "stdin": me.stdin(), "group": me.group,
           "wait": me.env.get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"), "account": me.env.get("SPH_PHASE_ACCOUNT"),
           "background": me.env.get("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS")}  # fmt: skip
    if given:
        run["settings"] = given
    with open(os.path.join(directory, "runs.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(run) + "\n")
    with open(os.path.join(directory, "runs.jsonl"), encoding="utf-8") as fh:
        nth = sum(json.loads(line)["name"] == name for line in fh)
    with open(os.path.join(directory, "script.json"), encoding="utf-8") as fh:
        script = json.load(fh)
    for step in script.get(name + "@" + str(nth), script.get(name, script.get(name.partition(":")[0], []))):
        if "sleep" in step:
            yield "sleep", step["sleep"]
        elif "init" in step:  # a phase's first event: its conversation, and the mode given or the one asked
            session = args[args.index("--session-id" if "--session-id" in args else "--resume") + 1]
            mode = step["init"] or args[args.index("--permission-mode") + 1]
            event = {"type": "system", "subtype": "init", "session_id": session, "permissionMode": mode}
            yield "out", json.dumps(event | ({"apiKeySource": step["pays"]} if "pays" in step else {}))
        elif "say" in step:  # an answer of the agent
            said = {"content": [{"type": "text", "text": step["say"]}]}
            yield "out", json.dumps({"type": "assistant", "message": said})
        elif "exit" in step:
            return int(step["exit"])
        elif "until" in step:  # wait for a file
            while not os.path.exists(step["until"]):
                yield "sleep", 0.02
        elif "together" in step:  # wait until that many runs are there at once
            open(os.path.join(directory, "there-" + str(me.pid)), "w").close()
            waited = 0.0
            while sum(each.startswith("there-") for each in os.listdir(directory)) < step["together"]:
                if waited > 20:
                    return 3
                yield "sleep", 0.02
                waited += 0.02
        else:
            yield "out", step["text"] if "text" in step else json.dumps(step)
    return 0


def _wait(seconds: float, owner: str | None) -> None:
    """Sleep, in steps short enough to end soon after the process of the tests, whatever ended it."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        try:
            if owner:
                os.kill(int(owner), 0)
        except OSError:  # gone, or its pid is another user's now
            sys.exit("the tests that started this fake claude are over")
        time.sleep(min(left, 0.2))


def main() -> int:
    """The steps, done by this process. It ends once the process of the tests that started it is gone."""
    me = Process(sys.argv[1:], os.getcwd(), os.environ, os.getpid(), os.getsid(0), sys.stdin.read)
    todo = steps(me)
    while True:
        try:
            kind, what = next(todo)
        except StopIteration as end:
            return int(end.value)
        if kind == "sleep":
            _wait(float(str(what)), os.environ.get("SPH_FAKE_CLAUDE_OWNER"))
        else:
            print(what, file=sys.stdout if kind == "out" else sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
